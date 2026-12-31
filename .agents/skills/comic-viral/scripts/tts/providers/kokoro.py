"""Local offline Kokoro-82M ONNX TTS provider (supports en-US, en-GB, pt-BR)."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

import numpy as np

from common.config import get_api_key
from common.schemas import ScriptBeat

from ..audio_post import resample_to_sr
from ..base import SAMPLE_RATE, BaseTTSProvider, TTSBeatAudio, TTSSynthesisOutput
from ..registry import register_tts_provider

DEFAULT_KOKORO_CACHE_DIR = Path.home() / ".cache" / "comic-viral" / "kokoro"
KOKORO_RELEASES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases"

_LANG_MAP = {
    "en-us": "en-us",
    "en-gb": "en-gb",
    "en": "en-us",
    "pt-br": "pt-br",
    "pt": "pt-br",
}


def _resolve_kokoro_files() -> tuple[Path, Path]:
    model_env = get_api_key("KOKORO_MODEL_PATH")
    voices_env = get_api_key("KOKORO_VOICES_PATH")
    model_path = Path(model_env).expanduser() if model_env else DEFAULT_KOKORO_CACHE_DIR / "kokoro-v1.0.onnx"
    voices_path = Path(voices_env).expanduser() if voices_env else DEFAULT_KOKORO_CACHE_DIR / "voices-v1.0.bin"
    if not model_path.is_file() or not voices_path.is_file():
        raise RuntimeError(
            "Kokoro ONNX model files were not found.\n"
            f"Expected:\n  - {model_path}\n  - {voices_path}\n"
            f"Download kokoro-v1.0.onnx and voices-v1.0.bin from {KOKORO_RELEASES_URL} "
            "or set KOKORO_MODEL_PATH and KOKORO_VOICES_PATH in .env."
        )
    return model_path, voices_path


def _float_to_int16(samples: np.ndarray) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float32)
    return np.clip(arr * 32767.0, -32768, 32767).astype(np.int16)


@register_tts_provider
class KokoroTTSProvider(BaseTTSProvider):
    name = "kokoro"
    display_name = "Kokoro-ONNX (local offline, no key)"
    requires_api_key = False
    env_vars = ()
    supports_continuous = False
    default_model = "kokoro-v1.0-onnx"
    notes = "Runs 100% locally via ONNX Runtime. Install: pip install kokoro-onnx soundfile (plus espeak-ng)."
    default_voices = {
        "en-US": {
            "blur-card": "am_michael",
            "fullbleed-noir": "am_adam",
            "kinetic-action": "af_heart",
            "default": "am_michael",
        },
        "pt-BR": {
            "blur-card": "pm_alex",
            "fullbleed-noir": "pm_santa",
            "kinetic-action": "pf_dora",
            "default": "pm_alex",
        },
    }

    def __init__(self, kokoro_client=None):
        self._kokoro = kokoro_client

    def _get_client(self):
        if self._kokoro is not None:
            return self._kokoro
        try:
            from kokoro_onnx import Kokoro  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "kokoro-onnx is not installed. Run: python -m pip install kokoro-onnx soundfile"
            ) from exc
        model_path, voices_path = _resolve_kokoro_files()
        self._kokoro = Kokoro(str(model_path), str(voices_path))
        return self._kokoro

    def synthesize(
        self,
        beats: Sequence[ScriptBeat],
        *,
        language: str = "en-US",
        preset: str = "kinetic-action",
        voice: str | None = None,
        model: str | None = None,
        mode: str = "per-beat",
        lite: bool = False,
        logger=None,
    ) -> TTSSynthesisOutput:
        chosen_voice = self.resolve_voice(language=language, preset=preset, explicit_voice=voice)
        lang_code = _LANG_MAP.get(language.strip().lower(), _LANG_MAP.get(language.strip().lower().split("-")[0], "en-us"))
        client = self._get_client()

        beat_audios: list[TTSBeatAudio] = []
        for idx, beat in enumerate(beats, start=1):
            if logger:
                logger.info(
                    "Synthesizing beat %d/%d (%s, voice=%s, lang=%s) with Kokoro-ONNX...",
                    idx, len(beats), beat.beat_id, chosen_voice, lang_code,
                )
            raw_samples, sr = client.create(beat.text, voice=chosen_voice, speed=1.0, lang=lang_code)
            samples = _float_to_int16(raw_samples)
            samples = resample_to_sr(samples, int(sr), SAMPLE_RATE)
            beat_audios.append(TTSBeatAudio(beat_id=beat.beat_id, samples=samples, sample_rate=SAMPLE_RATE))

        return TTSSynthesisOutput(
            samples=np.concatenate([b.samples for b in beat_audios]) if beat_audios else np.zeros(0, dtype=np.int16),
            sample_rate=SAMPLE_RATE,
            mode_used="per-beat",
            voice_used=chosen_voice,
            model_used=self.default_model,
            beat_audios=beat_audios,
        )
