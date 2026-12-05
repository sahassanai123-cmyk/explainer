"""Posting finished videos (engine/publish.py) and the default channel per style."""
import json
import subprocess
import time
from pathlib import Path

from core import channel_defaults, ENGINE, FLAGS, project_dir, PY, read_json, SKILL, STYLES
from jobs import start_process_job
from projects import cover_path, covers
from common import build_dir, load_profile
import publish


# ---- posting finished videos (engine/publish.py) ------------------------------------------------
def file_cover(project, script, f):
    """The cover in the video's own size (name-1080x1920.mp4 -> name-cover-1080x1920.jpg), or None."""
    name = script.get("name") or project.name
    size = f.stem[len(name) + 1:] if f.stem.startswith(name + "-") else None
    cover = cover_path(project, name, size)
    return cover if cover.is_file() else None


def post_clip_info(slug):
    """One clip's part of the "โพสต์" dialog: the exported files (each with the cover that goes
    with it), the defaults for this style, Claude's draft text and earlier posts."""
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
            cover = file_cover(project, script, f)
            files.append({"name": f.name, "width": int(w), "height": int(h), "seconds": round(float(sec), 1),
                          "url": f"/files/{slug}/{f.name}?v={int(f.stat().st_mtime)}",
                          "cover": f"/files/{slug}/{cover.name}?v={int(cover.stat().st_mtime)}" if cover else None})
        except Exception:
            continue
    st = read_json(project / "studio.json", {})
    prefs = (load_profile().get("publish") or {}).get(style, {})
    own = "channel_name" if style == "explainer" else "channel_handle"
    channel = script[own] if own in script else channel_defaults().get(style)
    return {"slug": slug, "style": style, "channel": channel or "", "files": files,
            "prefs": prefs, "draft": st.get("post_draft"), "posts": st.get("posts", [])[-10:],
            "covers": covers(slug), "cover_t": st.get("cover_t")}


def post_accounts():
    """The connected YouTube channels and Facebook Pages (an account that fails says why)."""
    def safe(fn):
        try:
            return fn()
        except Exception as e:
            return {"connected": False, "error": str(e)}
    return {"youtube": safe(publish.youtube_status), "facebook": safe(publish.facebook_status)}


def publish_info(slug):
    """What the "โพสต์" dialog needs: the clip's part and the connected accounts."""
    return {**post_clip_info(slug), **post_accounts()}


def publish_batch_info(slugs):
    """The start page's batch post dialog: the accounts once, then each picked clip's part (a
    clip that is gone carries an error instead)."""
    clips = []
    for slug in slugs:
        try:
            clips.append(post_clip_info(slug))
        except LookupError:
            clips.append({"slug": slug, "error": "ไม่พบโปรเจกต์"})
    return {**post_accounts(), "clips": clips}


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
        if t.pop("thumb", False):  # YouTube thumbnail or Facebook cover, in the video's own size
            cover = file_cover(project, script, f)
            if cover:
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
