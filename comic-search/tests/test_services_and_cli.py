"""Offline tests for application services, ArchiveSource, JSON v2 contract, and CLI entrypoints."""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import respx

COMIC_SEARCH_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(COMIC_SEARCH_ROOT))

from comic_search.application.download_service import DownloadService
from comic_search.application.search_service import SearchService
from comic_search.domain.errors import ComicNotFoundError, InvalidLinkError
from comic_search.domain.models import (
    ARCHIVE,
    Comic,
    DownloadOptions,
    DownloadResult,
    SearchOutcome,
)
from comic_search.infrastructure.cache_sqlite import SQLiteCache
from comic_search.infrastructure.http import AsyncHttpClient
from comic_search.infrastructure.sources.archive_source import ArchiveSource, extract_identifier


class _FakeSource:
    def __init__(self, key: str, display_name: str, items: list[Comic] | None = None, fail: bool = False):
        self.key = key
        self.display_name = display_name
        self._items = items or []
        self._fail = fail
        self.search_calls = 0

    def matches(self, link: str) -> bool:
        return "archive.org" in link or self.key in link

    async def search(self, term: str, *, limit: int, expand: bool = True, use_cache: bool = True) -> SearchOutcome:
        self.search_calls += 1
        if self._fail:
            raise RuntimeError("simulated timeout")
        return SearchOutcome(items=self._items[:limit], queries=[term], aliases=[])

    async def download(self, link: str, options: DownloadOptions, reporter) -> DownloadResult:
        return DownloadResult(folder=options.output_root / self.key, files=[], success=True)


@pytest.mark.asyncio
async def test_search_service_ranks_caches_and_outputs_english_json_v2(tmp_path: Path) -> None:
    cache = SQLiteCache(tmp_path / "cache.db")
    try:
        src = _FakeSource(
            ARCHIVE,
            "Internet Archive",
            items=[
                Comic(ARCHIVE, "Planetary: Crossing Worlds", "https://archive.org/details/p1", "2000", "p1"),
                Comic(ARCHIVE, "Planetary", "https://archive.org/details/p2", "1999", "p2"),
            ],
        )
        svc = SearchService(sources=[src], cache=cache, search_ttl_s=60)

        resp1 = await svc.search("Planetary", limit=5, expand=False, use_cache=True)
        assert resp1.has_any_success is True
        assert src.search_calls == 1
        assert resp1.ranked_items[0].title == "Planetary"
        assert resp1.ranked_items[0].score == 1.0

        payload = resp1.to_json_dict()
        assert payload["schema_version"] == 2
        assert payload["query"] == "Planetary"
        assert ARCHIVE in payload["by_source"]
        assert payload["by_source"][ARCHIVE]["display_name"] == "Internet Archive"
        assert payload["ranking"][0]["source_key"] == ARCHIVE

        # Second call hits SQLite cache without invoking src.search again
        resp2 = await svc.search("Planetary", limit=5, expand=False, use_cache=True)
        assert src.search_calls == 1
        assert resp2.reports[0].outcome is not None
        assert resp2.reports[0].outcome.cached is True
    finally:
        cache.close()


@pytest.mark.asyncio
async def test_download_service_routes_and_populates_metadata(tmp_path: Path) -> None:
    src = _FakeSource(ARCHIVE, "Internet Archive")
    svc = DownloadService(sources=[src])
    res = await svc.download("https://archive.org/details/sample_comic", DownloadOptions(output_root=tmp_path))
    assert res.success is True
    assert res.source_key == ARCHIVE
    assert res.source_name == "Internet Archive"
    data = res.to_dict()
    assert data["schema_version"] == 2
    assert "files" in data
    assert "warnings" in data


def test_extract_identifier_variants() -> None:
    assert extract_identifier("https://archive.org/details/comic_001") == "comic_001"
    assert extract_identifier("https://archive.org/download/comic_001/file.cbz") == "comic_001"
    assert extract_identifier("comic_001") == "comic_001"
    with pytest.raises(InvalidLinkError):
        extract_identifier("https://example.com/not archive id!")


@pytest.mark.asyncio
@respx.mock
async def test_archive_source_search_and_download_with_md5(tmp_path: Path) -> None:
    file_bytes = b"PK\x03\x04dummy-cbz-data"
    md5_hex = hashlib.md5(file_bytes).hexdigest()

    respx.get("https://archive.org/advancedsearch.php").mock(
        return_value=httpx.Response(
            200,
            json={
                "response": {
                    "docs": [
                        {
                            "identifier": "golden_age_01",
                            "title": "Golden Age Comics #1",
                            "date": "1945-01-01T00:00:00Z",
                            "downloads": 500,
                        }
                    ]
                }
            },
        )
    )
    respx.get("https://archive.org/metadata/golden_age_01").mock(
        return_value=httpx.Response(
            200,
            json={
                "metadata": {"title": "Golden Age Comics #1"},
                "files": [
                    {
                        "name": "golden_age_01.cbz",
                        "source": "original",
                        "size": str(len(file_bytes)),
                        "md5": md5_hex,
                    },
                    {"name": "golden_age_01_meta.xml", "source": "original"},
                ],
            },
        )
    )
    respx.get("https://archive.org/download/golden_age_01/golden_age_01.cbz").mock(
        return_value=httpx.Response(200, content=file_bytes)
    )

    async with AsyncHttpClient(host_delays={}, http2=False) as http:
        source = ArchiveSource(http)
        outcome = await source.search("Golden Age Comics", limit=5, expand=False)
        assert len(outcome.items) == 1
        assert outcome.items[0].year == "1945"
        assert outcome.items[0].link == "https://archive.org/details/golden_age_01"

        res = await source.download(
            outcome.items[0].link,
            DownloadOptions(output_root=tmp_path),
            lambda _msg: None,
        )
        assert res.success is True
        assert len(res.files) == 1
        assert res.files[0].read_bytes() == file_bytes


@pytest.mark.asyncio
@respx.mock
async def test_archive_source_not_found_raises() -> None:
    respx.get("https://archive.org/metadata/missing_item").mock(
        return_value=httpx.Response(200, json={"error": "not found"})
    )
    async with AsyncHttpClient(host_delays={}, http2=False) as http:
        source = ArchiveSource(http)
        with pytest.raises(ComicNotFoundError):
            await source.download(
                "https://archive.org/details/missing_item",
                DownloadOptions(output_root=Path(".")),
                lambda _msg: None,
            )


def test_cli_entrypoints() -> None:
    r1 = subprocess.run(
        [sys.executable, str(COMIC_SEARCH_ROOT / "cli.py"), "--help"],
        capture_output=True,
        text=True,
    )
    assert r1.returncode == 0
    assert "search" in r1.stdout
    assert "download" in r1.stdout
    assert "cache" in r1.stdout

    r2 = subprocess.run(
        [sys.executable, "-m", "comic_search", "--help"],
        cwd=str(COMIC_SEARCH_ROOT),
        capture_output=True,
        text=True,
    )
    assert r2.returncode == 0
