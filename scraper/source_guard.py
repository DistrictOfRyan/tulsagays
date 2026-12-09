"""Per-source wall-clock caps for the weekly scrape.

Why (2026-12-07, W50): `main.py scrape` ran 19,822s (baseline 2,800-4,300s, see
data/growth_log.json scrape_duration_seconds) because run_all_scrapers() ran ~25
sources back to back with no per-source limit. One slow stretch (the machine sat in
Modern Standby with the lid closed from ~04:38 to 08:06 and every Playwright/IG/Facebook
source crawled) consumed the whole prep budget, so fb_event_truth, verify_week_truth,
auto_verify_featured and generate-all were all skipped and the week never posted.

Each source now runs in a daemon worker thread with a wall-clock cap. A source that
exceeds its cap is NOT dropped silently: it is logged by name at WARNING
("SOURCE CAPPED"), its late result is discarded, and it is written to
data/scrape_source_timings.json so coverage loss is visible. A total scrape budget
stops starting new non-essential sources once it is spent (also logged by name).
Essential sources (manual_input, recurring, major_events) are never skipped for budget.
"""

import json
import logging
import os
import threading
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_CAP_S = int(os.environ.get("SCRAPE_SOURCE_CAP_S", "600"))
TOTAL_BUDGET_S = int(os.environ.get("SCRAPE_TOTAL_BUDGET_S", "7200"))
# Heavier sources get more headroom. Baseline whole-scrape is 2.8-4.3ks over ~25 sources.
SOURCE_CAPS_S: Dict[str, int] = {
    "rendered_sites": 1500,
    "playwright_scrapers": 1800,
    "facebook_events": 1200,
    "instagram_orgs": 900,
    "studio_66": 600,
    "extended_calendars": 900,
    "community_calendars": 900,
}
ESSENTIAL = {"manual_input", "recurring", "major_events"}


def cap_for(name: str) -> int:
    return SOURCE_CAPS_S.get(name, DEFAULT_CAP_S)


def run_capped(name: str, fn: Callable[[], List[Dict]], cap_s: int) -> Tuple[Optional[List[Dict]], str, str]:
    """Run fn() with a wall-clock cap. Returns (events|None, status, detail).
    status: ok | error | capped."""
    box: Dict[str, object] = {}

    def _worker():
        try:
            box["events"] = fn()
        except BaseException as e:  # noqa: BLE001 - mirror the old per-source except Exception
            box["error"] = e

    t = threading.Thread(target=_worker, name=f"scrape-{name}", daemon=True)
    t.start()
    t.join(cap_s)
    if t.is_alive():
        return None, "capped", f"exceeded {cap_s}s wall-clock cap"
    if "error" in box:
        return None, "error", f"{type(box['error']).__name__}: {box['error']}"
    return box.get("events") or [], "ok", ""


def run_sources(scrapers: List[Tuple[str, Optional[Callable]]], timings_path: Optional[str] = None,
                total_budget_s: Optional[int] = None) -> List[Dict]:
    """Run scrapers in order under per-source caps; return combined events."""
    budget = TOTAL_BUDGET_S if total_budget_s is None else total_budget_s
    _keep_awake(True)
    try:
        return _run_sources(scrapers, timings_path, budget)
    finally:
        _keep_awake(False)


def _keep_awake(on: bool) -> None:
    """Ask Windows not to idle into Modern Standby while the scrape runs (best effort;
    does not stop a lid-close, which is why the per-source caps exist too)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(
            ES_CONTINUOUS | ES_SYSTEM_REQUIRED if on else ES_CONTINUOUS)
    except Exception:
        pass


def _run_sources(scrapers, timings_path, budget) -> List[Dict]:
    t_start = time.time()
    all_events: List[Dict] = []
    rows: List[Dict] = []
    for name, scrape_fn in scrapers:
        if scrape_fn is None:
            continue
        spent = time.time() - t_start
        remaining = budget - spent
        if name not in ESSENTIAL and remaining < 60:
            logger.warning("SOURCE SKIPPED (scrape budget %ss spent after %.0fs): %s -- coverage lost this run",
                           budget, spent, name)
            rows.append({"name": name, "s": 0, "status": "skipped_budget", "events": 0})
            continue
        cap = cap_for(name)
        if name not in ESSENTIAL:
            cap = int(min(cap, max(60, remaining)))
        logger.info(f"Running scraper: {name} (cap {cap}s)")
        t0 = time.time()
        events, status, detail = run_capped(name, scrape_fn, cap)
        dur = time.time() - t0
        if status == "ok":
            logger.info(f"  {name}: {len(events)} events ({dur:.0f}s)")
            all_events.extend(events)
        elif status == "capped":
            logger.warning("SOURCE CAPPED: %s %s (ran %.0fs) -- skipped, its events are missing this run", name, detail, dur)
        else:
            logger.error(f"  {name}: FAILED - {detail} ({dur:.0f}s)")
        rows.append({"name": name, "s": round(dur, 1), "status": status,
                     "events": len(events) if events else 0, **({"detail": detail} if detail else {})})
    total = time.time() - t_start
    capped = [r["name"] for r in rows if r["status"] in ("capped", "skipped_budget")]
    logger.info("Scrape sources done in %.0fs; capped/skipped: %s", total, ", ".join(capped) or "none")
    if timings_path:
        try:
            with open(timings_path, "w", encoding="utf-8") as f:
                json.dump({"ts": datetime.now().isoformat(timespec="seconds"), "total_s": round(total, 1),
                           "budget_s": budget, "capped_or_skipped": capped, "sources": rows}, f, indent=1)
        except OSError as e:
            logger.warning("could not write scrape source timings: %s", e)
    return all_events
