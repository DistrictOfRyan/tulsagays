"""A page for each venue and group (docs/org/<id>.html): what it is, what's coming up there, its regular nights, what was on lately.

Until 2026-12-31 this printed a one-line note from our own records ("Hub org; many sub-programs.") over "Events we've tracked (272)" with raw
dates, cancelled nights first. Now the note is a real introduction (tulsa_queer_org_census.json: note, street, links), what's coming up leaves
out what is on every week, the regular nights are the checked ones (data/every_week.json), and a night leaves the page by itself when it's over.

A page is made only for a place with something to show (MIN_EVENTS events, or ANCHORS); a page that is already up is always written again.
Schema: Organization + BreadcrumbList. Runs after every site build (the Monday run and tools/take_submissions.py) and on Sundays (tools/refresh_seo.py).

    python tools/gen_org_profiles.py
    python tools/gen_org_profiles.py --selftest
"""

import os
import sys
import re
import json
import glob
import argparse
from datetime import date, timedelta
from urllib.parse import quote_plus, urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from tools.gen_topic_pages import (
    _header, FOOTER, GA, STYLE, esc, BASE, _load_census, TOPICS, _today,
)

DOCS = os.path.join(config.PROJECT_DIR, "docs")
ORG_DIR = os.path.join(DOCS, "org")
SITEMAP = os.path.join(DOCS, "sitemap.xml")

MIN_EVENTS = 2          # below this (and not an anchor) -> no page (anti-thin)
ANCHORS = {"okeq", "tulsa_pride", "comc", "ybr", "tulsa_eagle", "club_majestic",
           "black_queer_tulsa", "qwc", "pflag_tulsa"}

# Map an org to the most relevant topic guide for cross-linking.
TYPE_TO_GUIDE = {
    "bar": "gay-bars-in-tulsa", "church": "queer-friendly-churches-tulsa",
    "wellness": "sound-baths-meditation-tulsa", "org": "lgbtq-organizations-tulsa",
    "group": "lgbtq-organizations-tulsa", "event": "lgbtq-organizations-tulsa",
}

# 2026-11-05: these orgs all have census type "org"/"group" so TYPE_TO_GUIDE sent
# their "See more" link to the generic lgbtq-organizations-tulsa guide, even though
# gen_topic_pages' own match_kw for lgbtq-support-groups-tulsa ("support", "outreach",
# "pflag", "relationships", "gender", "black queer") already selects every one of them
# onto that page. The support-groups guide (tulsagays:indexing:f9d7a39b) had exactly
# one inbound link site-wide; this gives it five more from org profiles that are
# already topically listed there.
ORG_GUIDE_OVERRIDE = {
    "pflag_tulsa": "lgbtq-support-groups-tulsa",
    "gender_outreach": "lgbtq-support-groups-tulsa",
    "black_queer_tulsa": "lgbtq-support-groups-tulsa",
    "rotb": "lgbtq-support-groups-tulsa",
    "osu_tulsa_queer": "lgbtq-support-groups-tulsa",
}


from scraper import every_week  # noqa: E402
from scraper.venue_overrides import _street, drop_wrong_rows  # noqa: E402
from tools.specials import LOW_KEY, NOT_A_NIGHT_OUT, theme_of  # noqa: E402
from tools.venue_now import minutes, nice, when as clock  # noqa: E402


def _aggregate_events(org, weeks=16):
    """Every distinct event matching this org's aliases across recent history."""
    aliases = [a.lower() for a in org.get("aliases", []) if a] + [org["name"].lower()]
    files = sorted(glob.glob(os.path.join(config.EVENTS_DIR, "*_all.json")))[-weeks:]   # by week, not by when a file was last touched
    seen, out = set(), []
    for f in files:
        try:
            data = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        events = data.get("events", []) if isinstance(data, dict) else data
        # Moved dates and closing notices never belong on a profile (2026-12-28: the Homo Hotel page said Jan 1, not Jan 8).
        for e in drop_wrong_rows([x for x in events if isinstance(x, dict)]):
            if e.get("hide_from_site") or str(e.get("name", "")).lower().startswith("dragnificent! drag show"):
                continue   # the second: our own weekly row, made every Thursday whether or not the club had that show
            blob = (str(e.get("name", "")) + " " + str(e.get("venue", ""))).lower()
            if any(a in blob for a in aliases):
                key = (re.sub(r"\W+", "", str(e.get("name", "")).lower()), e.get("date", ""))
                if key not in seen:
                    seen.add(key)
                    out.append(e)
    out.sort(key=lambda e: e.get("date", ""), reverse=True)
    return out


# Verified facts for specific orgs, sourced from our OWN already-published, cited
# reporting (never guessed). Added 2026-11-24 (tulsa-gays-ai-schema audit): the OKEQ
# profile -- the single most citable community-resource entity on the site -- carried
# only name/url/areaServed/description while /blog/history-oklahomans-for-equality-tulsa.html
# already had the founding year and street address, researched and verified against
# okeq.org and TulsaPeople. Extend this dict only when a fact is backed by our own
# published, sourced content -- never invent an address or date to fill it in.
ORG_FACTS = {
    "okeq": {
        "address": {"@type": "PostalAddress", "streetAddress": "621 E 4th St",
                     "addressLocality": "Tulsa", "addressRegion": "OK", "addressCountry": "US"},
        "foundingDate": "1980",
        "alternateName": "Dennis R. Neill Equality Center",
    },
}


def _schema(org, events, url):
    org_type = "LocalBusiness" if org.get("type") in ("bar", "wellness", "church") else "Organization"
    block = {"@context": "https://schema.org", "@type": org_type, "name": org["name"],
             "url": url, "areaServed": "Tulsa, Oklahoma",
             "description": org.get("note", "")}
    block.update(ORG_FACTS.get(org["id"], {}))
    crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
             "itemListElement": [
                 {"@type": "ListItem", "position": 1, "name": "Home", "item": BASE},
                 {"@type": "ListItem", "position": 2, "name": "Directory", "item": f"{BASE}/directory.html"},
                 {"@type": "ListItem", "position": 3, "name": org["name"], "item": url}]}
    return (f'<script type="application/ld+json">{json.dumps(block)}</script>\n'
            f'<script type="application/ld+json">{json.dumps(crumb)}</script>')


def _dashless(s):
    """Strip em/en dashes from DISPLAY text before it reaches a generated page.

    Why (2026-08-03): voice-guard failed daily because docs/org/shambhala.html shipped
    3 en dashes, all inside a scraped third-party event title ("Open Meditation - Tues.").
    The house rule (no em/en dashes on published pages) is supposed to be enforced at the
    generator boundary, but org profiles never went through content/textclean.py, so
    scraped titles reached the page verbatim.

    Deliberately NOT folded into esc(): esc() is also applied to href URLs
    (gen_website_html.py), and rewriting a dash inside a URL would break the link.
    This is display-text only.
    """
    return str(s or "").replace("—", ", ").replace("–", "-")


# ── what the page shows ──────────────────────────────────────────────────────
OFF = re.compile(r"cancel|postpon", re.I)
_GROUPS = {o["name"].lower() for o in _load_census() if o.get("type") in ("org", "group", "event")}
_CSS = """    <style>
    .org-facts{margin:-.6rem 0 1.6rem;font-size:.98rem}.org-facts a{font-weight:600}.org-facts a,.topic-cta a{text-decoration:underline;text-underline-offset:3px}
    .topic-events .w{display:block;color:var(--text-muted);font-size:.93rem;margin-top:.1rem}.topic-events b{font-weight:700}
    .org-off{margin:-.8rem 0 2rem;font-size:.95rem;opacity:.85}[hidden]{display:none!important}
    </style>"""
# a night out runs past midnight, so the day turns over at 5am in Tulsa
_JS = """<script>(function(){var n=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Chicago'}).format(new Date(Date.now()-18e6)),left=0;
document.querySelectorAll('[data-until]').forEach(function(x){if(x.dataset.until<n)x.hidden=true;else if(x.closest('#soon'))left++});
var s=document.getElementById('soon'),e=document.getElementById('soon-none');if(s&&e&&!left){s.hidden=true;e.hidden=false}})();</script>"""


def _key(name):
    s = re.sub(r"\([^)]*\)", " ", re.sub(r"(?i)\b(cancell?ed|postponed)\b|^the\s", " ", str(name or "")))
    return re.sub(r"\W+", " ", s.lower()).strip()


def _own(org):
    return [a.lower() for a in org.get("aliases", []) if a] + [org["name"].lower()]


def _here(org, e):
    hay = (str(e.get("name", "")) + " " + str(e.get("venue", ""))).lower()
    return any(a in hay for a in _own(org)) or bool(org.get("nights") and re.search(org["nights"], hay))


def _host(u):
    return re.sub(r"^www\.", "", urlsplit(u or "").netloc.lower())


def _hosts(org):
    return {_host(u) for _, u in org.get("links", [])} - {"", "instagram.com", "facebook.com"}


def _same_show(a, b):
    """Two titles for one show on one day: "Céline Dion Dinner & Drag" and "Dinner & Drag: CÉLINE Dion!"."""
    wa, wb = (set(w for w in _key(x["name"]).split() if len(w) > 3) for x in (a, b))
    return str(a["date"])[:10] == str(b["date"])[:10] and (len(wa & wb) >= 2 or bool(wa) and wa == wb)


def _merged(rows):
    """One row a night: the same show listed twice keeps the listing that names a street and an hour."""
    best = {}
    good = lambda e: (bool(re.search(r"\d", str(e.get("venue") or ""))), bool(re.search(r"\d", str(e.get("time") or ""))), len(str(e.get("venue") or "")))
    for e in rows:
        k = (str(e.get("date"))[:10], _key(e.get("name")))
        if k not in best or good(e) > good(best[k]):
            best[k] = e
    return list(best.values())


def _ahead_rows(org, today, days=60):
    """Rows from today on: this week as the front page shows it, the calendars already read past it, what was added by hand, the big dates."""
    from tools import gen_big_dates as big_dates
    from scraper.okeq_calendar import _NOT_EVENT_RX
    from scraper.venue_overrides import apply_venue_overrides
    last, rows = (date.fromisoformat(today) + timedelta(days=days)).isoformat(), []
    files = sorted(f for f in os.listdir(config.EVENTS_DIR) if re.fullmatch(r"\d{4}-W\d\d_rendered\.json", f))
    for p, k in ([(os.path.join(config.EVENTS_DIR, files[-1]), "events")] if files else []) + [(os.path.join(config.DATA_DIR, "upcoming_events.json"), "events"), (os.path.join(config.DATA_DIR, "manual_events.json"), "events")]:
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        got = [dict(e) for e in (d.get(k, []) if isinstance(d, dict) else d) if isinstance(e, dict) and today <= str(e.get("date") or "")[:10] <= last]
        if p.endswith("upcoming_events.json"):   # rows once added by hand live in manual_events.json; the saved copy keeps the ones since taken out
            got = [e for e in got if e.get("source") != "manual"]
        rows += got if p.endswith("_rendered.json") else apply_venue_overrides(got)
    out = [e for e in rows if _here(org, e) and not e.get("hide_from_site") and not _NOT_EVENT_RX.search(str(e.get("name", "")).lower())]
    have = {(str(e["date"])[:10], w) for e in out for w in _key(e["name"]).split() if len(w) > 4}
    for r in big_dates.ahead(today=date.fromisoformat(today)):
        e = dict(name=r["name"], date=r["date"], end=r.get("end") or "", time=r.get("time") or "", venue=", ".join(x for x in (r["where"], r["street"]) if x), url=r["url"], big=True)
        if (_here(org, e) or _host(r["url"]) in _hosts(org)) and not any((r["date"], w) in have for w in _key(r["name"]).split() if len(w) > 4):
            out.append(e)
    return _merged(out)


def _nights(org, today):
    """The org's own regular nights, from the checked list."""
    rx, street = org.get("nights"), (org.get("street") or "").lower()
    out = []
    for rows in every_week.nights(date.fromisoformat(today)).values():
        for r in rows:
            hay = f"{r['name']} {r['place']} {r['street']}".lower()
            mine = re.search(rx, hay) if rx else any(a in hay for a in _own(org)) or (org["id"] == "okeq" and r["street"].lower() == street)
            if mine:
                out.append(r)
    return out


def _regular(org, rows, today):
    """Names that are on nearly every week: they belong under the regular nights, never under what's coming up or was on lately."""
    since, dates = (date.fromisoformat(today) - timedelta(days=63)).isoformat(), {}
    for e in rows:
        if str(e.get("date"))[:10] >= since:
            dates.setdefault(_key(e["name"]), set()).add(str(e["date"])[:10])
    return {k for k, v in dates.items() if len(v) >= 4}   # a monthly thing has three dates in nine weeks, a weekly one more


def _steady(rows, regular, nights, today):
    """Regular things no venue account proves week by week (a clinic, a study group), told from our own listings: the days and the hour."""
    fresh, back = (date.fromisoformat(today) - timedelta(days=16)).isoformat(), (date.fromisoformat(today) - timedelta(days=42)).isoformat()
    said = [set(w for w in _key(r["name"]).split() if len(w) > 3) for r in nights]
    out = []
    for k in sorted(regular):
        mine = [e for e in rows if _key(e["name"]) == k and str(e["date"])[:10] >= back and not OFF.search(e["name"])]
        words = set(w for w in k.split() if len(w) > 3)
        if not mine or max(str(e["date"])[:10] for e in mine) < fresh or any(words & s for s in said):
            continue
        days = sorted({date.fromisoformat(str(e["date"])[:10]).weekday() for e in mine})
        hours = {clock(e.get("time")) for e in mine} - {""}
        names = [every_week.DAYS[d] + "s" for d in days]
        when = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        out.append((days[0], nice(re.sub(r"(?i)\s+-\s+(mon|tues|wed|thurs|fri|sat|sun)\w*\.?$", "", mine[-1]["name"])), when + (f", {hours.pop()}" if len(hours) == 1 else "")))
    return [x[1:] for x in sorted(out)]


def _day(iso, year=False):
    d = date.fromisoformat(str(iso)[:10])
    return f"{d:%a}, {d:%b} {d.day}" + (f", {d.year}" if year else "")


def _where(org, e):
    """The place, only when it isn't this page's own."""
    v = _dashless(str(e.get("venue") or "")).strip()
    mine = _street(org.get("street"))
    if not v or any(a in v.lower() for a in _own(org)) or (mine and mine in (_street(x) for x in [v] + v.split(",")[1:])) or v.lower() in _GROUPS:
        return ""   # _GROUPS: a listing that names the group putting it on instead of a place
    return re.sub(r",\s*(Tulsa|OK|Oklahoma|USA)\b.*$", "", v)


def _title(e):
    s = re.sub(r"(?i)^\W*(cancell?ed|postponed)\W*", "", str(e.get("name") or ""))
    s = re.sub(r"(?i)^\(off-?site\)\s*(.+)$", r"\1 (off-site)", re.sub(r"(?i)\s+-\s+(mon|tues|wed|thurs|fri|sat|sun)\w*\.?$", "", re.sub(r"\s+:", ":", s)))
    return nice(_dashless(s)).strip(" !")


def _line(org, e, today, soon):
    name = esc(_title(e))
    url = str(e.get("url") or "")
    if soon and url.startswith("http"):
        name = f'<a href="{esc(url)}" target="_blank" rel="noopener">{name}</a>'
    end = str(e.get("end") or "")
    day = _day(e["date"]) + (f" to {_day(end)}" if end else "")
    hour = "" if not soon else str(e.get("time") or "") if e.get("big") else clock(e.get("time"))   # what is over needs its day, not its hour
    facts = " · ".join(esc(x) for x in (day, hour, _where(org, e)) if x)
    return f'<li{f" data-until={chr(34)}{esc(end or str(e['date'])[:10])}{chr(34)}" if soon else ""}><b>{name}</b><span class="w">{facts}</span></li>'


def body(org, events, today):
    """The page under its introduction."""
    ahead = _ahead_rows(org, today)
    past = _merged([e for e in events if str(e.get("date"))[:10] < today and not OFF.search(str(e.get("name")))])
    nights = _nights(org, today)
    regular = _regular(org, events + ahead, today)
    known = [set(w for w in _key(r["name"]).split() if len(w) > 3) for r in nights if r["freq"] in every_week.KEEP]   # a monthly night's next date and place is news
    usual = lambda e: _key(e["name"]) in regular or (any(k and k <= set(_key(e["name"]).split()) for k in known) and not theme_of(e["name"]) and "premiere" not in e["name"].lower())
    soon = sorted((e for e in ahead if not OFF.search(e["name"]) and not usual(e)), key=lambda e: (str(e["date"]), minutes(e.get("time"))))
    # a house with everything on its calendar: what you'd go out for first, then the groups and the services
    serves = [e for e in soon if (NOT_A_NIGHT_OUT.search(e["name"]) or LOW_KEY.search(e["name"]) or re.search(r"(?i)legal aid|housing|town hall|prime timers|\btlc\b", e["name"]))] if len(soon) > 8 else []
    soon, serves = [e for e in soon if e not in serves][:12], serves[:10]
    week = (date.fromisoformat(today) + timedelta(days=6)).isoformat()
    off = sorted((e for e in ahead if OFF.search(e["name"]) and str(e["date"])[:10] <= week), key=lambda e: str(e["date"]))
    lately = []
    for e in sorted((e for e in past if not usual(e) and str(e["date"])[:10] >= (date.fromisoformat(today) - timedelta(days=112)).isoformat()), key=lambda e: str(e["date"]), reverse=True):
        if len(lately) < 8 and "birthday" not in e["name"].lower() and not any(_key(x["name"]) == _key(e["name"]) or _same_show(x, e) for x in lately):
            lately.append(e)
    steady = _steady(events + ahead, regular, nights, today)
    nothing = "Nothing out of the ordinary on the calendar right now." + (" The regular nights are below." if nights or steady else "")
    out = ["<h2>Coming up</h2>"]
    if soon:
        out.append(f'<ul class="topic-events" id="soon">{"".join(_line(org, e, today, True) for e in soon)}</ul><p id="soon-none" hidden>{nothing}</p>')
    else:
        out.append(f"<p>{nothing}</p>")
    if serves:
        out.append(f'<h2>Groups and services, by date</h2><ul class="topic-events">{"".join(_line(org, e, today, True) for e in serves)}</ul>')
    if off:
        names = "; ".join(f"{esc(_title(e))}, {_day(e['date'])}" for e in off[:6])
        out.append(f'<p class="org-off" data-until="{str(off[-1]["date"])[:10]}">Called off this week: {names}.</p>')
    if nights or steady:
        li = "".join(f'<li><b>{esc(r["name"])}</b><span class="w">{esc(" · ".join(x for x in (r["every"], r["time"], "" if (org.get("street") or "?").lower() == r["street"].lower() else ", ".join(y for y in (r["place"], r["street"]) if y), r["who"], r["cost"]) if x))}</span>'
                     + (f'<span class="w">{esc(r["tip"])}</span>' if r["tip"] else "") + "</li>" for r in nights)
        li += "".join(f'<li><b>{esc(n)}</b><span class="w">{esc(w)}</span></li>' for n, w in steady)
        out.append(f'<h2>Regular nights</h2><ul class="topic-events">{li}</ul>')
    if lately:
        out.append(f'<h2>What was on lately</h2><ul class="topic-events">{"".join(_line(org, e, today, False) for e in lately)}</ul>')
    seen = max((str(e["date"])[:10] for e in past), default="")
    if seen and not soon and not nights and org.get("type") in ("bar", "nightlife", "group", "affinity_hobby") and seen < (date.fromisoformat(today) - timedelta(days=28)).isoformat():
        out.append(f'<p class="org-off">The last date we have here is {_day(seen, True)}. Check with them before you go.</p>')
    return "\n    ".join(out)


GUIDE_NAME = {"gay-bars-in-tulsa": "gay bars", "queer-friendly-churches-tulsa": "queer-friendly churches", "sound-baths-meditation-tulsa": "sound baths and meditation",
              "lgbtq-organizations-tulsa": "LGBTQ+ groups", "lgbtq-support-groups-tulsa": "support groups"}


def render_org(org, events, today=None):
    today = today or _today()
    url = f"{BASE}/org/{org['id']}.html"
    guide = ORG_GUIDE_OVERRIDE.get(org["id"]) or TYPE_TO_GUIDE.get(org.get("type"), "lgbtq-organizations-tulsa")
    desc = esc(org.get("note") or f"{org['name']} in Tulsa, Oklahoma.")
    title = f"{org['name']} - LGBTQ+ Tulsa | Tulsa Gays"
    street = org.get("street") or ""
    facts = ([f'<a href="https://www.google.com/maps/search/?api=1&amp;query={esc(quote_plus(street + ", Tulsa, OK"))}" target="_blank" rel="noopener">{esc(street)}</a>'] if street else [])
    facts += [f'<a href="{esc(u)}"' + (' target="_blank" rel="noopener"' if u.startswith("http") else "") + f">{esc(n)}</a>" for n, u in org.get("links", [])]
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{desc}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{esc(org['name'])} - LGBTQ+ Tulsa">
<meta property="og:description" content="{desc}">
<meta property="og:type" content="website"><meta property="og:url" content="{url}">
<meta property="og:site_name" content="Tulsa Gays">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Hanken+Grotesk:wght@400;500;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css">
{_schema(org, events, url)}
{GA}
{STYLE}
{_CSS}
</head>
{_header("org/")}
<main class="container">
  <div class="week-header"><h1>{esc(org['name'])}</h1><div class="rainbow-bar rainbow-gradient"></div></div>
  <div class="about-content">
    <p class="topic-intro">{desc}</p>
    {f'<p class="org-facts">{" · ".join(facts)}</p>' if facts else ""}
    {body(org, events, today)}
    <p class="topic-cta">More: <a href="/">everything on this week</a>, the <a href="/guides/every-week-in-gay-tulsa.html">regular nights by weekday</a>, our guide to <a href="/guides/{guide}.html">{GUIDE_NAME.get(guide, guide.replace('-', ' '))}</a> and the full <a href="/directory.html">directory</a>.</p>
  </div>
</main>
{_JS}
{FOOTER}"""


def _update_sitemap(ids, changed=()):
    """Add new pages, and give every page whose words changed today's date as its <lastmod>."""
    if not os.path.exists(SITEMAP):
        return 0
    xml = open(SITEMAP, encoding="utf-8").read()
    inject, added = "", 0
    for i in ids:
        u = f"{BASE}/org/{i}.html"
        if u not in xml:
            inject += f"  <url><loc>{u}</loc><lastmod>{date.today().isoformat()}</lastmod><changefreq>weekly</changefreq><priority>0.6</priority></url>\n"
            added += 1
        elif i in changed:
            xml = re.sub(r"(<loc>" + re.escape(u) + r"</loc>)\s*(?:<lastmod>[^<]*</lastmod>)?", lambda m: f"{m[1]}<lastmod>{date.today().isoformat()}</lastmod>", xml)
    if (inject or changed) and "</urlset>" in xml:
        open(SITEMAP, "w", encoding="utf-8").write(xml.replace("</urlset>", inject + "</urlset>"))
    return added


def run():
    os.makedirs(ORG_DIR, exist_ok=True)
    census = _load_census()
    made, skipped, changed = [], [], set()
    for org in census:
        events = _aggregate_events(org)
        page = os.path.join(ORG_DIR, f"{org['id']}.html")
        # A page that is already up is always written again, even with nothing on it now: a church's page kept 26 of Club
        # Majestic's drag shows (its old short name was the club's street) because "too thin" meant "leave the old one".
        if len(events) >= MIN_EVENTS or org["id"] in ANCHORS or os.path.exists(page):
            old = open(page, encoding="utf-8").read() if os.path.exists(page) else ""
            new = render_org(org, events)
            open(page, "w", encoding="utf-8").write(new)
            words = lambda h: re.sub(r"<[^>]+>", " ", h.split('class="about-content"')[-1]).split()
            if words(old) != words(new):
                changed.add(org["id"])
            made.append((org["id"], len(events)))
        else:
            skipped.append(org["id"])
    from tools import gen_topic_pages
    gen_topic_pages.share_cards()
    added = _update_sitemap([m[0] for m in made], changed)
    print(f"[org-profiles] wrote {len(made)} profiles ({len(skipped)} skipped as thin); sitemap +{added}")
    for i, n in made:
        print(f"  /org/{i}.html  ({n} events)")
    return made


def _selftest():
    org = {"id": "bar", "name": "The Bar", "type": "bar", "aliases": ["the bar"], "note": "A bar.", "street": "1 E 3rd St", "links": [["Instagram", "https://www.instagram.com/bar/"]]}
    group = {"id": "tiny", "name": "Tiny Group", "type": "group", "aliases": ["tiny group xyz"], "note": ""}
    day = lambda n: (date(2027, 1, 4) + timedelta(days=n)).isoformat()
    row = lambda name, n, venue="The Bar, 1 E 3rd St", **k: dict({"name": name, "date": day(n), "time": "9:00 PM", "venue": venue, "url": "https://x.example/"}, **k)
    events = [row("Karaoke", -7 * i) for i in range(1, 7)] + [row("Big Gay Ball", -20), row("BIG GAY BALL", -20, "The Bar"), row("(Cancelled) Bingo", -3), row("Halloween Hop", -65)]
    ahead = [row("Karaoke", 7), row("Drag Ball", 4), row("(Cancelled) Trivia", 1), row("Drag Ball", 4, "The Bar", time="")]
    real, globals()["_ahead_rows"] = _ahead_rows, lambda *_a, **_k: _merged(ahead)
    try:
        page = render_org(org, events, "2027-01-04")
        bare = render_org(group, [], "2027-01-04")
    finally:
        globals()["_ahead_rows"] = real
    text = re.sub(r"<[^>]+>", " ", page.split('class="about-content"')[1])
    soon, usual, lately = (text.split(a)[1].split(b)[0] for a, b in (("Coming up", "Called off"), ("Regular nights", "What was on lately"), ("What was on lately", "More:")))
    assert soon.count("Drag Ball") == 1 and "Karaoke" not in soon and "Fri, Jan 8 · 9pm" in soon, soon
    assert "Trivia, Tue, Jan 5" in text and "Karaoke" in usual and "Mondays, 9pm" in usual, usual
    assert lately.count("Big Gay Ball") == 1 and "Bingo" not in lately and "Halloween Hop" in lately, lately
    assert not re.search(r"\d{4}-\d\d-\d\d", text), "a raw date on the page"
    assert "Nothing out of the ordinary" in bare
    blocks = re.findall(r'application/ld\+json\">(.*?)</script>', page, re.S)
    assert len(blocks) == 2 and all(json.loads(b) for b in blocks) and "/guides/" in page
    assert group["id"] not in ANCHORS
    assert _same_show(row("Céline Dion Dinner & Drag", 1), row("Dinner & Drag: CÉLINE Dion!", 1)) and not _same_show(row("Karaoke", 1), row("Trivia", 1))
    thin = [o["id"] for o in _load_census() if os.path.exists(os.path.join(ORG_DIR, f"{o['id']}.html")) and len(o.get("note") or "") < 60]
    assert not thin, f"no real introduction: {thin}"
    print("gen_org_profiles selftest: passed (what's coming up, regular nights, lately, no raw dates, schema)")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(_selftest())
    run()
