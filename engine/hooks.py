"""The parts of a song a listener knows in a second: where an editorial clip's song hook should start.

    python hooks.py <audio file> [--lyrics <file.lyrics.json>] [--title "Billie Jean"] [--hook "Billie Jean is not my lover"]

Prints JSON: a list of candidates, best first, each
    {"kind": "title" | "chorus" | "repeat" | "intro", "start": s, "end": s, "lyric": "...", "why": "..."}

- hook:   the first time the song sings the hook lyric you name (--hook), matched loosely since
          whisper mishears sung words: the surest pick when you know the song.
- title:  the line that sings the song's title, the one the song repeats most (its chorus),
          the first time it is sung: the usual hook.
- chorus: the most repeated sung lines.
- repeat: the loudest section the music itself repeats (chroma self-similarity), which works
          when the lyrics are wrong or missing.
- intro:  the instrumental opening before the first sung word, when it is long and loud enough
          to be a riff people know (Smells Like Teen Spirit, Come As You Are, Billie Jean).
Every start is moved onto the beginning of the sung phrase or the nearest attack, so the hook
opens on a downbeat instead of mid-word.

Numpy only: the audio is decoded with ffmpeg, 0.1 s frames, the first four minutes.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

SR = 22050
HOP = 2205            # 0.1 s
NFFT = 4096
FPS = SR / HOP
MAX_S = 240
SEG_S = 8             # a repeated section is at least this long
JUNK = re.compile(r"thank(s| you) for watching|subscribe|subtitles? by|amara\.org|^\W*(music|♪+)\W*$", re.I)


def load(path, max_s=MAX_S):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-t", str(max_s), "-ac", "1", "-ar", str(SR),
                        "-f", "f32le", "-"], capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(r.stdout, dtype=np.float32)


def features(y):
    """Per 0.1 s frame: a 12-bin chroma (unit length, smoothed over half a second) and loudness."""
    if len(y) < NFFT:
        y = np.pad(y, (0, NFFT - len(y)))
    frames = np.lib.stride_tricks.sliding_window_view(y, NFFT)[::HOP]
    win = np.hanning(NFFT).astype(np.float32)
    rms = np.sqrt(np.mean(frames[:, NFFT // 2 - HOP // 2: NFFT // 2 + HOP // 2] ** 2, axis=1))
    chroma = np.zeros((len(frames), 12), dtype=np.float32)
    freqs = np.fft.rfftfreq(NFFT, 1 / SR)
    keep = (freqs >= 60) & (freqs <= 4000)
    pc = (np.round(12 * np.log2(freqs[keep] / 440.0) + 69).astype(int)) % 12
    for a in range(0, len(frames), 256):  # in blocks, to keep memory small
        spec = np.abs(np.fft.rfft(frames[a:a + 256] * win, axis=1)) ** 2
        for k in range(12):
            chroma[a:a + 256, k] = spec[:, keep][:, pc == k].sum(axis=1)
    chroma = np.log1p(100 * chroma / (chroma.max() + 1e-9))
    k = 5
    chroma = np.apply_along_axis(lambda c: np.convolve(c, np.ones(k) / k, mode="same"), 0, chroma)
    chroma /= np.linalg.norm(chroma, axis=1, keepdims=True) + 1e-9
    return chroma, rms


def sections(chroma, rms):
    """Repeated sections: for each start frame, how many other places the next SEG_S seconds
    come back (clusters of high similarity), and how loud it is against the whole song."""
    n, w = len(chroma), int(SEG_S * FPS)
    if n < 3 * w:
        return []
    S = chroma @ chroma.T
    # P[t, u]: how alike the sections starting at t and at u are (mean of the diagonal stretch)
    P = np.zeros((n - w, n - w), dtype=np.float32)
    for lag in range(w, n - w):
        d = np.diagonal(S, lag)
        c = np.concatenate([[0], np.cumsum(d)])
        m = (c[w:] - c[:-w]) / w
        m = m[: n - w - lag]
        idx = np.arange(len(m))
        P[idx, idx + lag] = m
        P[idx + lag, idx] = m
    valid = P[P > 0]
    if not valid.size:
        return []
    thr = max(0.82, float(np.percentile(valid, 97)))
    above = P >= thr
    copies = (above[:, 1:] & ~above[:, :-1]).sum(axis=1) + above[:, 0]
    loud = np.convolve(rms, np.ones(w) / w, mode="valid")[: n - w] / (rms.mean() + 1e-9)
    score = copies * np.clip(loud, 0.2, 3)
    out, taken = [], np.zeros(n - w, bool)
    for t in np.argsort(-score):
        if score[t] <= 0 or len(out) >= 3:
            break
        if taken[max(0, t - w): t + w].any():
            continue
        family = np.flatnonzero(above[t]).tolist() + [int(t)]
        first = min(family)
        if taken[max(0, first - w): first + w].any():
            continue
        taken[max(0, first - w): first + w] = True
        taken[max(0, t - w): t + w] = True
        out.append({"start": first / FPS, "copies": int(copies[t]) + 1, "loud": round(float(loud[t]), 2)})
    return out


def transcribe(path, max_s=MAX_S):
    """Sung lines with the time of their first word (segment times alone often start at 0.0 while
    the singing starts 14 s later) and of every word: [[start, end, text, [[t, word], ...]], ...]. Lines whisper invents over music
    ("Thank you for watching!") are dropped."""
    from faster_whisper import WhisperModel
    model = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(str(path), language="en", word_timestamps=True, condition_on_previous_text=False)
    out = []
    for s in segs:
        if s.start > max_s:
            break
        ws = [w for w in (s.words or []) if w.word.strip()]
        text = s.text.strip()
        # singing over music often scores a high no_speech_prob, so only the text's own
        # confidence and repetitiveness say a line is invented
        if not text or JUNK.search(text) or s.avg_logprob < -1.0 or s.compression_ratio > 2.4:
            continue
        a = ws[0].start if ws else s.start
        b = ws[-1].end if ws else s.end
        # each word's time too, so a hook sung inside a long line is found where it starts
        out.append([round(a, 2), round(b, 2), text, [[round(w.start, 2), w.word.strip()] for w in ws]])
    return out


def clean_lyrics(lyrics):
    return [l for l in lyrics or [] if l[2].strip() and not JUNK.search(l[2])]


def norm(text):
    return " ".join(words(text))


def repeated_lines(lyrics):
    """Lines sung more than once (the chorus), most repeated first: [(count, first_index, text)]."""
    seen = {}
    for i, (s, e, text, *_) in enumerate(lyrics):
        k = norm(text)
        if len(k.split()) < 2:
            continue
        # near-identical lines count together ("no woman no cry" / "no woman, no cry")
        key = next((x for x in seen if x == k or (len(k) > 8 and (k in x or x in k))), k)
        seen.setdefault(key, []).append(i)
    rep = [(len(ix), ix[0], lyrics[ix[0]][2]) for ix in seen.values() if len(ix) > 1]
    return sorted(rep, key=lambda r: (-r[0], r[1]))


def words(text):
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def title_lines(lyrics, title):
    t = [w for w in words(title) if w not in ("the", "a", "an")] or words(title)
    hits = []
    for s, e, text, *_ in lyrics:
        ws = set(words(text))
        if t and sum(w in ws for w in t) >= max(1, round(0.6 * len(t))):
            hits.append((s, e, text))
    return hits


def likeness(line, hook):
    """How much a transcribed line sounds like the hook lyric, 0..1. Whisper mishears sung words
    ("Billie Jean is not my lover" comes out as "The bitter cheese, not my love"), so words count
    when they share their start, and the letters count as a whole too."""
    from difflib import SequenceMatcher
    h, l = words(hook)[:8], words(line)
    if not h or not l:
        return 0.0
    hit = sum(any(a == b or (min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a))) for b in l) for a in h)
    hs, ls = " ".join(h), " ".join(l)
    # the letters against the stretch of the line as long as the hook
    best = max(SequenceMatcher(None, hs, ls[i:i + len(hs) + 4]).ratio() for i in range(0, max(1, len(ls) - len(hs) + 1), 2))
    return max(hit / len(h), best)


def match_hook(lyrics, hook):
    """Every time the hook lyric is sung, first first: the lines that sound nearly as much like it
    as the best one does, each from the word where the hook starts. [(start, text, likeness)]."""
    scored = [(likeness(l[2], hook), l) for l in lyrics]
    top = max((v for v, _ in scored), default=0)
    if top < 0.45:
        return []
    n = len(words(hook))
    near = []
    for v, l in scored:
        if v < 0.8 * top:
            continue
        start, ws = l[0], l[3] if len(l) > 3 else []
        if len(ws) > n + 2:
            # a long line: start at the word where the stretch most like the hook begins
            best = max(range(len(ws) - n + 1), key=lambda i: (likeness(" ".join(w for _, w in ws[i:i + n]), hook), -i))
            start = ws[best][0]
        near.append((start, l[2], round(v, 2)))
    return sorted(near)


def snap(t, rms, lyrics):
    """Onto the start of a sung phrase just after t, else onto the nearest attack."""
    for s, e, text, *_ in lyrics:
        if t - 1.0 <= s <= t + 2.5:
            return max(0.0, s - 0.2)
    a, b = max(1, int((t - 0.6) * FPS)), min(len(rms) - 1, int((t + 0.6) * FPS))
    if b <= a:
        return t
    rise = np.diff(rms[a - 1: b + 1])
    return round((a + int(np.argmax(rise))) / FPS, 1)


def lyric_at(t, lyrics):
    for s, e, text, *_ in lyrics:
        if s - 0.5 <= t <= e or t <= s <= t + 3:
            return text
    return ""


def strength(t, rms, dur=4.0):
    """How loud the song is over the dur seconds from t (mean of the 0.1 s frame levels)."""
    a = int(max(0.0, t) * FPS)
    seg = rms[a:a + int(dur * FPS)]
    return float(seg.mean()) if seg.size else 0.0


def first_full(times, rms, within_db=3.0):
    """Index of the first of these sung times that is close to the loudest of them: a hook first
    sung soft (Whitney's a cappella "I will always love you", a quiet first chorus) is not the
    moment people know; the band-in chorus is. Returns (index, note for the why text)."""
    levels = [strength(t[0], rms) for t in times]
    top = max(levels) if levels else 0.0
    if top <= 0:
        return 0, ""
    floor = top * 10 ** (-within_db / 20)
    k = next(i for i, v in enumerate(levels) if v >= floor)
    if k == 0:
        return 0, ""
    soft = ", ".join(f"{times[i][0]:.1f}" for i in range(k))
    return k, f"; skipped {soft}: sung softer than the full chorus (more than {within_db:.0f} dB under the loudest time)"


def find(path, lyrics=None, title=None, hook=None):
    y = load(path)
    chroma, rms = features(y)
    lyrics = clean_lyrics(lyrics)
    rep = repeated_lines(lyrics)
    count = {norm(lyrics[i][2]): n for n, i, _ in rep}
    times = lambda text: next((n for k, n in count.items() if k == norm(text) or (len(k) > 8 and (k in norm(text) or norm(text) in k))), 1)
    out, hits, n = [], [], 0

    def add(kind, start, end, lyric, why):
        if not any(abs(start - o["start"]) < 3 for o in out):
            out.append({"kind": kind, "start": round(max(0.0, start), 1), "end": round(end, 1), "lyric": lyric, "why": why})

    if hook:
        near = match_hook(lyrics, hook)
        if near:
            # whisper invents a line over a quiet intro ("...and say no woman don't cry" at 0.0
            # while the band plays): a first time well before the music is loud is not trusted
            loud0 = np.flatnonzero(rms > 0.15 * rms.max())
            loud0 = loud0[0] / FPS if loud0.size else 0.0
            skipped = ""
            if len(near) > 1 and near[0][0] < 8 and near[0][0] <= loud0 + 1 and near[1][0] - near[0][0] > 20:
                skipped = f"; skipped {near[0][0]:.1f}, heard before the band comes in (likely invented)"
                near = near[1:]
            # the lines most like the hook (not a looser neighbour line), then the first loud one
            top = max(v for _, _, v in near)
            near = [x for x in near if x[2] >= top - 0.05]
            k, quiet = first_full(near, rms)
            s, text, v = near[k]
            later = ", ".join(f"{t:.1f}" for t, _, _ in near[k + 1:k + 6])
            add("hook", s - 0.2, s + 5, text, f"time {k + 1} of {len(near)} the song sings something like "
                f"\"{hook}\" (likeness {v}; whisper mishears sung words), the first one at full strength"
                + (f"; again at {later}" if later else "") + skipped + quiet)
    if title:
        hits = title_lines(lyrics, title)
        if hits:
            # the title line the song repeats most (its chorus), first time it is sung; a title
            # sung once is a verse line and goes after the chorus
            best = max(hits, key=lambda h: (times(h[2]), -h[0]))
            n = times(best[2])
            same = [h for h in hits if norm(h[2]) == norm(best[2])]
            best = same[first_full(same, rms)[0]] if same else best
            if n > 1:
                add("title", best[0] - 0.2, best[0] + 5, best[2], f"sings the title; this line comes {n} times (the chorus)")
    for n, i, text in rep[:2]:
        add("chorus", lyrics[i][0] - 0.2, lyrics[i][0] + 5, text, f"the most repeated sung line: {n} times")
    if title and hits and n == 1:
        add("title", best[0] - 0.2, best[0] + 5, best[2], "sings the title, but only once in what whisper heard")
    for c in sections(chroma, rms)[:2]:
        if c["copies"] > 40:  # a loop under the whole song (hip-hop): repetition says nothing
            continue
        s = snap(c["start"], rms, lyrics)
        add("repeat", s, s + SEG_S, lyric_at(s, lyrics),
            f"the music comes back {c['copies']} times here, {c['loud']}x the song's average loudness")
    loud = np.flatnonzero(rms > 0.15 * rms.max())
    a0 = loud[0] / FPS if loud.size else 0.0
    v0 = lyrics[0][0] if lyrics else None
    if v0 is not None and v0 - a0 >= 3:
        a, b = int(a0 * FPS), int(v0 * FPS)
        level = float(rms[a:b].mean() / (rms.mean() + 1e-9))
        if level >= 0.5:
            add("intro", a0, v0, "", f"{v0 - a0:.0f} s of music before the first sung word, {level:.2f}x average "
                "loudness: use it when the song is known for this riff or intro")
    return out


def main(argv):
    def opt(name):
        if name in argv:
            i = argv.index(name)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
    lyr, title, hook = opt("--lyrics"), opt("--title"), opt("--hook")
    path = Path(argv[0])
    if not lyr and path.with_suffix(".lyrics.json").exists():
        lyr = path.with_suffix(".lyrics.json")
    lyrics = json.loads(Path(lyr).read_text(encoding="utf-8")) if lyr else []
    print(json.dumps(find(path, lyrics, title, hook), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
