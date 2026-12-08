"""Mix a clip's sound from its audio tracks: the one mixer for the Studio's preview and the export.

    python mix.py <project_dir> --out mix.wav --voice voice.wav [--sfx sfx.wav] [--songs songs.wav]
                  [--music music.wav] [--total seconds]
    python mix.py <project_dir> --peaks <source> [--voice ...] [--sfx ...] [--songs ...] [--music ...]

script.json "audio" holds the tracks and the clips on them (see audio_model()):

    "audio": {
      "tracks": [{"id": "voice", "kind": "voice", "name": "เสียงพากย์", "gain": 0, "mute": false, "solo": false}, ...],
      "clips":  [{"id": "c1", "track": "voice", "src": "@voice", "start": 0, "in": 0, "dur": null,
                  "gain": 0, "fade_in": 0, "fade_out": 0, "env": [[0.0, 0], [2.5, -12]]}, ...]
    }

A clip plays its source from "in" for "dur" seconds (null: to the end of the source) starting at
"start" on the clip's timeline. "gain" (dB) is the clip's own level on top of its track's "gain";
"fade_in"/"fade_out" are seconds at its two ends; "env" is a volume envelope of [time from the
clip's start, dB] points, straight lines between them, held flat before the first and after the
last. A muted track is silent; when any track is soloed, only soloed tracks play.

Sources: a file in the project (media/audio/...), or one the engine makes for every clip:
@voice (the voice track), @sfx (sound effects), @songs (song hooks), @music (a viral clip's bed).
Those are tied to the picture (the scenes follow the voice), so their clips always play at their
own time: "start" is kept equal to "in". With no "audio" in script.json the default model is one
whole clip of each made source on its own track, at 0 dB: the same sum as before tracks existed.
"""
import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000
FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
MADE = ("@voice", "@sfx", "@songs", "@music")
DEFAULT_TRACKS = [
    {"id": "voice", "kind": "voice", "name": "เสียงพากย์"},
    {"id": "sfx", "kind": "sfx", "name": "เอฟเฟกต์"},
    {"id": "music", "kind": "music", "name": "เพลง"},
]
MADE_TRACK = {"@voice": "voice", "@sfx": "sfx", "@songs": "music", "@music": "music"}
TRACK_KEYS = {"gain": 0.0, "mute": False, "solo": False, "hidden": False}
CLIP_KEYS = {"start": 0.0, "in": 0.0, "dur": None, "gain": 0.0, "fade_in": 0.0, "fade_out": 0.0, "env": []}


def audio_model(script, made=MADE):
    """script.json's tracks and clips, every field filled in. made: the engine sources that exist
    for this clip (a clip without songs has no @songs); without "audio" every one of them gets a
    whole clip on its default track."""
    a = script.get("audio") or {}
    tracks = a.get("tracks") or [dict(t) for t in DEFAULT_TRACKS]
    tracks = [{**TRACK_KEYS, **t} for t in tracks]
    if "audio" in script and "clips" in a:
        clips = a["clips"]
    else:
        clips = [{"id": f"auto-{s[1:]}", "track": MADE_TRACK[s], "src": s} for s in made]
    out = []
    for c in clips:
        c = {**CLIP_KEYS, **c}
        if c["src"] in MADE:
            c["start"] = c["in"]  # tied to the picture
        out.append(c)
    return {"tracks": tracks, "clips": out}


def db(x):
    return 10 ** (float(x) / 20)


def decode(path, cache_dir=None):
    """A sound file as float32 samples, shape (n, 2), at 48 kHz. Files other than WAV, and any
    file at all when a cache folder is given, are decoded by ffmpeg once per version of the file."""
    path = Path(path)
    if cache_dir:
        key = hashlib.sha1(f"{path.resolve()}|{path.stat().st_mtime_ns}|{path.stat().st_size}".encode()).hexdigest()[:16]
        cached = Path(cache_dir) / f"{key}.npy"
        if cached.exists():
            return np.load(cached)
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True, creationflags=FLAGS)
    if r.returncode:
        raise RuntimeError(f"อ่านไฟล์เสียงไม่ได้ {path.name}: {r.stderr.decode('utf-8', 'replace')[-200:]}")
    x = np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, 2)
    if cache_dir:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        np.save(cached, x)
    return x


def clip_gain(c, n):
    """The clip's gain over its n samples: its level, the envelope, then both fades."""
    g = np.full(n, db(c["gain"]), dtype=np.float32)
    env = sorted((float(t), float(v)) for t, v in (c.get("env") or []))
    if env:
        t = np.arange(n, dtype=np.float32) / SR
        g *= np.power(10, np.interp(t, [p[0] for p in env], [p[1] for p in env]) / 20).astype(np.float32)
    for key, ramp in (("fade_in", 1), ("fade_out", -1)):
        k = min(n, int(round(float(c[key] or 0) * SR)))
        if k > 1:
            curve = np.sin(np.linspace(0, np.pi / 2, k, dtype=np.float32)) ** 2  # smooth start and end
            if ramp > 0:
                g[:k] *= curve
            else:
                g[-k:] *= curve[::-1]
    return g


def source_path(project, src, made_files):
    if src in MADE:
        return made_files.get(src)
    p = (Path(project) / src).resolve()
    if Path(project).resolve() not in p.parents:
        raise RuntimeError(f"ไฟล์เสียงต้องอยู่ในโฟลเดอร์คลิป: {src}")
    return p if p.is_file() else None


def mix(project, made_files, total, cache_dir=None):
    """Every clip summed onto one stereo track of total seconds. Returns (samples, skipped), where
    skipped lists clips whose source is missing (they are left out, never a failure)."""
    project = Path(project)
    script = json.loads((project / "script.json").read_text(encoding="utf-8"))
    model = audio_model(script, [s for s in MADE if made_files.get(s)])
    n_out = int(round(total * SR))
    out = np.zeros((n_out, 2), dtype=np.float32)
    tracks = {t["id"]: t for t in model["tracks"]}
    solo = any(t["solo"] for t in tracks.values())
    sources, skipped = {}, []
    for c in model["clips"]:
        t = tracks.get(c["track"])
        if not t or t["mute"] or (solo and not t["solo"]):
            continue
        path = source_path(project, c["src"], made_files)
        if not path:
            skipped.append(c["id"])
            continue
        if path not in sources:
            # the made sources change on every build, so only the user's files are cached
            sources[path] = decode(path, cache_dir if c["src"] not in MADE else None)
        x = sources[path]
        a = max(0, int(round(float(c["in"]) * SR)))
        b = len(x) if c["dur"] is None else min(len(x), a + int(round(float(c["dur"]) * SR)))
        at = int(round(float(c["start"]) * SR))
        if at < 0:  # a clip dragged before 0 plays from where the timeline starts
            a, at = a - at, 0
        b = min(b, a + n_out - at)
        if b <= a:
            continue
        piece = x[a:b] * clip_gain(c, b - a)[:, None] * db(t["gain"])
        out[at:at + len(piece)] += piece
    return out, skipped


def write_wav(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def peaks(path, per_second=100, cache_dir=None):
    """The loudest sample of every 1/per_second of a file (0..1), for drawing its waveform."""
    x = decode(path, cache_dir)
    mono = np.abs(x).max(axis=1)
    step = SR // per_second
    n = len(mono) // step
    p = mono[:n * step].reshape(n, step).max(axis=1) if n else np.zeros(0)
    return {"per_second": per_second, "seconds": round(len(x) / SR, 3), "peaks": np.round(p, 3).tolist()}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    def opt(name):
        if name in argv:
            i = argv.index(name)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
        return None
    made = {s: opt("--" + s[1:]) for s in MADE}
    made = {k: Path(v) for k, v in made.items() if v and Path(v).is_file()}
    out, peak_src, total = opt("--out"), opt("--peaks"), opt("--total")
    project = Path(argv[0]).resolve()
    cache = project / "build" / "audio_cache"
    if peak_src:
        path = source_path(project, peak_src, made)
        print(json.dumps(peaks(path, cache_dir=cache) if path else {"error": "no source"}))
        return 0
    if total is None:
        total = len(decode(made["@voice"])) / SR
    x, skipped = mix(project, made, float(total), cache)
    write_wav(out, x)
    print(json.dumps({"out": out, "seconds": round(len(x) / SR, 3), "skipped": skipped}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
