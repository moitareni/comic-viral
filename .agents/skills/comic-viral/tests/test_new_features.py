"""Offline unit tests for Archive.org ingestion, missing-comic handoff, metadata, thumbnails, and clip subtitles."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
import respx
from PIL import Image

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import comic_ingest
from clip_fetcher import find_phrase_window, parse_clip_subtitles_json, parse_vtt_to_items
from common.schemas import DossierFile, IssueSpec, save_json_model
from metadata_enricher import fetch_wikipedia_metadata, parse_comicinfo_xml, write_comicinfo_xml
from thumbnail_generator import generate_thumbnail


def test_pick_best_result_reads_english_json_v2() -> None:
    payload = {
        "schema_version": 2,
        "query": "Civil War",
        "ranking": [
            {"source": "Internet Archive", "source_key": "archive", "title": "Civil War #1", "link": "https://archive.org/details/cw1", "score": 1.0},
            {"source": "Internet Archive", "source_key": "archive", "title": "Civil War Extras", "link": "https://archive.org/details/cw2", "score": 0.65},
        ],
        "by_source": {
            "archive": {
                "items": [{"source": "Internet Archive", "title": "Civil War #1", "link": "https://archive.org/details/cw1"}]
            }
        },
    }
    assert comic_ingest.pick_best_result(payload)["link"] == "https://archive.org/details/cw1"
    assert comic_ingest.pick_best_result(payload, preferred_sources=["archive"])["link"] == "https://archive.org/details/cw1"


def test_comic_ingest_missing_comic_returns_exit_code_3(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    dossier = DossierFile(
        project_slug="missing-demo",
        comic_title="Rare Test Issue",
        topic="Missing test",
        synopsis="No copy on Archive.org.",
        issues=[IssueSpec(issue_id="rare_01", title="Rare Test Issue #1", query="Rare Test Issue")],
    )
    save_json_model(tmp_path / "01_dossier.json", dossier)

    monkeypatch.setattr(
        comic_ingest,
        "search_comic",
        lambda *_args, **_kwargs: {"schema_version": 2, "query": "Rare Test Issue", "ranking": [], "by_source": {}},
    )
    rc = comic_ingest.main(["--project", str(tmp_path)])
    assert rc == comic_ingest.EXIT_MISSING_COMICS
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "missing_comics"
    assert out["missing_comics"][0]["title"] == "Rare Test Issue #1"
    assert out["missing_comics"][0]["reason"] == "not_found_on_archive_org"


def test_comicinfo_xml_roundtrip(tmp_path: Path) -> None:
    issue = IssueSpec(
        issue_id="cw_01",
        title="Civil War #1",
        year="2006",
        publisher="Marvel Comics",
        writers=["Mark Millar"],
        artists=["Steve McNiven"],
        synopsis="Superheroes divided over the Registration Act.",
    )
    xml_path = write_comicinfo_xml(issue, tmp_path / "ComicInfo.xml")
    parsed = parse_comicinfo_xml(xml_path.read_bytes())
    assert parsed["year"] == "2006"
    assert parsed["publisher"] == "Marvel Comics"
    assert "Mark Millar" in parsed["writers"]
    assert "Steve McNiven" in parsed["artists"]
    assert "Registration" in parsed["synopsis"]


@respx.mock
def test_fetch_wikipedia_metadata_mocked_en(tmp_path: Path) -> None:
    respx.get("https://en.wikipedia.org/w/api.php").mock(
        return_value=httpx.Response(200, json={"query": {"search": [{"title": "Civil War (comics)"}]}})
    )
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Civil_War_%28comics%29").mock(
        return_value=httpx.Response(
            200,
            json={
                "title": "Civil War (comics)",
                "extract": "Civil War is a 2006 Marvel Comics crossover written by Mark Millar.",
                "wikibase_item": "Q12345",
            },
        )
    )
    respx.get("https://www.wikidata.org/w/api.php").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "entities": {
                        "Q12345": {
                            "claims": {
                                "P50": [{"mainsnak": {"datavalue": {"value": {"id": "Q1"}}}}],
                                "P123": [{"mainsnak": {"datavalue": {"value": {"id": "Q2"}}}}],
                            }
                        }
                    }
                },
            ),
            httpx.Response(
                200,
                json={
                    "entities": {
                        "Q1": {"labels": {"en": {"value": "Mark Millar"}}},
                        "Q2": {"labels": {"en": {"value": "Marvel Comics"}}},
                    }
                },
            ),
        ]
    )
    meta = fetch_wikipedia_metadata("Civil War (2006)", cache_dir=tmp_path)
    assert meta is not None
    assert meta["year"] == "2006"
    assert meta["writers"] == ["Mark Millar"]
    assert meta["publisher"] == "Marvel Comics"
    assert "wikipedia:en+wikidata" in meta["metadata_source"]


def test_thumbnail_generator_portrait_and_wide(tmp_path: Path) -> None:
    p_tall = tmp_path / "tall.jpg"
    Image.new("RGB", (800, 1400), (25, 45, 90)).save(p_tall, "JPEG")
    out_tall = generate_thumbnail(
        p_tall,
        tmp_path / "thumb_tall.png",
        headline="NO MERCY AT ALL",
        highlight_word="MERCY",
        badge="CIVIL WAR",
        focal_point=[0.5, 0.35],
    )
    with Image.open(out_tall) as im:
        assert im.size == (1080, 1920)

    p_wide = tmp_path / "wide.jpg"
    Image.new("RGB", (1600, 900), (90, 25, 30)).save(p_wide, "JPEG")
    out_wide = generate_thumbnail(
        p_wide,
        tmp_path / "thumb_wide.png",
        headline="HE NEVER STOPPED",
        highlight_word="NEVER",
        badge=None,
        focal_point=[0.5, 0.5],
    )
    with Image.open(out_wide) as im:
        assert im.size == (1080, 1920)


def test_vtt_parser_and_phrase_window() -> None:
    vtt = """WEBVTT

00:00:01.000 --> 00:00:04.200
So was I.

00:00:05.000 --> 00:00:08.500
<c>I don't care,</c> he killed my mom.

00:00:09.000 --> 00:00:12.000
Let's go home.
"""
    items = parse_vtt_to_items(vtt)
    assert len(items) == 3
    win = find_phrase_window(items, "killed my mom", max_dur_s=4.0)
    assert win is not None
    assert 4.5 <= win[0] <= 5.0
    assert win[1] > win[0]


def test_parse_clip_subtitles_json_clean_fenced_clamped_and_overlap() -> None:
    clean = '[{"start_ms": 100, "end_ms": 1900, "text": "Hey kid."}, {"start_ms": 1700, "end_ms": 5000, "text": "A lot is going on."}]'
    cues = parse_clip_subtitles_json(clean, clip_duration_ms=3600)
    assert len(cues) == 2
    assert cues[0].start_ms == 100
    assert cues[0].end_ms == 1700
    assert cues[1].start_ms == 1700
    assert cues[1].end_ms == 3600

    fenced = """```json
    {"subtitles": [{"start_ms": -50, "end_ms": 1200, "text": "Mr. Stark told me.", "speaker": "Peter"}]}
    ```"""
    cues_fenced = parse_clip_subtitles_json(fenced, clip_duration_ms=3000)
    assert len(cues_fenced) == 1
    assert cues_fenced[0].start_ms == 0
    assert cues_fenced[0].speaker == "Peter"

    assert parse_clip_subtitles_json("[]", clip_duration_ms=3000) == []
