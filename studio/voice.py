"""Free preview voice for the studio, so a script can be heard before any credits are spent.

    python voice.py <project_dir>   -> <project>/build/preview/timeline.json + voice.wav

One edge-tts request per line, cached by its text and voice, so editing a line
re-voices only that line. The free edge endpoint refuses bursts of requests; a
line it refuses is read by Google Translate's voice (gTTS, also free, no word
timings) and edge is tried again on the next run. Only when both fail does a
line get silence of its estimated length (marked "silent" in the timeline).
"""
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "engine"))
from common import ensure_ffmpeg, load_profile, load_script  # noqa: E402
from tts import LEAD_IN, TAIL, char_times, duration, edge, line_voice, song_hold  # noqa: E402
import gemini_tts  # noqa: E402

GAP = 0.15  # pause between lines; the real voice reads the whole script in one breath


@contextmanager
def only_one(build):
    """The studio and snap.py (run by Claude) may both voice a project at once; take turns."""
    if sys.platform != "win32":
        yield
        return
    import msvcrt
    with open(build / ".lock", "a+") as f:
        for _ in range(240):
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.5)
        try:
            yield
        finally:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass


def playable(mp3):
    try:
        return duration(mp3) > 0
    except Exception:
        return False


def edge_line(text, cfg, mp3, js):
    """edge-tts for one line, written under temporary names so a failed or interrupted
    request never leaves a broken file in the cache."""
    tmp = mp3.with_suffix(".part")
    try:
        pieces = asyncio.run(edge(text, cfg, tmp, tries=1))
        if not playable(tmp):
            raise RuntimeError("empty audio")
        os.replace(tmp, mp3)
        js.write_text(json.dumps(pieces, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception as e:
        print(f"edge-tts: {type(e).__name__}", file=sys.stderr)
        tmp.unlink(missing_ok=True)
        return False


def gtts_line(text, cache, cps):
    """Google Translate's Thai voice for one line, cached; None when it fails too.
    It speaks slowly, so it is sped up to the profile's speaking rate."""
    mp3 = cache / ("gtts-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16] + ".mp3")
    if mp3.exists() and playable(mp3):
        return mp3
    tmp = mp3.with_suffix(".part")
    try:
        from gtts import gTTS
        slow = tmp.with_suffix(".slow.mp3")
        gTTS(text, lang="th").save(str(slow))
        if not playable(slow):
            raise RuntimeError("empty audio")
        tempo = min(1.6, max(1.0, duration(slow) / (len(text) / cps)))
        subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(slow), "-filter:a", f"atempo={tempo:.3f}",
                               "-f", "mp3", str(tmp)])
        slow.unlink(missing_ok=True)
        os.replace(tmp, mp3)
        return mp3
    except Exception as e:
        print(f"gTTS: {type(e).__name__}", file=sys.stderr)
        tmp.unlink(missing_ok=True)
        return None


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


def gemini_take(script, cfg, cache):
    """The whole script read by Gemini in one request (the free tier allows only a few a day),
    cut into one (start, end) span per line at the pauses between lines. Cached by text and voice."""
    says = [l["say"] for l in script["lines"]]
    key = hashlib.sha256(json.dumps([says, cfg], ensure_ascii=False).encode()).hexdigest()[:16]
    wav = cache / f"gemini-{key}.wav"
    if not (wav.exists() and playable(wav)):
        tmp = wav.with_suffix(".part.wav")
        gemini_tts.speak("\n\n".join(says), tmp, cfg.get("voice", "Charon"), cfg.get("model", "gemini-3.8-flash-tts"), cfg.get("style"))
        os.replace(tmp, wav)
    total = duration(wav)
    gaps = silences(wav)
    head = gaps[0][1] if gaps and gaps[0][0] < 0.05 else 0.0
    tail = gaps[-1][0] if gaps and gaps[-1][1] > total - 0.05 else total
    inner = [g for g in gaps if head < g[0] and g[1] < tail]
    return wav, split_lines([max(1, len(s)) for s in says], inner, head, tail)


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


def make_gemini(project, script, tts, build):
    """Preview voice from Gemini: the one take, cut per line, laid out like the real voice
    (short gaps, song breaks). Characters are spread evenly over each line."""
    cfg = tts.get("gemini", {})
    cache = build / "lines"
    wav, spans = gemini_take(script, cfg, cache)
    lines, t, filt = [], LEAD_IN, []
    for i, (l, (a, b)) in enumerate(zip(script["lines"], spans)):
        d = max(0.2, b - a)
        n = max(1, len(l["say"]))
        charT = [t + k * d / n for k in range(len(l["say"]))]
        lines.append({"say": l["say"], "start": 0.0 if i == 0 else t - 0.12, "charT": charT, "silent": False})
        filt.append(f"[s{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,aresample=48000,adelay={int(t * 1000)}:all=1[a{i}]")
        t += d + GAP
        if song_hold(l):
            hold, fade = song_hold(l)
            lines[-1]["song"] = {"at": t, "hold": hold, "fade": fade}
            t += hold
    total = t - GAP + TAIL
    for i, l in enumerate(lines):
        l["end"] = lines[i + 1]["start"] if i + 1 < len(lines) else total
    n = len(lines)
    graph = f"[0:a]asplit={n}" + "".join(f"[s{i}]" for i in range(n)) + ";" + ";".join(filt) + ";" \
        + "".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:normalize=0,apad=whole_dur={total}[out]"
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-filter_complex", graph,
                           "-map", "[out]", "-ac", "2", "-t", str(total), str(build / "voice.wav")])
    return lines, total


def make(project):
    project = Path(project)
    profile, script = load_profile(), load_script(project)
    tts0 = {**profile["tts"], **script.get("tts", {})}
    failed_at = None
    if tts0.get("preview") == "gemini" and gemini_tts.api_key():
        build = project / "build" / "preview"
        (build / "lines").mkdir(parents=True, exist_ok=True)
        try:
            lines, total = make_gemini(project, script, tts0, build)
            finish(project, script, build, lines, total, "gemini")
            return
        except Exception as e:  # out of quota or offline: the free Edge voice instead
            print(f"gemini: {e}; using the Edge voice", file=sys.stderr)
            failed_at = time.time()
    tts = {**profile["tts"], **script.get("tts", {}), "provider": "edge"}
    cps = tts.get("chars_per_sec", 13)
    cast = script.get("cast", {})
    build = project / "build" / "preview"
    cache = build / "lines"
    cache.mkdir(parents=True, exist_ok=True)

    parts, lines, t = [], [], LEAD_IN
    edge_ok = True
    for i, l in enumerate(script["lines"]):
        cfg = line_voice(tts, cast, l)
        key = hashlib.sha256(json.dumps([l["say"], "edge", cfg], ensure_ascii=False).encode()).hexdigest()[:16]
        mp3, js = cache / f"{key}.mp3", cache / f"{key}.json"
        if not (mp3.exists() and js.exists()) and edge_ok:
            # refused or offline: the rest of this run uses gTTS
            edge_ok = edge_line(l["say"], cfg, mp3, js)
        pieces = json.loads(js.read_text(encoding="utf-8")) if mp3.exists() and js.exists() else None
        if pieces is None:
            mp3 = gtts_line(l["say"], cache, cps)
        silent = mp3 is None
        if silent:
            d = len(l["say"]) / cps
            charT = [t + k / cps for k in range(len(l["say"]))]
        else:
            d = duration(mp3)
            # gTTS gives no timings: spread the characters evenly over the line
            rel = char_times(l["say"], pieces) if pieces else [k * d / max(1, len(l["say"])) for k in range(len(l["say"]))]
            charT = [t + x for x in rel]
            parts.append((mp3, t))
        lines.append({"say": l["say"], "start": 0.0 if i == 0 else t - 0.12, "charT": charT, "silent": silent})
        t += d + GAP
        if song_hold(l):  # the voice stops while the song's hook plays (editorial style)
            hold, fade = song_hold(l)
            lines[-1]["song"] = {"at": t, "hold": hold, "fade": fade}
            t += hold
    total = t - GAP + TAIL
    for i, l in enumerate(lines):
        l["end"] = lines[i + 1]["start"] if i + 1 < len(lines) else total

    # place every voiced line at its start time on one track
    inputs, filt = ["-f", "lavfi", "-t", str(total), "-i", "anullsrc=r=48000:cl=stereo"], []
    for k, (mp3, start) in enumerate(parts, 1):
        inputs += ["-i", str(mp3)]
        filt.append(f"[{k}:a]aresample=48000,adelay={int(start * 1000)}:all=1[a{k}]")
    filt.append("[0:a]" + "".join(f"[a{k}]" for k in range(1, len(parts) + 1))
                + f"amix=inputs={len(parts) + 1}:normalize=0:duration=first[out]")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
                           "-map", "[out]", "-ac", "2", str(build / "voice.wav")])
    finish(project, script, build, lines, total, "edge", failed_at)


def finish(project, script, build, lines, total, provider, gemini_failed_at=None):
    """Write the preview timeline, and mix song hooks (editorial style) into the voice track."""
    (build / "timeline.json").write_text(
        json.dumps({"digest": "preview", "provider": provider, "total": total, "lines": lines,
                    **({"gemini_failed_at": gemini_failed_at} if gemini_failed_at else {})},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    if any(l.get("song") for l in lines):
        # song hooks go into the preview's voice track, so the preview plays them too
        engine = Path(__file__).resolve().parent.parent / "engine"
        subprocess.check_call([sys.executable, str(engine / "songs.py"), str(project),
                               "--timeline", str(build / "timeline.json"), "--build", str(build)], cwd=engine)
        raw = build / "voice-only.wav"
        os.replace(build / "voice.wav", raw)
        subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-i", str(build / "songs.wav"),
                               "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0:duration=first[out]",
                               "-map", "[out]", "-ac", "2", str(build / "voice.wav")])
    silent = sum(l["silent"] for l in lines)
    print(f"preview voice ({provider}): {len(lines)} lines, {silent} silent, total {total:.2f}s", file=sys.stderr)


if __name__ == "__main__":
    ensure_ffmpeg()
    target = Path(sys.argv[1]) / "build" / "preview"
    target.mkdir(parents=True, exist_ok=True)
    with only_one(target):
        make(sys.argv[1])
