"""Explainer Studio: edit a video's script with a live preview, then voice and render it.

    python server.py [--port 8797] [--no-open] [--close-with-window]

--close-with-window (what Explainer Studio.bat uses): stop once no Studio window is open and no
job is running (lifetime.py). Under pythonw (no console) output goes to ~/.explainer/studio.log.

Serves the studio page, the engine's template (the same page the renderer captures, so the
preview is the real video), and a small JSON API over the projects in profile.json's
output_dir. Voice and render run the engine's own scripts; the chat runs Claude Code on the
user's own plan.

This file keeps the HTTP handler and the entry point; the rest is split by area:
    core.py        paths, profile.json, JSON files, child processes, per-clip locks
    history.py     undo snapshots
    jobs.py        background jobs and the export queue
    projects.py    the clip list, a clip's state, the preview build, thumbnails, covers
    editing.py     changes from the editor: text, parts, tweaks, scenes, pictures
    readings.py    the preview voice, the glossary, fixing a misread word
    publishing.py  posting finished videos, the default channel per style
    settings.py    Claude Code, the ElevenLabs and Gemini keys, the Claude model
    chat.py        the chat with Claude Code
engine/ comes first on sys.path, so these names must stay different from engine's modules.
"""
import json
import mimetypes
import re
import sys
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from core import (
    channel_defaults, ENGINE, FLAGS, lock, project_dir, projects_root, PY, read_json, sizes_of, stamp, STUDIO,
    VIEW_FMT, view_size, WEB, write_json,
)
from history import content_hash, redo, restore, snapshots, undo
from jobs import busy, JOBS, QUEUES, start_process_job
from projects import (
    list_projects, make_cover, make_thumbs, PREPARED, project_state, real_voice_current, refresh,
)
from editing import (
    add_media, candidates, replace_text, save_lines, scene_op, set_parts, set_tweaks, swap_media,
)
from readings import add_glossary, fix_reading, SPEAK, speak, swap_words
from publishing import publish_batch_info, publish_info, retry_thumbs, save_channels, start_publish, upload_cover
from settings import (
    claude_exe, claude_login, claude_status, save_claude_model, save_eleven_key, save_gemini_key,
    settings_state,
)
from chat import start_chat
from audio import add_audio_file, audio_state, build_sfx, made_sources, preview_mix, save_audio, source_peaks
from viral_batch import running as viral_batch_running, start_viral_batch
from common import ensure_ffmpeg, find_project
from library import delete_project
from lifetime import alive, bye, hide_child_consoles, watch
from tts import pending_chars


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(body, bytes):
            body = (json.dumps(body, ensure_ascii=False) if ctype.startswith("application/json") else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def file(self, path, root):
        path = Path(path).resolve()
        if root.resolve() not in path.parents or not path.is_file():
            return self.send(404, {"error": "not found"})
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        size = path.stat().st_size
        # ranges, so the audio element can seek
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        with open(path, "rb") as f:
            if m and (m.group(1) or m.group(2)):
                start = int(m.group(1)) if m.group(1) else size - int(m.group(2))
                end = int(m.group(2)) if m.group(1) and m.group(2) else size - 1
                f.seek(start)
                data = f.read(end - start + 1)
                return self.send(206, data, ctype, {"Content-Range": f"bytes {start}-{end}/{size}",
                                                    "Accept-Ranges": "bytes"})
            return self.send(200, f.read(), ctype, {"Accept-Ranges": "bytes"})

    def do_GET(self):
        url = urlparse(self.path)
        parts = [unquote(p) for p in url.path.strip("/").split("/")]
        q = parse_qs(url.query)
        try:
            if url.path in ("/", "/index.html"):
                return self.file(WEB / "index.html", WEB)
            if parts[0] == "web":
                return self.file(WEB.joinpath(*parts[1:]), WEB)
            if url.path == "/engine/preview.html":
                return self.preview_page(q["p"][0], q.get("v", ["0"])[0])
            if parts[0] == "engine":
                return self.file(ENGINE.joinpath(*parts[1:]), ENGINE)
            if parts[0] == "speak":
                return self.file(SPEAK / parts[1], SPEAK)
            if parts[0] == "files":
                project = find_project(projects_root(), parts[1])
                if not project:
                    return self.send(404, {"error": "ไม่พบคลิป"})
                project = project.resolve()
                return self.file(project.joinpath(*parts[2:]), project)
            if url.path == "/api/projects":
                return self.send(200, list_projects())
            if url.path == "/api/channels":
                return self.send(200, channel_defaults())
            if url.path == "/api/claude":
                return self.send(200, claude_status())
            if url.path == "/api/settings":
                return self.send(200, settings_state())
            if url.path == "/api/queue":
                return self.send(200, [j.view(max(0, len(j.log) - 1)) for j in sorted(JOBS.values(), key=lambda j: j.started)
                                       if (j.kind in QUEUES or j.kind == "viralbatch") and (not j.done or time.time() - j.started < 3600)])
            if url.path == "/api/voice-cost":
                # what voicing several clips at once would cost: characters still to voice per clip
                out = []
                for slug in q.get("slug", []):
                    try:
                        project = project_dir(slug)
                        script = read_json(project / "script.json")
                        out.append({"slug": slug, "current": real_voice_current(project, script),
                                    "elevenChars": pending_chars(project, "elevenlabs"), "chars": pending_chars(project),
                                    "cast": bool(script.get("cast"))})
                    except LookupError:
                        out.append({"slug": slug, "error": "ไม่พบโปรเจกต์"})
                return self.send(200, out)
            if url.path == "/api/publish/batch-info":
                return self.send(200, publish_batch_info(q.get("slug", [])))
            if parts[:2] == ["api", "jobs"]:
                job = JOBS.get(parts[2])
                return self.send(200, job.view(int(q.get("since", ["0"])[0])) if job else {"error": "no job"})
            if parts[:2] == ["api", "p"]:
                slug = parts[2]
                what = parts[3] if len(parts) > 3 else ""
                if what == "":
                    return self.send(200, project_state(slug))
                if what == "timeline.js":
                    if slug not in PREPARED:
                        refresh(slug)
                    return self.send(200, PREPARED[slug]["js"], "text/javascript; charset=utf-8")
                if what == "candidates":
                    return self.send(200, candidates(slug))
                if what == "history":
                    project = project_dir(slug)
                    current = content_hash(project)
                    return self.send(200, [{**x, "current": x["hash"] == current} for x in snapshots(project)])
                if what == "audio":
                    return self.send(200, audio_state(slug))
                if what == "peaks":
                    return self.send(200, source_peaks(slug, q.get("src", [""])[0]))
                if what == "publish":
                    return self.send(200, publish_info(slug))
                if what == "stamp":
                    return self.send(200, {"stamp": stamp(project_dir(slug)),
                                           "jobs": [j.view(len(j.log)) for j in JOBS.values()
                                                    if j.slug == slug and not j.done]})
            self.send(404, {"error": "not found"})
        except LookupError:
            self.send(404, {"error": "ไม่พบโปรเจกต์"})
        except Exception as e:  # report to the page instead of dropping the connection
            self.send(500, {"error": str(e)[-1500:]})

    def preview_page(self, slug, version):
        style = read_json(project_dir(slug) / "script.json").get("style")
        page = {"documentary": "docu.html", "editorial": "editorial.html", "viral": "viral.html", "town": "viral.html"}.get(style, "template.html")
        html = (ENGINE / page).read_text(encoding="utf-8")
        tag = f'<script src="/api/p/{slug}/timeline.js?v={version}"></script>'
        # relative paths in the template (gsap, fonts) resolve against /engine/
        html = html.replace("<head>", f'<head>\n<base href="/engine/">\n{tag}', 1)
        self.send(200, html, "text/html; charset=utf-8")

    def do_POST(self):
        url = urlparse(self.path)
        parts = [unquote(p) for p in url.path.strip("/").split("/")]
        try:
            if url.path in ("/api/alive", "/api/bye"):  # a Studio page is open / has closed
                pid = parse_qs(url.query).get("id", [""])[0]
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                (alive if url.path == "/api/alive" else bye)(pid)
                return self.send(200, {"ok": True})
            data = self.body()
            if url.path == "/api/settings/claude-login":
                claude_login()
                return self.send(200, {"ok": True})
            if url.path == "/api/publish/youtube-login":
                if any(j.kind == "ytlogin" and not j.done for j in JOBS.values()):
                    return self.send(409, {"error": "กำลังรอเชื่อม YouTube อยู่แล้ว ดูที่เบราว์เซอร์"})
                return self.send(200, start_process_job("ytlogin", None, [PY, str(ENGINE / "publish.py"), "youtube-login"]).view(0))
            if url.path == "/api/settings/channels":
                return self.send(200, save_channels(data))
            if url.path == "/api/settings/claude-model":
                try:
                    return self.send(200, save_claude_model(str(data.get("model") or "")))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if url.path == "/api/settings/gemini":
                try:
                    return self.send(200, save_gemini_key(data.get("key", "")))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if url.path == "/api/settings/eleven":
                try:
                    return self.send(200, save_eleven_key(data.get("key", "")))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if parts[:2] == ["api", "jobs"] and len(parts) == 4 and parts[3] == "stop":
                job = JOBS.get(parts[2])
                if job:
                    job.stop()
                return self.send(200, {"ok": bool(job)})
            if url.path == "/api/speak":
                try:
                    return self.send(200, speak(data["text"].strip()[:300], bool(data.get("real"))))
                except RuntimeError as e:
                    return self.send(400, {"error": str(e)})
            if url.path == "/api/glossary":
                add_glossary(data["word"].strip(), data["reading"].strip())
                return self.send(200, {"ok": True})
            if parts[:2] == ["api", "p"] and len(parts) == 4 and parts[3] == "reading":
                word, read = data["word"].strip(), data["read"].strip()
                if not word or not read or word == read:
                    return self.send(400, {"error": "ไม่มีคำให้เปลี่ยน"})
                lines = data.get("lines")
                return self.send(200, fix_reading(parts[2], word, read, None if lines is None else set(lines),
                                                  bool(data.get("spelling", True))))
            if url.path == "/api/viral-batch":
                if not claude_status()["loggedIn"]:
                    return self.send(409, {"error": "Claude Code ยังไม่ได้ล็อกอิน"})
                if viral_batch_running():
                    return self.send(409, {"error": "กำลังสร้างคลิปไวรัลชุดก่อนอยู่"})
                return self.send(200, start_viral_batch(data.get("count", 5), data.get("topic", ""), data.get("chTag", "")).view(0))
            if url.path == "/api/chat":
                if not claude_status()["loggedIn"]:
                    return self.send(409, {"error": "Claude Code ยังไม่ได้ล็อกอิน"})
                slug = data.get("slug")
                if busy(slug, "chat"):
                    return self.send(409, {"error": "Claude กำลังทำงานอยู่"})
                return self.send(200, start_chat(slug, data["text"], data.get("topic"), None if slug else data.get("resume")).view(0))
            if parts[:2] == ["api", "p"]:
                slug, what = parts[2], parts[3]
                project = project_dir(slug)
                if what == "refresh":
                    return self.send(200, refresh(slug))
                if what == "topic":
                    # the clip's name on the start page (the post title stays the post's own)
                    topic = str(data.get("topic") or "").strip()[:200]
                    with lock(slug):
                        st = read_json(project / "studio.json", {})
                        st["topic"] = topic
                        write_json(project / "studio.json", st)
                    return self.send(200, {"topic": topic})
                if what == "undo":
                    with lock(slug):
                        x = undo(project)
                    return self.send(200, {"restored": x})
                if what == "delete":
                    # for good: the folder goes, its finished videos stay in the library
                    running = [j for j in JOBS.values() if j.slug == slug and not j.done]
                    if running:
                        return self.send(409, {"error": f"{slug}: ยังมีงานทำอยู่ ({running[0].kind}) รอให้เสร็จหรือหยุดก่อนแล้วค่อยลบ"})
                    try:
                        return self.send(200, {"kept": delete_project(slug)})
                    except (RuntimeError, OSError) as e:
                        return self.send(400, {"error": str(e)})
                if what == "redo":
                    with lock(slug):
                        x = redo(project)
                    return self.send(200, {"restored": x})
                if what == "restore":
                    with lock(slug):
                        restore(project, data["id"])
                    return self.send(200, {"ok": True})
                if what == "text":
                    try:
                        replace_text(slug, data["i"], data["old"], data["new"])
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                    return self.send(200, {"ok": True})
                if what == "parts":
                    set_parts(slug, data["i"], data.get("locked"), data.get("groups"), data.get("label", "จัดชิ้นส่วน"))
                    return self.send(200, {"ok": True})
                if what == "format":
                    script = read_json(project / "script.json")
                    if data.get("fmt") not in sizes_of(script):
                        return self.send(400, {"error": "ขนาดนี้ไม่มีในคลิป"})
                    VIEW_FMT[slug] = data["fmt"]
                    return self.send(200, refresh(slug))
                if what == "media":
                    try:
                        return self.send(200, add_media(slug, data["i"], data["name"], data["data"]))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "swap":
                    try:
                        return self.send(200, swap_media(slug, data["i"], data["file"]))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "tweak":
                    set_tweaks(slug, data["items"], data.get("fmt"))
                    return self.send(200, {"ok": True})
                if what == "scenes":
                    scene_op(slug, data["op"], data["i"], data.get("to"), data.get("parts"))
                    return self.send(200, {"ok": True})
                if what in ("sfx", "mix"):
                    # the template's sound effects (when it sent them), then every track mixed
                    if data.get("events") is not None:
                        build_sfx(slug, data["events"], data["total"])
                    return self.send(200, preview_mix(slug))
                if what == "audio":
                    try:
                        return self.send(200, save_audio(slug, data))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "audio-file":
                    try:
                        return self.send(200, add_audio_file(slug, data.get("name", ""), data.get("data", "")))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "thumbs":
                    return self.send(200, make_thumbs(slug))
                if what == "cover":
                    return self.send(200, make_cover(slug, data.get("t")))
                if what == "lines":
                    save_lines(slug, data["edits"])
                    return self.send(200, {"ok": True})
                if what == "studio":
                    st = read_json(project / "studio.json", {})
                    st.update({k: data[k] for k in ("names", "facts") if k in data})
                    write_json(project / "studio.json", st)
                    return self.send(200, {"ok": True})
                if what == "publish":
                    if busy(slug, "publish"):
                        return self.send(409, {"error": "กำลังโพสต์คลิปนี้อยู่"})
                    try:
                        return self.send(200, start_publish(slug, data).view(0))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "cover-upload":
                    try:
                        return self.send(200, upload_cover(slug, data.get("data", "")))
                    except RuntimeError as e:
                        return self.send(400, {"error": str(e)})
                if what == "retry-thumbs":
                    return self.send(200, retry_thumbs(slug))
                if what == "post-draft":
                    if busy(slug, "postdraft"):
                        return self.send(409, {"error": "Claude กำลังร่างข้อความอยู่"})
                    return self.send(200, start_process_job("postdraft", slug, [PY, str(STUDIO / "post_draft.py"), str(project)]).view(0))
                if what in ("voice", "render", "draft"):
                    if busy(slug, what) or what == "voice" and busy(slug, "render"):
                        return self.send(409, {"error": "งานนี้กำลังทำหรือรอคิวอยู่แล้ว"})
                    if what == "render":
                        # "real": the voice made with "พากย์เสียงจริง"; "free": the preview voice (Gemini or Edge), no
                        # credits. Unsaid, the real voice when it is up to date, else the free one.
                        real_ok = real_voice_current(project, read_json(project / "script.json"))
                        voice = data.get("voice") or ("real" if real_ok else "free")
                        if voice == "real" and not real_ok:
                            return self.send(409, {"error": f"{slug}: ต้องพากย์เสียงจริงก่อน หรือเลือกส่งออกด้วยเสียงฟรี"})
                        if voice == "free":
                            refresh(slug)  # the preview voice must match the script as it is now
                        cmd = [PY, "make.py", str(project), *(["--free-voice"] if voice == "free" else [])]
                        sizes = [z for z in data.get("sizes") or [] if isinstance(z, str) and re.fullmatch(r"\d+x\d+", z)]
                        if sizes:
                            cmd += ["--sizes", ",".join(sizes)]
                    elif what == "draft":
                        if slug not in PREPARED:
                            refresh(slug)
                        prep = PREPARED[slug]
                        name = read_json(project / "script.json").get("name") or slug
                        size = view_size(slug, read_json(project / "script.json"))
                        # the sources the preview mixes (audio.made_sources), so the draft sounds as it does
                        made = made_sources(slug)
                        cmd = ["node", "render.mjs", str(project), "--draft", "--half", "--timeline", str(prep["tl"]),
                               "--voice", str(made.get("@voice") or prep["voice_file"]),
                               *(["--songs", str(made["@songs"])] if made.get("@songs") else []),
                               "--out", str(project / f"{name}-draft.mp4"),
                               *(["--format", size] if size else [])]
                    else:
                        # the real voice the user picked for this clip (ElevenLabs or Gemini), kept in
                        # script.json so the preview knows which voice is current
                        provider = data.get("provider")
                        if provider in ("elevenlabs", "gemini"):
                            with lock(slug):
                                script = read_json(project / "script.json")
                                if script.get("tts", {}).get("provider") != provider:
                                    script.setdefault("tts", {})["provider"] = provider
                                    write_json(project / "script.json", script)
                        cmd = [PY, "tts.py", str(project)]
                    return self.send(200, start_process_job(what, slug, cmd).view(0))
            self.send(404, {"error": "not found"})
        except LookupError:
            self.send(404, {"error": "ไม่พบโปรเจกต์"})
        except Exception as e:
            self.send(500, {"error": str(e)[-1500:]})

    do_PUT = do_POST
    do_HEAD = do_GET


class Server(ThreadingHTTPServer):
    # on Windows address reuse lets a second copy bind the same port silently
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True


def main():
    if sys.stdout is None:  # pythonw: no console, keep the output in a log
        log = Path.home() / ".explainer" / "studio.log"
        log.parent.mkdir(exist_ok=True)
        if log.exists() and log.stat().st_size > 2_000_000:
            log.replace(log.with_suffix(".old.log"))
        sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
    hide_child_consoles()
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8797
    ensure_ffmpeg()
    mimetypes.add_type("text/javascript", ".mjs")
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("font/woff2", ".woff2")
    mimetypes.add_type("image/svg+xml", ".svg")
    url = f"http://127.0.0.1:{port}/"
    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError:  # the port is taken: show the studio if that is what holds it
        try:
            urllib.request.urlopen(url + "web/app.js", timeout=3)
            webbrowser.open(url)
        except OSError:
            sys.exit(f"port {port} is used by another program; start with --port <other number>")
        return
    close = "--close-with-window" in sys.argv
    print(time.strftime("%Y-%m-%d %H:%M"), f"Explainer Studio: {url}",
          "(stops when the Studio window closes)" if close else "(ปิดหน้าต่างนี้เพื่อหยุด)")
    if close:
        watch(server)
    if "--no-open" not in sys.argv:
        webbrowser.open(url)
    server.serve_forever()
    server.server_close()


if __name__ == "__main__":
    main()
