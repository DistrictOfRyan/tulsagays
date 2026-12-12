"""Scrape broad Tulsa community event calendars and filter for LGBTQ-relevant results.

Sources:
- Visit Tulsa: https://www.visittulsa.com/events/
- Downtown Tulsa: https://downtowntulsa.com/experience/calendar
- Tulsa Arts District: https://thetulsaartsdistrict.org/events/list/
- Public Radio Tulsa: RETIRED 2026-07-07 (calendar removed from the site; all paths 404)
- TulsaPeople: https://www.tulsapeople.com/local-events/
- ValueNews: https://valuenews.com/calendar-of-events
- AllEvents.in Tulsa: https://allevents.in/tulsa
- Tulsa World Events: https://tulsaworld.com/events/
- Gilcrease UnCrease Series: https://my.gilcrease.org/uncrease

Filter: only keep events whose name or description contains LGBTQ keywords.
"""

import sys
import os
import json
import re
import logging
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper
from scraper.relevance import compile_lgbtq_keywords
from scraper.tz_guard import iso_to_local

logger = logging.getLogger(__name__)

LGBTQ_KEYWORDS = [
    # Explicit identity
    "lgbtq", "queer", "gay", "lesbian", "bi", "trans", "drag", "pride",
    "rainbow", "dyke", "nonbinary", "non-binary", "gender", "equality",
    "affirming", "inclusive", "homo", "sapphic", "two-spirit", "twospirit",
    # Queer-adjacent / community-coded
    "oddities", "curiosities",
    "burlesque", "cabaret",
    "feminist", "radical",
    "night market", "art market", "bazaar", "market",
    "wiz",
    "greenwood", "black wall street",
    "boots riley",
    # Cultural event types
    "screening", "film festival", "documentary",
    "exhibition", "opening reception", "art opening",
    "workshop", "panel discussion", "panel", "lecture",
    "fundraiser", "benefit show", "benefit concert",
    "cultural festival", "heritage",
    "open mic", "poetry",
]


_LGBTQ_RX = compile_lgbtq_keywords(LGBTQ_KEYWORDS)


def _is_lgbtq_relevant(name: str, description: str = "") -> bool:
    """Return True if the event appears LGBTQ-relevant (word-boundary match)."""
    combined = (name + " " + description).lower()
    return bool(_LGBTQ_RX.search(combined))


class CommunityCalendarScraper(BaseScraper):
    """Scrape general Tulsa event calendars and filter for LGBTQ content."""

    source_name = "community_calendars"

    def scrape(self) -> List[Dict]:
        all_events = []

        all_events.extend(self._scrape_visit_tulsa())
        all_events.extend(self._scrape_downtown_tulsa())
        all_events.extend(self._scrape_tulsa_arts_district())
        all_events.extend(self._scrape_public_radio_tulsa())
        all_events.extend(self._scrape_tulsa_people())
        all_events.extend(self._scrape_value_news())
        all_events.extend(self._scrape_allevents())
        all_events.extend(self._scrape_tulsa_world())
        all_events.extend(self._scrape_gilcrease())

        lgbtq_events = [e for e in all_events if _is_lgbtq_relevant(e.get("name", ""), e.get("description", ""))]
        logger.info(
            f"[community_calendars] {len(all_events)} total scraped, "
            f"{len(lgbtq_events)} LGBTQ-relevant kept"
        )
        return lgbtq_events

    # ── Visit Tulsa ────────────────────────────────────────────────────────

    def _scrape_visit_tulsa(self) -> List[Dict]:
        url = "https://www.visittulsa.com/events/"
        soup = self.fetch_page(url)
        if not soup:
            logger.info("[community_calendars] Visit Tulsa: no response")
            return []

        events = []

        # Try JSON-LD first
        events = self._extract_json_ld(soup, "Visit Tulsa", priority=2)
        if events:
            self._random_delay()
            return events

        # Generic event containers
        containers = (
            soup.select(".event-card")
            or soup.select(".tribe-events-calendar-list__event")
            or soup.select(".type-tribe_events")
            or soup.select("[class*='event']")
        )
        for container in containers[:30]:
            event = self._parse_generic_container(container, "Visit Tulsa", url, 2)
            if event:
                events.append(event)

        self._random_delay()
        return events

    # ── Downtown Tulsa ─────────────────────────────────────────────────────

    def _scrape_downtown_tulsa(self) -> List[Dict]:
        url = "https://downtowntulsa.com/experience/calendar"
        soup = self.fetch_page(url)
        if not soup:
            logger.info("[community_calendars] Downtown Tulsa: no response")
            return []

        events = self._extract_json_ld(soup, "Downtown Tulsa", priority=2)
        if events:
            self._random_delay()
            return events

        containers = (
            soup.select(".event-card")
            or soup.select(".tribe-events-calendar-list__event")
            or soup.select("[class*='event-item']")
            or soup.select("article")
        )
        for container in containers[:30]:
            event = self._parse_generic_container(container, "Downtown Tulsa", url, 2)
            if event:
                events.append(event)

        self._random_delay()
        return events

    # ── Tulsa Arts District ────────────────────────────────────────────────

    def _scrape_tulsa_arts_district(self) -> List[Dict]:
        url = "https://thetulsaartsdistrict.org/events/list/"
        max_retries = 2

        for attempt in range(max_retries):
            try:
                self._rotate_user_agent()
                resp = self.session.get(url, timeout=20)

                if resp.status_code == 429:
                    wait = 10 * (attempt + 1)
                    logger.warning(f"[community_calendars] Arts District 429, waiting {wait}s")
                    time.sleep(wait)
                    continue

                resp.raise_for_status()
                soup_obj = __import__("bs4", fromlist=["BeautifulSoup"]).BeautifulSoup(
                    resp.text, "html.parser"
                )

                events = self._extract_json_ld(soup_obj, "Tulsa Arts District", priority=2)
                if events:
                    self._random_delay()
                    return events

                containers = (
                    soup_obj.select(".tribe-events-calendar-list__event")
                    or soup_obj.select(".type-tribe_events")
                    or soup_obj.select(".tribe-events-list-event")
                )
                for container in containers[:30]:
                    event = self._parse_tribe_container(container, url)
                    if event:
                        events.append(event)

                self._random_delay()
                return events

            except Exception as e:
                logger.warning(f"[community_calendars] Arts District attempt {attempt+1} failed: {e}")
                time.sleep(5)

        logger.error("[community_calendars] Tulsa Arts District failed after retries")
        return []

    # ── Public Radio Tulsa ─────────────────────────────────────────────────

    def _scrape_public_radio_tulsa(self) -> List[Dict]:
        # RETIRED 2026-07-07: publicradiotulsa.org removed its community
        # calendar. Every path variant (/community-calendar, /events,
        # /calendar, /community-calendar-events) returns 404, and the footer
        # "Community Events" nav item is now a dead label with no link. No-op
        # instead of hitting a 404 (and logging a scary ERROR) every scrape.
        return []

    # ── TulsaPeople ────────────────────────────────────────────────────────

    def _scrape_tulsa_people(self) -> List[Dict]:
        url = "https://www.tulsapeople.com/local-events/"
        soup = self.fetch_page(url)
        if not soup:
            logger.info("[community_calendars] TulsaPeople: no response")
            return []

        events = self._extract_json_ld(soup, "Tulsa", priority=2)
        if events:
            self._random_delay()
            return events

        # TulsaPeople uses The Events Calendar (tribe) plugin
        containers = (
            soup.select(".tribe-events-calendar-list__event")
            or soup.select(".type-tribe_events")
            or soup.select(".tribe-events-list-event")
            or soup.select(".eventlist-event")
            or soup.select("[class*='event-item']")
            or soup.select("article.post")
        )
        events = []
        for container in containers[:30]:
            event = self._parse_tribe_container(container, url) or \
                    self._parse_generic_container(container, "Tulsa", url, 2)
            if event:
                events.append(event)

        self._random_delay()
        return events

    # ── ValueNews ──────────────────────────────────────────────────────────

    def _scrape_value_news(self) -> List[Dict]:
        url = "https://valuenews.com/calendar-of-events"
        soup = self.fetch_page(url)
        if not soup:
            logger.info("[community_calendars] ValueNews: no response")
            return []

        events = self._extract_json_ld(soup, "Tulsa", priority=2)
        if events:
            self._random_delay()
            return events

        # ValueNews community calendar — try common patterns
        containers = (
            soup.select(".tribe-events-calendar-list__event")
            or soup.select(".type-tribe_events")
            or soup.select(".calendar-event")
            or soup.select(".event-listing")
            or soup.select("[class*='event']")
            or soup.select("article")
        )
        events = []
        for container in containers[:30]:
            event = self._parse_tribe_container(container, url) or \
                    self._parse_generic_container(container, "Tulsa", url, 2)
            if event:
                events.append(event)

        self._random_delay()
        return events

    # ── AllEvents.in ───────────────────────────────────────────────────────

    def _scrape_allevents(self) -> List[Dict]:
        # AllEvents.in serves schema.org/Event JSON-LD in its listing-page HTML.
        # The old /api/index.php JSON endpoint is dead (returns an HTML error
        # page -> a noisy "Expecting value" ERROR every scrape), so go straight
        # to the HTML the JSON-LD extractor actually reads (verified 2026-07-07:
        # allevents.in/tulsa returns 200 with Event JSON-LD).
        url = "https://allevents.in/tulsa"
        soup = self.fetch_page(url)
        if not soup:
            logger.info("[community_calendars] AllEvents.in: no response")
            return []

        events = self._extract_json_ld(soup, "Tulsa", priority=2)
        if events:
            self._random_delay()
            return self._allevents_times(events)

        containers = (
            soup.select(".event-item")
            or soup.select("[class*='event-card']")
            or soup.select("[itemtype*='Event']")
            or soup.select("li.item")
        )
        events = []
        for container in containers[:30]:
            event = self._parse_generic_container(container, "Tulsa", url, 2)
            if event:
                events.append(event)

        self._random_delay()
        return events

    _AE_WHEN = re.compile(r"\b(\d{1,2})\s+([A-Z][a-z]{2}),?\s+(\d{4})\s+at\s+(\d{1,2}:\d{2}\s*[ap]m)"
                          r"(?:\s+to\s+(\d{1,2}:\d{2}\s*[ap]m))?", re.I)

    def _allevents_times(self, events: List[Dict], cap: int = 25) -> List[Dict]:
        """AllEvents' listing JSON-LD gives a date only ("startDate": "2026-12-11"), so every row read from it had no
        time. Each event's own page says it in words ("Fri, 11 Dec, 2026 at 11:30 am to 01:30 pm"); read it there
        for the next three weeks' untimed rows, only when that line names the row's own date (round 8: Wildcard
        Collective's workshop listed with no time)."""
        today = datetime.now().strftime("%Y-%m-%d")
        horizon = (datetime.now() + timedelta(days=21)).strftime("%Y-%m-%d")
        fetched = 0
        for ev in events:
            u = ev.get("url") or ""
            if ev.get("time") or "allevents.in" not in u or not (today <= (ev.get("date") or "") <= horizon):
                continue
            if fetched >= cap:
                break
            fetched += 1
            page = self.fetch_page(u)
            if not page:
                continue
            for m in self._AE_WHEN.finditer(page.get_text(" ", strip=True)):
                try:
                    d = datetime.strptime(f"{m.group(1)} {m.group(2)[:3].title()} {m.group(3)}", "%d %b %Y").strftime("%Y-%m-%d")
                except ValueError:
                    continue
                if d != ev.get("date"):
                    continue
                fmt = lambda t: re.sub(r"^0", "", re.sub(r"\s*([ap])m$", lambda x: " " + x.group(1).upper() + "M", t.strip(), flags=re.I))
                ev["time"] = fmt(m.group(4)) + (f" - {fmt(m.group(5))}" if m.group(5) else "")
                break
            self._random_delay()
        return events

    # ── Tulsa World ────────────────────────────────────────────────────────

    def _scrape_tulsa_world(self) -> List[Dict]:
        url = "https://tulsaworld.com/events/"
        soup = self.fetch_page(url)
        if not soup:
            logger.info("[community_calendars] Tulsa World: no response")
            return []

        # Tulsa World often has JSON-LD for structured article/event data
        events = self._extract_json_ld(soup, "Tulsa", priority=2)
        if events:
            self._random_delay()
            return events

        # Common newspaper CMS event patterns
        containers = (
            soup.select(".event-listing")
            or soup.select(".event-item")
            or soup.select("[class*='event-card']")
            or soup.select(".tribe-events-calendar-list__event")
            or soup.select(".type-tribe_events")
            or soup.select("article[class*='event']")
            or soup.select("article")
        )
        events = []
        for container in containers[:30]:
            event = self._parse_tribe_container(container, url) or \
                    self._parse_generic_container(container, "Tulsa", url, 2)
            if event:
                events.append(event)

        self._random_delay()
        return events

    # ── Gilcrease UnCrease ─────────────────────────────────────────────────

    def _scrape_gilcrease(self) -> List[Dict]:
        """RETIRED 2026-07-06. The UnCrease series ended May 2026 (URL is 404)
        and gilcrease.org/events is a React shell this static fetcher cannot
        parse — this path produced 0 events for weeks. Gilcrease is now scraped
        by rendered_sites (Playwright spec 'Gilcrease Museum' reading
        time[datetime] blocks). Kept as a stub so the module structure and any
        callers stay stable."""
        return []

    def _scrape_gilcrease_RETIRED(self) -> List[Dict]:
        url = "https://my.gilcrease.org/uncrease"
        soup = self.fetch_page(url)
        if not soup:
            # Try alternate URL
            soup = self.fetch_page("https://gilcrease.org/events")
        if not soup:
            logger.info("[community_calendars] Gilcrease: no response")
            return []

        events = self._extract_json_ld(soup, "Gilcrease Museum", priority=2)
        if events:
            self._random_delay()
            return events

        containers = (
            soup.select(".event")
            or soup.select(".program-item")
            or soup.select("[class*='event']")
            or soup.select("article")
            or soup.select(".content-item")
        )
        events = []
        for container in containers[:20]:
            event = self._parse_generic_container(container, "Gilcrease Museum", url, 2)
            if event:
                # Tag as UnCrease series if not already in description
                if "uncrease" not in event.get("description", "").lower():
                    event["description"] = ("UnCrease series — free community arts. " + event["description"])[:500]
                events.append(event)

        self._random_delay()
        return events

    # ── Shared helpers ─────────────────────────────────────────────────────

    def _extract_json_ld(self, soup, venue_default: str, priority: int) -> List[Dict]:
        """Extract Event items from JSON-LD script blocks."""
        events = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                raw = script.string
                if not raw:
                    continue
                data = json.loads(raw)
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if item.get("@type") not in ("Event", "SocialEvent", "MusicEvent"):
                        continue
                    name = item.get("name", "")
                    if not name:
                        continue
                    start = item.get("startDate", "")
                    date_str, time_str = iso_to_local(str(start or ""))
                    location = item.get("location", {})
                    if isinstance(location, list):  # schema.org allows a list of Places (2026-09-15)
                        location = next((l for l in location if isinstance(l, (dict, str)) and l), {})
                    venue = venue_default
                    if isinstance(location, dict):
                        venue = location.get("name", venue_default)
                    description = item.get("description", "")[:500]
                    url = item.get("url", "")
                    events.append(self.make_event(
                        name=name,
                        date=date_str,
                        time=time_str,
                        venue=venue,
                        description=description,
                        url=url,
                        priority=priority,
                    ))
            except Exception:
                continue
        return events

    def _parse_generic_container(self, container, venue_default: str, base_url: str, priority: int) -> Optional[Dict]:
        """Parse a generic event container."""
        name_el = container.select_one("h1, h2, h3, h4, .event-title, .tribe-event-url")
        if not name_el:
            return None
        name = name_el.get_text(strip=True)
        if not name or len(name) < 5:
            return None

        link = container.find("a", href=True)
        url = ""
        if link:
            href = link["href"]
            url = href if href.startswith("http") else base_url.rstrip("/") + "/" + href.lstrip("/")

        date_el = container.select_one("time, [class*='date'], abbr")
        date_str = ""
        if date_el:
            raw = date_el.get("datetime", "") or date_el.get("title", "") or date_el.get_text(strip=True)
            date_str = self.parse_date_flexible(raw[:10] if len(raw) > 10 else raw)

        desc_el = container.select_one("p, [class*='description'], [class*='excerpt']")
        description = desc_el.get_text(strip=True)[:500] if desc_el else ""

        return self.make_event(
            name=name,
            date=date_str,
            venue=venue_default,
            description=description,
            url=url,
            priority=priority,
        )

    def _parse_tribe_container(self, container, base_url: str) -> Optional[Dict]:
        """Parse a The Events Calendar (tribe) container."""
        name_el = (
            container.select_one(".tribe-events-calendar-list__event-title")
            or container.select_one(".tribe-events-list-event-title")
            or container.select_one("h2, h3")
        )
        if not name_el:
            return None
        name = name_el.get_text(strip=True)
        if not name or len(name) < 5:
            return None

        link = name_el.find("a", href=True) or container.find("a", href=True)
        url = ""
        if link:
            href = link["href"]
            url = href if href.startswith("http") else base_url + href

        date_el = container.select_one("time, [class*='date']")
        date_str = ""
        if date_el:
            raw = date_el.get("datetime", "") or date_el.get_text(strip=True)
            if raw and "T" in raw:
                raw = raw[:10]
            date_str = self.parse_date_flexible(raw)

        venue_el = container.select_one("[class*='venue']")
        venue = venue_el.get_text(strip=True) if venue_el else "Tulsa Arts District"

        desc_el = container.select_one("p, [class*='description']")
        description = desc_el.get_text(strip=True)[:500] if desc_el else ""

        return self.make_event(
            name=name,
            date=date_str,
            venue=venue,
            description=description,
            url=url,
            priority=2,
        )


def scrape() -> List[Dict]:
    """Module-level entry point."""
    return CommunityCalendarScraper().safe_scrape()


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    results = scrape()
    for e in results:
        print(f"  [{e['source']}] {e['date']} | {e['name']} | {e['venue']}")
    print(f"\nTotal LGBTQ-relevant: {len(results)} events")
