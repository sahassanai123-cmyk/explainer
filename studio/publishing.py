"""Posting finished videos (engine/publish.py) and the default channel per style."""
import json
import re
import subprocess
import time
from pathlib import Path

from core import channel_defaults, ENGINE, FLAGS, lock, project_dir, PY, read_json, SKILL, STYLES, write_json
from jobs import start_process_job
from projects import cover_path, covers
from common import build_dir, doc_sizes, load_profile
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


# ---- covers: an image of the user's own, and a second try at posts whose cover did not go on ----
COVER_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def upload_cover(slug, data_url):
    """Make an image the user picked the clip's cover: cropped to fill each size the clip comes in
    (a 16:9 cover at 1280x720, YouTube's thumbnail size), saved where the covers made from a frame
    go, so posting picks it up the same way."""
    import base64
    from projects import cover_path, covers
    project = project_dir(slug)
    script = read_json(project / "script.json")
    m = re.match(r"data:([\w/+.-]+);base64,(.*)$", data_url or "", re.S)
    if not m or m.group(1) not in COVER_TYPES:
        raise RuntimeError("ใช้ได้เฉพาะรูป JPG, PNG หรือ WebP")
    raw = base64.b64decode(m.group(2))
    if len(raw) > 20 * 1024 * 1024:
        raise RuntimeError("รูปใหญ่เกิน 20 MB")
    src = build_dir(project) / f"cover-upload{COVER_TYPES[m.group(1)]}"
    src.write_bytes(raw)
    name = script.get("name") or slug
    fmt = script.get("format") or load_profile().get("format") or {"width": 1080, "height": 1920}
    for size in doc_sizes(script) or [None]:
        w, h = map(int, size.split("x")) if size else (int(fmt["width"]), int(fmt["height"]))
        if w > h and w > 1280:
            w, h = 1280, 720
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf",
                            f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-frames:v", "1",
                            "-q:v", "3", str(cover_path(project, name, size))], capture_output=True, creationflags=FLAGS)
        if r.returncode:
            raise RuntimeError("แปลงรูปไม่สำเร็จ: " + r.stderr.decode("utf-8", "replace")[-300:])
    with lock(slug):
        st = read_json(project / "studio.json", {})
        st["cover_src"] = "upload"
        write_json(project / "studio.json", st)
    return {"covers": covers(slug)}


def retry_thumbs(slug):
    """Put the clip's cover on its posts whose cover failed (a YouTube channel verified since,
    a Facebook token given the permission since). Each post's result is saved back in studio.json."""
    project = project_dir(slug)
    script = read_json(project / "script.json")
    st = read_json(project / "studio.json", {})
    pages = None
    out = []
    for post in st.get("posts", []):
        if not post.get("thumbnail_error") or post.get("thumbnail") or not post.get("id"):
            continue
        cover = file_cover(project, script, project / (post.get("file") or ""))
        row = {"platform": post["platform"], "url": post.get("url"), "where": post.get("channel") or post.get("page")}
        try:
            if not cover:
                raise RuntimeError("ยังไม่มีปกของไฟล์นี้")
            if post["platform"] == "youtube":
                cid = publish.youtube_channel_id(post.get("channel"))
                if not cid:
                    raise RuntimeError(f"ยังไม่ได้เชื่อมช่อง {post.get('channel')}")
                publish.youtube_thumbnail(post["id"], str(cover), cid)
            else:
                if pages is None:
                    pages = (publish.facebook_status() or {}).get("pages") or []
                pid = next((p["id"] for p in pages if p.get("name") == post.get("page")), None)
                publish.facebook_cover(post["id"], str(cover), page_id=pid, waits=())
            post["thumbnail"] = True
            post.pop("thumbnail_error", None)
            row["ok"] = True
        except Exception as e:
            post["thumbnail_error"] = str(e)
            row["error"] = str(e)
        out.append(row)
    with lock(slug):
        fresh = read_json(project / "studio.json", {})
        fresh["posts"] = st.get("posts", [])
        write_json(project / "studio.json", fresh)
    return {"results": out}
