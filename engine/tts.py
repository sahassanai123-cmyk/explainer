"""Generate the voiceover for a project and write build/timeline.json.

    python tts.py <project_dir> [--force]

Providers (profile.json -> tts.provider):
  elevenlabs  needs ELEVENLABS_API_KEY (environment or Windows user variable);
              uses the with-timestamps endpoint, which times every character
  edge        free Microsoft voices through edge-tts; word timings only
  gemini      Google Gemini TTS (GEMINI_API_KEY, free daily quota); the whole script in one
              request, cut per line at its pauses; no timings, so characters are spread evenly

ElevenLabs voices one line per request, sending the lines before and after as
context so the read still flows like one take. Every line is cached by its text
and voice (build/lines/), so editing one line re-voices only that line. A voice
made the old way (the whole script in one request, build/voice.mp3) is cut into
per-line pieces first, so lines that did not change cost nothing.

edge voices the whole script in one request; the per-character times are then
cut back into script lines. Either way every line gets its start time, which
lets the template find when any phrase is spoken. If the spoken text and voice
settings are unchanged since the last run, the previous voice is reused.
"""
import asyncio
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import gemini_tts
from common import build_dir, ensure_ffmpeg, load_profile, load_script

LEAD_IN = 0.3   # silence before the first word
TAIL = 1.2      # hold the last scene after the voice ends


def api_key():
    key = os.environ.get("ELEVENLABS_API_KEY")
    if key or sys.platform != "win32":
        return key
    # A user variable set after this program started is not in os.environ yet;
    # read it straight from the registry so no restart is needed.
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, "ELEVENLABS_API_KEY")[0]
    except OSError:
        return None


def elevenlabs(text, cfg, out_path, previous=None, following=None):
    key = api_key()
    if not key:
        sys.exit("ELEVENLABS_API_KEY is not set. Set it as a Windows user variable, or use provider \"edge\".")
    url = (f"https://api.elevenlabs.io/v1/text-to-speech/{cfg['voice_id']}/with-timestamps"
           f"?output_format=mp3_44100_128")
    body = {"text": text, "model_id": cfg.get("model", "eleven_v4")}
    if cfg.get("language_code"):
        body["language_code"] = cfg["language_code"]
    # neighbouring lines as context only (not voiced, not billed), so pacing and tone carry over
    if previous:
        body["previous_text"] = previous
    if following:
        body["next_text"] = following
    data = None
    for attempt in range(2):
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"xi-api-key": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            err = e.read().decode(errors="replace")
            # a model that does not take context: voice the line without it
            if attempt == 0 and e.code in (400, 422) and ("previous_text" in err or "next_text" in err):
                body.pop("previous_text", None)
                body.pop("next_text", None)
                continue
            sys.exit(f"ElevenLabs error {e.code}: {err[:400]}")
    out_path.write_bytes(base64.b64decode(data["audio_base64"]))
    al = data.get("normalized_alignment") or data["alignment"]
    return list(zip(al["characters"], al["character_start_times_seconds"]))


async def edge(text, cfg, out_path, tries=4):
    import edge_tts
    for attempt in range(tries):
        try:
            comm = edge_tts.Communicate(text, cfg["voice"], rate=cfg.get("rate", "+0%"),
                                        boundary="WordBoundary")
            pieces = []
            with open(out_path, "wb") as f:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        # offsets are in 100 ns ticks; every char of a word gets its start
                        pieces += [(c, chunk["offset"] / 1e7) for c in chunk["text"]]
            return pieces
        except edge_tts.exceptions.NoAudioReceived:
            # the free endpoint drops bursts of requests; back off and retry
            if attempt == tries - 1:
                raise
            await asyncio.sleep(5 * 2 ** attempt)


def char_times(full, pieces):
    """Map (char, time) pairs from the engine onto positions in the script text."""
    times = [None] * len(full)
    p = 0
    for c, t in pieces:
        j = full.find(c, p, p + 4)  # engines may skip or normalise a few characters
        if j >= 0:
            times[j] = t
            p = j + 1
    last = next((t for t in times if t is not None), 0.0)
    for i, t in enumerate(times):
        if t is None:
            times[i] = last
        last = times[i]
    return times


def duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)])
    return float(out)


GAP = 0.3  # pause between lines spoken by different voices
NARRATOR_GAP = 0.15  # between one narrator's lines; each clip already ends on a short breath


def song_hold(line):
    """A line may end on a song's hook: the voice stops and the hook plays for `hold` seconds,
    then fades out over `fade` while the next line is already speaking. Returns (hold, fade) or None."""
    song = line.get("song")
    if not song:
        return None
    return float(song.get("hold", 4)), float(song.get("fade", 1))


def voice_digest(profile, script):
    """(split, digest) of the real voice for this script: whether it is voiced line by line, and the
    key stored in build/timeline.json. The studio calls this too, to tell whether build/ is current."""
    tts = {**profile["tts"], **script.get("tts", {})}
    cast = script.get("cast", {})
    says = [l["say"] for l in script["lines"]]
    provider = tts["provider"]
    holds = [song_hold(l) for l in script["lines"]]
    # a cast, ElevenLabs and song breaks all need the per-line voice
    split = bool(cast) or provider == "elevenlabs" or any(holds)
    voices = [line_voice(tts, cast, l) for l in script["lines"]] if split else tts[provider]
    digest = hashlib.sha256(json.dumps([says if split else " ".join(says), provider, voices] + ([holds] if any(holds) else []),
                                       ensure_ascii=False).encode()).hexdigest()[:16]
    return split, digest


def line_voice(tts, cast, line):
    """Provider settings for the voice that speaks this line (cast member or the narrator)."""
    provider = tts["provider"]
    who = cast.get(line.get("who") or "", {})
    return {**tts[provider], **who.get(provider, {})}


def estimate(script, tts, build):
    """Timings from the profile's speaking rate, without calling any voice service.
    Good enough for storyboard stills; the real voice replaces it."""
    cps = tts.get("chars_per_sec", 13)
    t, lines = LEAD_IN, []
    for l in script["lines"]:
        start = max(0.0, t - 0.12) if lines else 0.0
        charT = [t + i / cps for i in range(len(l["say"]))]
        lines.append({"say": l["say"], "start": start, "charT": charT})
        t += len(l["say"]) / cps + (GAP if script.get("cast") else 1 / cps)
        if song_hold(l):
            hold, fade = song_hold(l)
            lines[-1]["song"] = {"at": t, "hold": hold, "fade": fade}
            t += hold
    total = t + TAIL
    for i, l in enumerate(lines):
        l["end"] = lines[i + 1]["start"] if i + 1 < len(lines) else total
    (build / "timeline.json").write_text(
        json.dumps({"digest": "estimate", "provider": "estimate", "total": total, "lines": lines},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"estimate: {len(lines)} lines, total {total:.2f}s (no voice made)", file=sys.stderr)


def line_jobs(script, tts, cast, build):
    """(line, voice settings, cached mp3, cached timings) for every line."""
    provider = tts["provider"]
    cache = build / "lines"
    jobs = []
    for l in script["lines"]:
        cfg = line_voice(tts, cast, l)
        key = hashlib.sha256(json.dumps([l["say"], provider, cfg], ensure_ascii=False).encode()).hexdigest()[:16]
        jobs.append((l, cfg, cache / f"{key}.mp3", cache / f"{key}.json"))
    return jobs


def harvest_one_take(build, jobs):
    """Cut a voice made the old way (whole script in one request) into per-line cache
    entries, for lines whose text is unchanged, so switching to per-line costs nothing."""
    tl = build / "timeline.json"
    mp3 = build / "voice.mp3"
    if not (tl.exists() and mp3.exists()):
        return 0
    old = json.loads(tl.read_text(encoding="utf-8"))
    if old.get("split") or old.get("provider") != "elevenlabs":
        return 0
    old_lines = old["lines"]
    total = duration(mp3)
    # cut in the pause between lines, never inside a word: the quietest stretch between one
    # line's last character and the next line's first
    log = subprocess.run(["ffmpeg", "-v", "info", "-i", str(mp3), "-af", "silencedetect=noise=-38dB:d=0.06",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    quiet = list(zip([float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)],
                     [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]))

    def cut_between(a, b):
        spans = [(max(qs, a), min(qe, b)) for qs, qe in quiet if qe > a and qs < b]
        if spans:
            qs, qe = max(spans, key=lambda x: x[1] - x[0])
            return (qs + qe) / 2
        return max(a, b - 0.05)

    bounds = [0.0]
    for i in range(len(old_lines) - 1):
        a, b = old_lines[i].get("charT"), old_lines[i + 1].get("charT")
        bounds.append(cut_between(a[-1] - LEAD_IN + 0.1, b[0] - LEAD_IN) if a and b else None)
    bounds.append(total)
    by_text = {}
    for i, ol in enumerate(old_lines):
        if ol.get("charT"):
            by_text.setdefault(ol["say"], i)
    made = 0
    for l, cfg, out, js in jobs:
        i = by_text.get(l["say"])
        if i is None or (out.exists() and js.exists()):
            continue
        ol = old_lines[i]
        # times in the old timeline include the lead-in; the raw take does not
        start, end = bounds[i], bounds[i + 1]
        if start is None or end is None:
            continue
        subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
                               "-i", str(mp3), "-c:a", "libmp3lame", "-q:a", "2", str(out)])
        js.write_text(json.dumps([(c, t - LEAD_IN - start) for c, t in zip(l["say"], ol["charT"])],
                                 ensure_ascii=False), encoding="utf-8")
        made += 1
    return made


def pending_chars(project, provider=None):
    """Characters the next real-voice run would send to the voice service (what it costs).
    provider: count for that voice instead of the one the script and profile choose."""
    profile, script = load_profile(), load_script(project)
    tts = {**profile["tts"], **script.get("tts", {})}
    if provider:
        tts["provider"] = provider
    cast = script.get("cast", {})
    build = Path(project) / "build"
    if tts["provider"] != "elevenlabs" and not cast:
        return sum(len(l["say"]) for l in script["lines"])
    jobs = line_jobs(script, tts, cast, build)
    reusable = set()
    tl = build / "timeline.json"
    if (build / "voice.mp3").exists() and tl.exists():
        old = json.loads(tl.read_text(encoding="utf-8"))
        if not old.get("split") and old.get("provider") == "elevenlabs":
            reusable = {ol["say"] for ol in old["lines"]}
    return sum(len(l["say"]) for l, _, mp3, js in jobs
               if not (mp3.exists() and js.exists()) and l["say"] not in reusable)


def per_line(script, tts, cast, build):
    """One request per line, each in its speaker's voice, joined with short pauses.
    Returns (lines, total) with times already offset into the joined track."""
    provider = tts["provider"]
    # every line is cached by its text and voice, so editing one line re-voices only that line
    (build / "lines").mkdir(exist_ok=True)
    jobs = line_jobs(script, tts, cast, build)
    if provider == "elevenlabs":
        reused = harvest_one_take(build, jobs)
        if reused:
            print(f"cut {reused} unchanged lines out of the earlier one-take voice", file=sys.stderr)
    gap = GAP if cast else NARRATOR_GAP
    todo = sum(len(l["say"]) for l, _, mp3, js in jobs if not (mp3.exists() and js.exists()))
    if provider == "elevenlabs":
        print(f"ElevenLabs: {todo} new characters (about {todo} credits); "
              f"{len(jobs) - sum(1 for *_, m, j in jobs if not (m.exists() and j.exists()))} lines reused",
              file=sys.stderr)
    parts, lines, t = [], [], LEAD_IN
    for i, (l, cfg, mp3, js) in enumerate(jobs):
        if mp3.exists() and js.exists():
            pieces = json.loads(js.read_text(encoding="utf-8"))
        else:
            if provider == "elevenlabs":
                # the same speaker's neighbouring lines, as context for the read
                prev = " ".join(j[0]["say"] for j in jobs[max(0, i - 2):i] if j[0].get("who") == l.get("who"))
                nxt = " ".join(j[0]["say"] for j in jobs[i + 1:i + 3] if j[0].get("who") == l.get("who"))
                pieces = elevenlabs(l["say"], cfg, mp3, prev or None, nxt or None)
            else:
                pieces = asyncio.run(edge(l["say"], cfg, mp3))
            js.write_text(json.dumps(pieces, ensure_ascii=False), encoding="utf-8")
        d = duration(mp3)
        charT = [t + x for x in char_times(l["say"], pieces)]
        lines.append({"say": l["say"], "start": 0.0 if i == 0 else t - 0.12, "charT": charT})
        parts.append((mp3, t))
        t += d + gap
        if song_hold(l):
            hold, fade = song_hold(l)
            lines[-1]["song"] = {"at": t, "hold": hold, "fade": fade}
            t += hold
    total = t - gap + TAIL
    for i, l in enumerate(lines):
        l["end"] = lines[i + 1]["start"] if i + 1 < len(lines) else total
    # place every line at its start time on one track
    inputs, filt = [], []
    for k, (mp3, start) in enumerate(parts):
        inputs += ["-i", str(mp3)]
        filt.append(f"[{k}:a]aresample=48000,adelay={int(start * 1000)}:all=1[a{k}]")
    filt.append("".join(f"[a{k}]" for k in range(len(parts)))
                + f"amix=inputs={len(parts)}:normalize=0,apad=whole_dur={total}[out]")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
                           "-map", "[out]", "-ac", "2", "-t", str(total), str(build / "voice.wav")])
    return lines, total


def spread(n, d, anchors=()):
    """Seconds into a line (0..d) for each of its n characters: straight between the characters
    whisper heard (`anchors`: [(index, seconds)]), evenly where it heard none."""
    pts = [(0, 0.0)] + [(k, x) for k, x in anchors if 0 < k < n and 0 < x < d] + [(n, d)]
    out, j = [], 0
    for k in range(n):
        while pts[j + 1][0] <= k and j + 2 < len(pts):
            j += 1
        (k0, x0), (k1, x1) = pts[j], pts[j + 1]
        out.append(x0 + (x1 - x0) * (k - k0) / max(1, k1 - k0))
    return out


def gemini_voice(script, tts, build, gap=NARRATOR_GAP):
    """The Gemini voice: one take of the whole script (cached by text and voice; a take the
    preview already made is reused), cut per line and laid out with short gaps and song breaks.
    Gemini gives no timings: characters follow what whisper heard, evenly in between. Writes voice.wav."""
    cfg = tts.get("gemini", {})
    cache = build / "lines"
    cache.mkdir(parents=True, exist_ok=True)
    others = [d for d in (build / "preview" / "lines", build.parent / "lines") if d != cache]
    says = [l["say"] for l in script["lines"]]
    wav, spans = gemini_tts.take(says, cfg, cache, also=others)
    anchors = gemini_tts.char_anchors(wav, says, spans)
    lines, t, filt = [], LEAD_IN, []
    for i, (l, (a, b)) in enumerate(zip(script["lines"], spans)):
        d = max(0.2, b - a)
        charT = [t + x for x in spread(len(l["say"]), d, anchors[i])]
        lines.append({"say": l["say"], "start": 0.0 if i == 0 else t - 0.12, "charT": charT, "silent": False})
        filt.append(f"[s{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
                    f"adelay={int(t * 1000)}:all=1[a{i}]")
        t += d + gap
        if song_hold(l):
            hold, fade = song_hold(l)
            lines[-1]["song"] = {"at": t, "hold": hold, "fade": fade}
            t += hold
    total = t - gap + TAIL
    for i, l in enumerate(lines):
        l["end"] = lines[i + 1]["start"] if i + 1 < len(lines) else total
    n = len(lines)
    graph = f"[0:a]asplit={n}" + "".join(f"[s{i}]" for i in range(n)) + ";" + ";".join(filt) + ";"         + "".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:normalize=0,apad=whole_dur={total}[out]"
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-filter_complex", graph,
                           "-map", "[out]", "-ac", "2", "-t", str(total), str(build / "voice.wav")])
    return lines, total


def main():
    project = sys.argv[1]
    force = "--force" in sys.argv
    ensure_ffmpeg()
    profile, script = load_profile(), load_script(project)
    tts = {**profile["tts"], **script.get("tts", {})}
    cast = script.get("cast", {})
    build = build_dir(project)
    if "--estimate" in sys.argv:
        return estimate(script, tts, build)

    says = [l["say"] for l in script["lines"]]
    full = " ".join(says)
    provider = tts["provider"]
    holds = [song_hold(l) for l in script["lines"]]
    split, digest = voice_digest(profile, script)
    tl_path = build / "timeline.json"
    if not force and tl_path.exists() and (build / "voice.wav").exists():
        old = json.loads(tl_path.read_text(encoding="utf-8"))
        if old.get("digest") == digest:
            print(f"voice unchanged, reusing it ({old['total']:.2f}s)", file=sys.stderr)
            return

    if provider == "gemini" and cast:
        sys.exit("The Gemini voice reads one narrator only; this script has a cast. Use ElevenLabs or edge.")
    if provider == "gemini":
        if not gemini_tts.api_key():
            sys.exit("GEMINI_API_KEY is not set. Save a Google AI Studio key in the Studio's settings.")
        print("Gemini: the whole script in one request (free daily quota)", file=sys.stderr)
        try:
            lines, total = gemini_voice(script, tts, build)
        except gemini_tts.GeminiError as e:
            sys.exit(str(e))
        tl_path.write_text(
            json.dumps({"digest": digest, "provider": provider, "total": total, "lines": lines},
                       ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"gemini: {len(lines)} lines, total {total:.2f}s", file=sys.stderr)
        return

    if split:
        lines, total = per_line(script, tts, cast, build)
        tl_path.write_text(
            json.dumps({"digest": digest, "provider": provider, "split": True, "total": total, "lines": lines},
                       ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{provider}: {len(lines)} lines in {len({l.get('who') for l in script['lines']})} voices, "
              f"total {total:.2f}s", file=sys.stderr)
        return

    bounds, pos = [], 0
    for s in says:
        bounds.append(pos)
        pos += len(s) + 1

    mp3 = build / "voice.mp3"
    if provider == "elevenlabs":
        print(f"ElevenLabs: {len(full)} characters (about {len(full)} credits)", file=sys.stderr)
        pieces = elevenlabs(full, tts["elevenlabs"], mp3)
    else:
        pieces = asyncio.run(edge(full, tts["edge"], mp3))
    times = [LEAD_IN + t for t in char_times(full, pieces)]
    total = LEAD_IN + duration(mp3) + TAIL

    lines = []
    for i, say in enumerate(says):
        b = bounds[i]
        # a scene opens a beat before its first word, so the cut lands with the voice
        start = 0.0 if i == 0 else times[b] - 0.12
        lines.append({"say": say, "start": start, "charT": times[b:b + len(say)]})
    for i, l in enumerate(lines):
        l["end"] = lines[i + 1]["start"] if i + 1 < len(lines) else total

    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error", "-i", str(mp3),
        "-af", f"adelay={int(LEAD_IN * 1000)}:all=1,apad=whole_dur={total},aresample=48000",
        "-ac", "2", str(build / "voice.wav")])

    tl_path.write_text(
        json.dumps({"digest": digest, "provider": provider, "total": total, "lines": lines},
                   ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"{provider}: {len(lines)} lines, total {total:.2f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
