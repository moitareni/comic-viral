#!/usr/bin/env python3
"""Phase 4a: Modular multi-provider TTS narration generator.

Supports 6 pluggable providers:
- gemini      (Google Gemini 3.8 TTS via v1beta + speech_metadata)
- edge        (Free Microsoft Edge neural voices, native word timestamps, no API key)
- kokoro      (Local offline Kokoro-82M ONNX, no API key)
- elevenlabs  (ElevenLabs REST API, multilingual v2)
- azure       (Microsoft Azure AI Speech REST SSML)
- openai      (OpenAI TTS API, gpt-4o-mini-tts / tts-1)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import resolve_project_dir, to_posix_rel
from common.logging_utils import get_logger
from common.schemas import (
    BeatTimingEntry,
    BeatsTimingFile,
    ScriptBeat,
    ScriptFile,
    WordTimestampsFile,
    load_json_model,
    save_json_model,
    should_skip_output,
)
from tts.audio_post import apply_atempo, trim_dead_silence, write_wav_mono_16
from tts.base import SAMPLE_RATE
from tts.registry import get_provider, list_providers


def synthesize_beat_dry_run_tone(beat: ScriptBeat, wpm: int = 185) -> tuple[np.ndarray, int]:
    """Generate a deterministic placeholder voice tone for offline smoke tests."""
    words = max(1, len(beat.text.split()))
    dur_s = max(0.7, min(6.0, words / (max(120, wpm) / 60.0)))
    t = np.linspace(0.0, dur_s, int(SAMPLE_RATE * dur_s), endpoint=False)
    carrier = 0.28 * np.sin(2 * math.pi * 210.0 * t) + 0.14 * np.sin(2 * math.pi * 420.0 * t)
    env = 0.45 + 0.55 * np.maximum(0.0, np.sin(2 * math.pi * (words / dur_s * 1.8) * t))
    fade = np.minimum(1.0, np.minimum(t * 25.0, (dur_s - t) * 25.0))
    return np.clip(carrier * env * fade * 32767.0, -32767, 32767).astype(np.int16), SAMPLE_RATE


def _print_providers() -> None:
    print("Available TTS providers:")
    for prov in list_providers():
        key_info = f"requires {', '.join(prov.env_vars)}" if prov.requires_api_key else "no API key required"
        print(f"  - {prov.name:<11} {prov.display_name} ({key_info})")
        if prov.notes:
            print(f"                {prov.notes}")


def _print_voices(provider_name: str | None) -> None:
    targets = [get_provider(provider_name)] if provider_name else list_providers()
    for prov in targets:
        print(f"[{prov.name}] {prov.display_name}")
        for lang, mapping in prov.available_voices_summary().items():
            pairs = ", ".join(f"{preset}={vid}" for preset, vid in mapping.items())
            print(f"  {lang}: {pairs}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate 24 kHz mono narration using any of the 6 supported TTS providers."
    )
    parser.add_argument("--project", help="Project slug or directory path")
    parser.add_argument("--script", help="Custom path to 03_script.json")
    parser.add_argument(
        "--provider",
        choices=["gemini", "edge", "kokoro", "elevenlabs", "azure", "openai"],
        help="Override TTS provider (defaults to 03_script.json tts_provider or 'gemini')",
    )
    parser.add_argument("--language", help="BCP-47 language code, e.g. en-US or pt-BR")
    parser.add_argument("--voice", help="Explicit voice name/ID override")
    parser.add_argument("--model", help="Explicit provider model override")
    parser.add_argument("--mode", choices=["continuous", "per-beat"], default="continuous")
    parser.add_argument("--speed", type=float, default=1.08, help="Post-synthesis atempo factor (default: 1.08)")
    parser.add_argument("--max-silence-ms", type=int, default=120, help="Max internal silence before trimming")
    parser.add_argument("--keep-silence-ms", type=int, default=28, help="Silence retained after trimming")
    parser.add_argument("--lite", action="store_true", help="Use the provider's faster/lighter model if available")
    parser.add_argument("--no-trim", action="store_true", help="Disable dead-silence trimming")
    parser.add_argument("--dry-run-tone", action="store_true", help="Synthesize offline test tones instead of calling TTS")
    parser.add_argument("--list-providers", action="store_true", help="List all registered TTS providers and exit")
    parser.add_argument("--list-voices", action="store_true", help="List default en-US/pt-BR voices and exit")
    parser.add_argument("--force", action="store_true", help="Overwrite existing 04_voiceover.wav")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def _assign_beat_ids(words, timing_entries: list[BeatTimingEntry]) -> None:
    if not timing_entries:
        return
    for w in words:
        if w.beat_id:
            continue
        matched = next((b.beat_id for b in timing_entries if b.start_ms <= w.start_ms <= b.end_ms + 40), "")
        if not matched:
            matched = min(timing_entries, key=lambda b: abs(b.start_ms - w.start_ms)).beat_id
        w.beat_id = matched


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.list_providers:
        _print_providers()
        return 0
    if args.list_voices:
        _print_voices(args.provider)
        return 0

    logger = get_logger("tts_generator", args.verbose)
    if not args.project:
        logger.error("--project is required (unless using --list-providers or --list-voices).")
        return 2

    try:
        project_dir = resolve_project_dir(args.project)
        out_wav = project_dir / "04_voiceover.wav"
        timing_path = project_dir / "audio" / "beats_timing.json"
        provider_words_path = project_dir / "audio" / "provider_word_timestamps.json"
        if should_skip_output(out_wav, None, args.force) and should_skip_output(timing_path, BeatsTimingFile, args.force):
            logger.info("04_voiceover.wav and beats_timing.json already exist. Use --force to regenerate.")
            return 0

        script_path = Path(args.script) if args.script else project_dir / "03_script.json"
        if not script_path.is_file():
            logger.error("03_script.json not found at %s.", script_path)
            return 2
        script = load_json_model(script_path, ScriptFile)
        if not script.beats:
            logger.error("03_script.json contains no beats.")
            return 2

        provider_name = (args.provider or script.tts_provider or "gemini").lower()
        language = args.language or script.language or "en-US"
        voice_override = args.voice if args.voice is not None else script.voice
        model_override = args.model if args.model is not None else script.tts_model

        beats_dir = project_dir / "audio" / "beats"
        beats_dir.mkdir(parents=True, exist_ok=True)
        timing_entries: list[BeatTimingEntry] = []
        native_words = []
        mode_used = args.mode
        voice_used = voice_override or ""
        model_used = "dry-run-tone" if args.dry_run_tone else (model_override or "")

        if args.dry_run_tone:
            chunks = []
            cursor = 0
            for b in script.beats:
                s, _sr = synthesize_beat_dry_run_tone(b, script.estimated_wpm)
                bw = beats_dir / f"{b.beat_id}.wav"
                write_wav_mono_16(bw, s)
                st = int(round(cursor * 1000.0 / SAMPLE_RATE))
                en = int(round((cursor + len(s)) * 1000.0 / SAMPLE_RATE))
                timing_entries.append(
                    BeatTimingEntry(
                        beat_id=b.beat_id,
                        start_ms=st,
                        end_ms=en,
                        text=b.text,
                        wav_path=to_posix_rel(bw, project_dir),
                    )
                )
                chunks.append(s)
                cursor += len(s)
            write_wav_mono_16(out_wav, np.concatenate(chunks))
            mode_used = "dry-run-tone"
        else:
            provider = get_provider(provider_name)
            result = provider.synthesize(
                script.beats,
                language=language,
                preset=script.preset,
                voice=voice_override,
                model=model_override,
                mode=args.mode,
                lite=args.lite,
                logger=logger,
            )
            mode_used = result.mode_used
            voice_used = result.voice_used
            model_used = result.model_used
            native_words = list(result.word_timestamps)

            if result.beat_audios:
                chunks = []
                cursor = 0
                beat_by_id = {b.beat_id: b for b in script.beats}
                for idx, ba in enumerate(result.beat_audios):
                    beat_obj = beat_by_id.get(ba.beat_id)
                    s = ba.samples
                    if not args.no_trim:
                        s = trim_dead_silence(
                            s,
                            SAMPLE_RATE,
                            max_internal_silence_ms=args.max_silence_ms,
                            keep_silence_ms=args.keep_silence_ms,
                        )
                    bw = beats_dir / f"{ba.beat_id}.wav"
                    write_wav_mono_16(bw, s)
                    st = int(round(cursor * 1000.0 / SAMPLE_RATE))
                    en = int(round((cursor + len(s)) * 1000.0 / SAMPLE_RATE))
                    timing_entries.append(
                        BeatTimingEntry(
                            beat_id=ba.beat_id,
                            start_ms=st,
                            end_ms=max(st + 100, en),
                            text=beat_obj.text if beat_obj else "",
                            wav_path=to_posix_rel(bw, project_dir),
                        )
                    )
                    chunks.append(s)
                    cursor += len(s)
                    if idx < len(result.beat_audios) - 1 and beat_obj is not None:
                        gap_ms = max(25, beat_obj.dramatic_pause_ms)
                        gap = np.zeros(int(SAMPLE_RATE * gap_ms / 1000.0), dtype=np.int16)
                        chunks.append(gap)
                        cursor += len(gap)
                write_wav_mono_16(out_wav, np.concatenate(chunks))
                apply_atempo(out_wav, args.speed, logger)
                if abs(args.speed - 1.0) >= 0.01:
                    for te in timing_entries:
                        te.start_ms = int(round(te.start_ms / args.speed))
                        te.end_ms = max(te.start_ms + 40, int(round(te.end_ms / args.speed)))
            else:
                samples = result.samples
                if not args.no_trim:
                    samples = trim_dead_silence(
                        samples,
                        SAMPLE_RATE,
                        max_internal_silence_ms=args.max_silence_ms,
                        keep_silence_ms=args.keep_silence_ms,
                    )
                write_wav_mono_16(out_wav, samples)
                apply_atempo(out_wav, args.speed, logger)
                with wave.open(str(out_wav), "rb") as wf:
                    total_ms = int(round(wf.getnframes() * 1000.0 / max(1, wf.getframerate())))
                total_words = max(1, sum(len(b.text.split()) for b in script.beats))
                cursor_ms = 0.0
                for idx, b in enumerate(script.beats):
                    share = len(b.text.split()) / float(total_words)
                    end_ms = total_ms if idx == len(script.beats) - 1 else int(round(cursor_ms + total_ms * share))
                    timing_entries.append(
                        BeatTimingEntry(
                            beat_id=b.beat_id,
                            start_ms=int(round(cursor_ms)),
                            end_ms=max(int(round(cursor_ms)) + 100, end_ms),
                            text=b.text,
                        )
                    )
                    cursor_ms = end_ms

        with wave.open(str(out_wav), "rb") as wf:
            duration_ms = int(round(wf.getnframes() * 1000.0 / max(1, wf.getframerate())))

        total_w = sum(len(b.text.split()) for b in script.beats)
        real_wpm = total_w / max(0.01, duration_ms / 60000.0)
        timing_file = BeatsTimingFile(
            audio_path=to_posix_rel(out_wav, project_dir),
            sample_rate=SAMPLE_RATE,
            duration_ms=duration_ms,
            beats=timing_entries,
        )
        save_json_model(timing_path, timing_file)

        # Save native provider word timestamps (e.g. from Edge-TTS) when trimming did not warp offsets
        if native_words and args.no_trim:
            if abs(args.speed - 1.0) >= 0.01:
                for w in native_words:
                    w.start_ms = int(round(w.start_ms / args.speed))
                    w.end_ms = min(duration_ms, max(w.start_ms + 40, int(round(w.end_ms / args.speed))))
            _assign_beat_ids(native_words, timing_entries)
            save_json_model(
                provider_words_path,
                WordTimestampsFile(
                    audio_path=to_posix_rel(out_wav, project_dir),
                    duration_ms=duration_ms,
                    sample_rate=SAMPLE_RATE,
                    backend=f"{provider_name}-native",
                    beats=timing_entries,
                    words=native_words,
                ),
            )
            logger.info("Saved %d native provider word timestamp(s) to %s.", len(native_words), provider_words_path)
        elif provider_words_path.is_file() and args.force:
            provider_words_path.unlink(missing_ok=True)

        logger.info(
            "Voiceover saved to %s (%.2fs, %.0f WPM, provider=%s, voice=%s, model=%s, mode=%s).",
            out_wav,
            duration_ms / 1000.0,
            real_wpm,
            provider_name,
            voice_used or "default",
            model_used or "default",
            mode_used,
        )
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
