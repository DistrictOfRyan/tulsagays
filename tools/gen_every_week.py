"""The regular nights, on a page of their own: docs/guides/every-week-in-gay-tulsa.html.

The Reel, the covers and each day's pick are for what doesn't happen every week (tools/specials.py). The nights that do
live here, for visitors and newcomers, so they are findable without being news. A night is listed only if it was
confirmed in the last 60 days (data/recurring_confirmations.json); a seeded row nobody ever checked is left out.

    python tools/gen_every_week.py                 write the page (and add it to the sitemap)
    python tools/gen_every_week.py --deck DIR      draw a sample pinned deck (PNG files); posts nothing
    python tools/gen_every_week.py --selftest
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from scraper.recurring import RECURRING, DAY_MAP  # noqa: E402
from tools import gen_topic_pages as G  # noqa: E402
from tools.venue_now import when  # noqa: E402

SLUG = "every-week-in-gay-tulsa"
URL = f"{G.BASE}/guides/{SLUG}.html"
LEDGER = os.path.join(config.PROJECT_DIR, "data", "recurring_confirmations.json")
FRESH_DAYS = 60
esc = G.esc

# One plain line on who each night is for. Each says only what the night's own name, description or source says.
WHO = {
    "lambda bowling league": "For anyone who wants a standing LGBTQ+ bowling league.",
    "gender outreach support group": "A support group about gender.",
    "dragnificent! drag show": "For anyone who wants a drag show at a gay club.",
    "sunday showdown open talent night": "An open stage with an 18+ crowd.",
    "monday movie night": "A bar night built around a film.",
    "gaymer night": "For people who like games with their drink.",
    "tea party tuesday": "An afternoon at the bar, with a drink special.",
    "tulsa eagle tuesday karaoke": "For anyone who wants to sing, or watch.",
    "friday happy hour at tulsa eagle": "An after-work drink at a gay bar.",
    "all souls: the point humanist service": "A humanist service, with ASL interpretation.",
    "all souls unitarian sunday service": "A Sunday service in the sanctuary.",
    "pflag tulsa monthly meeting": "For LGBTQ+ people, their families, friends and allies.",
    "elote drag brunch": "Drag with brunch, in two seatings.",
    "queer women's collective": "For queer women.",
    "tulsa area prime timers": "A monthly meeting of the Prime Timers.",
    "green country bears monthly meetup": "A monthly meetup for bears and their friends.",
}
ORDINAL = {"1st": "First", "2nd": "Second", "3rd": "Third", "4th": "Fourth"}


def confirmed_on(entry, ledger, today):
    """The date this night was last checked, if that was a real check in the last 60 days; else None."""
    row = ledger.get(entry["name"].lower()) or {}
    if row.get("status") != "active" or str(row.get("verified_by", "")).startswith("seed"):
        return None
    try:
        day = date.fromisoformat(row.get("last_verified", ""))
    except ValueError:
        return None
    return day if 0 <= (today - day).days <= FRESH_DAYS else None


def nights(today=None, ledger=None, table=None):
    """Confirmed nights by weekday, earliest first."""
    today = today or date.today()
    if ledger is None:
        with open(LEDGER, encoding="utf-8") as f:
            ledger = json.load(f)["events"]
    out = {d: [] for d in DAY_MAP}
    for e in table if table is not None else RECURRING:
        checked = confirmed_on(e, ledger, today)
        if not checked or e.get("months"):
            continue
        venue = e.get("venue") or ""
        if not venue or e.get("venue_varies"):
            venue = "The place changes; see the group's page"
        elif "varies" in venue.lower():
            venue = "The place changes; see " + re.sub(r"^.*check\s+", "", venue)
        t = e.get("time") or ""
        show = re.search(r"show\s+(.*)$", t, re.I)
        both = re.split(r"\s+and\s+", re.sub(r"\([^)]*\)", "", t))   # two seatings are two times, not a span
        said = " and ".join(when(x) for x in both) if len(both) > 1 else when(show.group(1) if show else t)
        every = f"Every {e['day']}" if e["freq"] == "weekly" else f"{ORDINAL[e['freq']]} {e['day']} of the month"
        m = re.search(r"(\d{1,2})(?::(\d\d))?\s*([AP])M", show.group(1) if show else t, re.I)
        order = (int(m[1]) % 12 + (12 if m[3].upper() == "P" else 0)) * 60 + int(m[2] or 0) if m else 24 * 60
        out[e["day"]].append(dict(start=when(both[0] if len(both) > 1 else (show.group(1) if show else t).split("-")[0]), name=e["name"], every=every, time=("show " if show and said else "") + said, venue=venue,
                                  who=WHO.get(e["name"].lower(), ""), url=e.get("url") or "", checked=checked, order=order))
    for rows in out.values():
        rows.sort(key=lambda r: (r["order"], r["name"]))
    return out


def render(by_day):
    title = "Every Week in Gay Tulsa: The Regular Nights"
    desc = "The standing LGBTQ+ nights in Tulsa, by weekday: drag, karaoke, movies, groups and services, each checked in the last 60 days."
    body = []
    for day, rows in by_day.items():
        if not rows:
            continue
        cards = "".join(
            f'<div class="event-card"><h3>{esc(r["name"])}</h3><p><strong>{esc(" · ".join(x for x in (r["every"], r["time"]) if x))}</strong></p>'
            f'<p>{esc(r["venue"])}</p>' + (f'<p>{esc(r["who"])}</p>' if r["who"] else "")
            + f'<p>Checked {r["checked"]:%b} {r["checked"].day}'
            + (f' · <a href="{esc(r["url"])}" target="_blank" rel="noopener">Source</a>' if r["url"] else "") + "</p></div>"
            for r in rows)
        body.append(f'<h2 id="{day.lower()}">{day}</h2><div class="topic-grid">{cards}</div>')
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
    <p class="topic-intro">New here, or visiting? These are the nights that come round on their own. Plans change, so look at the source before you go. For what is different this week, see <a href="/">this week in Tulsa</a>.</p>
    <p>{" · ".join(f'<a href="#{d.lower()}">{d}</a>' for d, rows in by_day.items() if rows)}</p>
    {"".join(body)}
    <p class="topic-cta">Run one of these, or know one that is missing? <a href="/submit.html">Send it in</a>.</p>
  </div>
</main>
{G.FOOTER}"""


def build():
    by_day = nights()
    path = os.path.join(G.GUIDES_DIR, f"{SLUG}.html")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(render(by_day))
    os.replace(tmp, path)
    G._update_sitemap([SLUG])
    G._restamp_preferred_source()
    print(f"[every-week] {sum(map(len, by_day.values()))} confirmed nights -> docs/guides/{SLUG}.html")
    return by_day


def deck(folder, today=None):
    """A sample pinned post: the cover, a slide a weekday, the closing slide. Drawn to files only."""
    from pathlib import Path
    from content.brand import slides as SL, scenes as SC
    by_day = nights(today)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    plain = date(2027, 1, 18)   # an ordinary week: a pinned post must not wear a holiday's colours
    foot = '<div class="ft"><b>{}</b><span>{}</span></div>'

    def top(name, note):
        return f'<div class="top"><div class="an" data-fit="660">{SL.e(name)}</div><div class="it">{SL.e(note)}</div></div>'

    pages = []
    css = ".wm{position:absolute;left:62px;top:170px;font:400 190px/1.04 Anton;text-transform:uppercase}.wm i{font-style:normal;color:var(--ac)}.p{position:absolute;left:62px;top:790px;width:520px;font:700 38px/1.3 \"Hanken Grotesk\";text-wrap:balance}"
    pages.append(SL._draw(f'{SL._art(plain, "night", 380)}<div class="wm">Every<br>week in<br><i>gay Tulsa</i></div>'
                          '<div class="p">The regular nights, by weekday. Save this.</div><div class="box"></div>'
                          + foot.format("tulsagays.com", "Each night checked in the last 60 days"), "night", 10, css=css)[0])
    for n, (day, rows) in enumerate(by_day.items()):
        if not rows:
            continue
        pal = SC.ORDER[n]
        cards = "".join(SL._row(dict(when=r["start"], title=r["name"],
                                     venue=r["venue"].split(",")[0] if not r["venue"].startswith("The place") else "Place changes",
                                     score=0, tag="" if r["every"].startswith("Every") else r["every"].replace(" of the month", ""),
                                     why="")) for r in rows)
        pages.append(SL._draw(f'{SL._art(plain, pal, 186)}{top(day + "s", "Every week in gay Tulsa")}<div class="box">{cards}</div>'
                              + foot.format("Check before you go", "Details at tulsagays.com"), pal, 590)[0])
    pages.append(SL.closing(plain, "Run a regular night that is missing? Tell us.")[0])
    for i, im in enumerate(pages[:9], 1):
        im.save(folder / f"every-week__{i:02d}.png")
    print(f"[every-week] {len(pages[:9])} slides -> {folder}")


def selftest():
    table = [dict(name=n, day="Monday", freq="weekly", time="7:00 PM", venue="Bar, 1 St") for n in ("Fresh", "Old", "Seed", "Paused")]
    ledger = {"fresh": dict(status="active", last_verified="2026-12-01", verified_by="live-scrape:x"),
              "old": dict(status="active", last_verified="2026-10-01", verified_by="live-scrape:x"),
              "seed": dict(status="active", last_verified="2026-12-01", verified_by="seed-baseline"),
              "paused": dict(status="paused", last_verified="2026-12-01", verified_by="live-scrape:x")}
    got = nights(date(2026, 12, 30), ledger, table)
    assert [r["name"] for r in got["Monday"]] == ["Fresh"], got["Monday"]
    assert got["Monday"][0]["time"] == "7pm" and got["Monday"][0]["every"] == "Every Monday"
    assert "Fresh" in render(got)
    two = nights(date(2026, 12, 30), ledger, [dict(table[0], time="11:00 AM and 1:30 PM (two seatings)")])["Monday"][0]
    assert (two["time"], two["start"]) == ("11am and 1:30pm", "11am"), two
    print("every-week selftest OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    elif a.deck:
        deck(a.deck)
    else:
        build()
