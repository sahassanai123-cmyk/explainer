"""How words are said: the preview voice, the glossary, and fixing a misread word everywhere."""
import hashlib
import json
import os

from core import lock, project_dir, PY, read_json, run, SKILL, STUDIO, write_json
from history import snapshot
from common import load_profile


SPEAK = STUDIO / ".cache" / "speak"


def speak(text, real):
    """A short clip of some words, to hear how a voice reads them. The free voice is edge-tts
    (gTTS when edge refuses); real is the profile's ElevenLabs voice and costs credits."""
    import asyncio
    import voice
    from tts import edge, elevenlabs
    profile = load_profile()
    tts = profile["tts"]
    provider = tts["provider"] if real else "edge"
    cfg = tts[provider]
    SPEAK.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(json.dumps([text, provider, cfg], ensure_ascii=False).encode()).hexdigest()[:16] + ".mp3"
    out = SPEAK / name
    if not out.exists():
        tmp = out.with_suffix(".part")
        try:
            if provider == "elevenlabs":
                elevenlabs(text, cfg, tmp)
            else:
                asyncio.run(edge(text, cfg, tmp, tries=1))
            if not voice.playable(tmp):
                raise RuntimeError("empty")
            os.replace(tmp, out)
        except (Exception, SystemExit) as e:
            tmp.unlink(missing_ok=True)
            if real:
                raise RuntimeError(f"พากย์ไม่สำเร็จ: {e}")
            g = voice.gtts_line(text, SPEAK, tts.get("chars_per_sec", 13))
            if not g:
                raise RuntimeError("เสียงฟรีไม่ตอบ ลองใหม่อีกครั้ง")
            return {"audio": f"/speak/{g.name}", "voice": "Google"}
    return {"audio": f"/speak/{name}", "voice": "ElevenLabs" if provider == "elevenlabs" else "Edge"}


def add_glossary(word, reading, table="say_glossary"):
    """Teach every later video how to say a word (profile.json say_glossary: English -> Thai
    reading), or that a Thai spelling is wrong (say_fixes: wrong -> right, check.py warns)."""
    p = SKILL / "profile.json"
    profile = json.loads(p.read_text(encoding="utf-8"))
    profile.setdefault(table, {})[word] = reading
    write_json(p, profile)


def swap_words(o, word, read, cues_only=False):
    """Replace word in o's strings, in place: only under cue keys ("cue", "accentCue",
    "titleCue", ...) when cues_only, else every string except file paths."""
    items = o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()
    for k, v in list(items):
        if isinstance(v, str):
            named = isinstance(k, str)
            cue = named and (k == "cue" or k.endswith("Cue"))
            # file paths never change; say is replaced by the caller (once: read may contain word)
            path = named and k in ("media", "src", "svg", "bg", "audio", "say")
            if word in v and (cue if cues_only else not path):
                o[k] = v.replace(word, read)
        else:
            swap_words(v, word, read, cues_only)


def fix_reading(slug, word, read, lines=None, spelling=True):
    """A word the voice reads wrong, fixed everywhere it is used: in say, in every cue that waits
    for it (else the picture loses its timing), and when it was a wrong spelling, on screen, in
    the project's names, and in profile.json say_fixes so later scripts are warned."""
    project = project_dir(slug)
    with lock(slug):
        snapshot(project, "แก้คำอ่าน")
        code, out = run(PY, "script_txt.py", str(project))  # pick up any hand edits to script.txt first
        if code == 2:
            run(PY, "script_txt.py", str(project), "--take", "txt")
        script = read_json(project / "script.json")
        changed = []
        for i, line in enumerate(script["lines"]):
            if lines is not None and i not in lines:
                continue
            before = json.dumps(line, ensure_ascii=False)
            line["say"] = line.get("say", "").replace(word, read)
            swap_words(line, word, read, cues_only=not spelling)
            if json.dumps(line, ensure_ascii=False) != before:
                changed.append(i + 1)
        write_json(project / "script.json", script)
        run(PY, "script_txt.py", str(project), "--take", "json")
        if spelling:
            st = read_json(project / "studio.json", {})
            if any(word in n for n in st.get("names", [])):
                st["names"] = [n.replace(word, read) for n in st["names"]]
                write_json(project / "studio.json", st)
    # a fix of two letters is a sound, not a spelling worth warning about in every later script
    if spelling and len(word) >= 3:
        add_glossary(word, read, "say_fixes")
    return {"lines": changed}
