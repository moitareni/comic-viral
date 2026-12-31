# `comic-viral` Skill: Setup & Operational Guide

Modular 7-phase pipeline + guided Agent Skill for producing vertical comic Shorts/Reels/TikTok videos (`1080x1920`) using `comic-search` (Internet Archive), panel extraction, 6 pluggable TTS engines, FFmpeg DSP (`-14 LUFS`), and Remotion (3 visual presets).

## 1. System Requirements

- **Python** `3.12+`
- **Node.js** `18+` and `npm`
- **FFmpeg / ffprobe** on `PATH`
- **yt-dlp** on `PATH` (optional, for movie clips in `clip_fetcher.py`)
- **7-Zip** (`7z`) on `PATH` (optional, for `.cbr`/`.rar` extraction)
- **eSpeak NG** (optional, only for local `kokoro` phonemization)

## 2. Environment Variables (`.env`)

Copy `.env.example` to the workspace root (`.env`) or `.agents/skills/comic-viral/.env`. Leave unused providers blank:

```env
GEMINI_API_KEY=your_google_ai_studio_api_key
ELEVENLABS_API_KEY=optional
OPENAI_API_KEY=optional
AZURE_SPEECH_KEY=optional
AZURE_SPEECH_REGION=optional
KOKORO_MODEL_PATH=
KOKORO_VOICES_PATH=
YOUTUBE_API_KEY=optional
HF_TOKEN=optional
```

## 3. Installing Dependencies

```powershell
# Core pipeline dependencies
python -m pip install -r .agents/skills/comic-viral/requirements.txt

# Optional keyless TTS engines (install only what you use)
python -m pip install edge-tts
python -m pip install kokoro-onnx soundfile

# Remotion engine
Push-Location .agents/skills/comic-viral/engine
npm install
npm run build
Pop-Location
```

For `kokoro`, download `kokoro-v1.0.onnx` and `voices-v1.0.bin` from `https://github.com/thewh1teagle/kokoro-onnx/releases` into `~/.cache/comic-viral/kokoro/` (or point `KOKORO_MODEL_PATH` / `KOKORO_VOICES_PATH` to them).

## 4. TTS Providers (6 Options)

| Provider | Cost / Key | Languages | Notes |
| :--- | :--- | :--- | :--- |
| `edge` | Free (no key) | `en-US`, `pt-BR`, + | Neural voices + native word timestamps (use `--no-trim`) |
| `kokoro` | Free (local ONNX) | `en-US`, `en-GB`, `pt-BR` | Runs 100% offline |
| `gemini` | `GEMINI_API_KEY` | `en-US`, `pt-BR`, + | Continuous multi-beat prosody + `speech_style` |
| `elevenlabs` | `ELEVENLABS_API_KEY` | Multilingual v2 | Expressive REST voices (uses `httpx`) |
| `azure` | `AZURE_SPEECH_KEY` + `REGION` | `en-US`, `pt-BR`, + | SSML REST voices (uses `httpx`) |
| `openai` | `OPENAI_API_KEY` | Multilingual | `gpt-4o-mini-tts` with `instructions` (uses `httpx`) |

List all providers and default voices:

```powershell
python .agents/skills/comic-viral/scripts/tts_generator.py --list-providers
python .agents/skills/comic-viral/scripts/tts_generator.py --list-voices
```

## 5. Audio Library (`audios/`)

The workspace ships with **8 royalty-free music tracks** (`audios/music/`), **26 Mixkit SFX** (`audios/sfx/`), and cached perceptual normalization profiles in `audios/manifest.json`. After adding a new track, run:

```powershell
python .agents/skills/comic-viral/scripts/audio_mixer.py --calibrate-library
```

## 6. Workspace Integration

- **Comic Search:** `comic_ingest.py` queries Internet Archive (`archive.org`) via `comic-search`. When an issue is not found, it exits with code `3` and names the exact comic for the user to supply locally.
- **Metadata Enrichment:** `metadata_enricher.py` reads offline `ComicInfo.xml` and queries Wikipedia/Wikidata (`en` -> `pt`, zero API keys).
- **Movie Clips:** `clip_fetcher.py` uses free `yt-dlp` (`ytsearch`, VTT captions, `--download-sections`) and optionally adds sober streaming-style subtitles.
- **Published Videos:** `render_video.py` writes `final_short.mp4`, `thumbnail.png`, `07_publish_pack.md`, and `qa_contact_sheet.png` to `generated_videos/<Comic Title> - YYYY-MM-DD/v<N>/`.
