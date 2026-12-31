# Viral Scripting & Voice Direction

## The 3-Pillar Hook (Short, Impactful, Self-Contained)

A viewer scrolling the feed knows **nothing** about the comic beforehand. Every opening hook must satisfy all three rules in `< 3.5s` (1 short sentence, up to ~18 words):

1. **Short**: One punchy sentence. Zero greetings or filler.
2. **Impactful**: Immediate physical, moral, or emotional tension.
3. **Self-contained context**: Anyone who has never read the issue instantly knows who, what happened, and why it matters.

- **BAD (missing context):** *"He didn't climb out of that grave because he was strong."*
- **GOOD (self-contained):** *"A hunter buried Spider-Man alive for two weeks. What broke him underground wasn't running out of air."*

## Zero Assumed Lore (Invisible Micro-Exposition)

Assume the viewer has **never read the comic** and barely remembers the movies. Unexplained jargon, laws, artifacts, or villains cause instant confusion and swipes.

- **Explain through stakes in 3 to 8 inline words** instead of stopping for a textbook definition:
  - **BAD (assumed lore):** *"The government passes the Registration Act and Iron Man hunts Captain America."*
  - **BAD (textbook lecture):** *"The Superhuman Registration Act was federal legislation passed after..."*
  - **GOOD (inline stakes):** *"The government passes the Registration Act, forcing every hero to unmask and answer to the state. Refuse, and you're a fugitive."*
- **Quick swaps:**
  - *"Nitro explodes in Stamford."* -> *"A villain who works like a human bomb blows up an entire school."*
  - *"The symbiote takes over."* -> *"That living black alien suit starts rewriting his mind."*
- **Name budget (max 2-3 proper names):** Name only the 2-3 core characters. Refer to minor characters, teams, and places by their dramatic role (*"a rookie team"*, *"an explosive villain"*, *"the government"*).
- **Cause-and-effect bridges:** Every beat flows from something already anchored (*because X -> Y happens -> forcing Z*).
- **Pre-TTS audit:** Read `03_script.json` aloud pretending to know zero comic lore. Flag every proper noun, law, artifact, or event missing a 3-8 word anchor.

## Emotional Depth Over Plot Summary

Pick **one emotional thesis** (claustrophobia, guilt, loneliness, quiet heroism, betrayal) and devote at least 40% of the script to the character's internal pressure, not just *"and then X happened"*.

## Speaking Rate & Pacing

- **Action / recap / Top 3:** **195-220 WPM**.
- **Emotional / dramatic storytelling:** **175-195 WPM** (avoid dragging below 160 WPM).
- **Elastic rhythm:** Move briskly through setup; slow down 10-15% only on the emotional core line or final punchline.
- **Pause discipline:** Keep internal pauses tight (`> 120ms` trimmed to `~28ms` unless `--no-trim` is used for native provider timestamps). Never leave dead silence during a dramatic beat; back it with a `heartbeat`, `riser`, or `rain_thunder` swell.
- **Target length:** **45s-75s** for most shorts (up to 90s for dense arcs).

## Natural Spoken Style (Any Language)

- Write in the language selected by the user (`en-US`, `pt-BR`, etc.).
- Average 8-15 words per sentence, mixing short punches with natural flowing clauses.
- Use active voice and vivid verbs.
- **Verbatim rule:** Keep **only spoken words** inside `beat.text`. Never put inline cues like `[whispering]` or `(intense)` inside `beat.text`. Put all delivery cues exclusively in `beat.speech_style`.

## Re-Hooks & Closings

- Insert a natural re-hook every 14-18 seconds (*"And that wasn't even the worst part."*, *"Then he realized why the room was empty."*).
- End with a polarizing question, a sharp reflection, or a clean loop back to the hook.

## Voice Provider Notes

`scripts/tts_generator.py` supports 6 providers (`edge`, `kokoro`, `gemini`, `elevenlabs`, `azure`, `openai`):

- **`gemini`:** Default `--mode continuous` sends all beats together with per-beat `speech_metadata.style` for cohesive prosody.
- **`openai`:** With `gpt-4o-mini-tts`, `beat.speech_style` is passed automatically as `instructions`.
- **`edge`:** Free online neural voices with native `WordBoundary` timestamps (run with `--no-trim` to reuse exact timestamps in `align_audio.py`).
- **`kokoro`:** Free offline ONNX synthesis (`en-US`, `en-GB`, `pt-BR`).
- **`elevenlabs` / `azure`:** REST APIs with zero extra Python packages needed.
