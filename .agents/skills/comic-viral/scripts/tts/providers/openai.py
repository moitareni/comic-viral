"""OpenAI TTS REST provider (gpt-4o-mini-tts / tts-1, forwards speech_style as instructions)."""
from __future__ import annotations

from typing import Sequence

import httpx
import numpy as np

from common.config import get_api_key
from common.schemas import ScriptBeat

from ..audio_post import pcm_bytes_to_int16, resample_to_sr
from ..base import SAMPLE_RATE, BaseTTSProvider, TTSBeatAudio, TTSSynthesisOutput
from ..registry import register_tts_provider

OPENAI_SPEECH_URL = "https://api.openai.com/v1/audio/speech"


@register_tts_provider
class OpenAITTSProvider(BaseTTSProvider):
    name = "openai"
    display_name = "OpenAI TTS API"
    requires_api_key = True
    env_vars = ("OPENAI_API_KEY",)
    supports_continuous = False
    default_model = "gpt-4o-mini-tts"
    lite_model = "tts-1"
    notes = "Supports per-beat delivery instructions with gpt-4o-mini-tts (no extra pip package needed)."
    default_voices = {
        "en-US": {
            "blur-card": "ash",
            "fullbleed-noir": "onyx",
            "kinetic-action": "echo",
            "default": "ash",
        },
        "pt-BR": {
            "blur-card": "ash",
            "fullbleed-noir": "onyx",
            "kinetic-action": "echo",
            "default": "ash",
        },
    }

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
        api_key = get_api_key("OPENAI_API_KEY", required=True)
        chosen_voice = self.resolve_voice(language=language, preset=preset, explicit_voice=voice)
        chosen_model = self.resolve_model(explicit_model=model, lite=lite)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        beat_audios: list[TTSBeatAudio] = []
        with httpx.Client(timeout=120.0) as client:
            for idx, beat in enumerate(beats, start=1):
                if logger:
                    logger.info(
                        "Synthesizing beat %d/%d (%s, voice=%s, model=%s) with OpenAI TTS...",
                        idx, len(beats), beat.beat_id, chosen_voice, chosen_model,
                    )
                payload: dict = {
                    "model": chosen_model,
                    "voice": chosen_voice,
                    "input": beat.text,
                    "response_format": "wav",
                }
                if "gpt-4o" in chosen_model and beat.speech_style:
                    payload["instructions"] = beat.speech_style
                resp = client.post(OPENAI_SPEECH_URL, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"OpenAI TTS failed (HTTP {resp.status_code}): {resp.text[:300]}"
                    )
                samples, sr = pcm_bytes_to_int16(resp.content, default_sr=SAMPLE_RATE)
                samples = resample_to_sr(samples, sr, SAMPLE_RATE)
                beat_audios.append(TTSBeatAudio(beat_id=beat.beat_id, samples=samples, sample_rate=SAMPLE_RATE))

        return TTSSynthesisOutput(
            samples=np.concatenate([b.samples for b in beat_audios]) if beat_audios else np.zeros(0, dtype=np.int16),
            sample_rate=SAMPLE_RATE,
            mode_used="per-beat",
            voice_used=chosen_voice,
            model_used=chosen_model,
            beat_audios=beat_audios,
        )
