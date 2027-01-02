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
  python tools/scraper_health_check.py --budget 720   # stop probing after 720s (rest = SKIP)
  python tools/scraper_health_check.py --selftest  # offline proof of budget + confirm logic

Time budget and confirm pass (2026-12-01, F-5807 / F-5423):
  The nightly task killed this script at 540s and threw the whole report away. A
  pass takes 300-560s depending on the network (runner.log 11-17..12-01), so 6 of
  the last 15 nights timed out, and each confirm re-ran ALL ~50 sources (~400s)
  just to double-check one or two regressions. Now:
    --budget N         sources not reached within N seconds are written as SKIP
                       ("time budget ... used up") instead of losing every row. A
                       SKIP row keeps the source's previous status as last_status,
                       so the next night's regression diff still has a baseline.
    confirm pass       built in: only the sources that regressed are probed again
                       (bounded by --confirm-budget), and only regressions that fail
                       twice reach the dashboard. The old wrapper pushed the brief
                       BEFORE its confirm pass, so transient blips still alerted.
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
# DOWN (2026-12-28, F-7330): the venue's OWN server answers 5xx. Bricktown Comedy Club Tulsa read
# "newly broken" for two nights while its host (SeatEngine) returned 500/503 "queue full" for every
# visitor, and auto-repair burned attempts re-deriving a page that was not being served. Nothing here
# to repair, so DOWN never alerts and never reaches auto-repair. After DOWN_GRACE_DAYS it goes back to
# DEAD, and because DOWN keeps the last measured status, that flip alerts once.
DOWN = "DOWN"
DOWN_GRACE_DAYS = 5
SERVER_ERRORS = (500, 502, 503, 504)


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


# ── Time budget (2026-12-01) ──────────────────────────────────────────────────
# One deadline per pass (the full probe, then the confirm re-probe). Checked
# between sources, so a pass overruns by at most one source's own timeout
# (Playwright goto 30s + settle, requests 20s).
_DEADLINE = None
_BUDGET_LABEL = ""
BUDGET_SKIP_PREFIX = "time budget"


def _set_deadline(seconds) -> None:
    global _DEADLINE, _BUDGET_LABEL
    if seconds and seconds > 0:
        _DEADLINE = time.monotonic() + seconds
        _BUDGET_LABEL = f"{int(seconds)}s"
    else:
        _DEADLINE, _BUDGET_LABEL = None, ""


def _out_of_time() -> bool:
    return _DEADLINE is not None and time.monotonic() >= _DEADLINE


def _skip_row(source: str, url: str = "") -> dict:
    return {"source": source, "url": url, "raw": 0, "dated": 0, "status": SKIP,
            "error": f"{BUDGET_SKIP_PREFIX} ({_BUDGET_LABEL}) used up before this "
                     f"source was probed", "secs": 0}


def _wanted(source: str, only) -> bool:
    return only is None or source in only


# ── Sub-source probes for the two big multi-site modules ──────────────────────

def _probe_community_groups(only=None) -> list:
    from scraper.community_groups import CommunityGroupsScraper
    s = CommunityGroupsScraper()
    out = []
    for key, url in s.SOURCES.items():
        src = f"community_groups/{key}"
        if not _wanted(src, only):
            continue
        if _out_of_time():
            out.append(_skip_row(src, url))
            continue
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


def _probe_extended_calendars(only=None) -> list:
    import scraper.extended_calendars as ec
    import inspect
    cls = [c for _, c in inspect.getmembers(ec, inspect.isclass)
           if hasattr(c, "_scrape_site")][0]
    s = cls()
    out = []
    for url, name, category, lgbtq_only in ec.SITES:
        src = f"extended_calendars/{name}"
        if not _wanted(src, only):
            continue
        if _out_of_time():
            out.append(_skip_row(src, url))
            continue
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


def _probe_rendered_sites(only=None) -> list:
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
            src = f"rendered_sites/{spec['name']}"
            if not _wanted(src, only):
                continue
            if _out_of_time():
                out.append(_skip_row(src, spec.get("url", "")))
                continue
            t0 = time.time()
            s.last_render_error = None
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
                elif status == DEAD and getattr(s, "last_render_error", None):
                    # the page never loaded: a different fault from a page that loaded empty
                    row["error"] = f"page did not load: {s.last_render_error}"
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


def _module_level_checks(full: bool, only=None) -> list:
    """Module-level scrape() checks for the non-multi-site scrapers.

    The slow aggregators (Google/Facebook/Eventbrite/Playwright/Slack) are only
    run with --full so the routine guard finishes in ~1-2 min, not ~10."""
    if only is not None and not any("/" not in o and not o.startswith("must:") for o in only):
        return []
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
    out = []
    for n, f in mods:
        if not _wanted(n, only):
            continue
        out.append(_skip_row(n) if _out_of_time() else _probe_module(n, f))
    return out


# MUST-SCRAPE sources (the owner 2026-07-06: "100% must be scraped sites").
# A zero-yield week from one of these is a broken community commitment, not a
# soft degradation. Rows appear in every health report; the regression diff
# alerts on the OK->DEAD flip (and stays quiet while a known outage persists).
# Keys are PREFIXES against event 'source' values (the runner renames channels:
# slack file events land as slack_events_local / slack_unite_lgbtq_plus).
MUST_SOURCES = {
    "okeq":   "OKEQ / Equality Center calendar (their events were promised highlight)",
    # RETIRED 2026-12-02 (ledger tulsagays-slack-must-source): Slack auth dead since 2026-06-08; restore this row if re-enabled.
    # "slack":  "TulsaRemote Slack #events-local + #unite-lgbtq-plus",
    "ybr_ig": "YBR - @tulsaybr Instagram (web-session tier; logged-out page when the login is age-gated)",
}


def _ig_posts_read(source: str, health: dict = None, now=None) -> int:
    """Posts the last scrape actually read for an Instagram source, 0 if unknown or older than 3 days.

    2026-12-24: ybr_ig read DEAD in Christmas week while the scrape had read all 12 of its posts and
    none announced an event. Posts read + 0 events = IDLE (a quiet week); 0 posts read stays DEAD.
    """
    try:
        if health is None:
            health = json.loads((ROOT / "data" / "ig_scrape_health.json").read_text(encoding="utf-8"))
        age = (now or datetime.now()) - datetime.strptime(health["checked_at"], "%Y-%m-%d %H:%M")
        if health.get("fetch_failed") or age.total_seconds() > 3 * 86400:
            return 0
        return int(health["per_venue"][source]["posts"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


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
            posts = 0 if n else _ig_posts_read(s)
            rows.append({
                "source": f"must:{s}", "raw": n, "dated": n,
                "status": OK if n else IDLE if posts else DEAD,
                "error": "" if n else f"0 events in {wk} from MUST-scrape source ({why})"
                                      + (f"; {posts} posts read, none announce an event" if posts else ""),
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


def run(full: bool = False, quick: bool = False, skip_rendered: bool = False,
        only=None) -> list:
    """Probe every source, or with `only` (a set of source names) just those.
    The must-source rows read this week's file rather than a site, so a targeted
    re-probe never repeats them."""
    results = []
    results += _probe_community_groups(only)
    results += _probe_extended_calendars(only)
    if not skip_rendered:
        results += _probe_rendered_sites(only)
    if not quick:
        results += _module_level_checks(full, only)
    if only is None:
        results += _check_must_sources()
    return results


def _prev_status(row: dict) -> str:
    """The status a row stands for in the next run's regression diff. A source
    skipped for time, or whose own site is down, keeps the last status it was actually measured at."""
    if row.get("status") in (SKIP, DOWN) and row.get("last_status"):
        return row["last_status"]
    return row.get("status", "")


def _load_prev_data() -> dict:
    if HEALTH_FILE.exists():
        try:
            return json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _load_prev() -> dict:
    data = _load_prev_data()
    return {r["source"]: _prev_status(r) for r in data.get("results", []) if "source" in r}


def _write_health(results: list, now: str, meta: dict = None):
    HEALTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    summary = {s: sum(1 for r in results if r["status"] == s)
               for s in (OK, JUNK, DEAD, DOWN, IDLE, SKIP)}
    body = {"checked_at": now, "summary": summary}
    body.update(meta or {})
    body["results"] = results
    HEALTH_FILE.write_text(json.dumps(body, indent=2), encoding="utf-8")


def _budget_skipped(results: list) -> list:
    return [r for r in results if r.get("status") == SKIP
            and str(r.get("error", "")).startswith(BUDGET_SKIP_PREFIX)]


def _network_up() -> bool:
    """True when DNS resolves and a TCP connect to 443 succeeds (5s each)."""
    import socket
    try:
        socket.getaddrinfo("www.google.com", 443)
        socket.create_connection(("1.1.1.1", 443), timeout=5).close()
        return True
    except Exception:
        return False


def _http_status(url: str) -> int:
    """Status code of one plain GET, 0 when nothing answered."""
    import requests
    try:
        with requests.get(url, timeout=12, stream=True, headers={"User-Agent": "Mozilla/5.0"}) as resp:
            return resp.status_code
    except requests.RequestException:
        return 0


def mark_down(results: list, prev_rows: dict, now: datetime, http_status=None, pause: float = 5) -> list:
    """Relabel DEAD rows whose site answers 5xx twice. Returns the relabelled rows."""
    http_status = http_status or _http_status
    down = []
    for r in results:
        url = r.get("url") or ""
        if r["status"] != DEAD or not url.startswith("http"):
            continue
        code = http_status(url)
        if code not in SERVER_ERRORS:
            continue
        time.sleep(pause)
        code = http_status(url)
        if code not in SERVER_ERRORS:
            continue
        old = prev_rows.get(r["source"], {})
        since = old.get("down_since") or now.strftime("%Y-%m-%d")
        r["down_since"] = since
        days = (now - datetime.strptime(since, "%Y-%m-%d")).days
        r["error"] = f"the site itself returns HTTP {code} since {since}"
        if days >= DOWN_GRACE_DAYS:
            r["error"] += f" ({days} days: check for a new address)"
            continue
        r["status"] = DOWN
        r["last_status"] = _prev_status(old) if old else OK
        down.append(r)
    return down


def network_guard(regressions: list, net_up=None) -> tuple:
    """2026-12-18 (report-sweeper F-6892): at 03:42 the guard reported 13 sources
    "newly broken" (Philbrook, Tulsa Zoo, Gathering Place, Hard Rock...) and all 13
    answered 200 by 09:40. The machine's DNS was down that night (repair a55b437f22d3:
    18 tasks failed on getaddrinfo 11001 between ~06:00 and 08:50), so the first pass
    AND the confirm re-probe both failed for the same non-scraper reason. A regression
    only counts if the network itself is up; otherwise every regression is held as
    unconfirmed and nothing is pushed. Returns (confirmed, held)."""
    if not regressions:
        return regressions, []
    if (net_up or _network_up)():
        return regressions, []
    for r in regressions:
        r["confirm"] = "held: network down at confirm time, not a scraper failure"
    return [], regressions


def confirm_regressions(results: list, prev: dict, reprobe) -> tuple:
    """Split first-pass regressions into confirmed and transient.

    A regression is a source that was OK last time and is JUNK/DEAD now. Each is
    probed once more through `reprobe(names) -> rows`; only those that fail again
    count. A transient row is replaced in `results` by its healthy re-probe. A
    source the re-probe could not reach (no row, or SKIP on the confirm budget)
    stays a regression, which is what the old wrapper did when its confirm pass
    failed. Returns (results, confirmed, transient)."""
    first = [r for r in results if r["status"] in (JUNK, DEAD) and prev.get(r["source"]) == OK]
    if not first:
        return results, [], []
    second = {r["source"]: r for r in (reprobe({r["source"] for r in first}) or [])}
    confirmed, transient = [], []
    for r in first:
        again = second.get(r["source"])
        if again is not None and again["status"] in (OK, IDLE):
            again["confirm"] = f"first pass {r['status']}, recovered on re-check"
            transient.append(again)
        else:
            confirmed.append(r)
    if transient:
        swap = {r["source"]: r for r in transient}
        results = [swap.get(r["source"], r) for r in results]
    return results, confirmed, transient


def _selftest() -> int:
    """Offline proof (no network): budget SKIP rows, last_status carry-over, and
    the targeted confirm pass. Prints SELFTEST PASS / FAIL."""
    fails = []

    def ck(label, cond):
        print(f"  [{'ok' if cond else 'FAIL'}] {label}")
        if not cond:
            fails.append(label)

    _set_deadline(0.000001)
    time.sleep(0.01)
    row = _skip_row("rendered_sites/X", "https://x")
    ck("an exhausted budget yields a SKIP row", _out_of_time() and row["status"] == SKIP)
    ck("the SKIP row says why", row["error"].startswith(BUDGET_SKIP_PREFIX))
    _set_deadline(0)
    ck("budget 0 means no deadline", not _out_of_time())

    row["last_status"] = OK
    ck("a skipped source keeps its last measured status", _prev_status(row) == OK)
    ck("a measured row reports its own status", _prev_status({"status": DEAD}) == DEAD)
    _t = datetime(2026, 12, 24, 8, 0)
    _h = {"checked_at": "2026-12-23 17:26", "fetch_failed": False, "per_venue": {"ybr_ig": {"posts": 12, "events": 0}}}
    ck("IG posts read this scrape count", _ig_posts_read("ybr_ig", _h, _t) == 12)
    ck("a venue not in the scrape reads 0", _ig_posts_read("okeq", _h, _t) == 0)
    ck("a stale IG scrape reads 0", _ig_posts_read("ybr_ig", {**_h, "checked_at": "2026-12-18 17:26"}, _t) == 0)
    ck("a failed IG fetch reads 0", _ig_posts_read("ybr_ig", {**_h, "fetch_failed": True}, _t) == 0)

    prev = {"a": OK, "b": OK, "c": DEAD, "d": OK}
    results = [{"source": "a", "status": DEAD}, {"source": "b", "status": DEAD},
               {"source": "c", "status": DEAD}, {"source": "d", "status": OK}]
    asked = []

    def reprobe(names):
        asked.append(set(names))
        return [{"source": "a", "status": OK}, {"source": "b", "status": DEAD}]

    res, confirmed, transient = confirm_regressions(results, prev, reprobe)
    ck("confirm re-probes ONLY the regressed sources", asked == [{"a", "b"}])
    ck("a source that fails twice is a confirmed regression", [r["source"] for r in confirmed] == ["b"])
    ck("a source that recovers on re-check is transient", [r["source"] for r in transient] == ["a"])
    ck("the transient row is replaced by its healthy re-probe",
       next(r for r in res if r["source"] == "a")["status"] == OK)
    ck("a long-dead source is never a regression", all(r["source"] != "c" for r in confirmed))

    _, confirmed2, _ = confirm_regressions(
        [{"source": "a", "status": DEAD}], {"a": OK},
        lambda names: [_skip_row("a")])
    ck("an unreachable re-check keeps the regression", [r["source"] for r in confirmed2] == ["a"])
    _, c3, t3 = confirm_regressions([{"source": "a", "status": OK}], {"a": OK},
                                    lambda names: (_ for _ in ()).throw(AssertionError("called")))
    ck("no regression means no re-probe", c3 == [] and t3 == [])
    c4, h4 = network_guard([{"source": "a", "status": DEAD}], net_up=lambda: False)
    ck("network down holds every regression (no alert)", c4 == [] and len(h4) == 1)
    c5, h5 = network_guard([{"source": "a", "status": DEAD}], net_up=lambda: True)
    ck("network up keeps the confirmed regression", len(c5) == 1 and h5 == [])

    # F-7330: the venue's own server is down, which is not a scraper failure
    _now = datetime(2026, 12, 28, 8, 0)

    def _dn(code, old=None, status=DEAD):
        rows = [{"source": "v", "url": "https://v", "status": status}]
        return mark_down(rows, {"v": old} if old else {}, _now, http_status=lambda u: code, pause=0), rows[0]

    d1, r1 = _dn(503, {"status": OK})
    ck("a 5xx site is DOWN, not DEAD", len(d1) == 1 and r1["status"] == DOWN)
    ck("DOWN keeps the last measured status", _prev_status(r1) == OK)
    ck("DOWN is not a regression", confirm_regressions([r1], {"v": OK}, lambda n: [])[1] == [])
    ck("a 200 page with no events stays DEAD", _dn(200)[1]["status"] == DEAD)
    ck("a 403/404 stays DEAD", _dn(403)[1]["status"] == DEAD and _dn(404)[1]["status"] == DEAD)
    ck("no answer at all stays DEAD", _dn(0)[1]["status"] == DEAD)
    _long = {"status": DOWN, "last_status": OK, "down_since": "2026-12-20"}
    r2 = _dn(503, _long)[1]
    ck("down past the grace period goes back to DEAD and alerts",
       r2["status"] == DEAD and _prev_status(_long) == OK)

    # TulsaGo's elfsight venue split, the parse the 2026-12-01 repair depends on.
    try:
        from scraper.rendered_sites import _ELFSIGHT_VENUE_RE, _ELFSIGHT_APP_RE
        m = _ELFSIGHT_VENUE_RE.search("Tuesday Trivia |\U0001F4CDNEFF Brewing")
        ck("elfsight title splits name | venue", bool(m) and m.group(1) == "NEFF Brewing")
        ck("elfsight widget id is found in the page",
           _ELFSIGHT_APP_RE.findall('<div class="elfsight-app-ee0c864b-6dd2-4d92-b618-41a250c52c23" data-x>')
           == ["ee0c864b-6dd2-4d92-b618-41a250c52c23"])
    except Exception as e:
        ck(f"elfsight helpers import ({e})", False)

    print("SELFTEST PASS" if not fails else f"SELFTEST FAIL ({len(fails)})")
    return 0 if not fails else 1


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
    ap.add_argument("--budget", type=int, default=0,
                    help="seconds for the full probe pass; sources not reached in time "
                         "are written as SKIP instead of the run dying (0 = no limit)")
    ap.add_argument("--confirm-budget", type=int, default=240,
                    help="seconds for re-probing the regressed sources")
    ap.add_argument("--no-confirm", action="store_true",
                    help="report first-pass regressions without re-probing them")
    ap.add_argument("--selftest", action="store_true", help="offline proof, then exit")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(_selftest())

    t_start = time.monotonic()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    prev_data = _load_prev_data()
    prev = _load_prev()
    _set_deadline(args.budget)
    results = run(full=args.full, quick=args.quick, skip_rendered=args.skip_rendered)
    skipped = _budget_skipped(results)
    down = mark_down(results, {r["source"]: r for r in prev_data.get("results", []) if "source" in r},
                     datetime.now())

    # Regression = was OK last run and is JUNK/DEAD now. Each one is probed again
    # (only those sources) and must fail twice: on 2026-07-31 four sources blipped
    # at 2:50am and all four were clean on a re-run with no code change.
    transient = []
    if args.no_confirm:
        regressions = [r for r in results
                       if r["status"] in (JUNK, DEAD) and prev.get(r["source"]) == OK]
    else:
        def _reprobe(names):
            time.sleep(20)  # let a network blip pass before the second look (2027-01-02)
            _set_deadline(args.confirm_budget)
            return run(full=args.full, quick=args.quick,
                       skip_rendered=args.skip_rendered, only=names)
        results, regressions, transient = confirm_regressions(results, prev, _reprobe)
    regressions, net_held = network_guard(regressions)
    if net_held:
        print(f"[health] network down at confirm time; holding {len(net_held)} "
              f"unconfirmed regression(s), no alert")
    _set_deadline(0)
    recovered = [r for r in results
                 if r["status"] == OK and prev.get(r["source"]) in (JUNK, DEAD)]
    for r in results:
        if r["status"] == SKIP and prev.get(r["source"]):
            r["last_status"] = prev[r["source"]]
    budget_prev = bool(prev_data.get("budget_exhausted"))
    elapsed = round(time.monotonic() - t_start, 1)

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

    _write_health(results, now, meta={
        "elapsed_s": elapsed, "budget_s": args.budget,
        "budget_exhausted": bool(skipped),
        "skipped_for_time": [r["source"] for r in skipped],
        "transient": [r["source"] for r in transient],
        "held_network_down": [r["source"] for r in net_held]})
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
                          "down_sources": [r["source"] for r in down],
                          "idle": sum(1 for r in results if r["status"] == IDLE),
                          "dead_sources": [r["source"] for r in results if r["status"] == DEAD],
                          "regressions": [r["source"] for r in regressions],
                          "recovered": [r["source"] for r in recovered],
                          "transient": [r["source"] for r in transient],
                          "skipped_for_time": [r["source"] for r in skipped],
                          "budget_exhausted": bool(skipped),
                          "budget_exhausted_prev": budget_prev,
                          "elapsed_s": elapsed}, indent=2))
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
    if down:
        print("\nDOWN (the venue's own server returns an error - nothing to repair here):")
        for r in down:
            print(f"  - {r['source']:42s} {r['error']}")
    if regressions:
        print(f"\n*** {len(regressions)} NEW REGRESSION(S) since last run ***")
        for r in regressions:
            print(f"  ! {r['source']} -> {r['status']}")
        print(f"  Sent to the TODAY dashboard: {not args.no_alert}")
    if recovered:
        print(f"\n+++ {len(recovered)} RECOVERED since last run +++")
        for r in recovered:
            print(f"  + {r['source']}")
    if transient:
        print(f"\n~ {len(transient)} transient (failed once, clean on re-check): "
              + ", ".join(r["source"] for r in transient))
    if skipped:
        print(f"\nSKIPPED for time ({args.budget}s budget): "
              + ", ".join(r["source"] for r in skipped))
    print(f"\nElapsed {elapsed}s")
    if ig_session is not None:
        _st = "OK" if ig_session["ok"] else "BLOCKED"
        print(f"\nIG automation profile session: {_st} - {ig_session['detail']}")
        if not ig_session["ok"]:
            print(f"  -> {ig_session['fix']} (needs your hands; it is a login)")
    print(f"\nReport: {HEALTH_FILE}")


if __name__ == "__main__":
    main()
