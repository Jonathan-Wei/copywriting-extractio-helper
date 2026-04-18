# =============================================================================
# Media Processor - Docker 构建文件
# 支持 CPU 和 GPU 模式
# =============================================================================

# -----------------------------------------------------------------------------
# 阶段 1: 构建阶段
# -----------------------------------------------------------------------------
FROM python:3.10-slim AS builder

WORKDIR /app

# 安装构建依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    ffmpeg \
    git \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装 Python 依赖 (CPU 模式)
RUN pip install --no-cache-dir --user -r requirements.txt

# 安装 FunASR 特定依赖
RUN pip install --no-cache-dir --user FunASR

# 复制源代码
COPY . .

# -----------------------------------------------------------------------------
# 阶段 2: 运行阶段 (CPU)
# -----------------------------------------------------------------------------
FROM python:3.10-slim AS runtime

LABEL maintainer="Media Processor Team"
LABEL description="Media Processor - Audio/Video ASR Service"

WORKDIR /app

# 安装运行时依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# 从构建阶段复制 Python 包
COPY --from=builder /root/.local /root/.local
COPY --from=builder /app /app

# 设置环境变量
ENV PATH=/root/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # FunASR 模型缓存目录
    MODELSCOPE_CACHE=/app/models \
    HF_HOME=/app/models \
    TRANSFORMERS_CACHE=/app/models \
    # 工作目录
    APP_HOME=/app

# 创建必要的目录
RUN mkdir -p /app/downloads /app/temp /app/models /app/logs

# 暴露端口
EXPOSE 8000

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# 启动命令
CMD ["python", "-m", "uvicorn", "api_server:app", "--host", "0.0.0.0", "--port", "8000"]


# -----------------------------------------------------------------------------
# 阶段 2: GPU 运行阶段 (可选)
# 使用: docker build --target gpu-runtime -t media-processor:gpu .
# -----------------------------------------------------------------------------
FROM nvidia/cuda:12.1.0-runtime-ubuntu22.04 AS gpu-runtime

LABEL maintainer="Media Processor Team"
LABEL description="Media Processor - Audio/Video ASR Service (GPU)"

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MODELSCOPE_CACHE=/app/models \
    HF_HOME=/app/models \
    TRANSFORMERS_CACHE=/app/models \
    APP_HOME=/app \
    CUDA_VISIBLE_DEVICES=all

WORKDIR /app

# 安装 Python 和依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.10 \
    python3.10-dev \
    python3-pip \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装 Python 依赖
RUN pip install --no-cache-dir -r requirements.txt

# 安装 FunASR 和 PyTorch GPU 版本
RUN pip install --no-cache-dir FunASR torch torchaudio --index-url https://download.pytorch.org/whl/cu121

# 复制源代码
COPY . .

# 创建必要的目录
RUN mkdir -p /app/downloads /app/temp /app/models /app/logs

# 暴露端口
EXPOSE 8000

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=120s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# 启动命令
CMD ["python", "-m", "uvicorn", "api_server:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
