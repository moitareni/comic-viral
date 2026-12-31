"""Pure text utilities (slug, year extraction, normalization, and ranking)."""
from __future__ import annotations

import html
import re
import unicodedata

_YEAR_RANGE_RE = re.compile(r"\b((?:18|19|20)\d{2})\s*[-\u2013\u2014]\s*((?:18|19|20)\d{2})\b")
_YEAR_RE = re.compile(r"\b((?:18|19|20)\d{2})\b")
_TAG_RE = re.compile(r"<[^>]+>")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "comic"


def clean_title(raw: str | None) -> str:
    """Strip HTML tags and decode entities from a source title."""
    if not raw:
        return "Untitled"
    text = _TAG_RE.sub(" ", html.unescape(str(raw)))
    return re.sub(r"\s+", " ", text).strip() or "Untitled"


def extract_year(*texts: str | None) -> str | None:
    """Extract a release year or year range (e.g. '2021-2026') from text."""
    for text in texts:
        if not text:
            continue
        m = _YEAR_RANGE_RE.search(text)
        if m:
            return f"{m.group(1)}-{m.group(2)}"
        m = _YEAR_RE.search(text)
        if m:
            return m.group(1)
    return None


def normalize_tokens(text: str) -> list[str]:
    """Lowercase ASCII alphanumeric tokens for accent-insensitive matching."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", plain.lower())


def normalize_text(text: str) -> str:
    """Space-joined normalized text (used for FTS5 and comparisons)."""
    return " ".join(normalize_tokens(text))


def contains_all_tokens(haystack: str, term: str) -> bool:
    tokens = normalize_tokens(haystack)
    return all(t in tokens for t in normalize_tokens(term))


def normalize_concat(text: str) -> str:
    """Accent/punctuation-free concatenated text: 'Spider-Man' -> 'spiderman'."""
    return "".join(normalize_tokens(text))


def match_rank(title: str, variant: str) -> int | None:
    """Score how closely `variant` matches `title` (lower is better; None = no match).

    0 exact concatenated | 1 contiguous token sequence | 2 all tokens present |
    3 concatenated substring (handles joined spellings like spiderman ~ spider man).
    """
    title_tokens = normalize_tokens(title)
    var_tokens = normalize_tokens(variant)
    if not var_tokens:
        return None
    title_concat = "".join(title_tokens)
    var_concat = "".join(var_tokens)
    if title_concat == var_concat:
        return 0
    n = len(var_tokens)
    if any(
        title_tokens[i : i + n] == var_tokens
        for i in range(len(title_tokens) - n + 1)
    ):
        return 1
    if all(t in title_tokens for t in var_tokens):
        return 2
    if len(var_concat) >= 4 and var_concat in title_concat:
        return 3
    return None


def best_match_rank(title: str, variants: list[str]) -> int | None:
    ranks = [r for r in (match_rank(title, v) for v in variants) if r is not None]
    return min(ranks) if ranks else None


def rank_to_score(rank: int | None) -> float:
    """Convert discrete rank (0..3 or None) into normalized score (0.25..1.0)."""
    return {0: 1.0, 1: 0.85, 2: 0.65, 3: 0.45}.get(rank, 0.25)


def sanitize_filename(name: str, fallback: str = "file") -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().strip(".")
    return name or fallback
