"""python -m pytest studio/tests/test_publish_batch.py: the Facebook cover and batch posting.

Nothing here reaches YouTube or Facebook: publish._request and the account status calls are
replaced by fakes, and the server's post jobs never start a process."""
import json
import shutil
import sys
import time
from pathlib import Path

import pytest
from PIL import Image

STUDIO = Path(__file__).resolve().parents[1]
ENGINE = STUDIO.parent / "engine"
sys.path.insert(0, str(STUDIO))
sys.path.insert(0, str(ENGINE))
import jobs  # noqa: E402
import publish  # noqa: E402
import publishing  # noqa: E402
import server  # noqa: E402


@pytest.fixture
def keys(tmp_path, monkeypatch):
    """A fake key folder with one Page, and every HTTP call recorded instead of sent."""
    tok = tmp_path / "facebook_token.json"
    tok.write_text(json.dumps({"pages": [{"id": "P1", "name": "Behind The Pitch", "token": "PAGE-TOKEN"}], "default": "P1"}))
    monkeypatch.setattr(publish, "FB_TOKEN", tok)
    calls = []

    def fake(url, data=None, headers=None, method=None, timeout=60):
        calls.append({"url": url, "data": data or b"", "headers": headers or {}, "method": method})
        if "/thumbnails" in url:
            return 200, {}, b'{"success": true}'
        if "upload_phase=start" in url and "video_reels" in url:
            return 200, {}, b'{"video_id": "V9"}'
        if "rupload" in url:
            return 200, {}, b'{"success": true}'
        if "video_reels" in url:  # finish
            return 200, {}, b'{"success": true}'
        if "upload_phase=start" in url:  # page video, resumable
            return 200, {}, b'{"upload_session_id": "S1", "video_id": "V7", "start_offset": "0", "end_offset": "0"}'
        return 200, {}, b'{"success": true}'
    monkeypatch.setattr(publish, "_request", fake)
    monkeypatch.setattr(publish.time, "sleep", lambda s: None)
    return tmp_path, calls


def files(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"\0" * 1000)
    cover = tmp_path / "clip-cover.jpg"
    Image.new("RGB", (108, 192), "red").save(cover)
    return video, cover


def test_reel_gets_cover_after_upload(keys):
    tmp, calls = keys
    video, cover = files(tmp)
    out = publish.facebook_upload(video, "t", "d", reel=True, thumb=cover)
    assert out["thumbnail"] is True and out["id"] == "V9"
    thumb = calls[-1]
    assert thumb["url"].endswith("/V9/thumbnails") and thumb["method"] == "POST"
    body = thumb["data"]
    assert b'name="is_preferred"\r\n\r\ntrue' in body and b'name="access_token"\r\n\r\nPAGE-TOKEN' in body
    assert b'name="source"; filename="clip-cover.jpg"' in body and b"Content-Type: image/jpeg" in body
    assert cover.read_bytes() in body


def test_page_video_gets_cover(keys):
    tmp, calls = keys
    video, cover = files(tmp)
    out = publish.facebook_upload(video, "t", "d", reel=False, thumb=cover)
    assert out["kind"] == "video" and out["thumbnail"] is True
    assert calls[-1]["url"].endswith("/V7/thumbnails")


def test_refused_cover_keeps_the_post(keys, monkeypatch):
    tmp, calls = keys
    video, cover = files(tmp)
    inner, tries = publish._request, []

    def deny(url, *a, **k):
        if "/thumbnails" in url:
            tries.append(url)
            raise publish.PublishError("HTTP 403: (#200) Requires pages_manage_engagement permission", 403)
        return inner(url, *a, **k)
    monkeypatch.setattr(publish, "_request", deny)
    out = publish.facebook_upload(video, reel=True, thumb=cover)
    assert out["id"] == "V9" and "pages_manage_engagement" in out["thumbnail_error"] and "thumbnail" not in out
    assert len(tries) == 1  # a missing permission is not tried again


def test_cover_retried_while_video_processes(keys, monkeypatch):
    tmp, calls = keys
    _, cover = files(tmp)
    tries = []
    inner = publish._request

    def busy(url, *a, **k):
        if "/thumbnails" in url:
            tries.append(url)
            if len(tries) < 3:
                raise publish.PublishError("HTTP 400: video is still processing", 400)
        return inner(url, *a, **k)
    monkeypatch.setattr(publish, "_request", busy)
    assert publish.facebook_cover("V1", cover, page_id="P1") is True and len(tries) == 3


def test_batch_passes_cover_to_facebook(keys, monkeypatch):
    tmp, _ = keys
    video, cover = files(tmp)
    seen = {}
    monkeypatch.setattr(publish, "facebook_upload", lambda *a, **k: seen.update(k) or {"platform": "facebook", "id": "1"})
    spec = tmp / "spec.json"
    spec.write_text(json.dumps({"targets": [{"platform": "facebook", "file": str(video), "page": "P1", "reel": True,
                                             "thumb": str(cover)}]}))
    publish.batch(spec)
    assert seen["thumb"] == str(cover)


# ---- the server: batch info, the cover in the video's own size, posts one at a time ----------

@pytest.fixture
def clips(monkeypatch):
    """Two exported clips (an explainer and a 2-size editorial) inside the projects folder."""
    made = []
    for slug, style, sizes in (("_batch-test-a", "explainer", [None]), ("_batch-test-b", "editorial", ["1080x1920", "1920x1080"])):
        p = server.projects_root() / slug
        shutil.rmtree(p, ignore_errors=True)
        p.mkdir()
        script = {"name": slug, "style": style, "lines": []}  # an editorial is 9:16 and 16:9 by default
        (p / "script.json").write_text(json.dumps(script), encoding="utf-8")
        (p / "studio.json").write_text(json.dumps({"post_draft": {"title": f"ชื่อ {slug}", "description": "d", "tags": ["a"], "fb_caption": "c"}}), encoding="utf-8")
        for size in sizes:
            (p / (f"{slug}-{size}.mp4" if size else f"{slug}.mp4")).write_bytes(b"x")
            Image.new("RGB", (10, 10)).save(publishing.cover_path(p, slug, size))
        made.append(p)
    dims = {"1080x1920": (1080, 1920), "1920x1080": (1920, 1080)}
    monkeypatch.setattr(publishing.subprocess, "check_output", lambda cmd, **k: "{} {} 61.0".format(
        *next((dims[s] for s in dims if s in cmd[-1]), (1080, 1920))))
    monkeypatch.setattr(publishing.publish, "youtube_status", lambda: {"connected": True, "channels": [{"id": "C1", "title": "BEHIND THE PITCH STORY"}], "default": "C1"})
    monkeypatch.setattr(publishing.publish, "facebook_status", lambda: {"connected": True, "pages": [{"id": "P1", "name": "Behind The Pitch"}], "default": "P1"})
    monkeypatch.setattr(publishing, "save_publish_prefs", lambda style, prefs: None)
    yield made
    for p in made:
        shutil.rmtree(p, ignore_errors=True)


def test_batch_info_one_account_check_and_covers_per_file(clips):
    info = publishing.publish_batch_info(["_batch-test-a", "_batch-test-b", "_no-such-clip"])
    assert info["youtube"]["connected"] and info["facebook"]["connected"]
    a, b, gone = info["clips"]
    assert a["draft"]["title"] == "ชื่อ _batch-test-a" and a["files"][0]["cover"].startswith("/files/_batch-test-a/_batch-test-a-cover.jpg")
    assert {f["name"]: f["cover"].split("?")[0].rsplit("/", 1)[1] for f in b["files"]} == {
        "_batch-test-b-1080x1920.mp4": "_batch-test-b-cover-1080x1920.jpg",
        "_batch-test-b-1920x1080.mp4": "_batch-test-b-cover-1920x1080.jpg"}
    assert gone["error"]


def test_publish_sends_cover_in_each_files_size(clips, monkeypatch):
    got = {}
    monkeypatch.setattr(publishing, "start_process_job", lambda kind, slug, cmd, cwd=None: got.update(kind=kind, spec=cmd[-1]))
    publishing.start_publish("_batch-test-b", {"targets": [
        {"platform": "youtube", "file": "_batch-test-b-1920x1080.mp4", "thumb": True},
        {"platform": "facebook", "file": "_batch-test-b-1080x1920.mp4", "reel": True, "thumb": True}]})
    spec = json.loads(Path(got["spec"]).read_text(encoding="utf-8"))
    assert got["kind"] == "publish"
    assert Path(spec["targets"][0]["thumb"]).name == "_batch-test-b-cover-1920x1080.jpg"
    assert Path(spec["targets"][1]["thumb"]).name == "_batch-test-b-cover-1080x1920.jpg"
    Path(got["spec"]).unlink()


def test_posts_run_one_at_a_time_in_order(monkeypatch):
    """Five post jobs started at once: never two at the same time, and in the order started."""
    running, order, peak = [], [], [0]

    def fake_run(job, cmd, cwd):
        running.append(job)
        peak[0] = max(peak[0], len(running))
        order.append(cmd)
        time.sleep(0.05)
        running.remove(job)
        job.ok, job.done = True, True
    monkeypatch.setattr(jobs, "run_process", fake_run)
    started = []
    for n in range(5):
        started.append(jobs.start_process_job("publish", f"_line-{n}", [n]))
        time.sleep(0.01)  # let each thread take its place in line
    stopped = jobs.start_process_job("publish", "_line-stop", ["stop"])
    time.sleep(0.01)
    assert stopped.view(0)["queued"] and stopped.view(0)["ahead"] >= 1
    stopped.stop()
    deadline = time.time() + 5
    while not all(j.done for j in started + [stopped]) and time.time() < deadline:
        time.sleep(0.02)
    assert order == [[n] for n in range(5)] and peak[0] == 1
    assert stopped.done and not stopped.ok and ["stop"] not in order
