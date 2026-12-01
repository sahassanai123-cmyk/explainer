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
    return json.loads(PROFILE.read_text(encoding="utf-8"))


def load_script(project):
    return json.loads((Path(project) / "script.json").read_text(encoding="utf-8"))


def doc_sizes(script):
    """A documentary's sizes as "WxH", primary first (both 9:16 and 16:9 when it lists none);
    [] for an explainer."""
    if script.get("style") != "documentary":
        return []
    formats = script.get("formats") or [{"width": 1080, "height": 1920}, {"width": 1920, "height": 1080}]
    return [f"{f['width']}x{f['height']}" for f in formats]


def doc_sizes(script):
    """A documentary's sizes as "WxH", primary first (both 9:16 and 16:9 when it lists none);
    [] for an explainer."""
    if script.get("style") != "documentary":
        return []
    formats = script.get("formats") or [{"width": 1080, "height": 1920}, {"width": 1920, "height": 1080}]
    return [f"{f['width']}x{f['height']}" for f in formats]


def doc_sizes(script):
    """A documentary's sizes as "WxH", primary first (both 9:16 and 16:9 when it lists none);
    [] for an explainer."""
    if script.get("style") != "documentary":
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
