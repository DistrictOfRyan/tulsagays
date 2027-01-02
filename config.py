"""Central configuration for Tulsa Gays automation."""
import os
from datetime import datetime
# ── City identity ────────────────────────────────────
# CITY-SPECIFIC - never let sync_from_tulsa.py propagate this value to another
# city. Read by tools/geo_guard.py (resolve_city) to drop events from other
# metros before publish. Added 2026-07-23 for gap G204. If unset the guard
# fails OPEN and does nothing.
CITY_NAME = "Tulsa"
CITY_STATE = "OK"

# ---------------------------------------------------------------------------
# CITY-SPECIFIC GEO. Added 2026-09-07 after LexingtonGays was found scraping
# Oklahoma for months. Bounding box is "lat_min,lon_min,lat_max,lon_max" from
# OpenStreetMap Nominatim. sync_from_tulsa.py preserves config.py, so these
# stay correct per city while the scraper that reads them stays shared.
# ---------------------------------------------------------------------------
# Cities that count as LOCAL for this site. Read by tools/fb_event_truth.py, which
# compares an event against Facebook's own og: metadata: a Facebook event whose
# city is not in this list is dropped as a geo leak. Added 2026-09-07 after the
# W37 deck was found carrying Puerto Vallarta events plus HotMess Sports chapters
# in Mobile, Columbia, Charleston and Knoxville - none of which geo_guard could
# see, because facebook.com/events/<id> URLs carry no geography at all.
# CITY-SPECIFIC: sync_from_tulsa.py preserves config.py, so each city keeps its own.
METRO_CITIES = [
    "Tulsa", "Tulsa County", "Broken Arrow", "Sand Springs", "Jenks", "Bixby",
    "Owasso", "Sapulpa", "Catoosa", "Claremore", "Glenpool", "Collinsville",
    "Skiatook", "Coweta", "Wagoner", "Kiefer", "Sperry", "Turley", "Oakhurst",
]

# In-state cities too far from this metro to be a pick. Their events still list
# on the website (the region filter keeps all of Oklahoma), but runner.
# _outside_tulsa_metro keeps them off TOP PICK boxes, featured slots, EOTW and the
# weekend headline. Added 2026-12-10 after Freedom Oklahoma's OKC "Allies Zine
# Training Series" was the weekend preview's Pick of the Weekend.
# CITY-SPECIFIC: an OKC site must not inherit this list (it would block itself).
OUTSIDE_METRO_CITIES = [
    "Oklahoma City", "OKC", "Edmond", "Norman", "Midwest City", "Del City",
    "Yukon", "Stillwater", "Lawton", "Enid", "Ardmore", "Durant", "Shawnee",
    "Ponca City", "El Reno", "Chickasha",
]

CITY_BBOX = "36.05,-96.05,36.25,-95.85"  # Tulsa, OK - EXACT original hardcoded
# value from scraper/eventbrite_meetup.py. Deliberately NOT widened to the full
# OSM city boundary: TulsaGays is the live earning site and this box is proven,
# so the 2026-09-07 refactor preserves its behaviour byte for byte.

SITE_URL = "https://www.tulsagays.com"    # CITY-SPECIFIC. Read by tools/gen_website_html.py
BRAND_NAME = "Tulsa Gays"   # CITY-SPECIFIC. Organizer name + footer brand.


# Load .env if present
_env_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(_env_file):
    with open(_env_file) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                if _v.strip():
                    # Always set from .env â€” overrides empty env vars (e.g. inherited shell vars)
                    os.environ[_k.strip()] = _v.strip()

# â”€â”€ Paths â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(PROJECT_DIR, "data")
EVENTS_DIR = os.path.join(DATA_DIR, "events")
LOGO_PATH = os.path.join(PROJECT_DIR, "logo", "tulsagays_logo.png")
BLOG_DIR = os.path.join(PROJECT_DIR, "blog")
SOURCES_FILE = os.path.join(DATA_DIR, "sources.json")
GROWTH_LOG = os.path.join(DATA_DIR, "growth_log.json")

# â”€â”€ API Keys (set via environment variables) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
ANTHROPIC_API_KEY = os.environ.get("SITES_ANTHROPIC_KEY", "")
META_ACCESS_TOKEN = os.environ.get("META_ACCESS_TOKEN", "")
META_IG_USER_ID = os.environ.get("META_IG_USER_ID", "")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
TICKETMASTER_API_KEY = os.environ.get("TICKETMASTER_API_KEY", "")

TULSAGAYS_PAGE_ID = os.environ.get("TULSAGAYS_PAGE_ID", "1086906044497675")
HHHH_PAGE_ID = os.environ.get("HHHH_PAGE_ID", "")
HHHH_PAGE_ACCESS_TOKEN = os.environ.get("HHHH_PAGE_ACCESS_TOKEN", "")


def _resolve_tulsagays_page_token():
    """Find the TulsaGays page access token without forcing a manual refresh.

    Order:
      1. env var TULSAGAYS_PAGE_ACCESS_TOKEN (set persistently by the restore helper)
      2. ~/.credentials/tulsagays_page_token.txt  <-- canonical secret store, off the
         synced drive. This is where rotation puts the token; reading it here is what
         keeps the task from going dark when the env var didn't propagate. (The 2026-06
         outage was exactly this: token was in this file but nothing read it.)
      3. meta_api_config.json (project, then claude-ops backup) — legacy; now holds a
         placeholder so the secret stays off the synced drive.

    The placeholder string and any token listed in
    ~/.credentials/meta_revoked_tokens.txt are treated as empty, so a leaked/rotated
    token can never be silently served again.
    """
    import json
    placeholder = "MOVED_TO_ENV_TULSAGAYS_PAGE_ACCESS_TOKEN"

    revoked = set()
    try:
        with open(os.path.expanduser("~/.credentials/meta_revoked_tokens.txt"), encoding="utf-8") as f:
            revoked = {ln.strip() for ln in f if ln.strip()}
    except OSError:
        pass

    candidates = [os.environ.get("TULSAGAYS_PAGE_ACCESS_TOKEN", "").strip()]

    try:
        with open(os.path.expanduser("~/.credentials/tulsagays_page_token.txt"), encoding="utf-8") as f:
            candidates.append(f.read().strip())
    except OSError:
        pass

    for path in (
        os.path.join(PROJECT_DIR, "meta_api_config.json"),
        os.path.expanduser("~/.claude/tulsagays/meta_api_config.json"),
    ):
        try:
            with open(path, encoding="utf-8") as f:
                candidates.append(str(json.load(f).get("page_access_token", "")).strip())
        except (OSError, ValueError):
            continue

    for value in candidates:
        if value and value != placeholder and value not in revoked:
            return value
    return ""


TULSAGAYS_PAGE_ACCESS_TOKEN = _resolve_tulsagays_page_token()

# ── Event Sources ────────────────────────────────────────────────────────
# Priority: 1 = always feature, 2 = feature if good, 3 = only if special/slow week
SOURCES = {
    "homo_hotel": {
        "name": "Homo Hotel Happy Hour",
        "url": "https://www.meetup.com/tulsa-4h-homo-hotel-happy-hour/",
        "priority": 1,  # ALWAYS TOP BILLING
        "type": "priority",
        "description": "Monthly LGBTQIA+ social at rotating Tulsa hotel bars, 1st Friday 7pm. Benefits local LGBTQIA+ charities. Meetup group has event listings.",
    },
    "okeq": {
        "name": "Oklahomans for Equality (OKEQ)",
        "url": "https://okeq.org/event-calendar/",
        "priority": 1,
        "type": "priority",
        "description": "Dennis R. Neill Equality Center events - comprehensive event calendar",
    },
    "twisted_arts": {
        "name": "Twisted Arts",
        "url": "https://twistedfest.org/events/",
        "facebook": "https://www.facebook.com/TwistedArtsTulsa/",
        "priority": 1,
        "type": "priority",
        "description": "LGBTQ+ art organization. Film festival, drag shows, LGBTQIA+ performances, art events, Pride kickoff. Year-round programming.",
    },
    "all_souls": {
        "name": "All Souls Unitarian Church",
        "url": "https://www.allsoulschurch.org/calendar",
        "priority": 2,
        "type": "church",
        "description": "Affirming church with community events",
    },
    "church_restoration": {
        "name": "Church of the Restoration",
        "url": "https://www.churchoftherestoration.org",
        "priority": 2,
        "type": "church",
        "description": "UU affirming congregation",
    },
    "tulsa_eagle": {
        "name": "Tulsa Eagle",
        "url": "https://www.facebook.com/TheTulsaEagle/",
        "priority": 3,
        "type": "bar",
        "description": "Bar - only feature special events",
    },
    "ybr": {
        "name": "Yellow Brick Road (YBR)",
        "url": "https://www.facebook.com/YBRTulsa/",
        "priority": 3,
        "type": "bar",
        "description": "Bar - only feature special events",
    },
    "majestic": {
        "name": "Majestic Night Club",
        "url": "https://www.facebook.com/clubmajestictulsa/",
        "priority": 3,
        "type": "bar",
        "description": "Nightclub - only feature special events",
    },
    "tulsa_arts_district": {
        "name": "Tulsa Arts District",
        "url": "https://thetulsaartsdistrict.org/events/list/",
        "priority": 2,
        "type": "community",
        "description": "Arts district community events",
    },
    "circle_cinema": {
        "name": "Circle Cinema",
        "url": "https://www.circlecinema.org",
        "priority": 2,
        "type": "arts",
        "description": "Independent cinema hosting Twisted Arts events and screenings",
    },
    "council_oak_chorus": {
        "name": "Council Oak Men's Chorus",
        "url": "https://www.facebook.com/CouncilOakMensChorus/",
        "priority": 1,
        "type": "priority",
        "description": "Gay men's chorus, concerts ALWAYS get Event of the Week",
    },
    "black_queer_tulsa": {
        "name": "Black Queer Tulsa",
        "url": "https://www.blackqueertulsa.org/",
        "priority": 1,
        "type": "priority",
        "description": "Black Queer Proud festival, OTA balls, brunches, wellness",
    },
    "studio_66": {
        "name": "Studio 66",
        "url": "https://www.instagram.com/studio.66_/",
        "fallback_url": "https://www.s66tulsa.com/",
        "priority": 2,
        "type": "arts",
        "description": "LGBTQIA+ nonprofit hosting dance parties, drag race watch parties, fashion shows, and multi-day festivals. s66tulsa.com ECONNREFUSED on 2026-04-09 and 2026-04-16 â€” use Instagram @studio.66_ for event listings.",
    },
    "klassic": {
        "name": "KLASSIC. (@upflykai)",
        "url": "https://www.instagram.com/upflykai/",
        "priority": 1,
        "type": "priority",
        "description": "Black queer Tulsa events collective. Roving Pride/community events (e.g. Melanin Pride Yoga in the Park). Instagram-only (no website). Scraped via scraper/instagram_orgs.py (@upflykai).",
    },
    "goff_center": {
        "name": "Goff Center / Goff Fest (@goff_fest)",
        "url": "https://goff-fest.com/events/",
        "instagram": "https://www.instagram.com/goff_fest/",
        "priority": 2,
        "type": "arts",
        "description": "Celebrates the legacy of gay architect Bruce Goff. Annual June festival (tours, screenings, lectures, live performances) plus an Annual Pride Celebration and Bruce Goff's Birthday Bash. Scraped via goff-fest.com (extended_calendars, plain HTML) + Instagram @goff_fest (instagram_orgs.py).",
    },
    "paws_in_need": {
        "name": "Paws In Need Tulsa (PINT)",
        "url": "https://www.facebook.com/PINT.inc/events",
        "website": "https://www.pawsinneedtulsa.com/",
        "auction_url": "https://www.facebook.com/PawsInNeedAuction/events",
        "priority": 2,
        "type": "community",
        "description": "Volunteer-run Tulsa animal rescue (since 2019). Adoption events, fundraisers, and 'yappy hour' style community meetups. Wix website has no event calendar, so events are scraped from TWO Facebook page event tabs (facebook_events.py PAGE_URLS): @PINT.inc and the dedicated @PawsInNeedAuction page where PINT runs its fundraiser auctions. Org name trusted in COMMUNITY_PARTNER_KEYWORDS so events pass the relevance filter.",
    },
    "lambda_bowling": {
        "name": "Lambda Bowling League",
        "url": "",  # 2026-11-02: okeq.org/okeq-events/lambda-bowling-league/ is 404 (2 fetches). Covered by the `okeq` source (okeq.org/event-calendar/ lists Lambda Bowling League). FB page kept.
        "facebook": "https://www.facebook.com/tulsalambdaleague/",
        "priority": 1,
        "type": "sports",
        "description": "LGBTQ+ bowling league (2nd Tuesday monthly). Meets at AMF Sheridan Lanes (3121 S Sheridan Rd). Part of Equality Sports Alliance. Doubles teams, social, competitive.",
    },
    "hotmess_sports": {
        "name": "HotMess Sports Tulsa",
        "url": "https://www.hotmesssports.com/tulsa",
        "instagram": "https://www.instagram.com/hotmesssports/",
        "priority": 1,
        "type": "sports",
        "description": "LGBTQ+ recreational sports. Dodgeball, kickball, volleyball, cornhole, bowling, tennis, flag football. Commissioner: Grant Cobb (Grant@HotMessSports.com). Currently registering for Dodgeball Winter 2026.",
    },
    "pride_sports_tulsa": {
        "name": "Pride Sports Tulsa - Gay Kickball",
        "url": "https://pridesportstulsa.leagueapps.com/leagues",
        "priority": 1,
        "type": "sports",
        "description": "LGBTQ+ kickball league. Spring, Summer, Fall seasons. Organized, competitive, community-focused.",
    },
    "gay_kickball_tulsa": {
        "name": "Gay Kickball Tulsa (via HotMess Sports)",
        "url": "https://www.hotmesssports.com/tulsa",
        "instagram": "https://www.instagram.com/hotmesssports/",
        "priority": 1,
        "type": "sports",
        "description": "LGBTQ+ kickball in Tulsa, now run through HotMess Sports. gaykickball.com/tulsa.html is DNS dead as of 2026-04-28. Find current league info at hotmesssports.com/tulsa and @hotmesssports on Instagram.",
    },
    "tulsa_metro_softball_league": {
        "name": "Tulsa Metro Softball League (TMSL)",
        "url": "https://www.hometeamsonline.com/teams/default.asp?u=TULSAMSL&s=softball&p=about",
        "priority": 1,
        "type": "sports",
        "description": "Amateur softball league for LGBT community and allies. Tulsa Metro Area.",
    },
    "equality_sports_alliance": {
        "name": "Equality Sports Alliance - OkEq Recreation",
        "url": "https://okeq.org/esa/",
        "priority": 1,
        "type": "sports",
        "description": "Umbrella organization for LGBTQ+ sports in Tulsa (est. 2011). Supports, promotes, recruits, and grows LGBT-welcoming sports. Includes Lambda Bowling, kickball, softball.",
    },
    "usgsn_tulsa": {
        "name": "United States Gay Sports Network - Tulsa",
        "url": "https://www.usgsn.com/tulsa",
        "priority": 1,
        "type": "sports",
        "description": "National LGBTQ+ sports network with Tulsa chapter. Kickball, bowling, and other sports listings.",
    },
    "outloud_sports": {
        "name": "OutLoud Sports - National Queer+ Rec Sports",
        "url": "https://outloudsports.com/",
        "priority": 2,
        "type": "sports",
        "description": "Nation's original Queer+ recreational sports organization. Multi-sport leagues and events.",
    },
    "qwc_tulsa": {
        "name": "Queer Women's Collective Tulsa",
        "url": "https://www.facebook.com/queerwomenscollectivetulsa/",
        "fb_group_url": "https://www.facebook.com/share/14Vwhcwwq2i/",
        "contact": "Hannah Jackson",
        "priority": 2,
        "type": "community",
        "description": "Monthly happy hour on the FIRST WEDNESDAY of each month for LGBTQIA+ women and allies. Contact Hannah Jackson for details. Check FB group for venue/time.",
        "recurring": "1st Wednesday monthly",
    },
    "wclub_tulsa": {
        "name": "WClub Tulsa",
        "url": "https://www.facebook.com/share/18DoQE9Jb4/",
        "priority": 2,
        "type": "community",
        "description": "LGBTQIA+ women's social club in Tulsa. Check admin profile for event listings and announcements.",
        "notes": "Admin profile URL provided â€” check for event posts and group link",
    },
    "pflag_tulsa": {
        "name": "PFLAG Tulsa",
        "url": "https://tulsapflag.org/",
        "priority": 2,
        "type": "community",
        "description": "Monthly support/education meetings (1st Saturday, 7pm)",
    },
    "green_country_bears": {
        "name": "Green Country Bears",
        "url": "https://greencountrybears.com/",
        "priority": 2,
        "type": "community",
        "description": "Monthly meetups (2nd Thursday), pool parties, social events",
    },
    "prime_timers": {
        "name": "Tulsa Area Prime Timers",
        "url": "",  # 2026-11-02: page 404 (2 fetches). Covered by the `okeq` source (okeq.org/event-calendar/ lists Tulsa Area Prime Timers).
        "priority": 2,
        "type": "community",
        "description": "Monthly social for mature gay/bi men (2nd Tuesday, 7pm)",
    },
    "elote_drag_brunch": {
        "name": "Elote Drag Brunch",
        "url": "https://www.elotetulsa.com/events",
        "priority": 2,
        "type": "arts",
        "description": "Monthly drag brunch (2nd Saturday), all ages, two seatings",
    },
    # â”€â”€ Affirming Churches (33 total) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    # UCC
    "fellowship_ucc": {"name": "Fellowship Congregational UCC", "url": "https://ucctulsa.org/", "priority": 2, "type": "church", "description": "Open and Affirming, 2900 S Harvard Ave"},
    "community_hope_ucc": {"name": "Community of Hope UCC", "url": "", "priority": 3, "type": "church", "description": "UCC congregation, social justice focused, 2545 S Yale Ave"},
    # Unitarian
    "all_souls_uu": {"name": "All Souls Unitarian Church", "url": "https://allsoulschurch.org/", "priority": 2, "type": "church", "description": "Largest UU in US, Welcoming Congregation, 2952 S Peoria Ave"},
    "hope_unitarian": {"name": "Hope Unitarian Church", "url": "https://www.hopeuu.org/", "priority": 2, "type": "church", "description": "UUA Welcoming Congregation, 8432 S Sheridan Ave"},
    "church_restoration": {"name": "Church of the Restoration UU", "url": "", "priority": 3, "type": "church", "description": "UU, racial justice focus, 1314 N Greenwood Ave"},
    # Episcopal
    "trinity_episcopal": {"name": "Trinity Episcopal Church", "url": "https://www.trinitytulsa.org/", "priority": 2, "type": "church", "description": "Affirming, 501 S Cincinnati Ave"},
    "st_aidans": {"name": "St. Aidan's Episcopal Church", "url": "https://www.staidanstulsa.org/", "priority": 2, "type": "church", "description": "Inclusive and affirming, 4045 N Cincinnati Ave"},
    "st_dunstans": {"name": "Saint Dunstan's Episcopal", "url": "http://www.stduntulsa.org/", "priority": 2, "type": "church", "description": "Open and affirming, marches in Pride, 5635 E 71st St"},
    "christ_church_episcopal": {"name": "Christ Church Episcopal", "url": "https://www.christchurchtulsa.org/", "priority": 3, "type": "church", "description": "Affirming (ChurchClarity), 10901 S Yale Ave"},
    "st_patricks_ba": {"name": "St. Patrick's Episcopal", "url": "https://www.saint-patricks.com/", "priority": 3, "type": "church", "description": "OkEq listed, Broken Arrow"},
    # Methodist
    "boston_ave_umc": {"name": "Boston Avenue United Methodist", "url": "https://www.bostonavenue.org/", "priority": 2, "type": "church", "description": "Affirming, hosts Pride Parade start, 1301 S Boston Ave"},
    "st_pauls_umc": {"name": "St. Paul's United Methodist", "url": "https://www.facebook.com/stpaulstulsa/", "priority": 2, "type": "church", "description": "Reconciling Congregation, 1442 S Quaker Ave. Site stpaulstulsa.com confirmed dead (DNS failure, 3/3 retries 2026-11-23); no live replacement found, routed to Facebook."},
    "university_umc": {"name": "University United Methodist", "url": "", "priority": 3, "type": "church", "description": "OkEq listed, 500 S College Ave"},
    # Presbyterian
    "southminster_pcusa": {"name": "Southminster Presbyterian", "url": "https://www.southminstertulsa.org/", "priority": 2, "type": "church", "description": "More Light Presbyterian, full LGBTQ inclusion, 3500 S Peoria Ave"},
    # Lutheran
    "first_lutheran_elca": {"name": "First Evangelical Lutheran", "url": "https://www.felctulsa.org/", "priority": 2, "type": "church", "description": "Reconciling in Christ (2023), 1244 S Utica Ave"},
    # Independent/Non-denom
    "house_church": {"name": "House Church Tulsa", "url": "https://housechurchtulsa.com/", "priority": 2, "type": "church", "description": "Fully affirming, LGBTQ lead pastor, 1244 S Utica Ave"},
    # Ecumenical/Old Catholic
    "st_jerome_ecc": {"name": "Parish Church of St. Jerome", "url": "https://www.saintjerometulsa.org/", "priority": 2, "type": "church", "description": "Ecumenical Catholic, founded 1995 for full inclusion, 205 W King St"},
    "all_saints_catholic": {"name": "All Saints / Todos los Santos", "url": "https://www.allsaintstulsa.org/", "priority": 2, "type": "church", "description": "Old Catholic, bilingual, DignityUSA partner"},
    # MCC
    "mcc_tulsa": {"name": "Metropolitan Community Church", "url": "", "priority": 2, "type": "church", "description": "LGBTQ-founded denomination, 1623 N Maplewood Ave (verify)"},
    # Disciples of Christ
    "bethany_christian": {"name": "Bethany Christian Church", "url": "https://bethanybelieves.com/", "priority": 3, "type": "church", "description": "Open and Affirming DOC, 6730 S Sheridan Rd"},
    # Quaker
    "green_country_friends": {"name": "Green Country Friends Meeting", "url": "", "priority": 3, "type": "church", "description": "FGC Quakers, LGBTQ affirming"},  # 2026-11-02: url retired (was scym.org/greencountry/, 404 on 2 fetches; no Green Country page is linked from scym.org/directory/meetings)
    # Unity
    "unity_center": {"name": "Unity Center of Tulsa", "url": "https://unitytulsa.org/", "priority": 3, "type": "church", "description": "All welcome, 1830 S Boston Ave"},
    "unity_midtown": {"name": "Unity of Tulsa-Midtown", "url": "https://tulsaunity.org/", "priority": 3, "type": "church", "description": "Inclusive spiritual community, 3355 S Jamestown Ave"},
    # Jewish
    "bnai_emunah": {"name": "Congregation B'nai Emunah", "url": "https://tulsagogue.com/", "priority": 2, "type": "church", "description": "Open and affirming Conservative synagogue, 1719 S Owasso Ave"},
    "temple_israel": {"name": "Temple Israel", "url": "https://templetulsa.com/", "priority": 2, "type": "church", "description": "Reform Judaism, welcomes LGBTQ Jews, 2004 E 22nd Pl"},
    # Muslim
    "muslims4mercy": {"name": "Muslims4Mercy", "url": "", "priority": 3, "type": "church", "description": "LGBTQ-affirming Muslim community, OkEq listed"},
    "qlist_tulsa": {
        "name": "QLIST Tulsa",
        "url": "https://qlist.app/cities/Oklahoma/Tulsa/163",
        "priority": 1,
        "type": "aggregator",
        "description": "LGBTQ+ event aggregator with structured listings",
    },
    "the_gayly": {
        "name": "The Gayly",
        "url": "https://www.gayly.com/tags/tulsa-events",
        "priority": 2,
        "type": "media",
        "description": "Oklahoma LGBTQ+ media covering Tulsa events",
    },
    "eventbrite_tulsa": {
        "name": "Eventbrite LGBTQ+ Tulsa",
        "url": "https://www.eventbrite.com/d/ok--tulsa/gay-parties/",
        "priority": 2,
        "type": "aggregator",
        "description": "Ticketed LGBTQ+ events in Tulsa",
    },
    "meetup_tulsa": {
        "name": "Meetup LGBTQ+ Tulsa",
        "url": "https://www.meetup.com/find/us--ok--tulsa/lgbtq/",
        "priority": 2,
        "type": "aggregator",
        "description": "LGBTQ+ meetup groups and events in Tulsa",
    },
    "tulsa_artist_fellowship": {
        "name": "Center for Queer Prairie Studies",
        "url": "https://www.tulsaartistfellowship.org/calendar/cqps",
        "priority": 2,
        "type": "arts",
        "description": "LGBTQIA+ art exhibitions, fashion shows, film screenings",
    },
    # â”€â”€ Bars & Nightlife (expanded) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "st_vitus": {
        "name": "St. Vitus",
        "url": "https://www.stvitustulsa.com",
        "priority": 3,
        "type": "bar",
        "description": "Late-night electronic/techno club, LGBTQIA+-friendly, craft cocktails",
    },
    "473_bar": {
        "name": "(473)",
        "url": "",
        "priority": 3,
        "type": "bar",
        "description": "LGBTQIA+-friendly bar in Kendall-Whittier, local beer, live music",
    },
    "broadway_clubhouse": {
        "name": "The Broadway Clubhouse",
        "url": "",
        "priority": 3,
        "type": "bar",
        "description": "Theater community bar, proceeds support OkEq",
    },
    # â”€â”€ Drag (expanded) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "diva_royale": {
        "name": "Diva Royale Tulsa",
        "url": "https://www.divaroyale.com/dragquenshow-locations.html",
        "priority": 2,
        "type": "arts",
        "description": "Fri/Sat evening 7pm, Sat/Sun brunch, celebrity drag impersonations",
    },
    "tulsa_house_of_drag": {
        "name": "Tulsa House of Drag",
        "url": "https://www.facebook.com/people/Tulsa-House-of-Drag/61557097803540/",
        "fallback_url": "https://www.tulsahouseofdrag.com/",
        "instagram": "https://www.instagram.com/tulsahouseofdrag/",
        "priority": 2,
        "type": "arts",
        "description": "Tulsa drag scene landing page â€” show listings, performer directory, merch. tulsahouseofdrag.com ECONNREFUSED on 2026-04-16; use Facebook or Instagram @tulsahouseofdrag.",
    },
    "dragnificent_majestic": {
        "name": "Thursday drag show at Club Majestic",
        "url": "https://www.instagram.com/clubmajestictulsa/",
        "priority": 2,
        "type": "arts",
        "description": "Drag every Thursday at 11pm; the show's name changes every week",
    },
    # â”€â”€ Sports (expanded) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "pride_sports_kickball": {
        "name": "Pride Sports Tulsa / Gay Kickball",
        "url": "https://pridesportstulsa.leagueapps.com/leagues",
        "priority": 2,
        "type": "sports",
        "description": "LGBTQ+ kickball leagues",
    },
    "tulsa_metro_softball": {
        "name": "Tulsa Metro Softball League",
        "url": "",
        "priority": 2,
        "type": "sports",
        "description": "LGBTQ+ softball league",
    },
    # â”€â”€ Two-Spirit & Native LGBTQ+ â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "antss": {
        "name": "All Nations Two-Spirit Society",
        "url": "https://www.facebook.com/allnations2S/",
        "priority": 1,
        "type": "priority",
        "description": "Indigenous Two-Spirit advocacy, annual festival, community events",
    },
    # â”€â”€ Trans Support â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "taco_ok": {
        "name": "Trans Advocacy Coalition of Oklahoma (TACO)",
        # transadvocacyok.org was hijacked 2026-06-18 into a gambling site; do not
        # fetch or link it. Real current home (confirmed 2026-10-05) is Facebook.
        "url": "https://www.facebook.com/transadvocacyok/",
        "priority": 2,
        "type": "community",
        "description": "Weekly meetings, advocacy, Trans Day of Remembrance, youth programs",
    },
    "okeq_gender_support": {
        "name": "OkEq Gender Outreach Support Group",
        "url": "",  # 2026-11-02: page 404 (2 fetches). Covered by the `okeq` source (okeq.org/event-calendar/ lists Gender Support Group).
        "priority": 2,
        "type": "community",
        "description": "Every Wednesday 7 to 8:30pm at the Equality Center for transgender and intersex people",
    },
    # â”€â”€ Professional â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "equality_business_alliance": {
        "name": "Equality Business Alliance",
        "url": "https://okeq.org/eba/",
        "priority": 2,
        "type": "community",
        "description": "LGBTQ+ business networking, last Thursday monthly 6-7:30pm",
    },
    # â”€â”€ Youth â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "okeq_youth": {
        "name": "OkEq Youth Programs",
        "url": "",  # 2026-11-02: page 404 (2 fetches); youth programming now lives on okeq.org/okeq-program/ (descriptions, not an event feed).
        "priority": 2,
        "type": "community",
        "description": "2SLGBTQIA+ youth resources and programming",
    },
    "yst_lgbtq": {
        "name": "Youth Services of Tulsa (YST) LGBTQ+",
        "url": "https://www.ysthelp.com/",
        "priority": 2,
        "type": "community",
        "description": "LGBTQ+ youth programs: weekly Coffee House, LGBTQ Support Group (ages 13-20), Out and About community activities, Pride Prom. Drop-in center at 311 S Madison Ave.",
        "recurring": "Weekly Coffee House; LGBTQ support group for ages 13-20",
    },
    "amplify_tulsa_lgbtq": {
        "name": "Amplify Tulsa - LGBTQ+ Youth",
        "url": "https://amplifytulsa.org/resources-for-youth/",  # 2026-12-18 F-6882: old /resources/youth/lgbtq/ path 404s; the 2SLGBTQ+ Youth hub is now a section (#2SLGBTQ-youth) of this page
        "priority": 3,
        "type": "community",
        "description": "Tulsa youth org (1601 S Main St) with a 2SLGBTQ+ youth resource hub and Events page; routes to partner programs (YST, CampFire Green Country). Directory-style, occasional own events.",
        "recurring": "Occasional youth events; mostly a resource/partner directory",
    },
    "queer_night_tulsa": {
        "name": "Queer Night Tulsa",
        "url": "https://www.instagram.com/queernight.tulsa/",
        "priority": 2,
        "type": "community",
        "description": "Monthly sober community gathering at YWCA Tulsa. Skill-sharing, trivia, crafts, performances. Created by Irissa Baxter-Luper after Nex Benedict tragedy. Active as of March 2025.",
        "recurring": "Monthly at YWCA Tulsa",
    },
    "urban_lgbt_tulsa": {
        "name": "Urban LGBT Tulsa Inc",
        "url": "https://www.facebook.com/p/Urban-Lgbt-Tulsa-inc-100085937172262/",
        "priority": 3,
        "type": "community",
        "description": "Nonprofit at 4th & Peoria with Rainbow Room, Pride Socials, community events. 15+ years serving Tulsa LGBTQ+ community.",
    },
    # â”€â”€ Book Clubs â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "queerlit_collective": {
        "name": "QueerLit Collective",
        "url": "https://www.facebook.com/queerlitcollective",
        "priority": 2,
        "type": "arts",
        "description": "Library openings, banned book events, LGBTQIA+ literature access",
    },
    # â”€â”€ Queer-friendly Businesses â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    # DEAD 2026-05-28: Fulton Street Books & Coffee PERMANENTLY CLOSED Oct 2025.
    # "fulton_street_books": {
    #     "name": "Fulton Street Books & Coffee",
    #     "url": "",
    #     "priority": 3,
    #     "type": "community",
    #     "description": "Community bookstore, BIPOC and marginalized authors, inclusive space",
    # },
    "magic_city_books": {
        "name": "Magic City Books",
        "url": "https://www.eventbrite.com/o/magic-city-books-25589885007",
        "priority": 3,
        "type": "community",
        "description": "Independent bookstore in Arts District, hosts LGBTQIA+ author events",
    },
    # â”€â”€ Theater & Film â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsa_fringe": {
        "name": "Tulsa Fringe Festival",
        "url": "https://tulsafringe.org/",
        "priority": 1,
        "type": "arts",
        "description": "OkEq-produced boundary-pushing theater, comedy, dance, music",
    },
    # â”€â”€ Outdoor / Camping â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "camp_willowswish": {
        "name": "Camp Willowswish",
        "url": "https://willowswish.org/",
        "priority": 2,
        "type": "community",
        "description": "Annual September LGBTQ camping event at Lake Murray, since 1969",
    },
    # â”€â”€ Additional Aggregators â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "gayout_tulsa": {
        "name": "GayOut Tulsa",
        "url": "https://www.gayout.com/tulsa-ok-gay-events-hotspots-the-ultimate-guide",
        "priority": 3,
        "type": "aggregator",
        "description": "Events and hotspots guide",
    },
    "tulsa_lgbtq_hot_list": {
        "name": "TULSA LGBTQ HOT LIST",
        "url": "https://www.facebook.com/groups/472710852857064/",
        "priority": 3,
        "type": "aggregator",
        "description": "Facebook community group where members post and share LGBTQ+ events happening in Tulsa. Good crowdsourced aggregator for events not listed elsewhere.",
    },
    # â”€â”€ New sources added 2026-04-20 â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "lgbt_of_oklahoma_fb": {
        "name": "LGBT of Oklahoma (Facebook Group)",
        "url": "https://www.facebook.com/groups/673721549395149/",
        "priority": 2,
        "type": "aggregator",
        "description": "Public Facebook group, 955 members. Statewide LGBTQ+ community group â€” filter for Tulsa-area events.",
    },
    "okc_lgbtq_events_fb": {
        "name": "OKC Area LGBTQ+ Events and Community Activities (Facebook Group)",
        "url": "https://www.facebook.com/groups/526396531335580/",
        "priority": 2,
        "type": "aggregator",
        "description": "Public Facebook group, 14K members, 219 friends in group, 7+ posts/day. Covers OKC and statewide â€” filter for Tulsa events. High-volume source.",
    },
    # â”€â”€ New sources added 2026-04-16 â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsa_pride_site": {
        "name": "Tulsa Pride (tulsapride.org)",
        "url": "https://tulsapride.org/",
        "priority": 1,
        "type": "priority",
        "description": "Dedicated site for Tulsa Pride â€” a program of Oklahomans for Equality. Annual parade and festival (2nd Saturday in October), VIP tickets, parade applications, and lead-up events. Separate from okeq.org event calendar.",
    },
    "tulsa_lgbtq_nightlife_fb": {
        "name": "Tulsa's LGBT Nightlife (Facebook Group)",
        "url": "https://www.facebook.com/groups/220878821301627/",
        "priority": 3,
        "type": "aggregator",
        "description": "Facebook group focused on LGBT nightlife in Tulsa. Members share bar events, club nights, and niche gatherings not listed on official venues. Good secondary crowdsourced check.",
    },
    # â”€â”€ Bars & Nightlife (EXPANDED) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "dvl_tulsa": {
        "name": "DVL Club & Lounge",
        "url": "https://www.facebook.com/dvltulsa/",
        "facebook": "https://www.facebook.com/dvltulsa/",
        "instagram": "https://www.instagram.com/dvltulsa/",
        "priority": 1,
        "type": "bar",
        "description": "Woman-owned LGBTQ+ nightlife venue in Blue Dome District (302 S. Frankfort). Themed events, gay nights, ladies nights, EDM, dancing. Hours: Thu-Sat 4pm-2am. Happy hour 4pm-10pm.",
    },
    # â”€â”€ Wellness & Soundbaths â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "nicholas_ray_bradford_soundbaths": {
        "name": "Nicholas Ray Bradford - Soundbaths & Wellness Events",
        "url": "https://www.facebook.com/nicholas.bradford.54",
        "priority": 3,
        "type": "wellness",
        "description": "Soundbath and meditation events in Tulsa. Check Facebook for event listings and scheduling.",
    },
    "tulsa_yoga_meditation_center": {
        "name": "Tulsa Yoga Meditation Center",
        "url": "https://www.tulsayogameditationcenter.com/",
        "priority": 2,
        "type": "wellness",
        "description": "Yoga classes, Buddhist meditation, Vedic education, Ayurveda, Reiki. Classes Tue/Thu evenings and other times. Drop-in $20 or 5-class passes $75.",
    },
    "tulsa_shambhala_meditation": {
        "name": "Tulsa Shambhala Meditation Group",
        "url": "https://tulsa.shambhala.org/",
        "priority": 2,
        "type": "wellness",
        "description": "Free monthly open gatherings for Shambhala teachings and mindfulness meditation. Thursday evenings with meditation and Pema Chodron book discussions.",
    },
    "brahma_kumaris_tulsa": {
        "name": "Brahma Kumaris Meditation Center - Tulsa",
        "url": "https://www.eventbrite.com/o/brahma-kumaris-meditation-center-tulsa-oklahoma-74686218343",
        "priority": 2,
        "type": "wellness",
        "description": "Raja Yoga Meditation courses, self-realization, inner peace, spiritual transformation. Non-profit spiritual organization.",
    },
    "tulsa_zen_sangha": {
        "name": "Tulsa Zen Sangha",
        "url": "https://tulsazensangha.wordpress.com/",
        "priority": 2,
        "type": "wellness",
        "description": "Community of lay people practicing Zen meditation. Monthly days of meditation at Osage Forest of Peace, weekly sitting meditation gatherings.",
    },
    "forest_of_peace": {
        "name": "Forest of Peace (Osage Forest of Peace)",
        "url": "https://forestofpeace.org/",
        "priority": 2,
        "type": "wellness",
        "description": "45 wooded acres meditation and retreat center, 20 minutes from downtown Tulsa. Hosts Zen Sangha and other meditation events.",
    },
    "art_of_living_tulsa": {
        "name": "Art of Living Tulsa",
        "url": "https://www.artofliving.org/us-en/tulsa",
        "priority": 2,
        "type": "wellness",
        "description": "Free introductions to SKY Breath Meditation and breathing techniques for quieting the mind.",
    },
    "aarp_soundbath_guthrie_green": {
        "name": "AARP Soundbath & Guided Meditation Series",
        "url": "https://www.guthriegreen.com/",
        "priority": 2,
        "type": "wellness",
        "description": "Free meditative experiences at Guthrie Green (117 N. Boston Ave). Free, all ages, first-come-first-serve. AARP hosts in partnership with Guthrie Green.",
    },
    # â”€â”€ Art Studios & Galleries â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "the_church_studio": {
        "name": "The Church Studio",
        "url": "https://www.thechurchstudio.com/events/",
        "priority": 1,
        "type": "arts",
        "description": "Historic recording studio and concert venue in Tulsa. Legacy concert series, indie performances, Tunes @ Noon (Tue/Thu/Sat live music), CarnyFest. Major cultural venue.",
    },
    "liggett_studio": {
        "name": "Liggett Studio",
        "url": "https://www.liggettstudio.com/",
        "priority": 2,
        "type": "arts",
        "description": "Tulsa art gallery and studio offering classes and workshops. Space available for events. Located in East End Village District of Downtown Tulsa.",
    },
    "living_arts_tulsa": {
        "name": "Living Arts Tulsa",
        "url": "https://livingarts.org/events/",
        "priority": 2,
        "type": "arts",
        "description": "Contemporary art exhibitions, workshops, performances, films, lectures, education. Open Tue-Sat 12-4pm. Free admission.",
    },
    "tac_gallery_artists_coalition": {
        "name": "TAC Gallery (Tulsa Artists' Coalition)",
        "url": "https://www.tacgallery.org/",
        "priority": 2,
        "type": "arts",
        "description": "Tulsa Artists' Coalition gallery featuring artist-run exhibitions and community art projects.",
    },
    "tulsa_artist_fellowship_first_friday": {
        "name": "Tulsa Artist Fellowship - First Friday Art Crawl",
        "url": "https://www.tulsaartistfellowship.org/",
        "priority": 1,
        "type": "arts",
        "description": "Host of First Friday Art Crawl since 2016. Monthly free series with artistic workspaces, exhibitions, workshops, live music, food. 1st Friday every month.",
    },
    "tulsa_arts_district_first_friday": {
        "name": "Tulsa Arts District - First Friday Art Crawl",
        "url": "https://thetulsaartsdistrict.org/first-friday-art-crawl/",
        "priority": 1,
        "type": "arts",
        "description": "Year-round monthly First Friday Art Crawl. Galleries, studios, museums open evenings. Hundreds to thousands attend for visual art, performances, kid-friendly exhibitions.",
    },
    "hardesty_arts_center": {
        "name": "Hardesty Arts Center",
        "url": "https://www.arts.ok.gov/our_programs/Cultural_District/Tulsa_Arts_District.html",
        "priority": 2,
        "type": "arts",
        "description": "Home to the Arts & Humanities Council of Tulsa. Exhibitions, artist studios, workshops. Features Tulsa Glassblowing School and Philbrook Downtown satellite.",
    },
    "tulsa_glassblowing_school": {
        "name": "Tulsa Glassblowing School",
        "url": "https://www.visittulsa.com/listing/tulsa-glassblowing-school/1278/",
        "priority": 2,
        "type": "arts",
        "description": "Glassblowing classes and demonstrations in the Tulsa Arts District.",
    },
    "philbrook_downtown": {
        "name": "Philbrook Downtown",
        "url": "https://www.philbrook.org/",
        "priority": 2,
        "type": "arts",
        "description": "Satellite location of Philbrook Museum of Art in Tulsa Arts District. Art exhibitions and cultural programs.",
    },
    # â”€â”€ Parks & Nature Events â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsa_park_recreation_events": {
        "name": "Tulsa Park and Recreation - Events & Programs",
        "url": "https://www.cityoftulsa.org/government/departments/park-and-recreation/",
        "priority": 2,
        "type": "community",
        "description": "City of Tulsa parks system manages 135 parks across 6,500+ acres. Classes, programs, and community events. Register online for programs.",
    },
    "tulsa_county_parks_events": {
        "name": "Tulsa County Parks - Events Calendar",
        "url": "https://www2.tulsacounty.org/parks/events/",
        "priority": 2,
        "type": "community",
        "description": "Tulsa County Parks events calendar. Outdoor recreation, community programs, natural area events.",
    },
    "gathering_place": {
        "name": "Gathering Place Park",
        "url": "https://www.gatheringplace.org/parkcalendar",
        "priority": 1,
        "type": "community",
        "description": "World-class park in downtown Tulsa. Free events showcasing art, history, entertainment, culture. STEAM-inspired pop-ups and community events.",
    },
    "sand_springs_herbal_affair": {
        "name": "Sand Springs Herbal Affair & Festival",
        "url": "https://www.sandspringsok.gov/118/Herbal-Affair-Festival",
        "priority": 1,
        "type": "regional",
        "description": "Annual herbal festival in Sand Springs (April 18-19, 2026). 150+ vendors, medicinal/culinary/decorative herbs, food trucks, live music, family activities. Free admission.",
    },
    # â”€â”€ Regional Events & Aggregators â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "visit_tulsa_events": {
        "name": "Visit Tulsa - Events & Cultural Calendar",
        "url": "https://www.visittulsa.com/events/",
        "priority": 1,
        "type": "aggregator",
        "description": "Official Tulsa tourism site with comprehensive events calendar: concerts, festivals, cultural events, live music, family activities.",
    },
    "city_tulsa_special_events": {
        "name": "City of Tulsa - Calendar of Special Events",
        "url": "https://www.cityoftulsa.org/developmentbusiness/special-events-office/calendar-of-special-events/",
        "priority": 1,
        "type": "aggregator",
        "description": "Official city events calendar. Community celebrations, festivals, parades, athletic/recreational activities on public property.",
    },
    "downtown_tulsa_events": {
        "name": "Downtown Tulsa - Events Calendar",
        "url": "https://downtowntulsa.com/experience/calendar",
        "priority": 1,
        "type": "aggregator",
        "description": "Downtown Tulsa events including live music, art crawls, theatre productions, and entertainment.",
    },
    "guthrie_green": {
        "name": "Guthrie Green - Events Calendar",
        "url": "https://www.guthriegreen.com/",
        "priority": 1,
        "type": "community",
        "description": "Community gathering space in downtown Tulsa. Free events, concerts, festivals, soundbaths, cultural programs.",
    },
    "elote_cinco_de_mayo_festival": {
        "name": "Elote Cinco de Mayo Street Festival",
        "url": "https://www.elotetulsa.com/events",
        "priority": 1,
        "type": "regional",
        "description": "Major downtown Tulsa celebration (May 5, 2026). Live Luchador wrestling, margaritas, tacos, kids activities, Mariachi music. One of downtown's biggest parties.",
    },
    "tpac_events": {
        "name": "Tulsa Performing Arts Center (TPAC) - Events",
        "url": "https://tulsapac.com/events",
        "priority": 1,
        "type": "arts",
        "description": "Premier cultural venue. Broadway tours, Tulsa Ballet, Tulsa Symphony, performances, concerts, comedy. Chapman Music Hall and Williams Theatre.",
    },
    # â”€â”€ MAJOR EVENT AGGREGATORS & DIRECTORIES â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsago_events": {
        "name": "TulsaGo - Events in Tulsa",
        "url": "https://www.tulsago.com/experience",
        "priority": 1,
        "type": "aggregator",
        "description": "Official guide to events and things to do in Tulsa. Live music, festivals, sports, entertainment, family activities.",
    },
    "valuenews_calendar": {
        "name": "ValueNews - Community Calendar of Events",
        "url": "https://www.valuenews.com/calendar-of-events_id12",
        "priority": 1,
        "type": "aggregator",
        "description": "Monthly calendar of Tulsa events: concerts, bazaars, classes, shows, festivals, fairs.",
    },
    "tulsapeople_events": {
        "name": "TulsaPeople Magazine - Local Events",
        "url": "https://www.tulsapeople.com/local-events/",
        "facebook": "https://www.facebook.com/TulsaPeopleMag/",
        "priority": 1,
        "type": "media",
        "description": "Tulsa's award-winning city magazine. Local events calendar, A-List voting, event coverage.",
    },
    "tulsa_world_events": {
        "name": "Tulsa World - Events Calendar",
        "url": "https://tulsaworld.com/events/",
        "priority": 1,
        "type": "media",
        "description": "Tulsa World newspaper events calendar. Breaking news, local events, entertainment, community activities.",
    },
    "tulsa_flyer": {
        "name": "Tulsa Flyer",
        "url": "https://tulsaflyer.org/",
        "priority": 3,
        "type": "media",
        "description": "Tulsa local news/culture outlet that actively covers the queer scene (e.g. Yellow Brick Road lesbian-bar feature, June 2026). Editorial/news source for LGBTQ+ event coverage; manual review, not auto-scrape.",
    },
    "eventbrite_tulsa": {
        "name": "Eventbrite - Tulsa Events",
        "url": "https://www.eventbrite.com/d/ok--tulsa/events/",
        "priority": 1,
        "type": "aggregator",
        "description": "Comprehensive ticketed events platform. Concerts, festivals, classes, workshops, shows.",
    },
    "green_country_ok_events": {
        "name": "Green Country Oklahoma - Events & Festivals",
        "url": "https://www.greencountryok.com/cities/tulsa/festivals-events-in-tulsa/",
        "priority": 1,
        "type": "aggregator",
        "description": "Regional events calendar for Tulsa and surrounding areas. Festivals, concerts, community events.",
    },
    "bandsintown_tulsa": {
        "name": "Bandsintown - Tulsa Concerts & Shows",
        "url": "https://www.bandsintown.com/c/tulsa-ok",
        "priority": 1,
        "type": "aggregator",
        "description": "Concert and live music discovery platform. Upcoming shows, artist alerts, venue tracking.",
    },
    "concertfix_tulsa": {
        "name": "ConcertFix - Tulsa Concerts",
        "url": "https://concertfix.com/concerts/tulsa-ok+venues",
        "priority": 1,
        "type": "aggregator",
        "description": "Concert venue and event aggregator. Tulsa concert schedule and tickets.",
    },
    # â”€â”€ MAJOR CULTURAL VENUES & MUSIC HALLS â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsa_artist_fellowship": {
        "name": "Tulsa Artist Fellowship / Flagship",
        "url": "https://www.tulsaartistfellowship.org/calendar",
        "website": "https://tulsaartistfellowship.org/flagship",
        "priority": 2,
        "type": "arts",
        "description": "Flagship public space (112 N Boston Ave) â€” screenings, panels, lectures, artist talks, workshops, performances, radical cultural programming. Free and open to public.",
    },
    "greenwood_cultural_center": {
        "name": "Greenwood Cultural Center",
        "url": "https://www.greenwoodculturalcenter.org/",  # 2026-12-25 (F-7198): /events now 404s and the homepage says "closed for renovations... reopen in early 2027"; no events page exists until then. 2026-11-02: the .com domain is dead (Wix stub).
        "facebook": "https://www.facebook.com/GreenwoodCulturalCenter/",
        "priority": 2,
        "type": "arts",
        "description": "Black Wall Street heritage site. Hosts film screenings, lectures, cultural events, radical cinema, community programming. Intersectional with the LGBTQIA+ community.",
    },
    "philbrook_museum": {
        "name": "Philbrook Museum of Art",
        "url": "https://philbrook.org/calendar/",
        "facebook": "https://www.facebook.com/PhilbrookMuseum/",
        "priority": 1,
        "type": "arts",
        "description": "Major art museum with exhibitions, events, and programming. Free First Saturday, $5 after 5pm Fridays.",
    },
    "woody_guthrie_center": {
        "name": "Woody Guthrie Center",
        "url": "https://woodyguthriecenter.org/",
        "facebook": "https://www.facebook.com/WoodyGuthrieCtr/",
        "priority": 2,
        "type": "arts",
        "description": "Folk music and social justice venue in Tulsa Arts District. Concert series, exhibitions, special events.",
    },
    "cains_ballroom": {
        "name": "Cain's Ballroom",
        "url": "https://www.cainsballroom.com/events/",
        "facebook": "https://www.facebook.com/cainsballroom/",
        "priority": 1,
        "type": "music",
        "description": "Historic live music venue (\"Home of Bob Wills\"). Western swing, concerts, performances. 28+ events 2026-2027.",
    },
    "bok_center": {
        "name": "BOK Center",
        "url": "https://www.bokcenter.com/events/",
        "facebook": "https://www.facebook.com/rockthebok/",
        "priority": 1,
        "type": "music",
        "description": "Major concert and event venue. Top artists, large concerts, sports events.",
    },
    "tulsa_theater": {
        "name": "Tulsa Theater",
        "url": "https://tulsatheater.com/",
        "priority": 2,
        "type": "music",
        "description": "Live music and event venue. Concerts, performances, community events.",
    },
    "hard_rock_live": {
        "name": "Hard Rock Live - Hard Rock Hotel & Casino",
        "url": "https://www.hardrockcasinotulsa.com/entertainment/hard-rock-live",
        "priority": 1,
        "type": "music",
        "description": "Award-winning venue with state-of-the-art sound and seating for 2,700+. World-class performances.",
    },
    "jazz_on_the_green": {
        "name": "Jazz On The Green Festival",
        "url": "https://jazzonthegreentulsa.com/",
        "facebook": "https://www.facebook.com/JazzOnTheGreenTulsa/",
        "priority": 1,
        "type": "music",
        "description": "Annual jazz festival at Guthrie Green. Free live music, community celebration.",
    },
    "oklahoma_jazz_hall_of_fame": {
        "name": "Oklahoma Jazz Hall of Fame",
        "url": "https://www.travelok.com/listings/view.profile/id.5473",
        "priority": 2,
        "type": "music",
        "description": "State's only facility devoted to gospel, jazz, and blues musicians with OK ties. Sunday concerts 5-7pm.",
    },
    # â”€â”€ REMOTE WORK & COMMUNITY NETWORKS â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsa_remote_events": {
        "name": "Tulsa Remote - #events-local Slack Channel",
        "url": "https://app.slack.com/client/TF1E6FCR5/CGV2YLJSG",
        "priority": 1,
        "type": "community",
        "description": "TulsaRemote Slack #events-local channel (2,500+ member workspace). PRIMARY source for local Tulsa community events. Scraped via Claude-in-Chrome by slack-events-scraper SKILL. memberevents.tulsaremote.com is dead as of 2026-04-28 -- Slack is the live replacement.",
        "scrape_method": "slack_browser",
        "channel_id": "CGV2YLJSG",
        "workspace_id": "TF1E6FCR5",
    },
    "tulsa_remote_slack": {
        "name": "TulsaRemote Slack Community",
        "url": "https://tulsaremote.slack.com/",
        "priority": 2,
        "type": "community",
        "description": "Private Slack with 2,500+ members sharing events, recommendations, startup advice. REQUIRES LOGIN -- goldmine for real-time event announcements and community happenings.",
    },
    "gradient_slack_events": {
        "name": "Gradient Slack Channel (TulsaRemote)",
        "url": "https://tulsaremote.slack.com/archives/CGV2YLJSG",
        "priority": 1,
        "type": "community",
        "description": "Private Slack channel within TulsaRemote. **REQUIRES LOGIN** â€” specifically focused on events and community activities. Described as 'a gold mine for events.'",
    },
    # â”€â”€ ADDITIONAL MUSIC & TICKETING PLATFORMS â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "songkick_tulsa": {
        "name": "Songkick - Tulsa Concerts",
        "url": "https://www.songkick.com/metro-areas/1826-us-tulsa",
        "priority": 2,
        "type": "aggregator",
        "description": "Music discovery platform tracking artists and venue events in Tulsa.",
    },
    "jambase_tulsa": {
        "name": "JamBase - Tulsa Concert Venue Schedule",
        "url": "https://www.jambase.com/",
        "priority": 2,
        "type": "aggregator",
        "description": "Concert listings and venue schedules for Tulsa music venues.",
    },
    "ticketmaster_tulsa": {
        "name": "Ticketmaster - Tulsa Events",
        "url": "https://www.ticketmaster.com/search?q=tulsa&city=Tulsa&state=OK",
        "priority": 1,
        "type": "aggregator",
        "description": "Official ticketing platform for major venues and events in Tulsa.",
    },
    "axs_tulsa": {
        "name": "AXS - Tulsa Events & Tickets",
        "url": "https://www.axs.com/venues/101571/bok-center-tulsa-tickets",
        "priority": 2,
        "type": "aggregator",
        "description": "Ticketing platform for Tulsa venues and events.",
    },
    "livenation_tulsa": {
        "name": "Live Nation - Tulsa Events",
        "url": "https://www.livenation.com/",
        "priority": 1,
        "type": "aggregator",
        "description": "Major ticketing and event platform. Concerts, shows, festivals across Tulsa venues.",
    },
    # â”€â”€ WOMPA & CREATIVE COMMUNITY EVENTS â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "wompa_tulsa": {
        "name": "WOMPA - Event Venue & Creative Community",
        "url": "https://wompatulsa.com/events/",
        "website": "https://wompatulsa.com/",
        "facebook": "https://www.facebook.com/WOMPATULSA/",
        "priority": 1,
        "type": "community",
        "description": "Major event venue & coworking in Tulsa. 6 event spaces. Hosts art markets, music festivals, weddings, retreats, performances. Wompa Bazaar (90+ vendors). All-ages events.",
    },
    # â”€â”€ MUSIC FESTIVALS & CARNEY FEST â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "carney_fest": {
        "name": "Carney Fest",
        "url": "https://carneyfest.com/",
        "priority": 1,
        "type": "festival",
        "description": "Annual music festival (May 1-2, 2026) at The Church Studio & Cain's Ballroom. Tulsa-focused artists, live performances.",
    },
    "tulsa_kids_festivals": {
        "name": "TulsaKids - Family Festivals Calendar",
        "url": "https://www.tulsakids.com/family-friendly-festivals-in-the-tulsa-area/",
        "priority": 2,
        "type": "festival",
        "description": "Family-friendly festivals and community events in Tulsa area throughout the year.",
    },
    "margaritaville_tulsa": {
        "name": "Jimmy Buffett's Margaritaville - Live Music Calendar",
        "url": "https://www.margaritavilletulsa.com/calendar",
        "priority": 2,
        "type": "music",
        "description": "Live music events and entertainment at Margaritaville Tulsa venue.",
    },
    "the_vanguard_tulsa": {
        "name": "The Vanguard - Live Music Venue",
        "url": "https://www.thevanguardtulsa.com/shows",
        "priority": 1,
        "type": "music",
        "description": "Indie music venue hosting concerts, EDM events (United We Dance rave series), performances.",
    },
    "river_spirit_casino_events": {
        "name": "River Spirit Casino Resort - Entertainment",
        "url": "https://www.riverspirittulsa.com/entertainment",
        "priority": 1,
        "type": "music",
        "description": "Casino resort with concert hall, live music, comedy shows, major entertainment events.",
    },
    "skyline_event_center": {
        "name": "Skyline Event Center - Concerts & Events",
        "url": "",  # 2026-12-25 (F-7197): skylineeventcenter.com is a parked GoDaddy domain (lander page), never the venue's own site now.
        "priority": 2,
        "type": "music",
        "description": "Major event venue hosting concerts, festivals, and large-scale entertainment.",
    },
    # â”€â”€ ELECTRONIC MUSIC & RAVES â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "bandsintown_electronic": {
        "name": "Bandsintown - Electronic Music Tulsa",
        "url": "https://www.bandsintown.com/c/tulsa-ok/all-dates/genre/electronic",
        "priority": 1,
        "type": "aggregator",
        "description": "Electronic music, EDM, and rave events in Tulsa. Filter by electronic genre.",
    },
    "electronic_midwest": {
        "name": "Electronic Midwest - EDM Calendar",
        "url": "https://electronicmidwest.com/edm-event-calendar/oklahoma/tulsa/",
        "priority": 1,
        "type": "aggregator",
        "description": "Dedicated EDM and electronic music event calendar for Oklahoma/Tulsa region.",
    },
    "edmtrain": {
        "name": "EDMTrain - Oklahoma EDM Events",
        "url": "https://edmtrain.com/oklahoma",
        "priority": 1,
        "type": "aggregator",
        "description": "Electronic dance music events, raves, and festivals across Oklahoma including Tulsa.",
    },
    "allevents_raves_tulsa": {
        "name": "AllEvents.in - Tulsa Raves",
        "url": "https://allevents.in/tulsa/raves",
        "priority": 2,
        "type": "aggregator",
        "description": "Dedicated rave and electronic music events for Tulsa.",
    },
    "united_we_dance": {
        "name": "United We Dance - EDM Rave Series",
        "url": "https://www.unitedwedanceparty.com/tulsa",
        "priority": 1,
        "type": "music",
        "description": "Recurring EDM rave experience in Tulsa. House, techno, bass, trance. DJs mixing artists like FISHER, Skrillex, Martin Garrix.",
    },
    "ravers_of_tulsa_fb": {
        "name": "Ravers of Tulsa (Facebook Community)",
        "url": "https://www.facebook.com/groups/430327683824332/",
        "priority": 2,
        "type": "community",
        "description": "Facebook group for Tulsa rave community. Members share event information, rave culture, electronic music happenings.",
    },
    "oklahoma_edm_community_fb": {
        "name": "Oklahoma EDM Events (Facebook Community)",
        "url": "https://www.facebook.com/groups/355786151171302/",
        "priority": 2,
        "type": "community",
        "description": "Facebook group for Oklahoma EDM events and electronic music community.",
    },
    "songkick_electronic": {
        "name": "Songkick - Electronic Concerts Tulsa",
        "url": "https://www.songkick.com/metro-areas/1826-us-tulsa/genre/electronic",
        "priority": 1,
        "type": "aggregator",
        "description": "Electronic concerts and music events filtered by Tulsa area and electronic genre.",
    },
    # â”€â”€ New sources added 2026-05-11 â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsa_peoples_orchestra": {
        "name": "Tulsa People's Orchestra",
        "url": "",
        "instagram": "https://www.instagram.com/tulsapeoplesorchestra",
        "priority": 2,
        "type": "arts",
        "description": "Community orchestra hosting concerts, brunches, and performances at various Tulsa venues including The Vault.",
    },
    # â”€â”€ New sources added 2026-04-28 â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "tulsa_isnt_boring": {
        "name": "Tulsa Isn't Boring (TimeTree Public Calendar)",
        "url": "",  # 2026-11-02: TimeTree public calendar is gone (page = "Not Found - TimeTree", API -403, 2 attempts) and no new link is discoverable. scraper/timetree_scraper.py keeps its own slug constant and retries weekly, so it self-recovers if the owner republishes. Health check no longer flags the dead URL.
        "priority": 1,
        "type": "aggregator",
        "description": "Community-curated public calendar of Tulsa events published via TimeTree. Covers arts, culture, music, food, outdoor, and community events. High-quality curation â€” treat as a primary source.",
    },
    # -- New sources added 2026-05-28 (Thursday source discovery) --
    "osu_tulsa": {
        "name": "OSU-Tulsa Events Calendar",
        "url": "https://events.tulsa.okstate.edu/",
        "fallback_url": "https://tulsa.okstate.edu/calendar/",
        "priority": 2,
        "type": "community",
        "description": "Oklahoma State University-Tulsa campus events calendar. Hosts a recurring Queer Support Group (Tuesdays 6pm at the Al Carlozzi Center for Counseling, open to LGBTQ+ adults statewide) plus campus cultural events. The 'osu_tulsa' key already exists in LGBTQ_SOURCES scoring; this entry wires it to a live source.",
        "recurring": "Queer Support Group weekly Tuesdays 6pm CT",
    },
    "circles_lgbtq": {
        "name": "Circles LGBTQ Friends",
        "url": "https://circleslgbtq.org/",
        "facebook": "https://www.facebook.com/groups/circleslgbtq/",
        "priority": 2,
        "type": "community",
        "description": "Tulsa LGBTQ social organization (since 2022) for LGBTQ individuals, friends, and allies in Tulsa and surrounding areas. Recurring socials, activities, and friendship meetups. Check website CONNECT section and FB group for current event listings.",
    },
    "pump_bar_tulsa": {
        "name": "The Pump Bar - Tulsa",
        "url": "https://www.pumpbartulsa.com/",
        "facebook": "https://www.facebook.com/pumpbartulsa/",
        "priority": 3,
        "type": "bar",
        "description": "Gay-welcoming neighborhood bar (602 S Lewis) in a restored 1960s gas station. Theme nights and signature cocktails. Already in TRUE_GAY_BAR_VENUES + VENUE_NAME_MAP scoring; this formalizes it as a source. Feature only special/themed events.",
    },
    "tulsa_library_events": {
        "name": "Tulsa City-County Library - Events",
        "url": "https://events.tulsalibrary.org/events",
        "fallback_url": "https://www.tulsalibrary.org/lgbt-resources",
        "priority": 3,
        "type": "community",
        "description": "Tulsa City-County Library system events calendar. Hosts LGBTQ programming (Pride programs, author talks, book clubs) and maintains an LGBTQIA2S+ resources page. General calendar -- filter for LGBTQ-relevant programming.",
    },
}

# â”€â”€ Posting Schedule â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
WEEKDAY_POST_DAY = "monday"
WEEKDAY_POST_HOUR = 9  # 9am CT
WEEKEND_POST_DAY = "thursday"
WEEKEND_POST_HOUR = 17  # 5pm CT

# â”€â”€ Instagram â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
IG_HANDLE = "tulsagays"
IG_DISPLAY_NAME = "Tulsa Gays"
IG_BIO = "Your weekly LGBTQ+ event guide for Tulsa \nEvents every Mon & Thu \nHomoHotelHappyHour"

# â”€â”€ Blog â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
BLOG_URL = "https://www.tulsagays.com"
GITHUB_REPO = "tulsagays/tulsagays.github.io"

# â”€â”€ Hashtags â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# 5 brand tags (existing followers) + 5 discovery tags (non-followers browsing
# location/interest pages). Instagram now deprioritizes posts with 12+ hashtags,
# so we keep the total at 10. Rotate from this pool; always include MUST_HAVE_HASHTAGS.
HASHTAGS = [
    # Brand / community identity
    "#TulsaGays", "#TulsaLGBTQ", "#TulsaLGBTQIA",
    "#TulsaEvents", "#HomoHotelHappyHour",
    # Discovery / location â€” reach non-followers browsing these tags
    "#Tulsa", "#TulsaOklahoma", "#Oklahoma",
    "#VisitTulsa", "#OklahomaLGBTQ",
]

# These three always appear on every post, no exceptions.
MUST_HAVE_HASHTAGS = ["#TulsaGays", "#TulsaLGBTQ", "#HomoHotelHappyHour"]

# â”€â”€ Instagram handle map (source key â†’ @handle) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# When an org's events appear in the weekly post, their handle gets mentioned
# in the caption so they see it and can reshare. Add handles here as you
# confirm them â€” only include handles you've verified are active and correct.
SOURCE_IG_HANDLES = {
    # Confirmed from config.py instagram fields
    "dvl_tulsa":           "@dvltulsa",
    "hotmess_sports":      "@hotmesssportstulsa",
    "gay_kickball_tulsa":  "@hotmesssportstulsa",
    "studio_66":           "@studio.66_",
    "tulsa_house_of_drag": "@tulsahouseofdrag",
    # Add verified handles below as you confirm them:
    # "homo_hotel":        "@...",
    # "okeq":              "@okeqtulsa",
    # "twisted_arts":      "@twistedartstulsa",
    # "black_queer_tulsa": "@blackqueertulsa",
    # "freedom_oklahoma":  "@freedomoklahoma",
    # "circle_cinema":     "@circlecinemat",
    # "all_souls_special": "@allsoulsuu",
}

# â”€â”€ Self-Improvement â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
SEARCH_QUERIES = [
    "tulsa lgbtq events",
    "tulsa gay events this week",
    "tulsa queer events",
    "tulsa pride events",
    "tulsa drag show",
    "tulsa lgbtq community",
]

# â”€â”€ City-specific filters and scoring â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# These data structures are CITY-SPECIFIC. Shared code (runner.py, image_maker.py,
# gen_website_html.py, generator.py) reads from these. NEVER hardcode city values
# in shared code â€” that breaks the sync pattern. See city-growth-playbook Â§15.5.
#
# When scaffolding a new city, this section gets reset to empty/generic defaults.
# Each city populates its own values during launch (Phase 3 source discovery).
#
# Tulsa Gays values below are the reference implementation.

# Source keys (subset of SOURCES) considered always-LGBTQ.
# Used by runner.py to decide whether an event needs the LGBTQ keyword filter.
LGBTQ_SOURCES = {
    # Generic â€” work for any city if those source modules exist
    "recurring", "specific_orgs", "manual", "facebook_events",
    "aa_meetings", "community_groups", "qlist",
    "community_lgbtq",  # calendars LGBTQ+ places and groups sent us (scraper/community_sources.py); a regular venue's rows come as community_friendly and are not in here
    # City-specific (Tulsa)
    "okeq_ig",  # @oklahomansforequality, the Equality Center's own posts
    "lsg_tulsa_ig",  # @lsg_tulsa, Lesbian Social Group - Tulsa (Instagram only)
    "miss_gay_oklahoma_ig",  # @missgayoklahomaamerica, the state pageant and its preliminaries
    "okeq", "okeq_calendar", "homo_hotel", "twisted_arts",
    "council_oak", "hotmess_sports", "all_souls_special",
    "studio_66",  # @studio.66_ — LGBTQIA+ nonprofit / roving events collective
    "loud_queer_fest",  # @loudandqueeroklahoma — Loud & Queer Fest (annual-style queer music fest; IG-only, added 2026-11-02)
    "klassic",      # @upflykai — Black queer Tulsa events collective (Melanin Pride Yoga, etc.)
    "goff_center",  # @goff_fest / goff-fest.com — Bruce Goff queer cultural legacy + Pride programming
    "tulsa_eagle_ig",    # @tulsaeagle (verified active, ~1.5k followers) — Eagle events are IG-only (site DNS-dead)
    "club_majestic_ig",  # @clubmajestictulsa (verified) — Majestic specials (the Lil' Shop of Horrors class)
    "ybr_ig",            # @tulsaybr (verified active) — Yellow Brick Road (lesbian bar), IG-only events
    "dvl_ig",            # @dvltulsa — woman-owned LGBTQ+ bar (Blue Dome); site calendar is JS-only, IG carries events

    "pflag_tulsa", "pflag_ig", "black_queer_tulsa", "freedom_oklahoma",
    "tulsa_house_of_drag", "osq_and_a",  # IG feeds from the owner's listing map (2026-11-11)
    "utulsa_pride", "osu_tulsa",
    "tcc_pride",         # @tcc_pride — TCC's LGBTQ+ student org. Their events never
                         # reach calendar.tulsacc.edu (0 LGBTQ hits in all 323), so IG is the feed.
    "circles_lgbtq",  # LGBTQ social org -- trust all events
    "circle_cinema", "philbrook_museum", "tulsa_arts_district",
    "tulsa_isnt_boring",
    "slack_events_local", "slack_unite_lgbtq_plus",
    "wompa_tulsa",              # trusted community venue â€” all events relevant, no keyword filter
    "tulsa_artist_fellowship",  # Flagship space â€” screenings, lectures, radical cultural events
    "shambhala_tulsa",          # Shambhala Meditation Center â€” sound baths, meditation, workshops
    "be_love_yoga",             # Be Love Yoga Studio â€” workshops, sound baths, kirtan
    "open_eye_yoga",            # Open Eye Yoga (Brookside) â€” sound baths, special events
    "yogaquest_tulsa",          # yogaQuest â€” workshops and wellness events
    "the_sonic_ray",            # Nicholas Ray Bradford â€” sound bath meditation events
    "updog_yoga_tulsa",         # Updog Yoga (415 E 12th St) â€” workshops, sound baths
    "sana_meditation",          # Sana Meditation â€” mobile sound bath collective
    "tulsa_yoga_meditation_center",  # Tulsa Yoga Meditation Center â€” workshops, Reiki, Ayurveda
}

# Inclusive community partners (city-specific). Events from these orgs are welcome
# even when they don't contain LGBTQ keywords. Add the actual org name as a substring.
# The runner checks name + description + URL for any of these strings.
COMMUNITY_PARTNER_KEYWORDS = [
    "the sonic ray", "sonic ray", "sonicray",
    # Tulsa venues with strong queer-welcoming reputations â€”
    # any event mentioning these places bypasses strict keyword filter.
    "wompa",
    "philbrook",
    "woody guthrie",
    "gathering place",
    "greenwood cultural", "greenwood center",
    "circle cinema",
    "tulsa pac", "performing arts center",
    "expo square",
    "cain's ballroom", "cainsballroom",
    "inner circle vodka", "inner circle tulsa", "icvodkabar",  # vodka bar (410 N Main), frequent drag nights hosted by Shanel Sterling
    "guthrie green",
    "living arts",
    "vanguard tulsa",
    "flagship", "tulsa artist fellowship",
    # Art/culture venue expansion (the owner 2026-07-06: "make sure we're looking
    # at art venues and such") — queer Tulsans show up for gallery openings,
    # symphony, ballet, indie stages. Substring-matched vs name+venue+desc+url.
    "gilcrease",
    "108 contemporary",
    "lowdown tulsa",
    "mercury lounge",
    "tulsa ballet",
    "tulsa opera",
    "tulsa symphony",
    "theatre tulsa",
    "tulsa theater",
    "church studio",
    "liggett studio",
    "tac gallery",
    # Wellness / meditation / yoga venues â€” special events (sound baths,
    # workshops, kirtan, retreats) at these places are queer-welcoming.
    "shambhala", "shambhala meditation",
    "be love yoga", "beloveyoga",
    "open eye yoga", "openeyeyoga",
    "yogaquest", "yoga quest",
    "updog yoga", "updogyoga",
    "sana meditation", "sanameditation",
    "tulsa yoga meditation center",
    "tulsa peoples orchestra", "people's orchestra", "peoples orchestra",
    "the vault",
    # Tulsa Winds — queer-welcoming event-based ensemble. Venue changes monthly
    # (has played YBR, the lesbian bar), so trust the NAME wherever it surfaces
    # rather than a fixed venue/recurring entry. FB page also in PAGE_URLS.
    "tulsa winds",
    # KLASSIC (@upflykai) — Black queer events collective. Roving venues, so trust
    # the org/event names wherever they surface (IG, FB groups, aggregators).
    "klassic", "upflykai", "melanin pride", "melanin pride yoga",
    # Goff Center / Goff Fest (@goff_fest) — celebrates gay architect Bruce Goff;
    # programming includes an Annual Pride Celebration. Bash is at Spotlight Theater.
    "goff", "bruce goff", "goff fest", "goff center", "goff-fest", "spotlight theater",
    # Paws In Need Tulsa (PINT, @PINT.inc) — rescue adoption/fundraiser events.
    # Use the full org name (NOT bare "pint" — that matches beer pints / pint nights).
    "paws in need", "paws in need tulsa", "pawsinneed", "pint.inc", "pint inc",
]

# Merge in venue/org keywords discovered + promoted by the weekly source-growth
# engine (data/dynamic_sources.json). Read inline (not via scraper.*) to keep
# config import-light. A missing/corrupt file is ignored — never breaks config.
def _load_dynamic_partner_keywords():
    import json as _json
    _path = os.path.join(DATA_DIR, "dynamic_sources.json")
    if not os.path.exists(_path):
        return []
    try:
        with open(_path, "r", encoding="utf-8") as _f:
            _data = _json.load(_f)
        _kw = []
        for _e in _data.get("partner_keywords", []) or []:
            _k = (_e.get("kw") or "").strip().lower()
            if _k and _k not in COMMUNITY_PARTNER_KEYWORDS:
                _kw.append(_k)
        return _kw
    except Exception:
        return []

COMMUNITY_PARTNER_KEYWORDS = COMMUNITY_PARTNER_KEYWORDS + _load_dynamic_partner_keywords()

# City-specific blocklist additions. Combined with the generic blocklist in runner.py.
# Use lowercase substrings. Generic blocklist (sports/oil/non-LGBTQ-religious) lives in
# shared code as _GENERIC_NON_LGBTQ_BLOCKLIST.
NON_LGBTQ_BLOCKLIST_CITY = [
    "oral roberts university", "oru football", "oru basketball", "oru baseball",
    "golden eagles football", "golden eagles basketball",
    "tu football", "osu football", "ou football", "sooners football",
    "spe tulsa",
    # Oklahoma City org that repeatedly scrapes into the Tulsa feed (W38: both a
    # "Corn Hole" and "Kickball" open-play event, venue confirmed OKC — Wheeler
    # Park/Eggeling Stadium is in Oklahoma City, not Tulsa).
    "hotmess sports okc",
    # A national site posts this same Eventbrite page twice a week in every state. Its own text: "not to sign up for an
    # individual date", and a table is booked only if enough people join (it topped the 2026-12-25 weekend post).
    "gather for good:", "foodies + new friends",
]

# Address fragment â†’ display business name. Used by clean_venue() in image_maker.py
# and gen_website_html.py to display business names instead of raw street addresses.
VENUE_NAME_MAP = {
    '302 south frankfort': 'DVL Club & Lounge',
    '302 s. frankfort':    'DVL Club & Lounge',
    '302 s frankfort':     'DVL Club & Lounge',
    '1338 e 3rd':          'Tulsa Eagle',
    '1330 e 3rd':          'Tulsa Eagle',
    '602 south lewis':     'Pump Bar',
    '602 s. lewis':        'Pump Bar',
    '602 s lewis':         'Pump Bar',
    '6808 s. memorial':    'Loony Bin Comedy Club',
    '6808 s memorial':     'Loony Bin Comedy Club',
    '1124 s. lewis':       'WEL Bar',
    '1301 s. boston':      'Boston Ave UMC',
    '2224 w 51st':         'Zarrow Library',
}

# True gay bar venues â€” events at these always score 5 in flamingo scoring.
# Use lowercase substrings (matched against venue field, after clean_venue).
TRUE_GAY_BAR_VENUES = {
    'club majestic', 'tulsa eagle', 'yellow brick', 'majestic tulsa',
    '1330 e 3rd', '1338 e 3rd',
    # NOTE: 'the vanguard' removed 2026-07-20 — it is a general all-ages
    # live-music venue (222 N Main, metal/punk/indie), NOT a gay bar. Listing it
    # here rated every Vanguard show 5🦩 and floated a metalcore concert into the
    # featured slots. A genuinely queer show there still scores via its name.
    'pump bar', '602 south lewis', '602 s. lewis', '602 s lewis',
}

# Queer-friendly venues (not exclusively gay) â€” events here default to 4 unless
# higher tier matches first.
QUEER_FRIENDLY_VENUES = {
    'dvl', '302 south frankfort', '302 s. frankfort', '302 s frankfort', 'elote',
}

# Venue name/address fragments where ANY event counts as LGBTQ even with a neutral
# title (e.g. "Monday Movie Night" at the Eagle). City-specific: this is the single
# source of truth the shared slide/EOTW code reads (eotw_selector._is_lgbtq_strict),
# so a new city stays portable by populating its own here. Includes gay bars, queer-
# friendly venues, AND the city's LGBTQ org/community center. (2026-06-15)
GAY_VENUE_SIGNATURES = (
    "1338 e 3rd", "tulsa eagle", "club majestic", "124 n boston",
    "302 s frankfort", "302 south frankfort", "302 s. frankfort", "dvl",
    "dennis r. neill", "dennis r neill", "equality center", "oklahomans for equality",
    # Yellow Brick Road — Tulsa's only lesbian bar, INCLUSIVE (everyone welcome).
    # the owner 2026-06-21: find + feature more YBR events; gay guys underuse it but
    # shouldn't. Any event here counts as LGBTQ even with a neutral title.
    "yellow brick", "ybr", "2630 e 15th",
)

# Source keys that are LGBTQ-community-organized. Events from these sources matching
# COMMUNITY_KW score 3 minimum. Subset of LGBTQ_SOURCES.
LGBTQ_COMMUNITY_SOURCES = {"homo_hotel", "okeq", "recurring", "manual"}

# Signature event configuration (the "HHHH" slot). City-specific.
# If a city has no signature event yet, set "name_keywords": [] â€” EOTW logic will
# skip directly to anchor cultural event or generic priority.
SIGNATURE_EVENT = {
    "name": "Homo Hotel Happy Hour",
    "name_keywords": ["homo hotel", "hhhh"],
    "source_key": "homo_hotel",
    "schedule": "1st Friday monthly, 7pm",
    "is_priority_one": True,
}

# Anchor cultural event (the "Council Oak Men's Chorale" slot). City-specific.
# If none, set "name_keywords": [].
ANCHOR_CULTURAL_EVENT = {
    "name": "Council Oak Men's Chorale",
    "name_keywords": ["council oak", "comc"],
    "source_key": "council_oak_chorus",
    "is_priority_two": True,
}

# Affirming venue keywords that score 3 (non-bar non-arts but reliably welcoming).
# E.g. specific UU congregations.
AFFIRMING_VENUE_KEYWORDS_CITY = ["all souls"]

# City-specific keywords added to the FIVE-flamingo (super gay) keyword list.
# Generic queer terms (drag, pride, queer night, etc.) live in shared code.
# Add city-specific org names, signature events, etc.
FIVE_FL_KEYWORDS_CITY = [
    "homo hotel", "hhhh", "twisted arts",
    "osu tulsa queer", "pflag tulsa",
    "lambda bowling", "lambda unity",
    "gabbin with gabbi", "pride nation entertainment",
    "brad lee", "lesbian attachment",
    # Bears and friends monthly dinner (2026-12-11 review: it rated 2, "no queer angle").
    "green country bears",
    # "a social organization for mature minded gay and bisexual men" (tulsaareaprimetimers.com); rated 4 (round 5)
    "prime timers",
]

# City-specific keywords added to the FOUR-flamingo (very queer) keyword list.
FOUR_FL_KEYWORDS_CITY = [
    "equality center", "okeq", "pflag", "sonic ray", "council oak", "hrc",
    "queer collective", "queer crafters",
    # The Imperial Court of All Oklahoma, the state's LGBTQ+ charity court; its Facebook events carry it as the
    # host ("Shared by The Imperial Court All Oklahoma, Inc.") and no venue (2026-12-11).
    "imperial court",
]


# â”€â”€ Helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def ensure_dirs():
    """Create data directories if they don't exist."""
    for d in [DATA_DIR, EVENTS_DIR]:
        os.makedirs(d, exist_ok=True)

def current_week_key():
    """Get a key for the current week like '2026-W13'."""
    now = datetime.now()
    y, w, _ = now.isocalendar()  # the week's own year: Jan 1 to 3, 2027 are still 2026-W53
    return f"{y}-W{w:02d}"
