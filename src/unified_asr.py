"""
ASR 统一接口 - 支持本地/远程模式切换

使用策略模式实现 ASR 客户端的动态切换
"""
import asyncio
from abc import ABC, abstractmethod
from enum import Enum
from typing import Optional, Any

from loguru import logger

from .config import settings
from .models import TranscriptResult, TranscriptSegment


class ASRMode(Enum):
    """ASR 运行模式"""
    LOCAL = "local"      # 本地 FunASR 模型
    REMOTE = "remote"    # 远程 FunASR API


class ASRStrategy(ABC):
    """ASR 策略基类"""

    @abstractmethod
    async def transcribe(
        self,
        audio_path: str,
        language: str = "auto",
        task_id: str = "",
    ) -> TranscriptResult:
        """转写音频"""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """健康检查"""
        pass

    @abstractmethod
    async def close(self):
        """关闭资源"""
        pass


class RemoteASRStrategy(ASRStrategy):
    """远程 ASR 策略 - FunASR API"""

    def __init__(
        self,
        service_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 300,
    ):
        from .asr_client import ASRClient

        self._client = ASRClient(
            service_url=service_url,
            api_key=api_key,
            timeout=timeout,
        )

    async def transcribe(
        self,
        audio_path: str,
        language: str = "zh",
        task_id: str = "",
    ) -> TranscriptResult:
        return await self._client.transcribe(
            audio_path=audio_path,
            language=language,
            task_id=task_id,
        )

    async def health_check(self) -> bool:
        return await self._client.health_check()

    async def close(self):
        await self._client.close()


class LocalASRStrategy(ASRStrategy):
    """本地 ASR 策略 - FunASR 本地模型"""

    def __init__(
        self,
        model_name: Optional[str] = None,
        device: Optional[str] = None,
        model_dir: Optional[str] = None,
    ):
        from .local_asr_client import LocalASRClient

        self._client = LocalASRClient(
            model_name=model_name,
            device=device,
            model_dir=model_dir,
        )

    async def transcribe(
        self,
        audio_path: str,
        language: str = "auto",
        task_id: str = "",
    ) -> TranscriptResult:
        return await self._client.transcribe(
            audio_path=audio_path,
            language=language,
            task_id=task_id,
        )

    async def health_check(self) -> bool:
        return await self._client.health_check()

    async def close(self):
        await self._client.close()


class UnifiedASRClient:
    """
    统一 ASR 客户端

    支持在本地和远程模式之间切换

    使用方式:
        # 默认使用配置中的模式
        client = UnifiedASRClient()

        # 指定模式
        client = UnifiedASRClient(mode=ASRMode.LOCAL)
        client = UnifiedASRClient(mode=ASRMode.REMOTE)

        # 切换模式
        client.set_mode(ASRMode.LOCAL)
        result = await client.transcribe("audio.wav")
    """

    def __init__(
        self,
        mode: Optional[ASRMode] = None,
        local_model: Optional[str] = None,
        local_device: Optional[str] = None,
        remote_url: Optional[str] = None,
        remote_api_key: Optional[str] = None,
    ):
        """
        初始化统一 ASR 客户端

        Args:
            mode: ASR 模式，如果为 None 则使用配置
            local_model: 本地模型名称
            local_device: 本地设备
            remote_url: 远程服务 URL
            remote_api_key: 远程 API Key
        """
        # 确定模式
        if mode is None:
            mode_str = settings.asr_mode.lower()
            mode = ASRMode.REMOTE if mode_str == "remote" else ASRMode.LOCAL

        self._mode = mode
        self._strategy: Optional[ASRStrategy] = None
        self._local_model = local_model
        self._local_device = local_device
        self._remote_url = remote_url
        self._remote_api_key = remote_api_key

        # 初始化策略
        self._init_strategy()

    def _init_strategy(self):
        """初始化策略"""
        if self._mode == ASRMode.LOCAL:
            self._strategy = LocalASRStrategy(
                model_name=self._local_model,
                device=self._local_device,
            )
            logger.info("ASR 模式: 本地模型")
        else:
            self._strategy = RemoteASRStrategy(
                service_url=self._remote_url,
                api_key=self._remote_api_key,
            )
            logger.info("ASR 模式: 远程 API")

    @property
    def mode(self) -> ASRMode:
        """当前模式"""
        return self._mode

    @property
    def strategy(self) -> ASRStrategy:
        """当前策略"""
        return self._strategy

    def set_mode(self, mode: ASRMode):
        """
        切换模式

        Args:
            mode: 目标模式
        """
        if self._mode == mode and self._strategy is not None:
            return

        logger.info(f"切换 ASR 模式: {self._mode.value} -> {mode.value}")

        # 关闭旧策略
        if self._strategy is not None:
            asyncio.create_task(self._strategy.close())

        # 切换模式
        self._mode = mode
        self._init_strategy()

    async def transcribe(
        self,
        audio_path: str,
        language: str = "auto",
        task_id: str = "",
    ) -> TranscriptResult:
        """
        转写音频

        Args:
            audio_path: 音频文件路径
            language: 语言代码
            task_id: 任务ID

        Returns:
            TranscriptResult: 转写结果
        """
        if self._strategy is None:
            raise RuntimeError("ASR 策略未初始化")

        return await self._strategy.transcribe(
            audio_path=audio_path,
            language=language,
            task_id=task_id,
        )

    async def health_check(self) -> bool:
        """健康检查"""
        if self._strategy is None:
            return False
        return await self._strategy.health_check()

    async def close(self):
        """关闭资源"""
        if self._strategy is not None:
            await self._strategy.close()
            self._strategy = None

    def __repr__(self) -> str:
        return f"UnifiedASRClient(mode={self._mode.value})"


# 全局实例
unified_asr_client: Optional[UnifiedASRClient] = None


def get_unified_asr_client(
    mode: Optional[ASRMode] = None,
    **kwargs,
) -> UnifiedASRClient:
    """
    获取统一 ASR 客户端单例

    Args:
        mode: ASR 模式
        **kwargs: 其他参数传递给 UnifiedASRClient

    Returns:
        UnifiedASRClient: 统一 ASR 客户端实例
    """
    global unified_asr_client
    if unified_asr_client is None:
        unified_asr_client = UnifiedASRClient(mode=mode, **kwargs)
    return unified_asr_client


def create_asr_client(
    mode: Optional[str] = None,
    local_model: Optional[str] = None,
    local_device: Optional[str] = None,
    remote_url: Optional[str] = None,
) -> ASRStrategy:
    """
    工厂函数：创建 ASR 客户端

    Args:
        mode: 模式 "local" 或 "remote"
        local_model: 本地模型名称
        local_device: 本地设备
        remote_url: 远程服务 URL

    Returns:
        ASRStrategy: ASR 策略实例
    """
    if mode is None:
        mode = settings.asr_mode

    mode = mode.lower()
    if mode == "local":
        return LocalASRStrategy(
            model_name=local_model,
            device=local_device,
        )
    else:
        return RemoteASRStrategy(
            service_url=remote_url,
        )
