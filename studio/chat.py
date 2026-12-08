"""The chat: one Claude Code run per message, about a clip or to start a new one."""
import re
import subprocess
import threading
from pathlib import Path

from core import (
    ENGINE, FLAGS, project_dir, projects_root, read_json, read_json_text, SKILL, STUDIO, write_json,
)
from history import snapshot
from jobs import Job
from settings import claude_exe
from common import load_profile, project_dirs, STYLES_DIRS, VIDEOS_DIR
from library import file_project


def system_prompt(project):
    return (STUDIO / "claude_prompt.md").read_text(encoding="utf-8").format(
        project=project, skill=SKILL, engine=ENGINE, studio=STUDIO, root=projects_root())


def start_chat(slug, text, topic=None, resume=None, finish=True):
    """A message to Claude about one clip, or (no slug) a new clip about `topic`: the topic the user
    typed is kept in the new project's studio.json, where the start page shows it as the clip's name.
    resume: the session of a new clip that stopped before it had a script.json (a network drop, a
    usage limit), to carry on where it was. finish: a new viral clip also gets its cover and post
    text made in the background (the viral batch makes them itself)."""
    exe = claude_exe()
    if slug:
        project = project_dir(slug)
        snapshot(project, "ก่อนสั่ง Claude: " + re.sub(r"^(\[[^\]]*\]\s*)+", "", text)[:50])
        cwd, studio = project, read_json(project / "studio.json", {})
        session = studio.get("claude_session")
    else:
        cwd, studio, session = projects_root(), None, resume
        text = text if resume else ("[สร้างคลิปใหม่] " + text)
        before = {d.name for d in projects_root().iterdir() if d.is_dir()} | {d.name for d in project_dirs(projects_root())}
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits",
           "--allowedTools", "Read,Edit,Write,Glob,Grep,WebSearch,WebFetch,"
                             "Bash(python:*),Bash(node:*),Bash(ffmpeg:*),Bash(ffprobe:*),Bash(npm i:*)",
           "--add-dir", str(SKILL), str(projects_root()),
           "--append-system-prompt", system_prompt(cwd if slug else "(ยังไม่มี ให้สร้างใหม่)")]
    if session:
        cmd += ["--resume", session]
    model = load_profile().get("claude_model")
    if model:
        cmd += ["--model", model]
    job = Job("chat", slug)

    def work():
        p = job.proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, creationflags=FLAGS)
        p.stdin.write(text.encode("utf-8"))
        p.stdin.close()
        sid = None
        for raw in p.stdout:
            ev = read_json_text(raw.decode("utf-8", "replace"))
            if not ev:
                continue
            sid = ev.get("session_id") or sid
            if ev.get("type") == "assistant":
                for c in ev["message"].get("content", []):
                    if c.get("type") == "text" and c["text"].strip():
                        job.add("text", c["text"])
                    elif c.get("type") == "tool_use":
                        job.add("tool", tool_summary(c["name"], c.get("input", {})))
            elif ev.get("type") == "result":
                job.ok = not ev.get("is_error")
                if ev.get("is_error"):
                    job.add("error", ev.get("result") or "Claude ทำงานไม่สำเร็จ")
                m = re.search(r"PROJECT:\s*([\w.-]+)", ev.get("result") or "")
                job.result = {"project": m.group(1)} if m else None
        err = p.stderr.read().decode("utf-8", "replace").strip()
        if job.stopped:
            job.add("error", "หยุดแล้ว ถ้า Claude แก้ค้างไว้ครึ่งทาง กดย้อนกลับได้")
            job.ok = False
        elif p.wait() and not job.log:
            job.add("error", err[-600:] or "Claude ทำงานไม่สำเร็จ")
            job.ok = False
        if slug and sid:
            proj = project_dir(slug)
            st = read_json(proj / "studio.json", {})
            st["claude_session"] = sid
            write_json(proj / "studio.json", st)
        elif not slug:
            # the new project: the one Claude named, else (it stopped early, say at a usage limit)
            # the one folder it made, so the topic sticks and a later chat there resumes the session
            made = [d.name for d in [*projects_root().iterdir(), *project_dirs(projects_root())]
                    if d.is_dir() and d.name not in before and d.name not in STYLES_DIRS and d.name != VIDEOS_DIR]
            for name in set(made):  # a clip Claude made at the top level goes into its type folder
                try:
                    file_project(name)
                except OSError as e:
                    print(f"file_project {name}: {e}")
            name = job.result["project"] if job.result else made[0] if len(made) == 1 else None
            try:
                proj = project_dir(name) if name else None
            except LookupError:
                proj = None
            if not proj and not job.result and sid:
                # stopped before script.json was written: no project yet, but the session can go on
                job.result = {"resume": sid, "folder": made[0] if len(made) == 1 else None}
            if proj:
                if not job.result:
                    job.result = {"partial": proj.name}  # the start page offers to carry on there
                st = read_json(proj / "studio.json", {})
                if sid:
                    st["claude_session"] = sid
                if topic and not st.get("topic"):
                    st["topic"] = topic.strip()[:200]
                write_json(proj / "studio.json", st)
                if finish and job.result.get("project") and read_json(proj / "script.json", {}).get("style") == "viral":
                    from viral_batch import finish_later
                    finish_later(proj.name)
        job.done = True

    threading.Thread(target=work, daemon=True).start()
    return job


def tool_summary(name, inp):
    if name in ("Read", "Edit", "Write"):
        return f"{name} {Path(inp.get('file_path', '')).name}"
    if name == "Bash":
        return "$ " + inp.get("command", "")[:90]
    if name in ("WebSearch", "WebFetch"):
        return f"{name} {inp.get('query') or inp.get('url', '')}"[:110]
    return name
