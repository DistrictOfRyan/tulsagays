"""Check every link the week's rows can show, and remember which ones are dead (round 6, 2026-12-12).

The round-6 review found a pick card and two rows linking to 404 pages (okeq.org's old Prime Timers page, a 2024
Yuletide Market page) and three Cain's Ballroom rows linking to 410s. tools/site_list.best_link now skips a link
recorded here as 404 or 410 while the row has another one, or the calendar page it was read from.

Only a 404 or a 410 counts as dead. A 403, a 429, a timeout or a bot wall says nothing about whether the page exists,
so it is recorded and ignored; nothing here tries to get past one.

    python tools/link_check.py 2026-W50          # check the week's links, reusing answers under a day old
    python tools/link_check.py --url <u> [...]    # check given links

The page build (tools/gen_website_html.py) calls check() on the week's links before it renders. TG_LINK_CHECK=0
skips the network and uses the answers already saved.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATUS_PATH = os.path.join(ROOT, "data", "link_status.json")
MAX_AGE = 24 * 3600
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def load(path=STATUS_PATH) -> dict:
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}


def save(status, path=STATUS_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(status, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)


# Version of what probe() records. An answer saved by an older probe is asked again (round 7 added "cancelled").
PROBE_VERSION = 2
_STATUS_RX = re.compile(r'"eventStatus"\s*:\s*"(?:https?://schema\.org/)?(\w+)"', re.I)


def page_says_cancelled(html: str) -> bool:
    """True when every schema.org eventStatus on the page is EventCancelled. A Meetup event its organizer called off
    keeps its URL, answers 200 and still names its date, so only the page's own status says so (round 7: the "Tulsa
    Christmas Parade, 100 Years of Cheer!" Meetup outing read "This event was canceled" and still listed at 10 AM). A
    calendar page with many events, only some cancelled, says nothing about one row."""
    sts = _STATUS_RX.findall(html or "")
    return bool(sts) and all(x.lower() == "eventcancelled" for x in sts)


_PARKED_HOST = re.compile(r"(?:^|\.)(?:forsale\.godaddy\.com|afternic\.com|sedo\.com|dan\.com|hugedomains\.com|"
                          r"parkingcrew\.net|bodis\.com|sedoparking\.com)$", re.I)
_PARKED_BODY = re.compile(r"window\.location\.href\s*=\s*[\"']/lander[\"']|\bthis domain (?:name )?(?:is|may be) for sale\b|"
                          r"\bbuy this domain\b|utm_medium=parkedpages", re.I)


def page_is_parked(body, final_url="") -> bool:
    """True for a domain that now serves a parking or for-sale page (round 8: clubmajestic.com answers 200 with only
    'window.location.href="/lander"', which lands on GoDaddy's 'clubmajestic.com is for sale' page). A club that let
    its domain lapse is linked from its own social page instead (tools/site_list.is_dead)."""
    from urllib.parse import urlparse
    host = (urlparse(final_url or "").hostname or "") if final_url else ""
    return bool(_PARKED_HOST.search(host) or _PARKED_BODY.search(body or ""))


def probe(url, timeout=12) -> dict:
    import requests
    out = {"checked": int(time.time()), "v": PROBE_VERSION}
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"}, timeout=timeout,
                         allow_redirects=True, stream=True)
        out["status"] = r.status_code
        if r.url and r.url != url:
            out["final"] = r.url
        if page_is_parked("", r.url or ""):
            out["parked"] = True
        if r.status_code == 200 and "html" in (r.headers.get("Content-Type") or "").lower():
            body = b""
            for chunk in r.iter_content(65536):
                body += chunk
                if len(body) > 1_500_000:
                    break
            txt = body.decode(r.encoding or "utf-8", "replace")
            if page_says_cancelled(txt):
                out["cancelled"] = True
            if page_is_parked(txt, r.url or ""):
                out["parked"] = True
        r.close()
    except Exception as ex:  # a timeout or a refused connection is not a dead page
        out["status"] = 0
        out["error"] = type(ex).__name__
    return out


def check(urls, status=None, max_age=MAX_AGE, workers=16, path=STATUS_PATH) -> dict:
    """Probe each http(s) url not answered within max_age; save and return the whole map."""
    status = load(path) if status is None else status
    now = time.time()
    todo = sorted({u for u in urls if isinstance(u, str) and u.startswith("http")
                   and (now - (status.get(u) or {}).get("checked", 0) > max_age
                        or (status.get(u) or {}).get("v", 1) < PROBE_VERSION)})
    if todo and os.environ.get("TG_LINK_CHECK", "1") != "0":
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for u, res in zip(todo, ex.map(probe, todo)):
                status[u] = res
        save(status, path)
    return status


def row_links(e) -> list:
    own = [u for u in list(e.get("source_urls") or []) + [e.get("url") or "", e.get("listing_page") or ""] if u]
    # and the venue calendar tools/site_list.best_link falls back to when every link of the row is dead (round 7)
    try:
        from tools.site_list import venue_calendar
        own += [c for c in {venue_calendar(u) for u in own} if c and c not in own]
    except Exception:
        pass
    return own


def week_links(week_key) -> list:
    data = json.load(open(os.path.join(ROOT, "data", "events", f"{week_key}_all.json"), encoding="utf-8"))
    rows = data["events"] if isinstance(data, dict) else data
    # and the rows the page carries forward from the first deck (round 7: two Cain's 410s came in that way)
    try:
        man = json.load(open(os.path.join(ROOT, "data", "posts", week_key, "slide_manifest.json"), encoding="utf-8"))
        rows = list(rows) + list(man.get("carry_rows") or [])
    except Exception:
        pass
    return [u for e in rows if isinstance(e, dict) for u in row_links(e)]


if __name__ == "__main__":
    args = sys.argv[1:]
    urls = args[args.index("--url") + 1:] if "--url" in args else week_links(args[0])
    st = check(urls, max_age=0 if "--url" in args else MAX_AGE)
    dead = sorted(u for u in set(urls) if (st.get(u) or {}).get("status") in (404, 410))
    print(f"[link_check] {len(set(urls))} link(s), {len(dead)} dead (404/410)")
    for u in dead:
        print(f"  {st[u]['status']} {u}")
