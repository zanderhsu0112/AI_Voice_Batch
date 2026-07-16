'''TTS 引擎抽象層（v1.2 Phase E）：介面、內建引擎與 active 引擎工廠。'''

from __future__ import annotations

from engines.base import (
    AudioResult,
    CheckItem,
    DesignVoiceRequest,
    EngineCapabilities,
    EngineCapabilityError,
    EngineError,
    SynthesizeRequest,
    TTSEngine,
)


def get_active_engine(server: str) -> TTSEngine:
    '''依 config/engines.json 的 active_engine 建立引擎實例（缺檔時預設 qwen3_comfy）。'''
    from engines.registry import create_active_engine

    return create_active_engine(server)


__all__ = [
    'AudioResult',
    'CheckItem',
    'DesignVoiceRequest',
    'EngineCapabilities',
    'EngineCapabilityError',
    'EngineError',
    'SynthesizeRequest',
    'TTSEngine',
    'get_active_engine',
]
