"""Put "this week at the bar" on the bar guides that already rank (2026-12-24).

Search Console, Nov 26 to Dec 23: "tulsa eagle" was shown 246 times and "club majestic tulsa" 79 times, at positions 7 to 8.
The bars' own websites are dead, so these guides are among the few live answers for a bar by name, and none of them said
what was on this week. This writes that block, as plain HTML a crawler can read, between two markers on each guide:

    <!-- THIS-WEEK-AT:START --> ... <!-- THIS-WEEK-AT:END -->

It reads the same rendered week the website and the feeds use, so it can't disagree with the home page. A bar with nothing
listed gets a block that says so. Runs in the weekly prep, next to gen_topic_pages.py.

    python tools/venue_now.py              write the blocks and move those pages' sitemap dates
    python tools/venue_now.py --check      fail if a block is missing, stale or empty of both rows and an honest note
    python tools/venue_now.py --selftest   prove matching, caps, sorting and the empty state on made-up rows
"""
import argparse
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

DOCS = os.path.join(config.PROJECT_DIR, "docs")
BASE = "https://www.tulsagays.com/blog/"
START, END = "<!-- THIS-WEEK-AT:START -->", "<!-- THIS-WEEK-AT:END -->"
NIGHTS_START, NIGHTS_END = "<!-- DRAG-NIGHTS:START -->", "<!-- DRAG-NIGHTS:END -->"   # the drag guide's standing nights, from data/every_week.json
esc = lambda s: html.escape(str(s or ""), quote=True)

VENUES = {
    "eagle": dict(name="Tulsa Eagle", the="the Tulsa Eagle", rx=r"\btulsa eagle\b|\b1338 e\.? (?:3rd|third)\b", addr="1338 E 3rd St", ig="https://www.instagram.com/tulsaeagle/",
                  page="first-time-tulsa-eagle.html"),
    "majestic": dict(name="Club Majestic", the="Club Majestic", rx=r"\bclub majestic\b|\b124 n\.? boston\b", addr="124 N Boston Ave", ig="https://www.instagram.com/clubmajestictulsa/",
                     page="first-time-club-majestic-tulsa.html"),
    "ybr": dict(name="Yellow Brick Road", the="Yellow Brick Road", rx=r"\byellow brick road\b|\bybr\b|\b2630 e\.? 15th\b", addr="2630 E 15th St", ig="https://www.instagram.com/tulsaybr/",
                page="first-time-ybr-tulsa.html"),
}
DRAG = re.compile(r"\bdrag\b|\bqueens?\b|\bDRAGNIFICENT\b", re.I)
# a night is drag for what it is, not for its title: three nights of Rocky Horror with drag hosts weren't on the drag page (2026-12-31)
IS_DRAG = re.compile(r"\bdrag (?:queens?|kings?|shows?|brunch\w*|bingo|perform\w*|artists?|hosts?|race|roulette|revue|nights?|pageant\w*)\b|\bbrings the drag\b|\bdrag by\b", re.I)
FILLER = re.compile(r"touchtunes|bingo|shenanigans|derby|happy hour", re.I)   # a bar's own filler is a regular night, whatever our lists can prove
SOME = re.compile(r"\bsome (?:weeks|sundays|nights)\b|\blately\b|\boften\b|\bmost (?:fri|satur|sun)days\b|\bfirst saturdays? of\b|\bthe club posts\b", re.I)
PAGES = [("first-time-tulsa-eagle.html", ["eagle"]), ("first-time-club-majestic-tulsa.html", ["majestic"]), ("first-time-ybr-tulsa.html", ["ybr"]),
         ("gay-bars-tulsa.html", ["eagle", "majestic", "ybr"]), ("drag-tulsa-guide.html", "drag")]

CSS = """<style>
.twa{background:var(--bg-card,#111);border:1px solid rgba(155,30,95,.45);border-radius:10px;padding:1.1rem 1.25rem 1.2rem;margin:0 0 2rem}
.twa h2{margin:0 0 .2rem;padding:0;border:0}.twa h3{margin:1.2rem 0 .2rem}.twa p{margin:0 0 .6rem;font-size:.95rem;line-height:1.6}
.twa ul{list-style:none;margin:0;padding:0}.twa li.twa-row{display:grid;grid-template-columns:6.2rem 1fr;gap:.2rem 1rem;margin:0;padding:.65rem 0;border-top:1px solid rgba(255,255,255,.09);line-height:1.45}
.twa .d{color:var(--text-muted);font-size:.92rem}.twa .d b{display:block;color:var(--text-primary)}.twa .e a{font-weight:700}.twa .w{display:block;color:var(--text-muted);font-size:.9rem}
.twa h3.g,.twa h4.g{margin:1rem 0 .35rem;font-size:1rem}.twa .l{display:block;font-size:.74rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--text-muted)}.twa .l.hot{color:var(--tg-pink,#FF2D6F)}
.twa .s{display:block;font-size:.95rem;line-height:1.5}
.twa li.now{background:rgba(155,30,95,.16);margin:0 -.6rem;padding-left:.6rem;padding-right:.6rem;border-radius:8px}[hidden]{display:none!important}
</style>"""
# a night out runs past midnight, so "today" turns over at 5am Tulsa time
JS = """<script>(function(){var n=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Chicago'}).format(new Date(Date.now()-18e6)),
c=new Intl.DateTimeFormat('en-GB',{timeZone:'America/Chicago',hour:'2-digit',minute:'2-digit'}).format(new Date()).split(':'),m=+c[0]*60+ +c[1]+(+c[0]<5?1440:0);
document.querySelectorAll('.twa').forEach(function(w){if(n<w.dataset.week||n>w.dataset.end)return;
w.querySelectorAll('.twa-row').forEach(function(r){if(r.dataset.d<n||(r.dataset.d===n&&+r.dataset.till<m))r.hidden=true;if(r.dataset.d===n){r.classList.add('now');r.querySelector('.d b').textContent=+r.dataset.till<=1140?'Today':'Tonight'}});
w.querySelectorAll('.twa-g').forEach(function(g){if(!g.querySelector('.twa-row:not([hidden])'))g.hidden=true});
w.querySelectorAll('.twa-b').forEach(function(x){if(x.querySelector('.twa-g')&&!x.querySelector('.twa-g:not([hidden])')){var p=document.createElement('p');p.textContent='Nothing else listed before Monday.';x.appendChild(p)}})})})();</script>"""


def drag_nights(today=None, doc=None):
    """The standing drag nights for the drag guide, by weekday, each only while its own room still announces it."""
    from scraper import every_week as E
    short = {"1st": "1st", "2nd": "2nd", "3rd": "3rd", "4th": "4th", "last": "Last", "1st+3rd": "1st and 3rd", "month": "Once a month", "weekly": "Every", "most": "Most", "some": "Some"}
    first = lambda s: s[:1].upper() + s[1:]
    rows = [(d, r) for d, rs in E.nights(today, doc).items() for r in rs if r["drag"]]
    li = "".join(
        f'<li class="twa-row"><span class="d">{short[r["freq"]]} <b>{d}{"s" if r["freq"] in ("most", "some") else ""}</b></span><span class="e"><a href="{esc(r["url"])}" target="_blank" rel="noopener">{esc(r["name"])}</a>'
        f'<span class="w">{esc(" \u00b7 ".join(x for x in (r["time"], r["place"], r["street"]) if x))}</span>'
        f'<span class="s">{esc(". ".join(x for x in (first(", ".join(y for y in (r["who"], r["cost"]) if y)), r["tip"]) if x))}{"." if r["tip"] or r["who"] or r["cost"] else ""}</span></span></li>' for d, r in rows)
    return len(rows), f'{NIGHTS_START}\n<div class="twa"><ul>{li}</ul></div>\n{NIGHTS_END}'


def load_week():
    files = sorted(f for f in os.listdir(os.path.join(config.PROJECT_DIR, "data", "events")) if re.fullmatch(r"\d{4}-W\d\d_rendered\.json", f))
    d = json.load(open(os.path.join(config.PROJECT_DIR, "data", "events", files[-1]), encoding="utf-8"))
    y, w = d["week"].split("-W")
    mon = date.fromisocalendar(int(y), int(w), 1)
    return mon, d["events"], d.get("generated") or mon.isoformat()


def nice(name):
    """CHRISTMAS LATIN NIGHT W/ DJ BLEIZ -> Christmas Latin Night with DJ Bleiz. Mixed case is left alone."""
    s = re.sub(r"\s*[\u2014\u2013]\s*", ": ", str(name or "").strip())
    s = re.sub(r":\s*[A-Za-z]{3,9}\.? \d{1,2}(?:st|nd|rd|th)?\s*[-:]\s*(?!\d)", ": ", s)  # the row already carries the date
    letters = [c for c in s if c.isalpha()]
    if len(letters) > 5 and sum(c.isupper() for c in letters) / len(letters) > .7:
        small = {"and", "the", "of", "at", "in", "a", "an", "on", "for", "to", "with"}
        s = re.sub(r"\bW/\s*", "with ", s, flags=re.I)
        s = " ".join(w if w in ("DJ", "MC", "YBR", "BYOB", "LGBTQ+", "ICAO", "OKEQ", "NYE", "EBA", "HIV") else (w.lower() if w.lower() in small and i else w[:1].upper() + w[1:].lower()) for i, w in enumerate(s.split()))
    return s


def when(t):
    """'2:00 PM - 8:00 PM' -> '2 to 8pm'; '6:30 PM' -> '6:30pm'; '2:00 PM & 7:30 PM' -> '2pm and 7:30pm'."""
    from content.textclean import show_times
    if show_times(t):
        return " and ".join(when(x) for x in show_times(t))
    ps = re.findall(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M", str(t or ""), re.I)
    f = lambda p, ap=True: p[0] + (":" + p[1] if p[1] and p[1] != "00" else "") + (p[2].lower() + "m" if ap else "")
    return "" if not ps else (f(ps[0]) if len(ps) == 1 else f"{f(ps[0], ps[0][2].lower() != ps[1][2].lower())} to {f(ps[1])}")


def minutes(t):
    m = re.search(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M", str(t or ""), re.I)
    if not m:
        return 24 * 60
    h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "P" else 0)
    return (h + 24 if h < 5 else h) * 60 + int(m.group(2) or 0)


def drag(e):
    """2 a drag night, 1 a night that has drag some weeks, 0 neither: from its title, its host, or a sentence about it."""
    from eotw_selector import _is_drag_racing
    if _is_drag_racing(e):
        return 0
    if DRAG.search(e["name"]) or re.search(r"\bdrag\b", e.get("_host") or "", re.I):
        return 2
    says = [s for f in ("own_line", "source_description") for s in re.split(r"(?<=[.!?])\s+", str(e.get(f) or "")) if IS_DRAG.search(s)]
    return 0 if not says else 2 if any(not SOME.search(s) for s in says) else 1


def labels(mon, events):
    """e -> (its kind: 0 special, 1 not weekly, 2 and up a regular night; the words the home page prints for it)."""
    from tools import specials as S
    book = S.Book(S.week_key(mon), rows=events)

    def lab(e):
        kind, words = book.kind(e), S.badge(book, e)
        return (2 if kind == 1 and not words and FILLER.search(e["name"]) else kind), words
    return lab


def till(e):
    """The minute of its own night a row stops being tonight's: its posted end; without one a bar's evening runs to 2 AM, anything else three hours."""
    ps = re.findall(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M", str(e.get("time") or ""), re.I)
    if not ps:
        return 29 * 60
    s = minutes(e.get("time"))
    if re.search(r"\d\s*[AP]\.?M\s*(?:-|to|\u2013)\s*\d", str(e["time"]), re.I) and len(ps) > 1:
        x = minutes("%s:%s %sM" % (ps[-1][0], ps[-1][1] or "00", ps[-1][2]))
        return x if x > s else x + 24 * 60
    return 26 * 60 if s >= 17 * 60 and venue_of(e) else s + 180


def pick(events, mon, rx):
    a, b, seen, out = mon.isoformat(), (mon + timedelta(6)).isoformat(), set(), []
    for e in events:
        hay = f"{e.get('venue') or ''}"
        if not (a <= (e.get("date") or "") <= b) or not (drag(e) if rx is DRAG else rx.search(hay)) or re.search(r"cancel|postpon", e["name"], re.I):
            continue
        k = (e["date"], re.sub(r"\W+", "", e["name"].lower())[:24])
        if k not in seen:
            seen.add(k)
            out.append(e)
    return sorted(out, key=lambda e: (e["date"], minutes(e.get("time"))))


def venue_of(e):
    return next((v for v in VENUES.values() if re.search(v["rx"], e.get("venue") or "", re.I)), None)


def lists(rows, show_venue, lab, some=(), h=3):
    """What isn't on every week, then the regular nights, then the nights that have drag only some weeks."""
    out = ""
    for head, part in (("Not every week", [e for e in rows if lab(e)[0] < 2]), ("The regular nights", [e for e in rows if lab(e)[0] >= 2]), ("Drag some weeks, so look before you go", some)):
        if part:
            out += f'<div class="twa-g"><h{h} class="g">{head}</h{h}><ul>{"".join(row(e, show_venue, lab) for e in part)}</ul></div>'
    return out


def row(e, show_venue, lab):
    d = date.fromisoformat(e["date"])
    v = venue_of(e)
    where = v["name"] if v else re.sub(r",.*", "", e.get("venue") or "")
    url = e.get("url") or (v or {}).get("ig") or "/"
    (kind, words), line = lab(e), str(e.get("own_line") or "").strip()
    return (f'<li class="twa-row" data-d="{e["date"]}" data-till="{till(e)}"><span class="d"><b>{d:%A}</b>{d:%b} {d.day}</span><span class="e">' + (f'<span class="l{" hot" if kind < 2 else ""}">{esc(words)}</span>' if words else "")
            + f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(nice(e["name"]))}</a>'
            f'<span class="w">{esc(" · ".join(x for x in (when(e.get("time")), where if show_venue else "") if x))}</span>' + (f'<span class="s">{esc(line)}</span>' if line else "") + "</span></li>")


def ld(rows):
    out = []
    for e in rows:
        v = venue_of(e)
        m = re.search(r"(\d{1,2})(?::(\d\d))?\s*([AP])M", str(e.get("time") or ""), re.I)
        if not (v and m):
            continue
        h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "P" else 0)
        off = config_offset(date.fromisoformat(e["date"]))
        out.append({"@context": "https://schema.org", "@type": "Event", "name": nice(e["name"]), "startDate": f'{e["date"]}T{h:02d}:{m.group(2) or "00"}:00{off}',
                    "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "url": e.get("url") or v["ig"],
                    "location": {"@type": "BarOrPub", "name": v["name"], "address": {"@type": "PostalAddress", "streetAddress": v["addr"], "addressLocality": "Tulsa", "addressRegion": "OK", "addressCountry": "US"}}})
    return f'<script type="application/ld+json">{json.dumps(out, ensure_ascii=False)}</script>' if out else ""


def config_offset(d):
    from zoneinfo import ZoneInfo
    o = datetime(d.year, d.month, d.day, 20, tzinfo=ZoneInfo("America/Chicago")).utcoffset()
    return f"-{int(-o.total_seconds() // 3600):02d}:00"


def span(mon):
    e = mon + timedelta(6)
    return f"{mon:%B} {mon.day} to {e.day}" if mon.month == e.month else f"{mon:%B} {mon.day} to {e:%B} {e.day}"


def none_line(v):
    return (f'<p>Nothing dated is listed for {esc(v["the"])} this week. <a href="{v["ig"]}" target="_blank" rel="noopener">Check its Instagram</a> before you put your shoes on.</p>')


def block(keys, events, mon, lab=None):
    week, all_rows, lab = span(mon), [], lab or labels(mon, events)
    if keys == "drag":
        rows = pick(events, mon, DRAG)
        all_rows, title = rows, "Drag in Tulsa This Week"
        sure = [e for e in rows if drag(e) == 2]
        body = ("" if sure else '<p>No drag shows posted for this week yet. The queens announce late, so check back before the weekend.</p>') + f'<div class="twa-b">{lists(sure, True, lab, [e for e in rows if drag(e) == 1])}</div>'
    elif len(keys) == 1:
        v = VENUES[keys[0]]
        rows = all_rows = pick(events, mon, re.compile(v["rx"], re.I))
        title = f'This Week at {v["the"]}'
        body = f'<div class="twa-b">{lists(rows, False, lab)}</div>' if rows else none_line(v)
    else:
        title, body = "This Week at Tulsa's Gay Bars", ""
        for k in keys:
            v = VENUES[k]
            rows = pick(events, mon, re.compile(v["rx"], re.I))
            all_rows += rows
            body += f'<h3><a href="{v["page"]}">{esc(v["name"])}</a></h3>' + (f'<div class="twa-b">{lists(rows, False, lab, h=4)}</div>' if rows else none_line(v))
    foot = '<p style="margin:.9rem 0 0"><a href="/">See everything on in queer Tulsa this week</a> · <a href="/guides/every-week-in-gay-tulsa.html">The regular nights, every week</a></p>'
    return (f'{START}\n{CSS}\n<section class="twa" data-week="{mon.isoformat()}" data-end="{(mon + timedelta(6)).isoformat()}">\n<h2 id="this-week">{esc(title)}</h2>\n'
            f'<p>{week}, from {"the venues' own" if len(keys) != 1 or keys == "drag" else "the bar's own"} posts and event pages.</p>\n{body}\n{foot}\n</section>\n{ld(all_rows)}{JS}\n{END}'), len(all_rows)


def put(h, b):
    if START in h:
        return re.sub(re.escape(START) + r".*?" + re.escape(END), lambda m: b, h, count=1, flags=re.S)
    m = re.search(r'<(?:div|nav|aside|section)\b[^>]*class="[^"]*\btoc-box\b[^"]*"[^>]*>', h)  # the contents box, whatever tag a guide uses
    return h[:m.start()] + b + "\n\n" + h[m.start():]


def build():
    mon, events, gen = load_week()
    changed = []
    for page, keys in PAGES:
        p = os.path.join(DOCS, "blog", page)
        h = open(p, encoding="utf-8", newline="").read()
        crlf = "\r\n" in h
        b, n = block(keys, events, mon)
        new = put(h.replace("\r\n", "\n"), b)
        if keys == "drag" and NIGHTS_START in new:
            k, own = drag_nights()
            new = re.sub(re.escape(NIGHTS_START) + r".*?" + re.escape(NIGHTS_END), lambda m: own, new, count=1, flags=re.S)
            print(f"venue_now: {page}: {k} standing drag nights")
        new = new.replace("\n", "\r\n") if crlf else new
        if new != h:
            open(p, "w", encoding="utf-8", newline="").write(new)
            changed.append(page)
        print(f"venue_now: {page}: {n} rows")
    if changed:  # only pages that really changed get a new date
        sp = os.path.join(DOCS, "sitemap.xml")
        s = open(sp, encoding="utf-8", newline="").read()
        for page in changed:
            s = re.sub(r"(<loc>" + re.escape(BASE + page) + r"</loc>\s*<lastmod>)[^<]*", lambda m: m.group(1) + date.today().isoformat(), s)
        open(sp, "w", encoding="utf-8", newline="").write(s)
    print(f"venue_now: week of {mon}, {len(changed)} pages updated")
    from tools import next_shows   # the drag shows that already have a date, on the brunch and drag guides
    return next_shows.build()


def check():
    mon, events, _ = load_week()
    bad = []
    for page, keys in PAGES:
        h = open(os.path.join(DOCS, "blog", page), encoding="utf-8").read()
        m = re.search(re.escape(START) + r"(.*?)" + re.escape(END), h, re.S)
        if not m:
            bad.append(f"{page}: no block")
            continue
        b, n = m.group(1), block(keys, events, mon)[1]
        if f'data-week="{mon.isoformat()}"' not in b:
            bad.append(f"{page}: block is from another week")
        if b.count('class="twa-row"') != n:
            bad.append(f"{page}: {b.count('class=\"twa-row\"')} rows, the week has {n}")
        if not n and "Nothing dated is listed" not in b and "No drag shows posted" not in b:
            bad.append(f"{page}: empty and doesn't say so")
        if "\u2014" in b:
            bad.append(f"{page}: em dash")
        for j in re.findall(r'<script type="application/ld\+json">(.*?)</script>', b, re.S):
            json.loads(j)
        if keys == "drag":
            own = re.search(re.escape(NIGHTS_START) + r"(.*?)" + re.escape(NIGHTS_END), h, re.S)
            if not own or own[1].count('class="twa-row"') < 5 or "Club Majestic" not in own[1]:
                bad.append(f"{page}: the standing drag nights are missing")
    from tools import next_shows
    print("venue_now check:", "OK" if not bad else bad)
    return 1 if bad or next_shows.check() else 0


def selftest():
    mon = date(2026, 12, 21)
    ev = [dict(name="CHRISTMAS LATIN NIGHT W/ DJ BLEIZ", date="2026-12-25", time="10:00 PM", venue="1338 E 3rd St, Tulsa, OK", url="https://x.test/1"),
          dict(name="Potluck", date="2026-12-25", time="3:00 PM", venue="Tulsa Eagle, 1338 E 3rd St", url="https://x.test/2"),
          dict(name="(Cancelled) Bingo", date="2026-12-26", time="8:00 PM", venue="Tulsa Eagle", url=""),
          dict(name="Old night", date="2026-12-18", time="8:00 PM", venue="Tulsa Eagle", url=""),
          dict(name="Desert Eagle Gun Show", date="2026-12-26", time="9:00 AM", venue="Expo Square", url=""),
          dict(name="Dinner & Drag", date="2026-12-26", time="6:30 PM", venue="Elote Cafe, 514 S Boston Ave", url="https://x.test/3"),
          dict(name="Dragon Boat Social", date="2026-12-26", time="6:30 PM", venue="River Parks", url="")]
    ev += [dict(name="The Rocky Horror Picture Show", date="2026-12-26", time="9:00 PM", venue="Circle Cinema", url="", _host="drag queen Londenn"),
           dict(name="Sunday Bingo", date="2026-12-27", time="2:00 PM", venue="The Max Retropub", url="", source_description="Bingo with a DJ, and some weeks it's drag bingo."),
           dict(name="Drag Racing Finals", date="2026-12-27", time="2:00 PM", venue="Tulsa Raceway Park", url="", description="nhra drag racing at the drag strip")]
    lab = lambda e: (0, "One night only") if e["name"].startswith("CHRISTMAS") else (2, f'Every {date.fromisoformat(e["date"]):%A}')
    b, n = block(["eagle"], ev, mon, lab)
    d, dn = block("drag", ev, mon, lab)
    y, yn = block(["ybr"], ev, mon, lab)
    at = lambda time, venue="Tulsa Eagle": till(dict(time=time, venue=venue))
    say = lambda **kw: dict(dict(day="Friday", freq="weekly", start="9pm", time="9pm", name="Queens on Friday", place=["Bar", "1 St", "https://bar.example"], drag=True, proof=dict(at="x", say="x", seen="2026-12-20")), **kw)
    nights = drag_nights(date(2026, 12, 21), {"places": {}, "nights": [say(), say(name="Bingo", drag=False), say(name="Long gone", proof=dict(at="x", say="x", seen="2026-09-01")),
                                                                       say(name="Dinner & Drag", freq="4th", who=dict(text="all ages", at="x", say="x", seen="2026-12-20"))]})
    ok = [nights[0] == 2 and "4th <b>Friday</b>" in nights[1] and "All ages." in nights[1] and "Bingo" not in nights[1] and "Long gone" not in nights[1] and "Dinner &amp; Drag" in nights[1],
          [at("2:00 PM - 8:00 PM"), at("3:00 PM"), at("8:00 PM"), at("8:00 PM", "Circle Cinema"), at("10:00 PM - 2:00 AM"), at("Doors 9 PM, Show 11 PM")] == [1200, 1080, 1560, 1380, 1560, 1560], n == 2, b.index("Not every week") < b.index("Christmas Latin Night with DJ Bleiz") < b.index("The regular nights") < b.index("Potluck") and 'l hot">One night only' in b, "Cancelled" not in b, "Old night" not in b, "Gun Show" not in b,
          dn == 3 and "Elote Cafe" in d and "Dragon" not in d and "Racing" not in d and "Rocky Horror" in d.split("Drag some weeks")[0] and "Sunday Bingo" in d.split("Drag some weeks")[1], yn == 0 and "Nothing dated is listed for Yellow Brick Road" in y, when("2:00 PM - 8:00 PM") == "2 to 8pm", nice("Dinner & Drag: Dec. 26th - Ho Ho Ho") == "Dinner & Drag: Ho Ho Ho", when("11:00 AM - 2:00 PM") == "11am to 2pm",
          when("6:30 PM") == "6:30pm", '"startDate": "2026-12-25T22:00:00-06:00"' in b, put('a<div class="toc-box">', b).count(START) == 1, put(put('a<div class="toc-box">', b), y).count(START) == 1]
    print("venue_now selftest:", "PASS" if all(ok) else "FAIL %s" % [i for i, x in enumerate(ok) if not x], f"{sum(ok)}/{len(ok)}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--check", action="store_true")
    a.add_argument("--selftest", action="store_true")
    o = a.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(selftest() if o.selftest else check() if o.check else build())
