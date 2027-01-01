"""The week's specials: what doesn't happen every week, best first, five at most (2026-12-30).

The owner: "I want to highlight special events first and foremost as primary events, and then just fill in the gaps with
any repeating events ... our reels are just going to look the same every week". One rule, read by the Reel, the slides,
the home page, the daily story and preflight, so they never disagree.

Every special carries a label a reader can check on the event's own page:
  1  Opening night (a dated run), Season premiere or finale (of a weekly watch party or league), One night only (One day only before 5pm), Once a year, New theme (a themed show whose theme we have not listed before)
  2  Closes <day> (the run says when it ends), Last date on sale
  3  Once a month, First / Night 2 / Last of N nights, New on the list (we have not listed it in eight weeks, and nothing proves it is one night only)
Everything that is on every week is a regular night: it never goes in the Reel or on the cover, never leads a day while a
special is free, and where it fills a gap it says so ("Every Friday"). A service, a support meeting, a memorial, an
online event, and filler that is neither gay nor a real citywide event are never picks.

History is the last 8 weeks' lists (data/events/<week>_all.json); what is ahead is data/upcoming_events.json.
data/specials/<week>.json, written by hand, wins over the rule:
  {"hook": [...], "items": [{"date", "name", "title", "tag", "time", "venue", "price", "short"}]}

    python tools/specials.py --week 2026-W53            what the week's specials are
    python tools/specials.py --week 2026-W53 --check    also check the hand file, if any; exit 2 if it breaks a rule
    python tools/specials.py --selftest
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import eotw_selector as ES  # noqa: E402

DATA = ROOT / "data"
MOST, FEWEST, SHORT_MAX, HISTORY_WEEKS = 5, 3, 62, 8
NOT_A_NIGHT_OUT = re.compile(r"\b(zoom|online|virtual|webinar|live\s?stream|support|group|therapy|clinic|meeting|meditation|storytime|story time|toddlers?|kids|seniors?|senior's)\b|cancel|postpon", re.I)
# fine to list, never a pick: services, classes, rehearsals and free-goods days
LOW_KEY = re.compile(r"\b(town hall|meditat\w*|committee|worship|sunday service|class|workshop|testing|rainbow harvest|second supper|rehearsal|auditions?|teens?|youth|master\s?class)\b", re.I)
# quiet company: never one of the week's five, but a monthly one leads a day whose only rivals are on every week
QUIET = re.compile(r"\b(networking|business alliance|eba|mixer|journal\w*|circle(?! cinema)|discussion|book club|canasta|clubhouse|ttrpgs?|bowling)\b", re.I)
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_MONTHLY = re.compile(rf"\b(monthly|(?:every|each) month|once a month|(?:first|second|third|fourth|last|1st|2nd|3rd|4th)\s+{_DAY}s?(?!\s+of\s+(?:the\s+)?(?:run|show)))\b", re.I)
_REPEATS = re.compile(rf"\b(weekly|nightly|every\s+(?:week|night|other|{_DAY})|each\s+(?:week|{_DAY})|{_DAY}s\b|(?:join us|back) every|the last one of|this week's|as always)", re.I)
# neither once a month nor every week: The Max's drag shows are on the first and third Wednesday, under the name "Power Up Wednesdays"
_TWICE = re.compile(rf"\b(?:1st|first|2nd|second)\s*(?:and|&|\+)\s*(?:the\s+)?(?:3rd|third|4th|fourth)\s+{_DAY}s?\b|\btwice (?:a|each|every) month\b", re.I)
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_UNTIL = re.compile(rf"\b(?:through|thru|until|closes|closing)\s+(?:{_DAY},?\s+)?({_MONTHS})[a-z]*\.?\s+(\d{{1,2}})\b", re.I)
_RUNS = re.compile(rf"\b(opening night|closing night|(?:through|thru|until)\s+(?:{_MONTHS})[a-z]*\.?\s+\d|runs?\s+(?:from\s+)?(?:{_MONTHS})[a-z]*\.?\s+\d)", re.I)
THEMED_SHOW = re.compile(r"drag\s+brunch|dinner\s*(?:&|and)\s*drag|drag\s+sing(?:-?\s?a-?\s?long)?|drag\s+lunch", re.I)
_NOT_THEME = set("the a an and of at in on by with w for to drag brunch dinner sing along singalong lunch show shows presented presents present elote elotes cafe catering tulsa "
                 "jan january feb february mar march apr april may jun june jul july aug august sep sept september oct october nov november dec december "
                 "st nd rd th all ages".split())
TIER = {"Opening night": 1, "Opening week": 1, "Season premiere": 1, "Season finale": 1, "One night only": 1, "One day only": 1, "New theme": 1.5, "Once a year": 1, "Last date on sale": 2, "Once a month": 3, "New on the list": 3}
# "One night only" is a promise to a reader, so it needs proof: the listing's own words, a ticket for one date, or the same
# venue's calendar read a week past it without the event coming back. Not being on our list before is no proof (2026-12-30).
# A holiday party on the holiday itself needs no other proof, and "12th Annual" says once a year in its own words.
_ON_ITS_DAY = [(re.compile(r"\bnye\b|\bnew year", re.I), {(12, 31), (1, 1)}), (re.compile(r"\bhalloween\b", re.I), {(10, 31)}), (re.compile(r"\bvalentine", re.I), {(2, 14)}),
               (re.compile(r"\b(?:fourth|4th) of july\b|\bindependence day\b", re.I), {(7, 4)}), (re.compile(r"\bst\.? patrick", re.I), {(3, 17)}), (re.compile(r"\bchristmas (?:eve|day)\b", re.I), {(12, 24), (12, 25)})]
_ANNUAL = re.compile(r"\bannual\b|\bonce a year\b", re.I)
_PREMIERE = re.compile(r"\bseason(?: \d+)? (?:premiere|opener|finale)\b", re.I)   # the one night of a weekly thing that isn't like the others
_NTH_ANNUAL = re.compile(r"\b\d+(?:st|nd|rd|th)\s+annual\b", re.I)
_SAYS_ONE = re.compile(r"\bone[- ]night[- ]only\b|\bfor one night\b|\bone show only\b", re.I)
_TICKET = re.compile(r"eventbrite\.|ticketmaster\.|etix\.|tickettailor\.|showpass\.|\baxs\.com|ticketweb\.|prekindle\.|universe\.com|seetickets\.|stubwire\.|//tickets?\.|/tickets?/", re.I)


def tier_of(label: str) -> int:
    if label.startswith("Closes "):
        return 2
    if label.startswith("First of "):
        return 3
    # the later nights of a short run lead a day only when nothing else is special there, so one show isn't boxed twice
    if label.startswith("Last of "):
        return 3.5
    if label.startswith(("Night ", "Day ")):
        return 4
    return TIER.get(label, 9)


def monday_of(week: str) -> date:
    y, w = week.split("-W")
    return date.fromisocalendar(int(y), int(w), 1)


def week_key(day: date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def _day(s):
    try:
        return datetime.strptime(s or "", "%Y-%m-%d").date()
    except ValueError:
        return None


def _rows(path: Path) -> list:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    d = d.get("events", []) if isinstance(d, dict) else d
    return [e for e in d if isinstance(e, dict) and e.get("name")]


def said(e) -> str:
    """The event's own words. The voice copy is ours, so it is never read as evidence."""
    keys = ("name", "source_description") if e.get("source_description") else ("name", "description")
    if e.get("voice_passed") and not e.get("source_description"):
        keys = ("name",)
    return " ".join(str(e.get(k) or "") for k in keys)


def theme_of(name: str) -> str:
    """'It's Britney, Brunch! - Elote's Drag Brunch' -> 'britney brunch' ('' when the show has no named theme)."""
    if not THEMED_SHOW.search(name or ""):
        return ""
    rest = THEMED_SHOW.sub(" ", name.replace("\u2019", "'")).lower().replace("'s", "")
    words = [w for w in re.findall(r"[a-z]+", rest) if w not in _NOT_THEME and len(w) > 1]
    return " ".join(sorted(set(words)))


_STAGE_HOUSE = re.compile(r"(?i)\bperforming arts center\b|\bPAC\b|\bplayhouse\b|\btheat(?:re|er) tulsa\b")


def stage(e) -> bool:
    """A play, a musical, a ballet, an opera: something that runs."""
    from scraper.welcome import is_stage_production
    return is_stage_production(e) or bool(_STAGE_HOUSE.search(f"{e.get('venue', '')} {e.get('name', '')}"))


def citywide(e) -> bool:
    try:
        from scraper.welcome import earns_slide_without_being_gay
        return bool(earns_slide_without_being_gay(e)) or stage(e)
    except ImportError:
        return False


def gay(e) -> bool:
    """Queer in itself or at a queer place. The scraper's lgbtq_relevant flag is on nearly every row, so it says nothing."""
    if ES._is_drag_racing(e):
        return False
    return (ES._is_hh(e) or ES._is_council(e) or ES._is_drag(e) or ES._is_queer_perf(e) or ES._is_lgbtq_strict(e)
            or bool(re.search(r"(?i)\bhot ?mess\b", e.get("name") or "")))   # the LGBTQ+ sports league: its posts never say so


def relevant(e) -> bool:
    """Not filler: gay, or a real citywide event."""
    return gay(e) or citywide(e)


def venue_name(e) -> str:
    from tools.weekly_reel import short_venue
    # "The Campbell Hotel (Renaissance Square Event Center)" took two lines on the cover: the room stays on the list and off the slide
    return re.sub(r"(?<=\w{4} \w{4}) Tulsa$", "", re.sub(r"(?<=\S)\s+\([^()]*\)\s*$", "", short_venue(e.get("venue") or "")))


# What sort of evening it is (2026-12-31, the owner: "it looks like we're still just posting bar events"). His yes the same day: one bar or
# party at most among a day's three. So the week's five never announce two for one day either.
GAY_BAR = re.compile(r"tulsa eagle|club majestic|yellow brick road|\bybr\b|\bdvl\b|renegade|retropub|\briffs\b|amp bar|track 5|center bar|sports bar|cerveceria|cantina|saloon|tavern", re.I)
BAR_NIGHT = re.compile(r"karaoke|\bdj\b|happy hour|\bbar crawl\b|jukebox|touchtunes|watch party|\brave\b|dance party", re.I)
STAGE = re.compile(r"mercury lounge|the shrine|vanguard|cain's|hard rock live|comedy|theat(?:er|re)|performing arts|river spirit|bok center|\bpac\b|lowdown|whittier bar|soundpony|elote", re.I)
FILM = re.compile(r"circle cinema|admiral twin|movie|screening|\bfilm\b", re.I)
# an evening in one of these rooms is a bar night too (a happy hour in a tiki bar, a band in a pub), unless it is there for a reason of its own
BAR_ROOM = re.compile(r"saturn room|rabbit hole|hunt club|valkyrie|inner circle|hodges bend|fassler|mcnellie|cellar dweller|soul city|starlite|\bbar\b(?!-b)|\bpub\b|lounge|night ?club|tap ?room|brew|distiller", re.I)
OWN_REASON = re.compile(r"\b(?:books?|novel|knit\w*|craft\w*|paint\w*|draw\w*|workshop|class|lessons?|drive|benefit|fundraiser|trivia|bingo|games?|dodgeball)\b|['\u2019] by \w", re.I)


def outing(e) -> str:
    """bar: a bar, club or lounge night, a watch party. show: a concert, comedy, theater, a drag brunch. out: everything else."""
    venue = e.get("_venue") or venue_name(e)
    t = f"{e['name']} {venue}"
    if FILM.search(t):
        return "out"
    if GAY_BAR.search(venue) or BAR_NIGHT.search(e["name"]):
        return "bar"
    if STAGE.search(t) or re.search(r"\bdrag\b|concert|\btour\b|stand-?up|\bvfw\b|\ban evening with\b", t, re.I):   # VFW Post 577 is a concert hall on its nights
        return "show"
    return "bar" if BAR_ROOM.search(venue) and not OWN_REASON.search(e["name"]) else "out"


def blocked(e) -> str:
    """Why a row can never be a pick, or ''."""
    from content.holiday_theme import is_solemn
    from scraper.runner import _is_never_feature
    from tools.home_v2 import closed_notice
    text = f"{e.get('name', '')} {e.get('venue', '')}"
    if not _day(e.get("date")):
        return "no date"
    if e.get("hide_from_site") or e.get("_hide_reason"):
        return "hidden"
    if e.get("never_feature") or _is_never_feature(e) or ES._is_skip(e) or ES._is_hard_skip(e):
        return "never featured"
    if is_solemn(e):
        return "memorial"
    if (NOT_A_NIGHT_OUT.search(text) and not ES._for_adults(text)) or LOW_KEY.search(e.get("name") or ""):
        return "a service, a meeting or online"
    if closed_notice(e.get("name", "")) or ES._is_youth_nongay(e):
        return "not a night out"
    if not venue_name(e):
        return "no place named"
    return ""


def quiet(e) -> bool:
    return bool(QUIET.search(e.get("name") or ""))


def part_of_day(e) -> str:
    """'night' from 5pm on, else 'day' (also when no time is posted)."""
    m = re.search(r"(\d{1,2})(?::\d\d)?\s*([ap])\.?m", str(e.get("time") or ""), re.I)
    return "night" if m and int(m.group(1)) % 12 + (12 if m.group(2).lower() == "p" else 0) >= 17 else "day"


def _title_words(name: str) -> frozenset:
    return frozenset(re.findall(r"[a-z0-9]+", re.sub(r"\(.*?\)", " ", (name or "").lower()))) - {"the", "a", "an", "at", "of", "and", "in", "tulsa"}


class Book:
    """Everything the labels are read from, for one week."""

    def __init__(self, week: str, data_dir: Path = DATA, rows: list | None = None):
        self.week, self.data = week, Path(data_dir)
        self.monday = monday_of(week)
        self.rows = rows if rows is not None else _rows(self.data / "events" / f"{week}_all.json")
        end = self.monday + timedelta(6)
        history = []
        for k in range(1, HISTORY_WEEKS + 1):
            a = self.monday - timedelta(weeks=k)
            history += [e for e in _rows(self.data / "events" / f"{week_key(a)}_all.json") if (d := _day(e.get("date"))) and a <= d <= a + timedelta(6)]
        ahead = [e for e in _rows(self.data / "upcoming_events.json") if (d := _day(e.get("date"))) and d > end]
        here = [e for e in self.rows if (d := _day(e.get("date"))) and self.monday <= d <= end]
        self.history = [(ES._series_key(e), _day(e["date"]), e) for e in history]
        self.all = self.history + [(ES._series_key(e), _day(e["date"]), e) for e in here + ahead if not (e.get("hide_from_site") or "cancel" in e["name"].lower())]
        self.fresh = ES.Freshness.for_week(week, data_dir=str(self.data))
        # a week written by hand says why each of its events is there, and the day's slide and the page say the same
        self._memo, self.tags = {}, {}
        hand, bad = read_hand(self)
        rows_of = [(row_for(i, self.rows), i["tag"]) for i in hand["items"]] if hand and not bad else []
        self._memo, self.tags = {}, {(e.get("name"), e.get("date"), e.get("venue")): tag for e, tag in rows_of if e is not None}

    # -- what we know about a row's series ------------------------------------------------------
    def dates(self, e, pool=None) -> list:
        k = ES._series_key(e)
        return sorted({d for kk, d, _ in (self.all if pool is None else pool) if ES._same_series(k, kk)} | ({_day(e.get("date"))} if pool is None else set()))

    def _table(self, e):
        """The row of scraper/recurring.py this is, if it is one: 'weekly', 'twice' (a month) or 'monthly'."""
        from scraper.recurring import RECURRING
        k, wd = ES._series_key(e), _day(e.get("date"))
        for r in RECURRING:
            if wd and r["day"] == f"{wd:%A}" and ES._same_series(k, ES._series_key(r)):
                return "weekly" if r["freq"] == "weekly" else "twice" if "+" in r["freq"] else "monthly"
        return ""

    def _runs(self, e) -> bool:
        """A show that plays a dated run: the stage, Council Oak, or its own words give the dates."""
        return stage(e) or ES._is_council(e) or bool(_RUNS.search(said(e)))

    def label(self, e) -> str:
        """Why this is worth this week, or '' when it is not a special."""
        key = (e.get("name"), e.get("date"), e.get("venue"))
        if key not in self._memo:
            self._memo[key] = self.tags.get(key) or ("" if blocked(e) or not relevant(e) else self._label(e))
        return self._memo[key]

    def _label(self, e) -> str:
        day, text = _day(e["date"]), said(e)
        if ES._is_hh(e):
            return "Once a month"
        if _PREMIERE.search(e["name"]):
            return "Season finale" if "finale" in e["name"].lower() else "Season premiere"
        theme = theme_of(e["name"])
        if THEMED_SHOW.search(e["name"]):
            old = {theme_of(x["name"]) for _, d, x in self.all if d < day}
            return "New theme" if theme and theme not in old else ""
        dates, before = self.dates(e), self.dates(e, self.history)
        table = self._table(e)
        if self._own_day(e):
            return ""
        if self._runs(e) and len(dates) > 1:
            # "Opening" is only a claim for the stage, Council Oak, or words that say so: a holiday light show that
            # started weeks ago is not opening because it is new to our list (2026-W52, Guthrie Green)
            opens = stage(e) or ES._is_council(e) or "opening night" in text.lower()
            if opens and not before and day == dates[0]:
                return "Opening night"
            if opens and not before and (day - dates[0]).days < 7:
                return "Opening week"
            end = _UNTIL.search(text)
            if day == dates[-1]:
                if end and (end.group(1).lower(), int(end.group(2))) == (f"{day:%b}".lower(), day.day):
                    return f"Closes {day:%A}"
                return "Last date on sale" if self._calendar_reaches(e, day) else ""
            return ""
        if table == "twice" or _TWICE.search(text):
            return ""
        if table == "monthly" or (_MONTHLY.search(text) and not _REPEATS.search(text)):
            return "Once a month"
        if table == "weekly" or ES.is_weekly(e, self.fresh) or _REPEATS.search(text):
            return ""
        key, where = ES._series_key(e), venue_name(e).lower()
        before = sorted({d for k, d, x in self.history if ES._same_series(key, k) and venue_name(x).lower() == where}) if where else before
        if len(before) >= 2:   # the same night at the same place: the Eagle's Leather Night is every four weeks (Nov 7, Dec 5, Jan 2)
            gaps = [(b - a).days for a, b in zip(before + [day], (before + [day])[1:])]
            return "Once a month" if all(25 <= g <= 36 for g in gaps) else ""
        if before:
            return ""
        here = self.at_this_place(e)   # the same title at the same place: only that makes a run
        if len(here) > 1 and (here[-1] - here[0]).days <= 3:
            n = here.index(day) + 1
            if n == 1:
                return f"First of {len(here)} {part_of_day(e)}s"
            if n < len(here):
                return f"{part_of_day(e).title()} {n} of {len(here)}"
            return f"Last of {n} {part_of_day(e)}s" if self._calendar_reaches(e, day) else ""
        if len(dates) == 1:
            if _ANNUAL.search(e["name"]) or _NTH_ANNUAL.search(text):
                return "Once a year"
            return f"One {part_of_day(e)} only" if self._proven_once(e, day, text) else "New on the list"
        if len(here) == 1 and not any(ES._same_series(ES._series_key(e), k) and venue_name(x) == venue_name(e) and d != day for k, d, x in self.all):
            return "New on the list"   # the look-alikes are at other places
        return ""

    def at_this_place(self, e) -> list:
        where, mine = venue_name(e).lower(), _title_words(e["name"])
        same = lambda x: venue_name(x).lower() == where and (lambda w: w <= mine or mine <= w)(_title_words(x["name"]))
        return sorted({d for _, d, x in self.all if same(x)} | {_day(e["date"])})

    @staticmethod
    def _own_day(e) -> bool:
        """'Saturday Eagle Bingo', 'Thirsty Thursday': named after its weekday, so it is a regular night."""
        day = _day(e.get("date"))
        return bool(day and re.search(rf"^(?:the )?{day:%A}s?\b|\b{day:%A}s?$", (e.get("name") or "").strip(), re.I) and not _ANNUAL.search(e["name"]))

    def _proven_once(self, e, day, text) -> bool:
        links = " ".join(str(e.get(k) or "") for k in ("url", "ticket_url", "tickets"))
        if _SAYS_ONE.search(text) or _TICKET.search(links) or any(rx.search(e["name"]) and (day.month, day.day) in on for rx, on in _ON_ITS_DAY):
            return True
        src, where = e.get("source"), venue_name(e).lower()
        return bool(where) and any(x.get("source") == src and d > day + timedelta(6) and venue_name(x).lower() == where for _, d, x in self.all)

    def _calendar_reaches(self, e, day) -> bool:
        """'Last date' is only a claim when the same calendar is read well past it."""
        src = e.get("source")
        return any(x.get("source") == src and d > day + timedelta(6) for _, d, x in self.all)

    def every(self, e) -> str:
        """'Every Friday' when we can show it is on every week, 'Twice a month' when that is what its host says, else ''."""
        day = _day(e.get("date"))
        if not day or self.label(e) or ES._is_hh(e) or ES._is_council(e) or re.match(r"\s*\((?:cancell?ed|postponed)\)", e.get("name") or "", re.I):
            return ""   # "Every Thursday" beside "(Cancelled)" says two things at once
        if self._table(e) == "twice" or _TWICE.search(said(e)):
            return "Twice a month"
        k = ES._series_key(e)
        seen = {d for kk, d, _ in self.history if d.weekday() == day.weekday() and (self.monday - d).days <= 28 and ES._same_series(k, kk)}
        # two sightings are not "every" when they are two weeks apart: one pair of weeks in a row is asked for (2026-12-31)
        weeks = seen if any((a - b).days == 7 for a in seen | {day} for b in seen) else set()
        by_name = bool(re.search(rf"\b(?:every\s+{day:%A}|{day:%A}s)\b", said(e), re.I))
        return f"Every {day:%A}" if len(weeks) >= 2 or by_name or self._table(e) == "weekly" else ""

    def weekly(self, e) -> bool:
        """A regular night, for the pickers: never ahead of a special."""
        return not self.label(e) and (bool(self.every(e)) or self._own_day(e) or self._table(e) == "weekly" or (not self._runs(e) and ES.is_weekly(e, self.fresh)))

    def kind(self, e) -> float:
        """What may lead a day, lowest first: 0 a special, 1 something else that isn't on every week, 1.5 a quiet monthly
        group, 2 a regular night, 3 any other quiet group. A gay night on twice a month isn't on every week: the drag show at The Max on
        the first and third Wednesday comes before Underwear Night, which is every Wednesday (2026-12-31)."""
        if quiet(e):
            return 1.5 if self.label(e) else 3
        return 0 if self.label(e) else 1 if gay(e) and self.every(e) == "Twice a month" else 2 if self.weekly(e) else 1

    @staticmethod
    def same_night(a, b) -> bool:
        """The same show at the same place, on whichever nights."""
        return venue_name(a).lower() == venue_name(b).lower() and _title_words(a["name"]) == _title_words(b["name"])

    def repeats_this_week(self, e) -> bool:
        """A regular night that was already on earlier this week: the same karaoke needs no second slide."""
        day = _day(e.get("date"))
        return bool(day and self.weekly(e) and any(self.monday <= d < day and self.same_night(x, e) for _, d, x in self.all))

    def score(self, e) -> int:
        from content.image_maker import _flamingo_score
        return _flamingo_score(e)

    def rank(self, e) -> tuple:
        """Lower is better. Gay events own the box (the owner 2026-11-11), and a stage opening counts with them; then what
        kind of special, gay before the rest, how gay, weekend, a page a reader can open."""
        from tools.site_list import link_rank
        day = _day(e.get("date")) or self.monday
        lab = self.label(e)
        own = gay(e) or (stage(e) and tier_of(lab) == 1)
        # of one show's nights the opening itself: the week of January 4 named Les Mis's Sunday matinee, because "2:00 PM" sorts first
        return (0 if own else 1, tier_of(lab), 0 if e.get("time") else 1, 0 if gay(e) else 1, -self.score(e), 0 if lab == "Opening night" else 1, 0 if day.weekday() >= 4 else 1, link_rank(e.get("url") or ""), str(e.get("date") or ""), str(e.get("time")), e.get("name", ""))


_HOLIDAY = re.compile(r"(?i)\b(?:new year'?s?(?: eve| day)?|nye|halloween|christmas(?: eve| day)?|xmas|holidays?|thanksgiving|friendsgiving|valentine'?s?(?: day)?"
                      r"|st\.? patrick'?s?(?: day)?|mardi gras|(?:fourth|4th) of july|july 4th?|easter|labor day|memorial day|juneteenth|pride|20\d\d)\b")
_PARTY = {"the", "and", "with", "party", "bash", "ball", "eve", "celebration", "show", "night", "tulsa", "event", "countdown"}


def _own_words(e) -> set:
    """What a name says beyond the holiday, the place and the word party."""
    s = _HOLIDAY.sub(" ", str(e.get("name") or "").replace("\u2019", "'")).lower()
    return {w for w in re.findall(r"[a-z0-9]{3,}", s)} - _PARTY - set(re.findall(r"[a-z0-9]{3,}", str(e.get("venue") or "").lower()))


def same_show(a, b) -> bool:
    from scraper.runner import _same_event_by_venue
    from tools.weekly_reel import repeat, words
    if a.get("date") == b.get("date") and all(_HOLIDAY.search(str(e.get("name") or "").replace("\u2019", "'")) and venue_name(e) for e in (a, b)) \
            and venue_name(a).lower() != venue_name(b).lower():
        # two places' own parties for one holiday share its name, not the show: on 2026-12-31 Yellow Brick Road's and the Campbell's New Year's
        # parties fell out behind Club Majestic's, and a roller rink took their place
        return len(_own_words(a) & _own_words(b)) >= 2
    return ES._same_series(ES._series_key(a), ES._series_key(b)) or _same_event_by_venue(a, b) or (a.get("date") == b.get("date") and repeat(a["name"], [words(b["name"])]))


def confirmed_rows(book: Book):
    """Only rows their source confirmed, once the week has been read against its sources."""
    if book.data != DATA:
        return lambda e: True
    try:
        from tools.truth_status import load
        ts = load(book.week)
    except Exception:
        return lambda e: True
    return ts.featurable if ts.report_present else (lambda e: True)


def pick(book: Book, first: str | None = None, pool: list | None = None, confirmed=None) -> list:
    """The specials, best first, five at most: [(row, label)]. A show appears once and a place at most twice. An event pinned by hand
    (data/manual_eotw.json: a Council Oak show, Pride) comes before all of them."""
    a, b = book.monday.isoformat(), (book.monday + timedelta(6)).isoformat()
    confirmed = confirmed or confirmed_rows(book)
    pins = ES.load_manual_eotw(book.week) if book.data == DATA else []
    pin = lambda e: next((i for i, p in enumerate(pins) if p["match"].lower() in e["name"].lower() and p.get("date") in (None, "", e.get("date"))), len(pins))
    ok = [e for e in (book.rows if pool is None else pool) if max(a, first or a) <= (e.get("date") or "") <= b
          and (pin(e) < len(pins) or (book.label(e) and not quiet(e))) and confirmed(e)]
    out, places = [], {}
    for e in sorted(ok, key=lambda e: (pin(e), book.rank(e), e["date"])):
        where = venue_name(e).split(" at ")[-1].lower()
        if len(out) == MOST or places.get(where, 0) == 2 or any(same_show(e, x) for x, _ in out):
            continue
        if pin(e) == len(pins) and outing(e) == "bar" and any(outing(x) == "bar" and x["date"] == e["date"] for x, _ in out):
            continue   # one bar night or party a day, as in the day's three
        places[where] = places.get(where, 0) + 1
        out.append((e, book.label(e) or "Event of the week"))
    return out


def day_order(book: Book, day: str, rows: list | None = None, confirmed=None) -> list:
    """One day's rows that may lead it, best first: the specials, then other things that are not on every week, then the
    regular nights. The first row is the day's lead, so a regular night leads only when nothing else is free."""
    confirmed = confirmed or confirmed_rows(book)
    ok = [e for e in (book.rows if rows is None else rows) if e.get("date") == day and not blocked(e) and (relevant(e) or book.label(e))]

    def key(e):
        lab = book.label(e)
        return (0 if confirmed(e) else 1, book.kind(e), 1 if book.repeats_this_week(e) else 0, book.rank(e) if lab else (0 if gay(e) else 1, -book.score(e), str(e.get("time")), e.get("name", "")))

    return sorted(ok, key=key)


def day_lead(book: Book, day: str, rows: list, current=None, confirmed=None):
    """The row that should lead a day, given what the slide or page would lead with now (`current`). A special takes
    the lead; a regular night or filler gives it up to anything better; otherwise the current pick stands."""
    ordered = day_order(book, day, rows, confirmed)
    if not ordered:
        return current
    best = ordered[0]
    if current is None:
        return best
    if book.kind(best) == 0:
        keeps = gay(current) and not gay(best) and not blocked(current) and not book.weekly(current)
        return current if keeps else best
    if not relevant(current) or blocked(current) or book.kind(current) > book.kind(best):
        return best
    return current


def heroes(week: str, rows: list, chosen: list, confirmed=None) -> list:
    """The cover's one or two events: the week's best specials. A pin by hand wins, and a week with no special keeps
    the selector's own choice."""
    if ES.load_manual_eotw(week):
        return chosen
    book = Book(week, rows=rows)
    picks = [e for e, _ in pick(book, pool=rows, confirmed=confirmed)]
    return picks[:2] or chosen


def lead_problems(week: str, featured_by_day: dict, data_dir: Path = DATA, confirmed=None, pinned=()) -> list:
    """Preflight: days led by a regular night while a special was free that day."""
    book = Book(week, data_dir)
    free = confirmed or confirmed_rows(book)
    bad = []
    for name, shown in (featured_by_day or {}).items():
        if not shown or (shown[0].get("name"), shown[0].get("date")) in pinned:
            continue
        lead = next((r for r in book.rows if (r.get("name"), r.get("date")) == (shown[0].get("name"), shown[0].get("date"))), shown[0])
        if book.label(lead) or not book.weekly(lead):
            continue
        special = [r for r in day_order(book, lead.get("date"), confirmed=free) if book.label(r) and free(r)]
        if special:
            bad.append(f"[events] {name} leads with '{lead.get('name')}', which is on every week, while "
                       f"'{special[0].get('name')}' ({book.label(special[0]).lower()}) is that day")
    return bad


def badge(book: Book, e) -> str:
    """What to print on a pick: why it is special, or that it is on every week ('Every Friday'), or nothing."""
    return book.label(e) or book.every(e)


# ------------------------------------------------------------------------- the cards
def title_of(e) -> str:
    from tools.weekly_reel import row_name
    name = row_name(e)
    v = venue_name(e)
    name = re.sub(r"\s+at\s+" + re.escape(v) + r"(?=:|$)", "", name, flags=re.I) if v else name  # the venue has its own line
    m = re.match(r"^(.*?[\w!?])\s+-\s+(.+)$", name)
    if m and THEMED_SHOW.search(m.group(2)) and len(m.group(1)) > 8:
        return m.group(1)
    return name


def time_of(e) -> str:
    from tools.weekly_reel import short_time
    if len(e.get("shows") or []) > 1:
        return " + ".join(short_time(x) for x in e["shows"][:2])
    t = e.get("time") or ""
    two = re.split(r"\s+(?:and|&|\+)\s+", re.sub(r"\([^)]*\)", "", t))
    return " + ".join(short_time(x) for x in two[:2] if short_time(x)) if len(two) > 1 else short_time(t)


def price_of(e) -> str:
    """Only what the source says."""
    if e.get("price"):
        return str(e["price"])
    text = said(e)
    if re.search(r"(?i)\b(free (?:admission|entry|event|to (?:attend|the public)|and open)|no cover|admission is free)\b", text):
        return "Free"
    m = re.search(r"(?i)(?:\$(\d{1,3})(?:\.00)?\s*(?:cover|at the door|admission)|(?:cover|admission|tickets?)\s*(?:is|are|:)?\s*\$(\d{1,3}))\b", text)
    # what a visitor pays, not the members' price: "Tickets $13 members, $15 non-members" stood on the page as $13 (2026-12-31)
    guest = re.match(r"(?i)\s*(?:for\s+)?members?\b.{0,20}?\$(\d{1,3})\s*(?:for\s+)?non-?\s?members?", text[m.end():]) if m else None
    return f"${guest.group(1) if guest else m.group(1) or m.group(2)}" if m else ""


def page_price(e) -> str:
    """'from $20', read from the event's own ticket page (its schema.org offers); '' when the page names no price."""
    import requests
    for url in dict.fromkeys([e.get("ticket_url"), e.get("url"), *(e.get("source_urls") or [])]):
        if not str(url or "").startswith("http") or re.search(r"//(?:\w+\.)?(?:facebook|instagram|meetup)\.com", url):
            continue
        try:
            text = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US"}).text
        except requests.RequestException:
            continue
        found = []
        for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', text, re.S):
            if e.get("date", "?") in block:   # a page for this date, not a list of everything the venue sells
                found += [float(x) for x in re.findall(r'"(?:lowPrice|price)"\s*:\s*"?(\d+(?:\.\d+)?)', block)]
        if found:
            low = min(found)
            return "Free" if max(found) == 0 else f"{'from ' if max(found) > low else ''}${low:g}" if low else ""
    return ""


_BOILERPLATE = re.compile(r"(?i)\b(details on|all shows|valid id|1[68]\+|21\+|flagship|tickets? (?:are )?(?:on sale|available)|follow us|link in bio)")


def _clause(s: str) -> str:
    """The sentence, or as much of it as fits up to a comma or a colon: 'DJ Konnect on the beat, Shanel Sterling serving drag'."""
    if len(s) <= SHORT_MAX:
        return s
    cut = s[:max(s.rfind(c, 0, SHORT_MAX + 1) for c in ",:;") + 1].rstrip(" ,:;")
    return cut + "." if len(cut) >= 25 and cut.count('"') % 2 == 0 and cut.count("(") == cut.count(")") else s


def _stock(text: str) -> bool:
    try:
        from tools.preflight_post import _looks_templated
        return bool(_looks_templated(text))
    except Exception:
        return False


def short_of(e) -> str:
    """One line why: the fact tools/own_lines.py took from the event's own page, else the checked slide text if its first sentence (or its
    opening clause) fits, else the event's own words, else nothing."""
    if 12 <= len(e.get("own_short") or "") <= SHORT_MAX:
        return e["own_short"].rstrip(".")
    tries = [e.get("slide_description") if e.get("voice_passed") else "", e.get("source_description"), "" if e.get("voice_passed") else e.get("description")]
    said_already = set(re.findall(r"[a-z]+", f"{e.get('name', '')} {e.get('venue', '')} a an and at by for from in is of on s the this to tonight tulsa with".lower()))
    for text in tries:
        if text and _stock(text):   # a line from the voice bank says nothing about this event ("This one's got your name on it, sugar")
            continue
        s = _clause(re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", (text or "").strip()))[0].strip())
        if 15 <= len(s) <= SHORT_MAX and s[-1] in ".!?" and not re.search(r"[\u2014\u2013|$]|https?:|\b(20\d\d|\d{1,2}:\d\d)\b|@", s) \
                and not _BOILERPLATE.search(s) and len(set(re.findall(r"[a-z]+", s.lower())) - said_already) >= 3:
            return s.rstrip(".")
    return ""


def card(book: Book, e, label: str) -> dict:
    return dict(date=e["date"], name=e["name"], title=title_of(e), tag=label, time=time_of(e), venue=venue_name(e), price=price_of(e), short=short_of(e))


def hook_of(cards: list) -> list:
    """Up to three short lines that name the best one and its day."""
    title = re.split(r":\s|\s+[-@|]\s+|\s+(?:at|with)\s+(?=[A-Z])", cards[0]["title"])[0]

    def wrap(width):
        lines = [""]
        for w in title.split():
            if lines[-1] and len(lines[-1]) + len(w) + 1 > width:
                lines.append("")
            lines[-1] = f"{lines[-1]} {w}".strip()
        return lines

    width = 13
    while len(wrap(width)) > 2:
        width += 1
    return wrap(width) + [f"{_day(cards[0]['date']):%A}"]


def hand_file(week: str, data_dir: Path = DATA) -> Path:
    return Path(data_dir) / "specials" / f"{week}.json"


def check_hand(book: Book, hand: dict) -> list:
    """What is wrong with a hand-written week, [] when nothing is."""
    items, bad = hand.get("items") or [], []
    if not FEWEST <= len(items) <= MOST:
        bad.append(f"{len(items)} items; it takes {FEWEST} to {MOST}")
    a, b = book.monday, book.monday + timedelta(6)
    known = [x for _, _, x in book.all] + book.rows
    for it in items:
        who = it.get("name") or it.get("title") or "?"
        missing = [k for k in ("date", "name", "title", "tag", "time", "venue") if not it.get(k)]
        if missing:
            bad.append(f"{who}: no {', '.join(missing)}")
            continue
        d = _day(it["date"])
        if not d or not a <= d <= b:
            bad.append(f"{who}: {it['date']} is outside the week")
        if len(it.get("short") or "") > SHORT_MAX:
            bad.append(f"{who}: short is {len(it['short'])} characters, {SHORT_MAX} at most")
        if "\u2014" in json.dumps(it, ensure_ascii=False):
            bad.append(f"{who}: has a long dash")
        if re.search(r"(?i)\blast (chance|night)\b", f"{it['tag']} {it.get('short', '')}") and "last date on sale" not in it["tag"].lower():
            bad.append(f"{who}: never 'last chance' or 'last night', later dates get added")
        row = row_for(it, known)
        if row is None:
            bad.append(f"{who}: not on the list for {it['date']}")
        elif blocked(row):
            bad.append(f"{who}: never a pick ({blocked(row)})")
        elif book.weekly(row):
            bad.append(f"{who}: it is on every week")
    if len({(i.get("name"), i.get("date")) for i in items}) != len(items):
        bad.append("the same event twice")
    nights = [(it["date"], it["title"]) for it in items if it.get("date") and it.get("title") and (r := row_for(it, known)) is not None and outing(r) == "bar"]
    for d in sorted({d for d, _ in nights if sum(d == x for x, _ in nights) > 1}):
        bad.append(f"two bar nights on {d}, one at most: " + ", ".join(t for x, t in nights if x == d))
    return bad


def row_for(item: dict, rows: list):
    """The listed row a hand-written line is about: the same title, else the same day and place with one title inside the other, so a
    title the next scrape writes a little differently still counts ("It's Britney, Brunch!" and "It's Britney, Brunch! - Elote's Drag Brunch")."""
    that_day = [x for x in rows if x.get("date") == item.get("date")]
    exact = next((x for x in that_day if x.get("name") == item.get("name")), None)
    if exact is not None:
        return exact
    mine, where = _title_words(item.get("name")), (item.get("venue") or "").lower()
    return next((x for x in that_day if mine and (lambda w: w and (w <= mine or mine <= w))(_title_words(x.get("name")))
                 and where and (venue_name(x).lower() in where or where in venue_name(x).lower()) and venue_name(x)), None)


def read_hand(book: Book) -> tuple:
    """(the week written by hand or {}, what is wrong with it)."""
    p = hand_file(book.week, book.data)
    if not p.exists():
        return {}, []
    try:
        hand = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as ex:
        return {}, [f"{p.name} is not readable: {ex}"]
    return hand, check_hand(book, hand)


def chosen(book: Book, first: str | None = None, pool: list | None = None, confirmed=None) -> list:
    """What the page, the cover, the Reel and the caption all show: [(row, card)], best first, five at most. The week written by hand wins
    while every line of it holds against the list; one line that doesn't, and the rule picks the whole week."""
    hand, bad = read_hand(book)
    if hand and not bad:
        rows = book.rows if pool is None else pool
        got = [(row_for(i, rows), dict({"price": "", "short": ""}, **i)) for i in hand["items"] if not first or i["date"] >= first]
        got = [(e, dict(i, name=e["name"])) for e, i in got if e is not None]
        if got:
            return got
    for b in bad:
        print(f"[specials] the hand-written {book.week} is not used: {b}")
    return [(e, card(book, e, lab)) for e, lab in pick(book, first, pool, confirmed)]


def week_specials(week: str, data_dir: Path = DATA, first: str | None = None, prices: bool = False) -> dict:
    """{"hook", "items", "by": "hand"|"rule", "problems", "note"}. Fewer than three: the note says to post town news."""
    book = Book(week, data_dir)
    hand, problems = read_hand(book)
    by = "hand" if hand and not problems else "rule"
    got = chosen(book, first)
    items = [i if i["price"] or not prices else dict(i, price=page_price(e)) for e, i in got]
    hook = (hand.get("hook") if by == "hand" else None) or (hook_of(items) if items else [])
    note = "" if len(items) >= FEWEST else f"only {len(items)} special(s) this week: post town news instead of a short list"
    return {"week": week, "by": by, "hook": hook, "items": items, "problems": problems, "note": note}


def kind_of_book(book) -> tuple:
    """For the selftest: a monthly queer book club is quiet company, not a service (Queer Affinity Book Club, 2026-12-30)."""
    e = dict(name="Queer Affinity Book Club", date="2026-12-28", time="6:00 PM", venue="Equality Center, 621 E 4th St", source="okeq_calendar",
             url="https://okeq.org/x", description="We meet once a month to talk about a queer book.")
    return book.kind(e), not blocked(e)


def selftest() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "events").mkdir()
        bar = "Tulsa Eagle, 1338 E 3rd St"
        row = lambda name, day, venue=bar, **kw: dict(name=name, date=day, time=kw.pop("time", "9:00 PM"), venue=venue, source=kw.pop("source", "tulsa_eagle_ig"), url="https://instagram.com/p/x/", **kw)
        for wk, day in (("2026-W51", "2026-12-17"), ("2026-W52", "2026-12-24")):
            (d / "events" / f"{wk}_all.json").write_text(json.dumps([row("Underwear Night", day), row("Drag Brunch : the first theme", day, "Elote Cafe, 514 S Boston")]), encoding="utf-8")
        for wk, day, who in (("2026-W45", "2026-11-07", "W/DJ KUDOS"), ("2026-W49", "2026-12-05", "W/ JOHNNY MARTINEZ")):
            (d / "events" / f"{wk}_all.json").write_text(json.dumps([row(f"LEATHER NIGHT {who}", day), row("Tulsa Leather Community", day, "Equality Center, 621 E 4th St")]), encoding="utf-8")
        rows = [row("Underwear Night", "2026-12-31"), row("Fur Ball with DJ Rex", "2027-01-02", ticket_url="https://www.eventbrite.com/e/1"), row("LGBTQ Support Group", "2027-01-01"),
                row("World AIDS Day Vigil", "2027-01-01"), row("DJ Ryno", "2026-12-30", "Riffs at Hard Rock Hotel & Casino Tulsa", source="rendered_sites"),
                row("Drag Brunch : the first theme", "2026-12-31", "Elote Cafe, 514 S Boston"), row("Drag Brunch : nothing but Britney", "2027-01-02", "Elote Cafe, 514 S Boston"),
                row("Second Saturday Bear Social (monthly)", "2027-01-02"), row("Les Miserables", "2027-01-01", "Tulsa Performing Arts Center", source="rendered_sites"),
                row("Les Miserables", "2027-01-02", "Tulsa Performing Arts Center", source="rendered_sites"),
                row("Leather and Lace with DJ Max", "2027-01-01", "Yellow Brick Road, 2630 E 15th St"), row("NYE Bash", "2026-12-31", "Club Majestic, 124 N Boston"),
                row("12th Annual Ornament Swap", "2027-01-01", "Club Majestic, 124 N Boston"),
                row("Happy Hour!", "2027-01-01"), row("Leather Night with Dr Smilo & OkLA", "2027-01-02"), row("Saturday Eagle Bingo with Brian", "2027-01-02")]
        rows += [row("Queer Film Fest", f"{y}-{d}", "Circle Cinema, 10 S Lewis Ave", source="circle_cinema") for y, d in (("2026", "12-31"), ("2027", "01-01"), ("2027", "01-02"))]
        (d / "events" / "2026-W53_all.json").write_text(json.dumps(rows), encoding="utf-8")
        (d / "upcoming_events.json").write_text(json.dumps([row("Another Film", "2027-01-20", "Circle Cinema, 10 S Lewis Ave", source="circle_cinema")]), encoding="utf-8")
        book = Book("2026-W53", d)
        got = {(e["name"], e["date"]): book.label(e) for e in rows}
        want = {0: "", 1: "One night only", 2: "", 3: "", 4: "", 5: "", 6: "New theme", 7: "Once a month", 8: "Opening night", 9: "Opening week", 10: "New on the list", 11: "One night only", 12: "Once a year",
                13: "", 14: "Once a month", 15: "", 16: "First of 3 nights", 17: "Night 2 of 3", 18: "Last of 3 nights"}
        for i, w in want.items():
            assert got[(rows[i]["name"], rows[i]["date"])] == w, (rows[i]["name"], rows[i]["date"], got[(rows[i]["name"], rows[i]["date"])], w)
        assert book.every(rows[0]) == "Every Thursday", book.every(rows[0])
        assert not book.every(rows[1])
        # on the first and third Wednesday, whatever its name says; and two sightings two weeks apart are not "every week"
        for twice in (row("Power Up Wednesdays: Drag at The Max Retropub", "2027-01-06", "The Max Retropub, 114 S Elgin Ave", source="recurring"),
                      row("Movie Mondays", "2026-12-28", description="On the 2nd and 4th Monday of the month.")):
            assert (book.label(twice), book.every(twice), book.weekly(twice)) == ("", "Twice a month", True), (twice["name"], book.label(twice), book.every(twice))
        max_, under = row("Power Up Wednesdays: Drag at The Max Retropub", "2027-01-06", "The Max Retropub, 114 S Elgin Ave", source="recurring", time="10:00 PM"), row("Underwear Night", "2027-01-06", source="recurring", time="8:00 PM")
        assert (book.kind(max_), book.kind(under)) == (1, 2) and [e["name"] for e in day_order(book, "2027-01-06", [under, max_], confirmed=lambda e: True)][0] == max_["name"]
        # a word like Fest says nothing about what it is
        fest = dict(name="Freedom Fest", date="2027-01-02", time="9:00 AM - 6:00 PM", venue="Pavilion, Expo Square", source="rendered_sites")
        for words, big in (({}, False), ({"description": "Freedom Fest is where you go to be around your people without performing for them. Soak it in, say hi to one person, call it a win."}, False),
                           ({"source_description": "Three stages of jazz and blues on the Greenwood lawn, with food trucks and free entry."}, True), ({"own_line": "Three stages of jazz and blues."}, True)):
            assert relevant({**fest, **words}) is big, (words, relevant({**fest, **words}))
        assert not book.every(row("(Cancelled) Movie Mondays", "2026-12-28", description="On the 2nd and 4th Monday of the month."))
        for apart, words in (((7, 14), "Every Saturday"), ((14, 28), ""), ((14, 21), "Every Saturday")):
            book.history, keep = [(ES._series_key(row("Bear Hour", "2027-01-02")), book.monday + timedelta(days=5 - a), row("Bear Hour", "2027-01-02")) for a in apart], book.history
            assert book.every(row("Bear Hour", "2027-01-02")) == words, (apart, book.every(row("Bear Hour", "2027-01-02")))
            book.history = keep
        journal = row("Journal Circle", "2026-12-31", "Equality Center, 621 E 4th St", description="This once-monthly club writes together, with a new topic each month.", source="okeq_calendar")
        assert book.kind(journal) == 1.5 and book.kind(rows[0]) == 2 and book.kind(rows[1]) == 0, [book.kind(x) for x in (journal, rows[0], rows[1])]
        assert not [e for e, _ in pick(book, pool=[journal], confirmed=lambda e: True)]
        assert book.label(row("Harvest Fair", "2027-01-02", "Guthrie Green", ticket_url="https://www.eventbrite.com/e/2", time="1:00 PM") | {"name": "Pride Harvest Fair"}) == "One day only"
        assert blocked(row("Queer Trivia <Livestream>", "2027-01-02")) and blocked(row("Masterclass Teen Cabaret", "2027-01-02"))
        picks = pick(book)
        order = [p[0]["name"] for p in picks]
        assert len(order) == MOST and set(order[:4]) == {"Fur Ball with DJ Rex", "Les Miserables", "NYE Bash", "12th Annual Ornament Swap"} and order[4] == "Drag Brunch : nothing but Britney", order
        assert short_of({"name": "Party", "voice_passed": True, "slide_description": "DJ Konnect on the beat, Shanel Sterling serving drag, and you sparkling into 2027 like you planned it all year."}) == "DJ Konnect on the beat, Shanel Sterling serving drag"
        hand = {"items": [card(book, e, lab) for e, lab in picks]}
        assert check_hand(book, hand) == [], check_hand(book, hand)
        # one bar night or party a day at most (the owner's yes, 2026-12-31): the second of the same day leaves, a play or a brunch that day stays
        two = [row("Season Premiere Watch Party", "2027-01-01", "The Rabbit Hole, 116 S Elgin Ave"), row("Homo Hotel Happy Hour, one night only", "2027-01-01", "The Campbell Hotel", time="6:00 PM"), rows[8]]
        assert [outing(x) for x in two] == ["bar", "bar", "show"] and outing(row("Night 2: An Evening With A Band", "2027-01-02", "VFW Post 577", time="6:00 PM")) == "show"
        assert outing(row("Movie Night", "2027-01-02")) == "out" and outing(row("Karaoke", "2027-01-02", "Some Lounge")) == "bar" == outing(row("Late Set", "2027-01-02", "Some Lounge"))
        assert outing(row("Queer Women's Collective Tulsa", "2027-01-06", "Saturn Room, 209 N Boulder Ave", time="5:30 PM")) == "bar" and outing(row("Radkey", "2027-01-02", "Mercury Lounge")) == "show"
        assert outing(row("'Under the Whispering Door' by T J Klune", "2027-01-02", "Albert G's Bar-B-Q")) == "out" == outing(row("Hunter Games Trivia", "2027-01-02", "Inner Circle Vodka Bar"))
        label, book.label = book.label, lambda e: "One night only"
        assert sorted(outing(e) for e, _ in pick(book, pool=two, confirmed=lambda e: True)) == ["bar", "show"]
        both = {"items": [dict(date=x["date"], name=x["name"], title=x["name"][:20], tag="One night only", time="9pm", venue="V") for x in two]}
        book.rows, keep = book.rows + two[:2], book.rows
        assert any("two bar nights on 2027-01-01" in b for b in check_hand(book, both)), check_hand(book, both)
        book.rows, book.label = keep, label
        # the page, the cover and the Reel read one list: the week written by hand, in its order and words, while it holds
        (d / "specials").mkdir()
        mine = [dict(hand["items"][4], short="Five queens"), hand["items"][0], dict(hand["items"][1], name="Les Miserables, the musical")]
        if mine[2]["date"] != "2027-01-01":
            mine[2] = dict(next(i for i in hand["items"] if i["title"] == "Les Miserables"), name="Les Miserables, the musical")
        (d / "specials" / "2026-W53.json").write_text(json.dumps({"items": mine}), encoding="utf-8")
        got = chosen(book)
        assert [e["name"] for e, _ in got][:2] == [mine[0]["name"], mine[1]["name"]] and got[0][1]["short"] == "Five queens", got
        ny = lambda name, venue: dict(name=name, date="2026-12-31", time="9:00 PM", venue=venue)
        nye = [ny("New Year's 2027 at Club Majestic: Dance, Drag, Celebrate", "Club Majestic, 124 N Boston Ave"), ny("New Year's Eve Karaoke at Yellow Brick Road", "Yellow Brick Road, 2630 E 15th St"),
               ny("ASLUT New Year\u2019s Eve: Lucky 27", "The Campbell Hotel (Renaissance Square Event Center)"), ny("NYE Party", "Bar One, 1 Main St"), ny("New Year's Eve Party", "Bar Two, 2 Main St")]
        assert price_of(dict(name="Rocky Horror", source_description="Costumes encouraged. Tickets $13 members, $15 non-members.")) == "$15" and price_of(dict(name="Bingo", source_description="Tickets $10.")) == "$10"
        assert not any(same_show(x, y) for i, x in enumerate(nye) for y in nye[i + 1:]), "one holiday, five parties"
        assert same_show(ny("Lucky 27 Disco New Year's Eve", "Campbell Hotel, 2636 E 11th St"), ny("New Year's Eve: Lucky 27 Disco", "Renaissance Square, 2636 E 11th St"))
        assert not stage(ny("2027 New Years Eve Skate Party", "Skates, 401 E Broadway Ct, Sand Springs")) and stage(ny("Broadway Rave", "Tulsa PAC, 110 E 2nd St"))
        assert got[2][0]["name"] == "Les Miserables" and week_specials("2026-W53", d)["by"] == "hand", got[2]
        (d / "specials" / "2026-W53.json").write_text(json.dumps({"items": mine[:2] + [dict(mine[2], date="2026-12-30")]}), encoding="utf-8")
        assert [e["name"] for e, _ in chosen(book)] == order and week_specials("2026-W53", d)["by"] == "rule"   # one bad line: the rule picks
        (d / "specials" / "2026-W53.json").unlink()
        assert kind_of_book(book) == (1.5, True)
        hand["items"][0].update(name="Underwear Night", date="2026-12-31", short="x" * 63)
        bad = " ".join(check_hand(book, hand))
        assert "every week" in bad and "characters" in bad, bad
        assert "takes 3 to 5" in " ".join(check_hand(book, {"items": []}))
        yes = lambda e: True
        assert day_lead(book, "2027-01-02", rows, current=rows[0], confirmed=yes)["name"] == "Fur Ball with DJ Rex"
        sat = [e["name"] for e in day_order(book, "2027-01-02", [rows[14], rows[15], rows[18]], confirmed=yes)]
        assert sat == ["Leather Night with Dr Smilo & OkLA", "Queer Film Fest"], sat   # bingo by name stays off, the run's last night yields
        sat = dict(rows[0], date="2027-01-02")
        bad = lead_problems("2026-W53", {"Saturday": [sat]}, d, confirmed=yes)
        assert bad and "every week" in bad[0], bad
        assert lead_problems("2026-W53", {"Saturday": [rows[1]]}, d, confirmed=yes) == []
    with tempfile.TemporaryDirectory() as tmp:   # the first night of a weekly season is news, the second is not (Studio 66, January 2027)
        d = Path(tmp)
        (d / "events").mkdir()
        race = [dict(name="RuPaul's Drag Race Watch Party" + x, date=day, time="7:00 PM", venue="The Rabbit Hole, 116 S Elgin Ave", source="manual", lgbtq_relevant=True, url="https://instagram.com/p/x/",
                     description="Hosted by Studio 66, and it's back every Friday this season.") for x, day in ((": Season Premiere", "2027-01-08"), ("", "2027-01-15"))]
        assert [Book(week_key(_day(r["date"])), d, rows=[r]).label(r) for r in race] == ["Season premiere", ""]
    print("specials selftest OK")
    return 0


def main() -> int:
    import config
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--week", default=config.current_week_key())
    ap.add_argument("--from", dest="first")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--prices", action="store_true", help="read each one's price from its own ticket page")
    ap.add_argument("--selftest", action="store_true")
    o = ap.parse_args()
    if o.selftest:
        return selftest()
    got = week_specials(o.week, first=o.first, prices=o.prices)
    print(f"{o.week}: {len(got['items'])} specials, chosen by {got['by']}")
    for i, x in enumerate(got["items"], 1):
        print(f"  {i}. [{x['tag']}] {x['title']} | {x['date']} {x['time']} | {x['venue']} | {x.get('price', '')}" + (f"\n       {x['short']}" if x.get("short") else ""))
    if got["note"]:
        print("NOTE:", got["note"])
    for p in got["problems"]:
        print("PROBLEM:", p)
    return 2 if o.check and got["problems"] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
