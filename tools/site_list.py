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
    """The place a reader would go: the cleaned venue, else the cleaned location."""
    return (clean_venue(e.get("venue", "") or "") or clean_venue(e.get("location", "") or "")).strip()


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


def _quality(e, score, clean_venue):
    """Keep the row a reader can act on: a real start time, a place, the higher score."""
    return (1 if has_clock(e.get("time")) else 0, 1 if place(e, clean_venue) else 0, score(e),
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
        for f in ("time", "venue", "location", "description", "website_description", "url"):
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
