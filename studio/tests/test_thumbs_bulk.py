"""python -m pytest studio/tests/test_thumbs_bulk.py: YouTube covers on channels that may not set
them, a picture of the user's own as the cover, and voices run one clip at a time.

Nothing here reaches YouTube: publish._request and the token store are replaced by fakes."""
import base64
import io
import json
import shutil
import sys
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


@pytest.fixture
def store(monkeypatch):
    """One connected channel; saving the store keeps it in memory."""
    data = {"channels": {"C1": {"title": "BEHIND THE MOMENT VS1", "refresh_token": "R"}}, "default": "C1"}
    monkeypatch.setattr(publish, "_tokens", lambda: data)
    monkeypatch.setattr(publish, "_save_tokens", lambda s: None)
    monkeypatch.setattr(publish, "_refresh", lambda r: "TOKEN")
    return data


def cover(tmp_path):
    f = tmp_path / "c.jpg"
    Image.new("RGB", (108, 192), "red").save(f)
    return f


def test_refused_cover_marks_the_channel_and_a_later_success_clears_it(store, tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise publish.PublishError("HTTP 403: The authenticated user doesn't have permissions to upload and set custom video thumbnails.", 403)
    monkeypatch.setattr(publish, "_request", refuse)
    with pytest.raises(publish.PublishError) as e:
        publish.youtube_thumbnail("V1", str(cover(tmp_path)), "C1")
    assert "youtube.com/verify" in str(e.value)
    assert store["channels"]["C1"]["thumbs_blocked"]

    monkeypatch.setattr(publish, "_request", lambda *a, **k: (200, {}, b"{}"))
    assert publish.youtube_thumbnail("V1", str(cover(tmp_path)), "C1")["thumbnail"]
    assert "thumbs_blocked" not in store["channels"]["C1"]


def test_other_errors_do_not_mark_the_channel(store, tmp_path, monkeypatch):
    def down(*a, **k):
        raise publish.PublishError("HTTP 503: backend error", 503)
    monkeypatch.setattr(publish, "_request", down)
    with pytest.raises(publish.PublishError):
        publish.youtube_thumbnail("V1", str(cover(tmp_path)), "C1")
    assert "thumbs_blocked" not in store["channels"]["C1"]


def test_channel_found_by_the_name_a_post_records(store):
    assert publish.youtube_channel_id("BEHIND THE MOMENT VS1 ") == "C1"
    assert publish.youtube_channel_id("someone else") is None


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "out"
    p = root / "clip"
    p.mkdir(parents=True)
    (p / "script.json").write_text(json.dumps({"name": "clip", "style": "viral", "lines": [{"say": "a"}]}), encoding="utf-8")
    monkeypatch.setattr(publishing, "project_dir", lambda slug: p)
    import projects
    monkeypatch.setattr(projects, "project_dir", lambda slug: p)
    return p


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_uploaded_picture_becomes_the_cover_cropped_to_the_clip(project):
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), "blue").save(buf, "PNG")
    out = publishing.upload_cover("clip", "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
    assert out["covers"] and (project / "clip-cover.jpg").is_file()
    assert Image.open(project / "clip-cover.jpg").size == (1080, 1920)
    with pytest.raises(RuntimeError):
        publishing.upload_cover("clip", "data:text/plain;base64,aGk=")


def test_retry_puts_the_cover_on_failed_posts_and_records_it(project, store, monkeypatch):
    (project / "clip.mp4").write_bytes(b"\0")
    Image.new("RGB", (108, 192), "red").save(project / "clip-cover.jpg")
    (project / "studio.json").write_text(json.dumps({"posts": [
        {"platform": "youtube", "id": "V1", "url": "u", "channel": "BEHIND THE MOMENT VS1", "file": "clip.mp4", "thumbnail_error": "HTTP 403"},
        {"platform": "youtube", "id": "V2", "url": "u2", "channel": "BEHIND THE MOMENT VS1", "file": "clip.mp4", "thumbnail": True}]}), encoding="utf-8")
    sent = []
    monkeypatch.setattr(publish, "_request", lambda url, *a, **k: sent.append(url) or (200, {}, b"{}"))
    res = publishing.retry_thumbs("clip")["results"]
    assert [r.get("ok") for r in res] == [True]          # only the failed post is tried
    assert len(sent) == 1 and "videoId=V1" in sent[0]
    posts = json.loads((project / "studio.json").read_text(encoding="utf-8"))["posts"]
    assert posts[0]["thumbnail"] is True and "thumbnail_error" not in posts[0]


def test_voices_wait_their_turn():
    assert jobs.QUEUES["voice"] is jobs.VOICE_LINE
    assert jobs.VOICE_LINE is not jobs.EXPORT_LINE
