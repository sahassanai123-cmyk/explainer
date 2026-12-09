"""Render the 3D shots of a "town" story (script.json "style": "town") with Blender.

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

KIT = ENGINE / "town" / "kit.py"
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
                                  hashlib.md5(KIT.read_bytes()).hexdigest()], sort_keys=True).encode()).hexdigest()[:16]
    town = build_dir(project) / "town"
    town.mkdir(exist_ok=True)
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


def main():
    project = Path(sys.argv[1]).resolve()
    argv = sys.argv[2:]
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
    script = load_script(project)
    if script.get("style") != "town":
        sys.exit("not a town story (script.json \"style\": \"town\")")
    tl = timeline_for(project, opt("--timeline"))
    still = "--stills" in argv
    only = {int(x) for x in opt("--lines", "").split(",") if x.strip()}
    todo = [i for i in range(len(script["lines"])) if not only or i + 1 in only]
    jobs = [job_for(project, script, i, script["lines"][i], tl["lines"][i], "--half" in argv, still) for i in todo]
    workers = int(opt("--jobs", 2))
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
