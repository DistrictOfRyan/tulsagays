"""Scraper for LGBTQ+ community groups, sports leagues, and recurring events in Tulsa.

Covers: Black Queer Tulsa, Studio 66, Lambda Bowling, HotMess Sports,
Queer Women's Collective, PFLAG Tulsa, Green Country Bears, Prime Timers,
Elote Drag Brunch, Council Oak Men's Chorus.
"""

import sys
import os
import logging
from datetime import datetime, timedelta
from typing import List, Dict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper

logger = logging.getLogger(__name__)



def nights_named_in_title(title, nights):
    """Only the nights whose weekday the title names. A title that names no day, or none of these, keeps them all."""
    import re as _re
    named = {d for d in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
             if _re.search(rf"\b{d}s?\b", (title or "").lower())}
    kept = [n for n in nights if datetime.strptime(n, "%Y-%m-%d").strftime("%A").lower() in named]
    return kept or nights

class CommunityGroupsScraper(BaseScraper):
    """Scrape events from community groups and generate recurring event entries."""

    source_name = "community_groups"

    # ── Websites to scrape ─────────────────────────────────────────────
    SOURCES = {
        # studio_66 moved to its own scraper (scraper/studio66.py) — reads @studio.66_
        # via the authenticated instagrapi session. s66tulsa.com is a dead domain
        # (NXDOMAIN), so the old website fetch only produced DNS errors every run.
        "elote_events": "https://www.elotetulsa.com/events",
        # taco_ok RETIRED 2026-06-18: transadvocacyok.org was hijacked and now
        # serves an Indonesian gambling site ("Agen5000"). Do not fetch.
        # tulsa_house_of_drag RETIRED 2026-06-18: tulsahouseofdrag.com is NXDOMAIN.
        # Eight more retired 2026-11-06 (F-3576), see RETIRED_SOURCES below.
    }

    # Removed 2026-11-06: each site was checked live that day and had no dated
    # event listing, and each org is already carried by another source.
    # key -> (old url, reason)
    RETIRED_SOURCES = {
        "black_queer_tulsa": ("https://www.blackqueertulsa.org/",
            "homepage scrape returned 5 undated promo-blurb rows (JUNK); the site's Squarespace feed has 0 upcoming / "
            "6 past events, and playwright_scrapers.BlackQueerTulsaScraper already reads /events"),
        "green_country_bears": ("https://greencountrybears.com/",
            "static info page with no dates, only 'second Thursday' prose; the meetup is in scraper/recurring.py"),
        "pflag_tulsa": ("https://tulsapflag.org/",
            "no event listing, only 'first Saturday' prose; meetings are in recurring.py and manual_events.json "
            "through 2026-12, plus the @pflagtulsa Instagram source"),
        "council_oak_chorus": ("https://www.counciloak.org/concerts",
            "Wix page publishes no concerts; COMC concerts come from manual_events.json and its Facebook page, and "
            "the rendered_sites spec watches /concerts"),
        "hotmess_sports": ("https://www.hotmesssports.com/tulsa",
            "SportsEngine page lists a season label, no dated games; the @hotmesssportstulsa Instagram is the live feed"),
        "pride_sports": ("https://pridesportstulsa.leagueapps.com/leagues",
            "LeagueApps lists no leagues (off-season) and its API answers 401; Gay Kickball Tulsa's Facebook events "
            "page is a dynamic fb_pages source"),
        "diva_royale": ("https://www.divaroyale.com/dragquenshow-locations.html",
            "national drag-brunch chain with no Tulsa or Oklahoma location"),
        "queerlit_collective": ("https://www.facebook.com/queerlitcollective",
            "Facebook-only, unreadable without a login here; handled by the facebook_events page list and manual_events.json"),
    }

    # Squarespace event collections serve a clean JSON feed at ?format=json. The
    # generic HTML scraper below could only pull "Get Your Tickets!" / "(map)"
    # junk off Elote's JS-rendered page (every real event silently dropped), so
    # these sources route through _scrape_squarespace_json instead. (2026-06-18)
    SQUARESPACE_JSON_SOURCES = {"elote_events"}

    # -----------------------------------------------------------------------
    # CITY GATE (2026-09-07). Every SOURCE url and every hardcoded recurring
    # event in this file is TULSA data. City sites were created by find-replacing
    # the city name in the URLs, which invented domains that do not exist:
    #   elotetulsa.com   -> elotelexington.com        DNS failure
    #   tulsapflag.org   -> lexingtonpflag.org        DNS failure
    #   blackqueertulsa  -> blackqueerlexington.org   DNS failure
    # and left genuinely Tulsa ones in place (okeq.org, counciloak.org,
    # greencountrybears.com) with the event NAME find-replaced, e.g.
    # "Lexington Area Prime Timers" at "Dennis R. Neill Equality Center,
    # 621 E 4th St" which is Tulsa's Equality Center.
    #
    # Until a city supplies its OWN groups, this scraper yields nothing for it.
    # No data beats fabricated data, and geo_guard should not be the only thing
    # standing between invented URLs and a published page.
    # -----------------------------------------------------------------------
    HOME_CITY = "Tulsa"

    def _is_home_city(self) -> bool:
        try:
            import config as _cfg
            return (getattr(_cfg, "CITY_NAME", "") or "").strip().lower() == self.HOME_CITY.lower()
        except Exception:
            return False

    def scrape(self) -> List[Dict]:
        events = []

        if not self._is_home_city():
            logger.info("[community_groups] skipped: this file's sources and "
                        "recurring events are %s data; supply city-specific "
                        "groups in config before enabling.", self.HOME_CITY)
            return events

        # Scrape websites that have event listings
        for source_key, url in self.SOURCES.items():
            try:
                if source_key in self.SQUARESPACE_JSON_SOURCES:
                    source_events = self._scrape_squarespace_json(source_key, url)
                else:
                    source_events = self._scrape_source(source_key, url)
                events.extend(source_events)
            except Exception as e:
                logger.error(f"[community_groups] Failed scraping {source_key}: {e}")

        return events

    def _scrape_source(self, source_key: str, url: str) -> List[Dict]:
        """Attempt to scrape event listings from a community group website."""
        soup = self.fetch_page(url)
        if not soup:
            return []

        events = []

        # Look for event-like containers
        containers = (
            soup.select(".event, .events-list li, article, .event-card, .sqs-block-content")
        )

        for container in containers[:20]:  # Limit to avoid noise
            try:
                name_el = container.select_one("h1, h2, h3, h4, .event-title, a")
                if not name_el:
                    continue
                name = name_el.get_text(strip=True)
                if not name or len(name) < 5:
                    continue

                # Skip navigation links and non-event content
                skip_words = ["home", "about", "contact", "donate", "menu", "privacy", "terms"]
                if name.lower() in skip_words:
                    continue

                date_el = container.select_one("time, .date, [class*='date']")
                date_str = ""
                if date_el:
                    date_str = date_el.get("datetime", "") or date_el.get_text(strip=True)
                date_str = self.parse_date_flexible(date_str)

                link_el = container.find("a", href=True)
                event_url = ""
                if link_el:
                    href = link_el["href"]
                    event_url = href if href.startswith("http") else url.rstrip("/") + "/" + href.lstrip("/")

                priority = 1 if "council_oak" in source_key else 2

                events.append(self.make_event(
                    name=name,
                    date=date_str,
                    venue=self._venue_for_source(source_key),
                    url=event_url,
                    priority=priority,
                ))
            except Exception as e:
                logger.debug(f"[community_groups] Parse error in {source_key}: {e}")

        self._random_delay()
        return events

    def _scrape_squarespace_json(self, source_key: str, url: str) -> List[Dict]:
        """Pull events from a Squarespace events collection via its JSON feed.

        Squarespace exposes every events page as JSON at ?format=json, with an
        'upcoming' array of items carrying a real title and a startDate (epoch
        milliseconds). This is far more reliable than scraping the JS-rendered
        HTML, which yielded only navigation/button junk for Elote. Degrades to
        [] on any failure (never crashes the run). The runner still applies the
        current-week date gate, so far-future items drop out naturally."""
        data = self.fetch_json(url, params={"format": "json"})
        if not data:
            logger.warning("[community_groups] %s JSON feed empty/unreachable", source_key)
            return []

        items = data.get("upcoming") or data.get("items") or []
        venue = self._venue_for_source(source_key)
        base = "https://" + url.split("/")[2] if "//" in url else ""
        events: List[Dict] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            import html as _html
            title = _html.unescape((it.get("title") or "").strip())
            if not title or len(title) < 5:
                continue
            date_str, time_str = "", ""
            nights = []
            ts = it.get("startDate")
            if ts:
                # epoch ms -> UTC ISO -> tz_guard.iso_to_local, the one sanctioned splitter (machine-local
                # fromtimestamp was here; the fleet runs on a machine that is not always on Tulsa time)
                from scraper.tz_guard import iso_to_local

                def _loc(ms):
                    try:
                        from datetime import timezone as _tz
                        iso = datetime.fromtimestamp(int(ms) / 1000, _tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    except (TypeError, ValueError, OverflowError, OSError):
                        return "", ""
                    return iso_to_local(iso)
                date_str, hm = _loc(ts)
                # Portable 12h format (Windows lacks %-I); drop any leading zero.
                time_str = datetime.strptime(hm, "%H:%M").strftime("%I:%M %p").lstrip("0") if hm else ""
                # One listing that runs several nights is one row per night (round 5: Elote's "Weekend Karaoke:
                # Friday and Saturday Nights", Fri 8 PM to Sun 2 AM, listed Friday only). An end before 6 AM belongs
                # to the night before.
                end_d, end_hm = _loc(it.get("endDate")) if it.get("endDate") else ("", "")
                if date_str and end_d and end_d > date_str:
                    d0 = datetime.strptime(date_str, "%Y-%m-%d")
                    d1 = datetime.strptime(end_d, "%Y-%m-%d")
                    if end_hm and end_hm < "06:00":
                        d1 -= timedelta(days=1)
                    span = (d1 - d0).days
                    if 0 < span <= 6:
                        nights = [(d0 + timedelta(days=k)).strftime("%Y-%m-%d") for k in range(span + 1)]
                        # The title's own days win: "Friday and Saturday Nights" was listed on Sunday 2026-12-27.
                        nights = nights_named_in_title(title, nights)
            full = it.get("fullUrl") or ""
            if full.startswith("/"):
                ev_url = base + full
            elif full.startswith("http"):
                ev_url = full
            else:
                ev_url = url
            import re as _re
            body = _re.sub(r"<style.*?</style>|<script.*?</script>", " ", it.get("body") or "", flags=_re.S)
            body = _html.unescape(_re.sub(r"<[^>]+>", " ", body))
            body = _re.sub(r"#block-[\w-]+(?:\s+[.#][\w-]+)*\s*\{[^}]*\}", " ", body)   # Squarespace block CSS
            body = _re.sub(r"\s+", " ", body).strip()[:700]
            for night in (nights or [date_str]):
                events.append(self.make_event(
                    name=title,
                    date=night,
                    time=time_str,
                    venue=venue,
                    description=body,
                    url=ev_url,
                    priority=2,
                ))
        logger.info("[community_groups] %s Squarespace JSON: %d events", source_key, len(events))
        return events

    def _venue_for_source(self, source_key: str) -> str:
        """Return the default venue for a source."""
        venues = {
            "black_queer_tulsa": "Various locations in Tulsa",
            "studio_66": "Studio 66, Tulsa",
            "elote_events": "Elote Cafe & Catering",
            "green_country_bears": "Varies",
            "pflag_tulsa": "Youth Services of Tulsa, 311 S Madison Ave",
            "council_oak_chorus": "Tulsa Performing Arts Center",
        }
        return venues.get(source_key, "Tulsa")


def scrape() -> List[Dict]:
    """Module-level entry point."""
    return CommunityGroupsScraper().safe_scrape()
