"""Google Gemini TTS (Google AI Studio key): a free preview voice, or the real voice when a
clip's tts.provider is "gemini".

    python gemini_tts.py "<text>" out.wav     quick test with the profile's voice

The key is GEMINI_API_KEY: an environment variable or a Windows user variable (the Studio's
settings save it there). Gemini returns no word timings, so callers place the words themselves.
The free tier allows only a few requests a day, so the preview asks once for the whole script.
"""
import base64
import hashlib
import re
import difflib
import json
import os
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODELS = "https://generativelanguage.googleapis.com/v1beta/models"
VAR = "GEMINI_API_KEY"
USAGE = Path.home() / ".explainer" / "gemini_usage.json"
DAILY_LIMIT = 10  # a guess at the free tier's requests a day; profile tts.gemini.daily_limit overrides


def user_var(name):
    """An environment variable, else the Windows user variable of that name (set after this
    program started, so not in os.environ yet)."""
    value = os.environ.get(name)
    if value or sys.platform != "win32":
        return value
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def api_key():
    return user_var(VAR)


class GeminiError(RuntimeError):
    pass


def _post(body, key, timeout=180):
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        if e.code == 429:
            mark_out()
            raise GeminiError("Gemini: ใช้โควตาฟรีวันนี้หมดแล้ว (429)") from None
        raise GeminiError(f"Gemini HTTP {e.code}: {detail}") from None


def check_key(key):
    """True when Google accepts the key (lists models; costs nothing)."""
    req = urllib.request.Request(MODELS, headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=20):
            return True
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            return False
        raise


def _wav_from_pcm(pcm, rate=24000):
    head = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    return head + b"data" + struct.pack("<I", len(pcm)) + pcm


def speak(text, out_wav, voice="Charon", model="gemini-3.8-flash-tts", style=None):
    """Read text aloud into out_wav (24 kHz mono 16-bit)."""
    key = api_key()
    if not key:
        raise GeminiError(f"{VAR} is not set")
    part = {"type": "text", "text": text}
    if style:
        part["annotations"] = [{"type": "speech_metadata", "style": style}]
    body = {"model": model, "input": [{"type": "user_input", "content": [part]}],
            "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": voice}]}}
    data = _post(body, key)
    audio = [c for s in data.get("steps", []) if s.get("type") == "model_output"
             for c in s.get("content", []) if c.get("type") == "audio"]
    if not audio:
        raise GeminiError("Gemini returned no audio: " + json.dumps(data)[:300])
    raw = base64.b64decode(audio[-1]["data"])
    mime = audio[-1].get("mime_type") or audio[-1].get("mimeType") or ""
    if raw[:4] != b"RIFF":  # headerless PCM (audio/l16)
        rate = 24000
        if "rate=" in mime:
            rate = int(mime.split("rate=")[1].split(";")[0])
        raw = _wav_from_pcm(raw, rate)
    Path(out_wav).write_bytes(raw)
    record()
    return out_wav


# Daily request count. Google resets the free quota at midnight Pacific time (15:00 in Thailand,
# 14:00 while the US is on summer time), so the count goes by the Pacific date.
def _nth_sunday(year, month, n):
    import datetime as dt
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(6 - d.weekday()) % 7 + 7 * (n - 1))
    return d


def _pacific_offset(ts):
    import datetime as dt
    utc = dt.datetime.fromtimestamp(ts, dt.timezone.utc).replace(tzinfo=None)
    start = dt.datetime.combine(_nth_sunday(utc.year, 3, 2), dt.time(10))  # 02:00 PST
    end = dt.datetime.combine(_nth_sunday(utc.year, 11, 1), dt.time(9))    # 02:00 PDT
    return -7 if start <= utc < end else -8


def quota_day(ts=None):
    import datetime as dt
    ts = time.time() if ts is None else ts
    return dt.datetime.fromtimestamp(ts + _pacific_offset(ts) * 3600, dt.timezone.utc).date().isoformat()


def _load_usage():
    try:
        return json.loads(USAGE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_usage(data):
    USAGE.parent.mkdir(parents=True, exist_ok=True)
    tmp = USAGE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, USAGE)


def record(ts=None):
    """One request that Gemini answered with audio."""
    data = _load_usage()
    data["calls"] = (data.get("calls", []) + [ts or time.time()])[-200:]
    _save_usage(data)


def mark_out():
    """Gemini said the quota is used up (429) for today."""
    data = _load_usage()
    data["out_day"] = quota_day()
    _save_usage(data)


def usage(limit=DAILY_LIMIT):
    """{"used", "limit", "out", "resets"}: requests made today (Pacific date), whether Gemini
    already refused, and when the quota resets (epoch seconds)."""
    import datetime as dt
    data, now = _load_usage(), time.time()
    today = quota_day(now)
    used = sum(1 for t in data.get("calls", []) if quota_day(t) == today)
    out = data.get("out_day") == today
    midnight = dt.datetime.fromisoformat(today).replace(tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
    resets = midnight.timestamp() - _pacific_offset(now) * 3600
    return {"used": max(used, limit) if out else used, "limit": limit, "out": out or used >= limit,
            "resets": resets}


def wav_seconds(path):
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def silences(wav, noise="-35dB", min_len=0.22):
    """(start, end) of every pause in a recording."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", f"silencedetect=n={noise}:d={min_len}",
                          "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    out, start = [], None
    for line in log.splitlines():
        if "silence_start:" in line:
            start = float(line.split("silence_start:")[1].split()[0])
        elif "silence_end:" in line and start is not None:
            out.append((max(0.0, start), float(line.split("silence_end:")[1].split()[0])))
            start = None
    return out


def take(says, cfg, cache, also=()):
    """The whole script read by Gemini in one request (the free tier allows only a few a day),
    cut into one (start, end) span per line at the pauses between lines. Cached by text and voice.
    Returns (wav, spans). A take already made in one of the `also` folders is copied, not asked again."""
    key = hashlib.sha256(json.dumps([says, cfg], ensure_ascii=False).encode()).hexdigest()[:16]
    wav = cache / f"gemini-{key}.wav"
    for d in also:
        other = Path(d) / wav.name
        if not wav.exists() and other.exists() and other.stat().st_size > 1000:
            wav.write_bytes(other.read_bytes())
    if not (wav.exists() and wav.stat().st_size > 1000):
        tmp = wav.with_suffix(".part.wav")
        speak("\n\n".join(says), tmp, cfg.get("voice", "Charon"), cfg.get("model", "gemini-3.8-flash-tts"), cfg.get("style"))
        os.replace(tmp, wav)
    total = wav_seconds(wav)
    gaps = silences(wav)
    head = gaps[0][1] if gaps and gaps[0][0] < 0.05 else 0.0
    tail = gaps[-1][0] if gaps and gaps[-1][1] > total - 0.05 else total
    inner = [g for g in gaps if head < g[0] and g[1] < tail]
    spans = align_lines(wav, says, inner, head, tail)
    return wav, spans or split_lines([max(1, len(s)) for s in says], inner, head, tail)


def _bare(text):
    return re.sub(r"[\s\W\d]", "", text)


def heard(wav):
    """Every Thai character whisper hears in the take, with its time: [[char, t], ...].
    Cached next to the take (about a minute of CPU for a two-minute clip); [] when whisper fails."""
    cached = wav.with_suffix(".heard.json")
    if cached.exists():
        return json.loads(cached.read_text(encoding="utf-8"))
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = model.transcribe(str(wav), language="th", word_timestamps=True, condition_on_previous_text=False)
        out = []
        for seg in segs:
            for w in seg.words or []:
                txt = _bare(w.word)
                out += [[c, round(w.start + (w.end - w.start) * k / len(txt), 3)] for k, c in enumerate(txt)]
    except Exception as e:  # no whisper here: the pause-length split still works
        print(f"whisper: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    cached.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def matched(wav, S, min_run=3):
    """{index in S: time} for the script characters whisper heard, from runs of at least
    `min_run` characters in a row only. A lone matched vowel is usually a stray hit on a word
    whisper misheard (numbers read as words, English names): one such hit once stretched a line
    over the next line's first words and every picture after it came late. None: nothing heard."""
    chars = heard(wav)
    T = "".join(c for c, _ in chars)
    if not S or not T:
        return None
    at = {}
    for a, b, n in difflib.SequenceMatcher(None, S, T, autojunk=False).get_matching_blocks():
        if n >= min_run:
            for k in range(n):
                at[a + k] = chars[b + k][1]
    return at


def char_anchors(wav, says, spans):
    """Per line, [(index in say, seconds after the line's span start)] for characters whisper
    heard, increasing in time, so a line's cues can follow the real speech instead of an even
    spread. Empty lists when whisper heard nothing."""
    S = "".join(_bare(s) for s in says)
    at = matched(wav, S) or {}
    out, pos = [], 0
    for say, (a, b) in zip(says, spans):
        idx = [k for k, c in enumerate(say) if _bare(c)]
        pts = []
        for j, k in enumerate(idx):
            t = at.get(pos + j)
            if t is not None and a - 0.1 <= t <= b + 0.1 and (not pts or t > pts[-1][1] + a):
                pts.append((k, max(0.0, t - a)))
        out.append(pts)
        pos += len(idx)
    return out


def align_lines(wav, says, pauses, head, tail, min_match=0.3):
    """Cut the take where each line really ends: whisper's characters are matched to the script's
    (difflib), which gives when each line's last and the next line's first word are spoken, and
    the cut goes in the pause between them (else halfway). A take cut only by pause lengths can
    put a sentence's end into the next line, and the song breaks then land mid-sentence.
    Returns one (start, end) per line, or None when too little of the script was heard."""
    if len(says) == 1:
        return [(head, tail)]
    script = [_bare(s) for s in says]
    S = "".join(script)
    at = matched(wav, S)
    if at is None or len(at) < min_match * len(S):
        return None
    firsts, lasts, pos = [], [], 0
    for line in script:
        idx = [at[j] for j in range(pos, pos + len(line)) if j in at]
        firsts.append(idx[0] if idx else None)
        lasts.append(idx[-1] if idx else None)
        pos += len(line)
    cuts = []
    for i in range(len(says) - 1):
        a, b = lasts[i], firsts[i + 1]
        if a is None or b is None or b < a:
            return None
        lo = cuts[-1][1] if cuts else head
        # the pause between the two words, the longest if several; else cut halfway
        # (a pause may run past b: whisper often stamps a line's first word a little early)
        between = [g for g in pauses if a - 0.15 <= g[0] <= b + 0.35 and g[0] > lo]
        g = max(between, key=lambda g: g[1] - g[0]) if between else ((a + b) / 2, (a + b) / 2)
        cuts.append(g)
    out, start = [], head
    for g in cuts:
        out.append((start, g[0]))
        start = g[1]
    out.append((start, tail))
    return out if all(b - a > 0.3 for a, b in out) else None


def split_lines(sizes, pauses, head, tail, weight=4.0):
    """Pick the pauses between lines: a reader pauses longest at a paragraph break, so choose
    len(sizes)-1 pauses (in order) that are long and leave each line about as long as its share
    of the characters. Dynamic programming over the pauses; returns one (start, end) per line."""
    n, m = len(sizes), len(pauses)
    if n == 1:
        return [(head, tail)]
    total, rate = sum(sizes), (tail - head) / sum(sizes)
    want = [s * rate for s in sizes]

    def miss(k, a, b):  # how far line k (spoken a..b) is from its expected length
        return ((b - a) - want[k]) ** 2 / max(want[k], 0.5) ** 2

    if m < n - 1:  # too few pauses: cut where the characters say
        out, t = [], head
        for w in want:
            out.append((t, t + w))
            t += w
        return out
    INF = float("inf")
    # best[k][j]: cost of lines 0..k when line k ends at pause j
    best = [[INF] * m for _ in range(n - 1)]
    back = [[-1] * m for _ in range(n - 1)]
    for j in range(m):
        best[0][j] = miss(0, head, pauses[j][0]) - weight * (pauses[j][1] - pauses[j][0])
    for k in range(1, n - 1):
        for j in range(k, m):
            g = pauses[j]
            for i in range(k - 1, j):
                c = best[k - 1][i]
                if c == INF:
                    continue
                c += miss(k, pauses[i][1], g[0]) - weight * (g[1] - g[0])
                if c < best[k][j]:
                    best[k][j], back[k][j] = c, i
    last = min(range(n - 2, m), key=lambda j: best[n - 2][j] + miss(n - 1, pauses[j][1], tail))
    picks = [last]
    for k in range(n - 2, 0, -1):
        picks.append(back[k][picks[-1]])
    picks.reverse()
    out, start = [], head
    for j in picks:
        out.append((start, pauses[j][0]))
        start = pauses[j][1]
    out.append((start, tail))
    return out


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import load_profile
    cfg = load_profile()["tts"].get("gemini", {})
    speak(sys.argv[1], sys.argv[2], cfg.get("voice", "Charon"), cfg.get("model", "gemini-3.8-flash-tts"), cfg.get("style"))
    print("wrote", sys.argv[2])
