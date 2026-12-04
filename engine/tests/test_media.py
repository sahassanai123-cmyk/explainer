"""python -m pytest engine/tests/test_media.py: the offline parts of media.py."""
import json

import pytest
from PIL import Image

import media


def jpg(path, w, h):
    Image.new("RGB", (w, h), (90, 120, 160)).save(path, quality=90)
    return path


def test_parse_page_images_prefers_og_and_resolves():
    html = """<html><head><meta property="og:image" content="/img/hero.jpg">
      <meta name="twitter:image" content="https://cdn.x.com/tw.jpg"></head>
      <body><img src="data:image/png;base64,AAAA"><img src="small.png" width="120" height="80">
      <img src="big.jpg" width="1200" height="800"><img src="//cdn.x.com/noattr.jpg"></body></html>"""
    urls = media.parse_page_images(html, "https://news.example.com/a/story.html")
    assert urls[0] == "https://news.example.com/img/hero.jpg"
    assert "https://cdn.x.com/tw.jpg" in urls
    assert "https://news.example.com/a/big.jpg" in urls
    assert "https://cdn.x.com/noattr.jpg" in urls
    assert not any(u.startswith("data:") for u in urls)
    assert not any(u.endswith("small.png") for u in urls)
    assert len(urls) == len(set(urls))


def test_valid_image(tmp_path):
    assert media.valid_image(jpg(tmp_path / "ok.jpg", 800, 600))
    assert not media.valid_image(jpg(tmp_path / "tiny.jpg", 300, 200))
    good = (tmp_path / "ok.jpg").read_bytes()
    (tmp_path / "cut.jpg").write_bytes(good[: len(good) // 3])
    assert not media.valid_image(tmp_path / "cut.jpg")
    (tmp_path / "page.jpg").write_bytes(b"<html><body>Not found</body></html>")
    assert not media.valid_image(tmp_path / "page.jpg")


def test_record_round_trip(tmp_path):
    media.record(tmp_path, "media/a.jpg", url="https://x/a.jpg", page="https://x/p", kind="image")
    media.record(tmp_path, "media/b.jpg", url="https://x/b.jpg", kind="image", scene=3)
    media.record(tmp_path, "media/a.jpg", license="CC BY 2.0")
    data = json.loads((tmp_path / "media" / "sources.json").read_text(encoding="utf-8"))
    assert data["media/a.jpg"]["url"] == "https://x/a.jpg"
    assert data["media/a.jpg"]["license"] == "CC BY 2.0"
    assert data["media/b.jpg"]["scene"] == 3
    assert "added" in data["media/b.jpg"]


def test_contact_sheet_grows_and_numbers(tmp_path):
    files = [jpg(tmp_path / f"{k}.jpg", 800, 600) for k in range(3)]
    one = media.contact_sheet(files[:1], tmp_path / "one.png")
    three = media.contact_sheet(files, tmp_path / "three.png")
    a, b = Image.open(one), Image.open(three)
    assert b.width * b.height > a.width * a.height
    assert three.suffix == ".png"


def test_safe_name():
    n = media.safe_name("https://upload.wikimedia.org/x/Alex Ferguson (2011)?.jpg?width=1280")
    assert n.endswith(".jpg") and " " not in n and "?" not in n and "(" not in n


def test_clip_failure_leaves_nothing(tmp_path, monkeypatch, capsys):
    (tmp_path / "media").mkdir()

    class Fail:
        returncode, stdout, stderr = 1, "", "ERROR: [youtube] abc: Video unavailable"

    def fake_run(cmd, **kw):
        # yt-dlp leaves a partial file behind before failing
        for a in cmd:
            if str(a).endswith(".part.mp4") or ".part" in str(a):
                pass
        (tmp_path / "media" / "clip-abc-1.part.mp4").write_bytes(b"x")
        return Fail()

    monkeypatch.setattr(media.subprocess, "run", fake_run)
    code = media.main(["clip", str(tmp_path), "https://www.youtube.com/watch?v=abc", "1", "4"])
    out = json.loads(capsys.readouterr().out)
    assert code == 1
    assert "Video unavailable" in out["error"]
    assert [p.name for p in (tmp_path / "media").iterdir()] == []


def test_shot_kind_closeup_and_subject_position():
    import numpy as np
    big = np.zeros((90, 160)); big[10:90, 100:150] = 1          # a person filling the right side
    small = np.zeros((90, 160)); small[60:72, 20:26] = 1        # a far-away player on the left
    k = media.shot_kind([big, big, big])
    assert k["closeup"] is True and k["x"] > 0.7 and 0.1 < k["y"] < 0.35  # the head, near the person's top
    # a standing figure with a raised arm: the focus is its head, not the middle of its body
    stand = np.zeros((100, 60)); stand[5:20, 40:44] = 1; stand[15:25, 25:35] = 1; stand[25:95, 20:40] = 1
    k = media.shot_kind([stand])
    assert k["y"] < 0.3 and 0.35 < k["x"] < 0.65
    k = media.shot_kind([small, small, np.zeros((90, 160))])
    assert k["closeup"] is False and k["x"] < 0.3
    k = media.shot_kind([np.zeros((90, 160))] * 3)
    assert k["closeup"] is False and k["x"] == 0.5
