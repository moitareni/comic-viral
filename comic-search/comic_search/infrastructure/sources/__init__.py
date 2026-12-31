"""Auto-registered comic source adapters."""
from .registry import (
    ALIASES,
    build_default_cache,
    build_sources,
    detect_source,
    register_source,
    select_sources,
)

__all__ = [
    "ALIASES",
    "build_default_cache",
    "build_sources",
    "detect_source",
    "register_source",
    "select_sources",
]
