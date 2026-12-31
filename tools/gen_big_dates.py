"""Big dates ahead in gay Tulsa: a page of their own (docs/guides/dates-worth-saving.html) and a short list on the home page.

The week's list can't show a coronation in April or a drag tour in February until it is that week, when the good seats are gone. Until
2026-12-30 nothing on the site did, and two festivals and a national tour were missing. data/big_dates.json holds one row a date, written
by hand after reading its page. --refresh opens every page again: a row whose page no longer says its date comes off and is reported, and a
page that can't be read keeps its row for six weeks, with the day it was last read printed next to it.

    python tools/gen_big_dates.py                 write the page (and add it to the sitemap)
    python tools/gen_big_dates.py --refresh       read every source again first, then write the page
    python tools/gen_big_dates.py --candidates    dates on the Equality Center's calendar and in our own list that have no row yet
    python tools/gen_big_dates.py --selftest
"""
import argparse
import html
import json
import os
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from tools import gen_topic_pages as G  # noqa: E402

SLUG = "dates-worth-saving"
URL = f"{G.BASE}/guides/{SLUG}.html"
DATA = os.path.join(config.PROJECT_DIR, "data", "big_dates.json")
UNREAD_DAYS = 42
esc = G.esc


def load(path=DATA):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def ahead(doc=None, today=None, after=None):
    """The rows not over yet, soonest first, whose page was read in the last six weeks. `after`: only what starts later than that day."""
    today = today or date.today()
    rows = [r for r in (doc or load())["dates"]
            if (r.get("end") or r["date"]) >= today.isoformat() and not r.get("gone")
            and date.fromisoformat(r["checked"]) >= today - timedelta(days=UNREAD_DAYS) and (not after or r["date"] > after.isoformat())]
    return sorted(rows, key=lambda r: (r["date"], not r["gay"]))


def when(r, long=False):
    """'Sat, Jan 30 · 7pm', 'Feb 19 to 21', 'Jan 8 to 24'."""
    a = date.fromisoformat(r["date"])
    if r.get("end"):
        b = date.fromisoformat(r["end"])
        return f"{a:%b} {a.day} to " + (f"{b.day}" if a.month == b.month else f"{b:%b} {b.day}")
    day = f"{a:%A}, {a:%B} {a.day}" if long else f"{a:%a}, {a:%b} {a.day}"
    return day + (f" · {r['time']}" if r.get("time") else "")


# ------------------------------------------------------------------ reading the sources again

def _plain(raw):
    ld = " ".join(re.findall(r'"(?:startDate|endDate)"\s*:\s*"([^"]+)"', raw))
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", raw))) + " " + ld


def read(url):
    """The page's words, by a plain request, then in a headless browser when the plain copy is empty. Raises when neither opens."""
    if url.lower().endswith(".pdf"):
        import io
        from pypdf import PdfReader
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        return re.sub(r"\s+", " ", " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(urllib.request.urlopen(req, timeout=40).read())).pages))
    text, why = "", None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/139 Safari/537.36"})
        text = _plain(urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        why = exc
    if len(text) < 1500:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            try:
                g = b.new_page()
                g.goto(url, wait_until="domcontentloaded", timeout=40000)
                g.wait_for_timeout(4000)
                text = _plain(g.content())
            finally:
                b.close()
    if len(text) < 300 or re.search(r"verif\w+ (?:you are|that you're) (?:not a bot|human)|security verification", text, re.I):
        raise RuntimeError(f"not readable ({why or 'an empty page or a bot check'})")
    return text


def center_calendar(months):
    """[(date, title)] on the Equality Center's own calendar for those (year, month)s."""
    from scraper.okeq_calendar import CALENDAR_URL, OKEQCalendarScraper
    s, rows = OKEQCalendarScraper(), {}
    soup = s.fetch_page(CALENDAR_URL)
    if not soup:
        raise RuntimeError("the Equality Center's calendar did not open")
    box = soup.find("div", attrs={"data-calendar-id": True})
    for y, m in months:
        s._parse_events_from_soup(s._fetch_month_ajax(box["data-calendar-id"] if box else "5945", m, y), rows)
    return [(e["date"], e["name"], e) for e in rows.values()]


def refresh(doc, today=None, reader=read, calendar=center_calendar):
    """Read every page again. Returns the lines worth a look: what is gone, and what could not be read."""
    today, said = today or date.today(), []
    rows = [r for r in doc["dates"] if (r.get("end") or r["date"]) >= today.isoformat()]
    urls = sorted({r["url"] for r in rows if r.get("say")})
    def one(u):
        try:
            return u, reader(u), None
        except Exception as exc:  # noqa: BLE001
            return u, "", str(exc)[:120]
    with ThreadPoolExecutor(6) as pool:
        got = {u: (t, e) for u, t, e in pool.map(one, urls)}
    cal = None
    if any(r.get("okeq") for r in rows):
        try:
            ym = sorted({(int(r["date"][:4]), int(r["date"][5:7])) for r in rows if r.get("okeq")})
            cal = {(re.sub(r"\W+", " ", n.lower()).strip()): d for d, n, _ in calendar(ym)}
            cal_err = "" if cal else "the Center's calendar came back empty"
        except Exception as exc:  # noqa: BLE001
            cal_err = str(exc)[:120]
    for r in rows:
        problems, unread = [], []
        if r.get("say"):
            text, err = got[r["url"]]
            if err:
                unread.append(err)
            else:
                problems += [f"its page no longer says /{s}/" for s in r["say"] if not re.search(s, text, re.I)]
        if r.get("okeq"):
            key = re.sub(r"\W+", " ", r["okeq"].lower()).strip()
            days = [d for n, d in (cal or {}).items() if key in n]
            if not cal:
                unread.append(cal_err)
            elif not any(r["date"] <= d <= (r.get("end") or r["date"]) for d in days):
                problems.append("the Center's calendar has it " + (f"on {days[0]}" if days else "no longer"))
        if problems:
            r["gone"] = f"{today.isoformat()}: " + "; ".join(problems)
            said.append(f"GONE  {r['date']} {r['name']}: {'; '.join(problems)} ({r['url']})")
        elif unread:
            said.append(f"UNREAD  {r['date']} {r['name']}, last read {r['checked']}: {'; '.join(unread)}")
        else:
            r.pop("gone", None)
            r["checked"] = today.isoformat()
    return said


def candidates(doc, today=None):
    """One-off dates we already hold or the Center has announced, with no row here yet. For a person (or the weekly town-news run) to read."""
    today = today or date.today()
    ym, y, m = [], today.year, today.month
    for _ in range(6):
        ym.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    from collections import Counter
    from scraper.runner import _is_cancelled
    rows = center_calendar(ym)
    n = Counter(name.lower() for _, name, _ in rows)
    pool = [(d, name, e.get("venue") or "", e.get("url") or "", "the Center") for d, name, e in rows if n[name.lower()] <= 2]
    try:
        with open(os.path.join(config.DATA_DIR, "upcoming_events.json"), encoding="utf-8") as f:
            up = json.load(f)
        up = up if isinstance(up, list) else up.get("events", [])
        times = Counter(e["name"].lower() for e in up)
        pool += [(e["date"], e["name"], e.get("venue") or "", e.get("url") or "", e.get("source") or "") for e in up
                 if times[e["name"].lower()] == 1 and not re.search(r"basketball|\bvs\.? ", e["name"], re.I)]
    except OSError:
        pass
    have = {r["date"] for r in doc["dates"]}
    out, seen = [], set()
    for d, name, venue, url, src in sorted(pool):
        if d <= (today + timedelta(days=13)).isoformat() or d in have or (d, name.lower()) in seen or _is_cancelled({"name": name}):
            continue
        seen.add((d, name.lower()))
        out.append(f"{d}  {name[:80]} | {venue[:40]} | {src} | {url[:90]}")
    return out


# ------------------------------------------------------------------ the page

def _card(r):
    c = date.fromisoformat(r["checked"])
    return (f'<div class="event-card" data-last="{r.get("end") or r["date"]}"><h3>{esc(r["name"])}</h3><p><strong>{esc(when(r))}</strong></p>'
            f'<p>{esc(", ".join(x for x in (r["where"], r["street"]) if x))}{esc(" · " + r["cost"]) if r["cost"] else ""}</p><p>{esc(r["what"])}</p>'
            f'<p>{"LGBTQ+ · " if r["gay"] else ""}Read {c:%b} {c.day} · <a href="{esc(r["url"])}" target="_blank" rel="noopener">Source</a></p></div>')


def render(rows, waiting=()):
    title = "Gay Tulsa: Dates Worth Saving"
    desc = "The big LGBTQ+ dates ahead in Tulsa, months out: drag tours, fundraisers, coronations and the shows we all go to, each read at its own source."
    body, month = [], ""
    for r in rows:
        d = date.fromisoformat(r["date"])
        if f"{d:%B %Y}" != month:
            month = f"{d:%B %Y}"
            body.append(("</div>" if body else "") + f'<h2 id="{d:%B}-{d.year}">{month}</h2><div class="topic-grid">')
        body.append(_card(r))
    body.append("</div>" if body else "")
    if waiting:
        body.append('<h2 id="no-date-yet">No date yet</h2><p>' + " ".join(f'<strong>{esc(w["name"])}:</strong> {esc(w["say"])}' for w in waiting) + "</p>")
    ld = [{"@type": "ListItem", "position": i, "name": f"{r['name']}, {when(r)}", "url": f"{URL}#{date.fromisoformat(r['date']):%B-%Y}"} for i, r in enumerate(rows, 1)]
    months = list(dict.fromkeys((f"{date.fromisoformat(r['date']):%B}", r["date"][:4]) for r in rows))
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)} | Tulsa Gays</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{URL}">
<meta property="og:title" content="{esc(title)}"><meta property="og:type" content="website"><meta property="og:url" content="{URL}">
<meta property="og:site_name" content="Tulsa Gays"><meta property="og:image" content="{G.BASE}/favicon-512.png">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Hanken+Grotesk:wght@400;500;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css">
{G.GA}
{G.STYLE}
<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@type": "ItemList", "name": title, "itemListElement": ld})}</script>
</head>
{G._header()}
<main class="container">
  <div class="week-header"><h1>Dates Worth Saving</h1><div class="rainbow-bar rainbow-gradient"></div></div>
  <div class="about-content">
    <p class="topic-intro">What's coming to gay Tulsa, far enough out to get good seats. Drag tours, fundraisers and a coronation, plus the big shows we all end up at anyway. Each date was read at its own source, and the day we last read it is on the card. Plans change, so look before you buy.</p>
    <p>{" · ".join(f'<a href="#{m}-{y}">{m}</a>' for m, y in months)}</p>
    {"".join(body)}
    <p class="topic-cta">Planning something big? <a href="/submit.html">Send it in</a> and it goes on this list. This week's events are on <a href="/">the front page</a>, and the regular nights are <a href="/guides/every-week-in-gay-tulsa.html">here</a>.</p>
  </div>
</main>
<script>(function(){{var t=new Date().toLocaleDateString('en-CA',{{timeZone:'America/Chicago'}});document.querySelectorAll('[data-last]').forEach(function(c){{if(c.dataset.last<t)c.remove()}});document.querySelectorAll('.topic-grid').forEach(function(g){{if(!g.children.length){{var h=g.previousElementSibling;if(h&&h.tagName=='H2')h.remove();g.remove()}}}})}})()</script>
{G.FOOTER}"""


def strip(after, doc=None, today=None):
    """The home page's short list: the next two LGBTQ+ dates after this week and the next big one. '' when there is nothing to say."""
    try:
        doc = doc or load()
    except (OSError, ValueError):
        return ""
    rows = ahead(doc, today or after, after)
    gay = [r for r in rows if r["gay"]]
    top = gay[:2] + [r for r in gay[2:] if r.get("big")][:1]
    if len(top) < 2:
        return ""
    li = ""
    for r in top:
        d = date.fromisoformat(r["date"])
        end = date.fromisoformat(r["end"]) if r.get("end") else None
        sub = " · ".join(x for x in ((f"To {end:%B} {end.day}" if end else f"{d:%A}" + (f", {r['time'].split(',')[0].replace(' Tulsa time', '')}" if r["time"] else "")), r["where"].replace("Dennis R. Neill ", "")) if x)
        li += (f'<li data-last="{r.get("end") or r["date"]}"><a href="guides/{SLUG}.html#{d:%B}-{d.year}"><span class="dt">{d:%b} {d.day}</span>'
               f'<span class="nm"><b>{esc(r.get("short") or r["name"])}</b> {esc(sub)}</span></a></li>')
    return (f'<div class="ahd" id="ahead"><p class="ahd-h"><b>Save the date</b><a href="guides/{SLUG}.html">All {len(rows)} dates ahead</a></p><ul>{li}</ul></div>')


def build(read_again=False):
    doc = load()
    if read_again:
        for line in refresh(doc):
            print("[big-dates]", line)
        tmp = DATA + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        os.replace(tmp, DATA)
    rows = ahead(doc)
    path = os.path.join(G.GUIDES_DIR, f"{SLUG}.html")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(render(rows, doc.get("waiting") or ()))
    os.replace(path + ".tmp", path)
    G._update_sitemap([SLUG])
    G._restamp_preferred_source()
    G.share_cards()
    print(f"[big-dates] {len(rows)} dates ahead, {sum(r['gay'] for r in rows)} of them LGBTQ+ -> docs/guides/{SLUG}.html")
    return rows


def selftest():
    doc, day = json.loads(json.dumps(load())), date(2026, 12, 30)
    for r in doc["dates"]:
        r["checked"] = "2026-12-30"
        r.pop("gone", None)
        assert r["what"].endswith((".", "!", "?")) and len(r["what"]) <= 200 and not re.search("[\u2014\u2013]", r["what"] + r["name"]), r["id"]
        assert r["url"].startswith("https://") and (r.get("say") or r.get("okeq")), r["id"]
        assert not r.get("end") or r["end"] > r["date"], r["id"]
        assert not r["gay"] or 4 < len(r["short"]) <= 40, r["id"]
    rows = ahead(doc, day)
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows) and len(rows) == len(doc["dates"])
    assert not ahead(doc, date(2027, 6, 1)) and not ahead(doc, day + timedelta(days=UNREAD_DAYS + 1)), "a past or long unread date stays"
    page = render(rows, doc["waiting"])
    assert page.count('class="event-card"') == len(rows) and "Tulsa Pride 2027" in page
    short = strip(date(2027, 1, 10), doc=doc, today=day)
    assert short.count("<li") == 3 and "Sam Briggs" in short and "Rue the Day" in short and "Les Mis" not in short and "Opera" not in short
    # refresh: a page that still says it, one that moved the date, one that doesn't open; the Center's calendar the same way
    three = {"dates": [dict(id="a", date="2027-02-01", name="A", say=["Feb 1"], url="u1", checked="2026-12-01", gay=True), dict(id="b", date="2027-02-02", name="B", say=["Feb 2"], url="u2", checked="2026-12-01", gay=True),
                       dict(id="c", date="2027-02-03", name="C", say=["Feb 3"], url="u3", checked="2026-12-01", gay=True), dict(id="d", date="2027-02-04", name="D", okeq="Chili Cookoff", url="u4", checked="2026-12-01", gay=True)]}
    pages = {"u1": "See you Feb 1", "u2": "Moved to March 9"}
    said = refresh(three, day, reader=lambda u: pages[u], calendar=lambda ym: [("2027-02-05", "2nd annual Chili Cookoff!", {})])
    a, b, c, d = three["dates"]
    assert a["checked"] == "2026-12-30" and "gone" in b and "gone" not in c and c["checked"] == "2026-12-01" and "2027-02-05" in d["gone"] and len(said) == 3, said
    print("big_dates selftest OK")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--candidates", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    elif a.candidates:
        print("\n".join(candidates(load())))
    else:
        build(a.refresh)
