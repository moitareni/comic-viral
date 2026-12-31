"""Search use case with SQLite caching, error isolation, and unified ranking."""
from __future__ import annotations

import asyncio
import dataclasses
import time
from typing import Callable

from ..config import SEARCH_CACHE_TTL_S
from ..domain.aliases import expand_search_term
from ..domain.models import (
    Comic,
    SourceSearchReport,
    UnifiedSearchResponse,
)
from ..domain.ports import CachePort, ComicSourcePort, dedupe_by_link
from ..domain.textutils import best_match_rank, rank_to_score
from ..infrastructure.http import AsyncHttpClient
from ..infrastructure.sources import build_default_cache, build_sources, select_sources

OnSourceDone = Callable[[SourceSearchReport], None]


class SearchService:
    """Orchestrates async comic search across registered adapters with unified ranking."""

    def __init__(
        self,
        sources: list[ComicSourcePort],
        cache: CachePort | None = None,
        *,
        search_ttl_s: float = SEARCH_CACHE_TTL_S,
    ):
        self.sources = sources
        self.cache = cache
        self.search_ttl_s = search_ttl_s

    async def _run_source(
        self,
        source: ComicSourcePort,
        term: str,
        *,
        limit: int,
        expand: bool,
        use_cache: bool,
        on_source_done: OnSourceDone | None,
    ) -> SourceSearchReport:
        started = time.perf_counter()

        if self.cache is not None and use_cache:
            cached = self.cache.get_search_cache(
                source.key, term, limit, expand, self.search_ttl_s
            )
            if cached is not None:
                elapsed = time.perf_counter() - started
                cached.elapsed_s = elapsed
                rep = SourceSearchReport(
                    source_key=source.key,
                    display_name=source.display_name,
                    outcome=cached,
                    elapsed_s=elapsed,
                )
                if on_source_done:
                    on_source_done(rep)
                return rep

        try:
            outcome = await source.search(
                term, limit=limit, expand=expand, use_cache=use_cache
            )
        except Exception as exc:  # isolate failures per source
            elapsed = time.perf_counter() - started
            msg = str(exc) or exc.__class__.__name__
            rep = SourceSearchReport(
                source_key=source.key,
                display_name=source.display_name,
                error=msg,
                elapsed_s=elapsed,
            )
            if on_source_done:
                on_source_done(rep)
            return rep

        elapsed = time.perf_counter() - started
        outcome.elapsed_s = elapsed
        if self.cache is not None and use_cache:
            self.cache.set_search_cache(source.key, term, limit, expand, outcome)

        rep = SourceSearchReport(
            source_key=source.key,
            display_name=source.display_name,
            outcome=outcome,
            elapsed_s=elapsed,
        )
        if on_source_done:
            on_source_done(rep)
        return rep

    async def search(
        self,
        term: str,
        *,
        source_keys: list[str] | None = None,
        limit: int = 10,
        expand: bool = True,
        use_cache: bool = True,
        on_source_done: OnSourceDone | None = None,
    ) -> UnifiedSearchResponse:
        selected = (
            select_sources(source_keys, self.sources)
            if source_keys
            else list(self.sources)
        )
        reports = list(
            await asyncio.gather(
                *(
                    self._run_source(
                        src,
                        term,
                        limit=limit,
                        expand=expand,
                        use_cache=use_cache,
                        on_source_done=on_source_done,
                    )
                    for src in selected
                )
            )
        )

        # Unified global ranking across all returned items
        variants = expand_search_term(term).queries if expand else [term]
        all_items: list[Comic] = []
        for rep in reports:
            if rep.outcome is not None:
                all_items.extend(rep.outcome.items)

        unique_items = dedupe_by_link(all_items)
        scored: list[tuple[float, str, Comic]] = []
        for comic in unique_items:
            rank = best_match_rank(comic.title, variants)
            score = rank_to_score(rank)
            scored.append(
                (score, comic.title.lower(), dataclasses.replace(comic, score=score))
            )
        scored.sort(key=lambda t: (-t[0], t[1]))
        ranked = [c for _s, _t, c in scored]

        return UnifiedSearchResponse(term=term, reports=reports, ranked_items=ranked)

    def search_sync(
        self,
        term: str,
        *,
        source_keys: list[str] | None = None,
        limit: int = 10,
        expand: bool = True,
        use_cache: bool = True,
    ) -> UnifiedSearchResponse:
        """Synchronous helper for direct Python callers."""
        return asyncio.run(
            self.search(
                term,
                source_keys=source_keys,
                limit=limit,
                expand=expand,
                use_cache=use_cache,
            )
        )


def create_default_search_service(
    http: AsyncHttpClient | None = None,
    cache: CachePort | None = None,
) -> SearchService:
    resolved_cache = cache if cache is not None else build_default_cache()
    sources = build_sources(http=http, cache=resolved_cache)
    return SearchService(sources=sources, cache=resolved_cache)
