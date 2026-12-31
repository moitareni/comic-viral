"""Structured domain exceptions with stable machine-readable error codes."""
from __future__ import annotations


class ComicSearchError(Exception):
    """Base error carrying a user-facing message and stable error code."""

    error_code: str = "COMIC_SEARCH_ERROR"

    def __init__(self, message: str, *, error_code: str | None = None):
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code


class SourceUnavailableError(ComicSearchError):
    """The source did not respond, returned 429/5xx, or has an open circuit breaker."""

    error_code = "SOURCE_UNAVAILABLE"


class InvalidLinkError(ComicSearchError):
    """The link does not belong to a supported source or is malformed."""

    error_code = "INVALID_LINK"


class ComicNotFoundError(ComicSearchError):
    """The referenced item does not exist on the source."""

    error_code = "COMIC_NOT_FOUND"


class DownloadError(ComicSearchError):
    """Failed to download or resolve the requested item."""

    error_code = "DOWNLOAD_ERROR"


class UnsafeArchiveError(ComicSearchError):
    """Archive contains a malicious path (Zip Slip / path traversal)."""

    error_code = "UNSAFE_ARCHIVE"
