# demo.json reference

```json
{
  "title": "My demo",
  "provider": "gemini",              // gemini | openai | elevenlabs | say
  "voice": "Kore",                   // the provider's voice name or id
  "style": "clear, friendly narrator",
  "pace": "normal",                  // normal | brisk | quick: how fast the voice is recorded
  "pace_styles": {"quick": "speaking extremely rapidly"},   // optional: reword or add a pace
  "accent": "#7c5cff",
  "size": [1280, 720],               // stage; --portrait builds 390x844
  "max_seconds": 60,                 // build warns when the first pace runs longer
  "portrait": { },                   // top-level keys to change in a portrait build
  "scenes": [ ... ]
}
```

(JSON has no comments; they are here for explanation only.)

## Every scene

| key | meaning |
| --- | --- |
| `type` | `slide`, `terminal`, `app` or `screenshot` |
| `say` | the narration, with `[[cue]]` marks: `"Press [[go]]the button."` The mark is the moment the next word is spoken. Or a list of lines, each a string or `{"text": "...", "pace": "brisk"}`, to change pace inside a scene; a line may also name its own `"provider"` and `"voice"`. |
| `pace` | the pace for this scene's lines, overriding the demo's |
| `duration` | shortest length in seconds (a scene with no `say` needs one) |
| `class` | extra CSS classes; slides know `center` and `tight` |
| `portrait` | keys to replace when the stage is taller than wide |

### `at`: when something happens

`"at"` takes a cue name (`"go"`), a cue with an offset in seconds (`"go+0.5"`, `"go-0.3"`),
`"start"`, `"end"`, or a number from 0 to 1 (that fraction of the narration). In a `steps` list a
step with no `at` follows the one before it (after its typing finishes). Times come from the
recorded voice, so they follow it whatever its pace.

## slide

`kicker`, `title`, `subtitle`, `foot`: a string, or `{"text": "...", "at": "cue"}`.
`bullets`, `chips`: lists of the same; a bullet may add `"note"` for a smaller second line.
`code`: `{"text": "...", "label": "Paste into Claude Code", "at": "cue"}`, shown with a Copy button.

## terminal

`os` (`mac` or `windows`), `title`, `prompt` (default `"$ "`), and `steps`:

- `{"type": "git status", "cps": 30}` types a command (`cps` is characters a second)
- `{"out": "On branch main", "class": "ok"}` prints output; classes: `ok`, `err`, `dim`, `hi`
- `{"clear": true}`

`demo.py capture "cmd one" "cmd two"` runs commands and prints the steps for them.

## app

A mock-up window. `os`: `mac`, `windows` or `browser` (`url` for the address bar). `title`,
`sidebar` (list of names; `active` is the lit one), `toolbar` (list of button names), and `html`
for the content. Ready-made classes for the content: `db-h` heading, `db-muted`, `db-row` (a line
of things), `db-input` (give it an `id` and `data-placeholder`), `db-btn` (add `primary`),
`db-card`, `db-badge`, `db-hidden` (hidden until a step shows it). Sidebar rows have ids
`side-0`..., toolbar buttons `tool-0`....

The `html` is plain markup: no scripts, event handlers, frames, `<style>`, `src=` or `url()`.

Steps (one step may carry several of these):

- `{"click": "#save"}` moves the pointer there and clicks
- `{"cursor": "#save"}` only moves it; `[0.5, 0.5]` is a place in the scene
- `{"type": "#name", "text": "Ada", "cps": 16}` types into an element
- `{"show": "#panel"}`, `{"hide": "#panel"}` (a selector or a list)
- `{"addClass": ["#row", "primary"]}`, `{"removeClass": [...]}`, `{"set": ["#count", "3"]}`
- `{"os": "windows"}` re-dresses the window; `{"title": "Saved"}` renames it

## screenshot

`src` (PNG or JPEG beside demo.json; it is embedded), `frame` (`none`, `mac`, `windows`,
`browser`), `title`. Steps:

- `{"highlight": [x, y, w, h], "label": "Here"}` dims everything else
- `{"zoom": [x, y, w, h]}` moves in on that part
- `{"highlight": null}`, `{"zoom": null}`, `{"reset": true}`

Rectangles are in the picture's own pixels, or all four as fractions from 0 to 1. Take pictures of
a mock-up with `demo.py frames page.html --at 9 --scale 2`.

## The built page

A phone-shaped demo (`--portrait`) reshapes its stage to the room the viewer gives it, from
390×844 down to 390×600 of layout and wider when the space is squarer, so it fills the width
with or without the script panel. Design phone scenes to fit 390×600.
`demo.py frames page.html --at 20 --viewport 500x900` pictures the whole player at a window size.

Keys: space play/pause, arrows 5 s, `[` `]` speed, `s` script, `c` captions, `f` full screen.
Clicking a word in the script jumps to it. Add `#t=12.5`, `&speed=1.5`, `&play=1` or `&still=1`
to the address to open it at a moment.

## Measured word timings

`demos/<name>/audio/<clip>.words.json`, a list of `[start, end]` seconds, one per word of the
line, replaces the estimate for that clip. This is the hook for an on-device aligner, and for a
voice you record yourself: put your take in place of the clip, give it timings, and the captions,
cues and script highlighting follow your pacing.
