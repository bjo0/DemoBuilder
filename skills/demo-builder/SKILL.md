---
name: demo-builder
description: Build a narrated demo video as one self-contained HTML file, with recorded voices (Gemini by default; OpenAI, ElevenLabs or a free on-device voice), slides, terminal playback, Mac / Windows / browser app mock-ups, and screenshots with highlight and zoom. Use when the user asks for a demo video, product walkthrough, feature explainer, narrated presentation or pitch of something built or only proposed.
---

# Demo builder

A demo is a `demo.json` script: a list of scenes, each with a line of narration and something to
show. `scripts/demo.py` (in this skill's folder) records the narration, times the scene to it and
writes one HTML file that plays like a video: play, scrub, speed from 0.25× to 3× with the pitch
kept, captions, and the script under the video with the spoken word lit. The voice's pace
(normal, brisk, quick) is chosen when recording. The full format is in [reference.md](reference.md); read it before writing a script.

## How to work

1. **Find the point.** One sentence: what should the viewer understand or want at the end? Ask
   for the length if none was given (default one minute, about 140 spoken words).
2. **Gather what is real.** Run the commands with `demo.py capture "cmd" ...` and paste the steps
   it prints into a terminal scene; never invent output. Use real screenshots when they exist. Use
   an app mock-up for something not built yet, or built but better shown clean than screenshotted,
   and say in the narration or a label when it is a proposal.
3. **Write `demos/<name>/demo.json`.** Narration first, then visuals hung on `[[cue]]` marks in
   it. One idea per scene, 6 to 30 words each. Write for the ear: short sentences, no symbols, no
   paths, numbers as they are said.
4. **Draft silently:** `demo.py build demos/<name> --no-voice`, then
   `demo.py frames dist/<name>.html --at 3,12,25` and look at the pictures. Fix layout now, while
   it is free. Show the user the script and get a yes before recording unless they said not to ask.
5. **Record:** `demo.py build demos/<name>`. Clips are cached per line, so changing one line
   records one line. Check the printed length against the target and cut words if it is over.
6. **Check the voice:** `demo.py verify demos/<name>` listens to every clip and compares it with
   the script. Delete any clip it flags (`demos/<name>/audio/<id>.pcm`) and rebuild.
7. **Other shapes:** `--portrait` builds the same script for a phone (390×844); `--size WxH` for
   anything else. Give a scene a `"portrait": {...}` block where the phone needs different content.
8. Tell the user where the file is and what was not checked. You cannot hear it: say so, and ask
   them to listen once.

## Rules of thumb

- The voice sets the clock. Never time visuals in fixed seconds; hang them on cues so any pace
  and any re-recording stay in sync.
- Choose the pace when recording, to suit the content: `normal` for explaining, `brisk` for lists,
  recaps and anything the viewer half knows, `quick` only for short asides. Set `"pace"` on the
  demo, a scene or one line. To hit a length, prefer cutting words to rushing the voice.
- Voices need a key in the environment: `GEMINI_API_KEY` (default), or `--provider openai`
  (`OPENAI_API_KEY`), `--provider elevenlabs` (`ELEVENLABS_API_KEY`, voice is a voice id), or
  `--provider say` for the free macOS voice. Never print or commit a key.
- Word highlighting is estimated from the pauses in each clip unless a measured
  `<clip>.words.json` sits beside it (see reference.md). Say "estimated" if asked how exact it is.
- Demos get shared, so keep secrets out: crop or redact keys, tokens, emails and private names
  from terminal output and screenshots. The build stops on text that looks like a key; it cannot
  read pictures, so check screenshots yourself. Never pass `--allow-secrets` to get past a real one.
- The built page is sealed: only its own player script runs and it cannot reach the network.
  Mock-up `html` is plain markup only (no scripts, event handlers, frames, stylesheets or outside
  pictures); the build refuses anything else. Do not weaken the policy in the player.
- One HTML file is the deliverable. Do not add outside scripts, fonts or links to it.
