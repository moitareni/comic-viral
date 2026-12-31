"""Internet Archive (archive.org) adapter: Advanced Search, Metadata, MD5 verification, and host rate limit."""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
import urllib.parse
from pathlib import Path

from ...config import DEFAULT_SEARCH_BATCH_SIZE
from ...domain.aliases import expand_search_term
from ...domain.errors import ComicNotFoundError, InvalidLinkError
from ...domain.models import (
    ARCHIVE,
    Comic,
    DownloadOptions,
    DownloadResult,
    Reporter,
    SearchOutcome,
)
from ...domain.ports import CachePort, dedupe_by_link
from ...domain.textutils import contains_all_tokens, extract_year, slugify
from ..http import AsyncHttpClient
from .registry import register_source

SEARCH_URL = "https://archive.org/advancedsearch.php"
METADATA_URL = "https://archive.org/metadata"
SITE_URL = "https://archive.org"
SYSTEM_SUFFIXES = ("_meta.xml", "_files.xml", "_reviews.xml", "_meta.sqlite")
SYSTEM_NAMES = {"__ia_thumb.jpg"}
FIELDS = ["identifier", "title", "date", "downloads"]


def extract_identifier(value: str) -> str:
    m = re.search(r"/(?:details|download|metadata)/([^/?#]+)", value)
    if m:
        return urllib.parse.unquote(m.group(1))
    value = value.strip().strip("/")
    if re.fullmatch(r"[A-Za-z0-9_.\-]+", value):
        return value
    raise InvalidLinkError(
        "Provide an Internet Archive identifier or URL (archive.org/details/<id>)."
    )


def _md5_of(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@register_source(ARCHIVE)
class ArchiveSource:
    key = ARCHIVE
    display_name = "Internet Archive"

    def __init__(self, http: AsyncHttpClient, cache: CachePort | None = None):
        self.http = http
        self.cache = cache

    def matches(self, link: str) -> bool:
        return urllib.parse.urlparse(link).netloc.lower().endswith("archive.org")

    # -- Search --------------------------------------------------------------

    @staticmethod
    def _to_comic(doc: dict) -> Comic:
        title = str(doc.get("title") or doc.get("identifier") or "Untitled")
        date = str(doc.get("date") or "")
        return Comic(
            ARCHIVE,
            title,
            f"{SITE_URL}/details/{doc['identifier']}",
            extract_year(date[:4] or None, title),
            str(doc["identifier"]),
        )

    async def _search_one(
        self, term: str, limit: int, *, filtered_only: bool
    ) -> list[Comic]:
        query = f'"{term}" AND mediatype:texts AND collection:comics'
        params = [
            ("q", query),
            ("output", "json"),
            ("rows", str(limit * 3)),
            ("page", "1"),
            ("sort[]", "downloads desc"),
        ]
        params += [("fl[]", f) for f in FIELDS]
        url = SEARCH_URL + "?" + urllib.parse.urlencode(params, doseq=True)
        data = await self.http.get_json(url)
        docs = (data.get("response") or {}).get("docs") or []
        matched = [
            d
            for d in docs
            if contains_all_tokens(
                f"{d.get('title') or ''} {d.get('identifier') or ''}", term
            )
        ]
        chosen = matched if filtered_only else (matched or docs)
        return [self._to_comic(d) for d in chosen[:limit]]

    async def search(
        self,
        term: str,
        *,
        limit: int,
        expand: bool = True,
        use_cache: bool = True,
    ) -> SearchOutcome:
        started = time.perf_counter()
        expansion = expand_search_term(term) if expand else None
        queries = expansion.queries if expansion else [term]
        collected: list[Comic] = []
        used: list[str] = []

        batch_size = max(1, DEFAULT_SEARCH_BATCH_SIZE)
        for i in range(0, len(queries), batch_size):
            batch = queries[i : i + batch_size]
            used.extend(batch)
            tasks = [
                self._search_one(q, limit, filtered_only=(i + j) > 0)
                for j, q in enumerate(batch)
            ]
            responses = await asyncio.gather(*tasks, return_exceptions=True)
            had_success = False
            first_exc: Exception | None = None
            for res in responses:
                if isinstance(res, Exception):
                    if first_exc is None:
                        first_exc = res
                    continue
                had_success = True
                collected.extend(res)
            if not had_success and first_exc is not None:
                raise first_exc
            collected = dedupe_by_link(collected)[:limit]
            if len(collected) >= limit:
                break

        return SearchOutcome(
            items=collected,
            queries=used,
            aliases=expansion.aliases if expansion else [],
            cached=False,
            elapsed_s=time.perf_counter() - started,
        )

    # -- Download ------------------------------------------------------------

    async def _item(self, identifier: str) -> dict:
        data = await self.http.get_json(
            f"{METADATA_URL}/{urllib.parse.quote(identifier)}?extended_err=1"
        )
        if isinstance(data, list) or not data or data.get("error"):
            detail = data.get("error") if isinstance(data, dict) else None
            raise ComicNotFoundError(
                f"Item '{identifier}' not found"
                + (f" ({detail})" if detail else "")
                + "."
            )
        return data

    async def download(
        self,
        link: str,
        options: DownloadOptions,
        reporter: Reporter,
    ) -> DownloadResult:
        identifier = extract_identifier(link)
        reporter(f"Fetching metadata for {identifier} ...")
        item = await self._item(identifier)
        meta = item.get("metadata") or {}
        title = meta.get("title") or identifier
        files = [
            f
            for f in (item.get("files") or [])
            if f.get("source") == "original"
            and f["name"] not in SYSTEM_NAMES
            and not f["name"].endswith(SYSTEM_SUFFIXES)
        ]
        if not files:
            raise ComicNotFoundError(
                f"No original comic files found in '{identifier}'."
            )
        reporter(f"{title}: {len(files)} original file(s)")

        folder = options.output_root / f"{slugify(title)}-{identifier}"
        folder.mkdir(parents=True, exist_ok=True)

        downloaded: list[Path] = []
        warnings: list[str] = []
        ok = True
        for i, info in enumerate(files, 1):
            dest = self._safe_dest(folder, info["name"])
            reporter(f"[{i}/{len(files)}] {info['name']}")
            if await asyncio.to_thread(self._already, dest, info):
                reporter("  already downloaded (size/md5 match)")
                downloaded.append(dest)
            elif await self._download(identifier, info, dest):
                downloaded.append(dest)
            else:
                ok = False
                warnings.append(f"Failed to download {info['name']}.")
        return DownloadResult(folder, downloaded, warnings, ok)

    @staticmethod
    def _safe_dest(base: Path, filename: str) -> Path:
        parts = [
            p for p in filename.replace("\\", "/").split("/") if p not in ("", ".", "..")
        ]
        dest = base.joinpath(*parts) if parts else base / "file"
        if base.resolve() not in dest.resolve().parents:
            raise InvalidLinkError(f"Unsafe path in item: {filename}")
        return dest

    @staticmethod
    def _already(dest: Path, info: dict) -> bool:
        if not dest.exists():
            return False
        size = info.get("size")
        if size is not None:
            try:
                if dest.stat().st_size != int(size):
                    return False
            except ValueError:
                pass
        expected = info.get("md5")
        return _md5_of(dest) == expected.lower() if expected else dest.stat().st_size > 0

    async def _download(self, identifier: str, info: dict, dest: Path) -> bool:
        quoted = "/".join(urllib.parse.quote(p) for p in info["name"].split("/"))
        url = f"{SITE_URL}/download/{urllib.parse.quote(identifier)}/{quoted}"
        try:
            await self.http.download_to_file(url, dest)
        except Exception:
            return False
        expected = info.get("md5")
        if expected:
            actual = await asyncio.to_thread(_md5_of, dest)
            if actual != expected.lower():
                dest.unlink(missing_ok=True)
                return False
        return True
