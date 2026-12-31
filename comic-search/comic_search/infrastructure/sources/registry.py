"""Source adapter registry and link-to-adapter routing."""
from __future__ import annotations

import urllib.parse
from typing import Callable

from ...config import CACHE_DB_PATH
from ...domain.errors import InvalidLinkError
from ...domain.models import ARCHIVE
from ...domain.ports import CachePort, ComicSourcePort
from ..cache_sqlite import SQLiteCache
from ..http import AsyncHttpClient

SourceFactory = Callable[[AsyncHttpClient, CachePort | None], ComicSourcePort]

_REGISTRY: dict[str, SourceFactory] = {}
_ORDER: list[str] = []
_BUILTINS_LOADED = False

ALIASES = {
    "archive": ARCHIVE,
    "archiveorg": ARCHIVE,
    "ia": ARCHIVE,
    "internetarchive": ARCHIVE,
}


def register_source(key: str):
    """Decorator registering a source adapter under its stable `key`."""

    def _decorator(cls):
        def _factory(http: AsyncHttpClient, cache: CachePort | None = None) -> ComicSourcePort:
            return cls(http, cache)

        if key not in _REGISTRY:
            _ORDER.append(key)
        _REGISTRY[key] = _factory
        return cls

    return _decorator


def _ensure_builtin_sources() -> None:
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    from . import archive_source  # noqa: F401
    _BUILTINS_LOADED = True


def build_sources(
    http: AsyncHttpClient | None = None,
    cache: CachePort | None = None,
) -> list[ComicSourcePort]:
    _ensure_builtin_sources()
    http = http or AsyncHttpClient()
    return [_REGISTRY[k](http, cache) for k in _ORDER]


def build_default_cache() -> SQLiteCache:
    return SQLiteCache(CACHE_DB_PATH)


def select_sources(
    keys: list[str], all_sources: list[ComicSourcePort]
) -> list[ComicSourcePort]:
    wanted: set[str] = set()
    valid_keys = {s.key for s in all_sources}
    for raw in keys:
        normalized = "".join(c for c in raw.lower() if c.isalnum())
        key = ALIASES.get(normalized, normalized)
        if key not in valid_keys:
            valid = ", ".join(sorted(ALIASES))
            raise InvalidLinkError(f"Unknown source: {raw!r}. Supported: {valid}")
        wanted.add(key)
    return [s for s in all_sources if s.key in wanted]


def detect_source(link: str, sources: list[ComicSourcePort]) -> ComicSourcePort:
    host = urllib.parse.urlparse(link).netloc.lower()
    if not host:
        raise InvalidLinkError("Provide a full URL starting with https://...")
    for source in sources:
        if source.matches(link):
            return source
    names = ", ".join(s.display_name for s in sources)
    raise InvalidLinkError(
        f"Unsupported source URL ({host}). Supported sources: {names}."
    )
