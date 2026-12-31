"""Offline unit tests for the modular 6-provider TTS architecture."""
from __future__ import annotations

import io
import json
import sys
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest
import respx

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import tts_generator
from common.schemas import ScriptBeat, ScriptFile, save_json_model
from tts.providers.azure import build_azure_ssml
from tts.providers.edge import EdgeTTSProvider
from tts.providers.kokoro import KokoroTTSProvider
from tts.registry import get_provider, list_providers, resolve_default_voice


def _make_wav_bytes(samples: np.ndarray, sr: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.astype(np.int16).tobytes())
    return buf.getvalue()


def test_registry_lists_all_six_providers() -> None:
    names = {p.name for p in list_providers()}
    assert names == {"gemini", "edge", "kokoro", "elevenlabs", "azure", "openai"}


@pytest.mark.parametrize("provider_name", ["gemini", "edge", "kokoro", "elevenlabs", "azure", "openai"])
@pytest.mark.parametrize("language", ["en-US", "pt-BR"])
@pytest.mark.parametrize("preset", ["blur-card", "fullbleed-noir", "kinetic-action"])
def test_default_voice_resolution_en_and_pt(provider_name: str, language: str, preset: str) -> None:
    voice = resolve_default_voice(provider_name, language=language, preset=preset)
    assert isinstance(voice, str) and len(voice) > 0


def test_azure_ssml_escapes_xml_characters() -> None:
    ssml = build_azure_ssml('Batman & Robin <"test">', "en-US-DavisNeural", "en-US")
    assert "&amp;" in ssml
    assert "&lt;" in ssml
    assert 'xml:lang="en-US"' in ssml
    assert 'name="en-US-DavisNeural"' in ssml


@respx.mock
def test_elevenlabs_provider_rest_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-el-key")
    pcm = np.zeros(2400, dtype=np.int16).tobytes()
    route = respx.post("https://api.elevenlabs.io/v1/text-to-speech/pNInz6obpgDQGcFmaJgB?output_format=pcm_24000").mock(
        return_value=httpx.Response(200, content=pcm)
    )
    prov = get_provider("elevenlabs")
    out = prov.synthesize([ScriptBeat(beat_id="b01", text="Hello comics.")], language="en-US", preset="blur-card")
    assert route.call_count == 1
    assert route.calls[0].request.headers["xi-api-key"] == "test-el-key"
    assert out.samples.size == 2400
    assert out.voice_used == "pNInz6obpgDQGcFmaJgB"


@respx.mock
def test_azure_provider_rest_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AZURE_SPEECH_KEY", "test-az-key")
    monkeypatch.setenv("AZURE_SPEECH_REGION", "eastus")
    wav_bytes = _make_wav_bytes(np.zeros(2400, dtype=np.int16), sr=24000)
    route = respx.post("https://eastus.tts.speech.microsoft.com/cognitiveservices/v1").mock(
        return_value=httpx.Response(200, content=wav_bytes)
    )
    prov = get_provider("azure")
    out = prov.synthesize([ScriptBeat(beat_id="b01", text="Olá quadrinhos!")], language="pt-BR", preset="fullbleed-noir")
    assert route.call_count == 1
    assert route.calls[0].request.headers["Ocp-Apim-Subscription-Key"] == "test-az-key"
    assert b"pt-BR-FabioNeural" in route.calls[0].request.content
    assert out.samples.size == 2400


@respx.mock
def test_openai_provider_forwards_instructions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-oa-key")
    wav_bytes = _make_wav_bytes(np.zeros(2400, dtype=np.int16), sr=24000)
    route = respx.post("https://api.openai.com/v1/audio/speech").mock(
        return_value=httpx.Response(200, content=wav_bytes)
    )
    prov = get_provider("openai")
    out = prov.synthesize(
        [ScriptBeat(beat_id="b01", text="Dramatic turn.", speech_style="whispered suspense")],
        language="en-US",
        preset="kinetic-action",
    )
    assert route.call_count == 1
    assert route.calls[0].request.headers["Authorization"] == "Bearer test-oa-key"
    payload = json.loads(route.calls[0].request.content.decode("utf-8"))
    assert payload["instructions"] == "whispered suspense"
    assert payload["voice"] == "echo"
    assert out.voice_used == "echo"
    assert out.samples.size == 2400


def test_edge_boundary_conversion() -> None:
    words = EdgeTTSProvider._boundaries_to_timestamps(
        [
            {"type": "WordBoundary", "text": "Hello", "offset": 1_000_000, "duration": 2_500_000},
            {"type": "WordBoundary", "text": "world", "offset": 4_000_000, "duration": 3_000_000},
        ],
        offset_ms=500,
        beat_id="b01",
    )
    assert len(words) == 2
    assert words[0].word == "Hello"
    assert words[0].start_ms == 600
    assert words[0].end_ms == 850
    assert words[1].start_ms == 900
    assert words[1].end_ms == 1200


def test_kokoro_provider_with_stubbed_client() -> None:
    class _StubKokoro:
        def create(self, text: str, voice: str, speed: float, lang: str):
            assert voice == "pf_dora"
            assert lang == "pt-br"
            return np.zeros(1200, dtype=np.float32), 24000

    prov = KokoroTTSProvider(kokoro_client=_StubKokoro())
    out = prov.synthesize(
        [ScriptBeat(beat_id="b01", text="Oi")],
        language="pt-BR",
        preset="kinetic-action",
    )
    assert out.samples.size == 1200
    assert out.voice_used == "pf_dora"


def test_tts_generator_cli_list_and_dry_run(tmp_path: Path, capsys) -> None:
    assert tts_generator.main(["--list-providers"]) == 0
    stdout = capsys.readouterr().out
    for name in ("gemini", "edge", "kokoro", "elevenlabs", "azure", "openai"):
        assert name in stdout

    script = ScriptFile(
        project_slug="dry-run",
        comic_title="Demo",
        title="Demo Short",
        language="en-US",
        tts_provider="edge",
        beats=[ScriptBeat(beat_id="b01", text="Testing offline synthesis.")],
    )
    save_json_model(tmp_path / "03_script.json", script)
    assert tts_generator.main(["--project", str(tmp_path), "--dry-run-tone"]) == 0
    assert (tmp_path / "04_voiceover.wav").is_file()
    assert (tmp_path / "audio" / "beats_timing.json").is_file()
