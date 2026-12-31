#!/usr/bin/env python3
"""Phase 5b: Compute mathematically safe 9:16 camera keyframes + validate timeline & transitions.

CRITICAL ANTI-BLACK-BORDER GUARANTEE:
- Clamps pan offsets strictly inside (canvas * (scale - 1)) / 2 so a full-bleed panel
  NEVER pulls inside the 1080x1920 border.
- Sets aspect_ratio on every scene so Remotion automatically uses the sharp blurred-replica
  card layout for wide/horizontal panels (aspect_ratio > 1.05).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import resolve_project_dir
from common.logging_utils import get_logger
from common.schemas import (
    CameraKeyframes,
    PanelsCatalogFile,
    StoryboardFile,
    StoryboardScene,
    load_json_model,
    save_json_model,
)


def compute_camera_for_scene(
    scene: StoryboardScene,
    preset: str,
    canvas_w: int,
    canvas_h: int,
    img_w: int,
    img_h: int,
) -> CameraKeyframes:
    intent = scene.camera_intent
    ratio = img_w / float(max(1, img_h))
    is_card = (
        preset == "blur-card"
        or scene.fit_mode == "blur-card"
        or (scene.fit_mode == "auto" and ratio > 1.05)
    )

    if is_card:
        # Sharp panel centered over replicated blurred backdrop with gentle smooth Ken Burns
        if intent == "zoom_out":
            return CameraKeyframes(startScale=1.08, endScale=1.00, startX=0.0, endX=0.0, startY=0.0, endY=0.0)
        if intent in {"pan_left", "pan_right"}:
            dx = -16.0 if intent == "pan_left" else 16.0
            return CameraKeyframes(startScale=1.05, endScale=1.08, startX=-dx, endX=dx, startY=0.0, endY=0.0)
        if intent in {"pan_up", "pan_down"}:
            dy = -16.0 if intent == "pan_up" else 16.0
            return CameraKeyframes(startScale=1.05, endScale=1.08, startX=0.0, endX=0.0, startY=-dy, endY=dy)
        if intent == "drift":
            return CameraKeyframes(startScale=1.01, endScale=1.06, startX=-10.0, endX=10.0, startY=-6.0, endY=6.0)
        return CameraKeyframes(startScale=1.00, endScale=1.08, startX=0.0, endX=0.0, startY=0.0, endY=0.0)

    # Full-bleed mode: scale slack strictly bounds pixel translation inside the 1080x1920 box!
    if preset == "fullbleed-noir":
        zoom_lo, zoom_hi = 1.03, 1.13
    else:  # kinetic-action
        zoom_lo, zoom_hi = 1.05, 1.18

    def _safe_clamp(scale: float, tx: float, ty: float) -> tuple[float, float]:
        max_dx = max(0.0, (canvas_w * (scale - 1.0)) / 2.0 - 2.0)
        max_dy = max(0.0, (canvas_h * (scale - 1.0)) / 2.0 - 2.0)
        return max(-max_dx, min(max_dx, tx)), max(-max_dy, min(max_dy, ty))

    if intent == "zoom_out":
        s0, s1 = zoom_hi, zoom_lo
        x0, y0 = _safe_clamp(s0, 0.0, -18.0)
        x1, y1 = _safe_clamp(s1, 0.0, 0.0)
    elif intent == "reveal_face":
        s0, s1 = zoom_lo, min(1.24, zoom_hi + 0.06)
        x0, y0 = _safe_clamp(s0, 0.0, 0.0)
        x1, y1 = _safe_clamp(s1, 0.0, -28.0)
    elif intent in {"pan_left", "pan_right"}:
        s0 = s1 = zoom_hi
        max_dx = max(0.0, (canvas_w * (s0 - 1.0)) / 2.0 - 2.0)
        sweep = min(max_dx, 56.0)
        sign = -1.0 if intent == "pan_left" else 1.0
        x0, y0 = _safe_clamp(s0, -sign * sweep, 0.0)
        x1, y1 = _safe_clamp(s1, sign * sweep, 0.0)
    elif intent in {"pan_up", "pan_down"}:
        s0 = s1 = zoom_hi
        max_dy = max(0.0, (canvas_h * (s0 - 1.0)) / 2.0 - 2.0)
        sweep = min(max_dy, 64.0)
        sign = -1.0 if intent == "pan_up" else 1.0
        x0, y0 = _safe_clamp(s0, 0.0, -sign * sweep)
        x1, y1 = _safe_clamp(s1, 0.0, sign * sweep)
    elif intent == "drift":
        s0, s1 = zoom_lo + 0.03, zoom_lo + 0.09
        x0, y0 = _safe_clamp(s0, -16.0, -12.0)
        x1, y1 = _safe_clamp(s1, 16.0, 12.0)
    else:  # zoom_in
        s0, s1 = zoom_lo, zoom_hi
        x0, y0 = _safe_clamp(s0, 0.0, 0.0)
        x1, y1 = _safe_clamp(s1, 0.0, -16.0)

    if abs(s1 - s0) < 0.01 and abs(x1 - x0) + abs(y1 - y0) < 6.0:
        s1 = round(s0 + 0.06, 3)

    return CameraKeyframes(
        startScale=round(s0, 4),
        endScale=round(s1, 4),
        startX=round(x0, 2),
        endX=round(x1, 2),
        startY=round(y0, 2),
        endY=round(y1, 2),
    )


def validate_timeline_and_transitions(sb: StoryboardFile, logger) -> list[str]:
    warnings: list[str] = []
    if not sb.scenes:
        raise ValueError("Storyboard contains no scenes.")

    scenes = sorted(sb.scenes, key=lambda s: s.start_ms)
    if scenes[0].start_ms > 0:
        warnings.append(f"Opening gap: first scene starts at {scenes[0].start_ms}ms.")
    for prev, cur in zip(scenes, scenes[1:]):
        if cur.start_ms > prev.end_ms + 5:
            warnings.append(f"Timeline gap between {prev.scene_id} ({prev.end_ms}ms) and {cur.scene_id} ({cur.start_ms}ms).")
        if cur.start_ms < prev.end_ms - 5:
            warnings.append(f"Overlap between {prev.scene_id} ({prev.end_ms}ms) and {cur.scene_id} ({cur.start_ms}ms).")

    total = len(scenes)
    dry_group = sum(1 for s in scenes if s.transition_in in {"cut", "zoom-punch"})
    fluid_group = sum(
        1
        for s in scenes
        if s.transition_in.startswith(("blur-slide-", "whip-pan-", "zoom-blur-", "spin-blur-"))
        or s.transition_in == "panel-pop-in"
    )
    impact_group = sum(1 for s in scenes if s.transition_in in {"flash-impact", "shake", "glitch-cut"})
    logger.info(
        "Transitions (target ~60/28/12): dry/punch=%.0f%% (%d), fluid=%.0f%% (%d), impact/glitch=%.0f%% (%d)",
        100 * dry_group / total,
        dry_group,
        100 * fluid_group / total,
        fluid_group,
        100 * impact_group / total,
        impact_group,
    )
    return warnings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute safe 9:16 camera keyframes (zero black borders) and validate timeline/transitions."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--storyboard", help="Custom path to 05_storyboard.json")
    parser.add_argument("--output", help="Write to another file (default: update in-place)")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("smart_crop", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        sb_path = Path(args.storyboard) if args.storyboard else project_dir / "05_storyboard.json"
        if not sb_path.is_file():
            logger.error("05_storyboard.json not found at %s.", sb_path)
            return 2

        sb = load_json_model(sb_path, StoryboardFile)
        catalog_map = {}
        cat_path = project_dir / "02_panels_catalog.json"
        if cat_path.is_file():
            cat = load_json_model(cat_path, PanelsCatalogFile)
            catalog_map = {p.panel_id: p for p in cat.panels}

        for scene in sb.scenes:
            if scene.media_type != "panel":
                continue
            img_path = project_dir / scene.media_path
            if img_path.is_file():
                with Image.open(img_path) as im:
                    img_w, img_h = im.size
            else:
                panel_entry = catalog_map.get(scene.panel_id or "")
                img_w, img_h = (panel_entry.width, panel_entry.height) if panel_entry else (sb.width, sb.height)

            scene.aspect_ratio = round(img_w / float(max(1, img_h)), 3)
            scene.camera = compute_camera_for_scene(scene, sb.preset, sb.width, sb.height, img_w, img_h)

        warnings = validate_timeline_and_transitions(sb, logger)
        for w in warnings:
            logger.warning("%s", w)

        out_path = Path(args.output) if args.output else sb_path
        save_json_model(out_path, sb)
        logger.info("smart_crop complete: %d scene(s) updated in %s.", len(sb.scenes), out_path)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
