"""
Media Processor - 统一内容处理服务
"""
from .config import settings
from .models import (
    TaskType,
    TaskStatus,
    OutputFormat,
    MediaType,
    TranscriptResult,
    TranscriptSegment,
    ProcessTask,
)
from .processor import processor, UnifiedProcessor
from .asr_client import asr_client, ASRClient, ASRError
from .local_asr_client import LocalASRClient, LocalASRError, get_local_asr_client
from .unified_asr import (
    UnifiedASRClient,
    ASRMode,
    ASRStrategy,
    RemoteASRStrategy,
    LocalASRStrategy,
    create_asr_client,
    get_unified_asr_client,
)
from .media_processor import media_processor, MediaProcessor

__all__ = [
    # 配置
    "settings",
    # 模型
    "TaskType",
    "TaskStatus",
    "OutputFormat",
    "MediaType",
    "TranscriptResult",
    "TranscriptSegment",
    "ProcessTask",
    # 处理器
    "processor",
    "UnifiedProcessor",
    "media_processor",
    "MediaProcessor",
    # ASR 客户端
    "asr_client",
    "ASRClient",
    "ASRError",
    "LocalASRClient",
    "LocalASRError",
    "get_local_asr_client",
    # 统一 ASR
    "UnifiedASRClient",
    "ASRMode",
    "ASRStrategy",
    "RemoteASRStrategy",
    "LocalASRStrategy",
    "create_asr_client",
    "get_unified_asr_client",
]
