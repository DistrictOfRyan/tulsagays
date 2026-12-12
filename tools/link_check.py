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


def probe(url, timeout=12) -> dict:
    import requests
    out = {"checked": int(time.time())}
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"}, timeout=timeout,
                         allow_redirects=True, stream=True)
        out["status"] = r.status_code
        if r.url and r.url != url:
            out["final"] = r.url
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
                   and now - (status.get(u) or {}).get("checked", 0) > max_age})
    if todo and os.environ.get("TG_LINK_CHECK", "1") != "0":
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for u, res in zip(todo, ex.map(probe, todo)):
                status[u] = res
        save(status, path)
    return status


def row_links(e) -> list:
    return [u for u in list(e.get("source_urls") or []) + [e.get("url") or "", e.get("listing_page") or ""] if u]


def week_links(week_key) -> list:
    data = json.load(open(os.path.join(ROOT, "data", "events", f"{week_key}_all.json"), encoding="utf-8"))
    rows = data["events"] if isinstance(data, dict) else data
    return [u for e in rows if isinstance(e, dict) for u in row_links(e)]


if __name__ == "__main__":
    args = sys.argv[1:]
    urls = args[args.index("--url") + 1:] if "--url" in args else week_links(args[0])
    st = check(urls, max_age=0 if "--url" in args else MAX_AGE)
    dead = sorted(u for u in set(urls) if (st.get(u) or {}).get("status") in (404, 410))
    print(f"[link_check] {len(set(urls))} link(s), {len(dead)} dead (404/410)")
    for u in dead:
        print(f"  {st[u]['status']} {u}")
