"""
FastAPI 服务入口
"""
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
import uvicorn

from src.processor import processor
from src.models import TaskType, TaskStatus

app = FastAPI(
    title="Media Processor API",
    description="音视频下载与ASR转写一体化服务",
    version="1.0.0",
)


# ============ 请求/响应模型 ============

class DownloadRequest(BaseModel):
    url: str
    quality: str = "480p"


class TranscribeRequest(BaseModel):
    source: str
    language: str = "auto"
    quality: str = "480p"


class ProcessRequest(BaseModel):
    url: str
    language: str = "auto"
    quality: str = "480p"
    save_media: bool = False


# ============ 健康检查 ============

@app.get("/")
async def root():
    return {"message": "Media Processor API", "version": "1.0.0"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


# ============ 核心接口 ============

@app.post("/download")
async def download_video(request: DownloadRequest):
    """下载视频，返回文件路径"""
    task = await processor.download(
        source=request.url,
        quality=request.quality,
    )
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=500, detail=task.error_message or "下载失败")
    return {"path": task.downloaded_path}


@app.post("/transcribe")
async def transcribe(request: TranscribeRequest):
    """转写音视频，返回纯文本"""
    task = await processor.transcribe(
        source=request.source,
        language=request.language,
        quality=request.quality,
    )
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=500, detail=task.error_message or "转写失败")
    return {"text": task.transcript_result.text}


@app.post("/process")
async def process(request: ProcessRequest):
    """下载视频 + 转写，返回纯文本"""
    task = await processor.process(
        source=request.url,
        language=request.language,
        quality=request.quality,
        save_media=request.save_media,
    )
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=500, detail=task.error_message or "处理失败")
    return {"text": task.transcript_result.text}


@app.post("/upload/transcribe")
async def upload_transcribe(
    file: UploadFile = File(...),
    language: str = "auto",
):
    """上传文件并转写，返回纯文本"""
    temp_dir = Path("./temp")
    temp_dir.mkdir(exist_ok=True)

    file_path = temp_dir / file.filename
    with open(file_path, "wb") as f:
        f.write(await file.read())

    try:
        task = await processor.transcribe(
            source=str(file_path),
            language=language,
            quality="best",
        )
        if task.status != TaskStatus.COMPLETED:
            raise HTTPException(status_code=500, detail=task.error_message or "转写失败")
        return {"text": task.transcript_result.text}
    finally:
        file_path.unlink(missing_ok=True)


# ============ 任务管理（内部用）============

@app.get("/tasks/{task_id}", response_model=dict)
async def get_task(task_id: str):
    """查询任务状态"""
    task = processor.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": task.task_id,
        "status": task.status.value,
        "progress": task.progress,
        "message": task.message,
    }


@app.get("/tasks/{task_id}/result")
async def get_task_result(task_id: str):
    """获取任务转写结果，返回纯文本"""
    task = processor.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Task not completed")
    if not task.transcript_result:
        raise HTTPException(status_code=404, detail="Result not found")
    return {"text": task.transcript_result.text}


@app.get("/tasks")
async def list_tasks():
    """列出所有任务"""
    tasks = processor.list_tasks()
    return {
        "tasks": [
            {
                "task_id": t.task_id,
                "type": t.task_type.value,
                "status": t.status.value,
                "progress": t.progress,
            }
            for t in tasks.values()
        ]
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
