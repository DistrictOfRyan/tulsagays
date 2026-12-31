"""Recurring LGBTQ+ events for Tulsa: the words for each, dated for the current week (Monday to Sunday).

A row with "guide" is one of the nights in data/every_week.json, which keeps the venue's own words for it.
scraper/every_week.py reads those again before every weekly build, and the row is made only when the venue announced the
night in the last two weeks (a monthly one in the last 45 days).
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
        "guide": "Lambda Bowling League",
        "day": "Monday",
        "freq": "weekly",
        "time": "7:00 PM - 9:00 PM",
        "venue": "AMF Sheridan Lanes, 3121 S Sheridan Rd",
        "url": "https://okeq.org/event-calendar/",
        "priority": 1,
    },
    {
        # The Tuesday queer support group stood here until 2026-12-31. The counseling center's own page no longer lists it; it lists this one,
        # free and open to the public, with sign-up. The term starts January 11, 2027.
        "name": "Queering Body Image Group at OSU Tulsa",
        "guide": "Queering Body Image Group",
        "day": "Wednesday",
        "freq": "weekly",
        "from": "2027-01-13",
        "time": "4:00 PM",
        "venue": "OSU Tulsa, 700 N Greenwood Ave",
        "url": "https://tulsa.okstate.edu/counselingcenter",
        "description": "A free group for LGBTQ+ people at OSU Tulsa's counseling center, open to the public. Sign up on its page first.",
        "priority": 1,
    },
    {
        "name": "Gender Support Group",
        "guide": "Gender Support",
        "day": "Wednesday",
        "freq": "weekly",
        "time": "7:00 PM - 8:30 PM",
        "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
        "url": "https://okeq.org/event-calendar/",
        "description": ("Oklahomans for Equality's weekly support group for transgender and intersex people. "
                        "Before a first visit, call 918-743-4297 for a short interview."),
        "website_description": ("Gender Support meets every Wednesday from 7 to 8:30 PM at the Dennis R. Neill Equality Center, "
                                "621 E 4th St. It's support, education and company for transgender and intersex people. Second "
                                "Wednesdays split into groups for non-binary people, trans men and trans women. Before your first "
                                "meeting there's a short interview: call 918-743-4297 to set it up."),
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
    # The Tuesday Zoom meeting ended: AA Oklahoma's own data, changed 2026-12-28, says "There will no longer be a
    # Tuesday night ZOOM meeting. In person only on Saturday."
    # AA Oklahoma's meeting guide data (read 2026-12-12, round 8): the Saturday meeting is "lambda-unity-3", 17:00 to
    # 18:00, in person at Fellowship Congregational, 2900 S Harvard Ave, an open meeting ("Now in person at new
    # location"). This entry had no place and linked the Tuesday Zoom meeting's page.
    {
        "name": "Lambda Unity Group (LGBTQ+ AA Meeting)",
        "guide": "Lambda Unity, an open LGBTQ+ AA meeting",
        "day": "Saturday",
        "freq": "weekly",
        "time": "5:00 PM - 6:00 PM",
        "venue": "Fellowship Congregational Church, 2900 S Harvard Ave",
        "description": "An open LGBTQ+ AA meeting, in person, every Saturday from 5 to 6.",
        "website_description": ("Lambda Unity is an LGBTQ+ AA meeting at Fellowship Congregational, 2900 S Harvard Ave, every "
                                "Saturday from 5 to 6 PM. It's an open meeting, so anyone may sit in, and the last Saturday of "
                                "the month is a birthday and speaker meeting."),
        "url": "https://aaoklahoma.org/meetings/lambda-unity-3/",
        "priority": 3,
    },
    # Club Majestic runs a different show under a different name each week and posts it by about Wednesday, so its own post
    # replaces these rows once it is out (tools/site_list.yields_to_dated). This one used to say DRAGNIFICENT! at 10, a name
    # the club last used on 2026-10-22 for a show that starts at 11.
    {
        "name": "Thursday Drag Show at Club Majestic",
        "guide": "Thursday drag show",
        "day": "Thursday",
        "freq": "weekly",
        "time": "Doors 9 PM, Show 11 PM",
        "venue": "Club Majestic, 124 N Boston Ave",
        "url": "https://www.instagram.com/clubmajestictulsa/",
        "priority": 1,
        "description": ("Club Majestic's Thursday drag show. Doors at 9, show at 11, 18 to enter. The name changes every week, "
                        "and the club posts it on Instagram."),
        "website_description": ("Drag every Thursday at Club Majestic, 124 N Boston Ave. Doors are at 9 PM, the show starts at "
                                "11, and you can enter at 18. The show and its name change from week to week (lately the first "
                                "Thursday is Drag Roulette, where the crowd picks the music), and the club posts each one on "
                                "Instagram, @clubmajestictulsa, a few days ahead."),
    },
    {
        "name": "Ho You Think You Can Dance",
        "guide": "Ho You Think You Can Dance",
        "day": "Friday",
        "freq": "weekly",
        "time": "9:00 PM",   # not the contest's 12:30 AM: on a Friday row that reads as the night before
        "venue": "Club Majestic, 124 N Boston Ave",
        "url": "https://www.instagram.com/clubmajestictulsa/",
        "priority": 2,
        "description": ("Club Majestic's Friday dance contest. Doors at 9, 18 to enter. Sign up at the DJ booth by midnight; "
                        "the contest starts at 12:30 AM."),
        "website_description": ("Friday is dance contest night at Club Majestic, 124 N Boston Ave. Doors are at 9 PM and you can "
                                "enter at 18. Sign up at the DJ booth by midnight, and the contest starts at 12:30 AM. Most "
                                "Fridays open with a drag show at 9:30 PM; the club names it on Instagram, @clubmajestictulsa."),
    },
    {
        "name": "Shake It Up Saturday",
        "guide": "Shake It Up Saturday",
        "day": "Saturday",
        "freq": "weekly",
        "time": "9:00 PM",
        "venue": "Club Majestic, 124 N Boston Ave",
        "url": "https://www.instagram.com/clubmajestictulsa/",
        "priority": 2,
        "description": "Club Majestic's Saturday dance party. Doors at 9, 21 to enter, no cover until 10.",
        "website_description": ("Saturday is the dance party at Club Majestic, 124 N Boston Ave. Doors are at 9 PM, it's 21 to "
                                "enter, and there's no cover until 10. Lately the first and third Saturdays start with a drag "
                                "show at 9:30 PM; the club posts which on Instagram, @clubmajestictulsa."),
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
    # DELIBERATELY NOT LISTED: the Friday, Saturday and Sunday 10pm parties change name every week (Leather Night,
    # Robo-Techno, Holiday Hangover), so there is no recurring NAME to publish - those come from the live IG scrape.
    {
        # The bar's posts and Facebook events put it on 5/2, 9/19, 10/3, 11/7, 11/21, 12/5, 12/19 and 1/2: always a first or third Saturday, always at 3.
        "name": "Tulsa Eagle Bingo",
        "guide": "Eagle Bingo",
        "day": "Saturday",
        "freq": "1st+3rd",
        "time": "3:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "description": "Bingo at 3 in the afternoon at the Tulsa Eagle, on the first and third Saturday of the month.",
        "priority": 2,
    },
    {
        "name": "Monday Movie Night",
        "guide": "Monday Movie Night",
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
        "guide": "Gaymer Night",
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
        "guide": "Tea Party Tuesday",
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
        "guide": "Tuesday Karaoke",
        "day": "Tuesday",
        "freq": "weekly",
        "time": "9:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 2,
        # Confirmed: 2026-09-01 (/p/DcwJ2RDCm71/) and 2026-09-08
        # (/p/DdCLZsqFM8J/), both "Tulsa Eagle Tuesday Karaoke @8 w/ KJ G-RAY".
        # By December it says "Karaoke @9" (2026-12-29); the bar opens the evening at 8.
    },
    {
        "name": "Friday Happy Hour at Tulsa Eagle",
        "guide": "Friday Happy Hour",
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
    # Underwear Night: every Wednesday from 2026-11-04 through 2026-12-30 in the bar's own posts. Thirsty Thursday: 2026-09-03
    # and every Thursday since November, the last on 2026-12-24. (Read again every week by scraper/every_week.py.)
    {
        "name": "Underwear Night",
        "guide": "Underwear Night",
        "day": "Wednesday",
        "freq": "weekly",
        "time": "8:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 2,
        "description": "Every Wednesday at the Tulsa Eagle, from 8 until close. Domestic bottles are $3 or $4 until 8.",
    },
    {
        "name": "Thirsty Thursday at Tulsa Eagle",
        "guide": "Thirsty Thursday",
        "day": "Thursday",
        "freq": "weekly",
        "time": "2:00 PM - 8:00 PM",
        "venue": "Tulsa Eagle, 1338 E 3rd St",
        "url": "https://www.instagram.com/tulsaeagle/",
        "priority": 3,
        "description": "The Tulsa Eagle's Thursday happy hour: $7 Western Son cocktails until 8.",
    },
    {
        "name": "The Sunday Show at Club Majestic",
        "guide": "The Sunday show",
        "day": "Sunday",
        "freq": "weekly",
        "time": "Doors 9 PM, Show 11 PM",
        "venue": "Club Majestic, 124 N Boston Ave",
        "url": "https://www.instagram.com/clubmajestictulsa/",
        "priority": 1,
        "description": ("Club Majestic's Sunday show. Doors at 9, 18 to enter. Often it's the Sunday Showdown, an open talent "
                        "night for the first five to sign up; the club posts each week's on Instagram."),
        "website_description": ("Sunday is show night at Club Majestic, 124 N Boston Ave. Doors are at 9 PM, the show usually "
                                "starts at 11, and you can enter at 18. Many Sundays it's the Sunday Showdown, an open talent "
                                "night: sign-up starts at 9 and only the first five get in. The last Sunday of the month is the "
                                "Sunday Spotlight, with guest performers. The club posts each week's show on Instagram, "
                                "@clubmajestictulsa."),
    },
    # allsoulschurch.org/visiting (read 2026-12-12): "All Souls offers two services every Sunday ... 9:00AM The Point
    # Humanist Service in Emerson Hall ... 11:00AM Sunday Service in the All Souls Sanctuary". This rule said one row
    # at "10:00 AM and 11:15 AM", so on Dec 13 the page sent readers to the church at 10, the hour of the members'
    # bylaws vote (allsoulschurch.org/congregationalmeetingdec: "Sunday, December 13, 2026 ... 10-11 AM") (round 6).
    {
        "name": "All Souls: The Point Humanist Service",
        "guide": "All Souls Unitarian services",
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
        "guide": "All Souls Unitarian services",
        "day": "Sunday",
        "freq": "weekly",
        "time": "11:00 AM",
        "venue": "All Souls Unitarian Church, 2952 S Peoria Ave",
        "url": "https://allsoulschurch.org/visiting",
        "priority": 2,
        "description": "All Souls' 11:00 Sunday service in the sanctuary.",
    },
    # Two bars side by side on S Elgin, neither of them a gay bar; found on 2026-12-31 on Tulsa House of Drag's list of the month's shows.
    {
        # @themaxretropub, 2026-12-16: "Do you like drag shows?! We got em! First and third Wednesday of the month!"; shows at 10 on 11/18, 12/2, 12/16
        "name": "Power Up Wednesdays: Drag at The Max Retropub",
        "guide": "Power Up Wednesdays",
        "day": "Wednesday",
        "freq": "1st+3rd",
        "time": "10:00 PM",
        "venue": "The Max Retropub, 114 S Elgin Ave",
        "url": "https://www.instagram.com/themaxretropub/",
        "description": "Drag shows in an eighties arcade bar, hosted by Karma Eclectic, on the first and third Wednesday. 21 and over.",
        "priority": 1,
    },
    {
        # @themaxretropub said it on 11/15, 11/23, 12/6, 12/13 and 12/21, the last time as "SUNDAY FUNDAY DRAG BINGO AT 2ish"
        "name": "Sunday Bingo at The Max Retropub",
        "guide": "Sunday bingo",
        "day": "Sunday",
        "freq": "weekly",
        "time": "2:00 PM",
        "venue": "The Max Retropub, 114 S Elgin Ave",
        "url": "https://www.instagram.com/themaxretropub/",
        "description": "Bingo around 2 with a DJ in an eighties arcade bar, free donuts on many Sundays, and some weeks it's drag bingo.",
        "priority": 2,
    },
    {
        # @studio.66_, 2026-12-30: "taking over The Rabbit Hole every damn Friday this season". The first night, January 8, is its own row in manual_events.json.
        "name": "RuPaul's Drag Race Watch Party",
        "guide": "Drag Race watch party",
        "day": "Friday",
        "freq": "weekly",
        "from": "2027-01-15",
        "time": "7:00 PM",
        "venue": "The Rabbit Hole, 116 S Elgin Ave",
        "url": "https://www.instagram.com/studio.66_/",
        "description": "Studio 66 shows the new episode every Friday this season, with Tracy La Louisianne hosting.",
        "priority": 1,
    },
    # 1st occurrence of the month
    {
        "name": "Homo Hotel Happy Hour (HHHH)",
        "guide": "Homo Hotel Happy Hour",
        "day": "Friday",
        "freq": "1st",
        "time": "6:00 PM - 8:00 PM",
        "venue": "DoubleTree by Hilton Tulsa Downtown, 616 W 7th St",
        "url": "https://www.meetup.com/homo-hotel-happy-hour/",
        "priority": 1,
    },
    {
        "name": "PFLAG Tulsa Monthly Meeting",
        "guide": "PFLAG Tulsa",
        "day": "Saturday",
        "freq": "1st",
        "time": "7:00 PM",
        "venue": "Youth Services of Tulsa, 311 S Madison Ave, Tulsa",
        "url": "https://tulsapflag.org/",
        "description": ("PFLAG Tulsa's monthly meeting for LGBTQ+ people, their families and allies, on the first Saturday "
                        "at 7."),
        "website_description": ("PFLAG Tulsa meets on the first Saturday of each month at 7 PM, at Youth Services of Tulsa, "
                                "311 S Madison Ave. It's for LGBTQ+ people, their families and the friends who want to back them "
                                "up. Check tulsapflag.org first: December's meeting was across the street in the annex."),
        "priority": 1,
    },
    {
        # Venue ROTATES month to month -- never hardcode it (a stale Equality
        # Center venue once shipped on a slide). Left blank on purpose; the real
        # monthly venue comes from data/venue_overrides.json, and preflight_post
        # hard-blocks featuring this without a confirmed venue for the month.
        "name": "Queer Women's Collective",
        "guide": "Queer Women's Collective",
        "day": "Wednesday",
        "freq": "1st",
        "time": "5:30 PM - 7:30 PM",
        "venue": "",
        "venue_varies": True,
        "url": "https://www.instagram.com/qwc_tul/",
        # the group's own posts of August, November 23 and December 27, 2026 all say 5:30-7:30; okeq.org's calendar still shows 5 to 6:30
        "description": ("A monthly get-together for queer women, on the first Wednesday, 5:30 to 7:30. Trans and nonbinary people are part of it, allies are welcome. "
                        "The place changes every month."),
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
        "guide": "Tulsa Area Prime Timers",
        "day": "Tuesday",
        "freq": "2nd",
        "time": "7:00 PM",
        "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
        # the group's own site, which OKEQ's calendar links for the Dec 8 meeting (round 6)
        "url": "http://www.tulsaareaprimetimers.com/",
        "priority": 2,
        "description": ("The Prime Timers' monthly meeting for mature-minded gay and bisexual men, 21 and over, on the second "
                        "Tuesday. Visitors are welcome."),
    },
    {
        "name": "Elote Drag Brunch",
        "guide": "Elote Drag Brunch",
        "day": "Saturday",
        "freq": "2nd",
        "time": "11:00 AM and 1:30 PM (two seatings)",
        "venue": "Elote Cafe & Catering, 514 S Boston Ave",
        "url": "https://www.elotetulsa.com/events",
        "description": "Elote's monthly drag brunch, on the second Saturday: two shows, 11 AM and 1:30 PM.",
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
        "guide": "Green Country Bears",
        "day": "Thursday",
        "freq": "2nd",
        "time": "7:00 PM",
        "venue": "A local restaurant (see the club's calendar)",
        "description": ("Green Country Bears' monthly dinner, the second Thursday at 7:00 pm, at a local restaurant the club "
                        "names on its calendar and Facebook page."),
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
    return any(lo <= date.day <= hi for lo, hi in (OCCURRENCE_RANGES[f] for f in freq.split("+") if f in OCCURRENCE_RANGES))   # "1st+3rd" is both


class RecurringScraper(BaseScraper):
    """Generate hardcoded recurring LGBTQ+ events for the current week."""

    source_name = "recurring"

    def scrape(self) -> List[Dict]:
        from scraper import every_week
        events, guide = [], every_week.load()
        week_dates = _get_week_dates()

        for entry in RECURRING:
            target_weekday = DAY_MAP.get(entry["day"])
            if target_weekday is None:
                logger.warning(f"[recurring] Unknown day '{entry['day']}' for '{entry['name']}'")
                continue

            seen = at = None
            if entry.get("guide"):
                on, seen, at = every_week.on_this_week(entry["guide"], doc=guide)
                if not on:
                    logger.info(f"[recurring] '{entry['name']}' left out: last announced {seen or 'never'}")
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
                if date.strftime("%Y-%m-%d") < entry.get("from", ""):   # a season that hasn't started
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
                if seen:
                    ev["announced"], ev["announced_at"] = seen.isoformat(), at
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
