"""Paths, profile.json, JSON files, child processes and per-clip locks: what the other Studio modules build on."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

STUDIO = Path(__file__).resolve().parent
SKILL = STUDIO.parent
ENGINE = SKILL / "engine"
WEB = STUDIO / "web"
sys.path.insert(0, str(ENGINE))
from common import doc_sizes, find_project, load_profile  # noqa: E402


# python.exe, never pythonw.exe: a pythonw child has no console to share, so every ffmpeg or
# ffprobe it starts would open (and flash) a console window of its own
_console_py = Path(sys.executable).with_name("python.exe")
PY = str(_console_py) if Path(sys.executable).name.lower() == "pythonw.exe" and _console_py.is_file() else sys.executable
# child scripts print Thai; without this they write in the console code page (cp874)
os.environ["PYTHONIOENCODING"] = "utf-8"
FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def projects_root():
    return Path(load_profile()["output_dir"])


def project_dir(slug):
    p = find_project(projects_root(), slug)
    if not p:
        raise LookupError(slug)
    return p.resolve()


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


STYLES = ("explainer", "documentary", "editorial", "viral", "town")


def channel_defaults(profile=None):
    """The channel each style shows by default (profile.json "channels", else the older settings)."""
    profile = profile or load_profile()
    ch = profile.get("channels") or {}
    old = {"explainer": profile.get("channel_name"), "documentary": (profile.get("documentary") or {}).get("channel_handle")}
    return {s: ch.get(s) if ch.get(s) is not None else old.get(s) for s in STYLES}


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


def read_json_text(text):
    try:
        return json.loads(text[text.index("{"):])
    except ValueError:
        return None
