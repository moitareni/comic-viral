"""Offline tests for SQLite WAL + FTS5 cache (catalog, joined spellings, TTL, and search cache)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from comic_search.domain.models import ARCHIVE, Comic, SearchOutcome
from comic_search.infrastructure.cache_sqlite import SQLiteCache


def test_catalog_fts5_and_joined_queries(tmp_path: Path) -> None:
    cache = SQLiteCache(tmp_path / "cache.db")
    try:
        rows = [
            {"id": "1", "name": "The Amazing Spider-Man", "link": "https://archive.org/details/1", "year": "1963"},
            {"id": "2", "name": "Planetary", "link": "https://archive.org/details/2", "year": "1999"},
            {"id": "3", "name": "Homem-Aranha: A Última Caçada de Kraven", "link": "https://archive.org/details/3", "year": "1987"},
        ]
        count = cache.replace_catalog(ARCHIVE, rows)
        assert count == 3
        assert cache.is_catalog_fresh(ARCHIVE, ttl_s=60) is True
        assert cache.is_catalog_fresh(ARCHIVE, ttl_s=0) is False

        # Joined spelling ("spiderman" -> "Spider-Man")
        hits = cache.search_catalog(ARCHIVE, ["spiderman"], limit=5)
        assert any("Spider-Man" in h["name"] for h in hits)

        # Accent-insensitive ("ultima cacada")
        hits_pt = cache.search_catalog(ARCHIVE, ["ultima cacada"], limit=5)
        assert any("Kraven" in h["name"] for h in hits_pt)

        # Exact match
        hits_exact = cache.search_catalog(ARCHIVE, ["planetary"], limit=5)
        assert len(hits_exact) == 1 and hits_exact[0]["id"] == "2"
    finally:
        cache.close()


def test_search_cache_roundtrip_and_expiry(tmp_path: Path) -> None:
    cache = SQLiteCache(tmp_path / "cache.db")
    try:
        outcome = SearchOutcome(
            items=[Comic(ARCHIVE, "Planetary (1999)", "https://archive.org/details/planetary", "1999", "planetary")],
            queries=["Planetary"],
            aliases=[],
        )
        cache.set_search_cache(ARCHIVE, "Planetary", 10, True, outcome)
        hit = cache.get_search_cache(ARCHIVE, "planetary", 10, True, ttl_s=60)
        assert hit is not None
        assert hit.cached is True
        assert len(hit.items) == 1
        assert hit.items[0].title == "Planetary (1999)"

        assert cache.get_search_cache(ARCHIVE, "planetary", 10, True, ttl_s=0) is None

        st = cache.stats()
        assert st["search_cache_entries"] == 1
        cache.clear()
        assert cache.stats()["search_cache_entries"] == 0
    finally:
        cache.close()
