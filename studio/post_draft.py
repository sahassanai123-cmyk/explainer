"""Draft a video's post text (YouTube title, description, tags; Facebook caption) with Claude.

    python post_draft.py <project_dir>   -> studio.json "post_draft", and the draft as JSON on stdout

Claude reads the spoken script and the checked facts only; it writes no files and uses no tools.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402  (claude_exe, the projects' helpers)
from common import load_profile  # noqa: E402

# Post text is a small job: a mid-priced model is enough (profile "post_model" overrides;
# "" uses the account's default model)
POST_MODEL = "sonnet"
# emoji and other pictographs, which a YouTube title must not carry
EMOJI = re.compile("[🀀-🫿☀-➿⬀-⯿️‍]")


def clean_title(t):
    """One line, no emoji, at most 100 characters (YouTube's limit)."""
    t = EMOJI.sub("", str(t or ""))
    t = re.sub(r"#\S+", "", t)
    return re.sub(r"\s+", " ", t).strip()[:100]

PROMPT = """เขียนข้อความโพสต์คลิปภาษาไทยจากบทพากย์ด้านล่าง ตอบเป็น JSON อย่างเดียว ไม่มีข้อความอื่น:
{{"title": "...", "description": "...", "tags": ["..."], "fb_caption": "..."}}

- title: ชื่อคลิป YouTube บรรทัดเดียว ไม่เกิน 60 ตัวอักษร ห้ามมีอีโมจิ ห้ามมีแฮชแท็ก
  - เอาข้อมูลสำคัญที่สุดของเรื่องมาเล่าตรงๆ ว่าใคร ทำอะไร กับใคร อ่านแล้วรู้เลยว่าคลิปนี้เกี่ยวกับอะไร
  - ตัวอย่างโครง (ห้ามลอกเนื้อหา): ชายคนนี้ช่วยหมาจากจิงโจ้ / Eminem แร็ปเปอร์คนแรกที่ได้ออสการ์
  - ห้ามหลอก ห้ามเกินจริงจากในบท ไม่ต้องมีคำว่า "คลิป" หรือ "ดูจนจบ"
- description: คำอธิบาย YouTube 2-4 ย่อหน้าสั้นๆ เล่าว่าคลิปนี้เกี่ยวกับอะไร ชวนดูจนจบ ปิดด้วยบรรทัดแฮชแท็ก 3-5 อัน{channel_line}
- tags: แท็ก YouTube 8-15 คำ (ไทยและอังกฤษ) ไม่ต้องมี #
- fb_caption: แคปชัน Facebook/Reels ไม่เกิน 400 ตัวอักษร (ไม่นับแฮชแท็ก)
  - ขึ้นต้นด้วยชื่อตัวเอกของคลิป (ศิลปิน นักกีฬา ทีม หรือบุคคล) ในเครื่องหมายคำพูด "..." สะกดตามชื่อที่คนรู้จัก เช่น "The Notorious B.I.G." หรือ "Eminem"
  - ต่อด้วย 1-3 ประโยค หยิบข้อเท็จจริงที่แปลกหรือเด่นที่สุดในบทมาเรียงให้คนสงสัย แล้วปิดด้วยคำถามที่คลิปเฉลย
  - ขึ้นบรรทัดใหม่ แล้วตามด้วยแฮชแท็ก 3-5 อัน
  - ตัวอย่างรูปแบบ (ดูแค่โครง ห้ามลอกเนื้อหา):
    "The Notorious B.I.G." อัลบั้มแรกชื่อ 'พร้อมจะตาย' อัลบั้มที่สองชื่อ 'ชีวิตหลังความตาย' แล้วมันวางแผงแค่ 16 วันหลังเขาถูกยิงตาย บังเอิญจริงเหรอ?
    "Eminem" แร็ปเปอร์คนแรกที่ได้ออสการ์ ทำไมคืนประกาศรางวัลเขาถึงนอนหลับอยู่ที่บ้าน? จากเด็กที่เรียนเกรดเก้าซ้ำสามปี สู่ 15 แกรมมี่ และเพลงที่ติดสถิติกินเนสส์
{viral_rule}- ชื่อเฉพาะทุกชื่อ (คน วง เพลง อัลบั้ม ค่าย แบรนด์ ทีม สถานที่ต่างประเทศ) เขียนเป็นภาษาอังกฤษตามที่คนรู้จัก ทั้งใน title, description และ fb_caption เช่น 50 Cent, Eminem, Dr. Dre, In Da Club, Coca-Cola, Queens
  - บทพากย์ด้านล่างเขียนชื่อเป็นคำอ่านภาษาไทยเพื่อให้เสียงพากย์อ่านถูกเท่านั้น (ฟิฟตี้เซ็นต์ เอ็มมิเน็ม) ห้ามลอกคำอ่านเหล่านั้นมาใส่ในโพสต์ ใช้ชื่ออังกฤษจากรายการชื่อด้านล่างแทน
  - แท็กใส่ได้ทั้งชื่ออังกฤษและคำอ่านไทย (คนค้นทั้งสองแบบ) แต่ชื่ออังกฤษมาก่อน
- ใช้เฉพาะข้อเท็จจริงที่อยู่ในบทหรือในรายการข้อเท็จจริง ห้ามเพิ่มตัวเลขหรือข้อมูลใหม่
- ภาษาไทยที่คนไทยพูดจริง ไม่ใช้สำนวนแบบ AI เช่น "มาดูกัน!" หรือ "บอกเลยว่า"

ช่อง: {channel}
สไตล์คลิป: {style}

บทพากย์:
{script}

ชื่อเฉพาะในคลิป (ชื่อจริงภาษาอังกฤษ และคำอ่านไทยที่ใช้ในบท):
{names}

ข้อเท็จจริงที่เช็กแล้ว:
{facts}
"""


# a viral clip's caption is one short hook line, in the tone of its category
VIRAL_RULE = """- คลิปนี้เป็นคลิปไวรัล หมวด: {category} ให้ fb_caption ใช้กฎนี้แทนกฎข้างบน:
  - บรรทัดแรกสั้นๆ ไม่เกิน 60 ตัวอักษร ได้ใจความ ชวนสงสัยว่าเกิดอะไรขึ้น ไม่เฉลยตอนจบ ปิดด้วยอีโมจิ 1-2 ตัวที่เข้ากับหมวดและเรื่อง
  - น้ำเสียงตามหมวด: สัตว์/ธรรมชาติ ตื่นเต้นทึ่ง, แมว/หมา น่ารักอบอุ่น, ตลก ขำแซว, น้ำใจ ซึ้ง, สถานที่ แปลกน่าไป
  - ตัวอย่างโครง (ห้ามลอกเนื้อหา): เกิดอะไรขึ้น? เมื่อลองเปิดหน้าต่างที่ -60 องศา 🥶🧊
  - ขึ้นบรรทัดใหม่ แล้วแฮชแท็ก 3 อันตามหมวดและเรื่อง
  - title ของ YouTube ไม่ใช้กฎนี้: ใช้กฎ title ข้างบน (บรรทัดเดียว ไม่มีอีโมจิ เล่าข้อมูลสำคัญตรงๆ)
"""


def draft(project):
    project = Path(project)
    script = json.loads((project / "script.json").read_text(encoding="utf-8"))
    studio = json.loads((project / "studio.json").read_text(encoding="utf-8")) if (project / "studio.json").exists() else {}
    style = script.get("style") or "explainer"
    channel = script.get("channel_handle") or script.get("channel_name") or ""
    says = "\n".join(f"{i + 1}. {l['say']}" for i, l in enumerate(script["lines"]))
    facts = "\n".join(f"- {f.get('claim')} ({f.get('source')})" for f in studio.get("facts", []) if isinstance(f, dict)) or "-"
    viral_rule = VIRAL_RULE.format(category=script.get("category") or "-") if style == "viral" else ""
    names = ", ".join(str(n) for n in studio.get("names", []) if n) or "-"
    prompt = PROMPT.format(script=says, facts=facts, names=names, style=style, channel=channel or "-", viral_rule=viral_rule,
                           channel_line=f" และบรรทัดสุดท้ายชวนติดตาม {channel}" if channel else "")
    exe = server.claude_exe()
    if not exe:
        raise SystemExit("ไม่พบ Claude Code")
    model = load_profile().get("post_model", POST_MODEL)
    p = subprocess.run([exe, "-p", "--output-format", "json", "--allowedTools", "", *(["--model", model] if model else [])], input=prompt.encode("utf-8"),
                       capture_output=True, timeout=300, creationflags=server.FLAGS)
    out = json.loads(p.stdout.decode("utf-8", "replace") or "{}")
    text = out.get("result") or ""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise SystemExit("Claude ไม่ได้ตอบเป็นข้อความโพสต์: " + text[:200])
    d = json.loads(m.group(0))
    d = {"title": clean_title(d.get("title")), "description": str(d.get("description", ""))[:5000],
         "tags": [str(t) for t in d.get("tags", [])][:30], "fb_caption": str(d.get("fb_caption", ""))[:2200]}
    studio["post_draft"] = d
    (project / "studio.json").write_text(json.dumps(studio, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(draft(sys.argv[1]), ensure_ascii=False))
