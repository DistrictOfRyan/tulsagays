"""Read whatever calendar link someone sends us and give back its events (2026-12-30).

  python scraper/calendar_reader.py URL [--days 120] [--tz America/Chicago] [--json]    what is on it, one line per event
  python scraper/calendar_reader.py --selftest                                              no network

It tries: an .ics feed (Google Calendar links and embeds count), The Events Calendar for WordPress, Squarespace, Wix, a Meetup
group, an Eventbrite organizer, a Facebook page's public events, schema.org events on the page, event data the page carries for
its own scripts, dated cards in the page's own text, and the event pages it links to. A page that draws its calendar with a
script is opened in a hidden browser and read again. A link to ONE event is followed back to the calendar it came from (the
Facebook page that hosts it, the Eventbrite organizer, the site's own calendar), so a person who sends one event once never has
to send the next one.

The link comes from a stranger. So: public web addresses only, 6 MB at most, scripts only ever run inside the hidden browser's
own box (which can't reach this computer or the home network either), and nothing a page says is taken as an instruction. A date
is never guessed: a day without a year counts only when the weekday printed beside it, or the page's own "January 2027", proves
the year.
"""
from __future__ import annotations

import base64
import collections
import datetime as dt
import gzip
import html
import io
import ipaddress
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

MAX = 6_000_000
TZ = "America/Chicago"
AGENTS = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
          "Mozilla/5.0")   # some firewalls drop a full browser name from a non-browser and answer a bare one
Page = collections.namedtuple("Page", "status url text type")
EVENT_TYPES = {"event", "musicevent", "theaterevent", "danceevent", "socialevent", "festival", "comedyevent", "exhibitionevent",
               "visualartsevent", "literaryevent", "foodevent", "educationevent", "sportsevent", "screeningevent",
               "businessevent", "childrensevent", "saleevent", "courseinstance", "hackathon", "broadcastevent"}
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DOW = "mon tue wed thu fri sat sun".split()
WINDOWS_TZ = {"central standard time": "America/Chicago", "central standard time (mexico)": "America/Mexico_City",
              "eastern standard time": "America/New_York", "mountain standard time": "America/Denver",
              "pacific standard time": "America/Los_Angeles", "us mountain standard time": "America/Phoenix"}
TICKETS = r"(?:eventbrite\.[a-z.]+/e/|boletia\.com/eventos?/|simpletix\.com/e/|ticketleap\.com/|humanitix\.com/|dice\.fm/event/|" \
          r"prekindle\.com/event/|tickettailor\.com/events/|universe\.com/events/|etix\.com/ticket/p/|showpass\.com/|" \
          r"ticketmaster\.[a-z.]+/event/|axs\.com/events/|stubwire\.com/event/|passline\.com/|meetup\.com/[^/]+/events/\d+)"
CALENDAR_PATH = re.compile(r"/[^/]*(?:events?|calendar|schedule|shows|whats-on|eventos|calendario|agenda|cartelera|programacion)[^/]*/?$", re.I)
EVENT_PATH = re.compile(r"/(?:events?|eventos?|e|shows?|calendar|calendario|whats-on|agenda|cartelera|performances?|productions?|"
                        r"event-details|event-info|concerts?|conciertos?|programa)/[^/?#][^?#]*", re.I)
CALENDAR_WORDS = re.compile(r"\b(events?|calendar|shows?|schedule|what'?s on|upcoming|eventos?|calendario|agenda|cartelera|programaci[oó]n)\b", re.I)
# Sites that list everybody's events: only an organizer's, venue's or group's own page there is somebody's calendar. Eventbrite's "browse events" page
# was taken for one on 2026-12-30, from the menu above a New Year's Eve party.
PLATFORMS = re.compile(r"(?:^|\.)(?:eventbrite\.[a-z.]+|meetup\.com|ticketleap\.com|humanitix\.com|dice\.fm|simpletix\.com|boletia\.com|lu\.ma|luma\.com|partiful\.com|allevents\.in|bandsintown\.com|"
                       r"songkick\.com|ticketmaster\.[a-z.]+|axs\.com|zeffy\.com|givebutter\.com|universe\.com|posh\.vip|showclix\.com|etix\.com|seetickets\.[a-z.]+|ticketweb\.com|prekindle\.com|superboletos\.com|"
                       r"eventim\.[a-z.]+|feverup\.com|airbnb\.[a-z.]+|viator\.com|getyourguide\.[a-z.]+|tripadvisor\.[a-z.]+|yelp\.[a-z.]+|trumba\.com)$")
NOT_A_GROUP = {"find", "topics", "cities", "apps", "blog", "help", "login", "register", "about", "pro", "lp", "discover", "explore", "events", "event", "create", "pricing", "signin", "search", "home", "e", "d", "b"}
LINK_PAGES = re.compile(r"^(?:www\.)?(linktr\.ee|beacons\.ai|lnk\.bio|bio\.site|campsite\.bio|taplink\.cc|linkin\.bio|solo\.to|allmylinks\.com|msha\.ke)$")


# ------------------------------------------------------------------------------------------------ getting a page, safely
def public(url: str) -> bool:
    """Only an ordinary public web address: never this computer, the home network, another port, or a name with a password in it."""
    try:
        p = urllib.parse.urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.port not in (None, 80, 443):
            return False
        found = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except (OSError, ValueError):
        return False
    return bool(found) and all(ipaddress.ip_address(f[4][0].split("%")[0]).is_global for f in found)


class _Hops(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public(newurl):
            raise urllib.error.HTTPError(newurl, 599, "redirects to an address that isn't public", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, timeout: int = 25) -> Page:
    """One page, never an exception. status 0 = no answer, 598 = not a public address."""
    if not public(url):
        return Page(598, url, "", "")
    last = Page(0, url, "", "")
    for agent in AGENTS:
        req = urllib.request.Request(url, headers={"User-Agent": agent, "Accept": "text/html,application/xhtml+xml,application/json,text/calendar;q=0.9,*/*;q=0.8",
                                                   "Accept-Language": "en-US,en;q=0.9,es;q=0.7", "Accept-Encoding": "gzip",
                                                   "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "none"})
        try:
            with urllib.request.build_opener(_Hops).open(req, timeout=timeout) as r:
                raw = r.read(MAX + 1)[:MAX]
                if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                    raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(MAX)
                kind = r.headers.get("Content-Type") or ""
                m = re.search(r"charset=([\w-]+)", kind, re.I) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:3000], re.I)
                name = m.group(1) if m else "utf-8"
                name = name.decode() if isinstance(name, bytes) else name
                try:
                    text = raw.decode(name)
                except (LookupError, UnicodeDecodeError):
                    text = raw.decode("utf-8", "replace")
                return Page(r.status, r.geturl(), text, kind)
        except urllib.error.HTTPError as ex:
            last = Page(ex.code, url, "", "")
            if ex.code not in (403, 406, 429, 503):
                return last
        except Exception as ex:  # noqa: BLE001
            last = Page(0, url, "", repr(ex)[:90])
    return last


def tidy(url: str) -> str:
    """The address as a person meant it: a scheme, no tracking tail, and a Google Calendar link turned into its feed."""
    u = html.unescape((url or "").strip()).strip("<>()[]\"'.,;")
    u = re.sub(r"^webcal:", "https:", u, flags=re.I)
    if not re.match(r"[a-z][a-z0-9+.-]*:", u, re.I):
        u = "https://" + u.lstrip("/")
    p = urllib.parse.urlsplit(u)
    q = urllib.parse.parse_qs(p.query)
    if (p.hostname or "").endswith("calendar.google.com") and "/ical/" not in p.path:
        who = (q.get("src") or [""])[0]
        if not who and q.get("cid"):
            try:
                who = base64.urlsafe_b64decode(q["cid"][0] + "==").decode("utf-8")
            except Exception:  # noqa: BLE001
                who = q["cid"][0]
        if "@" in who:
            return "https://calendar.google.com/calendar/ical/%s/public/basic.ics" % urllib.parse.quote(who, safe="")
    keep = "&".join(x for x in p.query.split("&") if x and not re.match(r"(utm_\w+|fbclid|gclid|igsh|igshid|mibextid|ref|_rdr|aff|mc_[ce]id)(=|$)", x, re.I))
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or "/", keep, ""))


# ------------------------------------------------------------------------------------------------ small helpers
def clean(s, cap: int = 0) -> str:
    s = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", str(s or ""), flags=re.I)
    s = html.unescape(html.unescape(re.sub(r"<[^>]+>", " ", s)))
    s = re.sub(r"[\s\u00a0\u202f\u200b-\u200f\ufeff]+", " ", s).strip()
    return s if not cap or len(s) <= cap else s[:cap].rsplit(" ", 1)[0].rstrip(",;:") + "..."


# the ticket office talking, not the show: seatengine prints the same nine sentences under every event of a comedy club (2026-12-30)
FINE_PRINT = re.compile(r"\bvalid (?:photo |government )?id\b|\bno refunds?\b|non-?refundable|\ball sales (?:are )?final\b|\b(?:item|drink|beverage)s? minimum\b|\bfirst[- ]come\b|"
                        r"\bseats? (?:are |is )?(?:only |not )*guaranteed\b|\btickets? prices? (?:is|are|may|will)\b|\bpremium seat(?:s|ing)\b.{0,60}\brows?\b|\bshow/doors times?\b|\bwait ?list\b|"
                        r"\bunless (?:stated|noted|specified|otherwise)\b|\bterms (?:and|&) conditions\b|\bprivacy policy\b|\bre-?entry\b|\boutside (?:food|drinks?)\b|\b(?:service|convenience) (?:fee|charge)s?\b|"
                        r"\bgratuity\b|\bcan be food, alcohol\b|\bclick here\b|no reembolsables?|no hay reembolsos?|consumo m[i\u00ed]nimo|cargos? por servicio|identificaci[o\u00f3]n oficial", re.I)
AGE = re.compile(r"\b(18|21)\s*(?:\+|and (?:up|over|older)|y m[a\u00e1]s)|\b(?:mayores|solo) (?:de )?(18|21)\b", re.I)


def no_fine_print(text: str) -> str:
    """The same words without the ticket rules. An age limit they carried is kept, in three words."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\u00a1\u00bf\"'(\u201c])", clean(text))
    keep = [p for p in parts if not FINE_PRINT.search(p) or len(p.split()) <= 7 and AGE.search(p)]
    age = next((m for p in parts if p not in keep for m in [AGE.search(p)] if m), None)
    if age and not any(AGE.search(p) for p in keep):
        keep.append("%s+ with ID." % (age.group(1) or age.group(2)))
    return " ".join(keep).strip()


def says(words: str, t: dt.datetime) -> bool:
    """Does the page print this clock time? '7:00 pm', '7 pm', '7pm' and '19:00' all count."""
    h, m, ap = t.hour % 12 or 12, t.minute, "pm" if t.hour >= 12 else "am"
    forms = [r"%d:%02d\s*%s\.?\s*m" % (h, m, ap[0]), r"\b%d:%02d\b" % (t.hour, m)] + ([] if m else [r"\b%d\s*%s\.?\s*m" % (h, ap[0])])
    return any(re.search(f, words, re.I) for f in forms)


def when(v, tz: ZoneInfo, words: str = ""):
    """(local clock time, all day) from an ISO text or a time stamp; None when it is not a full date."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = v / 1000 if v > 1e11 else v
        if not 1e9 < s < 4e9:
            return None
        return dt.datetime.fromtimestamp(s, tz).replace(tzinfo=None), False
    m = re.match(r"\s*(\d{4})-(\d\d?)-(\d\d?)(?:[T ]+(\d\d?):(\d\d)(?::\d\d(?:[.,]\d+)?)?\s*(Z|[+-]\d\d:?\d\d)?)?", str(v or ""))
    if not m:
        return None
    try:
        t = dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4) or 0), int(m.group(5) or 0))
    except ValueError:
        return None
    if not m.group(4):
        return t, True
    off = m.group(6)
    if off:
        n = 0 if off == "Z" else int(off[1:3]) * 60 + int(off[-2:])
        n = -n if off[0] == "-" else n
        here = (t - dt.timedelta(minutes=n)).replace(tzinfo=dt.timezone.utc).astimezone(tz).replace(tzinfo=None)
        # a site whose clock was never set prints "7:00 pm" and writes 19:00+00:00 in its data: believe what it prints
        if n == 0 and here != t and words and says(words, t) and not says(words, here):
            here = t
        t = here
    return t, False


def ev(title, start, all_day=False, end=None, venue="", address="", city="", url="", about="", price="", image="", series=False):
    return {"title": clean(title, 160), "start": start, "all_day": bool(all_day), "end": end, "venue": clean(venue, 120), "address": clean(address, 160),
            "city": clean(city, 60), "url": url or "", "about": clean(about, 900), "price": clean(price, 60), "image": image or "", "series": bool(series)}


def blocks(text: str):
    """Every piece of JSON a page carries: schema.org blocks first, then the data its own scripts use."""
    ld, own = [], []
    for m in re.finditer(r"<script([^>]*)>([\s\S]*?)</script>", text, re.I):
        head, body = m.group(1), m.group(2).strip()
        into = ld if "ld+json" in head.lower() else own if re.search(r"application/json|__NEXT_DATA__", head, re.I) else None
        if into is None:
            j = re.search(r"window\.(?:__SERVER_DATA__|__INITIAL_STATE__|__PRELOADED_STATE__|__NUXT__)\s*=\s*(\{)", body)
            if not j:
                continue
            into, body = own, body[j.start(1):]
        for s in (body, re.sub(r"[\x00-\x1f]+", " ", body), html.unescape(body)):
            try:
                into.append(json.JSONDecoder().raw_decode(s.lstrip("\ufeff \n\t"))[0])
                break
            except ValueError:
                continue
    return ld, own


def walk(o, found, test, depth=0):
    if depth > 40:
        return found
    if isinstance(o, dict):
        if test(o):
            found.append(o)
        for v in o.values():
            walk(v, found, test, depth + 1)
    elif isinstance(o, list):
        for v in o:
            walk(v, found, test, depth + 1)
    return found


def links(text: str, base: str):
    out = []
    for m in re.finditer(r"<a\b[^>]*?href=[\"']([^\"'#][^\"']*)[\"'][^>]*>([\s\S]{0,400}?)</a>", text, re.I):
        u = urllib.parse.urljoin(base, html.unescape(m.group(1).strip()))
        if u.startswith("http"):
            out.append((u.split("#")[0], clean(m.group(2), 80)))
    return list(dict.fromkeys(out))


def host(u: str) -> str:
    return re.sub(r"^www\.", "", (urllib.parse.urlsplit(u).hostname or "").lower())


# ------------------------------------------------------------------------------------------------ .ics feeds
def _ics_prop(line):
    m = re.match(r"([A-Za-z0-9-]+)((?:;[^=:;]+=(?:\"[^\"]*\"|[^:;]*))*):(.*)$", line, re.S)
    if not m:
        return None
    pars = {k.upper(): v.strip('"') for k, v in re.findall(r";([^=:;]+)=(\"[^\"]*\"|[^:;]*)", m.group(2))}
    return m.group(1).upper(), pars, m.group(3).strip()


def _ics_when(pars, v, tz):
    m = re.match(r"(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)?(Z)?)?", v)
    if not m:
        return None
    try:
        t = dt.datetime(*(int(x) for x in m.group(1, 2, 3)), int(m.group(4) or 0), int(m.group(5) or 0))
    except ValueError:
        return None
    if not m.group(4):
        return t, True
    zone = dt.timezone.utc if m.group(7) else None
    if not zone and pars.get("TZID"):
        name = pars["TZID"].strip("/").split("/freeassociation.sourceforge.net/")[-1]
        try:
            zone = ZoneInfo(WINDOWS_TZ.get(name.lower(), name))
        except Exception:  # noqa: BLE001
            zone = None
    return (t.replace(tzinfo=zone).astimezone(tz).replace(tzinfo=None) if zone else t), False


def _ics_text(v):
    return v.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def from_ics(text, base, tz, lo, hi):
    text = re.sub(r"\r?\n[ \t]", "", text)
    rows, moved = [], set()
    for b in re.findall(r"BEGIN:VEVENT([\s\S]*?)END:VEVENT", text):
        b = re.sub(r"BEGIN:VALARM[\s\S]*?END:VALARM", "", b)
        f = collections.defaultdict(list)
        for line in b.strip().splitlines():
            p = _ics_prop(line)
            if p:
                f[p[0]].append(p[1:])
        if not f.get("DTSTART") or not f.get("SUMMARY"):
            continue
        uid = f["UID"][0][1] if f.get("UID") else ""
        if f.get("RECURRENCE-ID"):          # one changed night of a series: the series must not print it too
            w = _ics_when(*f["RECURRENCE-ID"][0], tz)
            if w:
                moved.add((uid, w[0]))
        if f.get("STATUS") and f["STATUS"][0][1].upper() == "CANCELLED":
            continue
        rows.append((uid, f))
    out = []
    for uid, f in rows:
        w = _ics_when(*f["DTSTART"][0], tz)
        if not w:
            continue
        start, all_day = w
        end = _ics_when(*f["DTEND"][0], tz) if f.get("DTEND") else None
        dur = end[0] - start if end else None
        starts, series = [start], False
        if f.get("RRULE") and not f.get("RECURRENCE-ID"):
            series = True
            rule = f["RRULE"][0][1]
            m = re.search(r"UNTIL=(\d{8}(?:T\d{6}Z?)?)", rule)
            if m:
                u = _ics_when({}, m.group(1), tz)
                rule = rule.replace(m.group(0), "UNTIL=" + (u[0] if "T" in m.group(1) else u[0] + dt.timedelta(hours=23, minutes=59)).strftime("%Y%m%dT%H%M%S"))
            skip = {x[0] for p, v in f.get("EXDATE", []) for x in (_ics_when(p, y, tz) for y in v.split(",")) if x}
            try:
                from dateutil.rrule import rrulestr
                got = rrulestr(rule, dtstart=start).between(dt.datetime.combine(lo, dt.time()) - dt.timedelta(days=1), dt.datetime.combine(hi, dt.time(23, 59)), inc=True)
                starts = [s for s in got[:400] if s not in skip and (uid, s) not in moved]
            except Exception:  # noqa: BLE001
                starts = [start]
        elif (uid, start) in moved and not f.get("RECURRENCE-ID"):
            continue
        place = clean(_ics_text(f["LOCATION"][0][1])) if f.get("LOCATION") else ""
        venue, _, rest = place.partition(",")
        about = _ics_text(f["DESCRIPTION"][0][1]) if f.get("DESCRIPTION") else ""
        link = f["URL"][0][1] if f.get("URL") else ""
        if not link:
            m = re.search(r"https?://[^\s<>\"']+", about)
            link = m.group(0).rstrip(".,)") if m else base
        if all_day and dur:                # a feed writes the morning after as an all-day event's end
            dur = max(dur - dt.timedelta(days=1), dt.timedelta(0))
        for s in starts:
            out.append(ev(_ics_text(f["SUMMARY"][0][1]), s, all_day, s + dur if dur else None, venue, rest, "", link, about, series=series))
    return out


# ------------------------------------------------------------------------------------------------ calendars sites are built with
def from_tribe(origin, tz, lo, hi, get):
    """The Events Calendar for WordPress answers with every event on the site, in the local time it prints."""
    out, page = [], 1
    while page <= 6:
        r = get("%s/wp-json/tribe/events/v1/events?per_page=50&page=%d&start_date=%s&end_date=%s" % (origin, page, lo, hi))
        if r.status != 200 or '"events"' not in r.text[:400000]:
            break
        try:
            d = json.loads(r.text)
        except ValueError:
            break
        for e in d.get("events") or []:
            w = when(e.get("start_date"), tz)
            if not w:
                continue
            v = e.get("venue") or {}
            v = v[0] if isinstance(v, list) and v else v if isinstance(v, dict) else {}
            end = when(e.get("end_date"), tz)
            pic = e.get("image") if isinstance(e.get("image"), dict) else {}
            out.append(ev(e.get("title"), w[0], e.get("all_day") or w[1], end[0] if end else None, v.get("venue"), v.get("address"), v.get("city"),
                          e.get("url"), e.get("excerpt") or e.get("description"), e.get("cost"), pic.get("url")))
        if page >= int(d.get("total_pages") or 1):
            break
        page += 1
    return out


def from_squarespace(url, tz, lo, hi, get):
    r = get(url + ("&" if "?" in url else "?") + "format=json")
    if r.status != 200 or not r.text.lstrip().startswith("{"):
        return []
    try:
        d = json.loads(r.text)
    except ValueError:
        return []
    try:
        zone = ZoneInfo((d.get("website") or {}).get("timeZone") or str(tz))
    except Exception:  # noqa: BLE001
        zone = tz
    out = []
    for e in (d.get("upcoming") or []) + (d.get("items") or []) + ([d["item"]] if isinstance(d.get("item"), dict) else []):
        w = when(e.get("startDate"), zone) if e.get("startDate") else None
        if not w:
            continue
        end, p = when(e.get("endDate"), zone), e.get("location") or {}
        out.append(ev(e.get("title"), w[0], False, end[0] if end else None, p.get("addressTitle"), " ".join(x for x in (p.get("addressLine1"), p.get("addressLine2")) if x), "",
                      urllib.parse.urljoin(url, e.get("fullUrl") or ""), e.get("excerpt") or e.get("body"), "", e.get("assetUrl")))
    return out


def from_wix(own, base, tz):
    out = []
    for e in walk(own, [], lambda o: isinstance(o.get("scheduling"), dict) and o.get("title") and isinstance(o["scheduling"].get("config"), dict)):
        c = e["scheduling"]["config"]
        try:
            zone = ZoneInfo(c.get("timeZoneId") or str(tz))
        except Exception:  # noqa: BLE001
            zone = tz
        w = when(c.get("startDate"), zone)
        if not w or c.get("scheduleTbd") or str(e.get("status")) in ("3", "CANCELED", "CANCELLED"):
            continue
        end, p = when(c.get("endDate"), zone), e.get("location") or {}
        addr = p.get("address")
        out.append(ev(e["title"], w[0], False, end[0] if end else None, p.get("name"), addr if isinstance(addr, str) else (addr or {}).get("formatted"), "",
                      urllib.parse.urljoin(base, "/event-details/" + e["slug"]) if e.get("slug") else base, e.get("description"),
                      series=bool((c.get("recurrences") or {}).get("categoryId"))))
    return out


def wix_dates(rows, get, hi):
    """The other dates of a repeating Wix show. Its list carries only the next one; its own page links to a few more, and each
    address ends in the day and hour ("...-2027-01-29-20-00"). On 2026-12-30 a bar's list had 8 shows and 20-odd more dates."""
    out = []
    for e in rows[:40]:
        m = re.search(r"/event-details/(.+?)-(\d{4}-\d\d-\d\d-\d\d-\d\d)$", e["url"])
        if not (e["series"] and m):
            continue
        have, u, long = {m.group(2)}, e["url"], (e["end"] - e["start"]) if e["end"] else None
        for _ in range(5):
            q = get(u)
            new = sorted(set(re.findall(re.escape(m.group(1)) + r"-(\d{4}-\d\d-\d\d-\d\d-\d\d)\b", q.text)) - have) if q.status == 200 else []
            for s in new:
                try:
                    d = dt.datetime.strptime(s, "%Y-%m-%d-%H-%M")
                except ValueError:
                    continue
                u = e["url"].replace(m.group(2), s)
                out.append(dict(e, start=d, end=d + long if long else None, url=u))
            have |= set(new)
            if not new or new[-1][:10] > hi.isoformat():
                break
    return out


# ------------------------------------------------------------------------------------------------ Facebook, no login
def fb_when(s, today):
    """'Sat, Jan 2, 2027 at 4:00 AM CST'. Facebook leaves the year out of this year's dates, past ones too, so the weekday it
    prints decides the year."""
    s = clean(s)
    t = re.search(r"at (\d{1,2}):(\d\d) ([AP])M", s)
    clock = dt.time(int(t.group(1)) % 12 + (12 if t.group(3) == "P" else 0), int(t.group(2))) if t else None
    dated = re.findall(r"(?:\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*, )?\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (\d{1,2})(?:, (\d{4}))?", s)
    if not dated:
        d = today if re.match(r"happening now|today", s, re.I) else today + dt.timedelta(days=1) if re.match(r"tomorrow", s, re.I) else None
        w = None if d else re.match(r"(?:this |next )?(mon|tue|wed|thu|fri|sat|sun)", s, re.I)
        if w:
            d = today + dt.timedelta(days=(DOW.index(w.group(1).lower()) - today.weekday()) % 7)
        return (d, clock) if d else None
    wd, mo, dd, yy = dated[0]
    for y in [int(yy)] if yy else [today.year, today.year + 1, today.year - 1]:
        try:
            d = dt.date(y, MONTHS[mo.lower()], int(dd))
        except ValueError:
            continue
        if not wd or DOW[d.weekday()] == wd.lower():
            return d, clock
    return None


def from_facebook(text, today):
    out, seen = [], set()
    for m in re.finditer(r'\{"__typename":"Event"', text):
        try:
            o, _ = json.JSONDecoder().raw_decode(text[m.start():])
        except ValueError:
            continue
        w = fb_when(o.get("day_time_sentence"), today) if o.get("name") and not o.get("is_canceled") else None
        if not w or w[0] < today:
            continue
        key = (clean(o["name"]).lower(), w)
        if key in seen:      # a weekly event is listed once as itself and once as its next date
            continue
        seen.add(key)
        p = o.get("event_place") or {}
        city = ((p.get("location") or {}).get("reverse_geocode") or {}).get("city", "")
        start = dt.datetime.combine(w[0], w[1] or dt.time())
        out.append(ev(o["name"], start, w[1] is None, None, p.get("contextual_name"), "", city, (o.get("url") or "").split("?")[0]))
    return out


def fb_page(u):
    """A Facebook address -> its public events list, or None. The bare name is what counts, whatever tab was copied."""
    p = urllib.parse.urlsplit(u)
    q = urllib.parse.parse_qs(p.query)
    if q.get("id") and "profile.php" in p.path:
        return "https://www.facebook.com/profile.php?id=%s&sk=events" % q["id"][0]
    bits = [b for b in p.path.split("/") if b]
    if bits[:1] == ["pages"] and len(bits) >= 3 or bits[:1] == ["people"] and len(bits) >= 3:
        return "https://www.facebook.com/profile.php?id=%s&sk=events" % bits[2] if bits[2].isdigit() else None
    if not bits or bits[0].lower() in ("events", "groups", "share", "sharer", "watch", "reel", "photo", "photo.php", "story.php", "permalink.php", "login", "marketplace", "profile.php", "hashtag", "p"):
        return None
    return "https://www.facebook.com/%s/events" % bits[0]


# ------------------------------------------------------------------------------------------------ what a page says about its events
def _place(loc):
    loc = loc[0] if isinstance(loc, list) and loc else loc
    if isinstance(loc, str):
        return loc, "", ""
    if not isinstance(loc, dict) or loc.get("@type") == "VirtualLocation":
        return "", "", ""
    a = loc.get("address")
    a = a[0] if isinstance(a, list) and a else a
    if isinstance(a, dict):
        return loc.get("name") or "", a.get("streetAddress") or "", a.get("addressLocality") or ""
    return loc.get("name") or "", a or "", ""


def _price(offers):
    lows, highs, cur = [], [], ""
    for o in offers if isinstance(offers, list) else [offers]:
        if not isinstance(o, dict):
            continue
        cur = cur or o.get("priceCurrency") or ""
        for k, into in (("lowPrice", lows), ("price", lows), ("highPrice", highs), ("price", highs)):
            try:
                n = float(str(o.get(k)).replace(",", ""))
                if n > 0:            # a bare 0 is what templates print when nobody filled the price in
                    into.append(n)
            except (TypeError, ValueError):
                pass
    if not lows:
        return ""
    a, b = min(lows), max(highs or lows)
    return ("%s %g" % (cur, a) if a == b else "%s %g to %g" % (cur, a, b)).strip()


def from_schema(ld, base, tz, words):
    def is_event(o):
        t = o.get("@type")
        return any(str(x).rsplit("/", 1)[-1].lower() in EVENT_TYPES for x in (t if isinstance(t, list) else [t])) and (o.get("name") or o.get("headline")) and o.get("startDate")
    out = []
    for o in walk(ld, [], is_event):
        if re.search(r"cancel|postpon", str(o.get("eventStatus") or ""), re.I):
            continue
        w = when(o["startDate"][0] if isinstance(o["startDate"], list) else o["startDate"], tz, words)
        if not w:
            continue
        end = when(o.get("endDate"), tz, words)
        venue, street, city = _place(o.get("location"))
        pic = o.get("image")
        pic = pic[0] if isinstance(pic, list) and pic else pic
        out.append(ev(o.get("name") or o.get("headline"), w[0], w[1], end[0] if end else None, venue, street, city,
                      urllib.parse.urljoin(base, o["url"]) if isinstance(o.get("url"), str) else base, o.get("description"), _price(o.get("offers")),
                      pic.get("url") if isinstance(pic, dict) else pic if isinstance(pic, str) else ""))
    return out


def from_microdata(text, base, tz, words):
    if "schema.org" not in text or "itemprop" not in text:
        return []
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []
    out = []
    for b in BeautifulSoup(text, "html.parser").select("[itemscope][itemtype*='schema.org/']"):
        if b["itemtype"].rsplit("/", 1)[-1].lower() not in EVENT_TYPES:
            continue
        def val(k):
            x = b.select_one("[itemprop~='%s']" % k)
            return "" if x is None else x.get("content") or x.get("datetime") or x.get("href") or x.get_text(" ", strip=True)
        w = when(val("startDate"), tz, words)
        if w and val("name"):
            out.append(ev(val("name"), w[0], w[1], None, val("location"), val("streetAddress"), val("addressLocality"), urllib.parse.urljoin(base, val("url") or ""), val("description")))
    return out


NAME_KEYS = ("title", "name", "eventName", "event_name", "summary")
START_KEYS = ("startDate", "start_date", "startsAt", "starts_at", "start_time", "startTime", "start", "dateTime", "eventDate", "event_date", "start_datetime", "startDateTime", "date")


def from_data(own, base, tz, words):
    """Event data a page carries for its own scripts. It has to look like an event: a name and a full start date side by side."""
    def test(o):
        return any(isinstance(o.get(k), str) and len(o[k].strip()) > 2 for k in NAME_KEYS) and any(o.get(k) for k in START_KEYS)
    out = []
    for o in walk(own, [], test):
        s = next((o[k] for k in START_KEYS if o.get(k)), None)
        if isinstance(s, dict):
            s = s.get("local") or s.get("dateTime") or s.get("utc") or s.get("date")
        w = when(s, tz, words)
        # a post or a product has a name and a date too: ask for a clock time, or a word only events use
        if not w or w[1] and not re.search(r'"(venue|endDate|end_date|doors?|ticket\w*|eventId|event_id|isEvent)"', json.dumps(o)[:4000], re.I):
            continue
        v = o.get("venue") or o.get("location") or {}
        v = v if isinstance(v, dict) else {"name": str(v)}
        name = next(o[k] for k in NAME_KEYS if isinstance(o.get(k), str) and len(o[k].strip()) > 2)
        link = next((o[k] for k in ("url", "eventUrl", "event_url", "link", "permalink", "href") if isinstance(o.get(k), str) and o[k]), "")
        city = v.get("city") if isinstance(v.get("city"), str) else ""
        out.append(ev(name, w[0], w[1], None, v.get("name") if isinstance(v.get("name"), str) else "", v.get("address") if isinstance(v.get("address"), str) else "", city,
                      urllib.parse.urljoin(base, link), o.get("description") if isinstance(o.get("description"), str) else ""))
    return out


# ------------------------------------------------------------------------------------------------ dated cards in the page's own text
_MO = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|" \
      r"enero|ene|febrero|marzo|abril|abr|mayo|junio|julio|agosto|ago|sep?tiembre|octubre|noviembre|diciembre|dic)"
_WD = r"(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun|lun(?:es)?|martes|mi[e\u00e9](?:rcoles)?|jue(?:ves)?|vie(?:rnes)?|s[a\u00e1]b(?:ados?)?|dom(?:ingos?)?)(?:days?)?\.?"
DATE1 = re.compile(r"(?:\b" + _WD + r",?\s+)?\b" + _MO + r"\b\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!:)(?:\s*,?\s*(20\d\d))?(?!\d)", re.I)
DATE2 = re.compile(r"(?:\b" + _WD + r",?\s+)?\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:de\s+)?" + _MO + r"\b\.?(?:\s*(?:,|del?)?\s*(20\d\d))?(?!\d)", re.I)
DATE3 = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
TAIL = re.compile(r"\s*(?:-|\u2013|\u2014|&|to|thru|through|and|al?|y)\s*(?:" + _MO + r"\b\.?\s+)?\d{1,2}(?:st|nd|rd|th)?,?\s+(?:de\s+)?(20\d\d)\b", re.I)      # "January 8-24, 2027" states the year too
MONTH_YEAR = re.compile(r"\b" + _MO + r"\b\.?,?\s+(?:de\s+)?(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?(20\d\d)\b", re.I)
_ES = {"ene": 1, "abr": 4, "ago": 8, "dic": 12}
_DOW = {"mo": 0, "tu": 1, "we": 2, "th": 3, "fr": 4, "sa": 5, "su": 6, "lu": 0, "ma": 1, "mi": 2, "ju": 3, "vi": 4, "s\u00e1": 5, "do": 6}
CLOCKS = re.compile(r"(?<![\d:/.$])(\d{1,2})(?::(\d\d))?\s*(?:([ap])\.?\s?m\b\.?)?\s*(?:-|\u2013|\u2014|to|a|until|till)\s*(\d{1,2})(?::(\d\d))?\s*([ap])\.?\s?m\b"
                    r"|(?<![\d:/.$])(\d{1,2})(?::(\d\d))?\s*([ap])\.?\s?m\b|(?<![\d:/.$])([01]?\d|2[0-3]):([0-5]\d)(?!:?\d)", re.I)
LABELS = re.compile(r"^\W*(?:(?:view|see|more|all|buy|get|book|our|the|full|add|to|your|this|next|past|upcoming|latest|featured|special|weekly|monthly|event|events|calendar|calendars|"
                    r"details?|info|information|tickets?|here|now|rsvp|register|registration|learn|read|schedule|shows?|google|ical|ics|outlook|export|share|save|date|dates|"
                    r"home|menu|contact|about|news|on|for|and|sale|sold|out|free|ver|m[a\u00e1]s|todos?|los|eventos?|pr[o\u00f3]ximos?|calendario|boletos?|comprar|detalles|inicio|agenda|cartelera|"
                    r"facebook|instagram|twitter|website|link|open|close|search|filter|list|month|week|day|today|hoy|mes|semana|d[i\u00ed]a|"
                    r"from|to|at|by|in|of|with|and|desde|hasta|el|la|las|de|del|al|en|por|con|exhibit|exhibition|exhibits|opens?|opening|closes|closing|starts?|begins?|time|times|where|when|"
                    r"venue|location|cost|price|prices|admission|age|ages|www|pm|am|horario|horarios|lugar|precio|entrada|cover|coming|soon|continue|reading|read|hosted|included|tag|tags)\W*)+$", re.I)
NOT_A_TITLE = re.compile(r"^\W*(?:from|desde|starting at|only|just)?\W*(?:us|mx|mxn|usd|ca)?\s*\$\s*\d|\$\s*\d[\d,.]*\s*(?:mxn|usd|cad|pesos)?\W*$|^\W*[\d,.]+\s*(?:mxn|usd|pesos)\b|"
                         r"^\W*(?:https?:|www\.)|^\S+\.(?:com|org|net|mx)\S*$|^\S+@\S+$|cookie|privacy policy|all rights reserved|office (?:is|will be)|skip to|"
                         r"^\W*(?:address|phone|tel|email|hours|doors|age limit|general admission)\b", re.I)
NOT_A_DATE = re.compile(r"sale ends?|ends? (?:on|at)|early.bird|deadline|apply by|register by|rsvp by|order by|posted|published|updated|expires|copyright|\u00a9|last day to|"
                        r"on sale|closed|observance|vence|publicado|cerrado", re.I)


def _month(w):
    w = w.lower()
    return _ES.get(w[:3]) or MONTHS.get(w[:3])


def dates_in(words, today, years=()):
    """[(where, end, day)] for every date the text states AND proves: a year beside it, or the weekday printed with it, or a
    'January 2027' somewhere on the page."""
    hits = []
    for m in DATE1.finditer(words):
        hits.append((m.start(), m.end(), m.group(1), _month(m.group(2)), int(m.group(3)), m.group(4)))
    for m in DATE2.finditer(words):
        hits.append((m.start(), m.end(), m.group(1), _month(m.group(3)), int(m.group(2)), m.group(4)))
    for m in DATE3.finditer(words):
        hits.append((m.start(), m.end(), None, int(m.group(2)), int(m.group(3)), m.group(1)))
    out, taken = [], -1
    for a, b, wd, mo, dd, yy in sorted(hits, key=lambda h: (h[0], -(h[1] - h[0]))):
        if a < taken or not mo:
            continue
        run = None if yy else TAIL.match(words[b:b + 40])
        if run:                                     # a run says its year once, at the end; "December 28 - January 3, 2027" starts the year before
            yy = int(run.group(2)) - (1 if run.group(1) and _month(run.group(1)) < mo else 0)
        known = {y for m2, y in years if m2 == mo}
        d = None
        for y in [int(yy)] if yy else [today.year, today.year + 1, today.year - 1]:
            try:
                x = dt.date(y, mo, dd)
            except ValueError:
                continue
            if yy or wd and x.weekday() == _DOW.get(wd.lower()[:2]) or not wd and known == {y}:
                d = x
                break
        taken = b
        if d:
            out.append((a, b, d))
    return out


def clock(words, doors=False):
    """The start time a stretch of text states; a show time beats a doors time. None when there isn't one. With doors=True the
    answer is (time, whether it is only the time the doors open)."""
    found = []
    ampm = re.search(r"\d\s*[ap]\.?\s?m\b", words, re.I)
    for m in CLOCKS.finditer(words):
        g = m.groups()
        if g[0] is not None:
            h, mi, end = int(g[0]), int(g[1] or 0), int(g[3]) % 12 + (12 if g[5].lower() == "p" else 0)
            if not 1 <= h <= 12 or not 1 <= int(g[3]) <= 12:
                continue
            ap = (g[2] or g[5]).lower()
            h = h % 12 + (12 if ap == "p" else 0)
            if not g[2] and h * 60 + mi >= end * 60 + int(g[4] or 0):      # "10 - 2 PM" starts in the morning
                h = (h + 12) % 24
        elif g[6] is not None:
            if not 1 <= int(g[6]) <= 12:
                continue
            h, mi = int(g[6]) % 12 + (12 if g[8].lower() == "p" else 0), int(g[7] or 0)
        elif ampm:
            continue
        else:
            h, mi = int(g[9]), int(g[10])
        door = re.search(r"\b(doors?|puertas)\b\W*(?:open|abren)?\W*(?:at)?\W*$", words[max(0, m.start() - 22):m.start()], re.I) or \
            re.match(r"\s*(?:doors?|puertas)\b(?!\W*(?:open|abren)?\W*(?:at)?\W*\d)", words[m.end():], re.I)
        found.append((bool(door), dt.time(h, mi)))
    show = next((t for door, t in found if not door), None)
    if doors:
        return (show, False) if show else (found[0][1], True) if found else (None, False)
    return show or (found[0][1] if found else None)


_EDGE = " \t\n-\u2013\u2014|@,:;.\u00b7\u2022"


def trim(t):
    """A title without the date and hour printed around it. A date in the middle ends the title ("Drag Bingo, January 8, 8pm at the
    Eagle"); an hour in the middle stays ("Nightly at 10pm and midnight at La Noche")."""
    t = re.sub(r"\s+", " ", t).strip(_EDGE)
    for _ in range(6):
        was = t
        for rx in (DATE1, DATE2, DATE3, CLOCKS):
            hits = list(rx.finditer(t))
            if hits and not t[:hits[0].start()].strip(_EDGE + "()"):
                t = t[hits[0].end():].lstrip(_EDGE + ")")
                hits = list(rx.finditer(t))
            if hits and not t[hits[-1].end():].strip(_EDGE + "()"):
                t = re.sub(r"\W*\b(?:at|from|on|a las|desde|el)?$", "", t[:hits[-1].start()].rstrip(_EDGE + "("), flags=re.I)
        t = t.strip(_EDGE)
        if t == was:
            break
    for rx in (DATE1, DATE2, DATE3):
        m = rx.search(t)
        if m:
            head, tail = t[:m.start()].strip(_EDGE + "("), t[m.end():].strip(_EDGE + ")")
            t = head if len(re.findall(r"[^\W\d_]", head)) >= 3 and not LABELS.match(head) else trim(tail)
    return t


def from_cards(text, base, today, one=False):
    """Events a page simply writes out: each card, row or paragraph that carries one date. `one` = this is one event's own page."""
    try:
        from bs4 import BeautifulSoup, NavigableString
    except ImportError:
        return []
    if not re.search(_MO, text, re.I):
        return []
    soup = BeautifulSoup(re.sub(r"<(script|style|noscript|template|svg|select)\b[\s\S]*?</\1>", " ", text, flags=re.I), "html.parser")
    for t in soup(["nav", "footer"]):
        t.decompose()
    body = soup.body or soup
    words = clean(body.get_text(" "))
    years = {(_month(m.group(1)), int(m.group(2))) for m in MONTH_YEAR.finditer(words)}

    def say(el):
        return re.sub(r"\s+", " ", el.get_text(" ").replace("\u00a0", " ").replace("\u202f", " ")).strip()
    spots, seen = [], set()
    for node in body.find_all(string=re.compile(r"(?i)\b(?:" + _MO[1:-1] + r")|\b20\d\d-\d\d-\d\d")):
        el = node.parent
        for _ in range(4):
            if el is None or el is body or len(el.get_text(" ")) > 700:
                el = None
                break
            if dates_in(say(el), today, years):
                break
            el = el.parent
        if el is not None and id(el) not in seen and dates_in(say(el), today, years):
            seen.add(id(el))
            spots.append(el)
    spots = [e for e in spots if not any(id(x) in seen for x in e.find_all(True))]       # the smallest piece that holds the date
    if len(spots) > 600:
        spots = spots[:600]
    count = collections.Counter()
    for e in spots:
        x = e
        while x is not None:
            count[id(x)] += 1
            x = x.parent

    def label(t):
        t = trim(t)
        return "" if len(t) < 3 or LABELS.match(t) or NOT_A_TITLE.search(t) or re.fullmatch(r"(?:" + _WD + r"|" + _MO + r"|\W|\d)+", t, re.I) else t

    def heading(card):
        heads = [(h.name, label(say(h)), h) for h in card.find_all(re.compile(r"^h[1-6]$"))]
        heads = sorted((h for h in heads if h[1] and len(h[1]) <= 160), key=lambda h: h[0])
        if heads:
            return heads[0][1], heads[0][2]
        for x in card.select("[class*=title i],[class*=event-name i],[class*=headline i],[itemprop=name]"):
            t = label(say(x))
            if t and len(t) <= 160:
                return t, x
        return "", None

    def words_of(card):
        for x in card.find_all("a") + card.find_all(["strong", "b"]):
            t = label(say(x))
            if t and len(t) <= 160 and len(t.split()) >= 2:
                return t, x
        return "", None

    def title_of(card, inner=None):
        """From the date outward to the edge of its own card: the first heading met; failing that, the first link or bold words."""
        chain, x = [], inner if inner is not None else card
        while x is not None:
            chain.append(x)
            if x is card:
                break
            x = x.parent
        for find in (heading, words_of):
            for x in chain:
                t, where = find(x)
                if t:
                    return t, where
        return "", None
    out = []
    for e in spots:
        card = e
        while card.parent is not None and card.parent is not body.parent and count[id(card.parent)] == count[id(e)]:
            card = card.parent
        whole = say(card)
        lone = len(whole) > 1400                       # the only date on the page: believe it only on an event's own page
        if lone and not one:
            # climb only as far as the nearest heading
            card = e
            while card is not None and card is not body and not title_of(card)[0] and len(say(card)) < 1400:
                card = card.parent
            if card is None or card is body or len(say(card)) >= 1400:
                continue
            whole = say(card)
        near = say(e)
        ds = dates_in(near, today, years)
        spot = whole.find(near[:60])
        around = whole[max(0, spot - 50):spot + len(near) + 50] if spot >= 0 else near
        if not ds or NOT_A_DATE.search(near) or NOT_A_DATE.search(around) and not clock(near):
            continue
        name, where = title_of(card, e)
        if not name and len(near.split()) <= 40:       # "January 8, 2027 - Drag Bingo at the Eagle, 8pm" in one line
            name = label(near)[:160]
        if not name:
            continue
        a, b, d = ds[0]
        span = re.match(r"[^A-Za-z\d]*(?:@|at|a las)?\s*(?:\d{1,2}(?::\d\d)?\s*(?:[ap]\.?m\.?)?)?\s*(?:-|\u2013|\u2014|to|through|thru|al)\s*$", near[b:ds[1][0]], re.I) if len(ds) == 2 else None
        rest = whole[spot + b:] if spot >= 0 else near[b:]
        t, doors = None, False
        for part in (near[b:], near, rest[:260], whole if len(whole) < 700 else ""):
            t, doors = clock(part, True)
            if t:
                break
        link = where if where is not None and where.name == "a" else where.find_parent("a") or where.find("a") if where is not None else None
        link = link or next((x for x in [card] + card.find_all("a") if x.name == "a" and x.get("href") and not re.search(r"^(mailto|tel|javascript|#)|calendar\.google|google\.com/calendar|format=ical|\.ics", x["href"], re.I)), None)
        spot2 = card.select_one("[class*=venue i],[class*=location i],[class*=place i],[class*=lugar i]")
        paras = sorted((say(x) for x in card.find_all("p")), key=len)
        pic = card.find("img")
        for k, (_, _, day) in enumerate([ds[0]] if span else ds):
            out.append(ev(name, dt.datetime.combine(day, t or dt.time()), t is None, dt.datetime.combine(ds[1][2], dt.time()) if span and ds[1][2] > day else None,
                          say(spot2) if spot2 is not None and len(say(spot2)) < 120 else "", "", "", urllib.parse.urljoin(base, link["href"]) if link is not None and link.get("href") else base,
                          paras[-1] if paras and len(paras[-1]) > 30 else "", "", urllib.parse.urljoin(base, pic.get("src") or "") if pic is not None and pic.get("src") else ""))
            if doors:
                out[-1]["doors"] = True
    return out


# ------------------------------------------------------------------------------------------------ a calendar drawn by a script
def render(url, tz=TZ, timeout=25):
    """The page after its scripts ran, in a hidden browser set to the city's clock, plus the event data those scripts fetched.
    The browser may only reach public addresses. Returns a Page whose text holds every frame, then each answer as a JSON block."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return Page(0, url, "", "no hidden browser on this machine")
    if not public(url):
        return Page(598, url, "", "")
    ok, extra = {}, []

    def gate(route):
        r = route.request
        h = urllib.parse.urlsplit(r.url)
        key = (h.scheme, h.netloc)
        if h.scheme in ("data", "blob"):
            return route.continue_()
        if key not in ok:
            ok[key] = public(r.url)
        return route.continue_() if ok[key] and r.resource_type not in ("image", "media", "font") else route.abort()

    def keep(resp):
        try:
            if "json" in (resp.headers.get("content-type") or "") and len(extra) < 40:
                t = resp.text()
                if len(t) < 2_000_000 and re.search(r"20\d\d-\d\d", t):
                    extra.append(t)
        except Exception:  # noqa: BLE001
            pass
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            try:
                cx = b.new_context(user_agent=AGENTS[0], locale="en-US", timezone_id=str(tz), accept_downloads=False, service_workers="block", viewport={"width": 1300, "height": 1800})
                cx.route("**/*", gate)
                pg = cx.new_page()
                pg.on("response", keep)
                pg.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
                try:
                    pg.wait_for_load_state("networkidle", timeout=9000)
                except Exception:  # noqa: BLE001
                    pass
                pg.mouse.wheel(0, 3000)
                pg.wait_for_timeout(1500)
                parts = []
                for f in pg.frames[:12]:
                    try:
                        parts.append(f.content())
                    except Exception:  # noqa: BLE001
                        pass
                here = pg.url
            finally:
                b.close()
    except Exception as ex:  # noqa: BLE001
        return Page(0, url, "", repr(ex)[:120])
    return Page(200, here, ("\n".join(parts) + "".join('<script type="application/json">%s</script>' % t.replace("</script", "<\\/script") for t in extra))[:3 * MAX], "text/html; rendered")


def page_events(p: Page, tz, today, one=False):
    """The events one page states itself, without asking for anything else."""
    if "text/calendar" in p.type or p.text.lstrip()[:15] == "BEGIN:VCALENDAR":
        return "ics", from_ics(p.text, p.url, tz, today, today + dt.timedelta(days=400))
    ld, own = blocks(p.text)
    words = clean(p.text)
    found = [("wix", from_wix(own, p.url, tz)), ("schema", from_schema(ld, p.url, tz, words) or from_microdata(p.text, p.url, tz, words)),
             ("page data", from_data(own, p.url, tz, words)), ("dated cards", from_cards(p.text, p.url, today, one))]
    found = [(k, g, settle(g, today, 400)[0]) for k, g in found if g]
    if not found:
        return "", []
    exact = [f for f in found if f[0] != "dated cards" and len(f[2]) >= (1 if one else 2)]
    best = max(exact or found, key=lambda f: len(f[2]))         # data made for machines beats words read off a card; ties go to the more exact kind
    times = {(_key(e["title"]), e["start"].date()): e for _, g, _ in found for e in g if not e["all_day"]}
    for e in best[1]:                                  # the data says the day, the page prints the time: use both
        x = times.get((_key(e["title"]), e["start"].date())) if e["all_day"] else None
        if x:
            e.update(start=x["start"], all_day=False)
    return best[0], best[1]


# ------------------------------------------------------------------------------------------------ one link in, events out
def _key(title):
    return re.sub(r"\W+", "", title.lower())[:60]


SHUT = re.compile(r"^\W*(?:closed|cerrado|holiday closure|no (?:class|classes|show|shows)\b)|\bclosed (?:for|on|today)\b|\b(?:closed|cerrad[oa]s?)\W*$|"
                  r"\b(?:new|holiday|shop|store|office|business|winter|summer|bar|kitchen) hours\b|\bnuevo horario\b|\bprivate (?:event|party|rental)\b|\bevento privado\b|"
                  r"\bcancel?led\b|\bcancelad[oa]\b|\bpostponed\b", re.I)


MIDNIGHT = re.compile(r"\bmidnight\b|\bmedianoche\b|\b12(?::00)?\s*a\.?m\b|\b00:00\b", re.I)


def settle(rows, today, days, near=""):
    """Coming events once each, in order, with the far-away ones counted and left out. A closure or a private party is no event."""
    last, out, away = today + dt.timedelta(days=days), {}, 0
    for e in rows:
        d, stop = e["start"].date(), e["end"].date() if e["end"] else None
        if not e["title"] or SHUT.search(e["title"]) or d > last or (d < today and not (stop and stop >= today)):
            continue
        if near and e["city"] and not re.search(near, e["city"], re.I):
            away += 1
            continue
        if not e["all_day"] and e["start"].hour == e["start"].minute == 0 and not MIDNIGHT.search(e["title"] + " " + e["about"]):
            e["all_day"] = True                         # software writes 00:00 when nobody typed an hour
        k = (_key(e["title"]), e["start"])
        if k not in out or len(e["about"]) > len(out[k]["about"]):
            out[k] = e
    timed = {(k[0], k[1].date()) for k, e in out.items() if not e["all_day"]}
    rows = [e for k, e in out.items() if not (e["all_day"] and (k[0], k[1].date()) in timed)]      # the same event, once with its time
    return sorted(rows, key=lambda e: (e["start"], e["title"])), away


def next_page(p):
    """The next page of the same list, if the page offers one."""
    here = urllib.parse.urlsplit(p.url)
    for m in re.finditer(r"<a\b([^>]*)>([\s\S]{0,200}?)</a>", p.text, re.I):
        h = re.search(r"href=[\"']([^\"'#]+)", m.group(1), re.I)
        if not h or not (re.search(r"rel=[\"']?next", m.group(1), re.I) or re.fullmatch(r"(?:next(?: page| events)?|siguientes?|more events|load more|\u203a|\u00bb|\u2192)\W*", clean(m.group(2)), re.I)):
            continue
        u = urllib.parse.urljoin(p.url, html.unescape(h.group(1)))
        q = urllib.parse.urlsplit(u)
        if q.netloc == here.netloc and u != p.url and q.path.split("/")[1:2] == here.path.split("/")[1:2]:
            return u
    return ""


def fill_times(rows, base, tz, today, get, most=40):
    """A list that prints only the day, or only when the doors open: ask each event's own page for the hour, the room and the price."""
    need = [e for e in rows if (e["all_day"] or e.get("doors")) and e["url"] and host(e["url"]) == host(base) and tidy(e["url"]).rstrip("/") != tidy(base).rstrip("/")][:most]
    if not need:
        return rows
    with ThreadPoolExecutor(4) as box:
        for e, q in zip(need, box.map(get, [e["url"] for e in need])):
            if q.status != 200:
                continue
            for x in page_events(q, tz, today, one=True)[1]:
                if x["start"].date() == e["start"].date() and not x["all_day"] and not (e.get("doors") and x.get("doors")):
                    if not x.get("doors"):
                        e.pop("doors", None)
                    e.update(start=x["start"], all_day=False)
                    for k in ("venue", "address", "price", "about", "image"):
                        e[k] = e[k] or x[k]
                    break
    return rows


def mend_links(rows, final, get):
    """A site that took a new name often still writes the old one into its event data, and those pages are gone (a singer's, 2026-12-31: ten
    dead links). Where the old address is dead, the event gets its page under the name we read it from, or else that calendar."""
    here = urllib.parse.urlsplit(final)
    for old in sorted({host(e["url"]) for e in rows if e["url"]} - {host(final), ""}):
        mine = [e for e in rows if e["url"] and host(e["url"]) == old]
        if PLATFORMS.search(old) or re.search(r"(?:^|\.)(?:facebook|instagram)\.com$", old) or get(mine[0]["url"]).status not in (404, 410):
            continue
        same = [urllib.parse.urlunsplit((here.scheme, here.netloc, p.path, p.query, "")) for p in (urllib.parse.urlsplit(e["url"]) for e in mine)]
        lives = get(same[0]).status == 200
        for e, u in zip(mine, same):
            e["url"] = u if lives else final


def read(url, tz=TZ, today=None, days=120, near="", get=fetch, follow=25, draw=None, force=False):
    """{'url','final','status','kind','events','away','name','note'}: every coming event the link's page or its calendar feed states.
    `draw` opens the page in a hidden browser when its plain text holds no events (with force=True, right away)."""
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    today = today or dt.datetime.now(zone).date()
    hi = today + dt.timedelta(days=days)
    url = tidy(url)
    r = {"url": url, "final": url, "status": 0, "kind": "", "events": [], "away": 0, "name": "", "note": ""}

    def done(kind, rows):
        got, away = settle(rows, today, days, near)
        if got or (away and not r["away"]):
            r.update(kind=kind, events=got, away=max(away, r["away"]))
        return bool(got)

    def many(rows):
        return len(settle(rows, today, days, near)[0]) >= 2

    h = host(url)
    if h.endswith("instagram.com"):
        m = re.match(r"/(?!p/|reel/|tv/|stories/|explore/)([\w.]+)", urllib.parse.urlsplit(url).path)
        r.update(kind="instagram", name=m.group(1) if m else "", note="Instagram has no calendar to read; its posts are read by the weekly run")
        return r
    fb = fb_page(url) if h.endswith("facebook.com") or h == "fb.com" else None
    if fb:
        url = fb
    p = get(url)
    r.update(status=p.status, final=p.url)
    if p.status != 200:
        r["note"] = {598: "not a public web address", 0: "no answer"}.get(p.status, "the page answered %s" % p.status)
        return r
    m = re.search(r"<meta[^>]+property=[\"']og:site_name[\"'][^>]+content=[\"']([^\"']+)", p.text, re.I) or re.search(r"<title[^>]*>([^<]+)", p.text, re.I)
    r["name"] = clean(m.group(1), 80) if m else h
    if h.endswith("facebook.com") or h == "fb.com":
        if fb and clean(r["name"]).lower() == "facebook":
            r.update(kind="facebook", note="this Facebook page only shows its events to people who are signed in")
        elif fb:
            done("facebook", from_facebook(p.text, today))
            r["kind"] = "facebook"
        return r
    if "text/calendar" in p.type or p.text.lstrip()[:15] == "BEGIN:VCALENDAR":
        m = re.search(r"X-WR-CALNAME:(.+)", p.text)
        r["name"] = clean(_ics_text(m.group(1)), 80) if m else r["name"]
        done("ics", from_ics(p.text, p.url, zone, today, hi))
        r["kind"] = "ics"
        return r

    def look(p):
        base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(p.url))
        if re.search(r"tribe-events|/wp-json/tribe/|the-events-calendar", p.text) and done("events calendar", from_tribe(base, zone, today, hi, get)):
            return True
        if h.endswith("meetup.com"):
            m = re.match(r"/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)", urllib.parse.urlsplit(p.url).path)
            q = get("https://www.meetup.com/%s/events/" % m.group(1)) if m else p
            if q.status == 200 and done("meetup", page_events(q, zone, today)[1]):
                return True
        if re.search(r"Static\.SQUARESPACE_CONTEXT|static1\.squarespace\.com", p.text) and done("squarespace", from_squarespace(p.url.split("?")[0], zone, today, hi, get)):
            return True
        # a feed the page offers for the whole calendar, or a Google calendar it shows
        feeds = re.findall(r"<link[^>]+type=[\"']text/calendar[\"'][^>]+href=[\"']([^\"']+)", p.text, re.I) + re.findall(r"<link[^>]+href=[\"']([^\"']+)[\"'][^>]+type=[\"']text/calendar", p.text, re.I)
        feeds += re.findall(r"(?:https?:)?//calendar\.google\.com/calendar/(?:u/\d/)?(?:embed|b/\d/embed|ical)[^\"'\s<>\\]+", html.unescape(p.text))
        feeds += [u for u, _ in links(p.text, p.url) if re.search(r"\.ics(\?|$)|[?&](ical|outlook-ical)=1|^webcal:", u, re.I)]
        rows = []
        for f in list(dict.fromkeys(tidy(urllib.parse.urljoin(p.url, html.unescape(x))) for x in feeds))[:5]:
            q = get(f)
            if q.status == 200 and "BEGIN:VCALENDAR" in q.text[:400]:
                rows += from_ics(q.text, p.url, zone, today, hi)
        if many(rows) and done("ics", rows):
            return True
        kind, got = page_events(p, zone, today, one=bool(EVENT_PATH.search(urllib.parse.urlsplit(p.url).path)))
        if kind == "wix":
            got = got + wix_dates(got, get, hi)
        q, been = p, {p.url}
        for _ in range(5):
            u = next_page(q) if got else ""
            if not u or u in been:
                break
            been.add(u)
            q = get(u)
            if q.status != 200:
                break
            got = got + page_events(q, zone, today)[1]
        if many(got) and done("eventbrite" if "eventbrite." in h else kind, got):
            done(r["kind"], fill_times(r["events"], p.url, zone, today, get))
            return True
        # the page is a list of links: read the event pages it points to, a few at a time
        todo = [u for u, _ in links(p.text, p.url) if u.split("?")[0].rstrip("/") != p.url.split("?")[0].rstrip("/")
                and (host(u) == host(p.url) and EVENT_PATH.search(urllib.parse.urlsplit(u).path) or re.search(TICKETS, u, re.I))]
        todo = list(dict.fromkeys(tidy(u) for u in todo))[:follow]
        if todo:
            with ThreadPoolExecutor(4) as box:
                for q in box.map(get, todo):
                    if q.status == 200:
                        g = page_events(q, zone, today, one=True)[1]
                        got = got + (g if len(g) <= 3 else [])      # an event page states its own event; a longer list is "more like this"
            kind = "event pages" if len(todo) > 1 or not kind else kind
        return done(kind, got)

    if (draw and force or not look(p)) and draw and not r["away"]:
        q = draw(p.url, zone)
        if q.status == 200 and look(q):
            r["kind"] = "script"
    if not r["events"] and not r["note"]:
        r["note"] = "no dated events we could read on this page"
    mend_links(r["events"], r["final"], get)
    return r


def own_page(url) -> bool:
    """False for a page on a big ticket or listing site that belongs to nobody in particular: its search, its menus, one event."""
    url = tidy(url)
    u = urllib.parse.urlsplit(url)
    h, path = host(url), [x for x in u.path.split("/") if x]
    if not PLATFORMS.search(h):
        return True
    if h.count(".") > 1 and not re.match(r"(?:app|events?|m|mobile|buy|shop|tickets?|secure)\.", h) and not re.fullmatch(r"[a-z]+\.(?:co|com)\.[a-z]{2}", h):
        return True                                          # corner-bar.ticketleap.com
    if h == "meetup.com":
        return bool(path) and path[0].lower() not in NOT_A_GROUP
    if h in ("lu.ma", "luma.com"):
        return len(path) == 1 and path[0].lower() not in NOT_A_GROUP
    return len(path) > 1 and bool(re.fullmatch(r"o|cc|org|hosts?|venues?|v|a|artists?|promoters?|organizers?|groups?|g|user|calendar|c|profile", path[0], re.I))


def behind(url, get=fetch):
    """Where a link's calendar probably lives, best guess first: one event's host page, an organizer, the site's own calendar page, or the
    links on a link page."""
    url = tidy(url)
    h, out = host(url), []
    if h.endswith("instagram.com"):
        return out
    p = get(url)
    if p.status != 200:
        return out
    if h.endswith("facebook.com") or h == "fb.com":
        for m in re.finditer(r'"event_creator":\{[^{}]*?"url":"([^"]+)"|"event_creator":\{[\s\S]{0,600}?"profile_url":"([^"]+)"', p.text):
            u = (m.group(1) or m.group(2)).replace("\\/", "/")
            if fb_page(u):
                out.append(fb_page(u))
        return list(dict.fromkeys(out))[:2]
    ld, _ = blocks(p.text)
    for o in walk(ld, [], lambda o: isinstance(o.get("organizer"), (dict, list)) and o.get("startDate")):
        for x in o["organizer"] if isinstance(o["organizer"], list) else [o["organizer"]]:
            if isinstance(x, dict) and isinstance(x.get("url"), str) and x["url"].startswith("http"):
                out.append(x["url"])
    m = re.match(r"(https://www\.meetup\.com/[\w-]+/)events/\d+", url)
    if m:
        out.append(m.group(1) + "events/")
    ls = links(p.text, p.url)
    out += [u for u, _ in ls if re.search(r"eventbrite\.[a-z.]+/o/", u)][:1]
    if PLATFORMS.search(h):                                  # the rest of that page is the ticket site's own menu
        return [u for u in dict.fromkeys(tidy(u) for u in out) if u.rstrip("/") != url.rstrip("/") and own_page(u)][:3]
    if LINK_PAGES.match(urllib.parse.urlsplit(url).hostname or ""):
        out += [u for u, _ in ls if host(u) != h and not re.search(r"instagram|tiktok|twitter|x\.com|youtube|spotify|whatsapp|wa\.me|paypal|venmo|cash\.app", host(u))][:8]
    same = [(u, t) for u, t in ls if host(u) == host(p.url)]
    # an event at /live-music/2027/1/8/some-band sits in the calendar at /live-music
    out += [m.group(1) for u, _ in same for m in [re.match(r"(https?://[^/]+/[^?#]+?)/20\d\d/\d{1,2}/\d{1,2}/[^/]", u)] if m][:40]
    out += [u for u, t in same if CALENDAR_WORDS.search(t) and len(t) < 40][:4] + [u for u, t in same if re.search(r"/(events?|calendar|shows|schedule|eventos|calendario|agenda|cartelera)/?$", urllib.parse.urlsplit(u).path, re.I)][:3]
    out.append("{0.scheme}://{0.netloc}/".format(urllib.parse.urlsplit(p.url)))
    return [u for u in dict.fromkeys(tidy(u) for u in out) if u.rstrip("/") != url.rstrip("/")][:9]


def read_any(url, get=fetch, draw=render, budget=70, **kw):
    """What a person sent, and the calendar it belongs to. {'sent': read(url), 'source': the calendar to keep reading, or None}"""
    seen, stop = {}, time.time() + budget

    def left(most):
        return max(4, min(most, stop - time.time()))

    def once(u, timeout=25):
        if u not in seen:
            seen[u] = get(u, left(timeout)) if time.time() < stop else Page(0, u, "", "out of time")
        return seen[u]
    opener = (lambda u, z: render(u, z, left(25))) if draw is render else draw

    first = read(url, get=once, **kw)
    if first["kind"] in ("instagram", "ics", "meetup", "events calendar", "squarespace") or first["kind"] == "facebook" and fb_page(first["url"]):
        if len(first["events"]) >= 2 or first["kind"] in ("instagram", "ics", "facebook"):
            return {"sent": first, "source": first}
    if not own_page(first["final"] if first["final"].startswith("http") else url):
        # one event on a ticket site: whose is it? Their page there is the calendar, even with a single date on it
        mine = [read(u, get=once, **kw) for u in behind(url, once)]
        return {"sent": first, "source": max((r for r in mine if r["events"]), key=lambda r: len(r["events"]), default=None)}
    if len(first["events"]) >= 2:
        # a front page often shows only the next two or three: the page the site itself calls its calendar may hold them all
        best = first
        if not CALENDAR_PATH.search(urllib.parse.urlsplit(first["final"]).path):
            for u in [u for u in behind(url, once) if host(u) == host(first["final"]) and CALENDAR_PATH.search(urllib.parse.urlsplit(u).path)][:3]:
                if time.time() > stop - 5:
                    break
                r = read(u, get=once, **kw)
                if len(r["events"]) <= len(first["events"]) and opener and time.time() < stop - 12:
                    x = read(u, get=once, draw=opener, force=True, **kw)
                    r = x if len(x["events"]) > len(r["events"]) else r
                if len(r["events"]) > len(best["events"]):
                    best = r
                if len(best["events"]) >= 8:
                    break
        return {"sent": first, "source": best}
    best, rest = None, behind(url, once)
    for u in rest:
        r = read(u, get=once, **kw)
        if len(r["events"]) >= 1 and (best is None or len(r["events"]) > len(best["events"])) or (best is None and r["kind"] == "facebook"):
            best = r
        if best and len(best["events"]) >= 5:
            break
    if draw and (best is None or len(best["events"]) < 2 and best["kind"] != "facebook"):
        # nothing in the plain pages: open the link itself, then the pages that call themselves a calendar, in the hidden browser
        look = [url] + [u for u in rest if re.search(r"event|calend|show|schedule|agenda|cartelera", u, re.I)][:2]
        for u in look:
            if time.time() > stop:
                break
            r = read(u, get=once, draw=opener, **kw)
            if tidy(u) == first["url"]:
                first = r
            if len(r["events"]) > (len(best["events"]) if best else 0):
                best = r
            if len(r["events"]) >= 2:
                break
    return {"sent": first, "source": best}


# ------------------------------------------------------------------------------------------------ checks and the command line
def selftest() -> int:
    day = dt.date(2027, 1, 4)
    cx, mx = "America/Chicago", "America/Mexico_City"
    ics = "\r\n".join("""BEGIN:VCALENDAR
X-WR-CALNAME:Corner Bar
BEGIN:VEVENT
UID:a
DTSTART;TZID=America/Chicago:20261201T190000
DTEND;TZID=America/Chicago:20261201T210000
RRULE:FREQ=WEEKLY;BYDAY=TU;UNTIL=20270127T060000Z
EXDATE;TZID=America/Chicago:20270112T190000
SUMMARY:Drag Bingo\\, all welcome
LOCATION:Corner Bar\\, 12 Main St
END:VEVENT
BEGIN:VEVENT
UID:a
RECURRENCE-ID;TZID=America/Chicago:20270119T190000
DTSTART;TZID=America/Chicago:20270119T203000
SUMMARY:Drag Bingo\\, late start
END:VEVENT
BEGIN:VEVENT
UID:b
DTSTART:20270109T020000Z
SUMMARY:Friday show with a very long nam
 e that wraps
END:VEVENT
BEGIN:VEVENT
UID:c
STATUS:CANCELLED
DTSTART:20270110T020000Z
SUMMARY:Called off
END:VEVENT
END:VCALENDAR""".split("\n"))
    ld = '<title>Hall</title><body>Doors 7:00 pm <script type="application/ld+json">%s</script>' % json.dumps({"@graph": [
        {"@type": "MusicEvent", "name": "Queer Prom &amp; Ball", "startDate": "2027-02-13T19:00:00+00:00", "location": {"name": "The Hall", "address": {"streetAddress": "1 A St", "addressLocality": "Springfield"}}, "offers": {"price": "0"}},
        {"@type": "Event", "name": "Far away", "startDate": "2027-02-14T19:00:00-06:00", "location": {"address": {"addressLocality": "Shelbyville"}}},
        {"@type": "Event", "name": "Second", "startDate": "2027-02-15T19:00:00-06:00", "offers": [{"price": "12.50", "priceCurrency": "USD"}]},
        {"@type": "Event", "name": "Off", "startDate": "2027-02-16", "eventStatus": "https://schema.org/EventCancelled"}]})
    tribe = json.dumps({"events": [{"title": "Cabaret &#8211; opening", "start_date": "2027-01-08 21:00:00", "end_date": "2027-01-08 22:30:00", "venue": {"venue": "Stage", "address": "9 Olas", "city": "Springfield"}, "cost": "$500", "url": "https://t.example/event/x"},
                                   {"title": "Encore", "start_date": "2027-01-09 21:00:00", "venue": [], "cost": ""}], "total_pages": 1})
    sq = json.dumps({"website": {"timeZone": "America/Chicago"}, "upcoming": [{"title": "Fringe", "startDate": 1800144000000, "fullUrl": "/events/fringe", "location": {"addressTitle": "Studio"}}, {"title": "Two", "startDate": 1800230400000, "fullUrl": "/events/two"}]})
    wix = '<script type="application/json" id="wix-warmup-data">%s</script>' % json.dumps({"x": {"events": [{"title": "Winter concert", "slug": "winter", "scheduling": {"config": {"startDate": "2027-01-23T01:30:00.000Z", "timeZoneId": "America/Chicago"}}, "location": {"name": "Church", "address": "5 Elm"}},
                                                                                                         {"title": "Date to come", "slug": "tbd", "scheduling": {"config": {"startDate": "2027-01-24T01:30:00.000Z", "scheduleTbd": True}}}]}})
    wix2 = '<script type="application/json" id="wix-warmup-data">%s</script>' % json.dumps({"x": {"events": [{"title": "Soul", "slug": "soul-2027-01-15-20-00", "scheduling": {"config": {
        "startDate": "2027-01-16T02:00:00.000Z", "endDate": "2027-01-16T04:00:00.000Z", "timeZoneId": "America/Chicago", "recurrences": {"categoryId": "x", "status": 2}}}}]}})
    fbt = '<title>Rainbow Cafe</title>{"__typename":"Event","name":"Trivia","day_time_sentence":"Tue, Jan 5, 2027 at 7:00 PM CST","url":"https://www.facebook.com/events/1/?x","event_place":{"contextual_name":"Rainbow Cafe"}} {"__typename":"Event","name":"Old","day_time_sentence":"Thu, May 21 at 7:00 PM CDT"}'
    web = {
        "https://calendar.google.com/calendar/ical/a%40b.com/public/basic.ics": ("text/calendar", ics),
        "https://ld.example/events": ("text/html", ld),
        "https://t.example/": ("text/html", "<title>Stage</title><div class='tribe-events'></div>"),
        "https://sq.example/events": ("text/html", "<title>Sq</title>Static.SQUARESPACE_CONTEXT = {}"), "https://sq.example/events?format=json": ("application/json", sq),
        "https://wix.example/": ("text/html", wix), "https://wix2.example/": ("text/html", wix2),
        "https://wix2.example/event-details/soul-2027-01-15-20-00": ("text/html", '<a href="/event-details/soul-2027-01-29-20-00">Jan 29</a><a href="/event-details/soulful-2027-01-30-20-00">x</a>'),
        "https://wix2.example/event-details/soul-2027-01-29-20-00": ("text/html", '<a href="/event-details/soul-2027-02-12-20-00">Feb 12</a>'),
        "https://www.facebook.com/rainbowcafe/events": ("text/html", fbt), "https://www.facebook.com/hidden/events": ("text/html", "<title>Facebook</title>"),
        "https://www.facebook.com/events/77": ("text/html", '<title>Trivia</title>"event_creator":{"__typename":"User","url":"https:\\/\\/www.facebook.com\\/rainbowcafe"}'),
        "https://list.example/": ("text/html", "<title>List</title><a href='/shows/one'>One</a><a href='/shows/two'>Two</a><a href='/about'>About</a>"),
        "https://list.example/shows/one": ("text/html", '<script type="application/ld+json">{"@type":"TheaterEvent","name":"One","startDate":"2027-01-20T20:00"}</script>'),
        "https://list.example/shows/two": ("text/html", '<script type="application/ld+json">{"@type":"TheaterEvent","name":"Two","startDate":"2027-01-21T20:00"}</script>'),
        "https://linktr.ee/bar": ("text/html", "<a href='https://instagram.com/bar'>ig</a><a href='https://t.example/'>Our calendar</a>"),
        "https://plain.example/": ("text/html", "<title>Nice cafe</title><p>Open mic on Fridays</p>"),
        "https://cards.example/": ("text/html", """<title>Hall</title><h1>Upcoming shows</h1>
            <div class=c><h3>Drag Bingo</h3><p>Friday, January 8 &middot; doors 7 PM, show 8 PM</p><a href=/s/bingo>Tickets</a></div>
            <div class=c><span>Jan</span> <span>15</span> <b>2027</b><h3>Queer Prom</h3><p>6 - 10 PM</p></div>
            <div class=c><h3>Last year's gala</h3><p>Friday, January 9</p></div>
            <div class=c><h3>No year, no weekday</h3><p>Mar 20, 8 PM</p></div>
            <div class=c><h3>Passes</h3><p>Early bird sale ends January 10, 2027, 11:59 PM</p></div>
            <div class=c><h3>Fin de semana</h3><p>vie 22 ene, 21:30 h</p></div>
            <div class=c><h3>Festival</h3><p>February 5, 2027 @ 9:00 PM - February 7, 2027 @ 4:00 AM</p></div>
            <ul><li>January 25, 2027 - Poetry night at the Annex, 7:30pm</li><li>January 26, 2027 - Closed for a private event</li></ul>"""),
        "https://old.example/": ("text/html", "<title>Old</title><h2>January 2019</h2><div><h3>Jazz</h3>Jan 20 @ 5:00 pm</div><div><h3>Groove</h3>Jan 21 @ 7:00 pm</div>"),
        "https://days.example/": ("text/html", "<title>Days</title><h2>January 2027</h2><div><h3>Jazz</h3>Jan 20 <a href='/event/jazz'>More</a></div><div><h3>Groove</h3>Jan 21, 7:00 pm</div>"),
        "https://days.example/event/jazz": ("text/html", "<title>Jazz</title><h1>Jazz</h1><p>Wednesday, January 20, 2027</p><p>Doors: 5:00 PM / Show: 6:00 PM</p>" + "<p>Long story about the band.</p>" * 80),
        "https://script.example/": ("text/html", "<title>Drawn</title><div id=app></div>"),
        # a front page with its next two shows, and the whole calendar one click away
        "https://front.example/": ("text/html", "<title>Front</title><a href='/calendar/'>Calendar</a><div><h3>Raja</h3>January 6, 2027, 7 PM</div><div><h3>Dolly</h3>January 7, 2027, 5 PM</div>"),
        "https://front.example/calendar/": ("text/html", "<title>Front</title>" + "".join("<div><h3>Show %s</h3>January %d, 2027, 7 PM</div>" % (w, d) for w, d in zip("One Two Three Four".split(), (6, 7, 8, 9)))),
        "https://doors.example/": ("text/html", "<title>Hall</title><h2>January 2027</h2><div><h3>Band</h3>Jan 20, Doors: 6:00 PM <a href='/event/band'>More</a></div><div><h3>Other</h3>Jan 21, Doors 7 PM</div>"),
        "https://doors.example/event/band": ("text/html", "<title>Band</title><h1>Band</h1><p>Wednesday, January 20, 2027</p><p>Doors: 6:00 PM / Show: 7:30 PM</p>" + "<p>Long story about the band.</p>" * 80),
        "https://www.eventbrite.com/e/nye-party-tickets-1": ("text/html", '<title>NYE Party</title><a href="https://www.eventbrite.com/d/local/events/">Find Events</a><script type="application/ld+json">%s</script>' % json.dumps(
            {"@type": "Event", "name": "NYE Party", "startDate": "2027-01-09T22:00:00-06:00", "location": {"@type": "Place", "name": "Corner Bar"}, "organizer": {"@type": "Organization", "name": "Corner Bar", "url": "https://www.eventbrite.com/o/corner-bar-9"}})),
        "https://www.eventbrite.com/o/corner-bar-9": ("text/html", '<title>Corner Bar</title><script type="application/ld+json">%s</script>' % json.dumps({"@type": "Event", "name": "NYE Party", "startDate": "2027-01-09T22:00:00-06:00"})),
        "https://www.eventbrite.com/d/local/events/": ("text/html", "<title>Eventbrite</title>" + "".join("<div><h3>Webinar %s</h3>January %d, 2027, 8 PM</div>" % (chr(65 + n), n + 10) for n in range(8))),
        "https://shut.example/": ("text/html", "<title>Shut</title><div><h3>A\u00d1O NUEVO \u00b7 Cerrado</h3>January 8, 2027</div><div><h3>New Coffee Shop Hours</h3>January 9, 2027, 8 AM</div>"
                                  "<div><h3>Trivia</h3>January 10, 2027, 12:00 AM</div><div><h3>Drag Bingo</h3>January 11, 2027, 7 PM</div>"),
        "https://newname.example/shows": ("text/html", "<title>Singer</title>" + "".join('<script type="application/ld+json">%s</script>' % json.dumps(
            {"@type": "Event", "name": n, "startDate": "2027-01-%02dT20:00:00-06:00" % d, "url": u}) for n, d, u in (
                ("At the Annex", 9, "https://oldname.example/event/1/annex"), ("At the Pier", 10, "https://oldname.example/event/2/pier"),
                ("At the Park", 11, "https://lost.example/x"), ("At the Shop", 12, "https://www.eventbrite.com/e/shop-tickets-404"), ("At the Club", 13, "https://club.example/night")))),
        "https://newname.example/event/1/annex": ("text/html", "<title>x</title>"), "https://club.example/night": ("text/html", "<title>x</title>")}

    def get(u, timeout=25):
        if u.startswith("https://t.example/wp-json/tribe/"):
            return Page(200, u, tribe, "application/json")
        return Page(200, u, web[u][1], web[u][0]) if u in web else Page(404, u, "", "")

    def rd(u, tz=cx, near=""):
        return read(u, tz=tz, today=day, get=get, near=near)
    g = rd("https://calendar.google.com/calendar/embed?src=a%40b.com&ctz=America%2FChicago")
    s = rd("https://ld.example/events?utm_source=x", near="springfield")
    t = rd("t.example", mx)
    k = rd("https://cards.example")

    def drawn(u, z):
        return Page(200, u, '<title>Drawn</title><div><h3>One</h3>January 30, 2027, 8 PM</div><div><h3>Two</h3>January 31, 2027, 8 PM</div>', "text/html")
    q, x, f = rd("https://sq.example/events"), rd("https://wix.example"), rd("https://m.facebook.com/rainbowcafe?mibextid=1".replace("m.", "www."))
    ok = [
        ("a Google Calendar link becomes its feed", g["kind"] == "ics" and g["name"] == "Corner Bar"),
        ("a weekly night repeats, minus the skipped and the moved one", [e["start"].strftime("%m%d %H%M") for e in g["events"] if "Drag" in e["title"]] == ["0105 1900", "0119 2030", "0126 1900"]),
        ("a feed time in UTC lands on the local evening", any(e["start"] == dt.datetime(2027, 1, 8, 20) and e["title"].endswith("name that wraps") for e in g["events"])),
        ("a cancelled event stays out", not any(e["title"] in ("Called off", "Off") for e in g["events"] + s["events"])),
        ("a site whose clock was never set keeps the time it prints", s["events"][0]["start"] == dt.datetime(2027, 2, 13, 19)),
        ("an event in another city is counted, not listed", s["away"] == 1 and len(s["events"]) == 2),
        ("a zero price is not called free", s["events"][0]["price"] == "" and s["events"][1]["price"] == "USD 12.5"),
        ("WordPress calendar", [e["title"] for e in t["events"]] == ["Cabaret \u2013 opening", "Encore"] and t["events"][0]["start"].hour == 21),
        ("Squarespace, in the city's own time", [e["start"] for e in q["events"]] == [dt.datetime(2027, 1, 16, 18), dt.datetime(2027, 1, 17, 18)]),
        ("Wix, without the date to come", [(e["title"], e["start"].strftime("%d %H%M")) for e in x["events"]] == [("Winter concert", "22 1930")]),
        ("a repeating Wix show, all its dates", [e["start"].strftime("%m%d %H%M") for e in rd("https://wix2.example")["events"]] == ["0115 2000", "0129 2000", "0212 2000"]),
        ("a Facebook page, past ones out", [e["title"] for e in f["events"]] == ["Trivia"] and f["events"][0]["start"].hour == 19),
        ("a hidden Facebook page says so", "signed in" in rd("https://www.facebook.com/hidden")["note"]),
        ("a list of event pages", [e["title"] for e in rd("https://list.example")["events"]] == ["One", "Two"]),
        ("one Facebook event leads to its host's page", (read_any("https://www.facebook.com/events/77", get=get, draw=None, tz=cx, today=day)["source"] or {}).get("kind") == "facebook"),
        ("a link page leads to the calendar on it", len((read_any("https://linktr.ee/bar", get=get, draw=None, tz=mx, today=day)["source"] or {"events": []})["events"]) == 2),
        ("dated cards: weekday or year proves it, the show beats the doors", [(e["title"], e["start"].strftime("%m%d %H%M")) for e in k["events"]] ==
         [("Drag Bingo", "0108 2000"), ("Queer Prom", "0115 1800"), ("Fin de semana", "0122 2130"), ("Poetry night at the Annex", "0125 1930"), ("Festival", "0205 2100")]),
        ("a span keeps its last day", k["events"][-1]["end"] and k["events"][-1]["end"].date() == dt.date(2027, 2, 7)),
        ("a page left over from 2019 gives nothing", rd("https://old.example")["events"] == []),
        ("the page's own month proves the year, and the event's page fills in the hour", [e["start"].strftime("%m%d %H%M") for e in rd("https://days.example")["events"]] == ["0120 1800", "0121 1900"]),
        ("a calendar drawn by a script", [e["title"] for e in (read_any("https://script.example", get=get, draw=drawn, tz=cx, today=day)["source"] or {"events": []})["events"]] == ["One", "Two"]),
        ("no date is ever made up", rd("https://plain.example")["events"] == [] and "no dated events" in rd("https://plain.example")["note"]),
        ("this computer and the home network are off limits", not any(public(u) for u in ("http://localhost/", "http://127.0.0.1/x", "http://192.168.1.1/", "http://10.0.0.8/", "file:///c:/x", "http://u:p@example.com/", "http://example.com:8080/", "http://[::1]/", "http://169.254.169.254/"))),
        ("a front page with two shows leads to the calendar behind it", len(read_any("https://front.example", get=get, draw=None, tz=mx, today=day)["source"]["events"]) == 4),
        ("a doors time gives way to the show time on the event's page, and says so when there is none",
         [(e["start"].strftime("%H%M"), bool(e.get("doors"))) for e in rd("https://doors.example")["events"]] == [("1930", False), ("1900", True)]),
        ("a site's old name gives way to the one it answers to, a live or a ticket link stays", [e["url"] for e in rd("https://newname.example/shows")["events"]] ==
         ["https://newname.example/event/1/annex", "https://newname.example/event/2/pier", "https://newname.example/shows", "https://www.eventbrite.com/e/shop-tickets-404", "https://club.example/night"]),
        ("closed days and shop hours are no events", [e["title"] for e in rd("https://shut.example")["events"]] == ["Trivia", "Drag Bingo"]),
        ("a title keeps its own words and loses the date around it",
         [trim(x) for x in ("Friday, January 8 - Drag Bingo, 8pm", "Drag Shows Nightly at 10pm and 1am at La Noche", "Queer Prom (January 15, 2027)", "8:00 PM | Raja", "Drag Bingo, January 8, 8pm at the Eagle")] ==
         ["Drag Bingo", "Drag Shows Nightly at 10pm and 1am at La Noche", "Queer Prom", "Raja", "Drag Bingo"]),
        ("a ticket site's menu is nobody's calendar", (read_any("https://www.eventbrite.com/e/nye-party-tickets-1", get=get, draw=None, tz=cx, today=day)["source"] or {}).get("url") == "https://www.eventbrite.com/o/corner-bar-9"),
        ("a group's, organizer's or venue's own page is", [own_page(u) for u in ("eventbrite.com/o/corner-bar-9", "corner-bar.ticketleap.com", "meetup.com/queer-hikers/events/", "cornerbar.com/events", "lu.ma/queer", "dice.fm/venue/x",
                                                                                 "https://www.eventbrite.com/d/local/events/", "eventbrite.com/e/1", "meetup.com/find/?keywords=x", "https://www.eventbrite.com/", "ticketmaster.com/search", "eventbrite.com.mx/d/x/y")] == [True] * 6 + [False] * 6),
        ("ticket rules go, the age limit stays", (no_fine_print("All shows are 18+ with valid ID unless stated otherwise. Seats only guaranteed until showtime. No refunds on any ticket purchase. 2-item minimum in showroom . This can be food, alcohol, or non-alcoholic beverages."),
                                                  no_fine_print("Ogres, drag and brunch. 18 and up with valid ID. Premium seats are in the front couple of rows and general admission is first come, first served."),
                                                  no_fine_print("A night of disco. Come as you are!")) == ("18+ with ID.", "Ogres, drag and brunch. 18 and up with valid ID.", "A night of disco. Come as you are!")),
        ("tracking tails go", tidy("Example.com/Shows?utm_source=ig&id=4&fbclid=zz") == "https://example.com/Shows?id=4"),
    ]
    for name, good in ok:
        print("ok  " if good else "FAIL", name)
    print("calendar reader: %d of %d right" % (sum(bool(g) for _, g in ok), len(ok)))
    return 0 if all(g for _, g in ok) else 1


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--selftest" in sys.argv:
        return selftest()

    def arg(n, d):
        return sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d
    url = next((a for a in sys.argv[1:] if not a.startswith("--") and sys.argv[sys.argv.index(a) - 1] not in ("--days", "--tz", "--near")), None)
    if not url:
        print(__doc__)
        return 2
    r = read_any(url, tz=arg("--tz", TZ), days=int(arg("--days", "120")), near=arg("--near", ""))
    if "--json" in sys.argv:
        print(json.dumps(r, default=str, ensure_ascii=False, indent=1))
        return 0
    s = r["source"]
    if r["sent"] is not s:
        print("sent:  ", r["sent"]["url"], "|", r["sent"]["kind"] or "-", "|", len(r["sent"]["events"]), "events", r["sent"]["note"])
    print("source:", s["url"] if s else "none found", "|", s["kind"] if s else "", "|", s["name"] if s else "", "|", len(s["events"]) if s else 0, "events", "| %d elsewhere" % s["away"] if s and s["away"] else "", s["note"] if s else "")
    for e in (s or r["sent"])["events"]:
        print("  ", e["start"].strftime("%a %b %d"), "all day" if e["all_day"] else e["start"].strftime("%H:%M"), "|", e["title"][:70], "|", e["venue"][:34], "|", e["price"])
    return 0 if s and s["events"] else 1


if __name__ == "__main__":
    sys.exit(main())
