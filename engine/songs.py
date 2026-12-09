"""Build the song-hook track (build/songs.wav) from script.json "song" entries and the timeline.

    python songs.py <project_dir>
    python songs.py <project_dir> --timeline <timeline.json> --build <dir>   (studio preview)

A line with "song": {"media": "media/audio/x.m4a", "start": 82.3, "hold": 4, "fade": 1}
ends on that song's hook: tts.py leaves `hold` seconds of silence after the line, and this script
puts the hook there, then fades it out over `fade` seconds while the next line speaks.

Level: every hook is measured (EBU R128 loudness over its `hold` seconds) and set to the voice's
own loudness plus profile.json "song_over_voice_db" (default 2 dB): a little louder than the
narration, the same for every song and every clip, however loud or soft the source file is.
"trim_db" on a song nudges that one hook up or down from there. The old "gain" key is ignored.
With no songs in the script, any old songs.wav is removed so the render does not mix a stale one.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from common import build_dir, ensure_ffmpeg, load_profile, load_script


def lufs(path, start=0.0, dur=None):
    """Integrated loudness (LUFS) of a file, or of dur seconds of it from start. None when silent."""
    cut = ["-ss", str(start), "-t", str(dur)] if dur else []
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *cut, "-i", str(path), "-vn",
                        "-af", "ebur128=framelog=quiet", "-f", "null", "-"], capture_output=True)
    m = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", r.stderr.decode("utf-8", "replace"))
    v = float(m[-1]) if m and m[-1] != "-inf" else None
    return v if v is not None and v > -60 else None


def voice_level(project, build):
    """The narration's loudness: the voice track next to the hooks, else the project's real voice."""
    for f in (build / "voice.wav", build_dir(project) / "voice.wav"):
        if f.is_file():
            v = lufs(f)
            if v is not None:
                return v
    return -18.0  # no voice yet: about where an ElevenLabs line sits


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
    over = float(load_profile().get("song_over_voice_db", 2))
    voice = voice_level(project, build)
    inputs, filt, levels = [], [], []
    for k, (song, at) in enumerate(hooks):
        src = project / song["media"]
        if not src.is_file():
            raise SystemExit(f"song file not found: {song['media']}")
        hold, fade = at["hold"], at["fade"]
        start = float(song.get("start", 0))
        hook = lufs(src, start, hold)
        gain_db = 0.0 if hook is None else max(-30.0, min(24.0, voice + over - hook)) + float(song.get("trim_db", 0))
        levels.append(f"{src.stem} {hook if hook is None else round(hook, 1)} LUFS -> {gain_db:+.1f} dB")
        inputs += ["-i", str(src)]
        # a few ms fade-in so the cut into the song never clicks; the hook then plays at full
        # level for `hold` seconds and fades out over `fade`
        filt.append(f"[{k}:a]atrim=start={start}:duration={hold + fade},asetpts=PTS-STARTPTS,aresample=48000,"
                    f"aformat=channel_layouts=stereo,afade=t=in:d=0.04,afade=t=out:st={hold}:d={fade},"
                    f"volume={gain_db:.2f}dB,adelay={int(at['at'] * 1000)}:all=1[s{k}]")
    filt.append("".join(f"[s{k}]" for k in range(len(hooks)))
                + f"amix=inputs={len(hooks)}:normalize=0,apad=whole_dur={total}[out]")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
                           "-map", "[out]", "-ac", "2", "-t", str(total), str(out)])
    print(f"songs: {len(hooks)} hooks at voice {voice:.1f} LUFS {over:+.0f} dB ({'; '.join(levels)}) -> {out}")


if __name__ == "__main__":
    main()
