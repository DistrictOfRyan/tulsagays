"""Generate day-sections HTML for docs/index.html from this week's events JSON."""
import json, sys, re, os
from datetime import datetime, timedelta
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import config

# ── Day-header FOMO copy ──────────────────────────────────────────────────
# The seven best lines in the project were written for the social graphics and
# never reached the website: content/image_maker.py:96 DAY_FOOTER_TAGLINES, e.g.
# "Everyone you know is out tonight. You know that, right?" (Friday). Searched
# every file under docs/ on 2026-09-08: zero of the seven appeared anywhere, and
# the seven day headers were bare weekday nouns (<h2>Monday</h2>) with no
# page-level narrative at all.
#
# Read from image_maker so the copy lives in ONE place and cannot drift between
# the graphics and the site. Keyed by day name, so the same day always renders
# the same line: the page is stable between runs and diffs stay clean.
try:
    from content.image_maker import DAY_FOOTER_TAGLINES as _DAY_FOMO
except Exception as _e_fomo:          # never let a graphics dep break the site build
    print(f"[warn] day-header FOMO copy unavailable ({_e_fomo}); "
          f"day headers will render without a tagline")
    _DAY_FOMO = {}

wk = config.current_week_key()
with open(f'data/events/{wk}_all.json', encoding='utf-8') as f:
    raw = json.load(f)

events = raw if isinstance(raw, list) else raw.get('events', [])
# Every row the week file holds, before any filter: the deck carry-forward below checks
# against it, so a row the truth pass hid on purpose (hide_from_site) never comes back.
_all_rows_raw = list(events)

# Every link a row can show is checked once a day (tools/link_check.py): tools/site_list.best_link then never picks a
# link its own site answers 404 or 410 to while the row has another (round 6: a pick card linked a 404).
# TG_LINK_CHECK=0 skips the network and uses the answers already saved in data/link_status.json.
try:
    import tools.link_check as _lc
    import tools.site_list as _sl_lc
    _lc_status = _lc.check([_u for _e in events if isinstance(_e, dict) for _u in _lc.row_links(_e)])
    _sl_lc.link_status(_lc.STATUS_PATH)
    print(f"[link_check] {sum(1 for _v in _lc_status.values() if _v.get('status') in (404, 410))} dead link(s) on file")
except Exception as _lc_err:
    print(f"[link_check] skipped: {_lc_err}")

# Scraper artifacts and non-events — filter these out before display
_GARBAGE_NAMES = {
    '(map)', 'stay connected!', 'our partners', 'event application',
    'event calendar', 'bruce goff event center',
    # Facebook events-hub nav header (W40: listed Monday "at Las Vegas").
    'discover events', 'find events', 'explore events', 'browse events',
}
def _is_garbage(ev):
    # A row a truth check CONFIRMED wrong (last year's event, another city's
    # chapter) is hidden from the site outright, not merely barred from the
    # slides. W38 (2026-09-15) listed a 2025 "Escandalo" on tulsagays.com
    # because fb_event_truth only set never_feature and this page lists
    # never_feature rows on purpose (services, support groups).
    if ev.get('hide_from_site') is True:
        return True
    # the row's own event page says it was cancelled (tools/link_check.py, round 7: a canceled Meetup outing)
    try:
        import tools.site_list as _sl_pc
        if _sl_pc.page_cancelled(ev):
            print(f"[link_check] dropped {ev.get('name', '')[:50]}: its own page says the event was canceled")
            return True
    except Exception:
        pass
    name = (ev.get('name') or '').strip()
    if not name or len(name) < 4:
        return True
    if name.lower() in _GARBAGE_NAMES:
        return True
    return False
events = [e for e in events if not _is_garbage(e)]

# Relative-date leakage: Eventbrite / Google Events cards put "in 5 days",
# "Tomorrow" etc. where the venue should be, and it shipped to the live site as
# the venue on 85 event cards AND into the schema.org location name (2026-07-31).
# Pattern, not exact-match, because the number varies day to day.
_VENUE_JUNK_RE = re.compile(
    r'^(in\s+(a|an|\d+)\s+(day|days|hour|hours|week|weeks|month|months)'
    r'|today|tonight|tomorrow|yesterday|this\s+\w+|next\s+\w+)$', re.I)

# Voice rule #1 at the DATA level: strip em/en dashes from every event field once,
# up front, so no downstream path (cards via esc(), schema.org JSON-LD via
# json.dumps, share pages, og/meta descriptions) can ship a dash to the website.
try:
    from content.generator import strip_em_dashes as _sed_field
    for _e in events:
        for _f in ('name', 'description', 'website_description', 'time', 'venue'):
            if _e.get(_f):
                _e[_f] = _sed_field(_e[_f])
except Exception:
    pass

# DATA-level scrub of scraper artifacts, using the ONE shared implementation
# (content/textclean.py) so the website, the slides and the weekend carousel
# cannot drift apart again. Done once, up front, so no downstream path (cards,
# schema.org JSON-LD, share pages, og/meta tags) can emit an artifact.
from content.textclean import clean_time as _tc_time, show_times as _tc_shows, scrub_copy as _tc_copy, \
    is_junk_venue as _tc_junk_venue, doors_time as _tc_doors
for _e in events:
    if _e.get('time'):
        if _tc_doors(_e['time']):  # the show is the start; the doors time goes on its tag, as in 4e
            _e['time_doors'] = _tc_doors(_e['time'])
        if _tc_shows(_e['time']) and not _e.get('shows'):   # "2:00 PM & 7:30 PM": one row, both shows named on it
            _e['shows'] = _tc_shows(_e['time'])
        _e['time'] = (_tc_shows(_e['time']) or [_tc_time(_e['time'])])[0]
    if _e.get('venue') and _tc_junk_venue(_e['venue']):
        # "Shared by The Imperial Court All Oklahoma, Inc." is not a venue, but it names who is
        # behind the event; keep that as the host so the score can read it (2026-12-11)
        _hm = re.match(r'(?i)^\s*(?:shared|posted|reposted|event)\s+by\s+(.+)$', _e['venue'])
        if _hm and not _e.get('_host'):
            _e['_host'] = _hm.group(1).strip()
        _e['venue'] = ''
    for _f in ('description', 'website_description'):
        if _e.get(_f):
            _e[_f] = _tc_copy(_e[_f])

# A Facebook event that posted no venue says nothing about where it is, so it read as a Tulsa night. Facebook's own
# card names the city: the row takes it, and the out-of-town rule below routes it to the "Elsewhere in Oklahoma" note
# (round 7: ICAO's "The King's Gambit" is at Ledo Lounge in Oklahoma City and was a Saturday pick). A card in another
# state or country means the row is not an event in this region at all. TG_FB_CARD=0 reads the cache only.
try:
    from tools.fb_event_truth import card_city as _fb_card_city, FB_EVENT_RE as _FB_RE
    _metro_l = {c.lower() for c in getattr(config, 'METRO_CITIES', [])}
    for _e in events:
        _fb_u = next((u for u in [_e.get('url') or ''] + list(_e.get('source_urls') or []) if _FB_RE.search(u or '')), '')
        if not _fb_u or (_e.get('venue') or '').strip() or (_e.get('city') or '').strip():
            continue
        _og = _fb_card_city(_fb_u)
        _cty = (_og.get('city') or '').strip()
        if not _cty:
            continue
        _st = _og.get('state') or ''
        _abroad = bool(_og.get('country')) and not re.search(r'estados unidos|united states', _og['country'], re.I)
        if _abroad or (_st and _st != 'OK'):
            _e['hide_from_site'] = True
            _e['_truth_verdict'] = f"foreign_city: Facebook places this in {_cty}{', ' + _st if _st else ''}"
            print(f"[fb-card] hid {_e.get('name', '')[:40]}: Facebook places it in {_cty} {_st}")
            continue
        _e['city'] = f"{_cty}, OK" if _cty.lower() not in _metro_l else _cty
        print(f"[fb-card] {_e.get('name', '')[:40]}: no venue posted, Facebook's card says {_cty}")
    events = [e for e in events if e.get('hide_from_site') is not True]
except Exception as _fb_err:
    print(f"[fb-card] skipped: {_fb_err}")

# Show ALL events on the website — gay score distinguishes LGBTQ events from general ones.
# All city-specific data (venues, source keys, anchor keywords) reads from config.py.
# Generic universal patterns stay here in shared code. See city-growth-playbook §15.5.

_TRUSTED_SOURCES = (
    {"recurring", "manual", "extended_calendars",
     "community_groups", "facebook_events", "meetup"}
    | getattr(config, "LGBTQ_COMMUNITY_SOURCES", set())
)

# Generic FIVE-flamingo keywords — universal across cities.
_FIVE_FL_GENERIC = [
    'drag show', 'drag bingo', 'drag brunch', 'drag queen', 'drag king', 'drag race',
    'drag sing', 'drag along', 'drag perform', 'drag night',
    'pride show', 'pride party', 'pride dance', 'pride night', 'queer night',
    'gay night', 'lgbtq+ night', 'rainbow night',
    'queer cabaret', 'dragnificent',
    'queer support group', 'lgbtq support group', 'gender outreach support',
    'queer women', 'sapphic social', 'queer social', 'trans support group',
    'queer support', 'pflag',
    # 'bar crawl' and 'pub crawl' left this list 2026-12-11: the W50 "Tulsa Ugly
    # Sweater Bar Crawl" is a mainstream PubCrawls.com crawl and rated Super gay. A crawl
    # of queer bars still scores 5 by its venue, and a 'pride crawl' by its name.
    'pride crawl',
]
_FIVE_FL = _FIVE_FL_GENERIC + getattr(config, "FIVE_FL_KEYWORDS_CITY", [])

# True gay bars — any event here automatically scores 5. City-specific via config.
_GAY_BAR_VENUES = getattr(config, "TRUE_GAY_BAR_VENUES", set())

# Queer-friendly venues — score 4. City-specific via config.
_FOUR_VENUES = getattr(config, "QUEER_FRIENDLY_VENUES", set())

# Generic FOUR-flamingo keywords. City-specific anchors via config.
_FOUR_FL_GENERIC = [
    'lgbtq', 'lgbt', 'queer', 'lesbian', 'bisexual', 'sapphic',
    'transgender', 'nonbinary', 'non-binary', 'gender outreach',
    'rainbow pride', 'pride month',
    'gay bar', 'gay club',
    'support group', 'trans support',
    'musical', 'the musical', 'pride', 'opera', 'broadway',
]
_FOUR_FL = _FOUR_FL_GENERIC + getattr(config, "FOUR_FL_KEYWORDS_CITY", [])

_LGBTQ_COMMUNITY_SOURCES = getattr(config, "LGBTQ_COMMUNITY_SOURCES", set())
_COMMUNITY_KW = [
    'support', 'group', 'meeting', 'collective', 'social', 'community',
    'bowling', 'yoga', 'meditation', 'sound bath', 'seniors', 'testing', 'coffee',
]
# Generic THREE-flamingo (performing arts) + city-specific affirming venues
_THREE_FL_GENERIC = [
    'first friday art crawl', 'art crawl',
    'ballet', 'symphony', 'orchestra', 'choir', 'chorale', 'choral',
    'performing arts', 'theatre', 'theater', 'cabaret',
    'live performance', 'stage production', 'dance performance',
    'recital', 'repertory', 'philharmonic',
]
_THREE_FL = _THREE_FL_GENERIC + getattr(config, "AFFIRMING_VENUE_KEYWORDS_CITY", [])
# Concert halls whose names say "theater" (round 5: Postmodern Jukebox and Emo Orchestra at Tulsa Theater scored 3,
# "the stage", off the hall's name). At a concert the venue's name never makes it stage, and neither does a band
# calling itself an orchestra; the classical words in the event's own name still do.
_CONCERT_HALLS = tuple(getattr(config, "CONCERT_HALLS", ("tulsa theater", "cain's ballroom", "cains ballroom",
                                                         "the vanguard", "mercury lounge", "hard rock", "bok center",
                                                         "the cove", "belafonte", "lowdown")))
_CLASSICAL = ('ballet', 'symphony', 'choir', 'chorale', 'choral', 'recital', 'philharmonic', 'opera', 'cabaret')


def _is_concert(ev) -> bool:
    if any(isinstance(p, dict) and p.get('@type') == 'MusicGroup' for p in (ev.get('performer') or [])):
        return True
    return any(h in (ev.get('venue') or '').lower() for h in _CONCERT_HALLS)


_TWO_FL = [
    'art', 'music', 'concert', 'gallery', 'theater', 'theatre', 'comedy',
    'poetry', 'film', 'cinema', 'festival', 'cabaret', 'dance', 'live music',
    'cultural', 'brunch', 'karaoke', 'trivia', 'open mic', 'rooftop',
    'bingo', 'scavenger', 'sketch', 'craft', 'workshop', 'coffee',
]

# Substring keyword matching lies on these: an automotive "drag race" is not a
# drag show, "Sesame Street: The Musical" is not queer theatre, and car-stereo /
# gymnastics comps kept rendering 5 flamingos ("Super gay") on W28. Any hit here
# floors the score BEFORE keyword scoring runs (the owner 2026-07-06).
_NOT_GAY_GUARD = [
    'drag racing', 'drag races', 'drag strip', 'dragway', 'raceway', 'nhra',
    'street outlaws', 'motocross', 'monster truck', 'car show', 'car meet',
    'cars & coffee', 'cars and coffee', 'car stereo', 'car audio', 'stereo comp',
    'sesame street', 'paw patrol', 'disney on ice', 'bluey', 'princess party',
    'gymnastics', 'cheer competition', 'cheerleading', 'wrestling',
    'rock mineral society', 'gun show', 'home & garden show',
    # a farm and equipment show and a college wrestling meet (W50 had both at 2, with nothing at 1 all week)
    'farm show', 'livestock show', 'rodeo', 'bull riding', 'national duals', 'duals invitational',
]

_PRIDE_NEEDS_SECOND = ('expo square', 'exposquare', 'bok center', 'central park hall', 'sagenet center')
_QUEER_SUPPORT_RE = re.compile(
    r'\b(lgbt\w*|queer|trans\w*|gender|non-?binary|bisexual|gay|lesbian)\b[^|]{0,40}\bsupport\s+(group|meeting|circle)\b'
    r'|\bsupport\s+(group|meeting|circle)\b[^|]{0,30}\b(lgbt\w*|queer|trans\w*|gender|non-?binary)\b')


def _flamingo_score(ev) -> int:
    name   = ev.get('name', '').lower()
    venue  = ev.get('venue', '').lower()   # raw, before address cleaning
    source = ev.get('source', '')
    try:
        from eotw_selector import strip_non_lgbtq_pride as _strip_pride
        name = _strip_pride(name)   # "Tulsa Pagan Pride Day" is not Pride (W40)
    except Exception:
        pass
    # A "Pride" at a livestock arena or a sports venue needs a second LGBTQ+ signal: W50's
    # "10th Annual Pride Invitational" at Expo Square (Central Park Hall, 8 AM) read as
    # Very LGBTQIA+ on three days and took a Sunday slide.
    if 'pride' in name and any(v in venue for v in _PRIDE_NEEDS_SECOND) \
            and not re.search(r'\b(lgbt\w*|queer|gay|lesbian|trans\w*|drag)\b', name):
        name = name.replace('pride', ' ')
    # who is behind it ("Shared by ..." on a Facebook event): read for keywords, never as a venue
    host = (ev.get('_host') or '').lower()
    from content.textclean import place_words as _place_words
    content = f"{name} {_place_words(venue)} {host}".strip()   # never the street it stands on

    if any(kw in content for kw in _NOT_GAY_GUARD):
        return 1
    # An LGBTQ+, trans, gender or nonbinary support group is Super gay; any other support
    # group stays at 4 below. The key said "support groups" under both (2026-12-11 review).
    if _QUEER_SUPPORT_RE.search(content):
        return 5
    if any(kw in content for kw in _FIVE_FL):
        return 5
    if any(bar in venue for bar in _GAY_BAR_VENUES):
        return 5
    if any(kw in content for kw in _FOUR_FL):
        return 4
    if any(v in venue for v in _FOUR_VENUES):
        return 4
    # Events from LGBTQ-community-organizing sources (signature event, equality center, etc.)
    if source in _LGBTQ_COMMUNITY_SOURCES:
        return 4
    _community_subset = {s for s in _LGBTQ_COMMUNITY_SOURCES if s in ("recurring", "manual")}
    if source in _community_subset and any(kw in content for kw in _COMMUNITY_KW):
        return 3
    if _is_concert(ev):
        if any(kw in f"{name} {host}" for kw in _CLASSICAL):
            return 3
    elif any(kw in content for kw in _THREE_FL):
        return 3
    if any(kw in content for kw in _TWO_FL):
        return 2
    return 2  # 1 flamingo is reserved for truly exclusionary/corporate-only events

_FL_LABELS = ['', 'Mostly straight', 'Gay-friendly', 'LGBTQ-friendly', 'Very LGBTQIA+', 'Super gay']

def _flamingo_html(score: int) -> str:
    filled = '🦩' * score
    empty  = '<span style="opacity:0.18">🦩</span>' * (5 - score)
    label  = _FL_LABELS[score]
    return (f'<span class="flamingo-score">{filled}{empty}</span>'
            f'<span class="flamingo-label">{label}</span>')

# A calendar's own date-and-time header ("December 10, 2026 | 6:30 pm - 8:30 pm", OKEQ) is kept before the copy pass
# replaces the description, so a note can print the time the source gives (round 8: the MAST note said OKEQ's
# calendar gives the time and printed none, because the header had been rewritten away)
from tools.site_list import _CAL_HEAD as _CAL_HEAD_RX
for _e in events:
    _ch = _CAL_HEAD_RX.match(str(_e.get('description') or ''))
    if _ch and not _e.get('calendar_head'):
        _e['calendar_head'] = _ch.group(0).strip()
# Enrich events with sassy descriptions before rendering
try:
    from content.generator import _rule_based_enrich_all
    events = _rule_based_enrich_all(events)
except Exception as _e:
    print(f"[warn] description enrichment skipped: {_e}")

# Hard de-dup on the EXACT field the cards render (website_description or
# description fallback). Rule-based templates give same-category events identical
# copy (2026-06-08: 21 cards shared one line). This guarantees no two cards show
# the same blurb. Operates on the rendered field so it can't be bypassed.
try:
    import os as _os2, sys as _sys2
    _sys2.path.insert(0, _os2.path.dirname(_os2.path.dirname(_os2.path.abspath(__file__))))
    from tools.dedupe_descriptions import _unique_desc as _uq, _norm as _nm
    _seen2, _fixed2 = {}, 0
    for _ev in events:
        _fld = 'website_description' if (_ev.get('website_description') or '').strip() else 'description'
        _key2 = _nm(_ev.get(_fld))
        if not _key2 or len(_key2) < 25:
            continue
        if _key2 in _seen2:
            for _s in range(1, 50):
                _cand2 = _uq(_ev, f'web{_s}', long=(_fld == 'website_description'))
                if _nm(_cand2) not in _seen2:
                    _ev[_fld] = _cand2
                    _seen2[_nm(_cand2)] = 1
                    _fixed2 += 1
                    break
        else:
            _seen2[_key2] = 1
    print(f"[dedupe] website cards: {_fixed2} duplicate blurbs rewritten unique")
except Exception as _e:
    print(f"[warn] website dedupe skipped: {_e}")

today = datetime.now().date()
week_monday = today - timedelta(days=today.weekday())
week_sunday = week_monday + timedelta(days=6)

DAYS = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']
day_dates = {d: week_monday + timedelta(i) for i, d in enumerate(DAYS)}

# Reorder so today is first; past days move to the bottom
today_name = today.strftime('%A')
today_idx = DAYS.index(today_name) if today_name in DAYS else 0
DAYS_ORDERED = DAYS[today_idx:] + DAYS[:today_idx]  # today+future, then past
DAYS_PAST = set(DAYS[:today_idx])  # days already gone this week
day_css = {
    'Monday': '--day-mon', 'Tuesday': '--day-tue', 'Wednesday': '--day-wed',
    'Thursday': '--day-thu', 'Friday': '--day-fri', 'Saturday': '--day-sat',
    'Sunday': '--day-sun',
}

def _is_homo_hotel(e):
    """Match the city's signature event (config.SIGNATURE_EVENT)."""
    sig = getattr(config, "SIGNATURE_EVENT", None) or {}
    if not sig:
        return False
    src_key = sig.get("source_key", "")
    if src_key and (e.get('source') or '').lower() == src_key.lower():
        return True
    combined = ((e.get('name') or '') + ' ' + (e.get('source') or '')).lower()
    return any(kw.lower() in combined for kw in sig.get("name_keywords", []))

def _is_council_oak(e):
    """Match the city's anchor cultural event (config.ANCHOR_CULTURAL_EVENT)."""
    anchor = getattr(config, "ANCHOR_CULTURAL_EVENT", None) or {}
    if not anchor:
        return False
    src_key = anchor.get("source_key", "")
    if src_key and (e.get('source') or '').lower() == src_key.lower():
        return True
    combined = ((e.get('name') or '') + ' ' + (e.get('source') or '')).lower()
    return any(kw.lower() in combined for kw in anchor.get("name_keywords", []))

def _is_recurring(e):
    name = (e.get('name') or '').lower()
    # Generic recurring keywords + city-specific community partner keywords
    _generic_kw = ['bowling', 'aa meeting', 'alcoholics', 'support group', 'yoga', 'meditation',
                   'sound bath', 'sound sanctuary', 'sound meditation']
    _city_partner_kw = [k.lower() for k in getattr(config, "COMMUNITY_PARTNER_KEYWORDS", [])]
    kw = _generic_kw + _city_partner_kw
    return any(k in name for k in kw)

# 2026-12-22: venue name glued to its street address. The Tulsa Arts District
# scraper read two <span>s (venue title, venue address) with get_text(strip=True),
# which joins them with no separator: "Saturn Room209 N Boulder, Tulsa, OK".
# W52 shipped 4 such venues on cards and in Event schema, with the Place name
# carrying the address and no streetAddress. The scraper is fixed; this repairs
# rows already scraped. Only splits a lowercase letter or ')' directly followed
# by a 2-5 digit house number, a space and a word, so "Studio 54" is untouched.
_GLUED_VENUE = re.compile(r'^(.*?[a-z\)])(\d{2,5} [A-Za-z].*)$')
def _unglue_venue(ev):
    _v = ev.get('venue') or ''
    _m = _GLUED_VENUE.match(_v.split(',')[0])
    if _m:
        ev['venue'] = _m.group(1).strip() + ', ' + _m.group(2).strip() + _v[len(_v.split(',')[0]):]
    return ev

# Group events by day (only this week)
events_by_day = defaultdict(list)
for ev in events:
    _unglue_venue(ev)
    d = ev.get('date', '')
    if not d:
        continue
    try:
        dt = datetime.strptime(d, '%Y-%m-%d')
        ev_date = dt.date()
        if not (week_monday <= ev_date <= week_sunday):
            continue
        events_by_day[dt.strftime('%A')].append(ev)
    except Exception:
        pass

def _extract_start_time(t):
    """Return the START time token of a time string as 'H:MM AM/PM' (or None).

    Critical: in ranges like '9:00 - 10:30 AM' or '6 - 10 PM' the AM/PM only
    appears on the END time. The old regex required the meridiem to be attached
    to the match, so it grabbed the END time and the website displayed events
    at their end time (W24: a 6-10 PM convention showed as 10 PM, a 9-10:30 AM
    workshop as 10:30 AM). Here the FIRST numeric token wins and inherits the
    first AM/PM that appears after it in the string.
    """
    if not t:
        return None
    import unicodedata
    t = ''.join(' ' if unicodedata.category(c) == 'Zs' else c for c in t.strip().upper())
    t = re.sub('[‐‑‒–—―−]', '-', t)
    m = re.search(r'(\d{1,2}(?::\d{2})?)\s*(AM|PM)?', t)
    if not m:
        return None
    num, mer = m.group(1), m.group(2)
    if not mer:
        m2 = re.search(r'(?<![A-Z])(AM|PM)(?![A-Z])', t[m.end():])
        mer = m2.group(1) if m2 else None
    return (num + ' ' + mer) if mer else num


def _parse_minutes(t):
    """Convert time string to minutes since midnight. Extracts START time from ranges."""
    if not t:
        return 9999
    tok = _extract_start_time(t)
    if not tok:
        return 9998
    for fmt in ['%I:%M %p', '%H:%M', '%I %p']:
        try:
            dt = datetime.strptime(tok, fmt)
            return dt.hour * 60 + dt.minute
        except Exception:
            pass
    return 9998


def time_sort_key(e):
    t = (e.get('time') or '').strip()
    return _parse_minutes(t)

_DOMAIN_LABELS = {
    'eventbrite.com': 'Eventbrite',
    'facebook.com': 'Facebook',
    'fb.com': 'Facebook',
    'meetup.com': 'Meetup',
    'ticketmaster.com': 'Ticketmaster',
    'axs.com': 'AXS',
    'instagram.com': 'Instagram',
    'tickets.com': 'Tickets',
}

def _url_label(url: str) -> str:
    """Return a short display label for a URL based on its hostname."""
    try:
        from urllib.parse import urlparse
        host = urlparse(url).hostname or ''
        host = host.lower().lstrip('www.')
        if host in _DOMAIN_LABELS:
            return _DOMAIN_LABELS[host]
        # Capitalize first segment before the first dot
        return host.split('.')[0].capitalize() if host else 'Link'
    except Exception:
        return 'Link'

_VENUE_JUNK = ('shared by ', 'posted by ', 'reposted by ', 'event by ')
# Scraper button-text / truncation artifacts that are NOT venues (W28 slides
# showed "@ Obtener entradas" and "@ mar"). Exact-match, lowercased.
_VENUE_JUNK_EXACT = {
    'obtener entradas', 'entradas', 'detalles', 'informacion', 'información',
    'mas informacion', 'más información', 'get tickets', 'buy tickets',
    'tickets', 'tickets & info', 'more info', 'more information', 'mar',
    'tba', 'tbd', 'online', 'virtual',
}
# Address fragment → display name. City-specific via config.VENUE_NAME_MAP with safe
# empty fallback for new-city scaffolds (until VENUE_FACTS / Phase 3 source discovery
# populate it).
_VENUE_NAME_MAP = getattr(config, "VENUE_NAME_MAP", {})

def _clean_venue(raw: str) -> str:
    """Return a display-ready venue name, stripping scraper artifacts and raw addresses."""
    v = (raw or '').strip()
    if not v:
        return ''
    low = v.lower()
    if any(low.startswith(j) for j in _VENUE_JUNK):
        return ''
    if low.rstrip('.!') in _VENUE_JUNK_EXACT:
        return ''
    if _VENUE_JUNK_RE.match(low.rstrip('.!')):
        return ''
    # Map known address fragments to business names
    for addr, name in _VENUE_NAME_MAP.items():
        if addr in low:
            return name
    # "Business Name, Street Address, City, State" → keep only the business name
    parts = [p.strip() for p in v.split(',')]
    if len(parts) >= 2 and parts[0] and not parts[0][0].isdigit():
        return parts[0]
    # Pure street address — show just the street segment (without city/state)
    if parts[0] and parts[0][0].isdigit():
        return parts[0]
    return v


def _extract_address(raw: str) -> str:
    """Extract a street address from a raw location string for a separate display line.

    Examples:
      "Tulsa Eagle, 1338 E 3rd St, Tulsa, OK"  → "1338 E 3rd St"
      "1338 E 3rd St, Tulsa, OK"               → "1338 E 3rd St"
      "Tulsa Eagle"                             → ""
    """
    v = (raw or '').strip()
    if not v:
        return ''
    parts = [p.strip() for p in v.split(',')]
    # "Venue Name, Street, City, State" — pick the street segment (part[1] if it starts with a digit)
    if len(parts) >= 2 and parts[0] and not parts[0][0].isdigit():
        if parts[1] and parts[1][0].isdigit():
            return parts[1]
        return ''
    # "123 Street, City, State" — pick just the street
    if parts[0] and parts[0][0].isdigit():
        return parts[0]
    return ''


def _dedup_events(evs):
    """Collapse events with similar names on the same day. Keeps highest-priority source.
    Uses substring matching so 'Cindy Kaza' dedupes with 'Cindy Kaza @ The Loony Bin...'
    and 'Homo Hotel' dedupes with '4H: Homo Hotel Happy Hour, May @ DoubleTree'.
    """
    _src_prio = {'homo_hotel': 0, 'okeq': 1, 'recurring': 2, 'manual': 3}
    norms = []   # parallel list of normalized names for each event in result
    result = []

    def _norm(name):
        return re.sub(r'[^a-z0-9]', '', name.lower())

    def _is_dup(n1, n2):
        if not n1 or not n2:
            return False
        short, long = (n1, n2) if len(n1) <= len(n2) else (n2, n1)
        if len(short) < 7:
            return n1 == n2
        return short in long

    def _start(e):
        m = _parse_minutes(e.get('time') or '')
        return None if m is None or m >= 9000 else m

    def _apart(a, b):
        # two shows of one play on one day (Rose Rock: Sat 2:00 PM and 7:00 PM) are two cards
        sa, sb = _start(a), _start(b)
        return sa is not None and sb is not None and abs(sa - sb) > 60

    for ev in evs:
        n = _norm(ev.get('name', ''))
        dup_idx = next((i for i, en in enumerate(norms) if _is_dup(n, en) and not _apart(ev, result[i])), None)
        if dup_idx is None:
            norms.append(n)
            result.append(ev)
        else:
            existing = result[dup_idx]
            ex_p = _src_prio.get(existing.get('source', ''), 99)
            nw_p = _src_prio.get(ev.get('source', ''), 99)
            if nw_p < ex_p:
                result[dup_idx] = ev
                norms[dup_idx] = n
    return result

# ── The list and the deck are one set; the count counts events (2026-12-11) ──
# tools/site_list.py holds the rules and tests/test_pipeline.py pins them with W50 rows.
from tools import site_list as _sl

# 1. Deck rows the week file lost. The Wednesday re-scrape rewrote W50's file while
#    Instagram was dark, and three of the deck's featured nights (Club Majestic's Bad
#    Boys On The Block and Shake It Up Saturday, the Queer Affinity Book Club) fell off
#    the homepage list while the same page showed them in its slides.
try:
    _man = json.load(open(os.path.join('data', 'posts', wk, 'slide_manifest.json'), encoding='utf-8'))
    if _man.get('carry_rows') is not None:
        # a deck redrawn from the page (tools/week_deck.py) keeps the original deck's rows here, so this pass
        # still restores what the first deck showed and the week file lost
        _deck = list(_man.get('carry_rows') or [])
    else:
        _deck = list(_man.get('all_shown') or [])
        for _rows in (_man.get('featured_by_day') or {}).values():
            _deck.extend(_rows)
except Exception:
    _deck = []
# a carried row's copy passes the same source check as any other (round 8: the first deck's book club copy said
# "reading is strictly optional", which no source says)
_deck = [dict(_r, **{_f: _sl.supported_copy(_r, _r[_f]) for _f in ('description', 'website_description', 'slide_description') if _r.get(_f)})
         if isinstance(_r, dict) else _r for _r in _deck]
_carried = _sl.carry_forward_deck([], _all_rows_raw, _deck, week_monday, week_sunday,
                                  _clean_venue, _parse_minutes)
# the carried rows' links get the same daily check as the week file's: the check above ran before they existed, so
# Cain's 410 pages for Modest Mouse and Robert Earl Keen (both carried from the deck) were never asked (round 7)
try:
    _lc.check([_u for _e in _carried for _u in _lc.row_links(_e)])
    _sl.link_status(_lc.STATUS_PATH)
except Exception as _lc_err2:
    print(f"[link_check] carried rows skipped: {_lc_err2}")
# a carried row whose own page now says the event was canceled is not brought back (round 7)
_carried = [_e for _e in _carried if not _sl.page_cancelled(_e)]
for _e in _carried:
    try:
        from content.generator import strip_em_dashes as _sed_c
        for _f in ('name', 'description', 'website_description', 'time', 'venue'):
            if _e.get(_f):
                _e[_f] = _sed_c(_e[_f])
    except Exception:
        pass
    if _e.get('time'):
        if _tc_shows(_e['time']) and not _e.get('shows'):   # "2:00 PM & 7:30 PM": one row, both shows named on it
            _e['shows'] = _tc_shows(_e['time'])
        _e['time'] = (_tc_shows(_e['time']) or [_tc_time(_e['time'])])[0]
    if _e.get('venue') and _tc_junk_venue(_e['venue']):
        _e['venue'] = ''
    if _is_garbage(_e):
        continue
    events_by_day[datetime.strptime(_e['date'], '%Y-%m-%d').strftime('%A')].append(_e)
print(f"[site_list] carried {len(_carried)} deck row(s) the week file lost: "
      + ", ".join(f"{_e.get('name','')[:40]} ({_e.get('date','')[5:]})" for _e in _carried[:12]))

# Postponed / cancelled status, by name or by a twin row with the same link.
from tools.home_v2 import _off_tag as _hv_off
_off_twins = {}
for _d in DAYS:
    for _e in events_by_day[_d]:
        _tag = _hv_off(_e.get('name', ''))[0]
        _lk = next((u for u in (_e.get('source_urls') or []) if u), '') or (_e.get('url') or '')
        if _tag and _lk:
            _off_twins[(_e.get('date', ''), _lk)] = _tag


def _off_of(e):
    tag = e.get('_off') or _hv_off(e.get('name', ''))[0]
    if tag:
        return tag
    lk = next((u for u in (e.get('source_urls') or []) if u), '') or (e.get('url') or '')
    return _off_twins.get((e.get('date', ''), lk), '')


# 2. The same night under two titles (merged first, so a row with no venue borrows its twin's).
_merges_all = []
_common_words = _sl.common_words([_e for _d in DAYS for _e in events_by_day[_d]])
for day in DAYS:
    events_by_day[day], _mg = _sl.merge_day(events_by_day[day], _flamingo_score, _clean_venue,
                                            _parse_minutes, is_off=_off_of, common=_common_words)
    _merges_all += _mg
print(f"[site_list] merged {len(_merges_all)} same-event pair(s): "
      + "; ".join(f"{a[:30]} <= {b[:30]}" for a, b in _merges_all))

# 3. Rows that never list: private bookings, season announcements, mainstream rows with
#    no place to go. Out-of-town rows and postponed/cancelled rows still show, as notes
#    under the list, but never as counted events.
try:
    from scraper.runner import _outside_tulsa_metro as _out_metro
except Exception:
    _out_metro = lambda _e: False
site_notes = {'off': [], 'elsewhere': [], 'unplaced': [], 'excluded': [], 'standing': [], 'yielded': [], 'appt': [],
              'unconfirmed': []}
# A row from our own recurring table lists as a dated event only when something checked it this week: a live scrape
# matched it, or the ledger holds a real, fresh confirmation (round 8: the OSU Tulsa Queer Support Group listed as a
# 5-flamingo Tuesday row on a July 'seed-baseline' stamp, and OSU Tulsa's calendar showed no such group). The rest go
# in a note that says the date is not confirmed.
try:
    from scraper.recurring_verify import load_ledger as _rv_load, row_confirmed as _rv_ok
    _RV_LEDGER, _RV_TODAY = _rv_load(), datetime.now().date().isoformat()
    _recurring_ok = lambda _e: _rv_ok(_e, _RV_TODAY, _RV_LEDGER)
except Exception as _rv_err:
    print(f"[site_list] recurring ledger unavailable ({_rv_err}); every recurring row counts as unconfirmed")
    _recurring_ok = lambda _e: False
# who puts on a row whose place is not posted, when the source is the organizer's own feed (round 6: the Allies Zine
# note named a city its page never gives; the honest line is the organizer and what its page says)
_SOURCE_ORG = {'freedom_oklahoma': 'Freedom Oklahoma', 'okeq': 'Oklahomans for Equality', 'okeq_calendar': 'Oklahomans for Equality'}
for _d in DAYS:
    _keep = []
    for _e in events_by_day[_d]:
        if _e.get('source') == 'recurring' and not _recurring_ok(_e):
            site_notes['unconfirmed'].append(_e)
            continue
        _why = _sl.exclusion(_e, _flamingo_score(_e), _clean_venue)
        _stand = '' if _why else _sl.standing(_e, _flamingo_score(_e))
        if _why and _sl.by_appointment(_e, _why):
            # a one-to-one session a reader books (OKEQ's off-site Fair Housing hours): a note, never counted (round 7)
            site_notes['appt'].append(_e)
        elif _why:
            site_notes['excluded'].append((_e, _why))
        elif _stand:
            # standing deals and members' own meetings: on the page in a note, never counted (round 5)
            site_notes['standing'].append((_e, _stand))
        elif _sl.unplaced(_e):
            # "Location emailed after registration": no place to list and no city to call it elsewhere
            if not _e.get('_host') and _SOURCE_ORG.get(_e.get('source')):
                _e['_host'] = _SOURCE_ORG[_e['source']]
            site_notes['unplaced'].append(_e)
        elif _out_metro(_e):
            site_notes['elsewhere'].append(_e)
        else:
            _keep.append(_e)
    events_by_day[_d] = _keep

# 4. Postponed and cancelled rows leave the count (they stay on the page as a note).
for _d in DAYS:
    _keep = []
    for _e in events_by_day[_d]:
        if _off_of(_e):
            _e['_off'] = _off_of(_e)
            site_notes['off'].append(_e)
        else:
            _keep.append(_e)
    events_by_day[_d] = _keep

for day in DAYS:
    events_by_day[day] = _dedup_events(events_by_day[day])

# 4c. A weekly listing from our own config yields to the venue's own dated post for that night (round 5:
#     the club posted "Merry Christmas Mommie Dearest" for Thursday 9:30 and 11 PM, and the page also listed the
#     standing "DRAGNIFICENT!" at 10 PM in the same room).
for _d in DAYS:
    for _a, _b in _sl.yields_to_dated(events_by_day[_d], _clean_venue, _parse_minutes):
        if _a in events_by_day[_d]:
            events_by_day[_d].remove(_a)
            site_notes['yielded'].append((_a, _b))
            print(f"[site_list] {str(_a.get('name',''))[:40]} ({_a.get('date','')[5:]}) yields to the venue's own "
                  f"post: {str(_b.get('name',''))[:40]}")

# 4d. One row per event per day: a second showing that day goes on the row as a showtime.
for _d in DAYS:
    for _g in _sl.fold_showtimes(events_by_day[_d], _clean_venue, _parse_minutes):
        print(f"[site_list] showtime folded: {str(_g.get('name',''))[:40]} {_g.get('date','')[5:]} {_g.get('time')}")
    # and the second show a source names in its own words ("There are 2 Showtimes, at 9:30pm and 11pm")
    for _e in events_by_day[_d]:
        if len(_e.get('shows') or []) < 2:
            _st = _sl.showtimes(' '.join(str(_e.get(_f) or '') for _f in ('description', 'website_description')))
            if len(_st) >= 2:
                _e['shows'] = _st

# 4a. A start between 1:00 and 6:00 AM is held, not listed under "Late": Shambhala's 9:00 AM
#     practice arrived as 3:00 AM from a false UTC offset (2026-12-11 review). A bar or party
#     can run that late, so those keep their time; anything else shows "Time not posted".
for _d in DAYS:
    for _e in events_by_day[_d]:
        if _sl.odd_hour(_e, _parse_minutes):
            print(f"[site_list] held odd start: {str(_e.get('name',''))[:45]} {_e.get('date','')[5:]} {_e.get('time')}")
            _e['time_held'] = _e.get('time')
            _e['time'] = ''

# 4b. Open hours listed at their closing time take the hours their own line states, and the
#     same listing on its other days (a deck copy can carry a shorter line) takes them too.
_hours_by_name = {}
for _d in DAYS:
    for _e in events_by_day[_d]:
        _hf = _sl.hours_fix(_e, _parse_minutes)
        if _hf:
            _hours_by_name[(_sl.norm_name(_e.get('name')), (_e.get('time') or '').strip())] = _hf
for _d in DAYS:
    for _e in events_by_day[_d]:
        _hf = _hours_by_name.get((_sl.norm_name(_e.get('name')), (_e.get('time') or '').strip()))
        if _hf:
            print(f"[site_list] hours: {str(_e.get('name',''))[:40]} {_e.get('date','')[5:]} {_e.get('time')} -> {_hf}")
            _e['time'] = _hf

# 4e. A doors time listed as the start takes the show time the source gives, and keeps the doors time on a tag
#     (round 6: OKEQ's They Have Five Dreams entry says "Doors open at 7 and show at 7:30"; the page listed 7 PM).
for _d in DAYS:
    for _e in events_by_day[_d]:
        _show, _doors = _sl.doors_fix(_e, _parse_minutes)
        if _show:
            print(f"[site_list] doors: {str(_e.get('name',''))[:40]} {_e.get('date','')[5:]} {_e.get('time')} -> show {_show}")
            _e['time_doors'] = _doors
            _e['time'] = _show

# 5. One card for a multi-day general-interest run (Farm Show, three days).
_runs_removed = _sl.collapse_runs(events_by_day, DAYS, day_dates, today, _flamingo_score)
print(f"[site_list] excluded {len(site_notes['excluded'])}, out of town {len(site_notes['elsewhere'])}, "
      f"called off {len(site_notes['off'])}, run repeats folded {_runs_removed}")
for _e, _why in site_notes['excluded']:
    print(f"    - {_e.get('date','')[5:]} {str(_e.get('name',''))[:50]} | {_why}")
for _d in DAYS:
    for _e in events_by_day[_d]:
        if _e.get('_run'):
            print(f"    = run {str(_e.get('name',''))[:50]} | listed {_d}, {_e['_run']}")

site_notes['quiet'] = _sl.quiet_bars([_e for _d in DAYS for _e in events_by_day[_d]])

for day in DAYS:
    # Cool events on top (the owner 2026-07-06): rank each day by gay score first,
    # then time, so a drag show never sits below a rock-mineral show. The pink
    # TOP PICK box on slides has its own ranking; this orders the WEBSITE list.
    events_by_day[day].sort(key=lambda e: (-_flamingo_score(e), time_sort_key(e)))

# Find EOTW — use canonical eotw_selector.py (the single source of truth for all EOTW rules).
# NEVER duplicate or override those rules here. eotw_selector enforces:
#   - _SKIP_SOURCES (recurring, bars, aa_meetings)
#   - _SKIP_VENUES (majestic, etc.)
#   - _SKIP_NAME_FRAGMENTS (bowling, support groups, etc.)
#   - Tier priority: HH → Council Oak → Drag → Queer Perf → Trusted LGBTQ → LGBTQ keywords
from eotw_selector import select_eotw_list

# ---------------------------------------------------------------------------
# City identity for schema output. Derived from config (2026-09-07) because the
# hardcoded pair below was find-replaced city-by-city and the STATE never got
# replaced: LexingtonGays emitted addressLocality "Lexington" with addressRegion
# "OK" on every event, including its genuine Kentucky ones.
# Fail loud rather than guessing: a wrong state on every event is worse than a
# crash the weekly run surfaces.
# ---------------------------------------------------------------------------
try:
    import config as _sitecfg
    _SITE_CITY = (getattr(_sitecfg, "CITY_NAME", "") or "").strip()
    _SITE_STATE = (getattr(_sitecfg, "CITY_STATE", "") or "").strip().upper()
    _SITE_URL_CFG = (getattr(_sitecfg, "SITE_URL", "") or "").strip().rstrip("/")
    _SITE_BRAND = (getattr(_sitecfg, "BRAND_NAME", "") or "").strip()
except Exception:
    _SITE_CITY = _SITE_STATE = _SITE_URL_CFG = _SITE_BRAND = ""
if not (_SITE_CITY and _SITE_STATE and _SITE_URL_CFG and _SITE_BRAND):
    raise SystemExit("[gen_website_html] CITY_NAME/CITY_STATE/SITE_URL/BRAND_NAME "
                     "missing from config.py; refusing to emit a page with a "
                     "guessed city, domain or brand.")


all_flat = [e for day in DAYS for e in events_by_day[day]]
for _e in all_flat:
    _unglue_venue(_e)  # manual/added rows join after the first loop

# FINAL de-dup, immediately before render, on the EXACT events the cards iterate
# and the EXACT field they show (website_description or description). Same-
# category rule-based templates repeat (2026-06-08: 21 cards shared one line);
# this is the last gate before HTML so nothing downstream can re-introduce a dup.
try:
    import os as _osd, sys as _sysd
    _sysd.path.insert(0, _osd.path.dirname(_osd.path.dirname(_osd.path.abspath(__file__))))
    from tools.dedupe_descriptions import _unique_desc as _uqd, _norm as _nmd
    _seend, _fixedd = {}, 0
    for _evd in all_flat:
        _fldd = 'website_description' if (_evd.get('website_description') or '').strip() else 'description'
        _kd = _nmd(_evd.get(_fldd))
        if not _kd or len(_kd) < 25:
            continue
        if _kd in _seend:
            for _sd in range(1, 60):
                _cd = _uqd(_evd, f'card{_sd}', long=(_fldd == 'website_description'))
                if _nmd(_cd) not in _seend:
                    _evd[_fldd] = _cd
                    _seend[_nmd(_cd)] = 1
                    _fixedd += 1
                    break
        else:
            _seend[_kd] = 1
    print(f"[dedupe] final card pass: {_fixedd} duplicate blurbs rewritten")
except Exception as _ed:
    print(f"[warn] final card dedupe skipped: {_ed}")

# Use the LIST selector so the website honors manual pins + partner auto-
# highlight exactly like the carousel (2026-07-20: the old single-pick path
# ignored both and bannered a recurring Drag Brunch over the Fringe/PFLAG
# partner heroes). Banner shows hero #1; every hero gets the featured star.
# Same confirmed-row preference as the carousel (2026-10-27), so the site's
# banner and the post's cover name the same event.
try:
    from tools.truth_status import load as _truth_load
    _eotw_confirmed = _truth_load(config.current_week_key()).featurable
except Exception:
    _eotw_confirmed = None
_eotw_list = select_eotw_list(all_flat, week_key=config.current_week_key(),
                              confirmed=_eotw_confirmed)
# what is on every week never gets the banner while something that isn't is on this page (tools/specials.py, 2026-12-30)
try:
    from tools import specials as _spc
    if _eotw_list and not _spc.ES.load_manual_eotw(config.current_week_key()):
        _spc_book = _spc.Book(config.current_week_key(), rows=all_flat)
        if not _spc_book.label(_eotw_list[0]):
            _spc_new = _spc.heroes(config.current_week_key(), all_flat, _eotw_list, _eotw_confirmed)[:1]
            if _spc_new and _spc_new[0] is not _eotw_list[0]:
                print(f"[specials] the banner goes to '{_spc_new[0].get('name')}', not '{_eotw_list[0].get('name')}'")
                _eotw_list = _spc_new
except Exception as _spe:
    print(f"[warn] the banner was not checked against the week's specials: {_spe}")
eotw = _eotw_list[0] if _eotw_list else None
eotw_key = (eotw.get('name', ''), eotw.get('date', '')) if eotw else None
eotw_keys = {(e.get('name', ''), e.get('date', '')) for e in _eotw_list}

def _day_sort_key(e):
    return (e.get('priority', 99), _parse_minutes(e.get('time') or ''))

def esc(s):
    if not s:
        return ''
    s = str(s)
    # Voice rule #1 (no em/en dashes) applied at the single render choke point, so
    # raw scraped event names/times/descriptions can't ship a dash to the website.
    # Ranges become "to" (11 AM - 3 PM), prose em dashes become commas.
    s = re.sub(r'(\w)\s*[–—]\s*(\d)', r'\1 to \2', s)
    s = (s.replace(' — ', ', ').replace('—', ', ')
          .replace(' – ', ', ').replace('–', '-'))
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')

SITE = _SITE_URL_CFG

def _slugify_js(s):
    """Mirror the client-side _slugify() in docs/index.html EXACTLY so the
    static card ids match the per-event share-page filenames and the
    ?event= deep-link scroll."""
    s = (s or '').lower()
    s = re.sub(r'[^a-z0-9]+', '-', s)
    s = re.sub(r'^-+|-+$', '', s)
    return s[:60]

_slug_counts = {}
def _card_id(name, date, hour):
    """Reproduce the JS card-id scheme (event- prefix + dedup suffix), called
    in DOM order so ids are stable and collision-free."""
    # JS reads the rendered .event-time textContent — empty when there is no
    # time-col — so a falsy hour must contribute nothing (not the literal
    # "None"/"none"), keeping Python ids identical to the client-side scheme.
    base = 'event-' + _slugify_js(f'{name}-{date}-{hour or ""}')
    if base in _slug_counts:
        _slug_counts[base] += 1
        return f'{base}-{_slug_counts[base]}'
    _slug_counts[base] = 1
    return base

# Collected per-event data for /e/<id>.html share pages: dicts with keys
# id, name, desc, when, venue, url
_share_pages = []
# id(event dict) -> the card id its /e/<id>.html share page is written under. The JSON-LD
# @id must use THIS id (see the Event schema block below).
_card_id_by_event = {}

def format_time(t):
    if not t:
        return None, None
    # Treat placeholder strings as untimed
    if re.match(r'^check', t.strip(), re.I):
        return None, None
    # Use the range-aware START extractor (shared with _parse_minutes) so a
    # '9:00 - 10:30 AM' event displays as 9:00 AM, never its end time.
    tok = _extract_start_time(t)
    if not tok:
        return None, None
    for fmt in ['%I:%M %p', '%H:%M', '%I %p']:
        try:
            dt = datetime.strptime(tok, fmt)
            return dt.strftime('%I:%M').lstrip('0') or '12:00', dt.strftime('%p')
        except Exception:
            pass
    parts = tok.split()
    if len(parts) >= 2 and parts[1].upper() in ('AM', 'PM'):
        return parts[0], parts[1]
    return None, None
_LEGEND_HTML = '''\
        <div class="flamingo-legend">
            <span class="flamingo-legend-title">Gay Score</span>
            <span class="flamingo-legend-items">
                <span>🦩 Mostly straight</span>
                <span>🦩🦩 Gay-friendly</span>
                <span>🦩🦩🦩 LGBTQ-friendly</span>
                <span>🦩🦩🦩🦩 Very LGBTQIA+</span>
                <span>🦩🦩🦩🦩🦩 Super gay</span>
            </span>
        </div>'''

lines = [_LEGEND_HTML]
_past_divider_added = False

for day in DAYS_ORDERED:
    day_evs = events_by_day[day]
    css_var = day_css[day]
    dt_obj = day_dates[day]
    date_str = dt_obj.strftime('%B') + ' ' + str(dt_obj.day)

    # Insert "Earlier This Week" divider before the first past day (if any have events)
    if day in DAYS_PAST and not _past_divider_added:
        past_has_events = any(events_by_day[d] for d in DAYS_PAST)
        if past_has_events:
            lines.append('')
            lines.append('        <div class="earlier-this-week">')
            lines.append('            <span>Earlier This Week</span>')
            lines.append('        </div>')
            _past_divider_added = True

    lines.append('')
    lines.append(f'        <!-- {day.upper()} -->')
    lines.append(f'        <section class="day-section" style="--day-color:var({css_var})">')
    lines.append(f'            <h2 class="day-title" style="color:var({css_var})">{day}</h2>')
    lines.append(f'            <div class="day-date">{date_str}</div>')
    _fomo = (_DAY_FOMO.get(day) or '').strip()
    if _fomo:
        lines.append(f'            <p class="day-fomo">{esc(_fomo)}</p>')
    lines.append(f'            <hr class="day-divider">')
    lines.append(f'            <div class="events-list">')

    if not day_evs:
        lines.append('                <div class="event-card"><div class="event-details">'
                     '<div class="event-description" style="font-style:italic;opacity:0.6">'
                     'No events found for this day. Check back next week!</div></div></div>')
    else:
        for ev in day_evs:
            ev_name = ev.get('name', '')
            ev_key = (ev_name, ev.get('date', ''))
            is_featured = bool(eotw_keys and ev_key in eotw_keys)
            card_cls = 'event-card featured' if is_featured else 'event-card'
            name_color = 'var(--gold)' if is_featured else f'var({css_var})'
            time_color = 'var(--gold)' if is_featured else f'var({css_var})'
            pink_style = ''

            hour, ampm = format_time(ev.get('time', '') or '')
            venue = esc(_clean_venue(ev.get('venue', '') or ''))
            location = ev.get('location', '') or ''
            loc_clean = esc(_clean_venue(location))
            if loc_clean and loc_clean.lower() not in venue.lower():
                venue_str = f'{venue} &middot; {loc_clean}' if venue else loc_clean
            else:
                venue_str = venue
            # Extract street address for a separate muted display line (#10)
            raw_addr = _extract_address(location)
            address_line = esc(raw_addr) if raw_addr and raw_addr.lower() not in venue_str.lower() else ''

            desc = (ev.get('website_description') or ev.get('description') or '').strip()
            url = ev.get('url', '') or ''
            fl_score = _flamingo_score(ev)
            fl_html = _flamingo_html(fl_score)
            ev_date_iso = ev.get('date', '')

            # Stable id (matches the JS slug scheme) so shares deep-link AND
            # the per-event /e/<id>.html share page filename lines up.
            card_id = _card_id(ev_name, ev_date_iso, hour)
            _card_id_by_event[id(ev)] = card_id

            lines.append('')
            _dt = esc((ev.get('time') or '').strip())
            lines.append(f'                <div class="{card_cls}"{pink_style} id="{card_id}" data-date="{ev_date_iso}" data-time="{_dt}">')
            if hour:
                lines.append(f'                    <div class="event-time-col">')
                lines.append(f'                        <div class="event-time" style="color:{time_color}">{esc(hour)}</div>')
                if ampm:
                    lines.append(f'                        <div class="event-ampm">{esc(ampm)}</div>')
                lines.append(f'                    </div>')

            lines.append(f'                    <div class="event-details">')

            lines.append(f'                        <div class="event-name" style="color:{name_color}">{esc(ev_name)}</div>')
            if venue_str:
                lines.append(f'                        <div class="event-venue" style="color:var({css_var})">{venue_str}</div>')
            if address_line:
                lines.append(f'                        <div class="event-address">{address_line}</div>')
            lines.append(f'                        <div class="event-flamingo">{fl_html}</div>')
            if desc:
                lines.append(f'                        <div class="event-description">{esc(desc)}</div>')
            # ── Exactly ONE link per card (consistency fix) ──────────────
            # Previously: events with multiple source_urls rendered 2+ links
            # while events with no url rendered 0 ("2 on some, none on others").
            # Now every card shows a single link. If we have an external
            # source, link straight to it; otherwise link to the event's own
            # /e/<id>.html detail page so no card is ever link-less.
            # the most useful public link (a detail page before a calendar index or a login wall; round 5)
            best_url = _sl.best_link(ev) or url
            if best_url:
                link_lbl = (esc(ev_name[:50]) + '…' if len(ev_name) > 50 else esc(ev_name)) + ' &rarr;'
                lines.append(f'                        <a href="{esc(best_url)}" class="event-link" target="_blank" rel="noopener">{link_lbl}</a>')
            else:
                lines.append(f'                        <a href="/e/{card_id}.html" class="event-link">Event details &rarr;</a>')
            # Share button (#9)
            _raw_venue = _clean_venue(ev.get('venue', '') or '') or _clean_venue(location)
            _share_parts = [ev_name]
            if _raw_venue:
                _share_parts.append(f'at {_raw_venue}')
            if ev_date_iso:
                try:
                    _sd = datetime.strptime(ev_date_iso, '%Y-%m-%d')
                    _share_parts.append(_sd.strftime('%A, %B ') + str(_sd.day))
                except Exception:
                    pass
            if hour:
                _share_parts.append(f'{hour} {ampm}'.strip() if ampm else hour)
            _share_text = ' | '.join(_share_parts)
            lines.append(f'                        <button class="share-btn" onclick="shareEvent(this)" '
                         f'data-title="{esc(ev_name[:80])}" data-text="{esc(_share_text)}" '
                         f'aria-label="Share this event">&#8599; Tell Your Gays</button>')
            lines.append(f'                    </div>')
            lines.append(f'                </div>')

            # Collect data for this event's /e/<id>.html share page (gives FB
            # the real event title/description instead of generic homepage OG).
            _when_bits = []
            if ev_date_iso:
                try:
                    _wd = datetime.strptime(ev_date_iso, '%Y-%m-%d')
                    _when_bits.append(_wd.strftime('%A, %B ') + str(_wd.day))
                except Exception:
                    pass
            if hour:
                _when_bits.append(f'{hour} {ampm}'.strip() if ampm else hour)
            _share_pages.append({
                'id': card_id,
                'name': ev_name,
                'desc': desc,
                'when': ' · '.join(_when_bits),
                'venue': _clean_venue(ev.get('venue', '') or '') or _clean_venue(location),
                'url': best_url,
                'ev': ev,
            })

    lines.append(f'            </div>')
    lines.append(f'        </section>')

result = '\n'.join(lines)

# v2 homepage (2026-12-11): day tiles and filters, opt-in per page. Only a
# docs/index.html that carries <body class="tgv2"> gets it; every other city keeps the
# markup above, so syncing tools/ cannot change another city's homepage. The loop above
# still runs in both cases because it assigns the card ids the /e/ share pages and the
# Event JSON-LD below depend on; v2 reuses those exact ids.
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(_ROOT_DIR, 'docs', 'index.html'), encoding='utf-8') as _f_v2:
    _HV2 = 'class="tgv2"' in _f_v2.read()
_hv2_ctx = None
if _HV2:
    from tools import home_v2 as _hv2
    _hv2_ctx = {
        'esc': esc, 'events_by_day': events_by_day, 'day_dates': day_dates, 'eotw_keys': eotw_keys or set(), 'eotw_shown': eotw_key,
        'days_ordered': DAYS_ORDERED, 'days_past': DAYS_PAST,
        'featured_by_day': _hv2.manifest_picks(_ROOT_DIR, wk),
        'score': _flamingo_score, 'parse_minutes': _parse_minutes,
        'minutes': lambda _t: _hv2._minutes(_t, _parse_minutes),
        'format_time': format_time, 'clean_venue': _clean_venue, 'extract_address': _extract_address,
        'card_id': lambda _e: _card_id_by_event[id(_e)], 'fomo': _DAY_FOMO, 'week_key': wk,
        'docs_dir': os.path.join(_ROOT_DIR, 'docs'), 'city': f'{_SITE_CITY}, {_SITE_STATE}',
        'notes': site_notes,
    }
    result = _hv2.render_week(_hv2_ctx)

# Optional weekly SPONSOR credit (monetization slot, 2026-06-15). Renders ONLY if
# data/sponsor.json exists with a name — otherwise a no-op, so the default site is
# unchanged until a sponsor is signed. Anonymity-safe: credits a sponsor OF the
# guide, never the operator. Pairs with drafts/sponsor/tulsagays_sponsor_onepager.md.
_sponsor_html = ''
try:
    _sp_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'sponsor.json')
    if os.path.exists(_sp_path):
        _sp = json.load(open(_sp_path, encoding='utf-8'))
        _spname = (_sp.get('name') or '').strip()
        if _spname:
            _spurl = (_sp.get('url') or '').strip()
            _credit = f'<a href="{_spurl}" target="_blank" rel="noopener">{_spname}</a>' if _spurl else _spname
            _sponsor_html = (
                '        <section class="sponsor-credit" style="text-align:center;'
                'margin:1.2rem auto;font-size:0.95rem;opacity:0.85;">'
                f'This week’s guide is brought to you by {_credit} \U0001f49c'
                '</section>\n')
except Exception:
    _sponsor_html = ''
result = _sponsor_html + result

# Auto-inject into docs/index.html between the first day comment and </main>
_idx_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs', 'index.html')
with open(_idx_path, encoding='utf-8') as _f:
    _html = _f.read()

# Find injection boundaries: EVENTS-START marker → closing </main>
_inject_start = _html.find('<!-- EVENTS-START -->')
if _inject_start != -1:
    _inject_start += len('<!-- EVENTS-START -->')
_inject_end = _html.find('</main>', _inject_start if _inject_start != -1 else 0)

if _inject_start != -1 and _inject_end != -1:
    _new_html = _html[:_inject_start] + result + '\n\n\n        ' + _html[_inject_end:]
    with open(_idx_path, 'w', encoding='utf-8') as _f:
        _f.write(_new_html)
    if '<!-- FLAGS -->' in _new_html:  # the flags across the top spell the new year, or show the month's shapes
        from content.brand import kit as _kit
        _fy, _ft = _kit.season_flags(datetime.now().date())
        _new_html = re.sub(r'<!-- FLAGS -->.*?<!-- /FLAGS -->', lambda _m: '<!-- FLAGS -->' + _kit.flags(
            1600, 18, 140, year=_fy, theme=_ft, cls='tgflags') + '<!-- /FLAGS -->', _new_html, count=1, flags=re.S)
        with open(_idx_path, 'w', encoding='utf-8') as _f:
            _f.write(_new_html)
    print(f"Injected into docs/index.html (replaced chars {_inject_start}-{_inject_end})")
else:
    print(f"[warn] Could not find injection boundaries in index.html")
    with open('/tmp/day_sections.html', 'w', encoding='utf-8') as f:
        f.write(result)
    print("Wrote to /tmp/day_sections.html instead")

print(f"Generated {len(lines)} lines, {len(result)} chars")
for d in DAYS:
    print(f"  {d}: {len(events_by_day[d])} events")
print(f"EOTW: {eotw_key}")
print(f"Day order: {' -> '.join(DAYS_ORDERED)}")

# ── Also update the static header: date-range + EOTW banner ──────────────────
with open(_idx_path, encoding='utf-8') as _f:
    _html2 = _f.read()

# 1. Date range header (between <!-- DATE-RANGE --> markers)
_week_start = day_dates[DAYS[0]].strftime('%B ') + str(day_dates[DAYS[0]].day)
_week_end_dt = day_dates[DAYS[-1]]
_week_end = _week_end_dt.strftime('%B ') + str(_week_end_dt.day) + ', ' + str(_week_end_dt.year)
_new_date_range = f'<!-- DATE-RANGE -->{_week_start} to {_week_end}<!-- /DATE-RANGE -->'
_html2 = re.sub(r'<!-- DATE-RANGE -->.*?<!-- /DATE-RANGE -->', _new_date_range, _html2)

# 1b. Freshness marker + schema dateModified. Answer engines weight recency heavily
# (Ahrefs: ~76% of ChatGPT's top-cited pages refreshed within 30 days), and a hard-coded
# date would go stale and lie. Both are re-stamped from the actual run date every build.
_today_human = datetime.now().strftime('%B ') + str(datetime.now().day) + ', ' + str(datetime.now().year)
_html2 = re.sub(r'<!-- UPDATED -->.*?<!-- /UPDATED -->',
                f'<!-- UPDATED -->{_today_human}<!-- /UPDATED -->', _html2)
_html2 = re.sub(r'"dateModified"\s*:\s*"[^"]*"',
                f'"dateModified": "{datetime.now().strftime("%Y-%m-%d")}"', _html2)

# 2. EOTW banner (between <!-- EOTW-START --> and <!-- EOTW-END --> markers)
if eotw:
    _e = eotw
    _ename = _e.get('name', '')
    _ewords = _ename.upper().split()
    _half = max(1, len(_ewords) // 2)
    _gold_part = ' '.join(_ewords[:_half])
    _pink_part = ' '.join(_ewords[_half:])

    _edate = _e.get('date', '')
    _etime = _e.get('time', '')
    try:
        _eday = datetime.strptime(_edate, '%Y-%m-%d').strftime('%A, %B ') + str(datetime.strptime(_edate, '%Y-%m-%d').day)
    except Exception:
        _eday = _edate
    _ewhen = f'{_eday} &middot; {_etime}' if _etime else _eday

    # Venue for the hero block. Fall back through the same fields the event
    # CARDS use (venue, then location) so the most prominent block on the page
    # is never less informative than a row further down it.
    _evenue_raw = (_e.get('venue') or '').strip() or (_e.get('location') or '').strip()
    _evenue = _evenue_raw.split(',')[0].strip() if _evenue_raw else ''

    # Honest fallback (2026-09-08). This div shipped EMPTY on lexingtongays.com:
    # 12 of the 13 scraped events for 2026-W37 carried venue "" (the sanity
    # report had already flagged "missing venue" on the pick), so the single
    # most prominent element of the site said WHEN but not WHERE, while the
    # generated description told the reader to "find your people by the light
    # rig". eotw_selector._has_venue now prefers a candidate that knows its own
    # address, but when a whole week of scraped events has none there is nothing
    # to prefer, so say that plainly and point at the one place the address does
    # exist (the organizer's own listing) instead of rendering a blank.
    _eurl_raw = (_e.get('url') or '').strip()
    if _evenue:
        _ewhere_html = esc(_evenue)
    elif _eurl_raw.startswith('http'):
        _ewhere_html = ('Venue not listed by the organizer. '
                        f'<a href="{esc(_eurl_raw)}" target="_blank" rel="noopener">'
                        'Check the listing for the address</a>.')
    else:
        _ewhere_html = f'Venue not announced yet. {esc(_SITE_CITY)}, {esc(_SITE_STATE)}.'

    _edesc = (_e.get('website_description') or _e.get('description') or '').strip()
    # Trim to 4 sentences for the banner. Split only where a sentence really ends: the
    # old split('.') turned "counciloak.org/concerts" into "counciloak. org" (W50).
    from tools.home_v2 import sentences as _sentences
    _edesc_short = _sentences(_edesc, 4)

    _eurl = _e.get('url', '')
    _elink = f'<a href="{esc(_eurl)}" class="event-link" style="margin-top:12px;display:inline-block" target="_blank" rel="noopener">{esc(_ename)} &rarr;</a>' if _eurl else ''

    _eotw_html = f'''
        <div class="featured-banner">
            <div class="featured-label">Event of the Week</div>
            <div class="deco-double"><span></span><span></span></div>
            <div class="featured-name"><span class="gold">{esc(_gold_part)}</span> <span class="peacock">{esc(_pink_part)}</span></div>
            <div class="diamond-sep"><div class="diamond"></div></div>
            <div class="featured-when">{_ewhen}</div>
            <div class="featured-where">{_ewhere_html}</div>
            <div class="featured-desc">{esc(_edesc_short)}</div>
            {_elink}
        </div>
        '''
    if _HV2:
        _eotw_html = _hv2.render_eotw(_e, _hv2_ctx)
        _hv2_ctx['eotw_events'] = [_e]
    _html2 = re.sub(
        r'<!-- EOTW-START -->.*?<!-- EOTW-END -->',
        '<!-- EOTW-START -->' + _eotw_html + '<!-- EOTW-END -->',
        _html2,
        flags=re.DOTALL,
    )

# 3. Event structured data (schema.org/Event ItemList) on the INDEXABLE homepage
#    — makes the week's events eligible for Google event rich-results and AI
#    citation (the per-event /e/ pages are noindex, so this is where SEO value
#    lives). nextlevel Rung 3: Discovery Layer.
# 2026-11-03 (ledger slug tulsagays-schema-gaps): start/end parsing and the optional
# endDate / performer fields live in tools/schema_fields.py (pure + unit-tested in
# tests/test_pipeline.py). The old inline version hard-coded "-05:00" (CDT) on every
# event, which made every Nov-Mar startDate one hour off; the offset is now
# America/Chicago's offset on the event's own date.
from tools.schema_fields import iso_start as _iso_start, add_optional_event_fields as _add_event_opt, add_venue_address as _add_venue_addr

# ── Canonical rendered-event list (2026-09-08) ────────────────────────────
# tools/export_feed.py used to build docs/api/feed.json from
# docs/events-current.json, which is the TOP-8 blog-widget file written by
# tools/elevate_blog.py (`week_events[:8]`). Result on 2026-09-07: feed.json
# declared "event_count": 8 while this page rendered 270 cards, and
# docs/llms.txt advertises that feed to AI crawlers as "this week's LGBTQ+
# events". Crawlers were getting 3% of the week.
# all_flat is the EXACT set of cards this page renders, and the exact set the
# Event JSON-LD below is built from, so dump it here and let the feed read it.
# That makes feed count == card count by construction instead of by
# re-implementing this file's filters somewhere else.
# Written under data/ (not docs/) so it is not a new public publish artifact.
try:
    _rendered_path = os.path.join('data', 'events', f'{wk}_rendered.json')
    with open(_rendered_path, 'w', encoding='utf-8') as _rf:
        # every row the page leaves out of the count, with the reason, so tools/check_home_v2.py can prove each
        # deck pick is either on the list or accounted for (2026-12-11 review: three deck picks were missing)
        _left_out = []
        for _e, _w in ([(_x, _y) for _x, _y in site_notes['excluded']]
                       + [(_x, 'called off: ' + str(_x.get('_off'))) for _x in site_notes['off']]
                       + [(_x, 'outside the Tulsa metro') for _x in site_notes['elsewhere']]
                       + [(_x, 'place not posted yet') for _x in site_notes['unplaced']]
                       + [(_x, 'by appointment') for _x in site_notes['appt']]
                       + [(_x, 'recurring, not confirmed for this week') for _x in site_notes['unconfirmed']]
                       + [(_x, _y) for _x, _y in site_notes['standing']]
                       + [(_x, "the venue's own post for that night names " + str(_y.get('name', '')))
                          for _x, _y in site_notes['yielded']]):
            for _n in [_e.get('name', '')] + list(_e.get('_merged_from') or []):
                _left_out.append({'name': _n, 'date': _e.get('date', ''), 'why': _w})
        json.dump({'week': wk,
                   'generated': datetime.now().strftime('%Y-%m-%d'),
                   'count': len(all_flat),
                   'left_out': _left_out,
                   # what the week's slides must say, read off the page (tools/week_deck.py draws from it)
                   'deck': (_hv2_ctx or {}).get('deck'),
                   # why a day has fewer than three picks, or keeps one a reader cannot check (round 8)
                   'pick_notes': (_hv2_ctx or {}).get('pick_notes') or {},
                   'list_digest': (_hv2_ctx or {}).get('list_digest'),
                   # the whole week's "Not every week" cards, best first, for the cover and the caption
                   'specials': [_c for _, _c in _hv2.week_specials(_hv2_ctx)] if _hv2_ctx else [],
                   # the articles' "this week" box (tools/elevate_blog.py writes it to docs/data/events-current.json)
                   'box': _hv2.box_rows(_hv2_ctx) if _hv2_ctx else [],
                   'eotw': [{'name': _hv2.display_name(_x.get('name', '')), 'raw_name': _x.get('name', ''),
                             'date': _x.get('date', ''), 'time': _x.get('time', ''),
                             'venue': _hv2.unglue_venue(_clean_venue(_x.get('venue', '') or ''))[0],
                             'score': int(_flamingo_score(_x)),
                             'line': (_hv2_ctx.get('lines') or {}).get(id(_x), '')}
                            for _x in (_hv2_ctx or {}).get('eotw_events', [])] if _hv2_ctx else [],
                   'events': all_flat}, _rf, ensure_ascii=False, indent=1)
    print(f"[rendered] wrote {_rendered_path}: {len(all_flat)} events "
          f"(authoritative card count for tools/export_feed.py)")
except Exception as _erf:
    print(f"[warn] could not write rendered-event list: {_erf}")
else:
    # 2026-12-11: re-export docs/api/feed.json on EVERY homepage build. The feed
    # was only exported by the site-discovery task, so the 12-10 rebuild left it
    # on the 12-08 list: 38 events in the feed no longer on the page, 32 page
    # events missing from it, while the homepage FAQPage and llms.txt send AI
    # crawlers to that feed as "this week's events". Opt-in per city: only
    # where a feed is already published (LexingtonGays has none).
    if os.path.exists(os.path.join('docs', 'api', 'feed.json')):
        try:
            from tools.export_feed import run as _export_feed
            _export_feed(os.environ.get('SOURCE_GROWTH_DATE'))
        except Exception as _efe:
            print(f"[warn] feed.json re-export failed, feed may be stale: {_efe}")

# ── Scale + coverage line (2026-09-08) ────────────────────────────────────
# The homepage claimed it listed "every" LGBTQ+ event in Tulsa, twice, while
# data/coverage_report.json recorded 34 of 36 tracked organizations covered
# (94.4%). It also never stated the one large, defensible number it does own.
# So: no absolute claim, and every figure here is re-derived from a file on
# each run instead of being typed into the HTML where it would go stale.
# Numbers NEVER get invented: any figure whose source file is unreadable is
# dropped from the sentence rather than guessed or placeheld.
# The region is opt-in per city: a page with no <!-- COVERAGE --> marker (e.g.
# LexingtonGays, which has no api/feed.json or coverage report) is untouched.
# Stats band (v2 pages): four counts, each re-derived from this run's data; a count
# whose source file is unreadable is dropped, never guessed.
if '<!-- STATS -->' in _html2 and _HV2:
    _venues_n = len({_k for _e2 in all_flat
                     for _k in [_sl.venue_key(_hv2.unglue_venue(_clean_venue(_e2.get('venue', '') or ''))[0])] if _k})
    _five_n = sum(1 for _e2 in all_flat if _flamingo_score(_e2) == 5)
    try:
        with open(os.path.join('docs', 'api', 'feed.json'), encoding='utf-8') as _sf2:
            _srcs_n = int(json.load(_sf2).get('source_count') or 0) or None
    except Exception:
        _srcs_n = None
    _html2 = re.sub(r'<!-- STATS -->.*?<!-- /STATS -->',
                    lambda _m: '<!-- STATS -->' + _hv2.render_stats(len(all_flat), _venues_n, _five_n, _srcs_n) + '<!-- /STATS -->',
                    _html2, flags=re.DOTALL)

if '<!-- COVERAGE -->' in _html2:
    # Said straight (2026-12-11 review): the line read "We found 162 queer events" while 101 of the 162 scored 2,
    # which the page's own legend calls no queer angle. Now the total and the LGBTQ+ share (score 4 or 5: queer by
    # name, venue or organizer) are both counted from the cards on this page.
    _lgbtq_n = sum(1 for _e2 in all_flat if _flamingo_score(_e2) >= 4)
    _bits = [f"{len(all_flat)} events in {_SITE_CITY} this week, {_lgbtq_n} of them LGBTQ+ by name, venue or organizer"]
    _src_n = None
    try:
        with open(os.path.join('docs', 'api', 'feed.json'), encoding='utf-8') as _sf:
            _src_n = int(json.load(_sf).get('source_count') or 0) or None
    except Exception:
        _src_n = None
    if _src_n:
        _bits[0] += f", from the {_src_n} sources we watch"
    _bits[0] += "."
    try:
        with open(os.path.join('data', 'coverage_report.json'), encoding='utf-8') as _cf:
            _cov = json.load(_cf)
        _cvd, _tot = int(_cov.get('covered')), int(_cov.get('total'))
        if _tot > 0 and 0 <= _cvd <= _tot:
            # coverage_report: an org counts when we read it as a source or it produced an event in the window
            _who = f"all {_tot}" if _cvd == _tot else f"{_cvd} of the {_tot}"
            _bits.append(f"We read {_who} LGBTQ+ groups on our {_SITE_CITY} list, and we still do not "
                         f"claim to have everything.")
    except Exception:
        pass
    _html2 = re.sub(r'<!-- COVERAGE -->.*?<!-- /COVERAGE -->',
                    lambda _m: '<!-- COVERAGE -->' + ' '.join(_bits) + '<!-- /COVERAGE -->',
                    _html2, flags=re.DOTALL)
    print(f"[coverage] stamped scale line: {' '.join(_bits)}")

# 2026-12-15 (Search Console 12/14, "New Events structured data issues"): offers, endDate, performer, organizer and
# description were missing on most Event items. tools/event_ld.py reads the Event JSON-LD each row's own listing
# page publishes, matches the same event (Tulsa day, start time, name) and fills only what that markup says. A
# build that cannot read the listings (offline, budget spent) just leaves those fields out, as before.
def _eld_urls(_e):
    return [(_sl.best_link(_e) if _hv2_ctx is not None else '') or '']
try:
    if (os.environ.get('TULSAGAYS_EVENT_LD') or '').lower() == 'off':
        raise RuntimeError('TULSAGAYS_EVENT_LD=off')
    from tools import event_ld as _eld
    _eld_cache = _eld.harvest([_u for _e in all_flat for _u in _eld.row_urls(_e, _eld_urls(_e))])
except Exception as _eld_err:
    _eld, _eld_cache = None, {}
    print(f"[event_ld] skipped: {_eld_err}")

# 2026-12-15 (tulsa-gays-ai-schema run): every Event was stamped OfflineEventAttendanceMode, so W51's Zoom-only
# meditation, the online LGBTQ+ AA meeting and a "free Zoom session" told Google and AI engines to show up at a
# physical place. Online only when the row itself says so (venue "Online/Zoom/Virtual", "Zoom only", "on Zoom",
# "Zoom session", "webinar", "online only"); a real venue plus a Zoom mention without "only" is Mixed. Never guessed
# from the category. Online events carry a VirtualLocation (Google's rule for that mode), the listing URL as its url.
_ONLINE_VENUE = re.compile(r'^\W*(online|zoom|virtual|webinar|livestream|google meet)\b', re.I)
_ONLINE_ONLY = re.compile(r'\b(zoom|online|virtual)[\s-]+only\b|\bonly\s+(on|via)\s+zoom\b', re.I)
_ONLINE_HINT = re.compile(r'\b(on|via|over)\s+zoom\b|\bzoom\s+(session|meeting|call|link)\b|\bwebinar\b|'
                          r'\blivestream(ed)?\b|\bvirtual\s+(event|meeting|session)\b', re.I)
def _fix_attendance(_obj, _ev):
    if _obj.get("eventAttendanceMode") != "https://schema.org/OfflineEventAttendanceMode":
        return
    _venue_raw = (_ev.get('venue') or '').strip()
    _text = ' '.join([_obj.get('name', ''), _ev.get('name', ''), _obj.get('description', ''),
                      _ev.get('description', '') or ''])
    _generic = (not _venue_raw) or _venue_raw.split(',')[0].strip().lower() in (_SITE_CITY.lower(), 'tbd', 'tba')
    _loc_name = str((_obj.get('location') or {}).get('name') or '')
    if _ONLINE_VENUE.match(_venue_raw) or _ONLINE_VENUE.match(_loc_name) or _ONLINE_ONLY.search(_text) or (_generic and _ONLINE_HINT.search(_text)):
        _obj["eventAttendanceMode"] = "https://schema.org/OnlineEventAttendanceMode"
        _obj["location"] = {"@type": "VirtualLocation", "url": _obj.get("url") or _obj.get("@id")}
    elif _ONLINE_HINT.search(_text):
        _obj["eventAttendanceMode"] = "https://schema.org/MixedEventAttendanceMode"
        _obj["location"] = [_obj["location"], {"@type": "VirtualLocation", "url": _obj.get("url") or _obj.get("@id")}]

_events_ld = []
_eventld_by_id = {}
for _ev in all_flat:
    _d = _ev.get('date', '')
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', _d or ''):
        continue
    _venue = (_ev.get('venue') or '').split(',')[0].strip()
    # 2026-10-05: this @id used to be built from the FULL time ("7:00 PM" -> "-7-00-pm")
    # while the share pages are written under the card id (display hour only, 60-char
    # slug, de-dup suffix), so every @id 404'd. Google crawled them as pages: Search
    # Console showed 22 indexed / 553 not indexed, 227 of these on the homepage alone.
    # Now: the card's own share page, or a fragment id (never fetched as a page).
    _cid = _card_id_by_event.get(id(_ev))
    if _cid:
        _event_page = f"{SITE}/e/{_cid}.html"
    else:
        _event_page = f"{SITE}/#event-" + _slugify_js(f"{_ev.get('name','')}-{_d}-{_ev.get('time','')}")
    _address = {"@type": "PostalAddress", "addressLocality": _SITE_CITY,
                "addressRegion": _SITE_STATE, "addressCountry": "US"}
    # 2026-12-11: streetAddress was thrown away. 62 of 162 W50 records carry
    # one ("Venue, 3121 S Sheridan Rd, Tulsa, OK"), but only the part before the
    # first comma reached the schema, so AI engines answering "where" got a
    # venue name and a city. Keep the street when the source wrote one (the
    # first or second comma part that starts with a house number); never guess.
    _vparts = [p.strip() for p in (_ev.get('venue') or '').split(',') if p.strip()]
    _street = next((p for p in _vparts[:2] if re.match(r'^\d+\s+\S', p)), '')
    if _street:
        _address["streetAddress"] = _street
    else:  # 2026-12-29: sourced table, data/venue_addresses.json
        _add_venue_addr(_address, _venue, _SITE_CITY)
    _obj = {
        "@type": "Event",
        "@id": _event_page,
        "name": (_hv2.shown_title(_ev) if _hv2_ctx is not None else _ev.get('name', ''))[:110],
        "startDate": _iso_start(_d, _ev.get('time', '')),
        "eventStatus": ("https://schema.org/EventPostponed" if re.match(r"^\W*postponed\b", _ev.get('name', ''), re.I)
                        else "https://schema.org/EventCancelled" if re.match(r"^\W*cancell?ed\b", _ev.get('name', ''), re.I)
                        else "https://schema.org/EventScheduled"),
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "location": {
            "@type": "Place",
            "name": _venue or f"{_SITE_CITY}, {_SITE_STATE}",
            "address": _address,
        },
        # 2026-12-11: NO organizer. This used to stamp the site brand as the
        # organizer of every event (162 of 162 in W50), which tells Google and
        # AI engines that Tulsa Gays hosts Lambda Bowling, Tulsa Eagle's movie
        # night, etc. It lists them; it does not host them. The source records
        # carry no host field (`source` is the scraper id), so the honest value
        # is none: organizer is recommended, not required, for Event.
        "image": SITE + "/images/og-event.png",
    }
    # endDate / performer ONLY when the source record has them (end_time, a
    # "7:00 PM - 9:00 PM" range in `time`, or a performer field); never inferred.
    _add_event_opt(_obj, _ev)
    _desc = (_ev.get('website_description') or _ev.get('description') or '').strip()
    if _hv2_ctx is not None:
        # v2: the same line the row shows, so the schema never carries copy the page itself refuses (round 5)
        _desc = (_hv2_ctx.get('lines') or {}).get(id(_ev), '') or ''
    if _desc:
        _obj["description"] = ' '.join(_desc.split())[:300]
    _u = (_sl.best_link(_ev) if _hv2_ctx is not None else (_ev.get('url') or '')).strip()
    if _u.startswith('http'):
        _obj["url"] = _u
    else:
        _obj["url"] = _event_page
    if _eld is not None:
        try:
            _eld.enrich(_obj, _ev, _eld_cache, _eld.row_urls(_ev, _eld_urls(_ev)))
        except Exception as _eld_e:
            print(f"[event_ld] {_ev.get('name', '')[:40]}: {_eld_e}")
    _fix_attendance(_obj, _ev)
    _events_ld.append(_obj)
    if _cid:
        _eventld_by_id[_cid] = _obj

if _events_ld:
    # 2026-12-15: Google's Rich Results Test marked the list's carousel invalid ("Identical property values given,
    # but unique values are required"): 43 of W51's 121 events shared 9 listing pages as their url (OKEQ's calendar
    # alone 13). Proven on a 3-event test list: a shared url fails, a shared name passes. In the list only, an
    # event whose link another event also uses points at its own page (its @id); offers keep the listing link,
    # and the share pages keep their own markup.
    _url_uses = {}
    for _o in _events_ld:
        _url_uses[_o.get("url")] = _url_uses.get(_o.get("url"), 0) + 1
    _list_items = [dict(_o, url=_o["@id"]) if _url_uses.get(_o.get("url"), 0) > 1 else _o for _o in _events_ld]
    _itemlist = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"LGBTQ+ Events in {_SITE_CITY}, {_week_start} to {_week_end}",
        "itemListElement": [
            {"@type": "ListItem", "position": _i + 1, "item": _o}
            for _i, _o in enumerate(_list_items)
        ],
    }
    _ld_block = ('<!-- EVENTS-JSONLD-START -->\n<script type="application/ld+json">'
                 + json.dumps(_itemlist, ensure_ascii=False)
                 + '</script>\n<!-- EVENTS-JSONLD-END -->')
    if '<!-- EVENTS-JSONLD-START -->' in _html2:
        _html2 = re.sub(r'<!-- EVENTS-JSONLD-START -->.*?<!-- EVENTS-JSONLD-END -->',
                        lambda _: _ld_block, _html2, flags=re.DOTALL)
    else:
        _html2 = _html2.replace('</head>', _ld_block + '\n</head>', 1)
    print(f"Injected schema.org/Event ItemList ({len(_events_ld)} events) into index.html")

with open(_idx_path, 'w', encoding='utf-8') as _f:
    _f.write(_html2)
print(f"Updated date range: {_week_start} — {_week_end}")
print(f"Updated EOTW banner: {eotw.get('name') if eotw else 'none'}")


# ── Per-event share pages: docs/e/<id>.html ────────────────────────────────
# Static GitHub Pages can't vary OG tags by ?query param, so each event gets
# its own tiny page carrying real og:title / og:description / og:image. The
# "Tell Your Gays" share button (and link-less cards) point here, so a
# Facebook share shows the ACTUAL event, and humans land on a real on-site
# event page (traffic stays on tulsagays.com).
def _trunc(s, n):
    s = ' '.join((s or '').split())
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'

def _render_event_page(p):
    _id = p['id']
    _name = p['name']
    _eyebrow = 'Tulsa Gays'
    if _hv2_ctx is not None and p.get('ev') is not None:
        # v2 (round 5): the page said "LGBTQ+ Event" over a farm show the homepage rates Mostly straight, and carried
        # the generator's copy ("This one's got your name on it, sugar"). Now it says what the homepage says.
        _pev = p['ev']
        _sc = max(1, min(5, int(_flamingo_score(_pev) or 1)))
        _eyebrow = f"Tulsa Gays &middot; {_sc} of 5 drillers: {_hv2.LABELS[_sc]}"
        # the row's best live link; never its dead one (round 7: Modest Mouse's share page linked Cain's 410)
        p = dict(p, desc=(_hv2_ctx.get('lines') or {}).get(id(_pev), '') or '',
                 url=_sl.best_link(_pev) or ('' if _sl.is_dead(p.get('url')) else p.get('url')))
        # the title and the place as the row shows them (round 6: the share page was headed 'November Meeting' and
        # 'Drag Brunch : dec. 12th - Christmas queens', four pages had no venue line, one read 'Restaurant (varies')
        _name = _hv2.shown_title(_pev)
        p['venue'] = _hv2.venue_line(_hv2_ctx, _pev)
        if _pev.get('time_doors'):
            p['when'] = (p.get('when') or '') + f" (doors {_pev['time_doors']})"
    _url = SITE + '/e/' + _id + '.html'
    _deep = SITE + '/?event=' + _id
    _img = SITE + '/images/og-event.png'
    _lead = '. '.join([b for b in (p.get('when'), p.get('venue')) if b])
    _full = (_lead + '. ' if _lead else '') + (p.get('desc') or '')
    _og_desc = _trunc(_full, 300)
    _meta_desc = _trunc(_full, 160)
    _title = _trunc(_name, 90) + ' | Tulsa Gays'
    _src_btn = (f'<a class="ev-btn" href="{esc(p["url"])}" target="_blank" rel="noopener">Source: '
                f'{esc(re.sub(r"^www[.]", "", (p["url"].split("//")[-1].split("/")[0])))} &rarr;</a>'
                if p.get('url') else '')
    _when_html = f'<p class="ev-when">{esc(p["when"])}</p>' if p.get('when') else ''
    _venue_html = f'<p class="ev-venue">{esc(p["venue"])}</p>' if p.get('venue') else ''
    _desc_html = f'<p class="ev-desc">{esc(p["desc"])}</p>' if p.get('desc') else ''
    # Event schema (2026-10-06 quarterly SEO audit): the homepage already carries
    # this exact object in its ItemList, keyed by the same card id, so reuse it
    # verbatim instead of re-deriving date/venue parsing a second time. Gives each
    # share page its own crawlable Event markup instead of relying solely on the
    # homepage ItemList @id reference.
    _ld_obj = _eventld_by_id.get(_id)
    _event_ld_html = ''
    if _ld_obj:
        _ld_full = {"@context": "https://schema.org", **_ld_obj}
        _event_ld_html = ('<script type="application/ld+json">'
                           + json.dumps(_ld_full, ensure_ascii=False) + '</script>\n')
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(_title)}</title>
<meta name="description" content="{esc(_meta_desc)}">
<meta name="robots" content="noindex, follow">
<link rel="canonical" href="{esc(_deep)}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Tulsa Gays">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{esc(_trunc(_name, 90))}">
<meta property="og:description" content="{esc(_og_desc)}">
<meta property="og:url" content="{esc(_url)}">
<meta property="og:image" content="{_img}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Tulsa Gays, the week's events in Tulsa">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(_trunc(_name, 90))}">
<meta name="twitter:description" content="{esc(_meta_desc)}">
<meta name="twitter:image" content="{_img}">
{_event_ld_html}<link rel="icon" href="/favicon.ico">
<link rel="stylesheet" href="/style.css">
<style>
.ev-wrap{{max-width:680px;margin:0 auto;padding:48px 24px 64px}}
.ev-eyebrow{{color:var(--gold);font-size:.8rem;letter-spacing:.18em;text-transform:uppercase;margin-bottom:14px}}
.ev-name{{color:var(--text-primary);font-size:2rem;line-height:1.15;margin:0 0 14px}}
.ev-when{{color:var(--gold);font-weight:700;margin:0 0 4px}}
.ev-venue{{color:var(--text-secondary);margin:0 0 22px}}
.ev-desc{{color:var(--text-secondary);line-height:1.7;margin:0 0 28px}}
.ev-btn{{display:inline-block;background:var(--gold);color:#fff;padding:12px 22px;border-radius:8px;font-weight:700;text-decoration:none;margin:0 14px 12px 0}}
.ev-btn.alt{{background:transparent;border:1px solid var(--gold);color:var(--gold)}}
.ev-foot{{margin-top:36px;color:var(--text-muted);font-size:.85rem}}
.ev-foot a{{color:var(--gold)}}
</style>
</head>
<body>
<div class="ev-wrap">
<div class="ev-eyebrow">{_eyebrow}</div>
<h1 class="ev-name">{esc(_name)}</h1>
{_when_html}
{_venue_html}
{_desc_html}
{_src_btn}
<a class="ev-btn alt" href="{esc(_deep)}">See it on the full calendar &rarr;</a>
<p class="ev-foot">Found via <a href="/">{_SITE_URL_CFG.split("//")[-1].replace("www.","")}</a>, the week's events in {_SITE_CITY}, each rated for how queer it is. <a href="/newsletter.html">Get the newsletter &rarr;</a></p>
</div>
</body>
</html>
'''

_e_dir = os.path.join(os.path.dirname(_idx_path), 'e')
os.makedirs(_e_dir, exist_ok=True)
# Clear stale pages from previous weeks so /e/ only holds current events.
for _old in os.listdir(_e_dir):
    if _old.endswith('.html'):
        try:
            os.remove(os.path.join(_e_dir, _old))
        except OSError:
            pass
_written = 0
for _p in _share_pages:
    if not _p.get('id'):
        continue
    try:
        with open(os.path.join(_e_dir, _p['id'] + '.html'), 'w', encoding='utf-8') as _ef:
            _ef.write(_render_event_page(_p))
        _written += 1
    except OSError:
        pass
print(f"Wrote {_written} per-event share pages to docs/e/")

# last week's pages are gone now: what someone holding one of those links sees instead (2026-12-31)
try:
    from tools import gen_lost_page as _lost
    _lost.build()
except Exception as _lost_err:  # noqa: BLE001  it never stops the page; verify_all.py has the check
    print(f"[lost-page] not rebuilt: {_lost_err}")
