"""Programmatic long-tail SEO/GEO landing pages for TulsaGays (Answer Engine L2+L3).

Generates one evergreen, schema-rich page per high-value query
("gay bars in tulsa", "drag shows in tulsa", "lgbtq support groups tulsa", ...)
from data the site already owns: the queer-org census + this week's events.

Each page carries:
  - clean title/meta/canonical/OpenGraph/Twitter (matches the site)
  - JSON-LD: CollectionPage + ItemList (the venues/orgs) + FAQPage + BreadcrumbList
    -> the machine-readable shape Google AI Overviews and LLMs cite by default
  - real content: intro, a card list of relevant orgs/venues, this-week events,
    an FAQ, and internal links back into the site

Pages render with the EXACT site header/footer/style (cloned from about.html) so
they're visually native. Output: docs/guides/<slug>.html. Also rewrites
docs/sitemap.xml to include them. Idempotent. `--selftest` proves rendering +
schema validity on synthetic data without touching docs/.
"""

import os
import sys
import re
import json
import html
import argparse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from tools.venue_now import nice, when as clock  # noqa: E402

DOCS = os.path.join(config.PROJECT_DIR, "docs")
GUIDES_DIR = os.path.join(DOCS, "guides")
ORG_DIR = os.path.join(DOCS, "org")
CENSUS_FILE = os.path.join(config.PROJECT_DIR, "tulsa_queer_org_census.json")
EVENTS_CURRENT = os.path.join(DOCS, "events-current.json")
SITEMAP = os.path.join(DOCS, "sitemap.xml")
BASE = "https://www.tulsagays.com"

# Topic = a query we want to own. `match` selects census orgs by type and/or
# alias keyword; `event_kw` selects this-week events by keyword.
TOPICS = [
    {
        "slug": "gay-bars-in-tulsa",
        # 2026-10-05: this page used to carry the SAME title as the long-form post
        # /blog/gay-bars-tulsa.html ("Gay Bars in Tulsa: The Complete ... Guide"). Two
        # near-identical pages for one query, neither linking the other, and Google
        # had indexed neither (URL Inspection 2026-10-05: blog "Discovered - currently
        # not indexed", guide unknown) while it ranked the travel guide #6 for "gay bars
        # tulsa". Now: the blog post is THE guide; this page is "this week at the bars"
        # and links to it (deep_dive), and the post links back here.
        # 2026-11-20: SEO ledger (tulsagays:ctr_rewrite:06987967, striking_distance:06987967) showed
        # "lesbian bar tulsa" (31 impr) and "tulsa lesbian bar" (13 impr) are more than a third of
        # this page's top-5 query impressions, at position 9-11, but the title/H2s never said
        # "lesbian bar" - only the FAQ <summary> did. Title/desc now lead with it; extra_section
        # below gives it a real H2 heading (the FAQ entry stays, unchanged).
        "title": "Tulsa Gay & Lesbian Bars This Week",
        "h1": "Tulsa Gay Bars This Week",
        "desc": "Every LGBTQ+ bar in Tulsa, including its lesbian bar, Yellow Brick Road. What's on this week: drag, happy hours, parties. Refreshed every Monday.",
        "deep_dive": ("/blog/gay-bars-tulsa.html",
                      "Want the history and the feel of each bar before you go? Read our complete guide to Tulsa's gay bars."),
        "first_time_lead": "First time at one of these bars? Read what to expect at",
        "first_time": [("/blog/first-time-club-majestic-tulsa.html", "Club Majestic"),
                       ("/blog/first-time-tulsa-eagle.html", "the Tulsa Eagle"),
                       ("/blog/first-time-ybr-tulsa.html", "Yellow Brick Road")],
        "intro": "Tulsa's queer nightlife punches well above the city's size. From a long-running leather and bear bar to the city's only lesbian bar, here is every LGBTQ+ bar in Tulsa, what each is known for, and what is happening this week.",
        "extra_section": ("Tulsa's Lesbian Bar",
                           "Yellow Brick Road (YBR), at 2630 E 15th St between Lewis and Harvard, is Tulsa's only "
                           "lesbian bar, and one of 36 on the Lesbian Bar Project's list for the whole country. "
                           "It shares the same \"happening this week\" listings above as the city's "
                           "other gay bars, so check there for this week's nights at YBR."),
        "types": ["bar"], "event_kw": ["bar", "drag", "club", "happy hour"], "venue_only": True,
        "faqs": [
            ("How many gay bars are in Tulsa?", "Tulsa has several dedicated LGBTQ+ bars including Tulsa Eagle, Yellow Brick Road (the city's lesbian bar), and Club Majestic, plus queer-friendly lounges like DVL."),
            ("What is the lesbian bar in Tulsa?", "Yellow Brick Road (YBR), at 2630 E 15th St between Lewis and Harvard. It's one of 36 bars on the Lesbian Bar Project's list for the whole country."),
            ("Where is the gay district in Tulsa?", "There isn't one street. Club Majestic is downtown in the Arts District, the Tulsa Eagle is about a mile east in the Pearl District, and Yellow Brick Road is on East 15th Street. The Dennis R. Neill Equality Center is in the East Village, between the first two."),
        ],
    },
    {
        "slug": "drag-shows-in-tulsa",
        "title": "Drag Shows in Tulsa: Where to See Drag Every Week",
        "h1": "Drag Shows in Tulsa",
        "deep_dive": ("/blog/drag-tulsa-guide.html",
                      "New to Tulsa drag? Read our full guide to every show, every night."),
        "desc": "Where to find drag shows in Tulsa, Oklahoma, from weekly bar performances to drag brunch, plus this week's lineup.",
        "intro": "Tulsa has a thriving drag scene with shows nearly every night of the week. Here is where to find drag in Tulsa, from high-energy bar performances to a laid-back drag brunch, plus what's on this week.",
        "types": [], "match_kw": ["drag", "majestic", "dragnificent", "elote", "house of drag"],
        "event_kw": ["drag", "dragnificent", "showdown", "brunch", "pageant"],
        "faqs": [
            ("Where can I see a drag show in Tulsa?", "Club Majestic, 124 N Boston Ave, has drag every Thursday and Sunday at about 11pm, plus 9:30pm shows on most Fridays and some Saturdays. Elote Cafe has a drag brunch on the second Saturday of the month, at 11am and 1:30pm. This week's listings above have the exact dates."),
            ("Is there drag brunch in Tulsa?", "Yes, Elote Cafe & Catering downtown hosts a popular drag brunch, typically on the second Saturday of the month with two seatings."),
        ],
    },
    {
        "slug": "lgbtq-support-groups-tulsa",
        "title": "LGBTQ+ Support Groups in Tulsa: Community, Counseling & Connection",
        "h1": "LGBTQ+ Support Groups in Tulsa",
        "desc": "LGBTQ+ support groups, peer meetings, and affirming community programs in Tulsa, Oklahoma, including trans, youth, and recovery groups.",
        "intro": "Whether you're looking for a trans peer group, a coming-out space, affirming recovery, or just community, Tulsa has options. Here are the recurring LGBTQ+ support groups and affirming programs in town.",
        "types": [], "match_kw": ["support", "outreach", "pflag", "prime timers", "two-spirit", "youth", "relationships", "gender", "black queer"],
        "event_kw": ["support", "group", "meeting", "pflag", "outreach"],
        "faqs": [
            ("Where can I find LGBTQ+ support in Tulsa?", "The Dennis R. Neill Equality Center (Oklahomans for Equality) hosts many recurring support programs, including Gender Support on Wednesdays, the Prime Timers, and more. PFLAG Tulsa meets monthly."),
            ("Is there a trans support group in Tulsa?", "Yes. Oklahomans for Equality's Gender Support group meets Wednesdays from 7 to 8:30pm (call 918-743-4297 before a first visit), and several affirming therapists in Tulsa specialize in trans care."),
        ],
    },
    {
        "slug": "queer-friendly-churches-tulsa",
        "title": "Affirming & Queer-Friendly Churches in Tulsa",
        "h1": "Affirming Churches in Tulsa",
        "desc": "LGBTQ+ affirming and welcoming churches and congregations in Tulsa, Oklahoma, with service times and community events.",
        "intro": "Faith and queerness are not at odds in Tulsa. These congregations are openly affirming, with welcoming services and LGBTQ+ community programming throughout the year.",
        "types": ["church"], "event_kw": ["church", "service", "congregation", "affirming"], "venue_only": True,
        "faqs": [
            ("What churches in Tulsa are LGBTQ+ affirming?", "All Souls Unitarian, Fellowship Congregational Church, and Metropolitan Community Church Tulsa are among the openly affirming congregations in Tulsa."),
            ("Does Fellowship Congregational have community groups?", "Yes, Fellowship Congregational Church hosts community programming including craft groups, and is openly LGBTQ+ affirming."),
        ],
    },
    {
        "slug": "lgbtq-organizations-tulsa",
        "title": "LGBTQ+ Organizations & Community Groups in Tulsa",
        "h1": "LGBTQ+ Organizations in Tulsa",
        "desc": "The community organizations, social clubs, and advocacy groups serving LGBTQ+ Tulsa, from Oklahomans for Equality to niche social groups.",
        "intro": "Tulsa's LGBTQ+ community is held together by a surprising number of organizations, from the decades-old Oklahomans for Equality to bowling leagues, choirs, and identity-specific social groups. Here's the map.",
        "types": ["org", "group"], "event_kw": ["okeq", "equality", "collective", "league", "society"],
        "catch_all": True,  # also lists any org whose profile page no other guide links (see _unlinked_profiles)
        "faqs": [
            ("What is the main LGBTQ+ organization in Tulsa?", "Oklahomans for Equality (OKEQ), which operates the Dennis R. Neill Equality Center, has anchored LGBTQ+ Tulsa since 1980 and is one of the largest LGBTQ+ community centers in the world."),
            ("Are there Black queer or two-spirit groups in Tulsa?", "Yes, Black Queer Tulsa and the All Nations Two-Spirit Society both serve their communities with regular events."),
        ],
    },
    {
        "slug": "sound-baths-meditation-tulsa",
        "title": "Sound Baths & Meditation in Tulsa: Queer-Welcoming Wellness",
        "h1": "Sound Baths & Meditation in Tulsa",
        "desc": "Queer-welcoming sound baths, meditation, and wellness events in Tulsa, Oklahoma, open to the public.",
        "intro": "Tulsa's wellness scene is quietly one of the most queer-welcoming spaces in the city. Public sound baths, meditation sits, and breathwork happen regularly, no membership or experience required.",
        "types": ["wellness"], "match_kw": ["shambhala", "meditation", "sound bath"],
        "event_kw": ["sound bath", "meditation", "breathwork", "reiki", "wellness", "yoga"],
        "faqs": [
            ("Where can I find a sound bath in Tulsa?", "The Shambhala Meditation Center of Tulsa hosts regular public sound baths and meditation sessions. Check this week's listings above for the next one."),
            ("Are Tulsa meditation events LGBTQ+ friendly?", "The wellness spaces TulsaGays lists are queer-welcoming and open to the public, no experience required."),
        ],
    },
]

# ── data loaders ─────────────────────────────────────────────────────────────
def _load_census():
    # Defunct orgs (closed, see census "defunct") never appear on public guides.
    return [o for o in json.load(open(CENSUS_FILE, encoding="utf-8")).get("orgs", []) if not o.get("defunct")]


def _load_events():
    # 2026-09-15: this used to read docs/events-current.json, the 8-event blog
    # widget file (see the export_feed.py note on the same trap). The guides'
    # "Happening this week" then showed a stale handful: gay-bars-in-tulsa.html,
    # regenerated 09-15, still listed three 09-07 events. Use the same
    # rendered-week source the homepage and feed use.
    from tools.export_feed import _load_events as week_events
    return week_events()[0]


def _select_orgs(topic, census):
    out = []
    types = set(topic.get("types", []))
    kws = [k.lower() for k in topic.get("match_kw", [])]
    for o in census:
        if types and o.get("type") in types:
            out.append(o); continue
        blob = (o.get("name", "") + " " + " ".join(o.get("aliases", []))).lower()
        if kws and any(k in blob for k in kws):
            out.append(o)
    # de-dup by id, keep order
    seen, dedup = set(), []
    for o in out:
        if o["id"] not in seen:
            seen.add(o["id"]); dedup.append(o)
    return dedup


def _unlinked_profiles(census, has_profile=None):
    """Orgs with a published /org/ page that no guide selects.

    2026-12-29: a crawl of the live site found 4 of the 31 org profiles (Queer Crafters Club, Tulsa
    Leather Community, Homo Hotel Happy Hour, EdQ) in sitemap.xml with no page linking to them.
    Their census types (affinity_hobby, nightlife, professional) match no guide, so the 2026-11-05
    card-link fix never reached them. The organizations guide now takes whatever is left over.
    """
    has_profile = has_profile or (lambda i: os.path.isfile(os.path.join(ORG_DIR, f"{i}.html")))
    covered = {o["id"] for t in TOPICS for o in _select_orgs(t, census)}
    return [o for o in census if o["id"] not in covered and has_profile(o["id"])]


def _today():
    return (os.environ.get("TOPIC_PAGES_TODAY")
            or datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d"))


def _select_events(topic, events, orgs=(), today=None, limit=8, per_day=2):
    """Events for a guide, dated today through the next 6 days.

    A guide page is evergreen and lives for weeks between regenerations, so an
    event that already happened must never be listed as "happening this week".
    Events AT one of the guide's own orgs rank first; bare keyword hits only fill
    in, and never on topics flagged venue_only (a "bar" keyword put Cabin Boys
    and PRHYME happy hours on the gay-bars guide). At most per_day per date, so
    the list spans the week instead of stopping at tonight.
    """
    today = today or _today()
    last = (datetime.strptime(today, "%Y-%m-%d") + timedelta(days=6)).strftime("%Y-%m-%d")
    kws = [k.lower() for k in topic.get("event_kw", [])]
    # A bare street alias ("boston ave" for Boston Avenue UMC) matches every
    # venue on that street, which put Club Majestic drag shows on the churches
    # guide. Street aliases only count with a house number ("302 south frankfort").
    street_only = re.compile(r"[a-z .'-]+ (ave|avenue|st|street|blvd|rd|road|dr|drive)\.?")
    org_names = [n.lower() for o in orgs
                 for n in [o.get("name", "")] + list(o.get("aliases", []))
                 if len(n or "") >= 4 and not street_only.fullmatch(n.lower().strip())]
    at_org, by_kw = [], []
    for e in events:
        d = str(e.get("date") or "")[:10]
        if not (today <= d <= last):
            continue
        blob = (str(e.get("name", "")) + " " + str(e.get("venue", ""))).lower()
        if any(n in blob for n in org_names):
            at_org.append(e)
        elif not topic.get("venue_only") and any(k in blob for k in kws):
            by_kw.append(e)
    picked, per = [], {}
    for pool in (at_org, by_kw):
        for e in sorted(pool, key=lambda e: str(e.get("date") or "")):
            d = str(e.get("date"))[:10]
            if len(picked) < limit and per.get(d, 0) < per_day:
                picked.append(e)
                per[d] = per.get(d, 0) + 1
    return sorted(picked, key=lambda e: str(e.get("date") or ""))


# ── rendering ────────────────────────────────────────────────────────────────
def esc(s):
    # Scraped titles carry en/em dashes ("Vintage Barbie Museum – Pop Up Shop");
    # the site voice rule (voice_lint.py) bans them in reader-visible text.
    s = re.sub(r"\s*[–—]\s*", " - ", str(s or ""))
    return html.escape(s, quote=True)


def _header(path="guides/index.html"):
    from tools import site_menu
    return f"""<body>
    <header class="site-header">
        <div class="header-inner">
            <a href="/" class="logo-area"><div>
                <div class="logo-text">Tulsa <span class="gays">Gays</span></div>
                <div class="logo-tagline">Your Weekly LGBTQ+ Event Guide</div>
            </div></a>
            <button class="nav-toggle" aria-label="Toggle navigation" onclick="document.querySelector('nav').classList.toggle('open')">&#9776;</button>
            <nav><ul>
                {site_menu.items(path)}
            </ul></nav>
        </div>
    </header>"""


FOOTER = """    <footer class="site-footer"><div class="footer-inner">
        <p>Follow us on Instagram: <a href="https://instagram.com/tulsagays" target="_blank" rel="noopener">@tulsagays</a> &middot; <a href="https://linktr.ee/tulsagays" target="_blank" rel="noopener">All Links</a> &middot; <a href="https://safespacealliance.com" target="_blank" rel="noopener">Verified Safe Space</a></p>
        <p>Updated weekly &middot; Your guide to LGBTQ+ Tulsa &middot; <a href="/privacy.html">Privacy</a></p>
        <p style="font-size:0.75em;opacity:0.55;margin-top:0.5em">&copy; Tulsa Gays&#8482;</p>
    </div></footer>
</body></html>"""

GA = """    <script async src="https://www.googletagmanager.com/gtag/js?id=G-3ZGBZH6554"></script>
    <script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-3ZGBZH6554');</script>
    <script defer src="/js/img-guard.js"></script>"""

# Minimal inline styling for the guide-specific classes (not in the shared
# style.css). Kept scoped so it can't affect the rest of the site.
STYLE = """    <style>
    .topic-intro{font-size:1.1rem;line-height:1.6;margin:0 0 1.5rem}
    .topic-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:1rem;margin:1rem 0 2rem}
    .topic-grid .event-card{border:1px solid rgba(255,45,111,.35);border-radius:12px;padding:1rem 1.1rem;background:#16161d}
    .topic-grid .event-card h3{margin:0 0 .35rem;font-size:1.05rem}
    .topic-grid .event-card p{margin:0;font-size:.92rem;opacity:.82;line-height:1.45}
    .topic-events{list-style:none;padding:0;margin:.5rem 0 2rem}
    .topic-events li{padding:.55rem .25rem;border-bottom:1px solid rgba(246,239,228,.14)}
    details.faq{border:1px solid rgba(246,239,228,.2);border-radius:10px;padding:.65rem .9rem;margin:.5rem 0}
    details.faq summary{font-weight:600;cursor:pointer}
    details.faq p{margin:.6rem 0 0;line-height:1.55;opacity:.88}
    .topic-cta{margin-top:2rem;padding:1rem 1.2rem;background:rgba(255,45,111,.1);border-radius:10px}
    </style>"""


VENUE_FACTS_FILE = os.path.join(config.PROJECT_DIR, "VENUE_FACTS.md")


def _verified_venues(path=VENUE_FACTS_FILE):
    """{lowercased name: PostalAddress} for venues VENUE_FACTS.md marks plainly OPEN with a
    street address. Anything closed, unverified, or addressless (Studio 66 must never get one)
    is left out, so the schema only ever states what that file has verified."""
    out = {}
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        return out
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[2].strip("* ").upper() != "OPEN":
            continue
        name, addr = cells[0], cells[1]
        if not re.match(r"^\d+\s", addr):
            continue
        pa = {"@type": "PostalAddress", "streetAddress": re.split(r"[,;(]", addr)[0].strip(),
              "addressLocality": "Tulsa", "addressRegion": "OK", "addressCountry": "US"}
        zm = re.search(r"\b74\d{3}\b", addr)
        if zm:
            pa["postalCode"] = zm.group(0)
        out[name.lower()] = pa
    return out


def _schema(topic, orgs, facts=None):
    url = f"{BASE}/guides/{topic['slug']}.html"
    # 2026-10-06: the bars guide typed every venue as a bare Organization with no address. Verified
    # open bars are now BarOrPub (a LocalBusiness) with their VENUE_FACTS.md address, which is what
    # Google's local results and AI assistants read. Unverified venues keep the plain type.
    facts = _verified_venues() if facts is None else facts
    is_bars = "bar" in set(topic.get("types", []))

    def _node(o):
        pa = facts.get(o["name"].lower()) if is_bars else None
        if pa:
            return {"@type": "BarOrPub", "name": o["name"], "address": pa}
        return {"@type": "Organization", "name": o["name"]}

    items = [{"@type": "ListItem", "position": i + 1, "item": _node(o)}
             for i, o in enumerate(orgs)]
    blocks = [
        {"@context": "https://schema.org", "@type": "CollectionPage",
         "name": topic["title"], "description": topic["desc"], "url": url,
         "isPartOf": {"@type": "WebSite", "name": "Tulsa Gays", "url": BASE},
         "mainEntity": {"@type": "ItemList", "itemListElement": items}},
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": q,
                         "acceptedAnswer": {"@type": "Answer", "text": a}}
                        for q, a in topic["faqs"]]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList",
         "itemListElement": [
             {"@type": "ListItem", "position": 1, "name": "Home", "item": BASE},
             {"@type": "ListItem", "position": 2, "name": "Guides", "item": f"{BASE}/guides/index.html"},
             {"@type": "ListItem", "position": 3, "name": topic["h1"], "item": url}]},
    ]
    return "\n".join(f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in blocks)


def _org_card(o):
    # 2026-11-05: org cards used to be bare text, so every /org/<id>.html profile
    # was an orphan reachable only via sitemap.xml - Google flagged a stream of
    # them "Discovered/Crawled - currently not indexed". Link the name when that
    # org's profile actually exists on disk (gen_org_profiles.py only generates
    # one once MIN_EVENTS/ANCHORS are met, so this must check the file, not the
    # census entry).
    name = esc(o["name"])
    if os.path.isfile(os.path.join(ORG_DIR, f"{o['id']}.html")):
        name = f'<a href="/org/{o["id"]}.html">{name}</a>'
    return f'<div class="event-card"><h3>{name}</h3><p>{esc(o.get("note", ""))}</p></div>'


# a listed night leaves the page when it is over (a night out runs to 5am); the page is written once or twice a week
GONE_JS = """<script>(function(){var n=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Chicago'}).format(new Date(Date.now()-18e6)),u=document.querySelector('.topic-events'),k=0;
u.querySelectorAll('[data-until]').forEach(function(x){if(x.dataset.until<n)x.remove();else k++});if(!k)u.outerHTML='<p>Check the <a href="/">weekly calendar</a> for the latest dates.</p>'})();</script>"""


def said_when(e):
    """'Thu, Dec 31 · 9pm · Club Majestic, 124 N Boston Ave'. It said '2026-12-31 9:00 PM' until 2026-12-31."""
    d = datetime.strptime(str(e.get("date"))[:10], "%Y-%m-%d")
    return " · ".join(x for x in (f"{d:%a}, {d:%b} {d.day}", clock(e.get("time")), re.sub(r"\s*[\u2013\u2014]\s*", ", ", str(e.get("venue") or ""))) if x)


def render_page(topic, orgs, events):
    url = f"{BASE}/guides/{topic['slug']}.html"
    org_cards = "\n".join(_org_card(o) for o in orgs) or "<p>Listings coming soon.</p>"
    if events:
        ev = "\n".join(
            f'<li data-until="{esc(str(e.get("date"))[:10])}"><strong>{esc(nice(e.get("name")))}</strong><br>{esc(said_when(e))}</li>' for e in events)
        events_block = f'<h2>Happening this week</h2><ul class="topic-events">{ev}</ul>{GONE_JS}'
    else:
        events_block = ('<h2>Happening this week</h2><p>Check the '
                        '<a href="/">weekly calendar</a> for the latest dates.</p>')
    faq = "\n".join(
        f'<details class="faq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>'
        for q, a in topic["faqs"])
    # Link the weekly guide to its long-form post so the two support each other
    # instead of competing for the same query (see the gay-bars-in-tulsa note).
    deep = topic.get("deep_dive")
    deep_block = (f'<p class="topic-deepdive"><a href="{deep[0]}">{esc(deep[1])}</a></p>'
                  if deep else "")
    # Optional second line of 'first time at ...' links (SEO 2026-10-06): the first-time posts were
    # linked only from the blog index, and Google listed them as unknown.
    ft = topic.get("first_time")
    if ft:
        _links = [f'<a href="{h}">{esc(t)}</a>' for h, t in ft]
        deep_block += ('\n    <p class="topic-deepdive">' + esc(topic["first_time_lead"]) + ' '
                       + ', '.join(_links[:-1]) + ', or ' + _links[-1] + '.</p>')
    # Optional named section (SEO 2026-11-20): a striking-distance query gets its own H2 so the
    # literal query term appears in a real heading, not just an FAQ <summary>.
    extra = topic.get("extra_section")
    extra_block = (f'<h2>{esc(extra[0])}</h2>\n    <p>{esc(extra[1])}</p>' if extra else "")
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(topic['title'])} | Tulsa Gays</title>
<meta name="description" content="{esc(topic['desc'])}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{esc(topic['title'])}">
<meta property="og:description" content="{esc(topic['desc'])}">
<meta property="og:type" content="website"><meta property="og:url" content="{url}">
<meta property="og:site_name" content="Tulsa Gays">
<meta property="og:image" content="{BASE}/favicon-512.png">
<meta name="twitter:card" content="summary"><meta name="twitter:title" content="{esc(topic['h1'])}">
<meta name="twitter:description" content="{esc(topic['desc'])}">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Hanken+Grotesk:wght@400;500;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css">
{_schema(topic, orgs)}
{GA}
{STYLE}
</head>
{_header()}
<main class="container">
  <div class="week-header"><h1>{esc(topic['h1'])}</h1><div class="rainbow-bar rainbow-gradient"></div></div>
  <div class="about-content">
    <p class="topic-intro">{esc(topic['intro'])}</p>
    {deep_block}
    {extra_block}
    <h2>The places &amp; groups</h2>
    <div class="topic-grid">{org_cards}</div>
    {events_block}
    <h2>Frequently asked</h2>
    {faq}
    <p class="topic-cta">Want this in your inbox every week? <a href="/newsletter.html">Subscribe to the free newsletter</a> or browse the <a href="/directory.html">full directory</a>.</p>
  </div>
</main>
{FOOTER}"""


def _index_schema(topics):
    items = [{"@type": "ListItem", "position": i + 1,
              "item": {"@type": "WebPage", "name": t["h1"], "url": f"{BASE}/guides/{t['slug']}.html"}}
             for i, t in enumerate(topics)]
    blocks = [
        {"@context": "https://schema.org", "@type": "CollectionPage",
         "name": "Guides to Queer Tulsa",
         "description": "Deep guides to queer Tulsa: gay bars, drag shows, affirming churches, support groups, community organizations, and wellness.",
         "url": f"{BASE}/guides/index.html",
         "isPartOf": {"@type": "WebSite", "name": "Tulsa Gays", "url": BASE},
         "mainEntity": {"@type": "ItemList", "itemListElement": items}},
        {"@context": "https://schema.org", "@type": "BreadcrumbList",
         "itemListElement": [
             {"@type": "ListItem", "position": 1, "name": "Home", "item": BASE},
             {"@type": "ListItem", "position": 2, "name": "Guides", "item": f"{BASE}/guides/index.html"}]},
    ]
    return "\n".join(f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in blocks)


def _render_index(topics):
    cards = "\n".join(
        f'<div class="event-card"><h3><a href="/guides/{t["slug"]}.html">{esc(t["h1"])}</a></h3>'
        f'<p>{esc(t["desc"])}</p></div>' for t in topics)
    cards = ('<div class="event-card"><h3><a href="/guides/every-week-in-gay-tulsa.html">Every Week in Gay Tulsa</a></h3>'
             '<p>The regular nights by weekday, for newcomers and visitors.</p></div>\n'
             '<div class="event-card"><h3><a href="/guides/dates-worth-saving.html">Dates Worth Saving</a></h3>'
             '<p>The big LGBTQ+ dates ahead, months out, while there are still good seats.</p></div>\n') + cards
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Tulsa LGBTQ+ Guides: Bars, Drag &amp; Churches | Tulsa Gays</title>
<meta name="description" content="Deep guides to queer Tulsa: gay bars, drag shows, affirming churches, support groups, community organizations, and wellness.">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{BASE}/guides/index.html">
<meta property="og:title" content="Tulsa LGBTQ+ Guides"><meta property="og:type" content="website">
<meta property="og:url" content="{BASE}/guides/index.html"><meta property="og:site_name" content="Tulsa Gays">
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Hanken+Grotesk:wght@400;500;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css">
{_index_schema(topics)}
{GA}
{STYLE}
</head>
{_header()}
<main class="container">
  <div class="week-header"><h1>Guides to Queer Tulsa</h1><div class="rainbow-bar rainbow-gradient"></div></div>
  <div class="about-content"><p>Evergreen guides to everything LGBTQ+ in Tulsa. Each one is kept current from our weekly event tracking.</p>
  <div class="topic-grid">{cards}</div></div>
</main>
{FOOTER}"""


def _update_sitemap(slugs):
    if not os.path.exists(SITEMAP):
        return 0
    xml = open(SITEMAP, encoding="utf-8").read()
    added = 0
    urls = [f"{BASE}/guides/index.html"] + [f"{BASE}/guides/{s}.html" for s in slugs]
    inject = ""
    for u in urls:
        if u not in xml:
            inject += f"  <url><loc>{u}</loc><changefreq>weekly</changefreq><priority>0.8</priority></url>\n"
            added += 1
    if inject and "</urlset>" in xml:
        xml = xml.replace("</urlset>", inject + "</urlset>")
        open(SITEMAP, "w", encoding="utf-8").write(xml)
    return added


PREFERRED_SOURCE_STAMP = r"C:\Users\willi\.claude\scripts\add_preferred_source.py"


def _restamp_preferred_source():
    """Re-apply Google's Preferred Sources button, which the page writes above wipe.

    add_preferred_source.py stamps pages in place (2026-08-20) and is idempotent,
    but a regenerated page starts from the template again, so without this every
    run silently removed the button from all guides (found 2026-09-15). Absent on
    a clean CI checkout, where the stamp is simply skipped.
    """
    if not os.path.exists(PREFERRED_SOURCE_STAMP):
        return
    import subprocess
    subprocess.run([sys.executable, PREFERRED_SOURCE_STAMP, "--root", GUIDES_DIR,
                    "--domain", "tulsagays.com", "--label", "Tulsa Gays", "--apply"],
                   capture_output=True, text=True, timeout=120)


def share_cards():
    """The pages just written get their share picture back; a new title gets a new one (tools/gen_share_cards.py)."""
    from tools import gen_share_cards
    gen_share_cards.build(os.path.dirname(GUIDES_DIR))


def run():
    os.makedirs(GUIDES_DIR, exist_ok=True)
    census, events = _load_census(), _load_events()
    written = []
    for t in TOPICS:
        orgs = _select_orgs(t, census)
        evs = _select_events(t, events, orgs)  # before the leftovers, so they never change the event picks
        if t.get("catch_all"):
            orgs = orgs + _unlinked_profiles(census)
        page = render_page(t, orgs, evs)
        open(os.path.join(GUIDES_DIR, f"{t['slug']}.html"), "w", encoding="utf-8").write(page)
        written.append((t["slug"], len(orgs), len(evs)))
    open(os.path.join(GUIDES_DIR, "index.html"), "w", encoding="utf-8").write(_render_index(TOPICS))
    _restamp_preferred_source()
    share_cards()
    added = _update_sitemap([t["slug"] for t in TOPICS])
    print(f"[topic-pages] wrote {len(written)} guides + index; sitemap +{added} urls")
    for slug, no, ne in written:
        print(f"  /guides/{slug}.html  ({no} orgs, {ne} events)")
    return written


def _selftest():
    census = [
        {"id": "eagle", "name": "Tulsa Eagle", "type": "bar", "aliases": ["tulsa eagle"], "note": "Leather/bear bar."},
        {"id": "ybr", "name": "YBR", "type": "bar", "aliases": ["yellow brick"], "note": "Lesbian bar."},
        {"id": "church1", "name": "All Souls", "type": "church", "aliases": ["all souls"], "note": "Affirming."},
    ]
    events = [{"name": "Drag Night", "date": "2026-06-10", "time": "9 PM", "venue": "Club Majestic"}]
    bars_topic = TOPICS[0]
    orgs = _select_orgs(bars_topic, census)
    assert len(orgs) == 2, orgs            # 2 bars
    page = render_page(bars_topic, orgs, events)
    assert "<title>" in page and "application/ld+json" in page
    assert "FAQPage" in page and "BreadcrumbList" in page and "CollectionPage" in page
    assert "Tulsa Eagle" in page and "YBR" in page
    # every JSON-LD block must be valid JSON
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    assert len(blocks) == 3, len(blocks)
    for b in blocks:
        json.loads(b)
    # the weekly bars page links the long-form post and does not reuse its title
    assert 'href="/blog/gay-bars-tulsa.html"' in page, "bars guide must link the long-form post"
    assert "The Complete" not in bars_topic["title"], "bars guide title duplicates the blog post title"
    # verified open bars become BarOrPub with an address; addressless or unverified stay Organization
    facts = {"tulsa eagle": {"@type": "PostalAddress", "streetAddress": "1338 E 3rd St",
                             "addressLocality": "Tulsa", "addressRegion": "OK", "addressCountry": "US"}}
    sch = _schema(bars_topic, orgs, facts=facts)
    assert '"@type": "BarOrPub", "name": "Tulsa Eagle"' in sch and "1338 E 3rd St" in sch, sch[:400]
    assert '"@type": "Organization", "name": "YBR"' in sch
    # the real VENUE_FACTS.md: open bars with street addresses parse; Studio 66 (roving, no address)
    # and closed or unverified venues never do
    real = _verified_venues()
    if real:
        assert {"tulsa eagle", "club majestic", "yellow brick road (ybr)"} <= set(real), sorted(real)
        assert not {"studio 66", "the fur shop", "mixco", "lefty's on greenwood"} & set(real), sorted(real)
        assert real["tulsa eagle"].get("postalCode") == "74120"
    # church topic selects the church
    ct = next(t for t in TOPICS if t["slug"] == "queer-friendly-churches-tulsa")
    assert len(_select_orgs(ct, census)) == 1
    # an org whose type fits no guide still gets a link, once its profile page exists
    odd = census + [{"id": "crafters", "name": "Crafters", "type": "affinity_hobby", "aliases": [], "note": ""}]
    assert [o["id"] for o in _unlinked_profiles(odd, lambda i: True)] == ["crafters"]
    assert _unlinked_profiles(odd, lambda i: False) == []
    assert sum(bool(t.get("catch_all")) for t in TOPICS) == 1
    # the guides hub page (guides/index.html) must carry its own schema too, not just the leaf pages
    index_page = _render_index(TOPICS)
    assert "application/ld+json" in index_page
    index_blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', index_page, re.S)
    assert len(index_blocks) == 2, len(index_blocks)
    for b in index_blocks:
        json.loads(b)
    assert "CollectionPage" in index_page and "BreadcrumbList" in index_page
    print(f"gen_topic_pages selftest: passed ({len(TOPICS)} topics, 3 valid JSON-LD blocks/page, selection works)")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(_selftest())
    run()
