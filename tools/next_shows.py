"""The drag shows that already have a date, on the guides people find by searching for them (2026-12-31).

Elote sells tickets for its shows half a year ahead: eight of them on this day, and the brunch guide, the page a search for "elote drag
brunch" ends on, named none. Its own events feed has every title, date and ticket link. The drag guide adds the drag rows of
data/big_dates.json, so somebody planning a trip sees the touring show in February next to the brunch in March.

    <!-- NEXT-SHOWS:START --> ... <!-- NEXT-SHOWS:END -->

tools/venue_now.py runs this after its own blocks, so the weekly prep and the morning check keep it current. When the feed can't be read
the blocks stay as they are, and a date that has passed hides itself.

    python tools/next_shows.py              read the feed and write the blocks
    python tools/next_shows.py --check      no network: each block is there, in order, nothing double
    python tools/next_shows.py --selftest
"""
import argparse
import html
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from tools import venue_now as V  # noqa: E402

FEED = "https://www.elotetulsa.com/events?format=json"
START, END = "<!-- NEXT-SHOWS:START -->", "<!-- NEXT-SHOWS:END -->"
ELOTE = dict(place="Elote Cafe & Catering", street="514 S Boston Ave")
PAGES = [("elote-drag-brunch-tulsa.html", "elote"), ("drag-brunch-gay-tulsa.html", "brunch"), ("drag-tulsa-guide.html", "drag")]
NONE = '<p>No date is up yet. <a href="https://www.elotetulsa.com/events" target="_blank" rel="noopener">Elote\'s events page</a> has the next one first.</p>'
IS_DRAG = re.compile(r"\bdrag\b|\bqueens?\b|\bmiss gay\b|\bimperial court\b", re.I)
esc = V.esc

# One sentence per show, written by hand from Elote's own page and its ticket pages, read on 2026-12-31. It prints only while the feed still
# has that word in the title on that day.
LINES = [
    ("2027-01-09", "Britney", "Five queens, two shows, nothing but Britney."),
    ("2027-01-22", "Black Light", "Neon drag under black light. One show, so one chance."),
    ("2027-02-13", "Married", "A full bridal party of queens, the day before Valentine's."),
    ("2027-02-26", "Candle", "Candlelight, big wigs and very dramatic lip-syncs."),
    ("2027-03-13", "Cartoons", "Cartoon costumes and throwback songs, with mimosas instead of cereal."),
    ("2027-04-10", "Icons", "Cher, Madonna and RuPaul, as told by the queens."),
    ("2027-05-08", "Mumus", "Caftans, bold prints and salt rims, the day before Mother's Day. Bring her."),
    ("2027-06-12", "Pride", "Pride month's brunch. Wear the flag, mind the salsa."),
]


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def clean(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", str(s or ""))))
    return re.sub(r"\s+", " ", s.replace("\u2019", "'").replace("\u2014", ", ").replace("\u2013", "-")).strip()


def title_case(s):
    """'Queer icons' -> 'Queer Icons'; a small word inside a title stays small."""
    ws = s.split(" ")
    return " ".join(w if i and w in ("in", "of", "the", "and", "at", "a", "an", "to", "with", "for") else w[:1].upper() + w[1:] for i, w in enumerate(ws))


def elote(data):
    """The feed's drag shows, soonest first: date, end, name, kind, time (as printed), start and till (minutes), url, what."""
    from zoneinfo import ZoneInfo
    tz, out = ZoneInfo("America/Chicago"), []
    for it in data.get("upcoming") or []:
        t = clean(it.get("title"))
        if not it.get("startDate") or not re.search(r"\bdrag\b", t, re.I) or re.search(r"cancel|postpon|sold out", t, re.I):
            continue
        a, b = (datetime.fromtimestamp(int(it.get(k) or it["startDate"]) / 1000, timezone.utc).astimezone(tz) for k in ("startDate", "endDate"))
        body = clean(it.get("body"))
        kind = "Drag dinner" if re.search(r"drag dinner|dinner (?:&|and) drag", t, re.I) else "Drag brunch" if re.search(r"brunch", t, re.I) else "Drag show"
        name = title_case(re.sub(r"\s*-\s*Elote'?s Drag (?:Brunch|Dinner|Show)\s*$", "", t, flags=re.I).strip()) or t
        two = re.search(r"\b(\d{1,2}(?::\d\d)?)\s*([ap])\.?m\.?\s*(?:&|and)\s*(\d{1,2}(?::\d\d)?)\s*([ap])\.?m\b", body, re.I)
        clock = lambda d: f"{d.hour % 12 or 12}{f':{d.minute:02d}' if d.minute else ''}{'a' if d.hour < 12 else 'p'}m"
        time = f"{two[1]}{two[2].lower()}m and {two[3]}{two[4].lower()}m" if two and clock(a) == f"{two[1]}{two[2].lower()}m" else clock(a)
        link = re.search(r"https://www\.eventbrite\.com/e/[^\"'?\s<]+", str(it.get("body") or ""))
        day, start = a.date().isoformat(), a.hour * 60 + a.minute
        out.append(dict(ELOTE, date=day, end="", name=name, kind=kind, time=time, start=start, iso=a.isoformat(), till=b.hour * 60 + b.minute if b.date() == a.date() and b > a else start + 180,
                        url=link[0] if link else "https://www.elotetulsa.com" + str(it.get("fullUrl") or "/events"),
                        what=next((w for d, word, w in LINES if d == day and word.lower() in t.lower()), "")))
    return sorted(out, key=lambda s: (s["date"], s["start"]))


def big(rows, have):
    """The drag rows of data/big_dates.json, without a show the feed already has."""
    out = []
    for r in rows:
        # by its own name, or marked "drag": the chili cook-off's sentence only mentions January's drag show
        if not r.get("gay") or not (r.get("drag") or IS_DRAG.search(r["name"])) or any(s["date"] == r["date"] and "elote" in r["where"].lower() for s in have):
            continue
        m = re.match(r"(\d{1,2})(?::(\d\d))?\s*([ap])m", r.get("time") or "")
        start = (int(m[1]) % 12 + (12 if m[3] == "p" else 0)) * 60 + int(m[2] or 0) if m else 0
        out.append(dict(date=r["date"], end=r.get("end") or "", name=r["name"], kind=r["where"], time=r.get("time") or "", start=start, till=26 * 60, url=r["url"], what=r.get("what") or "", place=r["where"], street=r.get("street") or "", iso=""))
    return out


def row(s, page):
    d, e = date.fromisoformat(s["date"]), date.fromisoformat(s["end"] or s["date"])
    days = f"{d:%b} {d.day}" + ("" if e == d else f" to {e.day}" if e.month == d.month else f" to {e:%b} {e.day}")
    own = s["place"] == ELOTE["place"]
    head = s["kind"] if own else ""
    line = " \u00b7 ".join(x for x in (s["time"], (("Elote" if own else s["place"]) if page == "drag" else "")) if x)
    return (f'<li class="twa-row" data-d="{e.isoformat()}" data-till="{s["till"]}"><span class="d"><b>{d:%A}</b>{days}</span><span class="e">' + (f'<span class="l hot">{esc(head)}</span>' if head else "")
            + f'<a href="{esc(s["url"])}" target="_blank" rel="noopener">{esc(s["name"])}</a>' + (f'<span class="w">{esc(line)}</span>' if line else "") + (f'<span class="s">{esc(s["what"])}</span>' if s["what"] else "") + "</span></li>")


def ld(rows):
    out = [{"@context": "https://schema.org", "@type": "Event", "name": f'{s["name"]} ({s["kind"]} at Elote)', "startDate": s["iso"], "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "url": s["url"],
            "location": {"@type": "Restaurant", "name": s["place"], "address": {"@type": "PostalAddress", "streetAddress": s["street"], "addressLocality": "Tulsa", "addressRegion": "OK", "postalCode": "74103", "addressCountry": "US"}}}
           for s in rows if s["iso"]]
    return f'<script type="application/ld+json">{json.dumps(out, ensure_ascii=False)}</script>' if out else ""


def rows_for(page, shows, dates, today):
    rows = [s for s in shows if page != "brunch" or s["kind"] == "Drag brunch"]
    if page == "drag":
        rows = rows + big(dates, shows)
    return sorted((s for s in rows if (s["end"] or s["date"]) >= today.isoformat()), key=lambda s: (s["date"], s["start"]))


def block(page, rows, today):
    read = f"{today:%B} {today.day}"
    head = {"elote": ("The Next Shows at Elote", f"From Elote's own calendar, read on {read}. Each title opens its ticket page."),
            "brunch": ("The Next Drag Brunches", f"All at Elote, from its own calendar, read on {read}. Each title opens its ticket page."), "drag": ("", "")}[page]
    top = f'<h2 id="next-shows">{head[0]}</h2>\n<p>{head[1]}</p>\n' if head[0] else ""
    # the drag guide carries the style and the script with its "this week" box already
    return (f'{START}\n' + ("" if page == "drag" else V.CSS + "\n") + f'<section class="twa" data-week="2026-12-28" data-end="2099-12-31" data-read="{today.isoformat()}">\n{top}{"<ul>" + "".join(row(s, page) for s in rows) + "</ul>" if rows else NONE}\n</section>\n'
            + ("" if page == "drag" else ld(rows) + V.JS + "\n") + END)


def build(get=fetch, today=None, docs=None):
    today = today or date.today()
    try:
        shows = elote(get(FEED))
    except Exception as e:
        print(f"next_shows: Elote's calendar can't be read ({str(e)[:80]}); the lists stay as they are")
        return 0
    with open(os.path.join(config.PROJECT_DIR, "data", "big_dates.json"), encoding="utf-8") as f:
        dates = json.load(f)["dates"]
    for page, kind in PAGES:
        p = os.path.join(docs or os.path.join(config.PROJECT_DIR, "docs"), "blog", page)
        with open(p, encoding="utf-8", newline="") as f:
            h = f.read()
        rows = rows_for(kind, shows, dates, today)
        t = h.replace("\r\n", "\n")
        old = re.search(re.escape(START) + r".*?" + re.escape(END), t, re.S)
        if not old:
            print(f"next_shows: {page}: no place for the list")
            continue
        new = block(kind, rows, today)
        bare = lambda s: re.sub(r'data-read="[^"]*"|read on \w+ \d+', "", s)
        if bare(old[0]) != bare(new):   # a page whose list is the same keeps its day, so nothing is published for a date alone
            t = t.replace(old[0], new)
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(t.replace("\n", "\r\n") if "\r\n" in h else t)
            if docs is None:   # a page that really changed gets a new date in the sitemap
                sp = os.path.join(config.PROJECT_DIR, "docs", "sitemap.xml")
                with open(sp, encoding="utf-8", newline="") as f:
                    s = f.read()
                with open(sp, "w", encoding="utf-8", newline="") as f:
                    f.write(re.sub(r"(<loc>" + re.escape(V.BASE + page) + r"</loc>\s*<lastmod>)[^<]*", lambda m: m[1] + today.isoformat(), s))
        print(f"next_shows: {page}: {len(rows)} shows ahead" + (f", {rows[0]['date']} to {rows[-1]['date']}" if rows else ""))
    return 0


def check():
    bad = []
    for page, kind in PAGES:
        with open(os.path.join(config.PROJECT_DIR, "docs", "blog", page), encoding="utf-8") as f:
            h = f.read()
        m = re.findall(re.escape(START) + r"(.*?)" + re.escape(END), h, re.S)
        if len(m) != 1:
            bad.append(f"{page}: {len(m)} lists")
            continue
        firsts = [(x, y) for x, y in re.findall(r'<li class="twa-row" data-d="([\d-]+)".*?<a href="([^"]+)"', m[0], re.S)]
        if not firsts and "No date is up yet" not in m[0]:
            bad.append(f"{page}: an empty list")
        if len(set(firsts)) != len(firsts):
            bad.append(f"{page}: a show twice")
        if "\u2014" in m[0] or "Elote's Drag" in m[0]:
            bad.append(f"{page}: a dash or a title that wasn't cut")
        for j in re.findall(r'<script type="application/ld\+json">(.*?)</script>', m[0], re.S):
            json.loads(j)
    print("next_shows check:", "OK" if not bad else bad)
    return 1 if bad else 0


def selftest():
    ms = lambda *a: int(datetime(*a, tzinfo=timezone.utc).timestamp() * 1000)
    feed = {"upcoming": [
        {"title": "Queer icons - Elote\u2019s Drag Brunch", "startDate": ms(2027, 4, 10, 16), "endDate": ms(2027, 4, 10, 20, 30), "fullUrl": "/events/a", "body": 'two shows\u201411am &amp; 1:30pm. <a href="https://www.eventbrite.com/e/queer-1?aff=x">Get Your Tickets!</a>'},
        {"title": "Weekend Karaoke", "startDate": ms(2027, 1, 2, 2), "endDate": ms(2027, 1, 3, 8), "fullUrl": "/events/k", "body": ""},
        {"title": "Black Light Divas!- Elote\u2019s Drag Dinner", "startDate": ms(2027, 1, 23, 0), "endDate": ms(2027, 1, 23, 2), "fullUrl": "/events/b", "body": "One show at 6:00 PM."},
        {"title": "(Cancelled) Drag Brunch", "startDate": ms(2027, 3, 13, 17), "endDate": ms(2027, 3, 13, 21), "fullUrl": "/events/c", "body": ""}]}
    s = elote(feed)
    big_rows = [dict(date="2027-04-10", end="", name="Queer Icons drag brunch", where="Elote", time="11am", gay=True, what="", url="x"),
                dict(date="2027-04-01", end="2027-04-04", name="Imperial Court: Coronation 19", where="616 W 7th St", time="", gay=True, what="Crowns.", url="https://c.example"),
                dict(date="2027-04-11", end="", name="Chili cook-off", where="Center", time="1pm", gay=True, what="From the people behind the drag show.", url="x"),
                dict(date="2027-03-14", end="", name="Dancing Queen: ABBA night", where="Cain's", time="7pm", gay=False, what="", url="x")]
    d = rows_for("drag", s, big_rows, date(2027, 1, 1))
    html_ = block("drag", d, date(2027, 1, 1))
    checks = [
        [x["name"] for x in s] == ["Black Light Divas!", "Queer Icons"], [x["kind"] for x in s] == ["Drag dinner", "Drag brunch"], [x["time"] for x in s] == ["6pm", "11am and 1:30pm"],
        [x["date"] for x in s] == ["2027-01-22", "2027-04-10"], s[1]["url"] == "https://www.eventbrite.com/e/queer-1", s[0]["url"].endswith("/events/b"), [x["till"] for x in s] == [20 * 60, 15 * 60 + 30],
        [x["name"] for x in d] == ["Black Light Divas!", "Imperial Court: Coronation 19", "Queer Icons"], "Apr 1 to 4" in html_ and 'data-d="2027-04-04"' in html_,
        [x["name"] for x in rows_for("drag", s, big_rows, date(2027, 4, 4))] == ["Imperial Court: Coronation 19", "Queer Icons"], len(rows_for("brunch", s, big_rows, date(2027, 1, 1))) == 1,
        block("elote", s, date(2027, 1, 1)).count("application/ld+json") == 1 and "<script" not in html_, build(get=lambda u: 1 / 0) == 0, "No date is up yet" in block("brunch", [], date(2027, 7, 1))]
    print("next_shows selftest:", "PASS" if all(checks) else f"FAIL {[i for i, x in enumerate(checks) if not x]}", f"{sum(map(bool, checks))}/{len(checks)}")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--check", action="store_true")
    a.add_argument("--selftest", action="store_true")
    o = a.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(selftest() if o.selftest else check() if o.check else build())
