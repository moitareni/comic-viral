# Curated Music Library (`audios/music/`)

Each subfolder contains an MP3 track and a short `README.md` describing its mood and optional intro offset (`start_s`).

| ID | Folder | Mood | Start (`start_s`) | Best For |
|---|---|---|---|---|
| `funny_quirk_comedy` | `Funny Quirk Comedy` | `groovy` | `0.0s` | Lighthearted, playful, and comedic stories. |
| `instrumental_happy` | `Instrumental Happy` | `groovy` | `0.0s` | Upbeat, positive, and fun stories. |
| `jazz_noir` | `Jazz Noir` | `noir` | `0.0s` | Investigative tension and detective stories. |
| `neutral` | `Neutral` | `neutral` | `0.0s` | Neutral fallback when no strong mood dominates. |
| `sneaky_snitch` | `Sneaky Snitch (Kevin MacLeod)` | `groovy` | `0.0s` | Curious, ironic, or playfully chaotic moments. |
| `heartbreaking` | `Heartbreaking` | `melancholic` | `0.0s` | Sad, melancholic, painful, reflective, or heavy endings. |
| `chase` | `Chase` | `tension` | `0.0s` | Intense action, pursuits, and high-stakes sequences. |
| `thriller_violin` | `Thriller Violin` | `tension` | `20.0s` | High suspense opening that resolves into relief. Starts at 20s. |

After adding or replacing a track, register it in `audios/manifest.json` and run:

```powershell
python .agents/skills/comic-viral/scripts/audio_mixer.py --calibrate-library
```
