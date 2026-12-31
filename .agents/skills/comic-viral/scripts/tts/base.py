"""Strategy interface and shared data structures for TTS providers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from common.schemas import ScriptBeat, WordTimestamp

SAMPLE_RATE = 24000


@dataclass
class TTSBeatAudio:
    """Audio samples for one beat (24 kHz mono int16 PCM)."""

    beat_id: str
    samples: np.ndarray
    sample_rate: int = SAMPLE_RATE


@dataclass
class TTSSynthesisOutput:
    """Result returned by a TTS provider synthesis call."""

    samples: np.ndarray
    sample_rate: int = SAMPLE_RATE
    mode_used: str = "per-beat"
    voice_used: str = ""
    model_used: str = ""
    beat_audios: list[TTSBeatAudio] = field(default_factory=list)
    word_timestamps: list[WordTimestamp] = field(default_factory=list)


class BaseTTSProvider(ABC):
    """Abstract base class implemented by every TTS engine adapter."""

    name: str = ""
    display_name: str = ""
    requires_api_key: bool = True
    env_vars: tuple[str, ...] = ()
    supports_continuous: bool = False
    default_model: str = ""
    lite_model: str = ""
    notes: str = ""

    # Mapping: normalized language ("en-US", "pt-BR", "default") -> {preset/"default": voice_id}
    default_voices: dict[str, dict[str, str]] = {}

    def resolve_voice(
        self,
        language: str = "en-US",
        preset: str = "kinetic-action",
        explicit_voice: str | None = None,
    ) -> str:
        """Pick an explicit voice or fall back to language + preset defaults."""
        if explicit_voice and explicit_voice.strip():
            return explicit_voice.strip()
        lang_norm = (language or "en-US").strip().lower()
        lang_map: dict[str, str] | None = None
        for key, voices in self.default_voices.items():
            if key.lower() == lang_norm:
                lang_map = voices
                break
        if lang_map is None:
            short = lang_norm.split("-")[0]
            for key, voices in self.default_voices.items():
                if key.lower().split("-")[0] == short:
                    lang_map = voices
                    break
        if lang_map is None:
            lang_map = self.default_voices.get("en-US") or self.default_voices.get("default") or {}
        return (
            lang_map.get(preset)
            or lang_map.get("default")
            or next(iter(lang_map.values()), "")
        )

    def resolve_model(self, explicit_model: str | None = None, lite: bool = False) -> str:
        if explicit_model and explicit_model.strip():
            return explicit_model.strip()
        if lite and self.lite_model:
            return self.lite_model
        return self.default_model

    def available_voices_summary(self) -> dict[str, dict[str, str]]:
        return dict(self.default_voices)

    @abstractmethod
    def synthesize(
        self,
        beats: Sequence[ScriptBeat],
        *,
        language: str = "en-US",
        preset: str = "kinetic-action",
        voice: str | None = None,
        model: str | None = None,
        mode: str = "continuous",
        lite: bool = False,
        logger=None,
    ) -> TTSSynthesisOutput:
        """Synthesize narration beats into 24 kHz mono int16 PCM samples."""
        raise NotImplementedError
