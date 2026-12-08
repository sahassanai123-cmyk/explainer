"""python -m pytest studio/tests/test_library.py: clips in type folders, the video library (hard
links) and deleting a clip while keeping its videos."""
import json
import os
import sys
from pathlib import Path

import pytest

STUDIO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO))
sys.path.insert(0, str(STUDIO.parent / "engine"))
import core  # noqa: E402
import library  # noqa: E402
from common import find_project, project_dirs  # noqa: E402


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "projects_root", lambda: tmp_path)
    monkeypatch.setattr(library, "projects_root", lambda: tmp_path)
    return tmp_path


def clip(folder, style="viral", name=None, video=True):
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(json.dumps({"name": name or folder.name, "style": style, "lines": []}), encoding="utf-8")
    if video:
        (folder / f"{name or folder.name}.mp4").write_bytes(b"video-1")
        (folder / f"{name or folder.name}-draft.mp4").write_bytes(b"draft")
    return folder


def test_clips_are_found_in_both_layouts(root):
    clip(root / "old-one")
    clip(root / "viral" / "new-one")
    (root / "videos" / "viral").mkdir(parents=True)
    assert sorted(d.name for d in project_dirs(root)) == ["new-one", "old-one"]
    assert find_project(root, "new-one") == root / "viral" / "new-one"
    assert find_project(root, "old-one") == root / "old-one"
    assert find_project(root, "../x") is None and find_project(root, "viral") is None
    assert core.project_dir("new-one") == (root / "viral" / "new-one").resolve()


def test_old_clips_move_into_their_type_folder(root):
    clip(root / "talk", style="documentary")
    r = library.migrate()
    assert r["moved"] == ["talk"] and (root / "documentary" / "talk" / "script.json").is_file()
    assert (root / "videos" / "documentary" / "talk.mp4").read_bytes() == b"video-1"
    assert not (root / "videos" / "documentary" / "talk-draft.mp4").exists()


def test_library_video_is_the_same_file_and_follows_a_new_export(root):
    p = clip(root / "viral" / "a")
    [lib] = library.sync_videos(p)
    assert os.path.samefile(lib, p / "a.mp4")  # a hard link: no second copy on disk
    (p / "a.mp4").unlink()
    (p / "a.mp4").write_bytes(b"video-2")  # an export that wrote a new file
    [lib] = library.sync_videos(p)
    assert lib.read_bytes() == b"video-2"


def test_two_clips_with_the_same_file_name_keep_their_own_videos(root):
    a = clip(root / "viral" / "a", name="same")
    b = clip(root / "viral" / "b", name="same")
    (b / "same.mp4").write_bytes(b"other")
    [la] = library.sync_videos(a)
    [lb] = library.sync_videos(b)
    assert la != lb and la.read_bytes() == b"video-1" and lb.read_bytes() == b"other"


def test_delete_keeps_the_video(root):
    p = clip(root / "viral" / "gone")
    kept = library.delete_project("gone")
    assert not p.exists()
    assert [Path(k).read_bytes() for k in kept] == [b"video-1"]
    with pytest.raises(LookupError):
        library.delete_project("gone")


def test_a_deleted_clip_is_still_known(root):
    """Deleting a clip must not let a new clip pick the same story or footage again."""
    from common import made_clips
    p = clip(root / "viral" / "kitten")
    (p / "media").mkdir()
    (p / "media" / "sources.json").write_text(json.dumps({"a.mp4": {"url": "https://www.youtube.com/watch?v=CjB_oVeq8Lo"}}), encoding="utf-8")
    library.delete_project("kitten")
    made = {c["project"]: c for c in made_clips(root)}
    assert made["kitten"]["style"] == "viral"
    assert made["kitten"]["videos"] == ["https://www.youtube.com/watch?v=CjB_oVeq8Lo"]


def test_a_video_in_the_library_names_a_clip_made_before_the_record(root):
    from common import made_clips
    (root / "videos" / "viral").mkdir(parents=True)
    (root / "videos" / "viral" / "old-story.mp4").write_bytes(b"v")
    (root / "videos" / "editorial").mkdir(parents=True)
    (root / "videos" / "editorial" / "tupac-editorial-1080x1920.mp4").write_bytes(b"v")
    clip(root / "viral" / "live")
    made = {c["project"]: c for c in made_clips(root)}
    assert made["old-story"]["only_name"] and made["old-story"]["style"] == "viral"
    assert "tupac-editorial" in made and "live" in made and "live" not in [k for k, v in made.items() if v.get("only_name")]
