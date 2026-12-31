---
name: comic-viral
description: Guided workflow that turns comic book stories into post-ready 9:16 vertical videos (YouTube Shorts, Instagram Reels, TikTok, 1080x1920). Handles Internet Archive comic search and download, panel extraction and indexing, viral scripting, 6 pluggable TTS voice providers (Gemini, Edge-TTS, Kokoro-ONNX, ElevenLabs, Azure Speech, OpenAI), word-level captions, FFmpeg -14 LUFS audio mixing, and Remotion rendering into generated_videos/. Use when the user invokes /comic-viral or asks to create a comic book short video.
compatibility: Requires Python 3.12+, Node.js 18+, ffmpeg/ffprobe, yt-dlp, 7z (optional for CBR/RAR), and workspace comic-search/cli.py. Vision/audit requires GEMINI_API_KEY; TTS works free/keyless via edge or kokoro, or with API keys for gemini, elevenlabs, azure, or openai.
---

# Comic Viral

Guided end-to-end pipeline that turns verified comic book issues into `1080x1920` vertical shorts across 3 visual presets (`blur-card`, `fullbleed-noir`, `kinetic-action`), publishing finished renders to `./generated_videos/<Comic Title> - YYYY-MM-DD/v<N>/`.

All scripts live under `.agents/skills/comic-viral/scripts/`, are idempotent (skip valid existing outputs unless `--force` is passed), and validate artifacts with Pydantic v2.

## Language Rule

- **Always respond to the user in the same language they wrote in** (English, Portuguese, etc.) while keeping code, filenames, CLI flags, and project JSON clean and consistent.
- When generating narration (`03_script.json -> language`), match the user's chosen video language (primarily `en-US` or `pt-BR`).

## Interactive Guided Flow (Pause Between Checkpoints)

When this skill is loaded (e.g. via `/comic-viral`), **do NOT dump all 7 phases at once or start running scripts silently**. Guide the user step by step, share brief friendly progress updates, and pause at each checkpoint below.

### Kickoff (Immediate First Response)

Greet the user warmly and naturally (in their language, e.g. *"Let's put together a vertical comic short! A few quick picks so I can set everything up:"*) and ask these 5 compact questions before doing any heavy work:

1. **Topic / Comic:** Do you already have a comic or story angle in mind, or should I pitch 3 ideas?
2. **Video language:** English (`en-US`), Brazilian Portuguese (`pt-BR`), or another language?
3. **Voice engine (TTS):** Which one should narrate?
   - `edge`: Microsoft Edge neural voices *(free, no API key)*
   - `kokoro`: Kokoro-82M local ONNX *(free, offline, no API key)*
   - `gemini`: Google Gemini 3.8 TTS *(uses `GEMINI_API_KEY`, continuous prosody)*
   - `elevenlabs`: ElevenLabs *(uses `ELEVENLABS_API_KEY`)*
   - `azure`: Microsoft Azure AI Speech *(uses `AZURE_SPEECH_KEY` + `AZURE_SPEECH_REGION`)*
   - `openai`: OpenAI TTS API *(uses `OPENAI_API_KEY`, `gpt-4o-mini-tts`)*
   *(Check `.env` silently first, without ever printing key values, so you can note which providers are already configured vs keyless.)*
4. **Visual preset:** `blur-card` (crisp panel over blurred backdrop + movie clips), `fullbleed-noir` (dramatic full-bleed), `kinetic-action` (fast high-energy), or *let me pick based on the story*.
5. **Mid-video Like reminder:** Want an optional animated thumbs-up pill around ~45% of the video? *(Default: off.)*

**Stop and wait for the user's answers.**

### Checkpoint 1: Topic Pitch (if needed) & Comic Acquisition (Phases 1-2)

1. If the user asked for ideas, pitch **3 sharp, concrete angles** (title, 1-line hook, format, recommended preset) and wait for them to pick one.
2. Once the comic/topic is locked:
   - Create `projects/<slug>/01_dossier.json` grounded in verified comic sources (optional zero-key enrichment via `metadata_enricher.py`).
   - Run `comic_ingest.py --project <slug>` to search **Internet Archive (`archive.org`)** through `comic-search`.
   - **If `comic_ingest.py` exits with code `3` (`missing_comics`):** **stop immediately** and ask the user for the exact missing comic title(s) (`.cbz`, `.cbr`, `.pdf`, or folder of page images). Once they share the path, set `local_path` or pass `--local-dir` and resume.
3. Extract and index panels (`panel_extractor.py` -> `panel_indexer.py`), then post a short status update (number of pages/panels indexed, usable count, and next step).

### Checkpoint 2: Script Approval (Phase 3)

1. Read [references/formats_playbook.md](references/formats_playbook.md) and [references/viral_scripting.md](references/viral_scripting.md).
2. Author `projects/<slug>/03_script.json` with `language`, `tts_provider`, `voice` (optional override), and clean verbatim spoken `beats[]` (stage directions strictly in `speech_style`).
3. Verify the **Zero Assumed Lore** gate (every comic term, law, artifact, or villain explained inline in 3 to 8 words via stakes; max 2 to 3 proper names).
4. Show the user a short readable preview of the narration, chosen music mood, and voice provider, and **ask for approval or edits before generating audio**.

### Checkpoint 3: Production Run (Phases 4-6)

Give concise milestone updates as each phase completes:

- **Phase 4 (Voice & Timestamps):** `tts_generator.py` -> `align_audio.py` (for `edge` native timestamps, pass `--no-trim` on `tts_generator.py`).
- **Phase 5 (Storyboard, Clips, Visual Audit, Crop & Upscale):** build `05_storyboard.json` -> `clip_fetcher.py` -> `visual_director.py --mode audit-and-fix` -> `smart_crop.py` -> `upscale_panels.py`.
- **Phase 6 (Audio Mix):** `audio_mixer.py` -> verify `-14 ± 1 LUFS` and `<= -1.0 dBTP`.

### Checkpoint 4: Visual QA & Final Delivery (Phase 7)

1. Run `render_video.py --project <slug> --qa-only` and **inspect `projects/<slug>/qa_contact_sheet.png`** visually.
2. Fix any awkward crops, blocked faces, or caption overlaps in `05_storyboard.json` before full render.
3. Run `render_video.py --project <slug> --skip-qa`.
4. Share clickable links to the published folder in `generated_videos/<Comic Title> - YYYY-MM-DD/v<N>/` (`final_short.mp4`, `thumbnail.png`, `07_publish_pack.md`, `qa_contact_sheet.png`).

## Reference Files

Load each reference only when needed:

| File | Read When |
|---|---|
| [references/formats_playbook.md](references/formats_playbook.md) | Choosing a format template (9 formats), pacing curve, or hook formula |
| [references/viral_scripting.md](references/viral_scripting.md) | Writing `03_script.json`, hooks, Zero Assumed Lore, WPM pacing, or voice direction |
| [references/visual_and_audio_direction.md](references/visual_and_audio_direction.md) | Selecting presets, blurred-replica backdrop, centered single-word captions, safe zones, or `-14 LUFS` audio |
| [references/transitions_and_sfx_playbook.md](references/transitions_and_sfx_playbook.md) | Picking `TransitionSeries` transitions, curated tracks from `./audios/music/`, and SFX from `./audios/sfx/` |
| [references/schemas.md](references/schemas.md) | Creating or debugging `01_dossier.json` through `05_storyboard.json` |

## Command Reference (7 Phases)

Run from the workspace root. Replace `<slug>` with the project folder name under `projects/<slug>/`.

### Phase 1: Research & Canonical Dossier

Write `projects/<slug>/01_dossier.json` matching [references/schemas.md](references/schemas.md), then optionally enrich creators/year/synopsis (zero-key `ComicInfo.xml` + Wikipedia/Wikidata):

```powershell
python .agents/skills/comic-viral/scripts/metadata_enricher.py --project <slug> --write-comicinfo
```

### Phase 2: Comic Ingestion & Panel Catalog

```powershell
python .agents/skills/comic-viral/scripts/comic_ingest.py --project <slug>
# If exit code 3 (not found on Internet Archive), ask the user for the comic file/folder and re-run with --local-dir
python .agents/skills/comic-viral/scripts/panel_extractor.py --project <slug> --backend auto --inset 3
python .agents/skills/comic-viral/scripts/panel_indexer.py --project <slug> --batch-size 6
```

### Phase 3: Viral Script & Voice Direction

Author `projects/<slug>/03_script.json` with `language`, `tts_provider`, `voice`, and `beats[]`. Keep spoken words strictly in `beat.text` and delivery cues in `beat.speech_style`.

### Phase 4: Voiceover & Word Timestamps

```powershell
# List all 6 TTS providers or their default en-US / pt-BR voices
python .agents/skills/comic-viral/scripts/tts_generator.py --list-providers
python .agents/skills/comic-viral/scripts/tts_generator.py --list-voices --provider edge

# Generate narration (add --no-trim for edge to keep native WordBoundary timestamps)
python .agents/skills/comic-viral/scripts/tts_generator.py --project <slug> --provider <name> --language <en-US|pt-BR> --speed 1.08
python .agents/skills/comic-viral/scripts/align_audio.py --project <slug> --backend auto
```

### Phase 5: Storyboard, Clips, Visual Audit, Crop & Upscale

```powershell
python .agents/skills/comic-viral/scripts/clip_fetcher.py --project <slug>
python .agents/skills/comic-viral/scripts/visual_director.py --project <slug> --mode audit-and-fix
python .agents/skills/comic-viral/scripts/smart_crop.py --project <slug>
python .agents/skills/comic-viral/scripts/upscale_panels.py --project <slug> --backend auto
```

### Phase 6: Audio Mix (`-14 LUFS`)

```powershell
python .agents/skills/comic-viral/scripts/audio_mixer.py --project <slug>
```

### Phase 7: Visual QA & Final Render

```powershell
python .agents/skills/comic-viral/scripts/render_video.py --project <slug> --qa-only
# Inspect projects/<slug>/qa_contact_sheet.png, adjust 05_storyboard.json if needed, then:
python .agents/skills/comic-viral/scripts/render_video.py --project <slug> --skip-qa
```

## Gotchas

- **Missing comics on Internet Archive:** `comic-search` only searches `archive.org`. When `comic_ingest.py` exits with code `3`, ask the user by exact title to provide a `.cbz`/`.cbr`/`.pdf` or image folder.
- **TTS verbatim rule:** Inline cues like `[whispering]` or `(dramatic)` in `beat.text` are read aloud by most engines. Put acting cues exclusively in `beat.speech_style`.
- **Edge-TTS native timestamps:** Pass `--no-trim` when running `tts_generator.py --provider edge` so `align_audio.py` can reuse native `WordBoundary` timings without drift.
- **Gemini v1beta:** Gemini 3.8 TTS and `gemini-transcribe-1` automatically opt into `api_version="v1beta"`.
- **Windows Remotion paths:** Keep all media paths in JSON artifacts relative to `projects/<slug>/` using forward slashes.
- **Safe `.env` handling:** Never print, log, or overwrite API key values. `scripts/common/config.py` supports both `KEY=VALUE` and `key: value`.
- **Like reminder:** Disabled by default (`like_reminder.enabled: false`). When enabled in `05_storyboard.json`, `audio_mixer.py` auto-injects the synced `hard_pop_click` SFX.
