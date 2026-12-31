"""Thin CLI for comic-search: delegates search, download, and cache to application services."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from ..application.download_service import DownloadService
from ..application.search_service import SearchService
from ..config import CACHE_DB_PATH, DEFAULT_DOWNLOAD_DIR
from ..domain.errors import ComicSearchError
from ..domain.models import DownloadOptions, SourceSearchReport, null_reporter
from ..infrastructure.cache_sqlite import SQLiteCache
from ..infrastructure.http import AsyncHttpClient
from ..infrastructure.sources import build_sources, select_sources
from .presenter import ConsolePresenter


def _reconfigure() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _flatten_sources(values: list[str] | None) -> list[str]:
    keys: list[str] = []
    for value in values or []:
        keys.extend(part.strip() for part in value.split(",") if part.strip())
    return keys


async def _cmd_search_async(args) -> int:
    term = " ".join(args.query).strip()
    presenter = ConsolePresenter(stream=sys.stderr if args.json else sys.stdout)
    source_keys = _flatten_sources(args.source) if args.source else None
    cache = SQLiteCache(CACHE_DB_PATH)
    try:
        async with AsyncHttpClient() as http:
            sources = build_sources(http=http, cache=cache)
            selected = select_sources(source_keys, sources) if source_keys else sources
            if not args.json:
                presenter.search_header(term, [s.display_name for s in selected])

            def _on_done(rep: SourceSearchReport) -> None:
                if args.json:
                    return
                if rep.outcome is not None:
                    note = None
                    if rep.outcome.aliases and len(rep.outcome.queries) > 1:
                        extra = ", ".join(repr(q) for q in rep.outcome.queries[1:])
                        note = (
                            f"expanded via aliases "
                            f"({', '.join(rep.outcome.aliases)}): {extra}"
                        )
                    presenter.source_ok(
                        rep.display_name,
                        len(rep.outcome.items),
                        rep.elapsed_s,
                        note,
                        cached=rep.outcome.cached,
                    )
                else:
                    presenter.source_failed(
                        rep.display_name, rep.error or "error", rep.elapsed_s
                    )

            service = SearchService(sources=sources, cache=cache)
            response = await service.search(
                term,
                source_keys=source_keys,
                limit=args.limit,
                expand=args.expand,
                use_cache=not args.no_cache,
                on_source_done=_on_done,
            )
    finally:
        cache.close()

    if args.json:
        print(json.dumps(response.to_json_dict(), indent=2, ensure_ascii=False))
    else:
        ok_count = 0
        failed_names: list[str] = []
        total = 0
        for rep in response.reports:
            if rep.outcome is not None:
                ok_count += 1
                total += len(rep.outcome.items)
                presenter.result_group(rep.display_name, rep.outcome.items)
            else:
                failed_names.append(rep.display_name)
        presenter.search_summary(total, ok_count, len(response.reports), failed_names)

    return 0 if response.has_any_success else 1


async def _cmd_download_async(args) -> int:
    presenter = ConsolePresenter(stream=sys.stderr if args.json else sys.stdout)
    output_root = Path(args.output) if args.output else DEFAULT_DOWNLOAD_DIR
    cache = SQLiteCache(CACHE_DB_PATH)
    try:
        async with AsyncHttpClient() as http:
            sources = build_sources(http=http, cache=cache)
            service = DownloadService(sources=sources)
            source = service.resolve_source(args.link)
            if not args.json:
                presenter.info(f"Source detected: {source.display_name}")
                presenter.info(f"Output folder:   {output_root}")
                presenter.info("Downloading ...")
            options = DownloadOptions(output_root=output_root)
            reporter = null_reporter if args.json else presenter.step
            result = await service.download(args.link, options, reporter)
    finally:
        cache.close()

    if args.json:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        for warning in result.warnings:
            presenter.warn(warning)
        presenter.success(result.folder, result.files)
    return 0 if result.success else 1


def _cmd_cache(args) -> int:
    cache = SQLiteCache(CACHE_DB_PATH)
    try:
        if args.action == "clear":
            cache.clear()
            print(
                json.dumps({"ok": True, "action": "clear"}, ensure_ascii=False)
                if args.json
                else "SQLite cache cleared."
            )
            return 0
        st = cache.stats()
        if args.json:
            print(json.dumps(st, indent=2, ensure_ascii=False))
        else:
            print(f"Cache DB: {st['db_path']} ({st['size_kb']} KB)")
            print(f"Cached searches: {st['search_cache_entries']}")
            if not st["catalogs"]:
                print("Indexed catalogs: none")
            for cat in st["catalogs"]:
                print(
                    f"  - {cat['source_key']}: {cat['item_count']} items "
                    f"(age: {cat['age_s']}s)"
                )
        return 0
    finally:
        cache.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="comic-search",
        description="Comic Viral: async Internet Archive comic search and download engine.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    search_cmd = sub.add_parser(
        "search",
        help="Search comics on Internet Archive (HTTP/2 + SQLite cache)",
    )
    search_cmd.add_argument(
        "query", nargs="+", help='Comic title or keywords, e.g. "Amazing Spider-Man"'
    )
    search_cmd.add_argument(
        "--limit", type=int, default=10, help="Maximum results to return (default: 10)"
    )
    search_cmd.add_argument(
        "--source",
        action="append",
        help="Filter source key (default: archive)",
    )
    search_cmd.add_argument(
        "--json", action="store_true", help="Output structured JSON v2"
    )
    search_cmd.add_argument(
        "--no-expand",
        dest="expand",
        action="store_false",
        help="Disable bilingual EN<->PT alias expansion",
    )
    search_cmd.add_argument(
        "--no-cache",
        dest="no_cache",
        action="store_true",
        help="Bypass the local SQLite cache and query live",
    )
    search_cmd.set_defaults(func=lambda a: asyncio.run(_cmd_search_async(a)))

    download_cmd = sub.add_parser(
        "download",
        help="Download an Internet Archive comic by URL or identifier (Range resume + MD5 check)",
    )
    download_cmd.add_argument("link", help="Internet Archive item URL (https://archive.org/details/<id>)")
    download_cmd.add_argument(
        "--output", help=f"Destination directory (default: {DEFAULT_DOWNLOAD_DIR})"
    )
    download_cmd.add_argument(
        "--json", action="store_true", help="Output structured JSON v2 receipt"
    )
    download_cmd.set_defaults(func=lambda a: asyncio.run(_cmd_download_async(a)))

    cache_cmd = sub.add_parser(
        "cache", help="Inspect or clear the local SQLite cache"
    )
    cache_cmd.add_argument(
        "action", choices=["status", "clear"], nargs="?", default="status"
    )
    cache_cmd.add_argument("--json", action="store_true", help="Output JSON")
    cache_cmd.set_defaults(func=_cmd_cache)

    return parser


def main(argv: list[str] | None = None) -> int:
    _reconfigure()
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "limit", 1) < 1:
        parser.error("--limit must be >= 1")
    try:
        return args.func(args)
    except ComicSearchError as exc:
        ConsolePresenter().error(str(exc))
        return 1
    except KeyboardInterrupt:
        ConsolePresenter().error("Operation cancelled by user.")
        return 130
