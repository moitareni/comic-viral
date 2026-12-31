"""Free Microsoft Edge neural TTS provider (no API key, native WordBoundary timestamps)."""
from __future__ import annotations

import asyncio
from typing import Sequence

import numpy as np

from common.schemas import ScriptBeat, WordTimestamp

from ..audio_post import decode_audio_bytes_to_int16
from ..base import SAMPLE_RATE, BaseTTSProvider, TTSBeatAudio, TTSSynthesisOutput
from ..registry import register_tts_provider


@register_tts_provider
class EdgeTTSProvider(BaseTTSProvider):
    name = "edge"
    display_name = "Microsoft Edge TTS (free, no key)"
    requires_api_key = False
    env_vars = ()
    supports_continuous = True
    default_model = "edge-neural"
    notes = "Free online neural voices with native word timestamps. Install: pip install edge-tts"
    default_voices = {
        "en-US": {
            "blur-card": "en-US-AndrewNeural",
            "fullbleed-noir": "en-US-ChristopherNeural",
            "kinetic-action": "en-US-BrianNeural",
            "default": "en-US-AndrewNeural",
        },
        "pt-BR": {
            "blur-card": "pt-BR-AntonioNeural",
            "fullbleed-noir": "pt-BR-AntonioNeural",
            "kinetic-action": "pt-BR-FranciscaNeural",
            "default": "pt-BR-AntonioNeural",
        },
    }

    @staticmethod
    async def _run_stream(text: str, voice: str) -> tuple[bytes, list[dict]]:
        try:
            import edge_tts  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "edge-tts is not installed. Run: python -m pip install edge-tts"
            ) from exc

        communicate = edge_tts.Communicate(text, voice)
        audio_chunks: list[bytes] = []
        boundaries: list[dict] = []
        async for event in communicate.stream():
            ev_type = event.get("type")
            if ev_type == "audio":
                data = event.get("data")
                if data:
                    audio_chunks.append(data)
            elif ev_type == "WordBoundary":
                boundaries.append(event)
        return b"".join(audio_chunks), boundaries

    @staticmethod
    def _boundaries_to_timestamps(
        boundaries: list[dict],
        *,
        offset_ms: int = 0,
        beat_id: str = "",
    ) -> list[WordTimestamp]:
        words: list[WordTimestamp] = []
        for ev in boundaries:
            word_text = str(ev.get("text") or "").strip()
            if not word_text:
                continue
            # Edge-TTS offsets and durations are in 100-nanosecond ticks (10,000 ticks = 1 ms)
            raw_off = float(ev.get("offset") or 0.0)
            raw_dur = float(ev.get("duration") or 0.0)
            s_ms = offset_ms + int(round(raw_off / 10_000.0))
            e_ms = max(s_ms + 40, offset_ms + int(round((raw_off + raw_dur) / 10_000.0)))
            words.append(
                WordTimestamp(
                    word=word_text,
                    start_ms=s_ms,
                    end_ms=e_ms,
                    beat_id=beat_id,
                    confidence=1.0,
                )
            )
        return words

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
        if mode == "continuous":
            full_text = " ".join(b.text.strip() for b in beats if b.text.strip())
            if logger:
                logger.info("Synthesizing %d beat(s) continuously with Edge-TTS (voice=%s)...", len(beats), chosen_voice)
            audio_bytes, boundaries = asyncio.run(self._run_stream(full_text, chosen_voice))
            samples, sr = decode_audio_bytes_to_int16(audio_bytes, suffix=".mp3", target_sr=SAMPLE_RATE)
            words = self._boundaries_to_timestamps(boundaries)
            return TTSSynthesisOutput(
                samples=samples,
                sample_rate=sr,
                mode_used="continuous",
                voice_used=chosen_voice,
                model_used=self.default_model,
                word_timestamps=words,
            )

        beat_audios: list[TTSBeatAudio] = []
        all_words: list[WordTimestamp] = []
        cursor_samples = 0
        for idx, beat in enumerate(beats, start=1):
            if logger:
                logger.info("Synthesizing beat %d/%d (%s, voice=%s) with Edge-TTS...", idx, len(beats), beat.beat_id, chosen_voice)
            audio_bytes, boundaries = asyncio.run(self._run_stream(beat.text, chosen_voice))
            samples, sr = decode_audio_bytes_to_int16(audio_bytes, suffix=".mp3", target_sr=SAMPLE_RATE)
            offset_ms = int(round(cursor_samples * 1000.0 / SAMPLE_RATE))
            all_words.extend(self._boundaries_to_timestamps(boundaries, offset_ms=offset_ms, beat_id=beat.beat_id))
            beat_audios.append(TTSBeatAudio(beat_id=beat.beat_id, samples=samples, sample_rate=sr))
            cursor_samples += len(samples)
        return TTSSynthesisOutput(
            samples=np.concatenate([b.samples for b in beat_audios]) if beat_audios else np.zeros(0, dtype=np.int16),
            sample_rate=SAMPLE_RATE,
            mode_used="per-beat",
            voice_used=chosen_voice,
            model_used=self.default_model,
            beat_audios=beat_audios,
            word_timestamps=all_words,
        )
