"""python studio/tests/smoke_docu.py: the Studio's documentary endpoints, end to end on a copy of a fixture.

Starts its own server on a free port, works on <projects>/_studio-test-docu and deletes it afterwards."""
import base64
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
ENGINE = STUDIO.parent / "engine"
sys.path.insert(0, str(STUDIO))
sys.path.insert(0, str(ENGINE))
from server import projects_root  # noqa: E402
from PIL import Image  # noqa: E402

SLUG = "_studio-test-docu"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(base, path, body=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read().decode("utf-8")
    return json.loads(data) if r.headers.get_content_type() == "application/json" else data


def main():
    proj = projects_root() / SLUG
    shutil.rmtree(proj, ignore_errors=True)
    shutil.copytree(ENGINE / "tests" / "fixtures" / "docu-scenes", proj)
    srcs = {f"media/{p.name}": {"url": "test"} for p in (proj / "media").iterdir()}
    (proj / "media" / "sources.json").write_text(json.dumps(srcs), encoding="utf-8")
    port = free_port()
    srv = subprocess.Popen([sys.executable, str(STUDIO / "server.py"), "--port", str(port), "--no-open"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(60):
            try:
                call(base, "/api/projects")
                break
            except OSError:
                time.sleep(0.5)
        info = call(base, f"/api/p/{SLUG}/refresh", {})
        assert info["style"] == "documentary", info
        assert info["formats"] == ["1080x1920", "1920x1080"], info["formats"]
        assert info["format"]["width"] == 1080
        page = call(base, f"/engine/preview.html?p={SLUG}")
        assert "Documentary Template" in page, "preview serves docu.html"

        info = call(base, f"/api/p/{SLUG}/format", {"fmt": "1920x1080"})
        assert info["format"]["width"] == 1920, info["format"]
        assert '"width": 1920' in call(base, f"/api/p/{SLUG}/timeline.js").replace('"width":1920', '"width": 1920')

        call(base, f"/api/p/{SLUG}/tweak", {"items": [{"i": 0, "path": "0", "x": 20, "y": 0, "s": 1}], "fmt": "1920x1080"})
        sc = json.loads((proj / "script.json").read_text(encoding="utf-8"))["lines"][0]["scene"]
        assert sc["tweaks@1920x1080"]["0"]["x"] == 20 and "tweaks" not in sc, sc

        buf = Path(proj / "media" / "x.jpg")
        Image.new("RGB", (800, 600), (200, 30, 30)).save(buf)
        data = base64.b64encode(buf.read_bytes()).decode()
        buf.unlink()
        call(base, f"/api/p/{SLUG}/media", {"i": 4, "name": "x.jpg", "data": data})
        sc = json.loads((proj / "script.json").read_text(encoding="utf-8"))["lines"][4]["scene"]
        assert sc["media"].startswith("media/") and "missing" not in sc and (proj / sc["media"]).is_file(), sc
        assert json.loads((proj / "media" / "sources.json").read_text(encoding="utf-8"))[sc["media"]]["kind"] == "user"

        (proj / "media" / "cand").mkdir(exist_ok=True)
        Image.new("RGB", (800, 600), (30, 200, 30)).save(proj / "media" / "cand" / "c1.jpg")
        srcs = json.loads((proj / "media" / "sources.json").read_text(encoding="utf-8"))
        srcs["media/cand/c1.jpg"] = {"url": "https://x/c1.jpg", "kind": "image"}
        (proj / "media" / "sources.json").write_text(json.dumps(srcs), encoding="utf-8")
        cands = call(base, f"/api/p/{SLUG}/candidates")
        assert any(c["file"] == "media/cand/c1.jpg" for c in cands), cands
        call(base, f"/api/p/{SLUG}/swap", {"i": 0, "file": "media/cand/c1.jpg"})
        sc = json.loads((proj / "script.json").read_text(encoding="utf-8"))["lines"][0]["scene"]
        assert sc["media"] == "media/c1.jpg" and (proj / "media" / "c1.jpg").is_file(), sc

        state = call(base, f"/api/p/{SLUG}")
        assert state["style"] == "documentary" and [o["size"] for o in state["outputs"]] == ["1080x1920", "1920x1080"], state.get("outputs")
        sc5 = json.loads((proj / "script.json").read_text(encoding="utf-8"))
        sc5["lines"][3]["scene"] = {"type": "photo", "media": None, "missing": "รูปสนาม"}
        (proj / "script.json").write_text(json.dumps(sc5, ensure_ascii=False), encoding="utf-8")
        state = call(base, f"/api/p/{SLUG}")
        assert any("ยังไม่มีภาพ" in c["text"] and c["line"] == 4 for c in state["check"]), state["check"]
        print("smoke_docu: ok")
    finally:
        srv.kill()
        time.sleep(0.5)
        shutil.rmtree(proj, ignore_errors=True)


if __name__ == "__main__":
    main()
