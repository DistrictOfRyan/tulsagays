"""The list of calendars we already read, on docs/submit.html (2026-12-30).

A bar that finds its name there doesn't have to send anything, and one that just sent its calendar sees it on the page. The names come from
the places whose events reached our list in the last eight weeks (scraper/community_local.py READS) and from data/community_sources.json.

  python tools/gen_submit_page.py            write the list into the page
  python tools/gen_submit_page.py --check    the page has the list, the address, and no old promise
"""
import html
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scraper")):
    if _p not in sys.path:
        sys.path.insert(0, _p) if _p == ROOT else sys.path.append(_p)
PAGE = os.path.join(ROOT, "docs", "submit.html")
A, B = "<!-- READ-LIST:start -->", "<!-- READ-LIST:end -->"


def names():
    """[(name, link)] in alphabetical order: every calendar that is read now, once each."""
    import community_local as LOCAL
    import community_sources as CS
    out = {}
    for name, url in LOCAL.reading_now():
        out.setdefault(name.lower(), (name, url))
    for s in CS.load()["sources"]:
        if s["status"] == "active":
            short = CS.short(s["name"])
            out.setdefault(short.lower(), (short, s["url"]))
    return sorted(out.values(), key=lambda x: re.sub(r"^the ", "", x[0].lower()))


def block(rows):
    links = "".join('\n                    <li><a href="%s" target="_blank" rel="noopener">%s</a></li>' % (html.escape(u, quote=True), html.escape(n)) for n, u in rows)
    return """%s
            <details class="read-list">
                <summary>We already read %d calendars. Are you on the list?</summary>
                <p>If you are, you don't have to send anything.</p>
                <ul>%s
                </ul>
            </details>
            %s""" % (A, len(rows), links, B)


def main():
    with open(PAGE, encoding="utf-8", newline="") as f:
        s = f.read()
    if "--check" in sys.argv:
        bad = [w for w in ("mailto:events@tulsagays.com", "calendar", A, 'class="read-list"') if w not in s] + [w for w in ("within 24 hours", "Deploy ONLY") if w in s]
        n = len(re.findall(r"<li><a href=\"https?://", s[s.find(A):s.find(B)]))
        print("submit page: %d calendars listed, %s" % (n, "missing or wrong: %s" % bad if bad else "all there"))
        return 1 if bad or n < 15 else 0
    rows = names()
    new = re.sub(re.escape(A) + r"[\s\S]*?" + re.escape(B), lambda m: block(rows).replace("\n", "\r\n" if "\r\n" in s else "\n"), s, count=1)
    if new != s:
        with open(PAGE, "w", encoding="utf-8", newline="") as f:
            f.write(new)
    print("submit page: %d calendars listed" % len(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
