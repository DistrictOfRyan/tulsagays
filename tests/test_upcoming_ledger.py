"""The list of saved future events (scraper/runner.py manage_upcoming): hand-list copies go, the same source's newer words win.

    python tests/test_upcoming_ledger.py

Why (2026-12-30): four dodgeball rows at the wrong place were taken out of data/manual_events.json and came back from the saved list, and
bowling rows saved before December 10 kept the Equality Center's address after its calendar was being read properly."""
import json
import os
import sys
import tempfile
from datetime import timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scraper import runner  # noqa: E402
from scraper.okeq_calendar import _NOT_EVENT_RX  # noqa: E402


def main():
    tmp = os.path.join(tempfile.mkdtemp(), "upcoming.json")
    real, runner.UPCOMING_LEDGER = runner.UPCOMING_LEDGER, tmp
    monday, sunday = runner._get_week_range()
    later, now = (sunday + timedelta(days=9)).strftime("%Y-%m-%d"), sunday.strftime("%Y-%m-%d")
    row = lambda name, day, venue, source: {"name": name, "date": day, "venue": venue, "source": source, "priority": 1}
    try:
        json.dump([row("Dodgeball", later, "The wrong bar", "manual"), row("Bowling", later, "The Center", "okeq"),
                   row("Drag Brunch", later, "Elote", "eventbrite"), row("Tour", now, "Tulsa Theater", "okeq")], open(tmp, "w", encoding="utf-8"))
        back = runner.manage_upcoming([row("Bowling", later, "The Lanes", "okeq"), row("Drag Brunch", later, "Somewhere else", "facebook"),
                                       row("New hand row", later, "Owen Center", "manual")])
        saved = {e["name"]: e["venue"] for e in json.load(open(tmp, encoding="utf-8"))}
    finally:
        runner.UPCOMING_LEDGER = real
    checks = [("a row taken out of the hand list doesn't come back", "Dodgeball" not in saved),
              ("a row still in the hand list is kept", saved.get("New hand row") == "Owen Center"),
              ("the same source's newer place wins", saved.get("Bowling") == "The Lanes"),
              ("another source doesn't overwrite it", saved.get("Drag Brunch") == "Elote"),
              ("this week's row is brought back", [e["name"] for e in back] == ["Tour"]),
              ("a scout troop's meeting is left out", bool(_NOT_EVENT_RX.search("Girl Scout Troop 7484"))),
              ("a drag show called Boy Scandal is not", not _NOT_EVENT_RX.search("Boy Scandal: a drag revue"))]
    for name, ok in checks:
        print("ok " if ok else "BAD", name)
    print("ALL PASS %d" % len(checks) if all(ok for _, ok in checks) else "FAILED")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
