"""python -m pytest studio/tests/test_audio_mix.py: the audio tracks' mixer (engine/mix.py), the
model the timeline saves (studio/audio.clean_model) and undo/redo of the history.

Sources are made here as plain tones, so nothing needs a real clip."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

STUDIO = Path(__file__).resolve().parents[1]
ENGINE = STUDIO.parent / "engine"
sys.path.insert(0, str(STUDIO))
sys.path.insert(0, str(ENGINE))
import mix  # noqa: E402

SR = mix.SR


def tone(path, seconds, level=0.5):
    x = np.full((int(seconds * SR), 2), level, dtype=np.float32)  # a flat signal: easy to measure
    mix.write_wav(path, x)
    return path


@pytest.fixture
def clip(tmp_path):
    p = tmp_path / "clip"
    (p / "media" / "audio").mkdir(parents=True)
    voice = tone(tmp_path / "voice.wav", 4, 0.25)
    tone(p / "media" / "audio" / "bed.wav", 2, 0.5)

    def run(audio=None, total=4, made=None):
        s = {"name": "clip", "lines": [{"say": "a"}]}
        if audio is not None:
            s["audio"] = audio
        (p / "script.json").write_text(json.dumps(s), encoding="utf-8")
        x, skipped = mix.mix(p, made or {"@voice": voice}, total)
        return x[:, 0], skipped
    return run


def at(x, t):
    return float(x[int(t * SR)])


def test_without_tracks_the_voice_plays_as_it_is(clip):
    x, skipped = clip()
    assert at(x, 1) == pytest.approx(0.25, abs=1e-3) and skipped == []


def test_a_clip_plays_its_slice_at_its_time_with_its_level_and_track_level(clip):
    tracks = [{"id": "v", "kind": "voice", "name": "v"}, {"id": "m", "kind": "music", "name": "m", "gain": -6}]
    clips = [{"id": "b", "track": "m", "src": "media/audio/bed.wav", "start": 1, "in": 0.5, "dur": 1, "gain": 6}]
    x, _ = clip({"tracks": tracks, "clips": clips})
    assert at(x, 0.5) == 0                                 # the voice was not put on any track
    assert at(x, 1.5) == pytest.approx(0.5, abs=2e-3)      # +6 dB on the clip, -6 dB on the track
    assert at(x, 2.2) == 0                                 # a second long


def test_fades_and_envelope_shape_the_level(clip):
    tracks = [{"id": "m", "kind": "music", "name": "m"}]
    c = {"id": "b", "track": "m", "src": "media/audio/bed.wav", "start": 0, "fade_in": 0.5, "fade_out": 0.5}
    x, _ = clip({"tracks": tracks, "clips": [c]})
    assert at(x, 0) == pytest.approx(0, abs=1e-3)
    assert at(x, 0.25) == pytest.approx(0.25, abs=0.01)   # halfway through a sin² fade
    assert at(x, 1) == pytest.approx(0.5, abs=1e-3)
    assert at(x, 1.99) < 0.01
    c = {"id": "b", "track": "m", "src": "media/audio/bed.wav", "env": [[0, 0], [1, -6.0206]]}
    x, _ = clip({"tracks": tracks, "clips": [c]})
    assert at(x, 1.5) == pytest.approx(0.25, abs=2e-3)    # held at the last point


def test_mute_and_solo(clip):
    tracks = [{"id": "v", "kind": "voice", "name": "v"}, {"id": "m", "kind": "music", "name": "m"}]
    clips = [{"id": "a", "track": "v", "src": "@voice"}, {"id": "b", "track": "m", "src": "media/audio/bed.wav"}]
    x, _ = clip({"tracks": tracks, "clips": clips})
    assert at(x, 1) == pytest.approx(0.75, abs=2e-3)
    x, _ = clip({"tracks": [dict(tracks[0], mute=True), tracks[1]], "clips": clips})
    assert at(x, 1) == pytest.approx(0.5, abs=2e-3)
    x, _ = clip({"tracks": [dict(tracks[0], solo=True), tracks[1]], "clips": clips})
    assert at(x, 1) == pytest.approx(0.25, abs=2e-3)


def test_made_clips_stay_on_their_time_and_missing_files_are_skipped(clip):
    clips = [{"id": "a", "track": "voice", "src": "@voice", "start": 3, "in": 1, "dur": 1},
             {"id": "z", "track": "voice", "src": "media/audio/gone.wav"}]
    x, skipped = clip({"tracks": [{"id": "voice", "kind": "voice", "name": "v"}], "clips": clips})
    assert at(x, 0.5) == 0 and at(x, 1.5) == pytest.approx(0.25, abs=1e-3) and at(x, 2.5) == 0
    assert skipped == ["z"]


def test_files_outside_the_clip_are_refused(clip):
    with pytest.raises(RuntimeError):
        clip({"tracks": [{"id": "m", "kind": "music", "name": "m"}], "clips": [{"id": "b", "track": "m", "src": "../voice.wav"}]})


def test_clean_model_keeps_values_in_range(tmp_path):
    import audio
    data = {"tracks": [{"id": "m", "kind": "weird", "name": "x" * 99, "gain": 99}],
            "clips": [{"id": "b", "track": "m", "src": "@voice", "start": 9, "in": 2, "gain": -999, "fade_in": -1,
                       "env": [[0, 0]] * 500},
                      {"id": "c", "track": "nowhere", "src": "@sfx"}]}
    m = audio.clean_model(data, tmp_path)
    t, c = m["tracks"][0], m["clips"]
    assert t["kind"] == "extra" and t["gain"] == 12 and len(t["name"]) <= 40
    assert len(c) == 1 and c[0]["start"] == 2 and c[0]["gain"] == -60 and c[0]["fade_in"] == 0 and len(c[0]["env"]) <= 200


def test_undo_then_redo_walks_back_and_forth(tmp_path):
    import history
    p = tmp_path / "clip"
    p.mkdir()
    f = p / "script.json"
    f.write_text('{"v": 1}', encoding="utf-8")
    history.snapshot(p, "one")
    f.write_text('{"v": 2}', encoding="utf-8")
    history.snapshot(p, "two")
    f.write_text('{"v": 3}', encoding="utf-8")
    history.undo(p)
    assert json.loads(f.read_text())["v"] == 2
    history.undo(p)
    assert json.loads(f.read_text())["v"] == 1
    history.redo(p)
    assert json.loads(f.read_text())["v"] == 2
    history.redo(p)
    assert json.loads(f.read_text())["v"] == 3
    history.undo(p)
    history.snapshot(p, "new edit")  # a new change empties what was left to redo
    assert history.redo(p) is None
