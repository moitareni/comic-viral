"""Ports (Protocols) for the hexagonal comic-search architecture."""
from __future__ import annotations

from typing import Protocol

from .models import Comic, DownloadOptions, DownloadResult, Reporter, SearchOutcome


def dedupe_by_link(items: list[Comic]) -> list[Comic]:
    """Keep the first occurrence of each link (or title if link is empty)."""
    seen: set[str] = set()
    unique: list[Comic] = []
    for item in items:
        key = item.link or item.title
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


class ComicSourcePort(Protocol):
    key: str
    display_name: str

    def matches(self, link: str) -> bool:
        """Return True if the link belongs to this source."""
        ...

    async def search(
        self,
        term: str,
        *,
        limit: int,
        expand: bool = True,
        use_cache: bool = True,
    ) -> SearchOutcome:
        """Async search by partial or full comic title with optional alias expansion."""
        ...

    async def download(
        self,
        link: str,
        options: DownloadOptions,
        reporter: Reporter,
    ) -> DownloadResult:
        """Download item contents into options.output_root/<comic folder>."""
        ...


class CachePort(Protocol):
    def is_catalog_fresh(self, source_key: str, ttl_s: float) -> bool:
        ...

    def replace_catalog(self, source_key: str, rows: list[dict]) -> int:
        ...

    def search_catalog(
        self, source_key: str, queries: list[str], limit: int
    ) -> list[dict]:
        ...

    def get_search_cache(
        self, source_key: str, term: str, limit: int, expand: bool, ttl_s: float
    ) -> SearchOutcome | None:
        ...

    def set_search_cache(
        self, source_key: str, term: str, limit: int, expand: bool, outcome: SearchOutcome
    ) -> None:
        ...

    def stats(self) -> dict:
        ...

    def clear(self) -> None:
        ...
