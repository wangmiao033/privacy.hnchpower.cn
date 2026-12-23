FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV LANG=C.UTF-8
ENV LC_ALL=C.UTF-8
# 限制 BLAS / OpenMP 线程数，降低 onnxruntime / rembg 在小规格实例上的瞬时内存峰值
ENV OMP_NUM_THREADS=1
ENV OPENBLAS_NUM_THREADS=1
ENV MKL_NUM_THREADS=1
ENV NUMEXPR_NUM_THREADS=1
ENV MALLOC_ARENA_MAX=2
# LibreOffice 无界面转换不启用 Java，减少启动时内存占用
ENV SAL_DISABLE_JAVA=1
ENV SAL_USE_VCLPLUGIN=gen

WORKDIR /app

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    libgl1 \
    libreoffice-core-nogui \
    libreoffice-calc-nogui \
    fonts-noto-cjk \
    fonts-liberation2 \
    fonts-crosextra-carlito \
    fonts-crosextra-caladea \
    fontconfig \
  && fc-cache -f \
  && rm -rf /var/lib/apt/lists/*

ARG BG_REMOVE_FULL=false
COPY requirements.txt requirements-full.txt ./
RUN if [ "$BG_REMOVE_FULL" = true ]; then pip install --no-cache-dir -r requirements-full.txt; else pip install --no-cache-dir -r requirements.txt; fi

COPY . .
# 构建时下载并校验轻量模型；运行时不再加载大模型预热。
RUN python bg_worker.py --prepare-model

# 不在镜像里写死 PORT，交给 Render / Railway 等注入；默认 8000 便于本地 docker run -p 8000:8000
EXPOSE 8000

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
