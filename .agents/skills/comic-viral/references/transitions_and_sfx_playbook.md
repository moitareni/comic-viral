# Transitions, SFX & Curated Music Playbook

## Fluid Transitions Catalog (Remotion `TransitionSeries`)

Implemented in `engine/src/components/Transitions.tsx`:

| `transition_in` | Frames | Behavior | Best For | Paired SFX |
|---|---|---|---|---|
| `cut` | 1 | Instant beat-matched cut | ~50% of sequential panels | None |
| `zoom-punch` | 5 | Outgoing zooms slightly out; incoming settles `1.08 -> 1.00` | Tight pacing emphasis | None or `hard_pop_click` |
| `blur-slide-left` / `right` / `up` / `down` (alias `whip-pan-*`) | 9 | Coupled directional slide with motion blur | Location, time, or page changes | `air_whoosh` / `cinematic_whoosh_fast` |
| `zoom-blur-in` | 10 | Outgoing punches forward + blurs; incoming emerges sharp | Entering eyes, memories, reveals | `fast_sweep` / `cinematic_drama_riser` |
| `zoom-blur-out` | 10 | Outgoing pulls back + blurs; incoming lands full frame | Wide aftermath / consequence | `windy_swoosh` |
| `spin-blur-cw` / `spin-blur-ccw` | 10 | Fluid `±16deg` vortex tilt + radial blur | Plot twists, alternate realities | `windy_swoosh` / `electric_glitch` |
| `panel-pop-in` | 8 | Incoming card springs in (`0.78 -> 1.00`) | Covers, key quotes, Top 3 cards | `hard_pop_click` / `page_turn` |
| `glitch-cut` | 6 | Brief horizontal slice/chromatic jitter | Hallucinations, time skips | `electric_glitch` / `glitch_static` |
| `flash-impact` | 6 | Crisp white flash peak + settle | Explosions, gunshots, epiphanies | `cinematic_deep_impact` / `glass_break` |
| `shake` | 5 | Damped impact tremor | Punches, slams, visceral shock | `strong_punch` / `big_cinematic_impact` |

Recommended balance across a video: **~55-65%** `cut`/`zoom-punch`, **~25-30%** fluid moves, **~10-15%** high-impact hits.

## SFX Library Map (`audios/sfx/`)

Keep SFX intentional and sparse (roughly 1 event every 4-8 seconds), sitting at `-16 dB` to `-12 dB`:

- **`whoosh/`:** `air_whoosh.mp3`, `cinematic_whoosh_fast.mp3`, `fast_sweep.mp3`, `windy_swoosh.mp3`
- **`boom/`:** `cinematic_deep_impact.mp3`, `big_cinematic_impact.mp3`, `trailer_epic_impact.mp3` (minimum 6s apart)
- **`riser/`:** `cinematic_trailer_riser.mp3`, `cinematic_drama_riser.mp3`, `glass_hit_suspense.mp3` (`1.0-2.5s` before a twist or drop)
- **`heartbeat/`:** `cinematic_heartbeat_transition.mp3`, `human_heartbeat.mp3`, `mystery_heartbeat.mp3`
- **`punch/`:** `strong_punch.mp3`, `fast_punch.mp3`, `punch_impact.mp3`
- **`glitch/`:** `electric_glitch.mp3`, `glitch_static.mp3`
- **`pop/`:** `hard_pop_click.mp3`, `long_pop.mp3`
- **`paper/`:** `page_turn.mp3`, `paper_slide.mp3`
- **`atmosphere/`:** `rain_thunder.mp3`, `light_rain.mp3`, `camera_shutter.mp3`, `glass_break.mp3`

## Curated Music Library (`audios/music/`)

All 8 tracks are royalty-free and indexed in `audios/manifest.json`:

| `id` / `name` | `mood` | `start_s` | Best For |
|---|---|---|---|
| `funny_quirk_comedy` | `groovy` | `0.0` | Lighthearted, playful, comedic stories |
| `instrumental_happy` | `groovy` | `0.0` | Upbeat, positive, fun stories |
| `jazz_noir` | `noir` | `0.0` | Investigative tension and detective stories |
| `neutral` | `neutral` | `0.0` | Neutral fallback when no strong mood dominates |
| `sneaky_snitch` | `groovy` | `0.0` | Curious, ironic, or playfully chaotic stories |
| `heartbreaking` | `melancholic` | `0.0` | Sad, melancholic, reflective, or heavy endings *(CC-BY-4.0, Kevin MacLeod)* |
| `chase` | `tension` | `0.0` | Intense action, pursuits, and high stakes *(CC-BY-4.0, Kevin MacLeod)* |
| `thriller_violin` | `tension` | `20.0` | Heavy suspense opening resolving into relief |

After adding or swapping any track in `audios/music/`, register it in `audios/manifest.json` and run:

```powershell
python .agents/skills/comic-viral/scripts/audio_mixer.py --calibrate-library
```

## Anti-Black-Frame Guarantee

1. `CameraPanel.tsx` always renders a zoomed, blurred replica backdrop (`scale(1.28)`, `blur(34px)`, `brightness(0.46)`) behind the active panel.
2. `smart_crop.py` clamps pan offsets strictly inside `(canvas * (scale - 1)) / 2` so foreground images never pull inside the canvas border.
