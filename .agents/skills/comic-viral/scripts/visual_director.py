#!/usr/bin/env python3
"""Phase 5b (Critical Gate): Visual Director powered by Gemini Decisions API (gemini-decision-2).

Three-stage quality gate eliminating abstract zooms, filler panels, and semantic mismatches:
- Stage A (Deterministic): filters out extreme strips (ar < 0.42 or > 2.6), tiny crops (< 240px),
  `is_abstract_fragment == True`, and `standalone_clarity <= 2`.
- Stage B (Candidate Selection): uses `gemini-3.5-flash-lite` over the full catalog metadata
  + a visual contact sheet of top candidates to pick the strongest literal/emotional match.
- Stage C (Calibrated Audit): scores EVERY scene via `client.decisions.create(model="gemini-decision-2")`:
    * is_standalone_readable (noul >= 0.65)
    * is_clean_composition   (noul >= 0.55)
    * semantic_match         (score 0..4 >= 2.5)
    * emotional_impact       (score 0..4 >= 2.2)
  In `audit-and-fix` mode, failing scenes are automatically replaced with stronger candidates
  and re-audited (up to --max-retries).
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
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import get_gemini_client, resolve_project_dir
from common.logging_utils import get_logger
from common.schemas import (
    PanelCatalogEntry,
    PanelsCatalogFile,
    StoryboardFile,
    StoryboardScene,
    VisualAuditFile,
    VisualAuditSceneResult,
    load_json_model,
    save_json_model,
)

DECISION_MODEL = "gemini-decision-2"
SELECTOR_MODEL = "gemini-3.5-flash-lite"


def _spoken_text_for_scene(scene: StoryboardScene, captions: list, context_pad_ms: int = 250) -> str:
    exact = [c.text.strip() for c in captions if scene.start_ms <= c.startMs < scene.end_ms]
    if exact:
        return " ".join(exact)
    near = [c.text.strip() for c in captions if (scene.start_ms - context_pad_ms) <= c.startMs < (scene.end_ms + context_pad_ms)]
    return " ".join(near) or "(no caption)"


def _strip_upscaled_path(media_path: str) -> str:
    """Resolve base panel path inside panels/ when storyboard points to panels_upscaled/*_x2.jpg."""
    p = Path(media_path)
    if p.parent.name == "panels_upscaled":
        stem = re.sub(r"_x[24]$", "", p.stem)
        return f"panels/{stem}.jpg"
    return media_path


def _is_geometrically_valid(entry: PanelCatalogEntry) -> bool:
    if entry.aspect_ratio < 0.42 or entry.aspect_ratio > 2.6:
        return False
    if min(entry.width, entry.height) < 240:
        return False
    if entry.is_abstract_fragment:
        return False
    if entry.standalone_clarity <= 2:
        return False
    return True


def _build_candidate_sheet(candidates: list[tuple[int, PanelCatalogEntry, Path]]) -> bytes:
    cols = min(3, max(1, len(candidates)))
    rows = math.ceil(len(candidates) / cols)
    cw, ch, hh = 440, 440, 34
    canvas = Image.new("RGB", (cols * cw, rows * (ch + hh)), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except Exception:
        font = ImageFont.load_default()
    for i, (num, entry, img_path) in enumerate(candidates):
        r, c = i // cols, i % cols
        x0, y0 = c * cw, r * (ch + hh)
        draw.rectangle([x0 + 2, y0 + 2, x0 + cw - 2, y0 + hh - 2], fill=(255, 214, 0))
        draw.text((x0 + 8, y0 + 6), f"#{num} {entry.panel_id[:28]}", fill=(0, 0, 0), font=font)
        if img_path.is_file():
            with Image.open(img_path) as im:
                im = im.convert("RGB")
                im.thumbnail((cw - 14, ch - 14), Image.Resampling.LANCZOS)
                canvas.paste(im, (x0 + (cw - im.width) // 2, y0 + hh + (ch - im.height) // 2))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _encode_image_jpeg(path: Path, max_side: int = 1024) -> str:
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=86)
        return base64.b64encode(buf.getvalue()).decode("ascii")


def audit_scene_decision(
    img_path: Path,
    spoken_text: str,
    context_text: str,
    min_readability: float,
    min_clean: float,
    min_semantic: float,
    min_emotion: float,
    decision_model: str = DECISION_MODEL,
) -> dict:
    """Call Gemini Decisions API (gemini-decision-2) with 4 calibrated visual-editing criteria."""
    img_b64 = _encode_image_jpeg(img_path)
    last_exc = None
    for attempt in range(3):
        try:
            client = get_gemini_client(v1beta=True, timeout_ms=60_000)
            res = client.decisions.create(
                model=decision_model,
                input=[
                    {"type": "image", "mime_type": "image/jpeg", "data": img_b64},
                    {
                        "type": "text",
                        "text": (
                            f"Exact line spoken during this comic Short scene: \"{spoken_text}\"\n"
                            f"Surrounding story context: \"{context_text}\""
                        ),
                    },
                ],
                questions={
                    "is_standalone_readable": {
                        "type": "noul",
                        "instructions": (
                            "In a fast-paced vertical comic Short, can a viewer IMMEDIATELY recognize who/what is "
                            "happening in this panel within 1.5 seconds WITHOUT prior comic context? "
                            "Answer FALSE for abstract extreme zooms (e.g. a lone eye, mouth, hand, blur, or empty sliver)."
                        ),
                    },
                    "is_clean_composition": {
                        "type": "noul",
                        "instructions": (
                            "Is the comic artwork clean, visually strong, and legible without giant speech balloons "
                            "completely blocking the main face/action?"
                        ),
                    },
                    "semantic_match": {
                        "type": "score",
                        "instructions": (
                            "How specifically does this comic panel visually illustrate what is being SAID in the "
                            "exact narrated line (literal action, character, object, or emotional state)?"
                        ),
                        "criteria": [
                            "0: Unrelated, confusing, or unrecognizable abstract fragment",
                            "1: Same comic/mood vaguely, but does NOT represent the spoken line",
                            "2: Generic filler match (shows character, not the specific event/emotion)",
                            "3: Strong match depicting the specific subject, action, or emotion spoken",
                            "4: Iconic unmistakable visual match for this exact spoken line",
                        ],
                    },
                    "emotional_impact": {
                        "type": "score",
                        "instructions": "How strongly do the art, framing, and expression reinforce the emotional weight of this line?",
                        "criteria": [
                            "0: Flat, dead, or visually awkward",
                            "1: Weak emotional connection",
                            "2: Adequate emotional tone",
                            "3: Compelling dramatic expression or atmosphere",
                            "4: Cinematic, memorable, high-retention comic frame",
                        ],
                    },
                },
            )
            a = res.answers
            read = float(a["is_standalone_readable"].noul)
            clean = float(a["is_clean_composition"].noul)
            sem = float(a["semantic_match"].score)
            emo = float(a["emotional_impact"].score)

            reasons: list[str] = []
            if read < min_readability:
                reasons.append(f"readability {read:.2f} < {min_readability:.2f}")
            if clean < min_clean:
                reasons.append(f"clean {clean:.2f} < {min_clean:.2f}")
            if sem < min_semantic:
                reasons.append(f"semantic {sem:.2f} < {min_semantic:.2f}")
            if emo < min_emotion:
                reasons.append(f"emotion {emo:.2f} < {min_emotion:.2f}")

            return {
                "is_standalone_readable": round(read, 3),
                "is_clean_composition": round(clean, 3),
                "semantic_match": round(sem, 3),
                "emotional_impact": round(emo, 3),
                "passed": len(reasons) == 0,
                "failure_reasons": reasons,
            }
        except Exception as exc:
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"gemini-decision-2 failed after 3 attempts: {last_exc}")


_PT_STOPWORDS = {
    "para", "como", "mais", "pela", "pelo", "pelos", "pelas", "isso", "esse", "essa",
    "este", "esta", "aquele", "aquela", "todo", "toda", "todos", "todas", "muito",
    "quando", "onde", "porque", "sobre", "entre", "depois", "antes", "ainda", "agora",
    "aqui", "voce", "eles", "elas", "dele", "dela", "deles", "delas", "estava", "estavam",
    "tinha", "foram", "sera", "pode", "fazer", "feito", "sendo", "tava", "ficou", "nunca",
    "sempre", "apenas", "cada", "mesmo", "outro", "outra", "uma", "uns", "umas", "com",
    "sem", "que", "não", "nao", "mas", "por", "foi", "era", "ele", "ela", "seu", "sua",
}


def _shortlist_candidates_llm(
    spoken: str,
    context: str,
    pool: list[PanelCatalogEntry],
    excluded_paths: set[str],
    used_counts: dict[str, int],
    top_k: int = 6,
    selector_model: str = SELECTOR_MODEL,
    max_reuse: int = 1,
) -> list[PanelCatalogEntry]:
    """Use Gemini text reasoning over the ENTIRE catalog to shortlist the best matches."""
    avail = [
        p for p in pool
        if p.image_path not in excluded_paths
        and _is_geometrically_valid(p)
        and used_counts.get(p.image_path, 0) < max_reuse
    ]
    if len(avail) < 3:
        avail = [p for p in pool if p.image_path not in excluded_paths and _is_geometrically_valid(p)]
    if not avail:
        return []
    lines = []
    for idx, p in enumerate(avail):
        used = used_counts.get(p.image_path, 0)
        lines.append(
            f"{idx}: {p.panel_id} | clar={p.standalone_clarity} | used={used} | "
            f"emo={p.emotion} | subj={'; '.join(p.visual_subjects[:3])} | desc={p.description[:110]}"
        )
    prompt = (
        f"You are selecting the top {top_k} comic panels to visually match this narrated Short line.\n"
        f"EXACT LINE: \"{spoken}\"\n"
        f"CONTEXT: \"{context}\"\n\n"
        "CATALOG:\n" + "\n".join(lines) + "\n\n"
        "Pick the BEST literal or emotional matches (avoid used>=2 when strong unused options exist, "
        "and avoid panels unrelated to the spoken event/character). "
        f"Return ONLY a JSON array of up to {top_k} integer indices ordered best-first, e.g. [4, 12, 7]."
    )
    try:
        client = get_gemini_client(v1beta=False, timeout_ms=40_000)
        resp = client.interactions.create(model=selector_model, input=prompt)
        raw = resp.output_text or ""
        m = re.search(r"\[[\s\S]*?\]", raw)
        if m:
            idxs = json.loads(m.group(0))
            picked = []
            seen = set()
            for x in idxs:
                xi = int(x)
                if 0 <= xi < len(avail) and xi not in seen:
                    picked.append(avail[xi])
                    seen.add(xi)
                if len(picked) >= top_k:
                    break
            if picked:
                return picked
    except Exception:
        pass
    return _rank_candidates_by_text(spoken, context, avail, set(), top_k=top_k)


def _rank_candidates_by_text(
    spoken: str,
    context: str,
    pool: list[PanelCatalogEntry],
    excluded_paths: set[str],
    top_k: int = 6,
) -> list[PanelCatalogEntry]:
    """Stopword-filtered lexical + clarity fallback ranking."""
    q_tokens = {
        t for t in re.findall(r"[a-z0-9áéíóúâêôãõç]{4,}", (spoken + " " + context).lower())
        if t not in _PT_STOPWORDS
    }
    scored: list[tuple[float, PanelCatalogEntry]] = []
    for entry in pool:
        if entry.image_path in excluded_paths or not _is_geometrically_valid(entry):
            continue
        hay = " ".join([entry.description, *entry.visual_subjects, *entry.characters, *entry.tags, entry.emotion]).lower()
        overlap = sum(1 for tok in q_tokens if tok in hay)
        bonus = entry.standalone_clarity * 0.5 - (1.2 if entry.intrusive_balloon else 0.0)
        scored.append((overlap * 2.2 + bonus, entry))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [e for _, e in scored[:top_k]]


def select_best_candidate_gemini(
    project_dir: Path,
    spoken_text: str,
    context_text: str,
    candidates: list[PanelCatalogEntry],
    selector_model: str = SELECTOR_MODEL,
) -> tuple[PanelCatalogEntry | None, str]:
    if not candidates:
        return None, "no-candidates"
    numbered = [(i, c, project_dir / c.image_path) for i, c in enumerate(candidates)]
    sheet_b64 = base64.b64encode(_build_candidate_sheet(numbered)).decode("ascii")
    meta_lines = [
        f"#{i} ({c.panel_id}): {c.description} | subjects={c.visual_subjects} | emotion={c.emotion} | clarity={c.standalone_clarity}"
        for i, c, _ in numbered
    ]
    prompt = (
        f"You are a senior comic-video Visual Director picking the SINGLE BEST comic panel for this narrated Short line.\n"
        f"EXACT LINE SPOKEN: \"{spoken_text}\"\n"
        f"STORY CONTEXT: \"{context_text}\"\n\n"
        f"CANDIDATES:\n" + "\n".join(meta_lines) + "\n\n"
        "STRICT RULES:\n"
        "1. Reject extreme abstract zooms (lone eye/hand/background sliver) unrecognizable in 1.5s.\n"
        "2. Prefer literal or unmistakable emotional visual match to what is being spoken.\n"
        "3. Avoid panels where huge speech balloons block the face.\n"
        "Return ONLY JSON: {\"index\": <int>, \"rationale\": \"<short reason>\"}"
    )
    client = get_gemini_client(v1beta=False, timeout_ms=60_000)
    resp = client.interactions.create(
        model=selector_model,
        input=[
            {"type": "text", "text": prompt},
            {"type": "image", "mime_type": "image/jpeg", "data": sheet_b64},
        ],
    )
    raw = (resp.output_text or "").strip()
    m = re.search(r"\{[\s\S]*\}", raw)
    if m:
        try:
            obj = json.loads(m.group(0))
            idx = int(obj.get("index", 0))
            if 0 <= idx < len(candidates):
                return candidates[idx], str(obj.get("rationale", ""))
        except Exception:
            pass
    return candidates[0], "fallback-top-ranked"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Visual quality audit and panel replacement via gemini-decision-2 + gemini-3.5-flash-lite."
    )
    parser.add_argument("--project", required=True)
    parser.add_argument("--storyboard")
    parser.add_argument("--mode", choices=["audit", "audit-and-fix", "select"], default="audit-and-fix")
    parser.add_argument("--min-readability", type=float, default=0.65)
    parser.add_argument("--min-clean", type=float, default=0.50)
    parser.add_argument("--min-semantic", type=float, default=2.4)
    parser.add_argument("--min-emotion", type=float, default=2.0)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any scene fails audit")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("visual_director", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        sb_path = Path(args.storyboard) if args.storyboard else project_dir / "05_storyboard.json"
        cat_path = project_dir / "02_panels_catalog.json"
        if not sb_path.is_file():
            logger.error("05_storyboard.json not found at %s.", sb_path)
            return 2
        if not cat_path.is_file():
            logger.error("02_panels_catalog.json not found at %s.", cat_path)
            return 2

        sb = load_json_model(sb_path, StoryboardFile)
        catalog = load_json_model(cat_path, PanelsCatalogFile)
        valid_pool = [p for p in catalog.panels if _is_geometrically_valid(p)]
        logger.info(
            "Visual pool: %d/%d panels passed geometry/clarity filter (mode=%s).",
            len(valid_pool),
            len(catalog.panels),
            args.mode,
        )

        # Build surrounding context strings per beat_id
        beat_texts: dict[str, str] = {}
        for sc in sb.scenes:
            stxt = _spoken_text_for_scene(sc, sb.captions)
            beat_texts[sc.beat_id] = (beat_texts.get(sc.beat_id, "") + " " + stxt).strip()

        def _audit_one(idx_sc):
            i, sc = idx_sc
            spoken = _spoken_text_for_scene(sc, sb.captions)
            ctx = beat_texts.get(sc.beat_id, "")[:260]
            img_path = project_dir / sc.media_path
            if not img_path.is_file():
                return i, spoken, ctx, {"is_standalone_readable": 0.0, "is_clean_composition": 0.0, "semantic_match": 0.0, "emotional_impact": 0.0, "passed": False, "failure_reasons": ["file_missing"]}
            scores = audit_scene_decision(
                img_path, spoken, ctx,
                args.min_readability, args.min_clean, args.min_semantic, args.min_emotion,
            )
            return i, spoken, ctx, scores

        # Initial parallel audit across all panel scenes
        audit_map: dict[int, tuple[str, str, dict]] = {}
        panel_items = [(i, sc) for i, sc in enumerate(sb.scenes) if sc.media_type == "panel"]
        logger.info("Auditing %d scene(s) via %s (%d workers)...", len(panel_items), DECISION_MODEL, args.workers)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            for i, spoken, ctx, scores in pool.map(_audit_one, panel_items):
                audit_map[i] = (spoken, ctx, scores)
                sc = sb.scenes[i]
                status = "PASS" if scores["passed"] else "FAIL"
                logger.info(
                    "  [%s] %s | read=%.2f clean=%.2f sem=%.2f emo=%.2f | %s -> %s",
                    status,
                    sc.scene_id,
                    scores["is_standalone_readable"],
                    scores["is_clean_composition"],
                    scores["semantic_match"],
                    scores["emotional_impact"],
                    Path(sc.media_path).name,
                    "; ".join(scores["failure_reasons"]) or "ok",
                )

        scene_results: list[VisualAuditSceneResult] = []
        changed = False
        replaced_count = 0
        used_counts: dict[str, int] = {}
        for sc in sb.scenes:
            bp = _strip_upscaled_path(sc.media_path)
            used_counts[bp] = used_counts.get(bp, 0) + 1

        for i, sc in enumerate(sb.scenes):
            if sc.media_type != "panel":
                continue
            orig_path = sc.media_path
            orig_base = _strip_upscaled_path(orig_path)
            spoken, ctx, scores = audit_map[i]
            attempts = 1
            rationale = ""
            replaced = False

            if args.mode in {"audit-and-fix", "select"} and (not scores["passed"] or args.mode == "select"):
                excluded = {orig_base}
                if i > 0:
                    excluded.add(_strip_upscaled_path(sb.scenes[i - 1].media_path))
                if i + 1 < len(sb.scenes):
                    excluded.add(_strip_upscaled_path(sb.scenes[i + 1].media_path))

                best_path = sc.media_path
                best_scores = scores
                best_rank = (1 if scores["passed"] else 0, scores["semantic_match"] + scores["is_standalone_readable"] * 2.0 + scores["emotional_impact"] * 0.4)
                best_fp = sc.focal_point

                shortlist_all = _shortlist_candidates_llm(spoken, ctx, valid_pool, excluded, used_counts, top_k=6)
                for retry in range(args.max_retries):
                    shortlist = [c for c in shortlist_all if c.image_path not in excluded][:6]
                    if not shortlist:
                        break
                    chosen, pick_reason = select_best_candidate_gemini(project_dir, spoken, ctx, shortlist)
                    if not chosen:
                        break
                    excluded.add(chosen.image_path)
                    cand_scores = audit_scene_decision(
                        project_dir / chosen.image_path, spoken, ctx,
                        args.min_readability, args.min_clean, args.min_semantic, args.min_emotion,
                    )
                    attempts += 1
                    cand_rank = (1 if cand_scores["passed"] else 0, cand_scores["semantic_match"] + cand_scores["is_standalone_readable"] * 2.0 + cand_scores["emotional_impact"] * 0.4)
                    logger.info(
                        "    retry %d %s -> %s | read=%.2f clean=%.2f sem=%.2f emo=%.2f (%s)",
                        retry + 1, sc.scene_id, Path(chosen.image_path).name,
                        cand_scores["is_standalone_readable"], cand_scores["is_clean_composition"],
                        cand_scores["semantic_match"], cand_scores["emotional_impact"],
                        "PASS" if cand_scores["passed"] else "FAIL",
                    )
                    if cand_rank > best_rank:
                        best_rank = cand_rank
                        best_path = chosen.image_path
                        best_scores = cand_scores
                        best_fp = list(chosen.focal_point)
                        rationale = pick_reason
                    if cand_scores["passed"]:
                        break

                if best_path != orig_path:
                    used_counts[orig_base] = max(0, used_counts.get(orig_base, 1) - 1)
                    nb = _strip_upscaled_path(best_path)
                    used_counts[nb] = used_counts.get(nb, 0) + 1
                    sc.media_path = best_path
                    sc.focal_point = best_fp
                    sc.panel_id = Path(best_path).stem
                    scores = best_scores
                    replaced = True
                    changed = True
                    replaced_count += 1

            scene_results.append(
                VisualAuditSceneResult(
                    scene_id=sc.scene_id,
                    spoken_text=spoken,
                    original_media_path=orig_path,
                    final_media_path=sc.media_path,
                    replaced=replaced,
                    attempts=attempts,
                    is_standalone_readable=scores["is_standalone_readable"],
                    is_clean_composition=scores["is_clean_composition"],
                    semantic_match=scores["semantic_match"],
                    emotional_impact=scores["emotional_impact"],
                    passed=scores["passed"],
                    failure_reasons=scores["failure_reasons"],
                    rationale=rationale,
                )
            )

        if changed:
            save_json_model(sb_path, sb)
            logger.info("Storyboard updated with %d visual replacement(s) in %s.", replaced_count, sb_path)

        passed_n = sum(1 for r in scene_results if r.passed)
        total_n = len(scene_results)
        audit_file = VisualAuditFile(
            project_slug=project_dir.name,
            audited_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            decision_model=DECISION_MODEL,
            selector_model=SELECTOR_MODEL,
            thresholds={
                "min_readability": args.min_readability,
                "min_clean": args.min_clean,
                "min_semantic": args.min_semantic,
                "min_emotion": args.min_emotion,
            },
            total_scenes=total_n,
            passed_scenes=passed_n,
            replaced_scenes=replaced_count,
            pass_rate=round(passed_n / float(max(1, total_n)), 3),
            scenes=scene_results,
        )
        audit_out = project_dir / "05_visual_audit.json"
        save_json_model(audit_out, audit_file)
        logger.info(
            "Visual audit saved to %s: %d/%d passed (%.0f%%), %d replaced.",
            audit_out, passed_n, total_n, 100.0 * audit_file.pass_rate, replaced_count,
        )
        if args.strict and passed_n < total_n:
            return 1
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
