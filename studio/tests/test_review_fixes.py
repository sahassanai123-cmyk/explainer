"""python -m pytest studio/tests/test_review_fixes.py: regressions found in the documentary review."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

STUDIO = Path(__file__).resolve().parents[1]
ENGINE = STUDIO.parent / "engine"
sys.path.insert(0, str(STUDIO))
sys.path.insert(0, str(ENGINE))
import media  # noqa: E402
import server  # noqa: E402


@pytest.fixture
def docu(tmp_path):
    """A copy of the docu-scenes fixture inside the projects folder (the server only serves there)."""
    slug = "_review-test-docu"
    proj = server.projects_root() / slug
    shutil.rmtree(proj, ignore_errors=True)
    shutil.copytree(ENGINE / "tests" / "fixtures" / "docu-scenes", proj)
    srcs = {f"media/{p.name}": {"url": "test"} for p in (proj / "media").iterdir()}
    (proj / "media" / "sources.json").write_text(json.dumps(srcs), encoding="utf-8")
    yield slug, proj
    shutil.rmtree(proj, ignore_errors=True)


def run_check(proj):
    r = subprocess.run([sys.executable, "check.py", str(proj)], cwd=ENGINE, capture_output=True, text=True,
                       encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return r.returncode, r.stdout


# 1. per-size stills from snap.py must not break the project list
def test_project_list_survives_size_stills(docu):
    slug, proj = docu
    Image.new("RGB", (100, 100)).save(proj / "build" / "still_3.1_1080x1920.png")
    assert any(p["slug"] == slug for p in server.list_projects())


# 3. a GIF is a clip: on a photo scene it is an error, not a silent placeholder
def test_gif_on_photo_scene_is_error(docu):
    slug, proj = docu
    Image.new("RGB", (800, 600)).save(proj / "media" / "anim.gif")
    src = json.loads((proj / "media" / "sources.json").read_text(encoding="utf-8"))
    src["media/anim.gif"] = {"url": "test"}
    (proj / "media" / "sources.json").write_text(json.dumps(src), encoding="utf-8")
    script = json.loads((proj / "script.json").read_text(encoding="utf-8"))
    script["lines"][1]["scene"]["media"] = "media/anim.gif"
    (proj / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    code, out = run_check(proj)
    assert code == 1 and "line 2: media/anim.gif is a clip; use a clip or full scene" in out


# 4. a video dropped on a photo scene turns it into a clip; other types refuse it
def test_video_drop_makes_clip(docu):
    slug, proj = docu
    import base64
    data = base64.b64encode((proj / "media" / "clip.mp4").read_bytes()).decode()
    server.add_media(slug, 0, "game.mp4", data)
    sc = json.loads((proj / "script.json").read_text(encoding="utf-8"))["lines"][0]["scene"]
    assert sc["type"] == "clip" and sc["media"].endswith(".mp4")
    script = json.loads((proj / "script.json").read_text(encoding="utf-8"))
    script["lines"][1]["scene"] = {"type": "person", "name": "ใคร"}  # a cut-out cannot be a clip
    (proj / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(RuntimeError):
        server.add_media(slug, 1, "game.mp4", data)


# 5. a corrupt clip is an error in check.py and does not stop prepare
def test_corrupt_clip(docu):
    slug, proj = docu
    (proj / "media" / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42 truncated")
    code, out = run_check(proj)
    assert code == 1 and "line 3: media/clip.mp4 is missing or not a readable picture" in out
    r = subprocess.run(["node", "prepare.mjs", str(proj), str(proj / "build" / "timeline.json"), "/files/x/"],
                       cwd=ENGINE, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-500:]
    assert "frames" not in json.loads(r.stdout)["timeline"]["lines"][2]["scene"]


# 6. a failed clip download deletes only its own partial files
def test_clip_cleanup_keeps_other_clips(tmp_path, monkeypatch, capsys):
    (tmp_path / "media").mkdir()
    keep = [tmp_path / "media" / n for n in ("clip-abc-12.mp4", "clip-abc-1.5.mp4")]
    for k in keep:
        k.write_bytes(b"x")

    class Fail:
        returncode, stdout, stderr = 1, "", "ERROR: boom"

    def fake_run(cmd, **kw):
        (tmp_path / "media" / "clip-abc-1.part.mp4").write_bytes(b"x")
        return Fail()

    monkeypatch.setattr(media.subprocess, "run", fake_run)
    assert media.main(["clip", str(tmp_path), "https://www.youtube.com/watch?v=abc", "1", "4"]) == 1
    capsys.readouterr()
    assert all(k.exists() for k in keep)
    assert not (tmp_path / "media" / "clip-abc-1.part.mp4").exists()


# 7. a documentary without "formats" still goes out in both sizes
def test_default_sizes():
    from common import doc_sizes
    assert doc_sizes({"style": "documentary"}) == ["1080x1920", "1920x1080"]
    assert doc_sizes({"style": "documentary", "formats": [{"width": 1920, "height": 1080}]}) == ["1920x1080"]
    assert doc_sizes({}) == []
    assert server.sizes_of({"style": "documentary"}) == ["1080x1920", "1920x1080"]


# person bg (a photo) is not read as an SVG drawing
def test_photo_bg_not_inlined(docu):
    slug, proj = docu
    script = json.loads((proj / "script.json").read_text(encoding="utf-8"))
    script["lines"][0]["scene"]["bg"] = "media/wide.jpg"
    (proj / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run(["node", "prepare.mjs", str(proj), str(proj / "build" / "timeline.json"), "/files/x/"],
                       cwd=ENGINE, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-500:]
    assert "bgText" not in json.loads(r.stdout)["timeline"]["lines"][0]["scene"]
