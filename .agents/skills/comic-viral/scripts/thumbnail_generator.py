#!/usr/bin/env python3
"""Automatic 9:16 vertical thumbnail generator (1080x1920, thumbnail.png).

Supports free impactful headlines (not restricted to the comic's title), yellow/red
brand styling matching ViralCaptions, blurred-replica backdrop for wide panels,
and optional bottom pill badge (arc title or tagline).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import resolve_project_dir
from common.logging_utils import get_logger
from common.schemas import StoryboardFile, VisualAuditFile, load_json_model

CANVAS_W = 1080
CANVAS_H = 1920
YELLOW = (255, 232, 0, 255)
RED = (255, 42, 42, 255)
WHITE = (255, 255, 255, 255)
BLACK = (0, 0, 0, 255)

_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\impact.ttf",
    r"C:\Windows\Fonts\ariblk.ttf",
    r"C:\Windows\Fonts\seguibl.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for cand in _FONT_CANDIDATES:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _fit_cover(img: Image.Image, target_w: int, target_h: int, focal: list[float]) -> Image.Image:
    iw, ih = img.size
    scale = max(target_w / float(max(1, iw)), target_h / float(max(1, ih)))
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    fx, fy = max(0.0, min(1.0, focal[0])), max(0.0, min(1.0, focal[1]))
    left = int(round((nw - target_w) * fx))
    top = int(round((nh - target_h) * fy))
    left = max(0, min(nw - target_w, left))
    top = max(0, min(nh - target_h, top))
    return resized.crop((left, top, left + target_w, top + target_h))


def _compose_background(src_img: Image.Image, focal: list[float]) -> Image.Image:
    rgb = src_img.convert("RGB")
    iw, ih = rgb.size
    ratio = iw / float(max(1, ih))

    if ratio > 1.05:
        # Wide panel: zoomed blurred-replica backdrop + sharp centered card (zero black bars)
        bg = _fit_cover(rgb, CANVAS_W, CANVAS_H, [0.5, 0.5])
        bg = bg.filter(ImageFilter.GaussianBlur(radius=30))
        bg = ImageEnhance.Brightness(bg).enhance(0.46)
        bg = ImageEnhance.Color(bg).enhance(1.15)
        card_w = CANVAS_W - 72
        card_h = int(round(card_w / ratio))
        card = rgb.resize((card_w, card_h), Image.Resampling.LANCZOS)
        card = ImageEnhance.Contrast(card).enhance(1.12)
        card = ImageEnhance.Color(card).enhance(1.12)
        cx = (CANVAS_W - card_w) // 2
        cy = (CANVAS_H - card_h) // 2
        # Soft drop shadow
        shadow = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        sdraw.rounded_rectangle([cx - 8, cy + 12, cx + card_w + 8, cy + card_h + 24], radius=22, fill=(0, 0, 0, 175))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=18))
        base = Image.alpha_composite(bg.convert("RGBA"), shadow)
        mask = Image.new("L", (card_w, card_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, card_w, card_h], radius=18, fill=255)
        base.paste(card.convert("RGBA"), (cx, cy), mask)
        return base

    full = _fit_cover(rgb, CANVAS_W, CANVAS_H, focal)
    full = ImageEnhance.Contrast(full).enhance(1.14)
    full = ImageEnhance.Color(full).enhance(1.12)
    return full.convert("RGBA")


def _apply_vignette_gradients(canvas: Image.Image) -> Image.Image:
    overlay = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    # Top gradient for upper headline readability
    for y in range(620):
        alpha = int(175 * ((1.0 - y / 620.0) ** 1.6))
        draw.line([(0, y), (CANVAS_W, y)], fill=(0, 0, 0, alpha))
    # Bottom gradient for lower headline/badge readability
    for i in range(620):
        y = CANVAS_H - 1 - i
        alpha = int(205 * ((1.0 - i / 620.0) ** 1.5))
        draw.line([(0, y), (CANVAS_W, y)], fill=(0, 0, 0, alpha))
    return Image.alpha_composite(canvas, overlay)


def _wrap_headline(words: list[str], font, draw: ImageDraw.ImageDraw, max_w: int = 940) -> list[list[str]]:
    lines: list[list[str]] = []
    cur: list[str] = []
    for w in words:
        test = " ".join(cur + [w])
        bbox = draw.textbbox((0, 0), test, font=font, stroke_width=14)
        if cur and (bbox[2] - bbox[0]) > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines[:3]


def _pick_best_scene(project_dir: Path, sb: StoryboardFile, scene_id: str | None) -> tuple[Path, list[float]]:
    if scene_id:
        for sc in sb.scenes:
            if sc.scene_id == scene_id and sc.media_type == "panel":
                return project_dir / sc.media_path, list(sc.focal_point)

    audit_path = project_dir / "05_visual_audit.json"
    if audit_path.is_file():
        try:
            audit = load_json_model(audit_path, VisualAuditFile)
            best_score = -1.0
            best_scene = None
            by_id = {s.scene_id: s for s in sb.scenes if s.media_type == "panel"}
            for res in audit.scenes:
                sc = by_id.get(res.scene_id)
                if not sc:
                    continue
                if not (project_dir / sc.media_path).is_file():
                    continue
                # Prefer standalone readable + high emotional impact
                score = (res.emotional_impact * 1.5) + (res.is_standalone_readable * 2.5) + (res.semantic_match * 0.5)
                if score > best_score:
                    best_score = score
                    best_scene = sc
            if best_scene is not None:
                return project_dir / best_scene.media_path, list(best_scene.focal_point)
        except Exception:
            pass

    for sc in sb.scenes:
        if sc.media_type == "panel" and (project_dir / sc.media_path).is_file():
            return project_dir / sc.media_path, list(sc.focal_point)
    raise FileNotFoundError("No valid comic panel found to generate thumbnail.png.")


def generate_thumbnail(
    image_path: Path,
    out_path: Path,
    *,
    headline: str,
    highlight_word: str = "",
    badge: str | None = None,
    focal_point: list[float] | None = None,
) -> Path:
    """Render a 1080x1920 vertical thumbnail PNG from a comic panel."""
    focal = focal_point or [0.5, 0.42]
    with Image.open(image_path) as raw:
        canvas = _compose_background(raw, focal)
    canvas = _apply_vignette_gradients(canvas)

    draw = ImageDraw.Draw(canvas)
    words = [w.upper() for w in headline.strip().split() if w.strip()]
    if words:
        font_size = 132 if len(words) <= 3 else (112 if len(words) <= 5 else 94)
        font = _load_bold_font(font_size)
        lines = _wrap_headline(words, font, draw, max_w=940)
        line_h = int(font_size * 1.14)
        total_h = line_h * len(lines)
        # Keep headline clear of hero's focal point!
        if focal[1] < 0.48:
            y_start = max(1120, min(1460 - total_h, 1260 - total_h // 2))
        else:
            y_start = max(250, min(420, 310))

        hl_clean = highlight_word.strip(".,!?:;\"'").upper()
        for li, line_words in enumerate(lines):
            # Measure exact line width with single-space gaps
            word_widths = []
            for w in line_words:
                bb = draw.textbbox((0, 0), w, font=font, stroke_width=16)
                word_widths.append(bb[2] - bb[0])
            gap = int(font_size * 0.24)
            line_w = sum(word_widths) + gap * max(0, len(line_words) - 1)
            x_cur = (CANVAS_W - line_w) // 2
            y_cur = y_start + li * line_h
            for w, ww in zip(line_words, word_widths):
                w_clean = w.strip(".,!?:;\"'").upper()
                color = RED if (hl_clean and w_clean == hl_clean) else YELLOW
                # Subtle drop shadow
                draw.text((x_cur + 5, y_cur + 7), w, font=font, fill=(0, 0, 0, 210), stroke_width=18, stroke_fill=(0, 0, 0, 210))
                draw.text((x_cur, y_cur), w, font=font, fill=color, stroke_width=15, stroke_fill=BLACK)
                x_cur += ww + gap

    if badge and badge.strip():
        b_text = badge.strip().upper()
        b_font = _load_bold_font(38)
        bb = draw.textbbox((0, 0), b_text, font=b_font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pad_x, pad_y = 34, 16
        bw, bh = tw + pad_x * 2, th + pad_y * 2
        bx = (CANVAS_W - bw) // 2
        by = 1520 if focal[1] < 0.48 else 1480
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=bh // 2, fill=(14, 18, 28, 225), outline=YELLOW, width=4)
        draw.text((bx + pad_x, by + pad_y - bb[1]), b_text, font=b_font, fill=WHITE)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, "PNG", optimize=True)
    return out_path


def _default_headline_from_title(title: str) -> str:
    words = [w for w in title.strip().split() if len(w) > 1]
    return " ".join(words[:4]).upper()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a 1080x1920 vertical thumbnail.png with headline and optional badge."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--headline", help="Custom cover headline (e.g. 'NO MERCY AT ALL')")
    parser.add_argument("--highlight", help="Single headline word highlighted in red")
    parser.add_argument("--badge", help="Optional bottom pill badge (comic title or short tagline)")
    parser.add_argument("--no-badge", action="store_true", help="Hide the bottom pill badge")
    parser.add_argument("--scene-id", help="Specific scene_id from 05_storyboard.json")
    parser.add_argument("--image", help="Direct image path (skips automatic scene picking)")
    parser.add_argument("--out", help="Output path (default: projects/<slug>/thumbnail.png)")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("thumbnail_generator", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        out_path = Path(args.out) if args.out else project_dir / "thumbnail.png"
        if out_path.is_file() and not args.force:
            logger.info("thumbnail.png already exists at %s. Use --force to regenerate.", out_path)
            return 0

        sb_path = project_dir / "05_storyboard.json"
        sb = load_json_model(sb_path, StoryboardFile) if sb_path.is_file() else None
        thumb_cfg = sb.thumbnail if sb else None

        if args.image:
            img_path = Path(args.image)
            focal = [0.5, 0.42]
        elif sb is not None:
            scene_id = args.scene_id or (thumb_cfg.scene_id if thumb_cfg else None)
            img_path, focal = _pick_best_scene(project_dir, sb, scene_id)
        else:
            logger.error("05_storyboard.json not found and --image was not provided.")
            return 2

        headline = args.headline or (thumb_cfg.headline if thumb_cfg and thumb_cfg.headline else "")
        if not headline and sb is not None:
            headline = _default_headline_from_title(sb.title)
        highlight = args.highlight or (thumb_cfg.highlight_word if thumb_cfg else "")
        if args.no_badge:
            badge = None
        elif args.badge is not None:
            badge = args.badge
        elif thumb_cfg is not None and thumb_cfg.badge is not None:
            badge = thumb_cfg.badge
        elif sb is not None:
            badge = sb.comic_title
        else:
            badge = None

        generate_thumbnail(
            img_path,
            out_path,
            headline=headline,
            highlight_word=highlight,
            badge=badge,
            focal_point=focal,
        )
        logger.info("thumbnail.png saved to %s (panel: %s)", out_path, img_path.name)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
