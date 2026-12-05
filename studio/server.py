"""Explainer Studio: edit a video's script with a live preview, then voice and render it.

    python server.py [--port 8797] [--no-open]

Serves the studio page, the engine's template (the same page the renderer captures, so the
preview is the real video), and a small JSON API over the projects in profile.json's
output_dir. Voice and render run the engine's own scripts; the chat runs Claude Code on the
user's own plan.
"""
import copy
import glob
import hashlib
import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

STUDIO = Path(__file__).resolve().parent
SKILL = STUDIO.parent
ENGINE = SKILL / "engine"
WEB = STUDIO / "web"
sys.path.insert(0, str(ENGINE))
from common import build_dir, doc_sizes, ensure_ffmpeg, load_profile  # noqa: E402
from script_txt import scene_cues  # noqa: E402
from tts import line_voice, pending_chars  # noqa: E402
import gemini_tts  # noqa: E402
import publish  # noqa: E402

import checks  # noqa: E402

PY = sys.executable
# child scripts print Thai; without this they write in the console code page (cp874)
os.environ["PYTHONIOENCODING"] = "utf-8"
FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def projects_root():
    return Path(load_profile()["output_dir"])


def project_dir(slug):
    p = (projects_root() / slug).resolve()
    if p.parent != projects_root().resolve() or not (p / "script.json").is_file():
        raise LookupError(slug)
    return p


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def run(*cmd, cwd=ENGINE):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=FLAGS)
    return r.returncode, (r.stdout + r.stderr).strip()


# ---------------------------------------------------------------- voice and timing

def real_voice_digest(script):
    """The digest tts.py gives the real voice for this script, to tell if build/ is current."""
    profile = load_profile()
    tts = {**profile["tts"], **script.get("tts", {})}
    cast = script.get("cast", {})
    says = [l["say"] for l in script["lines"]]
    provider = tts["provider"]
    split = bool(cast) or provider == "elevenlabs"
    voices = [line_voice(tts, cast, l) for l in script["lines"]] if split else tts[provider]
    return hashlib.sha256(json.dumps([says if split else " ".join(says), provider, voices],
                                     ensure_ascii=False).encode()).hexdigest()[:16]


def real_voice_current(project, script):
    tl = read_json(project / "build" / "timeline.json")
    return bool(tl and tl.get("digest") == real_voice_digest(script)
                and (project / "build" / "voice.wav").exists())


PREPARED = {}  # slug -> {"js": str, "info": dict}
LOCKS = {}


def lock(slug):
    return LOCKS.setdefault(slug, threading.Lock())


# the size each documentary is shown in ("1920x1080"); unset means its first size
VIEW_FMT = {}


def sizes_of(script):
    """A documentary's sizes as "WxH" strings, primary first; [] for an explainer."""
    return doc_sizes(script)


def view_size(slug, script):
    sizes = sizes_of(script)
    return VIEW_FMT.get(slug) if VIEW_FMT.get(slug) in sizes else (sizes[0] if sizes else None)


def preview_provider_ok(old, script):
    """The preview voice on disk is the one the settings ask for: Gemini when tts.preview is
    "gemini" and a key is saved (an Edge stand-in made because Gemini failed counts for an
    hour, so a used-up daily quota is not asked again on every refresh), else Edge."""
    tts = {**load_profile()["tts"], **script.get("tts", {})}
    want = "gemini" if tts.get("preview") == "gemini" and gemini_tts.api_key() else "edge"
    if old.get("provider") == want:
        return True
    return want == "gemini" and time.time() - old.get("gemini_failed_at", 0) < 3600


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
        audio = "build/voice.wav" if source == "real" else "build/preview/voice.wav"
        stamp = int(time.time() * 1000)
        PREPARED[slug] = {
            "tl": tl_path, "voice_file": project / audio,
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


def preview_sfx(slug, events, total):
    """Sound effects for the preview: the events the template registered, synthesised by
    sfx.py into build/preview/, mixed over the voice the preview plays."""
    project = project_dir(slug)
    prep = PREPARED[slug]
    out_dir = project / "build" / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    voice = prep["voice_file"]
    key = hashlib.sha256(json.dumps([events, total, str(voice), voice.stat().st_mtime]).encode()).hexdigest()[:16]
    mix = out_dir / f"mix-{key}.wav"
    if not mix.exists():
        with lock(slug):
            write_json(out_dir / "sfx.json", {"total": total, "events": events})
            code, out = run(PY, str(ENGINE / "sfx.py"), str(project), "--build", str(out_dir))
            if code:
                raise RuntimeError(out)
            for old in out_dir.glob("mix-*.wav"):
                old.unlink(missing_ok=True)
            code, out = run("ffmpeg", "-y", "-v", "error", "-i", str(voice), "-i", str(out_dir / "sfx.wav"),
                            "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0:duration=first[a]",
                            "-map", "[a]", "-ac", "2", str(mix))
            if code:
                raise RuntimeError(out)
    return {"audio": f"/files/{slug}/build/preview/{mix.name}"}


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


SPEAK = STUDIO / ".cache" / "speak"


def speak(text, real):
    """A short clip of some words, to hear how a voice reads them. The free voice is edge-tts
    (gTTS when edge refuses); real is the profile's ElevenLabs voice and costs credits."""
    import asyncio
    import voice
    from tts import edge, elevenlabs
    profile = load_profile()
    tts = profile["tts"]
    provider = tts["provider"] if real else "edge"
    cfg = tts[provider]
    SPEAK.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(json.dumps([text, provider, cfg], ensure_ascii=False).encode()).hexdigest()[:16] + ".mp3"
    out = SPEAK / name
    if not out.exists():
        tmp = out.with_suffix(".part")
        try:
            if provider == "elevenlabs":
                elevenlabs(text, cfg, tmp)
            else:
                asyncio.run(edge(text, cfg, tmp, tries=1))
            if not voice.playable(tmp):
                raise RuntimeError("empty")
            os.replace(tmp, out)
        except (Exception, SystemExit) as e:
            tmp.unlink(missing_ok=True)
            if real:
                raise RuntimeError(f"พากย์ไม่สำเร็จ: {e}")
            g = voice.gtts_line(text, SPEAK, tts.get("chars_per_sec", 13))
            if not g:
                raise RuntimeError("เสียงฟรีไม่ตอบ ลองใหม่อีกครั้ง")
            return {"audio": f"/speak/{g.name}", "voice": "Google"}
    return {"audio": f"/speak/{name}", "voice": "ElevenLabs" if provider == "elevenlabs" else "Edge"}


def add_glossary(word, reading, table="say_glossary"):
    """Teach every later video how to say a word (profile.json say_glossary: English -> Thai
    reading), or that a Thai spelling is wrong (say_fixes: wrong -> right, check.py warns)."""
    p = SKILL / "profile.json"
    profile = json.loads(p.read_text(encoding="utf-8"))
    profile.setdefault(table, {})[word] = reading
    write_json(p, profile)


def swap_words(o, word, read, cues_only=False):
    """Replace word in o's strings, in place: only under cue keys ("cue", "accentCue",
    "titleCue", ...) when cues_only, else every string except file paths."""
    items = o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()
    for k, v in list(items):
        if isinstance(v, str):
            named = isinstance(k, str)
            cue = named and (k == "cue" or k.endswith("Cue"))
            # file paths never change; say is replaced by the caller (once: read may contain word)
            path = named and k in ("media", "src", "svg", "bg", "audio", "say")
            if word in v and (cue if cues_only else not path):
                o[k] = v.replace(word, read)
        else:
            swap_words(v, word, read, cues_only)


def fix_reading(slug, word, read, lines=None, spelling=True):
    """A word the voice reads wrong, fixed everywhere it is used: in say, in every cue that waits
    for it (else the picture loses its timing), and when it was a wrong spelling, on screen, in
    the project's names, and in profile.json say_fixes so later scripts are warned."""
    project = project_dir(slug)
    with lock(slug):
        snapshot(project, "แก้คำอ่าน")
        code, out = run(PY, "script_txt.py", str(project))  # pick up any hand edits to script.txt first
        if code == 2:
            run(PY, "script_txt.py", str(project), "--take", "txt")
        script = read_json(project / "script.json")
        changed = []
        for i, line in enumerate(script["lines"]):
            if lines is not None and i not in lines:
                continue
            before = json.dumps(line, ensure_ascii=False)
            line["say"] = line.get("say", "").replace(word, read)
            swap_words(line, word, read, cues_only=not spelling)
            if json.dumps(line, ensure_ascii=False) != before:
                changed.append(i + 1)
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")
        if spelling:
            st = read_json(project / "studio.json", {})
            if any(word in n for n in st.get("names", [])):
                st["names"] = [n.replace(word, read) for n in st["names"]]
                write_json(project / "studio.json", st)
    # a fix of two letters is a sound, not a spelling worth warning about in every later script
    if spelling and len(word) >= 3:
        add_glossary(word, read, "say_fixes")
    return {"lines": changed}



# ---- posting finished videos (engine/publish.py) ------------------------------------------------
def publish_info(slug):
    """What the "โพสต์" dialog needs: the exported files, the connected accounts, the defaults for
    this style, Claude's draft text and earlier posts."""
    project = project_dir(slug)
    script = read_json(project / "script.json")
    name = script.get("name") or slug
    style = script.get("style") or "explainer"
    files = []
    for f in sorted(project.glob("*.mp4")):
        if f.stem.endswith("-draft") or not (f.stem == name or f.stem.startswith(name + "-")):
            continue
        try:
            w, h, sec = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                 "-of", "default=nw=1:nk=1", str(f)], text=True, creationflags=FLAGS).split()[:3]
            files.append({"name": f.name, "width": int(w), "height": int(h), "seconds": round(float(sec), 1),
                          "url": f"/files/{slug}/{f.name}?v={int(f.stat().st_mtime)}"})
        except Exception:
            continue
    def safe(fn):
        try:
            return fn()
        except Exception as e:
            return {"connected": False, "error": str(e)}
    st = read_json(project / "studio.json", {})
    prefs = (load_profile().get("publish") or {}).get(style, {})
    own = "channel_name" if style == "explainer" else "channel_handle"
    channel = script[own] if own in script else channel_defaults().get(style)
    return {"style": style, "channel": channel or "", "files": files,
            "youtube": safe(publish.youtube_status), "facebook": safe(publish.facebook_status),
            "prefs": prefs, "draft": st.get("post_draft"), "posts": st.get("posts", [])[-10:],
            "covers": covers(slug), "cover_t": st.get("cover_t")}


def save_publish_prefs(style, prefs):
    """Remember this style's last choices (which platforms, YouTube channel, Facebook page, privacy)."""
    p = SKILL / "profile.json"
    profile = json.loads(p.read_text(encoding="utf-8"))
    profile.setdefault("publish", {})[style] = {k: prefs[k] for k in ("youtube", "facebook", "yt_channel", "page", "privacy") if k in prefs}
    p.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def start_publish(slug, data):
    project = project_dir(slug)
    script = read_json(project / "script.json")
    targets = []
    for t in data.get("targets", []):
        f = project / Path(t["file"]).name
        if not f.is_file():
            raise RuntimeError(f"ไม่พบไฟล์ {t['file']}")
        t = {**t, "file": str(f)}
        if t.pop("thumb", False):
            # the cover in the video's own size (name-1080x1920.mp4 -> name-cover-1080x1920.jpg)
            name = script.get("name") or slug
            size = f.stem[len(name) + 1:] if f.stem.startswith(name + "-") else None
            cover = cover_path(project, name, size)
            if cover.is_file():
                t["thumb"] = str(cover)
        targets.append(t)
    if not targets:
        raise RuntimeError("ยังไม่ได้เลือกที่จะโพสต์")
    spec = {"project": str(project), "title": data.get("title", ""), "desc": data.get("desc", ""),
            "tags": data.get("tags", []), "fb_title": data.get("fb_title", ""), "fb_desc": data.get("fb_desc", ""),
            "publish_at": data.get("publish_at") or None, "targets": targets}
    spec_file = build_dir(project) / f"publish-{int(time.time())}.json"
    spec_file.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    save_publish_prefs(script.get("style") or "explainer", data.get("prefs", {}))
    return start_process_job("publish", slug, [PY, str(ENGINE / "publish.py"), "batch", str(spec_file)])

STYLES = ("explainer", "documentary", "editorial")


def channel_defaults(profile=None):
    """The channel each style shows by default (profile.json "channels", else the older settings)."""
    profile = profile or load_profile()
    ch = profile.get("channels") or {}
    old = {"explainer": profile.get("channel_name"), "documentary": (profile.get("documentary") or {}).get("channel_handle")}
    return {s: ch.get(s) if ch.get(s) is not None else old.get(s) for s in STYLES}


def save_channels(values):
    """Set the default channel per style; an empty value means none."""
    p = SKILL / "profile.json"
    profile = json.loads(p.read_text(encoding="utf-8"))
    ch = profile.setdefault("channels", {})
    for s in STYLES:
        if s in values:
            v = str(values[s] or "").strip()[:40]
            ch[s] = v or None
    p.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return channel_defaults(profile)


def set_tweaks(slug, items, fmt=None):
    """Move/scale parts of scenes by hand (script.json scene.tweaks, read by the template).
    items: [{i, path, x, y, s}], saved together as one undo step. A documentary keeps one set
    per size (scene["tweaks@1920x1080"]); fmt is the size the user moved them in."""
    project = project_dir(slug)
    with lock(slug):
        scenes = sorted({it["i"] + 1 for it in items})
        snapshot(project, f"ปรับตำแหน่ง {len(items)} ชิ้นในฉาก {', '.join(map(str, scenes))}")
        script = read_json(project / "script.json")
        for it in items:
            x, y, s, h = it.get("x", 0), it.get("y", 0), it.get("s", 1), bool(it.get("h"))
            scene = script["lines"][it["i"]].setdefault("scene", {})
            key = f"tweaks@{fmt or view_size(slug, script)}" if sizes_of(script) else "tweaks"
            tweaks = scene.setdefault(key, {})
            if abs(x) < 0.5 and abs(y) < 0.5 and abs(s - 1) < 0.005 and not h:
                tweaks.pop(it["path"], None)
            else:
                tweaks[it["path"]] = {"x": round(x, 1), "y": round(y, 1), "s": round(s, 3), **({"h": 1} if h else {})}
            if not tweaks:
                scene.pop(key)
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


def set_parts(slug, i, locked=None, groups=None, label="จัดชิ้นส่วน"):
    """Studio-only bookkeeping for a scene's parts: which are locked (cannot be selected) and
    which are grouped (selected together). The template ignores both."""
    project = project_dir(slug)
    with lock(slug):
        snapshot(project, f"{label} ในฉาก {i + 1}")
        script = read_json(project / "script.json")
        scene = script["lines"][i].setdefault("scene", {})
        # own key names: "groups" already means something in grid scenes
        for key, val in (("part_locked", locked), ("part_groups", groups)):
            if val is None:
                continue
            if val:
                scene[key] = val
            else:
                scene.pop(key, None)
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


def replace_text(slug, i, old, new):
    """The text tool: change words seen on screen in scene i. They come from the caption, a
    field of the scene, or a <text> in one of its drawings; every copy in that scene changes."""
    project = project_dir(slug)
    old, new = old.strip(), new.strip()
    if not old:
        raise RuntimeError("ไม่มีข้อความให้แก้")
    with lock(slug):
        script = read_json(project / "script.json")
        line = script["lines"][i]
        hits = 0

        def walk(o):
            nonlocal hits
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in ("svg", "bg", "src", "type", "cue") or k.endswith("Cue") or k == "tweaks":
                        continue
                    if isinstance(v, str) and old in v:
                        o[k] = v.replace(old, new)
                        hits += 1
                    else:
                        walk(v)
            elif isinstance(o, list):
                for n, v in enumerate(o):
                    if isinstance(v, str) and old in v:
                        o[n] = v.replace(old, new)
                        hits += 1
                    else:
                        walk(v)

        drawings = []

        def files(o):
            if isinstance(o, dict):
                for k in ("svg", "bg"):
                    if isinstance(o.get(k), str):
                        drawings.append(project / o[k])
                for v in o.values():
                    files(v)
            elif isinstance(o, list):
                for v in o:
                    files(v)

        files(line.get("scene", {}))
        changed_files = []
        for f in drawings:
            try:
                svg = f.read_text(encoding="utf-8")
            except OSError:
                continue
            esc_old = old.replace("&", "&amp;").replace("<", "&lt;")
            if esc_old in svg:
                changed_files.append((f, svg.replace(esc_old, new.replace("&", "&amp;").replace("<", "&lt;"))))
        caption_hit = old in line.get("caption", "")
        if not (caption_hit or changed_files):
            walk(line.get("scene", {}))
        if not (caption_hit or changed_files or hits):
            raise RuntimeError("หาข้อความนี้ในบทหรือภาพไม่เจอ ลองสั่ง Claude ในแชทแทน")
        snapshot(project, f"แก้ข้อความในฉาก {i + 1}")
        if caption_hit:
            line["caption"] = line["caption"].replace(old, new)
        for f, svg in changed_files:
            f.write_text(svg, encoding="utf-8", newline="")
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


SCENE_LABEL = {"add": "เพิ่มฉากหลังฉาก {n}", "duplicate": "ทำซ้ำฉาก {n}", "delete": "ลบฉาก {n}", "move": "ย้ายฉาก {n}",
               "split": "แยกประโยคฉาก {n}", "merge": "รวมฉาก {n} กับฉากถัดไป"}


def scene_op(slug, op, i, to=None, parts=None):
    """Add (after i), duplicate, delete, move, split (into parts=[a, b]) or merge (with i+1) a
    scene in script.json in one step, so one undo reverses it, keeping script.txt in step."""
    project = project_dir(slug)
    with lock(slug):
        code, _ = run(PY, "script_txt.py", str(project))
        if code == 2:
            run(PY, "script_txt.py", str(project), "--take", "txt")
        snapshot(project, SCENE_LABEL[op].format(n=i + 1))
        script = read_json(project / "script.json")
        lines = script["lines"]
        if op == "add":
            lines.insert(i + 1, {"say": "ฉากใหม่ พิมพ์บทพูดตรงนี้", "caption": "ฉากใหม่",
                                 "scene": {"type": "hero", "label": ""}})
        elif op == "duplicate":
            lines.insert(i + 1, copy.deepcopy(lines[i]))
        elif op == "delete":
            if len(lines) < 2:
                raise RuntimeError("คลิปต้องมีอย่างน้อย 1 ฉาก")
            lines.pop(i)
        elif op == "move":
            lines.insert(max(0, min(len(lines) - 1, to)), lines.pop(i))
        elif op == "split":
            a, b = (p.strip() for p in parts)
            if not a or not b:
                raise RuntimeError("แยกไม่ได้: ต้องมีคำทั้งสองฝั่งของจุดแยก")
            lines.insert(i + 1, copy.deepcopy(lines[i]))
            lines[i]["say"], lines[i + 1]["say"] = a, b
        elif op == "merge":
            if i + 1 >= len(lines):
                raise RuntimeError("ไม่มีประโยคถัดไปให้รวม")
            lines[i]["say"] = f'{lines[i]["say"]} {lines.pop(i + 1)["say"]}'
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


def media_sources(project):
    return read_json(project / "media" / "sources.json", {})


def set_scene_media(slug, i, rel, label, kind=None):
    """Point scene i at a media file and clear its "missing" note (one undo step); kind switches
    a photo scene to a clip scene (or back) for a video (or a picture)."""
    project = project_dir(slug)
    snapshot(project, label)
    script = read_json(project / "script.json")
    scene = script["lines"][i].setdefault("scene", {})
    scene["media"] = rel
    scene.pop("missing", None)
    if kind:
        scene["type"] = kind
    write_json(project / "script.json", script)
    run(PY, "script_txt.py", str(project), "--take", "json")


def add_media(slug, i, name, data):
    """A picture or clip the user dropped on scene i: saved under media/ and recorded as theirs."""
    project = project_dir(slug)
    suffix = Path(name).suffix.lower()
    if suffix not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm", ".mov"):  # .gif plays as a clip
        raise RuntimeError("ใช้ได้เฉพาะไฟล์รูป (jpg png webp) หรือคลิป (mp4 webm mov)")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name).stem).strip("-")[:40] or "file"
    script = read_json(project / "script.json")
    if not 0 <= i < len(script["lines"]):
        raise RuntimeError("ไม่พบฉากนี้")
    kind = script["lines"][i].get("scene", {}).get("type")
    video = suffix in (".mp4", ".webm", ".mov", ".gif")
    if video and kind not in ("photo", "clip", "full", "number", "quote"):
        raise RuntimeError("ฉากนี้ใส่ได้แค่รูป คลิปใส่ได้ในฉากรูป คลิป ภาพเต็มจอ ตัวเลข หรือคำพูด")
    if not video and kind == "clip":
        kind = "photo"
    if video and kind == "photo":
        kind = "clip"
    with lock(slug):
        dest = project / "media" / f"user-{stem}-{int(time.time())}{suffix}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(base64.b64decode(data))
        rel = dest.relative_to(project).as_posix()
        src = media_sources(project)
        src[rel] = {"kind": "user", "url": "user", "file": name, "scene": i + 1, "added": time.strftime("%Y-%m-%d")}
        write_json(project / "media" / "sources.json", src)
        set_scene_media(slug, i, rel, f"ใส่ภาพในฉาก {i + 1}", kind)
    return {"file": rel}


def candidates(slug):
    """Pictures Claude found but did not use (media/cand/), newest first."""
    project = project_dir(slug)
    src = media_sources(project)
    out = []
    for f in sorted((project / "media" / "cand").glob("*"), key=lambda f: -f.stat().st_mtime):
        rel = f.relative_to(project).as_posix()
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and not f.name.startswith(("sheet-", "look-")):
            info = src.get(rel, {})
            out.append({"file": rel, "url": f"/files/{slug}/{rel}", "page": info.get("page"), "scene": info.get("scene")})
    return out


def swap_media(slug, i, rel):
    """Use one of Claude's other candidates for scene i (moved from media/cand/ into media/)."""
    project = project_dir(slug)
    src_file = (project / rel).resolve()
    if not str(src_file).startswith(str((project / "media" / "cand").resolve())) or not src_file.is_file():
        raise RuntimeError("ไม่พบไฟล์ภาพนี้")
    with lock(slug):
        dest = project / "media" / src_file.name
        shutil.move(str(src_file), str(dest))
        src = media_sources(project)
        info = src.pop(rel, {})
        new = dest.relative_to(project).as_posix()
        src[new] = {**info, "scene": i + 1}
        write_json(project / "media" / "sources.json", src)
        set_scene_media(slug, i, new, f"เปลี่ยนภาพฉาก {i + 1}")
    return {"file": new}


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
                      "total_chars": len(" ".join(says)), "stale": stale,
                      "provider": load_profile()["tts"]["provider"]},
        "mp4": f"/files/{slug}/{mp4.name}?v={int(mp4.stat().st_mtime)}" if mp4.exists() else None,
        "draft": (lambda d: f"/files/{slug}/{d.name}?v={int(d.stat().st_mtime)}" if d.exists() else None)(project / f"{name}-draft.mp4"),
        "style": script.get("style") or "explainer",
        # a documentary's finished files, one per size
        "outputs": [{"size": z, "url": (lambda f: f"/files/{slug}/{f.name}?v={int(f.stat().st_mtime)}" if f.exists() else None)(project / f"{name}-{z}.mp4")}
                    for z in sizes_of(script)],
        "stamp": stamp(project),
    }


def stamp(project):
    """Newest change to anything the preview shows, so the page knows when Claude edited files."""
    newest = 0.0
    for p in [project / "script.json", project / "studio.json"]:
        if p.exists():
            newest = max(newest, p.stat().st_mtime)
    for p in project.rglob("*"):
        rel = p.relative_to(project).parts
        if "build" in rel or rel[0].startswith(".") or not p.is_file():
            continue
        if p.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".webm"):
            newest = max(newest, p.stat().st_mtime)
    return newest


# ---------------------------------------------------------------- history (undo)
# Before every change the project's own files (script, studio.json, pictures; not build/ or
# rendered videos) are copied to .history/<id>/, so any state can be brought back.

KEEP_SNAPSHOTS = 40


def tracked_files(project):
    for f in sorted(project.rglob("*")):
        rel = f.relative_to(project)
        if not f.is_file() or rel.parts[0] in ("build", ".history") or rel.parts[0].startswith("."):
            continue
        if f.suffix.lower() == ".mp4" and len(rel.parts) == 1:
            continue
        yield rel


def content_hash(project):
    h = hashlib.sha256()
    for rel in tracked_files(project):
        if rel.as_posix() == "studio.json":  # the Claude session id changes on every chat
            st = read_json(project / rel, {})
            st.pop("claude_session", None)
            h.update(b"studio.json" + json.dumps(st, sort_keys=True).encode())
            continue
        h.update(rel.as_posix().encode() + (project / rel).read_bytes())
    return h.hexdigest()[:16]


def snapshots(project):
    root = project / ".history"
    out = []
    for d in sorted(root.iterdir() if root.exists() else [], reverse=True):
        meta = read_json(d / "meta.json")
        if meta:
            out.append({"id": d.name, **meta})
    return out


def snapshot(project, label, coalesce=False):
    """Save the current state; skipped when nothing changed since the newest snapshot, and
    (coalesce) when the newest one has the same label and is under 90 s old, so a burst of
    typing keeps the state from before the burst."""
    current = content_hash(project)
    snaps = snapshots(project)
    if snaps and snaps[0]["hash"] == current:
        return None
    if coalesce and snaps and snaps[0]["label"] == label and time.time() - snaps[0]["time"] < 90:
        return None
    sid = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    dest = project / ".history" / sid
    for rel in tracked_files(project):
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project / rel, dest / rel)
    write_json(dest / "meta.json", {"label": label, "time": time.time(), "hash": current})
    (project / ".history" / "pointer").unlink(missing_ok=True)  # a new change ends any undo walk
    for old in snapshots(project)[KEEP_SNAPSHOTS:]:
        shutil.rmtree(project / ".history" / old["id"], ignore_errors=True)
    return sid


def restore(project, sid):
    """Bring back a snapshot, after saving the current state so the restore can be undone too."""
    src = project / ".history" / sid
    if not (src / "meta.json").exists():
        raise LookupError(sid)
    snapshot(project, "ก่อนย้อนกลับ")
    session = read_json(project / "studio.json", {}).get("claude_session")
    keep = {rel for rel in (f.relative_to(src) for f in src.rglob("*") if f.is_file()) if rel.name != "meta.json"
            or len(rel.parts) > 1}
    for rel in list(tracked_files(project)):
        if rel not in keep:
            (project / rel).unlink()
    for rel in keep:
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, project / rel)
    if session:  # keep talking to the same Claude conversation
        st = read_json(project / "studio.json", {})
        st["claude_session"] = session
        write_json(project / "studio.json", st)
    (project / ".history" / "pointer").write_text(sid, encoding="utf-8")
    # restored files keep their old times; touch the script so the page reloads
    os.utime(project / "script.json")


def undo(project):
    """Step back one snapshot: from the last restore if this is a walk back, else to the newest
    snapshot that differs from what is on disk now."""
    snaps = [x for x in snapshots(project) if x["label"] != "ก่อนย้อนกลับ"]
    pointer = project / ".history" / "pointer"
    current = content_hash(project)
    start = pointer.read_text(encoding="utf-8") if pointer.exists() else None
    for x in snaps:
        if start and x["id"] >= start:
            continue
        if x["hash"] != current:
            restore(project, x["id"])
            return x
    return None


def save_lines(slug, edits):
    """Write the user's say/caption edits into script.json and keep script.txt in step.
    Only the edited fields change, so edits Claude made meanwhile are kept."""
    project = project_dir(slug)
    with lock(slug):
        snapshot(project, "แก้บท", coalesce=True)
        code, out = run(PY, "script_txt.py", str(project))  # pick up any hand edits to script.txt first
        if code == 2:
            run(PY, "script_txt.py", str(project), "--take", "txt")
        script = read_json(project / "script.json")
        for e in edits:
            line = script["lines"][e["i"]]
            for k in ("say", "caption"):
                if k in e:
                    line[k] = e[k]
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


# ---------------------------------------------------------------- background jobs

JOBS = {}


class Job:
    def __init__(self, kind, slug):
        self.id, self.kind, self.slug = uuid.uuid4().hex[:10], kind, slug
        self.log, self.done, self.ok, self.result = [], False, None, None
        self.proc, self.stopped, self.queued = None, False, False
        self.started = time.time()
        JOBS[self.id] = self

    def stop(self):
        """End the job's process and everything it started (Claude runs tools as child processes)."""
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True,
                               creationflags=FLAGS)
            else:
                self.proc.kill()

    def add(self, kind, text):
        self.log.append({"kind": kind, "text": text})

    def view(self, since):
        return {"id": self.id, "kind": self.kind, "slug": self.slug, "queued": self.queued,
                "ahead": sum(1 for j in JOBS.values() if j.kind in EXPORTS and not j.done and j.started < self.started)
                if self.queued else 0,
                "done": self.done, "ok": self.ok,
                "result": self.result, "log": self.log[since:], "next": len(self.log)}


def busy(slug, kind):
    return next((j for j in JOBS.values() if j.slug == slug and j.kind == kind and not j.done), None)


EXPORT_LOCK = threading.Lock()
EXPORTS = ("render", "draft")


def start_process_job(kind, slug, cmd, cwd=ENGINE):
    job = Job(kind, slug)

    def work():
        if kind in EXPORTS:
            job.queued = True
            EXPORT_LOCK.acquire()
            job.queued = False
            if job.stopped:
                EXPORT_LOCK.release()
                job.add("error", "ยกเลิกแล้ว")
                job.ok, job.done = False, True
                return
        try:
            run_process(job, cmd, cwd)
        finally:
            if kind in EXPORTS:
                EXPORT_LOCK.release()

    threading.Thread(target=work, daemon=True).start()
    return job


def run_process(job, cmd, cwd):
    p = job.proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    creationflags=FLAGS)
    buf = b""
    while chunk := p.stdout.read1(4096):
        buf += chunk
        *parts, buf = re.split(rb"[\r\n]", buf)
        for part in parts:
            if part.strip():
                job.add("out", part.decode("utf-8", "replace"))
    if buf.strip():
        job.add("out", buf.decode("utf-8", "replace"))
    job.ok = p.wait() == 0 and not job.stopped
    if job.stopped:
        job.add("error", "หยุดแล้ว")
    job.done = True


# ---------------------------------------------------------------- Claude Code

def claude_exe():
    found = shutil.which("claude")
    if found:
        return found
    # the copy the Claude desktop app keeps for its Code tab
    hits = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Claude-Data\*\claude-code\*\*\claude.exe"))
    hits.sort(key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"[.\\/]", p)])
    return hits[-1] if hits else None


def claude_status():
    exe = claude_exe()
    if not exe:
        return {"found": False, "loggedIn": False}
    code, out = run(exe, "auth", "status", cwd=STUDIO)
    info = read_json_text(out) or {}
    return {"found": True, "path": exe, "loggedIn": bool(info.get("loggedIn")),
            "email": info.get("email"), "plan": info.get("subscriptionType")}


def claude_login():
    """Sign-in runs in its own console window: it opens the browser, and the user pastes the
    code back into that window. Nothing here sees the account details."""
    exe = claude_exe()
    if not exe:
        raise RuntimeError("ไม่พบ Claude Code")
    subprocess.Popen([exe, "auth", "login"], cwd=STUDIO,
                     creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0)


# ---------------------------------------------------------------- ElevenLabs key

def eleven_key():
    sys.path.insert(0, str(ENGINE))
    from tts import api_key
    return api_key()


class LimitedKey(RuntimeError):
    """The key works but may not read the account (no "User: read" permission)."""


def eleven_usage(key):
    """Remaining credits for a key, or raises with ElevenLabs' message."""
    req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        detail = read_json_text(e.read().decode("utf-8", "replace")) or {}
        msg = (detail.get("detail") or {}).get("message") if isinstance(detail.get("detail"), dict) else None
        if msg and "missing the permission" in msg:
            raise LimitedKey(msg)
        raise RuntimeError(f"ElevenLabs ตอบ {e.code}: {msg or 'คีย์ไม่ถูกต้องหรือไม่มีสิทธิ์อ่านข้อมูลบัญชี'}")
    used, limit = d.get("character_count", 0), d.get("character_limit", 0)
    return {"tier": d.get("tier"), "used": used, "limit": limit, "left": max(0, limit - used),
            "resets": d.get("next_character_count_reset_unix")}


def eleven_state():
    key = eleven_key()
    state = {"set": bool(key), "masked": f"…{key[-4:]}" if key else None}
    if key:
        try:
            state["usage"] = eleven_usage(key)
        except LimitedKey:
            state["note"] = "ดูเครดิตคงเหลือไม่ได้ เพราะคีย์นี้ไม่ได้เปิดสิทธิ์ User (read) ถ้าอยากเห็นเครดิต ให้เปิดสิทธิ์นี้ที่ elevenlabs.io"
        except Exception as e:
            state["error"] = str(e)
    return state


def save_eleven_key(key):
    """Kept where tts.py looks for it: a Windows user variable (and this process's environment)."""
    key = key.strip()
    if key:
        try:
            eleven_usage(key)  # refuse a key ElevenLabs does not accept
        except LimitedKey:
            pass  # a working key that just may not read the account
    os.environ.pop("ELEVENLABS_API_KEY", None)
    if key:
        os.environ["ELEVENLABS_API_KEY"] = key
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            if key:
                winreg.SetValueEx(k, "ELEVENLABS_API_KEY", 0, winreg.REG_SZ, key)
            else:
                try:
                    winreg.DeleteValue(k, "ELEVENLABS_API_KEY")
                except FileNotFoundError:
                    pass
    return eleven_state()


def gemini_state():
    key = gemini_tts.api_key()
    return {"set": bool(key), "masked": f"…{key[-4:]}" if key else None}


def save_gemini_key(key):
    """The preview voice's Google AI Studio key, kept as the Windows user variable GEMINI_API_KEY."""
    key = key.strip()
    if key and not gemini_tts.check_key(key):
        raise RuntimeError("Google ไม่รับคีย์นี้ ลองคัดลอกใหม่จาก aistudio.google.com")
    os.environ.pop(gemini_tts.VAR, None)
    if key:
        os.environ[gemini_tts.VAR] = key
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            if key:
                winreg.SetValueEx(k, gemini_tts.VAR, 0, winreg.REG_SZ, key)
            else:
                try:
                    winreg.DeleteValue(k, gemini_tts.VAR)
                except FileNotFoundError:
                    pass
    return gemini_state()


def settings_state():
    profile = load_profile()
    el = profile["tts"].get("elevenlabs", {})
    gm = profile["tts"].get("gemini", {})
    return {"claude": claude_status(), "eleven": eleven_state(), "gemini": gemini_state(),
            "channels": channel_defaults(profile),
            "preview": {"provider": profile["tts"].get("preview", "edge"), "voice": gm.get("voice"), "model": gm.get("model")},
            "voice": {"name": el.get("voice_name"), "model": el.get("model"),
                      "preview": profile["tts"].get("edge", {}).get("voice")},
            "output_dir": profile["output_dir"], "duration_sec": profile["duration_sec"],
            "claude_model": profile.get("claude_model") or ""}


CLAUDE_MODELS = ("", "opus", "sonnet", "haiku")


def save_claude_model(model):
    """The Claude model Studio's chats run on ("" is the account's default)."""
    if model not in CLAUDE_MODELS:
        raise RuntimeError("ไม่รู้จักรุ่นนี้")
    p = SKILL / "profile.json"
    profile = json.loads(p.read_text(encoding="utf-8"))
    if model:
        profile["claude_model"] = model
    else:
        profile.pop("claude_model", None)
    write_json(p, profile)
    return {"claude_model": model}


def read_json_text(text):
    try:
        return json.loads(text[text.index("{"):])
    except ValueError:
        return None


def system_prompt(project):
    return (STUDIO / "claude_prompt.md").read_text(encoding="utf-8").format(
        project=project, skill=SKILL, engine=ENGINE, studio=STUDIO, root=projects_root())


def start_chat(slug, text, topic=None):
    """A message to Claude about one clip, or (no slug) a new clip about `topic`: the topic the user
    typed is kept in the new project's studio.json, where the start page shows it as the clip's name."""
    exe = claude_exe()
    if slug:
        project = project_dir(slug)
        snapshot(project, "ก่อนสั่ง Claude: " + re.sub(r"^(\[[^\]]*\]\s*)+", "", text)[:50])
        cwd, studio = project, read_json(project / "studio.json", {})
        session = studio.get("claude_session")
    else:
        cwd, studio, session = projects_root(), None, None
        text = ("[สร้างคลิปใหม่] " + text)
        before = {d.name for d in projects_root().iterdir() if d.is_dir()}
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits",
           "--allowedTools", "Read,Edit,Write,Glob,Grep,WebSearch,WebFetch,"
                             "Bash(python:*),Bash(node:*),Bash(ffmpeg:*),Bash(ffprobe:*),Bash(npm i:*)",
           "--add-dir", str(SKILL), str(projects_root()),
           "--append-system-prompt", system_prompt(cwd if slug else "(ยังไม่มี ให้สร้างใหม่)")]
    if session:
        cmd += ["--resume", session]
    model = load_profile().get("claude_model")
    if model:
        cmd += ["--model", model]
    job = Job("chat", slug)

    def work():
        p = job.proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, creationflags=FLAGS)
        p.stdin.write(text.encode("utf-8"))
        p.stdin.close()
        sid = None
        for raw in p.stdout:
            ev = read_json_text(raw.decode("utf-8", "replace"))
            if not ev:
                continue
            sid = ev.get("session_id") or sid
            if ev.get("type") == "assistant":
                for c in ev["message"].get("content", []):
                    if c.get("type") == "text" and c["text"].strip():
                        job.add("text", c["text"])
                    elif c.get("type") == "tool_use":
                        job.add("tool", tool_summary(c["name"], c.get("input", {})))
            elif ev.get("type") == "result":
                job.ok = not ev.get("is_error")
                if ev.get("is_error"):
                    job.add("error", ev.get("result") or "Claude ทำงานไม่สำเร็จ")
                m = re.search(r"PROJECT:\s*([\w.-]+)", ev.get("result") or "")
                job.result = {"project": m.group(1)} if m else None
        err = p.stderr.read().decode("utf-8", "replace").strip()
        if job.stopped:
            job.add("error", "หยุดแล้ว ถ้า Claude แก้ค้างไว้ครึ่งทาง กดย้อนกลับได้")
            job.ok = False
        elif p.wait() and not job.log:
            job.add("error", err[-600:] or "Claude ทำงานไม่สำเร็จ")
            job.ok = False
        if slug and sid:
            proj = project_dir(slug)
            st = read_json(proj / "studio.json", {})
            st["claude_session"] = sid
            write_json(proj / "studio.json", st)
        elif not slug:
            # the new project: the one Claude named, else (it stopped early, say at a usage limit)
            # the one folder it made, so the topic sticks and a later chat there resumes the session
            made = [d.name for d in projects_root().iterdir() if d.is_dir() and d.name not in before]
            name = job.result["project"] if job.result else made[0] if len(made) == 1 else None
            try:
                proj = project_dir(name) if name else None
            except LookupError:
                proj = None
            if proj:
                if not job.result:
                    job.result = {"partial": proj.name}  # the start page offers to carry on there
                st = read_json(proj / "studio.json", {})
                if sid:
                    st["claude_session"] = sid
                if topic and not st.get("topic"):
                    st["topic"] = topic.strip()[:200]
                write_json(proj / "studio.json", st)
        job.done = True

    threading.Thread(target=work, daemon=True).start()
    return job


def tool_summary(name, inp):
    if name in ("Read", "Edit", "Write"):
        return f"{name} {Path(inp.get('file_path', '')).name}"
    if name == "Bash":
        return "$ " + inp.get("command", "")[:90]
    if name in ("WebSearch", "WebFetch"):
        return f"{name} {inp.get('query') or inp.get('url', '')}"[:110]
    return name


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(body, bytes):
            body = (json.dumps(body, ensure_ascii=False) if ctype.startswith("application/json") else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def file(self, path, root):
        path = Path(path).resolve()
        if root.resolve() not in path.parents or not path.is_file():
            return self.send(404, {"error": "not found"})
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        size = path.stat().st_size
        # ranges, so the audio element can seek
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        with open(path, "rb") as f:
            if m and (m.group(1) or m.group(2)):
                start = int(m.group(1)) if m.group(1) else size - int(m.group(2))
                end = int(m.group(2)) if m.group(1) and m.group(2) else size - 1
                f.seek(start)
                data = f.read(end - start + 1)
                return self.send(206, data, ctype, {"Content-Range": f"bytes {start}-{end}/{size}",
                                                    "Accept-Ranges": "bytes"})
            return self.send(200, f.read(), ctype, {"Accept-Ranges": "bytes"})

    def do_GET(self):
        url = urlparse(self.path)
        parts = [unquote(p) for p in url.path.strip("/").split("/")]
        q = parse_qs(url.query)
        try:
            if url.path in ("/", "/index.html"):
                return self.file(WEB / "index.html", WEB)
            if parts[0] == "web":
                return self.file(WEB.joinpath(*parts[1:]), WEB)
            if url.path == "/engine/preview.html":
                return self.preview_page(q["p"][0], q.get("v", ["0"])[0])
            if parts[0] == "engine":
                return self.file(ENGINE.joinpath(*parts[1:]), ENGINE)
            if parts[0] == "speak":
                return self.file(SPEAK / parts[1], SPEAK)
            if parts[0] == "files":
                project = (projects_root() / parts[1]).resolve()
                return self.file(project.joinpath(*parts[2:]), project)
            if url.path == "/api/projects":
                return self.send(200, list_projects())
            if url.path == "/api/channels":
                return self.send(200, channel_defaults())
            if url.path == "/api/claude":
                return self.send(200, claude_status())
            if url.path == "/api/settings":
                return self.send(200, settings_state())
            if url.path == "/api/queue":
                return self.send(200, [j.view(max(0, len(j.log) - 1)) for j in sorted(JOBS.values(), key=lambda j: j.started)
                                       if j.kind in EXPORTS and (not j.done or time.time() - j.started < 3600)])
            if parts[:2] == ["api", "jobs"]:
                job = JOBS.get(parts[2])
                return self.send(200, job.view(int(q.get("since", ["0"])[0])) if job else {"error": "no job"})
            if parts[:2] == ["api", "p"]:
                slug = parts[2]
                what = parts[3] if len(parts) > 3 else ""
                if what == "":
                    return self.send(200, project_state(slug))
                if what == "timeline.js":
                    if slug not in PREPARED:
                        refresh(slug)
                    return self.send(200, PREPARED[slug]["js"], "text/javascript; charset=utf-8")
                if what == "candidates":
                    return self.send(200, candidates(slug))
                if what == "history":
                    project = project_dir(slug)
                    current = content_hash(project)
                    return self.send(200, [{**x, "current": x["hash"] == current} for x in snapshots(project)])
                if what == "publish":
                    return self.send(200, publish_info(slug))
                if what == "stamp":
                    return self.send(200, {"stamp": stamp(project_dir(slug)),
                                           "jobs": [j.view(len(j.log)) for j in JOBS.values()
                                                    if j.slug == slug and not j.done]})
            self.send(404, {"error": "not found"})
        except LookupError:
            self.send(404, {"error": "ไม่พบโปรเจกต์"})
        except Exception as e:  # report to the page instead of dropping the connection
            self.send(500, {"error": str(e)[-1500:]})

    def preview_page(self, slug, version):
        style = read_json(project_dir(slug) / "script.json").get("style")
        page = {"documentary": "docu.html", "editorial": "editorial.html"}.get(style, "template.html")
        html = (ENGINE / page).read_text(encoding="utf-8")
        tag = f'<script src="/api/p/{slug}/timeline.js?v={version}"></script>'
        # relative paths in the template (gsap, fonts) resolve against /engine/
        html = html.replace("<head>", f'<head>\n<base href="/engine/">\n{tag}', 1)
        self.send(200, html, "text/html; charset=utf-8")

    def do_POST(self):
        url = urlparse(self.path)
        parts = [unquote(p) for p in url.path.strip("/").split("/")]
        try:
            data = self.body()
            if url.path == "/api/settings/claude-login":
                claude_login()
                return self.send(200, {"ok": True})
            if url.path == "/api/publish/youtube-login":
                if any(j.kind == "ytlogin" and not j.done for j in JOBS.values()):
                    return self.send(409, {"error": "กำลังรอเชื่อม YouTube อยู่แล้ว ดูที่เบราว์เซอร์"})
                return self.send(200, start_process_job("ytlogin", None, [PY, str(ENGINE / "publish.py"), "youtube-login"]).view(0))
            if url.path == "/api/settings/channels":
                return self.send(200, save_channels(data))
            if url.path == "/api/settings/claude-model":
                try:
                    return self.send(200, save_claude_model(str(data.get("model") or "")))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if url.path == "/api/settings/gemini":
                try:
                    return self.send(200, save_gemini_key(data.get("key", "")))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if url.path == "/api/settings/eleven":
                try:
                    return self.send(200, save_eleven_key(data.get("key", "")))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if parts[:2] == ["api", "jobs"] and len(parts) == 4 and parts[3] == "stop":
                job = JOBS.get(parts[2])
                if job:
                    job.stop()
                return self.send(200, {"ok": bool(job)})
            if url.path == "/api/speak":
                try:
                    return self.send(200, speak(data["text"].strip()[:300], bool(data.get("real"))))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if url.path == "/api/glossary":
                add_glossary(data["word"].strip(), data["reading"].strip())
                return self.send(200, {"ok": True})
            if parts[:2] == ["api", "p"] and len(parts) == 4 and parts[3] == "reading":
                word, read = data["word"].strip(), data["read"].strip()
                if not word or not read or word == read:
                    return self.send(400, {"error": "ไม่มีคำให้เปลี่ยน"})
                lines = data.get("lines")
                return self.send(200, fix_reading(parts[2], word, read, None if lines is None else set(lines),
                                                  bool(data.get("spelling", True))))
            if url.path == "/api/chat":
                if not claude_status()["loggedIn"]:
                    return self.send(409, {"error": "Claude Code ยังไม่ได้ล็อกอิน"})
                slug = data.get("slug")
                if busy(slug, "chat"):
                    return self.send(409, {"error": "Claude กำลังทำงานอยู่"})
                return self.send(200, start_chat(slug, data["text"], data.get("topic")).view(0))
            if parts[:2] == ["api", "p"]:
                slug, what = parts[2], parts[3]
                project = project_dir(slug)
                if what == "refresh":
                    return self.send(200, refresh(slug))
                if what == "topic":
                    # the clip's name on the start page (the post title stays the post's own)
                    topic = str(data.get("topic") or "").strip()[:200]
                    with lock(slug):
                        st = read_json(project / "studio.json", {})
                        st["topic"] = topic
                        write_json(project / "studio.json", st)
                    return self.send(200, {"topic": topic})
                if what == "undo":
                    with lock(slug):
                        x = undo(project)
                    return self.send(200, {"restored": x})
                if what == "restore":
                    with lock(slug):
                        restore(project, data["id"])
                    return self.send(200, {"ok": True})
                if what == "text":
                    try:
                        replace_text(slug, data["i"], data["old"], data["new"])
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                    return self.send(200, {"ok": True})
                if what == "parts":
                    set_parts(slug, data["i"], data.get("locked"), data.get("groups"), data.get("label", "จัดชิ้นส่วน"))
                    return self.send(200, {"ok": True})
                if what == "format":
                    script = read_json(project / "script.json")
                    if data.get("fmt") not in sizes_of(script):
                        return self.send(400, {"error": "ขนาดนี้ไม่มีในคลิป"})
                    VIEW_FMT[slug] = data["fmt"]
                    return self.send(200, refresh(slug))
                if what == "media":
                    try:
                        return self.send(200, add_media(slug, data["i"], data["name"], data["data"]))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "swap":
                    try:
                        return self.send(200, swap_media(slug, data["i"], data["file"]))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "tweak":
                    set_tweaks(slug, data["items"], data.get("fmt"))
                    return self.send(200, {"ok": True})
                if what == "scenes":
                    scene_op(slug, data["op"], data["i"], data.get("to"), data.get("parts"))
                    return self.send(200, {"ok": True})
                if what == "sfx":
                    return self.send(200, preview_sfx(slug, data["events"], data["total"]))
                if what == "thumbs":
                    return self.send(200, make_thumbs(slug))
                if what == "cover":
                    return self.send(200, make_cover(slug, data.get("t")))
                if what == "lines":
                    save_lines(slug, data["edits"])
                    return self.send(200, {"ok": True})
                if what == "studio":
                    st = read_json(project / "studio.json", {})
                    st.update({k: data[k] for k in ("names", "facts") if k in data})
                    write_json(project / "studio.json", st)
                    return self.send(200, {"ok": True})
                if what == "publish":
                    if busy(slug, "publish"):
                        return self.send(409, {"error": "กำลังโพสต์คลิปนี้อยู่"})
                    try:
                        return self.send(200, start_publish(slug, data).view(0))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "post-draft":
                    if busy(slug, "postdraft"):
                        return self.send(409, {"error": "Claude กำลังร่างข้อความอยู่"})
                    return self.send(200, start_process_job("postdraft", slug, [PY, str(STUDIO / "post_draft.py"), str(project)]).view(0))
                if what in ("voice", "render", "draft"):
                    if busy(slug, what) or what == "voice" and busy(slug, "render"):
                        return self.send(409, {"error": "งานนี้กำลังทำหรือรอคิวอยู่แล้ว"})
                    if what == "render":
                        # "real": the ElevenLabs voice; "free": the preview voice (Gemini or Edge), no
                        # credits. Unsaid, the real voice when it is up to date, else the free one.
                        real_ok = real_voice_current(project, read_json(project / "script.json"))
                        voice = data.get("voice") or ("real" if real_ok else "free")
                        if voice == "real" and not real_ok:
                            return self.send(409, {"error": f"{slug}: ต้องพากย์เสียงจริงก่อน หรือเลือกส่งออกด้วยเสียงฟรี"})
                        if voice == "free":
                            refresh(slug)  # the preview voice must match the script as it is now
                        cmd = [PY, "make.py", str(project), *(["--free-voice"] if voice == "free" else [])]
                        sizes = [z for z in data.get("sizes") or [] if isinstance(z, str) and re.fullmatch(r"\d+x\d+", z)]
                        if sizes:
                            cmd += ["--sizes", ",".join(sizes)]
                    elif what == "draft":
                        if slug not in PREPARED:
                            refresh(slug)
                        prep = PREPARED[slug]
                        name = read_json(project / "script.json").get("name") or slug
                        size = view_size(slug, read_json(project / "script.json"))
                        cmd = ["node", "render.mjs", str(project), "--draft", "--half", "--timeline", str(prep["tl"]),
                               "--voice", str(prep["voice_file"]), "--out", str(project / f"{name}-draft.mp4"),
                               *(["--format", size] if size else [])]
                    else:
                        cmd = [PY, "tts.py", str(project)]
                    return self.send(200, start_process_job(what, slug, cmd).view(0))
            self.send(404, {"error": "not found"})
        except LookupError:
            self.send(404, {"error": "ไม่พบโปรเจกต์"})
        except Exception as e:
            self.send(500, {"error": str(e)[-1500:]})

    do_PUT = do_POST
    do_HEAD = do_GET


def list_projects():
    out = []
    defaults = channel_defaults()
    for p in projects_root().iterdir():
        s = read_json(p / "script.json")
        if not s:
            continue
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
        out.append({"slug": p.name, "name": name, "lines": len(s.get("lines", [])), "style": style,
                    "channel": s[own] if own in s else defaults.get(style) or "",
                    "modified": (p / "script.json").stat().st_mtime, "seconds": tl.get("total"),
                    "topic": st.get("topic") or "",
                    "title": (st.get("post_draft") or {}).get("title") or "",
                    "hook": re.sub(r"[\[\]]", "", next((l.get("caption") for l in s.get("lines", []) if l.get("caption")), "")),
                    "thumb": thumb, "posted": posted,
                    "mp4": any(f for f in p.glob("*.mp4") if not f.stem.endswith("-draft"))})
    return sorted(out, key=lambda x: -x["modified"])


class Server(ThreadingHTTPServer):
    # on Windows address reuse lets a second copy bind the same port silently
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True


def main():
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8797
    ensure_ffmpeg()
    mimetypes.add_type("text/javascript", ".mjs")
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("font/woff2", ".woff2")
    mimetypes.add_type("image/svg+xml", ".svg")
    url = f"http://127.0.0.1:{port}/"
    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError:  # the port is taken: show the studio if that is what holds it
        try:
            urllib.request.urlopen(url + "web/app.js", timeout=3)
            webbrowser.open(url)
        except OSError:
            sys.exit(f"port {port} is used by another program; start with --port <other number>")
        return
    print(f"Explainer Studio: {url}  (ปิดหน้าต่างนี้เพื่อหยุด)")
    if "--no-open" not in sys.argv:
        webbrowser.open(url)
    server.serve_forever()


if __name__ == "__main__":
    main()
