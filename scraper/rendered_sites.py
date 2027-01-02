"""Config-driven rendered-site scraper - revives JS-rendered venue calendars.

Many Tulsa venue / calendar sites serve a JavaScript shell: a plain `requests`
fetch sees no events, so extended_calendars silently returned zero for ~39 of
them. This module renders each site with Playwright and extracts events using a
per-site spec from data/rendered_site_specs.json, so adding/repairing a site is
a data edit, not new code.

Spec schema (one object per site in data/rendered_site_specs.json):
  {
    "name": "Philbrook Museum",          # display + source label
    "url": "https://philbrook.org/calendar/",
    "strategy": "json_ld" | "dom" | "json" | "ical" | "elfsight" | "dead",
    "enabled": true,
    "priority": 2,
    "lgbtq_only": false,                 # if false, runner relevance filter applies
    "wait_until": "networkidle",         # playwright goto wait (default domcontentloaded)
    "wait_ms": 2500,                      # extra settle after load
    # strategy "dom":
    "container": ".event-card",          # CSS selector, repeating event block
    "title": "h3",                        # CSS selector within container
    "date": "time",                       # CSS selector within container
    "date_attr": "datetime",             # read this attribute instead of text (optional)
    "date_format": "iso",                # "iso" | "auto" | a strptime format
    "link": "a", "link_attr": "href",   # optional
    "empty_selector": ".w-dyn-empty",    # optional, with empty_text: the page's own
    "empty_text": "No Events found",     # "nothing scheduled" message -> IDLE, not DEAD
    # strategy "json" (optional):
    "json_venue_key": "location",        # per-event venue (else spec name)
    "json_link_key": "uri",              # per-event link, joined onto url
    "json_link_prefix": "/event/",       # prepended to json_link_key value
    # strategy "ical":
    "ics_url": "https://.../events.ics", # optional override (else url)
    # strategy "json_ld" (optional):
    "metro_only": true,                   # drop events whose schema.org addressLocality
                                          # is not in config.METRO_CITIES (2026-11-06)
    # strategy "elfsight" (2026-12-01, no browser):
    "elfsight_days": 21,                  # read occurrences this many days ahead
    "elfsight_max_pages": 8,              # x100 occurrences per widget, safety cap
    "note": "..."
  }

A spec with strategy "dead" is skipped (kept for the record). Every path
degrades to [] on failure - one bad site never aborts the rest.

Run standalone:  python scraper/rendered_sites.py [--only NAME] [--list]
"""

import argparse
import html as _html
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional
from urllib.parse import urljoin

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper


def _clock(t: str) -> str:
    """'10 a.m.' -> '10:00 AM', '8:00 PM' -> '8:00 PM', '1 p.m.' -> '1:00 PM'; '' when it is not a clock time."""
    m = re.match(r"\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?", t or "", re.I)
    if not m or not 1 <= int(m.group(1)) <= 12:
        return ""
    return f"{int(m.group(1))}:{m.group(2) or '00'} {m.group(3).upper()}M"


def _clock24(t: str) -> str:
    """'19:30' -> '7:30 PM' (a schema.org startDate's clock); '' otherwise."""
    m = re.match(r"\s*([01]?\d|2[0-3]):([0-5]\d)\s*$", t or "")
    if not m:
        return ""
    h = int(m.group(1))
    return f"{h % 12 or 12}:{m.group(2)} {'AM' if h < 12 else 'PM'}"


logger = logging.getLogger(__name__)

SPECS_FILE = Path(__file__).resolve().parent.parent / "data" / "rendered_site_specs.json"
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36")

# Elfsight Event Calendar widget endpoints (strategy "elfsight"). The page embeds
# <div class="elfsight-app-<widget uuid>">; the boot call returns the widget's data
# source id and a short-lived public token, and the data service answers with
# dated occurrences (query) and the event records (items). Mapped from the live
# widget's own network calls on 2026-12-01.
_ELFSIGHT_BOOT = "https://core.service.elfsight.com/p/boot/"
_ELFSIGHT_DATA = "https://widget-data.service.elfsight.com/api/event-calendar/v1/sources"
_ELFSIGHT_APP_RE = re.compile(
    r"elfsight-app-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")
# TulsaGo's curators title events "Trivia Night |\U0001F4CDNEFF Brewing".
_ELFSIGHT_VENUE_RE = re.compile("\\s*\\|\\s*\U0001F4CD\\s*(.+?)\\s*$")


def _load_specs() -> List[Dict]:
    if not SPECS_FILE.exists():
        logger.warning("[rendered_sites] no specs file at %s", SPECS_FILE)
        return []
    try:
        return json.loads(SPECS_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        logger.error("[rendered_sites] specs parse failed: %s", e)
        return []


class RenderedSitesScraper(BaseScraper):
    source_name = "rendered_sites"

    def __init__(self):
        super().__init__()
        self._pw = None
        self._browser = None

    # ── Playwright lifecycle (lazy, shared across sites in one run) ────────────
    def _ensure_browser(self):
        if self._browser is not None:
            return self._browser
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        return self._browser

    def _close_browser(self):
        try:
            if self._browser:
                self._browser.close()
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._browser = None
        self._pw = None

    def _render(self, url: str, wait_until: str, wait_ms: int) -> Optional[str]:
        """Page HTML, or None with the reason kept in self.last_render_error.

        A navigation that dies fast (connection reset, network changed) gets one retry
        after a pause: on 2027-01-02 Guthrie Green failed in 0.4s at 2:20am, the reason
        was not kept, and a working source was alerted as broken. Timeouts are not
        retried; they already cost 30s."""
        self.last_render_error = None
        html = self._render_once(url, wait_until, wait_ms)
        if html is None and "Timeout" not in (self.last_render_error or ""):
            time.sleep(self.RENDER_RETRY_PAUSE)
            html = self._render_once(url, wait_until, wait_ms)
        if html is not None:
            self.last_render_error = None
        return html

    RENDER_RETRY_PAUSE = 4
    last_render_error = None

    def _render_once(self, url: str, wait_until: str, wait_ms: int) -> Optional[str]:
        pg = None
        try:
            br = self._ensure_browser()
            pg = br.new_page(user_agent=_UA)
            try:
                pg.goto(url, timeout=30000, wait_until=wait_until or "domcontentloaded")
            except Exception as e:
                # "networkidle" never settles on sites that keep polling (analytics,
                # chat widgets, ticketing beacons), but their DOM finished rendering
                # long before the 30s cap. Until 2026-11-06 a timeout here threw the
                # whole rendered page away, so Philbrook, Tulsa Zoo, Cain's Ballroom
                # and Discovery Lab silently returned 0 events. Keep what rendered;
                # only a navigation that never committed (still about:blank) or a
                # non-timeout error (DNS, TLS) counts as a failed render.
                if type(e).__name__ != "TimeoutError" or (pg.url or "about:blank") == "about:blank":
                    raise
                logger.info("[rendered_sites] %s: '%s' wait timed out, using the DOM as rendered",
                            url, wait_until)
            if wait_ms:
                pg.wait_for_timeout(int(wait_ms))
            return pg.content()
        except Exception as e:
            self.last_render_error = f"{type(e).__name__}: {str(e)[:160]}"
            logger.warning("[rendered_sites] render failed %s: %s %s",
                           url, type(e).__name__, str(e)[:120])
            return None
        finally:
            if pg is not None:
                try:
                    pg.close()
                except Exception:
                    pass

    # ── date parsing ──────────────────────────────────────────────────────────
    _REL_DATE_RE = re.compile(r"\b(today|tomorrow)\b", re.IGNORECASE)

    @staticmethod
    def _parse_date(raw: str, fmt: str) -> str:
        """Return YYYY-MM-DD or '' from a raw date string per the spec format."""
        if not raw:
            return ""
        raw = raw.strip()
        # Eventbrite (2026-11-18) shows "Today" / "Tomorrow" instead of an
        # absolute date for near-term events, e.g. "Today – 7:00 PM". None of
        # the patterns below recognize those words, so Magic City Books'
        # near-term events (the only ones it ever has) all silently dropped as
        # dateless and the source read DEAD. Resolve relative to local now().
        rel = RenderedSitesScraper._REL_DATE_RE.search(raw)
        if rel:
            base = datetime.now()
            if rel.group(1).lower() == "tomorrow":
                base += timedelta(days=1)
            return base.strftime("%Y-%m-%d")
        if fmt == "iso" or fmt == "":
            # ISO8601 (with or without time) - take the date part.
            m = re.search(r"(\d{4}-\d{2}-\d{2})", raw)
            if m:
                return m.group(1)
        if fmt and fmt not in ("iso", "auto"):
            try:
                return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
        # auto / fallback: try the base flexible parser, then common patterns.
        flexible = BaseScraper.parse_date_flexible(raw)
        if re.match(r"\d{4}-\d{2}-\d{2}", flexible or ""):
            return flexible[:10]
        # last resort: pull a "Month DD, YYYY" substring out of noisy text like
        # "June 19, 2026 @ 6:00 PM - 8:00 PM" or "October 29 & 30, 2026".
        m = re.search(r"([A-Z][a-z]+)\s+(\d{1,2})(?:[^,]*?)?,?\s*(\d{4})", raw)
        if m:
            for mfmt in ("%B %d %Y", "%b %d %Y"):
                try:
                    return datetime.strptime(
                        f"{m.group(1)} {m.group(2)} {m.group(3)}", mfmt
                    ).strftime("%Y-%m-%d")
                except ValueError:
                    continue
        return ""

    # ── extraction strategies ───────────────────────────────────────────────
    def _extract_dom(self, html: str, spec: Dict) -> List[Dict]:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        container = spec.get("container")
        if not container:
            return []
        title_sel = spec.get("title")
        date_sel = spec.get("date")
        date_attr = spec.get("date_attr")
        date_fmt = spec.get("date_format", "auto")
        link_sel = spec.get("link")
        link_attr = spec.get("link_attr", "href")
        venue = spec["name"]
        base_url = spec["url"]
        priority = int(spec.get("priority", 2))
        events = []
        for block in soup.select(container)[:40]:
            try:
                t_el = block.select_one(title_sel) if title_sel else block
                # get_text(" ", ...) keeps a separator between nested spans —
                # bare strip=True concatenated "July"+"11" into unparseable
                # "July11" (killed BOK Center and Green Country dates).
                name = (t_el.get_text(" ", strip=True) if t_el else "").strip()
                if not name or len(name) < 4:
                    continue
                # Take the FIRST match that parses as a date, not just the first
                # match. 2026-11-06: Eventbrite put an urgency label ("Going fast",
                # "Almost full") in the first <p> of each card, so Magic City Books
                # read the label as its date and returned 0 events.
                date_str, d_els, date_idx = "", [], None
                if date_sel:
                    d_els = block.select(date_sel)
                    for i, d_el in enumerate(d_els):
                        d_raw = (d_el.get(date_attr, "") if date_attr else d_el.get_text(" ", strip=True)) or ""
                        date_str = self._parse_date(d_raw, date_fmt)
                        if date_str:
                            date_idx = i
                            break
                elif date_attr:
                    date_str = self._parse_date(block.get(date_attr, ""), date_fmt)
                if not date_str:
                    continue  # an event with no real date is useless downstream
                # Optional per-event venue. An organizer page (a bookstore's
                # Eventbrite) lists events held elsewhere; labelling them with the
                # organizer's name sends readers to the wrong building.
                #   venue_sel: CSS within the block
                #   venue_after_date: true -> the venue_sel match right after the date
                ev_venue = venue
                vsel = spec.get("venue_sel")
                if vsel:
                    if spec.get("venue_after_date") and vsel == date_sel and date_idx is not None:
                        v_cands = d_els[date_idx + 1:date_idx + 2]
                    else:
                        v_cands = block.select(vsel)[:1]
                    v_txt = v_cands[0].get_text(" ", strip=True) if v_cands else ""
                    v_txt = re.sub(r"\s*[-\u2013|]\s*(?:buy )?tickets\s*$", "", re.sub(r"\s+", " ", v_txt), flags=re.I)
                    if v_txt and len(v_txt) <= 120 and not self._parse_date(v_txt, "auto"):
                        # venue_format: "{v}, Expo Square" names the hall AND the grounds
                        ev_venue = (spec.get("venue_format") or "{v}").replace("{v}", v_txt)
                # Optional start time: time_sel is CSS within the block. Taken only when it
                # reads as a clock time ("8:00 AM", "9:00 AM - 5:00 PM"); W50's Expo Square rows
                # all listed with no time while the page printed one on every card (2026-12-11).
                ev_time = ""
                tsel = spec.get("time_sel")
                if tsel:
                    t_el2 = block.select_one(tsel)
                    t_txt = re.sub(r"\s+", " ", t_el2.get_text(" ", strip=True)) if t_el2 else ""
                    clocks = re.findall(r"\b\d{1,2}(?::\d{2})?\s*[AaPp]\.?\s*[Mm]\b", t_txt)
                    if clocks and len(t_txt) <= 40:
                        # "Jan 09 8PM" (River Spirit) is the date and the hour in one line: only the hour is the time
                        ev_time = " - ".join(clocks[:2]) if self._parse_date(t_txt, "auto") else t_txt
                url = base_url
                if link_sel:
                    l_el = block.select_one(link_sel)
                    if l_el and l_el.get(link_attr):
                        url = urljoin(base_url, l_el.get(link_attr).strip())
                # Optional: the organizer's own words about it, the paragraphs after the date and the place
                about = ""
                if spec.get("about") and date_idx is not None:
                    said = [re.sub(r"\s+", " ", p.get_text(" ", strip=True)) for p in block.select(spec["about"])]
                    about = " ".join(x for x in said if x and x not in (d_raw, v_txt if vsel else "") and not re.search(r"(?i)\btickets$", x))[:900]
                events.append(self.make_event(
                    name=name, date=date_str, time=ev_time, venue=ev_venue, description=about, url=url, priority=priority))
            except Exception:
                continue
        return events

    def _extract_ical(self, spec: Dict) -> List[Dict]:
        """Minimal iCal VEVENT parse (DTSTART + SUMMARY). No external dep."""
        ics = spec.get("ics_url") or spec["url"]
        soup_text = None
        try:
            r = self.session.get(ics, timeout=20)
            r.raise_for_status()
            soup_text = r.text
        except Exception as e:
            logger.warning("[rendered_sites] ical fetch failed %s: %s", ics, e)
            return []
        if "BEGIN:VCALENDAR" in soup_text:
            self.last_read = {"ok": True, "items": soup_text.count("BEGIN:VEVENT")}
        events = []
        venue = spec["name"]
        priority = int(spec.get("priority", 2))
        cur = {}
        for line in soup_text.splitlines():
            line = line.strip()
            if line == "BEGIN:VEVENT":
                cur = {}
            elif line.startswith("SUMMARY"):
                cur["name"] = line.split(":", 1)[-1].strip()
            elif line.startswith("DTSTART"):
                val = line.split(":", 1)[-1].strip()
                m = re.match(r"(\d{4})(\d{2})(\d{2})", val)
                if m:
                    cur["date"] = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            elif line == "END:VEVENT":
                if cur.get("name") and cur.get("date"):
                    events.append(self.make_event(
                        name=cur["name"], date=cur["date"], venue=venue,
                        url=spec["url"], priority=priority))
        return events

    def _extract_json(self, spec: Dict) -> List[Dict]:
        """Fetch a same-origin JSON event API and extract per the spec.

        Spec fields: json_url (else url), json_path (dotted path to the list,
        e.g. 'upcoming' or 'events'), json_title_key (default 'title'),
        json_date_key (default 'startDate'), json_date_format
        ('epoch_ms' | 'iso' | a strptime format).

        Added 2026-11-06 for APIs that need a date window or a page token:
          json_params   query params; a dict/list value is sent JSON-encoded
                        (Communico's req={...}). "{today}" and "{token}" are
                        filled in every param, header and the json_url.
          json_headers  extra request headers (e.g. X-Requested-With).
          json_token_page + json_token_regex
                        fetch this page and take regex group 1 as {token}
                        (SiteWrench calendars rotate a per-page token)."""
        api = spec.get("json_url") or spec["url"]
        ctx = {"{today}": datetime.now().strftime("%Y-%m-%d"), "{token}": ""}

        def fill(val: str) -> str:
            for k, v in ctx.items():
                val = val.replace(k, v)
            return val

        if spec.get("json_token_page") and spec.get("json_token_regex"):
            try:
                tr = self.session.get(spec["json_token_page"], timeout=20)
                tr.raise_for_status()
                m = re.search(spec["json_token_regex"], tr.text)
            except Exception as e:
                logger.warning("[rendered_sites] %s: token page fetch failed: %s", spec["name"], e)
                return []
            if not m:
                logger.warning("[rendered_sites] %s: token not found on %s",
                               spec["name"], spec["json_token_page"])
                return []
            ctx["{token}"] = m.group(1)
        params = None
        if spec.get("json_params"):
            params = {}
            for k, v in spec["json_params"].items():
                if isinstance(v, (dict, list)):
                    v = json.dumps(v, separators=(",", ":"))
                params[k] = fill(str(v))
        headers = {k: fill(str(v)) for k, v in (spec.get("json_headers") or {}).items()} or None
        try:
            r = self.session.get(fill(api), params=params, headers=headers, timeout=20)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            logger.warning("[rendered_sites] json fetch failed %s: %s", api, e)
            return []
        # Walk dotted json_path to the list (supports top-level list too).
        node = data
        path_ok = True
        for part in (spec.get("json_path") or "").split("."):
            if not part:
                continue
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                path_ok = False  # key renamed/missing: a broken feed, never IDLE
                node = []
        items = node if isinstance(node, list) else []
        if path_ok and isinstance(node, list):
            self.last_read = {"ok": True, "items": len(items)}
        tk = spec.get("json_title_key", "title")
        dk = spec.get("json_date_key", "startDate")
        dfmt = spec.get("json_date_format", "epoch_ms")
        # Optional per-event venue/link keys (added 2026-09-02 for the Presence
        # club API, whose events carry a real room like "MP 544"). Absent these,
        # behaviour is unchanged: venue falls back to the spec name.
        vk = spec.get("json_venue_key")
        lk = spec.get("json_link_key")
        # json_link_format: the event's own page when the feed gives only its number (Gathering Place), "{EventModuleId}" and "{date}"
        # filled in; json_desc_key: what the organizer says about it
        lf, dsk = spec.get("json_link_format"), spec.get("json_desc_key")
        venue = spec["name"]
        priority = int(spec.get("priority", 2))
        events = []
        for it in items:
            if not isinstance(it, dict):
                continue
            # WordPress / Tribe APIs return titles HTML-escaped ("Men&#8217;s
            # Soccer"). Unescape here or the entity ships to the slide + website.
            name = _html.unescape(str(it.get(tk, ""))).strip()
            # a LiveWhale entry the college called off says so in its own field (round 7)
            if it.get("is_canceled") or str(it.get("status") or "").lower() in ("cancelled", "canceled"):
                continue
            rawd = it.get(dk, "")
            date_str = ""
            time_str = ""
            try:
                if dfmt == "epoch_ms" and rawd:
                    # the start TIME too, in Tulsa's zone: LowDown's feed gives every show's start in epoch ms and the
                    # rows listed with none ("A Holiday Jazz Affair", 8:00 PM; round 7). Same guard as every ISO start.
                    from datetime import timezone as _tz
                    from scraper.tz_guard import iso_to_local
                    iso = datetime.fromtimestamp(int(rawd) / 1000, _tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    date_str, time_str = iso_to_local(iso)
                elif dfmt == "iso":
                    date_str = str(rawd)[:10]
                    # a zoned start keeps its date and gains its time ("2026-12-07T18:30:00-06:00" is 6:30 PM; TCC's
                    # Musical Theatre Showcase listed with no time). Midnight is LiveWhale's all-day placeholder.
                    from scraper.tz_guard import iso_to_local
                    d2, t2 = iso_to_local(str(rawd), midnight_utc_is_placeholder=True)
                    if d2 == date_str and t2 and t2 != "00:00" and not it.get("is_all_day"):
                        time_str = t2
                else:
                    date_str = self._parse_date(str(rawd), dfmt)
            except (ValueError, OverflowError, OSError, TypeError):
                date_str = ""
            if not name or not date_str or not re.match(r"\d{4}-\d{2}-\d{2}", date_str):
                continue
            ev_venue = venue
            if vk:
                cand = _html.unescape(str(it.get(vk) or "")).strip()
                if cand:
                    ev_venue = cand
            ev_url = spec["url"]
            if lk:
                cand = str(it.get(lk) or "").strip()
                if cand:
                    ev_url = urljoin(spec["url"],
                                     spec.get("json_link_prefix", "") + cand)
            own = lf and all(it.get(k) or k == "date" for k in re.findall(r"\{(\w+)\}", lf))
            if own and ev_url == spec["url"]:
                ev_url = re.sub(r"\{(\w+)\}", lambda m: date_str if m.group(1) == "date" else str(it[m.group(1)]), lf)
            about = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape(str(it.get(dsk) or "")))).strip()[:900] if dsk else ""
            ev = self.make_event(name=name, date=date_str, time=time_str, venue=ev_venue, description=about,
                                 url=ev_url, priority=priority)
            if own:
                # the feed is the organizer's own calendar, one entry a day, and the link opens that day's entry
                ev["human_verified"] = {"evidence_url": ev_url, "action": "verified", "seen": f"{name} on {it.get('DateTimeText') or date_str}",
                                        "by": "the organizer's own calendar: machine read of this day's entry, not a human check",
                                        "at": datetime.now().isoformat(timespec="seconds")}
            events.append(ev)
        return events

    def _extract_elfsight(self, spec: Dict) -> List[Dict]:
        """Read every Elfsight Event Calendar widget embedded on spec['url'].

        Added 2026-12-01 for TulsaGo. Its /experience page used to carry 21
        schema.org Event JSON-LD blocks; it now embeds two Elfsight widgets
        ("PARTNER EVENTS - MAIN" and a monthly "DECEMBER 2026-ALL EVENTS"), so the
        json_ld spec read 0 events and the health guard called the site DEAD while
        tulsago.com answered 200. Widget ids are discovered from the page on every
        run because the curators create a new widget each month, and nothing here
        needs a browser (one page GET, then the widget's own JSON API).

        Occurrence dates/times come from the data service's query with
        timeZone=America/Chicago, so a recurring event yields one dated row per
        night it actually runs. The time goes through tz_guard.iso_to_local like
        every other source."""
        from scraper.tz_guard import iso_to_local
        page = spec["url"]
        try:
            r = self.session.get(page, timeout=20)
            r.raise_for_status()
        except Exception as e:
            logger.warning("[rendered_sites] %s: page fetch failed: %s", spec["name"], e)
            return []
        widgets = list(dict.fromkeys(_ELFSIGHT_APP_RE.findall(r.text)))
        if not widgets:
            logger.warning("[rendered_sites] %s: no elfsight-app widget on %s", spec["name"], page)
            return []
        tz = spec.get("elfsight_tz", "America/Chicago")
        horizon = (datetime.now() + timedelta(days=int(spec.get("elfsight_days", 21)))
                   ).strftime("%Y-%m-%d")
        priority = int(spec.get("priority", 2))
        answered, n_occ, seen, events = False, 0, set(), []
        for wid in widgets:
            try:
                boot = self.session.get(_ELFSIGHT_BOOT, params={"page": page, "w": wid},
                                        timeout=20).json()
                wd = boot["data"]["widgets"][wid]["data"]
            except Exception as e:
                logger.warning("[rendered_sites] %s: elfsight boot failed for %s: %s",
                               spec["name"], wid, e)
                continue
            src = (wd.get("settings") or {}).get("source")
            token = wd.get("public_widget_token")
            if wd.get("app") != "event-calendar" or not src or not token:
                continue
            base = f"{_ELFSIGHT_DATA}/{src}"
            hdr = {"x-widget-token": token, "Referer": page}
            occs, cursor = [], None
            try:
                for _ in range(int(spec.get("elfsight_max_pages", 8))):
                    params = {"timeZone": tz, "inLocalTimeZone": "true",
                              "selection[mode]": "count", "selection[limit]": "100",
                              "selection[pastLimit]": "0", "selection[groupBy]": "none"}
                    if cursor:
                        params["cursor"] = cursor
                    q = self.session.get(base + "/query", params=params, headers=hdr, timeout=20)
                    q.raise_for_status()
                    payload = q.json()["payload"]
                    answered = True
                    batch = [o for grp in (payload.get("upcoming") or {}).values()
                             for o in (grp or []) if isinstance(o, dict)]
                    occs += [o for o in batch
                             if ((o.get("start") or {}).get("date") or "") <= horizon]
                    info = payload.get("pageInfo") or {}
                    last = ((batch[-1].get("start") or {}).get("date") or "") if batch else ""
                    if not batch or not info.get("hasNextPage") or last > horizon:
                        break
                    cursor = info.get("nextCursor")
                ids = sorted({o.get("eventId") for o in occs if o.get("eventId")})
                items = {}
                for i in range(0, len(ids), 50):
                    ir = self.session.get(base + "/items", params={"ids": ",".join(ids[i:i + 50])},
                                          headers=hdr, timeout=20)
                    ir.raise_for_status()
                    for it in ir.json().get("payload") or []:
                        if isinstance(it, dict) and it.get("id"):
                            items[it["id"]] = it
            except Exception as e:
                logger.warning("[rendered_sites] %s: elfsight data read failed for %s: %s",
                               spec["name"], wid, e)
                continue
            n_occ += len(occs)
            for o in occs:
                it = items.get(o.get("eventId"))
                if not it or it.get("isHidden"):
                    continue
                name = _html.unescape(str(it.get("name") or "")).strip()
                venue = spec["name"]
                m = _ELFSIGHT_VENUE_RE.search(name)
                if m:
                    venue = m.group(1).strip() or venue
                    name = name[:m.start()].strip()
                st = o.get("start") or {}
                d = str(st.get("date") or "")
                if not name or not re.match(r"\d{4}-\d{2}-\d{2}$", d):
                    continue
                t = ""
                if not it.get("isAllDay") and st.get("type") != "date" and st.get("time"):
                    _, t = iso_to_local(f"{d}T{st['time']}")
                key = (name.lower(), d, t)
                if key in seen:
                    continue
                seen.add(key)
                link = next((((a.get("link") or {}).get("value") or "")
                             for a in (it.get("actions") or [])
                             if isinstance(a, dict) and (a.get("link") or {}).get("value")), "")
                desc = re.sub(r"<[^>]+>", " ", _html.unescape(str(it.get("description") or "")))
                events.append(self.make_event(
                    name=name, date=d, time=t, venue=venue,
                    description=" ".join(desc.split())[:500],
                    url=link if link.startswith("http") else page, priority=priority))
        if answered:
            self.last_read = {"ok": True, "items": n_occ}
        return events

    def _scrape_spec(self, spec: Dict) -> List[Dict]:
        """Extract one spec's raw events, with no exclude/relevance filtering
        applied. The health guard and auto-repair call this directly, so it
        measures whether the page still parses, not whether today's calendar
        happens to be all excluded/irrelevant content (2026-11-09: Expo Square
        parsed 5 clean events during Color Breed Congress week, but
        exclude_title_regex used to run in here too, so the health guard saw 0
        and escalated a working scraper as broken). `_keep_for_production`
        applies exclude_title_regex and require_lgbtq_match after this."""
        evs = self._scrape_spec_raw(spec)
        # every row keeps the calendar it was read from, so a show page the venue takes down later still has a live
        # link to fall back to (round 7: Cain's answers 410 for past shows; only json_ld rows carried it before)
        for ev in evs or []:
            ev.setdefault("listing_page", spec.get("url"))
        if spec.get("detail_time_re") or spec.get("detail_doors_re"):
            self._detail_times(spec, evs)
        if spec.get("performances"):
            evs = self._each_performance(spec, evs)
        return evs

    # "Fri \u2022 Jan 08, 2027 \u2022 07:30 PM" (the PAC's box office), "Friday, February 5 @ 7:30 PM" (Givebutter), and
    # "March 6, 2027 Saturday Matinee (2:00pm)" (Celebrity Attractions)
    _PERFORMANCE = (
        re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\W{1,4}(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})"
                   r"(?:,\s*(20\d\d))?\W{1,4}(\d{1,2}(?::\d{2})?\s*[ap]\.?m\b)", re.I),
        re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),\s*(20\d\d)\s+[A-Z][a-z]+day\s+"
                   r"(?:Matinee|Evening|Afternoon|Morning)\s*\((\d{1,2}(?::\d{2})?\s*[ap]m)\)", re.I))

    @classmethod
    def _performance_times(cls, text: str, near) -> Dict[str, List[str]]:
        """{"2027-01-09": ["2:00 PM", "7:30 PM"], ...}: every performance a page prints. `near` gives the year when it doesn't."""
        out: Dict[str, List[str]] = {}
        for rx in cls._PERFORMANCE:
            for mon, day, yr, clock in rx.findall(text):
                try:
                    d = datetime.strptime(f"{mon[:3]} {day} {yr or near.year}", "%b %d %Y").date()
                except ValueError:
                    continue
                if not yr and (d - near).days < -200:
                    d = d.replace(year=d.year + 1)
                t = _clock(clock)
                if t and t not in out.setdefault(d.isoformat(), []):
                    out[d.isoformat()].append(t)
        minutes = lambda t: datetime.strptime(t, "%I:%M %p")
        return {d: sorted(ts, key=minutes) for d, ts in sorted(out.items())}

    def _each_performance(self, spec: Dict, evs: List[Dict]) -> List[Dict]:
        """One row per day a show plays, with its hours, read from the show's own ticket page.

        A season page gives only "January 8 - 24", so a run was listed on its opening night alone, with no hour, and its later
        weekends were missing (Les Miserables, 2026-12-30). A show more than twelve days away, or a page that doesn't say, keeps
        its one row. The page is the box office itself, so what it prints counts as the check a pick needs."""
        from bs4 import BeautifulSoup
        today, out = datetime.now().date(), []
        for ev in evs:
            url = (ev.get("url") or "").strip()
            try:
                first = datetime.strptime(ev.get("date") or "", "%Y-%m-%d").date()
            except ValueError:
                out.append(ev)
                continue
            if not url.startswith("http") or url == spec["url"] or not -75 <= (first - today).days <= 12:
                out.append(ev)
                continue
            days, text = {}, ""
            for wait in (int(spec.get("performances_wait_ms", 7000)), 18000):   # the box office fills its list in late, so a slow night gets a second look
                soup = BeautifulSoup(self._render(url, "domcontentloaded", wait) or "", "html.parser")
                for x in soup(["script", "style"]):
                    x.decompose()
                text = re.sub(r"\s+", " ", soup.get_text(" "))
                days = {d: ts for d, ts in self._performance_times(text, first).items() if d >= (today - timedelta(days=7)).isoformat()}
                if days:
                    break
            if not days:
                out.append(ev)
                continue
            for d, ts in days.items():
                seen = re.search(r".{0,40}\b" + datetime.strptime(d, "%Y-%m-%d").strftime("%b") + r"[a-z]*\.? 0?" + str(int(d[8:])) + r"\b.{0,30}", text)
                out.append({**ev, "date": d, "time": " & ".join(ts), "human_verified": {
                    "evidence_url": url, "action": "verified", "seen": (seen.group(0) if seen else "").strip(),
                    "by": "box office page: machine read of the show's own ticket page, not a human check",
                    "at": datetime.now().isoformat(timespec="seconds")}})
        return out

    def _detail_times(self, spec: Dict, evs: List[Dict]) -> None:
        """A calendar index that prints only the date (the Tulsa Zoo's events page, Prekindle's Mercury Lounge list):
        an event in the next three weeks with no time reads it off its own page, with the spec's detail_time_re (one
        group for the start, an optional second for the end). Round 7: Sweets with Santa (10 a.m. - 1 p.m.) and Autumn
        Ragland ("Start Time 8:00 PM") listed with no time while each page gives one. A failed fetch leaves it blank."""
        # Round 8: a venue page whose calendar prints only the date (Cain's Ballroom) gives the show's start in its own
        # schema.org startDate ("2026-12-12T19:30:00-0600", read as text: tags go, script text stays) and the doors
        # in words ("Doors: 6:30 pm"), so its row carries both and never needs a listings site's time.
        rx = re.compile(spec["detail_time_re"], re.I | re.S) if spec.get("detail_time_re") else None
        drx = re.compile(spec["detail_doors_re"], re.I | re.S) if spec.get("detail_doors_re") else None
        horizon = (datetime.now() + timedelta(days=21)).strftime("%Y-%m-%d")
        today = datetime.now().strftime("%Y-%m-%d")
        seen = {}
        for e in evs:
            u = e.get("url") or ""
            if (e.get("time") and not drx) or not u or u.rstrip("/") == spec["url"].rstrip("/") \
                    or not (today <= e.get("date", "") <= horizon):
                continue
            if u not in seen:
                try:
                    # detail_render: the site answers a browser only (Living Arts closes the door on a plain request)
                    if spec.get("detail_render"):
                        page = self._render(u, "domcontentloaded", 2500) or ""
                    else:
                        r = self.session.get(u, timeout=20)
                        page = r.text if r.status_code == 200 else ""
                    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape(page)))
                    m = rx.search(txt) if rx else None
                    dm = drx.search(txt) if drx else None
                    seen[u] = ([_clock(g) or _clock24(g) for g in m.groups() if g] if m else [],
                               (_clock(dm.group(1)) if dm else ""))
                except Exception:
                    seen[u] = ([], "")
            got = [t for t in seen[u][0] if t]
            if got and not e.get("time"):
                e["time"] = got[0] if len(got) == 1 else f"{got[0]} - {got[1]}"
            if seen[u][1]:
                e["time_doors"] = seen[u][1]

    @staticmethod
    def _keep_for_production(spec: Dict, evs: List[Dict]) -> List[Dict]:
        """`exclude_title_regex` (optional) drops notices/irrelevant events that
        share a calendar with real events ("Early Park Closure", a week-long
        breed congress at Expo Square). `require_lgbtq_match` (optional) keeps
        only LGBTQ-keyword events in the weekly scrape. For high-volume general
        feeds (the library runs ~285 events a fortnight, almost all storytimes
        and classes) the trusted-venue path would otherwise flood the website.
        The health guard calls _scrape_spec directly (not this), so it still
        measures whether the feed parses at all, independent of either filter."""
        rx = spec.get("exclude_title_regex")
        if rx and evs:
            pat = re.compile(rx)
            evs = [e for e in evs if not pat.search(e.get("name", ""))]
        if not spec.get("require_lgbtq_match"):
            return evs
        from scraper.extended_calendars import _is_lgbtq_relevant
        return [e for e in evs if _is_lgbtq_relevant(e.get("name", ""), e.get("description", ""))]

    def _scrape_spec_raw(self, spec: Dict) -> List[Dict]:
        # last_read lets the health guard tell an API feed that answered with
        # nothing scheduled (IDLE: a seasonal farmers market, a club calendar
        # between terms) from one that failed to answer (DEAD). Set by the json
        # and ical readers, and by a DOM page whose spec names the site's own
        # empty message (empty_selector + empty_text, 2027-01-01). Any other DOM
        # page with no matching blocks stays DEAD because that is
        # indistinguishable from selector rot.
        self.last_read = {"ok": False, "items": None}
        strat = spec.get("strategy", "dom")
        if strat == "dead" or not spec.get("enabled", True):
            return []
        if strat == "ical":
            return self._extract_ical(spec)
        if strat == "json":
            return self._extract_json(spec)
        if strat == "elfsight":
            return self._extract_elfsight(spec)
        if spec.get("render") is False:
            # Server-rendered page behind an anti-bot interstitial that challenges
            # headless Chromium but not a plain HTTP client (108 Contemporary's
            # SiteGround "Checking your browser...", 2026-11-06).
            try:
                r = self.session.get(spec["url"], timeout=20)
                r.raise_for_status()
                html = r.text
            except Exception as e:
                logger.warning("[rendered_sites] fetch failed %s: %s", spec["url"], e)
                return []
        else:
            html = self._render(spec["url"], spec.get("wait_until", "domcontentloaded"),
                                 spec.get("wait_ms", 2000))
        if not html:
            return []
        from bs4 import BeautifulSoup
        if strat == "json_ld":
            soup = BeautifulSoup(html, "html.parser")
            evs = self._extract_json_ld_from_soup(
                soup, spec["name"], int(spec.get("priority", 2)))
            # A room name alone ("Riffs", "Track 5.") is meaningless to a reader;
            # anchor it to the complex when the spec names one.
            parent = spec.get("venue_parent")
            if parent:
                for ev in evs:
                    v = (ev.get("venue") or "").strip().rstrip(".")
                    if v and v != spec["name"] and parent.lower() not in v.lower():
                        ev["venue"] = f"{v} at {parent}"
            if spec.get("metro_only"):
                evs = self._drop_out_of_metro(soup, evs, spec["name"])
            # An item with no url of its own links the page it was read from (round 5: 11 Hard Rock shows and a
            # Guthrie Green Sound Bath shipped with no link, so their share pages offered nothing to check)
            for ev in evs:
                if not (ev.get("url") or "").strip():
                    ev["url"] = spec["url"]
                ev.setdefault("listing_page", spec["url"])
            return evs
        evs = self._extract_dom(html, spec)
        if not evs and self._says_empty(html, spec):
            self.last_read = {"ok": True, "items": 0}
        return evs

    @staticmethod
    def _says_empty(html: str, spec: Dict) -> bool:
        """True when the page itself prints the spec's "nothing scheduled" message
        and shows no event blocks. Both keys are required, so a spec without them
        never reads as empty."""
        sel, text = spec.get("empty_selector"), (spec.get("empty_text") or "").strip().lower()
        if not sel or not text:
            return False
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        if spec.get("container") and soup.select_one(spec["container"]):
            return False  # blocks are there but did not parse: broken, not empty
        return any(text in el.get_text(" ", strip=True).lower() for el in soup.select(sel))

    @staticmethod
    def _drop_out_of_metro(soup, evs: List[Dict], name: str) -> List[Dict]:
        """`metro_only` (optional, json_ld only): drop events whose schema.org
        address names a city outside config.METRO_CITIES. Regional aggregators
        file distant towns under one metro (Songkick's "Tulsa" page carried
        Fort Smith, AR and Pocola shows on 2026-11-06), and the json_ld venue is
        the place name only, so the runner's region filter has no city to read.
        Matched on the event url; an event whose markup names no city is kept."""
        import config
        metro = {c.lower() for c in getattr(config, "METRO_CITIES", [])}
        city_by_url: Dict[str, str] = {}
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or script.get_text() or "")
            except Exception:
                continue
            items = data if isinstance(data, list) else (
                data.get("@graph", [data]) if isinstance(data, dict) else [])
            for it in items:
                if not isinstance(it, dict) or not it.get("url"):
                    continue
                loc = it.get("location")
                if isinstance(loc, list):
                    loc = next((l for l in loc if isinstance(l, dict)), None)
                addr = loc.get("address") if isinstance(loc, dict) else None
                city = addr.get("addressLocality") if isinstance(addr, dict) else None
                if isinstance(city, str) and city.strip():
                    city_by_url[it["url"]] = city.strip()
        kept, dropped = [], []
        for ev in evs:
            city = city_by_url.get(ev.get("url", ""))
            (kept if city is None or city.lower() in metro else dropped).append(ev)
        if dropped:
            logger.info("[rendered_sites] %s: dropped %d out-of-metro events (%s)", name,
                        len(dropped), ", ".join(sorted({city_by_url[e["url"]] for e in dropped})))
        return kept

    def scrape(self) -> List[Dict]:
        specs = _load_specs()
        all_events = []
        try:
            for spec in specs:
                if spec.get("strategy") == "dead" or not spec.get("enabled", True):
                    continue
                try:
                    raw = self._scrape_spec(spec)
                    ev = self._keep_for_production(spec, raw)
                    if len(ev) != len(raw):
                        logger.info("[rendered_sites] %s: %d events (%d parsed, kept LGBTQ matches only)",
                                    spec["name"], len(ev), len(raw))
                    else:
                        logger.info("[rendered_sites] %s: %d events", spec["name"], len(ev))
                    all_events.extend(ev)
                except Exception as e:
                    logger.warning("[rendered_sites] %s crashed: %s", spec.get("name"), e)
        finally:
            self._close_browser()
        return all_events


def scrape() -> List[Dict]:
    return RenderedSitesScraper().safe_scrape()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="run only specs whose name contains this")
    ap.add_argument("--list", action="store_true", help="list specs and exit")
    args = ap.parse_args()
    specs = _load_specs()
    if args.list:
        for s in specs:
            print(f"  [{s.get('strategy','?'):8s}] {s['name']}  <- {s['url']}")
        print(f"({len(specs)} specs)")
        sys.exit(0)
    s = RenderedSitesScraper()
    out = []
    try:
        for spec in specs:
            if args.only and args.only.lower() not in spec["name"].lower():
                continue
            if spec.get("strategy") == "dead" or not spec.get("enabled", True):
                continue
            ev = s._scrape_spec(spec)
            dated = [e for e in ev if len(e.get("date", "")) == 10]
            flag = "" if dated else "  <-- 0 dated"
            kept = s._keep_for_production(spec, ev)
            if len(kept) != len(ev):
                flag += f"  (weekly scrape keeps {len(kept)} LGBTQ matches)"
            print(f"  {spec['name']:42s} {len(ev):3d} events ({len(dated)} dated){flag}", flush=True)
            out.extend(ev)
    finally:
        s._close_browser()
    print(f"\nTOTAL: {len(out)} events")
