#!/usr/bin/env python3
"""Phase 4b: Word-level timestamps via gemini-transcribe-1, provider native timestamps, or fallbacks.

Fallback order when --backend auto:
1. gemini-transcribe-1 (only when GEMINI_API_KEY is set)
2. provider (audio/provider_word_timestamps.json, e.g. from Edge-TTS with --no-trim)
3. faster-whisper (if installed locally)
4. proportional character-weighted alignment (deterministic offline fallback)
"""
from __future__ import annotations

import argparse
import re
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import get_api_key, get_gemini_client, resolve_project_dir, to_posix_rel
from common.logging_utils import get_logger
from common.schemas import (
    BeatTimingEntry,
    BeatsTimingFile,
    DossierFile,
    ScriptFile,
    WordTimestamp,
    WordTimestampsFile,
    load_json_model,
    save_json_model,
    should_skip_output,
)


def parse_offset_ms(offset: str | int | float | None) -> int:
    """Convert protobuf-style duration strings like '1.240s' or numeric values to ms."""
    if offset is None:
        return 0
    if isinstance(offset, (int, float)):
        return int(round(float(offset) * 1000.0))
    s = str(offset).strip()
    if s.endswith("ms"):
        return int(round(float(s[:-2])))
    if s.endswith("s"):
        return int(round(float(s[:-1]) * 1000.0))
    return int(round(float(s) * 1000.0))


def get_wav_duration_ms(wav_path: Path) -> tuple[int, int]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        frames = wf.getnframes()
        return int(round(frames * 1000.0 / max(1, sr))), sr


def collect_custom_vocab(project_dir: Path, script: ScriptFile | None) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    dossier_path = project_dir / "01_dossier.json"
    if dossier_path.is_file():
        try:
            dossier = load_json_model(dossier_path, DossierFile)
            for term in dossier.custom_vocabulary:
                t = term.strip()
                if t and t.lower() not in seen:
                    terms.append(t)
                    seen.add(t.lower())
            if dossier.comic_title and dossier.comic_title.lower() not in seen:
                terms.append(dossier.comic_title)
                seen.add(dossier.comic_title.lower())
        except Exception:
            pass
    if script:
        for beat in script.beats:
            for tok in re.findall(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç0-9\-']{2,}\b", beat.text):
                if tok.lower() not in seen:
                    terms.append(tok)
                    seen.add(tok.lower())
    return terms[:1000]


def assign_beat_id(start_ms: int, beats: list[BeatTimingEntry]) -> str:
    for beat in beats:
        if beat.start_ms <= start_ms <= beat.end_ms + 40:
            return beat.beat_id
    if beats:
        return min(beats, key=lambda b: abs(b.start_ms - start_ms)).beat_id
    return ""


def align_gemini_transcribe(
    wav_path: Path,
    custom_vocab: list[str],
    beats: list[BeatTimingEntry],
    language: str,
    logger,
) -> list[WordTimestamp]:
    client = get_gemini_client(v1beta=True, timeout_ms=180_000)
    logger.info("Uploading %s and transcribing with gemini-transcribe-1 (%d vocab terms)...", wav_path.name, len(custom_vocab))
    audio_file = client.files.upload(file=str(wav_path))

    tx_config: dict = {
        "mode": {
            "type": "verbatim",
            "timestamp_granularities": ["word"],
        },
        "language_codes": [language],
    }
    if custom_vocab:
        tx_config["custom_vocabulary"] = custom_vocab

    interaction = client.interactions.create(
        model="gemini-transcribe-1",
        input=[{"type": "audio", "uri": audio_file.uri, "mime_type": audio_file.mime_type or "audio/wav"}],
        generation_config={"transcription_config": tx_config},
    )

    words: list[WordTimestamp] = []
    for step in getattr(interaction, "steps", None) or []:
        if getattr(step, "type", None) != "model_output":
            continue
        for block in getattr(step, "content", None) or []:
            if getattr(block, "type", None) != "text":
                continue
            block_text = getattr(block, "text", "") or ""
            block_bytes = block_text.encode("utf-8")
            for ann in getattr(block, "annotations", None) or []:
                ann_type = getattr(ann, "type", None) or (ann.get("type") if isinstance(ann, dict) else None)
                if ann_type != "word_info":
                    continue
                if isinstance(ann, dict):
                    w_text = ann.get("text")
                    s_off = ann.get("start_offset")
                    e_off = ann.get("end_offset")
                    s_idx = ann.get("start_index")
                    e_idx = ann.get("end_index")
                else:
                    w_text = getattr(ann, "text", None)
                    s_off = getattr(ann, "start_offset", None)
                    e_off = getattr(ann, "end_offset", None)
                    s_idx = getattr(ann, "start_index", None)
                    e_idx = getattr(ann, "end_index", None)
                if not w_text and s_idx is not None and e_idx is not None:
                    try:
                        w_text = block_bytes[int(s_idx) : int(e_idx)].decode("utf-8", errors="ignore")
                    except Exception:
                        w_text = ""
                w_text = (w_text or "").strip()
                if not w_text:
                    continue
                s_ms = parse_offset_ms(s_off)
                e_ms = max(s_ms + 40, parse_offset_ms(e_off))
                words.append(
                    WordTimestamp(
                        word=w_text,
                        start_ms=s_ms,
                        end_ms=e_ms,
                        beat_id=assign_beat_id(s_ms, beats),
                        confidence=1.0,
                    )
                )
    if not words:
        raise RuntimeError("gemini-transcribe-1 returned no word_info annotations.")
    return words


def align_provider_native(project_dir: Path, logger) -> tuple[list[WordTimestamp], str]:
    prov_path = project_dir / "audio" / "provider_word_timestamps.json"
    if not prov_path.is_file():
        raise FileNotFoundError(f"Native provider timestamps not found at {prov_path}")
    data = load_json_model(prov_path, WordTimestampsFile)
    if not data.words:
        raise RuntimeError("provider_word_timestamps.json contains no words.")
    logger.info("Loaded %d native provider timestamp(s) from %s.", len(data.words), prov_path.name)
    return data.words, data.backend


def align_faster_whisper(wav_path: Path, beats: list[BeatTimingEntry], language: str, logger) -> list[WordTimestamp]:
    from faster_whisper import WhisperModel  # type: ignore

    lang_short = language.split("-")[0]
    logger.info("Transcribing locally with faster-whisper (lang=%s)...", lang_short)
    model = WhisperModel("small", device="auto", compute_type="int8")
    segments, _ = model.transcribe(str(wav_path), language=lang_short, word_timestamps=True)
    words: list[WordTimestamp] = []
    for seg in segments:
        for w in seg.words or []:
            text = (w.word or "").strip()
            if not text:
                continue
            s_ms = int(round(w.start * 1000.0))
            e_ms = max(s_ms + 40, int(round(w.end * 1000.0)))
            words.append(
                WordTimestamp(
                    word=text,
                    start_ms=s_ms,
                    end_ms=e_ms,
                    beat_id=assign_beat_id(s_ms, beats),
                    confidence=round(float(getattr(w, "probability", 0.9)), 3),
                )
            )
    return words


def align_proportional(script: ScriptFile, beats: list[BeatTimingEntry], duration_ms: int) -> list[WordTimestamp]:
    """Deterministic fallback distributing word timings proportionally by character length."""
    if not beats:
        total_text = " ".join(b.text for b in script.beats)
        beats = [BeatTimingEntry(beat_id="b01", start_ms=0, end_ms=duration_ms, text=total_text)]
    words: list[WordTimestamp] = []
    for beat in beats:
        clean_text = re.sub(r"<[^>]+>", " ", beat.text)
        tokens = [t for t in clean_text.split() if t]
        if not tokens:
            continue
        weights = [max(2, len(re.sub(r"[^A-Za-z0-9ÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]", "", t))) for t in tokens]
        total_w = float(sum(weights))
        span = max(len(tokens) * 50, beat.end_ms - beat.start_ms)
        cursor = float(beat.start_ms)
        for tok, wgt in zip(tokens, weights):
            dur = span * (wgt / total_w)
            s_ms = int(round(cursor))
            e_ms = int(round(cursor + dur))
            if e_ms <= s_ms:
                e_ms = s_ms + 40
            words.append(
                WordTimestamp(
                    word=tok,
                    start_ms=s_ms,
                    end_ms=min(duration_ms, e_ms),
                    beat_id=beat.beat_id,
                    confidence=1.0,
                )
            )
            cursor += dur
    return words


def repair_anomalous_gaps(words: list[WordTimestamp], duration_ms: int, logger) -> list[WordTimestamp]:
    """Smooth out rare compression glitches (gap > 1400ms between consecutive words)."""
    if len(words) < 2:
        return words
    fixed = list(words)
    i = 0
    repaired_runs = 0
    while i < len(fixed) - 1:
        gap = fixed[i + 1].start_ms - fixed[i].end_ms
        if gap > 1400:
            j = i
            while j > 0 and (fixed[j].end_ms - fixed[j].start_ms) <= 180 and (fixed[j].start_ms - fixed[j - 1].end_ms) < 200:
                j -= 1
            win_start = fixed[j].start_ms
            win_end = min(duration_ms, fixed[i + 1].start_ms - 40)
            cluster = fixed[j : i + 1]
            if len(cluster) >= 2 and win_end > win_start + len(cluster) * 80:
                weights = [max(2, len(re.sub(r"[^A-Za-z0-9ÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]", "", w.word))) for w in cluster]
                tot = float(sum(weights))
                cur = float(win_start)
                span = float(win_end - win_start)
                for w, wgt in zip(cluster, weights):
                    d = span * (wgt / tot)
                    w.start_ms = int(round(cur))
                    w.end_ms = max(w.start_ms + 40, int(round(cur + d)))
                    cur += d
                repaired_runs += 1
                logger.warning("Re-anchoring compressed cluster (%d words at %d..%dms, gap=%dms).", len(cluster), win_start, win_end, gap)
        i += 1
    if repaired_runs:
        logger.info("Timestamp auto-repair applied %d fix(es).", repaired_runs)
    return fixed


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate 04_word_timestamps.json via gemini-transcribe-1, provider timestamps, faster-whisper, or proportional fallback."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--backend", choices=["auto", "gemini", "provider", "whisper", "proportional"], default="auto")
    parser.add_argument("--language", help="BCP-47 language code (defaults to 03_script.json language or 'en-US')")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("align_audio", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        out_path = project_dir / "04_word_timestamps.json"
        if should_skip_output(out_path, WordTimestampsFile, args.force):
            logger.info("04_word_timestamps.json already exists and is valid. Use --force to regenerate.")
            return 0

        wav_path = project_dir / "04_voiceover.wav"
        if not wav_path.is_file():
            logger.error("04_voiceover.wav not found at %s.", wav_path)
            return 2

        duration_ms, sample_rate = get_wav_duration_ms(wav_path)
        script = None
        script_path = project_dir / "03_script.json"
        if script_path.is_file():
            script = load_json_model(script_path, ScriptFile)

        language = args.language or (script.language if script and script.language else "en-US")

        beats: list[BeatTimingEntry] = []
        timing_path = project_dir / "audio" / "beats_timing.json"
        if timing_path.is_file():
            beats = load_json_model(timing_path, BeatsTimingFile).beats

        custom_vocab = collect_custom_vocab(project_dir, script)
        words: list[WordTimestamp] = []
        used_backend = args.backend

        if args.backend in {"auto", "gemini"}:
            if args.backend == "auto" and not get_api_key("GEMINI_API_KEY"):
                logger.info("GEMINI_API_KEY not set; skipping gemini-transcribe-1.")
            else:
                try:
                    words = align_gemini_transcribe(wav_path, custom_vocab, beats, language, logger)
                    used_backend = "gemini-transcribe-1"
                except Exception as exc:
                    if args.backend == "gemini":
                        raise
                    logger.warning("gemini-transcribe-1 failed (%s). Trying fallback.", exc)

        if not words and args.backend in {"auto", "provider"}:
            try:
                words, used_backend = align_provider_native(project_dir, logger)
            except Exception as exc:
                if args.backend == "provider":
                    raise
                logger.debug("Native provider timestamps unavailable (%s).", exc)

        if not words and args.backend in {"auto", "whisper"}:
            try:
                words = align_faster_whisper(wav_path, beats, language, logger)
                used_backend = "faster-whisper"
            except Exception as exc:
                if args.backend == "whisper":
                    raise
                logger.warning("faster-whisper unavailable (%s). Using proportional alignment.", exc)

        if not words and args.backend in {"auto", "proportional"}:
            if script is None:
                raise RuntimeError("03_script.json is required for proportional alignment.")
            words = align_proportional(script, beats, duration_ms)
            used_backend = "proportional"

        if used_backend == "gemini-transcribe-1":
            words = repair_anomalous_gaps(words, duration_ms, logger)

        result = WordTimestampsFile(
            audio_path=to_posix_rel(wav_path, project_dir),
            duration_ms=duration_ms,
            sample_rate=sample_rate,
            backend=used_backend,
            custom_vocabulary_used=custom_vocab if used_backend == "gemini-transcribe-1" else [],
            beats=beats,
            words=words,
        )
        save_json_model(out_path, result)
        logger.info("Timestamps saved to %s (%d words, backend=%s, lang=%s).", out_path, len(words), used_backend, language)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
