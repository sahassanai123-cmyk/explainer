"""Shared paths and helpers for the explainer engine."""
import re
import glob
import json
import os
import shutil
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
SKILL = ENGINE.parent
PROFILE = SKILL / "profile.json"


def load_profile():
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    # "~/Desktop/Explainer" works on any machine: ~ is the user's home folder
    if profile.get("output_dir"):
        profile["output_dir"] = os.path.expanduser(profile["output_dir"]).replace("\\", "/")
    return profile


# Where clips live under output_dir: one folder per clip type, and finished videos apart from the
# working files, also by type, so a posted clip's project can be deleted and its video kept:
#   <output_dir>/viral/<slug>/script.json ...      the project (script, media, build, history)
#   <output_dir>/videos/viral/<name>.mp4           its exported video (a hard link: no extra space)
# Projects made before this layout sit at <output_dir>/<slug>/ and are still found there.
STYLES_DIRS = ("explainer", "documentary", "editorial", "viral", "town")
VIDEOS_DIR = "videos"


def style_dir(style):
    return style if style in STYLES_DIRS else "explainer"


def project_dirs(root):
    """Every project folder (one with a script.json) under output_dir, both layouts."""
    root = Path(root)
    if not root.is_dir():
        return []
    out = []
    for d in root.iterdir():
        if not d.is_dir() or d.name == VIDEOS_DIR:
            continue
        if (d / "script.json").is_file():
            out.append(d)
        elif d.name in STYLES_DIRS:
            out += [x for x in d.iterdir() if x.is_dir() and (x / "script.json").is_file()]
    return out


MADE_FILE = "made.json"  # in videos/: the record of every clip that was deleted


def clip_record(project):
    """What a clip was about: its name, type, topic, category, first lines and source videos."""
    project = Path(project)
    def load(p):
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        except (OSError, ValueError):
            return {}
    script, st, sources = load(project / "script.json"), load(project / "studio.json"), load(project / "media" / "sources.json")
    urls = sorted({v["url"] for v in sources.values() if isinstance(v, dict) and v.get("url")})
    return {"project": project.name, "style": script.get("style") or "explainer", "topic": st.get("topic"),
            "category": script.get("category"),
            "story": " ".join(l.get("say", "") for l in script.get("lines", [])[:3]), "videos": urls}


def remember_clip(root, project):
    """Keep a clip's record in videos/made.json before its folder is deleted, so a new clip
    still knows the story was done."""
    f = Path(root) / VIDEOS_DIR / MADE_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        made = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    except ValueError:
        made = []
    rec = clip_record(project)
    made = [m for m in made if m.get("project") != rec["project"]] + [rec]
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(made, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def made_clips(root):
    """Every clip ever made: the projects on disk, the deleted ones recorded in videos/made.json,
    and, for a finished video in videos/<type>/ with neither, its name alone."""
    root = Path(root)
    out = [clip_record(d) for d in project_dirs(root)]
    names = {c["project"] for c in out}
    try:
        f = root / VIDEOS_DIR / MADE_FILE
        for m in json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []:
            if m.get("project") and m["project"] not in names:
                out.append(m)
                names.add(m["project"])
    except (OSError, ValueError):
        pass
    for style in STYLES_DIRS:
        d = root / VIDEOS_DIR / style
        for v in sorted(d.glob("*.mp4")) if d.is_dir() else []:
            name = re.sub(r"-\d+x\d+$", "", v.stem)
            if name not in names and not any(name.startswith(n + "-") for n in names):
                out.append({"project": name, "style": style, "topic": None, "category": None, "story": "",
                            "videos": [], "only_name": True})
                names.add(name)
    return out


def find_project(root, slug):
    """The folder of the project called slug (its type folder first, then the old flat place), or None."""
    root = Path(root)
    if not slug or slug != Path(slug).name or slug in STYLES_DIRS or slug == VIDEOS_DIR or slug.startswith("."):
        return None
    for d in [root / t / slug for t in STYLES_DIRS] + [root / slug]:
        if (d / "script.json").is_file():
            return d
    return None


def load_script(project):
    return json.loads((Path(project) / "script.json").read_text(encoding="utf-8"))


# styles exported in several sizes from one script and one voice (9:16 first, then 16:9)
MULTI_SIZE = ("documentary", "editorial")


def doc_sizes(script):
    """A documentary's or editorial's sizes as "WxH", primary first (both 9:16 and 16:9 when it
    lists none); [] for an explainer."""
    if script.get("style") not in MULTI_SIZE:
        return []
    formats = script.get("formats") or [{"width": 1080, "height": 1920}, {"width": 1920, "height": 1080}]
    return [f"{f['width']}x{f['height']}" for f in formats]


def build_dir(project):
    d = Path(project) / "build"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_ffmpeg():
    """Put ffmpeg on PATH even when this process started before it was installed."""
    if shutil.which("ffmpeg"):
        return
    pattern = os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\ffmpeg-*\bin")
    hits = glob.glob(pattern)
    if not hits:
        raise SystemExit("ffmpeg not found. Install it with: winget install Gyan.FFmpeg")
    os.environ["PATH"] += os.pathsep + hits[0]
