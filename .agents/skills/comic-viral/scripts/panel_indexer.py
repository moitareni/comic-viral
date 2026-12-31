#!/usr/bin/env python3
"""Phase 2c: Fast parallel multimodal panel indexing via Gemini contact sheets -> 02_panels_catalog.json.

Upgrades:
- Default model: `gemini-3.5-flash-lite` (fast, accurate, high throughput).
- Parallel batch indexing via ThreadPoolExecutor(max_workers=4).
- Extracts critical visual-clarity fields for `visual_director.py`:
  `visual_subjects`, `standalone_clarity` (1..5), `is_abstract_fragment`.
- `--scan-panels-dir` scans ALL image files currently inside `projects/<slug>/panels/`
  (including manually sliced hero crops) without needing to re-extract pages.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import datetime as dt
import io
import json
import math
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import get_gemini_client, resolve_project_dir, to_posix_rel
from common.logging_utils import get_logger
from common.schemas import (
    PanelCatalogEntry,
    PanelsCatalogFile,
    RawPanelEntry,
    RawPanelsFile,
    load_json_model,
    save_json_model,
    should_skip_output,
)

DEFAULT_MODEL = "gemini-3.5-flash-lite"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def build_contact_sheet(panels: list[tuple[int, RawPanelEntry, Path]], cols: int = 3) -> bytes:
    """Create a numbered JPEG contact sheet from a batch of panels."""
    cell_w, cell_h = 480, 480
    header_h = 36
    rows = math.ceil(len(panels) / cols)
    canvas = Image.new("RGB", (cols * cell_w, rows * (cell_h + header_h)), (22, 22, 26))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arial.ttf", 19)
    except Exception:
        font = ImageFont.load_default()

    for idx, (local_num, entry, img_path) in enumerate(panels):
        r = idx // cols
        c = idx % cols
        x0 = c * cell_w
        y0 = r * (cell_h + header_h)
        draw.rectangle([x0 + 2, y0 + 2, x0 + cell_w - 2, y0 + header_h - 2], fill=(255, 214, 0))
        label = f"#{local_num}  {entry.panel_id} ({entry.width}x{entry.height}, ar={entry.aspect_ratio:.2f})"
        draw.text((x0 + 8, y0 + 7), label[:48], fill=(0, 0, 0), font=font)
        with Image.open(img_path) as im:
            im = im.convert("RGB")
            im.thumbnail((cell_w - 16, cell_h - 16), Image.Resampling.LANCZOS)
            px = x0 + (cell_w - im.width) // 2
            py = y0 + header_h + (cell_h - im.height) // 2
            canvas.paste(im, (px, py))

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=86)
    return buf.getvalue()


def _extract_json_array(text: str) -> list[dict]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("panels"), list):
            return data["panels"]
    except json.JSONDecodeError:
        pass
    match = re.search(r"\[[\s\S]*\]", cleaned)
    if match:
        return json.loads(match.group(0))
    raise ValueError("Gemini response did not contain a valid JSON array.")


def analyze_batch_gemini(model: str, batch: list[tuple[int, RawPanelEntry, Path]], logger) -> dict[int, dict]:
    client = get_gemini_client(v1beta=False, timeout_ms=90_000)
    sheet_bytes = build_contact_sheet(batch)
    sheet_b64 = base64.b64encode(sheet_bytes).decode("ascii")
    indices_desc = ", ".join(f"#{i} ({e.panel_id})" for i, e, _ in batch)
    prompt = (
        "Analyze each numbered comic panel in this contact sheet strictly and critically: "
        f"{indices_desc}. "
        "Return ONLY a JSON array (no prose) with one object per panel using keys:\n"
        "- index (int matching #N)\n"
        "- description (concise 1-2 sentence description in English of WHAT is literally shown)\n"
        "- visual_subjects (list of 2-4 concrete literal phrases in English, e.g. 'Spider-Man climbing out of grave', 'Mary Jane crying by the window', 'villain aiming rifle in the rain')\n"
        "- characters (list of strings)\n"
        "- emotion (one of: neutral, tension, shock, anger, sadness, humor, epic, mystery, despair, relief, love)\n"
        "- energy (low, medium, high)\n"
        "- focal_point ([x, y] normalized 0..1 pointing to main face/action center)\n"
        "- intrusive_balloon (bool: true if speech balloons obscure central focal subject)\n"
        "- standalone_clarity (int 1..5: 1=abstract fragment like single eye/hand/texture unrecognizable in 1.5s; 3=moderate; 5=iconic unmistakable scene)\n"
        "- is_abstract_fragment (bool: true if viewer CANNOT immediately tell who/what is happening without prior comic context, e.g. extreme eye/mouth/arm zoom or empty panel)\n"
        "- tags (list of 3-5 lowercase search tags)"
    )
    interaction = client.interactions.create(
        model=model,
        input=[
            {"type": "text", "text": prompt},
            {"type": "image", "mime_type": "image/jpeg", "data": sheet_b64},
        ],
    )
    items = _extract_json_array(interaction.output_text or "[]")
    by_idx: dict[int, dict] = {}
    for item in items:
        if isinstance(item, dict) and "index" in item:
            try:
                by_idx[int(item["index"])] = item
            except (TypeError, ValueError):
                continue
    logger.debug("Gemini cataloged %d/%d panels in batch.", len(by_idx), len(batch))
    return by_idx


def analyze_panel_heuristic(img_path: Path, entry: RawPanelEntry) -> dict:
    img = cv2.imread(str(img_path))
    is_extreme_strip = entry.aspect_ratio < 0.42 or entry.aspect_ratio > 2.6 or min(entry.width, entry.height) < 240
    if img is None:
        return {
            "description": f"Panel {entry.panel_id} (page {entry.page})",
            "visual_subjects": [],
            "characters": [],
            "emotion": "neutral",
            "energy": "medium",
            "focal_point": [0.5, 0.45],
            "intrusive_balloon": False,
            "standalone_clarity": 1 if is_extreme_strip else 3,
            "is_abstract_fragment": is_extreme_strip,
            "tags": ["splash"] if entry.is_splash else ["panel"],
        }
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    edges = cv2.Canny(gray, 80, 180).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    weight = edges * (1.15 - 0.3 * (yy / float(max(1, h))))
    total = float(weight.sum())
    if total > 10.0:
        fx = float((weight * xx).sum() / (total * max(1, w)))
        fy = float((weight * yy).sum() / (total * max(1, h)))
    else:
        fx, fy = 0.5, 0.45
    fx = max(0.18, min(0.82, fx))
    fy = max(0.18, min(0.75, fy))

    center = gray[int(h * 0.25) : int(h * 0.75), int(w * 0.25) : int(w * 0.75)]
    white_ratio = float(np.mean(center > 240)) if center.size else 0.0
    intrusive = white_ratio > 0.30
    edge_density = float(np.mean(edges > 0))
    energy = "high" if edge_density > 0.14 else ("medium" if edge_density > 0.07 else "low")
    return {
        "description": f"Panel from page {entry.page} ({entry.width}x{entry.height}, offline heuristic).",
        "visual_subjects": [],
        "characters": [],
        "emotion": "tension" if energy == "high" else "neutral",
        "energy": energy,
        "focal_point": [round(fx, 3), round(fy, 3)],
        "intrusive_balloon": intrusive,
        "standalone_clarity": 1 if is_extreme_strip else 3,
        "is_abstract_fragment": is_extreme_strip,
        "tags": (["splash"] if entry.is_splash else ["panel"]) + (["balloon-center"] if intrusive else []),
    }


def scan_panels_directory(project_dir: Path) -> list[RawPanelEntry]:
    panels_dir = project_dir / "panels"
    if not panels_dir.is_dir():
        return []
    entries: list[RawPanelEntry] = []
    for idx, p in enumerate(sorted(panels_dir.iterdir())):
        if not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
            continue
        try:
            with Image.open(p) as im:
                w, h = im.size
        except Exception:
            continue
        nums = re.findall(r"p(\d+)", p.stem)
        page_num = int(nums[-1]) if nums else (idx + 1)
        entries.append(
            RawPanelEntry(
                panel_id=p.stem,
                issue_id="panels_dir",
                page=page_num,
                panel_index=idx,
                image_path=to_posix_rel(p, project_dir),
                width=w,
                height=h,
                aspect_ratio=round(w / float(max(1, h)), 3),
                bbox=[0, 0, w, h],
                is_splash=(w >= 700 and h >= 1000),
                extractor="scan",
            )
        )
    return entries


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Index comic panels into 02_panels_catalog.json in parallel using Gemini contact sheets."
    )
    parser.add_argument("--project", required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--batch-size", type=int, default=6)
    parser.add_argument("--workers", type=int, default=4, help="Parallel batches (default: 4)")
    parser.add_argument("--max-panels", type=int)
    parser.add_argument("--scan-panels-dir", action="store_true", help="Index all images currently inside projects/<slug>/panels/")
    parser.add_argument("--offline-heuristic", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("panel_indexer", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        out_path = project_dir / "02_panels_catalog.json"
        if should_skip_output(out_path, PanelsCatalogFile, args.force):
            logger.info("02_panels_catalog.json already exists and is valid. Use --force to regenerate.")
            return 0

        if args.scan_panels_dir:
            raw_panels = scan_panels_directory(project_dir)
        else:
            raw_path = project_dir / "panels_raw.json"
            if not raw_path.is_file():
                logger.error("panels_raw.json not found (use --scan-panels-dir or run panel_extractor.py first).")
                return 2
            raw_panels = load_json_model(raw_path, RawPanelsFile).panels

        if args.max_panels:
            raw_panels = raw_panels[: args.max_panels]
        if not raw_panels:
            logger.error("No panels found to index.")
            return 2

        used_model = "offline-heuristic" if args.offline_heuristic else args.model
        batch_size = max(1, min(10, args.batch_size))
        batches = [
            (start, [(i, entry, project_dir / entry.image_path) for i, entry in enumerate(raw_panels[start : start + batch_size])])
            for start in range(0, len(raw_panels), batch_size)
        ]

        results_by_start: dict[int, dict[int, dict]] = {}
        if not args.offline_heuristic:
            logger.info("Indexing %d panels in %d batch(es) (%d workers, model=%s)...", len(raw_panels), len(batches), args.workers, args.model)

            def _run_batch(item):
                st, b = item
                try:
                    return st, analyze_batch_gemini(args.model, b, logger), None
                except Exception as exc:
                    return st, {}, str(exc)

            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
                for st, meta_map, err in pool.map(_run_batch, batches):
                    if err:
                        logger.warning("Batch %d failed (%s); applying offline heuristic.", st + 1, err)
                    else:
                        logger.info("Batch %d..%d indexed via %s (%d items).", st + 1, min(len(raw_panels), st + batch_size), args.model, len(meta_map))
                    results_by_start[st] = meta_map

        indexed_entries: list[PanelCatalogEntry] = []
        for st, batch in batches:
            meta_map = results_by_start.get(st, {})
            for local_idx, entry, img_path in batch:
                meta = meta_map.get(local_idx) or analyze_panel_heuristic(img_path, entry)
                fp = meta.get("focal_point") or [0.5, 0.45]
                if not isinstance(fp, list) or len(fp) != 2:
                    fp = [0.5, 0.45]
                is_strip = entry.aspect_ratio < 0.42 or entry.aspect_ratio > 2.6 or min(entry.width, entry.height) < 240
                raw_clarity = int(meta.get("standalone_clarity", 3)) if str(meta.get("standalone_clarity", "")).isdigit() else 3
                clarity = max(1, min(5, raw_clarity))
                is_abstract = bool(meta.get("is_abstract_fragment", False)) or is_strip
                if is_strip:
                    clarity = min(clarity, 2)
                indexed_entries.append(
                    PanelCatalogEntry(
                        panel_id=entry.panel_id,
                        issue_id=entry.issue_id,
                        page=entry.page,
                        panel_index=entry.panel_index,
                        image_path=entry.image_path,
                        width=entry.width,
                        height=entry.height,
                        aspect_ratio=entry.aspect_ratio,
                        bbox=entry.bbox,
                        description=str(meta.get("description", "")),
                        characters=[str(c) for c in meta.get("characters", []) if c],
                        emotion=str(meta.get("emotion", "neutral")),
                        energy=str(meta.get("energy", "medium")),
                        focal_point=[float(fp[0]), float(fp[1])],
                        is_splash=entry.is_splash,
                        intrusive_balloon=bool(meta.get("intrusive_balloon", False)),
                        tags=[str(t) for t in meta.get("tags", []) if t],
                        visual_subjects=[str(s) for s in meta.get("visual_subjects", []) if s],
                        standalone_clarity=clarity,
                        is_abstract_fragment=is_abstract,
                    )
                )

        catalog = PanelsCatalogFile(
            project_slug=project_dir.name,
            indexed_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            indexer_model=used_model,
            panels=indexed_entries,
        )
        save_json_model(out_path, catalog)
        usable = sum(1 for p in indexed_entries if not p.is_abstract_fragment and p.standalone_clarity >= 3)
        logger.info("Catalog saved to %s (%d panels, %d passing geometric/clarity checks).", out_path, len(indexed_entries), usable)
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
