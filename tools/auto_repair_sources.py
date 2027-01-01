#!/usr/bin/env python3
"""Self-repairing scrapers - auto-recover a rendered_sites spec that broke.

When the health guard flags a rendered_sites source JUNK/DEAD, the usual cause
is a DOM change (a venue renamed its event-card class, or switched to JSON-LD).
This tool re-renders the page and re-derives a working extraction by trying, in
order: (1) JSON-LD on the rendered HTML, (2) a library of known-good event-card
selector patterns (the ones proven across our live specs), (3) a generic
"repeating block with a <time> tag" heuristic. If any yields >=1 UPCOMING event it
hot-fixes the spec in data/rendered_site_specs.json (after backing it up) and
verifies. If nothing works, it escalates the source to the blocked-on-the owner
registry (which the guard surfaces on the TODAY dashboard).

Most breakage fixes itself overnight; the owner only sees the genuinely unfixable.

Usage:
  python tools/auto_repair_sources.py                 # repair specs the guard marked broken
  python tools/auto_repair_sources.py --all-enabled    # re-test every enabled spec, repair any yielding 0
  python tools/auto_repair_sources.py --spec "BOK"     # repair one spec by name substring
  python tools/auto_repair_sources.py --dry-run        # show repairs without writing
  python tools/auto_repair_sources.py --selftest       # offline proof, no network
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scraper.rendered_sites import RenderedSitesScraper, SPECS_FILE, _load_specs
from scraper.base import BaseScraper

HEALTH_FILE = REPO / "data" / "scraper_health.json"

# Known-good event-card patterns, harvested from the specs that work today.
# Each: (container, title, date, date_attr, date_format). date_attr/None.
SELECTOR_LIBRARY = [
    (".event-card", ".event-card__title", ".event-card__info", None, "auto"),
    ("article.eventlist-event", "h1.eventlist-title", "time.event-date", "datetime", "iso"),
    (".eventlist-event", ".eventlist-title", "time.event-date", "datetime", "iso"),
    (".rhpSingleEvent", "#eventTitle", ".singleEventDate", None, "auto"),
    (".eventItem", "h3.title", ".m-date__singleDate", None, "auto"),
    (".events-item", ".event-card-title", ".event-date", None, "%b %d, %Y"),
    (".event", ".event-title", "time", "datetime", "iso"),
    ("[class*='event-card']", "h2, h3, .title", "time, .date", "datetime", "iso"),
    ("article", "h2, h3", "time", "datetime", "iso"),
    ("li[class*='event']", "h3, h2, a", "time, .date", "datetime", "iso"),
]


def _dated(events):
    return [e for e in events if len(e.get("date", "")) == 10 and e["date"][:4].isdigit()]


def _upcoming(events, today=None):
    """Dated events that are today or later (or still running, by end_date).

    2027-01-01: a repair used to pass on any dated event. Philbrook's calendar was
    empty for the holidays, and the repair "fixed" it by switching to a leftover
    JSON-LD block whose ten events were all from April and May 2026, so the source
    read healthy while it could never yield a usable event."""
    today = today or datetime.now().strftime("%Y-%m-%d")
    return [e for e in _dated(events) if max(e["date"], (e.get("end_date") or "")[:10]) >= today]


def repair_spec(s: RenderedSitesScraper, spec: dict):
    """Return a repaired spec dict (with working strategy/selectors) or None."""
    html = s._render(spec["url"], spec.get("wait_until", "networkidle"),
                     spec.get("wait_ms", 2500))
    if not html:
        return None
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")

    # 1. JSON-LD (the venue may have added structured data)
    jl = s._extract_json_ld_from_soup(soup, spec["name"], int(spec.get("priority", 2)))
    if _upcoming(jl):
        out = dict(spec)
        out.update({"strategy": "json_ld", "enabled": True})
        for k in ("container", "title", "date", "date_attr", "date_format"):
            out.pop(k, None)
        return out

    # 2. Known-good selector library
    for container, title, date_sel, date_attr, date_fmt in SELECTOR_LIBRARY:
        trial = dict(spec)
        trial.update({"strategy": "dom", "container": container, "title": title,
                      "date": date_sel, "date_format": date_fmt})
        if date_attr:
            trial["date_attr"] = date_attr
        else:
            trial.pop("date_attr", None)
        got = _upcoming(s._extract_dom(html, trial))
        if len(got) >= 1:
            trial["enabled"] = True
            return trial

    # 3. Generic heuristic: repeating ancestor of <time datetime> tags
    times = soup.select("time[datetime]")
    if len(times) >= 2:
        # the common parent class of the time tags' grandparent is the card
        for t in times[:1]:
            anc = t.find_parent()
            for _ in range(3):
                if anc is None:
                    break
                cls = anc.get("class")
                if cls:
                    trial = dict(spec)
                    trial.update({"strategy": "dom", "container": "." + ".".join(cls[:1]),
                                  "title": "h1, h2, h3, a", "date": "time", "date_attr": "datetime",
                                  "date_format": "iso", "enabled": True})
                    if _upcoming(s._extract_dom(html, trial)):
                        return trial
                anc = anc.find_parent()
    return None


def _broken_from_health():
    if not HEALTH_FILE.exists():
        return []
    try:
        data = json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    names = []
    for r in data.get("results", []):
        src = r.get("source", "")
        if src.startswith("rendered_sites/") and r.get("status") in ("JUNK", "DEAD"):
            names.append(src.split("/", 1)[1])
    return names


def _selftest() -> int:
    """Offline replay of the 2027-01-01 Philbrook false repair, both directions."""
    empty = ('<div class="events-wrapper"><div class="w-dyn-empty">No Events found</div></div>')
    card = ('<div class="events-wrapper"><div class="events-item"><h3 class="event-card-title">Art Talk'
            '</h3><div class="event-date">%s</div></div></div>')
    ld = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"Event",'
          '"name":"Storytime at Philbrook","startDate":"%s"}</script>')
    spec = {"name": "Philbrook Museum", "url": "https://x", "strategy": "dom", "container": ".events-item",
            "title": ".event-card-title", "date": ".event-date", "date_format": "%b %d, %Y",
            "empty_selector": ".events-wrapper .w-dyn-empty", "empty_text": "No Events found"}
    bare = {k: v for k, v in spec.items() if not k.startswith("empty_")}
    fails = []

    def ck(label, cond):
        print(f"  [{'ok' if cond else 'FAIL'}] {label}")
        if not cond:
            fails.append(label)

    s = RenderedSitesScraper()

    def page(html):
        s._render = lambda *a, **k: html

    def idle(html, sp):
        page(html)
        evs = s._scrape_spec(sp)
        return not evs and s.last_read.get("ok") is True and s.last_read.get("items") == 0

    page(empty + ld % "2026-05-06T09:30:00")
    ck("the stale block does parse, so the test is real",
       len(_dated(s._scrape_spec({**bare, "strategy": "json_ld"}))) == 1)
    ck("JSON-LD holding only past events is not a repair", repair_spec(s, bare) is None)
    page(ld % "2099-05-06T09:30:00")
    ck("JSON-LD holding an upcoming event is a repair",
       (repair_spec(s, bare) or {}).get("strategy") == "json_ld")
    page(card % "Jan 5, 2099")
    ck("a library selector with an upcoming event is a repair",
       (repair_spec(s, {**bare, "container": ".gone"}) or {}).get("container") == ".events-item")
    page(card % "Jan 5, 2020")
    ck("a library selector with only past events is not", repair_spec(s, {**bare, "container": ".gone"}) is None)
    ck("a run still open by end_date counts as upcoming",
       len(_upcoming([{"date": "2026-10-01", "end_date": "2027-03-01"}], "2027-01-01")) == 1)
    ck("the site's own empty message reads as idle", idle(empty, spec))
    ck("without the spec keys the same page is not idle", not idle(empty, bare))
    ck("a page with neither cards nor the message is not idle", not idle("<div>redesigned</div>", spec))
    ck("cards that fail to parse are not idle",
       not idle(empty + '<div class="events-item">x</div>', spec))
    print("SELFTEST PASS" if not fails else f"SELFTEST FAIL ({len(fails)})")
    return 1 if fails else 0


def main():
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    ap = argparse.ArgumentParser()
    ap.add_argument("--all-enabled", action="store_true")
    ap.add_argument("--spec", help="repair specs whose name contains this")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    specs = _load_specs()
    by_name = {s["name"]: s for s in specs}

    if args.spec:
        targets = [n for n in by_name if args.spec.lower() in n.lower()]
    elif args.all_enabled:
        targets = [s["name"] for s in specs
                   if s.get("enabled", True) and s.get("strategy") != "dead"]
    else:
        targets = _broken_from_health()
    if not targets:
        print("[auto-repair] no broken rendered_sites specs to repair.")
        return

    s = RenderedSitesScraper()
    repaired, escalated, still_ok = [], [], []
    try:
        for name in targets:
            spec = by_name.get(name)
            if not spec:
                continue
            # 2026-11-06: an API or iCal spec (json/ical) is read from a feed, not a
            # page layout, so re-deriving DOM selectors can only replace a correct
            # spec with a worse guess. Leave those for a person to re-point.
            # 2026-12-01: "elfsight" (TulsaGo's widget API) is a feed reader too.
            if spec.get("strategy") in ("json", "ical", "elfsight"):
                escalated.append(name)
                continue
            # Confirm it's actually broken right now (skip ones still working).
            current = _dated(s._scrape_spec(spec)) if spec.get("strategy") != "dead" else []
            read = getattr(s, "last_read", {}) or {}
            if current or (spec.get("strategy") != "dead" and read.get("ok")
                           and read.get("items") == 0):  # the site says nothing is scheduled
                still_ok.append(name)
                continue
            fixed = repair_spec(s, spec)
            if fixed:
                # Verify the repaired spec yields upcoming events.
                got = _upcoming(s._scrape_spec(fixed))
                if got:
                    repaired.append((name, fixed.get("strategy"), len(got)))
                    if not args.dry_run:
                        for i, sp in enumerate(specs):
                            if sp["name"] == name:
                                fixed["note"] = (sp.get("note", "") +
                                                 f" | auto-repaired {datetime.now():%Y-%m-%d}").strip()
                                specs[i] = fixed
                                break
                    continue
            # 2026-11-06: no longer filed to the blocked-on-the owner registry. A
            # scraper that needs re-pointing is fleet work, not his: the vault task
            # (task-runner/tasks/tulsagays_auto_repair.py) files each "! ESCALATED"
            # line below into the fleet repair queue.
            escalated.append(name)
    finally:
        s._close_browser()

    if repaired and not args.dry_run:
        # Backup then write.
        bak = SPECS_FILE.with_suffix(".json.bak")
        try:
            bak.write_text(SPECS_FILE.read_text(encoding="utf-8"), encoding="utf-8")
        except Exception:
            pass
        SPECS_FILE.write_text(json.dumps(specs, indent=2), encoding="utf-8")

    print(f"[auto-repair] {'DRY RUN -- ' if args.dry_run else ''}"
          f"repaired {len(repaired)}, escalated {len(escalated)}, still-ok {len(still_ok)}")
    for name, strat, n in repaired:
        print(f"  + REPAIRED {name} -> {strat} ({n} upcoming events)")
    for name in escalated:
        print(f"  ! ESCALATED {name} -> fleet repair queue (needs a person to re-point the spec)")


if __name__ == "__main__":
    main()
