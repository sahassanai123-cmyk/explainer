"""One command from script.json to finished video.

    python make.py <project_dir>              sync script.txt, check, voice, render, verify
    python make.py <project_dir> --preview    check, voice, then a contact sheet of every scene
    python make.py <project_dir> --storyboard the same contact sheet from estimated timings, no voice made
    python make.py <project_dir> --draft      faster GPU encode for a quick look
    python make.py <project_dir> --force-voice  regenerate the voice even if the text is unchanged
    python make.py <project_dir> --skip-voice   use the timeline and voice already in build/ (tests)
    python make.py <project_dir> --free-voice   export with the Studio's free preview voice
                                                (build/preview/, made by studio/voice.py): no credits

A town story (script.json "style": "town") first renders its 3D shots with Blender (town.py).

A documentary (script.json "style": "documentary") is rendered once per entry of "formats",
as <name>-<W>x<H>.mp4, from the same voice.

The voice is reused automatically while the spoken text is unchanged, so
fixing visuals and re-running never spends TTS credits.
"""
import json
import math
import subprocess
import sys
from pathlib import Path

from common import ENGINE, build_dir, doc_sizes, ensure_ffmpeg, load_profile, load_script


def run(*cmd):
    r = subprocess.run(cmd, cwd=ENGINE)
    if r.returncode:
        sys.exit(r.returncode)


def probe(path):
    frames = subprocess.check_output(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)], text=True).strip().split(",")[0].split()[0]
    loud = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true",
                           "-f", "null", "-"], capture_output=True, text=True).stderr
    lufs = [l for l in loud.splitlines() if l.strip().startswith("I:")][-1].split()[1]
    peak = [l for l in loud.splitlines() if l.strip().startswith("Peak:")][-1].split()[1]
    return int(frames), float(lufs), float(peak)


def preview_sheet(project, build, timeline, size=None):
    """One still per scene in one image (build/preview.png, or preview-<size>.png per documentary size)."""
    # one still per scene, just before it hands over, when everything has landed
    times = [round(max(l["start"] + 0.2, l["end"] - 0.35), 2) for l in timeline["lines"]]
    run("node", "render.mjs", str(project), "--stills", ",".join(map(str, times)), *(["--format", size] if size else []))
    inputs = []
    for t in times:
        inputs += ["-i", str(build / f"still_{t:g}.png")]
    w, h = map(int, size.split("x")) if size else (270, 480)
    cw, ch = (270, 480) if h > w else (480, round(480 * h / w))
    cols = min(len(times), 6 if h > w else 4)
    rows = -(-len(times) // cols)
    filt = "".join(f"[{i}]scale={cw}:{ch}[s{i}];" for i in range(len(times)))
    filt += "".join(f"[s{i}]" for i in range(len(times)))
    # pad the grid with black cells so xstack always gets a full layout
    layout = "|".join(f"{(i % cols) * cw}_{(i // cols) * ch}" for i in range(len(times)))
    # xstack needs two inputs or more; one scene is just the scaled still
    filt = f"[0]scale={cw}:{ch}" if len(times) == 1 else filt + f"xstack=inputs={len(times)}:layout={layout}:fill=black"
    sheet = build / (f"preview-{size}.png" if size else "preview.png")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs,
                           "-filter_complex", filt, str(sheet)])
    print(f"preview: {sheet} ({len(times)} scenes, {timeline['total']:.1f}s, {rows}x{cols})")


def expected_frames(total, fps):
    """The frames render.mjs writes: JS Math.round, halves up (Python's round() takes halves to
    even, so 72.75 s at 30 fps would expect 2182 for the 2183 rendered and fail a good export)."""
    return math.floor(total * fps + 0.5)


def main():
    project = Path(sys.argv[1]).resolve()
    flags = set(sys.argv[2:])
    ensure_ffmpeg()
    run(sys.executable, "script_txt.py", str(project))
    run(sys.executable, "check.py", str(project))
    if "--skip-voice" in flags or "--free-voice" in flags:
        pass
    elif "--storyboard" in flags:
        # timings estimated from the speaking rate: stills of every shot without spending credits
        run(sys.executable, "tts.py", str(project), "--estimate")
        flags.add("--preview")
    else:
        run(sys.executable, "tts.py", str(project), *(["--force"] if "--force-voice" in flags else []))

    build = build_dir(project)
    free = "--free-voice" in flags
    if free:
        # the preview voice: its own timeline, and its track already carries the song hooks
        tl_file, voice_file = build / "preview" / "timeline.json", build / "preview" / "voice.wav"
        if not (tl_file.exists() and voice_file.exists()):
            sys.exit("no preview voice yet: open the project in Explainer Studio, or run studio/voice.py")
        extra = ["--timeline", str(tl_file), "--voice", str(voice_file)]
    else:
        run(sys.executable, "songs.py", str(project))
        tl_file, extra = build / "timeline.json", []
    timeline = json.loads(tl_file.read_text(encoding="utf-8"))
    fps = load_profile()["format"]["fps"]

    script = load_script(project)
    if script.get("style") == "town":
        # the 3D shots, from this timeline's line lengths: stills for a preview, else every changed shot
        run(sys.executable, "town.py", str(project), "--timeline", str(tl_file),
            *(["--stills"] if "--preview" in flags else []), *(["--half"] if "--draft" in flags else []))
    name = script.get("name") or project.name
    # a documentary goes out in every size it lists; an explainer in its one size
    sizes = doc_sizes(script) or [None]
    # --sizes 1080x1920,1920x1080: export only these of the clip's sizes (the Studio's size picker)
    if "--sizes" in sys.argv and sizes != [None]:
        want = sys.argv[sys.argv.index("--sizes") + 1].split(",")
        sizes = [z for z in sizes if z in want] or sizes

    if "--preview" in flags:
        for size in sizes:
            preview_sheet(project, build, timeline, size)
        return

    failed = False
    for i, size in enumerate(sizes, 1):
        print(f"size {i}/{len(sizes)} {size or ''}".rstrip(), flush=True)  # the Studio's progress reads this
        run("node", "render.mjs", str(project), *(["--draft"] if "--draft" in flags else []), *(["--format", size] if size else []), *extra)
        out = project / (f"{name}-{size}.mp4" if size else f"{name}.mp4")
        frames, lufs, peak = probe(out)
        expected = expected_frames(timeline["total"], fps)
        ok = frames == expected
        failed |= not ok
        print(json.dumps({"video": str(out), "seconds": round(timeline["total"], 2), "frames": frames,
                          "frames_expected": expected, "frames_ok": ok, "lufs": lufs, "peak_dbfs": peak},
                         ensure_ascii=False), flush=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
