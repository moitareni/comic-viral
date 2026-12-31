"""comic-search v2: Python SDK and CLI for searching and downloading comics from Internet Archive."""
from .application.download_service import DownloadService, create_default_download_service
from .application.search_service import SearchService, create_default_search_service
from .domain.errors import (
    ComicNotFoundError,
    ComicSearchError,
    DownloadError,
    InvalidLinkError,
    SourceUnavailableError,
    UnsafeArchiveError,
)
from .domain.models import (
    ARCHIVE,
    Comic,
    DownloadOptions,
    DownloadResult,
    SearchOutcome,
    SourceSearchReport,
    UnifiedSearchResponse,
)
from .infrastructure.cache_sqlite import SQLiteCache
from .infrastructure.http import AsyncHttpClient, HostCircuitBreaker

__all__ = [
    "ARCHIVE",
    "AsyncHttpClient",
    "Comic",
    "ComicNotFoundError",
    "ComicSearchError",
    "DownloadError",
    "DownloadOptions",
    "DownloadResult",
    "DownloadService",
    "HostCircuitBreaker",
    "InvalidLinkError",
    "SQLiteCache",
    "SearchOutcome",
    "SearchService",
    "SourceSearchReport",
    "SourceUnavailableError",
    "UnifiedSearchResponse",
    "UnsafeArchiveError",
    "create_default_download_service",
    "create_default_search_service",
]
