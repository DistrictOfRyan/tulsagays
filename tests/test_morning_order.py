"""The morning story follows the page. On December 30, 2026 it still had its own order, and the New Year's weekend story listed
TouchTunes, Eagle bingo and a library potluck while the page led with a drag brunch, a Latin social and a monthly leather night."""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(Path.home() / ".claude" / "scripts")]

import pytest  # noqa: E402

try:
    import morning_story as M  # noqa: E402
except ImportError:                      # story_day.py lives on the owner's computer, not in this repo
    pytest.skip("the story clock is not on this machine", allow_module_level=True)
T = M.T


def row(day, name, venue, time, score, url=""):
    return {"name": name, "venue": venue, "time": time, "date": day, "url": url, "_venue": venue, "_t": T.IM._parse_event_time(time), "_site_score": score}


FRI, SAT, SUN = "2027-01-01", "2027-01-02", "2027-01-03"
ROWS = [row(FRI, "Hangover Ball 2027", "Cain's Ballroom", "7:00 PM", 2, "https://www.cainsballroom.com/x"), row(FRI, "TouchTunes Takeover at Tulsa Eagle", "Tulsa Eagle", "10:00 PM", 5),
        row(FRI, "Doctor Junior @ The Shrine", "The Shrine", "7:00 PM", 2, "https://www.eventbrite.com/e/1"),
        row(SAT, "Saturday Eagle Bingo with Brian", "Tulsa Eagle", "3:00 PM", 5), row(SAT, "Leather Night with Dr Smilo & OkLA", "Tulsa Eagle", "10:00 PM", 5),
        row(SAT, "THE WHITE AFFAIR", "The Dance Place", "7:00 PM", 2, "https://www.eventbrite.com/e/2"), row(SAT, "Vegetarian Society of Tulsa Monthly Potluck", "Martin East Regional Library", "12:00 PM", 2),
        row(SUN, "Shrek Drag Brunch", "Bricktown Comedy Club Tulsa", "2:00 PM", 5, "https://www.bricktowntulsa.com/e"), row(SUN, "Sunday Showdown Open Talent Night", "Club Majestic", "11:00 PM", 5)]
DECK = {"Friday": [{"name": "Hangover Ball 2027"}], "Saturday": [{"name": "Leather Night with Dr Smilo & OkLA"}, {"name": "THE WHITE AFFAIR"}], "Sunday": [{"name": "Shrek Drag Brunch"}, {"name": "Sunday Showdown Open Talent Night"}]}


@pytest.fixture
def week(tmp_path, monkeypatch):
    for part, name, body in (("events", "2026-W53_rendered.json", {"events": ROWS}), ("posts/2026-W53", "slide_manifest.json", {"featured_by_day": DECK})):
        (tmp_path / "data" / part).mkdir(parents=True)
        (tmp_path / "data" / part / name).write_text(json.dumps(body), encoding="utf-8")
    monkeypatch.setattr(T, "ROOT", tmp_path)
    monkeypatch.setattr(T, "rows_from", lambda d, start=0: ([], [dict(r) for r in ROWS if r["date"] == d.isoformat()], len(ROWS)))


def test_the_weekend_is_the_page_s_picks_and_never_the_bars_weekly_nights(week):
    s = M.Set.__new__(M.Set)
    s.day, s.seen = date(2026, 12, 31), []
    got = [[e["name"] for e in rows] for _, rows in s.weekend()]
    assert got == [["Hangover Ball 2027", "Doctor Junior @ The Shrine"], ["Leather Night with Dr Smilo & OkLA", "THE WHITE AFFAIR"], ["Shrek Drag Brunch", "Sunday Showdown Open Talent Night"]]


def test_the_box_is_the_page_s_top_pick(week):
    assert [e["name"] for e in M.Day(date(2027, 1, 2)).picks][:2] == ["Leather Night with Dr Smilo & OkLA", "THE WHITE AFFAIR"]
