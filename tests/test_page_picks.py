"""What the page picks for a day, the slides, the cover and the caption with it (2026-12-30).

    python tests/test_page_picks.py

A rehearsal of the week of January 4 put a stand-up comic ahead of Club Majestic's contest, a drink price ahead of the queer craft club,
Les Mis's Sunday matinee ahead of its opening night, a 12:30 AM contest at the top of Friday, and one concert on the list twice."""
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from content import image_maker as im  # noqa: E402
from scraper import runner  # noqa: E402
from scraper.rendered_sites import RenderedSitesScraper  # noqa: E402
from tools import home_v2 as hv, specials as S  # noqa: E402

DAY = "2027-01-08"      # a Friday


def minutes(t):
    m = im._parse_event_time(t or "")
    return m + 1440 if m < 300 else m


def picks(rows, day="Friday", score=None, iso=DAY, deck=None):
    """day_picks on one day's rows, with a book that knows only them."""
    week = {d: [] for d in hv.DAYS}
    week[day] = [dict({"date": iso, "source": "t", "url": "https://example.com/e/" + r["name"].lower().replace(" ", "-")}, **r) for r in rows]
    tmp = Path(tempfile.mkdtemp())
    ctx = {"off_links": {}, "eotw_keys": set(), "featured_by_day": {day: deck or []}, "score": lambda e: e.get("s", 2), "minutes": minutes, "events_by_day": week,
           "week_key": "2027-W01", "book": S.Book("2027-W01", tmp, rows=week[day])}
    return [e for e, _ in hv.day_picks(ctx, day, week[day])], ctx


def main():
    bad = []
    # 2026-12-31, "still just posting bar events": Tuesday showed two Eagle nights and left out a free afternoon at a park
    tue = [{"name": "Tea Party Tuesday", "venue": "Tulsa Eagle", "time": "2:00 PM - 8:00 PM", "s": 5, "source": "recurring"}, {"name": "Tuesday Karaoke", "venue": "Tulsa Eagle", "time": "9:00 PM", "s": 5, "source": "recurring"},
           {"name": "Beginner Two-Step Dance Lessons", "venue": "LaFortune Park", "time": "5:45 PM", "s": 2, "human_verified": {"evidence_url": "https://example.com/e/a"}},
           {"name": "National Bird Day", "venue": "Gathering Place", "time": "3:00 PM", "s": 2, "own_line": "Hands-on bird activities, free to all.", "human_verified": {"evidence_url": "https://example.com/e/b"}}]

    def check(name, ok, said=""):
        print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else f": {said}"))
        bad.extend([] if ok else [name])

    # the first screen once the day's three are over: a queer night, a play that opens this week, never a comic at the casino (2027-01-01)
    sat = [dict(name="Shake It Up Saturday", venue="Club Majestic", time="9:00 PM", s=5, source="recurring"),
           dict(name="Les Miserables", venue="Tulsa Performing Arts Center - Williams Theatre", time="2:00 PM & 7:30 PM", s=3, human_verified={"evidence_url": "https://example.com/e/d"}),
           dict(name="David Spade", venue="River Spirit Casino", time="8:00 PM", s=2), dict(name="Party Kings", venue="Riffs at Hard Rock Hotel", time="8:00 PM", s=2),
           dict(name="OKEQ Health Clinic", venue="Dennis R. Neill Equality Center", time="6:00 PM", s=4)]
    _, c = picks(sat, "Saturday", iso="2027-01-09")
    rest = [e["name"] for e in hv.stand_ins(c, c["events_by_day"]["Saturday"], [])]
    check("the first screen's others: the queer night, then the play, no comic, no casino band, no clinic", rest == ["Shake It Up Saturday", "Les Miserables"], rest)
    got, _ = picks(tue, "Tuesday", iso="2027-01-05")
    check("a free afternoon at a park comes before a second regular bar night", "National Bird Day" in [e["name"] for e in got[:3]], [e["name"] for e in got])
    # one bar night or party a day at most, special or not (his yes, 2026-12-31): two one-night parties and a craft evening
    seen = {"human_verified": {"evidence_url": "https://example.com/e/c"}}
    two = [dict(name="Homo Hotel Happy Hour", venue="The Campbell Hotel", time="6:00 PM", s=5, description="Once a month, the second Friday.", **seen),
           dict(name="Drag Race Watch Party: Season Premiere", venue="The Rabbit Hole", time="7:00 PM", s=5, **seen),
           dict(name="Close-up Magic for Twenty", venue="The Shrine", time="7:00 PM", own_line="Twenty guests a night.", **seen), dict(name="Lantern Walk on the River", venue="Guthrie Green", time="5:30 PM", own_line="Bring a lantern.", **seen)]
    got, _ = picks(two)
    check("one bar night or party a day at most", [S.outing(e) for e in got[:3]].count("bar") == 1 and len(got) == 3, [e["name"] for e in got])
    got, _ = picks(two + [dict(name="Les Miserables", venue="Tulsa Performing Arts Center - Williams Theatre", time="7:30 PM", s=3, **seen)])
    check("and the play that opens that night stays", "Les Miserables" in {e["name"] for e in got[:3]} and [S.outing(e) for e in got[:3]].count("bar") == 1, [e["name"] for e in got])
    # a deck drawn from an edited day has headlines in it; without that day's plan its rows are ordinary picks again
    week = [dict(name="Queer Book Club", venue="Some Church", time="6:00 PM", s=5, **seen)]
    rows = [dict({"date": DAY, "source": "t", "url": "https://example.com/e/queer-book-club"}, **week[0])]
    tmp = {"off_links": {}, "eotw_keys": set(), "featured_by_day": {"Friday": [dict(rows[0], hook="Pull up a chair.")]}, "score": lambda e: e.get("s", 2), "minutes": minutes,
           "events_by_day": dict({d: [] for d in hv.DAYS}, Friday=rows), "week_key": "2027-W01", "book": S.Book("2027-W01", Path(tempfile.mkdtemp()), rows=rows)}
    got = hv.drafted_picks(tmp, "Friday", rows)
    check("a headline never stays on a day whose plan is gone", len(got) == 1 and not got[0][1].get("hook"), got)

    contest = dict(name="Ho You Think You Can Dance: Drag Contest", time="Doors 9 PM, Contest 12:30 AM", venue="Club Majestic, 124 N Boston Ave", s=5, source="recurring", description="Every Friday drag contest")
    price = dict(name="Friday Happy Hour", time="2:00 PM", venue="Tulsa Eagle, 1338 E 3rd St", s=5, source="recurring", description="Every Friday at the gay bar")
    comic = dict(name="Some Guy Live", time="7:00 PM", venue="Bricktown Comedy Club Tulsa")
    band = dict(name="Party Kings", time="8:00 PM", venue="Riffs at Hard Rock Hotel & Casino Tulsa")
    play = dict(name="Les Miserables", time="7:30 PM", venue="Tulsa Performing Arts Center - Williams Theatre", s=3)
    house = dict(name="Mamma Mia Craft Night", time="6:00 PM", venue="Living Arts of Tulsa")

    got, _ = picks([contest, price, comic, band, play])
    names = [e["name"] for e in got]
    check("a stage opening leads, then the drag contest, never a comic or a casino band ahead of it", names[0] == play["name"] and contest["name"] in names and comic["name"] not in names and band["name"] not in names, names)
    got, _ = picks([contest, price, comic, house])
    names = [e["name"] for e in got]
    check("a one-off at a real house goes ahead of a regular night", house["name"] in names and names.index(house["name"]) < names.index(contest["name"]), names)
    sing = dict(name="Friday Karaoke at the Eagle", time="9:00 PM", venue="Tulsa Eagle, 1338 E 3rd St", s=5, source="recurring", description="Every Friday at the gay bar")
    craft = dict(name="Queer Crafters Club", time="6:00 PM", venue="Dennis R. Neill Equality Center, 621 E 4th St", s=4, source="recurring", description="Every Friday, for queer people who make things")
    got, _ = picks([contest, sing, craft, price])
    check("a contest, karaoke and a queer craft club before a drink price", price["name"] not in [e["name"] for e in got] and len(got) == 3, [e["name"] for e in got])
    ig = "https://www.instagram.com/"
    drag = dict(name="Power Up Wednesdays: Drag at The Max Retropub", time="10:00 PM", venue="The Max Retropub, 114 S Elgin Ave", s=5, source="recurring", url=ig + "themaxretropub/")
    under = dict(name="Underwear Night", time="8:00 PM", venue="Tulsa Eagle, 1338 E 3rd St", s=5, source="recurring", url=ig + "tulsaeagle/")
    social = dict(name="Queer Women's Collective Tulsa", time="5:30 PM - 7:30 PM", venue="Saturn Room, 209 N Boulder Ave, Tulsa", s=5, source="okeq")
    got, _ = picks([under, drag, house, social], day="Wednesday", iso="2027-01-06")
    names = [e["name"] for e in got]
    check("a drag show on the first and third Wednesday comes before a night that is on every Wednesday", drag["name"] in names and under["name"] not in names and house["name"] in names, names)
    got, ctx = picks([contest, price])
    check("a day of regular nights has no box", not hv.boxed(ctx, got[0]))
    got, ctx = picks([play, contest])
    check("an opening night has one", hv.boxed(ctx, got[0]), got[0]["name"])
    got, _ = picks([contest, dict(name="Wings Around the World Exhibition", time="", venue="Gathering Place")])
    check("a listed exhibition fills a thin day", len(got) == 2, [e["name"] for e in got])
    got, _ = picks([contest, dict(name="Gender Support Group", time="7:00 PM", venue="Equality Center", s=5), dict(name="Held Back", time="7:00 PM", venue="Living Arts of Tulsa", never_feature=True)])
    check("a service or a row held back never does", [e["name"] for e in got] == [contest["name"]], [e["name"] for e in got])

    tmp = Path(tempfile.mkdtemp())
    (tmp / "specials").mkdir()
    rows = [dict(name=n, date=d, time=t, venue=v, source="manual", url="https://example.com") for n, d, t, v in (
        ("HotMess Tulsa Dodgeball: Free Open Play", "2027-01-07", "6:15 PM", "Owen Community Center, Tulsa"), ("Les Miserables", DAY, "7:30 PM", "Tulsa Performing Arts Center"),
        ("Homo Hotel Happy Hour", DAY, "6:00 PM", "The Campbell Hotel, 2636 E 11th St"))]
    items = [dict(date=r["date"], name=r["name"], title=r["name"], tag=t, time="6pm", venue=r["venue"].split(",")[0]) for r, t in zip(rows, ("First of 3 nights", "Opening night", "Once a month"))]
    (tmp / "specials" / "2027-W01.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    book = S.Book("2027-W01", tmp, rows=rows)
    check("a week written by hand gives its events their reason everywhere", (book.label(rows[0]), book.kind(rows[0])) == ("First of 3 nights", 0), (book.label(rows[0]), book.kind(rows[0])))

    run = [dict(name="Les Miserables", date=f"2027-01-{d:02d}", time=t, venue="Tulsa Performing Arts Center", source="t", url="https://example.com") for d, t in ((8, "7:30 PM"), (9, "2:00 PM & 7:30 PM"), (10, "2:00 PM"))]
    book = S.Book("2027-W01", Path(tempfile.mkdtemp()), rows=run)
    best = min(run, key=book.rank)
    check("of one show's nights the opening is the one named", best["date"] == DAY, best["date"])

    cards = [{"name": n, "time": t, "venue": "Club Majestic", "date": DAY, "_site_score": 5} for n, t in (("Contest", "12:30 AM"), ("Dinner", "6:00 PM"), ("Show", "7:30 PM"))]
    real = im._parse_event_time
    order = [c["name"] for c in sorted(cards, key=lambda e: (lambda m: m + 1440 if m < 300 else m)(real(e["time"])))]
    src = Path(ROOT, "content", "image_maker.py").read_text(encoding="utf-8")
    check("half past midnight is the end of the night", order == ["Dinner", "Show", "Contest"] and "late(_parse_event_time(" in src, order)

    a = {"name": "Vanguard Boiler Club presents RAVE ON MAIN (18+)", "date": DAY, "time": "9:00 PM", "venue": "The Vanguard, 222 N Main St", "source": "the_vanguard_tulsa", "priority": 2, "url": "https://www.thevanguardtulsa.com/shows/x"}
    b = {"name": "Katnip @ The Vanguard - Tulsa", "date": DAY, "time": "9:00 PM", "venue": "The Vanguard - Tulsa", "source": "rendered_sites", "priority": 1, "url": "https://www.songkick.com/concerts/1-katnip"}
    for pair in ([a, b], [b, a]):
        one = runner.deduplicate([dict(x) for x in pair])
        check("a listing site's name for the room's own show is the same show", [e["name"] for e in one] == [a["name"]], [e["name"] for e in one])
    late = runner.deduplicate([dict(a), dict(b, time="11:00 PM")])
    check("another hour is another show", len(late) == 2, [e["name"] for e in late])

    title = lambda n, v: hv.row_title({"name": n, "venue": v, "date": DAY})
    check("a title doesn't repeat its bar", title("Tulsa Eagle Tuesday Karaoke", "Tulsa Eagle, 1338 E 3rd St") == "Tuesday Karaoke" and title("Tulsa Eagle Bingo", "Tulsa Eagle") == "Tulsa Eagle Bingo")
    card = im._card({"name": "x", "venue": "Tulsa Performing Arts Center - Williams Theatre", "time": "7:30 PM"})
    check("the theater's long name takes one line on a slide", card["venue"] == "Tulsa PAC, Williams Theatre", card["venue"])

    r = RenderedSitesScraper()
    from bs4 import BeautifulSoup
    spec = {"name": "River Spirit Casino", "url": "https://x.com/", "container": ".c", "title": "h3", "date": ".i", "date_format": "auto", "time_sel": ".i", "link": "a", "link_attr": "href"}
    html = '<div class="c"><a href="/spade"><h3>David Spade</h3><p class="i">Jan 09 8PM</p></a></div>'
    r._render = lambda *a, **k: html
    ev = [e for e in (r._extract_dom(html, spec) if "html" in r._extract_dom.__code__.co_varnames[:3] else r._extract_dom(BeautifulSoup(html, "html.parser"), spec))]
    check("the hour is read from a line that holds the date too", ev and re_time(ev[0].get("time")) == "8PM", ev and ev[0].get("time"))
    print("page picks OK" if not bad else f"page picks: {len(bad)} FAILED")
    return 1 if bad else 0


def re_time(t):
    return (t or "").replace(" ", "").upper().replace(":00", "")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
