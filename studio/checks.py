"""Checks the studio runs on the server side: check.py's report per line, and near-miss
spellings of the project's proper names (studio.json "names")."""
import re
from difflib import SequenceMatcher
from pathlib import Path

CHECK_LINE = re.compile(r"^(WARN|ERROR)\s+(?:line (\d+): )?(.*)$")


# check.py speaks English (Claude reads it too); the studio shows the same findings in Thai
THAI = [
    (r"no picture yet: (.+)", r"ยังไม่มีภาพ: \1 (ลากไฟล์มาวางที่ฉากนี้ หรือสั่ง Claude หาใหม่)"),
    (r"(\S+) is missing or not a readable picture", r"ไฟล์ \1 หายหรือเปิดไม่ได้"),
    (r"(\S+) has no source in media/sources.json", r"ไฟล์ \1 ไม่มีบันทึกว่ามาจากไหน"),
    (r"(name|role|label|by) is (\d+) characters; keep it to (\d+)", r"\1 ยาว \2 ตัวอักษร ให้ไม่เกิน \3"),
    (r"quote text is (\d+) characters; keep it to (\d+)", r"คำพูดยาว \1 ตัวอักษร ให้ไม่เกิน \2"),
    (r"table cell is (\d+) characters; keep it to (\d+)", r"ช่องตารางยาว \1 ตัวอักษร ให้ไม่เกิน \2"),
    (r"around label is (\d+) characters; keep it to (\d+)", r"ป้ายรอบภาพยาว \1 ตัวอักษร ให้ไม่เกิน \2"),
    (r"same picture as the line before; show something new", "ใช้ภาพเดียวกับฉากก่อนหน้า ควรเปลี่ยนภาพ"),
    (r"one still picture for about (\d+)s; split the line or add a picture", r"ภาพนิ่งภาพเดียวค้างราว \1 วินาที ควรแยกประโยคหรือเพิ่มภาพ"),
    (r"only (\d+) kinds of scene; mix in quotes, numbers, people and tables", r"มีฉากแค่ \1 แบบ ควรสลับคำพูด ตัวเลข คน และตาราง"),
    (r"about (\d+)s: longer than (\d+)s; cut lines \(about (\d+) spoken characters at most\)", r"ยาวราว \1 วินาที เกิน \2 วินาที ตัดบทให้เหลือไม่เกินราว \3 ตัวอักษร"),
    (r'cue "(.+)" is not in say', r'คำจังหวะ "\1" ไม่มีอยู่ในบทพูด'),
    (r"needs say", "ต้องมีบทพูด"),
    (r"(\S+) is only (\d+)x(\d+); it will look blurry, find a bigger one",
     r"ไฟล์ \1 เล็กแค่ \2x\3 จะดูแตก ควรหาไฟล์ใหญ่กว่านี้"),
    (r"mix is (\d+)% clips, (\d+)% photos, (\d+)% graphics, (\d+)% drawings; aim for .*",
     r"สัดส่วนฉากตอนนี้ คลิป \1% รูป \2% กราฟิก \3% ภาพวาด \4% ควรเป็นคลิปราว 40% รูป 40% กราฟิก 10% ภาพวาด 10%"),
    (r'(\S+) is (\d+)s but the scene shows about (\d+)s from its start; set "moment".*',
     r'คลิป  ยาว  วิ แต่ฉากนี้เล่นแค่ราว  วิแรก ช่วงสำคัญท้ายคลิปจะหลุด ให้ตั้ง "moment" (วินาทีที่เกิดจังหวะสำคัญ)'),
    (r"about (\d+)s of clips on screen; keep it under (\d+)s \(rights holders block Shorts with more\): shorten clip lines \(lines (.+) are over (\d+)s\) or show photos instead",
     r"คลิปบอลบนจอรวมราว  วิ เกิน  วิ (เจ้าของลิขสิทธิ์จะบล็อก Shorts ทั้งโลก) ให้ย่อประโยคที่ใช้คลิปให้สั้น (ฉาก  ยาวเกิน  วิ) หรือเปลี่ยนเป็นรูป"),
    (r"estimated length (\d+)s vs target (\d+)s", r"ความยาวประมาณ \1 วินาที เป้าหมาย \2 วินาที"),
    (r"needs both say and caption", "ต้องมีทั้งบทพูดและคำบนจอ"),
    (r'say has English "(.+)"; write it as "(.+)"', r'บทพูดมีคำอังกฤษ "\1" ให้เขียนเป็น "\2" เสียงพากย์จะได้อ่านถูก'),
    (r'say has English "(.+)"; write how it sounds in Thai', r'บทพูดมีคำอังกฤษ "\1" ให้เขียนเป็นคำอ่านภาษาไทย'),
    (r"caption has (\d+) \[accent\] parts; use at most one", r"คำบนจอมีจุดเน้น [ ] \1 จุด ใช้ได้จุดเดียว"),
    (r'accent cue "(.+)" is not in say; set accentCue to a phrase from say',
     r'คำเน้น "\1" ไม่มีในบทพูดแล้ว ภาพจะเน้นไม่ตรงจังหวะ ให้ Claude ปรับ'),
    (r"caption is (\d+) characters; keep it under (\d+) so it stays big",
     r"คำบนจอยาว \1 ตัว ควรไม่เกิน \2 ตัว ไม่งั้นตัวหนังสือจะถูกย่อจนเล็ก"),
    (r"unknown scene type (.+?); use one of .*", r"ไม่รู้จักชนิดฉาก \1"),
    (r'(\w+) scene needs "(\w+)"', r'ฉากแบบ \1 ต้องมีช่อง "\2"'),
    (r"drawing (.+) not found in the project folder", r"ไม่พบไฟล์ภาพวาด \1 ในโฟลเดอร์คลิป"),
    (r"image (.+) not found in the project folder", r"ไม่พบไฟล์รูป \1 ในโฟลเดอร์คลิป"),
    (r"actor drawing (.+) not found in the project folder", r"ไม่พบไฟล์ตัวละคร \1 ในโฟลเดอร์คลิป"),
    (r"background (.+) not found in the project folder", r"ไม่พบไฟล์ฉากหลัง \1 ในโฟลเดอร์คลิป"),
    (r"video (\w+) must be a number.*", r"ค่า \1 ของวิดีโอต้องเป็นตัวเลขวินาที"),
    (r"image focus needs .*", "ค่าจุดซูมรูป (focus) ไม่ถูกต้อง"),
    (r"unknown icon (.+?); use one of .*", r"ไม่รู้จักไอคอน \1"),
    (r'\S+ \S+ cue "(.*)" is not in say', r'คำที่ภาพรอ "\1" ไม่มีในบทพูดแล้ว ภาพจะไม่รู้จังหวะ ให้ Claude ปรับฉาก'),
    (r"who (.+) is not in the script's cast", r"ผู้พูด \1 ไม่อยู่ในรายชื่อตัวละคร"),
    (r"action (.+) for (.+), who is not in this shot", r"ท่าทาง \1 ของ \2 ซึ่งไม่อยู่ในช็อตนี้"),
    (r"same scene type as the line before \((\w+)\); vary the layout",
     r"ฉากแบบเดียวกับฉากก่อนหน้า (\1) ควรสลับรูปแบบให้ไม่ซ้ำ"),
    (r"estimated length (\d+)s vs target (\d+)s; aim for about (\d+) spoken characters \(now (\d+)\)",
     r"ความยาวประมาณ \1 วิ แต่เป้า \2 วิ บทพูดควรมีราว \3 ตัวอักษร (ตอนนี้ \4)"),
    (r"script has no lines", "บทยังไม่มีฉากเลย"),
    (r'(say|caption) has "(.+)", a spelling the user corrected to "(.+)"',
     r'"\2" เป็นคำที่เคยแก้แล้วว่าผิด ให้ใช้ "\3"'),
]


def thai(text):
    for pattern, repl in THAI:
        if re.fullmatch(pattern, text):
            return re.sub(pattern, repl, text)
    return text


def parse_check(out):
    """check.py output -> [{level, line (1-based or None), text}]."""
    found = []
    for raw in out.splitlines():
        m = CHECK_LINE.match(raw.strip())
        if m:
            found.append({"level": "error" if m.group(1) == "ERROR" else "warn",
                          "line": int(m.group(2)) if m.group(2) else None, "text": thai(m.group(3))})
    return found


def svg_texts(project, scene):
    """Words drawn inside the scene's SVG files (their <text> elements)."""
    files = []

    def walk(o):
        if isinstance(o, dict):
            for k in ("svg", "bg"):
                if isinstance(o.get(k), str):
                    files.append(o[k])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(scene)
    out = []
    for f in files:
        try:
            svg = (Path(project) / f).read_text(encoding="utf-8")
        except OSError:
            continue
        out += [re.sub(r"<[^>]+>", "", t).strip() for t in re.findall(r"<text[^>]*>(.*?)</text>", svg, re.S)]
    return " ".join(t for t in out if t)


# marks and vowels that belong to the consonant before them, and vowels written before theirs
FOLLOWS = set("ะัาำิีึืุู็่้๊๋์ํ")
LEADS = set("เแโใไ")


def latin(ch):
    return ch.isascii() and ch.isalnum()


def cuts_syllable(text, a, b):
    """True when text[a:b] starts or ends inside a Thai syllable."""
    return (text[a] in FOLLOWS or (a > 0 and text[a - 1] in LEADS)
            or (b < len(text) and text[b] in FOLLOWS) or text[b - 1] in LEADS)


def exact_spans(text, name):
    """Where name is already spelled right in text (case ignored)."""
    low, target, out = text.lower(), name.lower(), []
    j = low.find(target) if target else -1
    while j >= 0:
        out.append((j, j + len(target)))
        j = low.find(target, j + 1)
    return out


def near_misses(text, name, protected=()):
    """Spots in text that look like name but are spelled differently."""
    return [text[i:i + L].strip() for i, L in near_miss_spans(text, name, protected)]


def near_miss_spans(text, name, protected=()):
    """(start, length) of each spot in text that looks like name but is spelled differently.
    protected: more (start, end) spans to leave alone, such as other names spelled right."""
    hits, n = [], len(name)
    # short names ("เคน") look like everyday words ("คน"); only longer names are worth checking
    if n < 5:
        return hits
    low, target = text.lower(), name.lower()
    # where the name is already spelled right; a window touching one is part of it, not a misspelling
    exact = exact_spans(text, name) + list(protected)
    for L in ((n,) if n < 7 else range(n - 2, n + 3)):
        for i in range(0, len(low) - L + 1):
            cand = low[i:i + L]
            if any(i < b and i + L > a for a, b in exact):
                continue
            # a window that cuts a Thai syllable is part of other words ("จากเกา|ะ" is not "จาเมกา")
            if cuts_syllable(low, i, i + L):
                continue
            # nor one that cuts a Latin word ("Bon Jov|y")
            if (i > 0 and latin(low[i - 1]) and latin(low[i])) or (i + L < len(low) and latin(low[i + L - 1]) and latin(low[i + L])):
                continue
            if cand[0] != target[0] and cand[-1] != target[-1]:
                continue
            r = SequenceMatcher(None, cand, target).ratio()
            if r >= 0.8:
                hits.append((i, L, r))
    # overlapping windows are one spot: report the window closest to the name
    groups = []
    for i, L, r in sorted(hits):
        if groups and i < groups[-1]["end"]:
            g = groups[-1]
            g["end"] = max(g["end"], i + L)
            if r > g["best"][2]:
                g["best"] = (i, L, r)
        else:
            groups.append({"end": i + L, "best": (i, L, r)})
    out = []
    for i, L, _ in (g["best"] for g in groups):
        # the window may carry a space at either end; the spot is the word inside it
        while L and text[i].isspace():
            i, L = i + 1, L - 1
        while L and text[i + L - 1].isspace():
            L -= 1
        if L:
            out.append((i, L))
    return out


def fix_names(text, names):
    """text with near-misses of names replaced by the right spelling, and what changed.
    Longer names go first, and a spot that is another listed name spelled right is never
    touched ("Bongiovi" stays when both it and "Bon Jovi" are listed)."""
    changes = []
    for name in sorted({n for n in names if n}, key=len, reverse=True):
        # every other listed name spelled right is left alone, even one inside this name
        # ("กลายเป็น บอน โจวี่" is not "จอน บอน โจวี่" misspelled); only very short ones
        # ("จอน") are too common to count, as near_miss_spans skips them too
        protected = [sp for other in names if other and other != name and len(other) >= 5
                     for sp in exact_spans(text, other)]
        for i, L in sorted(near_miss_spans(text, name, protected), reverse=True):
            changes.append((text[i:i + L], name))
            text = text[:i] + name + text[i + L:]
    return text, changes


def names(project, script, studio):
    found = []
    for n, line in enumerate(script.get("lines", []), 1):
        parts = {"พูด": line.get("say", ""), "จอ": line.get("caption", ""),
                 "ภาพ": svg_texts(project, line.get("scene", {}))}
        seen = set()
        listed = [x for x in studio.get("names", []) if x]
        for name in listed:
            for where, text in parts.items():
                protected = [sp for other in listed if other != name and len(other) >= 5
                             for sp in exact_spans(text, other)]
                for bad in near_misses(text, name, protected):
                    if (where, bad, name) in seen:
                        continue
                    seen.add((where, bad, name))
                    found.append({"level": "warn", "line": n,
                                  "text": f"{where}: \"{bad}\" ใกล้กับชื่อ \"{name}\" สะกดถูกไหม"})
    return found
