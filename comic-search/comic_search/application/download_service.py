"""Download use case decoupled from the CLI."""
from __future__ import annotations

import asyncio
import time

from ..domain.models import DownloadOptions, DownloadResult, Reporter, null_reporter
from ..domain.ports import ComicSourcePort
from ..infrastructure.http import AsyncHttpClient
from ..infrastructure.sources import build_default_cache, build_sources, detect_source


class DownloadService:
    """Matches a link to its source adapter and performs the download."""

    def __init__(self, sources: list[ComicSourcePort]):
        self.sources = sources

    def resolve_source(self, link: str) -> ComicSourcePort:
        return detect_source(link, self.sources)

    async def download(
        self,
        link: str,
        options: DownloadOptions,
        reporter: Reporter = null_reporter,
    ) -> DownloadResult:
        source = self.resolve_source(link)
        started = time.perf_counter()
        result = await source.download(link, options, reporter)
        result.source_key = source.key
        result.source_name = source.display_name
        result.elapsed_s = time.perf_counter() - started
        return result

    def download_sync(
        self,
        link: str,
        options: DownloadOptions,
        reporter: Reporter = null_reporter,
    ) -> DownloadResult:
        return asyncio.run(self.download(link, options, reporter))


def create_default_download_service(
    http: AsyncHttpClient | None = None,
) -> DownloadService:
    cache = build_default_cache()
    return DownloadService(sources=build_sources(http=http, cache=cache))
