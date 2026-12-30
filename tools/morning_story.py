"""The morning story set for @tulsagays: today's picks, daytime, tonight, what to book next, and one 4 PM reminder of the
picks still ahead. It only runs once the switch in ~/.claude/scripts/story_day.py is on.

  python tools/morning_story.py --frame today --date 2026-12-29      draw one frame; posts nothing
  python tools/morning_story.py --frame tonight --date 2026-12-29 --out x.jpg

Why (2026-12-28): the 4 PM "Tonight" story was too late for anyone to plan around it.

today     three picks at any hour from 9 AM on, headed TODAY, with the venues tagged
daytime   9 AM to 5 PM. Left out when fewer than three events qualify; those one or two then sit on the evening list,
          which is headed MORE TODAY that day
tonight   5 PM on, up to ten rows
next      Thursday: Friday, Saturday and Sunday. Other days: tomorrow's ticketed show, plus tomorrow's best other events
later     4 PM: the picks that start at 7 PM or later, with the venues tagged

Which rows may be shown is tools/tonight_story.py's rule (rows_from): on the website's finished list, confirmed, at a named
place, not a meeting or a service. An event appears once in a morning's set. The clock, the queue and the records are
story_day.py's. Exit 0 ok, 1 failed, 2 refused.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(Path.home() / ".claude" / "scripts")]
import tonight_story as T  # noqa: E402
import story_day as SD  # noqa: E402
from tools import specials as S  # noqa: E402
from eotw_selector import Freshness, rarity  # noqa: E402
from content import holiday_theme as HT  # noqa: E402
from content import image_maker as IM  # noqa: E402

DAY_FROM, LATE = 9 * 60, 19 * 60
MOST, FEW, PER_VENUE = 10, 3, 2
NOWHERE = re.compile(r"^(tulsa|tulsa,? ok(lahoma)?|oklahoma|online|virtual|tba|tbd|various.*)$", re.I)
OFF = re.compile(r"\b(cancel+ed|postponed)\b", re.I)
FOR_KIDS = re.compile(r"\b(story ?time|toddlers?|kids?|children'?s?)\b", re.I)
SOLD_OUT = re.compile(r"\bsold[ -]?out\b", re.I)
CHRISTMAS = re.compile(r"\b(christmas|x-?mas|santa|grinch|nutcracker|jingle|ho ho ho)\b", re.I)
NEW_YEAR = re.compile(r"new year|\bnye\b|countdown", re.I)
BOX_OFFICE = re.compile(r"eventbrite|cainsballroom|prekindle|songkick|etix|easy-ware-ticketing|qlist|ticketmaster|\baxs\.|tulsapac|bricktowncomedy", re.I)
BIG_ROOM = re.compile(r"hard rock live|cain's ballroom|bok center|tulsa theater|performing arts center|river spirit|amphitheater", re.I)
CAMPAIGN = {"today": "today", "daytime": "daytime", "tonight": "tonight-planned", "next": "book-ahead", "later": "still-ahead"}


# ---------------------------------------------------------------- choosing
def off_season(e, day) -> bool:
    """Christmas is over on December 26 (2026-12-28: it was still on the page three days later)."""
    return ((day.month, day.day) >= (12, 26) or day.month == 1) and bool(CHRISTMAS.search(e["name"]))


def ticketed(e) -> bool:
    return bool(BOX_OFFICE.search(" ".join([e.get("url") or ""] + list(e.get("source_urls") or []))) or BIG_ROOM.search(e["_venue"])) and not SOLD_OUT.search(f"{e['name']} {e.get('description') or ''}")


def place(e) -> str:
    """Hard Rock's concert room is its own place: a lounge DJ must not push out the night's biggest show."""
    return "hard rock live" if "hard rock live" in e["_venue"].lower() else T.handle_for(e["_venue"]) or " ".join(e["_venue"].lower().split()[:2])


def words(e) -> set:
    return {w for w in re.findall(r"[a-z0-9']+", tidy(e).lower()) if len(w) > 2 and w not in ("the", "and", "with", "night", "show", "live")}


def same(a, b) -> bool:
    x, y = words(a), words(b)
    return place(a) == place(b) and bool(x and y) and len(x & y) / min(len(x), len(y)) >= .6


def tidy(e) -> str:
    """'Tulsa Eagle Tuesday Karaoke' at Tulsa Eagle -> 'Tuesday Karaoke'; 'DJ | Ryno' -> 'DJ Ryno'. The venue has its own line."""
    n, v = re.sub(r"^DJ \| ", "DJ ", IM.clean_text(e["name"])), e["_venue"]
    n = T.shown_name(n)
    short = re.sub(rf"(?i)\s+(at|@)\s+(the\s+)?{re.escape(re.sub(r'(?i)^the ', '', v))}.*$", "", n)
    short = re.sub(rf"(?i)^{re.escape(v)}['\u2019]?s?\s+(?=\S+\s+\S)", "", short)
    return short if len(short) >= 5 else n


def page_picks(day: date) -> dict:
    """{(name, date): place in the order} for the three the page and the slides lead with that day; {} before the deck is drawn."""
    try:
        deck = json.loads((T.ROOT / "data" / "posts" / T.week_key(day) / "slide_manifest.json").read_text(encoding="utf-8"))
        return {(x.get("name"), day.isoformat()): n for n, x in enumerate(deck["featured_by_day"].get(f"{day:%A}") or [])}
    except (OSError, ValueError, KeyError, AttributeError):
        return {}


def rung(e) -> int:
    """After the page's own picks: 1 not on every week, and gay or citywide; 2 a one-off evening show with tickets; 3 a regular
    night; 4 the rest, a weekly happy hour included. TouchTunes, Eagle bingo and the like are always 4 (tools/specials.py blocked)."""
    if S.blocked(e):
        return 4
    if not e["_weekly"]:
        return 1 if not e["_no_pick"] else 2 if e["_t"] >= T.EVENING and ticketed(e) else 4
    return 4 if re.search(r"happy hour", e["name"], re.I) else 3


def best(rows, most: int, floor: int, lead: dict) -> list:
    """The page's picks and what isn't on every week, up to `most`. Anything else only while there are fewer than `floor` rows:
    a short list of good nights beats a full one (2026-12-30: a library potluck and a bar jukebox night were on the weekend story)."""
    rank = lambda e: 0 if (e["name"], e["date"]) in lead else rung(e)
    out = sorted((e for e in rows if not S.blocked(e)), key=rank)
    return [e for n, e in enumerate(out) if rank(e) <= 1 or (n < floor and rank(e) <= 3)][:most] or out[:1]


class Day:
    """One day's rows, best first. The picks are the first three from three places."""

    def __init__(self, day: date):
        self.day = day
        problems, rows, self.total = T.rows_from(day, DAY_FROM)
        self.problem = "; ".join(problems)
        rows = [e for e in rows if not NOWHERE.match(e["_venue"].strip()) and not OFF.search(f"{e['name']} {e.get('description') or ''}") and not off_season(e, day) and not FOR_KIDS.search(e["name"])]
        try:
            fresh = Freshness.for_week(T.week_key(day))
        except Exception:
            fresh = None
        self.rare = lambda e: rarity(e, fresh)
        eve = (day.month, day.day) == (12, 31)
        # The page's and the slides' three picks lead, then the order they share (tools/specials.py): what is special, then what
        # isn't on every week, then the regular nights. On 2026-12-30 this file still had its own order, and the New Year's
        # weekend story offered TouchTunes, Eagle bingo and Happy Hour. On New Year's Eve the parties lead, and among the rest
        # the one you need a ticket for goes first.
        lead, book = page_picks(day), None
        try:
            week = json.loads((T.ROOT / "data" / "events" / f"{T.week_key(day)}_rendered.json").read_text(encoding="utf-8"))["events"]
            book = S.Book(T.week_key(day), rows=week)
        except (OSError, ValueError, KeyError):
            pass
        order = {id(e): n for n, e in enumerate(S.day_order(book, day.isoformat(), rows, confirmed=lambda e: True))} if book else {}
        for e in rows:
            e["_badge"], e["_weekly"] = (S.badge(book, e), book.weekly(e)) if book else ("", False)
            e["_no_pick"] = bool(book) and not (book.label(e) or S.relevant(e))
        last, picked = len(order), lambda e: lead.get((e["name"], e["date"]), 9)
        rows.sort(key=lambda e: (eve and not NEW_YEAR.search(e["name"]), picked(e), rung(e), order.get(id(e), last), e["_site_score"] < 3 or self.rare(e) >= 2, -e["_site_score"], self.rare(e) >= 2,
                                 not BIG_ROOM.search(e["_venue"]), not ticketed(e), e["_t"]))
        first, more, count = [], [], {}
        for e in rows:
            k = place(e)
            count[k] = count.get(k, 0) + 1
            if count[k] == 1 and len(first) < 3:
                first.append(e)
            elif count[k] <= PER_VENUE:
                more.append(e)
        # the box: the page's own top pick, else the special one, never the filler
        first.sort(key=lambda e: (picked(e), rung(e), order.get(id(e), last), self.rare(e) if e["_site_score"] >= 3 else 3.5))
        self.picks, self.more = first, more


class Set:
    """Everything one morning says, chosen once so that no frame repeats another."""

    def __init__(self, day: date):
        self.day, d = day, Day(day)
        self.problem, self.total, self.picks = d.problem, d.total, d.picks
        if not self.problem and len(self.picks) < 2:
            self.problem = ""
        self.seen = list(self.picks)
        rest = [e for e in d.more if not any(same(e, x) for x in self.picks)]
        early = [e for e in rest if e["_t"] < T.EVENING]
        self.daytime = self.keep(early, MOST) if len(early) >= FEW else []
        self.early = bool(early) and not self.daytime
        self.tonight = self.keep((early if self.early else []) + [e for e in rest if e["_t"] >= T.EVENING], MOST)
        self.left = max(0, self.total - len(self.picks) - len(self.daytime) - len(self.tonight))

    def keep(self, rows, most) -> list:
        out = []
        for e in rows:
            if len(out) < most and not any(same(e, x) for x in out):
                out.append(e)
        self.seen += out
        return out

    def fresh(self, rows) -> list:
        return [e for e in rows if not any(same(e, x) for x in self.seen)]

    def weekend(self) -> list:
        out = []
        for n in (1, 2, 3):
            d = Day(self.day + timedelta(days=n))
            out.append((d.day, self.keep(best(self.fresh(d.picks + d.more), 3, 2, page_picks(d.day)), 3)))
        return out if all(r for _, r in out) else []

    def tomorrow(self):
        """(the show to book, up to five of tomorrow's other best)."""
        d = Day(self.day + timedelta(days=1))
        rows = [e for e in self.fresh(d.picks + d.more) if not S.blocked(e)]
        lead = sorted((e for e in rows if ticketed(e)), key=lambda e: ((d.day.month, d.day.day) == (12, 31) and not NEW_YEAR.search(e["name"]), -e["_site_score"], not BIG_ROOM.search(e["_venue"]), d.rare(e), e["_t"]))
        if d.problem or not lead:
            return None, []
        self.seen.append(lead[0])
        return lead[0], self.keep(best(self.fresh(rows), 5, 3, page_picks(d.day)), 5)


# ---------------------------------------------------------------- drawing
def blurb(e) -> str:
    """The line the site wrote for this event. Stock copy says nothing, so it is left out."""
    ok = e.get("voice_passed") and e.get("voice_source") == "llm"
    s = IM.clean_text(e.get("slide_description") or "") if ok else ""
    return "" if CHRISTMAS.search(s) or "tomorrow" in s.lower() else s


def card(e) -> dict:
    return T.card(e, tidy(e), blurb(e))


def board(day, title, blocks, foot, out: Path, link: bool, when="", tagged=False) -> Path:
    """blocks: ("row", e) | ("lead", e, tag, size) | ("head", words). The biggest type that fits, with the site's line about
    each event when there is room for it. Nothing is ever cut: when even the smallest type is too tall, the last row goes."""
    from content.brand import scenes
    events = [b[1] for b in blocks if b[0] != "head"]
    label = "" if when else HT.day_label(day)
    when = when or f"{day:%A}, {day:%B} {day.day}" + (f" \u00b7 {label}" if label else "")
    scenes.story(day, title, when, [(b[0], card(b[1]), *b[2:]) if b[0] != "head" else b for b in blocks], foot, out, link, solemn=any(HT.is_solemn(e) for e in events), tagged=tagged)
    return out


def draw_today(s: Set, out: Path, link: bool) -> Path:
    return T.picks_story(s.day, "Today", "The rest of the day is next", [(e["_t"], card(e)) for e in s.picks], out, link)


# ---------------------------------------------------------------- the frames
def build(day: date, frame: str) -> dict:
    s = Set(day)
    if s.problem:
        return {"refuse": s.problem}
    p = {"tags": [], "text": "tulsagays.com", "link": T.LINK + CAMPAIGN[frame]}
    row = lambda rs: [("row", e) for e in rs]
    by_time = lambda rs: sorted(rs, key=lambda e: e["_t"])
    if len(s.picks) < 2:
        return {"skip": f"only {len(s.picks)} confirmed events today, too few for a story"}
    if frame == "today":
        rows, p["tags"] = s.picks, T.tags_for(s.picks)
        make = lambda out, link: draw_today(s, out, link)
    elif frame == "daytime":
        rows = by_time(s.daytime)
        if not rows:
            return {"skip": f"fewer than {FEW} daytime events" + (", so they are on the evening list" if s.early else "")}
        make = lambda out, link: board(day, "DAYTIME", row(rows), "Tonight is next", out, link)
    elif frame == "tonight":
        rows = by_time(s.tonight)
        if len(rows) < 2:
            return {"skip": f"only {len(rows)} more events tonight, too few for a list"}
        make = lambda out, link: board(day, "MORE TODAY" if s.early else "MORE TONIGHT", row(rows), f"+{s.left} more on the full list" if s.left else "The full list", out, link)
    elif frame == "next" and day.weekday() == 3:
        groups = s.weekend()
        rows = [e for _, r in groups for e in by_time(r)]
        if not rows:
            return {"skip": "the weekend's list is not made yet"}
        a, b = groups[0][0], groups[-1][0]
        blocks = [x for d, r in groups for x in [("head", f"{d:%A} {d.month}/{d.day}")] + row(by_time(r))]
        make = lambda out, link: board(a, "THIS WEEKEND", blocks, "Pick your nights now", out, link, when=f"{a:%B} {a.day} to {b:%B} {b.day}" if a.month != b.month else f"{a:%B} {a.day} to {b.day}")
    elif frame == "next":
        top, more = s.tomorrow()
        if not top:
            return {"skip": "no ticketed show listed for tomorrow yet"}
        d, more = day + timedelta(days=1), by_time(more)
        rows = [top] + more
        make = lambda out, link: board(d, "TOMORROW", [("lead", top, "BOOK AHEAD", 66)] + ([("head", "Also tomorrow")] + row(more) if more else []), "Plan ahead", out, link)
    else:
        rows = by_time(e for e in s.picks if e["_t"] >= LATE)
        if not rows:
            return {"skip": "no pick starts at 7 PM or later"}
        p["tags"] = T.tags_for(rows)
        size = {1: 92, 2: 72, 3: 58}[len(rows)]
        make = lambda out, link: board(day, "STILL AHEAD", [("lead", e, "", size) for e in rows], "The full list", out, link, tagged=bool(p["tags"]))
    lines = [f"{e['date'][5:]} {e['time']} | {tidy(e)} | {e['_venue']} | {e['_site_score']}{' ticket' if ticketed(e) else ''}" for e in rows]
    return {**p, "sig": "m" + T.signature(rows, [frame, p["tags"], [e["date"] for e in rows]])[:15], "lines": lines, "make": make}


if __name__ == "__main__":
    sys.exit(SD.cli("tulsa", build, lambda img, _tags: T.publish_plain(img)))
