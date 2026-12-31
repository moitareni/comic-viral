# JSON Artifact Schemas (`comic-viral`)

Every video project lives under `projects/<video_slug>/`. All Python scripts validate artifacts using Pydantic v2 (`scripts/common/schemas.py`), and the Remotion engine mirrors `05_storyboard.json` in Zod (`engine/src/schema.ts`).

Conventions:
- File paths inside JSON artifacts are **relative to `projects/<video_slug>/`** using POSIX forward slashes.
- All timestamps in `04_word_timestamps.json` and `05_storyboard.json` are integer milliseconds (`*_ms`).
- Focal points are normalized `[x, y]` floats in `[0.0, 1.0]`.
- Allowed visual presets: `"blur-card"`, `"fullbleed-noir"`, `"kinetic-action"`.
- Allowed TTS providers: `"gemini"`, `"edge"`, `"kokoro"`, `"elevenlabs"`, `"azure"`, `"openai"`.

## `01_dossier.json`

```json
{
  "project_slug": "spiderman-example",
  "comic_title": "Amazing Spider-Man",
  "topic": "Short arc breakdown",
  "synopsis": "Verified canonical summary.",
  "format_id": "hidden_story",
  "preset": "fullbleed-noir",
  "chronology": [
    {
      "step": 1,
      "event": "Canonical event description.",
      "citation": "Amazing Spider-Man #1, p. 4"
    }
  ],
  "issues": [
    {
      "issue_id": "asm_01",
      "title": "Amazing Spider-Man #1",
      "query": "Amazing Spider-Man",
      "source_url": null,
      "chapters": null,
      "local_path": null,
      "year": "1963",
      "publisher": "Marvel Comics",
      "writers": ["Stan Lee"],
      "artists": ["Steve Ditko"],
      "synopsis": "Optional summary enriched via ComicInfo.xml or Wikipedia/Wikidata.",
      "metadata_source": "wikipedia:en+wikidata"
    }
  ],
  "quotes": [
    {
      "text": "Exact verified quote.",
      "speaker": "Peter Parker",
      "citation": "Amazing Spider-Man #1, p. 5"
    }
  ],
  "custom_vocabulary": ["Spider-Man", "Peter Parker"],
  "sources": [
    {
      "label": "Internet Archive item",
      "url": "https://archive.org/details/..."
    }
  ]
}
```

## `02_panels_catalog.json`

```json
{
  "project_slug": "spiderman-example",
  "indexed_at": "2026-12-30T14:35:00Z",
  "indexer_model": "gemini-3.5-flash-lite",
  "panels": [
    {
      "panel_id": "asm_01_p001_00",
      "issue_id": "asm_01",
      "page": 1,
      "panel_index": 0,
      "image_path": "panels/asm_01_p001_00.jpg",
      "width": 820,
      "height": 640,
      "aspect_ratio": 1.281,
      "bbox": [12, 18, 826, 646],
      "description": "Close-up of hero looking shocked in rainy alley.",
      "characters": ["Spider-Man"],
      "emotion": "tension",
      "energy": "high",
      "focal_point": [0.48, 0.36],
      "is_splash": false,
      "intrusive_balloon": false,
      "tags": ["close-up", "rain", "shock"],
      "visual_subjects": ["Spider-Man in rain"],
      "standalone_clarity": 4,
      "is_abstract_fragment": false
    }
  ]
}
```

## `03_script.json`

```json
{
  "project_slug": "spiderman-example",
  "comic_title": "Amazing Spider-Man",
  "title": "The Detail Everyone Missed in This Classic Issue",
  "format_id": "hidden_story",
  "preset": "kinetic-action",
  "language": "en-US",
  "tts_provider": "edge",
  "tts_model": null,
  "voice": null,
  "target_duration_s": 55,
  "estimated_wpm": 185,
  "beats": [
    {
      "beat_id": "b01",
      "section": "hook",
      "text": "In the first three pages of this issue, everything had already gone completely wrong.",
      "speech_style": "brisk, tense, and intriguing opening",
      "speaker": "Narrator",
      "dramatic_pause_ms": 0,
      "music_mood": "tension",
      "music_drop_before": false,
      "sfx_cue": "cinematic_deep_impact",
      "media_hint": "Opening splash or reaction close-up",
      "clip_request": null
    }
  ]
}
```

## `04_word_timestamps.json`

```json
{
  "audio_path": "04_voiceover.wav",
  "duration_ms": 5020,
  "sample_rate": 24000,
  "backend": "gemini-transcribe-1",
  "custom_vocabulary_used": ["Spider-Man", "Peter Parker"],
  "beats": [
    { "beat_id": "b01", "start_ms": 0, "end_ms": 2400, "text": "In the first..." }
  ],
  "words": [
    { "word": "In", "start_ms": 0, "end_ms": 180, "beat_id": "b01", "confidence": 0.99 }
  ]
}
```

## `05_storyboard.json`

```json
{
  "project_slug": "spiderman-example",
  "comic_title": "Amazing Spider-Man",
  "title": "The Detail Everyone Missed in This Classic Issue",
  "preset": "kinetic-action",
  "fps": 30,
  "width": 1080,
  "height": 1920,
  "duration_ms": 5000,
  "master_audio_path": "06_master_audio.wav",
  "voiceover_path": "04_voiceover.wav",
  "show_safe_zones": false,
  "overlays": { "vignette": true, "grain": false, "rain": false },
  "like_reminder": {
    "enabled": false,
    "time_ms": null,
    "duration_ms": 2400,
    "text": "HIT LIKE!",
    "scale": 1.0,
    "sfx_enabled": true,
    "sfx_volume_db": -12.0
  },
  "thumbnail": {
    "headline": "NO MERCY AT ALL",
    "highlight_word": "MERCY",
    "badge": "CLASSIC ERA",
    "scene_id": null
  },
  "music_tracks": [
    {
      "mood": "tension",
      "start_ms": 0,
      "end_ms": 5000,
      "track_name": "chase",
      "start_s": null,
      "file": null,
      "volume_db": -11.0
    }
  ],
  "music_drops": [{ "start_ms": 3400, "end_ms": 3700 }],
  "sfx_events": [
    { "category": "boom", "time_ms": 0, "file": null, "volume_db": -14.0, "label": "hook_impact" }
  ],
  "scenes": [
    {
      "scene_id": "s01",
      "beat_id": "b01",
      "start_ms": 0,
      "end_ms": 1700,
      "media_type": "panel",
      "media_path": "panels/asm_01_p001_00.jpg",
      "panel_id": "asm_01_p001_00",
      "fit_mode": "auto",
      "focal_point": [0.48, 0.36],
      "camera_intent": "zoom_in",
      "camera": { "startScale": 1.0, "endScale": 1.12, "startX": 0.0, "endX": 0.0, "startY": 0.0, "endY": -16.0 },
      "transition_in": "zoom-punch",
      "transition_duration_frames": 6,
      "audio_mode": "mute",
      "clip_start_s": null,
      "clip_end_s": null,
      "clip_query": null,
      "clip_phrase_hint": null,
      "clip_subtitles": [],
      "highlight_words": ["wrong", "pages"]
    }
  ],
  "captions": [
    { "text": "In", "startMs": 0, "endMs": 220, "timestampMs": 110, "confidence": 1.0 }
  ]
}
```

## Auxiliary Artifacts

- `05_visual_audit.json`: per-scene `gemini-decision-2` scores and replacement history.
- `raw_comics/<issue_id>/ingest_manifest.json`: ingestion metadata and normalized page list.
- `panels_raw.json`: raw panel bounding boxes written by `panel_extractor.py`.
- `audio/beats_timing.json`: per-beat start/end offsets after silence trimming.
- `audio/provider_word_timestamps.json`: native word timestamps from providers like `edge` (saved when `--no-trim` is used).
- `qa_contact_sheet.png`: safe-zone inspection grid rendered via `remotion still`.
- `07_publish_pack.md`: suggested title, description, hashtags, and cover frame timestamp.
