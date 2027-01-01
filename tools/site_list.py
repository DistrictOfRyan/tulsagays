"""What the homepage lists, and what it keeps out of the count (2026-12-11).

The 2026-12-11 design review of the v2 homepage found the list both short and padded:

* short: the deck on the same page featured Club Majestic's "Bad Boys On The Block",
  "Shake It Up Saturday" and the Queer Affinity Book Club, and none of the three was in
  the list. The Wednesday re-scrape rewrote the week file without them (Instagram was
  dark that night), and the site only ever read the week file;
* padded: seven same-night pairs under two titles ("Marc Ford & Jesse Aycock - Tulsa
  VFW" and "Marc Ford @ VFW Post 577"), two postponed rows counted as events, a college
  season announcement on five days, a farm show on three, a private birthday party,
  an Oklahoma City training session, and 21 rows with no place to go.

Everything here is a pure function over event dicts, so tests/test_pipeline.py can pin
each rule with the real W50 rows. tools/gen_website_html.py calls them in this order:
carry_forward_deck -> exclusion -> merge_day -> collapse_runs.
"""
from __future__ import annotations

import re
from datetime import date, datetime

CLOCK = re.compile(r"\b\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\b|\bnoon\b", re.I)


def has_clock(t) -> bool:
    return bool(CLOCK.search(t or ""))


def norm_name(s) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# ── what never lists ─────────────────────────────────────────────────────────

# "Tulsa Community College Theatre 2026 - 2027 Season" is a season announcement, not a
# night out; it listed on all five weekdays of W50 with no time.
_SEASON = re.compile(r"\b(?:19|20)\d\d\s*(?:[-\u2013\u2014/,]|to)\s*(?:(?:19|20)?\d\d)\s+season\b"
                     r"|\bseason\s+(?:announcement|tickets|subscriptions?|passes)\b", re.I)


def is_season_listing(e) -> bool:
    return bool(_SEASON.search(e.get("name") or "")) and not has_clock(e.get("time"))


# The scraper's LLM review marks private bookings but keeps them for protected sources
# (DENISE'S 70TH BIRTHDAY PARTY at the Eagle, W50). A private party is not a listing.
_PRIVATE = re.compile(r"private\s+(?:birthday|party|event|booking|celebration|function)"
                      r"|birthday\s+party\s+booking|wedding|reception", re.I)


def is_private(e) -> bool:
    return any(_PRIVATE.search(str(f)) for f in (e.get("sanity_flags") or []))


def wanted_dropped(e) -> bool:
    return any("wanted to drop" in str(f).lower() for f in (e.get("sanity_flags") or []))


def place(e, clean_venue) -> str:
    """The place a reader would go: the cleaned venue, else the cleaned location. A listings site's name
    ("TulsaGo") is where the row was read, not a place (round 5)."""
    return (tidy_venue(clean_venue(e.get("venue", "") or "")) or tidy_venue(clean_venue(e.get("location", "") or ""))).strip()


def exclusion(e, score, clean_venue) -> str:
    """Why a row stays off the homepage, or '' when it lists.

    A row with no place at all lists only when it is LGBTQ+ (score 4 or 5): a reader can
    still act on "OKEQ, venue not posted" through the link, but a Meetup canasta night
    with no address is noise. A row the scraper's LLM wanted dropped needs a place."""
    if is_private(e):
        return "private booking"
    if is_season_listing(e):
        return "season announcement"
    if not place(e, clean_venue):
        if wanted_dropped(e):
            return "no place, and the sanity review wanted it dropped"
        if score <= 3:
            return "no place to go"
        if _BY_APPT.search(" ".join(str(e.get(f) or "") for f in ("name", "description", "website_description"))):
            return "by appointment, not held at a place"
        if not _link(e):
            return "no place and no link to find it"
    return ""


# OKEQ's "(Off-site) Fair Housing" sessions: "not held on site ... reach out to schedule a time"
_BY_APPT = re.compile(r"\((?:off[- ]?site)\)|not held on[- ]site|by appointment|schedule a time with", re.I)


# ── the same night under two titles ──────────────────────────────────────────

# Words that never identify a show on their own. Two Eagle parties share "party"; two
# happy hours share "happy hour"; that does not make them one event.
_GENERIC = set("""
the and with for from featuring feat presents presented present live music night nights show shows
party parties holiday holidays christmas xmas winter season seasonal annual edition tour world
happy hour hours special specials event events tulsa okla oklahoma downtown concert concerts dance
all and are art but can day fun get her his its new now off one our out see she two who why you
dancing festival fest celebration celebrate open mic karaoke trivia bingo brunch dinner lunch
breakfast market sale class classes workshop meeting group club social meetup monthly weekly
daily sunday monday tuesday wednesday thursday friday saturday january february march april june
july august september october november december tickets ticket free family kids lights light
""".split())

_VENUE_GENERIC = set("""
the and center centre theater theatre hall church bar club lounge pub tulsa okla oklahoma usa
united states street ave avenue blvd boulevard road suite park room house cafe café inc art arts
""".split())


def _tokens(s, generic) -> set:
    s = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", (s or "").lower())
    s = s.replace("’", "'")
    out = set()
    for w in re.findall(r"[a-z0-9']+", s):
        w = w.strip("'")
        if w.endswith("'s"):
            w = w[:-2]
        if len(w) >= 3 and not w.isdigit() and w not in generic:
            out.add(w)
    return out


def _name_part(name) -> str:
    # "Silverada @ Cain's Ballroom": the part after @ names the venue, not the show
    return re.split(r"\s@\s", name or "", maxsplit=1)[0]


def _venue_tokens(e, clean_venue) -> set:
    v = " ".join([clean_venue(e.get("venue", "") or ""), e.get("venue", "") or ""])
    at = re.split(r"\s@\s", e.get("name") or "", maxsplit=1)
    if len(at) == 2:
        v += " " + at[1]
    v = re.sub(r"\d{2,5}\s+[NSEW]?\.?\s*\S+.*$", " ", v)  # drop the street address
    return _tokens(v, _VENUE_GENERIC)


def _link(e) -> str:
    u = next((x for x in (e.get("source_urls") or []) if x), "") or (e.get("url") or "")
    return re.sub(r"[?#].*$", "", u.strip().lower()).rstrip("/")


def _start(e, parse_minutes):
    if not has_clock(e.get("time")):
        return None
    m = parse_minutes(e.get("time") or "")
    return None if m is None or m >= 9998 else m


def title_words(e) -> set:
    return _tokens(_name_part(e.get("name")), _GENERIC)


def common_words(rows, n=3) -> set:
    """Title words in n or more different titles this week: an organizer's name ("OKEQ ...") or a kind of event
    ("... Support Group") that many listings share. They never prove two rows are one event."""
    seen = {}
    for e in rows:
        for w in title_words(e):
            seen.setdefault(w, set()).add(norm_name(e.get("name")))
    return {w for w, titles in seen.items() if len(titles) >= n}


_GLUE = frozenset("at the and of with in on by for w".split())


def _all_words(name) -> set:
    # glue words do not count: "Happy Hour at En Fuego" and "En Fuego Happy Hour" are one listing
    return {w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(w) >= 2 and w not in _GLUE}


# Words that name WHO a gathering is for. Two titles that differ by one of these are two events, not one spelled
# two ways: OKEQ's calendar lists "Transgender Men's Support Group (Private Group)" and "Transgender Women's Support
# Group" on the same Wednesday at the same hour, and both the scrape's 0.85 name ratio (scraper/runner._are_similar)
# and this module's same_event (a shared distinctive word, the same room) folded the women's group into the men's,
# so it vanished from the week (2026-12-12 review, round 6).
_AUDIENCE_PAIRS = [
    ("men", "women"), ("man", "woman"), ("male", "female"), ("boys", "girls"), ("boy", "girl"),
    ("gay", "lesbian"), ("youth", "adult"), ("youth", "adults"), ("teen", "adult"), ("teens", "adults"),
    ("junior", "senior"), ("juniors", "seniors"), ("kids", "adults"),
]


def _audience_words(n) -> set:
    return set(re.findall(r"[a-z]+", re.sub(r"[\u2019']s\b", "", (n or "").lower())))


def opposed_audience(name_a, name_b) -> bool:
    """True when one title names one audience and the other its opposite ('Men's' vs 'Women's')."""
    wa, wb = _audience_words(name_a), _audience_words(name_b)
    return any((x in wa and y in wb and y not in wa and x not in wb) or (y in wa and x in wb and x not in wa and y not in wb)
               for x, y in _AUDIENCE_PAIRS)


def same_event(a, b, clean_venue, parse_minutes, common=frozenset()) -> bool:
    """Two rows on the same date that are one event: the W50 pairs, and nothing else.

    * the same title words in another order ("Happy Hour at En Fuego" / "En Fuego Happy Hour");
    * the same page link plus a shared title word (the two "Second Supper" rows);
    * a distinctive title word in both ("Silverada", "Marlowe"), not a word many titles share this week and not a
      word of the venue's own name, with the same venue, or one side with none, or one title naming the other's
      venue ("Silverada @ Cain's Ballroom");
    * a vague untimed listing whose title is just its venue ("Philbrook Festival (Holiday Lights)") and a timed row
      at that venue.
    Two timed rows more than an hour apart are never one event."""
    if opposed_audience(a.get("name"), b.get("name")):
        return False
    ta, tb = _start(a, parse_minutes), _start(b, parse_minutes)
    if ta is not None and tb is not None and abs(ta - tb) > 60:
        return False
    # one source never lists one event twice under two titles at two times ("OKEQ Health Clinic" 9 AM and "OKEQ
    # Senior's" 10 AM are two things the Equality Center runs)
    if ta is not None and tb is not None and ta != tb and a.get("source") and a.get("source") == b.get("source"):
        return False
    wa, wb = _all_words(_name_part(a.get("name"))), _all_words(_name_part(b.get("name")))
    if wa and wa == wb:
        return True
    na, nb = title_words(a), title_words(b)
    va, vb = _venue_tokens(a, clean_venue), _venue_tokens(b, clean_venue)
    pa, pb = norm_name(place(a, clean_venue)), norm_name(place(b, clean_venue))
    same_place = bool(pa and pa == pb) or bool(va & vb)
    org = set((a.get("source") or "").lower().split("_")) | set((b.get("source") or "").lower().split("_"))
    shared = (na & nb) - common - org
    ident = shared - va - vb
    cross = ((na & vb) | (nb & va)) - common
    if _link(a) and _link(a) == _link(b) and (shared or cross):
        return True
    one_empty = not pa or not pb
    if ident and (same_place or cross or one_empty):
        return True
    for vague, other, nv, vv in ((a, b, na, va), (b, a, nb, vb)):
        if _start(vague, parse_minutes) is None and _start(other, parse_minutes) is not None \
                and nv and nv <= vv and same_place:
            return True
    return False


# Listings sites that copy a venue's calendar. Round 8: Songkick's "Silverada @ Cain's Ballroom" beat Cain's own row
# on description length, so the page showed one act of three and linked Songkick, not the venue that sells the show.
AGGREGATORS = re.compile(r"(?:^|\.)(?:songkick\.com|bandsintown\.com|allevents\.in|eventbrite\.[a-z.]+|tulsago\.com|"
                         r"qlist\.app|do918\.com|visittulsa\.com|downtowntulsa\.com|evvnt\.com|"
                         r"thetulsaartsdistrict\.org|ticketmaster\.com|livenation\.com|seatgeek\.com)$", re.I)


def own_record(e) -> int:
    """2 for a row read from the venue's or organizer's own site, 1 from a social page, 0 from a listings site."""
    from urllib.parse import urlparse
    try:
        host = (urlparse(e.get("url") or "").netloc or "").lower()
    except Exception:
        host = ""
    host = host[4:] if host.startswith("www.") else host
    if not host or AGGREGATORS.search(host):
        return 0
    if re.search(r"(?:^|\.)(?:facebook\.com|instagram\.com|fb\.me|meetup\.com)$", host):
        return 1
    return 2


def _quality(e, score, clean_venue):
    """Keep the row a reader can act on: a real start time, a place, the higher score. Before any of that, the record
    from the venue's own site wins over a listings site's copy of it whenever both have a time or both lack one."""
    return (1 if has_clock(e.get("time")) else 0, own_record(e), 1 if place(e, clean_venue) else 0, score(e),
            len((e.get("description") or "") + (e.get("website_description") or "")))


def merge_day(rows, score, clean_venue, parse_minutes, is_off=lambda e: "", common=frozenset()):
    """Merge same-event rows within one day. Returns (kept, merges) where merges lists
    (kept_name, dropped_name) pairs. The kept row borrows a missing time, venue,
    description and link from its twin; a postponed twin marks the kept row postponed."""
    kept, merges = [], []
    for e in rows:
        hit = next((k for k in kept if same_event(k, e, clean_venue, parse_minutes, common)), None)
        if hit is None:
            kept.append(e)
            continue
        win, lose = (e, hit) if _quality(e, score, clean_venue) > _quality(hit, score, clean_venue) else (hit, e)
        for f in ("time", "venue", "location", "description", "website_description", "url", "time_doors"):
            if not (win.get(f) or "").strip() and (lose.get(f) or "").strip():
                win[f] = lose[f]
        # a street address beats an area name ("En Fuego, 229 N Luther King Jr. Blvd" over "Tulsa Arts District")
        addr = lambda r: bool(re.search(r"\d{2,5}\s+[NSEW]?\.?\s*\w", r.get("venue") or ""))
        if addr(lose) and not addr(win):
            win["venue"] = lose["venue"]
        off = is_off(win) or is_off(lose)
        if off and not is_off(win):
            win["_off"] = off
        win.setdefault("_merged_from", []).append(lose.get("name", ""))
        kept[kept.index(hit)] = win
        merges.append((win.get("name", ""), lose.get("name", "")))
    return kept, merges


# ── one card for a multi-day general-interest run ────────────────────────────

_RUN_WORDS = re.compile(r"\b(exhibition|exhibit|installation|gallery hours|farm show|festival|invitational|lights|"
                        r"market|drive|fair|expo|on view|closes)\b", re.I)


def collapse_runs(events_by_day, days, day_dates, today, score):
    """A general-interest run (score 2 or less) on several days at the same hours lists
    once: on today if it runs today, else its next day, else its first day. The card
    says the run ("Thu Dec 10 to Sat Dec 12"). The Tulsa Farm Show (three days) and the
    Pride Invitational (three days) each took three rows of W50's list for one event."""
    runs = {}
    for d in days:
        for e in events_by_day[d]:
            # open hours and untimed runs only: a comedian's Saturday and Sunday shows are two nights out
            if score(e) <= 2 and (not has_clock(e.get("time")) or _RUN_WORDS.search(e.get("name") or "")):
                runs.setdefault(norm_name(e.get("name")), []).append((d, e))
    removed = 0
    for key, lst in runs.items():
        # a day with no time stated is not a different time (the Farm Show's past Thursday row)
        times = {(e.get("time") or "").strip().lower() for _, e in lst} - {""}
        if len(lst) < 2 or len(times) > 1:
            continue
        lst.sort(key=lambda x: day_dates[x[0]])
        future = [x for x in lst if day_dates[x[0]] >= today]
        keep_day, keep = (future or lst)[0]
        if times and not (keep.get("time") or "").strip():
            keep["time"] = next((e.get("time") for _, e in lst if (e.get("time") or "").strip()), "")
        first, last = day_dates[lst[0][0]], day_dates[lst[-1][0]]
        keep["_run"] = (f"{first.strftime('%a %b')} {first.day} to {last.strftime('%a %b')} {last.day}")
        keep["_run_dates"] = sorted({e.get("date", "") for _, e in lst})
        for d, e in lst:
            if e is not keep:
                events_by_day[d] = [x for x in events_by_day[d] if x is not e]
                removed += 1
    return removed


# ── the deck and the list are one set ────────────────────────────────────────

def carry_forward_deck(events, all_rows, deck_rows, week_monday, week_sunday,
                       clean_venue, parse_minutes):
    """Add every deck row (slide_manifest all_shown + featured_by_day) the week file lost.

    `all_rows` is the week file before any filter, so a row the truth pass hid on purpose
    (hide_from_site) is never brought back. A deck row comes back only when no row on its
    date has its name or is the same event under another title. Returns the added rows."""
    have = {}
    for e in all_rows:
        have.setdefault(e.get("date", ""), []).append(e)
    added = []
    for r in deck_rows:
        d = r.get("date", "")
        try:
            dd = datetime.strptime(d, "%Y-%m-%d").date()
        except Exception:
            continue
        if not (week_monday <= dd <= week_sunday):
            continue
        n = norm_name(r.get("name"))
        same_day = have.get(d, [])
        if any(norm_name(x.get("name")) == n for x in same_day):
            continue
        if any(same_event(x, r, clean_venue, parse_minutes) for x in same_day):
            continue
        row = {k: v for k, v in r.items() if k in (
            "name", "date", "time", "venue", "description", "website_description", "source", "url",
            "lgbtq_relevant", "never_feature")}
        row["carried_from"] = "deck"
        events.append(row)
        have.setdefault(d, []).append(row)
        added.append(row)
    return added


# ── lines ────────────────────────────────────────────────────────────────────

_MD = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")


def stale_date_in(sentence, event_date) -> bool:
    """True when a sentence names a month/day before the event's own date ("comes to
    the Circle starting Wed 11/25" on a Dec 9 showing): it was written for another week."""
    try:
        ed = datetime.strptime(event_date or "", "%Y-%m-%d").date()
    except Exception:
        return False
    for m in _MD.finditer(sentence or ""):
        mo, dy = int(m.group(1)), int(m.group(2))
        if not (1 <= mo <= 12 and 1 <= dy <= 31):
            continue
        yr = ed.year
        if m.group(3):
            yr = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
        elif mo > ed.month + 1:
            yr -= 1  # "11/25" read in a January week is last November
        try:
            if date(yr, mo, dy) < ed:
                return True
        except ValueError:
            continue
    return False


# ── open hours listed at their closing time ──────────────────────────────────

_RANGE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])?\.?\s*m?\.?\s*(?:-|\u2013|\u2014|to)\s*"
                    r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\b", re.I)


def _mins(h, m, ap):
    h, m = int(h) % 12, int(m or 0)
    return (h + (12 if ap.lower() == "p" else 0)) * 60 + m


def _fmt(mins):
    h, m = divmod(mins, 60)
    return f"{(h % 12) or 12}:{m:02d} {'PM' if h >= 12 else 'AM'}"


def hours_fix(e, parse_minutes):
    """'Gallery Hours' at Living Arts listed at 4:00 PM while its own line says it is open '12:00 - 4:00 PM' and
    livingarts.org lists '12:00 pm - 4:00 pm' (2026-12-11 review). When a row's start time is the END of an hours
    range its own description states, the row takes the range. Returns the new time or ''."""
    t = (e.get("time") or "").strip()
    if not has_clock(t) or re.search(r"\d\s*(?:-|\u2013|to)\s*\d", t):
        return ""
    start = parse_minutes(t)
    for f in ("description", "website_description"):
        for m in _RANGE.finditer(e.get(f) or ""):
            end = _mins(m.group(4), m.group(5), m.group(6))
            ap1 = m.group(3) or m.group(6)
            beg = _mins(m.group(1), m.group(2), ap1)
            if not m.group(3) and beg > end:  # "12:00 - 4:00 PM": noon, not midnight
                beg = _mins(m.group(1), m.group(2), "a" if m.group(6).lower() == "p" else "p")
            if end == start and beg < end:
                return f"{_fmt(beg)} - {_fmt(end)}"
    return ""


# ── a start time nobody keeps ───────────────────────────────────────────────

_LATE_OK = re.compile(r"\b(bar|club|lounge|pub|tavern|saloon|party|after ?party|afterhours|after hours|dj|rave|drag|"
                      r"eagle|majestic|yellow brick|ybr|dvl|karaoke|dance|nightclub|late night)\b", re.I)


def odd_hour(e, parse_minutes) -> bool:
    """True for a start between 1:00 and 5:59 AM on a row that is not nightlife. Such a time is
    almost always a timezone slip (3:00 AM for a 9:00 AM meditation, read as UTC)."""
    t = (e.get("time") or "").strip()
    if not has_clock(t):
        return False
    m = parse_minutes(t)
    if m is None or not (60 <= m < 360):
        return False
    blob = " ".join(str(e.get(f) or "") for f in ("name", "venue", "location"))
    return not _LATE_OK.search(blob)


# ── round 5 (2026-12-11 second review) ───────────────────────────────────────

# Standing deals and members' own meetings are on the page, in a note, but never counted as events: the review
# found "Lunch Specials at Elgin Park", "Sunday & Monday Bar Special at PRHYME", five restaurant happy hours, a Girl
# Scout troop's meeting, a private support group and a congregation's bylaws vote inside the "144 events".
_DEAL = re.compile(r"\bhappy\s*hours?\b|\b(?:lunch|bar|drink|daily|food|dinner|brunch|weekday)\s+specials?\b", re.I)
_MEMBERS = re.compile(r"\bprivate\s+group\b|\bcongregational\s+meeting\b|\bmembers'?\s+(?:only|meeting)\b|"
                      r"\bbusiness\s+meeting\b", re.I)
_TROOP = re.compile(r"\b(?:girl|boy|cub)?\s*scouts?\s+troop\s+\d+\b|\btroop\s+\d{2,5}\b", re.I)
_ON_WALLS = re.compile(r"^\s*(?:artwork|paintings|photographs|photography)\s+by\b", re.I)


def standing(e, score) -> str:
    """Why a row is a standing deal or a members' own meeting rather than an event a reader can go to, or ''.

    A happy hour is a deal unless the row is LGBTQ+ (Homo Hotel Happy Hour, score 5, is a queer night out)."""
    name = e.get("name") or ""
    if _DEAL.search(name) and score <= 3:
        return "a standing deal"
    if _MEMBERS.search(name):
        return "a private group" if re.search(r"private\s+group", name, re.I) else "a members' meeting"
    if _TROOP.search(name):
        return "a troop's own meeting"
    if _ON_WALLS.search(name):
        return "art on the walls during opening hours"
    return ""


# The voice the enrichment model is told to write in (content/generator.py VOICE_SYS_PROMPT: "sprinkle drag-mother
# terms of endearment (honey, sugar, darling, baby) ... close with a concrete BEST-TIME tip ... always 'you'"). A
# sentence in that voice says nothing a source said; the review counted 15 of 51 row lines like it.
PERSONA = ("honey", "sugar", "darling", "baby", "babe", "sweetie", "hon")
STOCK = (
    "bring a friend or bring nobody", "the kind of plan you can say yes to", "low stakes", "easy exit",
    "nobody's clocking", "nobodys clocking", "no judgment", "no judgement", "modest proposition",
    "test her patience", "for the bold", "worth showing up for", "good odds on", "the sweet spot",
    "no pressure to perform", "reliably satisfying", "actually gathers", "skews curious", "your people",
    "bring your person", "hug you back", "got away from you", "holding it down", "people-watch", "easy win",
    "not every good night", "you won't regret", "thank yourself", "that is the whole assignment",
    "take up space", "let the room come to you", "the only ticket this town",
    # round 6: copy no source wrote ("Chill vibes, good food, friendly crowd", "carols, candlelight warmth",
    # "Last chance to hear Council Oak sing the season home", "room for every question and every doubt")
    "chill vibes", "candlelight warmth", "sing the season home", "feels like home", "every question and every doubt",
    "last chance to",
)
_YOU = re.compile(r"\b(?:you|your|yours|yourself|y'all|ya)\b", re.I)
# an organizer writes as "we" ("Join us for a magical Holiday Market where you'll find..."); the model is told never to
_ORG = re.compile(r"\b(?:we|us|our|ours|we're|we'll|we've)\b", re.I)
_PLAIN = {"Tulsa", "Tulsas", "LGBTQ", "LGBTQIA", "LGBTQ+", "I", "Monday", "Tuesday", "Wednesday", "Thursday",
          "Friday", "Saturday", "Sunday", "January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December", "Christmas", "Holiday", "AM", "PM"}
_CLOCK_TOKEN = re.compile(r"^\d{1,2}(?::\d{2})?(?:am|pm)?$", re.I)


def _norm_words(s) -> str:
    return re.sub(r"[^a-z0-9' ]+", " ", (s or "").lower().replace("’", "'"))


def generator_voice(sent, known=()) -> str:
    """Why a sentence is the enrichment model's voice rather than the source's, or ''.

    persona: a drag-mother endearment (sugar, honey, darling, baby).
    stock:   a phrase the model reuses across unrelated events ("Bring a friend or bring nobody").
    reader:  it talks to the reader ("you", "your") and names nothing a source would: no name, place, act or
             number beyond the event's own title and venue (`known`) and a clock time."""
    s = sent or ""
    words = _norm_words(s)
    toks = set(words.split())
    if any(p in toks for p in PERSONA):
        return "persona"
    flat = " " + " ".join(words.split()) + " "
    if any(" " + " ".join(_norm_words(p).split()) + " " in flat or _norm_words(p).strip() in flat for p in STOCK):
        return "stock"
    if _YOU.search(s) and not _ORG.search(s):
        known_w = {w for k in known for w in _norm_words(k).split()}
        caps = [w for w in re.findall(r"[A-Za-z][A-Za-z'’+&.-]*", s)[1:]
                if w[0].isupper() and w.strip(".").replace("’", "'").replace("'", "") not in _PLAIN
                and w.lower().strip(".") not in known_w]
        nums = [w for w in re.findall(r"\b\d[\w:]*\b", s) if not _CLOCK_TOKEN.match(w)]
        if not caps and not nums:
            return "reader"
    return ""


def lineup_only(sent, known=()) -> bool:
    """'Emo Orchestra and The Spill Canvas at Tulsa Theater.' names the acts and the venue and nothing else: every
    content word is a Capitalized name. Such a line tells the reader nothing the row does not."""
    ws = re.findall(r"[A-Za-z][A-Za-z'’&.-]*", sent or "")
    content = [w for w in ws if w.lower().strip(".") not in {"and", "with", "at", "the", "of", "w", "feat", "featuring",
                                                             "plus", "special", "guest", "guests", "presents", "&", "in"}]
    return bool(content) and all(w[0].isupper() for w in content)


# Links a reader cannot use: a Facebook page asks for a login, a bare Instagram profile shows no dates logged out,
# and a venue's whole calendar index ("exposquare.com/events/") makes the reader find the event again.
def link_rank(u) -> int:
    from urllib.parse import urlparse
    try:
        p = urlparse(u or "")
    except Exception:
        return 9
    if not p.scheme.startswith("http"):
        return 9
    host = p.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    segs = [s for s in p.path.split("/") if s]
    if host.endswith("facebook.com") or host == "fb.me":
        return 3
    if host.endswith("instagram.com"):
        return 1 if segs[:1] in (["p"], ["reel"]) else 4
    if not segs or (len(segs) <= 2 and segs[-1].lower() in {"events", "calendar", "event-calendar", "upcoming-events",
                                                             "shows", "concerts", "entertainment", "whats-on"}):
        return 2
    return 0


def best_link(e) -> str:
    """The most useful of a row's links: a public detail page before a calendar index, a login wall or a bare
    profile. Ties keep the scraper's order (source_urls first, then url)."""
    cands = [u for u in list(e.get("source_urls") or []) + [e.get("url") or ""] if u]
    # a link its own site answers 404 or 410 to is the last resort, after the calendar page the row was read from
    # (data/link_status.json, written by tools/link_check.py at build time; round 6)
    live = [u for u in cands if not is_dead(u)]
    if not live and e.get("listing_page") and not is_dead(e["listing_page"]):
        live = [e["listing_page"]]
    # no calendar page recorded: the calendar the venue's own scraper reads, when the dead link is on that venue's site
    # (round 7: Cain's Ballroom answers 410 for a past show, and two rows' share pages still sent readers there)
    if not live:
        cal = next((c for c in (venue_calendar(u) for u in cands) if c), "")
        if cal and not is_dead(cal):
            live = [cal]
    if not live:
        return ""
    return min(enumerate(live), key=lambda iu: (link_rank(iu[1]), iu[0]))[1]


# Venue names a reader can act on (round 5): "Restaurant (varies" lost its closing bracket to a comma split,
# "Chimera Café212 N Main" glued the address on past an accented letter, and "TulsaGo" is the listings site the
# row was read from, not a place.
LISTING_SITES = re.compile(r"^(?:tulsago|songkick(?: tulsa)?|eventbrite|allevents(?:\.in)?|meetup|facebook|"
                           r"instagram|ticketmaster|do ?tulsa|visit ?tulsa|bandsintown)$", re.I)


def tidy_venue(v) -> str:
    """Balance brackets and drop a listings site's name. 'Restaurant (varies' -> 'Restaurant varies'."""
    v = (v or "").strip()
    if LISTING_SITES.match(v):
        return ""
    if v.count("(") > v.count(")"):
        head, _, tail = v.rpartition("(")
        tail = tail.split(",")[0].strip()
        v = f"{head.strip()} {tail}".strip() if re.match(r"^varies\b", tail, re.I) else head.strip()
    return v.strip(" ,")


_VENUE_SKIP = re.compile(r"^(?:online|on zoom|zoom|virtual|tba|tbd|various|varies)\b|\bvaries\b|online, on zoom|"
                         r"not posted", re.I)
_VENUE_NOISE = {"the", "outside", "church", "ucc", "inc", "at", "of", "tulsa", "ok", "okla", "oklahoma"}


def venue_key(name) -> str:
    """One key per real place: 'Fellowship Congregational Church' and 'Fellowship Congregational UCC' (one church at
    2900 S Harvard), 'BOK Center' and 'Outside BOK Center'. '' for no place (Online, varies, not posted)."""
    n = (name or "").strip()
    if not n or _VENUE_SKIP.search(n):
        return ""
    words = [w for w in re.sub(r"[^a-z0-9& ]+", " ", n.lower()).split() if w not in _VENUE_NOISE]
    return " ".join(words)


# A weekly listing typed into our own config (community_groups, recurring) yields to the venue's own dated post for
# that night: the club's Dec 10 post names "Merry Christmas Mommie Dearest" at 9:30 and 11 PM, and the page also
# listed the standing "DRAGNIFICENT!" in the same slot (round 5).
STANDING_SOURCES = {"recurring", "community_groups", "bars"}


def yields_to_dated(rows, clean_venue, parse_minutes):
    """[(standing_row, dated_row)] for each standing row whose venue posted a different dated event that night,
    starting within two hours of it. By day a place runs one thing after another, so there only the same half hour counts: a book club
    at 1 PM had taken the 11 AM church service off January 10 (found in a rehearsal, 2026-12-31)."""
    out = []
    for a in rows:
        if a.get("source") not in STANDING_SOURCES:
            continue
        va = _venue_tokens(a, clean_venue)
        sa = _start(a, parse_minutes)
        for b in rows:
            if b is a or b.get("source") in STANDING_SOURCES or b.get("date") != a.get("date"):
                continue
            vb = _venue_tokens(b, clean_venue)
            sb = _start(b, parse_minutes)
            if va and vb and va & vb and sa is not None and sb is not None and abs(sa - sb) <= (120 if sa >= 17 * 60 else 30):
                out.append((a, b))
                break
    return out


_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"]


def note_time(e, format_time) -> str:
    """'6:30 to 8:30 PM' for a note line: the range a calendar's own header gives for the row's date ('December 10,
    2026 | 6:30 pm - 8:30 pm', OKEQ), else the row's own clock time, else ''. Round 8: the MAST note said OKEQ's
    calendar gives the time and printed none."""
    m = next((x for x in (_CAL_HEAD.match(str(e.get(f) or "")) for f in ("calendar_head", "description", "source_description"))
              if x), None)
    if m:
        try:
            d = datetime.strptime(re.sub(r"\s+", " ", m.group(0).split("|")[0].strip().rstrip(",")), "%B %d, %Y")
            same = d.strftime("%Y-%m-%d") == (e.get("date") or "")
        except ValueError:
            same = False
        rng = re.findall(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?", m.group(0).split("|", 1)[1], re.I)
        if same and rng:
            fmt = lambda h, mm: f"{int(h)}:{mm or '00'}"
            if len(rng) == 2:
                (h1, m1, a1), (h2, m2, a2) = rng
                s1 = fmt(h1, m1) + ("" if a1.lower() == a2.lower() else f" {a1.upper()}M")
                return f"{s1} to {fmt(h2, m2)} {a2.upper()}M"
            h1, m1, a1 = rng[0]
            return f"{fmt(h1, m1)} {a1.upper()}M"
    t = (e.get("time") or "").strip()
    hour, ampm = format_time(t) if t else ("", "")
    if not hour:
        return ""
    end = re.search(r"(?:-|\u2013|\bto\b)\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\.?)\s*$", t, re.I)
    if end:
        h2, a2 = format_time(end.group(1))
        if h2:
            return (f"{hour}" + ("" if ampm == a2 else f" {ampm}") + f" to {h2} {a2}").strip()
    return f"{hour} {ampm}".strip()


def month_note(name, iso, text="") -> str:
    """'Meets Sun Dec 13 to discuss the November book' when a '<Month> meeting' title keeps a month that is not the
    event's own because its source says so ('discuss our November book', round 8: the Tulsa Page Turners' Dec 13
    meetup is titled 'November Meeting' on Meetup). '' otherwise."""
    try:
        d = datetime.strptime(iso or "", "%Y-%m-%d")
    except ValueError:
        return ""
    m = re.search(r"\b(" + "|".join(_MONTHS) + r")\s+(meeting|meetup)\b", name or "", re.I)
    if not m or _MONTHS.index(m.group(1).lower()) + 1 == d.month:
        return ""
    mon = m.group(1).capitalize()
    when = f"{d.strftime('%a %b')} {d.day}"
    if re.search(r"\b" + mon + r"\s+book\b", text or "", re.I):
        return f"Meets {when} to discuss the {mon} book"
    if re.search(r"\b" + mon + r"\b", text or "", re.I):
        return f"The {mon} meeting, held {when}"
    return ""


def month_fixed_title(name, iso, text="") -> str:
    """'Tulsa Book Club: November Meeting' on Dec 13 -> 'Tulsa Book Club: December meeting'. Only a '<Month>
    meeting' whose month is not the event's own month changes; everything else is returned as is.

    The source's month stays when the row's own words name it (`text`, its description): the book club's Dec 13
    meeting "discuss[es] our November book", so "December Meeting" over that line contradicted it and the share page
    still said "November Meeting" (round 6). The source's title is the one to keep."""
    try:
        mon = datetime.strptime(iso or "", "%Y-%m-%d").month
    except ValueError:
        return name or ""
    m = re.search(r"\b(" + "|".join(_MONTHS) + r")\s+(meeting|meetup)\b", name or "", re.I)
    if not m or _MONTHS.index(m.group(1).lower()) + 1 == mon:
        return name or ""
    if re.search(r"\b" + m.group(1) + r"\b", text or "", re.I):
        return name or ""
    return (name[:m.start()] + _MONTHS[mon - 1].capitalize() + " " + m.group(2).lower() + name[m.end():]).strip()


def fold_showtimes(rows, clean_venue, parse_minutes):
    """One row per event per day: Rose Rock's 2:00 and 7:00 PM Saturday showings, or a drag brunch's two seatings,
    become one row whose `shows` lists every start. The earliest row is kept. Returns the folded-away rows."""
    groups, order = {}, []
    for e in rows:
        st = _start(e, parse_minutes)
        k = (norm_name(e.get("name")), e.get("date"), frozenset(_venue_tokens(e, clean_venue)))
        if st is None or not k[0]:
            order.append([e])
            continue
        if k not in groups:
            groups[k] = []
            order.append(groups[k])
        groups[k].append(e)
    keep, gone = [], []
    for g in order:
        if len(g) == 1:
            keep.append(g[0])
            continue
        g = sorted(g, key=lambda x: _start(x, parse_minutes))
        head = g[0]
        times = []
        for x in g:
            for t in (x.get("shows") or [x.get("time")]):
                t = (t or "").strip()
                if t and t not in times:
                    times.append(t)
        head["shows"] = sorted(times, key=lambda t: parse_minutes(t) if parse_minutes(t) is not None else 9999)
        keep.append(head)
        gone += g[1:]
    rows[:] = keep
    return gone


# The queer bars the scrapers read every week (config.TRUE_GAY_BAR_VENUES). A week with no dated night from one
# is worth saying out loud (round 5: Yellow Brick Road's posts were all image flyers and gave no dated event, and
# the page said nothing, so a reader could not tell "nothing on" from "we missed it").
QUEER_BARS = [("Yellow Brick Road", r"yellow brick|\bybr\b|2630 e\.? 15th"),
              ("Club Majestic", r"club majestic|majestic tulsa|124 n\.? boston"),
              ("Tulsa Eagle", r"tulsa eagle|133[08] e\.? 3rd"),
              ("Pump Bar", r"pump bar|602 s(?:outh|\.)? lewis"),
              # named in the flamingo key's four-flamingo rule, so a week without it is said too (round 6)
              ("DVL Club & Lounge", r"\bdvl\b")]


def quiet_bars(rows) -> list:
    """['Yellow Brick Road: no dated event this week in what we could read from it.'] for each tracked queer bar
    with no row on the list."""
    out = []
    for name, rx in QUEER_BARS:
        if not any(re.search(rx, " ".join(str(e.get(f) or "") for f in ("venue", "location", "name")), re.I)
                   for e in rows):
            out.append(f"{name}: no dated event this week in what we could read from it.")
    return out


_SHOW_T = r"(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)"
_SHOWS = re.compile(r"\b(?:two|2)\s+show(?:time)?s\b[^.!?]{0,20}?" + _SHOW_T + r"\s*(?:&|and|,)\s*" + _SHOW_T, re.I)


def showtimes(text) -> list:
    """['9:30 PM', '11:00 PM'] when the source names two shows ("There are 2 Showtimes, at 9:30pm and 11pm", "two
    shows: 11am & 1:30pm"), else []. Round 5: both nights listed one time and the second show was nowhere."""
    m = _SHOWS.search(text or "")
    if not m:
        return []
    out = []
    for t in m.groups():
        t = re.sub(r"[\s.]", "", t.lower())
        hh, _, rest = t.partition(":")
        mm = rest[:2] if rest else "00"
        out.append(f"{int(re.sub(r'[ap]m', '', hh))}:{mm} {'AM' if t.endswith('am') else 'PM'}")
    return out


# ── round 6 (2026-12-12 review) ──────────────────────────────────────────────

_T = r"(\d{1,2})(?::(\d{2}))?\s*(?:([ap])\.?\s*m\.?)?"
_DOORS = re.compile(r"\bdoors?\s+(?:open\s+)?(?:at\s+)?" + _T + r"[^.!?]{0,40}?\bshow(?:\s+(?:starts?|begins?|time))?\s+"
                    r"(?:at\s+|is\s+at\s+)?" + _T, re.I)


def doors_fix(e, parse_minutes):
    """('7:30 PM', '7:00 PM') when a row lists its doors time as its start and its own source says when the show
    begins, else ('', ''). OKEQ's calendar gives They Have Five Dreams 7:00 pm, and its entry says "Doors open at 7
    and show at 7:30" (round 6: the page listed 7 PM). The row's start becomes the show; the doors time goes on a
    tag. Read from the source's own words (source_description) before our copy of them."""
    t = (e.get("time") or "").strip()
    if not has_clock(t) or re.search(r"\d\s*(?:-|\u2013|to)\s*\d", t):
        return "", ""
    start = parse_minutes(t)
    if start is None or start >= 9998:
        return "", ""
    for f in ("source_description", "description", "website_description"):
        m = _DOORS.search(e.get(f) or "")
        if not m:
            continue
        ap = (m.group(3) or m.group(6) or ("p" if start >= 720 else "a")).lower()
        doors = _mins(m.group(1), m.group(2), m.group(3) or ap)
        show = _mins(m.group(4), m.group(5), m.group(6) or ap)
        if doors == start and 0 < show - doors <= 180:
            return _fmt(show), _fmt(doors)
    return "", ""


def _bare_venue(v):
    """'Bob Dylan Center116 Reconciliation Way, Tulsa' -> 'Bob Dylan Center' (the place, without a glued address)."""
    v = (v or "").split(",")[0]
    m = re.match(r"^(.*?(?:[^\W\d_]|\)))(\d{2,5}\s+[NSEW]?\.?\s*\S.*)$", v)
    return (m.group(1) if m else v).strip()


def venue_in_title(name, venue, at_form=True) -> str:
    """'Emo Orchestra @ Tulsa Theater' over the venue 'Tulsa Theater' -> 'Emo Orchestra'. A listings site (Songkick)
    writes the venue into the title, and the row already says it on the next line (round 6: six rows). Only a tail
    that names the row's own venue is cut; '' when nothing changes.

    Round 8: the Tulsa Arts District's calendar does the same with ' at ' ('... an outdoor installation at Tulsa
    Artist Fellowship', 'Happy Hour at in the raw vū'), and a share text then read '... at Tulsa Artist Fellowship |
    at Tulsa Artist Fellowship'. A ' at ' tail is cut only when it is the row's own venue, word for word."""
    m = re.match(r"^(.{3,}?)\s+@\s+(.+)$", name or "")
    if m:
        tail, place = venue_key(m.group(2)), venue_key(venue)
        if tail and place and (tail == place or tail in place or place in tail):
            return m.group(1).strip()
        return ""
    bare = _bare_venue(venue)
    if not at_form:  # a note line prints no venue of its own, so it keeps the title's ' at <venue>'
        return ""
    # ' - Tulsa VFW - 01/09/27' over VFW Post 577: every word of the tail that isn't the town is the venue's (2026-12-31)
    m = re.match(r"^(.{3,}?)\s+[-\u2013|]\s+([^\d\u2013|]{3,40}?)(?:\s+-\s+\d{1,2}/\d{1,2}(?:/\d{2,4})?)?$", name or "")
    said = set(re.findall(r"[a-z0-9]+", (m.group(2) if m else "").lower())) - {"tulsa", "ok", "oklahoma", "the", "at", "in", "live"}
    if said and said <= set(re.findall(r"[a-z0-9]+", (venue or "").lower())):
        return m.group(1).strip()
    m = re.match(r"^(.{3,}?)\s+at\s+(.+?)[.!]?$", name or "", re.I)
    if m and bare and len(bare) >= 4 and venue_key(m.group(2)) == venue_key(bare):
        return m.group(1).strip()
    return ""


_DESCRIPTOR = re.compile(r"^([^a-z]{6,}?)\s+(an?)\s+([a-z][a-z ,'\-]{3,40})$")


def title_descriptor(name) -> tuple:
    """('ADAM DAVIS: BROTHERS IN LIFE & THE ARENA', 'Outdoor installation') for a capitalized title the calendar ran
    into a lowercase description of the work ('... THE ARENA an outdoor installation', round 8). ('', '') else."""
    m = _DESCRIPTOR.match((name or "").strip())
    if not m:
        return "", ""
    return m.group(1).strip(), m.group(3).strip().capitalize()


_QUOTED = re.compile(r"^[\u201c\"']\s*(.+?)\s*[\u201d\"']$")


def exhibit_bundle(name, venue) -> str:
    """'Permanent Exhibits and “Thin Wild Mercury: Dylan 1966” + “Face Value”' at the Bob Dylan Center -> 'Bob Dylan
    Center: Thin Wild Mercury, Face Value and the permanent exhibits'. A calendar entry that strings several shows
    into one title reads as one long name (round 8); the names stay, the venue leads. '' when it is not a bundle."""
    n = (name or "").strip()
    if "+" not in n:
        return ""
    parts = [x.strip() for x in re.split(r"\s+(?:\+|and)\s+", n) if x.strip()]
    quoted = [_QUOTED.match(x) for x in parts]
    names = [q.group(1).split(":")[0].strip() for q in quoted if q]
    rest = [x for x, q in zip(parts, quoted) if not q]
    bare = _bare_venue(venue)
    if len(parts) < 3 or len(names) < 2 or not bare or any(not re.match(r"(?i)^(?:the\s+)?permanent\s+exhibits?$", x) for x in rest):
        return ""
    tail = ["the permanent exhibits"] if rest else []
    items = names + tail
    return f"{bare}: " + ", ".join(items[:-1]) + " and " + items[-1]


_DEAL_HEAD = re.compile(r"^(happy hour|lunch specials?|bar specials?|drink specials?|brunch specials?)\s*:\s*(.{20,})$", re.I)


def deal_parts(name, venue) -> tuple:
    """('Happy Hour', '$1 off glass of wine & local beers, $4.50 mules and 1/2 price apps with any bar purchase') for a
    standing deal whose calendar title is the whole offer, with its venue on the end (round 8: the note read 'Happy
    Hour: $1 off ... AND 1/2 price apps with any bar…'). The title alone when there is no offer in it."""
    n = venue_in_title(name, venue) or (name or "").strip()
    m = _DEAL_HEAD.match(n)
    if not m:
        return n, ""
    offer = re.sub(r"\s+[\u2013\u2014-]\s+", ", ", m.group(2)).rstrip("!. ")
    # a shouted joining word inside an otherwise lowercase offer ("mules AND 1/2 price apps")
    offer = re.sub(r"\b(AND|OR|WITH|THE|PLUS)\b", lambda x: x.group(1).lower(), offer)
    return m.group(1).title() if m.group(1).islower() else m.group(1), offer


_TITLE_NOTE = re.compile(r"^(.{6,}?)\s+(closes|closing|ends|opens)\s+(monday|tuesday|wednesday|thursday|friday|saturday|"
                         r"sunday|today|tonight|tomorrow)$", re.I)


def title_note(name) -> tuple:
    """('UTulsa Alumni Exhibition', 'Closes Thursday') for a calendar title that carries a news line ('UTulsa Alumni
    Exhibition closes Thursday', round 6: a detail used as a title). ('', '') when the title is only a title."""
    m = _TITLE_NOTE.match((name or "").strip())
    if not m:
        return "", ""
    return m.group(1).strip(), f"{m.group(2).capitalize()} {m.group(3).capitalize()}"


# A build-time link check (tools/link_check.py) writes data/link_status.json: {url: {"status": 404, "checked": ...}}.
# A link the source page itself answers 404 or 410 to is never the row's link while another one is left (round 6:
# Prime Timers and Yuletide Market linked 404 pages, three Cain's Ballroom rows 410s). Any other answer, a 403 from
# a bot wall included, says nothing about the page and leaves the link alone.
_LINK_STATUS = None
DEAD = (404, 410)


def link_status(path=None) -> dict:
    global _LINK_STATUS
    if path is not None or _LINK_STATUS is None:
        import json, os
        p = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "link_status.json")
        try:
            _LINK_STATUS = json.load(open(p, encoding="utf-8"))
        except Exception:
            _LINK_STATUS = {}
    return _LINK_STATUS


_SPEC_PAGES = None


def venue_calendar(u) -> str:
    """The calendar page a venue's scraper reads (data/rendered_site_specs.json) when `u` is on that venue's site:
    https://www.cainsballroom.com/event/modest-mouse/... -> https://cainsballroom.com/events/. '' when no spec matches."""
    global _SPEC_PAGES
    import json, os
    from urllib.parse import urlparse
    if _SPEC_PAGES is None:
        _SPEC_PAGES = {}
        try:
            raw = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data",
                                              "rendered_site_specs.json"), encoding="utf-8"))
            specs = raw if isinstance(raw, list) else (raw.get("sites") or raw.get("specs") or [])
            for sp in specs:
                if isinstance(sp, dict) and (sp.get("url") or "").startswith("http"):
                    _SPEC_PAGES.setdefault(re.sub(r"^www\.", "", urlparse(sp["url"]).netloc.lower()), sp["url"])
        except Exception:
            pass
    host = re.sub(r"^www\.", "", urlparse(u or "").netloc.lower())
    cal = _SPEC_PAGES.get(host, "")
    return "" if not cal or cal.rstrip("/") == (u or "").rstrip("/") else cal


def is_dead(u, status=None) -> bool:
    """A 404 or 410, or a domain that now serves a parking page (round 8: clubmajestic.com redirects to a
    domain-for-sale lander, tools/link_check.page_is_parked)."""
    st = (status if status is not None else link_status()).get(u or "") or {}
    return st.get("status") in DEAD or st.get("parked") is True


def page_cancelled(e, status=None) -> bool:
    """True when the row's own event page says the event is cancelled (tools/link_check.py reads its schema.org
    eventStatus). Such a row is not on the page at all: the canceled Meetup outing to the Christmas parade would
    otherwise merge into the parade's own row and mark the parade itself called off (round 7).
    A row already marked "(Cancelled)" stays for the "Called off this week" note: when its ticket page confirmed it, the line about the
    New Year's Eve bar crawl fell off the page on New Year's Eve (2026-12-31)."""
    from tools.home_v2 import _off_tag
    if _off_tag(e.get("name") or "")[0]:
        return False
    st = status if status is not None else link_status()
    own = [u for u in [e.get("url") or ""] + list(e.get("source_urls") or []) if u]
    return bool(own) and (st.get(own[0]) or {}).get("cancelled") is True


_UNPLACED = re.compile(r"^\s*location\s+(?:emailed|sent|shared|not posted|to be announced|tba)\b", re.I)


def unplaced(e) -> bool:
    """True for a row whose source has not posted its place yet ("Location emailed after registration (earlier
    sessions met in Oklahoma City)"). It is not an event in Tulsa this week and not one elsewhere either (round 6).
    Also a calendar entry that is a bare title and a time with no room (round 7: OKEQ's "MAST", Dec 10, which
    tools/refresh_week_rows.py marks place_unposted)."""
    return bool(e.get("place_unposted")) or bool(_UNPLACED.match(e.get("venue") or ""))


def by_appointment(e, why: str = "") -> bool:
    """True for a session booked one to one, not held at a place on a date ("(Off-site) Fair Housing: Legal Aid
    Services of Oklahoma": "not held on site ... reach out to schedule a time"). It used to drop off the page; it is a
    real service OKEQ lists, so it gets a note (round 7)."""
    return (why or "").startswith("by appointment")


_PHONE = re.compile(r"\(?\b(\d{3})\)?[\s.-]?(\d{3})-(\d{4})\b")


def appointment_note(e) -> str:
    """'By appointment, not held at the Equality Center. Call 918-238-1650 to book.' from the row's own source
    words; each clause only when the source says it."""
    sd = " ".join(str(e.get(f) or "") for f in ("source_description", "description"))
    bits = ["By appointment"]
    if re.search(r"not held on[- ]site at the (?:Dennis R\.? Neill )?Equality Center", sd, re.I):
        bits[0] += ", not held at the Equality Center"
    m = _PHONE.search(sd)
    out = bits[0] + "."
    if m:
        out += f" Call {m.group(1)}-{m.group(2)}-{m.group(3)} to book."
    return out


# OKEQ's calendar puts its own header in front of an entry's text: "December 11, 2026 | 6:00 pm - 9:30 pm Event Center
# ...". For Rose Rock's shows that header contradicts the theatre's own 7:00 PM, and it is metadata, not copy.
_CAL_HEAD = re.compile(r"^\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},\s*\d{4}\s*\|\s*"
                       r"\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?(?:\s*[-\u2013]\s*\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)?\s*", re.I)
# the room and the crowd, the details a model fills in when the source never gave them: "grab a seat near the circle,
# that's where the best side chats happen" (round 7, the book club's copy; JKPC's page says nothing of the room)
_SETTING = re.compile(r"\b(circle|seats?|seating|front row|back row|corner|patio|tables?|stage|lines?|parking|"
                      r"side chats?|booths?|bar stools?)\b", re.I)
# the rules of the night, which a model states as fact when the source never did (round 8: "the only homework at this
# book club is showing up, reading is strictly optional" and "less about finishing the book", while John Knox's page
# says "Whether you've read every page or are just curious to listen, you are welcome"). A sentence with one of these
# words comes out unless the source text uses the same word.
_CLAIMS = re.compile(r"\b(optional|homework|required|mandatory|free|no cover|cover charge|rsvp|tickets?|all ages|"
                     r"21\+|18\+|dress code|byob|reservations?|sign[- ]?ups?|cash only|"
                     r"finish(?:ing|ed)? the book|crack(?:ed)? the spine|nobody'?s checking|no one'?s checking)\b", re.I)


def supported_copy(e, text, source=None) -> str:
    """text with what its source does not support taken out, the voice left alone (round 7):

    * a calendar's own header line in front of the copy ("December 11, 2026 | 6:00 pm - 9:30 pm Event Center"),
      which states the calendar's time, not the row's;
    * in model-written copy (voice_source "llm", or a `source` given), each sentence that describes the room or the
      crowd in words the source text never uses.

    `source` is the text the copy was written from; by default the row's source_description."""
    t = (text or "").strip()
    sd = (e.get("source_description") or "").strip()
    if _CAL_HEAD.match(t):
        t = t[t.find(sd[:60]):] if sd and sd[:60] in t else _CAL_HEAD.sub("", t)
    if source is None and e.get("voice_source") != "llm":
        return t
    src = (source if source is not None else sd).lower()
    checked = e.get("own_line") or ""   # written from the event's own page and checked against it (tools/own_lines.py, 2026-12-30)
    keep = [x for x in re.split(r"(?<=[.!?])\s+", t)
            if x in checked or not any(m.group(1).lower() not in src for rx in (_SETTING, _CLAIMS) for m in rx.finditer(x))]
    return " ".join(keep).strip()


def first_timer_note(e) -> str:
    """'First visit: an interview first; call 918-743-4297' when the group's own calendar entry says a first-time
    interview comes before the first meeting (OKEQ's Gender, Non-binary, Trans Men's and Trans Women's groups;
    round 7). '' otherwise. The phone and the 30-minutes-early line appear only when that entry gives them."""
    sd = e.get("source_description") or e.get("description") or ""
    if not re.search(r"first[- ]time interview", sd, re.I):
        return ""
    out = "First visit: an interview first"
    if re.search(r"30 minutes (?:ahead|early|before)", sd, re.I):
        out += ", come 30 minutes early"
    m = re.search(r"(?:contact|call)\s+" + _PHONE.pattern, sd, re.I)
    if m:
        out += f"; call {m.group(1)}-{m.group(2)}-{m.group(3)}"
    return out
