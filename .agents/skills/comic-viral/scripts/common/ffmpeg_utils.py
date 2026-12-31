"""Shared FFmpeg/ffprobe wrappers and pure perceptual loudness math."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from pathlib import Path

# Perceptual music loudness calibration constants (calibrated from the 8 curated tracks).
TARGET_HPF_LUFS = -16.0
TARGET_MID_RMS_DB = -21.0
MID_TRIM_WEIGHT = 0.95
MID_TRIM_MIN_DB = -3.5
MID_TRIM_MAX_DB = 8.5
TOTAL_GAIN_MIN_DB = -14.0
TOTAL_GAIN_MAX_DB = 12.0


def ffprobe_duration_s(media_path: Path) -> float:
    """Return media duration in seconds via ffprobe, with WAV header fallback."""
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            try:
                return float(proc.stdout.strip())
            except ValueError:
                pass
    if media_path.suffix.lower() == ".wav":
        with wave.open(str(media_path), "rb") as wf:
            return wf.getnframes() / float(max(1, wf.getframerate()))
    return 0.0


def has_audio_stream(media_path: Path) -> bool:
    """Return True if ffprobe detects at least one audio stream in media_path."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return False
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(media_path),
        ],
        capture_output=True,
        text=True,
    )
    return bool(proc.stdout.strip())


def parse_loudnorm_json(stderr_text: str) -> dict | None:
    """Extract and validate the last FFmpeg loudnorm JSON block from stderr."""
    matches = re.findall(r"\{[\s\S]*?\"input_i\"[\s\S]*?\}", stderr_text)
    if not matches:
        return None
    try:
        data = json.loads(matches[-1])
        for key in ("input_i", "input_tp", "input_lra", "input_thresh"):
            val = str(data.get(key, "")).lower()
            if "inf" in val or "nan" in val:
                return None
        return data
    except json.JSONDecodeError:
        return None


def compute_dark_tilt_db(hpf_lufs: float, raw_mid_rms: float) -> float:
    """Compute low-shelf trim (negative dB) for bass-heavy dark tracks."""
    darkness_db = hpf_lufs - raw_mid_rms
    return round(-min(5.0, max(0.0, (darkness_db - 6.2) * 0.95)), 2)


def compute_perceptual_gain_db(hpf_lufs: float, post_eq_mid_rms: float) -> float:
    """Compute clamped perceptual gain aligning HPF loudness and mid-band RMS."""
    base_gain = TARGET_HPF_LUFS - hpf_lufs
    mid_at_ref = post_eq_mid_rms + base_gain
    mid_trim = max(
        MID_TRIM_MIN_DB,
        min(MID_TRIM_MAX_DB, (TARGET_MID_RMS_DB - mid_at_ref) * MID_TRIM_WEIGHT),
    )
    return round(
        max(TOTAL_GAIN_MIN_DB, min(TOTAL_GAIN_MAX_DB, base_gain + mid_trim)),
        2,
    )


def run_loudnorm_two_pass(
    ffmpeg: str,
    pre_master: Path,
    final_out: Path,
    target_i: float,
    target_tp: float,
    target_lra: float,
    logger,
) -> dict:
    """Run FFmpeg EBU R128 two-pass linear loudnorm (with single-pass fallback)."""
    p1 = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(pre_master),
            "-af",
            f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    measured = parse_loudnorm_json(p1.stderr)
    if measured:
        logger.info(
            "Loudnorm pass 1: I=%s LUFS, TP=%s dBTP, LRA=%s",
            measured["input_i"],
            measured["input_tp"],
            measured["input_lra"],
        )
        af2 = (
            f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
            f":measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
            f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
            f":offset={measured['target_offset']}:linear=true:print_format=json"
        )
    else:
        logger.warning("Loudnorm pass 1 invalido; usando single-pass.")
        af2 = f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json"

    p2 = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(pre_master),
            "-af",
            af2,
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(final_out),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if p2.returncode != 0:
        raise RuntimeError(f"FFmpeg loudnorm pass 2 falhou: {p2.stderr[-400:]}")
    stats = parse_loudnorm_json(p2.stderr) or {}
    if stats:
        logger.info(
            "Master final medido: output_I=%s LUFS, output_TP=%s dBTP",
            stats.get("output_i", "?"),
            stats.get("output_tp", "?"),
        )
    return stats
