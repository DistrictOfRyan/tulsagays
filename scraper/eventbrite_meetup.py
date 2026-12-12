"""Scraper for Eventbrite and Meetup LGBTQ events in Tulsa.

Eventbrite primary path:
1. Public search API: https://www.eventbrite.com/api/v3/destination/search/
   - Returns JSON with events including start_date, start_time, venue.name
2. JSON-LD structured data from search result pages (fallback)
3. Event link extraction (last resort, no dates)

Meetup: JSON-LD from search pages + link extraction fallback.
"""

import sys
import os
import re
import json
import logging
import urllib.parse
from typing import List, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper
from scraper.relevance import compile_lgbtq_keywords
from scraper.tz_guard import iso_to_local

logger = logging.getLogger(__name__)

SEARCH_TERMS = [
    # LGBTQ-first (highest priority for relevance/scoring)
    "lgbtq",
    "pride",
    "queer",
    "gay",
    "drag",
    "trans",
    "rainbow",
    "sonic ray",  # The Sonic Ray — inclusive sound baths, community partner
    # General "things to do" so EVERY day has fun options to feature. Loosened
    # relevance keeps the Tulsa-area ones; featured selection still floats the
    # queer/fun picks first and all of them land on the website.
    "music",
    "comedy",
    "nightlife",
    "performing-arts",
    "food-and-drink",
    "things-to-do",
]

LGBTQ_KEYWORDS = [
    "lgbtq", "lgbt", "queer", "gay", "lesbian", "bisexual", "trans",
    "transgender", "nonbinary", "non-binary", "drag", "pride", "rainbow",
    "equality", "homo", "sapphic", "two-spirit", "twospirit",
    "gender", "okeq", "sonic ray", "twisted arts", "council oak",
]

_LGBTQ_RX = compile_lgbtq_keywords(LGBTQ_KEYWORDS)


def _is_lgbtq_relevant(name: str, description: str = "", venue: str = "") -> bool:
    """Return True if any field contains an LGBTQ keyword (word-boundary match)."""
    combined = " ".join([name, description, venue]).lower()
    return bool(_LGBTQ_RX.search(combined))


# Tulsa metro area — Tulsa proper plus the immediate suburbs we'll cover.
TULSA_AREA_CITIES = {
    "tulsa", "broken arrow", "bixby", "owasso", "sand springs",
    "jenks", "skiatook", "glenpool", "sapulpa", "catoosa", "coweta",
}

# Substrings that indicate the event is in another metro. Matched
# against the full URL + name + venue + description, so a Meetup
# group slug like 'consciousgirlfrienddallas' triggers a reject.
NON_TULSA_HINTS = [
    "dallas", "fortworth", "fort worth", "austin", "houston", "sanantonio", "san antonio",
    "okc", "oklahomacity", "oklahoma city",
    "kansascity", "kansas city",
    "shreveport", "neworleans", "new orleans",
    "littlerock", "little rock",
    "wichita", "denver", "phoenix",
    "springfield", "joplin", "stlouis", "st. louis", "st louis",
    "memphis", "nashville",
    "fayetteville", "bentonville", "rogers",
    "chicago", "minneapolis", "atlanta", "seattle",
    "norman", "stillwater", "lawton", "edmond",
    # Mexico metros (2026-07-06: the machine now lives in Puerto Vallarta, and
    # Meetup's IP geolocation started returning CDMX events - 8 leaked into W28).
    "cdmx", "ciudad de mexico", "ciudad de méxico", "mexico city",
    "polanco", "mazaryk", "condesa", "roma norte", "coyoacan", "coyoacán",
    "guadalajara", "monterrey", "puerto vallarta", "zona romantica", "zona romántica",
]


def _is_tulsa_area(name: str = "", url: str = "", venue: str = "",
                    description: str = "", location: dict = None) -> bool:
    """Best-effort filter: reject events we can prove are not in the Tulsa metro.

    Strategy: if any signal (url slug, name, venue, description, structured
    address) names another city/region we know isn't Tulsa, bail. If we
    have explicit structured location data, the city must be in
    TULSA_AREA_CITIES or the region must be Oklahoma. Otherwise (no
    location info at all) we accept, since the search query already
    targeted Tulsa.
    """
    haystack = " ".join([url or "", name or "", venue or "", description or ""]).lower()

    for hint in NON_TULSA_HINTS:
        if hint in haystack:
            return False

    if isinstance(location, dict):
        addr = location.get("address") or {}
        if isinstance(addr, dict):
            city = (addr.get("addressLocality") or "").lower().strip()
            region = (addr.get("addressRegion") or "").lower().strip()
            if city:
                # Explicit city — must be Tulsa-area.
                return city in TULSA_AREA_CITIES
            if region and region not in ("ok", "oklahoma"):
                # Explicit non-OK region.
                return False
        loc_name = (location.get("name") or "").lower()
        if loc_name:
            # If venue name explicitly mentions a non-Tulsa city we already
            # caught it above. Otherwise accept.
            pass

    return True

# ---------------------------------------------------------------------------
# CITY GEO, derived from this site's own config (2026-09-07).
#
# WHY: these three values used to be hardcoded and were copied city-to-city by
# find-replace. On LexingtonGays all three still pointed at Oklahoma:
#   LEXINGTON_BBOX  == Tulsa's exact box "36.05,-96.05,36.25,-95.85"
#   eventbrite      d/ok--lexington    -> Lexington, OKLAHOMA (pop. ~2,000)
#   meetup          us--ok--lexington  -> same, 25mi of which reaches OKC
# The site scraped Oklahoma for months and geo_guard cleaned up downstream.
# Deriving from config makes this file genuinely shared, as SHARED_FILES in
# sync_from_tulsa.py already claims, so a sync can no longer plant a wrong city.
#
# FAIL CLOSED: if the city cannot be resolved we return None and the caller
# SKIPS the scrape. Never guess, a confidently wrong city is worse than no data.
# ---------------------------------------------------------------------------
def _city_geo():
    """Return (slug, bbox) for this site, or (None, None) if unresolvable."""
    try:
        import config as _cfg
    except Exception:
        return None, None
    city = (getattr(_cfg, "CITY_NAME", "") or "").strip()
    state = (getattr(_cfg, "CITY_STATE", "") or "").strip()
    bbox = (getattr(_cfg, "CITY_BBOX", "") or "").strip() or None
    if not city or not state:
        return None, bbox
    return f"{state.lower()}--{city.lower().replace(' ', '-')}", bbox


CITY_SLUG, CITY_BBOX = _city_geo()

EVENTBRITE_API = "https://www.eventbrite.com/api/v3/destination/search/"
EVENTBRITE_SEARCH_URL = (
    "https://www.eventbrite.com/d/" + CITY_SLUG + "/{query}/" if CITY_SLUG else ""
)


def _iso_to_time(iso: str) -> str:
    """ISO start -> '6:00 PM' in Tulsa local time (UTC-aware via tz_guard). Empty on failure."""
    _, hm = iso_to_local(iso or "")
    if not hm:
        return ""
    h, mnt = int(hm[:2]), hm[3:5]
    return f"{h % 12 or 12}:{mnt} {'AM' if h < 12 else 'PM'}"


def _backfill_dates_from_detail(scraper, events: List[Dict], cap: int = 35) -> List[Dict]:
    """Recover dates for events scraped via the dateless link/last-resort path
    (gap G51). Eventbrite's public search API now returns HTTP 405 (dead for
    everyone), so the scrapers fall through to link extraction which produces
    events with `date=""` — 68% of lexingtongays W28 events were undated this
    way and therefore never displayed. Each dateless event still carries its
    detail URL, and every Eventbrite/Meetup event PAGE embeds JSON-LD with a
    real `startDate`. Fetch the detail page and fill date + time from it.

    Bounded by `cap` detail fetches so a thin week can't stall the scrape.
    Failures are skipped silently — the event stays dateless and is dropped by
    the runner's current-week filter, exactly as before this fix.
    """
    fetched = 0
    for ev in events:
        if ev.get("date"):
            continue
        url = ""
        if ev.get("source_urls"):
            url = ev["source_urls"][0]
        url = url or ev.get("url") or ""
        if not url or not url.startswith("http"):
            continue
        if fetched >= cap:
            break
        fetched += 1
        soup = scraper.fetch_page(url)
        if not soup:
            scraper._random_delay()
            continue
        start = ""
        for script in soup.find_all("script", type="application/ld+json"):
            raw = script.string or script.get_text() or ""
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            for it in (obj if isinstance(obj, list) else [obj]):
                if isinstance(it, dict) and it.get("startDate"):
                    start = it["startDate"]
                    break
            if start:
                break
        if start:
            _d, _ = iso_to_local(start)
            ev["date"] = _d or start[:10]
            if not ev.get("time"):
                ev["time"] = _iso_to_time(start)
            logger.info(f"[{scraper.source_name}] backfilled date {ev['date']} for '{ev.get('name','')[:40]}'")
        scraper._random_delay()
    return events


class EventbriteScraper(BaseScraper):
    """Search Eventbrite for Tulsa LGBTQ events.

    Primary: public search API (returns proper JSON with dates).
    Fallback 1: JSON-LD on search result pages.
    Fallback 2: Event link extraction (no dates, last resort).
    """

    source_name = "eventbrite"

    def scrape(self) -> List[Dict]:
        events = []
        seen_names = set()

        # Primary: API endpoint
        api_events = self._try_api()
        for event in api_events:
            key = event["name"].lower().strip()
            if key not in seen_names:
                seen_names.add(key)
                events.append(event)

        if events:
            logger.info(f"[eventbrite] API path: {len(events)} events with dates")
            return events

        # Fallback: scrape search pages for JSON-LD
        for term in SEARCH_TERMS:
            url = EVENTBRITE_SEARCH_URL.format(query=urllib.parse.quote(term))
            soup = self.fetch_page(url)
            if not soup:
                self._random_delay()
                continue

            found = self._extract_json_ld(soup)
            if not found:
                found = self._parse_links(soup)

            for event in found:
                key = event["name"].lower().strip()
                if key not in seen_names:
                    seen_names.add(key)
                    events.append(event)

            self._random_delay()

            if len(events) >= 30:
                break

        return _backfill_dates_from_detail(self, events)

    def _try_api(self) -> List[Dict]:
        """Try the Eventbrite public search API for each search term."""
        all_events = []
        seen = set()

        for term in SEARCH_TERMS:
            try:
                self._rotate_user_agent()
                resp = self.session.get(
                    EVENTBRITE_API,
                    params={
                        "page_size": 50,
                        "q": term,
                        "bbox": CITY_BBOX,
                    },
                    timeout=15,
                )
                if resp.status_code != 200:
                    logger.debug(f"[eventbrite] API returned {resp.status_code} for '{term}'")
                    continue

                data = resp.json()
                # The API wraps results in various keys depending on version
                events_data = (
                    data.get("events", {}).get("results", [])
                    or data.get("results", [])
                    or data.get("events", [])
                )
                if isinstance(events_data, dict):
                    events_data = events_data.get("results", [])

                for item in events_data:
                    event = self._parse_api_event(item)
                    if not event:
                        continue
                    if not _is_lgbtq_relevant(event["name"], event.get("description", ""), event.get("venue", "")):
                        continue
                    key = event["name"].lower().strip()
                    if key not in seen:
                        seen.add(key)
                        all_events.append(event)

                self._random_delay()

                if len(all_events) >= 30:
                    break

            except Exception as e:
                logger.debug(f"[eventbrite] API request failed for '{term}': {e}")

        return all_events

    def _parse_api_event(self, item: dict) -> Optional[Dict]:
        """Parse one event from the Eventbrite API response."""
        # Item structure varies; try common keys
        name = item.get("name") or item.get("title", "")
        if isinstance(name, dict):
            name = name.get("text", "")
        if not name or len(name) < 5:
            return None

        # Dates
        start = item.get("start_date") or item.get("start", {})
        if isinstance(start, dict):
            date_str, time_str = iso_to_local(start.get("local") or start.get("utc") or "")
        elif isinstance(start, str):
            date_str, time_str = iso_to_local(start)
        else:
            date_str = ""
            time_str = ""

        # start_time separate field
        if not time_str:
            time_str = item.get("start_time", "")

        # Venue
        venue_data = item.get("venue") or item.get("primary_venue", {})
        venue = ""
        if isinstance(venue_data, dict):
            venue = venue_data.get("name", "") or venue_data.get("address", {}).get("localized_address_display", "")

        url = item.get("url") or item.get("eventbrite_url", "")
        if not url:
            event_id = item.get("id") or item.get("eid", "")
            if event_id:
                url = f"https://www.eventbrite.com/e/{event_id}"

        description = ""
        desc = item.get("description") or item.get("summary", "")
        if isinstance(desc, dict):
            description = desc.get("text", "")[:500]
        elif isinstance(desc, str):
            description = desc[:500]

        return self.make_event(
            name=name,
            date=date_str,
            time=time_str,
            venue=venue,
            description=description,
            url=url,
            priority=2,
        )

    def _extract_json_ld(self, soup) -> List[Dict]:
        """Extract events from JSON-LD structured data on Eventbrite search pages."""
        events = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                raw = script.string
                if not raw:
                    continue
                data = json.loads(raw)
                items = data if isinstance(data, list) else [data]
                for item in items:
                    # schema.org's Event subtypes count: the Tulsa Page Turners' Dec 13 meeting is a "VisualArtsEvent"
                    if not isinstance(item, dict) or not str(item.get("@type") or "").endswith("Event"):
                        continue
                    name = item.get("name", "")
                    if not name:
                        continue
                    # an organizer's cancellation stays on the event page as its schema.org status; the event keeps
                    # its date and URL, so without this a canceled listing showed as on (round 7: a Meetup outing to
                    # the Christmas parade, "This event was canceled", listed Saturday at 10 AM)
                    if re.search(r"Event(Cancelled|Postponed)", str(item.get("eventStatus") or ""), re.I):
                        logger.debug(f"[{self.source_name}] skipped {name}: {item.get('eventStatus')}")
                        continue
                    start = item.get("startDate", "")
                    date_str, time_str = iso_to_local(str(start or ""))
                    location = item.get("location", {})
                    if isinstance(location, list):  # schema.org allows a list of Places (2026-09-15)
                        location = next((l for l in location if isinstance(l, (dict, str)) and l), {})
                    venue = ""
                    if isinstance(location, dict):
                        venue = location.get("name", "")
                    desc = item.get("description", "")[:300]
                    if not _is_lgbtq_relevant(name, desc, venue):
                        continue
                    events.append(self.make_event(
                        name=name,
                        date=date_str,
                        time=time_str,
                        venue=venue,
                        description=desc,
                        url=item.get("url", ""),
                        priority=2,
                    ))
            except (json.JSONDecodeError, TypeError):
                continue
        return events

    def _parse_links(self, soup) -> List[Dict]:
        """Fallback: look for event links on the page (no date, last resort)."""
        events = []
        seen = set()

        for link in soup.find_all("a", href=True):
            href = link["href"]
            text = link.get_text(strip=True)
            if (
                "eventbrite.com/e/" in href
                and text
                and len(text) > 10
                and text not in seen
            ):
                seen.add(text)
                events.append(self.make_event(
                    name=text,
                    date="",
                    url=href.split("?")[0],
                    priority=2,
                ))

        return events


class MeetupScraper(BaseScraper):
    """Search Meetup's public pages for Tulsa LGBTQ events."""

    source_name = "meetup"

    # Location slug comes from config via CITY_SLUG. The free-text "City, ST"
    # form gets ignored when Meetup cannot geocode it and falls back to IP
    # geolocation, which with the machine in Puerto Vallarta returned Mexico
    # City events (2026-07-06, 8 CDMX leaks in W28). Empty when unresolvable,
    # and scrape() skips rather than guessing a city.
    SEARCH_URL = (
        "https://www.meetup.com/find/?keywords={query}"
        "&location=us--" + CITY_SLUG + "&distance=twentyFiveMiles"
        if CITY_SLUG else ""
    )

    def scrape(self) -> List[Dict]:
        if not self.SEARCH_URL:
            logger.error("[meetup] no CITY_NAME/CITY_STATE in config; skipping "
                         "rather than scraping the wrong city")
            return []
        events = []
        seen_names = set()

        for term in SEARCH_TERMS[:4]:
            url = self.SEARCH_URL.format(query=urllib.parse.quote(term))
            soup = self.fetch_page(url, timeout=8)
            if not soup:
                self._random_delay()
                continue

            found = self._extract_json_ld(soup)
            if not found:
                found = self._parse_cards(soup)
            if not found:
                found = self._parse_links(soup)

            for event in found:
                key = event["name"].lower().strip()
                if key not in seen_names:
                    seen_names.add(key)
                    events.append(event)

            self._random_delay()

            if len(events) >= 20:
                break

        return _backfill_dates_from_detail(self, events)

    def _extract_json_ld(self, soup) -> List[Dict]:
        events = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                raw = script.string
                if not raw:
                    continue
                data = json.loads(raw)
                items = data if isinstance(data, list) else [data]
                for item in items:
                    # schema.org's Event subtypes count: the Tulsa Page Turners' Dec 13 meeting is a "VisualArtsEvent"
                    if not isinstance(item, dict) or not str(item.get("@type") or "").endswith("Event"):
                        continue
                    name = item.get("name", "")
                    if not name:
                        continue
                    # an organizer's cancellation stays on the event page as its schema.org status; the event keeps
                    # its date and URL, so without this a canceled listing showed as on (round 7: a Meetup outing to
                    # the Christmas parade, "This event was canceled", listed Saturday at 10 AM)
                    if re.search(r"Event(Cancelled|Postponed)", str(item.get("eventStatus") or ""), re.I):
                        logger.debug(f"[{self.source_name}] skipped {name}: {item.get('eventStatus')}")
                        continue
                    start = item.get("startDate", "")
                    # Pull both date and time from the ISO timestamp.
                    date_str, time_str = iso_to_local(str(start or ""))
                    location = item.get("location", {})
                    if isinstance(location, list):  # schema.org allows a list of Places (2026-09-15)
                        location = next((l for l in location if isinstance(l, (dict, str)) and l), {})
                    venue = ""
                    if isinstance(location, dict):
                        venue = location.get("name", "")
                    description = item.get("description", "")[:300]
                    url = item.get("url", "")
                    if not _is_tulsa_area(name=name, url=url, venue=venue,
                                          description=description, location=location):
                        logger.debug(f"[meetup] filtered non-Tulsa event: {name} ({url})")
                        continue
                    ev = self.make_event(
                        name=name,
                        date=date_str,
                        time=time_str,
                        venue=venue,
                        description=description,
                        url=url,
                        priority=2,
                    )
                    # the group's own name ("Tulsa Page Turners"), not its URL slug ("tulsa-book-club-meetup"): a bare
                    # "November Meeting" title is shown with it (round 8)
                    org = item.get("organizer")
                    if isinstance(org, dict) and (org.get("name") or "").strip():
                        ev["group_name"] = org["name"].strip()
                    events.append(ev)
            except (json.JSONDecodeError, TypeError):
                continue
        return events

    def _parse_cards(self, soup) -> List[Dict]:
        events = []
        cards = (
            soup.select("[class*='eventCard']")
            or soup.select("[data-testid*='event']")
            or soup.select(".searchResult")
        )

        for card in cards:
            title_el = card.select_one("h2, h3, [class*='title'], [class*='name']")
            if not title_el:
                continue
            name = title_el.get_text(strip=True)
            if not name or len(name) < 5:
                continue

            link = card.find("a", href=True)
            url = ""
            if link:
                href = link["href"]
                url = href if href.startswith("http") else "https://www.meetup.com" + href

            date_el = card.select_one("time, [class*='date'], [class*='time']")
            date_str = ""
            time_str = ""
            if date_el:
                raw = date_el.get("datetime", "") or date_el.get_text(strip=True)
                if raw:
                    date_str = self.parse_date_flexible(raw[:10] if len(raw) > 10 else raw)
                    time_match = re.search(r'(\d{1,2}:\d{2}\s*(?:AM|PM|am|pm))', raw)
                    if time_match:
                        time_str = time_match.group(1)

            venue_el = card.select_one("[class*='venue'], [class*='location']")
            venue = venue_el.get_text(strip=True) if venue_el else ""

            if not _is_tulsa_area(name=name, url=url, venue=venue):
                logger.debug(f"[meetup] filtered non-Tulsa card: {name} ({url})")
                continue

            events.append(self.make_event(
                name=name,
                date=date_str,
                time=time_str,
                venue=venue,
                url=url,
                priority=2,
            ))

        return events

    def _parse_links(self, soup) -> List[Dict]:
        events = []
        seen = set()
        for link in soup.find_all("a", href=True):
            href = link["href"]
            text = link.get_text(strip=True)
            if "/events/" in href and text and len(text) > 10 and text not in seen:
                seen.add(text)
                full_url = href if href.startswith("http") else "https://www.meetup.com" + href
                if not _is_tulsa_area(name=text, url=full_url):
                    logger.debug(f"[meetup] filtered non-Tulsa link: {text} ({full_url})")
                    continue
                events.append(self.make_event(
                    name=text,
                    date="",
                    url=full_url,
                    priority=2,
                ))
        return events


def scrape() -> List[Dict]:
    """Module-level entry point. Scrapes both Eventbrite and Meetup."""
    all_events = []
    all_events.extend(EventbriteScraper().safe_scrape())
    all_events.extend(MeetupScraper().safe_scrape())
    return all_events


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    results = scrape()
    for e in results:
        print(f"  [{e['source']}] {e['name']} | {e['date']} | {e['venue']}")
    print(f"\nTotal: {len(results)} events")
