# Visual Presets, Framing, Captions & Audio Direction

## The 3 Visual Presets

All presets share a Gaussian-blurred replica backdrop (zero black bars on wide panels), mathematically centered single-word captions, and fluid `<TransitionSeries>` transitions.

### `blur-card`
- **Framing:** Keeps the panel's original aspect ratio crisp and centered over a zoomed, blurred replica backdrop (`scale 1.28`, `blur 34px`, `brightness 0.46`). Supports full-bleed `video_clip` cuts.
- **Camera & transitions:** Gentle Ken Burns (`1.00 -> 1.08`), clean cuts, `panel-pop-in`, `blur-slide-*`.
- **Best for:** `comic_vs_movie`, `origin_vs_pop`, `top3_facts`, `top3_starter_comics`, `reading_guide`.

### `fullbleed-noir`
- **Framing:** Vertical/square panels fill `1080x1920` anchored on `focal_point`. Wide panels (`aspect_ratio > 1.05`) automatically switch to `blur-card` over the blurred backdrop.
- **Atmosphere:** Optional `vignette`, subtle `grain`, and light `rain`.
- **Best for:** `hidden_story`, psychological arcs, dark origins, melancholic endings.

### `kinetic-action`
- **Framing:** High-energy full-bleed framing (with blurred-replica card fallback for wide strips).
- **Transitions:** Fast `zoom-blur-in`, `blur-slide-*`, `spin-blur-*`, `flash-impact`, and `shake`.
- **Best for:** `one_shot_summary`, `obscure_character`, `top3_moments`.

## Blurred-Replica Backdrop (Zero Black Borders)

1. Duplicate the panel at `1.28x` scale with `objectFit: "cover"` and `filter: "blur(34px) brightness(0.46) saturate(1.15)"`.
2. Render the foreground crisp (`contain` card for `blur-card` or wide panels; `cover` anchored on `focal_point` for vertical `full-bleed`).
3. `smart_crop.py` strictly clamps pan offsets inside `(canvas * (scale - 1)) / 2` so images never pull inside the canvas edge.

## Centered Single-Word Captions

- Centered horizontally at `x = 540px` (`left: 40, width: 1000`).
- **1 word at a time**, uppercase SVG `<text>` with heavy rounded black outline (`strokeWidth="28"`, `paintOrder="stroke fill"`).
- Normal words: **yellow (`#FFE800`)**. Highlighted words (`scene.highlight_words`): **red (`#FF2A2A`)**.
- Vertical positions: `kinetic-action` (`y ~ 960`), `fullbleed-noir` (`y ~ 1180`), `blur-card` (`y ~ 1300`).

## Safe Zones & Visual Quality Gate (`visual_director.py`)

- Keep key faces inside `y: 220..1520` and clear of far-right platform buttons (`x <= 900` when possible).
- Change shot, crop, or camera vector every `1.6s` to `2.8s` (zero static frames).
- When `GEMINI_API_KEY` is configured, `visual_director.py` audits every scene against:
  - `is_standalone_readable >= 0.65` (rejects lone eye/hand/texture fragments)
  - `is_clean_composition >= 0.50` (avoids speech balloons blocking faces)
  - `semantic_match >= 2.4` (`0..4`)
  - `emotional_impact >= 2.0` (`0..4`)

## Audio Engineering (`-14 LUFS`)

`scripts/audio_mixer.py` loads `./audios/` (`music/` + `sfx/` + `manifest.json`), falling back to `.agents/skills/comic-viral/assets/audio/`:

- **Target:** `-14.0 LUFS` (`± 1.0 LUFS`) and true peak `<= -1.0 dBTP`.
- **Voice:** HPF `80 Hz`, `3:1` compression, `+2.5 dB @ 4 kHz`, limiter `-3 dB`.
- **Music bed:** High-pass `120 Hz`, low-shelf tilt for bass-heavy tracks, cached perceptual gain targeting consistent `300 to 2500 Hz` presence, gentle compression when `LRA > 4.2`, `-2.5 dB @ 2.8 kHz` voice pocket, limiter `-2 dB`, and sidechain ducking under narration.
- **SFX:** Curated Mixkit SFX (`-16 dB` to `-12 dB`), alternating files within each category.

## Optional Overlays & Cover

- **Like Reminder (`like_reminder`):** Disabled by default (`enabled: false`). When enabled, displays an animated dark-glass thumbs-up pill (`paddingTop: 256`, optional `scale` in `[0.6, 1.8]`, default text `"HIT LIKE!"`) with auto-injected `hard_pop_click` SFX.
- **Cinema Clip Subtitles (`scenes[].clip_subtitles`):** Audible movie clips (`audio_mode != "mute"`) show sober streaming-style subtitles (`#F4F4F6`, translucent dark bar, `bottom: 430px`, 4-frame fade, zero bounce) clearly distinct from narration captions.
- **Automatic Cover (`thumbnail.png`):** Generated at `1080x1920` via `thumbnail_generator.py` with free `--headline`, red `--highlight`, and optional `--badge`.
