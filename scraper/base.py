"""Base scraper class with common functionality for all Tulsa Gays scrapers."""

import random
import re
import time
import logging
from datetime import datetime
from typing import List, Dict, Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:136.0) Gecko/20100101 Firefox/136.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.3 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36 Edg/133.0.0.0",
]


def page_text(resp) -> str:
    """The page's words. A page that names no charset gets latin-1 from requests, which turned qlist's non-breaking
    spaces into 'Â ' and left every one of its events without a date (2026-12-30): read it as UTF-8 when it is UTF-8."""
    if "charset" not in (resp.headers.get("content-type") or "").lower():
        try:
            return resp.content.decode("utf-8")
        except UnicodeDecodeError:
            pass
    return resp.text


class BaseScraper:
    """Base class for all event scrapers."""

    source_name: str = "unknown"

    def __init__(self):
        self.session = requests.Session()
        self._rotate_user_agent()

    def _rotate_user_agent(self):
        """Set a random User-Agent header on the session."""
        ua = random.choice(USER_AGENTS)
        self.session.headers.update({
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            # Only advertise encodings we can actually decode. No Brotli decoder
            # (brotli/brotlicffi) is installed, so requesting "br" causes any
            # Brotli-serving site to return undecodable bytes -> the scraper
            # parses garbage and silently yields 0 events (e.g. qlist served a
            # 29KB blob instead of the real 191KB page). gzip/deflate are always
            # decodable by requests' bundled support.
            "Accept-Encoding": "gzip, deflate",
        })

    def _minimal_ua_get(self, url: str, params: Optional[dict] = None, timeout: int = 15):
        """2026-11-25: some hosts' firewalls drop the TCP connection outright when a full
        Chrome User-Agent arrives with a non-Chrome TLS fingerprint (RemoteDisconnected ->
        ConnectionError). Live test: bostonavenue.org, livingarts.org, unitytulsa.org,
        tulsaunity.org and amplifytulsa.org all reset on Chrome/124-134 UAs and serve 200 to a
        bare "Mozilla/5.0". The health check had been calling them DEAD for weeks and this
        scraper got 0 events from them. Retry once with the bare UA before giving up."""
        logger.info(f"[{self.source_name}] Connection dropped; retrying {url} with a minimal User-Agent")
        headers = dict(self.session.headers)
        headers["User-Agent"] = "Mozilla/5.0"
        return requests.get(url, params=params, headers=headers, timeout=timeout)

    def _random_delay(self):
        """Sleep for a random duration between 2 and 5 seconds to be polite."""
        delay = random.uniform(2.0, 5.0)
        logger.debug(f"[{self.source_name}] Sleeping {delay:.1f}s")
        time.sleep(delay)

    def fetch_page(self, url: str, timeout: int = 15) -> Optional[BeautifulSoup]:
        """Fetch a URL and return a BeautifulSoup object, or None on failure."""
        try:
            self._rotate_user_agent()
            logger.info(f"[{self.source_name}] Fetching {url}")
            try:
                resp = self.session.get(url, timeout=timeout)
            except requests.exceptions.ConnectionError:
                resp = self._minimal_ua_get(url, timeout=timeout)
            resp.raise_for_status()
            return BeautifulSoup(page_text(resp), "html.parser")
        except requests.RequestException as e:
            logger.error(f"[{self.source_name}] Failed to fetch {url}: {e}")
            return None

    def fetch_json(self, url: str, params: Optional[dict] = None, timeout: int = 15) -> Optional[dict]:
        """Fetch a URL expecting JSON response, or None on failure."""
        try:
            self._rotate_user_agent()
            logger.info(f"[{self.source_name}] Fetching JSON from {url}")
            try:
                resp = self.session.get(url, params=params, timeout=timeout)
            except requests.exceptions.ConnectionError:
                resp = self._minimal_ua_get(url, params=params, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as e:
            logger.error(f"[{self.source_name}] Failed to fetch JSON from {url}: {e}")
            return None

    def make_event(
        self,
        name: str,
        date: str,
        time: str = "",
        venue: str = "",
        description: str = "",
        url: str = "",
        priority: int = 2,
    ) -> Dict:
        """Create a standardized event dict."""
        _url = url.strip() if url else ""
        return {
            "name": name.strip() if name else "",
            "date": date.strip() if date else "",
            "time": time.strip() if time else "",
            "venue": venue.strip() if venue else "",
            "description": description.strip() if description else "",
            "url": _url,
            "source_urls": [_url] if _url else [],
            "priority": priority,
            "source": self.source_name,
        }

    def _extract_json_ld_from_soup(self, soup, venue_default: str = "",
                                   priority: int = 2) -> List[Dict]:
        """Extract schema.org Event items from JSON-LD <script> blocks.

        Shared helper so every scraper (ticketing, venues, etc.) can pull
        structured event data. Handles bare arrays, single objects, and
        @graph wrappers. Returns a list of standardized event dicts."""
        import json as _json
        events: List[Dict] = []
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                raw = script.string or script.get_text() or ""
                if not raw.strip():
                    continue
                data = _json.loads(raw)
            except Exception:
                continue
            # Flatten arrays and @graph wrappers into a list of candidate items.
            if isinstance(data, list):
                items = list(data)
            elif isinstance(data, dict) and isinstance(data.get("@graph"), list):
                items = list(data["@graph"])
            else:
                items = [data]
            # Some pages nest the real Event list under a container node's
            # mainEntity / itemListElement (e.g. a WebPage or ItemList wrapper).
            # Pull those nested events up so they aren't silently dropped.
            for node in list(items):
                if not isinstance(node, dict):
                    continue
                # "Events"/"events": SeatEngine (and some venue platforms) render
                # a schema.org Place whose event list hangs off a non-standard
                # "Events" key. "hasPart": museum/cultural CollectionPage markup
                # (Philbrook: 10 real Events hung off hasPart, 2026-10-12) nests
                # its event list there instead. Non-Event dicts pulled up here
                # are filtered out below by the @type check, so this is safe and additive.
                for key in ("mainEntity", "itemListElement", "Events", "events", "hasPart"):
                    nested = node.get(key)
                    if isinstance(nested, list):
                        items.extend(n for n in nested if isinstance(n, dict))
                    elif isinstance(nested, dict):
                        items.append(nested)
            for item in items:
                if not isinstance(item, dict):
                    continue
                # itemListElement often wraps the event in a ListItem.item
                if "Event" not in str(item.get("@type", "")) and isinstance(item.get("item"), dict):
                    item = item["item"]
                itype = item.get("@type", "")
                if isinstance(itype, list):
                    itype = next((t for t in itype if "Event" in str(t)), "")
                if "Event" not in str(itype):
                    continue
                name = (item.get("name") or "").strip()
                if not name:
                    continue
                start = item.get("startDate", "") or ""
                date_str, time_str = self._split_schema_datetime(start)
                location = item.get("location", {})
                # schema.org allows a LIST of Places. Hard Rock Tulsa emits
                # [{"@type":"Place","name":"Riffs"}]; treating only dict/str as a
                # location sent every Riffs / Amp Bar / Track 5 act to the spec's
                # "Hard Rock Live Tulsa" (10 wrong W38 venues, 2026-09-15).
                if isinstance(location, list):
                    location = next((l for l in location if isinstance(l, (dict, str)) and l), {})
                venue = venue_default
                if isinstance(location, dict):
                    venue = location.get("name", venue_default) or venue_default
                elif isinstance(location, str):
                    venue = location or venue_default
                description = (item.get("description") or "")[:500]
                url = item.get("url", "") or ""
                _ev = self.make_event(
                    name=name, date=date_str, time=time_str, venue=venue,
                    description=description, url=url, priority=priority,
                )
                self._carry_schema_extras(_ev, item, date_str)
                events.append(_ev)
        return events

    @staticmethod
    def _carry_schema_extras(ev: Dict, item: Dict, start_date: str) -> Dict:
        """Keep the source's OWN endDate / performer on the event record.

        2026-11-03 (ledger slug tulsagays-schema-gaps): this extractor read startDate
        and dropped endDate and performer, so tulsagays.com's Event JSON-LD could never
        carry either (2026-10-27 audit: 0 of 191 endDate, 2 of 191 performer). Additive
        only: sets `end_time` ("9:00 PM") [+ `end_date` when the end falls on another
        local day] and `performer` ([{"@type","name"}]) when the source published them;
        nothing is guessed. The end goes through the same iso_to_local conversion as the
        start. Wrapped so a malformed endDate can never cost a scraper its events.
        """
        try:
            from scraper.tz_guard import iso_to_local
            end_raw = item.get("endDate")
            if isinstance(end_raw, str) and end_raw.strip() and ev.get("time"):
                e_date, e_time = iso_to_local(end_raw.strip(), midnight_utc_is_placeholder=True)
                if e_time and re.match(r"^\d{2}:\d{2}$", e_time):
                    hh, mm = int(e_time[:2]), int(e_time[3:5])
                    ev["end_time"] = f"{hh % 12 or 12}:{mm:02d} {'AM' if hh < 12 else 'PM'}"
                    if e_date and start_date and e_date != start_date:
                        ev["end_date"] = e_date
            perf = item.get("performer")
            if perf:
                from tools.schema_fields import event_performers
                norm = event_performers({"performer": perf})
                if norm:
                    ev["performer"] = norm if isinstance(norm, list) else [norm]
        except Exception as exc:  # never let enrichment break extraction
            logger.debug("schema extras skipped for %r: %s", ev.get("name"), exc)
        return ev

    @staticmethod
    def _split_schema_datetime(start: str):
        """Split a schema.org startDate into (date, time), timezone-aware.

        SeatEngine and some venue feeds emit UTC-zoned startDates (e.g.
        '2026-07-12T20:00:00Z' for a 3:00 PM CDT show). Taken raw that displays
        as 8:00 PM. Rules:
          - No 'T'            -> (date, "")   date only.
          - Time is 00:00     -> (date, "")   midnight = 'no time set' placeholder
                                              (e.g. '...T00:00:00Z'); never convert,
                                              which would shove it to the prior day.
          - Explicit zone (Z or +/-HH:MM) -> convert to America/Chicago (date can
                                              legitimately shift for late times).
          - Naive local time  -> pass through unchanged (existing behavior).
        Falls back to the naive slice on any parse failure.
        """
        # Delegates to the shared guard so every scraper converts the same way
        # (2026-09-15: eight call sites had re-implemented this as a raw slice).
        from scraper.tz_guard import iso_to_local
        return iso_to_local(start, midnight_utc_is_placeholder=True)

    def scrape(self) -> List[Dict]:
        """Override in subclasses. Must return a list of event dicts."""
        raise NotImplementedError("Subclasses must implement scrape()")

    def safe_scrape(self) -> List[Dict]:
        """Run scrape() with full error handling. Returns empty list on any failure."""
        try:
            events = self.scrape()
            logger.info(f"[{self.source_name}] Scraped {len(events)} events")
            return events
        except Exception as e:
            logger.error(f"[{self.source_name}] Scraper crashed: {e}", exc_info=True)
            return []

    @staticmethod
    def parse_date_flexible(date_str: str) -> str:
        """Try multiple date formats and return YYYY-MM-DD or the original string."""
        if not date_str:
            return ""
        date_str = date_str.strip()
        formats = [
            "%Y-%m-%d",
            "%m/%d/%Y",
            "%m-%d-%Y",
            "%B %d, %Y",
            "%b %d, %Y",
            "%A, %B %d, %Y",
            "%A, %b %d, %Y",
            "%B %d",
            "%b %d",
            "%a, %b %d",
            "%A, %b %d",
            "%a, %B %d",
        ]
        # A leading weekday name ("Friday, September 19") is a claim about the
        # YEAR when the year itself is missing. 2026-09-15: a 2025 festival page
        # was stamped with the current year because nobody compared the two.
        _wd_idx = None
        try:
            from scraper.tz_guard import resolve_yearless as _resolve_yearless,                 weekday_index as _weekday_index
            _wd_m = re.match(r"^\s*([A-Za-z]{3,9})\.?,?\s+", date_str)
            if _wd_m:
                _wd_idx = _weekday_index(_wd_m.group(1))
        except Exception:
            _resolve_yearless = None
        for fmt in formats:
            try:
                dt = datetime.strptime(date_str, fmt)
                # If year is 1900 (no year in format), resolve it honestly
                if dt.year == 1900:
                    if _resolve_yearless is not None:
                        resolved = _resolve_yearless(dt.month, dt.day, weekday_idx=_wd_idx)
                        if not resolved:
                            return ""   # stale (last year's date) or contradictory
                        return resolved
                    dt = dt.replace(year=datetime.now().year)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue
        # Last resort: pull a "Mon DD[, YYYY]" token out of a noisier string
        # (e.g. "Jul 09 8PM", "Fri, Jun 19  |  Doors 7pm"). Many cards glue the
        # time onto the date in one element, which the exact formats above reject.
        m = re.search(
            r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*(\d{1,2})"
            r"(?:[a-z]{0,2})?(?:,?\s*(20\d\d))?",
            date_str, re.I)
        if m:
            mon, day, yr = m.group(1), m.group(2), m.group(3)
            if not yr:
                # "July 17-19, 2026", "October 23, 24, 30 & 31, 2026", "April 23 - May 2, 2027": the year is printed once, at the end of
                # the run. It used to be dropped, so last summer's shows came back dated a year later (2026-12-30).
                _end = re.match(
                    r"(?:st|nd|rd|th)?(?:\s*(?:[-\u2013\u2014&,]|and|to|thru|through)\s*(?:(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*)?"
                    r"\d{1,2}(?:st|nd|rd|th)?(?!\d))+\s*,?\s*(20\d\d)\b", date_str[m.end(2):], re.I)
                if _end:
                    yr = _end.group(2)
                    _order = "jan feb mar apr may jun jul aug sep oct nov dec".split()
                    if _end.group(1) and _order.index(_end.group(1)[:3].lower()) < _order.index(mon[:3].lower()):
                        yr = str(int(yr) - 1)      # "December 27 - January 3, 2027" starts in 2026
            if not yr and _resolve_yearless is not None:
                # Weekday immediately before the month token ("Fri, Sep 19 7pm")
                _pre = date_str[:m.start()]
                _wd2 = re.search(r"([A-Za-z]{3,9})\.?,?\s*$", _pre)
                _idx = _weekday_index(_wd2.group(1)) if _wd2 else None
                try:
                    _mo = datetime.strptime(mon[:3], "%b").month
                    return _resolve_yearless(_mo, int(day), weekday_idx=_idx)
                except ValueError:
                    return ""
            yr = yr or str(datetime.now().year)
            try:
                dt = datetime.strptime(f"{mon} {day} {yr}", "%b %d %Y")
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                pass
        return date_str
