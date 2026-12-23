"""HN Tools 处理 API 入口。

表格转 PDF 与独立抠图进程共享单任务锁；主进程不加载 AI 模型。
"""

import asyncio
import gc
import os
import shutil
import subprocess
import tempfile
import sys
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response


ALLOWED_ORIGINS = [
    "https://privacy.hnchpower.cn",
    "https://www.privacy.hnchpower.cn",
    "https://privacy-hnchpower-cn.onrender.com",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

MAX_SPREADSHEET_SIZE = 20 * 1024 * 1024
ALLOWED_SPREADSHEET_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".ods", ".csv"}
LIBREOFFICE_BINARY = shutil.which("libreoffice") or shutil.which("soffice")
SPREADSHEET_ENGINE_VERSION = "libreoffice-low-memory-v3"

# Render 免费实例内存有限：抠图和 LibreOffice 转换串行执行。
HEAVY_TASK_LOCK = asyncio.Lock()
BG_REMOVE_PROFILE = os.environ.get("BG_REMOVE_PROFILE", "free")
BG_REMOVE_MODES = {"standard", "stamp"}
if BG_REMOVE_PROFILE == "full":
    BG_REMOVE_MODES |= {"fine", "anime"}
BG_REMOVE_LIMIT_MIB = int(os.environ.get("BG_REMOVE_RSS_LIMIT_MIB", "400"))
BG_REMOVE_TIMEOUT = 180
MAX_IMAGE_SIZE = 12 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
WORKER = Path(__file__).with_name("bg_worker.py")

core_app = FastAPI(title="HN Tools Processing API")


@core_app.get("/")
def root():
    return {"status": "ok", "service": "hn-tools-processing-api"}


@core_app.get("/health")
def health():
    return {
        "status": "ok",
        "spreadsheet_to_pdf": bool(LIBREOFFICE_BINARY),
        "spreadsheet_engine": SPREADSHEET_ENGINE_VERSION,
        "background_engine": "u2netp-worker-v1",
        "background_modes": sorted(BG_REMOVE_MODES),
    }


@core_app.post("/api/spreadsheet-to-pdf")
async def spreadsheet_to_pdf(file: UploadFile = File(...)):
    original_name = Path(file.filename or "spreadsheet.xlsx").name
    suffix = Path(original_name).suffix.lower()

    if suffix not in ALLOWED_SPREADSHEET_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="仅支持 XLSX、XLS、XLSM、ODS 和 CSV 表格文件。",
        )

    if not LIBREOFFICE_BINARY:
        await file.close()
        raise HTTPException(status_code=503, detail="转换服务缺少 LibreOffice，请联系管理员。")
    if HEAVY_TASK_LOCK.locked():
        await file.close()
        raise HTTPException(status_code=429, detail="文件处理服务正在处理其他任务，请稍后重试。")

    async with HEAVY_TASK_LOCK:
        try:
            content = await file.read(MAX_SPREADSHEET_SIZE + 1)
        finally:
            await file.close()
        if not content:
            raise HTTPException(status_code=400, detail="上传的表格文件为空。")
        if len(content) > MAX_SPREADSHEET_SIZE:
            raise HTTPException(status_code=413, detail="表格文件不能超过 20MB。")
        try:
            output = await asyncio.to_thread(_convert_spreadsheet_to_pdf, content, suffix)
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(status_code=504, detail="表格转换超时，请稍后重试。") from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail="转换失败，请确认文件可以在 Excel 或 WPS 中正常打开。") from exc
        finally:
            gc.collect()

    download_name = f"{Path(original_name).stem}.pdf"
    encoded_name = quote(download_name)
    return Response(
        content=output,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                'attachment; filename="spreadsheet.pdf"; '
                f"filename*=UTF-8''{encoded_name}"
            ),
            "Cache-Control": "no-store",
        },
    )


def _convert_spreadsheet_to_pdf(content: bytes, suffix: str) -> bytes:
    with tempfile.TemporaryDirectory(prefix="hn-sheetpdf-") as temp_dir:
        temp_path = Path(temp_dir)
        input_path = temp_path / f"input{suffix}"
        output_dir = temp_path / "output"
        profile_dir = temp_path / "libreoffice-profile"
        output_dir.mkdir()
        profile_dir.mkdir()
        input_path.write_bytes(content)

        command = [
            LIBREOFFICE_BINARY,
            "--headless",
            "--invisible",
            "--nologo",
            "--nodefault",
            "--nolockcheck",
            "--nofirststartwizard",
            f"-env:UserInstallation={profile_dir.as_uri()}",
            "--convert-to",
            "pdf:calc_pdf_Export",
            "--outdir",
            str(output_dir),
            str(input_path),
        ]
        conversion_env = os.environ.copy()
        conversion_env.update(
            {
                "HOME": str(temp_path),
                "TMPDIR": str(temp_path),
                "SAL_DISABLE_JAVA": "1",
                "SAL_USE_VCLPLUGIN": "gen",
            }
        )
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=150,
            check=False,
            env=conversion_env,
        )

        pdf_files = sorted(output_dir.glob("*.pdf"))
        if result.returncode != 0 or not pdf_files:
            raise RuntimeError(
                "LibreOffice conversion failed: "
                + (result.stderr.strip() or result.stdout.strip() or "unknown error")
            )

        return pdf_files[0].read_bytes()


def _rss_mib(pid: int) -> float:
    # Linux/Render. A missing process can be a worker that has just exited.
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        pass
    return 0


async def _run_background_worker(input_path, output_path, mode, stamp_color, stamp_strength):
    env = os.environ.copy()
    env.update({"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                "NUMEXPR_NUM_THREADS": "1", "MALLOC_ARENA_MAX": "2"})
    proc = await asyncio.create_subprocess_exec(
        sys.executable, str(WORKER), "--input", str(input_path), "--output", str(output_path),
        "--mode", mode, "--stamp-color", stamp_color, "--stamp-strength", str(stamp_strength),
        env=env,
    )
    waiter = asyncio.create_task(proc.wait())
    deadline = time.monotonic() + BG_REMOVE_TIMEOUT
    peak = 0.0
    try:
        while not waiter.done():
            rss = _rss_mib(os.getpid()) + _rss_mib(proc.pid)
            peak = max(peak, rss)
            if rss > BG_REMOVE_LIMIT_MIB:
                raise HTTPException(status_code=503, detail="图片处理超出免费实例安全内存限制，请缩小图片后重试。")
            if time.monotonic() >= deadline:
                raise HTTPException(status_code=504, detail="图片处理超时，请稍后重试。")
            await asyncio.wait({waiter}, timeout=0.025)
        code = waiter.result()
        if code == 2:
            raise HTTPException(status_code=400, detail="无法识别图片文件。")
        if code == 3:
            raise HTTPException(status_code=413, detail="免费版图片最长边不能超过 2048 像素，请缩小后重试。")
        if code == 4:
            raise HTTPException(status_code=503, detail="该模式需要独立高内存服务，请选择标准模式。")
        if code != 0 or not output_path.is_file():
            raise HTTPException(status_code=503, detail="图片处理未完成，请稍后重试或使用标准模式。")
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await waiter
        print(f"bg-worker mode={mode} peak_parent_child_rss_mib={peak:.1f} exit={proc.returncode}", flush=True)


@core_app.get("/api/warmup")
def warmup(mode: str = "standard"):
    # Old frontend clients may call this URL. It must never load a model.
    if mode not in {"standard", "stamp", "fine", "anime"}:
        raise HTTPException(status_code=400, detail="不支持的抠图模式。")
    return {"status": "deferred", "mode": mode, "available": mode in BG_REMOVE_MODES}


@core_app.post("/api/remove-background")
async def remove_background(
    file: UploadFile = File(...), mode: str = Form("standard"),
    stamp_color: str = Form("auto"), stamp_strength: int = Form(58),
):
    if mode not in {"standard", "stamp", "fine", "anime"}:
        await file.close()
        raise HTTPException(status_code=400, detail="不支持的抠图模式。")
    if mode not in BG_REMOVE_MODES:
        await file.close()
        raise HTTPException(status_code=503, detail="精细边缘及插画海报需独立高内存服务；免费实例请使用标准模式。")
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        await file.close()
        raise HTTPException(status_code=400, detail="仅支持 PNG、JPG、JPEG 和 WEBP 图片。")
    if stamp_color not in {"auto", "red", "blue", "black"}:
        await file.close()
        raise HTTPException(status_code=400, detail="不支持的印章颜色。")
    if HEAVY_TASK_LOCK.locked():
        await file.close()
        raise HTTPException(status_code=429, detail="文件处理服务正在处理其他任务，请稍后重试。")
    async with HEAVY_TASK_LOCK:
        with tempfile.TemporaryDirectory(prefix="hn-bg-worker-") as temp_dir:
            input_path = Path(temp_dir) / "input"
            output_path = Path(temp_dir) / "output.png"
            size = 0
            try:
                with input_path.open("wb") as target:
                    while chunk := await file.read(64 * 1024):
                        size += len(chunk)
                        if size > MAX_IMAGE_SIZE:
                            raise HTTPException(status_code=413, detail="图片不能超过 12MB。")
                        target.write(chunk)
            finally:
                await file.close()
            if not size:
                raise HTTPException(status_code=400, detail="上传的图片为空。")
            await _run_background_worker(input_path, output_path, mode, stamp_color, stamp_strength)
            if output_path.stat().st_size > 20 * 1024 * 1024:
                raise HTTPException(status_code=503, detail="输出图片过大，请缩小图片后重试。")
            return Response(content=output_path.read_bytes(), media_type="image/png",
                            headers={"Content-Disposition": 'attachment; filename="bg-removed.png"',
                                     "Cache-Control": "no-store"})


app = CORSMiddleware(
    core_app,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
