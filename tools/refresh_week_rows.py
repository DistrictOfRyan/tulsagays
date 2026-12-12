"""Re-read a handful of the week's own sources into the week file, without a full scrape (round 6, 2026-12-12).

The round-6 design review checked the page against its sources and found rows the week file carried from an older
read, and rows the scrape had lost:

  * EBA Exchange at 9:30 AM: OKEQ's calendar now says 9:00 to 10:00 am;
  * Tulsa Area Prime Timers linked okeq.org/okeq-events/tulsa-area-prime-timers/, a 404; the calendar links the
    group's own site;
  * AFFIRMING linked a Facebook page that asks for a login; the calendar is its listing;
  * OKEQ's Transgender Women's Support Group (Wed Dec 9, 7:00 pm) was merged away into the men's group by the
    scrape's name-ratio dedup (fixed in tools/site_list.opposed_audience);
  * All Souls' Sunday services at "10:00 AM and 11:15 AM": the church lists 9:00 and 11:00, and 10:00 on Dec 13 is
    the members' bylaws meeting (scraper/recurring.py);
  * copy the review caught as invented, now rewritten at its source (scraper/community_groups.py,
    scraper/recurring.py, data/manual_events.json, data/major_tulsa_events.json);
  * Signature Symphony's "Christmas in Tulsa" (Dec 11 and 12, 7:30 PM, VanTrease PACE), missing; now in
    data/major_tulsa_events.json from signaturesymphony.org's own event pages;
  * Tulsa Farmers' Market's 2024 Yuletide Market, listed on Monday Dec 7, 2026 because the generic parser read the
    "Dec 7" tile and gave it this year (scraper/extended_calendars.py now reads the page's machine date);
  * Freedom Oklahoma's Allies Zine session under "Oklahoma City (exact spot emailed after registration)", a place
    the event page never names (scraper/playwright_scrapers.FreedomOklahomaScraper says what the page says).

Each source is re-read with the scraper's own code (OKEQ and Freedom Oklahoma live, read only; the rest from the
repo), and its rows in the week file are reconciled by date and title. Every changed, added or removed row carries a
`refresh` record: the date, the source page, and the old value of every field it changed. Nothing is posted.

  python tools/refresh_week_rows.py 2026-W50 [--offline]
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TODAY = date.today().isoformat()
FIELDS = ("time", "venue", "url", "source_urls", "listing_page", "description", "website_description",
          "source_description")


def week_bounds(wk: str):
    y, w = wk.split("-W")
    monday = datetime.strptime(f"{y}-W{int(w):02d}-1", "%G-W%V-%u").date()
    return monday, monday + timedelta(days=6)


def _norm(s):
    from tools.site_list import norm_name
    return norm_name(s or "")


def _in_week(e, monday, sunday):
    try:
        return monday <= datetime.strptime(e.get("date", ""), "%Y-%m-%d").date() <= sunday
    except ValueError:
        return False


def _better_link(new, old) -> bool:
    from tools.site_list import link_rank
    return bool(new) and (not old or link_rank(new) < link_rank(old))


def reconcile(rows, fresh, *, owns, evidence, log, remove_missing=False, add=lambda f: True, fields=FIELDS,
              inherit=("lgbtq_relevant", "never_feature", "priority")):
    """Bring the week file's rows from one source in line with that source's fresh rows.

    owns(row) -> True for a week-file row this source produced. Rows match on (date, title).

    * A matched row takes the fresh value of each field in `fields` that differs, with three guards learned the
      first time this ran: `source_urls` gains the fresh links and loses none (OKEQ's calendar gives the Gender
      Support Group only its index page, and replacing the list dropped okeq.org/transgender-support/); `url` changes
      only to a better link (tools/site_list.link_rank), never from a ticket page to a calendar index (the
      postponed Second Supper row is matched to its twin by that link); `time` changes only when one row and one
      fresh row share the title that day, and never on a row a round-5 snapshot fix set from another source (OKEQ
      lists Rose Rock's shows an hour before the theatre's own ThunderTix page does).
    * An unmatched fresh row is added when add(fresh) says so, with the flags in `inherit` copied from a row of
      the same source.
    * An unmatched old row is removed only when `remove_missing` (the source is complete for the week, as a rule
      file is).
    Returns the rows list, edited in place."""
    mine = [r for r in rows if owns(r)]
    by_key, fresh_n = {}, {}
    for r in mine:
        by_key.setdefault((r.get("date"), _norm(r.get("name"))), []).append(r)
    for f in fresh:
        k = (f.get("date"), _norm(f.get("name")))
        fresh_n[k] = fresh_n.get(k, 0) + 1
    seen = set()
    sibling = mine[0] if mine else {}
    for f in fresh:
        key = (f.get("date"), _norm(f.get("name")))
        hits = by_key.get(key) or []
        ev = evidence(f)
        if not hits:
            if not add(f):
                log.append({"skipped": f.get("name"), "date": f.get("date"), "time": f.get("time"),
                            "why": "not added: the scrape kept it out or the source says nothing about it",
                            "evidence_url": ev})
                continue
            new = dict(f)
            for k in inherit:
                if k in sibling and k not in new:
                    new[k] = sibling[k]
            new["refresh"] = {"date": TODAY, "added": True, "evidence_url": ev}
            rows.append(new)
            log.append({"added": f.get("name"), "date": f.get("date"), "time": f.get("time"), "evidence_url": ev})
            continue
        for r in hits:
            seen.add(id(r))
            old = {}
            for k in fields:
                if k not in f:
                    continue
                nv = f.get(k)
                if k == "source_urls":
                    have = list(r.get("source_urls") or [])
                    nv = have + [u for u in (nv or []) if u and u not in have]
                if nv in (None, "", []) and k != "venue":
                    continue
                if k == "url" and not _better_link(nv, r.get("url")):
                    continue
                if k == "time":
                    fixed_elsewhere = (r.get("snapshot_fix") or {}).get("evidence_url") not in (None, ev)
                    if len(hits) != 1 or fresh_n.get(key, 0) != 1 or fixed_elsewhere:
                        continue
                if r.get(k) != nv:
                    old[k] = r.get(k)
                    r[k] = nv
            if old:
                r["refresh"] = {"date": TODAY, "evidence_url": ev, "was": old}
                log.append({"changed": r.get("name"), "date": r.get("date"), "was": old,
                            "now": {k: r.get(k) for k in old}, "evidence_url": ev})
    if remove_missing:
        for r in mine:
            if id(r) not in seen and r.get("hide_from_site") is not True:
                hide(r, "no longer produced by its source", evidence(r))
                log.append({"removed": r.get("name"), "date": r.get("date"), "time": r.get("time"),
                            "why": "no longer produced by its source", "evidence_url": evidence(r)})
    return rows


def hide(r, why, evidence_url):
    """Take a row off the page and keep it in the file. The page build brings back any row the first slide deck
    showed and the week file lost (tools/site_list.carry_forward_deck), so a deleted row returns from the deck;
    a row marked hide_from_site is one the build knows was taken off on purpose (the 2024 Yuletide Market did
    exactly that the first time this ran)."""
    r["hide_from_site"] = True
    r["never_feature"] = True
    r.setdefault("refresh", {"date": TODAY})
    r["refresh"].update({"hidden": True, "why": why, "evidence_url": evidence_url})


def okeq_add(f) -> bool:
    """Whether a fresh OKEQ calendar row new to the week file is added. Every one is: a row the calendar describes
    (eight words or more) lists like any other; a bare title with no description and no room is marked
    place_unposted with the note below, so tools/site_list.unplaced puts it under "Place not posted yet" and the
    page never guesses what or where it is (round 7: "MAST", Dec 10, 6:30 to 8:30 pm, was left out entirely)."""
    if len((f.get("source_description") or "").split()) >= 8:
        return True
    if not (f.get("venue") or f.get("location") or "").strip():
        f["place_unposted"] = True
        f["place_note"] = "OKEQ's calendar gives this title and the time, with no description or room"
    return True


def okeq_rows(monday, sunday):
    from scraper.okeq_calendar import OKEQCalendarScraper
    out = [e for e in OKEQCalendarScraper().scrape() if _in_week(e, monday, sunday)]
    for e in out:
        e.setdefault("source_urls", [e.get("url")] if e.get("url") else [])
    return out


def recurring_rows(monday, sunday):
    from scraper import recurring as rc
    real = rc._get_week_dates
    rc._get_week_dates = lambda reference=None: [datetime.combine(monday, datetime.min.time()) + timedelta(days=i)
                                                 for i in range(7)]
    try:
        out = rc.RecurringScraper().scrape()
    finally:
        rc._get_week_dates = real
    for e in out:
        e.setdefault("source_urls", [e.get("url")] if e.get("url") else [])
    return [e for e in out if _in_week(e, monday, sunday)]


def community_rows(monday, sunday):
    from scraper.community_groups import CommunityGroupsScraper
    out = [e for e in CommunityGroupsScraper()._get_recurring_events() if _in_week(e, monday, sunday)]
    return out


def file_rows(path, monday, sunday):
    data = json.load(open(os.path.join(ROOT, path), encoding="utf-8"))
    return [e for e in data if isinstance(e, dict) and _in_week(e, monday, sunday)]


def freedom_rows(monday, sunday):
    from scraper.playwright_scrapers import FreedomOklahomaScraper
    s = FreedomOklahomaScraper()
    data = s.fetch_json(s.FEED_URL)
    if not isinstance(data, dict):
        raise RuntimeError("Freedom Oklahoma's JSON feed did not answer")
    return [e for e in s.parse_feed(data) if _in_week(e, monday, sunday)]


def farmers_rows(monday, sunday):
    from scraper.extended_calendars import ExtendedCalendarsScraper
    s = ExtendedCalendarsScraper()
    got = s._scrape_site("https://www.tulsafarmersmarket.org/upcoming-events", "Tulsa Farmers' Market", False)
    return [e for e in got if _in_week(e, monday, sunday)]


def refresh(wk, offline=False):
    path = os.path.join(ROOT, "data", "events", f"{wk}_all.json")
    week = json.load(open(path, encoding="utf-8"))
    rows = week["events"] if isinstance(week, dict) else week
    monday, sunday = week_bounds(wk)
    log = []

    def same(src):
        return lambda r: r.get("source") == src

    # rule files and our own data files: complete for the week, so a row they no longer make leaves
    # a weekly rule's rows reach the week file through the scrape's dedup and yield rules, which drop the ones a
    # venue's own dated post or another source already covers; only a rule that is new or renamed adds a row
    rec = recurring_rows(monday, sunday)
    renamed = {"All Souls: The Point Humanist Service", "All Souls Unitarian Sunday Service"}
    reconcile(rows, rec, owns=lambda r: r.get("source") == "recurring", log=log,
              add=lambda f: f.get("name") in renamed,
              evidence=lambda e: e.get("url") or "scraper/recurring.py")
    # the rule this replaced: its one row said "10:00 AM and 11:15 AM"
    for r in list(rows):
        if (r.get("source") == "recurring" and r.get("name") == "All Souls Unitarian Sunday Services"
                and r.get("hide_from_site") is not True):
            hide(r, "replaced by the 9:00 and 11:00 services", "https://allsoulschurch.org/visiting")
            log.append({"removed": r.get("name"), "date": r.get("date"), "time": r.get("time"),
                        "why": "scraper/recurring.py replaced this rule with the 9:00 and 11:00 services the church "
                               "lists", "evidence_url": "https://allsoulschurch.org/visiting"})
    reconcile(rows, community_rows(monday, sunday), owns=lambda r: r.get("source") == "community_groups", log=log,
              add=lambda f: False, evidence=lambda e: e.get("url") or "scraper/community_groups.py")
    # the same weekly rules reach the week file merged into another source's row (the Prime Timers row is OKEQ's,
    # and it kept the community rule's dead link in source_urls); a dead link from a rule leaves those rows too
    reconcile(rows, file_rows("data/manual_events.json", monday, sunday), owns=same("manual"), log=log,
              add=lambda f: False,
              fields=("time", "venue", "url", "description", "website_description"),
              evidence=lambda e: (e.get("human_verified") or {}).get("evidence_url") or e.get("url") or "data/manual_events.json")
    mj = file_rows("data/major_tulsa_events.json", monday, sunday)
    for e in mj:
        e.setdefault("source", "major_tulsa")
        e.setdefault("community_event", True)
        e.setdefault("lgbtq_relevant", False)
    # a curated entry new to the week file (no row of that title on any day) is added; one the scrape already
    # handled (collapsed into one card, or kept out) is not re-added
    titles = {_norm(r.get("name")) for r in rows}
    reconcile(rows, mj, owns=same("major_tulsa"), log=log, add=lambda f: _norm(f.get("name")) not in titles,
              fields=("time", "venue", "url", "description", "website_description"),
              evidence=lambda e: e.get("evidence_url") or e.get("url") or "data/major_tulsa_events.json")
    if not offline:
        # a new OKEQ row is added: one the calendar describes lists; a bare title with no words and no room ("MAST",
        # Dec 10) is added marked place_unposted, so the page notes it instead of listing it (round 7)
        reconcile(rows, okeq_rows(monday, sunday), owns=same("okeq"), log=log,
                  add=okeq_add,
                  fields=("time", "url", "source_urls", "listing_page", "source_description"),
                  evidence=lambda e: e.get("listing_page") or "https://okeq.org/event-calendar/")
        reconcile(rows, freedom_rows(monday, sunday), owns=same("freedom_oklahoma"), log=log, add=lambda f: False,
                  fields=("time", "venue", "url", "description"),
                  evidence=lambda e: e.get("url") or "https://www.freedomoklahoma.org/events")
        reconcile(rows, farmers_rows(monday, sunday),
                  owns=lambda r: "tulsafarmersmarket.org" in (r.get("url") or ""), log=log, remove_missing=True,
                  add=lambda f: False,
                  evidence=lambda e: "https://www.tulsafarmersmarket.org/upcoming-events")
    # a dead rule link carried on a merged row: drop it from source_urls when the rule itself no longer gives it
    dead = {"https://okeq.org/okeq-events/tulsa-area-prime-timers/"}
    for r in rows:
        su = [u for u in (r.get("source_urls") or []) if u not in dead]
        if su != list(r.get("source_urls") or []):
            log.append({"changed": r.get("name"), "date": r.get("date"), "was": {"source_urls": r.get("source_urls")},
                        "now": {"source_urls": su}, "evidence_url": "a 404 on 2026-12-12; scraper/community_groups.py"})
            r.setdefault("refresh", {"date": TODAY, "was": {}})["was"].setdefault("source_urls", r.get("source_urls"))
            r["source_urls"] = su
    # the scrape-time welcome rules still apply to anything added
    from scraper.welcome import unwelcoming_reason
    for r in list(rows):
        if (r.get("refresh") or {}).get("added") and unwelcoming_reason(r) and r.get("hide_from_site") is not True:
            hide(r, unwelcoming_reason(r), (r.get("refresh") or {}).get("evidence_url"))
            log.append({"dropped_added": r.get("name"), "why": unwelcoming_reason(r)})
    real = [x for x in log if "skipped" not in x]
    if isinstance(week, dict) and real:
        week["total_events"] = len(rows)
        week.setdefault("refreshed", []).append({"date": TODAY, "tool": "tools/refresh_week_rows.py", "log": log})
    json.dump(week, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return log


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        raise SystemExit("usage: python tools/refresh_week_rows.py <week key, e.g. 2026-W50> [--offline]")
    out = refresh(args[0], offline="--offline" in sys.argv)
    for x in out:
        print(json.dumps(x, ensure_ascii=False, default=str)[:400])
    print(f"[refresh] {args[0]}: {sum('skipped' not in x for x in out)} change(s), "
          f"{sum('skipped' in x for x in out)} source row(s) left out")
