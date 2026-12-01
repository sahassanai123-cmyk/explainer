"""Keep a project's script.txt (the readable script the user edits) and
script.json (what the engine reads) in step.

    python script_txt.py <project_dir>               sync (make.py runs this first)
    python script_txt.py <project_dir> --take txt    conflict: script.txt wins
    python script_txt.py <project_dir> --take json   conflict: script.json wins

script.txt holds only what a person edits: each line's spoken text and its
on-screen caption, one block per scene, in order. Blocks can be edited,
reordered, deleted, or added. Scene layouts stay in script.json.

script.json remembers the hashes of both sides at the last sync (`_sync`),
so the direction is known: only the txt changed, it is read into the json;
only the json changed, the txt is rewritten from it; both changed, nothing is
written and the differences are printed (exit 2).
"""
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

from check import scene_cues as layout_cues
from common import load_profile, load_script

SAY, CAP = "พูด:", "จอ:"
NEW = "ใหม่"
HEADER = re.compile(r"^==\s*(\d+|" + NEW + r")\s*==")

GUIDE = """\
# บทคลิป: {name}   (เป้า {target} วิ, ตอนนี้ {chars} ตัวอักษร ≈ {est:.0f} วิ)
#
# แก้ได้แค่บรรทัด "พูด:" กับ "จอ:" ส่วนบรรทัดที่ขึ้นต้นด้วย # เป็นคำอธิบาย แก้ไปก็ไม่มีผล
#   พูด:  สิ่งที่เสียงพากย์อ่าน ภาษาไทยล้วน คำอังกฤษให้เขียนเป็นคำอ่าน (โครม, ทาสก์ แมเนเจอร์)
#   จอ:   คำใหญ่บนจอ สั้นๆ ไม่เกิน 16 ตัว ใส่ [วงเล็บ] คำที่อยากให้เด้ง ได้จุดเดียว
#   "ภาพ" คือไฟล์รูปที่ฉากนั้นใช้ (อยู่ในโฟลเดอร์คลิปนี้) อยากเปลี่ยนรูปไหนบอก Claude
#   "คำที่ภาพรอ" คือคำที่ภาพจะขยับตอนเสียงพูดถึง ถ้าแก้คำพวกนั้น Claude จะปรับฉากให้ตาม
#
# สลับลำดับ: ย้ายทั้งก้อน   ลบฉาก: ลบทั้งก้อน   เพิ่มฉาก: เขียนหัวว่า == ใหม่ == แล้ว Claude จะออกแบบภาพให้
"""


def digest(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def json_digest(lines):
    return digest(json.dumps(lines, ensure_ascii=False, sort_keys=True))


def scene_cues(line):
    """Phrases in say that the visuals wait for, so the user knows what moving them affects."""
    found = [p for _, p in layout_cues(line.get("scene", {})) if p]
    if line.get("accentCue"):
        found.insert(0, line["accentCue"])
    return list(dict.fromkeys(found))


def render(script):
    lines = script.get("lines", [])
    chars = sum(len(l.get("say", "")) for l in lines) + max(0, len(lines) - 1)
    profile = load_profile()
    out = [GUIDE.format(name=script.get("name", ""),
                        target=script.get("duration_sec", profile["duration_sec"]),
                        chars=chars, est=chars / profile["tts"].get("chars_per_sec", 13) + 1.5)]
    for n, line in enumerate(lines, 1):
        s = line.get("scene", {})
        about = " · ".join(str(x) for x in (s.get("type") or "ยังไม่มีฉาก", s.get("label") or line.get("who")) if x)
        out.append(f"== {n} ==   # {about}")
        out.append(f"{SAY} {line.get('say', '')}".rstrip())
        out.append(f"{CAP} {line.get('caption', '')}".rstrip())
        pictures = [s[k] for k in ("src", "svg") if s.get(k)]
        if pictures:
            out.append("# ภาพ: " + " , ".join(pictures))
        cues = scene_cues(line)
        if cues:
            out.append("# คำที่ภาพรอ: " + " / ".join(cues))
        out.append("")
    return "\n".join(out)


def parse(text):
    """Blocks as [(id or None for new, say, caption)], in file order."""
    blocks, cur, field = [], None, None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = HEADER.match(line)
        if m:
            cur = {"id": None if m.group(1) == NEW else int(m.group(1)), "say": "", "caption": ""}
            blocks.append(cur)
            field = None
            continue
        if cur is None:
            raise SystemExit(f"script.txt line {n}: text before the first == n == header")
        for key, name in ((SAY, "say"), (CAP, "caption")):
            if line.startswith(key):
                field = name
                cur[name] = line[len(key):].strip()
                break
        else:
            if field is None:
                raise SystemExit(f"script.txt line {n}: start with \"{SAY}\" or \"{CAP}\"")
            cur[field] = (cur[field] + " " + line).strip()
    return blocks


def apply(script, blocks):
    """New lines list from the txt blocks; returns (lines, list of changes in Thai)."""
    old = script.get("lines", [])
    lines, changes, used = [], [], set()
    for pos, b in enumerate(blocks, 1):
        if b["id"] is None:
            lines.append({"say": b["say"], "caption": b["caption"], "scene": {}})
            changes.append(f"ฉากใหม่ที่ตำแหน่ง {pos}: ยังไม่มีภาพ ต้องออกแบบ scene")
            continue
        if not 1 <= b["id"] <= len(old):
            raise SystemExit(f"script.txt: no scene == {b['id']} == (there are {len(old)}); "
                             f"use == {NEW} == for a new one")
        line = copy.deepcopy(old[b["id"] - 1])
        tag = f"ฉาก {b['id']}" + (f" (ย้ายไปที่ {pos})" if b["id"] != pos else "")
        parts = ["ซ้ำ ใช้ภาพเดียวกันอีกครั้ง"] if b["id"] in used else []
        used.add(b["id"])
        if b["say"] != line.get("say", ""):
            parts.append("พูด เปลี่ยน")
            line["say"] = b["say"]
        if b["caption"] != line.get("caption", ""):
            parts.append("จอ เปลี่ยน")
            line["caption"] = b["caption"]
        if parts or b["id"] != pos:
            changes.append(f"{tag}: " + (", ".join(parts) or "ย้ายลำดับ"))
        lines.append(line)
    for n in range(1, len(old) + 1):
        if n not in used:
            changes.append(f"ฉาก {n}: ถูกลบ")
    return lines, changes


def save(project, script, txt_path):
    text = render(script)
    txt_path.write_text(text, encoding="utf-8")
    script["_sync"] = {"txt": digest(text), "json": json_digest(script["lines"])}
    (Path(project) / "script.json").write_text(
        json.dumps(script, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    project = Path(sys.argv[1])
    take = sys.argv[sys.argv.index("--take") + 1] if "--take" in sys.argv else None
    script = load_script(project)
    txt_path = project / "script.txt"
    synced = script.get("_sync", {})

    if not txt_path.is_file():
        save(project, script, txt_path)
        print(f"script.txt: written from script.json ({txt_path})")
        return

    text = txt_path.read_text(encoding="utf-8")
    json_changed = bool(synced) and synced.get("json") != json_digest(script["lines"])
    # no record yet: the txt counts as edited only if it says something the json does not
    txt_changed = (synced.get("txt") != digest(text)) if synced else text != render(script)
    new_lines, changes = apply(script, parse(text)) if txt_changed else (script["lines"], [])

    if txt_changed and json_changed and new_lines != script["lines"] and take != "txt":
        if take == "json":
            save(project, script, txt_path)
            print("script.txt: rewritten from script.json (its own edits dropped)")
            return
        print("CONFLICT both script.txt and script.json changed since the last sync.")
        print("script.txt differs from script.json at:",
              *(f"  - {c}" for c in changes) or ["  (none)"], sep="\n")
        print("Merge by hand, then run again with --take txt or --take json.")
        sys.exit(2)

    if txt_changed and changes:
        script["lines"] = new_lines
        save(project, script, txt_path)
        print("script.txt -> script.json:", *(f"  - {c}" for c in changes), sep="\n")
    elif json_changed or not synced or render(script) != text:
        save(project, script, txt_path)
        print("script.json -> script.txt: rewritten")
    else:
        print("script.txt: in sync")


if __name__ == "__main__":
    main()
