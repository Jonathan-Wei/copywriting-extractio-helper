"""
数据模型定义
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, List


class TaskType(Enum):
    """任务类型"""
    DOWNLOAD = "download"
    TRANSCRIBE = "transcribe"
    UNIFIED = "unified"  # 下载 + 转写一体化


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    TRANSCRIBING = "transcribing"
    COMPLETED = "completed"
    FAILED = "failed"


class OutputFormat(Enum):
    """输出格式"""
    TEXT = "text"      # 纯文本
    JSON = "json"      # JSON结构化
    SRT = "srt"        # SRT字幕
    ASS = "ass"        # ASS字幕
    VTT = "vtt"        # WebVTT字幕


class MediaType(Enum):
    """媒体类型"""
    VIDEO_URL = "video_url"
    AUDIO_FILE = "audio_file"
    VIDEO_FILE = "video_file"


@dataclass
class TranscriptSegment:
    """转写片段"""
    start: float       # 开始时间（秒）
    end: float         # 结束时间（秒）
    text: str          # 文本内容
    confidence: float = 1.0  # 置信度


@dataclass
class TranscriptResult:
    """转写结果"""
    text: str                         # 完整文本
    segments: List[TranscriptSegment] = field(default_factory=list)  # 分段
    language: str = "zh"              # 语言
    duration: Optional[float] = None  # 音频时长
    task_id: str = ""                 # 任务ID

    def to_srt(self) -> str:
        """转换为SRT格式"""
        srt_lines = []
        for i, seg in enumerate(self.segments, 1):
            start_ts = self._format_timestamp(seg.start, srt=True)
            end_ts = self._format_timestamp(seg.end, srt=True)
            srt_lines.append(f"{i}\n{start_ts} --> {end_ts}\n{seg.text}\n")
        return "\n".join(srt_lines)

    def to_vtt(self) -> str:
        """转换为VTT格式"""
        vtt_lines = ["WEBVTT\n"]
        for seg in self.segments:
            start_ts = self._format_timestamp(seg.start)
            end_ts = self._format_timestamp(seg.end)
            vtt_lines.append(f"{start_ts} --> {end_ts}\n{seg.text}\n")
        return "\n".join(vtt_lines)

    @staticmethod
    def _format_timestamp(seconds: float, srt: bool = False) -> str:
        """格式化时间戳"""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds % 1) * 1000)
        if srt:
            return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
        return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


@dataclass
class MediaInfo:
    """媒体文件信息"""
    duration: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None
    codec: Optional[str] = None
    bitrate: Optional[int] = None
    format_name: Optional[str] = None
    file_size: Optional[int] = None


@dataclass
class ProcessTask:
    """处理任务"""
    task_id: str
    task_type: TaskType
    source: str                    # 输入源（URL或文件路径）
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0         # 进度 0-100
    message: str = ""              # 状态消息
    created_at: datetime = field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    # 媒体信息
    media_info: Optional[MediaInfo] = None
    downloaded_path: Optional[str] = None      # 下载后的视频路径
    audio_path: Optional[str] = None           # 提取的音频路径

    # 转写结果
    transcript_result: Optional[TranscriptResult] = None

    # 输出配置
    output_format: OutputFormat = OutputFormat.JSON
    output_path: Optional[str] = None


@dataclass
class UnifiedRequest:
    """统一处理请求"""
    source: str                   # 视频链接或文件路径
    task_type: TaskType = TaskType.UNIFIED
    language: str = "zh"
    output_format: OutputFormat = OutputFormat.JSON
    quality: str = "best"         # best, 1080p, 720p, 480p
    save_media: bool = False     # 是否保存下载的视频
