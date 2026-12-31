"""The regular nights, on a page of their own (docs/guides/every-week-in-gay-tulsa.html) and on the slides pinned to the profile.

The Reel, the covers and each day's pick are for what doesn't happen every week (tools/specials.py). The nights that do
live here, for locals and newcomers, so they are findable without being news: who goes, what it costs, when to show up.

data/every_week.json holds them (read and checked by scraper/every_week.py, which the week's own rows use too). A night is printed only while its own venue or group still says it: each keeps where it is
said (the account or the page) and the exact words, --refresh reads them all again, and one that has not been announced for
three weeks (two months for a monthly night) drops off by itself. Until 2026-12-30 this page read the scraper's own table, and a
show Club Majestic had last called DRAGNIFICENT! in October was still promised every Thursday, at the wrong hour.

    python tools/gen_every_week.py                 write the page (and add it to the sitemap)
    python tools/gen_every_week.py --refresh       read every source again first, then write the page
    python tools/gen_every_week.py --deck DIR      draw the pinned slides (PNG files); posts nothing
    python tools/gen_every_week.py --selftest
"""
import argparse
import html
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper import every_week as E  # noqa: E402
from tools import gen_topic_pages as G  # noqa: E402

SLUG = "every-week-in-gay-tulsa"
URL = f"{G.BASE}/guides/{SLUG}.html"
esc = G.esc


# ------------------------------------------------------------------ the page

def render(by_day, getting=(), checked=None):
    title = "Every Week in Gay Tulsa: The Regular Nights"
    desc = "The standing LGBTQ+ nights in Tulsa, by weekday: who goes, what it costs and when to show up, each read again every week at its own venue or group."
    cap = lambda s: s[:1].upper() + s[1:]
    body = []
    for day, rows in by_day.items():
        if not rows:
            continue
        cards = "".join(
            f'<div class="event-card"><h3>{esc(r["name"])}</h3><p><strong>{esc(" · ".join(x for x in (r["every"], r["time"]) if x))}</strong></p>'
            f'<p>{esc(", ".join(x for x in (r["place"], r["street"]) if x))}</p>'
            + (f'<p>{esc(cap(" · ".join(x for x in (r["who"], r["cost"]) if x)))}</p>' if r["who"] or r["cost"] else "")
            + (f'<p>{esc(r["tip"])}</p>' if r["tip"] else "")
            + f'<p>Announced {r["seen"]:%b} {r["seen"].day} · <a href="{esc(r["url"])}" target="_blank" rel="noopener">Source</a></p></div>'
            for r in rows)
        body.append(f'<h2 id="{day.lower()}">{day}</h2><div class="topic-grid">{cards}</div>')
    if getting:
        cards = "".join(f'<div class="event-card"><h3>{esc(r["h"])}</h3><p>{esc(r["text"])}</p>'
                        + (f'<p><a href="{esc(r["at"])}" target="_blank" rel="noopener">Source</a></p>' if r["at"].startswith("http") else "") + "</div>" for r in getting)
        body.append(f'<h2 id="getting-there">Getting there and home</h2><div class="topic-grid">{cards}</div>')
    read = f" We last read them all on {checked:%B} {checked.day}." if checked else ""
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
</head>
{G._header()}
<main class="container">
  <div class="week-header"><h1>Every Week in Gay Tulsa</h1><div class="rainbow-bar rainbow-gradient"></div></div>
  <div class="about-content">
    <p class="topic-intro">New here, or just never sure which night is which? These come round on their own. Each one stays on this list only while its own bar or group keeps announcing it, and plans still change, so look at the source before you go.{read} For what is different this week, see <a href="/">this week in Tulsa</a>.</p>
    <p>{" · ".join(f'<a href="#{d.lower()}">{d}</a>' for d, rows in by_day.items() if rows)}</p>
    {"".join(body)}
    <p class="topic-cta">Run one of these, or know one that is missing? <a href="/submit.html">Send it in</a>. The one-time nights months ahead are under <a href="/guides/dates-worth-saving.html">dates worth saving</a>.</p>
  </div>
</main>
{G.FOOTER}"""


def build(read=False):
    if read:
        doc = E.load()
        for line in E.refresh(doc):
            print("[every-week] gone or changed:", line)
        E.write_doc(doc)
    doc = E.load()
    by_day = E.nights(doc=doc)
    path = os.path.join(G.GUIDES_DIR, f"{SLUG}.html")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(render(by_day, E.rides(doc=doc), date.fromisoformat(doc["checked"])))
    os.replace(tmp, path)
    G._update_sitemap([SLUG])
    G._restamp_preferred_source()
    G.share_cards()
    print(f"[every-week] {sum(map(len, by_day.values()))} of {len(doc['nights'])} nights still announced -> docs/guides/{SLUG}.html")
    return by_day


# ------------------------------------------------------------------ the slides

CSS = """.wm{position:absolute;left:62px;top:150px;font:400 192px/1.05 Anton;text-transform:uppercase}.wm i{font-style:normal;color:var(--ac)}
.p{position:absolute;left:62px;top:800px;width:560px;font:700 37px/1.3 "Hanken Grotesk";text-wrap:balance}
.v b{color:var(--ac)}.r .w{color:var(--ac);opacity:1;font-weight:600}.top .it{font-size:46px}
.g{padding:0 8px}.g h3{color:var(--ac)}.g .w{color:var(--fg)}"""


def deck(folder, today=None, doc=None):
    """The pinned post: the cover, a slide a weekday, how to get there and home. Returns [{file, text}]; raises when a slide doesn't fit."""
    from pathlib import Path
    from content.brand import slides as SL, scenes as SC
    today, doc = today or date.today(), doc or E.load()
    by_day, folder = E.nights(today, doc), Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    plain = date(2027, 1, 18)   # an ordinary week: a pinned post must not wear a holiday's colours
    read = date.fromisoformat(doc["checked"])
    foot = '<div class="ft"><b>{}</b><span>{}</span></div>'
    top = lambda name, note: f'<div class="top"><div class="an" data-fit="640">{SL.e(name)}</div><div class="it">{note}</div></div>'
    pages = [("cover", SL._draw(f'{SL._art(plain, "night", 350)}<div class="wm">Which<br>night is<br>for <i>what</i></div>'
                                '<div class="p">The regular nights in gay Tulsa, day by day. Save this one.</div><div class="box"></div>'
                                + foot.format("tulsagays.com", f"Checked {read:%B} {read.year}"), "night", 10, css=CSS), "")]
    for n, (day, rows) in enumerate(by_day.items()):
        rows = [r for r in rows if r["slide"]]
        if not rows:
            continue
        pal, cards = SC.ORDER[n], ""
        for r in rows:
            tag = "" if r["freq"] == "weekly" else r["every"].replace(" of the month", "").replace("Most " + day + "s", "Most weeks").replace("Some " + day + "s", "Some weeks")
            facts = " · ".join(SL.e(x) for x in (r["place"], r["who"], r["cost"]) if x)
            cards += (f'<div class="r"><span class="t">{SL.e(r["start"])}</span><div><h3>{SL.e(r["name"])}</h3><p class="v">{f"<b>{SL.e(tag)}</b> · " if tag else ""}{facts}</p>'
                      + (f'<p class="w">{SL.e(r["brief"] or r["tip"])}</p>' if r["tip"] else "") + "</div></div>")
        more = sum(1 for r in by_day[day] if not r["slide"])
        pages.append((day, SL._draw(f'{SL._art(plain, pal, 186)}{top(day + "s", "Every week in<br>gay Tulsa")}<div class="box">{cards}</div>'
                                    + foot.format("Look before you go", f"+{more} more, with sources, at tulsagays.com" if more else "Every source is at tulsagays.com"), pal, 590, css=CSS), cards))
    cards = "".join(f'<div class="g"><h3>{SL.e(r["h"])}</h3><p class="w">{SL.e(r["text"])}</p></div>' for r in E.rides(today, doc, slides=True))
    pages.append(("rides", SL._draw(f'{SL._art(plain, "pink", 186)}{top("Get there", "And home again")}<div class="box">{cards}</div>'
                                    + foot.format("Missing a night?", "Tell us: events@tulsagays.com"), "pink", 590, css=CSS), cards))
    out = []
    for i, (name, (im, said), cards) in enumerate(pages, 1):
        if cards and (not said.get("fits") or said.get("lines")):   # said.lines: the fitter had to drop the tips
            raise RuntimeError(f"slide {i} ({name}) does not fit: {said}")
        im.save(folder / f"every-week__{i:02d}.png")
        out.append(dict(file=f"every-week__{i:02d}.png", name=name, k=round(said.get("k") or 1, 2)))
    print(f"[every-week] {len(out)} slides -> {folder}: " + ", ".join(f"{x['name']} x{x['k']}" for x in out))
    return out


def selftest():
    doc = E.load()
    day = date.fromisoformat(doc["checked"])
    by_day = E.nights(day, doc)
    page = render(by_day, E.rides(day, doc), day)
    assert all(f'<h3>{esc(r["name"])}</h3>' in page for rows in by_day.values() for r in rows)
    assert "First Saturday of the month" in page and "Every Monday \u00b7 " in page and not re.search("[\u2014\u2013]", re.sub(r"(?s)<(style|script)\b.*?</\1>|<!--.*?-->", "", page.split("<main")[1].split("</main>")[0]))
    print("every-week page selftest OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    elif a.deck:
        deck(a.deck)
    else:
        build(a.refresh)
