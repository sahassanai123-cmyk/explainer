"""Still images of chosen scenes as they look in the studio preview, for checking a drawing.

    python snap.py <project_dir> 3 5      -> one PNG per scene, paths printed
    python snap.py <project_dir> all
    python snap.py <project_dir> 3 --format 1920x1080   one size of a documentary (default: every size)

Uses the real voice's timing when it is current, else the free preview voice (made if needed).
Each still is taken just before the scene hands over, when everything in it has landed.
"""
import json
import subprocess
import sys
from pathlib import Path

STUDIO = Path(__file__).resolve().parent
sys.path.insert(0, str(STUDIO.parent / "engine"))
sys.path.insert(0, str(STUDIO))
from common import ENGINE, doc_sizes, ensure_ffmpeg, load_script  # noqa: E402
from server import real_voice_current  # noqa: E402


def main():
    args = sys.argv[1:]
    size = None
    if "--format" in args:
        i = args.index("--format")
        size = args[i + 1]
        del args[i:i + 2]
    project = Path(args[0]).resolve()
    ensure_ffmpeg()
    script = load_script(project)
    sizes = [size] if size else doc_sizes(script) or [None]
    if real_voice_current(project, script):
        tl_path = project / "build" / "timeline.json"
    else:
        subprocess.check_call([sys.executable, str(STUDIO / "voice.py"), str(project)])
        tl_path = project / "build" / "preview" / "timeline.json"
    lines = json.loads(tl_path.read_text(encoding="utf-8"))["lines"]
    wanted = range(1, len(lines) + 1) if args[1:] == ["all"] else [int(a) for a in args[1:]]
    times = {n: round(max(lines[n - 1]["start"] + 0.2, lines[n - 1]["end"] - 0.35), 2) for n in wanted}
    for sz in sizes:
        subprocess.check_call(["node", "render.mjs", str(project), "--stills", ",".join(map(str, times.values())),
                               "--timeline", str(tl_path), *(["--format", sz] if sz else [])], cwd=ENGINE)
        for n, t in times.items():
            still = project / "build" / f"still_{t:g}.png"
            if sz:  # keep each size's still apart, in build/snaps/
                (project / "build" / "snaps").mkdir(exist_ok=True)
                still = still.replace(project / "build" / "snaps" / f"still_{t:g}_{sz}.png")
            print(f"scene {n}{f' ({sz})' if sz else ''}: {still}")


if __name__ == "__main__":
    main()
