"""
媒体处理器 - 音视频预处理
"""
import asyncio
import json
import os
import re
import subprocess
import uuid
from pathlib import Path
from typing import Optional, Tuple
import tempfile

import yt_dlp
from loguru import logger

from .config import settings
from .models import MediaInfo, MediaType


class MediaProcessor:
    """
    音视频处理器

    功能:
    - 视频下载 (yt-dlp)
    - 音视频提取 (ffmpeg)
    - 格式转换
    - 媒体信息获取
    """

    # 平台URL正则
    PLATFORM_PATTERNS = {
        "douyin": [
            r"douyin\.com\/video\/(\d+)",
            r"v\.douyin\.com\/[a-zA-Z0-9]+",
        ],
        "bilibili": [
            r"bilibili\.com\/video\/([A-Za-z0-9]+)",
            r"b23\.tv\/[a-zA-Z0-9]+",
        ],
        "xiaohongshu": [
            r"xiaohongshu\.com\/explore\/[a-zA-Z0-9]+",
            r"xhslink\.com\/[a-zA-Z0-9]+",
        ],
        "youtube": [
            r"youtube\.com\/watch\?v=([a-zA-Z0-9_-]+)",
            r"youtu\.be\/([a-zA-Z0-9_-]+)",
        ],
    }

    def __init__(self):
        self.temp_dir = settings.temp_path
        self.download_dir = settings.download_path
        self.ffmpeg_path = settings.ffmpeg_path
        self.ffprobe_path = settings.ffprobe_path

    def clean_url(self, url: str) -> str:
        """清洗URL，从分享文字中提取真正的URL"""
        # 从分享文字中提取URL
        url_match = re.search(r'https?://[^\s<>"\'\)\]]+', url, re.IGNORECASE)
        if url_match:
            url = url_match.group(0)

        # 去除查询参数
        clean = re.sub(r'\?.*', '', url)
        clean = clean.rstrip('/').rstrip(']').rstrip(')')

        return clean

    def detect_media_type(self, source: str) -> MediaType:
        """检测媒体类型"""
        # 检查是否为URL
        if source.startswith(('http://', 'https://')):
            # 检测是否为支持的平台
            clean_url = self.clean_url(source)
            for platform in self.PLATFORM_PATTERNS:
                for pattern in self.PLATFORM_PATTERNS[platform]:
                    if re.search(pattern, clean_url, re.IGNORECASE):
                        return MediaType.VIDEO_URL
            # 通用URL，可能是视频
            return MediaType.VIDEO_URL

        # 本地文件
        path = Path(source)
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {source}")

        video_extensions = {'.mp4', '.avi', '.mkv', '.mov', '.flv', '.wmv', '.webm'}
        audio_extensions = {'.mp3', '.wav', '.flac', '.aac', '.ogg', '.m4a', '.wma'}

        suffix = path.suffix.lower()
        if suffix in video_extensions:
            return MediaType.VIDEO_FILE
        elif suffix in audio_extensions:
            return MediaType.AUDIO_FILE
        else:
            raise ValueError(f"不支持的文件格式: {suffix}")

    async def download_video(
        self,
        url: str,
        output_dir: Optional[Path] = None,
        quality: str = "best",
        progress_callback=None,
    ) -> Tuple[str, MediaInfo]:
        """
        下载视频

        Args:
            url: 视频URL
            output_dir: 输出目录
            quality: 视频质量 (best/1080p/720p/480p)
            progress_callback: 进度回调函数

        Returns:
            Tuple[文件路径, 媒体信息]
        """
        logger.info(f"开始下载视频: {url}")

        if output_dir is None:
            output_dir = self.download_dir
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # 清洗URL
        clean_url = self.clean_url(url)

        # yt-dlp 选项
        quality_format = {
            "best": "bestvideo*+bestaudio/best",
            "1080p": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
            "720p": "bestvideo[height<=720]+bestaudio/best[height<=720]",
            "480p": "bestvideo[height<=480]+bestaudio/best[height<=480]",
        }

        state = {"url": clean_url}

        def progress_hook(info):
            if info["status"] == "downloading" and progress_callback:
                downloaded = info.get("downloaded_bytes", 0)
                total = info.get("total_bytes") or info.get("total_bytes_estimate", 0)
                progress = (downloaded / total * 100) if total > 0 else 0
                progress_callback({
                    "status": "downloading",
                    "progress": progress,
                    "downloaded": downloaded,
                    "total": total,
                })
            elif info["status"] == "finished" and progress_callback:
                progress_callback({
                    "status": "finished",
                    "progress": 100,
                })

        opts = {
            "outtmpl": str(output_dir / "%(title)s.%(ext)s"),
            "format": quality_format.get(quality, "bestvideo*+bestaudio/best"),
            "merge_output_format": "mp4",
            "progress_hooks": [progress_hook],
            "socket_timeout": 60,
            "retries": 10,
            "http_headers": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            },
            # 完全禁用 yt-dlp 原生日志
            "quiet": True,
            "no_warnings": True,
            "no_color": True,
            # 将日志重定向到 /dev/null (仅 Unix)
            "console_title": False,
        }

        # 加载 cookies（如果存在）
        cookies_file = settings.project_root / "cookies_bilibili.txt"
        if cookies_file.exists():
            opts["cookiefile"] = str(cookies_file)

        def _download():
            import os
            import sys
            # 保存原始 stdout/stderr
            orig_stdout = sys.stdout
            orig_stderr = sys.stderr
            # 重定向到 devnull
            devnull = open(os.devnull, 'w')
            try:
                sys.stdout = devnull
                sys.stderr = devnull
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(state["url"], download=True)
                return info
            finally:
                sys.stdout = orig_stdout
                sys.stderr = orig_stderr
                devnull.close()

        loop = asyncio.get_event_loop()
        info = await loop.run_in_executor(None, _download)

        # 获取下载的文件路径
        if info:
            video_path = output_dir / f"{info.get('title', 'video')}.mp4"
            # 查找实际文件
            downloaded_files = list(output_dir.glob(f"{info.get('title', '*')}.*"))
            if downloaded_files:
                video_path = max(downloaded_files, key=lambda p: p.stat().st_mtime)

            media_info = MediaInfo(
                duration=info.get("duration"),
                width=info.get("width"),
                height=info.get("height"),
                format_name=info.get("ext"),
                file_size=info.get("filesize") or info.get("filesize_approx"),
            )

            logger.success(f"视频下载完成: {video_path}")
            return str(video_path), media_info

        raise RuntimeError("视频下载失败")

    async def extract_audio(
        self,
        media_path: str,
        output_path: Optional[str] = None,
        sample_rate: int = 16000,
        channels: int = 1,
    ) -> str:
        """
        从视频/音频提取音频

        Args:
            media_path: 媒体文件路径
            output_path: 输出音频路径
            sample_rate: 采样率
            channels: 声道数

        Returns:
            提取的音频文件路径
        """
        logger.info(f"提取音频: {media_path}")

        if output_path is None:
            output_path = str(self.temp_dir / f"{uuid.uuid4()}.wav")

        # FFmpeg 命令
        cmd = [
            self.ffmpeg_path,
            "-i", media_path,           # 输入文件
            "-vn",                        # 不要视频
            "-acodec", "pcm_s16le",       # WAV 格式
            "-ar", str(sample_rate),     # 采样率
            "-ac", str(channels),        # 单声道
            "-y",                         # 覆盖输出
            output_path,
        ]

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            error_msg = stderr.decode() if stderr else "未知错误"
            logger.error(f"音频提取失败: {error_msg}")
            raise RuntimeError(f"音频提取失败: {error_msg}")

        logger.success(f"音频提取完成: {output_path}")
        return output_path

    async def get_media_info(self, media_path: str) -> MediaInfo:
        """
        获取媒体文件信息

        Args:
            media_path: 媒体文件路径

        Returns:
            MediaInfo: 媒体信息
        """
        cmd = [
            self.ffprobe_path,
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            media_path,
        ]

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            raise RuntimeError(f"获取媒体信息失败: {stderr.decode()}")

        try:
            info = json.loads(stdout.decode())
        except json.JSONDecodeError:
            raise RuntimeError("解析媒体信息失败")

        # 解析视频流
        video_stream = next(
            (s for s in info.get("streams", []) if s.get("codec_type") == "video"),
            None
        )
        # 解析音频流
        audio_stream = next(
            (s for s in info.get("streams", []) if s.get("codec_type") == "audio"),
            None
        )
        # 解析格式信息
        format_info = info.get("format", {})

        return MediaInfo(
            duration=float(format_info.get("duration", 0)),
            width=int(video_stream.get("width", 0)) if video_stream else None,
            height=int(video_stream.get("height", 0)) if video_stream else None,
            sample_rate=int(audio_stream.get("sample_rate", 0)) if audio_stream else None,
            channels=int(audio_stream.get("channels", 0)) if audio_stream else None,
            codec=video_stream.get("codec_name") if video_stream else None,
            bitrate=int(format_info.get("bit_rate", 0)),
            format_name=format_info.get("format_name"),
            file_size=int(format_info.get("size", 0)),
        )

    async def process_to_audio(self, source: str, quality: str = "best") -> Tuple[str, MediaInfo]:
        """
        统一处理：下载视频或读取音频文件，转换为标准音频

        Args:
            source: 视频URL或本地文件路径
            quality: 视频质量（仅对URL有效）

        Returns:
            Tuple[音频路径, 媒体信息]
        """
        media_type = self.detect_media_type(source)

        if media_type == MediaType.VIDEO_URL:
            # 下载视频
            video_path, media_info = await self.download_video(source, quality=quality)
            # 提取音频
            audio_path = await self.extract_audio(video_path)
            # 清理视频文件
            os.unlink(video_path)

        elif media_type == MediaType.VIDEO_FILE:
            # 本地视频直接提取音频
            media_info = await self.get_media_info(source)
            audio_path = await self.extract_audio(source)

        elif media_type == MediaType.AUDIO_FILE:
            # 音频文件直接返回（可能需要转码）
            media_info = await self.get_media_info(source)
            audio_path = await self.extract_audio(source)

        else:
            raise ValueError(f"不支持的媒体类型: {media_type}")

        return audio_path, media_info

    def cleanup(self, *paths: str):
        """清理临时文件"""
        for path in paths:
            if path and Path(path).exists():
                try:
                    os.unlink(path)
                    logger.debug(f"已清理: {path}")
                except Exception as e:
                    logger.warning(f"清理失败 {path}: {e}")


# 全局实例
media_processor = MediaProcessor()
