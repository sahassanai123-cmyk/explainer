"""Make several viral clips in a row from the start page ("สร้าง 5 คลิป"), each finished with its
cover and its post text, ready for the user to check, voice and export.

Clips are made one after another, not at once: each new clip's Claude looks at the clips already on
disk to pick a story nobody has done yet, so the batch never repeats itself.
"""
import subprocess
import threading
import time

from core import FLAGS, PY, STUDIO, project_dir, read_json
from chat import start_chat
from jobs import Job
from projects import make_cover

DEFAULT_TOPIC = "เลือกเรื่องไวรัลเอง หมวดไหนก็ได้ ที่ยังไม่เคยทำ"


def finish_clip(slug):
    """A new clip's cover and post text. Returns what was made, in words, for the log."""
    done = []
    try:
        make_cover(slug)
        done.append("ปก")
    except Exception as e:  # noqa: BLE001  (a missing cover should not stop the batch)
        done.append(f"ปกไม่สำเร็จ ({str(e)[-120:]})")
    project = project_dir(slug)
    p = subprocess.run([PY, str(STUDIO / "post_draft.py"), str(project)], capture_output=True, timeout=400,
                       creationflags=FLAGS)
    if p.returncode == 0:
        title = (read_json(project / "studio.json", {}).get("post_draft") or {}).get("title")
        done.append(f"ข้อความโพสต์: {title}" if title else "ข้อความโพสต์")
    else:
        done.append("ร่างข้อความไม่สำเร็จ")
    return done


def finish_later(slug):
    """finish_clip in the background (a single viral clip made from the start page)."""
    threading.Thread(target=finish_clip, args=(slug,), daemon=True).start()


class Batch(Job):
    def __init__(self):
        super().__init__("viralbatch", None)
        self.part = None  # the running chat job

    def stop(self):
        self.stopped = True
        if self.part:
            self.part.stop()


def running():
    from jobs import JOBS
    return next((j for j in JOBS.values() if j.kind == "viralbatch" and not j.done), None)


def start_viral_batch(count, topic="", ch_tag=""):
    job = Batch()
    count = max(1, min(int(count or 5), 10))
    topic = (topic or "").strip()
    job.result = {"count": count, "made": [], "at": 0}

    def work():
        fails = 0
        for i in range(count):
            if job.stopped:
                break
            job.result["at"] = i + 1
            job.add("step", f"คลิป {i + 1}/{count}: Claude กำลังหาเรื่องและเขียนบท")
            # "เลือกเรื่องไวรัลเอง" makes Claude pick and build the story without asking (nobody answers
            # questions during a batch)
            ask = f"เลือกเรื่องไวรัลเอง ในหมวด {topic} ที่ยังไม่เคยทำ" if topic else DEFAULT_TOPIC
            text = (f"{ask} [สไตล์ ไวรัล]{ch_tag}"
                    f" (คลิปที่ {i + 1} จาก {count} ในชุดนี้ เลือกเรื่องที่ไม่ซ้ำกับคลิปที่มีอยู่แล้วในโฟลเดอร์)")
            # no topic is kept as the clip's name: the start page shows the drafted title instead
            part = job.part = start_chat(None, text, topic or None, finish=False)
            while not part.done:
                time.sleep(2)
            job.part = None
            slug = (part.result or {}).get("project")
            if job.stopped:
                break
            if not slug:
                fails += 1
                why = next((l["text"] for l in reversed(part.log) if l["kind"] == "error"), "สร้างไม่สำเร็จ")
                job.add("error", f"คลิป {i + 1}/{count}: {why[:300]}")
                if fails >= 2:  # a usage limit or a broken setup: stop rather than burn the rest
                    job.add("error", "ล้มเหลวติดกัน 2 คลิป หยุดชุดนี้ไว้ก่อน")
                    break
                continue
            fails = 0
            job.add("step", f"คลิป {i + 1}/{count}: {slug} ทำปกและร่างข้อความโพสต์")
            made = finish_clip(slug)
            job.result["made"].append(slug)
            job.add("clip", f"คลิป {i + 1}/{count} เสร็จ: {slug} · " + " · ".join(made))
        if job.stopped:
            job.add("error", "หยุดแล้ว")
        job.ok = bool(job.result["made"]) and not job.stopped
        job.done = True

    threading.Thread(target=work, daemon=True).start()
    return job
