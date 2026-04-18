"""
本地 ASR 客户端 - 使用 FunASR 本地模型

支持:
- SenseVoiceSmall (推荐)
- Paraformer 系列
- Whisper 系列
"""
import asyncio
import os
import subprocess
from pathlib import Path
from typing import Optional, Any

from loguru import logger

from .config import settings
from .models import TranscriptResult, TranscriptSegment


class LocalASRClient:
    """
    本地 ASR 客户端 - FunASR 版本

    直接调用本地 FunASR 模型，无需网络请求
    支持 SenseVoice、Paraformer 等模型
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        device: Optional[str] = None,
        model_dir: Optional[str] = None,
    ):
        """
        初始化本地 ASR 客户端

        Args:
            model_name: 模型名称 (e.g., "iic/SenseVoiceSmall")
            device: 设备 "cuda:0" / "cuda:1" / "cpu"
            model_dir: 模型本地缓存目录
        """
        self.model_name = model_name or settings.local_asr_model
        self.device = device or settings.local_asr_device
        self.model_dir = model_dir or settings.local_asr_model_dir
        self._model: Optional[Any] = None
        self._model_lock = asyncio.Lock()

    async def _ensure_model(self):
        """确保模型已加载（懒加载）"""
        if self._model is not None:
            return self._model

        async with self._model_lock:
            # 双重检查
            if self._model is not None:
                return self._model

            logger.info(f"加载本地 ASR 模型: {self.model_name}")
            logger.info(f"设备: {self.device}")
            logger.info(f"模型目录: {self.model_dir or '默认'}")

            # 在线程池中加载模型（避免阻塞事件循环）
            loop = asyncio.get_event_loop()
            self._model = await loop.run_in_executor(None, self._load_model)
            logger.success(f"模型加载完成: {self.model_name}")
            return self._model

    def _load_model(self):
        """同步加载模型"""
        from funasr import AutoModel

        model_kwargs = {
            "model": self.model_name,
            "device": self.device,
        }

        # 如果有自定义模型目录
        if self.model_dir:
            model_kwargs["model_path"] = self.model_dir

        # SenseVoice 特殊配置
        if "SenseVoice" in self.model_name:
            model_kwargs["vad_model"] = "fsmn-vad"
            model_kwargs["vad_kwargs"] = {"max_single_segment_time": 30000}

        return AutoModel(**model_kwargs)

    async def transcribe(
        self,
        audio_path: str,
        language: str = "auto",
        task_id: str = "",
    ) -> TranscriptResult:
        """
        异步转写音频文件 (本地模型)

        Args:
            audio_path: 音频文件路径 (wav/mp3, 16KHz)
            language: 语言代码 (auto, zh, en, yue, ja, ko, nospeech)
            task_id: 任务ID

        Returns:
            TranscriptResult: 转写结果

        Raises:
            LocalASRError: 模型加载或转写失败
        """
        import subprocess

        logger.info(f"开始本地 ASR 转写: {audio_path}")

        # 获取音频总时长
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", audio_path],
            capture_output=True, text=True
        )
        total_duration = float(result.stdout.strip()) if result.returncode == 0 else 0
        logger.info(f"音频总时长: {total_duration:.1f}秒")

        # 确保模型已加载
        model = await self._ensure_model()

        # 在线程池中执行推理
        loop = asyncio.get_event_loop()
        raw_result = await loop.run_in_executor(
            None,
            self._run_inference,
            model,
            audio_path,
            language,
        )

        # 解析结果
        return self._parse_result(raw_result, task_id, total_duration)

    def _run_inference(
        self,
        model: Any,
        audio_path: str,
        language: str,
    ) -> list:
        """
        执行推理（同步）

        基于 SenseVoice 的调用方式
        """
        from funasr.utils.postprocess_utils import rich_transcription_postprocess

        # 构建参数
        kwargs = {
            "input": audio_path,
            "cache": {},
            "language": language,
            "use_itn": True,  # 使用 ITN（逆文本正则化）
            "batch_size_s": 60,
            "merge_vad": True,
            "merge_length_s": 15,
        }

        # Paraformer 模型特殊参数
        if hasattr(model, "model") and "paraformer" in str(type(model.model)).lower():
            # Paraformer 模型不支持某些参数
            kwargs.pop("merge_vad", None)
            kwargs.pop("merge_length_s", None)

        try:
            result = model.generate(**kwargs)
            return result
        except Exception as e:
            logger.error(f"推理失败: {e}")
            raise LocalASRError(f"本地 ASR 推理失败: {e}")

    def _parse_result(
        self,
        raw_result: list,
        task_id: str,
        duration: float,
    ) -> TranscriptResult:
        """
        解析 FunASR 原始输出

        格式: [{"text": "...", "timestamp": [[start, end], ...]}]
        """
        from funasr.utils.postprocess_utils import rich_transcription_postprocess

        if not raw_result:
            return TranscriptResult(
                text="",
                segments=[],
                language="auto",
                duration=duration,
                task_id=task_id,
            )

        # 解析第一个结果
        item = raw_result[0]

        # 原始文本（可能包含时间戳）
        raw_text = item.get("text", "") if isinstance(item, dict) else str(item)

        # 使用 rich_transcription_postprocess 后处理
        text = rich_transcription_postprocess(raw_text)

        # 尝试解析时间戳
        segments = []
        timestamps = item.get("timestamp", []) if isinstance(item, dict) else []

        if timestamps:
            for ts in timestamps:
                if len(ts) >= 2:
                    start_ms = ts[0] if isinstance(ts[0], (int, float)) else 0
                    end_ms = ts[1] if isinstance(ts[1], (int, float)) else 0
                    segment_text = ts[2] if len(ts) > 2 else ""
                    segments.append(TranscriptSegment(
                        start=start_ms / 1000.0,
                        end=end_ms / 1000.0,
                        text=segment_text,
                        confidence=1.0,
                    ))
        else:
            # 没有时间戳，创建一个整段
            segments.append(TranscriptSegment(
                start=0.0,
                end=duration,
                text=text,
                confidence=1.0,
            ))

        # 检测语言
        language = "auto"
        if isinstance(item, dict):
            if "lang" in item:
                language = item["lang"]
            elif "language" in item:
                language = item["language"]

        return TranscriptResult(
            text=text,
            segments=segments,
            language=language,
            duration=duration,
            task_id=task_id,
        )

    async def health_check(self) -> bool:
        """
        健康检查 - 检查模型是否可用

        Returns:
            bool: 模型是否可用
        """
        try:
            model = await self._ensure_model()
            return model is not None
        except Exception as e:
            logger.warning(f"本地 ASR 健康检查失败: {e}")
            return False

    async def close(self):
        """关闭客户端（释放模型资源）"""
        if self._model is not None:
            logger.info("释放本地 ASR 模型资源")
            self._model = None


class LocalASRError(Exception):
    """本地 ASR 相关错误"""
    pass


# 全局实例（懒加载）
_local_asr_client: Optional[LocalASRClient] = None


def get_local_asr_client(
    model_name: Optional[str] = None,
    device: Optional[str] = None,
    model_dir: Optional[str] = None,
) -> LocalASRClient:
    """获取本地 ASR 客户端单例"""
    global _local_asr_client
    if _local_asr_client is None:
        _local_asr_client = LocalASRClient(
            model_name=model_name,
            device=device,
            model_dir=model_dir,
        )
    return _local_asr_client
