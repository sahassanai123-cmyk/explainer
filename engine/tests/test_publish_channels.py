"""YouTube tokens per channel in publish.py, with Google's endpoints faked (no network)."""
import importlib
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]


@pytest.fixture
def pub(tmp_path, monkeypatch):
    monkeypatch.setenv("EXPLAINER_KEYS", str(tmp_path))
    sys.path.insert(0, str(ENGINE))
    import publish
    publish = importlib.reload(publish)  # HOME is read at import
    (tmp_path / "youtube_client.json").write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "s"}}))
    # refresh token "r-<channel>" gives access token "a-<channel>"; that token's channel is <channel>
    titles = {"PITCH": "BEHIND THE PITCH STORY", "STORY": "BEHIND THE STORY"}

    def fake(url, data=None, headers=None, method=None, timeout=60):
        if url == publish.TOKEN_URL:
            form = dict(p.split("=") for p in data.decode().split("&"))
            ch = form["refresh_token"].split("-", 1)[1]
            if ch == "DEAD":
                raise publish.PublishError("HTTP 400: invalid_grant", 400)
            return 200, {}, json.dumps({"access_token": "a-" + ch}).encode()
        if "youtube/v3/channels" in url:
            ch = headers["Authorization"].split("a-", 1)[1]
            return 200, {}, json.dumps({"items": [{"id": "UC" + ch, "snippet": {"title": titles.get(ch, ch)}}]}).encode()
        raise AssertionError(url)
    monkeypatch.setattr(publish, "_request", fake)
    return publish


def test_old_single_token_moves_into_store(pub, tmp_path):
    (tmp_path / "youtube_token.json").write_text(json.dumps({"refresh_token": "r-PITCH"}))
    st = pub.youtube_status()
    assert st["channel"] == "BEHIND THE PITCH STORY" and st["channel_id"] == "UCPITCH"
    assert [c["id"] for c in st["channels"]] == ["UCPITCH"]
    assert not (tmp_path / "youtube_token.json").exists()
    assert (tmp_path / "youtube_token.json.old").exists()
    assert json.loads((tmp_path / "youtube_tokens.json").read_text())["default"] == "UCPITCH"


def test_second_channel_is_added_not_replaced(pub, tmp_path):
    (tmp_path / "youtube_token.json").write_text(json.dumps({"refresh_token": "r-PITCH"}))
    store = pub._tokens()
    # what youtube_login does after Google hands back the second channel's token
    store["channels"]["UCSTORY"] = {"title": "BEHIND THE STORY", "refresh_token": "r-STORY", "saved": 0}
    pub._save_tokens(store)
    st = pub.youtube_status()
    assert {c["title"] for c in st["channels"]} == {"BEHIND THE PITCH STORY", "BEHIND THE STORY"}
    assert st["default"] == "UCPITCH"  # the first channel stays the default
    assert pub._channel("UCSTORY")[1]["refresh_token"] == "r-STORY"
    assert pub._channel()[0] == "UCPITCH"
    assert pub.youtube_default("UCSTORY")["default"] == "UCSTORY"
    with pytest.raises(pub.PublishError):
        pub._channel("UCNOPE")


def test_expired_channel_is_flagged_others_still_work(pub, tmp_path):
    pub._save_tokens({"channels": {"UCPITCH": {"title": "BEHIND THE PITCH STORY", "refresh_token": "r-PITCH"},
                                   "UCDEAD": {"title": "OLD", "refresh_token": "r-DEAD"}}, "default": "UCPITCH"})
    st = pub.youtube_status()
    assert st["connected"] is True
    dead = next(c for c in st["channels"] if c["id"] == "UCDEAD")
    assert "หมดอายุ" in dead["error"]
    assert "error" not in st


def test_login_files_token_under_picked_channel(pub, tmp_path, monkeypatch):
    pub._save_tokens({"channels": {"UCPITCH": {"title": "BEHIND THE PITCH STORY", "refresh_token": "r-PITCH"}},
                      "default": "UCPITCH"})
    real = pub._request

    def fake(url, data=None, headers=None, method=None, timeout=60):
        if url == pub.TOKEN_URL and b"authorization_code" in data:
            return 200, {}, json.dumps({"access_token": "a-STORY", "refresh_token": "r-STORY"}).encode()
        return real(url, data, headers, method, timeout)
    monkeypatch.setattr(pub, "_request", fake)
    monkeypatch.setattr(pub.webbrowser, "open", lambda url: _answer(url))

    def _answer(url):
        import threading
        import urllib.parse
        import urllib.request
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        back = q["redirect_uri"] + "/?" + urllib.parse.urlencode({"state": q["state"], "code": "c"})
        threading.Timer(0.2, lambda: urllib.request.urlopen(back).read()).start()
    pub.youtube_login(timeout=10)
    store = json.loads((tmp_path / "youtube_tokens.json").read_text())
    assert set(store["channels"]) == {"UCPITCH", "UCSTORY"}
    assert store["default"] == "UCPITCH"
