"""Build the sound-effect library that sfx.py plays, with Earshot (github.com/Leonxlnx/earshot).

    python sfx_lib.py            (re)make every kind
    python sfx_lib.py hit pop    only these kinds

Earshot makes each sound from a design in its catalogue, TAKES takes per kind, so repeated
events don't sound identical. The takes are trimmed to the kind's length, faded out, and saved
as 16-bit stereo 48 kHz WAVs in engine/sfx_lib/<kind>/<n>.wav. sfx.py plays these and falls back
to its own synthesis for a kind with no files, so Earshot is needed only to rebuild the library.

Earshot lives in its own venv: EARSHOT=<path to earshot.exe>, or ~/.explainer/earshot-venv.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

LIB = Path(__file__).resolve().parent / "sfx_lib"
SR = 48000
TAKES = 4
# kind -> (Earshot catalogue design, longest it may run in seconds)
DESIGNS = {
    "whoosh": ("whoosh/fast", 0.6),
    "pop": ("ui_pop/soft", 0.3),
    "click": ("click/thock", 0.2),
    "tick": ("tick/soft", 0.1),
    "hit": ("boom/deep", 0.8),
    "growl": ("recipe:zombie_groan", 1.6),
    "step": ("step/heels", 0.4),
    "drone": ("drone/dark", 2.5),
    "ring": ("phone/ring", 1.7),
    "bang": ("impact/slam", 0.6),
    "tear": ("paper/rip", 0.9),
    # the moods' sounds (editorial.html MOODS): a soft cut, a low sad boom, a big hype hit, a chime
    "whoosh_soft": ("whoosh/soft", 0.6),
    "boom_low": ("fall/sub", 1.5),
    "impact": ("slam/title", 0.6),
    "ding": ("success/rise", 0.8),
    # the viral style (viral.html): a bottle pop opens every clip, marks and punches have their own
    "bottle_open": ("cork/bottle", 0.8),
    "mark_circle": ("teleport/in", 0.8),
    "mark_ring": ("gem/sparkle", 0.9),
    "mark_arrow": ("arrow/hit", 0.45),
    "riser": ("rise/reverse", 1.5),
    "punch_hit": ("hit/crit", 0.6),
    "freeze_hit": ("boom/deep", 0.6),
    "swish": ("swish/fast", 0.4),
    "heart_pop": ("like/pop", 0.3),
    "sparkle": ("gem/sparkle", 0.9),
}


def earshot_exe():
    exe = os.environ.get("EARSHOT") or str(Path.home() / ".explainer" / "earshot-venv" / "Scripts" / "earshot.exe")
    if not Path(exe).exists():
        sys.exit(f"Earshot not found at {exe}: pip install it in that venv or set EARSHOT")
    return exe


def read_wav(path):
    with wave.open(str(path)) as w:
        ch, width, n = w.getnchannels(), w.getsampwidth(), w.getnframes()
        if w.getframerate() != SR:
            sys.exit(f"{path}: expected {SR} Hz")
        raw = np.frombuffer(w.readframes(n), np.uint8)
    if width == 3:  # 24-bit little-endian -> int32
        b = raw.reshape(-1, 3).astype(np.int32)
        x = (b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16))
        x = np.where(x & 0x800000, x - 0x1000000, x) / 8388608.0
    elif width == 2:
        x = np.frombuffer(raw.tobytes(), np.int16) / 32768.0
    else:
        sys.exit(f"{path}: unsupported sample width {width}")
    x = x.reshape(-1, ch)
    return np.repeat(x, 2, axis=1) if ch == 1 else x[:, :2]


def write_wav(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def trim(x, longest):
    """Cut a take to its kind's length with a short fade, so a long drone or groan
    stays a sound effect rather than a bed."""
    n = min(len(x), int(longest * SR))
    x = x[:n].copy()
    fade = min(n, int(0.08 * SR))
    if n == int(longest * SR) and fade:
        x[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return x


def make(kind, exe):
    design, longest = DESIGNS[kind]
    with tempfile.TemporaryDirectory() as tmp:
        args = [exe, "make", "-o", str(Path(tmp) / "t.wav"), "--n", str(TAKES)]
        args += ["--recipe", design.split(":", 1)[1]] if design.startswith("recipe:") else ["--sound", design]
        p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
        files = sorted(Path(tmp).glob("t_*.wav"))
        if p.returncode or not files:
            sys.exit(f"{kind}: earshot failed: {(p.stderr or p.stdout)[-400:]}")
        out = LIB / kind
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        for i, f in enumerate(files, 1):
            write_wav(out / f"{i}.wav", trim(read_wav(f), longest))
    print(f"{kind}: {design} x{len(files)}")


def main():
    kinds = sys.argv[1:] or list(DESIGNS)
    bad = [k for k in kinds if k not in DESIGNS]
    if bad:
        sys.exit(f"unknown kinds: {bad}; known: {list(DESIGNS)}")
    exe = earshot_exe()
    for k in kinds:
        make(k, exe)


if __name__ == "__main__":
    main()
