"""Pydantic v2 models mirroring references/schemas.md exactly."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError, field_validator

PresetName = Literal["blur-card", "fullbleed-noir", "kinetic-action"]
TTSProviderName = Literal["gemini", "edge", "kokoro", "elevenlabs", "azure", "openai"]
BeatSection = Literal["hook", "setup", "rehook", "escalation", "climax", "outro"]
MusicMood = Literal["noir", "epic", "groovy", "melancholic", "tension", "neutral"]
MediaType = Literal["panel", "video_clip"]
FitMode = Literal["auto", "full-bleed", "blur-card"]
AudioMode = Literal["mute", "keep_with_ducking", "solo"]
CameraIntent = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "pan_up",
    "pan_down",
    "drift",
    "reveal_face",
]
TransitionType = Literal[
    "cut",
    "zoom-punch",
    "blur-slide-left",
    "blur-slide-right",
    "blur-slide-up",
    "blur-slide-down",
    "whip-pan-left",
    "whip-pan-right",
    "whip-pan-up",
    "whip-pan-down",
    "zoom-blur-in",
    "zoom-blur-out",
    "spin-blur-cw",
    "spin-blur-ccw",
    "panel-pop-in",
    "glitch-cut",
    "flash-impact",
    "shake",
]


# ---------------------------------------------------------------------------
# 01_dossier.json
# ---------------------------------------------------------------------------
class ChronologyEntry(BaseModel):
    step: int
    event: str
    citation: str


class IssueSpec(BaseModel):
    issue_id: str
    title: str
    query: str = ""
    source_url: str | None = None
    chapters: str | None = None
    local_path: str | None = None
    year: str | None = None
    publisher: str | None = None
    writers: list[str] = Field(default_factory=list)
    artists: list[str] = Field(default_factory=list)
    synopsis: str = ""
    metadata_source: str | None = None


class QuoteEntry(BaseModel):
    text: str
    speaker: str
    citation: str


class SourceEntry(BaseModel):
    label: str
    url: str | None = None


class DossierFile(BaseModel):
    project_slug: str
    comic_title: str
    topic: str
    synopsis: str
    format_id: str = "hidden_story"
    preset: PresetName = "fullbleed-noir"
    chronology: list[ChronologyEntry] = Field(default_factory=list)
    issues: list[IssueSpec] = Field(default_factory=list)
    quotes: list[QuoteEntry] = Field(default_factory=list)
    custom_vocabulary: list[str] = Field(default_factory=list)
    sources: list[SourceEntry] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# panels_raw.json & 02_panels_catalog.json
# ---------------------------------------------------------------------------
class RawPanelEntry(BaseModel):
    panel_id: str
    issue_id: str
    page: int
    panel_index: int
    image_path: str
    width: int
    height: int
    aspect_ratio: float
    bbox: list[int]  # [x1, y1, x2, y2]
    is_splash: bool = False
    extractor: str = "opencv"


class RawPanelsFile(BaseModel):
    project_slug: str
    backend: str
    inset_px: int = 3
    panels: list[RawPanelEntry] = Field(default_factory=list)


class PanelCatalogEntry(BaseModel):
    panel_id: str
    issue_id: str
    page: int
    panel_index: int
    image_path: str
    width: int
    height: int
    aspect_ratio: float
    bbox: list[int]
    description: str = ""
    characters: list[str] = Field(default_factory=list)
    emotion: str = "neutral"
    energy: str = "medium"
    focal_point: list[float] = Field(default_factory=lambda: [0.5, 0.45])
    is_splash: bool = False
    intrusive_balloon: bool = False
    tags: list[str] = Field(default_factory=list)
    visual_subjects: list[str] = Field(default_factory=list)
    standalone_clarity: int = 3
    is_abstract_fragment: bool = False

    @field_validator("focal_point")
    @classmethod
    def _validate_focal(cls, v: list[float]) -> list[float]:
        if len(v) != 2:
            raise ValueError("focal_point must have exactly 2 values [x, y]")
        return [max(0.0, min(1.0, float(v[0]))), max(0.0, min(1.0, float(v[1])))]


class PanelsCatalogFile(BaseModel):
    project_slug: str
    indexed_at: str
    indexer_model: str
    panels: list[PanelCatalogEntry] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 03_script.json
# ---------------------------------------------------------------------------
class ClipRequest(BaseModel):
    query: str = ""
    url: str | None = None
    local_path: str | None = None
    phrase_hint: str | None = None
    start_s: float | None = None
    end_s: float | None = None
    max_duration_s: float = 5.0
    audio_mode: AudioMode = "mute"


class ScriptBeat(BaseModel):
    beat_id: str
    section: BeatSection = "setup"
    text: str
    speech_style: str = "brisk and natural pacing"
    speaker: str = "Narrator"
    dramatic_pause_ms: int = 0
    music_mood: MusicMood | None = None
    music_drop_before: bool = False
    sfx_cue: str | None = None
    media_hint: str = ""
    clip_request: ClipRequest | None = None


class ScriptFile(BaseModel):
    project_slug: str
    comic_title: str
    title: str
    format_id: str = "hidden_story"
    preset: PresetName = "kinetic-action"
    language: str = "en-US"
    tts_provider: TTSProviderName = "gemini"
    tts_model: str | None = None
    voice: str | None = None
    target_duration_s: float = 60.0
    estimated_wpm: int = 165
    beats: list[ScriptBeat] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 04_word_timestamps.json
# ---------------------------------------------------------------------------
class BeatTimingEntry(BaseModel):
    beat_id: str
    start_ms: int
    end_ms: int
    text: str = ""
    wav_path: str | None = None


class BeatsTimingFile(BaseModel):
    audio_path: str
    sample_rate: int = 24000
    duration_ms: int
    beats: list[BeatTimingEntry] = Field(default_factory=list)


class WordTimestamp(BaseModel):
    word: str
    start_ms: int
    end_ms: int
    beat_id: str = ""
    confidence: float | None = None


class WordTimestampsFile(BaseModel):
    audio_path: str
    duration_ms: int
    sample_rate: int = 24000
    backend: str = "gemini-transcribe-1"
    custom_vocabulary_used: list[str] = Field(default_factory=list)
    beats: list[BeatTimingEntry] = Field(default_factory=list)
    words: list[WordTimestamp] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 05_storyboard.json
# ---------------------------------------------------------------------------
class OverlayConfig(BaseModel):
    vignette: bool = False
    grain: bool = False
    rain: bool = False


class LikeReminderConfig(BaseModel):
    enabled: bool = False
    time_ms: int | None = None
    duration_ms: int = 2400
    text: str = "HIT LIKE!"
    scale: float = Field(default=1.0, ge=0.6, le=1.8)
    sfx_enabled: bool = True
    sfx_volume_db: float = -12.0


class ClipSubtitleCue(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str
    speaker: str | None = None

    @field_validator("end_ms")
    @classmethod
    def _validate_cue_end_ms(cls, v: int, info) -> int:
        start = info.data.get("start_ms", 0)
        if v <= start:
            raise ValueError(f"cue end_ms ({v}) must be greater than start_ms ({start})")
        return v


class ThumbnailConfig(BaseModel):
    headline: str = ""
    highlight_word: str = ""
    badge: str | None = None
    scene_id: str | None = None


class MusicTrackSpec(BaseModel):
    mood: MusicMood = "neutral"
    start_ms: int
    end_ms: int
    track_name: str | None = None
    start_s: float | None = None
    file: str | None = None
    volume_db: float = -10.0


class MusicDropSpec(BaseModel):
    start_ms: int
    end_ms: int


class SfxEventSpec(BaseModel):
    category: str
    time_ms: int
    file: str | None = None
    volume_db: float = -14.0
    label: str = ""


class CameraKeyframes(BaseModel):
    startScale: float = 1.0
    endScale: float = 1.08
    startX: float = 0.0
    endX: float = 0.0
    startY: float = 0.0
    endY: float = 0.0


class StoryboardScene(BaseModel):
    scene_id: str
    beat_id: str = ""
    start_ms: int
    end_ms: int
    media_type: MediaType = "panel"
    media_path: str
    panel_id: str | None = None
    fit_mode: FitMode = "auto"
    aspect_ratio: float | None = None
    focal_point: list[float] = Field(default_factory=lambda: [0.5, 0.45])
    camera_intent: CameraIntent = "zoom_in"
    camera: CameraKeyframes = Field(default_factory=CameraKeyframes)
    transition_in: TransitionType = "cut"
    transition_duration_frames: int = 6
    audio_mode: AudioMode = "mute"
    clip_start_s: float | None = None
    clip_end_s: float | None = None
    clip_query: str | None = None
    clip_phrase_hint: str | None = None
    clip_subtitles: list[ClipSubtitleCue] = Field(default_factory=list)
    highlight_words: list[str] = Field(default_factory=list)

    @field_validator("end_ms")
    @classmethod
    def _validate_end_ms(cls, v: int, info) -> int:
        start = info.data.get("start_ms", 0)
        if v <= start:
            raise ValueError(f"end_ms ({v}) must be greater than start_ms ({start})")
        return v


class RemotionCaption(BaseModel):
    text: str
    startMs: int
    endMs: int
    timestampMs: int | None = None
    confidence: float | None = None


class StoryboardFile(BaseModel):
    project_slug: str
    comic_title: str
    title: str
    preset: PresetName = "kinetic-action"
    fps: int = 30
    width: int = 1080
    height: int = 1920
    duration_ms: int
    master_audio_path: str = "06_master_audio.wav"
    voiceover_path: str | None = "04_voiceover.wav"
    show_safe_zones: bool = False
    overlays: OverlayConfig = Field(default_factory=OverlayConfig)
    like_reminder: LikeReminderConfig = Field(default_factory=LikeReminderConfig)
    thumbnail: ThumbnailConfig | None = None
    music_tracks: list[MusicTrackSpec] = Field(default_factory=list)
    music_drops: list[MusicDropSpec] = Field(default_factory=list)
    sfx_events: list[SfxEventSpec] = Field(default_factory=list)
    scenes: list[StoryboardScene] = Field(default_factory=list)
    captions: list[RemotionCaption] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Audio asset manifest
# ---------------------------------------------------------------------------
class AudioMusicAsset(BaseModel):
    id: str
    name: str | None = None
    mood: MusicMood = "neutral"
    file: str  # relative to audio library root
    start_s: float = 0.0
    description: str = ""
    bpm: int | None = None
    duration_s: float | None = None
    tags: list[str] = Field(default_factory=list)
    license: str = "local"
    hpf_lufs: float | None = None
    lra: float | None = None
    mid_rms_db: float | None = None
    perceptual_gain_db: float | None = None
    dark_tilt_db: float | None = None
    file_mtime: float | None = None


class AudioSfxAsset(BaseModel):
    id: str
    category: str
    file: str  # relative to audio library root
    description: str = ""
    source_url: str | None = None
    duration_s: float | None = None
    tags: list[str] = Field(default_factory=list)
    license: str = "local"


class AudioManifest(BaseModel):
    version: int = 2
    music: list[AudioMusicAsset] = Field(default_factory=list)
    sfx: list[AudioSfxAsset] = Field(default_factory=list)


class VisualAuditSceneResult(BaseModel):
    scene_id: str
    spoken_text: str
    original_media_path: str
    final_media_path: str
    replaced: bool = False
    attempts: int = 1
    is_standalone_readable: float = 0.0
    is_clean_composition: float = 0.0
    semantic_match: float = 0.0
    emotional_impact: float = 0.0
    passed: bool = False
    failure_reasons: list[str] = Field(default_factory=list)
    rationale: str = ""


class VisualAuditFile(BaseModel):
    project_slug: str
    audited_at: str
    decision_model: str = "gemini-decision-2"
    selector_model: str = "gemini-3.5-flash-lite"
    thresholds: dict[str, float] = Field(default_factory=dict)
    total_scenes: int = 0
    passed_scenes: int = 0
    replaced_scenes: int = 0
    pass_rate: float = 0.0
    scenes: list[VisualAuditSceneResult] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# IO helpers
# ---------------------------------------------------------------------------
ModelT = TypeVar("ModelT", bound=BaseModel)


def load_json_model(path: Path, model_cls: type[ModelT]) -> ModelT:
    data = json.loads(path.read_text(encoding="utf-8"))
    return model_cls.model_validate(data)


def save_json_model(path: Path, model: BaseModel) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(model.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def should_skip_output(output_path: Path, model_cls: type[ModelT] | None, force: bool) -> bool:
    """Return True if output already exists (and passes schema validation if model_cls given)."""
    if force or not output_path.is_file():
        return False
    if model_cls is None:
        return output_path.stat().st_size > 0
    try:
        load_json_model(output_path, model_cls)
        return True
    except (OSError, json.JSONDecodeError, ValidationError):
        return False
