"""Saving the names box respells near-misses in the script (checks.fix_names, editing.follow_cues)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from checks import fix_names  # noqa: E402
from editing import follow_cues  # noqa: E402

NAMES = ["Bon Jovi", "บอน โจวี่", "Jon Bon Jovi", "จอน บอน โจวี่", "จอน", "John Bongiovi", "Bongiovi", "บองจีโอวี"]


def fixed(text):
    return fix_names(text, NAMES)[0]


def test_respells_near_miss():
    assert fixed("กลายเป็น บอน โจวี") == "กลายเป็น บอน โจวี่"
    assert fixed("จอน บอง โจวี่ เกิด") == "จอน บอน โจวี่ เกิด"
    assert fixed("Bon Jovy live") == "Bon Jovi live"


def test_shorter_listed_name_is_not_a_misspelled_longer_one():
    # "น บอน โจวี่" looks like "จอน บอน โจวี่"; it was turned into "กลายเป็จอน บอน โจวี่"
    assert fixed("กลายเป็น บอน โจวี่") == "กลายเป็น บอน โจวี่"


def test_other_listed_spellings_stay():
    assert fixed("ชื่อจริง John Bongiovi หรือ Bongiovi") == "ชื่อจริง John Bongiovi หรือ Bongiovi"
    assert fixed("จอน บองจีโอวี เด็กหนุ่ม") == "จอน บองจีโอวี เด็กหนุ่ม"


def test_saving_twice_changes_nothing_more():
    for t in ["กลายเป็น บอน โจวี", "จอนบอนโจวี่", "บอน โจวี วงร็อก"]:
        once = fixed(t)
        assert fixed(once) == once


def test_cues_follow_the_new_spelling():
    line = {"say": "กลายเป็น บอน โจวี่", "accentCue": "กลายเป็น บอน โจวี",
            "scene": {"pills": [{"cue": "บอน โจวี่"}], "momentCue": "กลายเป็น"}}
    follow_cues(line, line["say"], [("บอน โจวี", "บอน โจวี่")])
    assert line["accentCue"] == "กลายเป็น บอน โจวี่"
    assert line["scene"]["pills"][0]["cue"] == "บอน โจวี่"
    assert line["scene"]["momentCue"] == "กลายเป็น"
