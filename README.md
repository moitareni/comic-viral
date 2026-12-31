<div align="center">

# Comic Viral

Turn comic book stories into vertical `9:16` videos ready for Shorts, Reels, and TikTok, complete with narration, timed captions, music, sound effects, and a cover image.

[What Is It?](#what-is-comic-viral) • [Presets](#visual-presets) • [Plug-and-Play Setup](#plug-and-play-setup) • [Manual Setup](#manual-setup) • [Pipeline](#production-pipeline) • [Architecture](#architecture-overview) • [FAQ](#faq)

</div>

---

## Examples

Here's what the output looks like in practice:

| `blur-card` | `fullbleed-noir` | `kinetic-action` |
| :---: | :---: | :---: |
| ![blur-card preset preview](docs/showcase/preset-blur-card.jpg) | ![fullbleed-noir preset preview](docs/showcase/preset-fullbleed-noir.jpg) | ![kinetic-action preset preview](docs/showcase/preset-kinetic-action.jpg) |

| Motion preview (`blur-card` + clip) | Motion preview (`fullbleed-noir`) |
| :---: | :---: |
| ![blur-card demo](docs/showcase/demo-blur-card.gif)<br>[Watch MP4 with audio](docs/showcase/demo-blur-card.mp4) | ![noir demo](docs/showcase/demo-noir.gif)<br>[Watch MP4 with audio](docs/showcase/demo-noir.mp4) |

---

## What Is Comic Viral?

Comic Viral is a guided workflow that takes a comic book issue and turns it into a short vertical video (`1080×1920`).

You pick the story, language, voice, and visual style. The tool handles the rest: finding the comic (or asking you for the file if it isn't available online), slicing out the panels, writing the narration, recording the voiceover, syncing captions one word at a time, mixing background music and sound effects, and rendering the final `.mp4` plus a vertical cover image.

Everything runs on your own machine, and you can choose between free local/online voices or paid cloud voices.

---

## Visual Presets

Every preset keeps wide comic panels sharp over a blurred copy of the same image so you never get black bars, adds centered one-word-at-a-time captions (yellow by default, red for emphasis), and uses smooth transitions between cuts.

| Preset | Look & Feel | Good For |
| :--- | :--- | :--- |
| **`blur-card`** | Full panel kept inside a clean card over a blurred background, mixed with short movie clips when needed. | Comic vs. movie, Top 3 lists, reading guides, trivia |
| **`fullbleed-noir`** | Panels fill the screen edge-to-edge (wide panels still switch to card mode). Subtle vignette and optional rain. | Dark stories, psychological drama, emotional endings |
| **`kinetic-action`** | Fast full-screen pacing that follows the direction of punches, chases, and reveals. | Action recaps, "What If?" arcs, epic moments |

---

## Plug-and-Play Setup

If you use an AI coding agent that supports `.agents/skills/` (Antigravity, Cursor, Codex, GitHub Copilot, etc.), you don't need to configure everything by hand. Paste this into your chat:

```text
Set up this Comic Viral workspace for me:
1. Check if Python 3.12+, Node.js 18+, and FFmpeg are available on PATH.
2. Install comic-search, the skill's Python requirements, and the Remotion engine packages (npm install && npm run build).
3. Help me create a .env file (leave optional providers blank).
4. Run the test suites to confirm everything works.
```

Once setup is done, load the guided skill:

```text
/comic-viral
```

It will greet you in your language and walk you through five quick choices (story idea, narration language, voice engine, visual preset, and whether you want a mid-video Like reminder). It pauses at each checkpoint so you can approve the script, supply a local comic file if Internet Archive doesn't have it, and review frames before the final render.

---

## Manual Setup

### 1. Prerequisites

| Tool | Why it's needed |
| :--- | :--- |
| **Python `3.12+`** | Runs the pipeline, `comic-search`, voice generation, and audio prep |
| **Node.js `18+` & `npm`** | Renders the vertical video with Remotion |
| **FFmpeg / ffprobe** | Mixes audio, balances track loudness, and decodes voice files |
| **7-Zip (`7z`)** *(optional)* | Needed only if you pass `.cbr` / `.rar` comic files |
| **yt-dlp** *(optional)* | Needed only if you mix in movie clips |
| **eSpeak NG** *(optional)* | Needed only if you use the local `kokoro` voice engine |

### 2. Install dependencies

```powershell
# comic-search (Internet Archive fetcher + test tools)
python -m pip install -e "./comic-search[pdf,dev]"

# Core pipeline dependencies
python -m pip install -r .agents/skills/comic-viral/requirements.txt

# Optional keyless voice engines (install only what you plan to use)
python -m pip install edge-tts
python -m pip install kokoro-onnx soundfile

# Remotion video engine
Push-Location .agents/skills/comic-viral/engine
npm install
npm run build
Pop-Location
```

> If you pick `kokoro`, download `kokoro-v1.0.onnx` and `voices-v1.0.bin` from [kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases) into `~/.cache/comic-viral/kokoro/` (or point `KOKORO_MODEL_PATH` and `KOKORO_VOICES_PATH` to them).

### 3. Credentials (`.env`)

Copy [`.env.example`](.agents/skills/comic-viral/.env.example) to `.env` at the project root and fill in only what you use:

```env
# Needed for panel indexing, visual audit, Gemini TTS & Gemini transcription
GEMINI_API_KEY=

# Optional voice providers (edge and kokoro need no key)
ELEVENLABS_API_KEY=
OPENAI_API_KEY=
AZURE_SPEECH_KEY=
AZURE_SPEECH_REGION=

# Optional local Kokoro file overrides
KOKORO_MODEL_PATH=
KOKORO_VOICES_PATH=

# Optional extras
YOUTUBE_API_KEY=
HF_TOKEN=
```

### 4. Running individual phases manually

Every script works on its own and skips outputs that are already valid (add `--force` to rerun a step):

```powershell
# See all 6 voice providers and their default en-US / pt-BR voices
python .agents/skills/comic-viral/scripts/tts_generator.py --list-providers
python .agents/skills/comic-viral/scripts/tts_generator.py --list-voices

# Search or download from Internet Archive directly
python comic-search/cli.py search "Planetary" --limit 5
python comic-search/cli.py download "https://archive.org/details/<identifier>"

# Generate narration (add --no-trim with edge to keep native word timestamps)
python .agents/skills/comic-viral/scripts/tts_generator.py --project <slug> --provider edge --language en-US --no-trim
python .agents/skills/comic-viral/scripts/align_audio.py --project <slug> --backend auto

# Recalibrate music volume after adding a new track to audios/music/
python .agents/skills/comic-viral/scripts/audio_mixer.py --calibrate-library

# Remix audio only
python .agents/skills/comic-viral/scripts/audio_mixer.py --project <slug> --force

# Generate safe-zone preview sheet, then render & publish
python .agents/skills/comic-viral/scripts/render_video.py --project <slug> --qa-only
python .agents/skills/comic-viral/scripts/render_video.py --project <slug> --skip-qa
```

---

## Production Pipeline

Each video keeps its own working folder under `projects/<slug>/` so you can stop, tweak a file, and pick right back up:

![Comic Viral 7-phase production pipeline](docs/diagrams/pipeline-7-phases.svg)

| Phase | Main Script(s) | Output | What Happens |
| :---: | :--- | :--- | :--- |
| **1** | `metadata_enricher.py` | `01_dossier.json` | Collects verified story notes, issue numbers, and optional Wikipedia/ComicInfo metadata. |
| **2** | `comic_ingest.py`, `panel_extractor.py`, `panel_indexer.py` | `panels/`, `02_panels_catalog.json` | Fetches the comic from Internet Archive (or asks you for a local file), extracts panels in reading order, and tags them. |
| **3** | Script authoring | `03_script.json` | Writes a short, self-contained hook and narration keeping acting cues out of the spoken text. |
| **4** | `tts_generator.py`, `align_audio.py` | `04_voiceover.wav`, `04_word_timestamps.json` | Records the voice using your chosen provider (`edge`, `kokoro`, `gemini`, `elevenlabs`, `azure`, or `openai`) and aligns every word. |
| **5** | `clip_fetcher.py`, `visual_director.py`, `smart_crop.py`, `upscale_panels.py` | `05_storyboard.json`, `05_visual_audit.json` | Pairs lines with clear panels (or clips), checks framing so faces aren't cut off, and upscales only used panels. |
| **6** | `audio_mixer.py` | `06_master_audio.wav` | Mixes voice, ducked music, and sparse SFX to `-14 LUFS` (`<= -1.0 dBTP`). |
| **7** | `render_video.py`, `thumbnail_generator.py` | `final_short.mp4`, `thumbnail.png`, `07_publish_pack.md` | Checks safe zones on a contact sheet, renders the video, builds a cover image, and copies everything to `generated_videos/`. |

---

## Architecture Overview

![Comic Viral architecture overview](docs/diagrams/architecture-overview.svg)

### Automatic Perceptual Audio Normalization

Some background tracks are quiet and bass-heavy while others are bright and punchy. Plain volume matching leaves the darker ones sounding buried under speech. `audio_mixer.py` measures each track locally with FFmpeg (focusing on the `300 to 2500 Hz` range where music stays audible on phone speakers), applies a gentle low-shelf trim when needed, and saves the numbers in `audios/manifest.json` so every track blends at a steady level behind the narration.

![Perceptual audio normalization chain](docs/diagrams/audio-dsp-chain.svg)

### The `comic-search` Engine

`comic-search` only queries **Internet Archive (`archive.org`)** for reliability. It keeps a short SQLite cache for repeat lookups, uses HTTP/2 with retries and courtesy rate limits, checks MD5 hashes on downloads, and blocks unsafe archive paths when extracting `.cbz`/`.zip` files.

When a comic isn't available on Internet Archive, `comic_ingest.py` exits with code `3` and tells you the exact title to drop in locally (`.cbz`, `.cbr`, `.pdf`, or a folder of images) so the pipeline can continue smoothly.

See [`comic-search/README.md`](comic-search/README.md) for architecture diagrams and Python SDK usage.

---

## Repository Structure

```text
comic-viral/
├── .agents/
│   └── skills/
│       └── comic-viral/             # Guided Agent Skill & pipeline
│           ├── SKILL.md             # Interactive flow & checkpoint prompts
│           ├── README.md            # Skill setup reference
│           ├── references/          # Format, scripting, audio, and schema guides
│           ├── scripts/             # Pipeline CLIs + tts/ (6 voice providers)
│           ├── engine/              # Remotion 9:16 renderer (3 presets + Zod)
│           ├── assets/audio/        # Minimal fallback audio assets
│           └── tests/               # Offline unit & schema-parity tests
├── comic-search/                    # Internet Archive search & download engine
│   ├── cli.py                       # CLI entry point
│   ├── comic_search/                # Domain, application, infra, interfaces
│   ├── downloads/                   # Downloaded archives (gitignored)
│   └── tests/                       # Offline unit tests
├── audios/                          # Curated royalty-free library
│   ├── music/                       # 8 tracks + per-track READMEs
│   ├── sfx/                         # 26 Mixkit SFX across 9 categories
│   └── manifest.json                # Track index & cached loudness profiles
├── docs/
│   ├── diagrams/                    # Architecture, pipeline, and DSP SVGs
│   └── showcase/                    # Lightweight preview images, GIFs & MP4s
├── projects/                        # Per-video working state (gitignored)
├── generated_videos/                # Final outputs: <Comic> - YYYY-MM-DD/v<N>/
├── .env                             # Local API keys (gitignored)
├── .gitignore
└── LICENSE                          # MIT License
```

---

## FAQ

- **What happens if Internet Archive doesn't have the comic I want?**
  The workflow stops, tells you the exact title that wasn't found, and waits for you to point it to a local `.cbz`, `.cbr`, `.pdf`, or folder of page images. Once provided, it picks right back up.

- **Which voice option should I pick if I don't want to pay or create API keys?**
  Go with `edge` (free online neural voices with built-in word timestamps) or `kokoro` (runs 100% locally offline after a one-time model download).

- **How do I add my own background music?**
  Drop the MP3 inside a new subfolder under `audios/music/`, add an entry to `audios/manifest.json` (with `start_s` if you want to skip an intro), and run:
  ```powershell
  python .agents/skills/comic-viral/scripts/audio_mixer.py --calibrate-library
  ```

- **I get an error extracting `.cbr` or `.rar` files.**
  Install `7-Zip` and make sure `7z` is on your `PATH` (or set `SEVEN_ZIP_BIN` to the full path of `7z.exe`).

- **Will re-rendering overwrite my previous video?**
  No. `render_video.py` saves each render in `generated_videos/<Comic Title> - YYYY-MM-DD/v1/`, `v2/`, `v3/`, and so on.

- **Can I copy the skill folder into another workspace?**
  Yes. `.agents/skills/comic-viral/` auto-detects its workspace root (or reads `COMIC_VIRAL_WORKSPACE_ROOT` if you set it).

---

## License

The source code and documentation in this repository are licensed under the [MIT License](LICENSE).

Third-party assets and dependencies keep their own licenses:
- **Bundled audio (`audios/`):** Music tracks by Kevin MacLeod (`Chase`, `Heartbreaking`, `Sneaky Snitch`) are licensed under CC-BY-4.0 (incompetech.com). Sound effects in `audios/sfx/` follow the Mixkit Free License. Other tracks in `audios/music/` retain their original royalty-free licenses. See `audios/manifest.json` and each folder's `README.md`.
- **Showcase media (`docs/showcase/`):** Comic book panels and movie clips appearing in demo previews remain the property of their respective copyright holders and are shown only to demonstrate the tool's output format.
- **Remotion:** Used for rendering under `.agents/skills/comic-viral/engine/`. Remotion is free for individuals and small teams; check Remotion's license if you use it in a larger commercial organization.
