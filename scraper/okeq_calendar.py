"""Scraper for okeq.org/event-calendar/ (Oklahomans for Equality).

okeq.org is WordPress + Simple Calendar (google-calendar-events plugin v3.x).
Events are pre-rendered in the initial HTML as li.simcal-event elements and
fetched for additional months via AJAX.

AJAX endpoint: POST /wp-admin/admin-ajax.php
  action=simcal_default_calendar_draw_grid
  month=<1-12>
  year=<YYYY>
  id=<calendar_post_id>   (discovered from data-calendar-id attribute)
"""

import sys
import os
import re
import json
import logging
from datetime import datetime, date
from typing import List, Dict, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper

logger = logging.getLogger(__name__)

CALENDAR_URL = "https://okeq.org/event-calendar/"
AJAX_URL = "https://okeq.org/wp-admin/admin-ajax.php"

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}

# Garbage names that OKEQ renders as nav links / page artifacts
_GARBAGE = {
    "event calendar", "bruce goff event center", "event application",
    "our partners", "stay connected", "stay connected!",
}
# Not events a reader can go to: OKEQ's own governance meetings and building
# closure notices (2026-12-14: "Site Closing at 6:00pm" was W51 Thursday's
# featured pick, and "(Offsite) OkEq Board Meeting", a members' meeting, came
# next, listed at the Center though its own title says off-site). A children's scout
# troop that rents a room is nobody's night out either, and its hours are not ours to publish (2026-12-30).
_NOT_EVENT_RX = re.compile(
    r"\bboard\s+meeting\b|\bsite\s+clos(?:ing|ed)\b|\b(?:center|office|building|clinic)\s+(?:is\s+)?closed\b"
    r"|^\W*closed\b|\bokeq\s+clos(?:ed|e)\b|\bclose\s+\d|\b(?:girl|boy|cub)\s+scouts?\b|\bscout\s+troop\b",
    re.I)

# Venue: read the location OKEQ posts on each event, never assume its building
# (2026-12-10). Until then every row was stamped "Dennis R. Neill Equality
# Center", so the All Nations 2S Powwow (Cherokee Nation Powwow Grounds,
# Tahlequah), the Lambda Bowling League (AMF Sheridan Lanes), the Tulsa Pride x
# EBA Happy Hour (NEFF Brewing) and the off-site Fair Housing sessions all
# listed at the Center, and the W42 Event of the Week, Tulsa Pride 2026, went
# out at the Center when tulsapride.org had moved it to 6th & Frankfort.
CENTER_VENUE = "Dennis R. Neill Equality Center, 621 E 4th St"
_CENTER_RX = re.compile(r"621\s+e(?:ast)?\.?\s+4th|equality\s+center|dennis\s+r\.?\s+neill", re.I)
# OKEQ posts bare room names ("Wellness Room", "Lynn Riggs Theater", "Event
# Center") only for rooms in its own building.
_ROOM_RX = re.compile(r"\b(?:room|theat(?:er|re)|library|clinic|event\s+center|gallery|conference)\b", re.I)
_PLACE_RX = re.compile(r"\d|,\s*(?:ok|oklahoma)\b", re.I)
_OFFSITE_RX = re.compile(r"\boff[- ]?site\b|not\s+held\s+on[- ]?site", re.I)
_CENTER_TEXT_RX = re.compile(
    r"equality\s+center|621\s+e(?:ast)?\.?\s+4th|lynn?\s+riggs|rainbow\s+library|wellness\s+room"
    r"|glass\s+conference|okeq\s+health\s+clinic|bruce\s+goff\s+event\s+center", re.I)


def okeq_venue(posted: str, name: str, description: str = "") -> str:
    """Venue for one OKEQ calendar event.

    posted: the event's location as OKEQ shows it. When no location is set,
    Simple Calendar repeats the event title there, which counts as none.
    A real place is kept as posted; the Center's address or one of its rooms
    becomes the Center. With no location, an off-site event gets no venue, an
    event whose own text puts it in the Center gets the Center, and anything
    else gets no venue rather than a guess.
    """
    loc = (posted or "").strip()
    if loc and loc.lower() != (name or "").strip().lower():
        if _CENTER_RX.search(loc):
            # A title that says off-site beats a location field left on the
            # Center: it is somewhere else, and we don't know where (2026-12-14).
            if _OFFSITE_RX.search(name or ""):
                return ""
            return CENTER_VENUE
        if _ROOM_RX.search(loc) and not _PLACE_RX.search(loc):
            return CENTER_VENUE
        loc = re.sub(r",?\s*(?:USA|United States)\s*$", "", loc, flags=re.I)
        loc = re.sub(r"\s+\d{5}(?:-\d{4})?(?=,|$)", "", loc)
        return loc.strip(" ,")
    text = f"{name or ''} {description or ''}"
    if _OFFSITE_RX.search(text):
        return ""
    if _CENTER_TEXT_RX.search(text):
        return CENTER_VENUE
    return ""


class OKEQCalendarScraper(BaseScraper):
    """Scrape okeq.org event calendar via Simple Calendar HTML + AJAX."""

    source_name = "okeq"

    def scrape(self) -> List[Dict]:
        soup = self.fetch_page(CALENDAR_URL)
        if not soup:
            logger.warning("[okeq] Could not fetch calendar page")
            return []

        # Discover calendar post ID from the widget's data attribute
        cal_div = soup.find("div", attrs={"data-calendar-id": True})
        cal_id = cal_div["data-calendar-id"] if cal_div else "5945"
        logger.info(f"[okeq] Calendar post ID: {cal_id}")

        # Parse events already in the initial HTML (current month)
        events_by_key: dict = {}
        self._parse_events_from_soup(soup, events_by_key)
        logger.info(f"[okeq] Initial page: {len(events_by_key)} events")

        # Always fetch the next month too (weekly scrapes span month boundaries)
        today = date.today()
        months_to_fetch = self._months_to_fetch(today)
        for month, year in months_to_fetch:
            extra = self._fetch_month_ajax(cal_id, month, year)
            before = len(events_by_key)
            self._parse_events_from_soup(extra, events_by_key)
            logger.info(f"[okeq] Month {year}-{month:02d}: +{len(events_by_key)-before} new events")
            self._random_delay()

        result = list(events_by_key.values())
        logger.info(f"[okeq] Total events scraped: {len(result)}")
        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _months_to_fetch(self, today: date) -> List[Tuple[int, int]]:
        """Return (month, year) pairs to fetch via AJAX beyond the current page."""
        months = []
        # Always get next month (current week may extend into it)
        if today.month == 12:
            months.append((1, today.year + 1))
        else:
            months.append((today.month + 1, today.year))
        return months

    def _fetch_month_ajax(self, cal_id: str, month: int, year: int):
        """Fetch a calendar month via the Simple Calendar AJAX endpoint."""
        try:
            resp = self.session.post(AJAX_URL, data={
                "action": "simcal_default_calendar_draw_grid",
                "month": str(month),
                "year": str(year),
                "id": cal_id,
            }, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            if not data.get("success"):
                logger.warning(f"[okeq] AJAX {year}-{month:02d} not successful: {data.get('data','')[:100]}")
                return None
            from bs4 import BeautifulSoup
            return BeautifulSoup(data["data"], "html.parser")
        except Exception as e:
            logger.warning(f"[okeq] AJAX failed for {year}-{month:02d}: {e}")
            return None

    def _parse_events_from_soup(self, soup, events_by_key: dict) -> None:
        """Extract events from a BeautifulSoup object and add to events_by_key."""
        if not soup:
            return
        for li in soup.find_all("li", class_="simcal-event"):
            event = self._parse_event_li(li)
            if not event:
                continue
            key = f"{event['date']}|{event['name'].lower()}"
            if key not in events_by_key:
                events_by_key[key] = event

    def _parse_event_li(self, li) -> Optional[Dict]:
        title_el = li.find("span", class_="simcal-event-title")
        if not title_el:
            return None
        name = title_el.get_text(strip=True)
        if not name or len(name) < 4:
            return None
        if name.lower() in _GARBAGE:
            return None
        if _NOT_EVENT_RX.search(name):
            return None

        details_el = li.find("div", class_="simcal-event-details")
        details_text = details_el.get_text(" ", strip=True) if details_el else ""

        # Date: "May 1, 2026 | 9:00 am - 4:00 pm"
        date_m = re.search(
            r"(January|February|March|April|May|June|July|August|September|October|November|December)"
            r"\s+(\d{1,2}),?\s+(\d{4})",
            details_text,
        )
        if not date_m:
            return None
        month_name = date_m.group(1).lower()
        day = int(date_m.group(2))
        year = int(date_m.group(3))
        date_str = f"{year}-{MONTHS[month_name]:02d}-{day:02d}"

        # Time: first "H:MM am/pm" token
        time_m = re.search(r"(\d{1,2}:\d{2}\s*(?:am|pm))", details_text, re.IGNORECASE)
        time_str = time_m.group(1).upper() if time_m else ""

        # URL
        # Skip contact links: the first <a> is often a mailto:/tel:, which was
        # glued onto the domain and shipped as "https://okeq.orgmailto:..."
        # (5 broken W38 website links, 2026-09-15).
        url = ""
        for link in li.find_all("a", href=True):
            href = link["href"].strip()
            if not href or href.lower().startswith(("mailto:", "tel:", "javascript:", "#")):
                continue
            url = href if href.startswith("http") else "https://okeq.org/" + href.lstrip("/")
            break
        # No link of its own: link the calendar page it was read from, which is where the reader can check it
        # (round 5: 10 support groups and clinics shipped with no link at all, and their share pages had none)
        listing_page = CALENDAR_URL
        if not url:
            url = CALENDAR_URL

        # Description: full details text minus the title
        desc = details_text.replace(name, "").strip()[:400]

        # Location as posted: the address span's text, or its schema.org meta
        posted = ""
        addr_el = li.find(class_="simcal-event-address")
        if addr_el:
            posted = addr_el.get_text(" ", strip=True)
            if not posted:
                meta = addr_el.find("meta", attrs={"itemprop": "address"})
                posted = (meta.get("content") or "").strip() if meta else ""
        desc_el = li.find(class_="simcal-event-description")
        body = desc_el.get_text(" ", strip=True) if desc_el else desc

        ev = self.make_event(
            name=name,
            date=date_str,
            time=time_str,
            venue=okeq_venue(posted, name, body),
            description=desc,
            url=url,
            priority=1,
        )
        # the page the row was read from, kept apart from its own link: a "Postponed Until January" title is said
        # on this calendar, not on the ticket page the title links to
        ev["listing_page"] = listing_page
        # the calendar's own words, kept apart from `description`: content/generator.py rewrites every OKEQ row's
        # description from a template (_FORCE_REWRITE_SOURCES), so without this the page never had OKEQ's sentence
        # ("Doors open at 7 and show at 7:30", "A first-time interview is required") to read (round 6)
        # Only the event's own description counts: with none, `desc` is the date-and-time header ("December 10,
        # 2026 | 6:30 pm - 8:30 pm"), which says nothing about the event (OKEQ's bare "MAST" row)
        if desc_el and body:
            ev["source_description"] = body[:600]
        # the row IS the organizer's own dated entry, read this minute; a called-off one says so in its title. Without this no Center
        # evening could be a pick, because the entry has no page of its own for the source check to open (2026-12-30)
        ev["human_verified"] = {"evidence_url": CALENDAR_URL, "action": "verified", "seen": re.sub(r"\s+", " ", details_text)[:160],
                                "by": "the organizer's own calendar: machine read of this day's entry, not a human check",
                                "at": datetime.now().isoformat(timespec="seconds")}
        return ev


def scrape() -> List[Dict]:
    return OKEQCalendarScraper().safe_scrape()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    results = scrape()
    results.sort(key=lambda e: e["date"])
    for e in results:
        print(f"  {e['date']} | {e['name'][:55]:55} | {e.get('time', '')}")
    print(f"\nTotal: {len(results)} events")
