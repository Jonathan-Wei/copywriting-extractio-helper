"""
ASR 客户端 - 调用私有化部署的 FunASR 服务
"""
import httpx
from typing import Optional, Dict, Any, List
from pathlib import Path
import asyncio
from loguru import logger

from .config import settings
from .models import TranscriptResult, TranscriptSegment


class ASRClient:
    """
    ASR 客户端 - FunASR 版本

    支持调用私有化部署的 FunASR 服务
    API: POST /api/v1/asr
    """

    def __init__(
        self,
        service_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 300,
    ):
        self.service_url = service_url or settings.asr_service_url
        self.api_key = api_key or settings.asr_api_key
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """获取或创建 HTTP 客户端"""
        if self._client is None:
            headers = {
                "Accept": "application/json",
            }
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"

            self._client = httpx.AsyncClient(
                headers=headers,
                timeout=self.timeout,
            )
        return self._client

    async def close(self):
        """关闭客户端"""
        if self._client:
            await self._client.aclose()
            self._client = None

    # FunASR 服务最大支持时长（秒）
    MAX_AUDIO_DURATION = 300  # 5分钟

    async def transcribe(
        self,
        audio_path: str,
        language: str = "zh",
        task_id: str = "",
        max_duration: int = 55,
    ) -> TranscriptResult:
        """
        异步转写音频文件 (FunASR API)

        Args:
            audio_path: 音频文件路径 (wav/mp3, 16KHz)
            language: 语言代码 (auto, zh, en, yue, ja, ko)
            task_id: 任务ID
            max_duration: 单次请求最大音频时长（秒），默认55秒留余量

        Returns:
            TranscriptResult: 转写结果

        Raises:
            ASRError: 音频超过5分钟时抛出
        """
        import subprocess
        import tempfile

        logger.info(f"开始 ASR 转写: {audio_path}")

        # 获取音频总时长
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", audio_path],
            capture_output=True, text=True
        )
        total_duration = float(result.stdout.strip()) if result.returncode == 0 else 0

        logger.info(f"音频总时长: {total_duration:.1f}秒")

        # 检查是否超过最大支持时长
        if total_duration > self.MAX_AUDIO_DURATION:
            duration_min = total_duration / 60
            raise ASRError(
                f"音频时长 {total_duration:.0f}秒 ({duration_min:.1f}分钟) 超过服务支持的最大时长 5 分钟。"
                f"请使用较短的音频文件。"
            )

        # 短音频直接处理
        return await self._transcribe_single(audio_path, language, task_id)

    async def _transcribe_single(
        self,
        audio_path: str,
        language: str,
        task_id: str,
    ) -> TranscriptResult:
        """处理单个短音频"""
        client = await self._get_client()
        file_name = Path(audio_path).name

        # 参考 Java 代码: params.put("files", new ArrayList<File>()...)
        # 文件作为 multipart/form-data 的 files 字段上传
        with open(audio_path, "rb") as f:
            files = {"files": (file_name, f, "audio/wav")}

            # keys: 文件标识符, lang: 语言
            data = {
                "keys": file_name,
                "lang": language,
            }

            try:
                response = await client.post(
                    f"{self.service_url}/api/v1/asr",
                    files=files,
                    data=data,
                )

                logger.debug(f"ASR 响应状态: {response.status_code}")
                logger.debug(f"ASR 响应内容: {response.text[:500] if response.text else 'empty'}")

                response.raise_for_status()
                result = response.json()
                return self._parse_response(result, task_id)

            except httpx.HTTPStatusError as e:
                logger.error(f"ASR 请求失败: {e.response.status_code} - {e.response.text}")
                raise ASRError(f"ASR 服务返回错误: {e.response.status_code}")
            except httpx.RequestError as e:
                logger.error(f"ASR 请求错误: {e}")
                raise ASRError(f"无法连接 ASR 服务: {e}")

    async def _transcribe_long_audio(
        self,
        audio_path: str,
        language: str,
        task_id: str,
        max_duration: int,
        total_duration: float,
    ) -> TranscriptResult:
        """分段处理长音频"""
        import subprocess
        import os
        import asyncio

        all_segments = []
        all_text = []
        current_time = 0.0
        segment_index = 0
        failed_segments = 0

        total_segments = int(total_duration / max_duration) + 1
        logger.info(f"总分段数: {total_segments}")

        async with httpx.AsyncClient(timeout=300) as client:
            while current_time < total_duration:
                # 提取这一段的音频
                segment_path = f"/tmp/asr_segment_{segment_index}.wav"
                result = subprocess.run(
                    [
                        "ffmpeg", "-i", audio_path,
                        "-ss", str(current_time),
                        "-t", str(max_duration),
                        "-vn", "-acodec", "pcm_s16le",
                        "-ar", "16000", "-ac", "1",
                        "-y", segment_path
                    ],
                    capture_output=True, text=True
                )

                if result.returncode != 0:
                    logger.warning(f"音频分段失败: {result.stderr}")
                    break

                # 发送这一段到 ASR（带重试）
                retry_count = 0
                max_retries = 2
                success = False

                while retry_count < max_retries and not success:
                    try:
                        segment_name = f"segment_{segment_index}.wav"
                        with open(segment_path, "rb") as f:
                            files = {"files": (segment_name, f, "audio/wav")}
                            data = {
                                "keys": segment_name,
                                "lang": language,
                            }
                            response = await client.post(
                                f"{self.service_url}/api/v1/asr",
                                files=files,
                                data=data,
                            )

                        if response.status_code == 200:
                            result_data = response.json()
                            segment_result = self._parse_response(result_data, f"{task_id}_s{segment_index}")

                            # 调整时间戳
                            for seg in segment_result.segments:
                                seg.start += current_time
                                seg.end += current_time

                            all_segments.extend(segment_result.segments)
                            all_text.append(segment_result.text)

                            logger.info(f"分段 {segment_index + 1}/{total_segments} 完成 ({(current_time/total_duration)*100:.0f}%)")
                            success = True
                        else:
                            logger.warning(f"分段 {segment_index} ASR 失败: {response.status_code}, 重试 {retry_count + 1}/{max_retries}")
                            retry_count += 1
                            if retry_count < max_retries:
                                await asyncio.sleep(2)  # 等待后重试

                    except Exception as e:
                        logger.warning(f"分段 {segment_index} 异常: {e}, 重试 {retry_count + 1}/{max_retries}")
                        retry_count += 1
                        if retry_count < max_retries:
                            await asyncio.sleep(2)

                if not success:
                    failed_segments += 1
                    logger.error(f"分段 {segment_index} 最终失败")

                # 清理临时文件
                if os.path.exists(segment_path):
                    os.unlink(segment_path)

                current_time += max_duration
                segment_index += 1

        if failed_segments > 0:
            logger.warning(f"有 {failed_segments}/{total_segments} 个分段处理失败")

        return TranscriptResult(
            text="".join(all_text),
            segments=all_segments,
            language="zh",
            duration=total_duration,
            task_id=task_id,
        )

    async def transcribe_batch(
        self,
        audio_paths: List[str],
        language: str = "zh",
    ) -> List[TranscriptResult]:
        """
        批量转写

        Args:
            audio_paths: 音频文件路径列表
            language: 语言代码

        Returns:
            List[TranscriptResult]: 转写结果列表
        """
        logger.info(f"开始批量 ASR 转写: {len(audio_paths)} 个文件")

        tasks = [
            self.transcribe(audio_path, language, f"batch_{i}")
            for i, audio_path in enumerate(audio_paths)
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        processed_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"批量任务 {i} 失败: {result}")
                processed_results.append(
                    TranscriptResult(text="", task_id=f"batch_{i}")
                )
            else:
                processed_results.append(result)

        return processed_results

    async def health_check(self) -> bool:
        """
        健康检查

        Returns:
            bool: 服务是否可用
        """
        try:
            client = await self._get_client()
            response = await client.get(self.service_url)
            return response.status_code == 200
        except Exception as e:
            logger.warning(f"ASR 健康检查失败: {e}")
            return False

    def _parse_response(self, response_data: Any, task_id: str) -> TranscriptResult:
        """
        解析 FunASR 服务响应

        FunASR 返回格式:
        {"result": "转写的文本内容"}
        """
        text = ""
        segments = []

        # FunASR 返回格式: {"result": "文本"} 或 {"file_name": {"text": "...", "sentences": [...]}}
        if isinstance(response_data, dict):
            # 格式1: {"result": "..."}
            if "result" in response_data:
                text = response_data["result"]
                segments.append(
                    TranscriptSegment(
                        start=0.0,
                        end=0.0,
                        text=text.strip(),
                        confidence=1.0,
                    )
                )

            # 格式2: 嵌套字典格式
            else:
                for key, value in response_data.items():
                    if isinstance(value, dict):
                        text = value.get("text", "")
                        sentences = value.get("sentences", [])
                        for seg in sentences:
                            start_ms = seg.get("start", 0)
                            end_ms = seg.get("end", 0)
                            segments.append(
                                TranscriptSegment(
                                    start=start_ms / 1000.0,
                                    end=end_ms / 1000.0,
                                    text=seg.get("text", "").strip(),
                                    confidence=seg.get("confidence", 1.0),
                                )
                            )
                        break

        # 备用：如果直接是字符串
        elif isinstance(response_data, str):
            text = response_data
            segments.append(
                TranscriptSegment(
                    start=0.0,
                    end=0.0,
                    text=text.strip(),
                    confidence=1.0,
                )
            )

        return TranscriptResult(
            text=text,
            segments=segments,
            language="zh",
            task_id=task_id,
        )


class ASRError(Exception):
    """ASR 相关错误"""
    pass


# 全局实例
asr_client = ASRClient()
