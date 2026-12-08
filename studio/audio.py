"""Audio tracks in the Studio: the preview's mix, the tracks and clips the timeline edits, files
dropped onto a track, and waveforms. The mixing itself is engine/mix.py, the same code the export
runs, so what plays in the preview is what goes into the MP4."""
import base64
import hashlib
import json
import re
import time
from pathlib import Path

from core import ENGINE, FLAGS, lock, project_dir, PY, read_json, run, stamp, write_json
from history import snapshot
import mix

AUDIO_TYPES = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".webm")
MAX_AUDIO = 200 * 1024 * 1024


def made_sources(slug):
    """The engine's own sources for the preview, as paths: the voice the preview plays, its sound
    effects, the song hooks and a viral clip's music bed (when the clip has them)."""
    from projects import PREPARED, refresh
    project = project_dir(slug)
    if slug not in PREPARED:
        refresh(slug)
    prep = PREPARED[slug]
    script = read_json(project / "script.json")
    build = project / "build"
    real = prep["info"]["voice"] == "real"
    made = {}
    # the real voice and its hooks are kept apart, so the hooks sit on the music track; the free
    # preview voice comes with its hooks already in it (studio/voice.py makes it that way)
    made["@voice"] = build / "voice.wav" if real else build / "preview" / "voice.wav"
    songs = build / "real-preview" / "songs.wav"
    if real and any(l.get("song") for l in script["lines"]) and songs.is_file():
        made["@songs"] = songs
    sfx = build / "preview" / "sfx.wav"
    if sfx.is_file():
        made["@sfx"] = sfx
    if script.get("style") == "viral" and script.get("music") not in (None, "", "none"):
        bed = build / "preview" / "music.wav"
        key = f"{script.get('music')}|{prep['info']['total']}|{made['@voice'].stat().st_mtime_ns}"
        stamp_file = build / "preview" / "music.key"
        if not (bed.is_file() and stamp_file.is_file() and stamp_file.read_text() == key):
            code, out = run(PY, str(ENGINE / "music.py"), str(project), "--total", str(prep["info"]["total"]),
                            "--out", str(bed), "--voice", str(made["@voice"]))
            if not code:
                stamp_file.write_text(key)
        if bed.is_file():
            made["@music"] = bed
    return {k: v for k, v in made.items() if v and Path(v).is_file()}


def preview_mix(slug):
    """The preview's sound: every track mixed by mix.py into build/preview/mix-<key>.wav, remade
    only when the tracks, a source or the length change."""
    from projects import PREPARED
    project = project_dir(slug)
    made = made_sources(slug)
    total = PREPARED[slug]["info"]["total"]
    script = read_json(project / "script.json")
    model = mix.audio_model(script, list(made))
    files = [str(v) + str(Path(v).stat().st_mtime_ns) for v in made.values()]
    for c in model["clips"]:
        if c["src"] not in mix.MADE:
            f = project / c["src"]
            files.append(c["src"] + (str(f.stat().st_mtime_ns) if f.is_file() else "-"))
    key = hashlib.sha256(json.dumps([model, files, total], sort_keys=True).encode()).hexdigest()[:16]
    out_dir = project / "build" / "preview"
    out = out_dir / f"mix-{key}.wav"
    if not out.exists():
        with lock(slug):
            if not out.exists():  # another request may have made it while this one waited
                x, skipped = mix.mix(project, made, total, project / "build" / "audio_cache")
                out_dir.mkdir(parents=True, exist_ok=True)
                tmp = out_dir / f"tmp-{out.name}"
                mix.write_wav(tmp, x)
                for old in out_dir.glob("mix-*.wav"):
                    old.unlink(missing_ok=True)
                tmp.replace(out)
    return {"audio": f"/files/{slug}/build/preview/{out.name}", "made": sorted(made)}


def build_sfx(slug, events, total):
    """The sound effects the template registered, synthesised by sfx.py into build/preview/."""
    project = project_dir(slug)
    out_dir = project / "build" / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not events:  # a clip without sound effects: none left over from an older build either
        (out_dir / "sfx.wav").unlink(missing_ok=True)
        (out_dir / "sfx.json").unlink(missing_ok=True)
        return
    want = {"total": total, "events": events}
    if read_json(out_dir / "sfx.json") == want and (out_dir / "sfx.wav").is_file():
        return
    with lock(slug):
        write_json(out_dir / "sfx.json", want)
        code, out = run(PY, str(ENGINE / "sfx.py"), str(project), "--build", str(out_dir))
        if code:
            raise RuntimeError(out)


def audio_state(slug):
    """The tracks and clips as the timeline shows them, and which engine sources exist."""
    project = project_dir(slug)
    made = made_sources(slug)
    model = mix.audio_model(read_json(project / "script.json"), list(made))
    return {**model, "made": sorted(made), "files": sorted(
        f.relative_to(project).as_posix() for f in (project / "media" / "audio").glob("*") if f.is_file())
        if (project / "media" / "audio").is_dir() else []}


def _num(v, lo, hi, default=0.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def clean_model(data, project):
    """Check what the page sends before it goes into script.json: known fields only, sane numbers,
    clips on tracks that exist, sources inside the clip's folder."""
    tracks, seen = [], set()
    for t in data.get("tracks") or []:
        tid = re.sub(r"[^\w-]", "", str(t.get("id") or ""))[:32]
        if not tid or tid in seen:
            continue
        seen.add(tid)
        tracks.append({"id": tid, "kind": t.get("kind") if t.get("kind") in ("voice", "sfx", "music", "extra") else "extra",
                       "name": str(t.get("name") or tid)[:40], "gain": round(_num(t.get("gain"), -60, 12), 2),
                       "mute": bool(t.get("mute")), "solo": bool(t.get("solo")), "hidden": bool(t.get("hidden"))})
    if not tracks:
        raise RuntimeError("ต้องมีแทร็กอย่างน้อยหนึ่งแทร็ก")
    clips = []
    for c in data.get("clips") or []:
        src = str(c.get("src") or "")
        if src not in mix.MADE:
            p = (project / src).resolve()
            if project.resolve() not in p.parents:
                continue
        if c.get("track") not in seen:
            continue
        dur = c.get("dur")
        clip = {"id": re.sub(r"[^\w-]", "", str(c.get("id") or ""))[:40] or f"c{len(clips)}", "track": c["track"], "src": src,
                "start": round(_num(c.get("start"), 0, 36000), 4), "in": round(_num(c.get("in"), 0, 36000), 4),
                "dur": None if dur is None else round(_num(dur, 0.01, 36000), 4),
                "gain": round(_num(c.get("gain"), -60, 24), 2),
                "fade_in": round(_num(c.get("fade_in"), 0, 600), 3), "fade_out": round(_num(c.get("fade_out"), 0, 600), 3),
                "env": [[round(_num(p[0], 0, 36000), 3), round(_num(p[1], -60, 24), 2)] for p in (c.get("env") or [])
                        if isinstance(p, (list, tuple)) and len(p) == 2][:200]}
        if src in mix.MADE:
            clip["start"] = clip["in"]
        clips.append(clip)
    return {"tracks": tracks, "clips": clips}


def save_audio(slug, data):
    """Save the tracks and clips (one undo step per label; a drag sends one save at its end), then
    the new preview mix."""
    project = project_dir(slug)
    model = clean_model(data, project)
    with lock(slug):
        snapshot(project, str(data.get("label") or "แก้เสียง")[:60])
        script = read_json(project / "script.json")
        script["audio"] = model
        write_json(project / "script.json", script)
    return {**preview_mix(slug), "stamp": stamp(project)}


def add_audio_file(slug, name, data_url):
    """A sound file dropped on a track, saved under media/audio/ (a new name if one is taken)."""
    project = project_dir(slug)
    m = re.match(r"data:[^;,]*;base64,(.*)$", data_url or "", re.S)
    ext = Path(name or "").suffix.lower()
    if not m or ext not in AUDIO_TYPES:
        raise RuntimeError("ใช้ได้เฉพาะไฟล์เสียง " + " ".join(AUDIO_TYPES))
    raw = base64.b64decode(m.group(1))
    if len(raw) > MAX_AUDIO:
        raise RuntimeError("ไฟล์ใหญ่เกิน 200 MB")
    stem = re.sub(r"[^\w฀-๿-]+", "_", Path(name).stem).strip("_")[:50] or "audio"
    folder = project / "media" / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{stem}{ext}"
    k = 2
    while f.exists():
        f = folder / f"{stem}-{k}{ext}"
        k += 1
    f.write_bytes(raw)
    try:
        seconds = len(mix.decode(f, project / "build" / "audio_cache")) / mix.SR
    except RuntimeError:
        f.unlink(missing_ok=True)
        raise
    return {"src": f.relative_to(project).as_posix(), "seconds": round(seconds, 3)}


def source_peaks(slug, src):
    """A source's waveform (peaks per 1/100 s), made sources included."""
    project = project_dir(slug)
    made = made_sources(slug) if src in mix.MADE else {}
    path = mix.source_path(project, src, made)
    if not path:
        raise LookupError(src)
    # made sources change with every build: only the user's own files are worth caching
    return {"src": src, **mix.peaks(path, cache_dir=None if src in mix.MADE else project / "build" / "audio_cache")}
