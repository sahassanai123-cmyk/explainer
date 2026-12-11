"""Validate a project's script.json before spending credits or render time.

    python check.py <project_dir>

Errors (exit 1) are things that break the render or the sync; warnings are
things worth fixing but not fatal.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from common import load_profile, load_script

SCENES = {
    "hero": [], "cards": ["rows"], "checklist": ["items"], "steps": ["steps"],
    "keys": ["keys"], "counter": ["from", "to", "cue"], "compare": ["left", "right", "cue"],
    "cta": [], "image": ["src"], "character": ["src"], "title": ["title"], "video": ["src"], "art": ["svg"], "story": ["cast"],
    "grid": ["groups"], "podium": ["bars"], "show": [],
}
NO_CAPTION = {"title"}  # scenes whose big text is their own, so a caption is optional
ICONS = {"laptop", "phone", "browser", "trash", "gear", "bell", "chat", "clock", "check",
         "warning", "lock", "wifi", "folder", "bolt", "search"}
MAX_CAPTION = 16  # visible characters before the caption has to shrink
LATIN = re.compile(r"[A-Za-z][A-Za-z0-9.+\-]*(?:\s+[A-Za-z][A-Za-z0-9.+\-]*)*")


def corrected_spellings(line, fixes, where):
    """Spellings the user corrected before (profile.json say_fixes, wrong -> right) that came back."""
    out = []
    for wrong, right in fixes.items():
        for k in ("say", "caption"):
            if wrong and wrong in (line.get(k) or ""):
                out.append(f"{where}: {k} has \"{wrong}\", a spelling the user corrected to \"{right}\"")
    return out


def latin_problems(say, glossary):
    """English words left in a spoken line, each with a suggested Thai spelling."""
    lower = {k.lower(): v for k, v in glossary.items()}
    for m in LATIN.finditer(say):
        phrase = m.group(0)
        if phrase.lower() in lower:
            yield phrase, lower[phrase.lower()]
            continue
        # fall back to word by word, so "Task Manager app" still gets help
        parts = [lower.get(w.lower()) for w in phrase.split()]
        hint = " ".join(p or "?" for p in parts) if any(parts) else None
        yield phrase, hint


def scene_cues(s):
    """Every phrase the scene waits for, with a short description."""
    t = s.get("type")
    if t == "cards" and s.get("toggle"):
        yield "toggle.cue", s["toggle"].get("cue", "")
    if t == "checklist":
        for i, it in enumerate(s.get("items", [])):
            if it.get("check", True):
                yield f"items[{i}]", it.get("cue") or it.get("text", "")
    if t == "steps":
        for i, st in enumerate(s.get("steps", [])):
            yield f"steps[{i}]", st.get("cue") or st.get("text", "")
    if t == "keys":
        for i, k in enumerate(s.get("keys", [])):
            yield f"keys[{i}]", k.get("cue") or k.get("key", "")
    if t in ("counter", "compare"):
        yield "cue", s.get("cue", "")
    if t == "cta" and s.get("pill"):
        yield "cue", s.get("cue", "")
    if t in ("image", "video") and s.get("focus"):
        for i, f in enumerate([s["focus"]] if isinstance(s["focus"], dict) else s["focus"]):
            yield f"focus[{i}].cue", f.get("cue", "")
    for i, h in enumerate(s.get("highlights", [])):
        yield f"highlights[{i}]", h.get("cue", "")
    if t == "character" and s.get("collapse"):
        yield "collapse.cue", s["collapse"].get("cue", "")
    if (s.get("flip") or {}).get("cue"):
        yield "flip.cue", s["flip"]["cue"]
    for f in [].__class__(s.get("figure") or []) if isinstance(s.get("figure"), list) else [s.get("figure") or {}]:
        if f.get("cue"):
            yield "figure.cue", f["cue"]
    for key in ("groups", "bars"):
        for i, g in enumerate(s.get(key, [])):
            if g.get("cue"):
                yield f"{key}[{i}].cue", g["cue"]
    for i, a in enumerate(s.get("actions", [])):
        if a.get("cue"):
            yield f"actions[{i}].cue", a["cue"]
    if (s.get("overlay") or {}).get("cue"):
        yield "overlay.cue", s["overlay"]["cue"]
    if t == "title":
        if s.get("titleCue"):
            yield "titleCue", s["titleCue"]
        if s.get("stars"):
            yield "stars.cue", s["stars"].get("cue", "")


# Documentary videos (script.json "style": "documentary"): real photos and clips, both sizes.
DOCU_SCENES = {
    "photo": [], "clip": [], "full": [], "person": ["name"], "quote": ["text"],
    "number": ["value", "label"], "around": ["items"], "table": ["rows"], "chapter": ["title"], "drawing": ["svg"],
}
CLIP_SCENES = ("clip", "full", "number", "quote")  # scenes that can play a clip (number/quote: behind the text)
DOCU_LIMITS = {"name": 24, "role": 32, "label": 28, "by": 32}
DOCU_MAX_SEC = 180
FOOTAGE_SEC = 12     # clip seconds on screen in one video (profile documentary.footage_sec overrides); a Short with ~25 s was blocked
CLIP_LINE_SEC = 4    # a clip line longer than this shows more footage than the moment needs
VIDEO = (".mp4", ".webm", ".mov", ".mkv", ".gif")


def media_ok(path):
    """A media file that exists and opens (pictures) or is not empty (clips)."""
    if not path.is_file():
        return False
    if path.suffix.lower() in VIDEO:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
        return r.returncode == 0 and r.stdout.strip().split(",")[0].isdigit() and int(r.stdout.strip().split(",")[0]) > 0
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.load()
        return True
    except Exception:
        return False


def media_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def media_size(path):
    """(width, height) of a picture or the first video stream, or None."""
    if path.suffix.lower() in VIDEO:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True)
        try:
            w, h = r.stdout.split()[0].split(",")[:2]
            return int(w), int(h)
        except (ValueError, IndexError):
            return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


# the smallest source that still looks sharp where each scene shows it (blown up more than ~1.5x
# it looks soft or blocky): full screen 16:9 needs 1280 wide, a cut-out stands ~1060 px tall,
# a framed photo is ~870 px across
SHARP = {"clip": ("w", 1280), "full": ("w", 1280), "person": ("h", 700), "photo": ("short", 580), "around": ("h", 350)}


def scene_kind(s):
    """clip, photo, graphic (numbers, tables, quotes, chapters) or drawing: what a scene shows most."""
    m = s.get("media") or ""
    if s.get("type") == "drawing":
        return "drawing"
    if Path(m).suffix.lower() in VIDEO:
        return "clip"
    return "photo" if m and s.get("type") in ("photo", "full", "person", "around", "quote") else "graphic"


def check_documentary(project, profile, script):
    errors, warnings = [], []
    project = Path(project)
    lines = script.get("lines", [])
    src_file = project / "media" / "sources.json"
    sources = json.loads(src_file.read_text(encoding="utf-8")) if src_file.is_file() else {}
    cps = profile["tts"].get("chars_per_sec", 13)
    prev_media, types = None, set()
    for n, line in enumerate(lines, 1):
        say, s = line.get("say", ""), line.get("scene", {})
        where, t = f"line {n}", s.get("type")
        if not say:
            errors.append(f"{where}: needs say")
        if profile.get("say_thai_only"):
            for phrase, hint in latin_problems(say, profile.get("say_glossary", {})):
                fix = f"write it as \"{hint}\"" if hint else "write how it sounds in Thai"
                errors.append(f"{where}: say has English \"{phrase}\"; {fix}")
        warnings += corrected_spellings(line, profile.get("say_fixes", {}), where)
        if t not in DOCU_SCENES:
            errors.append(f"{where}: unknown scene type {t!r}; use one of {', '.join(DOCU_SCENES)}")
            continue
        types.add(t)
        for field in DOCU_SCENES[t]:
            if not s.get(field):
                errors.append(f"{where}: {t} scene needs \"{field}\"")
        # every picture: present, readable, and with a recorded source
        holders = [s] + [it for it in s.get("items", []) if isinstance(it, dict)]
        needs_media = t in ("photo", "clip", "full", "person", "around")
        for h in holders:
            if "media" not in h and not (h is s and needs_media):
                continue
            m = h.get("media")
            if not m:
                errors.append(f"{where}: no picture yet: {h.get('missing') or 'add one'}")
            elif not media_ok(project / m):
                errors.append(f"{where}: {m} is missing or not a readable picture")
            elif Path(m).suffix.lower() in VIDEO and not (h is s and t in CLIP_SCENES):
                errors.append(f"{where}: {m} is a clip; use a clip or full scene")
            elif m not in sources:
                errors.append(f"{where}: {m} has no source in media/sources.json")
        for k, limit in DOCU_LIMITS.items():
            v = s.get(k)
            if isinstance(v, str) and len(v) > limit:
                errors.append(f"{where}: {k} is {len(v)} characters; keep it to {limit}")
        if t == "quote" and len(s.get("text", "")) > 60:
            errors.append(f"{where}: quote text is {len(s['text'])} characters; keep it to 60")
        for row in s.get("rows", []) if t == "table" else []:
            for cell in row:
                if len(str(cell)) > 16:
                    errors.append(f"{where}: table cell is {len(str(cell))} characters; keep it to 16")
        for it in s.get("items", []) if t == "around" else []:
            if len(it.get("label", "")) > 16:
                errors.append(f"{where}: around label is {len(it['label'])} characters; keep it to 16")
        if s.get("cue") and s["cue"] not in say:
            errors.append(f"{where}: cue \"{s['cue']}\" is not in say")
        if t == "drawing" and s.get("svg") and not (project / s["svg"]).is_file():
            errors.append(f"{where}: drawing {s['svg']} not found in the project folder")
        media = s.get("media")
        if media and t in SHARP and media_ok(project / media):
            size = media_size(project / media)
            side, need = SHARP[t]
            if size and {"w": size[0], "h": size[1], "short": min(size)}[side] < need:
                warnings.append(f"{where}: {media} is only {size[0]}x{size[1]}; it will look blurry, find a bigger one")
        # a clip longer than its scene shows only its first seconds unless the scene says which part
        if media and Path(media).suffix.lower() in VIDEO and media_ok(project / media)                 and s.get("moment") is None and s.get("start") is None and s.get("end") is None:
            clip_len = media_duration(project / media)
            scene_len = len(say) / cps * float(s.get("speed") or 1)
            if clip_len and clip_len > scene_len + 1.5:
                warnings.append(f"{where}: {media} is {clip_len:.0f}s but the scene shows about {scene_len:.0f}s from its start; "
                                "set \"moment\" (the second the key action happens) so it is not cut off")
        if media and media == prev_media:
            warnings.append(f"{where}: same picture as the line before; show something new")
        prev_media = media
        sec = len(say) / cps
        if t in ("photo", "full", "person") and media and Path(media).suffix.lower() not in VIDEO and sec > 8:
            warnings.append(f"{where}: one still picture for about {sec:.0f}s; split the line or add a picture")
    # match footage on screen, in seconds: rights holders block a Short worldwide when its claimed
    # footage runs past their limit, so the clips stay short (goal lines of 2-4 s) and few
    limit = (profile.get("documentary") or {}).get("footage_sec", FOOTAGE_SEC)
    footage, long_clips = 0.0, []
    for n, line in enumerate(lines, 1):
        s = line.get("scene", {})
        if Path(s.get("media") or "").suffix.lower() in VIDEO and s.get("type") in CLIP_SCENES:
            sec = len(line.get("say", "")) / cps
            footage += sec
            if sec > CLIP_LINE_SEC:
                long_clips.append(n)
    if footage > limit:
        warnings.append(f"about {footage:.0f}s of clips on screen; keep it under {limit}s (rights holders block Shorts "
                        f"with more): shorten clip lines (lines {', '.join(map(str, long_clips)) or '-'} are over "
                        f"{CLIP_LINE_SEC}s) or show photos instead")
    # the mix the user wants: about 40% clips, 40% photos, 10% graphics, 10% drawings
    kinds = [scene_kind(line.get("scene", {})) for line in lines]
    if len(lines) >= 8:
        pct = {k: round(100 * kinds.count(k) / len(lines)) for k in ("clip", "photo", "graphic", "drawing")}
        if pct["clip"] < 30 or pct["photo"] < 30 or pct["clip"] > 55 or pct["photo"] > 55 or not pct["drawing"]:
            warnings.append(f"mix is {pct['clip']}% clips, {pct['photo']}% photos, {pct['graphic']}% graphics, {pct['drawing']}% drawings; "
                            "aim for about 40% clips, 40% photos, 10% graphics, 10% drawings")
    if len(lines) >= 6 and len(types) < 4:
        warnings.append(f"only {len(types)} kinds of scene; mix in quotes, numbers, people and tables")
    chars = sum(len(l.get("say", "")) for l in lines) + max(0, len(lines) - 1)
    est = chars / cps + 1.5
    if est > DOCU_MAX_SEC:
        errors.append(f"about {est:.0f}s: longer than {DOCU_MAX_SEC}s; cut lines (about {int((DOCU_MAX_SEC - 1.5) * cps)} spoken characters at most)")
    target = script.get("duration_sec", (profile.get("documentary") or {}).get("duration_sec", 150))
    if est <= DOCU_MAX_SEC and abs(est - target) > target * 0.2:
        warnings.append(f"estimated length {est:.0f}s vs target {target}s")
    return errors, warnings, chars, est


# Editorial videos (script.json "style": "editorial"): magazine collage, 16:9, real footage and song hooks.
EDITORIAL_SCENES = {"cover": [], "title": ["title"], "photo": ["media"], "footage": ["media"], "song": ["media"],
                    "number": ["value"], "type": [], "cta": []}
EDITORIAL_MAX_SEC = 180


EDITORIAL_NAME_SEC = 2.5   # the artist's name must be heard within this many seconds of the start


def editorial_opening(script, cps):
    """The viewer must know whose story this is in the first seconds, without reading the post's
    caption (the user, 2026-12-11: every clip opened on "a young man..." over a station photo).
    script.json "artist": {"say": the name as the voice reads it, "show": the name as printed}.
    Line 1 says the name within EDITORIAL_NAME_SEC, prints it big, and shows the artist."""
    a = script.get("artist")
    if not isinstance(a, dict) or not a.get("say") or not a.get("show"):
        return ["script.json needs \"artist\": {\"say\": <name as spoken, Thai>, \"show\": <name as printed>} "
                "so line 1 can be checked to name the artist"]
    lines = script.get("lines") or [{}]
    first, s = lines[0], lines[0].get("scene", {})
    out = []
    say = first.get("say", "")
    at = say.find(a["say"])
    if at < 0:
        out.append(f"line 1: say never names \"{a['say']}\"; open on the artist's name, the story hook after it")
    elif at / cps > EDITORIAL_NAME_SEC:
        out.append(f"line 1: \"{a['say']}\" is heard about {at / cps:.1f}s in; say it in the first "
                   f"{EDITORIAL_NAME_SEC:g}s (put the name first)")
    shown = " ".join(str(x) for x in (s.get("title"), s.get("stamp"), first.get("caption")) if x)
    norm = lambda x: re.sub(r"[\s\[\]]", "", x).upper()
    if norm(a["show"]) not in norm(shown):
        out.append(f"line 1: \"{a['show']}\" is not on screen; use a title scene (title) or a cover stamp with the name")
    if not s.get("media"):
        out.append("line 1: needs media, a picture of the artist people recognise")
    return out


def check_editorial(project, profile, script):
    errors, warnings = [], []
    project = Path(project)
    lines = script.get("lines", [])
    src_file = project / "media" / "sources.json"
    sources = json.loads(src_file.read_text(encoding="utf-8")) if src_file.is_file() else {}
    cps = profile["tts"].get("chars_per_sec", 13)
    errors += editorial_opening(script, cps)
    hold = 0.0
    for n, line in enumerate(lines, 1):
        say, cap, s = line.get("say", ""), line.get("caption", ""), line.get("scene", {})
        where, t = f"line {n}", s.get("type")
        if not say:
            errors.append(f"{where}: needs say")
        if profile.get("say_thai_only"):
            for phrase, hint in latin_problems(say, profile.get("say_glossary", {})):
                fix = f"write it as \"{hint}\"" if hint else "write how it sounds in Thai"
                errors.append(f"{where}: say has English \"{phrase}\"; {fix}")
        warnings += corrected_spellings(line, profile.get("say_fixes", {}), where)
        if t not in EDITORIAL_SCENES:
            errors.append(f"{where}: unknown scene type {t!r}; use one of {', '.join(EDITORIAL_SCENES)}")
            continue
        for field in EDITORIAL_SCENES[t]:
            if not s.get(field):
                errors.append(f"{where}: {t} scene needs \"{field}\"")
        accents = re.findall(r"\[([^\]]+)\]", cap)
        if len(accents) > 1:
            errors.append(f"{where}: caption has {len(accents)} [accent] parts; use at most one")
        if accents and (line.get("accentCue") or accents[0]) not in say:
            errors.append(f"{where}: accent cue \"{line.get('accentCue') or accents[0]}\" is not in say; set accentCue")
        # the setup (text before [accent]) shows when the voice says it: a lone short word waits on
        # screen meaning nothing, and words the voice never says can't be timed to it
        setup = cap.split("[", 1)[0].strip() if accents else ""
        if setup and re.search(r"[\u0E00-\u0E7F]", setup):
            if len(re.sub(r"\s", "", setup)) < 4:
                warnings.append(f"{where}: caption setup \"{setup}\" is one short word; make it a phrase that "
                                f"reads on its own (e.g. \"ยกกระเป๋า [ที่สนามบิน]\", not \"ยก [กระเป๋า]\")")
            elif not any(w[:n] in say for w in setup.split() for n in range(len(w), 2, -1)):
                warnings.append(f"{where}: caption setup \"{setup}\" is not words from say, so it can't land "
                                f"with the voice; use the words the voice says")
        # a words-only scene whose words come late in the line: give it a picture to show meanwhile
        if t in ("type", "number") and not s.get("media") and accents:
            keys = [w[:n] for w in (setup or accents[0]).split() for n in range(len(w), 2, -1)]
            hits = [say.find(k) for k in [setup] + keys + [line.get("accentCue") or accents[0]] if k and k in say]
            wait = min(hits) / cps if hits else 0
            if wait > 1.5:
                warnings.append(f"{where}: its words land about {wait:.0f}s into the line; add a related picture "
                                f"(media) to show big until then, or the screen holds only an outlined year/place")
        for k in ("cue", "titleCue", "stampCue"):
            if s.get(k) and s[k] not in say:
                errors.append(f"{where}: {k} \"{s[k]}\" is not in say")
        for p in s.get("pills", []):
            if p.get("cue") and p["cue"] not in say:
                errors.append(f"{where}: pill cue \"{p['cue']}\" is not in say")
        for holder in (s, s.get("sticker") or {}):
            m = holder.get("media")
            if not m:
                continue
            if not media_ok(project / m):
                errors.append(f"{where}: {m} is missing or not a readable picture")
            elif m not in sources and not m.startswith("assets/"):
                warnings.append(f"{where}: {m} has no source in media/sources.json")
        song = line.get("song")
        if song:
            if not (project / song.get("media", "")).is_file():
                errors.append(f"{where}: song file {song.get('media')} not found")
            h = float(song.get("hold", 4))
            if not 2 <= h <= 6:
                warnings.append(f"{where}: song hold {h}s; a hook of 3-5 s keeps the pace")
            hold += h
            if t != "song":
                warnings.append(f"{where}: a line with a song hook usually uses the song scene")
    chars = sum(len(l.get("say", "")) for l in lines) + max(0, len(lines) - 1)
    est = chars / cps + 1.5 + hold
    if est > EDITORIAL_MAX_SEC:
        errors.append(f"about {est:.0f}s with song hooks: longer than {EDITORIAL_MAX_SEC}s; cut lines")
    return errors, warnings, chars, est


# Viral-footage stories (script.json "style": "viral"): one real story told over its own footage,
# 9:16, about a minute, a mark on the subject from the first frame and a like-button ending.
VIRAL_SCENES = ("clip", "photo")
VIRAL_MUSIC = ("warm", "playful", "tense", "epic", "none")
VIRAL_MAX_SEC = 40   # the user's limit for a viral clip (2026-12-06); the target is about 36 s


def viral_cues(s):
    """(what, cue text) for every spoken cue a viral scene waits for."""
    out = []
    for key in ("mark", "punch", "sfx"):
        for o in s.get(key) if isinstance(s.get(key), list) else [s.get(key)] if s.get(key) else []:
            if isinstance(o, dict):
                if o.get("cue"):
                    out.append((key, o["cue"]))
                u = o.get("until") if key == "mark" else o.get("out")
                if isinstance(u, str):
                    out.append((f"{key} end", u))
    for key in ("freeze", "like"):
        o = s.get(key)
        if isinstance(o, dict) and o.get("cue"):
            out.append((key, o["cue"]))
    return out


def check_viral(project, profile, script):
    errors, warnings = [], []
    project = Path(project)
    lines = script.get("lines", [])
    src_file = project / "media" / "sources.json"
    sources = json.loads(src_file.read_text(encoding="utf-8")) if src_file.is_file() else {}
    cps = profile["tts"].get("chars_per_sec", 13)
    if script.get("music", "none") not in VIRAL_MUSIC:
        errors.append(f"music {script.get('music')!r}: use one of {', '.join(VIRAL_MUSIC)}")
    used = {}        # media file -> [(line, from, to)] seconds of the file shown
    not_cc = set()
    for n, line in enumerate(lines, 1):
        say, s = line.get("say", ""), line.get("scene", {})
        where, t = f"line {n}", s.get("type")
        if not say:
            errors.append(f"{where}: needs say")
        if profile.get("say_thai_only"):
            for phrase, hint in latin_problems(say, profile.get("say_glossary", {})):
                fix = f"write it as \"{hint}\"" if hint else "write how it sounds in Thai"
                errors.append(f"{where}: say has English \"{phrase}\"; {fix}")
        warnings += corrected_spellings(line, profile.get("say_fixes", {}), where)
        if t not in VIRAL_SCENES:
            errors.append(f"{where}: unknown scene type {t!r}; use one of {', '.join(VIRAL_SCENES)}")
            continue
        for what, c in viral_cues(s):
            if c not in say:
                errors.append(f"{where}: {what} cue \"{c}\" is not in say")
        for m in s.get("mark") if isinstance(s.get("mark"), list) else [s.get("mark")] if s.get("mark") else []:
            pts = m.get("path") or [[0, m.get("x", 0.5), m.get("y", 0.5)]]
            if any(not (0 <= p[1] <= 1 and 0 <= p[2] <= 1) for p in pts):
                errors.append(f"{where}: mark x/y must be 0-1 of the picture")
        if s.get("fit") not in (None, "cover", "band", "wide"):
            errors.append(f"{where}: fit {s.get('fit')!r}; use \"band\" (or leave it out to fill the screen)")
        for r in [s["blur"]] if isinstance(s.get("blur"), dict) else s.get("blur") or []:
            if not (0 <= r.get("y", -1) <= 1 and 0 < r.get("h", 0) <= 1):
                errors.append(f"{where}: blur needs y and h (0-1 of the picture)")
        speed = float(s.get("speed") or 1)
        if not 0.25 <= speed <= 3:
            errors.append(f"{where}: speed {speed}; use 0.25-3 (0.5 = slow motion)")
        sec = len(say) / cps
        if sec > 5:
            warnings.append(f"{where}: about {sec:.0f}s on one shot; split the line so the picture changes every 2-4 s")
        m = s.get("media")
        if not m:
            errors.append(f"{where}: no footage yet: {s.get('missing') or 'add a clip'}")
            continue
        if not media_ok(project / m):
            errors.append(f"{where}: {m} is missing or not readable")
            continue
        src = sources.get(m)
        if not src:
            errors.append(f"{where}: {m} has no source in media/sources.json")
        elif src.get("kind") == "clip" and "creative commons" not in (src.get("license") or "").lower():
            not_cc.add(src.get("credit") or src.get("url") or m)
        if Path(m).suffix.lower() in VIDEO:
            size = media_size(project / m)
            if size and max(size) < 1000:
                warnings.append(f"{where}: {m} is only {size[0]}x{size[1]}; it will look soft, find a bigger copy")
            clip_len = media_duration(project / m) or 0
            show = sec * speed
            if s.get("start") is not None:
                a = float(s["start"])
            elif s.get("moment") is not None:
                a = max(0.0, min(float(s["moment"]) - show * 0.6, clip_len - show))
            else:
                a = 0.0
            b = min(clip_len, float(s["end"])) if s.get("end") is not None else min(clip_len, a + show)
            if clip_len and b - a < show - 0.4 and not s.get("freeze") and not s.get("loop"):
                warnings.append(f"{where}: {m} has only {b - a:.1f}s from {a:.1f}s for about {show:.1f}s of scene; "
                                "the picture stops early (cut a longer clip, slow it down, or shorten the line)")
            if s.get("momentCue") and s.get("moment") is not None and s.get("start") is None:
                if s["momentCue"] not in say:
                    errors.append(f"{where}: momentCue \"{s['momentCue']}\" is not in say")
                else:
                    a = max(0.0, float(s["moment"]) - say.index(s["momentCue"]) / cps * speed)
                    b = min(clip_len, a + show)
            fr = s.get("freeze")
            if isinstance(fr, dict) and fr.get("cue") in say and s.get("moment") is not None:
                at = a + say.index(fr["cue"]) / cps * speed
                if at < float(s["moment"]) - 0.1:
                    errors.append(f"{where}: freeze lands about {at:.1f}s in the file, before the moment ({s['moment']}s): "
                                  "the key action would never show; freeze on a later word")
            used.setdefault(m, []).append((n, a, b))
    # nothing skipped: back-to-back lines on one clip should run on without a jump, so the key
    # action (the punch, the jump, the save) is never cut out between two shots
    flat = [(n, m, a, b) for m, spans in used.items() for (n, a, b) in spans]
    flat.sort()
    for (n1, m1, a1, b1), (n2, m2, a2, b2) in zip(flat, flat[1:]):
        if m1 == m2 and n2 == n1 + 1 and 0.5 < a2 - b1 < 6:
            warnings.append(f"lines {n1}-{n2} skip {b1:.1f}-{a2:.1f}s of {m2}: Read that part of the frames sheet; "
                            "if the key action is there, show it (stretch a line, slow it, or add a line)")
    # no footage shown twice: the same seconds of the same file on two lines
    for m, spans in used.items():
        for i in range(len(spans)):
            for j in range(i + 1, len(spans)):
                (n1, a1, b1), (n2, a2, b2) = spans[i], spans[j]
                if min(b1, b2) - max(a1, a2) > 0.3:
                    warnings.append(f"lines {n1} and {n2} show the same seconds of {m} "
                                    f"({max(a1, a2):.1f}-{min(b1, b2):.1f}s); every shot should be new footage")
    if lines:
        first = lines[0].get("scene", {})
        marks = first.get("mark") if isinstance(first.get("mark"), list) else [first.get("mark")] if first.get("mark") else []
        if not any(not mk.get("cue") and float(mk.get("at") or 0) <= 0.2 for mk in marks):
            errors.append("line 1: needs a \"mark\" on the subject from the first frame (no cue, \"at\" 0)")
        if not lines[-1].get("scene", {}).get("like"):
            errors.append(f"line {len(lines)}: the last line needs \"like\" (the like-button ending)")
    if not_cc:
        warnings.append(f"footage not under Creative Commons from: {', '.join(sorted(not_cc))}; the owner may claim "
                        "or block the video (prefer CC clips: media.py yt --cc)")
    chars = sum(len(l.get("say", "")) for l in lines) + max(0, len(lines) - 1)
    est = chars / cps + 1.5
    if est > VIRAL_MAX_SEC:
        errors.append(f"about {est:.0f}s: longer than {VIRAL_MAX_SEC}s; cut lines")
    target = script.get("duration_sec", (profile.get("viral") or {}).get("duration_sec", 36))
    if est <= VIRAL_MAX_SEC and abs(est - target) > 4:
        warnings.append(f"estimated length {est:.0f}s vs target {target}s (never over {VIRAL_MAX_SEC}s)")
    return errors, warnings, chars, est


# Town stories (script.json "style": "town"): blocky-character 3D shots made in Blender (town.py),
# one shot per line, karaoke subtitles, about 60 s, a twist at the end.
TOWN_SETS = ("street", "plaza", "room", "void")
TOWN_TIMES = ("day", "dusk", "night")
TOWN_ACTS = ("idle", "walk", "run", "sneak", "talk", "wave", "point", "scared", "look_down", "look_back",
             "shrug", "jump", "fall", "sit", "reach", "cheer", "freeze")
TOWN_MOVES = ("push", "pull", "orbit", "dolly", "low", "top", "follow", "static", "close", "crane")
TOWN_MAX_SEC = 75


def check_town(project, profile, script):
    errors, warnings = [], []
    lines = script.get("lines", [])
    cps = profile["tts"].get("chars_per_sec", 13)
    actors = script.get("actors") or {}
    if not actors:
        errors.append("town: script needs \"actors\" (id -> look; see SKILL.md Town stories)")
    else:
        import town  # the character sheet rules: fields, uniqueness, protagonist, approval lock
        e, w = town.cast_review(project, script)
        errors += e
        warnings += w
    if script.get("music", "none") not in VIRAL_MUSIC:
        errors.append(f"music {script.get('music')!r}: use one of {', '.join(VIRAL_MUSIC)}")
    prev = None
    for n, line in enumerate(lines, 1):
        say, s = line.get("say", ""), line.get("scene", {})
        where = f"line {n}"
        if not say:
            errors.append(f"{where}: needs say")
        if profile.get("say_thai_only"):
            for phrase, hint in latin_problems(say, profile.get("say_glossary", {})):
                fix = f"write it as \"{hint}\"" if hint else "write how it sounds in Thai"
                errors.append(f"{where}: say has English \"{phrase}\"; {fix}")
        warnings += corrected_spellings(line, profile.get("say_fixes", {}), where)
        if s.get("set", "street") not in TOWN_SETS:
            errors.append(f"{where}: set {s.get('set')!r}; use one of {', '.join(TOWN_SETS)}")
        if s.get("time", "day") not in TOWN_TIMES:
            errors.append(f"{where}: time {s.get('time')!r}; use one of {', '.join(TOWN_TIMES)}")
        cast = s.get("cast") or []
        if not cast:
            warnings.append(f"{where}: nobody in the shot")
        for c in cast:
            if c.get("id") not in actors:
                errors.append(f"{where}: cast {c.get('id')!r} is not in actors")
            extra = set(c.get("look") or {}) - {"expr", "glow", "face"}
            if extra:
                errors.append(f"{where}: {c.get('id')} look may only change expr or glow in a shot (the design is "
                              f"locked by the character sheet), not {', '.join(sorted(extra))}")
            for k in ("act", "then"):
                if c.get(k) and c[k] not in TOWN_ACTS:
                    errors.append(f"{where}: {c.get('id')} {k} {c[k]!r}; use one of {', '.join(TOWN_ACTS)}")
            sh = c.get("shadow")
            if sh and sh.get("act") and sh["act"] not in TOWN_ACTS:
                errors.append(f"{where}: {c.get('id')} shadow act {sh['act']!r}; use one of {', '.join(TOWN_ACTS)}")
        cam = s.get("cam") or {}
        if cam.get("move", "push") not in TOWN_MOVES:
            errors.append(f"{where}: cam move {cam.get('move')!r}; use one of {', '.join(TOWN_MOVES)}")
        if cam.get("target") and cam["target"].removesuffix("_shadow") not in {c.get("id") for c in cast}:
            errors.append(f"{where}: cam target {cam['target']!r} is not in this shot's cast")
        look = (s.get("set"), cam.get("move"), cam.get("target"))
        if prev == look:
            warnings.append(f"{where}: same set, camera move and target as the line before: vary the shot")
        prev = look
        for what, c in viral_cues(s):
            if c not in say:
                errors.append(f"{where}: {what} cue \"{c}\" is not in say")
    chars = sum(len(l.get("say", "")) for l in lines)
    est = chars / cps + 1.5
    if est > TOWN_MAX_SEC:
        errors.append(f"about {est:.0f}s: a town story is at most {TOWN_MAX_SEC}s (aim for about 60)")
    return errors, warnings, chars, est


def report(lines, errors, warnings, chars, est, profile):
    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    provider = profile["tts"]["provider"]
    credits = f", about {chars} ElevenLabs credits" if provider == "elevenlabs" else ""
    print(f"{len(lines)} lines, {chars} characters, about {est:.0f}s{credits}: "
          f"{len(errors)} errors, {len(warnings)} warnings")
    sys.exit(1 if errors else 0)


def main():
    project = sys.argv[1]
    profile, script = load_profile(), load_script(project)
    errors, warnings = [], []
    lines = script.get("lines", [])
    if not lines:
        errors.append("script has no lines")
    if script.get("style") == "documentary":
        e, w, chars, est = check_documentary(project, profile, script)
        report(lines, errors + e, w, chars, est, profile)
    if script.get("style") == "editorial":
        e, w, chars, est = check_editorial(project, profile, script)
        report(lines, errors + e, w, chars, est, profile)
    if script.get("style") == "town":
        e, w, chars, est = check_town(project, profile, script)
        report(lines, errors + e, w, chars, est, profile)
    if script.get("style") == "viral":
        e, w, chars, est = check_viral(project, profile, script)
        report(lines, errors + e, w, chars, est, profile)

    prev = None
    for n, line in enumerate(lines, 1):
        say, cap, s = line.get("say", ""), line.get("caption", ""), line.get("scene", {})
        where = f"line {n}"
        if not say or (not cap and s.get("type") not in NO_CAPTION):
            errors.append(f"{where}: needs both say and caption")
            continue
        if profile.get("say_thai_only"):
            for phrase, hint in latin_problems(say, profile.get("say_glossary", {})):
                fix = f"write it as \"{hint}\"" if hint else "write how it sounds in Thai"
                errors.append(f"{where}: say has English \"{phrase}\"; {fix}")
        warnings += corrected_spellings(line, profile.get("say_fixes", {}), where)
        accents = re.findall(r"\[([^\]]+)\]", cap)
        if len(accents) > 1:
            errors.append(f"{where}: caption has {len(accents)} [accent] parts; use at most one")
        if accents:
            target = line.get("accentCue") or accents[0]
            if target not in say:
                errors.append(f"{where}: accent cue \"{target}\" is not in say; "
                              f"set accentCue to a phrase from say")
        visible = len(re.sub(r"[\[\]\s]", "", cap))
        if visible > MAX_CAPTION and s.get("type") not in ("story", "show"):
            warnings.append(f"{where}: caption is {visible} characters; keep it under {MAX_CAPTION} "
                            f"so it stays big")
        t = s.get("type")
        if t not in SCENES:
            errors.append(f"{where}: unknown scene type {t!r}; use one of {', '.join(SCENES)}")
            continue
        for field in SCENES[t]:
            if field not in s:
                errors.append(f"{where}: {t} scene needs \"{field}\"")
        if s.get("svg") and not (Path(project) / s["svg"]).is_file():
            errors.append(f"{where}: drawing {s['svg']} not found in the project folder")
        if s.get("src") and not (Path(project) / s["src"]).is_file():
            errors.append(f"{where}: image {s['src']} not found in the project folder")
        if t == "video":
            for k in ("start", "end", "speed", "delay"):
                if k in s and not (isinstance(s[k], (int, float)) and s[k] >= 0):
                    errors.append(f"{where}: video {k} must be a number of seconds (speed: a factor)")
        if t in ("image", "video") and s.get("focus"):
            for f in [s["focus"]] if isinstance(s["focus"], dict) else s["focus"]:
                if not all(isinstance(f.get(k), (int, float)) and 0 <= f[k] <= 1 for k in "xywh"):
                    errors.append(f"{where}: image focus needs x, y, w, h as fractions 0-1 of the image")
        if s.get("icon") and t not in ("grid", "podium") and s["icon"] not in ICONS:
            errors.append(f"{where}: unknown icon {s['icon']!r}; use one of {', '.join(sorted(ICONS))}")
        for name, phrase in scene_cues(s):
            if not phrase or phrase not in say:
                errors.append(f"{where}: {t} {name} cue \"{phrase}\" is not in say")
        if t == "story":
            cast = script.get("cast", {})
            if line.get("who") and line["who"] not in cast:
                errors.append(f"{where}: who {line['who']!r} is not in the script's cast")
            ids = set()
            for c in s.get("cast", []):
                ids.add(c.get("id"))
                if not (Path(project) / c.get("svg", "")).is_file():
                    errors.append(f"{where}: actor drawing {c.get('svg')} not found in the project folder")
            if s.get("bg") and not (Path(project) / s["bg"]).is_file():
                errors.append(f"{where}: background {s['bg']} not found in the project folder")
            for a in s.get("actions", []):
                if a.get("who") and a["who"] not in ids:
                    errors.append(f"{where}: action {a.get('do')} for {a['who']!r}, who is not in this shot")
        if t == prev and t not in ("hero", "story", "podium"):
            warnings.append(f"{where}: same scene type as the line before ({t}); vary the layout")
        prev = t

    chars = sum(len(l.get("say", "")) for l in lines) + max(0, len(lines) - 1)
    cps = profile["tts"].get("chars_per_sec", 13)
    est = chars / cps + 1.5
    target = script.get("duration_sec", profile["duration_sec"])
    if abs(est - target) > target * 0.15:
        warnings.append(f"estimated length {est:.0f}s vs target {target}s; "
                        f"aim for about {int((target - 1.5) * cps)} spoken characters (now {chars})")

    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    provider = profile["tts"]["provider"]
    credits = f", about {chars} ElevenLabs credits" if provider == "elevenlabs" else ""
    print(f"{len(lines)} lines, {chars} characters, about {est:.0f}s{credits}: "
          f"{len(errors)} errors, {len(warnings)} warnings")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
