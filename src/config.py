"""
配置管理模块
"""
import os
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """应用配置"""

    # 项目根目录
    project_root: Path = Field(default_factory=lambda: Path(__file__).parent.parent)

    # ASR 模式: "local" 或 "remote"
    asr_mode: str = Field(
        default="remote",
        description="ASR 运行模式: local (本地模型) 或 remote (远程API)"
    )

    # 远程 ASR 服务配置
    asr_service_url: str = Field(
        default="http://127.0.0.1:7861",
        description="ASR 私有化服务地址 (FunASR)"
    )
    asr_api_key: Optional[str] = Field(
        default=None,
        description="ASR 服务 API Key"
    )
    asr_timeout: int = Field(
        default=300,
        description="ASR 请求超时时间（秒）"
    )
    asr_language: str = Field(
        default="auto",
        description="默认识别语言 (auto/zh/en/ja/ko/yue)"
    )

    # 默认视频质量
    default_video_quality: str = Field(
        default="480p",
        description="默认下载画质 (best/1080p/720p/480p)"
    )

    # 本地 ASR 配置
    local_asr_model: str = Field(
        default="iic/SenseVoiceSmall",
        description="本地 ASR 模型名称 (如 iic/SenseVoiceSmall, iic/paraformer-zh)"
    )
    local_asr_device: str = Field(
        default="cpu",
        description="本地 ASR 设备 (cuda:0, cuda:1, cpu)"
    )
    local_asr_model_dir: Optional[str] = Field(
        default=None,
        description="本地模型缓存目录"
    )

    # 下载配置
    download_path: Path = Field(
        default_factory=lambda: Path("./downloads"),
        description="下载文件存储路径"
    )
    temp_path: Path = Field(
        default_factory=lambda: Path("./temp"),
        description="临时文件路径"
    )

    # FFmpeg 配置
    ffmpeg_path: str = Field(
        default="ffmpeg",
        description="FFmpeg 可执行文件路径"
    )
    ffprobe_path: str = Field(
        default="ffprobe",
        description="FFprobe 可执行文件路径"
    )

    # 音视频处理配置
    audio_sample_rate: int = Field(
        default=16000,
        description="音频采样率"
    )
    audio_channels: int = Field(
        default=1,
        description="音频声道数"
    )
    audio_format: str = Field(
        default="wav",
        description="输出音频格式"
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    def ensure_directories(self):
        """确保必要的目录存在"""
        self.download_path.mkdir(parents=True, exist_ok=True)
        self.temp_path.mkdir(parents=True, exist_ok=True)


# 全局配置实例
settings = Settings()
settings.ensure_directories()
