"""One-shot image processing worker. The web process never imports ONNX.

The lightweight U2NETP path follows the published model's 320x320 RGB
normalization. Large/high-quality modes are opt-in on a separate host.
"""
import argparse
import hashlib
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx"
MODEL_SHA256 = "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8"  # matched upstream v2.0.61 digest
MAX_MODEL_BYTES = 8 * 1024 * 1024
MAX_IMAGE_SIDE = 2048
MAX_IMAGE_PIXELS = MAX_IMAGE_SIDE ** 2


def prepare_model():
    model_dir = Path(os.environ.get("U2NET_HOME", str(Path.home() / ".u2net")))
    model_dir.mkdir(parents=True, exist_ok=True)
    destination = model_dir / "u2netp.onnx"
    def valid(path):
        return (
            path.is_file() and path.stat().st_size <= MAX_MODEL_BYTES
            and hashlib.sha256(path.read_bytes()).hexdigest() == MODEL_SHA256
        )
    if valid(destination):
        return destination
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=model_dir, delete=False) as tmp:
            temp_name = Path(tmp.name)
            with urllib.request.urlopen(MODEL_URL, timeout=45) as response:
                data = response.read(MAX_MODEL_BYTES + 1)
            if len(data) > MAX_MODEL_BYTES or hashlib.sha256(data).hexdigest() != MODEL_SHA256:
                raise RuntimeError("Lightweight model checksum mismatch")
            tmp.write(data)
        os.replace(temp_name, destination)
        return destination
    finally:
        if temp_name:
            temp_name.unlink(missing_ok=True)


def load_image(path):
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    with Image.open(path) as source:
        if source.format not in {"PNG", "JPEG", "WEBP"}:
            raise ValueError("unsupported image format")
        if max(source.size) > MAX_IMAGE_SIDE or source.width * source.height > MAX_IMAGE_PIXELS:
            raise OverflowError("image exceeds pixel limit")
        return ImageOps.exif_transpose(source).convert("RGBA")


def lightweight(image):
    import numpy as np
    import onnxruntime as ort
    from PIL import Image, ImageChops, ImageFilter

    model = prepare_model()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
    pixels = np.asarray(image.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS), dtype=np.float32)
    scale = max(float(pixels.max()), 1.0)
    normalized = (pixels / scale - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
    batch = np.ascontiguousarray(normalized.transpose(2, 0, 1)[None])
    predicted = session.run([session.get_outputs()[0].name], {session.get_inputs()[0].name: batch})[0].squeeze()
    if predicted.shape != (320, 320) or not np.isfinite(predicted).all():
        raise RuntimeError("Invalid model mask")
    low, high = float(predicted.min()), float(predicted.max())
    if high - low > 1e-6:
        predicted = (predicted - low) / (high - low)
    mask = Image.fromarray((np.clip(predicted, 0, 1) * 255).astype(np.uint8))
    mask = mask.filter(ImageFilter.MedianFilter(3)).resize(image.size, Image.Resampling.LANCZOS)
    del session, pixels, normalized, batch, predicted
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    return image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-model", action="store_true")
    parser.add_argument("--input")
    parser.add_argument("--output")
    parser.add_argument("--mode", default="standard", choices=["standard", "stamp", "fine", "anime"])
    parser.add_argument("--stamp-color", default="auto")
    parser.add_argument("--stamp-strength", type=int, default=58)
    args = parser.parse_args()
    if args.prepare_model:
        prepare_model()
        return 0
    from PIL import Image, UnidentifiedImageError
    try:
        image = load_image(args.input)
    except (OverflowError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return 3
    except (OSError, ValueError, UnidentifiedImageError):
        return 2
    try:
        if args.mode == "standard":
            lightweight(image).save(args.output, format="PNG")
        elif args.mode == "stamp":
            from app import remove_stamp_background
            # stamp is a separate color-based operation; no AI weights.
            Path(args.output).write_bytes(remove_stamp_background(
                Path(args.input).read_bytes(), args.stamp_color, args.stamp_strength))
        else:
            if os.environ.get("BG_REMOVE_PROFILE") != "full":
                return 4
            from app import MODE_CONFIG, get_session
            from rembg import remove
            config = MODE_CONFIG[args.mode]
            result = remove(
                image, session=get_session(config["model"]),
                alpha_matting=config["alpha_matting"],
                alpha_matting_foreground_threshold=config.get("alpha_matting_foreground_threshold", 240),
                alpha_matting_background_threshold=config.get("alpha_matting_background_threshold", 10),
                alpha_matting_erode_size=config.get("alpha_matting_erode_size", 10),
                post_process_mask=config["post_process_mask"],
            )
            result.save(args.output, format="PNG")
        return 0
    except Exception as exc:
        print("Image worker error:", type(exc).__name__, file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
