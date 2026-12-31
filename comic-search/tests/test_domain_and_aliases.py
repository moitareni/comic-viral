"""Pure domain unit tests: textutils, EN<->PT alias expansion, and error codes."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from comic_search.domain.aliases import expand_search_term
from comic_search.domain.errors import (
    ComicNotFoundError,
    ComicSearchError,
    InvalidLinkError,
    SourceUnavailableError,
    UnsafeArchiveError,
)
from comic_search.domain.textutils import (
    best_match_rank,
    clean_title,
    extract_year,
    match_rank,
    rank_to_score,
    sanitize_filename,
    slugify,
)


def test_slugify_and_sanitize() -> None:
    assert slugify("Amazing Spider-Man (2022)!") == "amazing-spider-man-2022"
    assert slugify("!!!") == "comic"
    assert sanitize_filename('a<b>c:d"e/f\\g|h?i*j') == "a_b_c_d_e_f_g_h_i_j"


def test_clean_title_and_extract_year() -> None:
    assert clean_title("<b>Spider-Man</b> &amp; Venom") == "Spider-Man & Venom"
    assert extract_year("Planetary - Batman (2003)") == "2003"
    assert extract_year("Saga 2021-2026") == "2021-2026"
    assert extract_year("Planetary") is None


def test_match_rank_and_score_ordering() -> None:
    assert match_rank("Spider-Man", "spiderman") == 0
    assert match_rank("The Amazing Spider-Man", "amazing spider man") == 1
    assert match_rank("Spider-Man: Amazing Stories", "amazing spider man") == 2
    assert match_rank("Ultimate Spider-Man", "spiderman") == 3
    assert match_rank("Batman", "spiderman") is None
    assert best_match_rank("Homem-Aranha", ["Spider-Man", "Homem-Aranha"]) == 0
    assert rank_to_score(0) > rank_to_score(1) > rank_to_score(2) > rank_to_score(3)


def test_expand_search_term_en_pt() -> None:
    res = expand_search_term("amazing spiderman")
    lowered = [q.lower() for q in res.queries]
    assert "spider-man" in res.aliases
    assert any("homem-aranha" in q or "homem aranha" in q for q in lowered)
    assert len(res.queries) <= 12


def test_domain_error_codes() -> None:
    assert issubclass(UnsafeArchiveError, ComicSearchError)
    assert UnsafeArchiveError("x").error_code == "UNSAFE_ARCHIVE"
    assert SourceUnavailableError("x").error_code == "SOURCE_UNAVAILABLE"
    assert InvalidLinkError("x").error_code == "INVALID_LINK"
    assert ComicNotFoundError("x").error_code == "COMIC_NOT_FOUND"
