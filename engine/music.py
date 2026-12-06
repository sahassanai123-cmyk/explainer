"""Compose a music bed for a viral clip: generated here from code, so no one owns it.

    python music.py <project_dir> [--total <seconds>] [--out <file.wav>] [--mood <mood>] [--voice <voice.wav>]

Off unless script.json asks for it (the user turned music off by default on 2026-12-06).
The mood comes from script.json "music" (default here "warm"):
    warm      major chords, soft pads and a gentle pluck (kindness, cute animals, happy endings)
    tense     minor, a low pulse and a drone (a chase, a predator, danger)
    epic      minor, slow toms and wide pads (a rescue, a fight back, a big turn)
    playful   major, bouncy plucks and light hats (funny clips, pets being silly)
    none      no music

The bed is ducked under the voice (build/voice.wav) and sits well below it; render.mjs mixes it in
before the final loudness normalisation. The same project always gets the same music.
"""
import hashlib
import json
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000
BED_DB = -27.0     # loudness of the bed (RMS dBFS) before ducking
DUCK_DB = -7.0     # extra drop while the voice speaks

MOODS = {
    #           bpm, key (MIDI root), chords as (degree offset, minor?) per 2 bars
    "warm":    (92, 60, [(0, 0), (7, 0), (9, 1), (5, 0)]),
    "playful": (118, 62, [(0, 0), (5, 0), (7, 0), (0, 0)]),
    "tense":   (104, 57, [(0, 1), (0, 1), (8, 0), (7, 0)]),
    "epic":    (86, 55, [(0, 1), (8, 0), (3, 0), (10, 0)]),
}


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def tone(f, n, harmonics=(1.0,), detune=0.0, phase=0.0):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for k, a in enumerate(harmonics, 1):
        out += a * np.sin(2 * np.pi * f * k * (1 + detune) * t + phase * k)
    return out


def env(n, attack, release, hold=None):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    if hold is None:
        return a * np.exp(-np.maximum(t - attack, 0) / max(release, 1e-4))
    r = np.clip((n / SR - t) / max(release, 1e-4), 0, 1)
    return a * r


def add(buf, sig, at):
    i = int(at * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sig))
    buf[i:j] += sig[: j - i]


def chord_notes(root, minor):
    return [root, root + (3 if minor else 4), root + 7]


def compose(total, mood, seed):
    rng = np.random.default_rng(seed)
    bpm, key, prog = MOODS[mood]
    beat = 60.0 / bpm
    bar = 4 * beat
    n = int((total + 0.5) * SR)
    left, right = np.zeros(n), np.zeros(n)
    # one chord every 2 bars, the progression rotated by the seed so clips differ
    shift = int(rng.integers(0, len(prog)))
    prog = prog[shift:] + prog[:shift]
    t, k = 0.0, 0
    while t < total:
        deg, minor = prog[k % len(prog)]
        notes = chord_notes(key + deg, minor)
        span = 2 * bar
        m = int(min(span + 1.5, total + 0.5 - t) * SR)
        if m <= 0:
            break
        # pad: two slightly detuned voices per note, slow attack, panned apart
        for j, note in enumerate(notes):
            f = hz(note)
            harm = (1.0, 0.35, 0.18, 0.08) if mood != "tense" else (1.0, 0.5, 0.3, 0.2, 0.1)
            pad = tone(f, m, harm, 0.0, rng.uniform(0, 6)) * env(m, 0.9, 1.4, hold=True)
            pad2 = tone(f, m, harm, 0.004, rng.uniform(0, 6)) * env(m, 0.9, 1.4, hold=True)
            add(left, pad * (0.6 - 0.1 * j) * 0.18, t)
            add(right, pad2 * (0.4 + 0.1 * j) * 0.18, t)
        # bass on every beat (tense: eighth-note pulse)
        step = beat / 2 if mood == "tense" else beat
        b = t
        while b < t + span and b < total:
            bm = int(step * 0.95 * SR)
            f = hz(key + deg - 24)
            s = tone(f, bm, (1.0, 0.4)) * env(bm, 0.01, step * 0.5)
            add(left, s * 0.32, b)
            add(right, s * 0.32, b)
            b += step
        # pluck: arpeggio of the chord tones in eighths (not in epic)
        if mood in ("warm", "playful"):
            e = beat / 2
            pat = [0, 1, 2, 1, 0, 2, 1, 2]
            p = t
            idx = 0
            while p < t + span and p < total:
                if mood == "warm" and idx % 2:
                    p += e
                    idx += 1
                    continue
                note = notes[pat[idx % len(pat)]] + 12
                pm = int(0.5 * SR)
                s = tone(hz(note), pm, (1.0, 0.5, 0.25, 0.12)) * env(pm, 0.003, 0.16)
                pan = 0.5 + 0.3 * np.sin(idx)
                add(left, s * 0.12 * (1 - pan) * 2, p)
                add(right, s * 0.12 * pan * 2, p)
                p += e
                idx += 1
        k += 1
        t += span
    # percussion
    b, i = 0.0, 0
    while b < total:
        if mood in ("playful", "warm", "tense") and i % 2 == 0 or mood == "epic" and i % 4 in (0, 3):
            km = int(0.35 * SR)
            tt = np.arange(km) / SR
            f = 50 + 90 * np.exp(-tt / 0.03)
            kick = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / (0.25 if mood == "epic" else 0.12))
            g = 0.5 if mood == "epic" else 0.35
            add(left, kick * g, b)
            add(right, kick * g, b)
        if mood in ("playful", "tense"):
            for off in (0.0, 0.5):
                hm = int(0.05 * SR)
                hat = rng.standard_normal(hm) * np.exp(-np.arange(hm) / SR / 0.012)
                hat = np.diff(hat, prepend=0)  # brighter
                add(left, hat * 0.05, b + off * beat)
                add(right, hat * 0.06, b + off * beat)
        b += beat
        i += 1
    mix = np.stack([left, right], axis=1)[: int(total * SR)]
    # fades
    fi, fo = int(0.4 * SR), int(min(2.0, total / 4) * SR)
    mix[:fi] *= np.linspace(0, 1, fi)[:, None]
    mix[-fo:] *= np.linspace(1, 0, fo)[:, None]
    return mix


def voice_envelope(path, n):
    """1 where the voice speaks, 0 in its pauses, smoothed: the bed dips under every line."""
    if not path.exists():
        return np.zeros(n)
    with wave.open(str(path)) as w:
        ch, sr = w.getnchannels(), w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    a = np.abs(a.reshape(-1, ch).mean(axis=1))
    hop = sr // 50
    frames = a[: len(a) // hop * hop].reshape(-1, hop).max(axis=1)
    on = (frames > 0.02).astype(float)
    # hold through short gaps between words, then smooth the edges
    k = 15
    on = np.convolve(on, np.ones(k), "same") > 0
    on = np.convolve(on.astype(float), np.ones(8) / 8, "same")
    tt = np.arange(n) / SR
    return np.interp(tt, np.arange(len(on)) / 50, on, right=0)


def main():
    args = sys.argv[1:]
    project = Path(args[0])

    def opt(name, default=None):
        return args[args.index(name) + 1] if name in args else default

    script = json.loads((project / "script.json").read_text(encoding="utf-8"))
    build = project / "build"
    total = float(opt("--total") or json.loads((build / "timeline.json").read_text(encoding="utf-8"))["total"])
    mood = opt("--mood") or script.get("music") or "warm"
    out = Path(opt("--out") or build / "music.wav")
    if mood == "none":
        mix = np.zeros((int(total * SR), 2))
    else:
        if mood not in MOODS:
            sys.exit(f"unknown music mood {mood!r}; use one of {', '.join(MOODS)} or none")
        seed = int(hashlib.md5((script.get("name") or project.name).encode()).hexdigest()[:8], 16)
        mix = compose(total, mood, seed)
        rms = np.sqrt(np.mean(mix ** 2)) or 1
        mix *= 10 ** (BED_DB / 20) / rms
        duck = voice_envelope(Path(opt("--voice") or build / "voice.wav"), len(mix))
        mix *= (10 ** (DUCK_DB * duck / 20))[:, None]
    pcm = (np.clip(mix, -1, 1) * 32767).astype(np.int16)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"music: {out} ({mood}, {total:.1f}s)")


if __name__ == "__main__":
    main()
