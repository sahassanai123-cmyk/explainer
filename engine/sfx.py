"""Synthesise the sound-effects track from <project>/build/sfx.json into sfx.wav.

    python sfx.py <project_dir>
    python sfx.py <project_dir> --build <dir>   (read and write in another folder, e.g. the studio preview)

Each kind plays a take from sfx_lib/ (made with Earshot by sfx_lib.py) when it has one, else a
sound generated in code; a seeded random take, pitch or pan per event keeps repeats different.
"""
import json
import sys
import wave

import numpy as np
from pathlib import Path

from common import build_dir

SR = 48000
PEAK_DB = -12.0  # effects under the voice before the final loudnorm (-20 was too quiet to hear)


def env(n, attack, decay):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-np.maximum(t - attack, 0) / decay)


def lowpass(x, cutoff):
    """One-pole low-pass with a per-sample cutoff (Hz)."""
    a = np.exp(-2 * np.pi * np.asarray(cutoff) / SR) * np.ones_like(x)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc = (1 - a[i]) * x[i] + a[i] * acc
        y[i] = acc
    return y


def whoosh(rng):
    n = int(0.42 * SR)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal(n)
    # cutoff sweeps up to the peak and back down, like air passing by
    sweep = 300 + 5200 * np.sin(np.pi * t) ** 2
    body = lowpass(noise, sweep) - lowpass(noise, sweep * 0.25)
    shape = np.sin(np.pi * t) ** 1.6 * (1 - 0.35 * t)
    return body * shape, (t - 0.5) * 1.2  # pan travels left to right


def pop(rng):
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    f0 = rng.uniform(520, 760)
    freq = f0 * (1 + 1.4 * np.exp(-t / 0.012))  # quick downward chirp
    tone = np.sin(2 * np.pi * np.cumsum(freq) / SR)
    click = rng.standard_normal(n) * np.exp(-t / 0.0015) * 0.4
    return (tone * env(n, 0.002, 0.035) + click), 0.0


def click(rng):
    n = int(0.08 * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    hi = noise - lowpass(noise, 2500)
    thump = np.sin(2 * np.pi * rng.uniform(110, 140) * t)
    return hi * np.exp(-t / 0.004) * 0.7 + thump * env(n, 0.001, 0.02), rng.uniform(-0.2, 0.2)


def tick(rng):
    n = int(0.03 * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * rng.uniform(1900, 2300) * t) * np.exp(-t / 0.006), 0.0


def hit(rng):
    n = int(0.6 * SR)
    t = np.arange(n) / SR
    freq = 48 + 70 * np.exp(-t / 0.03)
    sub = np.sin(2 * np.pi * np.cumsum(freq) / SR)
    return sub * env(n, 0.003, 0.22) * 1.4, 0.0


def growl(rng):
    # a zombie groan: low filtered noise with a slow, uneven tremolo
    n = int(1.1 * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    body = lowpass(noise, 380) - lowpass(noise, 70)
    buzz = np.sin(2 * np.pi * np.cumsum(rng.uniform(62, 78) * (1 - 0.2 * t)) / SR)
    trem = 0.6 + 0.4 * np.sin(2 * np.pi * rng.uniform(7, 10) * t + 3 * np.sin(2 * np.pi * 1.3 * t))
    return (body * 3 + buzz * 0.5) * trem * env(n, 0.12, 0.5), rng.uniform(-0.3, 0.3)


def step(rng):
    n = int(0.14 * SR)
    t = np.arange(n) / SR
    thump = np.sin(2 * np.pi * np.cumsum(90 + 60 * np.exp(-t / 0.01)) / SR)
    scuff = lowpass(rng.standard_normal(n), 1800) * np.exp(-t / 0.02)
    return thump * env(n, 0.002, 0.04) + scuff * 0.5, rng.uniform(-0.4, 0.4)


def drone(rng):
    # a dark rising pad under tense moments
    n = int(2.5 * SR)
    t = np.arange(n) / SR
    f = 55 * (1 + 0.06 * t)
    pad = sum(np.sin(2 * np.pi * np.cumsum(f * k) / SR) / k for k in (1, 1.5, 2.02))
    shape = np.clip(t / 1.6, 0, 1) * np.clip((2.5 - t) / 0.4, 0, 1)
    return pad * shape, 0.0


def ring(rng):
    # a loud phone ringtone: two quick warbling bursts
    n = int(1.6 * SR)
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * 1320 * t) * (np.sin(2 * np.pi * 20 * t) > 0) + 0.6 * np.sin(2 * np.pi * 1760 * t)
    gate = (((t % 0.8) < 0.5)).astype(float)
    return tone * gate * env(n, 0.005, 2.0), 0.0


def bang(rng):
    # a fist on a door: wooden thud with a short rattle
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    thud = np.sin(2 * np.pi * np.cumsum(70 + 90 * np.exp(-t / 0.015)) / SR) * env(n, 0.002, 0.08)
    rattle = (rng.standard_normal(n) - lowpass(rng.standard_normal(n), 900)) * np.exp(-t / 0.05) * 0.5
    return thud * 1.5 + rattle, rng.uniform(-0.2, 0.2)


def tear(rng):
    """Paper ripping: a dense crackle of short noise grains, brightest at the start."""
    n = int(0.55 * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for start in np.sort(rng.uniform(0, 0.45, 260)):
        k = int(start * SR)
        m = int(rng.uniform(0.002, 0.009) * SR)
        if k + m >= n:
            continue
        grain = rng.standard_normal(m) * np.hanning(m) * rng.uniform(0.3, 1.0)
        out[k:k + m] += grain
    body = out - lowpass(out, 900)             # keep the papery highs
    shape = np.exp(-t / 0.28) * (1 - np.exp(-t / 0.004))
    return body * shape * 1.4, (t / 0.55 - 0.5) * 0.6


SOUNDS = {"whoosh": whoosh, "pop": pop, "click": click, "tick": tick, "hit": hit,
          "growl": growl, "step": step, "drone": drone, "ring": ring, "bang": bang, "tear": tear}
LEVEL = {"whoosh": 0.8, "pop": 0.7, "click": 0.6, "tick": 0.25, "hit": 1.0,
         "growl": 0.9, "step": 0.45, "drone": 0.5, "ring": 0.6, "bang": 1.0, "tear": 0.9}
# the moods' kinds: their Earshot takes, else the nearest synthesised sound
for _k, (_like, _lvl) in {"whoosh_soft": ("whoosh", 0.6), "boom_low": ("hit", 0.9),
                          "impact": ("hit", 1.0), "ding": ("pop", 0.6),
                          # viral.html
                          "bottle_open": ("pop", 0.9), "mark_circle": ("pop", 0.7), "mark_ring": ("pop", 0.6),
                          "mark_arrow": ("whoosh", 0.75), "riser": ("whoosh", 0.6), "punch_hit": ("hit", 1.0),
                          "freeze_hit": ("hit", 0.95), "swish": ("whoosh", 0.55), "heart_pop": ("pop", 0.8),
                          "sparkle": ("pop", 0.5)}.items():
    SOUNDS.setdefault(_k, SOUNDS[_like])
    LEVEL.setdefault(_k, _lvl)


# recorded-style takes made with Earshot (sfx_lib.py); a kind with none is synthesised above
LIB = Path(__file__).resolve().parent / "sfx_lib"
_takes = {}


def takes(kind):
    if kind not in _takes:
        _takes[kind] = []
        for f in sorted((LIB / kind).glob("*.wav")) if (LIB / kind).is_dir() else []:
            with wave.open(str(f)) as w:
                if w.getframerate() == SR and w.getsampwidth() == 2 and w.getnchannels() == 2:
                    _takes[kind].append(np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2) / 32768.0)
    return _takes[kind]


def render(kind, rng):
    """One event as stereo samples, peak 1: a library take with a slight random pan,
    else the synthesised sound panned by its own law."""
    lib = takes(kind)
    if lib:
        st = lib[int(rng.integers(len(lib)))].copy()
        p = rng.uniform(-0.15, 0.15)
        st[:, 0] *= np.sqrt(1 - p)
        st[:, 1] *= np.sqrt(1 + p)
        return st / (np.max(np.abs(st)) + 1e-9)
    sig, pan = SOUNDS[kind](rng)
    sig = sig / (np.max(np.abs(sig)) + 1e-9)
    pan = np.clip(pan, -1, 1) * np.ones(len(sig))
    return np.stack([sig * np.sqrt((1 - pan) / 2), sig * np.sqrt((1 + pan) / 2)], axis=1)


def main():
    BUILD = Path(sys.argv[sys.argv.index("--build") + 1]) if "--build" in sys.argv else build_dir(sys.argv[1])
    data = json.loads((BUILD / "sfx.json").read_text(encoding="utf-8"))
    total = int(data["total"] * SR) + SR
    out = np.zeros((total, 2))
    for i, ev in enumerate(data["events"]):
        rng = np.random.default_rng(1000 + i)
        st = render(ev["kind"], rng) * LEVEL[ev["kind"]] * ev.get("gain", 1)
        start = int(ev["t"] * SR)
        end = min(start + len(st), total)
        out[start:end] += st[:end - start]
    out = out[: int(data["total"] * SR)]
    out *= 10 ** (PEAK_DB / 20) / (np.max(np.abs(out)) + 1e-9)
    pcm = (out * 32767).astype(np.int16)
    with wave.open(str(BUILD / "sfx.wav"), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"sfx: {len(data['events'])} events")


if __name__ == "__main__":
    main()
