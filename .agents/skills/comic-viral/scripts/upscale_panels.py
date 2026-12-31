#!/usr/bin/env python3
"""Phase 5c: Selective 2x panel upscaling ONLY for panels used in 05_storyboard.json.

Backends:
- realesrgan (if realesrgan-ncnn-vulkan binary or Python realesrgan package is installed)
- lanczos (fast Pillow LANCZOS + UnsharpMask fallback)
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import resolve_project_dir, to_posix_rel
from common.logging_utils import get_logger
from common.schemas import StoryboardFile, load_json_model, save_json_model


def upscale_lanczos(src: Path, dest: Path, scale: int = 2) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        rgb = im.convert("RGB")
        new_size = (rgb.width * scale, rgb.height * scale)
        up = rgb.resize(new_size, Image.Resampling.LANCZOS)
        # Crisp line-art sharpening suited for comic panels
        up = up.filter(ImageFilter.UnsharpMask(radius=1.2, percent=115, threshold=2))
        up.save(dest, "JPEG", quality=94)


def upscale_realesrgan_cli(src: Path, dest: Path, binary: str, scale: int = 2) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [binary, "-i", str(src), "-o", str(dest), "-s", str(scale)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not dest.is_file():
        raise RuntimeError(f"realesrgan-ncnn-vulkan failed: {proc.stderr[-300:]}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Selective 2x upscaling only for panels referenced in 05_storyboard.json."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--storyboard", help="Custom path to 05_storyboard.json")
    parser.add_argument("--backend", choices=["auto", "realesrgan", "lanczos"], default="auto")
    parser.add_argument("--scale", type=int, default=2, choices=[2, 4])
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("upscale_panels", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        sb_path = Path(args.storyboard) if args.storyboard else project_dir / "05_storyboard.json"
        if not sb_path.is_file():
            logger.error("05_storyboard.json not found at %s.", sb_path)
            return 2

        sb = load_json_model(sb_path, StoryboardFile)
        out_dir = project_dir / "panels_upscaled"
        realesrgan_bin = shutil.which("realesrgan-ncnn-vulkan")

        use_backend = args.backend
        if args.backend == "auto":
            use_backend = "realesrgan" if realesrgan_bin else "lanczos"
        elif args.backend == "realesrgan" and not realesrgan_bin:
            raise RuntimeError("realesrgan-ncnn-vulkan not found on PATH; use --backend lanczos or auto.")

        # Track max required zoom per unique media_path
        needed_scale_by_path: dict[str, float] = {}
        for scene in sb.scenes:
            if scene.media_type != "panel":
                continue
            max_s = max(scene.camera.startScale, scene.camera.endScale, 1.0)
            needed_scale_by_path[scene.media_path] = max(needed_scale_by_path.get(scene.media_path, 1.0), max_s)

        upgraded_map: dict[str, str] = {}
        upscaled_count = 0

        for rel_path, max_zoom in needed_scale_by_path.items():
            if rel_path.startswith("panels_upscaled/") and not args.force:
                continue
            src = project_dir / rel_path
            if not src.is_file():
                logger.warning("Panel missing on disk: %s", src)
                continue
            with Image.open(src) as im:
                w, h = im.size
            if sb.preset == "blur-card":
                req_w = int(round(sb.width * 0.92 * max_zoom))
                req_h = int(round(sb.height * 0.65 * max_zoom))
                needs_up = w < req_w and h < req_h
            else:
                # Full-bleed cover needs sufficient pixel density for the planned zoom
                cover = max(sb.width / float(max(1, w)), sb.height / float(max(1, h)))
                needs_up = (cover * max_zoom) > 1.15

            if not needs_up and not args.force:
                continue

            dest = out_dir / f"{src.stem}_x{args.scale}.jpg"
            if not dest.is_file() or args.force:
                if use_backend == "realesrgan" and realesrgan_bin:
                    upscale_realesrgan_cli(src, dest, realesrgan_bin, scale=args.scale)
                else:
                    upscale_lanczos(src, dest, scale=args.scale)
                upscaled_count += 1
                logger.info("Upscaled %s (%dx%d -> %dx) via %s", src.name, w, h, args.scale, use_backend)
            upgraded_map[rel_path] = to_posix_rel(dest, project_dir)

        for scene in sb.scenes:
            if scene.media_path in upgraded_map:
                scene.media_path = upgraded_map[scene.media_path]

        if upgraded_map:
            save_json_model(sb_path, sb)
        logger.info("upscale_panels complete: %d panel(s) upscaled (%d scene(s) updated, backend=%s).", upscaled_count, len(upgraded_map), use_backend)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
