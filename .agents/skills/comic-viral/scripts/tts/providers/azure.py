"""Microsoft Azure AI Speech REST TTS provider (SSML + httpx, zero extra SDK required)."""
from __future__ import annotations

from typing import Sequence
from xml.sax.saxutils import escape as xml_escape

import httpx
import numpy as np

from common.config import get_api_key
from common.schemas import ScriptBeat

from ..audio_post import pcm_bytes_to_int16, resample_to_sr
from ..base import SAMPLE_RATE, BaseTTSProvider, TTSBeatAudio, TTSSynthesisOutput
from ..registry import register_tts_provider


def build_azure_ssml(text: str, voice: str, language: str) -> str:
    """Build safe XML-escaped SSML payload for Azure AI Speech."""
    safe_lang = xml_escape(language or "en-US")
    safe_voice = xml_escape(voice)
    safe_text = xml_escape(text)
    return (
        f'<speak version="1.0" xml:lang="{safe_lang}">'
        f'<voice xml:lang="{safe_lang}" name="{safe_voice}">'
        f"{safe_text}"
        f"</voice></speak>"
    )


@register_tts_provider
class AzureTTSProvider(BaseTTSProvider):
    name = "azure"
    display_name = "Microsoft Azure AI Speech"
    requires_api_key = True
    env_vars = ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION")
    supports_continuous = False
    default_model = "azure-neural-ssml"
    notes = "Uses REST SSML with AZURE_SPEECH_KEY + AZURE_SPEECH_REGION (no extra pip package needed)."
    default_voices = {
        "en-US": {
            "blur-card": "en-US-AndrewMultilingualNeural",
            "fullbleed-noir": "en-US-ChristopherNeural",
            "kinetic-action": "en-US-DavisNeural",
            "default": "en-US-AndrewMultilingualNeural",
        },
        "pt-BR": {
            "blur-card": "pt-BR-AntonioNeural",
            "fullbleed-noir": "pt-BR-FabioNeural",
            "kinetic-action": "pt-BR-FranciscaNeural",
            "default": "pt-BR-AntonioNeural",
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
        api_key = get_api_key("AZURE_SPEECH_KEY", required=True)
        region = get_api_key("AZURE_SPEECH_REGION", required=True)
        chosen_voice = self.resolve_voice(language=language, preset=preset, explicit_voice=voice)
        url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
        headers = {
            "Ocp-Apim-Subscription-Key": api_key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
            "User-Agent": "ComicViral/2.0",
        }

        beat_audios: list[TTSBeatAudio] = []
        with httpx.Client(timeout=120.0) as client:
            for idx, beat in enumerate(beats, start=1):
                if logger:
                    logger.info(
                        "Synthesizing beat %d/%d (%s, voice=%s, region=%s) with Azure Speech...",
                        idx, len(beats), beat.beat_id, chosen_voice, region,
                    )
                ssml = build_azure_ssml(beat.text, chosen_voice, language)
                resp = client.post(url, headers=headers, content=ssml.encode("utf-8"))
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"Azure Speech TTS failed (HTTP {resp.status_code}): {resp.text[:300]}"
                    )
                samples, sr = pcm_bytes_to_int16(resp.content, default_sr=SAMPLE_RATE)
                samples = resample_to_sr(samples, sr, SAMPLE_RATE)
                beat_audios.append(TTSBeatAudio(beat_id=beat.beat_id, samples=samples, sample_rate=SAMPLE_RATE))

        return TTSSynthesisOutput(
            samples=np.concatenate([b.samples for b in beat_audios]) if beat_audios else np.zeros(0, dtype=np.int16),
            sample_rate=SAMPLE_RATE,
            mode_used="per-beat",
            voice_used=chosen_voice,
            model_used=self.default_model,
            beat_audios=beat_audios,
        )
