"""Changes to a clip's script from the editor: text, parts, tweaks, scenes and their pictures."""
import base64
import copy
import re
import shutil
import time
from pathlib import Path

from core import lock, project_dir, PY, read_json, run, sizes_of, view_size, write_json
from history import snapshot
from checks import fix_names


def set_tweaks(slug, items, fmt=None):
    """Move/scale parts of scenes by hand (script.json scene.tweaks, read by the template).
    items: [{i, path, x, y, s}], saved together as one undo step. A documentary keeps one set
    per size (scene["tweaks@1920x1080"]); fmt is the size the user moved them in."""
    project = project_dir(slug)
    with lock(slug):
        scenes = sorted({it["i"] + 1 for it in items})
        snapshot(project, f"ปรับตำแหน่ง {len(items)} ชิ้นในฉาก {', '.join(map(str, scenes))}")
        script = read_json(project / "script.json")
        for it in items:
            x, y, s, h = it.get("x", 0), it.get("y", 0), it.get("s", 1), bool(it.get("h"))
            scene = script["lines"][it["i"]].setdefault("scene", {})
            key = f"tweaks@{fmt or view_size(slug, script)}" if sizes_of(script) else "tweaks"
            tweaks = scene.setdefault(key, {})
            if abs(x) < 0.5 and abs(y) < 0.5 and abs(s - 1) < 0.005 and not h:
                tweaks.pop(it["path"], None)
            else:
                tweaks[it["path"]] = {"x": round(x, 1), "y": round(y, 1), "s": round(s, 3), **({"h": 1} if h else {})}
            if not tweaks:
                scene.pop(key)
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


def set_parts(slug, i, locked=None, groups=None, label="จัดชิ้นส่วน"):
    """Studio-only bookkeeping for a scene's parts: which are locked (cannot be selected) and
    which are grouped (selected together). The template ignores both."""
    project = project_dir(slug)
    with lock(slug):
        snapshot(project, f"{label} ในฉาก {i + 1}")
        script = read_json(project / "script.json")
        scene = script["lines"][i].setdefault("scene", {})
        # own key names: "groups" already means something in grid scenes
        for key, val in (("part_locked", locked), ("part_groups", groups)):
            if val is None:
                continue
            if val:
                scene[key] = val
            else:
                scene.pop(key, None)
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


def replace_text(slug, i, old, new):
    """The text tool: change words seen on screen in scene i. They come from the caption, a
    field of the scene, or a <text> in one of its drawings; every copy in that scene changes."""
    project = project_dir(slug)
    old, new = old.strip(), new.strip()
    if not old:
        raise RuntimeError("ไม่มีข้อความให้แก้")
    with lock(slug):
        script = read_json(project / "script.json")
        line = script["lines"][i]
        hits = 0

        def walk(o):
            nonlocal hits
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in ("svg", "bg", "src", "type", "cue") or k.endswith("Cue") or k == "tweaks":
                        continue
                    if isinstance(v, str) and old in v:
                        o[k] = v.replace(old, new)
                        hits += 1
                    else:
                        walk(v)
            elif isinstance(o, list):
                for n, v in enumerate(o):
                    if isinstance(v, str) and old in v:
                        o[n] = v.replace(old, new)
                        hits += 1
                    else:
                        walk(v)

        drawings = []

        def files(o):
            if isinstance(o, dict):
                for k in ("svg", "bg"):
                    if isinstance(o.get(k), str):
                        drawings.append(project / o[k])
                for v in o.values():
                    files(v)
            elif isinstance(o, list):
                for v in o:
                    files(v)

        files(line.get("scene", {}))
        changed_files = []
        for f in drawings:
            try:
                svg = f.read_text(encoding="utf-8")
            except OSError:
                continue
            esc_old = old.replace("&", "&amp;").replace("<", "&lt;")
            if esc_old in svg:
                changed_files.append((f, svg.replace(esc_old, new.replace("&", "&amp;").replace("<", "&lt;"))))
        caption_hit = old in line.get("caption", "")
        if not (caption_hit or changed_files):
            walk(line.get("scene", {}))
        if not (caption_hit or changed_files or hits):
            raise RuntimeError("หาข้อความนี้ในบทหรือภาพไม่เจอ ลองสั่ง Claude ในแชทแทน")
        snapshot(project, f"แก้ข้อความในฉาก {i + 1}")
        if caption_hit:
            line["caption"] = line["caption"].replace(old, new)
        for f, svg in changed_files:
            f.write_text(svg, encoding="utf-8", newline="")
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


SCENE_LABEL = {"add": "เพิ่มฉากหลังฉาก {n}", "duplicate": "ทำซ้ำฉาก {n}", "delete": "ลบฉาก {n}", "move": "ย้ายฉาก {n}",
               "split": "แยกประโยคฉาก {n}", "merge": "รวมฉาก {n} กับฉากถัดไป"}


def scene_op(slug, op, i, to=None, parts=None):
    """Add (after i), duplicate, delete, move, split (into parts=[a, b]) or merge (with i+1) a
    scene in script.json in one step, so one undo reverses it, keeping script.txt in step."""
    project = project_dir(slug)
    with lock(slug):
        code, _ = run(PY, "script_txt.py", str(project))
        if code == 2:
            run(PY, "script_txt.py", str(project), "--take", "txt")
        snapshot(project, SCENE_LABEL[op].format(n=i + 1))
        script = read_json(project / "script.json")
        lines = script["lines"]
        if op == "add":
            lines.insert(i + 1, {"say": "ฉากใหม่ พิมพ์บทพูดตรงนี้", "caption": "ฉากใหม่",
                                 "scene": {"type": "hero", "label": ""}})
        elif op == "duplicate":
            lines.insert(i + 1, copy.deepcopy(lines[i]))
        elif op == "delete":
            if len(lines) < 2:
                raise RuntimeError("คลิปต้องมีอย่างน้อย 1 ฉาก")
            lines.pop(i)
        elif op == "move":
            lines.insert(max(0, min(len(lines) - 1, to)), lines.pop(i))
        elif op == "split":
            a, b = (p.strip() for p in parts)
            if not a or not b:
                raise RuntimeError("แยกไม่ได้: ต้องมีคำทั้งสองฝั่งของจุดแยก")
            lines.insert(i + 1, copy.deepcopy(lines[i]))
            lines[i]["say"], lines[i + 1]["say"] = a, b
        elif op == "merge":
            if i + 1 >= len(lines):
                raise RuntimeError("ไม่มีประโยคถัดไปให้รวม")
            lines[i]["say"] = f'{lines[i]["say"]} {lines.pop(i + 1)["say"]}'
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


def media_sources(project):
    return read_json(project / "media" / "sources.json", {})


def set_scene_media(slug, i, rel, label, kind=None):
    """Point scene i at a media file and clear its "missing" note (one undo step); kind switches
    a photo scene to a clip scene (or back) for a video (or a picture)."""
    project = project_dir(slug)
    snapshot(project, label)
    script = read_json(project / "script.json")
    scene = script["lines"][i].setdefault("scene", {})
    scene["media"] = rel
    scene.pop("missing", None)
    if kind:
        scene["type"] = kind
    write_json(project / "script.json", script)
    run(PY, "script_txt.py", str(project), "--take", "json")


def add_media(slug, i, name, data):
    """A picture or clip the user dropped on scene i: saved under media/ and recorded as theirs."""
    project = project_dir(slug)
    suffix = Path(name).suffix.lower()
    if suffix not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm", ".mov"):  # .gif plays as a clip
        raise RuntimeError("ใช้ได้เฉพาะไฟล์รูป (jpg png webp) หรือคลิป (mp4 webm mov)")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name).stem).strip("-")[:40] or "file"
    script = read_json(project / "script.json")
    if not 0 <= i < len(script["lines"]):
        raise RuntimeError("ไม่พบฉากนี้")
    kind = script["lines"][i].get("scene", {}).get("type")
    video = suffix in (".mp4", ".webm", ".mov", ".gif")
    if video and kind not in ("photo", "clip", "full", "number", "quote"):
        raise RuntimeError("ฉากนี้ใส่ได้แค่รูป คลิปใส่ได้ในฉากรูป คลิป ภาพเต็มจอ ตัวเลข หรือคำพูด")
    if not video and kind == "clip":
        kind = "photo"
    if video and kind == "photo":
        kind = "clip"
    with lock(slug):
        dest = project / "media" / f"user-{stem}-{int(time.time())}{suffix}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(base64.b64decode(data))
        rel = dest.relative_to(project).as_posix()
        src = media_sources(project)
        src[rel] = {"kind": "user", "url": "user", "file": name, "scene": i + 1, "added": time.strftime("%Y-%m-%d")}
        write_json(project / "media" / "sources.json", src)
        set_scene_media(slug, i, rel, f"ใส่ภาพในฉาก {i + 1}", kind)
    return {"file": rel}


def candidates(slug):
    """Pictures Claude found but did not use (media/cand/), newest first."""
    project = project_dir(slug)
    src = media_sources(project)
    out = []
    for f in sorted((project / "media" / "cand").glob("*"), key=lambda f: -f.stat().st_mtime):
        rel = f.relative_to(project).as_posix()
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and not f.name.startswith(("sheet-", "look-")):
            info = src.get(rel, {})
            out.append({"file": rel, "url": f"/files/{slug}/{rel}", "page": info.get("page"), "scene": info.get("scene")})
    return out


def swap_media(slug, i, rel):
    """Use one of Claude's other candidates for scene i (moved from media/cand/ into media/)."""
    project = project_dir(slug)
    src_file = (project / rel).resolve()
    if not str(src_file).startswith(str((project / "media" / "cand").resolve())) or not src_file.is_file():
        raise RuntimeError("ไม่พบไฟล์ภาพนี้")
    with lock(slug):
        dest = project / "media" / src_file.name
        shutil.move(str(src_file), str(dest))
        src = media_sources(project)
        info = src.pop(rel, {})
        new = dest.relative_to(project).as_posix()
        src[new] = {**info, "scene": i + 1}
        write_json(project / "media" / "sources.json", src)
        set_scene_media(slug, i, new, f"เปลี่ยนภาพฉาก {i + 1}")
    return {"file": new}


def save_lines(slug, edits):
    """Write the user's say/caption edits into script.json and keep script.txt in step.
    Only the edited fields change, so edits Claude made meanwhile are kept."""
    project = project_dir(slug)
    with lock(slug):
        snapshot(project, "แก้บท", coalesce=True)
        code, out = run(PY, "script_txt.py", str(project))  # pick up any hand edits to script.txt first
        if code == 2:
            run(PY, "script_txt.py", str(project), "--take", "txt")
        script = read_json(project / "script.json")
        for e in edits:
            line = script["lines"][e["i"]]
            for k in ("say", "caption"):
                if k in e:
                    line[k] = e[k]
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")


def fix_name_spellings(slug, names):
    """Put the right spelling of the project's names into every line's say and caption,
    where the script has a near-miss of one. One undo step; returns [{line, old, new}]."""
    project = project_dir(slug)
    names = [n for n in names if n]
    if not names:
        return []
    with lock(slug):
        code, out = run(PY, "script_txt.py", str(project))  # pick up any hand edits to script.txt first
        if code == 2:
            run(PY, "script_txt.py", str(project), "--take", "txt")
        script = read_json(project / "script.json")
        found = []
        for n, line in enumerate(script.get("lines", []), 1):
            for k in ("say", "caption"):
                if isinstance(line.get(k), str):
                    text, changes = fix_names(line[k], names)
                    if changes:
                        found.append((line, k, text, [{"line": n, "old": a, "new": b} for a, b in changes]))
        if not found:
            return []
        snapshot(project, "แก้ชื่อเฉพาะ")
        for line, k, text, changes in found:
            line[k] = text
            if k == "say":
                follow_cues(line, text, [(c["old"], c["new"]) for c in changes])
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")
        return [c for *_, cs in found for c in cs]


def follow_cues(line, say, changes):
    """Cues quote words of the say line (accentCue, scene cues, pill cues). After a name in the
    say was respelled, a cue that quoted the old spelling would point at nothing: respell it too,
    whenever the respelled cue is a phrase of the new say."""
    def walk(o):
        items = o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()
        for k, v in list(items):
            if isinstance(v, str):
                if isinstance(k, str) and (k == "cue" or k.endswith("Cue")) and v:
                    # even a cue still found in the say may stop short of the respelled name
                    # ("บอน โจวี" inside "บอน โจวี่"); it takes the new spelling when that is said
                    fixed = v
                    for old, new in changes:
                        fixed = fixed.replace(old, new)
                    if fixed in say:
                        o[k] = fixed
            elif k not in ("say", "caption"):
                walk(v)
    walk(line)
