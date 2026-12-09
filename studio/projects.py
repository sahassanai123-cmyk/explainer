"""The clips: the start page list, a clip's state, the live preview build, thumbnails and covers."""
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from core import (
    channel_defaults, ENGINE, FLAGS, lock, project_dir, projects_root, PY, read_json, run, sizes_of, stamp,
    STUDIO, view_size, write_json,
)
from common import build_dir, doc_sizes, load_profile, project_dirs
from library import sync_videos
from script_txt import scene_cues
from tts import line_voice, pending_chars, voice_digest
import checks
import gemini_tts


# ---------------------------------------------------------------- voice and timing

def real_voice_digest(script):
    """The digest tts.py gives the real voice for this script, to tell if build/ is current."""
    return voice_digest(load_profile(), script)[1]


def real_voice_current(project, script):
    tl = read_json(project / "build" / "timeline.json")
    return bool(tl and tl.get("digest") == real_voice_digest(script)
                and (project / "build" / "voice.wav").exists())


def real_with_songs(project, script):
    """The track the preview plays on the real voice. songs.wav is otherwise only made at export,
    so for a clip with song hooks the voice and its hooks are mixed into build/real-preview/,
    remade when the voice or any song setting changes. Returns the path inside the project."""
    if not any(l.get("song") for l in script["lines"]):
        return "build/voice.wav"
    build = project / "build"
    out_dir = build / "real-preview"
    out = out_dir / "voice.wav"
    key = hashlib.sha256(json.dumps([(build / "timeline.json").stat().st_mtime_ns, (build / "voice.wav").stat().st_mtime_ns,
                                     [l.get("song") for l in script["lines"]]]).encode()).hexdigest()[:16]
    stamp_file = out_dir / "key.txt"
    if out.exists() and stamp_file.exists() and stamp_file.read_text() == key:
        return "build/real-preview/voice.wav"
    out_dir.mkdir(parents=True, exist_ok=True)
    code, msg = run(PY, str(ENGINE / "songs.py"), str(project), "--timeline", str(build / "timeline.json"), "--build", str(out_dir))
    if code or not (out_dir / "songs.wav").exists():
        print(f"real-voice songs failed: {msg[-400:]}")
        return "build/voice.wav"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(build / "voice.wav"), "-i", str(out_dir / "songs.wav"),
                        "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0:duration=first[out]",
                        "-map", "[out]", "-ac", "2", str(out)], capture_output=True, creationflags=FLAGS)
    if r.returncode:
        print("real-voice song mix failed:", r.stderr.decode("utf-8", "replace")[-400:])
        return "build/voice.wav"
    stamp_file.write_text(key)
    return "build/real-preview/voice.wav"


PREPARED = {}  # slug -> {"js": str, "info": dict}


def preview_provider_ok(old, script):
    """The preview voice on disk is the one the settings ask for: Gemini when tts.preview is
    "gemini" and a key is saved (an Edge stand-in made because Gemini failed counts for an
    hour, so a used-up daily quota is not asked again on every refresh), else Edge."""
    tts = {**load_profile()["tts"], **script.get("tts", {})}
    want = "gemini" if tts.get("preview") == "gemini" and gemini_tts.api_key() else "edge"
    if old.get("provider") == want:
        return True
    return want == "gemini" and time.time() - old.get("gemini_failed_at", 0) < 3600


def files_stamp(*paths):
    return [p.stat().st_mtime_ns if p.is_file() else None for p in map(Path, paths)]


def prepared(slug):
    """The prepared preview, made again when its timeline or voice file changed on disk since
    (a voice made outside the Studio: the page would play the new voice on the old timing)."""
    prep = PREPARED.get(slug)
    if not prep or prep.get("stamp") != files_stamp(prep["tl"], prep["voice_file"]):
        refresh(slug)
    return PREPARED[slug]


def refresh(slug):
    """Bring the preview up to date: pick the voice (real if current, else the free preview
    voice), then build the template's data with URLs on this server."""
    project = project_dir(slug)
    with lock(slug):
        script = read_json(project / "script.json")
        size = view_size(slug, script)
        if real_voice_current(project, script):
            source, tl_path = "real", project / "build" / "timeline.json"
        else:
            source, tl_path = "preview", project / "build" / "preview" / "timeline.json"
            old = read_json(tl_path)
            unchanged = old and [l["say"] for l in old["lines"]] == [l["say"] for l in script["lines"]]                 and not any(l.get("silent") for l in old["lines"]) and (tl_path.parent / "voice.wav").exists()                 and preview_provider_ok(old, script)
            if not unchanged:  # moving or restyling parts needs no new voice
                code, out = run(PY, str(STUDIO / "voice.py"), str(project))
                if code:
                    raise RuntimeError(out)
        prep = ["node", str(ENGINE / "prepare.mjs"), str(project), str(tl_path), f"/files/{slug}/", *([size] if size else [])]
        r = subprocess.run(prep, cwd=ENGINE, capture_output=True, creationflags=FLAGS)
        if r.returncode and source == "preview" and b"lines changed" in r.stderr:
            # script.json changed while the voice was being made (Claude edits in several steps)
            run(PY, str(STUDIO / "voice.py"), str(project))
            r = subprocess.run(prep, cwd=ENGINE, capture_output=True, creationflags=FLAGS)
        if r.returncode:
            err = r.stderr.decode("utf-8", "replace")
            raise RuntimeError(next((l for l in err.splitlines() if "Error:" in l), err[-400:]).strip())
        data = json.loads(r.stdout.decode("utf-8"))
        audio = real_with_songs(project, script) if source == "real" else "build/preview/voice.wav"
        stamp = int(time.time() * 1000)
        PREPARED[slug] = {
            "tl": tl_path, "voice_file": project / audio, "stamp": files_stamp(tl_path, project / audio),
            "js": "window.TIMELINE=" + json.dumps(data["timeline"], ensure_ascii=False)
                  + ";window.PROFILE=" + json.dumps(data["profile"], ensure_ascii=False) + ";",
            "info": {
                "voice": source, "audio": f"/files/{slug}/{audio}?v={stamp}", "version": stamp,
                "format": {k: data["profile"]["format"][k] for k in ("width", "height")},
                "style": script.get("style") or "explainer", "formats": sizes_of(script), "size": size,
                "total": data["timeline"]["total"],
                "lines": [{"start": l["start"], "end": l["end"], "silent": l.get("silent", False),
                           "charT0": (l.get("charT") or [l["start"]])[0], "charT": l.get("charT") or []}
                          for l in data["timeline"]["lines"]],
            },
        }
        return PREPARED[slug]["info"]


def make_thumbs(slug):
    """A small still of every scene for the timeline, rendered by the real template."""
    project = project_dir(slug)
    prep = PREPARED.get(slug) or {"tl": None}
    if not prep["tl"]:
        refresh(slug)
        prep = PREPARED[slug]
    lines = json.loads(Path(prep["tl"]).read_text(encoding="utf-8"))["lines"]
    times = [round(max(l["start"] + 0.2, l["end"] - 0.35), 2) for l in lines]
    build = project / "build"
    size = view_size(slug, read_json(project / "script.json"))
    code, out = run("node", "render.mjs", str(project), "--stills", ",".join(map(str, times)), "--timeline", str(prep["tl"]),
                    *(["--format", size] if size else []))
    if code:
        raise RuntimeError(out[-400:])
    thumbs = build / "thumbs"
    shutil.rmtree(thumbs, ignore_errors=True)
    thumbs.mkdir()
    for n, t in enumerate(times):
        still = build / f"still_{t:g}.png"
        run("ffmpeg", "-y", "-v", "error", "-i", str(still), "-vf", "scale=180:-1", "-q:v", "4", str(thumbs / f"{n}.jpg"))
    return {"count": len(times), "version": int(time.time() * 1000)}


def cover_path(project, name, size):
    return project / (f"{name}-cover-{size}.jpg" if size else f"{name}-cover.jpg")


def covers(slug):
    """The clip's cover images on disk, one per size: [{"size", "url"}]."""
    project = project_dir(slug)
    script = read_json(project / "script.json")
    name = script.get("name") or slug
    out = []
    for size in doc_sizes(script) or [None]:
        f = cover_path(project, name, size)
        if f.is_file():
            out.append({"size": size or "", "url": f"/files/{slug}/{f.name}?v={int(f.stat().st_mtime)}"})
    return out


def make_cover(slug, t=None):
    """The clip's cover, one JPG per size: a still of the template at time t (seconds on the
    preview timeline). Unset, the last time chosen, else late in the name card (the "title"
    scene: QUEEN / FREDDIE / 1946 - 1991) when its animation has settled, else the first
    scene. A 16:9 cover is 1280x720, YouTube's thumbnail size."""
    project = project_dir(slug)
    script = read_json(project / "script.json")
    name = script.get("name") or slug
    prep = PREPARED.get(slug) or {"tl": None}
    if not prep["tl"]:
        refresh(slug)
        prep = PREPARED[slug]
    lines = json.loads(Path(prep["tl"]).read_text(encoding="utf-8"))["lines"]
    st = read_json(project / "studio.json", {})
    if t is None:
        t = st.get("cover_t")
    if t is None or t == "auto":
        kinds = [(l.get("scene") or {}).get("type") for l in script.get("lines", [])]
        i = kinds.index("title") if "title" in kinds else 0
        a, b = lines[i]["start"], lines[i]["end"]
        t = a + (b - a) * (0.85 if "title" in kinds else 0.5)
        # the name slams in on its cue: when the cue is late in the line, 85% can land before it
        # (50 Cent: the name is the last word), so wait until the cue plus its landing animation
        scene = (script["lines"][i].get("scene") or {}) if i < len(script.get("lines", [])) else {}
        cue = scene.get("titleCue") or script["lines"][i].get("accentCue")
        say, char_t = lines[i].get("say", ""), lines[i].get("charT") or []
        k = say.find(cue) if cue else -1
        if 0 <= k < len(char_t):
            t = max(t, min(char_t[k] + 0.6, b - 0.08))
    total = lines[-1]["end"] if lines else 0
    t = round(min(max(float(t), 0), max(total - 0.05, 0)), 2)
    build = build_dir(project)
    for size in doc_sizes(script) or [None]:
        code, out = run("node", "render.mjs", str(project), "--stills", f"{t:g}", "--timeline", str(prep["tl"]),
                        *(["--format", size] if size else []))
        still = build / f"still_{t:g}.png"
        if code or not still.is_file():
            raise RuntimeError(out[-400:] or "สร้างปกไม่สำเร็จ")
        w, h = map(int, size.split("x")) if size else (0, 0)
        scale = ["-vf", "scale=1280:720"] if w > h and w > 1280 else []
        code, out = run("ffmpeg", "-y", "-v", "error", "-i", str(still), *scale, "-q:v", "3", str(cover_path(project, name, size)))
        if code:
            raise RuntimeError(out[-400:])
    st["cover_t"] = t
    write_json(project / "studio.json", st)
    return {"t": t, "covers": covers(slug)}


def project_state(slug):
    project = project_dir(slug)
    script = read_json(project / "script.json")
    studio = read_json(project / "studio.json", {})
    code, out = run(PY, "check.py", str(project))
    name = script.get("name") or slug
    mp4 = project / f"{name}.mp4"
    says = [l["say"] for l in script["lines"]]
    # lines whose words changed since the real voice was made: they play with the free voice
    real_tl = read_json(project / "build" / "timeline.json")
    # matched by words, not position, so splitting, merging or moving lines keeps the marks right
    real_says = {l.get("say") for l in real_tl["lines"]} if real_tl else set()
    stale = [i for i, s in enumerate(says) if s not in real_says] if real_tl else []
    return {
        "slug": slug, "script": script, "studio": studio,
        "check": checks.parse_check(out), "names": checks.names(project, script, studio),
        "cues": [scene_cues(l) for l in script["lines"]],
        "realVoice": {"current": real_voice_current(project, script), "chars": pending_chars(project),
                      "elevenChars": pending_chars(project, "elevenlabs"),
                      "total_chars": len(" ".join(says)), "stale": stale,
                      "cast": bool(script.get("cast")),
                      "provider": {**load_profile()["tts"], **script.get("tts", {})}["provider"]},
        "mp4": f"/files/{slug}/{mp4.name}?v={int(mp4.stat().st_mtime)}" if mp4.exists() else None,
        "draft": (lambda d: f"/files/{slug}/{d.name}?v={int(d.stat().st_mtime)}" if d.exists() else None)(project / f"{name}-draft.mp4"),
        "style": script.get("style") or "explainer",
        # a documentary's finished files, one per size
        "outputs": [{"size": z, "url": (lambda f: f"/files/{slug}/{f.name}?v={int(f.stat().st_mtime)}" if f.exists() else None)(project / f"{name}-{z}.mp4")}
                    for z in sizes_of(script)],
        "stamp": stamp(project),
    }


def list_projects():
    out = []
    defaults = channel_defaults()
    for p in project_dirs(projects_root()):
        s = read_json(p / "script.json")
        if not s:
            continue
        try:
            sync_videos(p)  # finished videos into the library (and again after a new export)
        except Exception as e:
            print(f"library {p.name}: {e}")
        # the first scene's still, when one was ever taken, makes the card's picture
        stills = sorted((f for f in p.glob("build/still_*.png") if re.fullmatch(r"still_[\d.]+", f.stem)),
                        key=lambda f: float(f.stem[6:] or 0))
        tl = read_json(p / "build" / "timeline.json") or read_json(p / "build" / "preview" / "timeline.json") or {}
        name = s.get("name") or p.name
        style = s.get("style") or "explainer"
        own = "channel_name" if style == "explainer" else "channel_handle"
        st = read_json(p / "studio.json", {})
        # the card's picture: the clip's cover (portrait first), else the first scene's still
        cover = next((f for f in (cover_path(p, name, z) for z in (doc_sizes(s) or [None])) if f.is_file()), None)
        thumb = (f"/files/{p.name}/{cover.name}?v={int(cover.stat().st_mtime)}" if cover
                 else f"/files/{p.name}/build/{stills[0].name}" if stills else None)
        posted = sorted({x.get("platform") for x in st.get("posts", []) if x.get("url") and not x.get("error")} - {None})
        # the latest post per platform and place: when it went up ("at") and, for a scheduled one,
        # when it goes public ("publish_at"); the page tells published from scheduled by the clock
        latest = {}
        for x in st.get("posts", []):
            if x.get("url") and not x.get("error") and x.get("platform"):
                latest[(x["platform"], x.get("channel") or x.get("page") or "")] = {
                    k: x.get(k) for k in ("platform", "channel", "page", "kind", "url", "at", "publish_at", "privacy")}
        # the finished files (not drafts), for the card's play button: name.mp4 or name-WxH.mp4
        videos = []
        for f in sorted(p.glob("*.mp4")):
            if f.stem.endswith("-draft"):
                continue
            size = f.stem[len(name) + 1:] if f.stem.startswith(name + "-") else ""
            w, _, h = size.partition("x")
            label = ("แนวตั้ง" if int(h) > int(w) else "แนวนอน") if w.isdigit() and h.isdigit() else "วิดีโอ"
            videos.append({"url": f"/files/{p.name}/{f.name}?v={int(f.stat().st_mtime)}", "label": label})
        try:
            voiced = real_voice_current(p, s)
        except Exception:
            voiced = False
        out.append({"slug": p.name, "name": name, "lines": len(s.get("lines", [])), "style": style,
                    "channel": s[own] if own in s else defaults.get(style) or "",
                    "modified": (p / "script.json").stat().st_mtime, "seconds": tl.get("total"),
                    # "เลือกเรื่องไวรัลเอง…" is what was asked, not a name: show the post title instead
                    "topic": "" if (st.get("topic") or "").startswith("เลือกเรื่องไวรัลเอง") else st.get("topic") or "",
                    "title": (st.get("post_draft") or {}).get("title") or "",
                    "hook": re.sub(r"[\[\]]", "", next((l.get("caption") for l in s.get("lines", []) if l.get("caption")), "")),
                    "thumb": thumb, "posted": posted, "posts": sorted(latest.values(), key=lambda x: x.get("at") or 0),
                    "voiced": voiced,
                    "thumb_errors": sum(1 for x in st.get("posts", []) if x.get("thumbnail_error") and not x.get("thumbnail")),
                    "mp4": bool(videos), "videos": videos})
    return sorted(out, key=lambda x: -x["modified"])
