"""Tulsa's own part of community_sources.py: its places, the calendars it reads already, its model, and the rows it hands over.

A calendar someone sends us is kept in data/community_sources.json and read again with every scrape, so nobody has to send it
twice (2026-12-30). scrape() is one more source in runner.run_all_scrapers(); add_now() puts a new one on the week that is up.

  python scraper/community_local.py --week 2026-W53            what the sent calendars have for that week
  python scraper/community_local.py --selftest
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scraper")):
    if _p not in sys.path:
        sys.path.insert(0, _p) if _p == ROOT else sys.path.append(_p)
FILE = os.path.join(ROOT, "data", "community_sources.json")
PRIVATE = os.path.join(ROOT, "data", "held_sources.json")      # git-ignored: links nobody has checked yet
OURS, FRIENDLY = "community_lgbtq", "community_friendly"       # OURS is in config.LGBTQ_SOURCES: everything on it counts

# websites the weekly scrape reads by name. A calendar host shared by many (Eventbrite, Meetup, Facebook, Google) counts only by its own page.
_SHARED = {"eventbrite.com", "meetup.com", "facebook.com", "instagram.com", "calendar.google.com", "google.com", "linktr.ee", "ticketmaster.com", "etix.com", "allevents.in",
           "github.com", "githubusercontent.com", "youtube.com", "schema.org", "w3.org", "example.com", "tulsagays.com", "googleapis.com", "gstatic.com", "timetreeapp.com"}


def _read_by_name():
    """{'host' or 'host/path': where it is named} from the scrapers' own lists, so a new scraper needs no second list."""
    out = {}
    folder = os.path.join(ROOT, "scraper")
    texts = [(f, open(os.path.join(folder, f), encoding="utf-8", errors="replace").read()) for f in sorted(os.listdir(folder))
             if f.endswith(".py") and f not in ("calendar_reader.py", "community_sources.py", "community_local.py")]
    dyn = os.path.join(ROOT, "data", "dynamic_sources.json")
    if os.path.exists(dyn):
        texts.append(("the source list", open(dyn, encoding="utf-8").read()))
    for f, t in texts:
        t = "\n".join(x for x in t.splitlines() if not x.lstrip().startswith("#"))
        for m in re.finditer(r"https?://(?:www\.|m\.)?([a-z0-9.-]+\.[a-z]{2,})(/[^\s\"'<>)\\,{}]*)?", t, re.I):
            h, path = m.group(1).lower(), (m.group(2) or "").rstrip("/.")
            if h in _SHARED:
                if len(path) > 2 and h in ("facebook.com", "meetup.com") and not re.search(r"/(events|find|search|login|ajax|plugins|sharer|groups)(/|$)", path.split("/")[1] and "/" + path.split("/")[1]):
                    out.setdefault(h + "/" + path.split("/")[1].lower(), f)
            else:
                out.setdefault(h, f)
    return out


def _gave_events(weeks=8, paths=False):
    """Websites whose events reached our list in the last weeks. A scraper that names a website but gets nothing from it doesn't count as
    reading it: telling its owner "we already read you" would be false (2026-12-30: 71 of 149 named websites had given us nothing)."""
    folder, out = os.path.join(ROOT, "data", "events"), set()
    files = sorted(f for f in (os.listdir(folder) if os.path.isdir(folder) else []) if re.fullmatch(r"\d{4}-W\d\d_all\.json", f))[-weeks:]
    for f in files:
        with open(os.path.join(folder, f), encoding="utf-8") as fh:
            week = json.load(fh)
        for e in week if isinstance(week, list) else week.get("events", []):
            if e.get("source") not in (OURS, FRIENDLY):
                for u in {e.get("url") or "", e.get("listing_page") or ""} | set(e.get("source_urls") or []):
                    m = re.match(r"https?://(?:www\.|m\.)?([^/?#]+)(/[^/?#]+)?", u)
                    if m:
                        out.add(m.group(1).lower())
                        if paths and m.group(2):
                            out.add((m.group(1) + m.group(2)).lower())
    return out


# what to call the calendars we read, for the public list on the submit page: website or account -> name
READS = {"okeq.org": "Oklahomans for Equality", "circlecinema.easy-ware-ticketing.com": "Circle Cinema", "elotetulsa.com": "Elote Cafe & Catering", "blackqueertulsa.org": "Black Queer Tulsa",
         "counciloak.org": "Council Oak Men's Chorale", "twistedfest.org": "Twisted Arts", "freedomoklahoma.org": "Freedom Oklahoma", "tulsapflag.org": "PFLAG Tulsa", "greencountrybears.com": "Green Country Bears",
         "tulsaareaprimetimers.com": "Tulsa Area Prime Timers", "allsoulschurch.org": "All Souls Unitarian Church", "cainsballroom.com": "Cain's Ballroom", "thevanguardtulsa.com": "The Vanguard",
         "tulsatheater.com": "Tulsa Theater", "bokcenter.com": "BOK Center", "livingarts.org": "Living Arts of Tulsa", "philbrook.org": "Philbrook Museum of Art", "gatheringplace.org": "Gathering Place",
         "gilcrease.org": "Gilcrease Museum", "woodyguthriecenter.org": "Woody Guthrie Center", "wompatulsa.com": "WOMPA", "tulsaartistfellowship.org": "Tulsa Artist Fellowship", "tulsa.shambhala.org": "Shambhala Tulsa",
         "tulsayogaquest.com": "yogaQuest", "thetulsaartsdistrict.org": "Tulsa Arts District", "hardrockcasinotulsa.com": "Hard Rock Tulsa", "exposquare.com": "Expo Square", "events.tulsa.okstate.edu": "OSU Tulsa",
         "calendar.utulsa.edu": "University of Tulsa", "tulsafarmersmarket.org": "Tulsa Farmers' Market", "tulsazoo.org": "Tulsa Zoo", "riverspirittulsa.com": "River Spirit", "qlist.app": "Qlist",
         "instagram.com/tulsaeagle": "Tulsa Eagle", "instagram.com/clubmajestictulsa": "Club Majestic", "instagram.com/tulsaybr": "Yellow Brick Road", "facebook.com/queerwomenscollectivetulsa": "Queer Women's Collective",
         "meetup.com/homo-hotel-happy-hour": "Homo Hotel Happy Hour", "meetup.com/tulsa-shenanigans-society": "Tulsa Shenanigans Society", "aaoklahoma.org": "AA Oklahoma"}
_NAMES = _GAVE = None


_BARE = {"qlist.app"}   # www.qlist.app does not exist: the submit page linked a dead address until 2026-12-31


def reading_now():
    """[(name, link)] of the calendars in READS whose events reached our list in the last weeks."""
    gave = _gave_events(paths=True)
    return [(n, "https://%s%s" % ("" if h in _BARE else "www." if h.count(".") == 1 and "/" not in h or h.startswith(("instagram", "facebook", "meetup")) else "", h)) for h, n in READS.items() if h in gave]


def already(url):
    """The name of a calendar the weekly scrape reads already, or ''."""
    global _NAMES, _GAVE
    from community_sources import key
    if _NAMES is None:
        _NAMES, _GAVE = _read_by_name(), _gave_events()
    k = key(url)
    h = k.split("/")[0]
    if h in _SHARED:
        two = "/".join(k.split("/")[:2])
        return two if two in _NAMES and "/events/" not in k.replace(two + "/events", two) else ""
    return h if h in _NAMES and h in _GAVE else ""


# words a place's name gains or loses from one site to the next; any other word left over makes it another place
_PLAIN = set("the a tulsa ok oklahoma bar club night nightclub lounge and of in s st street ave avenue rd road e n w inc llc org event events calendar".split())


def place(*names):
    """The Tulsa place these names are, with ours=True for a gay bar, an LGBTQ+ center or a queer group."""
    import config
    sigs = list(config.TRUE_GAY_BAR_VENUES) + list(config.GAY_VENUE_SIGNATURES) + list(config.FIVE_FL_KEYWORDS_CITY)
    for n in names:
        for piece in re.split(r"\s+(?:by|at|with|@|\\+)\s+|\s*[,(|/\u2013\u2014]\s*|\s+-\s+", n or "", flags=re.I):
            low = " %s " % " ".join(re.findall(r"[a-z0-9]+", piece.lower().replace("'", "").replace("\u2019", "")))
            for sig in sigs:
                words = " ".join(re.findall(r"[a-z0-9]+", sig.lower().replace("'", "")))
                if words and " %s " % words in low and not set(low.replace(" %s " % words, " ").split()) - _PLAIN:
                    return {"name": n.strip(), "address": "", "neighborhood": "", "why": "in our list of LGBTQ+ places and groups", "ours": True}
    return None


def refuse(name, url):
    """Why this one never goes up, or ''."""
    return "the bar's old address: another business has it now" if re.search(r"(?:^|[/.@])dvltulsa\.com", url or "", re.I) else ""      # 2026-12-30: it forwards to an unrelated site


def ask(system, user):
    """One question to the small model, answered in JSON."""
    from content.generator import _call_claude_cli
    t = _call_claude_cli(user, system_prompt=system, model="haiku", timeout=150) or ""
    m = re.search(r"\{[\s\S]*\}", t)
    if not m:
        raise RuntimeError("no answer")
    return json.loads(m.group(0))


def _clock(hhmm):
    return datetime.strptime(hhmm, "%H:%M").strftime("%I:%M %p").lstrip("0") if hhmm else ""


def as_event(r):
    """One row in the shape every scraper here returns."""
    return {"name": r["title"], "date": r["date"], "time": _clock(r["start_time"]) + (" - " + _clock(r["end_time"]) if r["start_time"] and r["end_time"] else ""),
            "venue": ", ".join(x for x in (r["venue"], r["address"]) if x and x.lower() not in "" and (x == r["venue"] or x.lower() not in (r["venue"] or "").lower())),
            "description": r["description"][:400], "source_description": r["description"], "url": r["url"], "source_urls": [r["url"]], "priority": 2,
            "source": OURS if r["ours"] == "all" else FRIENDLY, "source_note": r["basis"], **({"image_url": r["image"]} if r.get("image") else {}),
            **({"lgbtq_relevant": True} if r["ours"] == "all" else {"community_event": True})}


def _days(monday):
    return {(monday + timedelta(i)).isoformat() for i in range(7)}


def scrape():
    """This week's events from every calendar people sent us. One more source in runner.run_all_scrapers()."""
    import logging
    import community_sources as CS
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    if os.environ.get("TULSAGAYS_WEEK_MONDAY"):
        monday = date.fromisoformat(os.environ["TULSAGAYS_WEEK_MONDAY"])
    rows, report = CS.refresh(today=min(today, monday))
    for line in report:
        logging.getLogger(__name__).info("[community] %s", line)
    after = (monday + timedelta(7)).isoformat()
    return [as_event(r) for r in CS.by_day(rows, _days(monday)) + [r for r in rows if r["date"] >= after]]      # later ones feed the upcoming list


def add_now(week_file, rows, today=None):
    """Put new rows on the week that is up, after the scrape's own filters and its own test for the same event. Names added."""
    from scraper import runner
    from tools.site_list import norm_name
    today = (today or date.today()).isoformat()
    with open(week_file, encoding="utf-8") as f:
        week = json.load(f)
    shown = {(e.get("date"), norm_name(e.get("name", ""))) for e in week}
    new = []
    for e in runner.apply_quality_filters([dict(r) for r in rows if r["date"] >= today]):
        if (e["date"], norm_name(e["name"])) in shown or any(runner._same_event_by_venue(e, w) for w in week if w.get("date") == e["date"]):
            continue
        shown.add((e["date"], norm_name(e["name"])))
        new.append(e)
    if new:
        tmp = week_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(week + new, f, indent=2, ensure_ascii=False)
        os.replace(tmp, week_file)
    return [e["name"] for e in new]


def selftest() -> int:
    r = {"title": "Queer Trivia", "date": "2027-01-08", "start_time": "19:00", "end_time": "21:30", "venue": "The Corner", "address": "1 Main St", "price": "", "url": "https://x.example/1",
         "description": "All welcome.", "basis": "own calendar: The Corner", "ours": "all", "image": ""}
    a = as_event(r)
    ok = [("a row in the scrapers' own shape", a["time"] == "7:00 PM - 9:30 PM" and a["venue"] == "The Corner, 1 Main St" and a["source"] == OURS and a["lgbtq_relevant"]),
          ("an all-welcome event at a regular place isn't called LGBTQ+", "lgbtq_relevant" not in as_event(dict(r, ours="friendly")) and as_event(dict(r, ours="friendly"))["source"] == FRIENDLY),
          ("an address inside the venue's name isn't said twice", as_event(dict(r, venue="The Corner, 1 Main St"))["venue"] == "The Corner, 1 Main St"),
          ("the Eagle is ours whatever a site adds to its name", bool(place("Tulsa Eagle")) and bool(place("The Tulsa Eagle Bar, 1338 E 3rd St"))),
          ("a shop with a bar's words in its name is not the bar", place("Yellow Brick Road Realty") is None and place("Grand Theater") is None),
          ("a group's own Meetup page is known, another group's isn't", bool(already("https://www.meetup.com/tulsa-shenanigans-society/events/")) and not already("https://www.meetup.com/some-new-group/")),
          ("a new website is new", already("https://www.brand-new-bar.example/events") == "")]
    global _NAMES, _GAVE
    was, _NAMES, _GAVE = (_NAMES, _GAVE), {"reads.example": "x.py", "silent.example": "x.py"}, {"reads.example"}
    ok.append(("a website the scrape gets events from is known; one it names and gets nothing from is not", bool(already("https://www.reads.example/calendar")) and not already("https://silent.example/")))
    _NAMES, _GAVE = was
    for n, g in ok:
        print("ok  " if g else "FAIL", n)
    print("community_local: %d of %d right" % (sum(bool(g) for _, g in ok), len(ok)))
    return 0 if all(g for _, g in ok) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--week" in sys.argv:
        y, w = sys.argv[sys.argv.index("--week") + 1].split("-W")
        os.environ["TULSAGAYS_WEEK_MONDAY"] = date.fromisocalendar(int(y), int(w), 1).isoformat()
    got = scrape()
    for e in got:
        print(e["date"], e["time"] or "-", "|", e["name"], "|", e["venue"], "|", e["source"])
    print("%d events" % len(got))
