#!/usr/bin/env python3
"""Phase 2a: Ingest comics via Internet Archive (comic-search) or local files.

Supports:
- Local folders of JPG/PNG/WEBP pages
- .cbz / .zip archives (stdlib zipfile)
- .cbr / .rar archives (7-Zip)
- .pdf comics (pypdfium2 or PyMuPDF/fitz when installed)
- Live search & download through comic-search (Internet Archive only)

Exit code 3 indicates one or more issues could not be found on Internet Archive
and should be supplied manually by the user.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import (
    COMIC_SEARCH_DIR,
    COMIC_SEARCH_SCRIPT,
    WORKSPACE_ROOT,
    resolve_project_dir,
    slugify,
)
from common.logging_utils import get_logger
from common.schemas import DossierFile, IssueSpec, load_json_model

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
EXIT_MISSING_COMICS = 3


def natural_sort_key(path: Path) -> list:
    parts = re.split(r"(\d+)", path.name.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def find_7z() -> str | None:
    env_bin = os.environ.get("SEVEN_ZIP_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    found = shutil.which("7z")
    if found:
        return found
    for candidate in (
        Path.home() / "scoop" / "shims" / "7z.exe",
        Path(r"C:\Program Files\7-Zip\7z.exe"),
        Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def _import_comic_search_sdk():
    """Import comic_search v2 Python SDK directly (zero subprocess overhead)."""
    if str(COMIC_SEARCH_DIR) not in sys.path and COMIC_SEARCH_DIR.is_dir():
        sys.path.insert(0, str(COMIC_SEARCH_DIR))
    from comic_search import (  # type: ignore
        DownloadOptions,
        SQLiteCache,
        create_default_download_service,
        create_default_search_service,
    )
    from comic_search.config import CACHE_DB_PATH  # type: ignore

    return DownloadOptions, SQLiteCache, CACHE_DB_PATH, create_default_download_service, create_default_search_service


def _parse_source_keys(sources: str | None) -> list[str] | None:
    if not sources:
        return None
    parts = [p.strip() for p in sources.split(",") if p.strip()]
    return parts or None


def search_comic(query: str, sources: str | None, limit: int, expand: bool, logger) -> dict:
    """Search Internet Archive via comic-search Python SDK (with CLI fallback)."""
    try:
        _DownloadOptions, SQLiteCache, CACHE_DB_PATH, _dl_factory, search_factory = _import_comic_search_sdk()
        cache = SQLiteCache(CACHE_DB_PATH)
        try:
            svc = search_factory(cache=cache)
            logger.info("Querying comic-search SDK: %r (source=%s, limit=%d)", query, sources or "archive", limit)
            resp = svc.search_sync(
                query,
                source_keys=_parse_source_keys(sources),
                limit=limit,
                expand=expand,
                use_cache=True,
            )
            return resp.to_json_dict()
        finally:
            cache.close()
    except ImportError as exc:
        logger.warning("comic_search SDK unavailable (%s); falling back to CLI.", exc)

    if not COMIC_SEARCH_SCRIPT.is_file():
        raise FileNotFoundError(f"Local comic-search CLI not found at {COMIC_SEARCH_SCRIPT}")
    cmd = [sys.executable, str(COMIC_SEARCH_SCRIPT), "search", query, "--limit", str(limit), "--json"]
    if sources:
        cmd.extend(["--source", sources])
    if not expand:
        cmd.append("--no-expand")
    logger.info("Querying comic-search CLI: %s", " ".join(cmd[2:]))
    proc = subprocess.run(
        cmd,
        cwd=str(COMIC_SEARCH_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"comic-search search failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
    return json.loads(proc.stdout)


def pick_best_result(search_payload: dict, preferred_sources: list[str] | None = None) -> dict | None:
    """Pick the top-ranked result from the comic-search English JSON v2 response."""
    ranking = search_payload.get("ranking")
    if isinstance(ranking, list) and ranking:
        if preferred_sources:
            pref_low = [s.strip().lower() for s in preferred_sources if s.strip()]
            for pref in pref_low:
                matches = [
                    item for item in ranking
                    if pref in str(item.get("source", "")).lower()
                    or pref in str(item.get("source_key", "")).lower()
                ]
                if matches:
                    return matches[0]
        return ranking[0]

    by_source = search_payload.get("by_source", {})
    if isinstance(by_source, dict):
        for src_data in by_source.values():
            items = src_data.get("items") or []
            if items:
                return items[0]
    return None


def download_comic(url: str, output_dir: Path, logger) -> Path:
    """Download a comic from Internet Archive via comic-search SDK (with CLI fallback)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        DownloadOptions, _SQLiteCache, _CACHE_DB_PATH, dl_factory, _sr_factory = _import_comic_search_sdk()
        svc = dl_factory()
        logger.info("Downloading via comic-search SDK: %s", url)
        result = svc.download_sync(
            url,
            DownloadOptions(output_root=output_dir),
            reporter=lambda msg: logger.info("  %s", msg),
        )
        if not result.success:
            logger.warning("Download completed with warnings: %s", "; ".join(result.warnings))
        return result.folder if result.folder.exists() else output_dir
    except ImportError as exc:
        logger.warning("comic_search SDK unavailable (%s); falling back to CLI.", exc)

    cmd = [
        sys.executable,
        str(COMIC_SEARCH_SCRIPT),
        "download",
        url,
        "--output",
        str(output_dir),
    ]
    logger.info("Downloading via comic-search CLI: %s", url)
    proc = subprocess.run(
        cmd,
        cwd=str(COMIC_SEARCH_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"comic-search download failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
    return output_dir


def extract_pdf_pages(pdf_path: Path, out_dir: Path, dpi_scale: float = 2.0) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    try:
        import pypdfium2 as pdfium  # type: ignore

        pdf = pdfium.PdfDocument(str(pdf_path))
        for i in range(len(pdf)):
            page = pdf[i]
            bitmap = page.render(scale=dpi_scale)
            img = bitmap.to_pil().convert("RGB")
            dest = out_dir / f"pdf_page_{i + 1:03d}.jpg"
            img.save(dest, "JPEG", quality=92)
            extracted.append(dest)
        return extracted
    except ImportError:
        pass
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(pdf_path))
        mat = fitz.Matrix(dpi_scale, dpi_scale)
        for i, page in enumerate(doc):
            pix = page.get_pixmap(matrix=mat)
            dest = out_dir / f"pdf_page_{i + 1:03d}.jpg"
            pix.save(str(dest))
            extracted.append(dest)
        return extracted
    except ImportError as exc:
        raise RuntimeError(
            "To extract .pdf comics, install pypdfium2 or pymupdf (pip install pypdfium2)."
        ) from exc


def extract_archive_if_needed(target: Path, work_dir: Path, logger) -> Path:
    suffix = target.suffix.lower()
    if suffix in {".cbz", ".zip"}:
        out = work_dir / f"extracted_{slugify(target.stem)}"
        out.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target) as zf:
            zf.extractall(out)
        logger.info("Extracted %s -> %s", target.name, out)
        return out
    if suffix in {".cbr", ".rar"}:
        seven_zip = find_7z()
        if not seven_zip:
            raise RuntimeError("7-Zip was not found on PATH for extracting .cbr/.rar archives.")
        out = work_dir / f"extracted_{slugify(target.stem)}"
        out.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run([seven_zip, "x", str(target), f"-o{out}", "-y"], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"7-Zip failed to extract {target.name}: {proc.stderr.strip()}")
        logger.info("Extracted RAR %s -> %s", target.name, out)
        return out
    if suffix == ".pdf":
        out = work_dir / f"extracted_{slugify(target.stem)}"
        extract_pdf_pages(target, out)
        logger.info("Rendered PDF %s -> %s", target.name, out)
        return out
    return target


def collect_images_from_dir(root_dir: Path) -> list[Path]:
    images = [
        p for p in root_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS and "__macosx" not in str(p).lower()
    ]
    images.sort(key=lambda p: (natural_sort_key(p.parent), natural_sort_key(p)))
    return images


def normalize_pages(source_path: Path, pages_dir: Path, temp_dir: Path, max_pages: int | None, force: bool, logger) -> list[Path]:
    if pages_dir.is_dir() and not force:
        existing = sorted(pages_dir.glob("page_*.jpg"), key=natural_sort_key)
        if existing:
            logger.info("Pages already normalized in %s (%d pages). Use --force to redo.", pages_dir, len(existing))
            return existing

    if pages_dir.is_dir() and force:
        shutil.rmtree(pages_dir)
    pages_dir.mkdir(parents=True, exist_ok=True)

    image_files: list[Path] = []
    if source_path.is_file():
        extracted_dir = extract_archive_if_needed(source_path, temp_dir, logger)
        image_files = collect_images_from_dir(extracted_dir)
    elif source_path.is_dir():
        image_files = collect_images_from_dir(source_path)
        if not image_files:
            archives = sorted(
                [
                    p for p in source_path.rglob("*")
                    if p.is_file() and p.suffix.lower() in {".cbz", ".zip", ".cbr", ".rar", ".pdf"}
                ],
                key=natural_sort_key,
            )
            for arch in archives:
                extracted_dir = extract_archive_if_needed(arch, temp_dir, logger)
                image_files.extend(collect_images_from_dir(extracted_dir))
    else:
        raise FileNotFoundError(f"Source path not found: {source_path}")

    if not image_files:
        raise RuntimeError(f"No page images or comic archives found in {source_path}")

    if max_pages is not None and max_pages > 0:
        image_files = image_files[:max_pages]

    normalized: list[Path] = []
    for idx, src in enumerate(image_files, start=1):
        dest = pages_dir / f"page_{idx:03d}.jpg"
        try:
            with Image.open(src) as img:
                rgb = img.convert("RGB")
                rgb.save(dest, "JPEG", quality=92)
            normalized.append(dest)
        except Exception as exc:
            logger.warning("Skipping invalid image %s (%s)", src.name, exc)

    if not normalized:
        raise RuntimeError(f"Failed to normalize any pages from {source_path}")
    return normalized


def resolve_local_candidate(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    if candidate.exists():
        return candidate.resolve()
    ws_rel = WORKSPACE_ROOT / raw_path
    if ws_rel.exists():
        return ws_rel.resolve()
    return candidate


def ingest_issue(issue: IssueSpec, project_dir: Path, args, logger) -> tuple[dict | None, dict | None]:
    """Ingest a single issue. Returns (manifest, missing_info)."""
    issue_dir = project_dir / "raw_comics" / slugify(issue.issue_id)
    pages_dir = issue_dir / "pages"
    download_dir = issue_dir / "download"
    manifest_path = issue_dir / "ingest_manifest.json"

    if manifest_path.is_file() and not args.force:
        existing_pages = sorted(pages_dir.glob("page_*.jpg"), key=natural_sort_key)
        if existing_pages:
            logger.info("Issue '%s' already ingested (%d pages).", issue.issue_id, len(existing_pages))
            return json.loads(manifest_path.read_text(encoding="utf-8")), None

    source_kind = "local"
    resolved_src: Path | None = None
    source_ref = ""

    if issue.local_path:
        cand = resolve_local_candidate(issue.local_path)
        if cand.exists():
            resolved_src = cand
            source_ref = str(cand)
        else:
            logger.warning("local_path does not exist (%s); trying URL or Internet Archive search.", issue.local_path)

    if resolved_src is None and issue.source_url:
        source_kind = "archive-url"
        source_ref = issue.source_url
        try:
            resolved_src = download_comic(issue.source_url, download_dir, logger)
        except Exception as exc:
            logger.warning("Download failed for '%s': %s", issue.title, exc)
            return None, {
                "issue_id": issue.issue_id,
                "title": issue.title,
                "query": issue.query or issue.title,
                "reason": str(exc),
            }

    if resolved_src is None and issue.query:
        source_kind = "archive-search"
        search_payload = search_comic(issue.query, args.source, args.limit, args.expand, logger)
        best = pick_best_result(search_payload, preferred_sources=_parse_source_keys(args.source))
        if not best:
            logger.warning("No Internet Archive match found for '%s' (query=%r).", issue.title, issue.query)
            return None, {
                "issue_id": issue.issue_id,
                "title": issue.title,
                "query": issue.query,
                "reason": "not_found_on_archive_org",
            }
        source_ref = best["link"]
        logger.info("Selected: [%s] %s (score=%s) -> %s", best.get("source"), best.get("title"), best.get("score"), source_ref)
        try:
            resolved_src = download_comic(source_ref, download_dir, logger)
        except Exception as exc:
            logger.warning("Download failed for '%s': %s", issue.title, exc)
            return None, {
                "issue_id": issue.issue_id,
                "title": issue.title,
                "query": issue.query,
                "reason": str(exc),
            }

    if resolved_src is None:
        return None, {
            "issue_id": issue.issue_id,
            "title": issue.title,
            "query": issue.query or issue.title,
            "reason": "missing_local_path_url_or_query",
        }

    try:
        normalized = normalize_pages(resolved_src, pages_dir, issue_dir / "_tmp", args.max_pages, args.force, logger)
    except Exception as exc:
        logger.warning("Failed to extract pages for '%s': %s", issue.title, exc)
        return None, {
            "issue_id": issue.issue_id,
            "title": issue.title,
            "query": issue.query or issue.title,
            "reason": str(exc),
        }

    manifest = {
        "issue_id": issue.issue_id,
        "title": issue.title,
        "source_kind": source_kind,
        "source_ref": source_ref,
        "pages_dir": pages_dir.relative_to(project_dir).as_posix(),
        "page_count": len(normalized),
        "pages": [p.relative_to(project_dir).as_posix() for p in normalized],
    }
    issue_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    logger.info("Issue '%s' ready: %d pages in %s", issue.issue_id, len(normalized), pages_dir)
    return manifest, None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest comics from Internet Archive (comic-search) or local files and normalize pages."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--dossier", help="Custom path to 01_dossier.json")
    parser.add_argument("--query", help="Search Internet Archive directly without 01_dossier.json")
    parser.add_argument("--url", help="Download directly from an Internet Archive URL")
    parser.add_argument("--local-dir", help="Local folder of images or .cbz/.cbr/.pdf file")
    parser.add_argument("--issue-id", default="issue_01", help="Issue ID used with --query/--url/--local-dir")
    parser.add_argument("--source", help="Filter comic-search source (default: archive)")
    parser.add_argument("--limit", type=int, default=5, help="Max search results (default: 5)")
    parser.add_argument("--max-pages", type=int, help="Cap normalized pages (useful for quick tests)")
    parser.add_argument("--no-expand", dest="expand", action="store_false", help="Disable bilingual EN<->PT alias expansion")
    parser.add_argument("--search-only", action="store_true", help="Run search JSON and exit without downloading")
    parser.add_argument("--force", action="store_true", help="Re-ingest even if already normalized")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("comic_ingest", args.verbose)
    try:
        if args.search_only:
            if not args.query:
                logger.error("--search-only requires --query.")
                return 2
            payload = search_comic(args.query, args.source, args.limit, args.expand, logger)
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            return 0

        project_dir = resolve_project_dir(args.project)
        project_dir.mkdir(parents=True, exist_ok=True)

        issues: list[IssueSpec] = []
        if args.local_dir or args.url or args.query:
            issues.append(
                IssueSpec(
                    issue_id=args.issue_id,
                    title=args.issue_id,
                    query=args.query or "",
                    source_url=args.url,
                    local_path=args.local_dir,
                )
            )
        else:
            dossier_path = Path(args.dossier) if args.dossier else project_dir / "01_dossier.json"
            if not dossier_path.is_file():
                logger.error("01_dossier.json not found at %s (or pass --local-dir/--url/--query).", dossier_path)
                return 2
            dossier = load_json_model(dossier_path, DossierFile)
            issues = dossier.issues
            if not issues:
                logger.error("01_dossier.json contains no entries in 'issues'.")
                return 2

        ingested: list[dict] = []
        missing_comics: list[dict] = []
        for issue in issues:
            manifest, missing = ingest_issue(issue, project_dir, args, logger)
            if manifest is not None:
                ingested.append(manifest)
            if missing is not None:
                missing_comics.append(missing)

        if missing_comics:
            titles = ", ".join(m["title"] for m in missing_comics)
            logger.warning(
                "Could not fetch from Internet Archive: %s. "
                "Please provide a local .cbz/.cbr/.pdf file or image folder via --local-dir (or local_path in 01_dossier.json).",
                titles,
            )
            print(
                json.dumps(
                    {
                        "status": "missing_comics",
                        "project": project_dir.name,
                        "missing_comics": missing_comics,
                        "ingested": ingested,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return EXIT_MISSING_COMICS

        print(json.dumps({"status": "ok", "project": project_dir.name, "ingested": ingested}, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
