"""
统一处理服务 - 整合视频下载和ASR转写
"""
import asyncio
import json
import os
import uuid
from pathlib import Path
from typing import Optional, Dict, Any, Callable, Union

from loguru import logger

from .config import settings
from .models import (
    ProcessTask,
    TaskType,
    TaskStatus,
    OutputFormat,
    TranscriptResult,
)
from .asr_client import ASRError
from .unified_asr import UnifiedASRClient, ASRMode, create_asr_client
from .media_processor import media_processor


class UnifiedProcessor:
    """
    统一内容处理服务

    支持:
    - 视频下载
    - ASR转写
    - 一体化处理 (下载 + 转写)
    - 本地/远程 ASR 模式切换
    """

    def __init__(self, asr_mode: Optional[str] = None):
        self.media_processor = media_processor
        self._tasks: Dict[str, ProcessTask] = {}

        # 初始化 ASR 客户端
        mode = asr_mode or settings.asr_mode
        self._asr_mode = mode.lower()
        self._asr_client: Optional[UnifiedASRClient] = None
        self._init_asr_client()

    def _init_asr_client(self):
        """初始化 ASR 客户端"""
        mode = ASRMode.REMOTE if self._asr_mode == "remote" else ASRMode.LOCAL
        self._asr_client = UnifiedASRClient(mode=mode)

    @property
    def asr_mode(self) -> str:
        """当前 ASR 模式"""
        return self._asr_mode

    def set_asr_mode(self, mode: str):
        """
        设置 ASR 模式

        Args:
            mode: "local" 或 "remote"
        """
        mode = mode.lower()
        if mode == self._asr_mode:
            return

        logger.info(f"切换 ASR 模式: {self._asr_mode} -> {mode}")
        self._asr_mode = mode

        # 切换模式
        if self._asr_client:
            asyncio.create_task(self._asr_client.close())

        asr_mode = ASRMode.REMOTE if mode == "remote" else ASRMode.LOCAL
        self._asr_client = UnifiedASRClient(mode=asr_mode)

    def _create_task(
        self,
        source: str,
        task_type: TaskType = TaskType.UNIFIED,
        output_format: OutputFormat = OutputFormat.JSON,
        language: str = "zh",
        quality: str = "best",
        save_media: bool = False,
    ) -> ProcessTask:
        """创建处理任务"""
        task_id = f"task_{uuid.uuid4().hex[:8]}"
        task = ProcessTask(
            task_id=task_id,
            task_type=task_type,
            source=source,
            output_format=output_format,
        )
        self._tasks[task_id] = task
        return task

    async def download(
        self,
        source: str,
        quality: str = "best",
        progress_callback: Optional[Callable] = None,
    ) -> ProcessTask:
        """
        仅下载视频

        Args:
            source: 视频URL
            quality: 视频质量
            progress_callback: 进度回调

        Returns:
            ProcessTask: 处理任务
        """
        task = self._create_task(source, TaskType.DOWNLOAD)

        try:
            task.status = TaskStatus.DOWNLOADING
            task.message = "正在下载视频..."

            if progress_callback:
                progress_callback({"task_id": task.task_id, "status": "downloading", "progress": 0})

            video_path, media_info = await self.media_processor.download_video(
                source,
                quality=quality,
                progress_callback=progress_callback,
            )

            task.status = TaskStatus.COMPLETED
            task.message = "下载完成"
            task.progress = 100.0
            task.downloaded_path = video_path
            task.media_info = media_info

            logger.success(f"下载完成: {task.task_id}")

        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            logger.error(f"下载失败: {e}")

        return task

    async def transcribe(
        self,
        source: str,
        language: str = "zh",
        quality: str = "best",
        progress_callback: Optional[Callable] = None,
    ) -> ProcessTask:
        """
        仅转写音频

        Args:
            source: 音频/视频文件路径或URL
            language: 语言
            quality: 视频质量（如果输入是URL）
            progress_callback: 进度回调

        Returns:
            ProcessTask: 处理任务
        """
        task = self._create_task(source, TaskType.TRANSCRIBE)

        try:
            task.status = TaskStatus.PROCESSING
            task.message = "正在处理媒体..."

            if progress_callback:
                progress_callback({"task_id": task.task_id, "status": "processing", "progress": 10})

            # 检测媒体类型并转换为音频
            audio_path, media_info = await self.media_processor.process_to_audio(
                source, quality=quality
            )
            task.audio_path = audio_path
            task.media_info = media_info

            if progress_callback:
                progress_callback({"task_id": task.task_id, "status": "transcribing", "progress": 50})

            # ASR 转写
            task.status = TaskStatus.TRANSCRIBING
            task.message = "正在进行ASR转写..."

            transcript_result = await self._asr_client.transcribe(
                audio_path,
                language=language,
                task_id=task.task_id,
            )
            task.transcript_result = transcript_result

            if progress_callback:
                progress_callback({"task_id": task.task_id, "status": "completed", "progress": 100})

            task.status = TaskStatus.COMPLETED
            task.message = "转写完成"
            task.progress = 100.0

            logger.success(f"转写完成: {task.task_id}")

        except ASRError as e:
            task.status = TaskStatus.FAILED
            task.error_message = f"ASR错误: {e}"
            logger.error(f"ASR转写失败: {e}")

        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            logger.error(f"转写失败: {e}")

        finally:
            # 清理临时音频文件
            if task.audio_path and not task.downloaded_path:
                self.media_processor.cleanup(task.audio_path)

        return task

    async def process(
        self,
        source: str,
        language: str = "zh",
        output_format: OutputFormat = OutputFormat.JSON,
        quality: str = "best",
        save_media: bool = False,
        progress_callback: Optional[Callable] = None,
    ) -> ProcessTask:
        """
        统一处理：下载 + 转写

        Args:
            source: 视频URL或本地文件
            language: 语言
            output_format: 输出格式
            quality: 视频质量
            save_media: 是否保存下载的视频
            progress_callback: 进度回调

        Returns:
            ProcessTask: 处理任务
        """
        task = self._create_task(
            source,
            TaskType.UNIFIED,
            output_format,
            language,
            quality,
            save_media,
        )

        try:
            # 阶段1: 下载视频
            task.status = TaskStatus.DOWNLOADING
            task.message = "正在下载视频..."

            if progress_callback:
                progress_callback({
                    "task_id": task.task_id,
                    "status": "downloading",
                    "progress": 0,
                })

            video_path, media_info = await self.media_processor.download_video(
                source,
                quality=quality,
                progress_callback=lambda p: progress_callback and progress_callback({
                    "task_id": task.task_id,
                    "status": "downloading",
                    "progress": p.get("progress", 0) * 0.4,  # 下载占40%
                }),
            )

            task.downloaded_path = video_path
            task.media_info = media_info

            if progress_callback:
                progress_callback({
                    "task_id": task.task_id,
                    "status": "downloading",
                    "progress": 40,
                })

            # 阶段2: 提取音频
            task.status = TaskStatus.PROCESSING
            task.message = "正在提取音频..."

            audio_path = await self.media_processor.extract_audio(video_path)
            task.audio_path = audio_path

            if not save_media:
                # 删除视频文件
                os.unlink(video_path)
                task.downloaded_path = None

            if progress_callback:
                progress_callback({
                    "task_id": task.task_id,
                    "status": "processing",
                    "progress": 50,
                })

            # 阶段3: ASR 转写
            task.status = TaskStatus.TRANSCRIBING
            task.message = "正在进行ASR转写..."

            transcript_result = await self._asr_client.transcribe(
                audio_path,
                language=language,
                task_id=task.task_id,
            )
            task.transcript_result = transcript_result

            if progress_callback:
                progress_callback({
                    "task_id": task.task_id,
                    "status": "transcribing",
                    "progress": 90,
                })

            # 阶段4: 保存结果
            task.status = TaskStatus.COMPLETED
            task.message = "处理完成"
            task.progress = 100.0

            # 保存转写结果
            await self._save_result(task)

            if progress_callback:
                progress_callback({
                    "task_id": task.task_id,
                    "status": "completed",
                    "progress": 100,
                })

            logger.success(f"统一处理完成: {task.task_id}")

        except ASRError as e:
            task.status = TaskStatus.FAILED
            task.error_message = f"ASR错误: {e}"
            logger.error(f"处理失败: {e}")

        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            logger.error(f"处理失败: {e}")

        finally:
            # 清理临时音频文件
            if task.audio_path:
                self.media_processor.cleanup(task.audio_path)

        return task

    async def _save_result(self, task: ProcessTask):
        """保存转写结果"""
        if not task.transcript_result:
            return

        result = task.transcript_result
        output_dir = settings.download_path / task.task_id
        output_dir.mkdir(parents=True, exist_ok=True)

        if task.output_format == OutputFormat.JSON:
            output_path = output_dir / "transcript.json"
            data = {
                "task_id": task.task_id,
                "source": task.source,
                "text": result.text,
                "language": result.language,
                "duration": result.duration,
                "segments": [
                    {
                        "start": seg.start,
                        "end": seg.end,
                        "text": seg.text,
                        "confidence": seg.confidence,
                    }
                    for seg in result.segments
                ],
            }
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

        elif task.output_format == OutputFormat.TEXT:
            output_path = output_dir / "transcript.txt"
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result.text)

        elif task.output_format == OutputFormat.SRT:
            output_path = output_dir / "transcript.srt"
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result.to_srt())

        elif task.output_format == OutputFormat.VTT:
            output_path = output_dir / "transcript.vtt"
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result.to_vtt())

        task.output_path = str(output_path)
        logger.info(f"结果已保存: {output_path}")

    def get_task(self, task_id: str) -> Optional[ProcessTask]:
        """获取任务"""
        return self._tasks.get(task_id)

    def list_tasks(self) -> Dict[str, ProcessTask]:
        """列出所有任务"""
        return self._tasks.copy()


# 全局实例
processor = UnifiedProcessor()
