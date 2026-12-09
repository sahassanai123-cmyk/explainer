"""Render the 3D shots of a "town" story (script.json "style": "town") with Blender.

    python town.py <project> --sheet      the character sheet: every actor from 4 sides + face -> characters.png
    python town.py <project> --approve    lock the actors after the user approved the sheet
    python town.py <project> --stills     one still per line (review stop: no voice needed) + build/town/stills.png
    python town.py <project>              render every changed line to media/shot-NN.mp4
    options: --lines 2,5   only these lines (1-based)
             --half        540x960, fewer samples: a quick look
             --jobs N      Blender processes at once (default 2)
             --timeline F  timings to use (default build/timeline.json, else the Studio's preview voice)

Each line is one shot: the line's "scene" says where (set, time), who (cast, with their action and
path) and how the camera moves. engine/town/kit.py builds and renders it headless. A shot is
re-rendered only when its scene, the actors' looks, its length or kit.py changed (media/shot-NN.json
keeps the key), so fixing one line never re-renders the rest.

make.py calls this before rendering a town clip; prepare.mjs then plays media/shot-NN.mp4 through
viral.html with karaoke subtitles.
"""
import concurrent.futures as cf
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import ENGINE, build_dir, load_profile, load_script

sys.path.insert(0, str(ENGINE / "town"))
import chars  # noqa: E402

KIT = ENGINE / "town" / "kit.py"
LOCK = "characters.lock.json"      # in the project: the approved actors
REGISTRY = "characters.json"       # in <output_dir>/town/: every approved character, every episode
SOURCE = "Original blocky model built from primitives by engine/town/kit.py (no third-party assets)"
SHEET_FIELDS = ("name", "role", "personality", "identity")
# what the HTML layer draws on top: changing these never re-renders the 3D shot
OVERLAY_KEYS = {"hl", "punch", "freeze", "sfx", "like", "mark", "tweaks", "title", "type"}


def blender_exe():
    for p in (os.environ.get("BLENDER"), shutil.which("blender"),
              r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"):
        if p and Path(p).is_file():
            return p
    root = Path(r"C:\Program Files\Blender Foundation")
    found = sorted(root.glob("Blender*/blender.exe")) if root.is_dir() else []
    if found:
        return str(found[-1])
    sys.exit("Blender not found: install it (winget install BlenderFoundation.Blender) or set BLENDER")


def timeline_for(project, given=None):
    build = build_dir(project)
    for f in ([Path(given)] if given else []) + [build / "timeline.json", build / "preview" / "timeline.json"]:
        if f.is_file():
            tl = json.loads(f.read_text(encoding="utf-8"))
            if len(tl["lines"]) == len(load_script(project)["lines"]):
                return tl
    subprocess.check_call([sys.executable, str(ENGINE / "tts.py"), str(project), "--estimate"], cwd=ENGINE)
    return json.loads((build / "timeline.json").read_text(encoding="utf-8"))


def shot_spec(scene):
    return {k: v for k, v in scene.items() if k not in OVERLAY_KEYS}


def with_roblox(actors, base):
    """Actors whose look has "roblox" items: fetch and prepare them (town/rbx.py) and point the look at
    the manifest kit.py reads. Others pass through unchanged."""
    out = {}
    for a, L in actors.items():
        if isinstance(L, dict) and L.get("roblox"):
            sys.path.insert(0, str(KIT.parent))
            import rbx
            d = Path(base) / "rbx" / a
            rbx.prepare(L["roblox"], d, L)
            L = {**L, "rbx_manifest": str(d / "manifest.json").replace("\\", "/")}
        out[a] = L
    return out


def source_of(look):
    """The character sheet's "Model / source" line: what the model is built from, item by item."""
    if not look.get("rbx_manifest"):
        return SOURCE
    man = json.loads(Path(look["rbx_manifest"]).read_text(encoding="utf-8"))
    items = [f"{it['name']} (Roblox catalog #{it['id']}, by {it['creator']}, free, {it['url']})" for it in man.get("items", [])]
    drawn = list(man.get("drawn", [])) + list((look.get("roblox") or {}).get("draw", []))
    return ("Roblox-style R15 blocky body (engine/town/r15.py)"
            + ("; items: " + "; ".join(items) if items else "")
            + ("; drawn by us: " + ", ".join(drawn) if drawn else ""))


def job_for(project, script, i, line, tl_line, half, still):
    fmt = {**load_profile()["format"], **(script.get("format") or {})}
    w, h = (fmt["width"], fmt["height"])
    if half:
        w, h = w // 2, h // 2
    secs = round(tl_line["end"] - tl_line["start"] + 0.15, 2)
    spec = shot_spec(line["scene"])
    actors = {a: script.get("actors", {}).get(a, {}) for a in {c["id"] for c in spec.get("cast", [])}}
    samples = 8 if half else int(script.get("samples", 16))
    key = hashlib.md5(json.dumps([spec, actors, secs, w, h, samples, fmt.get("fps", 30),
                                  hashlib.md5(b"".join((KIT.parent / f).read_bytes() for f in ("kit.py", "chars.py", "r15.py", "rbx.py"))).hexdigest()], sort_keys=True).encode()).hexdigest()[:16]
    town = build_dir(project) / "town"
    town.mkdir(exist_ok=True)
    actors = with_roblox(actors, town)
    n = f"{i + 1:02d}"
    job = {"seconds": secs, "fps": fmt.get("fps", 30), "width": w, "height": h, "samples": samples,
           "cast": actors, "shot": spec}
    if still:
        job.update(still=round(secs * 0.6, 2), out=str(town / f"still-{n}").replace("\\", "/"), samples=12)
    else:
        job["out"] = str(town / f"frames-{n}").replace("\\", "/")
    jf = town / f"job-{n}{'-still' if still else ''}.json"
    jf.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    return n, jf, job, key


def run_blender(jf):
    r = subprocess.run([blender_exe(), "-b", "--factory-startup", "-P", str(KIT), "--", str(jf)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad = [l for l in (r.stdout + r.stderr).splitlines() if "Error" in l or "Traceback" in l or l.startswith("  File")]
    if r.returncode or bad:
        raise RuntimeError(f"{jf.name}: Blender failed\n" + "\n".join(bad[-12:] or (r.stdout + r.stderr).splitlines()[-12:]))


def render_shot(project, n, jf, job, key):
    media = project / "media"
    media.mkdir(exist_ok=True)
    out, meta = media / f"shot-{n}.mp4", media / f"shot-{n}.json"
    if out.is_file() and meta.is_file() and json.loads(meta.read_text(encoding="utf-8")).get("key") == key:
        return f"shot {n}: unchanged"
    frames = Path(job["out"])
    shutil.rmtree(frames, ignore_errors=True)
    run_blender(jf)
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-framerate", str(job["fps"]), "-i", str(frames / "f_%04d.png"),
                           "-c:v", "libx264", "-crf", "15", "-preset", "medium", "-pix_fmt", "yuv420p", str(out)])
    shutil.rmtree(frames, ignore_errors=True)
    meta.write_text(json.dumps({"key": key, "seconds": job["seconds"], "size": [job["width"], job["height"]]}), encoding="utf-8")
    return f"shot {n}: rendered {job['seconds']}s"


def sheet(paths, out):
    cw, ch = 270, 480
    cols = min(len(paths), 6)
    inputs, filt = [], ""
    for i, p in enumerate(paths):
        inputs += ["-i", str(p)]
        filt += f"[{i}]scale={cw}:{ch}[s{i}];"
    if len(paths) == 1:
        filt = f"[0]scale={cw}:{ch}"
    else:
        layout = "|".join(f"{(i % cols) * cw}_{(i // cols) * ch}" for i in range(len(paths)))
        filt += "".join(f"[s{i}]" for i in range(len(paths))) + f"xstack=inputs={len(paths)}:layout={layout}:fill=black"
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", filt, str(out)])


# ---------------------------------------------------------------- characters: sheet, approval, lock

def actor_hash(look):
    return hashlib.md5(json.dumps(chars.normalize(look), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def registry_file():
    return Path(load_profile()["output_dir"]) / "town" / REGISTRY


def load_registry():
    f = registry_file()
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"characters": []}


def protagonists(script):
    actors = script.get("actors") or {}
    return [a for a, L in actors.items() if L.get("protagonist")]


def cast_review(project, script):
    """(errors, warnings) about the actors: sheet fields, vocabulary, uniqueness, the protagonist
    against earlier episodes, and the approval lock."""
    errors, warnings = [], []
    actors = script.get("actors") or {}
    for a, L in actors.items():
        for f in SHEET_FIELDS:
            if not L.get(f):
                errors.append(f"actor {a}: the character sheet needs \"{f}\"")
        errors += [f"actor {a}: {p}" for p in chars.problems(L)]
    ids = list(actors)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            d = chars.shape_difference(actors[a], actors[b])
            if d < 3:
                errors.append(f"actors {a} and {b} differ in only {d} shape features (build, hair, eyes, brows, "
                              f"face extras, top, bottom, accessories): change at least 3, not just colours")
            na, nb = chars.normalize(actors[a]), chars.normalize(actors[b])
            if na["top"]["color"].lower() == nb["top"]["color"].lower():
                errors.append(f"actors {a} and {b} wear the same top colour {na['top']['color']}")
    pro = protagonists(script)
    if len(pro) != 1:
        errors.append(f"mark exactly one actor \"protagonist\": true (found {len(pro)})")
    slug = Path(project).name
    for old in load_registry()["characters"]:
        if old.get("episode") == slug:
            continue
        for a in pro:
            if old.get("protagonist") and chars.shape_difference(actors[a], old["look"]) < 3:
                errors.append(f"protagonist {a} looks like {old.get('name')} from {old.get('episode')}: "
                              f"design this story's own protagonist")
        for a, L in actors.items():
            if chars.shape_difference(L, old["look"]) == 0:
                warnings.append(f"actor {a} has the same shape as {old.get('name')} ({old.get('episode')}): recolour is not a new character")
    lock = lock_state(project, script)
    if lock == "none":
        warnings.append("characters not approved yet: town.py --sheet, show characters.png, then --approve")
    elif lock == "changed":
        errors.append("actors changed after the character sheet was approved: run town.py --sheet and get approval again")
    return errors, warnings


def lock_state(project, script):
    f = Path(project) / LOCK
    if not f.is_file():
        return "none"
    lock = json.loads(f.read_text(encoding="utf-8"))
    now = {a: actor_hash(L) for a, L in (script.get("actors") or {}).items()}
    return "ok" if lock.get("actors") == now else "changed"


def render_sheet(project, script, workers):
    town = build_dir(project) / "town" / "chars"
    town.mkdir(parents=True, exist_ok=True)
    actors = with_roblox(script.get("actors") or {}, town.parent)
    jobs = []
    for a, L in actors.items():
        jf = town / f"job-{a}.json"
        jf.write_text(json.dumps({"fps": 30, "seconds": 1, "samples": 24, "cast": {a: L}, "shot": {},
                                  "turnaround": {"id": a, "out": str(town / a).replace("\\", "/")}},
                                 ensure_ascii=False), encoding="utf-8")
        jobs.append(jf)
    with cf.ThreadPoolExecutor(workers) as ex:
        list(ex.map(run_blender, jobs))
    errors, warnings = cast_review(project, script)
    errors = [e for e in errors if "approved" not in e]
    notes = [{"level": "error", "text": e} for e in errors] + [{"level": "warn", "text": w} for w in warnings
                                                             if "not approved" not in w]
    if not errors:
        notes.append({"level": "ok", "text": "ทุกตัวหน้าตาต่างกัน (รูปทรงต่างกันอย่างน้อย 3 อย่าง) และตัวเอกไม่ซ้ำตอนก่อนๆ"})
    data = {"name": script.get("name"), "title": (script.get("title") or "").replace("[", "").replace("]", ""),
            "status": {"ok": "อนุมัติแล้ว ล็อกหน้าตา", "changed": "แก้หลังอนุมัติ: ต้องอนุมัติใหม่",
                       "none": "รออนุมัติ"}[lock_state(project, script)],
            "notes": notes, "actors": []}
    for a, L in actors.items():
        data["actors"].append({"id": a, "name": L.get("name", a), "role": L.get("role", ""),
                               "personality": L.get("personality", ""), "identity": L.get("identity", ""),
                               "special": L.get("special", ""), "protagonist": bool(L.get("protagonist")),
                               "source": source_of(L), "fields": chars.describe(L),
                               "images": {v: str(town / f"{a}-{v}.png") for v in ("front", "three", "side", "back", "face")}})
    (build_dir(project) / "town" / "sheet.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    subprocess.check_call(["node", str(ENGINE / "town" / "sheet.mjs"), str(project)], cwd=ENGINE)
    md = [f"# Character Sheet: {data['title'] or data['name']}", "", f"สถานะ: {data['status']}", ""]
    for x in data["actors"]:
        md += [f"## {x['name']} ({x['id']}){' · ตัวเอก' if x['protagonist'] else ''}", "",
               f"- บทบาท: {x['role']}", f"- บุคลิก: {x['personality']}", f"- ภาพจำ: {x['identity']}"]
        md += [f"- จุดพิเศษ: {x['special']}"] if x["special"] else []
        md += [f"- {k}: {v}" for k, v in x["fields"]] + [f"- Model / source: {x['source']}",
               "- ภาพอ้างอิง: " + ", ".join(f"build/town/chars/{x['id']}-{v}.png" for v in x["images"]), ""]
    md += [f"- {n['level'].upper()}: {n['text']}" for n in notes]
    (Path(project) / "characters.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"characters: {Path(project) / 'characters.png'} + characters.md")
    for e in errors:
        print("ERROR", e)
    return not errors


def approve(project, script):
    errors, _ = cast_review(project, script)
    errors = [e for e in errors if "approved" not in e]
    if errors:
        for e in errors:
            print("ERROR", e)
        sys.exit("fix the actors before approving")
    actors = script.get("actors") or {}
    (Path(project) / LOCK).write_text(json.dumps({"actors": {a: actor_hash(L) for a, L in actors.items()}}, indent=1),
                                      encoding="utf-8")
    reg = load_registry()
    slug = Path(project).name
    reg["characters"] = [c for c in reg["characters"] if c.get("episode") != slug] + [
        {"episode": slug, "id": a, "name": L.get("name", a), "role": L.get("role", ""),
         "protagonist": bool(L.get("protagonist")), "look": chars.normalize(L)} for a, L in actors.items()]
    registry_file().parent.mkdir(parents=True, exist_ok=True)
    registry_file().write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"approved and locked {len(actors)} characters; registry: {registry_file()}")


def main():
    project = Path(sys.argv[1]).resolve()
    argv = sys.argv[2:]
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
    script = load_script(project)
    if script.get("style") != "town":
        sys.exit("not a town story (script.json \"style\": \"town\")")
    workers = int(opt("--jobs", 2))
    if "--sheet" in argv:
        sys.exit(0 if render_sheet(project, script, max(workers, 3)) else 1)
    if "--approve" in argv:
        return approve(project, script)
    # production order: storyboard and shots only after the characters are approved and locked
    state = lock_state(project, script)
    if state != "ok":
        sys.exit({"none": "characters not approved yet: run --sheet, show characters.png to the user, then --approve",
                  "changed": "actors changed after approval: run --sheet and get the user's approval again"}[state])
    tl = timeline_for(project, opt("--timeline"))
    still = "--stills" in argv
    only = {int(x) for x in opt("--lines", "").split(",") if x.strip()}
    todo = [i for i in range(len(script["lines"])) if not only or i + 1 in only]
    jobs = [job_for(project, script, i, script["lines"][i], tl["lines"][i], "--half" in argv, still) for i in todo]
    failed = False
    with cf.ThreadPoolExecutor(workers) as ex:
        if still:
            futs = {ex.submit(run_blender, jf): n for n, jf, job, key in jobs}
        else:
            futs = {ex.submit(render_shot, project, n, jf, job, key): n for n, jf, job, key in jobs}
        for f in cf.as_completed(futs):
            try:
                msg = f.result()
                print(msg or f"still {futs[f]}: done", flush=True)
            except Exception as e:  # one bad shot must not hide the others
                failed = True
                print(f"ERROR {e}", flush=True)
    if still and not failed:
        town = build_dir(project) / "town"
        paths = [town / f"still-{n}.png" for n, *_ in jobs]
        sheet(paths, town / "stills.png")
        print(f"stills: {town / 'stills.png'}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
