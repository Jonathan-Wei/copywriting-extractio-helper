"""
Media Processor API - FastAPI 服务

特性:
- 模型预加载（启动时加载，避免每次请求加载）
- 支持本地/远程 ASR 模式
- 异步处理
"""
import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import click
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from loguru import logger

# 添加项目根目录
import sys
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.config import settings
from src.media_processor import MediaProcessor
from src.unified_asr import UnifiedASRClient, ASRMode, get_unified_asr_client
from src.models import OutputFormat


# 全局变量
app_state = {
    "local_asr_client": None,
    "remote_asr_client": None,
    "media_processor": None,
    "model_loaded": False,
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    logger.info("🚀 启动 Media Processor API 服务...")

    # 初始化媒体处理器
    app_state["media_processor"] = MediaProcessor()

    # 根据配置预加载模型
    asr_mode = settings.asr_mode.lower()

    if asr_mode == "local":
        logger.info(f"📦 预加载本地 ASR 模型: {settings.local_asr_model}")
        app_state["local_asr_client"] = get_unified_asr_client(mode=ASRMode.LOCAL)
        # 预热模型
        await app_state["local_asr_client"].health_check()
        logger.info("✅ 本地模型预加载完成")
    else:
        logger.info("🔗 配置为远程 ASR 模式")
        app_state["remote_asr_client"] = get_unified_asr_client(mode=ASRMode.REMOTE)

    app_state["model_loaded"] = True
    logger.info("✅ 服务启动完成")

    yield

    # 清理
    logger.info("🛑 关闭服务...")
    if app_state["local_asr_client"]:
        await app_state["local_asr_client"].close()
    if app_state["remote_asr_client"]:
        await app_state["remote_asr_client"].close()


app = FastAPI(
    title="Media Processor API",
    description="音视频下载与 ASR 转写服务",
    version="1.0.0",
    lifespan=lifespan,
)


def get_asr_client(mode: str = None):
    """获取 ASR 客户端"""
    mode = mode or settings.asr_mode

    if mode.lower() == "local":
        if app_state["local_asr_client"] is None:
            app_state["local_asr_client"] = get_unified_asr_client(mode=ASRMode.LOCAL)
        return app_state["local_asr_client"]
    else:
        if app_state["remote_asr_client"] is None:
            app_state["remote_asr_client"] = get_unified_asr_client(mode=ASRMode.REMOTE)
        return app_state["remote_asr_client"]


@app.get("/")
async def root():
    """健康检查"""
    return {
        "status": "ok",
        "service": "Media Processor API",
        "model_loaded": app_state["model_loaded"],
        "asr_mode": settings.asr_mode,
    }


@app.get("/health")
async def health():
    """健康检查"""
    asr_client = get_asr_client()
    asr_healthy = await asr_client.health_check()

    return {
        "status": "healthy" if asr_healthy else "degraded",
        "asr_mode": settings.asr_mode,
        "asr_available": asr_healthy,
    }


@app.post("/asr")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str = Form(default=settings.asr_language),
    mode: str = Form(default=None),
):
    """
    ASR 转写接口

    上传音频文件进行转写，返回纯文本

    - **file**: 音频文件 (wav/mp3)
    - **language**: 语言，默认 auto
    - **mode**: ASR 模式 (local/remote)，可选
    """
    temp_dir = settings.temp_path
    temp_dir.mkdir(parents=True, exist_ok=True)

    file_id = str(uuid.uuid4())
    file_ext = Path(file.filename).suffix or ".wav"
    temp_path = temp_dir / f"{file_id}{file_ext}"

    try:
        content = await file.read()
        with open(temp_path, "wb") as f:
            f.write(content)

        asr_client = get_asr_client(mode)
        logger.info(f"开始转写: {file.filename}")
        result = await asr_client.transcribe(
            audio_path=str(temp_path),
            language=language,
            task_id=file_id,
        )

        return JSONResponse({"text": result.text})

    except Exception as e:
        logger.error(f"转写失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if temp_path.exists():
            temp_path.unlink()


@app.post("/process")
async def process_url(
    url: str = Form(...),
    language: str = Form(default=settings.asr_language),
    quality: str = Form(default=settings.default_video_quality),
    mode: str = Form(default=None),
    save_media: bool = Form(default=False),
):
    """
    处理 URL 接口

    下载视频并转写，返回纯文本

    - **url**: 视频 URL
    - **language**: 语言，默认 auto
    - **quality**: 视频质量，默认 480p (best/1080p/720p/480p)
    - **mode**: ASR 模式 (local/remote)
    - **save_media**: 是否保存视频文件
    """
    try:
        media_processor = app_state["media_processor"]

        logger.info(f"下载视频: {url}")
        video_path, media_info = await media_processor.download_video(
            url,
            quality=quality,
        )

        logger.info("提取音频...")
        audio_path = await media_processor.extract_audio(video_path)

        asr_client = get_asr_client(mode)
        logger.info("开始转写...")
        result = await asr_client.transcribe(
            audio_path=audio_path,
            language=language,
            task_id=str(uuid.uuid4()),
        )

        if not save_media and video_path:
            Path(video_path).unlink()
        if audio_path:
            Path(audio_path).unlink()

        return JSONResponse({"text": result.text})

    except Exception as e:
        logger.error(f"处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/switch-mode")
async def switch_mode(mode: str = Form(...)):
    """
    切换 ASR 模式

    - **mode**: local 或 remote
    """
    mode = mode.lower()
    if mode not in ["local", "remote"]:
        raise HTTPException(status_code=400, detail="mode must be 'local' or 'remote'")

    old_mode = settings.asr_mode
    settings.asr_mode = mode

    logger.info(f"切换 ASR 模式: {old_mode} -> {mode}")

    return {
        "success": True,
        "old_mode": old_mode,
        "new_mode": mode,
    }


@app.post("/transcribe/audio")
async def transcribe_audio_file(
    file: UploadFile = File(...),
    language: str = Form(default=settings.asr_language),
    mode: str = Form(default=None),
):
    """
    上传音频文件转写，返回纯文本

    - **file**: 音频文件 (wav/mp3/m4a/flac)
    - **language**: 语言，默认 auto
    - **mode**: ASR 模式 (local/remote)
    """
    temp_dir = settings.temp_path
    temp_dir.mkdir(parents=True, exist_ok=True)

    file_id = str(uuid.uuid4())
    file_ext = Path(file.filename).suffix or ".wav"
    temp_path = temp_dir / f"{file_id}{file_ext}"

    try:
        content = await file.read()
        with open(temp_path, "wb") as f:
            f.write(content)

        logger.info(f"音频转写: {file.filename}")
        asr_client = get_asr_client(mode)
        result = await asr_client.transcribe(
            audio_path=str(temp_path),
            language=language,
            task_id=file_id,
        )

        return JSONResponse({"text": result.text})

    except Exception as e:
        logger.error(f"音频转写失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if temp_path.exists():
            temp_path.unlink()


@app.post("/transcribe/video")
async def transcribe_video_file(
    file: UploadFile = File(...),
    language: str = Form(default=settings.asr_language),
    mode: str = Form(default=None),
):
    """
    上传视频文件转写，返回纯文本

    从视频中提取音频并转写

    - **file**: 视频文件 (mp4/avi/mkv/mov)
    - **language**: 语言，默认 auto
    - **mode**: ASR 模式 (local/remote)
    """
    temp_dir = settings.temp_path
    temp_dir.mkdir(parents=True, exist_ok=True)

    file_id = str(uuid.uuid4())
    file_ext = Path(file.filename).suffix or ".mp4"
    video_path = temp_dir / f"{file_id}{file_ext}"

    try:
        content = await file.read()
        with open(video_path, "wb") as f:
            f.write(content)

        logger.info(f"视频转写: {file.filename}")
        media_processor = app_state["media_processor"]
        asr_client = get_asr_client(mode)

        logger.info("提取音频...")
        audio_path = await media_processor.extract_audio(str(video_path))

        result = await asr_client.transcribe(
            audio_path=audio_path,
            language=language,
            task_id=file_id,
        )

        return JSONResponse({"text": result.text})

    except Exception as e:
        logger.error(f"视频转写失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if video_path.exists():
            video_path.unlink()
        audio_file = temp_dir / f"{file_id}.wav"
        if audio_file.exists():
            audio_file.unlink()


# CLI 命令
@click.group()
def cli():
    """Media Processor API 服务"""
    pass


@cli.command()
@click.option("--host", default="0.0.0.0", help="服务地址")
@click.option("--port", default=8000, help="服务端口")
@click.option("--reload", is_flag=True, help="开发模式热重载")
def serve(host: str, port: int, reload: bool):
    """启动 API 服务"""
    uvicorn.run(
        "api_server:app",
        host=host,
        port=port,
        reload=reload,
    )


if __name__ == "__main__":
    cli()
