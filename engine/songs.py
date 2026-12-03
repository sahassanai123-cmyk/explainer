"""Build the song-hook track (build/songs.wav) from script.json "song" entries and the timeline.

    python songs.py <project_dir>
    python songs.py <project_dir> --timeline <timeline.json> --build <dir>   (studio preview)

A line with "song": {"media": "media/audio/x.m4a", "start": 82.3, "hold": 4, "fade": 1, "gain": 1}
ends on that song's hook: tts.py leaves `hold` seconds of silence after the line, and this script
puts the hook there at full level, then fades it out over `fade` seconds while the next line speaks.
With no songs in the script, any old songs.wav is removed so the render does not mix a stale one.
"""
import json
import subprocess
import sys
from pathlib import Path

from common import build_dir, ensure_ffmpeg, load_script


def main():
    project = Path(sys.argv[1]).resolve()
    build = Path(sys.argv[sys.argv.index("--build") + 1]) if "--build" in sys.argv else build_dir(project)
    tl_path = Path(sys.argv[sys.argv.index("--timeline") + 1]) if "--timeline" in sys.argv else build / "timeline.json"
    out = build / "songs.wav"
    script = load_script(project)
    timeline = json.loads(tl_path.read_text(encoding="utf-8"))
    hooks = []
    for line, tl in zip(script["lines"], timeline["lines"]):
        song, at = line.get("song"), tl.get("song")
        if song and at:
            hooks.append((song, at))
    if not hooks:
        out.unlink(missing_ok=True)
        print("songs: none")
        return
    ensure_ffmpeg()
    total = timeline["total"]
    inputs, filt = [], []
    for k, (song, at) in enumerate(hooks):
        src = project / song["media"]
        if not src.is_file():
            raise SystemExit(f"song file not found: {song['media']}")
        hold, fade = at["hold"], at["fade"]
        start = float(song.get("start", 0))
        inputs += ["-i", str(src)]
        # a few ms fade-in so the cut into the song never clicks; the hook then plays at full
        # level for `hold` seconds and fades out over `fade`
        filt.append(f"[{k}:a]atrim=start={start}:duration={hold + fade},asetpts=PTS-STARTPTS,aresample=48000,"
                    f"aformat=channel_layouts=stereo,afade=t=in:d=0.04,afade=t=out:st={hold}:d={fade},"
                    f"volume={song.get('gain', 1)},adelay={int(at['at'] * 1000)}:all=1[s{k}]")
    filt.append("".join(f"[s{k}]" for k in range(len(hooks)))
                + f"amix=inputs={len(hooks)}:normalize=0,apad=whole_dur={total}[out]")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
                           "-map", "[out]", "-ac", "2", "-t", str(total), str(out)])
    print(f"songs: {len(hooks)} hooks -> {out}")


if __name__ == "__main__":
    main()
