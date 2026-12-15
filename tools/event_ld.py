"""schema.org Event properties that only the listing's own markup can fill (2026-12-15).

Search Console, 12/14 ("New Events structured data issues detected for https://www.tulsagays.com/"): every one of the
homepage's 289 crawled Event items was valid, with five non-critical "Missing field" warnings: offers (289),
endDate (268), performer (251), organizer (121, first seen 12/14, after the 12/11 build stopped naming Tulsa Gays as
the organizer of events it only lists) and description (59, first seen 12/14: rows the page shows no line for).

Most of the pages our rows link to publish their own Event JSON-LD (Eventbrite, Prekindle, Songkick, Cain's, Meetup,
venue calendars). This module reads that markup, finds the entry that is the same event as our row, and takes from it
organizer, performer, endDate, a priced offer, images, eventStatus and a description. Rules, all of them about never
inventing a value:

  * The entry must be the same day in Tulsa time, start within 30 minutes of our start, and share name words with our
    title (on a page listing several events the names must mostly agree both ways). Two equally good entries = none.
  * A listing's price of 0 is never read as free: an offer is added only for a price above zero with a currency.
  * Placeholder names a plugin prints for an empty field ("Organization", "TBD", "Various") are dropped, here and in
    our own performer field. An organizer named Tulsa Gays is dropped: we list events, we do not host them.
  * Our own record wins wherever it has the field (its endDate, its performer, its shown line as description).
  * A property no source has is left out.

Not read: Instagram, Facebook and Google Forms (no usable markup). A page whose raw HTML has no Event markup gets a
second read in headless Chromium (render_pages): Prekindle, The Vanguard and Guthrie Green build theirs with
JavaScript, and Living Arts answers only a real browser. Cache: data/source_ld.json (gitignored), keyed by URL,
re-read after 7 days, after 1 day when the read failed. TULSAGAYS_EVENT_LD=cache uses the cache only (no network);
=off skips the module. TULSAGAYS_EVENT_LD_RENDER=off skips the Chromium read.

    python tools/event_ld.py --selftest      # offline proof of the matching and cleaning rules
    python tools/event_ld.py [WEEK]          # read this week's listings, print per-field coverage
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    from scraper.tz_guard import LOCAL_TZ as TZ  # America/Chicago, the one tz source the scrapers share
except Exception:  # pragma: no cover
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Chicago")
from tools.schema_fields import parse_times

CACHE = os.path.join(HERE, "data", "source_ld.json")
SKIP = ("instagram.com", "facebook.com", "fb.com", "fb.me", "cdninstagram", "fbcdn", "forms.gle", "docs.google.com")
LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
STATUS = {"EventScheduled", "EventCancelled", "EventPostponed", "EventRescheduled", "EventMovedOnline"}
AVAIL = {"InStock", "SoldOut", "PreOrder", "LimitedAvailability", "OnlineOnly", "InStoreOnly", "BackOrder", "Discontinued"}
PARTY_TYPES = {"Person", "Organization", "PerformingGroup", "MusicGroup", "DanceGroup", "TheaterGroup", "LocalBusiness",
               "NGO", "Corporation", "EducationalOrganization", "NightClub", "BarOrPub", "Restaurant", "Museum"}
JUNK_NAMES = {"", "organization", "organisation", "person", "performer", "performers", "organizer", "organiser", "tba",
              "tbd", "tbc", "n/a", "na", "none", "null", "unknown", "various", "various artists", "artist", "host",
              "special guest", "special guests", "guest", "guests", "dj", "band"}
SITE_NAME = re.compile(r"tulsa ?gays", re.I)
# Songkick's markup names the headliner as the organizer, with Songkick's own concert URL ("Trivium @ Brady
# Theater" -> organizer "Trivium"). That is a template convention, not who runs the show, so it is not taken.
NO_ORGANIZER_HOSTS = {"songkick.com"}
# ticket sellers: an organizer link to the venue's own site beats one to the seller's page for that venue
TICKET_HOSTS = {"prekindle.com", "eventbrite.com", "seatengine.com", "ticketmaster.com", "etix.com", "ticketweb.com",
                "dice.fm", "songkick.com", "axs.com", "simpletix.com", "showclix.com"}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
MAX_BYTES = 3_000_000
TIMEOUT = 15


def host(u):
    return re.sub(r"^www\.", "", u.split("/")[2]) if u.startswith("http") and u.count("/") >= 2 else ""


def readable(u):
    return isinstance(u, str) and u.startswith("http") and not any(s in u for s in SKIP)


# ---------------------------------------------------------------- reading listing pages

def _events_in(x):
    out = []
    if isinstance(x, list):
        for y in x:
            out += _events_in(y)
    elif isinstance(x, dict):
        t = x.get("@type")
        t = t if isinstance(t, list) else [t]
        if any(isinstance(tt, str) and tt.endswith("Event") and tt != "EventSeries" for tt in t):
            out.append(x)
        for k in ("@graph", "mainEntity", "itemListElement", "item", "subEvent", "event", "events"):
            if k in x:
                out += _events_in(x[k])
    return out


def _compact(ev):
    keep = ("name", "startDate", "endDate", "organizer", "performer", "offers", "image", "eventStatus", "description")
    out = {k: ev[k] for k in keep if k in ev}
    if isinstance(out.get("description"), str):
        out["description"] = out["description"][:1200]
    return out


def events_in_html(body):
    out = []
    for blob in LD.findall(body):
        try:
            out += [_compact(e) for e in _events_in(json.loads(blob.strip(), strict=False))]
        except Exception:
            continue
    return out


def read_page(u):
    """The Event entries a page publishes; None when the page could not be read."""
    from urllib.parse import quote
    try:
        req = urllib.request.Request(quote(u, safe=":/?&=%#+,;@!$'()*~"),
                                     headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
                                              "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read(MAX_BYTES).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except Exception:
        return None
    return events_in_html(body)


def load_cache():
    try:
        return json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    except Exception:
        return {}


def can_render():
    """Headless Chromium is here and not switched off (TULSAGAYS_EVENT_LD_RENDER=off)."""
    if (os.environ.get("TULSAGAYS_EVENT_LD_RENDER") or "").lower() == "off":
        return False
    try:
        import playwright.async_api  # noqa: F401
        return True
    except Exception:
        return False


def render_pages(urls, budget, results, lock):
    """Second read, in headless Chromium, for pages whose raw HTML carries no Event markup.

    Some listings build it with JavaScript: Prekindle puts it in its Next.js payload, The Vanguard's Webflow
    script appends it to <head>, Guthrie Green renders it client-side. Google runs that JavaScript, a plain
    fetch does not (2026-12-15: 9 of 106 linked pages). Living Arts answers only a real browser: it resets
    HTTP/2 and drops any request whose user agent does not match the browser sending it, so this uses
    HTTP/1.1 and Chromium's own user agent. Fills results[u] with the page's entries, or None when it
    could not be read."""
    import asyncio
    from playwright.async_api import async_playwright

    async def run():
        async with async_playwright() as p:
            b = await p.chromium.launch(headless=True, args=["--disable-http2"])
            try:
                ctx = await b.new_context(locale="en-US", extra_http_headers={"Accept-Language": "en-US,en;q=0.9"})
                sem = asyncio.Semaphore(6)

                async def one(u):
                    async with sem:
                        pg = await ctx.new_page()
                        try:
                            await pg.goto(u, wait_until="domcontentloaded", timeout=25000)
                            try:
                                await pg.wait_for_load_state("networkidle", timeout=6000)
                            except Exception:
                                pass  # pages that keep polling never go idle; the DOM is there
                            evs = events_in_html(await pg.content())
                        except Exception:
                            evs = None
                        finally:
                            await pg.close()
                        with lock:
                            results[u] = evs
                try:
                    await asyncio.wait_for(asyncio.gather(*(one(u) for u in urls)), timeout=budget)
                except asyncio.TimeoutError:
                    pass
            finally:
                await b.close()
    try:
        asyncio.run(run())
    except Exception:
        pass


def _fresh(c, today, rendering=False):
    """A cache entry still good to use: 7 days, 1 after a failed read. When Chromium is available, an
    entry whose raw HTML had no Event markup is stale until it has had a rendered read."""
    if not c:
        return False
    try:
        age = (today - date.fromisoformat(c.get("checked", "2000-01-01"))).days
    except ValueError:
        return False
    if rendering and not c.get("events") and not c.get("rendered"):
        return False
    return age < (1 if c.get("error") else 7)


def harvest(urls, budget=150, log=print):
    """Read (or reuse) each URL's Event JSON-LD within `budget` seconds; returns the cache."""
    mode = (os.environ.get("TULSAGAYS_EVENT_LD") or "").lower()
    cache = load_cache()
    urls = sorted({u for u in urls if readable(u)})
    today = date.today()
    rendering = mode != "cache" and can_render()
    t0 = time.time()
    todo = [] if mode == "cache" else [u for u in urls if not _fresh(cache.get(u), today, rendering)]
    if todo:
        # daemon threads: a site that trickles bytes past the budget can never hold the build (or its exit) open
        results, lock, queue = {}, threading.Lock(), list(todo)

        def worker():
            while True:
                with lock:
                    if not queue:
                        return
                    u = queue.pop()
                evs = read_page(u)
                with lock:
                    results[u] = evs
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(8, len(todo)))]
        for t in threads:
            t.start()
        deadline = time.time() + budget
        for t in threads:
            t.join(max(0.0, deadline - time.time()))
        with lock:
            done = dict(results)
        rendered = {}
        retry = [u for u in todo if u in done and not done[u]]
        left = budget - (time.time() - t0)
        if rendering and retry and left > 20:
            rlock = threading.Lock()
            t = threading.Thread(target=render_pages, args=(retry, left - 10, rendered, rlock), daemon=True)
            t.start()
            t.join(left)
            with rlock:
                rendered = dict(rendered)
            log(f"[event_ld] rendered {len(rendered)}/{len(retry)} pages with no raw Event markup; "
                f"{sum(1 for v in rendered.values() if v)} carried it")
        for u, evs in done.items():
            if u in rendered:
                evs = rendered[u] if rendered[u] is not None else evs
            cache[u] = {"checked": today.isoformat(), "events": evs or []}
            if evs is None or (u in rendered and rendered[u] is None):
                cache[u]["error"] = True  # retried tomorrow
            if u in rendered:
                cache[u]["rendered"] = True
        pending = [u for u in todo if u not in done]  # unfinished reads are simply not cached
        try:
            tmp = CACHE + ".tmp"
            json.dump(dict(sorted(cache.items())), open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
            os.replace(tmp, CACHE)
        except OSError:
            pass
        if pending:
            log(f"[event_ld] {len(pending)} listing reads ran past the {budget}s budget; left for the next build")
    with_ld = sum(1 for u in urls if (cache.get(u) or {}).get("events"))
    log(f"[event_ld] listing schema on {with_ld}/{len(urls)} pages (read {len(todo)})")
    return cache


# ---------------------------------------------------------------- matching a listing's entry to our row

def _dt(s):
    """A schema date or datetime as Tulsa local time; (datetime, has_time)."""
    s = str(s or "").strip()
    if not re.match(r"\d{4}-\d\d-\d\d", s):
        return None, False
    if len(s) == 10:
        try:
            return datetime.fromisoformat(s).replace(tzinfo=TZ), False
        except ValueError:
            return None, False
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None, False
    return (d.replace(tzinfo=TZ) if d.tzinfo is None else d.astimezone(TZ)), True


def _words(s):
    return {w for w in re.findall(r"[a-z0-9]+", html.unescape(s or "").lower()) if len(w) >= 4}


def _title_words(ev):
    """Our title's words, without a trailing " @ Venue" and without the venue's own words."""
    name = re.split(r"\s+@\s+", ev.get("name") or "")[0]
    mine = _words(name) - _words(ev.get("venue"))
    return mine or _words(name)


def start_hm(ev):
    st, _ = parse_times(ev.get("time"))
    return st  # (hour, minute) or None


def match(ev, entries):
    """The one entry that is our event: same Tulsa day, start within 30 minutes, and names that agree."""
    want = start_hm(ev)
    mine = _title_words(ev)
    norm = lambda s: re.sub(r"[^a-z0-9]+", "", html.unescape(s or "").lower())
    short = norm(ev.get("name"))  # "DJ | Gus" has no word of 4+ letters: then only the whole name, exactly, will do
    if not mine and len(short) < 4:
        return None
    cands = []
    for x in entries:
        d, has_t = _dt(x.get("startDate"))
        if not d or d.date().isoformat() != ev.get("date"):
            continue
        gap = 0
        if want and has_t:
            gap = abs((d.hour * 60 + d.minute) - (want[0] * 60 + want[1]))
            # The Vanguard's show pages put a time in their markup that is not the show's (HARBOUR: markup 7 PM,
            # page "Doors: 7:00 pm / Show: 8:00 pm"; Yheti: markup 7 PM, page "Doors: 8:00 pm / Show: 9:00 pm").
            # A page about one event with exactly our name, the same day, is that event's own page: up to 3 hours
            # apart (doors vs show), never a same-day matinee. Pages listing several events keep the 30 minutes.
            own_page = len(entries) == 1 and norm(x.get("name")) == norm(ev.get("name"))
            if gap > (180 if own_page else 30):
                continue
        if not mine:
            if norm(x.get("name")) == short:
                cands.append((gap, x))
            continue
        theirs = _words(x.get("name"))
        both = mine & theirs
        if not both:
            continue
        # a page that lists several events: one shared word is not enough ("Holiday" is on half of December)
        if len(entries) > 1 and not (len(both) >= 0.6 * len(mine) and len(both) >= 0.5 * len(theirs)):
            continue
        cands.append((gap, x))
    if not cands:
        return None
    cands.sort(key=lambda c: c[0])
    if len(cands) > 1 and cands[0][0] == cands[1][0] and json.dumps(cands[0][1], sort_keys=True) != json.dumps(cands[1][1], sort_keys=True):
        return None  # two equally good, different entries: not ours to pick
    return cands[0][1]


def row_urls(ev, extra=()):
    out = list(extra) + [ev.get("url") or ""] + list(ev.get("source_urls") or []) + [ev.get("listing_page") or ""]
    return list(dict.fromkeys(u for u in out if readable(u)))


def matched(ev, cache, urls):
    out = []
    for u in urls:
        x = match(ev, (cache.get(u) or {}).get("events") or [])
        if x:
            out.append((u, x))
    return out


# ---------------------------------------------------------------- cleaning what a listing says

def clean_name(s):
    name = re.sub(r"\s+", " ", html.unescape(str(s or ""))).strip()
    return re.sub(r"(?i)^(?:hosted by|presented by|featuring|feat\.|starring|with)\s+", "", name)


def is_junk_name(name):
    return clean_name(name).lower().strip(" .:-") in JUNK_NAMES or len(clean_name(name)) > 120


def _party(v, drop_site=False):
    out = []
    for it in v if isinstance(v, list) else [v]:
        if not isinstance(it, dict):
            continue  # a bare string here is a plugin placeholder ("Organization"), not a name
        name = clean_name(it.get("name"))
        if is_junk_name(name) or (drop_site and SITE_NAME.search(name)):
            continue
        t = it.get("@type")
        t = t[0] if isinstance(t, list) and t else t
        o = {"@type": t if t in PARTY_TYPES else "Organization", "name": name}
        if str(it.get("url") or "").startswith("http"):
            o["url"] = it["url"]
        if o["name"].lower() not in {p["name"].lower() for p in out}:
            out.append(o)
    return out


def _is_show_title(name, title):
    """The Vanguard's markup names the show as its performer ("Pariah System - Christmas Toy Drive" while the bill is
    "Pariah System, Zero Signal, Taranis, ..."): a performer equal to the entry's own title, when that title reads as
    a show title (a dash, bar or colon part, "w/", "tour"), is not an act."""
    norm = lambda t: re.sub(r"[^a-z0-9]+", "", html.unescape(t or "").lower())
    return bool(norm(name)) and norm(name) == norm(title) and bool(
        re.search(r"\s[-\u2013\u2014|]\s|:\s|\bw/|\btour\b", name or "", re.I))


def _images(v):
    out = []
    for it in v if isinstance(v, list) else [v]:
        u = it if isinstance(it, str) else ((it.get("url") or it.get("contentUrl") or "") if isinstance(it, dict) else "")
        u = html.unescape(str(u)).strip()
        if u.startswith("http") and not any(s in u for s in SKIP) and not re.search(r"logo|favicon|placeholder|default|blank|spacer", u, re.I):
            out.append(u)
    return out


def _schema_url(v, allowed):
    tail = str(v or "").strip().rsplit("/", 1)[-1]
    return "https://schema.org/" + tail if tail in allowed else None


def _listing_offer(v):
    """A priced offer from a listing's own markup: price above zero and a currency, or nothing."""
    for it in v if isinstance(v, list) else [v]:
        if not isinstance(it, dict):
            continue
        cur = str(it.get("priceCurrency") or "").upper()
        p = it.get("price") if it.get("price") not in (None, "") else it.get("lowPrice")
        try:
            p = float(str(p).replace(",", "").replace("$", ""))
        except (TypeError, ValueError):
            continue
        hi = None
        if it.get("price") in (None, ""):  # a range ("$9.00 to $15.00" at The Vanguard) stays a range
            try:
                hi = float(str(it.get("highPrice")).replace(",", "").replace("$", ""))
            except (TypeError, ValueError):
                hi = None
        if p > 0 and re.fullmatch(r"[A-Z]{3}", cur):
            return {"price": p, "high": hi if hi and hi > p else None, "currency": cur,
                    "availability": _schema_url(it.get("availability"), AVAIL),
                    "validFrom": it.get("validFrom") if _dt(it.get("validFrom"))[0] else None}
    return None


def _num(p):
    return str(int(p)) if float(p).is_integer() else f"{p:.2f}"


CALENDAR_WORDS = {"january", "february", "march", "april", "june", "july", "august", "september", "sept",
                  "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
                  "saturday", "sunday", "doors", "show"}
ISO_IN_TEXT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d")


def _description(v, ev, name=""):
    """A listing's own description as one plain paragraph, or None.

    None when it is empty or a stub, when it is a template ("Trivium at Brady Theater at 2026-12-15T18:35:00-0600",
    Songkick and Cain's), or when it never names the event: seatengine prints the same ticket rules ("All shows are
    18+ with valid ID ...") as the description of every show, which says nothing about the show."""
    if not isinstance(v, str):
        return None
    s = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(v)))
    s = re.sub(r"\*\*|__", "", s)                      # markdown bold some organizers paste in
    s = re.sub(r"\s*\[(?:\u2026|\.\.\.)\]\s*$", "\u2026", s)  # WordPress excerpt tail "[...]"
    s = re.sub(r"\s*\u2014\s*", ", ", s)               # house style: no em dashes
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) < 40 or ISO_IN_TEXT.search(s) or re.search(r"lorem ipsum", s, re.I):
        return None
    if not (_title_words(ev) & _words(s)):
        return None
    # just the name again (Prekindle and Philbrook put the title in description), or the name with a date and the
    # venue (Prekindle again, and its date is read in UTC: "Dec 17, 2026 at Mercury Lounge" for a Dec 16, 8 PM show)
    said = {w for w in _words(s) if not w.isdigit()} - CALENDAR_WORDS - {"presented", "tickets"}
    if said <= (_words(ev.get("name")) | _words(name) | _words(ev.get("venue"))):
        return None
    if len(s) > 300:
        cut = s[:300]
        s = (cut[:cut.rfind(" ")] if " " in cut else cut).rstrip(",;:") + "…"
    return s


def _iso(d):
    return d.isoformat(timespec="minutes") if d.second == 0 else d.isoformat(timespec="seconds")


def _names(v):
    return [p.get("name") if isinstance(p, dict) else p for p in (v if isinstance(v, list) else [v]) if p]


# ---------------------------------------------------------------- filling one Event object

FIELDS = ("offers", "endDate", "performer", "organizer", "description")


def enrich(obj, ev, cache, urls=None):
    """Fill obj's missing Event properties from the matched listing entries; returns the list of fields added."""
    added = []
    # our own performer field first: drop the placeholders it carries ("TBD" shipped for "DJ | Gus" on 12/14)
    if "performer" in obj:
        keep = [p for p in (obj["performer"] if isinstance(obj["performer"], list) else [obj["performer"]])
                if not is_junk_name(p.get("name") if isinstance(p, dict) else p)]
        if keep:
            obj["performer"] = keep[0] if len(keep) == 1 else keep
        else:
            del obj["performer"]
    hits = matched(ev, cache, urls if urls is not None else row_urls(ev))
    if not hits:
        return added
    st = start_hm(ev)
    start = datetime.fromisoformat(ev["date"]).replace(tzinfo=TZ)
    if st:
        start = start.replace(hour=st[0], minute=st[1])

    if "endDate" not in obj and st:
        for _, x in hits:
            d, has_t = _dt(x.get("endDate"))
            if d and has_t and start < d <= start + timedelta(hours=16):
                obj["endDate"] = _iso(d)
                added.append("endDate")
                break

    if obj.get("eventStatus", "").endswith("EventScheduled"):
        s = next((s for s in (_schema_url(x.get("eventStatus"), STATUS) for _, x in hits) if s), None)
        if s and s != obj["eventStatus"]:
            obj["eventStatus"] = s

    for key in ("organizer", "performer"):
        if key in obj:
            continue
        found = []
        for u, x in hits:
            if key == "organizer" and host(u) in NO_ORGANIZER_HOSTS:
                continue
            p = _party(x.get(key), drop_site=True)
            if key == "performer":
                p = [q for q in p if not _is_show_title(q["name"], x.get("name"))]
            if p:
                found.append(p)
        if key == "organizer":
            found.sort(key=lambda p: host(p[0].get("url", "")) in TICKET_HOSTS)  # stable: venue's own link first
        if found:
            obj[key] = found[0][0] if len(found[0]) == 1 else found[0]
            added.append(key)

    if "offers" not in obj:
        for u, x in hits:
            o = _listing_offer(x.get("offers"))
            if o:
                if o["high"]:
                    offer = {"@type": "AggregateOffer", "lowPrice": _num(o["price"]), "highPrice": _num(o["high"]),
                             "priceCurrency": o["currency"], "url": u}
                else:
                    offer = {"@type": "Offer", "price": _num(o["price"]), "priceCurrency": o["currency"], "url": u}
                if o["availability"]:
                    offer["availability"] = o["availability"]
                elif ev.get("sold_out") is True:
                    offer["availability"] = "https://schema.org/SoldOut"
                # a sale start at or after our start, or equal to the listing's own event time, is that time, not
                # an on-sale date (The Vanguard stamps its doors time there on every show)
                vf = _dt(o["validFrom"])[0] if o["validFrom"] else None
                if vf and vf < start and vf != _dt(x.get("startDate"))[0]:
                    offer["validFrom"] = o["validFrom"]
                obj["offers"] = offer
                added.append("offers")
                break

    if "description" not in obj:
        for _, x in hits:
            dsc = _description(x.get("description"), ev, x.get("name"))
            if dsc:
                obj["description"] = dsc
                added.append("description")
                break

    imgs, seen = [], set()
    for i in (i for _, x in hits for i in _images(x.get("image"))):
        tail = i.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        key = tail if len(tail) >= 12 else i  # Prekindle serves one image id from two hosts
        if key not in seen:
            seen.add(key)
            imgs.append(i)
    imgs = imgs[:2]
    if imgs:
        prev = obj.get("image")
        prev = prev if isinstance(prev, list) else ([prev] if prev else [])
        obj["image"] = list(dict.fromkeys(imgs + prev))[:3]
        added.append("image")
    return added


def coverage(objs):
    return {k: sum(1 for o in objs if k in o) for k in FIELDS}


# ---------------------------------------------------------------- selftest

def _selftest():
    ok = True

    def check(cond, what):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + what)
        ok = ok and cond
    row = {"name": "Trivium @ Brady Theater", "date": "2026-12-15", "time": "6:35 PM", "venue": "Brady Theater, Tulsa"}
    # UTC "Z" time is converted to Tulsa time before the day/time comparison (00:35Z on the 16th = 6:35 PM CST on the 15th)
    e1 = {"name": "Trivium", "startDate": "2026-12-16T00:35:00Z"}
    check(match(row, [e1]) is e1, "UTC entry matches the Tulsa-local start")
    check(match(row, [{"name": "Trivium", "startDate": "2026-12-15T21:00:00-06:00"}]) is None, "start 2h25m off: no match")
    check(match(row, [{"name": "Trivium", "startDate": "2026-12-16T18:35:00-06:00"}]) is None, "next day: no match")
    check(match(row, [{"name": "Hanson", "startDate": "2026-12-15T18:35:00-06:00"}]) is None, "no shared name word: no match")
    many = [{"name": "Holiday Market at Philbrook", "startDate": "2026-12-15T18:30:00-06:00"},
            {"name": "Holiday Lights Walk", "startDate": "2026-12-15T18:30:00-06:00"}]
    walk = {"name": "Holiday Lights Walk", "date": "2026-12-15", "time": "6:30 PM", "venue": "Philbrook"}
    check(match(walk, many) is many[1], "multi-event page: the name has to agree both ways")
    check(match({"name": "Holiday Party", "date": "2026-12-15", "time": "6:30 PM"}, many) is None,
          "multi-event page: one shared word is not enough")
    # price 0 is never read as free; a priced offer needs a currency
    check(_listing_offer({"price": "0", "priceCurrency": "USD"}) is None, "listing price 0 is not taken as free")
    check(_listing_offer({"price": "25", "priceCurrency": ""}) is None, "price without currency: no offer")
    check(_listing_offer({"lowPrice": "19.50", "priceCurrency": "usd"})["price"] == 19.5, "lowPrice with currency: offer")
    # placeholder names and the site's own name are dropped
    check(_party({"@type": "Organization", "name": "Organization"}) == [], "placeholder organizer dropped")
    check(_party("Organization") == [], "bare string organizer dropped")
    check(_party({"@type": "Organization", "name": "Tulsa Gays"}, drop_site=True) == [], "site as organizer dropped")
    check(_party({"@type": "Person", "name": "Hosted by Lalo Gil"})[0]["name"] == "Lalo Gil", "'Hosted by' stripped")
    # enrich: our own fields win, placeholders in our performer are removed, end window holds
    cache = {"https://x.test/e": {"checked": "2026-12-15", "events": [{
        "name": "Trivium", "startDate": "2026-12-15T18:35:00-06:00", "endDate": "2026-12-15T23:00:00-06:00",
        "organizer": {"@type": "Organization", "name": "Brady Theater"},
        "performer": [{"@type": "MusicGroup", "name": "Trivium"}, {"@type": "MusicGroup", "name": "TBA"}],
        "offers": [{"price": "0", "priceCurrency": "USD"}, {"price": "45.00", "priceCurrency": "USD", "availability": "InStock"}],
        "image": ["https://x.test/flyer.jpg", "https://x.test/logo.png"],
        "description": "<p>Trivium brings the <b>Metal</b> tour to Tulsa with special guests, one night only.</p>"}]}}
    obj = {"name": "Trivium @ Brady Theater", "eventStatus": "https://schema.org/EventScheduled",
           "image": "https://www.tulsagays.com/images/og-event.png", "performer": {"@type": "Person", "name": "TBD"}}
    added = enrich(obj, dict(row, url="https://x.test/e"), cache)
    check(obj.get("offers", {}).get("price") == "45" and obj["offers"]["availability"].endswith("InStock"),
          "first priced offer taken, the 0 skipped")
    check(obj.get("performer") == {"@type": "MusicGroup", "name": "Trivium"}, "our TBD replaced by the listing's act")
    check(obj.get("organizer", {}).get("name") == "Brady Theater", "organizer from the listing")
    check(obj.get("endDate") == "2026-12-15T23:00-06:00", "endDate in Tulsa time")
    check(obj["image"][0] == "https://x.test/flyer.jpg" and len(obj["image"]) == 2, "real image first, logo skipped")
    check(obj.get("description", "").startswith("Trivium brings the Metal tour"), "description: plain text from listing")
    check(sorted(added) == sorted(["endDate", "organizer", "performer", "offers", "description", "image"]), "added list")
    keep = {"name": "Trivium", "description": "our line", "endDate": "2026-12-15T22:00-06:00",
            "eventStatus": "https://schema.org/EventScheduled"}
    enrich(keep, dict(row, url="https://x.test/e"), cache)
    check(keep["description"] == "our line" and keep["endDate"] == "2026-12-15T22:00-06:00", "our own fields win")
    late = {"https://x.test/e": {"events": [dict(cache["https://x.test/e"]["events"][0], endDate="2026-12-17T10:00:00-06:00")]}}
    o2 = {"name": "Trivium", "eventStatus": "https://schema.org/EventScheduled"}
    enrich(o2, dict(row, url="https://x.test/e"), late)
    check("endDate" not in o2, "endDate more than 16h after start: left out")
    o3 = {"name": "x", "eventStatus": "https://schema.org/EventScheduled"}
    check(enrich(o3, dict(row, url="https://www.instagram.com/p/abc/"), {"https://www.instagram.com/p/abc/": cache["https://x.test/e"]}) == [],
          "Instagram is never read")
    jd = {"name": "Jeff Dye", "date": "2026-12-18", "time": "7:00 PM", "venue": "Bricktown Comedy Club Tulsa"}
    check(_description("<ul><li>All shows are 18+ with valid ID unless stated otherwise.</li><li>Seats only "
                       "guaranteed until showtime.</li></ul>", jd) is None, "ticket rules that never name the show: no description")
    check(_description("Trivium at Brady Theater at 2026-12-15T18:35:00-0600", row) is None, "datetime template: no description")
    film = {"name": "Festival Film: It's a Wonderful Life (1946)", "date": "2026-12-19", "time": "4:30 PM", "venue": "Philbrook"}
    check(_description("Festival Film: It&#39;s a Wonderful Life (1946)", film, film["name"]) is None, "title repeated: no description")
    check(_description("Jeff Dye &#8212; the comic from Netflix's Jeff Dye: Hey Man &#8212; tours his new hour [&hellip;]", jd)
          == "Jeff Dye, the comic from Netflix's Jeff Dye: Hey Man, tours his new hour…", "em dash and excerpt tail cleaned")
    gus = [{"name": "DJ | Gus", "startDate": "2026-12-18T18:00:00-06:00"}, {"name": "DJ | Dust", "startDate": "2026-12-18T18:00:00-06:00"}]
    check(match({"name": "DJ | Gus", "date": "2026-12-18", "time": "6:00 PM"}, gus) is gus[0], "short name: exact whole-name match")
    check(match({"name": "DJ | Guss", "date": "2026-12-18", "time": "6:00 PM"}, gus[:1]) is None, "short name: near miss refused")
    yh = {"name": "Yheti B2B Toadface - Sleight of Sound Tour (18+)", "date": "2026-12-19", "time": "9:00 PM"}
    yx = {"name": "Yheti B2B Toadface - Sleight of Sound Tour (18+)", "startDate": "2026-12-19T19:00:00-06:00"}
    check(match(yh, [yx]) is yx, "own show page, exact name, same day, markup 2h off (doors): match")
    check(match(dict(yh, time="11:30 PM"), [dict(yx, startDate="2026-12-19T14:00:00-06:00")]) is None,
          "own show page but 9h30m apart (a matinee): no match")
    check(match(yh, [yx, {"name": "Arkansauce", "startDate": "2026-12-19T19:00:00-06:00"}]) is None,
          "page listing several events: the 30-minute rule holds even for an exact name")
    jr = {"name": "J.R.Carroll", "date": "2026-12-16", "time": "8:00 PM", "venue": "Mercury Lounge"}
    check(_description("Dec 17, 2026 at Mercury Lounge - J.R.Carroll.", jr, "J.R.Carroll | Tulsa, OK") is None,
          "Prekindle date + venue + name template (dated in UTC): no description")
    check(_is_show_title("Pariah System - Christmas Toy Drive", "Pariah System - Christmas Toy Drive"),
          "Vanguard: show title copied into performer is not an act")
    check(not _is_show_title("Pat Byrne", "Pat Byrne | Tulsa, OK") and not _is_show_title("Trivium", "Trivium"),
          "a real act is kept")
    vg = "https://www.thevanguardtulsa.com/shows/pariah-system-zero-signal-taranis-18-dec"
    vrow = {"name": "Pariah System - Christmas Toy Drive", "date": "2026-12-18", "time": "7:00 PM",
            "venue": "The Vanguard, 222 N Main St, Tulsa, OK", "url": vg}
    vcache = {vg: {"events": [{"name": "Pariah System - Christmas Toy Drive", "startDate": "2026-12-18T19:00:00-06:00",
                               "performer": [{"@type": "MusicGroup", "name": "Pariah System - Christmas Toy Drive"}],
                               "offers": {"@type": "AggregateOffer", "lowPrice": "9.00", "highPrice": "15.00",
                                          "priceCurrency": "USD", "availability": "https://schema.org/InStock",
                                          "validFrom": "2026-12-18T19:00:00-06:00"}}]}}
    o5 = {"name": vrow["name"], "eventStatus": "https://schema.org/EventScheduled"}
    enrich(o5, vrow, vcache)
    check("performer" not in o5, "Vanguard row: no performer from the title")
    check(o5.get("offers", {}).get("@type") == "AggregateOffer" and o5["offers"].get("lowPrice") == "9"
          and o5["offers"].get("highPrice") == "15", "price range $9 to $15 kept as a range")
    check("validFrom" not in o5.get("offers", {}), "sale start at show time: left out")
    yrow = dict(yh, url="https://www.thevanguardtulsa.com/shows/yheti-toadface-19-dec")
    ycache = {yrow["url"]: {"events": [dict(yx, offers={"@type": "Offer", "price": "34.00", "priceCurrency": "USD",
                                                         "validFrom": "2026-12-19T19:00:00-06:00"})]}}
    o8 = {"name": yh["name"], "eventStatus": "https://schema.org/EventScheduled"}
    enrich(o8, yrow, ycache)
    check(o8.get("offers", {}).get("price") == "34" and "validFrom" not in o8["offers"],
          "sale start equal to the listing's own event time (doors): left out")
    vcache[vg]["events"][0]["offers"]["validFrom"] = "2026-11-01T10:00:00-06:00"
    o6 = {"name": vrow["name"], "eventStatus": "https://schema.org/EventScheduled"}
    enrich(o6, vrow, vcache)
    check(o6.get("offers", {}).get("validFrom") == "2026-11-01T10:00:00-06:00", "sale start before the show: kept")
    mu = "https://www.mercuryloungetulsa.com/events/pat-byrne"
    pk = "http://www.prekindle.com/event/31468-pat-byrne-tulsa"
    pat = {"name": "Pat Byrne", "date": "2026-12-19", "time": "8:00 PM", "venue": "Mercury Lounge", "url": pk,
           "source_urls": [mu]}
    pc = {pk: {"events": [{"name": "Pat Byrne | Tulsa, OK", "startDate": "2026-12-19T20:00:00-06:00",
                           "organizer": {"@type": "Organization", "name": "Mercury Lounge",
                                         "url": "https://www.prekindle.com/events/mercurylounge"},
                           "image": ["https://s3.us-east-1.amazonaws.com/prekindle.com/image/id/-2852527948897663164",
                                     "https://d1yf68t7nbxlyn.cloudfront.net/image/id/-2852527948897663164"]}]},
          mu: {"events": [{"name": "Pat Byrne", "startDate": "2026-12-19T20:00:00-06:00",
                           "organizer": {"@type": "Organization", "name": "Mercury Lounge",
                                         "url": "https://www.mercuryloungetulsa.com"}}]}}
    o7 = {"name": "Pat Byrne", "eventStatus": "https://schema.org/EventScheduled"}
    enrich(o7, pat, pc)
    check(o7.get("organizer", {}).get("url") == "https://www.mercuryloungetulsa.com", "organizer: venue's own link beats the ticket seller's")
    check(len(o7.get("image", [])) == 1, "same image id on two hosts: one image")
    t = date(2026, 12, 15)
    check(not _fresh({"checked": "2026-12-15", "events": []}, t, rendering=True),
          "raw HTML had no Event markup: stale until Chromium has read it")
    check(_fresh({"checked": "2026-12-15", "events": [], "rendered": True}, t, rendering=True),
          "rendered read with no markup: kept 7 days")
    check(_fresh({"checked": "2026-12-15", "events": []}, t, rendering=False), "no Chromium: raw read kept as before")
    check(not _fresh({"checked": "2026-12-13", "events": [], "rendered": True, "error": True}, t, rendering=True),
          "failed read: retried after 1 day")
    sk = "https://www.songkick.com/concerts/1-trivium-at-brady-theater"
    o4 = {"name": "Trivium @ Brady Theater", "eventStatus": "https://schema.org/EventScheduled"}
    enrich(o4, dict(row, url=sk), {sk: cache["https://x.test/e"]})
    check("organizer" not in o4 and o4.get("performer"), "Songkick: performer taken, its headliner-as-organizer is not")
    print("selftest:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    import glob
    wk = next((a for a in sys.argv[1:] if re.match(r"\d{4}-W\d\d$", a)), None)
    f = os.path.join(HERE, "data", "events", f"{wk}_rendered.json") if wk else \
        sorted(glob.glob(os.path.join(HERE, "data", "events", "*_rendered.json")))[-1]
    rows = json.load(open(f, encoding="utf-8"))["events"]
    t0 = time.time()
    c = harvest([u for e in rows for u in row_urls(e)])
    adds = {k: 0 for k in FIELDS + ("image",)}
    for e in rows:
        for k in enrich({"name": e.get("name"), "eventStatus": "https://schema.org/EventScheduled"}, e, c):
            adds[k] += 1
    print(f"{os.path.basename(f)}: {len(rows)} rows; the listings can fill {adds} ({time.time() - t0:.0f}s)")
