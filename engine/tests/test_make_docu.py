"""python -m pytest engine/tests/test_make_docu.py: a documentary renders once per size."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]


def size(f):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                                   "stream=width,height", "-of", "csv=p=0", str(f)], text=True)
    return tuple(int(v) for v in out.split()[0].split(",") if v)[:2]


def test_make_renders_both_sizes(tmp_path):
    proj = tmp_path / "docu-min"
    shutil.copytree(ENGINE / "tests" / "fixtures" / "docu-min", proj)
    # a silent voice the length of the fixture's timeline
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "3",
                           str(proj / "build" / "voice.wav")])
    (proj / "media" / "sources.json").write_text(json.dumps({"media/a.jpg": {"url": "test"}}), encoding="utf-8")
    r = subprocess.run([sys.executable, "make.py", str(proj), "--skip-voice"], cwd=ENGINE, capture_output=True, text=True,
                       encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    reports = [json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")]
    assert len(reports) == 2 and all(x["frames_ok"] for x in reports)
    assert size(proj / "docu-min-1080x1920.mp4") == (1080, 1920)
    assert size(proj / "docu-min-1920x1080.mp4") == (1920, 1080)


def test_preview_sheet_per_size(tmp_path):
    proj = tmp_path / "docu-min"
    shutil.copytree(ENGINE / "tests" / "fixtures" / "docu-min", proj)
    # a silent voice the length of the fixture's timeline
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "3",
                           str(proj / "build" / "voice.wav")])
    (proj / "media" / "sources.json").write_text(json.dumps({"media/a.jpg": {"url": "test"}}), encoding="utf-8")
    r = subprocess.run([sys.executable, "make.py", str(proj), "--skip-voice", "--preview"], cwd=ENGINE, capture_output=True,
                       text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert (proj / "build" / "preview-1080x1920.png").is_file()
    assert (proj / "build" / "preview-1920x1080.png").is_file()


def test_expected_frames_rounds_halves_up_like_render():
    import make
    assert make.expected_frames(72.75, 30) == 2183
    assert make.expected_frames(10.0, 30) == 300
