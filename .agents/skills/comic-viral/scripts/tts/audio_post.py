"""Audio decoding, resampling, dead-silence trimming, and tempo adjustment helpers."""
from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from .base import SAMPLE_RATE


def pcm_bytes_to_int16(audio_bytes: bytes, default_sr: int = SAMPLE_RATE) -> tuple[np.ndarray, int]:
    """Decode raw int16 PCM bytes or RIFF/WAVE container bytes into mono int16 samples."""
    if audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            sr = wf.getframerate()
            channels = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
            samples = np.frombuffer(raw, dtype=np.int16)
            if channels > 1:
                samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
            return samples, sr
    return np.frombuffer(audio_bytes, dtype=np.int16).copy(), default_sr


def decode_audio_bytes_to_int16(
    audio_bytes: bytes,
    *,
    suffix: str = ".mp3",
    target_sr: int = SAMPLE_RATE,
) -> tuple[np.ndarray, int]:
    """Decode MP3/OGG/WAV/FLAC bytes to mono int16 PCM using FFmpeg (or wave for WAV)."""
    if audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        samples, sr = pcm_bytes_to_int16(audio_bytes, default_sr=target_sr)
        return resample_to_sr(samples, sr, target_sr), target_sr

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg is required on PATH to decode compressed TTS audio (e.g. MP3 from Edge-TTS)."
        )
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp_in:
        tmp_in.write(audio_bytes)
        in_path = Path(tmp_in.name)
    out_path = in_path.with_suffix(".decoded.wav")
    try:
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(in_path),
            "-ar", str(target_sr), "-ac", "1", "-c:a", "pcm_s16le",
            str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not out_path.is_file():
            raise RuntimeError(f"FFmpeg audio decode failed: {proc.stderr[-300:]}")
        return pcm_bytes_to_int16(out_path.read_bytes(), default_sr=target_sr)
    finally:
        in_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


def resample_to_sr(samples: np.ndarray, sr: int, target_sr: int = SAMPLE_RATE) -> np.ndarray:
    """Linearly resample mono int16 PCM audio when sample rate differs from target."""
    if sr == target_sr or samples.size == 0:
        return samples
    new_len = int(round(len(samples) * target_sr / float(sr)))
    old_x = np.linspace(0.0, 1.0, len(samples))
    new_x = np.linspace(0.0, 1.0, new_len)
    return np.interp(new_x, old_x, samples.astype(np.float32)).astype(np.int16)


def write_wav_mono_16(path: Path, samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.astype(np.int16).tobytes())


def trim_dead_silence(
    samples: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    threshold_db: float = -40.0,
    max_internal_silence_ms: int = 120,
    keep_silence_ms: int = 28,
    edge_pad_ms: int = 18,
) -> np.ndarray:
    """Tightly trim dead air for high-retention vertical storytelling flow."""
    if samples.size == 0:
        return samples
    frame_len = max(1, int(sample_rate * 0.01))
    num_frames = len(samples) // frame_len
    if num_frames < 4:
        return samples
    framed = samples[: num_frames * frame_len].astype(np.float32).reshape(num_frames, frame_len) / 32768.0
    rms = np.sqrt(np.mean(framed ** 2, axis=1) + 1e-12)
    is_voice = rms >= (10 ** (threshold_db / 20.0))
    if not np.any(is_voice):
        return samples

    first_v = int(np.argmax(is_voice))
    last_v = int(num_frames - 1 - np.argmax(is_voice[::-1]))
    pad_frames = max(1, edge_pad_ms // 10)
    start_f = max(0, first_v - pad_frames)
    end_f = min(num_frames, last_v + pad_frames + 1)

    max_sil_frames = max(1, max_internal_silence_ms // 10)
    keep_sil_frames = max(1, keep_silence_ms // 10)

    out_chunks: list[np.ndarray] = []
    sil_run = 0
    for f_idx in range(start_f, end_f):
        chunk = samples[f_idx * frame_len : (f_idx + 1) * frame_len]
        if is_voice[f_idx]:
            sil_run = 0
            out_chunks.append(chunk)
        else:
            sil_run += 1
            if sil_run <= max_sil_frames:
                out_chunks.append(chunk)
            elif sil_run == max_sil_frames + 1:
                drop_count = max_sil_frames - keep_sil_frames
                if drop_count > 0:
                    del out_chunks[-drop_count:]
    return np.concatenate(out_chunks) if out_chunks else samples


def apply_atempo(wav_path: Path, speed: float, logger) -> None:
    """Adjust narration playback speed cleanly without altering pitch."""
    if abs(speed - 1.0) < 0.01:
        return
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        logger.warning("ffmpeg not found; keeping playback speed at 1.0x.")
        return
    tmp = wav_path.with_suffix(".speed.wav")
    atempo_val = max(0.5, min(2.0, speed))
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(wav_path),
        "-af", f"atempo={atempo_val:.3f}",
        "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
        str(tmp),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode == 0 and tmp.is_file():
        tmp.replace(wav_path)
        logger.info("Adjusted narration speed via atempo=%.2fx.", atempo_val)
    else:
        tmp.unlink(missing_ok=True)
        logger.warning("atempo failed (%s); keeping 1.0x.", proc.stderr[-200:])
