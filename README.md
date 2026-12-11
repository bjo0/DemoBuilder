# DemoBuilder

A Claude plugin that turns a short script into a narrated demo video that is one HTML file.

- **Scenes:** slides, a terminal that plays back captured commands and output, mock-ups of Mac,
  Windows and browser apps with a pointer that clicks and types, and screenshots with highlight
  and zoom.
- **Voice:** recorded per line, at the pace you choose when recording (normal, brisk or quick, for
  the whole demo, a scene or a single line). Gemini by default; OpenAI, ElevenLabs or the free
  macOS voice with `--provider`.
- **Player:** play, scrub, speed from 0.25× to 3× in quarter steps with the pitch kept, captions,
  and the script under the video with each spoken word lit.
- **Shapes:** the same script builds for a computer (1280×720), a phone (`--portrait`) or any size.

Watch [dist/intro.html](dist/intro.html) (or [the phone version](dist/intro-portrait.html)): it
explains itself in under a minute.

## Install

```bash
claude plugin marketplace add ~/git/DemoBuilder
```

```bash
claude plugin install demo-builder@demobuilder
```

Then, in any project:

> Use the demo-builder skill to make a one-minute demo video of this project: a title slide, a
> terminal run of the main command, a mock-up of the key screen, and a closing slide. Show me the
> script before you record the voices.

## By hand

```bash
python3 skills/demo-builder/scripts/demo.py build demos/intro
```

`build --no-voice` makes a silent draft, `--portrait` the phone shape, `verify` listens to the
clips and compares them with the script, `frames` takes still pictures, `capture` records command
output for a terminal scene. The script format is in
[skills/demo-builder/reference.md](skills/demo-builder/reference.md). Python 3.9+, standard
library only; needs `GEMINI_API_KEY` (or another provider's key) to record.

## Safety

A demo is a web page, and opening a web page runs its script. Three guards:

- **The page is sealed.** Each built file carries a content security policy that lets only its
  own player script run (matched by hash), allows pictures and sound only from inside the file,
  and allows no network requests, frames or form posts. Markup that slipped into a scene could
  not run code or send anything out.
- **The build refuses unsafe markup.** Scripts, event handlers, frames, stylesheets and outside
  pictures in a mock-up's `html` stop the build.
- **The build refuses secrets.** Text that looks like an API key, token or password (often from
  captured terminal output) stops the build; `--allow-secrets` overrides it. It cannot see
  secrets inside a screenshot, so look at those yourself.

The seal is in the file, so a person who edits the file can remove it. Treat a demo from someone
you do not trust like any other web page from them.

## Pace and speed

Pace is chosen when the voice is recorded, so a faster demo is spoken faster by the voice itself
instead of being sped up afterwards. Set `"pace"` for the demo, a scene or one line (or
`--pace brisk` on the command line); the built demo has one voice track. The player's speed
control then adjusts that track from 0.25× to 3× with the pitch kept.

Gemini has no speed setting (its API accepts a `speed` number and ignores it), so a pace is asked
for in words and the build prints what it got. In the intro demo normal measured 2.7 words a
second and brisk 3.6 (about 1.3×). Quick is only a four-word example there, so its 6.1 is not a
fair measure; on longer lines it ran at about 1.5× normal.

## Voice providers, December 2026

| provider | about, per minute of narration | notes |
| --- | --- | --- |
| Gemini 3.8 Flash TTS | 1.4¢ (2.7¢ from January 2027) | delivery set in plain words; the default |
| OpenAI gpt-4o-mini-tts | 1.5¢ | delivery set by instructions; its docs list the speech models for shutdown on 6 January 2027, so check before relying on it |
| ElevenLabs | 4¢ (Flash) to 8¢ (v3, Multilingual v2) | premium voices; can clone your own |
| macOS `say` | free | on the device, plainer |

Only Gemini and `say` have been run end to end here; the OpenAI and ElevenLabs code follows their
documented APIs but has not been tested with a key.

## Not built yet

- **On-device listening.** Word timings are estimated from the pauses in each clip, and `verify`
  uses Gemini to listen. The plan is a local speech model that returns real word timings and the
  transcript in one pass; `<clip>.words.json` is where its output goes.
- **A studio app** to take a skill-built draft further: reorder scenes, edit lines, and record
  your own voice take by take, with the highlighting re-synced to your pacing.
