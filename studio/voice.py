"""Free preview voice for the studio, so a script can be heard before any credits are spent.

    python voice.py <project_dir>   -> <project>/build/preview/timeline.json + voice.wav

One edge-tts request per line, cached by its text and voice, so editing a line
re-voices only that line. The preview keeps one voice: the free edge endpoint
refuses bursts of requests, so a refused line is retried with pauses (and once
more at the end); a line it never voices gets silence of its estimated length
(marked "silent" in the timeline) and is tried again on the next run. No other
engine stands in, so the preview never mixes voices.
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
from tts import LEAD_IN, TAIL, char_times, duration, edge, gemini_voice, line_voice, song_hold  # noqa: E402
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


def make_gemini(project, script, tts, build):
    """Preview voice from Gemini: the same one take the real Gemini voice uses."""
    return gemini_voice(script, tts, build, GAP)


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

    # one voice only: every line is the Edge voice of the profile (or its cast member). Edge drops
    # bursts of requests, so a refused line is retried with growing pauses, and lines still
    # missing get one more round at the end; a line that never comes stays silent (timed from the
    # speaking rate) rather than spoken by another engine in another voice.
    files = []
    for l in script["lines"]:
        cfg = line_voice(tts, cast, l)
        key = hashlib.sha256(json.dumps([l["say"], "edge", cfg], ensure_ascii=False).encode()).hexdigest()[:16]
        files.append((l, cfg, cache / f"{key}.mp3", cache / f"{key}.json"))
    for rnd in range(2):
        missing = [f for f in files if not (f[2].exists() and f[3].exists())]
        if not missing:
            break
        if rnd:
            print(f"edge-tts: {len(missing)} lines refused; trying them again", file=sys.stderr)
            time.sleep(20)
        for l, cfg, mp3, js in missing:
            for wait in (0, 3, 8, 15):
                time.sleep(wait)
                if edge_line(l["say"], cfg, mp3, js):
                    break
            time.sleep(0.4)

    parts, lines, t = [], [], LEAD_IN
    for i, (l, cfg, mp3, js) in enumerate(files):
        pieces = json.loads(js.read_text(encoding="utf-8")) if mp3.exists() and js.exists() else None
        if pieces is None:
            mp3 = None
        silent = mp3 is None
        if silent:
            d = len(l["say"]) / cps
            charT = [t + k / cps for k in range(len(l["say"]))]
        else:
            d = duration(mp3)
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
