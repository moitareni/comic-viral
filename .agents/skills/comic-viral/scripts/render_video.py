#!/usr/bin/env python3
"""Phase 7: QA contact sheet generation, Remotion render, publish pack, and output publishing.

Publishes final output to:
  generated_videos/<Comic Title> - YYYY-MM-DD/v<N>/
containing final_short.mp4, thumbnail.png, 07_publish_pack.md, and qa_contact_sheet.png.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import (
    ENGINE_DIR,
    GENERATED_VIDEOS_DIR,
    next_version_dir,
    resolve_project_dir,
    sanitize_folder_name,
)
from common.logging_utils import get_logger
from common.schemas import DossierFile, StoryboardFile, load_json_model


def _resolve_remotion_bin() -> list[str]:
    local_cmd = ENGINE_DIR / "node_modules" / ".bin" / "remotion.cmd"
    if local_cmd.is_file():
        return [str(local_cmd)]
    local_bin = ENGINE_DIR / "node_modules" / ".bin" / "remotion"
    if local_bin.is_file():
        return [str(local_bin)]
    return ["cmd", "/c", "npx.cmd", "remotion"] if sys.platform == "win32" else ["npx", "remotion"]


def _verify_media_files(project_dir: Path, sb: StoryboardFile) -> None:
    missing: list[str] = []
    audio_path = project_dir / sb.master_audio_path
    if not audio_path.is_file():
        missing.append(f"master_audio_path: {sb.master_audio_path}")
    for scene in sb.scenes:
        p = project_dir / scene.media_path
        if not p.is_file():
            missing.append(f"{scene.scene_id}: {scene.media_path}")
    if missing:
        raise FileNotFoundError("Missing files referenced by 05_storyboard.json:\n  - " + "\n  - ".join(missing))


def _choose_qa_frames(sb: StoryboardFile, max_frames: int = 12) -> list[tuple[int, str]]:
    total_frames = max(1, int(round(sb.duration_ms * sb.fps / 1000.0)))
    picks: list[tuple[int, str]] = []
    if len(sb.scenes) <= max_frames:
        for sc in sb.scenes:
            mid_ms = (sc.start_ms + sc.end_ms) // 2
            frame = min(total_frames - 1, max(0, int(round(mid_ms * sb.fps / 1000.0))))
            picks.append((frame, f"{sc.scene_id} ({mid_ms/1000:.1f}s)"))
    desired = min(max_frames, max(len(picks), min(12, total_frames)))
    if len(picks) < desired:
        existing_frames = {f for f, _ in picks}
        for i in range(desired):
            frac = (i + 0.5) / desired
            fr = min(total_frames - 1, int(round(frac * (total_frames - 1))))
            if fr not in existing_frames:
                picks.append((fr, f"t={fr/sb.fps:.1f}s"))
                existing_frames.add(fr)
            if len(picks) >= max_frames:
                break
    picks.sort(key=lambda x: x[0])
    return picks[:max_frames]


def generate_qa_contact_sheet(
    project_dir: Path,
    sb: StoryboardFile,
    props_file: Path,
    out_sheet: Path,
    logger,
    max_frames: int = 12,
) -> Path:
    tmp_dir = project_dir / "_qa_frames"
    if tmp_dir.is_dir():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    qa_props = sb.model_dump(mode="json")
    qa_props["show_safe_zones"] = True
    qa_props_file = project_dir / "_qa_props.json"
    qa_props_file.write_text(json.dumps(qa_props, ensure_ascii=False), encoding="utf-8")

    remotion_cmd = _resolve_remotion_bin()
    picks = _choose_qa_frames(sb, max_frames=max_frames)
    rendered: list[tuple[Path, str]] = []

    for idx, (frame, label) in enumerate(picks):
        still_path = tmp_dir / f"frame_{idx:02d}_{frame:05d}.png"
        cmd = [
            *remotion_cmd,
            "still",
            "src/index.ts",
            "ComicShort",
            str(still_path),
            f"--frame={frame}",
            f"--props={qa_props_file}",
            f"--public-dir={project_dir}",
            "--log=error",
        ]
        logger.info("QA still %d/%d -> frame %d (%s)", idx + 1, len(picks), frame, label)
        proc = subprocess.run(cmd, cwd=str(ENGINE_DIR), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not still_path.is_file():
            raise RuntimeError(f"remotion still failed at frame {frame}:\n{proc.stderr or proc.stdout}")
        rendered.append((still_path, label))

    cols = 4 if len(rendered) >= 4 else len(rendered)
    rows = math.ceil(len(rendered) / max(1, cols))
    thumb_w, thumb_h = 360, 640
    header_h = 34
    canvas = Image.new("RGB", (cols * thumb_w, rows * (thumb_h + header_h)), (16, 16, 20))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except Exception:
        font = ImageFont.load_default()

    for i, (img_p, label) in enumerate(rendered):
        r = i // cols
        c = i % cols
        x0 = c * thumb_w
        y0 = r * (thumb_h + header_h)
        draw.rectangle([x0, y0, x0 + thumb_w - 1, y0 + header_h - 1], fill=(32, 32, 40))
        draw.text((x0 + 8, y0 + 7), label, fill=(255, 220, 0), font=font)
        with Image.open(img_p) as im:
            im = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            canvas.paste(im, (x0, y0 + header_h))

    canvas.save(out_sheet, "PNG")
    qa_props_file.unlink(missing_ok=True)
    shutil.rmtree(tmp_dir, ignore_errors=True)
    logger.info("qa_contact_sheet.png saved to %s (%d frames).", out_sheet, len(rendered))
    return out_sheet


def write_publish_pack(project_dir: Path, sb: StoryboardFile, logger) -> Path:
    dossier = None
    dossier_path = project_dir / "01_dossier.json"
    if dossier_path.is_file():
        try:
            dossier = load_json_model(dossier_path, DossierFile)
        except Exception:
            dossier = None

    citations = []
    if dossier and dossier.issues:
        for iss in dossier.issues:
            citations.append(f"- {iss.title}" + (f" ({iss.publisher}, {iss.year})" if iss.publisher or iss.year else ""))
    if not citations:
        citations.append(f"- {sb.comic_title}")

    cover_ms = sb.scenes[0].end_ms // 2 if sb.scenes else 500
    hashtags = ["#Comics", "#ComicBooks", "#Shorts", "#ComicHistory", "#Nerd"]
    if "spider" in sb.comic_title.lower() or "aranha" in sb.comic_title.lower():
        hashtags.extend(["#SpiderMan", "#Marvel"])
    elif "batman" in sb.comic_title.lower():
        hashtags.extend(["#Batman", "#DCComics", "#Gotham"])

    md = "\n".join(
        [
            f"# Publish Pack: {sb.title}",
            "",
            "## Suggested Title",
            "",
            sb.title,
            "",
            "## Description",
            "",
            f"Story adapted directly from the original comic: **{sb.comic_title}**.",
            "",
            "Issues referenced:",
            "",
            *citations,
            "",
            "What would you have done in this situation? Drop it in the comments.",
            "",
            "## Hashtags",
            "",
            " ".join(dict.fromkeys(hashtags)),
            "",
            "## Cover Notes",
            "",
            f"- Suggested frame timestamp: `{cover_ms / 1000.0:.2f}s` (frame `{int(round(cover_ms * sb.fps / 1000.0))}`)",
            f"- Visual preset: `{sb.preset}`",
            f"- Final duration: `{sb.duration_ms / 1000.0:.2f}s`",
            "",
        ]
    )
    out = project_dir / "07_publish_pack.md"
    out.write_text(md, encoding="utf-8")
    logger.info("07_publish_pack.md saved to %s", out)
    return out


def publish_to_generated_videos(project_dir: Path, sb: StoryboardFile, publish_root: Path, logger) -> Path:
    """Copy final outputs to <publish_root>/<comic_title> - YYYY-MM-DD/v<N>/."""
    date_iso = dt.datetime.now().strftime("%Y-%m-%d")
    folder_name = f"{sanitize_folder_name(sb.comic_title)} - {date_iso}"
    base_dir = publish_root / folder_name
    ver_dir = next_version_dir(base_dir)
    ver_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("final_short.mp4", "thumbnail.png", "07_publish_pack.md", "qa_contact_sheet.png"):
        src = project_dir / fname
        if src.is_file():
            shutil.copy2(src, ver_dir / fname)
    logger.info("Published to: %s", ver_dir)
    return ver_dir


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate storyboard, build qa_contact_sheet.png & thumbnail.png, render final_short.mp4, and publish to generated_videos/."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--storyboard", help="Custom path to 05_storyboard.json")
    parser.add_argument("--qa-only", action="store_true", help="Generate qa_contact_sheet.png only and exit")
    parser.add_argument("--skip-qa", action="store_true", help="Skip generating qa_contact_sheet.png")
    parser.add_argument("--skip-thumbnail", action="store_true", help="Skip automatic thumbnail.png generation")
    parser.add_argument("--qa-frames", type=int, default=12, help="Max frames in QA contact sheet")
    parser.add_argument("--crf", type=int, default=21)
    parser.add_argument("--no-publish", action="store_true", help="Do not copy outputs into generated_videos/")
    parser.add_argument("--publish-dir", help="Override publish directory (default: ./generated_videos)")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("render_video", args.verbose)
    try:
        if not ENGINE_DIR.is_dir() or not (ENGINE_DIR / "node_modules").is_dir():
            raise RuntimeError(f"Remotion engine is not installed at {ENGINE_DIR}. Run 'npm install' there first.")

        project_dir = resolve_project_dir(args.project)
        sb_path = Path(args.storyboard) if args.storyboard else project_dir / "05_storyboard.json"
        if not sb_path.is_file():
            logger.error("05_storyboard.json not found at %s.", sb_path)
            return 2

        sb = load_json_model(sb_path, StoryboardFile)
        _verify_media_files(project_dir, sb)

        render_props_file = project_dir / "_render_props.json"
        render_props = sb.model_dump(mode="json")
        render_props["show_safe_zones"] = False
        render_props_file.write_text(json.dumps(render_props, ensure_ascii=False), encoding="utf-8")

        try:
            qa_sheet = project_dir / "qa_contact_sheet.png"
            if not args.skip_qa:
                generate_qa_contact_sheet(project_dir, sb, render_props_file, qa_sheet, logger, max_frames=args.qa_frames)
            if args.qa_only:
                return 0

            out_mp4 = project_dir / "final_short.mp4"
            remotion_cmd = _resolve_remotion_bin()
            cmd = [
                *remotion_cmd,
                "render",
                "src/index.ts",
                "ComicShort",
                str(out_mp4),
                f"--props={render_props_file}",
                f"--public-dir={project_dir}",
                "--codec=h264",
                "--pixel-format=yuv420p",
                f"--crf={args.crf}",
                "--audio-codec=aac",
                "--audio-bitrate=192k",
            ]
            logger.info("Rendering final video to %s ...", out_mp4)
            proc = subprocess.run(cmd, cwd=str(ENGINE_DIR), capture_output=True, text=True, encoding="utf-8", errors="replace")
            if proc.returncode != 0 or not out_mp4.is_file():
                raise RuntimeError(f"remotion render failed ({proc.returncode}):\n{proc.stderr[-1000:] or proc.stdout[-1000:]}")

            write_publish_pack(project_dir, sb, logger)
            if not args.skip_thumbnail:
                thumb_out = project_dir / "thumbnail.png"
                if not thumb_out.is_file():
                    from thumbnail_generator import main as thumb_main

                    thumb_rc = thumb_main(["--project", str(project_dir)])
                    if thumb_rc != 0:
                        logger.warning("thumbnail_generator exited %d; continuing without cover image.", thumb_rc)
            if not args.no_publish:
                pub_root = Path(args.publish_dir) if args.publish_dir else GENERATED_VIDEOS_DIR
                publish_to_generated_videos(project_dir, sb, pub_root, logger)

            logger.info("Render completed successfully: %s", out_mp4)
            return 0
        finally:
            render_props_file.unlink(missing_ok=True)
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
