"""Undo history: before every change the clip's own files are copied to .history/<id>/."""
import hashlib
import json
import os
import shutil
import time

from core import read_json, write_json


# ---------------------------------------------------------------- history (undo)
# Before every change the project's own files (script, studio.json, pictures; not build/ or
# rendered videos) are copied to .history/<id>/, so any state can be brought back.

KEEP_SNAPSHOTS = 40
BEFORE_RESTORE = "ก่อนย้อนกลับ"


def tracked_files(project):
    for f in sorted(project.rglob("*")):
        rel = f.relative_to(project)
        if not f.is_file() or rel.parts[0] in ("build", ".history") or rel.parts[0].startswith("."):
            continue
        if f.suffix.lower() == ".mp4" and len(rel.parts) == 1:
            continue
        yield rel


def content_hash(project):
    h = hashlib.sha256()
    for rel in tracked_files(project):
        if rel.as_posix() == "studio.json":  # the Claude session id changes on every chat
            st = read_json(project / rel, {})
            st.pop("claude_session", None)
            h.update(b"studio.json" + json.dumps(st, sort_keys=True).encode())
            continue
        h.update(rel.as_posix().encode() + (project / rel).read_bytes())
    return h.hexdigest()[:16]


def snapshots(project):
    root = project / ".history"
    out = []
    for d in sorted(root.iterdir() if root.exists() else [], reverse=True):
        meta = read_json(d / "meta.json")
        if meta:
            out.append({"id": d.name, **meta})
    return out


def snapshot(project, label, coalesce=False):
    """Save the current state; skipped when nothing changed since the newest snapshot, and
    (coalesce) when the newest one has the same label and is under 90 s old, so a burst of
    typing keeps the state from before the burst."""
    current = content_hash(project)
    snaps = snapshots(project)
    if snaps and snaps[0]["hash"] == current:
        return None
    if coalesce and snaps and snaps[0]["label"] == label and time.time() - snaps[0]["time"] < 90:
        return None
    sid = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    dest = project / ".history" / sid
    for rel in tracked_files(project):
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project / rel, dest / rel)
    write_json(dest / "meta.json", {"label": label, "time": time.time(), "hash": current})
    (project / ".history" / "pointer").unlink(missing_ok=True)  # a new change ends any undo walk
    if label != BEFORE_RESTORE:
        (project / ".history" / "redo.json").unlink(missing_ok=True)  # and anything left to redo
    for old in snapshots(project)[KEEP_SNAPSHOTS:]:
        shutil.rmtree(project / ".history" / old["id"], ignore_errors=True)
    return sid


def restore(project, sid):
    """Bring back a snapshot, after saving the current state so the restore can be undone too."""
    src = project / ".history" / sid
    if not (src / "meta.json").exists():
        raise LookupError(sid)
    before = snapshot(project, BEFORE_RESTORE)
    session = read_json(project / "studio.json", {}).get("claude_session")
    keep = {rel for rel in (f.relative_to(src) for f in src.rglob("*") if f.is_file()) if rel.name != "meta.json"
            or len(rel.parts) > 1}
    for rel in list(tracked_files(project)):
        if rel not in keep:
            (project / rel).unlink()
    for rel in keep:
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, project / rel)
    if session:  # keep talking to the same Claude conversation
        st = read_json(project / "studio.json", {})
        st["claude_session"] = session
        write_json(project / "studio.json", st)
    (project / ".history" / "pointer").write_text(sid, encoding="utf-8")
    # restored files keep their old times; touch the script so the page reloads
    os.utime(project / "script.json")
    return before


def undo(project):
    """Step back one snapshot: from the last restore if this is a walk back, else to the newest
    snapshot that differs from what is on disk now."""
    snaps = [x for x in snapshots(project) if x["label"] != BEFORE_RESTORE]
    pointer = project / ".history" / "pointer"
    current = content_hash(project)
    start = pointer.read_text(encoding="utf-8") if pointer.exists() else None
    for x in snaps:
        if start and x["id"] >= start:
            continue
        if x["hash"] != current:
            before = restore(project, x["id"])
            if before:  # what undo left, so redo can bring it back
                stack = read_json(project / ".history" / "redo.json", [])
                write_json(project / ".history" / "redo.json", stack + [before])
            return x
    return None


def redo(project):
    """Bring back what the last undo left (undo, undo, redo, redo walks back and forth). Any new
    change empties the redo list."""
    path = project / ".history" / "redo.json"
    stack = read_json(path, [])
    while stack:
        sid = stack.pop()
        if (project / ".history" / sid / "meta.json").exists():
            pointer = project / ".history" / "pointer"
            restore(project, sid)
            # undo after a redo steps back from here
            pointer.write_text(sid, encoding="utf-8")
            write_json(path, stack)
            return read_json(project / ".history" / sid / "meta.json")
    path.unlink(missing_ok=True)
    return None
