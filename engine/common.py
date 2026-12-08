"""Shared paths and helpers for the explainer engine."""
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
STYLES_DIRS = ("explainer", "documentary", "editorial", "viral")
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
