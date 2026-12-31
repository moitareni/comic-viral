# Formats Playbook (9 Viral Comic Short Formats)

## Selection Matrix

| `format_id` | Format | Target Duration | Best Preset | Primary Retention Engine |
|---|---|---|---|---|
| `hidden_story` | Revealing hidden story | 55s to 85s | `fullbleed-noir` | Psychological twist |
| `one_shot_summary` | One-shot / short arc recap | 65s to 110s | `kinetic-action` | 3-act escalation |
| `origin_vs_pop` | True origin vs pop myth | 50s to 80s | `blur-card` | Contrast against movie myth |
| `obscure_character` | Obscure hero or team | 50s to 75s | `kinetic-action` | Curiosity + absurdity |
| `top3_moments` | Top 3 moments | 55s to 90s | `kinetic-action` | Escalating countdown |
| `top3_facts` | Top 3 canon facts | 45s to 70s | `blur-card` | Fast surprise loop |
| `top3_starter_comics` | Top 3 comics to start with | 50s to 75s | `blur-card` | Clear utility / saves |
| `reading_guide` | Reading guide | 60s to 95s | `blur-card` | Relief from continuity |
| `comic_vs_movie` | Comic vs movie adaptation | 45s to 80s | `blur-card` | Mirrored contrast + clips |

## 1. Revealing Hidden Story (`hidden_story`)
- **Structure**: *In media res* (0-4s) -> context (4-22s) -> key detail (22-45s) -> twist (45-65s) -> moral dilemma or iconic line (final 5s).
- **Hook pattern**: `"[Villain/Hero] discovered [Character]'s biggest secret, and chose to stay silent."`
- **Visual cue**: Open on a reaction face; save the reveal splash page for the twist right after `music_drop_before: true`.

## 2. One-Shot / Short Arc Summary (`one_shot_summary`)
- **Structure**: Shock premise (3s) -> Act 1 trigger (15%) -> re-hook -> Act 2 escalation (45%) -> re-hook -> Act 3 climax (25%) -> punchline (15%).
- **Hook pattern**: `"In [Issue #N], [Character] broke the one rule that kept their world together."`
- **Visual cue**: Split wide action panels into wide -> close-up crops to keep motion dynamic.

## 3. True Origin vs Pop Myth (`origin_vs_pop`)
- **Structure**: Common myth (0-5s) -> original issue reveal (5-18s) -> 2-3 escalating differences -> modern evolution -> polarizing question.
- **Hook pattern**: `"Everything the movies told you about [Hero]'s origin skipped the darkest part."`
- **Visual cue**: Use `blur-card` so older horizontal/unusual aspect panels stay intact.

## 4. Obscure Character or Team (`obscure_character`)
- **Structure**: Mystery hook (0-4s) -> 1-line intro -> proof #1 -> re-hook -> proof #2 -> current canon status.
- **Hook pattern**: `"This is the strangest character [Publisher] quietly swept under the rug."`
- **Visual cue**: Fast cadence (1.8-2.2s per cut) with `kinetic-action` zooms.

## 5. Top 3 Moments (`top3_moments`)
- **Structure**: Topic promise (3s) -> #3 (15s) -> #2 (18s) -> mandatory micro-hook (*"Nothing comes close to number one..."*) -> #1 (25s) -> ranking question.
- **Visual cue**: Use `whip-pan` + `air_whoosh` between entries; save `flash-impact` + `shake` for #1.

## 6. Top 3 Canon Facts (`top3_facts`)
- **Structure**: Direct promise -> #3 quick/fun -> #2 surprising -> micro-hook -> #1 shocking canon fact -> loop or question.
- **Visual cue**: Back every fact with a literal panel proof and cite the issue in `07_publish_pack.md`.

## 7. Top 3 Comics to Start With (`top3_starter_comics`)
- **Structure**: Choice paralysis hook (0-4s) -> #1 accessible modern entry -> #2 must-read classic -> #3 addictive standalone -> save CTA.
- **Visual cue**: Show clean covers/opening splashes in `blur-card`.

## 8. Reading Guide (`reading_guide`)
- **Structure**: Acknowledge continuity overload (0-5s) -> simple rule -> Step 1: foundation -> Step 2: defining era -> Step 3: modern jumping-on point -> save CTA.
- **Visual cue**: Calm pacing (2.2-3.0s per cut) with crisp `blur-card` framing.

## 9. Comic vs Movie (`comic_vs_movie`)
- **Structure**: Contrast hook (0-4s) -> 3-4 mirrored pairs (*"In the movie: X"* -> *"In the comic: Y"*) mixing short movie clips with exact comic panels -> polarizing closing question.
- **Visual cue**: Use `blur-card` for comic panels and full-bleed `video_clip` for movie cuts. Set `audio_mode: "solo"` when an iconic line plays so narration pauses and music ducks cleanly.
- **Context rule**: Briefly anchor both the movie premise and the comic counterpart in plain words (3-8 words inline). Never assume viewers remember law, treaty, or event names from either version.

## Adding a Custom Format
1. Add a new `format_id` slug and short outline here.
2. Reference that `format_id` in `01_dossier.json` and `03_script.json`.
3. Keep all universal rules from `viral_scripting.md` and `visual_and_audio_direction.md` intact.
