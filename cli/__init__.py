"""
CLI 命令行工具
"""
import asyncio
import sys
from pathlib import Path

import click
from loguru import logger

# 添加项目根目录到 path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.processor import processor
from src.models import OutputFormat


def setup_logger(verbose: bool = False):
    """配置日志"""
    logger.remove()
    level = "DEBUG" if verbose else "INFO"
    logger.add(
        sys.stderr,
        level=level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>"
    )


@click.group()
@click.version_option(version="1.0.0")
def cli():
    """Media Processor - 音视频下载与ASR转写工具"""
    pass


@cli.command()
@click.argument("source")
@click.option("-q", "--quality", type=click.Choice(["best", "1080p", "720p", "480p"]), default="480p")
@click.option("-v", "--verbose", is_flag=True, help="详细输出")
def download(source: str, quality: str, verbose: bool):
    """下载视频"""
    setup_logger(verbose)
    logger.info(f"开始下载: {source}")

    async def _download():
        task = await processor.download(source=source, quality=quality)

        if task.status.value == "completed":
            logger.success(f"下载完成: {task.downloaded_path}")
            if task.media_info and task.media_info.file_size:
                size_mb = task.media_info.file_size / 1024 / 1024
                logger.info(f"文件大小: {size_mb:.2f} MB")
        else:
            logger.error(f"下载失败: {task.error_message}")
            sys.exit(1)

    asyncio.run(_download())


@cli.command()
@click.argument("source")
@click.option("-l", "--language", type=str, default="auto", help="语言 (auto/zh/en/ja...)")
@click.option("-q", "--quality", type=click.Choice(["best", "1080p", "720p", "480p"]), default="480p")
@click.option("-o", "--output", type=str, default=None, help="输出文件路径")
@click.option("-f", "--format", "output_format",
              type=click.Choice(["text", "json", "srt", "vtt"]), default="text",
              help="文件输出格式（仅配合 -o 使用）")
@click.option("--local", "asr_mode", flag_value="local", help="使用本地 ASR 模型")
@click.option("--remote", "asr_mode", flag_value="remote", help="使用远程 ASR 服务")
@click.option("-v", "--verbose", is_flag=True, help="详细输出")
def transcribe(source: str, language: str, quality: str, output: str,
               output_format: str, asr_mode: str, verbose: bool):
    """转写音视频，默认输出纯文本到 stdout"""
    setup_logger(verbose)

    format_map = {
        "text": OutputFormat.TEXT,
        "json": OutputFormat.JSON,
        "srt": OutputFormat.SRT,
        "vtt": OutputFormat.VTT,
    }

    logger.info(f"开始转写: {source}")

    async def _transcribe():
        if asr_mode:
            processor.set_asr_mode(asr_mode)
            logger.info(f"ASR 模式: {asr_mode}")

        task = await processor.transcribe(
            source=source,
            language=language,
            quality=quality,
            progress_callback=lambda p: logger.debug(f"进度: {p.get('progress', 0):.1f}%"),
        )

        if task.status.value == "completed":
            result = task.transcript_result

            # 输出到文件（可选）
            if output:
                output_path = Path(output)
                output_path.parent.mkdir(parents=True, exist_ok=True)

                with open(output_path, "w", encoding="utf-8") as f:
                    if output_format == "json":
                        import json
                        json.dump({"text": result.text}, f, ensure_ascii=False, indent=2)
                    elif output_format == "text":
                        f.write(result.text)
                    elif output_format == "srt":
                        f.write(result.to_srt())
                    elif output_format == "vtt":
                        f.write(result.to_vtt())

                logger.success(f"结果已保存: {output}")
            else:
                # 默认：纯文本输出到 stdout
                click.echo(result.text)
        else:
            logger.error(f"转写失败: {task.error_message}")
            sys.exit(1)

    asyncio.run(_transcribe())


@cli.command()
@click.argument("source")
@click.option("-l", "--language", type=str, default="auto", help="语言")
@click.option("-q", "--quality", type=click.Choice(["best", "1080p", "720p", "480p"]), default="480p")
@click.option("-s", "--save-media", is_flag=True, help="保存下载的视频")
@click.option("-o", "--output", type=str, default=None, help="输出文件路径")
@click.option("-f", "--format", "output_format",
              type=click.Choice(["text", "json", "srt", "vtt"]), default="text",
              help="文件输出格式（仅配合 -o 使用）")
@click.option("--local", "asr_mode", flag_value="local", help="使用本地 ASR 模型")
@click.option("--remote", "asr_mode", flag_value="remote", help="使用远程 ASR 服务")
@click.option("-v", "--verbose", is_flag=True, help="详细输出")
def process(source: str, language: str, quality: str, save_media: bool,
            output: str, output_format: str, asr_mode: str, verbose: bool):
    """一体化处理：下载视频 + ASR转写，默认输出纯文本"""
    setup_logger(verbose)

    format_map = {
        "text": OutputFormat.TEXT,
        "json": OutputFormat.JSON,
        "srt": OutputFormat.SRT,
        "vtt": OutputFormat.VTT,
    }

    logger.info(f"开始处理: {source}")

    async def _process():
        if asr_mode:
            processor.set_asr_mode(asr_mode)
            logger.info(f"ASR 模式: {asr_mode}")

        task = await processor.process(
            source=source,
            language=language,
            output_format=format_map[output_format],
            quality=quality,
            save_media=save_media,
            progress_callback=lambda p: logger.info(
                f"[{p.get('status', '')}] 进度: {p.get('progress', 0):.1f}%"
            ),
        )

        if task.status.value == "completed":
            if save_media and task.downloaded_path:
                logger.info(f"视频: {task.downloaded_path}")

            result = task.transcript_result

            # 输出到文件（可选）
            if output:
                output_path = Path(output)
                output_path.parent.mkdir(parents=True, exist_ok=True)

                with open(output_path, "w", encoding="utf-8") as f:
                    if output_format == "json":
                        import json
                        json.dump({"text": result.text}, f, ensure_ascii=False, indent=2)
                    elif output_format == "text":
                        f.write(result.text)
                    elif output_format == "srt":
                        f.write(result.to_srt())
                    elif output_format == "vtt":
                        f.write(result.to_vtt())

                logger.success(f"结果已保存: {output}")
            else:
                # 默认：纯文本输出到 stdout
                click.echo(result.text)
        else:
            logger.error(f"处理失败: {task.error_message}")
            sys.exit(1)

    asyncio.run(_process())


@cli.command()
@click.argument("source")
@click.option("-v", "--verbose", is_flag=True, help="详细输出")
def info(source: str, verbose: bool):
    """获取媒体文件信息"""
    setup_logger(verbose)

    from src.media_processor import media_processor

    async def _info():
        try:
            media_type = media_processor.detect_media_type(source)
            logger.info(f"媒体类型: {media_type.value}")

            if source.startswith(('http://', 'https://')):
                logger.info("正在获取视频信息...")
                video_path, info = await media_processor.download_video(source, quality="best")
                logger.info(f"  时长: {info.duration:.1f}s" if info.duration else "  时长: N/A")
                logger.info(f"  分辨率: {info.width}x{info.height}" if info.width else "  分辨率: N/A")
                logger.info(f"  大小: {info.file_size / 1024 / 1024:.2f} MB" if info.file_size else "  大小: N/A")
                import os
                os.unlink(video_path)
            else:
                info = await media_processor.get_media_info(source)
                logger.info(f"  时长: {info.duration:.1f}s" if info.duration else "  时长: N/A")
                logger.info(f"  分辨率: {info.width}x{info.height}" if info.width else "  分辨率: N/A")
                logger.info(f"  采样率: {info.sample_rate}Hz" if info.sample_rate else "  采样率: N/A")
                logger.info(f"  声道: {info.channels}" if info.channels else "  声道: N/A")
                logger.info(f"  格式: {info.format_name}" if info.format_name else "  格式: N/A")
                logger.info(f"  大小: {info.file_size / 1024 / 1024:.2f} MB" if info.file_size else "  大小: N/A")

        except Exception as e:
            logger.error(f"获取信息失败: {e}")
            sys.exit(1)

    asyncio.run(_info())


if __name__ == "__main__":
    cli()
