#!/usr/bin/env python3
"""Phase 6: FFmpeg audio mixer (-14 LUFS / <= -1.0 dBTP two-pass loudnorm).

Loads the primary curated library from ./audios/ (music/ + sfx/ + manifest.json)
respecting each track's start_s offset (-ss <start_s>), with fallback to
.agents/skills/comic-viral/assets/audio/.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import (
    ASSETS_AUDIO_DIR,
    AUDIO_MANIFEST_PATH,
    MUSIC_DIR,
    SFX_DIR,
    WORKSPACE_AUDIOS_DIR,
    WORKSPACE_AUDIO_MANIFEST,
    resolve_project_dir,
)
from common.ffmpeg_utils import (
    compute_dark_tilt_db,
    compute_perceptual_gain_db,
    ffprobe_duration_s as _ffprobe_duration_s,
    has_audio_stream as _has_audio_stream,
    parse_loudnorm_json as _parse_loudnorm_json,
    run_loudnorm_two_pass,
)
from common.logging_utils import get_logger
from common.schemas import AudioManifest, AudioMusicAsset, StoryboardFile, load_json_model, save_json_model


def _load_manifest_and_root() -> tuple[AudioManifest, Path, Path]:
    if WORKSPACE_AUDIO_MANIFEST.is_file():
        return load_json_model(WORKSPACE_AUDIO_MANIFEST, AudioManifest), WORKSPACE_AUDIOS_DIR, WORKSPACE_AUDIO_MANIFEST
    if AUDIO_MANIFEST_PATH.is_file():
        return load_json_model(AUDIO_MANIFEST_PATH, AudioManifest), ASSETS_AUDIO_DIR, AUDIO_MANIFEST_PATH
    return AudioManifest(), WORKSPACE_AUDIOS_DIR, WORKSPACE_AUDIO_MANIFEST


def _resolve_music_track(
    mood: str,
    track_name: str | None,
    explicit_file: str | None,
    explicit_start_s: float | None,
    manifest: AudioManifest,
    lib_root: Path,
) -> tuple[Path | None, float, AudioMusicAsset | None]:
    if explicit_file:
        for base in (Path("."), lib_root, ASSETS_AUDIO_DIR):
            cand = Path(explicit_file) if base == Path(".") else (base / explicit_file)
            if cand.is_file():
                matched_asset = None
                try:
                    cand_res = cand.resolve()
                    for item in manifest.music:
                        if (lib_root / item.file).resolve() == cand_res:
                            matched_asset = item
                            break
                except OSError:
                    pass
                return cand, float(explicit_start_s if explicit_start_s is not None else (matched_asset.start_s if matched_asset else 0.0)), matched_asset

    if track_name:
        key = track_name.strip().lower()
        for item in manifest.music:
            if key in (item.id.lower(), (item.name or "").lower()) or key in (item.name or "").lower() or key in item.file.lower():
                cand = lib_root / item.file
                if cand.is_file():
                    return cand, float(explicit_start_s if explicit_start_s is not None else item.start_s), item

    for item in manifest.music:
        if item.mood == mood:
            cand = lib_root / item.file
            if cand.is_file():
                return cand, float(explicit_start_s if explicit_start_s is not None else item.start_s), item

    for search_dir in (MUSIC_DIR, ASSETS_AUDIO_DIR / "music" / mood):
        if search_dir.is_dir():
            for ext in ("*.mp3", "*.wav", "*.m4a", "*.ogg"):
                found = sorted(search_dir.rglob(ext) if search_dir == MUSIC_DIR else search_dir.glob(ext))
                if found:
                    return found[0], float(explicit_start_s or 0.0), None
    return None, 0.0, None


def analyze_track_perceptual(
    ffmpeg: str,
    track_path: Path,
    start_s: float,
    sample_dur_s: float = 45.0,
) -> dict[str, float]:
    """Measure HPF EBU R128 loudness and mid-band (300-2500Hz) RMS for perceptual leveling."""
    cmd_lufs = [
        ffmpeg, "-hide_banner", "-ss", f"{start_s:.2f}", "-t", f"{sample_dur_s:.1f}",
        "-i", str(track_path),
        "-af", "highpass=f=120,loudnorm=I=-16:TP=-2.0:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    r_lufs = subprocess.run(cmd_lufs, capture_output=True, text=True, encoding="utf-8", errors="replace")
    measured = _parse_loudnorm_json(r_lufs.stderr)
    if measured:
        hpf_lufs = float(measured["input_i"])
        lra = float(measured["input_lra"])
    else:
        hpf_lufs = -16.0
        lra = 3.0

    def _measure_mid_rms(af: str, fallback: float) -> float:
        cmd_mid = [
            ffmpeg, "-hide_banner", "-ss", f"{start_s:.2f}", "-t", f"{sample_dur_s:.1f}",
            "-i", str(track_path),
            "-af", af,
            "-f", "null", "-",
        ]
        r_mid = subprocess.run(cmd_mid, capture_output=True, text=True, encoding="utf-8", errors="replace")
        rms_matches = re.findall(r"RMS level dB:\s*([-0-9.inf]+)", r_mid.stderr)
        if rms_matches:
            raw_val = rms_matches[-1].strip().lower()
            if "inf" not in raw_val and "nan" not in raw_val:
                try:
                    return float(raw_val)
                except ValueError:
                    pass
        return fallback

    raw_mid_rms = _measure_mid_rms(
        "highpass=f=120,equalizer=f=2800:t=q:w=1.2:g=-2.5,highpass=f=300,lowpass=f=2500,astats=metadata=1:reset=0",
        hpf_lufs - 5.0,
    )
    dark_tilt_db = compute_dark_tilt_db(hpf_lufs, raw_mid_rms)

    if dark_tilt_db <= -0.25:
        mid_rms_db = _measure_mid_rms(
            f"highpass=f=120,bass=g={dark_tilt_db:.2f}:f=180:t=s:w=0.7,equalizer=f=2800:t=q:w=1.2:g=-2.5,highpass=f=300,lowpass=f=2500,astats=metadata=1:reset=0",
            raw_mid_rms,
        )
    else:
        mid_rms_db = raw_mid_rms

    perceptual_gain_db = compute_perceptual_gain_db(hpf_lufs, mid_rms_db)
    file_mtime = round(track_path.stat().st_mtime, 1)

    return {
        "hpf_lufs": round(hpf_lufs, 2),
        "lra": round(lra, 2),
        "mid_rms_db": round(mid_rms_db, 2),
        "perceptual_gain_db": perceptual_gain_db,
        "dark_tilt_db": dark_tilt_db,
        "file_mtime": file_mtime,
    }


def _get_or_compute_track_profile(
    ffmpeg: str,
    track_path: Path,
    start_s: float,
    asset: AudioMusicAsset | None,
    logger,
    force: bool = False,
) -> tuple[dict[str, float], bool]:
    mtime = round(track_path.stat().st_mtime, 1)
    if (
        not force
        and asset is not None
        and abs(asset.start_s - start_s) <= 0.1
        and asset.perceptual_gain_db is not None
        and asset.file_mtime == mtime
    ):
        logger.debug("Perceptual profile (cached) for %s: gain=%+.2fdB, tilt=%.2fdB, lra=%.2f", asset.id, asset.perceptual_gain_db, asset.dark_tilt_db or 0.0, asset.lra or 0.0)
        return {
            "hpf_lufs": asset.hpf_lufs if asset.hpf_lufs is not None else -16.0,
            "lra": asset.lra if asset.lra is not None else 3.0,
            "mid_rms_db": asset.mid_rms_db if asset.mid_rms_db is not None else -21.0,
            "perceptual_gain_db": asset.perceptual_gain_db,
            "dark_tilt_db": asset.dark_tilt_db if asset.dark_tilt_db is not None else 0.0,
            "file_mtime": asset.file_mtime,
        }, False

    logger.info("Measuring perceptual profile for %s (ss=%.1fs)...", track_path.name, start_s)
    profile = analyze_track_perceptual(ffmpeg, track_path, start_s)
    dirty = False
    if asset is not None and abs(asset.start_s - start_s) <= 0.1:
        asset.hpf_lufs = profile["hpf_lufs"]
        asset.lra = profile["lra"]
        asset.mid_rms_db = profile["mid_rms_db"]
        asset.perceptual_gain_db = profile["perceptual_gain_db"]
        asset.dark_tilt_db = profile["dark_tilt_db"]
        asset.file_mtime = profile["file_mtime"]
        dirty = True
    return profile, dirty


def _pick_sfx_file(
    category: str,
    explicit_file: str | None,
    label: str,
    manifest: AudioManifest,
    lib_root: Path,
    cat_counter: dict[str, int],
) -> Path | None:
    if explicit_file:
        for base in (Path("."), lib_root, SFX_DIR, ASSETS_AUDIO_DIR):
            cand = Path(explicit_file) if base == Path(".") else (base / explicit_file)
            if cand.is_file():
                return cand

    if label:
        lbl = label.strip().lower()
        for item in manifest.sfx:
            if item.id.lower() == lbl or lbl in item.file.lower():
                cand = lib_root / item.file
                if cand.is_file():
                    return cand

    matches = [item for item in manifest.sfx if item.category.lower() == category.lower() and (lib_root / item.file).is_file()]
    if matches:
        idx = cat_counter.get(category, 0)
        cat_counter[category] = idx + 1
        return lib_root / matches[idx % len(matches)].file

    for sdir in (SFX_DIR / category, ASSETS_AUDIO_DIR / "sfx" / category):
        if sdir.is_dir():
            found = sorted(p for p in sdir.iterdir() if p.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"})
            if found:
                idx = cat_counter.get(category, 0)
                cat_counter[category] = idx + 1
                return found[idx % len(found)]
    return None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Mix voiceover + curated music (./audios/music) + SFX (./audios/sfx) to -14 LUFS."
    )
    parser.add_argument("--project", required=False)
    parser.add_argument("--storyboard")
    parser.add_argument("--target-lufs", type=float, default=-14.0)
    parser.add_argument("--target-tp", type=float, default=-1.0)
    parser.add_argument("--calibrate-library", action="store_true", help="Measure and cache perceptual profiles for all tracks in manifest.json.")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("audio_mixer", args.verbose)
    try:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("ffmpeg was not found on PATH.")

        manifest, lib_root, manifest_path = _load_manifest_and_root()
        logger.info("Active audio library: %s (%d music tracks, %d SFX)", lib_root, len(manifest.music), len(manifest.sfx))

        if args.calibrate_library:
            any_dirty = False
            logger.info("%-24s | %6s | %7s | %5s | %7s | %7s | %7s", "ID", "start", "hpf_I", "LRA", "mid_RMS", "gain", "tilt")
            for item in manifest.music:
                track_path = lib_root / item.file
                if not track_path.is_file():
                    logger.warning("Track missing on disk: %s (%s)", item.id, track_path)
                    continue
                profile, dirty = _get_or_compute_track_profile(ffmpeg, track_path, float(item.start_s), item, logger, force=args.force)
                any_dirty = any_dirty or dirty
                src_tag = "measured" if dirty else "cache"
                logger.info(
                    "%-24s | %5.1fs | %7.2f | %5.2f | %7.2f | %+6.2fdB | %+6.2fdB [%s]",
                    item.id, item.start_s, profile["hpf_lufs"], profile["lra"], profile["mid_rms_db"],
                    profile["perceptual_gain_db"], profile["dark_tilt_db"], src_tag,
                )
            if any_dirty:
                save_json_model(manifest_path, manifest)
                logger.info("Perceptual profiles saved to %s", manifest_path)
            else:
                logger.info("All tracks already cached (pass --force to re-measure).")
            return 0

        if not args.project:
            logger.error("--project is required when --calibrate-library is not specified.")
            return 2

        project_dir = resolve_project_dir(args.project)
        out_wav = project_dir / "06_master_audio.wav"
        sb_path = Path(args.storyboard) if args.storyboard else project_dir / "05_storyboard.json"
        if not sb_path.is_file():
            logger.error("05_storyboard.json not found at %s.", sb_path)
            return 2

        sb = load_json_model(sb_path, StoryboardFile)
        if out_wav.is_file() and not args.force:
            logger.info("06_master_audio.wav already exists. Use --force to remix.")
            return 0

        voice_path = project_dir / (sb.voiceover_path or "04_voiceover.wav")
        if not voice_path.is_file():
            logger.error("Voiceover audio not found at %s.", voice_path)
            return 2

        total_dur_s = max(sb.duration_ms / 1000.0, _ffprobe_duration_s(voice_path), 0.5)
        solo_windows = [(s.start_ms / 1000.0, s.end_ms / 1000.0) for s in sb.scenes if s.media_type == "video_clip" and s.audio_mode == "solo"]

        inputs: list[str] = ["-i", str(voice_path)]
        filter_parts: list[str] = []
        next_idx = 1

        voice_mute_expr = ""
        if solo_windows:
            conds = "+".join(f"between(t,{st:.3f},{en:.3f})" for st, en in solo_windows)
            voice_mute_expr = f",volume='if({conds},0,1)':eval=frame"

        filter_parts.append(
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"highpass=f=80,"
            f"acompressor=threshold=-18dB:ratio=3:attack=5:release=120,"
            f"equalizer=f=4000:t=q:w=1.2:g=2.5,"
            f"alimiter=limit=-3dB{voice_mute_expr},"
            f"apad=whole_dur={total_dur_s:.3f},asplit=2[voice_mix][voice_sc]"
        )
        mix_labels: list[str] = ["[voice_mix]"]

        music_labels: list[str] = []
        manifest_dirty = False
        drop_windows = [(d.start_ms / 1000.0, d.end_ms / 1000.0) for d in sb.music_drops] + solo_windows
        for t_i, tr in enumerate(sb.music_tracks):
            m_path, start_s, asset = _resolve_music_track(tr.mood, tr.track_name, tr.file, tr.start_s, manifest, lib_root)
            if not m_path:
                logger.warning("Music track not found (mood=%s, track_name=%s).", tr.mood, tr.track_name)
                continue
            profile, dirty = _get_or_compute_track_profile(ffmpeg, m_path, start_s, asset, logger)
            manifest_dirty = manifest_dirty or dirty
            perceptual_gain_db = profile["perceptual_gain_db"]
            dark_tilt_db = profile["dark_tilt_db"]
            lra = profile["lra"]
            seg_start = max(0.0, tr.start_ms / 1000.0)
            seg_end = min(total_dur_s, max(seg_start + 0.2, tr.end_ms / 1000.0))
            seg_dur = seg_end - seg_start
            delay_ms = int(round(seg_start * 1000.0))
            idx = next_idx
            next_idx += 1
            inputs.extend(["-ss", f"{start_s:.2f}", "-stream_loop", "-1", "-i", str(m_path)])
            fade_in = min(0.8, seg_dur * 0.2)
            fade_out = min(1.5, seg_dur * 0.25)
            fade_out_st = max(0.0, seg_dur - fade_out)
            lbl = f"mtr_{t_i}"
            tilt_f = f",bass=g={dark_tilt_db:.2f}:f=180:t=s:w=0.7" if dark_tilt_db <= -0.25 else ""
            comp_f = ",acompressor=threshold=-18dB:ratio=2.2:attack=20:release=250:makeup=1.0" if lra > 4.2 else ""
            logger.info(
                "Track [%d]: %s (start_s=%.1fs, window %.1f..%.1fs, vol=%.1fdB, perc_gain=%+.2fdB, tilt=%.2fdB, lra=%.2f)",
                t_i, m_path.name, start_s, seg_start, seg_end, tr.volume_db, perceptual_gain_db, dark_tilt_db, lra,
            )
            filter_parts.append(
                f"[{idx}:a]atrim=0:{seg_dur:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo,"
                f"highpass=f=120{tilt_f},"
                f"volume={perceptual_gain_db:.2f}dB{comp_f},"
                f"equalizer=f=2800:t=q:w=1.2:g=-2.5,"
                f"alimiter=limit=-2dB:attack=5:release=50:level=false,"
                f"afade=t=in:st=0:d={fade_in:.2f},afade=t=out:st={fade_out_st:.2f}:d={fade_out:.2f},"
                f"volume={tr.volume_db:.1f}dB,adelay={delay_ms}|{delay_ms}[{lbl}]"
            )
            music_labels.append(f"[{lbl}]")

        if manifest_dirty:
            save_json_model(manifest_path, manifest)
            logger.info("Updated perceptual cache in %s", manifest_path)

        if music_labels:
            if len(music_labels) == 1:
                mus_base = f"{music_labels[0]}apad=whole_dur={total_dur_s:.3f},atrim=0:{total_dur_s:.3f}"
            else:
                mus_base = f"{''.join(music_labels)}amix=inputs={len(music_labels)}:duration=longest:normalize=0,apad=whole_dur={total_dur_s:.3f},atrim=0:{total_dur_s:.3f}"
            drop_expr = ""
            if drop_windows:
                conds = "+".join(f"between(t,{st:.3f},{en:.3f})" for st, en in drop_windows)
                drop_expr = f",volume='if({conds},0.0,1.0)':eval=frame"
            filter_parts.append(f"{mus_base}{drop_expr}[mus_raw]")
            filter_parts.append("[mus_raw][voice_sc]sidechaincompress=threshold=0.12:ratio=2.2:attack=25:release=350:knee=4:makeup=1.0[mus_duck]")
            mix_labels.append("[mus_duck]")
        else:
            filter_parts.append("[voice_sc]anullsink")

        cat_counter: dict[str, int] = {}
        sfx_list = list(sb.sfx_events)
        if sb.like_reminder.enabled and sb.like_reminder.sfx_enabled:
            base_like_ms = (
                sb.like_reminder.time_ms
                if sb.like_reminder.time_ms is not None
                else int(round(total_dur_s * 1000.0 * 0.45))
            )
            click_ms = max(0, base_like_ms + 420)
            has_nearby_pop = any(e.category.lower() == "pop" and abs(e.time_ms - click_ms) <= 400 for e in sfx_list)
            if not has_nearby_pop:
                from common.schemas import SfxEventSpec

                sfx_list.append(
                    SfxEventSpec(
                        category="pop",
                        time_ms=click_ms,
                        volume_db=sb.like_reminder.sfx_volume_db,
                        label="hard_pop_click",
                    )
                )
                logger.info("Auto-added Like reminder SFX @ %dms (hard_pop_click, %.1fdB)", click_ms, sb.like_reminder.sfx_volume_db)

        sorted_sfx = sorted(sfx_list, key=lambda e: e.time_ms)
        for sfx in sorted_sfx:
            s_path = _pick_sfx_file(sfx.category, sfx.file, sfx.label, manifest, lib_root, cat_counter)
            if not s_path:
                logger.warning("Missing SFX for category '%s' (t=%dms).", sfx.category, sfx.time_ms)
                continue
            idx = next_idx
            next_idx += 1
            inputs.extend(["-i", str(s_path)])
            delay_ms = max(0, int(sfx.time_ms))
            lbl = f"sfx_{idx}"
            extra_trim = ",atrim=0:6.0,afade=t=out:st=4.2:d=1.8" if sfx.category in ("atmosphere", "heartbeat") else ""
            filter_parts.append(
                f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo{extra_trim},"
                f"volume={sfx.volume_db:.1f}dB,adelay={delay_ms}|{delay_ms}[{lbl}]"
            )
            mix_labels.append(f"[{lbl}]")
            logger.debug("SFX @ %dms: %s (%.1fdB)", delay_ms, s_path.name, sfx.volume_db)

        for scene in sb.scenes:
            if scene.media_type != "video_clip" or scene.audio_mode == "mute":
                continue
            clip_path = project_dir / scene.media_path
            if not clip_path.is_file() or not _has_audio_stream(clip_path):
                continue
            idx = next_idx
            next_idx += 1
            inputs.extend(["-i", str(clip_path)])
            delay_ms = max(0, int(scene.start_ms))
            dur_s = max(0.2, (scene.end_ms - scene.start_ms) / 1000.0)
            vol = "0dB" if scene.audio_mode == "solo" else "-10dB"
            lbl = f"clip_{idx}"
            filter_parts.append(
                f"[{idx}:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo,volume={vol},adelay={delay_ms}|{delay_ms}[{lbl}]"
            )
            mix_labels.append(f"[{lbl}]")

        if len(mix_labels) == 1:
            filter_parts.append(f"{mix_labels[0]}atrim=0:{total_dur_s:.3f}[pre_out]")
        else:
            filter_parts.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0:dropout_transition=0,"
                f"atrim=0:{total_dur_s:.3f}[pre_out]"
            )

        pre_master = project_dir / "audio" / "_pre_master.wav"
        pre_master.parent.mkdir(parents=True, exist_ok=True)
        cmd_mix = [
            ffmpeg, "-y", *inputs, "-filter_complex", ";".join(filter_parts),
            "-map", "[pre_out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(pre_master),
        ]
        logger.info("Building pre-master with %d layer(s)...", len(mix_labels))
        pm_proc = subprocess.run(cmd_mix, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if pm_proc.returncode != 0:
            raise RuntimeError(f"FFmpeg pre-master failed: {pm_proc.stderr[-600:]}")

        run_loudnorm_two_pass(ffmpeg, pre_master, out_wav, args.target_lufs, args.target_tp, 7.0, logger)
        pre_master.unlink(missing_ok=True)
        logger.info("Final master saved to %s (%.2fs).", out_wav, total_dur_s)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
