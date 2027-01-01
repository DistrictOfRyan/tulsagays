"""The edited day: which three lead it, and what their headlines say (data/daily/<date>.json).

2026-12-31, the owner: "it looks like we're still just posting bar events. The posts, especially on Tulsa, are very dry and boring. It just
says 'New Year's, New Year's' at different bars. Got to be better than that." A day was ranked by how gay its venue is, so bars won, and
the biggest type on a slide was the event's own name.

An editor outside this repo writes one file a day: three different kinds of outing (one bar night at most, something that isn't nightlife
whenever there is one), each with a headline that says why to go, every claim held against the event's own page by a second reader. The page's
three, Monday's slides, Tuesday's newsletter and the daily stories all read that file, so they lead with the same three. No file, or one
that was never checked: the old order decides. One of the three called off: the others stay and the old order fills the place. Nothing here
can stop a post.

    python tools/day_plan.py 2027-01-05        what the plan for a day says
    python tools/day_plan.py --selftest
"""
from __future__ import annotations

import json
import os
import re
import sys

START = "2027-01-04"   # the first week whose slides are drawn from a plan. Before it the plans are for the stories alone: the slides were out already.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEAK = re.compile(r"(?i)\b(vibes?|unforgettable|don'?t miss|must[- ]see|get ready|something for everyone|got your name on it|main character)\b")


def load(iso: str, root: str = ROOT) -> dict | None:
    if iso < START:
        return None
    try:
        plan = json.load(open(os.path.join(root, "data", "daily", f"{iso}.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return None
    picks = plan.get("picks") or []
    good = plan.get("checked") and plan.get("date") == iso and 2 <= len(picks) <= 3 and all(p.get("hook") and p.get("line") and p.get("id") and not WEAK.search(p["hook"] + " " + p["line"]) for p in picks)
    return plan if good else None


def raw_name(pick: dict) -> str:
    """The id is date|name|venue, with the name as the week file has it (a name may hold a bar itself)."""
    return pick["id"].split("|", 1)[1].rpartition("|")[0]


def picks(iso: str, rows: list, usable=lambda e: True, root: str = ROOT) -> list:
    """[(row, pick)], the day's lead first, without what can't be shown any more; [] when there is no plan."""
    plan, out = load(iso, root), []
    if not plan:
        return []
    for p in plan["picks"]:
        name, place = raw_name(p), p["id"].rpartition("|")[2].lower()
        same = [e for e in rows if e.get("name") == name and e.get("date", iso) == iso]
        e = next((x for x in same if place and place.split(",")[0] in (x.get("venue") or "").lower()), same[0] if same else None)
        if e is not None and usable(e) and not any(e is x for x, _ in out):
            out.append((e, p))
    return out


def selftest() -> int:
    import tempfile
    day = "2027-01-05"
    rows = [{"name": "Two-Step | Lessons", "date": day, "venue": "LaFortune Park"}, {"name": "Bird Day", "date": day, "venue": "Gathering Place"}, {"name": "Karaoke", "date": day, "venue": "Tulsa Eagle, 1338 E 3rd St"},
            {"name": "Karaoke", "date": day, "venue": "Elote Cafe"}]
    plan = {"date": day, "checked": "2027-01-04T04:00", "picks": [{"id": f"{day}|Two-Step | Lessons|LaFortune Park", "hook": "Two left feet? Bring them both.", "line": "No partner needed, fifteen dollars."},
                                                                 {"id": f"{day}|Bird Day|Gathering Place", "hook": "The birds get a day. Go fuss.", "line": "Free for everybody."},
                                                                 {"id": f"{day}|Karaoke|Tulsa Eagle", "hook": "Your shower solo deserves a pro.", "line": "KJ G-Ray runs it."}]}
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "data", "daily"))
        put = lambda **kw: json.dump(dict(plan, **kw), open(os.path.join(t, "data", "daily", f"{day}.json"), "w", encoding="utf-8"))
        put()
        got = picks(day, rows, root=t)
        tests = [("the plan's three, lead first", [e["name"] for e, _ in got] == ["Two-Step | Lessons", "Bird Day", "Karaoke"]),
                 ("two rows of one name: the one at the plan's place", got[2][0]["venue"].startswith("Tulsa Eagle")),
                 ("each brings its headline", got[0][1]["hook"].startswith("Two left feet")),
                 ("one of them called off: the other two stay", [e["name"] for e, _ in picks(day, rows, usable=lambda e: e["name"] != "Bird Day", root=t)] == ["Two-Step | Lessons", "Karaoke"]),
                 ("one of them gone from the list: the other two stay", [e["name"] for e, _ in picks(day, rows[1:], root=t)] == ["Bird Day", "Karaoke"])]
        put(checked="")
        tests.append(("a plan nobody checked isn't used", picks(day, rows, root=t) == []))
        put(date="2027-01-06")
        tests.append(("another day's plan isn't used", picks(day, rows, root=t) == []))
        put(picks=[dict(plan["picks"][0], hook="An unforgettable night")] + plan["picks"][1:])
        tests.append(("a stock phrase isn't used", picks(day, rows, root=t) == []))
        d = "2027-01-02"
        json.dump(dict(plan, date=d), open(os.path.join(t, "data", "daily", f"{d}.json"), "w", encoding="utf-8"))
        tests.append(("a week whose slides are out already keeps its picks", picks(d, [dict(r, date=d) for r in rows], root=t) == []))
        tests.append(("no file: the old order decides", picks("2027-01-09", rows, root=t) == []))
    for name, ok in tests:
        print("ok  " if ok else "FAIL", name)
    print("day_plan selftest " + ("OK" if all(ok for _, ok in tests) else "FAILED"))
    return 0 if all(ok for _, ok in tests) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    p = load(sys.argv[1]) if len(sys.argv) > 1 else None
    print("\n".join(f"{x['hook']}  [{raw_name(x)}]  {x['line']}" for x in p["picks"]) if p else "no plan for that day")
