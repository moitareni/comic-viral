"""Google Gemini 3.8 TTS provider (v1beta + speech_metadata, supports continuous prosody)."""
from __future__ import annotations

import base64
from typing import Sequence

import numpy as np

from common.config import get_gemini_client
from common.schemas import ScriptBeat

from ..audio_post import pcm_bytes_to_int16, resample_to_sr
from ..base import SAMPLE_RATE, BaseTTSProvider, TTSBeatAudio, TTSSynthesisOutput
from ..registry import register_tts_provider


@register_tts_provider
class GeminiTTSProvider(BaseTTSProvider):
    name = "gemini"
    display_name = "Google Gemini 3.8 TTS"
    requires_api_key = True
    env_vars = ("GEMINI_API_KEY",)
    supports_continuous = True
    default_model = "gemini-3.8-flash-tts"
    lite_model = "gemini-3.8-flash-lite-tts"
    notes = "Supports continuous multi-beat prosody and per-beat speech_style cues."
    default_voices = {
        "en-US": {
            "blur-card": "Puck",
            "fullbleed-noir": "Orus",
            "kinetic-action": "Fenrir",
            "default": "Puck",
        },
        "pt-BR": {
            "blur-card": "Puck",
            "fullbleed-noir": "Orus",
            "kinetic-action": "Fenrir",
            "default": "Puck",
        },
    }

    @staticmethod
    def _call_gemini(client, model: str, voice: str, beats: Sequence[ScriptBeat]) -> tuple[np.ndarray, int]:
        content_items = []
        for beat in beats:
            meta: dict = {"type": "speech_metadata", "style": beat.speech_style}
            if beat.speaker:
                meta["speaker"] = beat.speaker
            content_items.append({
                "type": "text",
                "text": beat.text,
                "annotations": [meta],
            })
        interaction = client.interactions.create(
            model=model,
            input=[{"type": "user_input", "content": content_items}],
            response_format={
                "type": "audio",
                "mime_type": "audio/l16",
                "sample_rate": SAMPLE_RATE,
            },
            generation_config={"speech_config": [{"voice": voice}]},
        )
        if not interaction.output_audio or not interaction.output_audio.data:
            raise RuntimeError("Gemini TTS returned no audio data.")
        samples, sr = pcm_bytes_to_int16(base64.b64decode(interaction.output_audio.data), default_sr=SAMPLE_RATE)
        return resample_to_sr(samples, sr, SAMPLE_RATE), SAMPLE_RATE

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
        chosen_voice = self.resolve_voice(language=language, preset=preset, explicit_voice=voice)
        chosen_model = self.resolve_model(explicit_model=model, lite=lite)
        client = get_gemini_client(v1beta=True, timeout_ms=180_000)

        if mode == "continuous":
            if logger:
                logger.info(
                    "Synthesizing %d beat(s) continuously with Gemini TTS (voice=%s, model=%s)...",
                    len(beats), chosen_voice, chosen_model,
                )
            try:
                samples, sr = self._call_gemini(client, chosen_model, chosen_voice, beats)
                return TTSSynthesisOutput(
                    samples=samples,
                    sample_rate=sr,
                    mode_used="continuous",
                    voice_used=chosen_voice,
                    model_used=chosen_model,
                )
            except Exception as exc:
                if logger:
                    logger.warning("Continuous Gemini synthesis failed (%s); falling back to per-beat.", exc)

        beat_audios: list[TTSBeatAudio] = []
        for idx, beat in enumerate(beats, start=1):
            if logger:
                logger.info(
                    "Synthesizing beat %d/%d (%s, voice=%s, model=%s)...",
                    idx, len(beats), beat.beat_id, chosen_voice, chosen_model,
                )
            samples, sr = self._call_gemini(client, chosen_model, chosen_voice, [beat])
            beat_audios.append(TTSBeatAudio(beat_id=beat.beat_id, samples=samples, sample_rate=sr))
        return TTSSynthesisOutput(
            samples=np.concatenate([b.samples for b in beat_audios]) if beat_audios else np.zeros(0, dtype=np.int16),
            sample_rate=SAMPLE_RATE,
            mode_used="per-beat",
            voice_used=chosen_voice,
            model_used=chosen_model,
            beat_audios=beat_audios,
        )
