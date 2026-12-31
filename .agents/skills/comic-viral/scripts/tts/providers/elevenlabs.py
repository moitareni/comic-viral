"""ElevenLabs REST TTS provider (direct httpx call, zero extra SDK required)."""
from __future__ import annotations

from typing import Sequence

import httpx
import numpy as np

from common.config import get_api_key
from common.schemas import ScriptBeat

from ..audio_post import pcm_bytes_to_int16, resample_to_sr
from ..base import SAMPLE_RATE, BaseTTSProvider, TTSBeatAudio, TTSSynthesisOutput
from ..registry import register_tts_provider

ELEVENLABS_BASE_URL = "https://api.elevenlabs.io/v1/text-to-speech"


@register_tts_provider
class ElevenLabsTTSProvider(BaseTTSProvider):
    name = "elevenlabs"
    display_name = "ElevenLabs TTS"
    requires_api_key = True
    env_vars = ("ELEVENLABS_API_KEY",)
    supports_continuous = False
    default_model = "eleven_multilingual_v2"
    lite_model = "eleven_flash_v2_5"
    notes = "High-expressiveness multilingual voices via REST (no extra pip package needed)."
    default_voices = {
        "en-US": {
            "blur-card": "pNInz6obpgDQGcFmaJgB",       # Adam
            "fullbleed-noir": "VR6AewLTigWG4xSOukaG",  # Arnold
            "kinetic-action": "TxGEqnHWrfWFTfGW9XjX",  # Josh
            "default": "pNInz6obpgDQGcFmaJgB",
        },
        "pt-BR": {
            "blur-card": "pNInz6obpgDQGcFmaJgB",
            "fullbleed-noir": "VR6AewLTigWG4xSOukaG",
            "kinetic-action": "TxGEqnHWrfWFTfGW9XjX",
            "default": "pNInz6obpgDQGcFmaJgB",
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
        api_key = get_api_key("ELEVENLABS_API_KEY", required=True)
        chosen_voice = self.resolve_voice(language=language, preset=preset, explicit_voice=voice)
        chosen_model = self.resolve_model(explicit_model=model, lite=lite)
        url = f"{ELEVENLABS_BASE_URL}/{chosen_voice}?output_format=pcm_24000"
        headers = {
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/octet-stream",
        }

        beat_audios: list[TTSBeatAudio] = []
        with httpx.Client(timeout=120.0) as client:
            for idx, beat in enumerate(beats, start=1):
                if logger:
                    logger.info(
                        "Synthesizing beat %d/%d (%s, voice=%s, model=%s) with ElevenLabs...",
                        idx, len(beats), beat.beat_id, chosen_voice, chosen_model,
                    )
                payload = {
                    "text": beat.text,
                    "model_id": chosen_model,
                }
                resp = client.post(url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"ElevenLabs TTS failed (HTTP {resp.status_code}): {resp.text[:300]}"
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
