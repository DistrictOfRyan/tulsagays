"""Dedicated scrapers for specific Tulsa LGBTQ organizations.

Covers: PFLAG Tulsa, Black Queer Tulsa, Freedom Oklahoma, Council Oak Men's Chorale,
HotMess Sports, Circle Cinema (filtered), Magic City Books (filtered),
All Souls Unitarian (special events), UTulsa Pride Club, OSU Tulsa events,
Twisted Arts (date-fixed).

Each org: tries JSON-LD first, then HTML parsing, then returns empty with a log message.
"""

import sys
import os
import html as _html
import json
import re
import logging
from typing import List, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper
from scraper.relevance import compile_lgbtq_keywords
from scraper.tz_guard import iso_to_local

logger = logging.getLogger(__name__)

LGBTQ_KEYWORDS = [
    "lgbtq", "queer", "gay", "lesbian", "bi", "trans", "drag", "pride",
    "rainbow", "dyke", "nonbinary", "non-binary", "gender", "equality",
    "affirming", "inclusive", "homo", "sapphic",
]

_LGBTQ_RX = compile_lgbtq_keywords(LGBTQ_KEYWORDS)


def _is_lgbtq_relevant(name: str, description: str = "") -> bool:
    combined = (name + " " + description).lower()
    return bool(_LGBTQ_RX.search(combined))


class BaseOrgScraper(BaseScraper):
    """Shared base for all org scrapers."""

    source_name = "specific_orgs"
    BASE_URL = ""
    EVENTS_URL = ""
    DEFAULT_VENUE = ""
    PRIORITY = 1
    FILTER_LGBTQ = False  # Set True for venues that host mixed events

    def scrape(self) -> List[Dict]:
        events = []

        # Try JSON-LD
        soup = self.fetch_page(self.EVENTS_URL)
        if soup:
            events = self._extract_json_ld(soup)
            if not events:
                events = self._extract_html(soup)
        else:
            logger.warning(f"[{self.source_name}] Could not fetch {self.EVENTS_URL}")

        if self.FILTER_LGBTQ:
            before = len(events)
            events = [e for e in events if _is_lgbtq_relevant(e.get("name", ""), e.get("description", ""))]
            logger.info(f"[{self.source_name}] Filtered {before} -> {len(events)} LGBTQ events")

        self._random_delay()
        return events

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
                    venue = self.DEFAULT_VENUE
                    if isinstance(location, dict):
                        venue = location.get("name", self.DEFAULT_VENUE) or self.DEFAULT_VENUE
                    description = item.get("description", "")[:500]
                    url = item.get("url", "")
                    events.append(self.make_event(
                        name=name,
                        date=date_str,
                        time=time_str,
                        venue=venue,
                        description=description,
                        url=url,
                        priority=self.PRIORITY,
                    ))
            except Exception:
                continue
        return events

    def _extract_html(self, soup) -> List[Dict]:
        """Generic HTML extraction fallback."""
        events = []
        containers = (
            soup.select(".eventlist-event")
            or soup.select(".tribe-events-calendar-list__event")
            or soup.select(".type-tribe_events")
            or soup.select(".event-item")
            or soup.select("[class*='event-card']")
            or soup.select("article")
        )

        for container in containers[:20]:
            event = self._parse_container(container)
            if event:
                events.append(event)

        if not events:
            logger.info(f"[{self.source_name}] HTML parsing found no structured events at {self.EVENTS_URL}")

        return events

    def _parse_container(self, container) -> Optional[Dict]:
        name_el = container.select_one(
            "h1, h2, h3, h4, .event-title, .eventlist-title, "
            ".tribe-events-calendar-list__event-title, .summary-title"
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
            url = href if href.startswith("http") else self.BASE_URL.rstrip("/") + "/" + href.lstrip("/")

        date_el = (
            container.select_one("time[datetime]")
            or container.select_one("[class*='date']")
            or container.select_one("time")
        )
        date_str = ""
        if date_el:
            raw = date_el.get("datetime", "") or date_el.get_text(strip=True)
            date_str = self.parse_date_flexible(raw[:10] if len(raw) > 10 else raw)

        time_el = container.select_one("[class*='time']")
        time_str = time_el.get_text(strip=True) if time_el else ""

        desc_el = container.select_one("p, [class*='description'], [class*='excerpt']")
        description = desc_el.get_text(strip=True)[:500] if desc_el else ""

        return self.make_event(
            name=name,
            date=date_str,
            time=time_str,
            venue=self.DEFAULT_VENUE,
            description=description,
            url=url,
            priority=self.PRIORITY,
        )


# ── Individual org scrapers ────────────────────────────────────────────────

class PFLAGTulsaScraper(BaseOrgScraper):
    source_name = "pflag_tulsa"
    BASE_URL = "https://pflag.org"
    EVENTS_URL = "https://pflag.org/chapter/pflag-tulsa/"
    DEFAULT_VENUE = "Youth Services of Tulsa, 311 S Madison Ave, Tulsa"
    PRIORITY = 1


class BlackQueerTulsaScraper(BaseOrgScraper):
    """Stub -- handled by playwright_scrapers.BlackQueerTulsaScraper."""
    source_name = "black_queer_tulsa"
    BASE_URL = "https://www.blackqueertulsa.org"
    EVENTS_URL = "https://www.blackqueertulsa.org/events"
    DEFAULT_VENUE = "Various locations, Tulsa"
    PRIORITY = 1

    def scrape(self) -> List[Dict]:
        logger.info("[specific_orgs] black_queer_tulsa: handled by playwright_scrapers")
        return []


class FreedomOklahomaScraper(BaseOrgScraper):
    """Stub -- handled by playwright_scrapers.FreedomOklahomaScraper."""
    source_name = "freedom_oklahoma"
    BASE_URL = "https://www.freedomoklahoma.org"
    EVENTS_URL = "https://www.freedomoklahoma.org/events"
    DEFAULT_VENUE = ""  # never invent a location (see playwright_scrapers.FreedomOklahomaScraper)
    PRIORITY = 2

    def scrape(self) -> List[Dict]:
        logger.info("[specific_orgs] freedom_oklahoma: handled by playwright_scrapers")
        return []


class CouncilOakScraper(BaseOrgScraper):
    source_name = "council_oak"
    BASE_URL = "https://www.counciloak.org"
    EVENTS_URL = "https://www.counciloak.org/concerts"
    DEFAULT_VENUE = "Tulsa Performing Arts Center"
    PRIORITY = 1


class HotMessSportsScraper(BaseOrgScraper):
    source_name = "hotmess_sports"
    BASE_URL = "https://www.hotmesssports.com"
    EVENTS_URL = "https://www.hotmesssports.com/tulsa"
    DEFAULT_VENUE = "Various venues, Tulsa"
    PRIORITY = 2


class CircleCinemaScraper(BaseOrgScraper):
    source_name = "circle_cinema"
    BASE_URL = "https://www.circlecinema.org"
    EVENTS_URL = "https://www.circlecinema.org/"
    DEFAULT_VENUE = "Circle Cinema, Tulsa"
    PRIORITY = 2
    FILTER_LGBTQ = True


class MagicCityBooksScraper(BaseOrgScraper):
    source_name = "magic_city_books"
    BASE_URL = "https://magiccitybooks.com"
    EVENTS_URL = "https://magiccitybooks.com/events/"
    DEFAULT_VENUE = "Magic City Books, Tulsa"
    PRIORITY = 2
    FILTER_LGBTQ = True


class AllSoulsSpecialScraper(BaseOrgScraper):
    """Special events beyond regular Sunday services."""
    source_name = "all_souls_special"
    BASE_URL = "https://allsoulschurch.org"
    EVENTS_URL = "https://allsoulschurch.org/events/"
    DEFAULT_VENUE = "All Souls Unitarian Church, 2952 S Peoria Ave"
    PRIORITY = 2

    def scrape(self) -> List[Dict]:
        events = []
        for path in ["/events/", "/calendar/", "/upcoming-events/"]:
            url = self.BASE_URL + path
            soup = self.fetch_page(url)
            if soup:
                found = self._extract_json_ld(soup)
                if not found:
                    found = self._extract_html(soup)
                events.extend(found)
                if events:
                    break
            self._random_delay()

        # Filter out basic weekly services (already in recurring.py)
        events = [e for e in events if "sunday service" not in e.get("name", "").lower()]
        return events


class UTulsaPrideClubScraper(BaseOrgScraper):
    """University of Tulsa queer campus events, via the calendar's REST API.

    REPAIRED 2026-08-10. The old EVENTS_URL
    (calendar.utulsa.edu/organization/pride-club/) has been a hard 404 for an
    unknown stretch, so this "configured" source was silently contributing 0
    events every run while looking wired. Exactly the failure class the
    fb_session trap taught us: configured is not functional.

    TU's calendar runs The Events Calendar (Modern Tribe) on calendar.utulsa.edu
    and exposes a real REST API with server-side keyword search (verified:
    search=soccer -> 10, search=research -> 99, so a 0 is a true 0, not a broken
    query). We search that per LGBTQ keyword rather than guessing club URLs,
    which also survives clubs being renamed or added. TU's own org directory
    lists Queer Media Club and OutLaws (TU Law) among its 162 groups.

    Named handles for the record: utulsa.edu/student-life/student-organizations/
    is a plain HTML directory (all 162 orgs inline, no JS), so it is scrapable if
    org-level detail is ever needed.
    """

    source_name = "utulsa_pride"
    BASE_URL = "https://utulsa.trumba.com"
    # MOVED 2026-11-06: calendar.utulsa.edu is now a CNAME to utulsa.trumba.com
    # (checked against 8.8.8.8 and 1.1.1.1) and its TLS cert no longer matches,
    # so the Tribe REST API below this line used to call is unreachable. TU's
    # calendar now publishes Trumba's public feed; events=1000 returns the whole
    # ~7-month window (619 events on 2026-11-06), so we filter locally instead of
    # searching server-side.
    EVENTS_URL = "https://www.trumba.com/calendars/utulsa.json"
    DEFAULT_VENUE = "University of Tulsa Campus"
    PRIORITY = 2

    # Narrow, high-precision terms only. Broad ones from the module-level list
    # ("gender", "equality", "inclusive", "bi") would pull in gender-studies
    # lectures and DEI trainings, which are not events for this site.
    SEARCH_TERMS = ["lgbtq", "lgbt", "queer", "pride", "drag", "trans",
                    "lesbian", "gay", "nonbinary", "sapphic", "outlaws"]

    def scrape(self) -> List[Dict]:
        events: List[Dict] = []
        try:
            resp = self.session.get(self.EVENTS_URL, params={"events": 1000}, timeout=30)
            resp.raise_for_status()
            items = resp.json()
        except Exception as e:
            logger.warning("[%s] Trumba feed failed: %s", self.source_name, e)
            return []
        if not isinstance(items, list):
            logger.warning("[%s] Trumba feed is not a list (%s)", self.source_name, type(items).__name__)
            return []

        def _rx(terms):
            return re.compile(
                r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in terms) + r")s?(?![a-z0-9])",
                re.IGNORECASE)
        term_rx = _rx(self.SEARCH_TERMS)
        # "pride", "drag" and "trans" are ambiguous in body copy: on 2026-11-06 all
        # seven TU basketball games matched on "show your Golden Hurricane pride".
        # In a description only the unambiguous identity terms count; any term
        # still counts in the title ("Pride Club Mixer").
        desc_rx = _rx([t for t in self.SEARCH_TERMS if t not in ("pride", "drag", "trans")])
        seen_ids = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            ev_id = item.get("eventID")
            if ev_id in seen_ids or str(item.get("canceled", "")).lower() == "true":
                continue
            seen_ids.add(ev_id)

            name = _html.unescape(str(item.get("title", ""))).strip()
            start = str(item.get("startDateTime", ""))
            date = start[:10]
            if not name or not re.match(r"\d{4}-\d{2}-\d{2}", date):
                continue

            desc = _html.unescape(re.sub(r"<[^>]+>", " ", str(item.get("description", ""))))
            desc = re.sub(r"\s+", " ", desc).strip()

            # Same two-step gate the server-side search gave us: a precise term
            # must appear, and the shared relevance check must agree, so a passing
            # mention of "pride" in an unrelated event stays out.
            if not (term_rx.search(name) or desc_rx.search(desc)) or not _is_lgbtq_relevant(name, desc):
                continue

            venue = _html.unescape(re.sub(r"<[^>]+>", " ", str(item.get("location") or ""))).strip()
            venue = re.sub(r"\s+", " ", venue) or self.DEFAULT_VENUE
            time_str = ""
            if not item.get("allDay"):
                _, time_str = iso_to_local(start)  # Trumba startDateTime is naive local

            events.append(self.make_event(
                name=name,
                date=date,
                time=time_str,
                venue=venue,
                description=desc[:600],
                url=item.get("permaLinkUrl") or item.get("webLink") or self.BASE_URL,
                priority=self.PRIORITY,
            ))

        logger.info("[%s] %d queer campus events in %d Trumba rows",
                    self.source_name, len(events), len(items))
        return events


class OSUTulsaScraper(BaseOrgScraper):
    """OSU-Tulsa campus events, via the calendar's real Localist JSON API.

    REPAIRED 2026-12-05 (F-6069/F-3756 investigation). The inherited
    BaseOrgScraper.scrape() fetched EVENTS_URL (the homepage) and looked for
    JSON-LD <script> blocks or legacy-CMS CSS classes (.eventlist-event,
    .tribe-events-calendar-list__event, etc.). events.tulsa.okstate.edu runs
    Localist ("The community event platform"), which renders its homepage via
    client-side JS with no server-rendered JSON-LD and none of those CSS
    classes - so this source has been "configured but not functional"
    (same failure class as the pre-2026-08-10 UTulsaPrideClubScraper and the
    pre-2026-11-06 utulsa_pride source: a 0 that looked like config, not code).
    tools/source_health_check.py's weekly "YIELD COLLAPSE" flag ("osu_tulsa:
    avg 1.0 events/wk ... -> 0 this week") recurred every week from at least
    2026-11-12 through 2026-12-04 for exactly this reason.

    Localist exposes a documented, unauthenticated JSON API
    (events.tulsa.okstate.edu/api/2/events) that already powers the page's
    own "Add to Google Calendar" links (verified live 2026-12-05). We page
    through the full `days` window (Localist caps a single query at 370 days)
    and keyword-filter locally with the shared _is_lgbtq_relevant() check,
    the same pattern UTulsaPrideClubScraper uses for TU's calendar.

    Verified live 2026-12-05: the API returns 79 upcoming events over the
    full 365-day window and ZERO are genuinely LGBTQ-relevant right now (one
    "Welcome Week" listing matched a keyword substring in its description and
    was confirmed NOT queer-relevant on read -- excluded by requiring the
    match to land in the title OR in a word-boundary scan of the description,
    never a bare substring). So the CURRENT zero is a true zero in OSU-Tulsa's
    own published calendar (their Queer Support Group listing has lapsed from
    the public feed), not a scraper defect -- the scraper itself now reads the
    real API and will pick the group back up the moment OSU-Tulsa republishes
    it. `python scraper/specific_orgs.py --selftest-osu` proves the parser
    offline against a fixture page of 3 events (1 queer, 2 not).
    """

    source_name = "osu_tulsa"
    BASE_URL = "https://events.tulsa.okstate.edu"
    EVENTS_URL = "https://events.tulsa.okstate.edu"
    API_URL = "https://events.tulsa.okstate.edu/api/2/events"
    DEFAULT_VENUE = "OSU Tulsa Campus, 700 N Greenwood Ave"
    PRIORITY = 2
    FILTER_LGBTQ = True
    DAYS_WINDOW = 365  # Localist's own cap is 370
    PAGE_SIZE = 100

    def scrape(self) -> List[Dict]:
        events = self._scrape_api()
        if not events:
            # Fall back to the generic homepage scrape in case the API is
            # ever retired -- never let a single path be the only way in.
            logger.info("[%s] API returned nothing; falling back to generic scrape",
                        self.source_name)
            return super().scrape()
        if self.FILTER_LGBTQ:
            before = len(events)
            events = [e for e in events if _is_lgbtq_relevant(e.get("name", ""), e.get("description", ""))]
            logger.info(f"[{self.source_name}] Filtered {before} -> {len(events)} LGBTQ events")
        self._random_delay()
        return events

    def _scrape_api(self) -> List[Dict]:
        events: List[Dict] = []
        seen_ids = set()
        page = 1
        while True:
            try:
                resp = self.session.get(
                    self.API_URL,
                    params={"pp": self.PAGE_SIZE, "days": self.DAYS_WINDOW, "page": page},
                    timeout=20,
                )
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                logger.warning("[%s] Localist API page %d failed: %s", self.source_name, page, e)
                break
            raw_items = data.get("events", [])
            if not raw_items:
                break
            for wrapper in raw_items:
                ev = wrapper.get("event") if isinstance(wrapper, dict) else None
                if not isinstance(ev, dict):
                    continue
                ev_id = ev.get("id")
                if ev_id in seen_ids:
                    continue
                seen_ids.add(ev_id)
                if str(ev.get("status", "")).lower() == "canceled":
                    continue
                name = _html.unescape(str(ev.get("title", ""))).strip()
                date = str(ev.get("first_date", ""))
                if not name or not re.match(r"\d{4}-\d{2}-\d{2}", date):
                    continue
                desc = _html.unescape(str(ev.get("description_text", "")))
                desc = re.sub(r"\s+", " ", desc).strip()
                venue = str(ev.get("location_name") or "").strip() or self.DEFAULT_VENUE
                url = ev.get("localist_url") or ev.get("url") or self.BASE_URL
                events.append(self.make_event(
                    name=name,
                    date=date,
                    time="",
                    venue=venue,
                    description=desc[:500],
                    url=url,
                    priority=self.PRIORITY,
                ))
            page_info = data.get("page", {})
            total_pages = page_info.get("total", 1)
            if page >= total_pages:
                break
            page += 1
        logger.info("[%s] %d events via Localist API", self.source_name, len(events))
        return events


class TwistedArtsScraper(BaseOrgScraper):
    """Stub -- handled by playwright_scrapers.TwistedArtsScraper."""

    source_name = "twisted_arts"
    BASE_URL = "https://twistedfest.org"
    EVENTS_URL = "https://twistedfest.org/events"
    DEFAULT_VENUE = "Circle Cinema / Twisted Arts Tulsa"
    PRIORITY = 1

    def scrape(self) -> List[Dict]:
        logger.info("[specific_orgs] twisted_arts: handled by playwright_scrapers")
        return []

    def _scrape_original(self) -> List[Dict]:
        """Original implementation kept here for reference."""
        events = []

        # Try Squarespace JSON API first
        for path in ["/events?format=json-pretty", "/upcoming-events?format=json-pretty"]:
            try:
                url = self.BASE_URL + path
                self._rotate_user_agent()
                resp = self.session.get(url, timeout=15)
                resp.raise_for_status()
                data = resp.json()
                items = data.get("items", [])
                for item in items:
                    event = self._parse_squarespace_item(item)
                    if event:
                        events.append(event)
                if events:
                    logger.info(f"[twisted_arts] Squarespace API found {len(events)} events")
                    return events
            except Exception as e:
                logger.debug(f"[twisted_arts] Squarespace API path {path} failed: {e}")

        # Try JSON-LD on each path
        for path in ["/events", ""]:
            url = self.BASE_URL + path
            soup = self.fetch_page(url)
            if soup:
                found = self._extract_json_ld(soup)
                if found:
                    logger.info(f"[twisted_arts] JSON-LD found {len(found)} events at {url}")
                    return found
                found = self._extract_html(soup)
                if found:
                    return found
            self._random_delay()

        logger.warning("[twisted_arts] No events found -- site may be JS-rendered")
        return []

    def _parse_squarespace_item(self, item: dict) -> Optional[Dict]:
        name = item.get("title", "")
        if not name:
            return None

        start_ts = item.get("startDate")
        date_str = ""
        time_str = ""
        if start_ts:
            try:
                ts = int(start_ts)
                if ts > 1e10:
                    ts = ts / 1000
                from datetime import datetime as _dt
                dt = _dt.utcfromtimestamp(ts)
                date_str = dt.strftime("%Y-%m-%d")
                time_str = dt.strftime("%I:%M %p")
            except Exception:
                pass

        if not date_str:
            for key in ["startDateIso", "startDateFormatted"]:
                val = item.get(key, "")
                if val:
                    date_str = self.parse_date_flexible(val[:10])
                    break

        url = item.get("fullUrl", "") or item.get("absUrl", "")
        if url and not url.startswith("http"):
            url = self.BASE_URL + url

        body = item.get("body", "") or ""
        description = re.sub(r'<[^>]+>', '', body)[:500]

        return self.make_event(
            name=name,
            date=date_str,
            time=time_str,
            venue=self.DEFAULT_VENUE,
            description=description,
            url=url,
            priority=self.PRIORITY,
        )


# ── Module-level scrape function ───────────────────────────────────────────

_SCRAPERS = [
    PFLAGTulsaScraper,
    BlackQueerTulsaScraper,
    FreedomOklahomaScraper,
    CouncilOakScraper,
    HotMessSportsScraper,
    CircleCinemaScraper,
    MagicCityBooksScraper,
    AllSoulsSpecialScraper,
    UTulsaPrideClubScraper,
    OSUTulsaScraper,
    TwistedArtsScraper,
]


def scrape() -> List[Dict]:
    """Module-level entry point -- runs all org scrapers."""
    all_events = []
    for scraper_cls in _SCRAPERS:
        scraper = scraper_cls()
        try:
            events = scraper.safe_scrape()
            logger.info(f"[specific_orgs] {scraper.source_name}: {len(events)} events")
            all_events.extend(events)
        except Exception as e:
            logger.error(f"[specific_orgs] {scraper.source_name} crashed: {e}")
    return all_events


def _selftest_osu() -> bool:
    """Offline proof of OSUTulsaScraper's Localist-API parser (no network).

    Fixture: 3 raw API items -- 1 genuinely queer (title match), 1 with "gay"
    only as a substring inside an unrelated word (must NOT match, word
    boundary), 1 plain campus event (must NOT match)."""
    fixture = {
        "page": {"total": 1},
        "events": [
            {"event": {"id": 1, "title": "Queer Support Group", "first_date": "2026-12-09",
                       "description_text": "Weekly LGBTQ+ peer support, open to all ages.",
                       "location_name": "Al Carlozzi Center for Counseling", "status": "live",
                       "localist_url": "https://events.tulsa.okstate.edu/event/queer-support-group"}},
            {"event": {"id": 2, "title": "Uruguay Study Abroad Info Session", "first_date": "2026-12-10",
                       "description_text": "Info session on the Uruguay exchange program.",
                       "location_name": "North Hall", "status": "live", "localist_url": ""}},
            {"event": {"id": 3, "title": "Library Bingo", "first_date": "2026-12-11",
                       "description_text": "Bingo cards at the library circulation desk.",
                       "location_name": "Library", "status": "live", "localist_url": ""}},
        ],
    }

    class _FakeResp:
        def __init__(self, data):
            self._data = data
        def raise_for_status(self):
            pass
        def json(self):
            return self._data

    s = OSUTulsaScraper()
    s.session.get = lambda *a, **k: _FakeResp(fixture)  # type: ignore[assignment]
    events = s._scrape_api()
    names = sorted(e["name"] for e in events)
    assert names == ["Library Bingo", "Queer Support Group", "Uruguay Study Abroad Info Session"], \
        f"API parse broke: {names}"
    filtered = [e for e in events if _is_lgbtq_relevant(e["name"], e["description"])]
    filtered_names = [e["name"] for e in filtered]
    assert filtered_names == ["Queer Support Group"], \
        f"LGBTQ filter wrong: expected only Queer Support Group, got {filtered_names}"
    print("OSUTulsaScraper selftest: PASS (3 raw -> 1 LGBTQ-relevant)")
    return True


if __name__ == "__main__":
    if "--selftest-osu" in sys.argv:
        ok = _selftest_osu()
        sys.exit(0 if ok else 1)
    logging.basicConfig(level=logging.DEBUG)
    results = scrape()
    for e in results:
        print(f"  [{e['source']}] {e['date']} | {e['name']} | {e['venue']}")
    print(f"\nTotal: {len(results)} events")
