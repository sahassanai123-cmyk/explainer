"""Clip folders by type, the video library, and deleting a clip.

    python library.py --migrate        move every clip still at <output_dir>/<slug> into its type
                                       folder and link every finished video into the library

The layout (engine/common.py): <output_dir>/<type>/<slug>/ holds a clip's working files;
<output_dir>/videos/<type>/<file>.mp4 holds its finished videos. A library video is a hard link
to the project's own file: the same bytes under two names, so it takes no extra space, and
deleting the project leaves the library's name (and the video) in place."""
import json
import os
import shutil
import sys
from pathlib import Path

from core import lock, projects_root, read_json, write_json
from common import STYLES_DIRS, VIDEOS_DIR, find_project, project_dirs, remember_clip, style_dir


def finished_videos(project):
    """The project's exported videos (name.mp4, name-WxH.mp4), drafts left out."""
    return [f for f in sorted(Path(project).glob("*.mp4")) if not f.stem.endswith("-draft")]


def library_dir(style):
    return projects_root() / VIDEOS_DIR / style_dir(style)


def sync_videos(project):
    """Link each finished video of the project into the library (again when an export replaced
    the file). Returns the library files, as paths. studio.json "library" remembers which library
    names are this project's, so two clips with the same file name never take each other's."""
    project = Path(project)
    script = read_json(project / "script.json", {})
    folder = library_dir(script.get("style"))
    st = read_json(project / "studio.json", {})
    mine = dict(st.get("library") or {})
    out, changed = [], False
    for f in finished_videos(project):
        target = folder / mine.get(f.name, f.name)
        if target.exists() and not os.path.samefile(target, f) and mine.get(f.name) != target.name:
            target = folder / f"{project.name}-{f.name}"  # that name belongs to another clip
        try:
            if not (target.exists() and os.path.samefile(target, f)):
                folder.mkdir(parents=True, exist_ok=True)
                target.unlink(missing_ok=True)
                os.link(f, target)
        except OSError as e:
            print(f"library: {f.name}: {e}", file=sys.stderr)
            continue
        if mine.get(f.name) != target.name:
            mine[f.name], changed = target.name, True
        out.append(target)
    if changed:
        st = read_json(project / "studio.json", {})
        st["library"] = mine
        write_json(project / "studio.json", st)
    return out


def file_project(slug):
    """Move a clip still at <output_dir>/<slug> into its type folder. Returns the folder it is in."""
    from projects import PREPARED
    project = find_project(projects_root(), slug)
    if not project or project.parent != projects_root():
        return project
    style = read_json(project / "script.json", {}).get("style")
    dest = projects_root() / style_dir(style) / project.name
    if dest.exists():
        return project
    with lock(slug):
        dest.parent.mkdir(parents=True, exist_ok=True)
        project.rename(dest)  # same drive: a rename, nothing is copied
    PREPARED.pop(slug, None)  # its paths moved
    return dest


def delete_project(slug):
    """Delete a clip's folder for good. Its finished videos stay in the library (linked first).
    Returns the library files kept."""
    from projects import PREPARED
    project = find_project(projects_root(), slug)
    if not project:
        raise LookupError(slug)
    kept = sync_videos(project)
    if len(kept) < len(finished_videos(project)):
        raise RuntimeError("เก็บวิดีโอเข้าคลังไม่ได้ครบ จึงยังไม่ลบ (ดูบันทึกของเซิร์ฟเวอร์)")
    remember_clip(projects_root(), project)  # a new clip must still know this story was done
    with lock(slug):
        shutil.rmtree(project)
    PREPARED.pop(slug, None)
    return [str(k) for k in kept]


def migrate():
    """Every clip into its type folder, every finished video into the library."""
    moved, failed, linked = [], [], 0
    for project in project_dirs(projects_root()):
        if project.parent == projects_root():
            try:
                project = file_project(project.name)
                moved.append(project.name)
            except OSError as e:  # a file in it is open somewhere: it stays where it is, still found
                failed.append(f"{project.name}: {e}")
        linked += len(sync_videos(project))
    return {"moved": moved, "failed": failed, "videos": linked}


if __name__ == "__main__":
    if "--migrate" in sys.argv:
        print(json.dumps(migrate(), ensure_ascii=False, indent=1))
