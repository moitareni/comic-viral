"""Centralized configuration for the comic-search service (paths, limits, and TTLs)."""
from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
DEFAULT_DOWNLOAD_DIR = PROJECT_ROOT / "downloads"
CACHE_DIR = PROJECT_ROOT / ".cache"
CACHE_DB_PATH = CACHE_DIR / "comic_search_cache.db"

USER_AGENT = "ComicViral/2.0 (Python-httpx; Comic Search CLI)"

HTTP_TIMEOUT = 30.0
HTTP_RETRIES = 3
DEFAULT_SEARCH_BATCH_SIZE = 3

SEARCH_CACHE_TTL_S = 900  # 15m TTL for search results

CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_COOLDOWN_S = 30.0

DEFAULT_HOST_DELAYS: dict[str, float] = {
    "archive.org": 0.25,
}
