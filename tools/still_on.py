"""Is everything we list for the rest of this week still on? Every morning but Monday and Friday (2026-12-31).

The week is read on Monday and again on Wednesday at 5 PM. A night called off in between, or on Saturday, stayed on the page.

  python tools/still_on.py              open every page again and say what changed; the site stays as it is
  python tools/still_on.py --publish    put it right, if every check passes
  python tools/still_on.py --selftest   no network

  called off   its own page, or the Equality Center's calendar, says cancelled or postponed: the row says so in its name
  moved        its own page has another day or hour than the last time we looked
  new          the Equality Center's calendar has it now and we don't
A page that disagreed with us before is left alone: a person has seen that one. Nothing goes up from Thursday evening through Friday.
"""
import copy
import json
import os
import re
import sys
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "scraper")]
import config  # noqa: E402
from tools import verify_week_truth as TRUTH  # noqa: E402

OFF = re.compile(r"^\W*(?:cancell?ed|postponed)\W+", re.I)
MOST = 10  # more than this in one morning is a page that changed its layout, not a bad week


def plain(name):
    return re.sub(r"\W+", " ", OFF.sub("", name or "").lower()).strip()


def last_look(wk):
    """What each row's page said the last time: {(name, date, url): verdict}."""
    try:
        with open(os.path.join(ROOT, "data", "posts", wk, "truth_report.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}

    def walk(x):
        if isinstance(x, dict):
            if x.get("verdict") and x.get("url"):
                out[(plain(x.get("name")), x.get("date"), x["url"])] = x["verdict"]
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(d)
    return out


def changed(rows, before):
    """The rows whose own page says something new. A cancellation always counts; another day or hour only when the page agreed with us before."""
    return [r for r in rows if r["verdict"] == "called_off" or r["verdict"] in ("date_mismatch", "time_mismatch") and before.get((plain(r["name"]), r["date"], r["url"])) == "ok"]


def center(events, cal, today):
    """(our Equality Center rows its calendar calls off, its rows we don't have)."""
    ours = [e for e in events if (e.get("source") or "").startswith("okeq") and e.get("date", "") >= today]
    cal = [c for c in cal if c["date"] >= today]
    off = [(e, c) for e in ours for c in cal if c["date"] == e["date"] and plain(c["name"]) == plain(e["name"]) and OFF.search(c["name"]) and not OFF.search(e["name"])]
    known = {(e.get("date"), plain(e.get("name"))) for e in events}
    return off, [c for c in cal if (c["date"], plain(c["name"])) not in known and not OFF.search(c["name"])]


def main():
    from scraper import community_local as LOCAL
    from scraper import runner
    from scraper.okeq_calendar import OKEQCalendarScraper
    from scraper.venue_overrides import apply_venue_overrides, drop_wrong_rows
    from tools import take_submissions as TS
    put, now = "--publish" in sys.argv, datetime.now()
    if put and (now.weekday() == 0 or TS.quiet(now)):
        print("still on: skipped, %s" % (TS.quiet(now) or "Monday reads everything again by itself"))
        return 0
    wk, today = config.current_week_key(), date.today().isoformat()
    path = os.path.join(config.EVENTS_DIR, "%s_all.json" % wk)
    original = open(path, encoding="utf-8").read()
    box, events = TRUTH._events_container(path)
    coming = [e for e in events if e.get("date", "") >= today and not e.get("hide_from_site") and not runner._is_cancelled(e)]
    was = {id(e): copy.deepcopy(e) for e in coming}
    res = TRUTH.audit(coming)
    unread = sum(r["reason"].startswith("fetch failed") for r in res["rows"])
    res["rows"] = changed(res["rows"], last_look(wk))
    try:
        cal = OKEQCalendarScraper().scrape()
    except Exception as e:  # noqa: BLE001
        cal = []
        print("the Equality Center's calendar was not read: %s" % str(e)[:120])
    week_end = date.fromisocalendar(*[int(x) for x in wk.split("-W")], 7).isoformat()
    off, new = center(events, [c for c in cal if c["date"] <= week_end], today)
    new = apply_venue_overrides(drop_wrong_rows(new)) or []
    print("%d rows still to come, %d pages opened (%d not read), %d days on the Equality Center's calendar" % (len(coming), res["checked_urls"], unread, len({c["date"] for c in cal})))
    if len(res["rows"]) + len(off) > MOST:
        print("still on: %d changes in one morning, more than a real week has. Nothing touched:" % (len(res["rows"]) + len(off)))
        for r in res["rows"]:
            print("  %s %s | %s" % (r["date"], r["name"], r["reason"]))
        return 1
    TRUTH.apply_fixes(res)
    for e, c in off:
        e["name"], e["never_feature"], e["truth_fixed"] = "(Cancelled) " + e["name"], True, "the Equality Center's calendar: %s" % c["name"]
    said = ["%s %s -> %s | %s" % (was[id(e)]["date"], was[id(e)]["name"], "hidden, it moved out of this week" if e.get("hide_from_site") else "%s %s %s" % (e["date"], e.get("time") or "", e["name"]),
                                 e.get("truth_fixed") or e.get("_truth_verdict") or "") for e in coming if e != was[id(e)] and (e["name"], e["date"], e.get("time"), e.get("hide_from_site")) != tuple(
                                     was[id(e)].get(k) for k in ("name", "date", "time", "hide_from_site"))]
    for x in said:
        print("  changed  " + x)
    if not put:
        for e in new:
            print("  new      %s %s | %s | %s" % (e["date"], e.get("time") or "", e["name"], e.get("venue") or ""))
        print("still on: %d changed, %d new at the Equality Center (nothing changed on the site)" % (len(said), len(new)))
        return 0
    if said:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(box, f, ensure_ascii=False, indent=2)
    added = LOCAL.add_now(path, new) if new else []
    for n in added:
        print("  new      " + n)
    if not said and not added:
        print("still on: nothing to change")
        return 0
    ok, _, what = TS.publish([], "This week, read again: %d changed, %d new at the Equality Center" % (len(said), len(added)))
    if not ok:
        with open(path, "w", encoding="utf-8") as f:  # the week goes back to what the page shows
            f.write(original)
    print("still on: %s, %d changed, %d new, %s" % ("PUT RIGHT" if ok else "NOT PUBLISHED", len(said), len(added), what))
    return 0 if ok else 1


def selftest():
    row = lambda n, d, s="okeq": {"name": n, "date": d, "source": s}
    ours = [row("Queer Crafters Club", "2026-12-31"), row("(Canceled) AFFIRMING", "2027-01-01"), row("Gender Support Group", "2026-12-30"), row("Queer Crafters Club", "2027-01-02", "eventbrite")]
    cal = [row("(Canceled) Queer Crafters Club", "2026-12-31"), row("(Canceled) AFFIRMING", "2027-01-01"), row("Gender Support Group", "2026-12-30"), row("New Year Potluck", "2027-01-02"), row("(Cancelled) TTRPGs", "2027-01-02")]
    off, new = center(ours, cal, "2026-12-30")
    v = lambda verdict, name="Crawl", date="2026-12-31", url="https://x.org/c": {"verdict": verdict, "name": name, "date": date, "url": url}
    ok = [("the calendar's cancellation reaches our row, once", [e["name"] for e, _ in off] == ["Queer Crafters Club"] and off[0][0]["date"] == "2026-12-31"),
          ("a night it added is new, a cancelled one isn't", [e["name"] for e in new] == ["New Year Potluck"]),
          ("yesterday is left alone", center(ours, cal, "2027-01-03") == ([], [])),
          ("a cancelled page counts whatever it said before", len(changed([v("called_off")], {})) == 1),
          ("a moved hour counts when the page agreed before", len(changed([v("time_mismatch")], {("crawl", "2026-12-31", "https://x.org/c"): "ok"})) == 1),
          ("a page a person already overruled is left alone", changed([v("time_mismatch")], {("crawl", "2026-12-31", "https://x.org/c"): "time_mismatch"}) == [] and changed([v("time_mismatch")], {}) == []),
          ("the same night with and without its mark", plain("(Canceled) AFFIRMING") == plain("Affirming"))]
    for n, g in ok:
        print("ok  " if g else "FAIL", n)
    print("still_on: %d of %d right" % (sum(g for _, g in ok), len(ok)))
    return 0 if all(g for _, g in ok) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(selftest() if "--selftest" in sys.argv else main())
