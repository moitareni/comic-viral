#!/usr/bin/env python3
"""Phase 5a: Surgical movie clip fetcher (free yt-dlp search + VTT transcript + section cut).

Uses yt-dlp natively for YouTube search, subtitle/transcript timing lookup, and
surgical --download-sections extraction normalized to 30fps H.264/AAC.
Optionally supports Google Cloud YOUTUBE_API_KEY (note: GEMINI_API_KEY does NOT work
for the YouTube Data API).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import get_api_key, get_gemini_client, resolve_project_dir, to_posix_rel
from common.logging_utils import get_logger
from common.schemas import ClipSubtitleCue, ScriptFile, StoryboardFile, load_json_model, save_json_model


def format_mmss(seconds: float) -> str:
    sec = max(0.0, float(seconds))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:05.2f}"
    return f"{m:02d}:{s:05.2f}"


def normalize_clip(src: Path, dest: Path, fps: int = 30, mute: bool = False) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg was not found on PATH.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(src),
        "-vf",
        f"fps={fps},format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
    ]
    if mute:
        cmd.append("-an")
    else:
        cmd.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    cmd.extend(["-movflags", "+faststart", str(dest)])
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed to normalize clip {src}: {proc.stderr[-400:]}")


def _vtt_time_to_s(ts: str) -> float:
    parts = ts.strip().replace(",", ".").split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return 0.0


def parse_vtt_to_items(vtt_text: str) -> list[dict]:
    """Parse WebVTT subtitle text into [{'start': s, 'duration': d, 'text': str}]."""
    items: list[dict] = []
    cue_re = re.compile(r"(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3})\s*-->\s*(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3})")
    blocks = re.split(r"\r?\n\r?\n+", vtt_text)
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        ts_idx = next((i for i, ln in enumerate(lines) if cue_re.search(ln)), None)
        if ts_idx is None:
            continue
        m = cue_re.search(lines[ts_idx])
        if not m:
            continue
        start_s = _vtt_time_to_s(m.group(1))
        end_s = _vtt_time_to_s(m.group(2))
        text_lines = lines[ts_idx + 1 :]
        clean = re.sub(r"<[^>]+>", "", " ".join(text_lines)).strip()
        if clean:
            items.append({"start": start_s, "duration": max(0.3, end_s - start_s), "text": clean})
    return items


def find_phrase_window(items: list[dict], phrase_hint: str, max_dur_s: float = 5.0) -> tuple[float, float] | None:
    hint_words = [w for w in re.findall(r"\w+", phrase_hint.lower()) if len(w) > 2]
    if not items or not hint_words:
        return None
    best_score = 0
    best_start = None
    best_end = None
    for entry in items:
        text = str(entry.get("text") or "").lower()
        score = sum(1 for hw in hint_words if hw in text)
        if score > best_score:
            best_score = score
            st = float(entry.get("start") or 0.0)
            dur = float(entry.get("duration") or max_dur_s)
            best_start = max(0.0, st - 0.3)
            best_end = min(best_start + max_dur_s + 0.6, st + dur + 0.3)
    if best_start is None or best_end is None:
        return None
    return round(best_start, 2), round(best_end, 2)


def search_youtube_data_api(query: str, api_key: str, max_results: int = 5) -> list[dict]:
    """Optional Google Cloud YouTube Data API v3 search (only if YOUTUBE_API_KEY is set)."""
    r = httpx.get(
        "https://www.googleapis.com/youtube/v3/search",
        params={"part": "snippet", "type": "video", "q": query, "maxResults": max_results, "key": api_key},
        timeout=15.0,
    )
    r.raise_for_status()
    results = []
    for item in r.json().get("items") or []:
        vid = item.get("id", {}).get("videoId")
        if vid:
            results.append({"id": vid, "title": item.get("snippet", {}).get("title", ""), "url": f"https://www.youtube.com/watch?v={vid}"})
    return results


def search_youtube_ytdlp(query: str, max_results: int = 5, logger=None) -> list[dict]:
    """Free zero-key YouTube search using yt-dlp ytsearchN:."""
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        raise RuntimeError("yt-dlp was not found on PATH.")
    cmd = [yt_dlp, f"ytsearch{max_results}:{query}", "--dump-json", "--flat-playlist", "--no-warnings"]
    if logger:
        logger.info("Searching YouTube via yt-dlp: %r", query)
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp search failed ({proc.returncode}): {proc.stderr[-300:]}")
    results: list[dict] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        vid = obj.get("id")
        url = obj.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else "")
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={url}"
        if url:
            results.append({"id": vid, "title": obj.get("title", ""), "url": url, "duration": obj.get("duration")})
    return results


def fetch_vtt_transcript(url: str, logger=None) -> list[dict]:
    """Fetch subtitles/auto-captions via yt-dlp without downloading video."""
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        return []
    with tempfile.TemporaryDirectory(prefix="cv_vtt_") as td:
        cmd = [
            yt_dlp,
            "--no-playlist",
            "--skip-download",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            "en,pt,pt-BR",
            "--sub-format",
            "vtt",
            "--no-warnings",
            "-o",
            str(Path(td) / "%(id)s.%(ext)s"),
            url,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            if logger:
                logger.warning("Could not fetch VTT subtitles from %s", url)
            return []
        vtts = sorted(Path(td).glob("*.vtt"))
        if not vtts:
            return []
        return parse_vtt_to_items(vtts[0].read_text(encoding="utf-8", errors="replace"))


def download_youtube_section(url: str, start_s: float, end_s: float, raw_out: Path, logger) -> Path:
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        raise RuntimeError("yt-dlp was not found on PATH.")
    raw_out.parent.mkdir(parents=True, exist_ok=True)
    section = f"*{format_mmss(start_s)}-{format_mmss(end_s)}"
    cmd = [
        yt_dlp,
        "--no-playlist",
        "--no-warnings",
        "-f",
        "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b",
        "--download-sections",
        section,
        "--force-keyframes-at-cuts",
        "-o",
        str(raw_out),
        url,
    ]
    logger.info("Downloading section %s from %s", section, url)
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp failed ({proc.returncode}): {proc.stderr[-400:]}")
    if raw_out.is_file():
        return raw_out
    candidates = sorted(raw_out.parent.glob(f"{raw_out.stem}.*"))
    if candidates:
        return candidates[0]
    raise RuntimeError(f"yt-dlp did not create expected output at {raw_out}")


def extract_clip_audio_wav(clip_path: Path, wav_out: Path) -> bool:
    """Extract mono 16kHz PCM WAV from a video clip. Returns False if no audio stream exists."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(clip_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode == 0 and wav_out.is_file() and wav_out.stat().st_size > 100


def parse_clip_subtitles_json(raw_text: str, clip_duration_ms: int) -> list[ClipSubtitleCue]:
    """Parse model JSON output into sorted, clamped, non-overlapping ClipSubtitleCue items."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    text = text.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"(\[.*\]|\{.*\})", text, flags=re.DOTALL)
        if not m:
            return []
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError:
            return []

    if isinstance(data, dict):
        data = data.get("subtitles") or data.get("cues") or []
    if not isinstance(data, list):
        return []

    max_ms = max(1, int(clip_duration_ms))
    raw_cues: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        cue_text = str(item.get("text") or "").strip()
        if not cue_text:
            continue
        try:
            start_ms = max(0, min(max_ms - 1, int(round(float(item.get("start_ms", 0))))))
            end_ms = max(start_ms + 1, min(max_ms, int(round(float(item.get("end_ms", 0))))))
        except (TypeError, ValueError):
            continue
        if end_ms <= start_ms:
            continue
        speaker_raw = item.get("speaker")
        speaker = str(speaker_raw).strip() if speaker_raw else None
        raw_cues.append({"start_ms": start_ms, "end_ms": end_ms, "text": cue_text, "speaker": speaker})

    raw_cues.sort(key=lambda c: (c["start_ms"], c["end_ms"]))
    cues: list[ClipSubtitleCue] = []
    for idx, cur in enumerate(raw_cues):
        start_ms = cur["start_ms"]
        end_ms = cur["end_ms"]
        if cues and start_ms < cues[-1].end_ms:
            start_ms = cues[-1].end_ms
        if end_ms <= start_ms:
            continue
        if idx + 1 < len(raw_cues) and end_ms > raw_cues[idx + 1]["start_ms"]:
            next_start = raw_cues[idx + 1]["start_ms"]
            if next_start > start_ms:
                end_ms = next_start
        cues.append(ClipSubtitleCue(start_ms=start_ms, end_ms=end_ms, text=cur["text"], speaker=cur["speaker"]))
    return cues


def generate_clip_subtitles(
    clip_path: Path,
    clip_duration_ms: int,
    logger,
    *,
    target_language: str = "en-US",
) -> list[ClipSubtitleCue]:
    """Transcribe and translate spoken movie-clip dialogue into sober streaming-style cues."""
    try:
        from google.genai import types
    except Exception as exc:
        logger.warning("google-genai unavailable for clip subtitles (%s).", exc)
        return []

    if not get_api_key("GEMINI_API_KEY"):
        logger.info("GEMINI_API_KEY not set; skipping automatic clip subtitles for %s.", clip_path.name)
        return []

    with tempfile.TemporaryDirectory(prefix="cv_clipsub_") as td:
        wav_path = Path(td) / "clip.wav"
        if not extract_clip_audio_wav(clip_path, wav_path):
            logger.info("Clip %s has no audio stream; skipping subtitles.", clip_path.name)
            return []
        wav_bytes = wav_path.read_bytes()

    prompt = (
        f"Listen to this movie clip audio ({clip_duration_ms} ms) and produce natural, streaming-style "
        f"subtitles in language '{target_language}'.\n"
        "Rules:\n"
        "- Preserve the exact meaning naturally (translate if the spoken audio is in another language).\n"
        "- Use sentence case, proper punctuation, and 1 to 2 short lines per cue.\n"
        f"- Keep start_ms and end_ms relative to the start of this clip (0 to {clip_duration_ms} ms) without overlap.\n"
        "- If there is no intelligible speech, return [].\n"
        "Respond ONLY with a valid JSON array:\n"
        '[{"start_ms": 0, "end_ms": 1800, "text": "Subtitle line.", "speaker": null}]'
    )
    try:
        client = get_gemini_client(v1beta=True)
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                prompt,
            ],
        )
        raw_text = getattr(response, "text", "") or ""
        cues = parse_clip_subtitles_json(raw_text, clip_duration_ms)
        logger.info("Generated %d cinema subtitle cue(s) (%s) for %s.", len(cues), target_language, clip_path.name)
        return cues
    except Exception as exc:
        logger.warning("Failed to generate clip subtitles for %s: %s", clip_path.name, exc)
        return []


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Search (yt-dlp or optional YOUTUBE_API_KEY) and surgically trim movie clips."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--storyboard", help="Custom path to 05_storyboard.json")
    parser.add_argument("--language", help="Subtitle target language (defaults to 03_script.json language or 'en-US')")
    parser.add_argument("--skip-subtitles", action="store_true", help="Skip automatic cinema clip subtitles")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("clip_fetcher", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        sb_path = Path(args.storyboard) if args.storyboard else project_dir / "05_storyboard.json"
        if not sb_path.is_file():
            logger.error("05_storyboard.json not found at %s.", sb_path)
            return 2
        sb = load_json_model(sb_path, StoryboardFile)
        target_lang = args.language or "en-US"
        script_path = project_dir / "03_script.json"
        if not args.language and script_path.is_file():
            try:
                target_lang = load_json_model(script_path, ScriptFile).language or "en-US"
            except Exception:
                pass
        clips_dir = project_dir / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)
        yt_api_key = get_api_key("YOUTUBE_API_KEY", required=False)

        updated = 0
        for scene in sb.scenes:
            if scene.media_type != "video_clip":
                continue
            target_mp4 = clips_dir / f"{scene.scene_id}.mp4"
            existing = project_dir / scene.media_path if scene.media_path else target_mp4
            resolved_clip: Path | None = None

            if existing.is_file() and not args.force:
                logger.info("Reusing local clip for %s: %s", scene.scene_id, existing.name)
                if existing.resolve() != target_mp4.resolve():
                    normalize_clip(existing, target_mp4, fps=sb.fps, mute=(scene.audio_mode == "mute"))
                    scene.media_path = to_posix_rel(target_mp4, project_dir)
                    updated += 1
                resolved_clip = target_mp4 if target_mp4.is_file() else existing
            elif target_mp4.is_file() and not args.force:
                scene.media_path = to_posix_rel(target_mp4, project_dir)
                updated += 1
                resolved_clip = target_mp4
            else:
                url = None
                if scene.media_path and scene.media_path.startswith(("http://", "https://")):
                    url = scene.media_path
                start_s = scene.clip_start_s if scene.clip_start_s is not None else 0.0
                end_s = scene.clip_end_s if scene.clip_end_s is not None else start_s + max(1.0, (scene.end_ms - scene.start_ms) / 1000.0)

                if not url:
                    if not scene.clip_query:
                        logger.warning("Scene %s (video_clip) has no local file or clip_query; skipping.", scene.scene_id)
                        continue
                    videos: list[dict] = []
                    if yt_api_key:
                        try:
                            videos = search_youtube_data_api(scene.clip_query, yt_api_key, max_results=5)
                        except Exception as exc:
                            logger.warning("YouTube Data API failed (%s); falling back to yt-dlp.", exc)
                    if not videos:
                        videos = search_youtube_ytdlp(scene.clip_query, max_results=5, logger=logger)
                    if not videos:
                        logger.warning("No video found for '%s' (%s).", scene.clip_query, scene.scene_id)
                        continue
                    url = videos[0]["url"]
                    logger.info("Selected for %s: %s (%s)", scene.scene_id, videos[0].get("title"), url)
                    if scene.clip_phrase_hint and url and scene.clip_start_s is None:
                        vtt_items = fetch_vtt_transcript(url, logger=logger)
                        win = find_phrase_window(vtt_items, scene.clip_phrase_hint, max_dur_s=(scene.end_ms - scene.start_ms) / 1000.0)
                        if win:
                            start_s, end_s = win
                            logger.info("Phrase window found via VTT: %.2fs..%.2fs", start_s, end_s)

                if not url:
                    continue
                raw_dl = clips_dir / f"_{scene.scene_id}_raw.mp4"
                dl_path = download_youtube_section(url, start_s, end_s, raw_dl, logger)
                normalize_clip(dl_path, target_mp4, fps=sb.fps, mute=(scene.audio_mode == "mute"))
                if dl_path.is_file() and dl_path.resolve() != target_mp4.resolve():
                    dl_path.unlink(missing_ok=True)
                scene.media_path = to_posix_rel(target_mp4, project_dir)
                scene.clip_start_s = 0.0
                scene.clip_end_s = round(max(0.5, end_s - start_s), 2)
                updated += 1
                resolved_clip = target_mp4

            if (
                resolved_clip
                and resolved_clip.is_file()
                and scene.audio_mode != "mute"
                and not args.skip_subtitles
                and (not scene.clip_subtitles or args.force)
            ):
                if scene.clip_end_s is not None and scene.clip_end_s > (scene.clip_start_s or 0.0):
                    clip_dur_ms = int(round((scene.clip_end_s - (scene.clip_start_s or 0.0)) * 1000))
                else:
                    clip_dur_ms = scene.end_ms - scene.start_ms
                cues = generate_clip_subtitles(resolved_clip, clip_dur_ms, logger, target_language=target_lang)
                if cues:
                    scene.clip_subtitles = cues
                    updated += 1

        if updated:
            save_json_model(sb_path, sb)
        logger.info("clip_fetcher complete (%d scene update(s)).", updated)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
