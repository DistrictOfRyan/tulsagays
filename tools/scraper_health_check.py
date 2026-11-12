#!/usr/bin/env python3
"""Scraper health guard - detects SILENTLY broken TulsaGays scrapers.

A scraper is "silently broken" when it stops returning events without ever
erroring loudly: DNS death, a site that went JS-only, changed HTML structure,
or a parse that yields junk rows with no real dates. That is exactly how Elote,
black_queer_tulsa, and ~40 of the extended_calendars sources rotted unnoticed -
the weekly pipeline still produced 197 events because the aggregators (Google /
Facebook / Eventbrite) backfilled the gaps, so nothing ever looked wrong.

This guard runs every source, classifies each as OK / JUNK / DEAD by raw and
dated yield, writes data/scraper_health.json, diffs against the previous run,
and on NEW breakage (a source that was OK and is now JUNK/DEAD) writes an alert
to the vault action inbox so the owner sees it on the dashboard + Telegram digest.

Classification:
  OK   - returned at least one event with a parseable YYYY-MM-DD date
  JUNK - returned raw rows but ZERO had a real date (the Elote failure mode)
  DEAD - returned nothing, or the scraper raised
  SKIP - intentionally not probed this run (slow aggregator / --quick)

Usage:
  python tools/scraper_health_check.py            # web + community sources
  python tools/scraper_health_check.py --full     # also slow aggregators
  python tools/scraper_health_check.py --quick     # multi-site sub-sources only
  python tools/scraper_health_check.py --no-alert  # never write to action inbox
  python tools/scraper_health_check.py --json      # machine-readable summary only
"""

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logging.disable(logging.CRITICAL)  # scrapers are noisy; the guard speaks for them

HEALTH_FILE = ROOT / "data" / "scraper_health.json"
# Chief-of-staff brief submitter - folds onto the Desktop TODAY.html dashboard.
SUBMIT_BRIEF = Path(r"C:\Users\willi\.claude\chief-of-staff\submit_brief.py")

OK, JUNK, DEAD, SKIP = "OK", "JUNK", "DEAD", "SKIP"
# IDLE (2026-11-06): an API/iCal feed that ANSWERED with zero items - the read
# path is proven, nothing is scheduled (a farmers market off-season, a campus club
# between terms). Not broken, so not DEAD, and never handed to auto-repair.
IDLE = "IDLE"


def _is_dated(ev: dict) -> bool:
    """True if the event carries a real YYYY-MM-DD date (not '', not 'Jun20')."""
    d = (ev.get("date") or "").strip()
    return len(d) == 10 and d[:4].isdigit() and d[4] == "-"


def _classify(raw_count: int, dated_count: int) -> str:
    if raw_count == 0:
        return DEAD
    if dated_count == 0:
        return JUNK
    return OK


# ── Sub-source probes for the two big multi-site modules ──────────────────────

def _probe_community_groups() -> list:
    from scraper.community_groups import CommunityGroupsScraper
    s = CommunityGroupsScraper()
    out = []
    for key, url in s.SOURCES.items():
        t0 = time.time()
        try:
            if key in getattr(s, "SQUARESPACE_JSON_SOURCES", set()):
                ev = s._scrape_squarespace_json(key, url)
            else:
                ev = s._scrape_source(key, url)
            dated = sum(1 for e in ev if _is_dated(e))
            out.append({"source": f"community_groups/{key}", "url": url,
                        "raw": len(ev), "dated": dated,
                        "status": _classify(len(ev), dated),
                        "secs": round(time.time() - t0, 1)})
        except Exception as e:
            out.append({"source": f"community_groups/{key}", "url": url,
                        "raw": 0, "dated": 0, "status": DEAD,
                        "error": f"{type(e).__name__}: {str(e)[:80]}",
                        "secs": round(time.time() - t0, 1)})
    return out


def _probe_extended_calendars() -> list:
    import scraper.extended_calendars as ec
    import inspect
    cls = [c for _, c in inspect.getmembers(ec, inspect.isclass)
           if hasattr(c, "_scrape_site")][0]
    s = cls()
    out = []
    for url, name, category, lgbtq_only in ec.SITES:
        t0 = time.time()
        try:
            # Health probe always skips the LGBTQ-relevance filter (lgbtq_only=True
            # disables it in _scrape_site) so a general venue with zero matching
            # events THIS WEEK isn't misclassified as DEAD (extraction broken) --
            # it measures "can we still parse the page", not "is there a match
            # today". Production scraping (scraper.extended_calendars's own
            # .scrape()) still applies the real per-site lgbtq_only flag.
            # Diagnosed live 2026-10-14: Hard Rock Live Tulsa, Philbrook, Tulsa
            # Events, Woody Guthrie Center, River Spirit Casino, University of
            # Tulsa, and Tulsa Farmers' Market all extracted real events (4-44
            # each) but reported DEAD because none were LGBTQ-relevant that week.
            ev = s._scrape_site(url, name, True)
            dated = sum(1 for e in ev if _is_dated(e))
            out.append({"source": f"extended_calendars/{name}", "url": url,
                        "raw": len(ev), "dated": dated,
                        "status": _classify(len(ev), dated),
                        "secs": round(time.time() - t0, 1)})
        except Exception as e:
            out.append({"source": f"extended_calendars/{name}", "url": url,
                        "raw": 0, "dated": 0, "status": DEAD,
                        "error": f"{type(e).__name__}: {str(e)[:80]}",
                        "secs": round(time.time() - t0, 1)})
    return out


def _probe_rendered_sites() -> list:
    """Per-spec health for the config-driven rendered-site scraper (Playwright).
    Each enabled spec is run individually so one breaking (e.g. Cain's changes
    its DOM) is flagged on its own, not hidden in a module-level total."""
    from scraper.rendered_sites import RenderedSitesScraper, _load_specs
    s = RenderedSitesScraper()
    out = []
    try:
        for spec in _load_specs():
            if spec.get("strategy") == "dead" or not spec.get("enabled", True):
                continue
            t0 = time.time()
            try:
                ev = s._scrape_spec(spec)
                dated = sum(1 for e in ev if _is_dated(e))
                status = _classify(len(ev), dated)
                row = {"source": f"rendered_sites/{spec['name']}", "url": spec.get("url", ""),
                       "raw": len(ev), "dated": dated, "status": status,
                       "secs": round(time.time() - t0, 1)}
                read = getattr(s, "last_read", {}) or {}
                if status == DEAD and read.get("ok") and read.get("items") == 0:
                    row["status"] = IDLE
                    row["error"] = "feed answered with 0 items (nothing scheduled)"
                out.append(row)
            except Exception as e:
                out.append({"source": f"rendered_sites/{spec['name']}", "url": spec.get("url", ""),
                            "raw": 0, "dated": 0, "status": DEAD,
                            "error": f"{type(e).__name__}: {str(e)[:80]}",
                            "secs": round(time.time() - t0, 1)})
    finally:
        s._close_browser()
    return out


def _probe_module(name: str, fn) -> dict:
    """Run a module-level scrape() and classify by dated yield."""
    t0 = time.time()
    try:
        ev = fn() or []
        dated = sum(1 for e in ev if _is_dated(e))
        return {"source": name, "raw": len(ev), "dated": dated,
                "status": _classify(len(ev), dated),
                "secs": round(time.time() - t0, 1)}
    except Exception as e:
        return {"source": name, "raw": 0, "dated": 0, "status": DEAD,
                "error": f"{type(e).__name__}: {str(e)[:80]}",
                "secs": round(time.time() - t0, 1)}


def _module_level_checks(full: bool) -> list:
    """Module-level scrape() checks for the non-multi-site scrapers.

    The slow aggregators (Google/Facebook/Eventbrite/Playwright/Slack) are only
    run with --full so the routine guard finishes in ~1-2 min, not ~10."""
    from scraper import (recurring, specific_orgs, twisted_arts, churches, bars,
                         ticketing_sites, okeq_calendar, qlist, homo_hotel,
                         tulsa_arts_district, community_calendars, instagram_orgs,
                         studio66, aa_meetings)
    mods = [
        ("recurring", recurring.scrape),
        ("specific_orgs", specific_orgs.scrape),
        ("twisted_arts", twisted_arts.scrape),
        ("churches", churches.scrape),
        ("bars", bars.scrape),
        ("ticketing_sites", ticketing_sites.scrape),
        ("okeq_calendar", okeq_calendar.scrape),
        ("qlist", qlist.scrape),
        ("homo_hotel", homo_hotel.scrape),
        ("tulsa_arts_district", tulsa_arts_district.scrape),
        ("community_calendars", community_calendars.scrape),
        ("instagram_orgs", instagram_orgs.scrape),
        ("studio_66", studio66.scrape),
        ("aa_meetings", aa_meetings.scrape),
    ]
    if full:
        from scraper import eventbrite_meetup, facebook_events, timetree_scraper
        mods += [
            ("eventbrite_meetup", eventbrite_meetup.scrape),
            ("facebook_events", facebook_events.scrape),
            ("timetree_scraper", timetree_scraper.scrape),
        ]
    return [_probe_module(n, f) for n, f in mods]


# MUST-SCRAPE sources (the owner 2026-07-06: "100% must be scraped sites").
# A zero-yield week from one of these is a broken community commitment, not a
# soft degradation. Rows appear in every health report; the regression diff
# alerts on the OK->DEAD flip (and stays quiet while a known outage persists).
# Keys are PREFIXES against event 'source' values (the runner renames channels:
# slack file events land as slack_events_local / slack_unite_lgbtq_plus).
MUST_SOURCES = {
    "okeq":   "OKEQ / Equality Center calendar (their events were promised highlight)",
    "slack":  "TulsaRemote Slack #events-local + #unite-lgbtq-plus",
    "ybr_ig": "YBR - @tulsaybr Instagram (web-session tier; logged-out page when the login is age-gated)",
}


def _check_must_sources() -> list:
    """Current week's scrape must contain >=1 event from every must-source."""
    import config as _cfg
    wk = _cfg.current_week_key()
    f = ROOT / "data" / "events" / f"{wk}_all.json"
    rows = []
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
        evs = raw.get("events", raw) if isinstance(raw, dict) else raw
        counts = {}
        for e in evs:
            s = e.get("source", "?")
            counts[s] = counts.get(s, 0) + 1
        for s, why in MUST_SOURCES.items():
            n = sum(v for k, v in counts.items() if str(k).startswith(s))
            rows.append({
                "source": f"must:{s}", "raw": n, "dated": n,
                "status": OK if n else DEAD,
                "error": "" if n else f"0 events in {wk} from MUST-scrape source ({why})",
                "url": "",
            })
    except FileNotFoundError:
        # 2026-11-02 (F-3576): the nightly 2:50am run on a Monday fires BEFORE that week's scrape has
        # written <week>_all.json, so this counted a not-yet-existing file as a DEAD source and
        # inflated the headline (DEAD=44 included it). Nothing was scraped yet, so nothing is dead.
        rows.append({"source": "must:_check", "raw": 0, "dated": 0, "status": SKIP,
                     "error": f"week file {wk}_all.json not written yet (scrape has not run)", "url": ""})
    except Exception as e:
        rows.append({"source": "must:_check", "raw": 0, "dated": 0, "status": DEAD,
                     "error": f"could not read week file: {e}", "url": ""})
    return rows


def run(full: bool = False, quick: bool = False, skip_rendered: bool = False) -> list:
    results = []
    results += _probe_community_groups()
    results += _probe_extended_calendars()
    if not skip_rendered:
        results += _probe_rendered_sites()
    if not quick:
        results += _module_level_checks(full)
    results += _check_must_sources()
    return results


def _load_prev() -> dict:
    if HEALTH_FILE.exists():
        try:
            data = json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
            return {r["source"]: r["status"] for r in data.get("results", [])}
        except Exception:
            return {}
    return {}


def _write_health(results: list, now: str):
    HEALTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    summary = {s: sum(1 for r in results if r["status"] == s)
               for s in (OK, JUNK, DEAD, IDLE, SKIP)}
    HEALTH_FILE.write_text(json.dumps(
        {"checked_at": now, "summary": summary, "results": results},
        indent=2), encoding="utf-8")


def _push_dashboard(regressions: list, now: str) -> bool:
    """Surface NEW breakage + open blocked-on-the owner items on the TODAY
    dashboard, per the owner's rule that anything blocked on him must appear there
    so it gets fixed when he is around. Best-effort; never raises."""
    try:
        sys.path.insert(0, str(ROOT))
        from tools import blocked_items
        blocked = blocked_items.open_items()
    except Exception:
        blocked = []
    if not regressions and not blocked:
        return False
    if not SUBMIT_BRIEF.exists():
        return False
    lines = []
    if regressions:
        lines.append(f"{len(regressions)} scraper source(s) newly broke:")
        for r in regressions:
            lines.append(f"  - {r['source']} -> {r['status']} ({r.get('url','')})")
    if blocked:
        lines.append("")
        lines.append(f"Blocked on you ({len(blocked)} - need your hands):")
        for b in blocked:
            lines.append(f"  - {b['item']} ({b.get('reason','')})")
    lines.append("")
    lines.append("Full report: tulsagays/data/scraper_health.json. "
                 "Resolve a block: python tools/blocked_items.py resolve --match \"...\"")
    body = "\n".join(lines)
    subject = "TulsaGays scrapers: "
    subject += (f"{len(regressions)} newly broken" if regressions else "items blocked on you")
    try:
        subprocess.run(
            [sys.executable, str(SUBMIT_BRIEF), "--task", "tulsagays-scraper-health",
             "--subject", subject, "--body", body,
             "--priority", "high" if regressions else "med"],
            capture_output=True, text=True, timeout=60,
        )
        return True
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="also run slow aggregators")
    ap.add_argument("--quick", action="store_true", help="multi-site sub-sources only")
    ap.add_argument("--skip-rendered", action="store_true",
                    help="skip Playwright-rendered_sites probes (faster, avoids hang)")
    ap.add_argument("--no-alert", action="store_true", help="never write to action inbox")
    ap.add_argument("--json", action="store_true", help="machine-readable summary only")
    args = ap.parse_args()

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    prev = _load_prev()
    results = run(full=args.full, quick=args.quick, skip_rendered=args.skip_rendered)

    # Regression = was OK (or unseen but now broken is also worth surfacing once)
    regressions = [r for r in results
                   if r["status"] in (JUNK, DEAD) and prev.get(r["source"]) == OK]
    recovered = [r for r in results
                 if r["status"] == OK and prev.get(r["source"]) in (JUNK, DEAD)]

    # Automation-profile session liveness. Added 2026-09-02: @tcc_pride returned
    # 0 events for a week where 0 was coincidentally correct, while all three IG
    # tiers were in fact dead (empty cookie jar). Nothing here looked at that
    # jar, so the outage was invisible. Registering it as a blocked-on-the owner
    # item means it lands on TODAY and auto-clears on re-login, instead of
    # failing silently and quietly dropping every IG-only org.
    ig_session = None
    try:
        from tools.check_ig_profile_session import probe as _ig_probe
        from tools import blocked_items as _bi
        ig_session = _ig_probe()
        if ig_session["ok"]:
            _bi.resolve("instagram-automation-profile-session")
        elif ig_session.get("busy") or ig_session.get("error"):
            # A locked cookie DB or a probe crash is OUR problem to retry, not a
            # login for the owner. Filing it as one is what put a false "no valid
            # session for: instagram" item on his plate for a week (2026-09-09).
            print(f"[health] ig-profile-session inconclusive, not filing: "
                  f"{ig_session['detail']}")
        else:
            # Name the site that actually lacks auth. The old text always said
            # "every IG-only org", even when the probe's own control proved
            # Instagram was fine and only Facebook auth was missing - which sent
            # readers hunting a broken IG scraper that was not broken.
            bad = [k for k, v in (ig_session.get("sites") or {}).items()
                   if v != "present"] or ["instagram"]
            scope = ("Blocks the FB group blast." if bad == ["facebook"]
                     else "Blocks every IG-only org (@tcc_pride, bars, HotMess)."
                     if bad == ["instagram"]
                     else "Blocks every IG-only org and the FB group blast.")
            _bi.add("Instagram automation profile session",
                    f"{ig_session['detail']} (missing auth: {', '.join(bad)}). "
                    f"Fix: {ig_session['fix']} (a login, so it needs your "
                    f"hands). {scope}",
                    source="check_ig_profile_session", since=now)
    except Exception as e:
        print(f"[health] ig-profile-session probe skipped: {e}")

    _write_health(results, now)
    if not args.no_alert:
        # Newly broken sources are fleet work (fix it or mark it known-dead), so
        # since 2026-10-27 they go to the TODAY dashboard only. _alert_regressions
        # also wrote the owner's Action Inbox, a second copy of the same report.
        # Surface new breakage AND any open blocked-on-the owner items on TODAY.
        _push_dashboard(regressions, now)

    if args.json:
        print(json.dumps({"checked_at": now,
                          "ok": sum(1 for r in results if r["status"] == OK),
                          "junk": sum(1 for r in results if r["status"] == JUNK),
                          "dead": sum(1 for r in results if r["status"] == DEAD),
                          "idle": sum(1 for r in results if r["status"] == IDLE),
                          "dead_sources": [r["source"] for r in results if r["status"] == DEAD],
                          "regressions": [r["source"] for r in regressions],
                          "recovered": [r["source"] for r in recovered]}, indent=2))
        return

    ok = [r for r in results if r["status"] == OK]
    junk = [r for r in results if r["status"] == JUNK]
    dead = [r for r in results if r["status"] == DEAD]
    idle = [r for r in results if r["status"] == IDLE]
    print(f"TulsaGays scraper health - {now}")
    print(f"  OK={len(ok)}  JUNK={len(junk)}  DEAD={len(dead)}  IDLE={len(idle)}  (total {len(results)})")
    if idle:
        print("\nIDLE (feed answered, nothing scheduled - read path proven):")
        for r in idle:
            print(f"  - {r['source']}")
    if junk:
        print("\nJUNK (returns rows but no real dates - the Elote failure mode):")
        for r in junk:
            print(f"  ~ {r['source']:42s} raw={r['raw']}")
    if dead:
        print("\nDEAD (0 events / unreachable):")
        for r in dead:
            print(f"  x {r['source']:42s} {r.get('error','')}")
    if regressions:
        print(f"\n*** {len(regressions)} NEW REGRESSION(S) since last run ***")
        for r in regressions:
            print(f"  ! {r['source']} -> {r['status']}")
        print(f"  Sent to the TODAY dashboard: {not args.no_alert}")
    if recovered:
        print(f"\n+++ {len(recovered)} RECOVERED since last run +++")
        for r in recovered:
            print(f"  + {r['source']}")
    if ig_session is not None:
        _st = "OK" if ig_session["ok"] else "BLOCKED"
        print(f"\nIG automation profile session: {_st} - {ig_session['detail']}")
        if not ig_session["ok"]:
            print(f"  -> {ig_session['fix']} (needs your hands; it is a login)")
    print(f"\nReport: {HEALTH_FILE}")


if __name__ == "__main__":
    main()
