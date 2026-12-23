"""Find directory links that are dead or now lead to someone else's site.

    python tools/directory_link_check.py [page_url ...]   # default: the live Tulsa directory

Three outcomes, never two: GONE (404/410 or the domain does not resolve), MOVED (lands on a different
domain: read it, it may be a rename or a hijacked domain), COULD NOT CHECK (403, TLS or timeout: not
evidence of anything, open it in a browser). Read-only. Exit 1 if anything is GONE or MOVED.
Origin: 2026-12-23, dvltulsa.com and freyatulsa.com were redirecting to unrelated foreign sites.
Run it twice, spaced, before removing a link: one failed fetch is one sample.
"""
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib.parse import urlparse

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
SKIP = re.compile(r"instagram|facebook|google|gstatic|tiktok|twitter|//x\.com|linkedin|yelp|jsdelivr|unpkg")


def host(u):
    return urlparse(u).netloc.lower().removeprefix("www.")


def check(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=12) as r:
            return ("MOVED", u, r.geturl()) if host(r.geturl()) != host(u) else ("OK", u, "")
    except urllib.error.HTTPError as e:
        if e.geturl() and host(e.geturl()) != host(u):
            return "MOVED", u, f"{e.geturl()} (HTTP {e.code})"
        return ("GONE" if e.code in (404, 410) else "COULD NOT CHECK"), u, f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001 - every failure must be reported, never read as OK
        return ("GONE" if "getaddrinfo" in str(e) else "COULD NOT CHECK"), u, str(e)[:90]


def main():
    bad = 0
    for page in sys.argv[1:] or ["https://www.tulsagays.com/directory.html"]:
        html = urllib.request.urlopen(urllib.request.Request(page, headers=UA), timeout=20).read().decode("utf-8")
        links = {unescape(u) for u in re.findall(r'href="(https?://[^"]+)"', html)}
        links = sorted(u for u in links if host(u) != host(page) and not SKIP.search(u))
        with ThreadPoolExecutor(16) as ex:
            rows = list(ex.map(check, links))
        print(f"{page}: {len(links)} links, {sum(r[0] == 'OK' for r in rows)} ok")
        for r in sorted(r for r in rows if r[0] != "OK"):
            print("  ", *r)
            bad += r[0] in ("GONE", "MOVED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
