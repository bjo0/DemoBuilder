#!/usr/bin/env python3
"""DemoBuilder: turn a demo.json script into one self-contained HTML demo video.

    demo.py build   demos/intro                 # record the voices (cached) and write dist/intro.html
    demo.py build   demos/intro --portrait      # the same demo on an iPhone-shaped stage
    demo.py build   demos/intro --no-voice      # silent draft with guessed timings, no API calls
    demo.py build   demos/intro --pace brisk    # record at a faster native pace (normal, brisk, quick)
    demo.py verify  demos/intro                 # listen to the clips: did the voice say the script?
    demo.py frames  dist/intro.html --at 2,9,20 # still pictures of the demo at those seconds
    demo.py capture "ls -la" "git status"       # run commands, print terminal steps to paste in

Voices come from Gemini text-to-speech (GEMINI_API_KEY) unless --provider names another:
openai (OPENAI_API_KEY), elevenlabs (ELEVENLABS_API_KEY) or say (free, on-device, macOS).
Standard library only
(Python 3.9+); audio is packed as AAC with afconvert (macOS) or ffmpeg, else left as WAV.
The format of demo.json is described in ../reference.md.
"""
import argparse
import array
import base64
import concurrent.futures
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAYER = HERE.parent / "player"
RATE = 24000                      # Gemini speech is 24 kHz, 16-bit, mono
LEAD, GAP = 0.15, 0.24            # silence before and after each scene's narration, seconds
BETWEEN = 0.12                    # and between two lines of one scene
# Gemini has no speed setting; pace is asked for in words, and the real ratio is measured after.
PACES = {
    "normal": "natural conversational pace",
    "brisk": "speaking fast and energetically, clearly quicker than conversation",
    "quick": "speaking extremely rapidly, rushing ahead with no pauses",
}
DRAFT_RATIO = {"normal": 1.0, "brisk": 1.25, "quick": 1.5}
PORTRAIT = (390, 844)             # iPhone portrait, 9:19.5
CUE = re.compile(r"\[\[(\w+)\]\]")


try:                              # audioop left the standard library in Python 3.13
    import audioop

    def rms(chunk):
        return audioop.rms(chunk, 2)
except ImportError:
    def rms(chunk):
        a = array.array("h", chunk[:len(chunk) // 2 * 2])
        return int((sum(x * x for x in a) / max(1, len(a))) ** 0.5)


def die(msg):
    sys.exit(f"demo.py: {msg}")


# ---------------------------------------------------------------- voice

def api_key():
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key
    for profile in ("~/.zshrc", "~/.zprofile", "~/.bash_profile", "~/.bashrc"):
        path = Path(profile).expanduser()
        if path.exists():
            m = re.search(r'^\s*export\s+GEMINI_API_KEY=["\']?([^"\'\s]+)', path.read_text(errors="replace"), re.M)
            if m:
                return m.group(1)
    die("GEMINI_API_KEY is not set. Get a key at https://aistudio.google.com/apikey, or use --no-voice.")


def pcm_of(data):
    """The raw samples from Gemini's reply, which is WAV or bare PCM depending on the model."""
    if data[:4] != b"RIFF":
        return data
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        i = data.find(b"data")
        return data[i + 8:] if i >= 0 else data[44:]


def post(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers=dict({"Content-Type": "application/json", "User-Agent": "demo.py"}, **headers))
    with urllib.request.urlopen(req, timeout=180) as resp:
        return resp.read()


def need(env, where):
    return os.environ.get(env) or die(f"{env} is not set ({where}), or use --no-voice")


# Each provider takes (text, style, pace name, voice) and returns 24 kHz 16-bit mono PCM.
# To add one, write the function and list it in PROVIDERS with its default voice.

def gemini(text, style, pace, voice):
    """Pace and delivery go in the style note; there is no speed setting. (Asking in the text
    itself, "Say warmly: ...", makes the newer voices read the request aloud.)"""
    model = os.environ.get("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
    note = {"type": "speech_metadata", "style": f"{style}, {PACES.get(pace, pace)}"}
    body = {"model": model, "response_format": {"type": "audio"},
            "input": [{"type": "user_input", "content": [{"type": "text", "text": text, "annotations": [note]}]}],
            "generation_config": {"speech_config": [{"voice": voice}]}}
    reply = json.loads(post("https://generativelanguage.googleapis.com/v1beta/interactions", body,
                            {"x-goog-api-key": api_key()}))
    audio = [c for step in reply["steps"] if step.get("type") == "model_output"
             for c in step["content"] if c.get("type") == "audio"]
    return pcm_of(base64.b64decode(audio[-1]["data"]))


def openai(text, style, pace, voice):
    model = os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
    body = {"model": model, "voice": voice, "input": text, "response_format": "pcm",
            "instructions": f"Voice: {style}. Pace: {PACES.get(pace, pace)}."}
    return post("https://api.openai.com/v1/audio/speech", body,
                {"Authorization": "Bearer " + need("OPENAI_API_KEY", "platform.openai.com")})


def elevenlabs(text, style, pace, voice):
    """voice is an ElevenLabs voice id (a stock voice or a clone of your own)."""
    body = {"text": text, "model_id": os.environ.get("ELEVENLABS_TTS_MODEL", "eleven_multilingual_v2"),
            "voice_settings": {"speed": {"normal": 1.0, "brisk": 1.1, "quick": 1.2}.get(pace, 1.0)}}
    return post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=pcm_24000", body,
                {"xi-api-key": need("ELEVENLABS_API_KEY", "elevenlabs.io")})


def system_say(text, style, pace, voice):
    """The free voice built into macOS, on the device. Plainer, and takes no style."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "say.wav"
        cmd = ["say", "-o", str(out), "--data-format=LEI16@24000",
               "-r", str({"normal": 180, "brisk": 225, "quick": 275}.get(pace, 180))]
        subprocess.run(cmd + (["-v", voice] if voice else []) + [text], check=True, capture_output=True)
        return pcm_of(out.read_bytes())


PROVIDERS = {"gemini": (gemini, "Kore"), "openai": (openai, "alloy"),
             "elevenlabs": (elevenlabs, "JBFqnCBsd6RMkjVDRZzb"), "say": (system_say, "")}


def clip_name(provider, text, style, pace, voice):
    model = os.environ.get(f"{provider.upper()}_TTS_MODEL", "")
    key = [provider, model, voice, style, PACES.get(pace, pace), text]
    return hashlib.sha1(json.dumps(key).encode()).hexdigest()[:16]


def speak(provider, text, style, pace, voice, cache):
    """One narration clip as PCM, from the cache when this exact request was made before.
    A take whose length is absurd for its words (the voice read something else) is thrown away."""
    fn = PROVIDERS[provider][0]
    name = clip_name(provider, text, style, pace, voice)
    n_words = len(text.split())
    path = cache / f"{name}.pcm"
    if path.exists():
        return path.read_bytes(), name, True
    last = ""
    for attempt in range(5):
        try:
            pcm = fn(text, style, pace, voice)
            rate = n_words / max(0.1, len(trim(pcm)) / 2 / RATE)
            if n_words >= 5 and not 1.7 < rate < 7.5:
                last = f"take ran at {rate:.1f} words a second, so it did not say the script"
            elif len(pcm) > RATE // 2:
                cache.mkdir(parents=True, exist_ok=True)
                path.write_bytes(pcm)
                return pcm, name, False
            else:
                last = "empty audio"
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}"
            if e.code in (400, 401, 403, 404):
                break
            if e.code == 429:                       # per-minute quota: wait it out
                time.sleep(25)
        except (KeyError, IndexError):
            last = "no audio in reply"
        except (OSError, subprocess.CalledProcessError) as e:
            last = str(e)
        time.sleep(2 + attempt * 4)
    die(f"{provider} voice failed for {text[:60]!r}: {last}")


def trim(pcm):
    """Cut the silence Gemini leaves at each end of a clip."""
    step = RATE // 100 * 2                           # 10 ms of 16-bit samples
    loud = [rms(pcm[i:i + step]) > 250 for i in range(0, len(pcm) - step, step)]
    if True not in loud:
        return pcm
    first = max(0, loud.index(True) - 3)
    last = min(len(loud), len(loud) - loud[::-1].index(True) + 8)
    return pcm[first * step:last * step]


def pauses(pcm, shortest=0.16):
    """Silent stretches inside a clip as (start, end) seconds: where the voice paused."""
    step = RATE // 100 * 2
    out, start = [], None
    n = (len(pcm) - step) // step
    for i in range(n):
        quiet = rms(pcm[i * step:(i + 1) * step]) < 220
        if quiet and start is None:
            start = i
        elif not quiet and start is not None:
            if (i - start) / 100 >= shortest and start > 0:
                out.append((start / 100, i / 100))
            start = None
    return out


# ---------------------------------------------------------------- words and timing

def parse_say(say):
    """Narration with [[cue]] marks -> (clean text, words, {cue: index of the word after it})."""
    cues, parts, pos = {}, [], 0
    for m in CUE.finditer(say):
        parts.append(say[pos:m.start()])
        cues[m.group(1)] = len(" ".join(parts).split())
        pos = m.end()
    parts.append(say[pos:])
    words = " ".join(parts).split()
    return " ".join(words), words, cues


def weight(word):
    """Roughly how long a word takes to say: its syllables."""
    w = re.sub(r"[^a-z0-9]", "", word.lower())
    return max(1, len(re.findall(r"[aeiouy]+", w))) + 0.35 + sum(2 for c in w if c.isdigit())


def estimate_words(words, pcm):
    """Guess when each word is spoken: syllable weights spread over the voiced time, with the
    voice's pauses pinned to the punctuation nearest them. A stand-in for real alignment."""
    dur = len(pcm) / 2 / RATE
    if not words:
        return []
    gaps = pauses(pcm)
    ws = [weight(w) for w in words]

    def spread(i0, i1, t0, t1, quiet):
        """Words i0..i1-1 across t0..t1, skipping the quiet stretches inside it."""
        quiet = [(max(a, t0), min(b, t1)) for a, b in quiet if b > t0 and a < t1]
        voiced = (t1 - t0) - sum(b - a for a, b in quiet)
        total, acc, out = sum(ws[i0:i1]) or 1, 0.0, []

        def clock(v):                                 # voiced seconds -> clip seconds
            t = t0 + v
            for a, b in quiet:
                if t >= a:
                    t += b - a
            return min(t, t1)
        for i in range(i0, i1):
            s = clock(voiced * acc / total)
            acc += ws[i]
            out.append([s, clock(voiced * acc / total)])
        return out

    rough = spread(0, len(words), 0.0, dur, gaps)
    # Pin each clear pause to a word that ends in punctuation, if one is predicted near it.
    anchors, used = [], -1
    for a, b in gaps:
        best = None
        for i in range(used + 1, len(words) - 1):
            if words[i][-1] in ".,;:!?" and abs(rough[i][1] - (a + b) / 2) < 0.7:
                if best is None or abs(rough[i][1] - a) < abs(rough[best][1] - a):
                    best = i
        if best is not None:
            anchors.append((best, a, b))
            used = best
    out, i0, t0 = [], 0, 0.0
    for i, a, b in anchors:
        out += spread(i0, i + 1, t0, a, [g for g in gaps if g[1] <= a])
        i0, t0 = i + 1, b
    out += spread(i0, len(words), t0, dur, [g for g in gaps if g[0] >= t0])
    return out


def word_times(words, pcm, cache, clip):
    """Word timings for a clip: a measured alignment file beside it if there is one
    (<clip>.words.json, a list of [start, end] seconds per script word), else the estimate."""
    measured = cache / f"{clip}.words.json"
    if clip and measured.exists():
        got = json.loads(measured.read_text())
        if len(got) == len(words):
            return [[float(a), float(b)] for a, b in got], True
        print(f"  {measured.name}: {len(got)} timings for {len(words)} words, ignored", file=sys.stderr)
    return estimate_words(words, pcm), False


def captions(words, times, end, width):
    """Caption lines [start, end, text], broken at punctuation, each no wider than width."""
    lines, cur = [], []
    for i, w in enumerate(words):
        if cur and (len(" ".join(words[j] for j in cur)) + len(w) + 1 > width or
                    (words[cur[-1]][-1] in ".!?" and len(cur) > 2)):
            lines.append(cur)
            cur = []
        cur.append(i)
    if cur:
        lines.append(cur)
    out = []
    for n, line in enumerate(lines):
        stop = times[lines[n + 1][0]][0] if n + 1 < len(lines) else end
        out.append([round(times[line[0]][0], 2), round(stop, 2), " ".join(words[j] for j in line)])
    return out


# ---------------------------------------------------------------- scenes

def image_size(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i < len(data) - 9:
            marker, size = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + size
    die("screenshot must be a PNG or JPEG")


def when(value, cues, speech, scene_no):
    """An 'at' value -> seconds into the scene: a cue name (with optional +/- seconds),
    'start', 'end', or a number from 0 to 1 meaning that far through the narration."""
    if isinstance(value, (int, float)):
        return LEAD + float(value) * speech
    m = re.match(r"^\s*(\w+)\s*(?:([+-])\s*([\d.]+))?\s*$", str(value))
    if not m:
        die(f"scene {scene_no}: cannot read at={value!r}")
    name = m.group(1)
    shift = float(m.group(3) or 0) * (-1 if m.group(2) == "-" else 1)
    if name == "start":
        base = 0.0
    elif name == "end":
        base = LEAD + speech
    elif name in cues:
        base = cues[name]
    else:
        die(f"scene {scene_no}: at={value!r} names no cue; the narration has {sorted(cues) or 'none'}")
    return max(0.0, base + shift)


def time_scene(scene, n, per_pace):
    """Replace every 'at' in the scene with a list of seconds, one per pace."""
    def at_list(value):
        return [round(when(value, p["cues"], p["speech"], n), 3) for p in per_pace]

    def item(x):                                      # slide parts: no 'at' means from the start
        if isinstance(x, dict):
            x = dict(x)
            x["at"] = at_list(x["at"]) if "at" in x else [0] * len(per_pace)
        return x

    for key in ("kicker", "title", "subtitle", "foot", "code"):
        if key in scene:
            scene[key] = item(scene[key])
    for key in ("bullets", "chips"):
        if key in scene:
            scene[key] = [item(x) for x in scene[key]]

    steps, kind = scene.get("steps"), scene["type"]
    if steps is None:
        if kind != "slide":
            scene["steps"] = []
        return
    out, prev_end = [], [LEAD] * len(per_pace)
    for i, st in enumerate(steps):
        st = dict(st)
        typed = st.get("type") if kind == "terminal" else st.get("text") if "type" in st else None
        if typed is not None:
            st.setdefault("cps", 30)
        ats = at_list(st["at"]) if "at" in st else [round(e + (0.35 if i else 0), 3) for e in prev_end]
        hold = len(typed) / st["cps"] if typed is not None else 0
        prev_end = [a + hold for a in ats]
        if kind == "app" and "click" in st:           # the pointer travels there just before the click
            out.append({"at": [round(max(0.0, a - 0.6), 3) for a in ats], "cursor": st["click"]})
        st["at"] = ats
        out.append(st)
    scene["steps"] = out


def rect(r, iw, ih, n):
    if not r:
        return r
    if len(r) != 4:
        die(f"scene {n}: a highlight or zoom needs [x, y, width, height]")
    if max(r) > 1:                                    # given in picture pixels
        r = [r[0] / iw, r[1] / ih, r[2] / iw, r[3] / ih]
    return [round(v, 4) for v in r]


# ---------------------------------------------------------------- safety

# A demo is a web page, and a web page runs script. Three guards keep a built demo from being a
# way to run someone else's code or to leak something: the page carries a policy that lets only
# its own player script run and allows no network at all; the build refuses markup in a script
# that could run or load anything; and it refuses text that looks like a secret.
UNSAFE = re.compile(r"<\s*(script|iframe|object|embed|link|meta|base|form|style)\b|\bon\w+\s*=|javascript:|"
                    r"\bsrc\s*=|url\s*\(|@import", re.I)
SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{30,}|sk-[A-Za-z0-9_\-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|"
                    r"xox[abpr]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|"
                    r"(?i:api[_-]?key|secret|token|password)\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{16,}")


def check_safe(spec, allow_secrets):
    def walk(value, where, markup):
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, f"{where}.{k}", markup or k in ("html", "set"))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, f"{where}[{i}]", markup)
        elif isinstance(value, str):
            if markup and UNSAFE.search(value):
                die(f"{where}: {UNSAFE.search(value).group(0)!r} is not allowed in a demo's markup "
                    "(no scripts, event handlers, frames, links to files or outside pictures)")
            if not allow_secrets and SECRET.search(value):
                die(f"{where} looks like it holds a secret ({SECRET.search(value).group(0)[:8]}...). Demos get "
                    "shared: remove it, or pass --allow-secrets if it is not one")
    walk(spec.get("scenes", []), "scenes", False)


def seal(html):
    """Fill in the page's policy: only the player script (by its hash) may run, pictures and sound
    only from inside the file, and nothing may be fetched, framed, posted or re-based."""
    script = html.rsplit("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = (f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; img-src data:; "
              "media-src blob: data:; base-uri 'none'; form-action 'none'")
    return html.replace("__CSP__", policy)


# ---------------------------------------------------------------- build

def encode(pcm):
    """One track -> (bytes, mime), as small as the tools on this machine allow."""
    with tempfile.TemporaryDirectory() as tmp:
        wav, out = Path(tmp) / "t.wav", Path(tmp) / "t.m4a"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        cmds = []
        if shutil.which("afconvert"):
            cmds.append(["afconvert", "-f", "m4af", "-d", "aac", "-b", "56000", str(wav), str(out)])
        if shutil.which("ffmpeg"):
            cmds.append(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "56k", str(out)])
        for cmd in cmds:
            if subprocess.run(cmd, capture_output=True).returncode == 0 and out.exists():
                return out.read_bytes(), "audio/mp4"
        return wav.read_bytes(), "audio/wav"


def load(target):
    path = Path(target)
    if path.is_dir():
        path = path / "demo.json"
    if not path.exists():
        die(f"no demo at {path}")
    try:
        return json.loads(path.read_text()), path
    except json.JSONDecodeError as e:
        die(f"{path}: {e}")


def segments(scene, default_pace, n, provider, voice):
    """A scene's narration as [(text with cue marks, pace, provider, voice)]. 'say' is one string,
    or a list whose items are strings or {"text", "pace", "provider", "voice"}, so one scene can
    change pace, or even who is speaking, between lines."""
    say = scene.get("say", "")
    pace = scene.get("pace", default_pace)
    out = []
    for item in (say if isinstance(say, list) else [say]):
        item = {"text": item} if isinstance(item, str) else item
        item_pace, who = item.get("pace", pace), item.get("provider", provider)
        if item_pace not in PACES:
            die(f"scene {n}: unknown pace {item_pace!r}; known: {sorted(PACES)}")
        if who not in PROVIDERS:
            die(f"scene {n}: unknown voice provider {who!r}; known: {sorted(PROVIDERS)}")
        if item.get("text", "").strip():
            out.append((item["text"], item_pace, who, item.get("voice") or (voice if who == provider else PROVIDERS[who][1])))
    return out


def build(args):
    spec, path = load(args.demo)
    root = path.parent
    check_safe(spec, args.allow_secrets)
    if args.portrait:
        size = PORTRAIT
    elif args.size:
        size = tuple(int(v) for v in args.size.lower().split("x"))
    else:
        size = tuple(spec.get("size", (1280, 720)))
    portrait = size[1] > size[0]
    if portrait:
        spec.update(spec.get("portrait", {}))
    PACES.update(spec.get("pace_styles", {}))
    default_pace = args.pace or spec.get("pace", "normal")
    provider = args.provider or spec.get("provider", "gemini")
    if provider not in PROVIDERS:
        die(f"unknown voice provider {provider!r}; known: {sorted(PROVIDERS)}")
    voice = args.voice or (spec.get("voice") if provider == spec.get("provider", "gemini") else None) or PROVIDERS[provider][1]
    style = spec.get("style", "clear, friendly narrator")
    cache = root / "audio"

    scenes = []
    for n, raw in enumerate(spec.get("scenes", []), 1):
        scene = dict(raw)
        if portrait:
            scene.update(scene.pop("portrait", {}))
        scene.pop("portrait", None)
        if scene.get("type") not in ("slide", "terminal", "app", "screenshot"):
            die(f"scene {n}: type must be slide, terminal, app or screenshot")
        scenes.append(scene)
    if not scenes:
        die("the demo has no scenes")

    # Record every line at its pace (in parallel; cached clips cost nothing).
    jobs = []
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for n, scene in enumerate(scenes):
            row = []
            for marked, pace, who, who_voice in segments(scene, default_pace, n + 1, provider, voice):
                text, words, cue_words = parse_say(marked)
                if args.no_voice:
                    seconds = sum(weight(w) for w in words) / 5.2 / DRAFT_RATIO.get(pace, 1.0)
                    job = (b"\0\0" * int(seconds * RATE), "", True)
                else:
                    job = pool.submit(speak, who, text, style, pace, who_voice, cache)
                row.append([words, cue_words, pace, job])
            jobs.append(row)
    fresh, rate = 0, {}
    for row in jobs:
        for seg in row:
            if isinstance(seg[3], concurrent.futures.Future):
                pcm, clip, cached = seg[3].result()
                fresh += not cached
                seg[3] = (trim(pcm), clip, cached)
            said = rate.setdefault(seg[2], [0, 0.0])
            said[0] += len(seg[0])
            said[1] += len(seg[3][0]) / 2 / RATE

    width = 34 if portrait else 62
    track, starts, durs, measured_all = [], [], [], True
    for n, scene in enumerate(scenes):
        words, times, cues, pcm = [], [], {}, b""
        for k, (seg_words, cue_words, pace, (seg_pcm, clip, _)) in enumerate(jobs[n]):
            if k:
                pcm += b"\0\0" * int(BETWEEN * RATE)
            off = LEAD + len(pcm) / 2 / RATE
            seg_times, measured = word_times(seg_words, seg_pcm, cache, clip)
            measured_all = measured_all and measured
            seg_times = [[round(a + off, 3), round(b + off, 3)] for a, b in seg_times]
            for c, i in cue_words.items():
                cues[c] = seg_times[i][0] if i < len(seg_times) else off + len(seg_pcm) / 2 / RATE
            words += seg_words
            times += seg_times
            pcm += seg_pcm
        scene.pop("say", None)
        scene.pop("pace", None)
        speech = len(pcm) / 2 / RATE
        dur = max(LEAD + speech + GAP if words else 0, float(scene.pop("duration", 0))) or 2.0
        clip_pcm = b"\0\0" * int(LEAD * RATE) + pcm
        clip_pcm += b"\0\0" * (int(dur * RATE) - len(clip_pcm) // 2)
        starts.append(round(sum(durs), 3))
        durs.append(round(len(clip_pcm) / 2 / RATE, 3))
        track.append(clip_pcm)
        time_scene(scene, n + 1, [{"cues": cues, "speech": speech}])
        scene["tokens"], scene["words"] = words, [times]
        scene["caps"] = [captions(words, times, LEAD + speech + 0.2, width) if words else []]
        if scene["type"] == "screenshot":
            src = root / scene["src"]
            if not src.exists():
                die(f"scene {n + 1}: no picture at {src}")
            data = src.read_bytes()
            scene["iw"], scene["ih"] = image_size(data)
            kind = "png" if data[:4] == b"\x89PNG" else "jpeg"
            scene["src"] = f"data:image/{kind};base64," + base64.b64encode(data).decode()
            for st in scene["steps"]:
                for key in ("highlight", "zoom"):
                    if key in st:
                        st[key] = rect(st[key], scene["iw"], scene["ih"], n + 1)

    total = sum(durs)
    audio, mime = (b"", "") if args.no_voice else encode(b"".join(track))
    demo = {"title": spec.get("title", root.name), "size": list(size), "accent": spec.get("accent", "#7c5cff"),
            "paces": [{"name": "voice", "total": round(total, 3), "starts": starts, "durs": durs, "mime": mime,
                       "audio": base64.b64encode(audio).decode()}],
            "scenes": scenes}
    html = (PLAYER / "player.html").read_text()
    html = html.replace("/*CSS*/", (PLAYER / "player.css").read_text())
    html = html.replace("/*JS*/", (PLAYER / "player.js").read_text())
    html = html.replace("__TITLE__", demo["title"].replace("<", "&lt;"))
    html = html.replace("__SIZE__", f"{size[0]}x{size[1]}")
    html = html.replace("__DEMO_JSON__", json.dumps(demo, separators=(",", ":")).replace("</", "<\\/"))
    html = seal(html)
    out = Path(args.out) if args.out else Path.cwd() / "dist" / f"{root.name}{'-portrait' if portrait else ''}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)

    n_words = sum(len(s["tokens"]) for s in scenes)
    print(f"{out}  ({out.stat().st_size / 1e6:.1f} MB, {size[0]}x{size[1]}, {len(scenes)} scenes, "
          f"{n_words} words, {total:.1f}s)")
    print("  pace: " + ", ".join(f"{p} {w / max(t, 0.1):.1f}" for p, (w, t) in rate.items()) + " words a second")
    print(f"  voice: {'silent draft' if args.no_voice else f'{provider} {voice}, {fresh} new clips, rest cached'}"
          f"; word timings: {'measured' if measured_all else 'estimated from pauses'}")
    print("  sealed: runs only its own player script, no network")
    if spec.get("max_seconds") and total > spec["max_seconds"]:
        print(f"  WARNING: {total:.1f}s is over max_seconds={spec['max_seconds']}")


# ---------------------------------------------------------------- frames and capture

def chrome():
    for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
        if Path(c).exists():
            return c
    for c in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        if shutil.which(c):
            return shutil.which(c)
    die("frames needs Chrome, Chromium or Edge")


def frames(args):
    page = Path(args.html).resolve()
    m = re.search(r'name="demo-size" content="(\d+)x(\d+)"', page.read_text()[:2000])
    if not m:
        die(f"{page} is not a DemoBuilder page")
    out = Path(args.out or page.parent / "frames")
    out.mkdir(parents=True, exist_ok=True)
    size, mode = (m.group(1), m.group(2)), "&still=1"
    if args.viewport:                                 # the whole player, as a viewer of that size sees it
        size, mode = args.viewport.lower().split("x"), ""
    for t in args.at.split(","):
        shot = out / f"{page.stem}-{float(t):06.2f}.png"
        with tempfile.TemporaryDirectory() as profile:
            subprocess.run([chrome(), "--headless=new", "--hide-scrollbars", "--disable-gpu", "--no-first-run",
                            f"--user-data-dir={profile}", f"--window-size={size[0]},{size[1]}",
                            "--virtual-time-budget=3000", f"--screenshot={shot}",
                            f"--force-device-scale-factor={args.scale}",
                            f"{page.as_uri()}#t={float(t)}{mode}"],
                           capture_output=True, timeout=90)
        print(shot if shot.exists() else f"failed: {shot}")


def verify(args):
    """Listen to every recorded clip and compare what was said with the script. For now the
    listening is done by Gemini; the plan is an on-device model that also returns word timings."""
    import difflib
    spec, path = load(args.demo)
    cache, provider = path.parent / "audio", spec.get("provider", "gemini")
    voice, style = spec.get("voice") or PROVIDERS[provider][1], spec.get("style", "clear, friendly narrator")
    PACES.update(spec.get("pace_styles", {}))
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())      # letters only: "Demo Builder" = "DemoBuilder"
    bad = 0
    for n, scene in enumerate(spec["scenes"], 1):
        for marked, p, who, who_voice in segments(scene, spec.get("pace", "normal"), n, provider, voice):
            text = parse_say(marked)[0]
            clip = cache / f"{clip_name(who, text, style, p, who_voice)}.pcm"
            if not text or not clip.exists():
                continue
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(clip.read_bytes())
            body = {"contents": [{"parts": [
                {"text": "Transcribe exactly every word spoken in this audio. Output only the transcript."},
                {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(buf.getvalue()).decode()}}]}]}
            for attempt in range(4):
                try:
                    reply = json.loads(post("https://generativelanguage.googleapis.com/v1beta/models/"
                                            f"{args.model}:generateContent", body, {"x-goog-api-key": api_key()}))
                    break
                except urllib.error.HTTPError as e:
                    if e.code != 429 or attempt == 3:
                        die(f"listening failed: HTTP {e.code}: {e.read().decode(errors='replace')[:200]}")
                    time.sleep(25)
            heard = reply["candidates"][0]["content"]["parts"][0]["text"].strip()
            same = difflib.SequenceMatcher(None, norm(text), norm(heard)).ratio()
            ok = same >= 0.97
            bad += not ok
            print(f"scene {n} {p:7} {'ok   ' if ok else 'CHECK'} {same:.0%}" + ("" if ok else f"\n    script: {text}\n    heard:  {heard}"))
    print("all clips match the script" if not bad else f"{bad} clips to check; delete their .pcm in {cache} and rebuild")
    sys.exit(1 if bad else 0)


def capture(args):
    steps = []
    for cmd in args.commands:
        run = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=args.cwd, timeout=args.timeout)
        text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\r", "", run.stdout + run.stderr).rstrip("\n")
        lines = text.split("\n")
        if len(lines) > args.max_lines:
            lines = lines[:args.max_lines] + [f"... {len(lines) - args.max_lines} more lines"]
        steps.append({"type": cmd})
        if text:
            steps.append({"out": "\n".join(lines)})
    print(json.dumps(steps, indent=2))
    if SECRET.search(json.dumps(steps)):
        print("demo.py: WARNING: this output looks like it contains a secret; cut it before using it",
              file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="record the voices and write the HTML demo")
    b.add_argument("demo", help="a demo.json, or the folder holding one")
    b.add_argument("-o", "--out", help="output file (default dist/<folder name>.html)")
    b.add_argument("--portrait", action="store_true", help="iPhone portrait stage, 390x844")
    b.add_argument("--size", help="stage size, e.g. 1920x1080 (default 1280x720)")
    b.add_argument("--no-voice", action="store_true", help="silent draft with guessed timings")
    b.add_argument("--pace", help="the pace for lines that name none: normal (default), brisk, quick")
    b.add_argument("--provider", help="voice provider: gemini (default), openai, elevenlabs, say")
    b.add_argument("--allow-secrets", action="store_true", help="build even if text looks like a key or password")
    b.add_argument("--voice", help="voice name or id for the provider (Gemini default: Kore)")
    b.set_defaults(fn=build)
    f = sub.add_parser("frames", help="still pictures of a built demo, to check how it looks")
    f.add_argument("html")
    f.add_argument("--at", required=True, help="comma list of seconds")
    f.add_argument("--viewport", help="WxH: picture the whole player (controls, script) in a window that size")
    f.add_argument("--scale", type=float, default=1, help="2 for double-density pictures")
    f.add_argument("-o", "--out", help="folder for the pictures (default frames/ beside the page)")
    f.set_defaults(fn=frames)
    v = sub.add_parser("verify", help="listen to the recorded clips and compare them with the script")
    v.add_argument("demo")
    v.add_argument("--model", default="gemini-flash-latest", help="the model that listens")
    v.set_defaults(fn=verify)
    c = sub.add_parser("capture", help="run commands and print them as terminal steps")
    c.add_argument("commands", nargs="+")
    c.add_argument("--cwd")
    c.add_argument("--max-lines", type=int, default=14)
    c.add_argument("--timeout", type=int, default=60)
    c.set_defaults(fn=capture)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
