"""python -m pytest engine/tests/test_check_docu.py: check.py rules for documentary projects."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

ENGINE = Path(__file__).resolve().parents[1]


def project(tmp_path, lines, sources=True, **extra):
    (tmp_path / "media").mkdir(exist_ok=True)
    for name in ("a.jpg", "b.jpg"):
        Image.new("RGB", (800, 600), (80, 90, 100)).save(tmp_path / "media" / name)
    if sources:
        (tmp_path / "media" / "sources.json").write_text(json.dumps(
            {"media/a.jpg": {"url": "https://x/a.jpg"}, "media/b.jpg": {"url": "https://x/b.jpg"}}), encoding="utf-8")
    script = {"name": "t", "style": "documentary", "formats": [{"width": 1080, "height": 1920}, {"width": 1920, "height": 1080}],
              "lines": lines, **extra}
    (tmp_path / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, "check.py", str(tmp_path)], cwd=ENGINE, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return r.returncode, r.stdout


def good():
    return [
        {"say": "นี่คือเรื่องของทีมที่ยิ่งใหญ่", "scene": {"type": "photo", "media": "media/a.jpg"}},
        {"say": "ชายคนนี้คือเดวิด มอยส์", "scene": {"type": "quote", "text": "ผมไม่ได้มาเพื่อเป็นที่สอง", "by": "มอยส์", "media": "media/b.jpg"}},
        {"say": "ทีมจ่ายไปสามสิบล้าน", "scene": {"type": "number", "value": "30", "label": "ล้านยูโร", "cue": "สามสิบล้าน"}},
        {"say": "ตารางคะแนนจบฤดูกาล", "scene": {"type": "table", "rows": [["แมนยู", "64"]]}},
        {"say": "แล้วทุกอย่างก็เปลี่ยนไป", "scene": {"type": "chapter", "label": "บทที่ 2", "title": "ยุคใหม่"}},
    ]


def test_clean_project_passes(tmp_path):
    code, out = project(tmp_path, good())
    assert code == 0, out


def test_missing_picture_is_error(tmp_path):
    lines = good()
    lines[0]["scene"] = {"type": "photo", "media": None, "missing": "รูปเดวิด มอยส์ ปี 2013"}
    code, out = project(tmp_path, lines)
    assert code == 1 and "line 1: no picture yet: รูปเดวิด มอยส์ ปี 2013" in out


def test_missing_file_is_error(tmp_path):
    lines = good()
    lines[0]["scene"]["media"] = "media/gone.jpg"
    code, out = project(tmp_path, lines)
    assert code == 1 and "line 1: media/gone.jpg is missing or not a readable picture" in out


def test_corrupt_file_is_error(tmp_path):
    lines = good()
    code, _ = project(tmp_path, lines)
    (tmp_path / "media" / "a.jpg").write_bytes(b"<html>nope</html>")
    r = subprocess.run([sys.executable, "check.py", str(tmp_path)], cwd=ENGINE, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 1 and "media/a.jpg is missing or not a readable picture" in r.stdout


def test_unrecorded_source_is_error(tmp_path):
    code, out = project(tmp_path, good(), sources=False)
    assert code == 1 and "line 1: media/a.jpg has no source in media/sources.json" in out


@pytest.mark.parametrize("field,value,limit", [("label", "ก" * 29, 28)])
def test_photo_label_limit(tmp_path, field, value, limit):
    lines = good()
    lines[0]["scene"][field] = value
    code, out = project(tmp_path, lines)
    assert code == 1 and f"line 1: label is {len(value)} characters; keep it to {limit}" in out


def test_text_limits(tmp_path):
    lines = good()
    lines[1]["scene"]["text"] = "ก" * 61
    lines[3]["scene"]["rows"] = [["ก" * 17, "64"]]
    code, out = project(tmp_path, lines)
    assert "line 2: quote text is 61 characters; keep it to 60" in out
    assert "line 4: table cell is 17 characters; keep it to 16" in out
    assert code == 1


def test_person_name_and_role_limits(tmp_path):
    lines = good()
    lines[0]["scene"] = {"type": "person", "media": "media/a.jpg", "name": "ก" * 25, "role": "ข" * 33}
    code, out = project(tmp_path, lines)
    assert "line 1: name is 25 characters; keep it to 24" in out and "line 1: role is 33 characters; keep it to 32" in out


def test_too_long_is_error(tmp_path):
    lines = [{"say": "ก" * 300, "scene": {"type": "photo", "media": "media/a.jpg"}} for _ in range(9)]
    code, out = project(tmp_path, lines)
    assert code == 1 and "longer than 180s" in out


def test_unknown_type_and_english_say(tmp_path):
    lines = good()
    lines[0]["scene"]["type"] = "hero"
    lines[1]["say"] = "ชายคนนี้คือ David Moyes"
    code, out = project(tmp_path, lines)
    assert "line 1: unknown scene type 'hero'" in out
    assert "line 2: say has English \"David Moyes\"" in out


def test_cue_must_be_in_say(tmp_path):
    lines = good()
    lines[2]["scene"]["cue"] = "ห้าสิบล้าน"
    code, out = project(tmp_path, lines)
    assert code == 1 and "line 3: cue \"ห้าสิบล้าน\" is not in say" in out


def test_warnings(tmp_path):
    lines = good()
    lines[1]["scene"] = {"type": "photo", "media": "media/a.jpg"}
    lines[3]["say"] = "ก" * 140
    lines[3]["scene"] = {"type": "photo", "media": "media/b.jpg"}
    code, out = project(tmp_path, lines)
    assert "WARN  line 2: same picture as the line before" in out
    assert "WARN  line 4: one still picture for about" in out


def clip_file(tmp_path, name="c.mp4"):
    (tmp_path / "media").mkdir(exist_ok=True)
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30", "-t", "1",
                           str(tmp_path / "media" / name)])
    return f"media/{name}"


def test_clip_backdrop_allowed_on_number(tmp_path):
    c = clip_file(tmp_path)
    lines = good()
    lines[2]["scene"]["media"] = c
    src = tmp_path / "media" / "sources.json"
    code, out = project(tmp_path, lines)
    data = json.loads(src.read_text(encoding="utf-8")); data[c] = {"url": "t"}; src.write_text(json.dumps(data), encoding="utf-8")
    r = subprocess.run([sys.executable, "check.py", str(tmp_path)], cwd=ENGINE, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert "is a clip; use" not in r.stdout, r.stdout


def test_mix_warns_when_few_clips(tmp_path):
    lines = [{"say": "ทดสอบภาพนิ่งล้วน", "scene": {"type": "photo", "media": "media/a.jpg"}} for _ in range(8)]
    code, out = project(tmp_path, lines)
    assert ("WARN  mix is 0% clips, 100% photos, 0% graphics, 0% drawings; "
            "aim for about 40% clips, 40% photos, 10% graphics, 10% drawings") in out


def test_too_much_clip_footage_warns(tmp_path):
    lines = good()
    clip = "media/c.mp4"
    (tmp_path / "media").mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=green:s=320x180:d=2", str(tmp_path / clip)], check=True)
    long_say = "ประตูนี้มาจากลูกเตะมุมที่ถูกโขกเข้าไปอย่างสวยงามในนาทีที่สิบเจ็ดของเกม" * 2
    lines += [{"say": long_say, "scene": {"type": "clip", "media": clip}} for _ in range(3)]
    code, out = project(tmp_path, lines)
    assert "of clips on screen; keep it under 12s" in out
    assert "lines 6, 7, 8 are over 4s" in out
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio"))
    import checks
    found = checks.parse_check(next(l for l in out.splitlines() if "of clips on screen" in l))
    assert "บล็อก Shorts" in found[0]["text"], found


def test_drawing_scene_needs_its_svg(tmp_path):
    lines = good()
    lines[0]["scene"] = {"type": "drawing", "svg": "art/plan.svg", "title": "แผนการเล่น"}
    code, out = project(tmp_path, lines)
    assert "drawing art/plan.svg not found" in out
    (tmp_path / "art").mkdir()
    (tmp_path / "art" / "plan.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>', encoding="utf-8")
    code, out = project(tmp_path, lines)
    assert "not found" not in out and "unknown scene type" not in out


def test_low_resolution_warns(tmp_path):
    lines = good()
    Image.new("RGBA", (190, 466), (0, 0, 0, 0)).save(tmp_path / "small-cut.png") if False else None
    (tmp_path / "media").mkdir(exist_ok=True)
    Image.new("RGBA", (190, 466), (9, 9, 9, 255)).save(tmp_path / "media" / "small-cut.png")
    lines[0]["scene"] = {"type": "person", "media": "media/small-cut.png", "name": "เนย์มาร์"}
    code, out = project(tmp_path, lines)
    src = tmp_path / "media" / "sources.json"
    data = json.loads(src.read_text(encoding="utf-8")); data["media/small-cut.png"] = {"url": "t"}; src.write_text(json.dumps(data), encoding="utf-8")
    r = subprocess.run([sys.executable, "check.py", str(tmp_path)], cwd=ENGINE, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert "WARN  line 1: media/small-cut.png is only 190x466; it will look blurry, find a bigger one" in r.stdout, r.stdout
