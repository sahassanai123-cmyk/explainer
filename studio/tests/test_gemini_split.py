"""python -m pytest studio/tests/test_gemini_split.py: cutting one Gemini take into lines."""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[2] / "engine")]
import gemini_tts as voice  # noqa: E402  (split_lines moved to engine/gemini_tts.py)

# pauses measured in a real 10-line Gemini take (2PAC script); the reader paused longest
# (0.73-1.17 s) between lines and shorter inside them
PAUSES = [(1.02, 1.36), (2.26, 2.44), (3.95, 4.32), (5.82, 6.60), (7.35, 7.60), (8.59, 9.18), (11.33, 12.23),
          (13.82, 14.34), (16.18, 16.80), (18.04, 18.88), (20.82, 21.25), (23.19, 24.00), (25.90, 26.18),
          (27.51, 27.95), (28.56, 29.72), (30.54, 30.96), (32.62, 33.03), (34.35, 34.99), (36.44, 37.32),
          (38.92, 39.28), (40.81, 41.14), (41.81, 42.54), (43.52, 43.90), (44.88, 45.27), (45.92, 46.26),
          (47.52, 48.66), (49.58, 50.04), (50.06, 50.23), (51.63, 52.01), (53.50, 53.80), (55.46, 56.26),
          (57.22, 57.55), (59.83, 60.42), (61.90, 62.34)]
SIZES = [73, 66, 102, 80, 71, 106, 74, 64, 86, 108]
# where each line really starts, checked by ear and by speech recognition
STARTS = [0.0, 6.60, 12.23, 18.88, 24.00, 29.72, 37.32, 42.54, 48.66, 56.26]


def test_picks_the_breaks_between_lines():
    spans = voice.split_lines(SIZES, PAUSES, 0.0, 63.80)
    assert [round(a, 2) for a, _ in spans] == STARTS
    assert spans[-1][1] == 63.80


def test_too_few_pauses_cuts_by_characters():
    spans = voice.split_lines([10, 30], [], 0.0, 8.0)
    assert [(round(a, 2), round(b, 2)) for a, b in spans] == [(0.0, 2.0), (2.0, 8.0)]


def test_one_line():
    assert voice.split_lines([12], PAUSES, 0.5, 9.0) == [(0.5, 9.0)]
