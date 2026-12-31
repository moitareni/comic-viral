#!/usr/bin/env python3
"""Phase 2b: Comic panel extraction with codeShare/comic-panel-extract adapter + OpenCV fallback.

Primary adapter mirrors https://huggingface.co/codeShare/comic-panel-extract
(deeppanel_model.keras: RGB 256x256 / 255.0 -> binary mask -> INTER_NEAREST resize -> contours).
Automatic OpenCV gutter/contour fallback works immediately without TensorFlow installed.
Enforces Western LTR reading order (row bands with Y-tolerance) and configurable edge inset.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import get_api_key, resolve_project_dir, to_posix_rel
from common.logging_utils import get_logger
from common.schemas import RawPanelEntry, RawPanelsFile, save_json_model, should_skip_output

HF_REPO_ID = "codeShare/comic-panel-extract"
HF_MODEL_FILENAME = "deeppanel_model.keras"


def _natural_key(path: Path) -> list:
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", path.name.lower())]


def _extract_page_num(path: Path, fallback_idx: int) -> int:
    nums = re.findall(r"\d+", path.stem)
    return int(nums[-1]) if nums else fallback_idx


def _box_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter == 0:
        return 0.0
    area_a = (ax2 - ax1) * (ay2 - ay1)
    area_b = (bx2 - bx1) * (by2 - by1)
    return inter / float(area_a + area_b - inter)


def _is_contained(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int], margin: int = 8) -> bool:
    return (
        inner[0] >= outer[0] - margin
        and inner[1] >= outer[1] - margin
        and inner[2] <= outer[2] + margin
        and inner[3] <= outer[3] + margin
    )


def _dedupe_boxes(boxes: list[tuple[int, int, int, int]], page_w: int, page_h: int) -> list[tuple[int, int, int, int]]:
    page_area = float(page_w * page_h)
    # Filter tiny noise
    filtered = [
        b for b in boxes
        if (b[2] - b[0]) >= max(40, int(page_w * 0.08))
        and (b[3] - b[1]) >= max(40, int(page_h * 0.06))
        and ((b[2] - b[0]) * (b[3] - b[1])) >= page_area * 0.018
    ]
    # Sort largest first so outer panels survive over nested sub-regions
    filtered.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
    kept: list[tuple[int, int, int, int]] = []
    for box in filtered:
        if any(_is_contained(box, other) or _box_iou(box, other) > 0.65 for other in kept):
            continue
        kept.append(box)
    return kept


def sort_panels_ltr(boxes: list[tuple[int, int, int, int]], y_tolerance_ratio: float = 0.08) -> list[tuple[int, int, int, int]]:
    """Western Left-to-Right, Top-to-Bottom reading order using recursive XY-cut.

    Handles tall left panels next to two stacked right panels accurately.
    """
    if len(boxes) <= 1:
        return list(boxes)

    def _xy_sort(group: list[tuple[int, int, int, int]], depth: int = 0) -> list[tuple[int, int, int, int]]:
        if len(group) <= 1 or depth > 12:
            return sorted(group, key=lambda b: (b[1], b[0]))

        min_y = min(b[1] for b in group)
        max_y = max(b[3] for b in group)
        span_y = max(1, max_y - min_y)
        y_tol = max(12.0, span_y * y_tolerance_ratio)

        # 1) Try horizontal row-band split (projected Y intervals)
        by_y = sorted(group, key=lambda b: b[1])
        row_bands: list[list[tuple[int, int, int, int]]] = [[by_y[0]]]
        band_bottom = by_y[0][3]
        for box in by_y[1:]:
            # Separate band if box starts clearly below previous band bottom (within tolerance)
            if box[1] >= band_bottom - y_tol * 0.35:
                row_bands.append([box])
                band_bottom = box[3]
            else:
                row_bands[-1].append(box)
                band_bottom = max(band_bottom, box[3])

        if len(row_bands) > 1:
            ordered: list[tuple[int, int, int, int]] = []
            for band in row_bands:
                ordered.extend(_xy_sort(band, depth + 1))
            return ordered

        # 2) Otherwise try vertical column split (tall panel on left, stacked on right)
        by_x = sorted(group, key=lambda b: b[0])
        col_bands: list[list[tuple[int, int, int, int]]] = [[by_x[0]]]
        col_right = by_x[0][2]
        min_x = min(b[0] for b in group)
        max_x = max(b[2] for b in group)
        x_tol = max(12.0, (max_x - min_x) * 0.05)
        for box in by_x[1:]:
            if box[0] >= col_right - x_tol * 0.35:
                col_bands.append([box])
                col_right = box[2]
            else:
                col_bands[-1].append(box)
                col_right = max(col_right, box[2])

        if len(col_bands) > 1:
            ordered = []
            for col in col_bands:
                ordered.extend(_xy_sort(col, depth + 1))
            return ordered

        # 3) Fallback: cluster by quantized top-Y then left-X
        return sorted(group, key=lambda b: (round(b[1] / y_tol), b[0]))

    return _xy_sort(boxes)


class DeepPanelAdapter:
    """Adapter matching codeShare/comic-panel-extract (Keras v3)."""

    def __init__(self, model_path: str | None = None, logger=None):
        self.logger = logger
        self.model = None
        self.model_path = model_path
        self._load()

    def _load(self) -> None:
        import tensorflow as tf  # type: ignore

        path = self.model_path
        if not path:
            from huggingface_hub import hf_hub_download  # type: ignore

            token = get_api_key("HF_TOKEN", required=False)
            if self.logger:
                self.logger.info("Downloading/loading HF model %s/%s ...", HF_REPO_ID, HF_MODEL_FILENAME)
            path = hf_hub_download(
                repo_id=HF_REPO_ID,
                filename=HF_MODEL_FILENAME,
                token=token,
            )
        self.model = tf.keras.models.load_model(path)
        if self.logger:
            self.logger.info("DeepPanel loaded successfully: %s", path)

    def detect_boxes(self, image_bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
        orig_h, orig_w = image_bgr.shape[:2]
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (256, 256)) / 255.0
        input_tensor = np.expand_dims(resized, axis=0).astype(np.float32)

        mask_pred = self.model.predict(input_tensor, verbose=0)[0]
        if len(mask_pred.shape) == 3 and mask_pred.shape[-1] == 1:
            mask_pred = mask_pred.squeeze(axis=-1)

        mask = cv2.resize(mask_pred, (orig_w, orig_h), interpolation=cv2.INTER_NEAREST)
        binary = (mask > 0.5).astype(np.uint8) * 255
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        boxes: list[tuple[int, int, int, int]] = []
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if w >= 30 and h >= 30:
                boxes.append((x, y, x + w, y + h))
        return _dedupe_boxes(boxes, orig_w, orig_h)


def detect_boxes_opencv(image_bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Heuristic OpenCV panel extractor supporting white and black gutters."""
    h, w = image_bgr.shape[:2]
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)

    # Decide dominant border/gutter tone from image perimeter
    border_pixels = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    median_border = float(np.median(border_pixels))

    candidates: list[tuple[int, int, int, int]] = []

    def _run_mask(fg_mask: np.ndarray) -> list[tuple[int, int, int, int]]:
        k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        cleaned = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, k_close, iterations=2)
        cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, k_open, iterations=1)
        contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        found: list[tuple[int, int, int, int]] = []
        for cnt in contours:
            x, y, bw, bh = cv2.boundingRect(cnt)
            area = bw * bh
            if area < (w * h * 0.02):
                continue
            # Ignore full-page single box unless nothing else exists
            if bw > w * 0.96 and bh > h * 0.96:
                continue
            found.append((x, y, x + bw, y + bh))
        return found

    if median_border >= 180:
        # Light/white gutter page: panels are non-white regions
        _, mask_light = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)
        candidates = _run_mask(mask_light)
        if len(candidates) < 2:
            # Try slightly stricter threshold to break faint gutters
            _, mask_light2 = cv2.threshold(gray, 228, 255, cv2.THRESH_BINARY_INV)
            alt = _run_mask(mask_light2)
            if len(alt) > len(candidates):
                candidates = alt
    else:
        # Dark/black gutter page: panels are non-black regions or enclosed by edges
        _, mask_dark = cv2.threshold(gray, 28, 255, cv2.THRESH_BINARY)
        candidates = _run_mask(mask_dark)

    # Edge-based fallback if gutter threshold didn't separate panels
    if len(candidates) < 2:
        blur = cv2.GaussianBlur(gray, (3, 3), 0)
        edges = cv2.Canny(blur, 50, 150)
        k_dil = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        dilated = cv2.dilate(edges, k_dil, iterations=1)
        # Fill interior of contours
        filled = np.zeros_like(gray)
        cnts, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            x, y, bw, bh = cv2.boundingRect(c)
            if bw * bh >= w * h * 0.02 and not (bw > w * 0.96 and bh > h * 0.96):
                cv2.rectangle(filled, (x, y), (x + bw, y + bh), 255, -1)
        edge_boxes = _run_mask(filled)
        if len(edge_boxes) > len(candidates):
            candidates = edge_boxes

    return _dedupe_boxes(candidates, w, h)


def crop_and_save_panel(
    image_bgr: np.ndarray,
    box: tuple[int, int, int, int],
    out_path: Path,
    inset_px: int,
) -> tuple[int, int, list[int]]:
    h, w = image_bgr.shape[:2]
    x1, y1, x2, y2 = box
    # Apply inset safely without collapsing small panels
    safe_inset = min(inset_px, max(0, (x2 - x1) // 10), max(0, (y2 - y1) // 10))
    cx1 = max(0, min(w - 1, x1 + safe_inset))
    cy1 = max(0, min(h - 1, y1 + safe_inset))
    cx2 = max(cx1 + 1, min(w, x2 - safe_inset))
    cy2 = max(cy1 + 1, min(h, y2 - safe_inset))
    crop = image_bgr[cy1:cy2, cx1:cx2]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), crop, [int(cv2.IMWRITE_JPEG_QUALITY), 93])
    cw, ch = crop.shape[1], crop.shape[0]
    return cw, ch, [cx1, cy1, cx2, cy2]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract comic panels using DeepPanel (HF) with automatic OpenCV fallback and LTR ordering."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--issue-id", help="Process only a specific issue ID")
    parser.add_argument("--backend", choices=["auto", "deeppanel", "opencv"], default="auto")
    parser.add_argument("--model-path", help="Optional local path to deeppanel_model.keras")
    parser.add_argument("--inset", type=int, default=3, help="Edge inset in pixels to trim gutters (default: 3)")
    parser.add_argument("--max-pages", type=int, help="Cap processed pages per issue")
    parser.add_argument("--include-splash-fallback", action="store_true", default=True)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("panel_extractor", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        raw_out_path = project_dir / "panels_raw.json"
        if should_skip_output(raw_out_path, RawPanelsFile, args.force):
            logger.info("panels_raw.json already exists and is valid. Use --force to regenerate.")
            return 0

        raw_comics_dir = project_dir / "raw_comics"
        if not raw_comics_dir.is_dir():
            logger.error("Directory %s not found. Run comic_ingest.py first.", raw_comics_dir)
            return 2

        issue_dirs = sorted(
            [d for d in raw_comics_dir.iterdir() if d.is_dir() and (d / "pages").is_dir()],
            key=_natural_key,
        )
        if args.issue_id:
            issue_dirs = [d for d in issue_dirs if d.name == args.issue_id]
        if not issue_dirs:
            logger.error("No issue directories containing 'pages/' found in %s.", raw_comics_dir)
            return 2

        deeppanel = None
        active_backend = args.backend
        if args.backend in {"auto", "deeppanel"}:
            try:
                deeppanel = DeepPanelAdapter(model_path=args.model_path, logger=logger)
                active_backend = "deeppanel"
            except Exception as exc:
                if args.backend == "deeppanel":
                    raise RuntimeError(
                        f"DeepPanel backend requested but unavailable: {exc}. "
                        "Install tensorflow and huggingface_hub or use --backend opencv."
                    ) from exc
                logger.warning("DeepPanel unavailable (%s). Using automatic OpenCV fallback.", exc)
                active_backend = "opencv"

        panels_dir = project_dir / "panels"
        panels_dir.mkdir(parents=True, exist_ok=True)
        all_entries: list[RawPanelEntry] = []

        for issue_dir in issue_dirs:
            issue_id = issue_dir.name
            pages = sorted(
                [p for p in (issue_dir / "pages").iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}],
                key=_natural_key,
            )
            if args.max_pages:
                pages = pages[: args.max_pages]
            logger.info("Extracting panels from '%s' (%d pages, backend=%s)...", issue_id, len(pages), active_backend)

            for p_idx, page_path in enumerate(pages, start=1):
                img = cv2.imread(str(page_path))
                if img is None:
                    logger.warning("Failed to read page %s", page_path)
                    continue
                ph, pw = img.shape[:2]
                page_num = _extract_page_num(page_path, p_idx)
                used_extractor = active_backend

                boxes: list[tuple[int, int, int, int]] = []
                if deeppanel is not None:
                    boxes = deeppanel.detect_boxes(img)
                    if not boxes:
                        boxes = detect_boxes_opencv(img)
                        used_extractor = "opencv_fallback"
                else:
                    boxes = detect_boxes_opencv(img)

                # Splash fallback if zero panels or very low coverage
                total_area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
                is_splash_page = False
                if args.include_splash_fallback and (not boxes or total_area < pw * ph * 0.20):
                    boxes = [(0, 0, pw, ph)]
                    is_splash_page = True
                    used_extractor = f"{used_extractor}_splash"

                ordered_boxes = sort_panels_ltr(boxes)
                for idx, box in enumerate(ordered_boxes):
                    panel_id = f"{issue_id}_p{page_num:03d}_{idx:02d}"
                    out_file = panels_dir / f"{panel_id}.jpg"
                    cw, ch, final_bbox = crop_and_save_panel(
                        img,
                        box,
                        out_file,
                        inset_px=0 if is_splash_page else args.inset,
                    )
                    all_entries.append(
                        RawPanelEntry(
                            panel_id=panel_id,
                            issue_id=issue_id,
                            page=page_num,
                            panel_index=idx,
                            image_path=to_posix_rel(out_file, project_dir),
                            width=cw,
                            height=ch,
                            aspect_ratio=round(cw / float(max(1, ch)), 3),
                            bbox=final_bbox,
                            is_splash=is_splash_page,
                            extractor=used_extractor,
                        )
                    )
                logger.debug("Page %03d: %d panel(s) [%s]", page_num, len(ordered_boxes), used_extractor)

        raw_file = RawPanelsFile(
            project_slug=project_dir.name,
            backend=active_backend,
            inset_px=args.inset,
            panels=all_entries,
        )
        save_json_model(raw_out_path, raw_file)
        logger.info("Done: %d panel(s) saved to %s (manifest: %s)", len(all_entries), panels_dir, raw_out_path)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
