"""The big nights months ahead come into their own week's list by themselves (2026-12-30).

data/big_dates.json is the list behind /guides/dates-worth-saving.html: each date was read at the organizer's own page, and the
weekly refresh reads it there again and takes it off when the page no longer says so. The usual sources miss some of them
(Rue the Day, the Imperial Court's coronation, a Drag Race tour), so the week's scrape takes them from here too. A show another
source also has is merged by the runner like any other double.

    python scraper/big_dates.py              what would come in, and when
    python scraper/big_dates.py --selftest
"""
import json
import os
import re
import sys

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "big_dates.json")


def clock(text):
    """'7pm, doors 6:30' -> '7:00 PM'; '11am and 1:30pm' -> both; '' -> ''."""
    first = (text or "").split(",")[0]
    return [f"{h}:{m or '00'} {'AM' if ap == 'a' else 'PM'}" for h, m, ap in re.findall(r"\b(\d{1,2})(?::(\d\d))?\s?([ap])\.?m\b", first, re.I)] or [""]


def rows(doc):
    out = []
    for r in doc.get("dates") or []:
        if r.get("list") is False:   # a sign-up deadline or a stream isn't a night out in Tulsa
            continue
        days = r.get("days") or ([] if r.get("end") else [{}])   # a run without its show times waits for the theater's own calendar
        for d in days:
            where = d.get("where", r.get("where") or "")
            street = d.get("street", r.get("street") or "")
            for t in clock(d.get("time", r.get("time"))):
                out.append({"name": d.get("name") or r["name"], "date": d.get("date") or r["date"], "time": t.lower().replace("am", "AM").replace("pm", "PM"),
                            "venue": ", ".join(x for x in (where, street) if x), "description": d.get("what") or r.get("what") or "", "url": r["url"],
                            "source": "manual" if r.get("gay") else "major_tulsa", "priority": 1 if r.get("gay") else 3,
                            "human_verified": {"evidence_url": r["url"], "action": "verified", "by": "read of the organizer's own page", "at": r.get("checked") or "",
                                               "seen": "; ".join(r.get("say") or [])}})
    return out


def scrape():
    try:
        with open(PATH, encoding="utf-8") as f:
            return rows(json.load(f))
    except (OSError, ValueError) as e:
        print(f"[big_dates] not read: {e}")
        return []


def selftest():
    assert clock("7pm, doors 6:30") == ["7:00 PM"] and clock("11am and 1:30pm") == ["11:00 AM", "1:30 PM"] and clock("") == [""] and clock("5:30pm Tulsa time") == ["5:30 PM"]
    base = {"date": "2027-02-28", "name": "Werq the World", "where": "Tulsa Theater", "street": "105 W Reconciliation Way", "time": "8pm, doors 7", "what": "w", "url": "https://t/1",
            "gay": True, "checked": "2026-12-30", "say": ["Feb 28"]}
    got = rows({"dates": [base, dict(base, list=False), dict(base, end="2027-03-07"), dict(base, end="2027-03-02", gay=False, days=[{"date": "2027-03-01", "time": "6pm", "name": "Night one", "where": "OKPOP", "street": ""}])]})
    assert [(g["name"], g["date"], g["time"], g["venue"], g["source"], g["priority"]) for g in got] == [
        ("Werq the World", "2027-02-28", "8:00 PM", "Tulsa Theater, 105 W Reconciliation Way", "manual", 1), ("Night one", "2027-03-01", "6:00 PM", "OKPOP", "major_tulsa", 3)], got
    assert got[0]["human_verified"]["evidence_url"] == "https://t/1"
    real = scrape()
    assert real and all(re.fullmatch(r"\d{4}-\d\d-\d\d", g["date"]) and g["url"].startswith("https://") and "\u2014" not in json.dumps(g, ensure_ascii=False) for g in real)
    print(f"big-dates feed selftest OK, {len(real)} rows ready")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--selftest" in sys.argv:
        selftest()
    else:
        for g in scrape():
            print(g["date"], g["time"] or "no hour", "|", g["name"], "|", g["venue"], "|", g["source"])
