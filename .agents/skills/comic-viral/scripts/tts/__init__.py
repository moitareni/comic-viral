"""Modular multi-provider TTS package (Factory + Strategy pattern)."""
from .base import BaseTTSProvider, TTSBeatAudio, TTSSynthesisOutput
from .registry import get_provider, list_providers, register_tts_provider, resolve_default_voice

__all__ = [
    "BaseTTSProvider",
    "TTSBeatAudio",
    "TTSSynthesisOutput",
    "get_provider",
    "list_providers",
    "register_tts_provider",
    "resolve_default_voice",
]
