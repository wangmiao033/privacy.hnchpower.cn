"""Run against a disposable server, never against production."""
import concurrent.futures
import os
import time
from io import BytesIO

import httpx
from PIL import Image, ImageDraw

BASE = os.environ.get("HN_TEST_BASE_URL", "http://127.0.0.1:18765")
assert BASE.startswith(("http://127.0.0.1:", "http://localhost:")), "isolated loopback only"
client = httpx.Client(base_url=BASE, trust_env=False, timeout=200)


def image(width, height):
    im = Image.new("RGB", (width, height), "#e8e3ea")
    ImageDraw.Draw(im).ellipse((width // 4, height // 4, width * 3 // 4, height * 3 // 4), fill="#1c4794")
    buffer = BytesIO()
    im.save(buffer, "PNG")
    return buffer.getvalue()


def remove(data, mode="standard"):
    return client.post("/api/remove-background", files={"file": ("sample.png", data, "image/png")}, data={"mode": mode})


def assert_png(response, width, height):
    assert response.status_code == 200, (response.status_code, response.text[:300])
    with Image.open(BytesIO(response.content)) as output:
        assert output.size == (width, height) and output.mode == "RGBA"
        assert output.getchannel("A").getextrema()[0] < output.getchannel("A").getextrema()[1]


def main():
    for _ in range(60):
        try:
            health = client.get("/health").json()
            break
        except httpx.TransportError:
            time.sleep(1)
    else:
        raise AssertionError("test server not available")
    assert health["background_engine"] == "u2netp-worker-v1"
    assert health["spreadsheet_engine"] == "libreoffice-low-memory-v3"
    assert health["background_modes"] == ["stamp", "standard"]
    assert client.get("/api/warmup").json()["status"] == "deferred"
    for width, height in [(256, 256), (1600, 1600), (513, 1200)]:
        assert_png(remove(image(width, height)), width, height)
        print(f"standard {width}x{height}: passed", flush=True)
    # Largest accepted size: success or graceful rejection, not service loss.
    largest = remove(image(2048, 2048))
    if largest.status_code == 200:
        assert_png(largest, 2048, 2048)
    else:
        assert largest.status_code == 503, largest.text
    print("2048x2048:", largest.status_code, flush=True)
    assert client.get("/health").status_code == 200
    assert remove(image(2049, 1)).status_code == 413
    assert remove(b"invalid").status_code == 400
    assert remove(image(32, 32), "fine").status_code == 503
    assert remove(image(32, 32), "anime").status_code == 503
    stamp = remove(image(256, 256), "stamp")
    assert stamp.status_code == 200 and stamp.content.startswith(b"\x89PNG")
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        first = pool.submit(remove, image(1000, 1000))
        time.sleep(.1)
        second = pool.submit(remove, image(500, 500))
        responses = [first.result(), second.result()]
        assert sorted(r.status_code for r in responses) == [200, 429], [r.status_code for r in responses]
    pdf = client.post("/api/spreadsheet-to-pdf", files={
        "file": ("sample.csv", "项目,金额\n测试,45.60\n".encode(), "text/csv")
    })
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF"), (pdf.status_code, pdf.text[:300])
    assert client.get("/health").status_code == 200
    print("invalid files, high-memory modes, stamp, concurrency, PDF and final health: passed", flush=True)


if __name__ == "__main__":
    main()
