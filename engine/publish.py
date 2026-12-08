"""Post finished videos to YouTube (and, later, Facebook) through their official APIs.

    python publish.py youtube-login                 sign in in the browser and pick a channel; run again per channel
    python publish.py youtube-status                the connected channels
    python publish.py youtube-default <channel_id>  the channel to upload to by default
    python publish.py youtube <video.mp4> --title "..." [--desc "..."] [--tags a,b] [--privacy private|unlisted|public]
                      [--publish-at 2026-12-05T19:00:00+07:00] [--thumb cover.jpg] [--made-for-kids] [--channel id]
    python publish.py youtube-thumb <video_id> <cover.jpg> [--channel id]   set the thumbnail of a video already up

    python publish.py facebook-setup                trade facebook_app.json's user token for Page tokens
    python publish.py facebook-status               the connected Pages
    python publish.py facebook-default <page_id>    the Page to post to by default
    python publish.py facebook <video.mp4> [--page id] [--reel] [--title "..."] [--desc "..."] [--publish-at ISO]
                      [--thumb cover.jpg]
    python publish.py facebook-cover <video_id> <cover.jpg> [--page id]   set the cover of a video already posted

Keys never live in the skill folder: everything is kept in %USERPROFILE%\\.explainer\\
  youtube_client.json   the OAuth "Desktop app" client the user downloaded from Google Cloud
  youtube_tokens.json   one refresh token per channel, saved after each sign-in
                        (an older single youtube_token.json is moved into it on first use)

Every command prints one JSON object; on failure {"error": ...} and exit code 1.
Uploads from a Google Cloud project YouTube has not audited stay private whatever --privacy says;
the user changes them to public in YouTube Studio (or applies for the audit).
"""
import base64
import hashlib
import http.server
import json
import mimetypes
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

HOME = Path(os.environ.get("EXPLAINER_KEYS") or Path.home() / ".explainer")
YT_CLIENT = HOME / "youtube_client.json"
YT_TOKEN = HOME / "youtube_token.json"    # before 2026-12-05: one channel only
YT_TOKENS = HOME / "youtube_tokens.json"  # {"channels": {id: {"title", "refresh_token", "saved"}}, "default": id}
YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


class PublishError(RuntimeError):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def _request(url, data=None, headers=None, method=None, timeout=60):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return r.status, dict(r.headers), body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body).get("error", {})
            msg = msg.get("message") if isinstance(msg, dict) else msg
        except ValueError:
            # an HTML error page (e.g. Facebook's 503) says nothing useful: keep only the status
            msg = "server error, try again later" if body.lstrip().startswith("<") else body[:300]
        raise PublishError(f"HTTP {e.code}: {msg}", e.code) from None


def _client():
    if not YT_CLIENT.exists():
        raise PublishError(f"ไม่พบ {YT_CLIENT}: ดาวน์โหลด OAuth client (Desktop app) จาก Google Cloud มาไว้ที่นี่")
    data = json.loads(YT_CLIENT.read_text(encoding="utf-8"))
    return data.get("installed") or data.get("web")


# ---- sign-in (OAuth for installed apps: loopback redirect + PKCE) --------------------------------

def youtube_login(timeout=300):
    """Open Google's sign-in page; the user picks the channel's account and allows uploading.
    The redirect lands on a one-shot local server, and the refresh token is saved."""
    c = _client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [None])[0] != state:
                self.send_response(400); self.end_headers(); return
            got.update({k: v[0] for k, v in q.items()})
            ok = "code" in got
            page = ("<h2>เชื่อม YouTube แล้ว ปิดหน้านี้ได้เลย</h2>" if ok
                    else f"<h2>ไม่สำเร็จ: {got.get('error', '')}</h2>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<html><body style='font-family:sans-serif;padding:40px'>{page}</body></html>".encode("utf-8"))

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{srv.server_port}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": YT_SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    webbrowser.open(url)
    print(json.dumps({"status": "waiting", "message": "เปิดหน้าเข้าสู่ระบบ Google ในเบราว์เซอร์แล้ว", "url": url}, ensure_ascii=False), flush=True)
    end = time.time() + timeout
    while not got and time.time() < end:
        time.sleep(0.3)
    srv.shutdown()
    if "code" not in got:
        raise PublishError("ไม่ได้รับสิทธิ์: " + (got.get("error") or "หมดเวลา"))
    _, _, body = _request(TOKEN_URL, urllib.parse.urlencode({
        "code": got["code"], "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
        "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"})
    tok = json.loads(body)
    if "refresh_token" not in tok:
        raise PublishError("Google ไม่ส่ง refresh token มา ลองเชื่อมใหม่อีกครั้ง")
    # The token belongs to the channel picked on Google's page: file it under that channel, so
    # signing in for a second channel adds it instead of replacing the first.
    ch = _my_channel(tok["access_token"])
    if not ch:
        raise PublishError("บัญชีที่เลือกยังไม่มีช่อง YouTube")
    store = _tokens()
    store["channels"][ch["id"]] = {"title": ch["snippet"]["title"], "refresh_token": tok["refresh_token"],
                                   "saved": int(time.time())}
    store["default"] = store.get("default") if store.get("default") in store["channels"] else ch["id"]
    _save_tokens(store)
    return youtube_status()


def _my_channel(access_token):
    _, _, body = _request("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                          headers={"Authorization": f"Bearer {access_token}"})
    items = json.loads(body).get("items", [])
    return items[0] if items else None


def _save_tokens(store):
    HOME.mkdir(parents=True, exist_ok=True)
    YT_TOKENS.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")


def _tokens():
    """The saved channels. The first time, the older single-channel youtube_token.json is moved in
    (its channel is looked up with its own token) and renamed to .old."""
    if YT_TOKENS.exists():
        store = json.loads(YT_TOKENS.read_text(encoding="utf-8"))
        store.setdefault("channels", {})
        return store
    store = {"channels": {}, "default": None}
    if YT_TOKEN.exists():
        refresh = json.loads(YT_TOKEN.read_text(encoding="utf-8"))["refresh_token"]
        ch = _my_channel(_refresh(refresh))
        if ch:
            store["channels"][ch["id"]] = {"title": ch["snippet"]["title"], "refresh_token": refresh,
                                           "saved": int(time.time())}
            store["default"] = ch["id"]
            _save_tokens(store)
            YT_TOKEN.replace(YT_TOKEN.with_suffix(".json.old"))
    return store


def _refresh(refresh_token):
    c = _client()
    try:
        _, _, body = _request(TOKEN_URL, urllib.parse.urlencode({
            "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
            "refresh_token": refresh_token, "grant_type": "refresh_token"}).encode(),
            {"Content-Type": "application/x-www-form-urlencoded"})
    except PublishError as e:
        if "invalid_grant" in str(e) or "400" in str(e):
            raise PublishError("สิทธิ์ YouTube หมดอายุ (แอปโหมดทดสอบต้องเชื่อมใหม่ทุก 7 วัน): เชื่อม YouTube อีกครั้ง") from None
        raise
    return json.loads(body)["access_token"]


def _channel(channel=None):
    """(channel id, its saved entry): the one asked for, else the default."""
    store = _tokens()
    if not store["channels"]:
        raise PublishError("ยังไม่ได้เชื่อม YouTube: รัน youtube-login ก่อน")
    cid = channel or store.get("default") or next(iter(store["channels"]))
    if cid not in store["channels"]:
        raise PublishError(f"ยังไม่ได้เชื่อมช่องนี้ ({cid}): กดเชื่อม YouTube แล้วเลือกช่องนั้น")
    return cid, store["channels"][cid]


def _access_token(channel=None):
    return _refresh(_channel(channel)[1]["refresh_token"])


def youtube_status():
    """Every connected channel, each checked with its own token (a dead token shows as expired).
    "channel"/"channel_id" name the default, as before."""
    store = _tokens()
    if not store["channels"]:
        raise PublishError("ยังไม่ได้เชื่อม YouTube: รัน youtube-login ก่อน")
    chans = []
    for cid, ent in store["channels"].items():
        row = {"id": cid, "title": ent.get("title") or cid, "thumbs": not ent.get("thumbs_blocked")}
        try:
            ch = _my_channel(_refresh(ent["refresh_token"]))
            if ch and ch["snippet"]["title"] != row["title"]:  # renamed on YouTube since sign-in
                row["title"] = ent["title"] = ch["snippet"]["title"]
                _save_tokens(store)
        except PublishError as e:
            row["error"] = str(e)
        chans.append(row)
    default = store.get("default") if store.get("default") in store["channels"] else chans[0]["id"]
    top = next(c for c in chans if c["id"] == default)
    return {"connected": any("error" not in c for c in chans), "channels": chans, "default": default,
            "channel": top["title"], "channel_id": default, **({"error": top["error"]} if "error" in top else {})}


def youtube_default(channel_id):
    store = _tokens()
    if channel_id not in store["channels"]:
        raise PublishError("ไม่มีช่องนี้ในรายการ")
    store["default"] = channel_id
    _save_tokens(store)
    return youtube_status()


# ---- upload --------------------------------------------------------------------------------------

def youtube_upload(video, title, desc="", tags=None, privacy="private", publish_at=None, thumb=None,
                   made_for_kids=False, category="22", progress=None, channel=None):
    """Resumable upload of one video to channel (an id from youtube-status; default if None).
    publish_at (RFC 3339) schedules it: the video stays private until then and YouTube makes it
    public at that time."""
    video = Path(video)
    if not video.is_file():
        raise PublishError(f"ไม่พบไฟล์ {video}")
    title = title.strip()[:100] or video.stem
    status = {"privacyStatus": "private" if publish_at else privacy, "selfDeclaredMadeForKids": bool(made_for_kids)}
    if publish_at:
        status["publishAt"] = publish_at
    meta = {"snippet": {"title": title, "description": desc[:5000], "tags": [t.strip() for t in (tags or []) if t.strip()][:30],
                        "categoryId": category, "defaultLanguage": "th", "defaultAudioLanguage": "th"},
            "status": status}
    cid, ent = _channel(channel)
    token = _refresh(ent["refresh_token"])
    size = video.stat().st_size
    _, headers, _ = _retry(lambda: _request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        json.dumps(meta).encode("utf-8"),
        {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)}, method="POST"))
    session = headers.get("Location") or headers.get("location")
    if not session:
        raise PublishError("YouTube ไม่ส่งลิงก์อัปโหลดกลับมา")

    def put(data, rng):
        """One PUT to the session: (bytes YouTube holds so far, the finished video or None)."""
        req = urllib.request.Request(session, data=data, method="PUT", headers={
            "Authorization": f"Bearer {token}", "Content-Length": str(len(data)), "Content-Range": rng})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return size, json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 308:  # more to send; Range says how much arrived
                got = e.headers.get("Range")
                return (int(got.split("-")[1]) + 1 if got else 0), None
            raise PublishError(f"อัปโหลดไม่สำเร็จ HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}", e.code) from None

    # A dropped connection ("EOF occurred in violation of protocol") or a 5xx loses only the chunk
    # in flight: ask YouTube how much it holds and go on from there.
    chunk, sent, result, fails = 8 * 1024 * 1024, 0, None, 0
    with open(video, "rb") as f:
        while result is None:
            try:
                f.seek(sent)
                data = f.read(chunk)
                sent, result = put(data, f"bytes {sent}-{sent + len(data) - 1}/{size}")
                fails = 0
            except (PublishError, urllib.error.URLError, OSError) as e:
                temporary = not isinstance(e, PublishError) or e.code == 429 or (e.code or 0) >= 500
                fails += 1
                if not temporary or fails > 6:
                    raise
                time.sleep(min(60, 4 * 2 ** (fails - 1)))
                try:
                    sent, result = put(b"", f"bytes */{size}")
                except (PublishError, urllib.error.URLError, OSError):
                    pass  # keep the old offset; the next PUT will try again
            if progress:
                progress(sent, size)
    vid = result["id"]
    out = {"platform": "youtube", "id": vid, "url": f"https://youtu.be/{vid}", "channel": ent.get("title") or cid,
           "privacy": result.get("status", {}).get("privacyStatus"), "publish_at": publish_at}
    if thumb and Path(thumb).is_file():
        try:
            _set_thumbnail(vid, thumb, token, cid)
            out["thumbnail"] = True
        except PublishError as e:  # custom thumbnails need a verified channel
            out["thumbnail_error"] = str(e)
    return out


def _thumb_blocked(e):
    """YouTube's answer when a channel may not set custom thumbnails (it is not phone-verified)."""
    return e.code == 403 or "permission" in str(e).lower()


def _set_thumbnail(video_id, thumb, token, channel_id):
    """Set a YouTube video's custom thumbnail. Remembers per channel whether YouTube allows it
    ("thumbs_blocked" in youtube_tokens.json), so the Studio can say so before posting; a later
    success (after the user verifies the channel) clears it."""
    try:
        _request(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}",
                 Path(thumb).read_bytes(),
                 {"Authorization": f"Bearer {token}", "Content-Type": mimetypes.guess_type(str(thumb))[0] or "image/jpeg"},
                 method="POST")
        blocked = False
    except PublishError as e:
        if not _thumb_blocked(e):
            raise
        blocked = True
        err = e
    try:
        store = _tokens()
        ent = store["channels"].get(channel_id)
        if ent is not None and bool(ent.get("thumbs_blocked")) != blocked:
            if blocked:
                ent["thumbs_blocked"] = int(time.time())
            else:
                ent.pop("thumbs_blocked", None)
            _save_tokens(store)
    except Exception:
        pass  # the flag is only a hint; never fail the post over it
    if blocked:
        raise PublishError(f"{err} (ช่องนี้ยังใส่ปกเองไม่ได้: ยืนยันเบอร์โทรที่ youtube.com/verify แล้วกดลองใส่ปกอีกครั้ง)", 403)


def youtube_thumbnail(video_id, thumb, channel=None):
    """Set the custom thumbnail of a video already on YouTube (a retry after a failed post)."""
    if not Path(thumb).is_file():
        raise PublishError(f"ไม่พบไฟล์ปก {thumb}")
    cid, ent = _channel(channel)
    _set_thumbnail(video_id, thumb, _refresh(ent["refresh_token"]), cid)
    return {"id": video_id, "thumbnail": True}


def youtube_channel_id(title):
    """The connected channel whose name is title (posts record the name), or None."""
    want = str(title or "").strip().lower()
    return next((cid for cid, ent in _tokens()["channels"].items() if str(ent.get("title") or "").strip().lower() == want), None)


# ---- Facebook Page (Graph API) -------------------------------------------------------------------
# facebook_app.json: {"app_id", "app_secret", "user_token"} the user fills in once (user_token from
# Graph API Explorer with pages_show_list, pages_read_engagement, pages_manage_posts). facebook-setup
# trades it for Page tokens that do not expire, saves them in facebook_token.json and blanks the
# short-lived user token.
FB_VER = "v25.0"
FB_APP = HOME / "facebook_app.json"
FB_TOKEN = HOME / "facebook_token.json"
GRAPH = f"https://graph.facebook.com/{FB_VER}"


def _graph(path, params=None, method="GET", data=None, headers=None, base=GRAPH):
    url = f"{base}/{path.lstrip('/')}"
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    _, _, body = _request(url, data=data, headers=headers, method=method, timeout=600)
    return json.loads(body or b"{}")


def facebook_setup():
    if not FB_APP.exists():
        raise PublishError(f"ไม่พบ {FB_APP}")
    app = json.loads(FB_APP.read_text(encoding="utf-8"))
    if not all(app.get(k) for k in ("app_id", "app_secret", "user_token")):
        raise PublishError("facebook_app.json ต้องมี app_id, app_secret และ user_token")
    long = _graph("oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": app["app_id"],
                                          "client_secret": app["app_secret"], "fb_exchange_token": app["user_token"]})
    pages = _graph("me/accounts", {"fields": "id,name,access_token,tasks", "access_token": long["access_token"]}).get("data", [])
    pages = [{"id": p["id"], "name": p["name"], "token": p["access_token"]} for p in pages if p.get("access_token")]
    if not pages:
        raise PublishError("ไม่พบเพจ: บัญชีนี้ต้องเป็นแอดมินของเพจ และตอนสร้างโทเค็นต้องเลือกเพจนั้นด้วย")
    old = json.loads(FB_TOKEN.read_text(encoding="utf-8")) if FB_TOKEN.exists() else {}
    default = old.get("default") if old.get("default") in [p["id"] for p in pages] else pages[0]["id"]
    FB_TOKEN.write_text(json.dumps({"pages": pages, "default": default, "saved": int(time.time())}, ensure_ascii=False), encoding="utf-8")
    app["user_token"] = ""  # short-lived and no longer needed
    FB_APP.write_text(json.dumps(app, ensure_ascii=False, indent=1), encoding="utf-8")
    return facebook_status()


def _fb_pages():
    if not FB_TOKEN.exists():
        raise PublishError("ยังไม่ได้เชื่อม Facebook: รัน facebook-setup ก่อน")
    return json.loads(FB_TOKEN.read_text(encoding="utf-8"))


def facebook_status():
    data = _fb_pages()
    return {"connected": True, "default": data.get("default"),
            "pages": [{"id": p["id"], "name": p["name"]} for p in data["pages"]]}


def facebook_default(page_id):
    data = _fb_pages()
    if page_id not in [p["id"] for p in data["pages"]]:
        raise PublishError("ไม่มีเพจนี้ในรายการ")
    data["default"] = page_id
    FB_TOKEN.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return facebook_status()


def _multipart(fields, file_field, path, chunk=None, ctype="video/mp4"):
    boundary = "----explainer" + secrets.token_hex(12)
    out = []
    for k, v in fields.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{Path(path).name}"\r\n'
               f"Content-Type: {ctype}\r\n\r\n".encode("utf-8"))
    out.append(Path(path).read_bytes() if chunk is None else chunk)
    out.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(out), f"multipart/form-data; boundary={boundary}"


def _retry(call, tries=6):
    """Run call() again after a dropped connection or a temporary server error (429, 5xx):
    one hiccup among ~150 upload chunks should not sink the whole post."""
    for attempt in range(tries):
        try:
            return call()
        except PublishError as e:
            if not (e.code == 429 or (e.code or 0) >= 500) or attempt == tries - 1:
                raise
        except (urllib.error.URLError, OSError):
            if attempt == tries - 1:
                raise
        time.sleep(min(60, 4 * 2 ** attempt))


def _unix(publish_at):
    from datetime import datetime
    return int(datetime.fromisoformat(publish_at).timestamp())


def _fb_page(page_id=None):
    """(page id, its saved entry with "token"): the one asked for, else the default."""
    data = _fb_pages()
    page_id = page_id or data.get("default")
    page = next((p for p in data["pages"] if p["id"] == page_id), None)
    if not page:
        raise PublishError("ไม่พบเพจที่เลือก")
    return page_id, page


FB_THUMB_MAX = 10 * 1024 * 1024  # the thumbnails edge takes images up to 10 MB


def facebook_cover(video_id, image, token=None, page_id=None, waits=(10, 20, 30)):
    """Make image the cover of a Page video or Reel: POST {video-id}/thumbnails with the image as
    "source" and is_preferred=true (Meta's Reels guide points here for a custom cover; the
    upload calls themselves take no cover). Right after an upload the video may still be
    processing, so a refused call is tried again after each of waits (seconds), except when
    the token lacks the permission: that will not change by waiting."""
    image = Path(image)
    if not image.is_file():
        raise PublishError(f"ไม่พบไฟล์ปก {image}")
    if image.stat().st_size > FB_THUMB_MAX:
        raise PublishError("ไฟล์ปกใหญ่เกิน 10 MB")
    if token is None:
        token = _fb_page(page_id)[1]["token"]
    ctype = mimetypes.guess_type(str(image))[0] or "image/jpeg"
    for attempt in range(len(waits) + 1):
        body, form = _multipart({"is_preferred": "true", "access_token": token}, "source", image,
                                image.read_bytes(), ctype=ctype)
        try:
            _graph(f"{video_id}/thumbnails", method="POST", data=body, headers={"Content-Type": form})
            return True
        except (PublishError, urllib.error.URLError, OSError) as e:
            denied = isinstance(e, PublishError) and (e.code == 403 or "(#200)" in str(e) or "ermission" in str(e))
            if denied or attempt == len(waits):
                raise
            time.sleep(waits[attempt])


def facebook_upload(video, title="", desc="", page_id=None, reel=False, publish_at=None, progress=None, thumb=None):
    """A Page video (any shape) or a Reel (9:16, 3 s or more: the docs say 90 s at most,
    but a 125 s Reel went through on 2026-12-04). publish_at (ISO time, 10 min to 30 days
    ahead for videos) schedules it instead of posting now. thumb (an image) becomes its
    cover once the upload is done; a refused cover is reported, the post still stands."""
    video = Path(video)
    if not video.is_file():
        raise PublishError(f"ไม่พบไฟล์ {video}")
    page_id, page = _fb_page(page_id)
    token = page["token"]
    out = _facebook_post(video, title, desc, page_id, page, token, reel, publish_at, progress)
    if thumb and Path(thumb).is_file():
        try:
            facebook_cover(out["id"], thumb, token)
            out["thumbnail"] = True
        except (PublishError, urllib.error.URLError, OSError) as e:
            out["thumbnail_error"] = str(e)
    return out


def _facebook_post(video, title, desc, page_id, page, token, reel, publish_at, progress):
    """Upload and publish (or schedule) the video; the cover is facebook_upload's job."""
    if reel:
        start = _retry(lambda: _graph(f"{page_id}/video_reels", {"upload_phase": "start", "access_token": token},
                                      method="POST", data=b""))
        vid = start["video_id"]
        size, blob = video.stat().st_size, video.read_bytes()
        url = start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{FB_VER}/{vid}"
        # one POST of the whole file; if it drops, Facebook says how many bytes arrived and the
        # next try sends only the rest
        sent = 0
        for attempt in range(6):
            try:
                _request(url, blob[sent:], {"Authorization": f"OAuth {token}", "offset": str(sent), "file_size": str(size)},
                         method="POST", timeout=900)
                break
            except (PublishError, urllib.error.URLError, OSError) as e:
                if isinstance(e, PublishError) and not (e.code == 429 or (e.code or 0) >= 500) or attempt == 5:
                    raise
                time.sleep(min(60, 4 * 2 ** attempt))
                try:
                    st = _graph(vid, {"fields": "status", "access_token": token}).get("status", {})
                    sent = int(st.get("uploading_phase", {}).get("bytes_transferred") or 0)
                except (PublishError, urllib.error.URLError, OSError, ValueError):
                    pass  # keep the old offset
        if progress:
            progress(size, size)
        params = {"upload_phase": "finish", "video_id": vid, "description": desc[:2200], "access_token": token}
        if title:
            params["title"] = title[:255]
        if publish_at:
            params.update({"video_state": "SCHEDULED", "scheduled_publish_time": _unix(publish_at)})
        else:
            params["video_state"] = "PUBLISHED"
        _graph(f"{page_id}/video_reels", params, method="POST", data=b"")
        return {"platform": "facebook", "kind": "reel", "id": vid, "page": page["name"],
                "url": f"https://www.facebook.com/reel/{vid}", "publish_at": publish_at}
    # Resumable upload in chunks: one POST of a 100+ MB file gets cut off mid-way
    # ("EOF occurred in violation of protocol").
    vbase, size = f"https://graph-video.facebook.com/{FB_VER}", video.stat().st_size
    start = _retry(lambda: _graph(f"{page_id}/videos", {"upload_phase": "start", "file_size": size,
                                                        "access_token": token}, method="POST", data=b"", base=vbase))
    session, vid = start["upload_session_id"], start.get("video_id")
    lo, hi = int(start["start_offset"]), int(start["end_offset"])
    with video.open("rb") as f:
        while lo < hi:
            f.seek(lo)
            chunk = f.read(hi - lo)
            body, ctype = _multipart({"upload_phase": "transfer", "upload_session_id": session,
                                      "start_offset": str(lo), "access_token": token},
                                     "video_file_chunk", video, chunk)
            res = _retry(lambda: _graph(f"{page_id}/videos", data=body, headers={"Content-Type": ctype},
                                        method="POST", base=vbase))
            lo, hi = int(res["start_offset"]), int(res["end_offset"])
            if progress:
                progress(lo, size)
    fields = {"upload_phase": "finish", "upload_session_id": session, "title": title[:255],
              "description": desc[:5000], "access_token": token}
    if publish_at:
        fields.update({"published": "false", "scheduled_publish_time": str(_unix(publish_at))})
    res = _retry(lambda: _graph(f"{page_id}/videos", method="POST", base=vbase,
                                data=urllib.parse.urlencode(fields).encode(),
                                headers={"Content-Type": "application/x-www-form-urlencoded"}))
    if progress:
        progress(size, size)
    vid = vid or res.get("id")
    return {"platform": "facebook", "kind": "video", "id": vid, "page": page["name"],
            "url": f"https://www.facebook.com/{page_id}/videos/{vid}", "publish_at": publish_at}


# ---- several posts in one go (the Studio's "โพสต์" dialog) -------------------------------------

def batch(spec_path):
    """spec: {"project": dir, "title", "desc", "tags": [...], "publish_at": ISO|null,
    "targets": [{"platform": "youtube", "file", "privacy", "channel", "thumb"} | {"platform": "facebook", "file", "page", "reel", "thumb"}]}.
    Posts each target in turn, prints "RESULT <json>" per target, and records every result in the
    project's studio.json "posts". One failure does not stop the others."""
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    results = []
    for t in spec["targets"]:
        name = "YouTube" if t["platform"] == "youtube" else f"Facebook {'Reel' if t.get('reel') else 'วิดีโอ'}"
        print(f"กำลังโพสต์ {name}…", file=sys.stderr, flush=True)
        last = [0]

        def progress(sent, size):
            pct = int(sent * 100 / max(size, 1))
            if pct >= last[0] + 10 or sent == size:
                last[0] = pct
                print(f"{name}: อัปโหลด {pct}%", file=sys.stderr, flush=True)
        try:
            if t["platform"] == "youtube":
                r = youtube_upload(t["file"], spec.get("title", ""), spec.get("desc", ""), spec.get("tags") or [],
                                   t.get("privacy", "private"), spec.get("publish_at"), thumb=t.get("thumb"),
                                   progress=progress, channel=t.get("channel"))
            else:
                r = facebook_upload(t["file"], spec.get("fb_title", spec.get("title", "")), spec.get("fb_desc") or spec.get("desc", ""),
                                    t.get("page"), bool(t.get("reel")), spec.get("publish_at"), progress=progress,
                                    thumb=t.get("thumb"))
        except Exception as e:  # report and carry on with the next target
            r = {"platform": t["platform"], "error": str(e)}
        r["file"] = Path(t["file"]).name
        r["at"] = int(time.time())
        results.append(r)
        print("RESULT " + json.dumps(r, ensure_ascii=False), flush=True)
    project = spec.get("project")
    if project:
        st_file = Path(project) / "studio.json"
        st = json.loads(st_file.read_text(encoding="utf-8")) if st_file.exists() else {}
        st.setdefault("posts", []).extend(results)
        st_file.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    failed = [r for r in results if "error" in r]
    out = {"results": results, "ok": not failed}
    if failed:
        raise PublishError("; ".join(f"{r['platform']}: {r['error']}" for r in failed))
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    def opt(name, default=None):
        if name in argv:
            i = argv.index(name)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
        return default

    def flag(name):
        if name in argv:
            argv.remove(name)
            return True
        return False

    try:
        title, desc, tags = opt("--title", ""), opt("--desc", ""), opt("--tags", "")
        privacy, publish_at, thumb = opt("--privacy", "private"), opt("--publish-at"), opt("--thumb")
        kids = flag("--made-for-kids")
        page, reel = opt("--page"), flag("--reel")
        channel = opt("--channel")
        cmd, *rest = argv
        if cmd == "youtube-login":
            out = youtube_login()
        elif cmd == "youtube-status":
            out = youtube_status()
        elif cmd == "youtube-default":
            out = youtube_default(rest[0])
        elif cmd == "youtube":
            last = [0]

            def progress(sent, size):
                pct = int(sent * 100 / size)
                if pct >= last[0] + 10 or sent == size:
                    last[0] = pct
                    print(f"uploaded {pct}%", file=sys.stderr, flush=True)
            out = youtube_upload(rest[0], title, desc, tags.split(",") if tags else [], privacy, publish_at, thumb, kids,
                                 progress=progress, channel=channel)
        elif cmd == "youtube-thumb":
            out = youtube_thumbnail(rest[0], rest[1], channel)
        elif cmd == "batch":
            out = batch(rest[0])
        elif cmd == "facebook-setup":
            out = facebook_setup()
        elif cmd == "facebook-status":
            out = facebook_status()
        elif cmd == "facebook-default":
            out = facebook_default(rest[0])
        elif cmd == "facebook":
            out = facebook_upload(rest[0], title, desc, page, reel, publish_at, thumb=thumb)
        elif cmd == "facebook-cover":
            out = {"id": rest[0], "thumbnail": facebook_cover(rest[0], rest[1], page_id=page)}
        else:
            raise PublishError(f"unknown command {cmd}")
    except (PublishError, IndexError) as e:
        print(json.dumps({"error": str(e) or "missing argument"}, ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
