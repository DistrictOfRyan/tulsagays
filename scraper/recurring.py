"""Hardcoded recurring LGBTQ+ events for Tulsa.

Calculates which events fall in the current week (Monday-Sunday) and returns
them with proper YYYY-MM-DD dates. No scraping needed -- these are known,
stable recurring events.
"""

import sys
import os
import logging
from datetime import datetime, timedelta
from typing import List, Dict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper

logger = logging.getLogger(__name__)

# freq options: "weekly", "1st", "2nd", "3rd"
# day: full weekday name matching Python's strftime %A
RECURRING = [
    # Weekly
    {
        "name": "Lambda Bowling League",
        "day": "Monday",
        "freq": "weekly",
        "time": "7:00 PM",
        "venue": "AMF Sheridan Lanes, 3121 S Sheridan Rd",
        "url": "https://www.facebook.com/groups/4177858394",
        "priority": 1,
    },
    {
        "name": "OSU Tulsa Queer Support Group",
        "day": "Tuesday",
        "freq": "weekly",
        "time": "6:00 PM",
        "venue": "OSU Tulsa Campus, 700 N Greenwood Ave",
        "url": "https://events.tulsa.okstate.edu",
        "priority": 1,
    },
    {
        "name": "Gender Outreach Support Group",
        "day": "Wednesday",
        "freq": "weekly",
        "time": "7:00 PM - 9:00 PM",
        "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
        "url": "https://okeq.org",
        "priority": 1,
    },
    {
        "name": "Rainbow Reconstruction: Queer Study & Support Group",
        "day": "Thursday",
        "freq": "weekly",
        "time": "7:00 PM - 8:30 PM",
        "venue": "College Hill Presbyterian, 712 S Columbia Ave",
        "url": "https://www.instagram.com/t.o.poetic/",
        "priority": 2,
        # Confirmed by the organizer, @t.o.poetic, in the @tulsagays IG DMs on 2026-10-26:
        # asked "is Rainbow Reconstruction still meeting Thursdays 7 to 8:30 at College
        # Hill Presbyterian?", answered "Yes! Every Thursday!". Also sent to us by Skye
        # Arnold on 2026-08-12 and by @t.o.poetic in August (tip029). Their flyer says to
        # text 918-405-7399 before a first visit.
        # Round 6: "with room for every question and every doubt" and "No church membership needed" were our
        # words, not the group's; the copy keeps what the organizer and the flyer say.
        "description": ("A queer study and support group that meets Thursdays at College Hill Presbyterian. "
                        "The organizer's flyer asks first-timers to text 918-405-7399 before a first visit."),
        "website_description": ("Rainbow Reconstruction is a queer study and support group at College Hill "
                                "Presbyterian, Thursdays 7 to 8:30 PM at 712 S Columbia Ave. The organizer's "
                                "flyer asks first-timers to text 918-405-7399 before a first visit."),
    },
    # aaoklahoma.org/meetings/lambda-unity/ (read 2026-12-11): "Tuesday 7:00 PM - 8:00 PM CST ... Closed ... LGBTQ
    # ... Online ... Zoom Meeting Only", and the group's other meeting "Saturday 5:00 pm". This rule said Wednesday,
    # no time, at Fellowship Congregational Church, so the page listed a 5-flamingo AA meeting on the wrong night in
    # the wrong format (round 5 review). The Saturday meeting's place is not on that page, so it carries none.
    {
        "name": "Lambda Unity Group (LGBTQ+ AA Meeting)",
        "day": "Tuesday",
        "freq": "weekly",
        "time": "7:00 PM - 8:00 PM",
        "venue": "Online, on Zoom",
        "description": "Closed LGBTQ meeting. Zoom Meeting Only.",
        "url": "https://aaoklahoma.org/meetings/lambda-unity/",
        "priority": 3,
    },
    # AA Oklahoma's meeting guide data (read 2026-12-12, round 8): the Saturday meeting is "lambda-unity-3", 17:00 to
    # 18:00, in person at Fellowship Congregational, 2900 S Harvard Ave, an open meeting ("Now in person at new
    # location"). This entry had no place and linked the Tuesday Zoom meeting's page.
    {
        "name": "Lambda Unity Group (LGBTQ+ AA Meeting)",
        "day": "Saturday",
        "freq": "weekly",
        "time": "5:00 PM - 6:00 PM",
        "venue": "Fellowship Congregational Church, 2900 S Harvard Ave",
        "description": "Open LGBTQ meeting, in person.",
        "url": "https://aaoklahoma.org/meetings/lambda-unity-3/",
        "priority": 3,
    },
    {
        "name": "DRAGNIFICENT! Drag Show",
        "day": "Thursday",
        "freq": "weekly",
        "time": "Doors 9 PM, Show 10 PM",
        "venue": "Club Majestic, 124 N Boston Ave",
        # was downtowntulsa.com/do/dragnificent-at-club-majestic-1, which now redirects to
        # that site's generic calendar (2026-12-11); the club posts the show on Instagram
        "url": "https://www.instagram.com/clubmajestictulsa/",
        "priority": 1,
    },
    # REMOVED 2026-06-23 (the owner): the "Drag Bingo Bongo at Saturn Room" rule
    # FABRICATED a drag event. saturnroom.com only says generic "bingo every
    # Thursday night at 6:30" — there is no verified "drag" bingo, no "Bingo
    # Bongo" name, and no Karma Eclectic host on the source. The rule date-stamped
    # it onto every Thursday with no live check, and it headlined the W26 post as
    # Event of the Week for a night it wasn't happening. Do NOT re-add a recurring
    # Saturn Room event unless it is verified on the source each time it posts
    # (the owner: "verify that it's happening before you post it"). Recurring auto-
    # events are now also barred from EOTW in eotw_selector.select_eotw.

    # ── Yellow Brick Road (YBR) — Tulsa's only lesbian bar, INCLUSIVE ──────────
    # REMOVED 2026-07-27 (the owner). YBR is a PARTNER we promote, and on 2026-06-24
    # a hardcoded copy of YBR's "June 2026" flyer schedule (Trivia Tue, Free Pool &
    # Darts Wed, Babes & Bi-cons Sat, DJ Kylie Fri, Open Stage/KATNIP, Gaymer Night,
    # Karaoke) was added here as a stopgap while the IG session kept dying. That
    # flyer went stale, YBR's schedule changed, and we published nights that were
    # NOT happening (no DJ Friday, etc.). YBR messaged us — a real partner-trust
    # problem. The @tulsaybr Instagram scraper (source 'ybr_ig', Meta
    # business_discovery API) now works reliably, so YBR events come ONLY from
    # their ACTUAL current Instagram posts — never a hardcoded assumption. If the
    # IG scrape has a bad week, YBR simply isn't featured that week; we would
    # rather under-promote than post a ghost event for a partner. Enforced as a
    # HARD gate in tools/preflight_post.py (a featured YBR event MUST be ybr_ig).
    # Do NOT re-add hardcoded YBR nights here — see [[feedback_tulsagays_ybr_ig_only]].

    # ── Tulsa Eagle, 1338 E 3rd St - CONFIRMED FROM THE VENUE'S OWN POSTS ─────
    # Added 2026-09-09. The Eagle is Tulsa's main gay bar and it had contributed
    # ZERO events to the deck from its own Instagram, all year. The standing
    # diagnosis blamed the extractor. That was wrong: measured against 14 real
    # @tulsaeagle captions (2026-08-27..09-08, stored verbatim in
    # tests/fixtures/tulsa_eagle_ig_captions_2026-09-09.json), the extractor
    # produced 22 correctly-dated, correctly-named events and the announce window
    # dropped none of them. The venue simply posts ONCE A DAY, ON THE DAY, at
    # ~12:03pm CT - all 12 image posts land inside a two-minute window at 17:03
    # UTC. So it gives ZERO days of forward notice, and a Monday-morning weekly
    # deck can never see Tuesday through Sunday no matter how well extraction works.
    # That is why recurring is the right home for these, and the only one.
    #
    # THE BAR FOR BEING IN THIS LIST, set by two real failures above (the
    # FABRICATED Saturn Room drag bingo, and the stale YBR flyer that published
    # nights YBR was not running and cost partner trust): a night is listed only
    # if the VENUE'S OWN posts show it on the SAME weekday at the SAME time in TWO
    # SEPARATE WEEKS. Not a flyer, not an aggregator, not one sighting. Each entry
    # below names the two posts that confirm it, so any future session can re-check
    # the claim instead of trusting this comment.
    #
    # DELIBERATELY NOT LISTED - seen ONCE only, so unconfirmed by the rule above:
    #   Underwear Night (Wed 8pm, 09-02 only), Thirsty Thursday + the "weekly Dart
    #   Tourny" (Thu 2pm/6pm, 09-03 only), Tulsa Eagle Bingo (Sat 3pm, 09-05 only).
    #   The Saturday and Sunday 10pm parties change name every week (Leather Night,
    #   ICAO Comedy, Pop Bang, Robo-Techno, TouchTunes), so there is no recurring
    #   NAME to publish - those must keep coming from the live IG scrape.
    # Promote any of the above only after a second week's post confirms it.
    {
        "name": "Monday Movie Night",
        "day": "Monday",
        "freq": "weekly",
        "time": "7:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 2,
        # Confirmed: 2026-08-31 (/p/DctlNHNkb0q/, "THE BODYGUARD") and
        # 2026-09-07 (/p/Dc_mpRxDIpd/, "9 TO 5"), both "@7 sponsored by Circle
        # Cinema". The FILM changes weekly, so the name stays film-free here and
        # the live IG scrape supplies the title when it runs.
    },
    {
        "name": "Gaymer Night",
        "day": "Monday",
        "freq": "weekly",
        "time": "8:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 2,
        # Confirmed: 2026-08-31 (/p/DctlNHNkb0q/) and 2026-09-07
        # (/p/Dc_mpRxDIpd/), both "Gaymer Night @8".
    },
    {
        "name": "Tea Party Tuesday",
        "day": "Tuesday",
        "freq": "weekly",
        "time": "2:00 PM - 8:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 3,
        # Confirmed: 2026-09-01 (/p/DcwJ2RDCm71/) and 2026-09-08
        # (/p/DdCLZsqFM8J/) - word-for-word identical captions, "$7 Long Island
        # Iced Teas until 8PM". Priority 3: a drink special, not programming.
    },
    {
        "name": "Tulsa Eagle Tuesday Karaoke",
        "day": "Tuesday",
        "freq": "weekly",
        "time": "8:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 2,
        # Confirmed: 2026-09-01 (/p/DcwJ2RDCm71/) and 2026-09-08
        # (/p/DdCLZsqFM8J/), both "Tulsa Eagle Tuesday Karaoke @8 w/ KJ G-RAY".
    },
    {
        "name": "Friday Happy Hour at Tulsa Eagle",
        "day": "Friday",
        "freq": "weekly",
        "time": "2:00 PM - 8:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 3,
        # Confirmed: 2026-08-28 (/p/Dcl2rmMlXMC/, "$4 Imports until 8PM") and
        # 2026-09-04 (/p/Dc34PLCAcU7/, "Friday Happy Hour"). The 10pm Friday
        # party is named differently every week, so it is NOT listed here.
    },
    {
        "name": "Sunday Showdown Open Talent Night",
        "day": "Sunday",
        "freq": "weekly",
        "time": "Doors 9 PM, Show 11 PM",
        "venue": "Club Majestic, 124 N Boston Ave",
        "url": "https://qlist.app/events/Tulsa/The-Sunday-Showdown-Open-Talent-Night-at-Club-Majestic/16808",
        "priority": 1,
    },
    # allsoulschurch.org/visiting (read 2026-12-12): "All Souls offers two services every Sunday ... 9:00AM The Point
    # Humanist Service in Emerson Hall ... 11:00AM Sunday Service in the All Souls Sanctuary". This rule said one row
    # at "10:00 AM and 11:15 AM", so on Dec 13 the page sent readers to the church at 10, the hour of the members'
    # bylaws vote (allsoulschurch.org/congregationalmeetingdec: "Sunday, December 13, 2026 ... 10-11 AM") (round 6).
    {
        "name": "All Souls: The Point Humanist Service",
        "day": "Sunday",
        "freq": "weekly",
        "time": "9:00 AM",
        "venue": "All Souls Unitarian Church, 2952 S Peoria Ave",
        "url": "https://allsoulschurch.org/visiting",
        "priority": 2,
        "description": "The Point, All Souls' humanist service, in Emerson Hall. ASL interpretation is provided.",
    },
    {
        "name": "All Souls Unitarian Sunday Service",
        "day": "Sunday",
        "freq": "weekly",
        "time": "11:00 AM",
        "venue": "All Souls Unitarian Church, 2952 S Peoria Ave",
        "url": "https://allsoulschurch.org/visiting",
        "priority": 2,
        "description": "All Souls' 11:00 Sunday service in the sanctuary.",
    },
    # 1st occurrence of the month
    {
        "name": "Homo Hotel Happy Hour (HHHH)",
        "day": "Friday",
        "freq": "1st",
        "time": "6:00 PM - 8:00 PM",
        "venue": "DoubleTree by Hilton Tulsa Downtown, 616 W 7th St",
        "url": "https://www.meetup.com/homo-hotel-happy-hour/",
        "priority": 1,
    },
    {
        "name": "PFLAG Tulsa Monthly Meeting",
        "day": "Saturday",
        "freq": "1st",
        "time": "7:00 PM",
        "venue": "Youth Services of Tulsa, 311 S Madison Ave, Tulsa",
        "url": "https://pflag.org/chapter/pflag-tulsa",
        "priority": 1,
    },
    {
        # Venue ROTATES month to month -- never hardcode it (a stale Equality
        # Center venue once shipped on a slide). Left blank on purpose; the real
        # monthly venue comes from data/venue_overrides.json, and preflight_post
        # hard-blocks featuring this without a confirmed venue for the month.
        "name": "Queer Women's Collective",
        "day": "Wednesday",
        "freq": "1st",
        "time": "Evening",
        "venue": "",
        "venue_varies": True,
        "url": "https://www.facebook.com/queerwomenscollectivetulsa",
        "priority": 1,
    },
    {
        "name": "Relationships Outside the Box",
        "day": "Thursday",
        "freq": "1st",
        "time": "7:00 PM - 8:00 PM",
        "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
        "url": "https://okeq.org/okeq-events/relationships-outside-the-box",
        "priority": 1,
    },
    # 2nd occurrence of the month
    {
        "name": "Tulsa Area Prime Timers",
        "day": "Tuesday",
        "freq": "2nd",
        "time": "7:00 PM",
        "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
        # the group's own site, which OKEQ's calendar links for the Dec 8 meeting (round 6)
        "url": "http://www.tulsaareaprimetimers.com/",
        "priority": 2,
    },
    {
        "name": "Elote Drag Brunch",
        "day": "Saturday",
        "freq": "2nd",
        "time": "11:00 AM and 1:30 PM (two seatings)",
        "venue": "Elote Cafe & Catering, 514 S Boston Ave",
        "url": "https://www.eventbrite.com/o/elote-cafe-catering-17620608823",
        "priority": 1,
    },
    {
        # ARTSOK free outdoor concert series — every Tuesday in June, a fun
        # all-ages summer-night staple that queer Tulsans turn out for. Real,
        # verified (artsok.org / TulsaKids). Fills Tuesdays, which are otherwise
        # bare. Lineup rotates; description stays evergreen.
        "name": "Tuesdays in the Park Concert Series",
        "day": "Tuesday",
        "freq": "weekly",
        "months": [6],   # June only (artsok.org: every Tuesday in June); see the guard in scrape()
        "time": "7:00 PM - 9:00 PM",
        "venue": "Central Park, 1500 S Main St, Broken Arrow",
        "url": "https://www.artsok.org/",
        "priority": 2,
        "description": ("Free outdoor live music every Tuesday night this summer, with food trucks, "
                        "raffles, and a easy come-as-you-are crowd. Pack a blanket, grab a taco from a "
                        "truck, and post up near the stage before the band kicks off at 7."),
        "website_description": ("Tuesdays in the Park is the free, all-ages summer concert series at Central "
                        "Park in Broken Arrow, and it is one of those low-key gems that makes a weeknight "
                        "feel like a tiny festival. Live music runs 7 to 9, with food trucks, raffle prizes, "
                        "and a relaxed, friendly crowd spread out on the grass. No ticket, no dress code, just "
                        "a good excuse to be outside with people. Best-time tip: bring a blanket or a low chair, "
                        "show up around 6:45 to grab a spot and hit the food trucks before the line builds, and "
                        "stay loose, this is a chatting-with-strangers kind of night."),
    },
    {
        "name": "Green Country Bears Monthly Meetup",
        "day": "Thursday",
        "freq": "2nd",
        "time": "7:00 PM",
        "venue": "Restaurant varies -- check greencountrybears.com",
        "url": "https://greencountrybears.com",
        "priority": 2,
    },
    # 3rd occurrence of the month
    {
        "name": "Black Queer Tulsa Monthly Brunch",
        "day": "Sunday",
        "freq": "3rd",
        "time": "Check website for time",
        "venue": "Various locations, Tulsa",
        "url": "https://www.blackqueertulsa.org/events",
        "priority": 1,
        # blackqueertulsa.org/events (read 2026-11-11): "While most of our events are
        # open to non-Black friends, allies, and supporters, our monthly brunch is
        # exclusively for Black queer folks." W46's slide invited everyone; say who
        # it is for so no reader shows up and gets turned away.
        "description": ("Black Queer Tulsa's monthly Sunday brunch at a Black- and queer-friendly "
                        "spot. This one is for Black queer folks; BQT's other events welcome allies. "
                        "The location is announced in their Facebook group."),
        "website_description": ("Black Queer Tulsa's monthly Sunday brunch, held at a different Black- "
                                "and queer-friendly restaurant each month. Per Black Queer Tulsa, the "
                                "brunch is exclusively for Black queer folks, while most of their other "
                                "events are open to friends and allies. Locations are announced in "
                                "their private Facebook group; see blackqueertulsa.org/events."),
    },
]

# Day name -> weekday number (Monday=0)
DAY_MAP = {
    "Monday": 0,
    "Tuesday": 1,
    "Wednesday": 2,
    "Thursday": 3,
    "Friday": 4,
    "Saturday": 5,
    "Sunday": 6,
}

# Occurrence -> day-of-month range
OCCURRENCE_RANGES = {
    "1st": (1, 7),
    "2nd": (8, 14),
    "3rd": (15, 21),
    "4th": (22, 28),
}


def _get_week_dates(reference: datetime = None) -> List[datetime]:
    """Return a list of 7 datetime objects for Mon-Sun of the current week."""
    if reference is None:
        reference = datetime.now()
    monday = reference - timedelta(days=reference.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


def _matches_occurrence(date: datetime, freq: str) -> bool:
    """Return True if `date` matches the occurrence rule."""
    if freq == "weekly":
        return True
    # "last" = the final occurrence of this weekday in the month (next same
    # weekday is in the following month). Needed for YBR's Last-Thursday Karaoke
    # and Last-Monday Gaymer Night (added 2026-06-24).
    if freq == "last":
        return (date + timedelta(days=7)).month != date.month
    if freq in OCCURRENCE_RANGES:
        lo, hi = OCCURRENCE_RANGES[freq]
        return lo <= date.day <= hi
    return False


class RecurringScraper(BaseScraper):
    """Generate hardcoded recurring LGBTQ+ events for the current week."""

    source_name = "recurring"

    def scrape(self) -> List[Dict]:
        events = []
        week_dates = _get_week_dates()

        for entry in RECURRING:
            target_weekday = DAY_MAP.get(entry["day"])
            if target_weekday is None:
                logger.warning(f"[recurring] Unknown day '{entry['day']}' for '{entry['name']}'")
                continue

            for date in week_dates:
                if date.weekday() != target_weekday:
                    continue
                if not _matches_occurrence(date, entry["freq"]):
                    continue
                # Seasonal entries (2026-10-26): an optional "months" list limits an
                # entry to those calendar months. Tuesdays in the Park runs ONLY in
                # June (artsok.org), but "weekly" with no month limit projected it onto
                # every Tuesday of the year and W44 featured a Broken Arrow summer
                # concert on 10/27.
                if entry.get("months") and date.month not in entry["months"]:
                    continue

                date_str = date.strftime("%Y-%m-%d")
                ev = self.make_event(
                    name=entry["name"],
                    date=date_str,
                    time=entry.get("time", ""),
                    venue=entry.get("venue", ""),
                    # Hand-written copy on an entry used to be dropped here, so the
                    # Rainbow Reconstruction, Tuesdays in the Park and Black Queer
                    # Tulsa brunch descriptions never reached a slide or the site
                    # (W46 invited everyone to a brunch that is for Black queer folks).
                    description=entry.get("description", ""),
                    url=entry.get("url", ""),
                    priority=entry.get("priority", 2),
                )
                if entry.get("website_description"):
                    ev["website_description"] = entry["website_description"]
                    ev["copy_locked"] = True   # tools/gen_website_descriptions.py keeps it
                # Flag rotating-venue events so the override/preflight layer knows
                # not to trust a blank/stale venue (e.g. Queer Women's Collective).
                if entry.get("venue_varies"):
                    ev["venue_varies"] = True
                events.append(ev)
                # Each entry should only match once per week
                break

        logger.info(f"[recurring] Generated {len(events)} recurring events for this week")
        return events


def scrape() -> List[Dict]:
    """Module-level entry point."""
    return RecurringScraper().safe_scrape()


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    results = scrape()
    for e in results:
        print(f"  {e['date']} {e['name']} | {e['time']} | {e['venue']}")
    print(f"\nTotal: {len(results)} events")
