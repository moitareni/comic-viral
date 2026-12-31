"""Pure domain models (zero network or terminal dependencies)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

# Stable source keys (used in --source, JSON v2, and SQLite cache).
ARCHIVE = "archive"

SOURCE_NAMES: dict[str, str] = {
    ARCHIVE: "Internet Archive",
}

Reporter = Callable[[str], None]


def null_reporter(message: str) -> None:
    return None


@dataclass(frozen=True)
class Comic:
    """A normalized comic search result."""

    source: str
    title: str
    link: str
    year: str | None = None
    external_id: str | None = None
    score: float | None = None

    @property
    def source_name(self) -> str:
        return SOURCE_NAMES.get(self.source, self.source)

    def to_dict(self, *, include_score: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "source": self.source_name,
            "source_key": self.source,
            "title": self.title,
            "year": self.year,
            "link": self.link,
            "id": self.external_id,
        }
        if include_score:
            payload["score"] = self.score
        return payload


@dataclass
class SearchOutcome:
    """Items returned by a single source plus transparency metadata."""

    items: list[Comic] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    cached: bool = False
    elapsed_s: float = 0.0


@dataclass
class SourceSearchReport:
    """Consolidated outcome for a single source during search."""

    source_key: str
    display_name: str
    outcome: SearchOutcome | None = None
    error: str | None = None
    elapsed_s: float = 0.0


@dataclass
class UnifiedSearchResponse:
    """Consolidated search response using the English JSON v2 schema."""

    term: str
    reports: list[SourceSearchReport] = field(default_factory=list)
    ranked_items: list[Comic] = field(default_factory=list)

    @property
    def has_any_success(self) -> bool:
        return any(r.outcome is not None for r in self.reports)

    def to_json_dict(self) -> dict[str, Any]:
        by_source: dict[str, Any] = {}

        for rep in self.reports:
            if rep.outcome is not None:
                items_dict = [c.to_dict() for c in rep.outcome.items]
                by_source[rep.source_key] = {
                    "display_name": rep.display_name,
                    "count": len(rep.outcome.items),
                    "elapsed_s": round(rep.elapsed_s, 4),
                    "cached": rep.outcome.cached,
                    "queries": rep.outcome.queries,
                    "aliases": rep.outcome.aliases,
                    "items": items_dict,
                    "error": None,
                }
            else:
                err_msg = rep.error or "unknown error"
                by_source[rep.source_key] = {
                    "display_name": rep.display_name,
                    "count": 0,
                    "elapsed_s": round(rep.elapsed_s, 4),
                    "cached": False,
                    "queries": [],
                    "aliases": [],
                    "items": [],
                    "error": err_msg,
                }

        return {
            "schema_version": 2,
            "query": self.term,
            "ranking": [c.to_dict(include_score=True) for c in self.ranked_items],
            "by_source": by_source,
        }


@dataclass
class DownloadOptions:
    output_root: Path
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class DownloadResult:
    folder: Path
    files: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    success: bool = True
    source_key: str = ""
    source_name: str = ""
    elapsed_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "success": self.success,
            "source_key": self.source_key,
            "source": self.source_name,
            "folder": str(self.folder),
            "files": [str(f) for f in self.files],
            "warnings": list(self.warnings),
            "elapsed_s": round(self.elapsed_s, 3),
        }
