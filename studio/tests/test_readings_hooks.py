"""python -m pytest studio/tests/test_readings_hooks.py: Thai name checks, corrected spellings,
the reading fix that keeps cues in step, and the song hook matcher."""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[2] / "engine")]
import check  # noqa: E402
import checks  # noqa: E402
import hooks  # noqa: E402
from server import swap_words  # noqa: E402


def test_near_miss_ignores_a_cut_syllable():
    # "จากเกาะ" holds "จากเกา", which looks like "จาเมกา" only when the window cuts "ะ" off
    assert checks.near_misses("ชีวิตเด็กจากเกาะจาเมกา", "จาเมกา") == []


def test_near_miss_still_finds_misspellings():
    assert checks.near_misses("บ็อบ มาร์ลีย์ ร้องเพลง", "มาร์เลย์") == ["มาร์ลีย์"]
    assert checks.near_misses("บาร์โคล่า ยิงประตู", "บาโคล่า") == ["บาร์โคล่า"]
    assert checks.near_misses("เจ้าลิเวอร์พลู", "ลิเวอร์พูล") == ["ลิเวอร์พลู"]


def test_corrected_spelling_warns_and_reads_in_thai():
    out = check.corrected_spellings({"say": "ทูพัค ชาเคอร์", "caption": "[ชาเคอร์]"}, {"ชาเคอร์": "ชาคัวร์"}, "line 1")
    assert len(out) == 2
    found = checks.parse_check("WARN  " + out[0])
    assert found[0]["line"] == 1 and "ชาคัวร์" in found[0]["text"] and "เคยแก้" in found[0]["text"]


def test_swap_words_cues_only_keeps_screen_text():
    line = {"caption": "[มาร์ลีย์]", "accentCue": "มาร์ลีย์",
            "scene": {"titleCue": "มาร์ลีย์", "title": "มาร์ลีย์", "media": "media/มาร์ลีย์.jpg",
                      "pills": [{"text": "มาร์ลีย์", "cue": "มาร์ลีย์"}]}}
    swap_words(line, "มาร์ลีย์", "มาร์เลย์", cues_only=True)
    assert line["accentCue"] == line["scene"]["titleCue"] == line["scene"]["pills"][0]["cue"] == "มาร์เลย์"
    assert line["caption"] == "[มาร์ลีย์]" and line["scene"]["title"] == "มาร์ลีย์"


def test_swap_words_spelling_changes_screen_text_not_files():
    line = {"say": "มาร์ลีย์", "caption": "[มาร์ลีย์]", "scene": {"title": "มาร์ลีย์", "media": "media/มาร์ลีย์.jpg",
                                                              "rows": ["บ็อบ มาร์ลีย์"]}}
    swap_words(line, "มาร์ลีย์", "มาร์เลย์")
    assert line["caption"] == "[มาร์เลย์]" and line["scene"]["title"] == "มาร์เลย์"
    assert line["scene"]["rows"] == ["บ็อบ มาร์เลย์"]
    assert line["scene"]["media"] == "media/มาร์ลีย์.jpg"
    assert line["say"] == "มาร์ลีย์"  # say is the caller's, replaced once


def test_hook_matches_misheard_chorus():
    # whisper's Billie Jean: the chorus comes out as "...not my love", the title only in a verse line
    lyrics = [[54.36, 57.0, "She told me her name was Billie Jean"],
              [87.22, 95.0, "You feel the change, not my love She's just a girl"],
              [169.82, 173.0, "The bitter cheese, not my love"]]
    near = hooks.match_hook(lyrics, "Billie Jean is not my lover")
    assert near[0][0] == 87.22


def test_hook_starts_at_the_word_inside_a_long_line():
    ws = [[0.0, "So"], [0.4, "I"], [0.6, "said"], [1.0, "we"], [1.3, "go"], [2.0, "no"], [2.3, "woman"], [2.6, "no"], [2.9, "cry"]]
    lyrics = [[0.0, 3.2, "So I said we go no woman no cry", ws]]
    assert hooks.match_hook(lyrics, "No woman, no cry")[0][0] == 2.0
