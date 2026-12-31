"""Verify enum & contract parity between Python Pydantic schemas and TypeScript Zod schema."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

from common.schemas import (
    AudioMode,
    ClipSubtitleCue,
    FitMode,
    LikeReminderConfig,
    MediaType,
    PanelCatalogEntry,
    PresetName,
    ScriptFile,
    StoryboardFile,
    StoryboardScene,
    TTSProviderName,
    TransitionType,
)

SCHEMA_TS = SKILL_ROOT / "engine" / "src" / "schema.ts"


def _extract_z_enum(ts_text: str, pattern: str) -> set[str]:
    match = re.search(pattern, ts_text, re.DOTALL)
    assert match is not None, f"Could not find z.enum matching pattern: {pattern}"
    return set(re.findall(r'"([^"]+)"', match.group(1)))


@pytest.mark.parametrize(
    ("py_literal", "ts_pattern"),
    [
        (PresetName, r"export const PresetSchema = z\.enum\(\[(.*?)\]\)"),
        (TransitionType, r"export const TransitionSchema = z\.enum\(\[(.*?)\]\)"),
        (MediaType, r"media_type:\s*z\.enum\(\[(.*?)\]\)"),
        (FitMode, r"fit_mode:\s*z\.enum\(\[(.*?)\]\)"),
        (AudioMode, r"audio_mode:\s*z\.enum\(\[(.*?)\]\)"),
    ],
)
def test_enum_parity_pydantic_vs_zod(py_literal, ts_pattern: str) -> None:
    ts_text = SCHEMA_TS.read_text(encoding="utf-8")
    py_values = set(get_args(py_literal))
    ts_values = _extract_z_enum(ts_text, ts_pattern)
    assert py_values == ts_values, (
        f"Schema drift detected! Only in Python: {py_values - ts_values}; "
        f"Only in TS: {ts_values - py_values}"
    )


def test_tts_provider_schema_defaults() -> None:
    assert set(get_args(TTSProviderName)) == {"gemini", "edge", "kokoro", "elevenlabs", "azure", "openai"}
    script = ScriptFile(project_slug="demo", comic_title="Demo", title="Demo Short")
    assert script.language == "en-US"
    assert script.tts_provider == "gemini"
    assert script.voice is None


def test_storyboard_valid_payload() -> None:
    sb = StoryboardFile(
        project_slug="demo",
        comic_title="Demo Comic",
        title="Demo Short",
        preset="fullbleed-noir",
        duration_ms=3000,
        scenes=[
            StoryboardScene(
                scene_id="s01",
                start_ms=0,
                end_ms=3000,
                media_path="panels/p01.jpg",
                transition_in="blur-slide-left",
            )
        ],
    )
    assert sb.scenes[0].end_ms == 3000
    assert sb.like_reminder.enabled is False
    assert sb.like_reminder.text == "HIT LIKE!"
    assert sb.thumbnail is None


def test_like_reminder_and_thumbnail_fields_exist_in_zod() -> None:
    ts_text = SCHEMA_TS.read_text(encoding="utf-8")
    assert "LikeReminderSchema" in ts_text
    assert "like_reminder:" in ts_text
    assert 'default("HIT LIKE!")' in ts_text
    assert "ThumbnailSchema" in ts_text
    assert "thumbnail:" in ts_text
    assert "ClipSubtitleCueSchema" in ts_text
    assert "clip_subtitles:" in ts_text
    assert LikeReminderConfig().scale == 1.0
    assert LikeReminderConfig().text == "HIT LIKE!"


def test_clip_subtitle_cue_rejects_invalid_end_ms() -> None:
    with pytest.raises(ValidationError):
        ClipSubtitleCue(start_ms=1500, end_ms=1500, text="Hi")
    with pytest.raises(ValidationError):
        ClipSubtitleCue(start_ms=1500, end_ms=1200, text="Hi")


def test_storyboard_rejects_invalid_end_ms() -> None:
    with pytest.raises(ValidationError):
        StoryboardScene(
            scene_id="s01",
            start_ms=2000,
            end_ms=1000,
            media_path="panels/p01.jpg",
        )


def test_panel_catalog_rejects_bad_focal_point() -> None:
    with pytest.raises(ValidationError):
        PanelCatalogEntry(
            panel_id="p01",
            issue_id="i01",
            page=1,
            panel_index=0,
            image_path="panels/p01.jpg",
            width=800,
            height=1200,
            aspect_ratio=0.67,
            bbox=[0, 0, 800, 1200],
            focal_point=[0.5],
        )
