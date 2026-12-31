"""Factory and registry for modular TTS provider plugins."""
from __future__ import annotations

from typing import Type

from .base import BaseTTSProvider

_REGISTRY: dict[str, Type[BaseTTSProvider]] = {}
_ORDER: list[str] = []
_BUILTINS_LOADED = False


def register_tts_provider(cls: Type[BaseTTSProvider]) -> Type[BaseTTSProvider]:
    """Class decorator registering a concrete TTS provider by its `name`."""
    key = cls.name.strip().lower()
    if not key:
        raise ValueError(f"TTS provider class {cls.__name__} must define a non-empty 'name'.")
    if key not in _REGISTRY:
        _ORDER.append(key)
    _REGISTRY[key] = cls
    return cls


def _ensure_builtin_providers() -> None:
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    from .providers import (  # noqa: F401
        azure,
        edge,
        elevenlabs,
        gemini,
        kokoro,
        openai,
    )
    _BUILTINS_LOADED = True


def get_provider(name: str) -> BaseTTSProvider:
    """Instantiate a registered TTS provider by name."""
    _ensure_builtin_providers()
    key = (name or "").strip().lower()
    if key not in _REGISTRY:
        available = ", ".join(_ORDER)
        raise ValueError(f"Unknown TTS provider {name!r}. Available: {available}")
    return _REGISTRY[key]()


def list_providers() -> list[BaseTTSProvider]:
    """Return one instance of every registered TTS provider in canonical order."""
    _ensure_builtin_providers()
    return [_REGISTRY[k]() for k in _ORDER]


def resolve_default_voice(provider_name: str, language: str = "en-US", preset: str = "kinetic-action") -> str:
    """Helper returning the default voice ID for a provider, language, and visual preset."""
    return get_provider(provider_name).resolve_voice(language=language, preset=preset)
