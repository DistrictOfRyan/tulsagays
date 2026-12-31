"""What an event's own page says about it, in full (2026-12-30).

The slide writer used to get an event's name and 120 characters of hint, so the Shrek brunch slide said "ogres, drag, and a
Sunday afternoon with layers" and left out that The Widow Von Du hosts it. The owner, the same day: "Let's really focus on the
content here and try to make it great content that's useful." tools/verify_week_truth.py already saves every row's page to check
its date; this reads the words on that saved page, so nothing is fetched twice. The text itself is never published: tools/
own_lines.py writes one sentence from it, and the slide writer gets it as its source.

Where the words are: Eventbrite and Meetup keep the description in their page data, most ticket sites in a schema.org Event entry,
some only in the page's own summary line, and a comedy club puts who the comic is in the page itself. A summary that says nothing
about the event's own name and sits on several pages is about the site, so it is skipped. On a page that lists many events only
the few words beside ours count.
"""
import collections
import html
import json
import os
import re
import sys
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
CACHE = os.path.join(ROOT, "data", "truth_cache.json")
LONGEST, SHORTEST = 1300, 40
LD = re.compile(r"(?s)application/ld\+json[^>]*>(.*?)</script>")
META = re.compile(r"""(?s)<meta[^>]+(?:property|name)=["'](?:og:description|description|twitter:description)["'][^>]+content=(["'])(.*?)\1""")
# lines a page adds for the sale or the building, not about the event
SALES = re.compile(r"(?i)[^.!?]*\b(refunds?|non-?refundable|all sales|ticket limit|no re-?entry|smoking or vaping|service fees?|subject to change|will not be available|"
                   r"seats? (?:are )?(?:only )?guaranteed|item minimum|follow us|sign up for|newsletter|parking (?:is|will)|check[- ]in|"
                   r"is a general admission|standing room venue|valid id unless|ticket price is more)\b[^.!?]*[.!?]+")
WHEN = re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? [A-Z][a-z]{2,8}\.? \d{1,2}\b")
NO_PLACE = re.compile(r"(?i)^\W*$|^(tba|tbd|to be (announced|determined|shared)|online|virtual|zoom|various|multiple)\b|^(downtown )?tulsa\W*(ok(lahoma)?)?\W*$")
SITE = re.compile(r"(?i)^(event in .{3,90} by .+ on \w+day|see posts, photos|find meetup events|log in|page not found)")


def plain(s):
    s = html.unescape(s or "")
    s = re.sub(r"(?i)</(p|li|h\d|div)>|<br\s*/?>", ". ", s)
    s = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))
    s = re.sub("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D*_]+", " ", s.replace("\\n", " "))
    s = re.sub(r"(?:-\s*){3,}", ". ", s)
    return re.sub(r"\s+", " ", re.sub(r"\s+([.,!?;:])", r"\1", re.sub(r"([.!?:;,])(?:\s*\.)+", r"\1", s))).strip(" .") + "."


def cut(s, n=LONGEST):
    """The first n characters, ending where a sentence does."""
    if len(s) <= n:
        return s
    t = s[:n]
    end = max(t.rfind(x) for x in (". ", "! ", "? "))
    return t[:end + 1] if end > n // 2 else t.rsplit(" ", 1)[0]


def _events(x, has="description"):
    out, stack = [], [x]
    while stack:
        y = stack.pop()
        if isinstance(y, list):
            stack += y
        elif isinstance(y, dict):
            if "Event" in str(y.get("@type")) and y.get(has):
                out.append(y)
            stack += [v for v in y.values() if isinstance(v, (dict, list))]
    return out


def fix_letters(s):
    """'Shrek\u00e2\u0080\u0099s' is a page read in the wrong alphabet; put it back."""
    if not re.search("[\u00c2\u00c3\u00e2][\u0080-\u00bf]", s or ""):
        return s
    return re.sub("(?:[\u00c2-\u00df][\u0080-\u00bf]|[\u00e0-\u00ef][\u0080-\u00bf]{2}|[\u00f0-\u00f4][\u0080-\u00bf]{3})+",
                  lambda m: m[0].encode("latin-1").decode("utf-8", "replace"), s)


def _day(start):
    """The Tulsa day of a schema.org start: '2027-01-01T01:30:00Z' is the evening of December 31."""
    from scraper.tz_guard import iso_to_local
    try:
        return iso_to_local(str(start or ""))[0] or ""
    except Exception:
        return str(start or "")[:10]


def _words(s):
    return {w for w in re.findall(r"[a-z0-9]{3,}", (s or "").lower()) if w not in ("the", "and", "with", "tulsa", "live", "show", "night", "event")}


def from_page(body, name, day):
    """The longest text on the page that is about this event, or ''."""
    found = []
    for m in LD.finditer(body):
        try:
            entries = _events(json.loads(m[1].strip(), strict=False))
        except Exception:
            continue
        for y in entries:
            same_day = _day(y.get("startDate")) in ("", day)
            if (same_day and len(entries) == 1) or (same_day and _words(y.get("name")) & _words(name)):
                found.append(plain(str(y["description"])))
    if '"structuredContent"' in body:  # Eventbrite
        try:
            bits = [json.loads('"%s"' % x) for x in re.findall(r'"type":"text","text":"((?:[^"\\]|\\.)*)"', body)]
            found.append(plain(" ".join(bits)))
        except ValueError:
            pass
    if "__APOLLO_STATE__" in body or '"__typename":"Event"' in body:  # Meetup
        for x in re.findall(r'"description":"((?:[^"\\]|\\.){60,})"', body)[:3]:
            try:
                found.append(plain(json.loads('"%s"' % x)))
            except ValueError:
                continue
    found = [cut(SALES.sub(" ", x).strip()) for x in found if not SITE.search(x)]
    return max(found, key=len, default="")


def place(body, name, day, cities=()):
    """Where the page's own event entry says it happens, "Elote Cafe & Catering, 514 South Boston Avenue, Tulsa, OK 74103", or
    ''. An online event, a place still to be announced and a town outside `cities` give ''."""
    for m in LD.finditer(body):
        try:
            entries = _events(json.loads(m[1].strip(), strict=False), "location")
        except Exception:
            continue
        for y in entries:
            if _day(y.get("startDate")) not in ("", day) or not (len(entries) == 1 or _words(y.get("name")) & _words(name)):
                continue
            for s in y["location"] if isinstance(y["location"], list) else [y["location"]]:
                if not isinstance(s, dict) or "Virtual" in str(s.get("@type")):
                    continue
                a = s.get("address")
                town = str(a.get("addressLocality") or "").strip() if isinstance(a, dict) else ""
                street = str((a.get("streetAddress") if isinstance(a, dict) else a) or "").strip()
                who = re.sub(r"\s+", " ", html.unescape(str(s.get("name") or ""))).strip()
                if NO_PLACE.match(who) or (cities and town and town.lower() not in cities):
                    continue
                got = who if not street or street.lower() in who.lower() else who + ", " + html.unescape(street)
                return got if not town or town.lower() in got.lower() else got + ", " + town
    return ""


def summary(body):
    found = [plain(m[2]) for m in META.finditer(body)]
    return cut(SALES.sub(" ", max((x for x in found if not SITE.search(x)), key=len, default="")).strip())


def seen_text(body, name, room):
    """What a visitor reads on the page from the event's name on, `room` characters of it."""
    s = plain(re.sub(r"(?s)<(script|style|noscript|svg|nav|footer|header)\b.*?</\1>", " ", body))
    at = [m.start() for m in re.finditer(re.escape(name[:40]), s, re.I)]
    return cut(SALES.sub(" ", s[at[-1] if room > 300 and len(at) > 1 and len(s) - at[-1] > 300 else at[0]:][:room * 2]).strip(), room) if at else ""


class Pages:
    """The pages the weekly truth check saved. `rows` is the week, so a page that lists many of them is known as a list."""

    def __init__(self, cache=None, rows=()):
        if cache is None:
            try:
                cache = json.load(open(CACHE, encoding="utf-8"))
            except (OSError, ValueError):
                cache = {}
        self.cache = cache
        self._site = None
        names = collections.defaultdict(set)
        for r in rows:
            names[r.get("url")].add(r.get("name"))
        self.lists = {u for u, n in names.items() if len(n) >= 3}

    def _shared(self, host, text):
        if self._site is None:
            self._site = collections.Counter()
            for u, c in self.cache.items():
                h = urlparse(u).netloc
                for t in {plain(m[2])[:120] for m in META.finditer((c.get("html") or "")[:60_000])}:
                    self._site[(h, t)] += 1
        return self._site[(host, text[:120])] >= 3

    def text(self, e):
        u, name = e.get("url") or "", e.get("name") or ""
        body = fix_letters((self.cache.get(u) or {}).get("html") or "")
        if not body or not name:
            return ""
        if u in self.lists:
            t = seen_text(body, name, 150)
            when = [m.start() for m in WHEN.finditer(t)]
            if len(when) > 1:  # the next card begins: leave its date and its title
                t = t[:when[1]].rstrip(" .").rsplit(". ", 1)[0] + "."
            return t if len(t) > len(name) + 12 else ""
        t = from_page(body, name, (e.get("date") or "")[:10])
        m = summary(body)
        if len(m) > len(t) and (_words(m) & _words(name) or not self._shared(urlparse(u).netloc, m) and _words(name) & _words(u.replace("-", " "))):
            t = m
        if len(t) < 300 and "facebook.com" not in u:
            s = seen_text(body, name, LONGEST)
            t = s if len(s) > len(t) + 120 else t
        return t if len(t) >= SHORTEST else ""


def selftest():
    eb = '<script type="application/ld+json">{"@type":"Event","name":"Shrek Drag Brunch","startDate":"2027-01-03T14:00:00-06:00","description":"%s"}</script>'
    long = "The Widow Von Du hosts a drag brunch that takes the fairytale world into the gutter. All sales are final. Doors open at 1 pm."
    two = '<script type="application/ld+json">[{"@type":"Event","name":"Bryan Callen","startDate":"2027-01-03","description":"%s"},{"@type":"Event","name":"Shrek Drag Brunch","startDate":"2027-01-03","description":"%s"}]</script>' % ("x" * 90, long)
    meta = '<meta name="description" content="Oklahoma\'s home of live music, eight nights a week, right on Main Street in downtown Tulsa.">'
    club = ('<script type="application/ld+json">{"@type":"Event","name":"Bryan Callen","startDate":"2027-01-04T01:30:00Z","description":"Doors open an hour before each of the shows."}</script>'
            "<nav>Home Calendar</nav><h1>Bryan Callen</h1><p>7:30 PM Show. " + "He played Coach Mellor on The Goldbergs and Schooled, and got his start on MADtv. " * 3 + "</p>")
    cards = "<div>Yacht Kings</div><div>Wed, Dec 30 | 8:00 PM</div><div>21+ | Free Show</div><div>Riffs</div><div>Rusty Meyers</div><div>Thu, Dec 31 | 8:00 PM</div><div>Track 5</div>"
    P = Pages({"club": {"html": club}, "list": {"html": cards}, "a": {"html": eb % long}, "b": {"html": two}, **{"https://s.com/%d" % i: {"html": meta} for i in range(4)},
               "https://c.com/1": {"html": '<meta name="description" content="Hangover Ball featuring Cody Canada, Wyatt Flores and John Fullbright. No refunds. No re-entry.">'},
               "m": {"html": '__APOLLO_STATE__ {"description":"Bring a dish that feeds eight, and a copy of the recipe if you have one. Everyone eats together at noon."}'}},
              rows=[{"url": "list", "name": n} for n in ("Yacht Kings", "Rusty Meyers", "Zodiac")])
    row = lambda u, n="Shrek Drag Brunch", d="2027-01-03": {"url": u, "name": n, "date": d}
    tests = [("the page's own description", "Widow Von Du" in P.text(row("a"))),
             ("without the sale terms", "final" not in P.text(row("a"))),
             ("not another day's", P.text(row("a", d="2027-01-10")) == ""),
             ("the right one of two", P.text(row("b")).startswith("The Widow")),
             ("a summary the whole site shares is skipped", P.text(row("https://s.com/1", "Yacht Kings")) == ""),
             ("a summary of its own is used", P.text(row("https://c.com/1", "Hangover Ball 2027")) == "Hangover Ball featuring Cody Canada, Wyatt Flores and John Fullbright."),
             ("a Meetup's own text", P.text(row("m", "Potluck")).startswith("Bring a dish")),
             ("who the comic is, from the page itself, on the right evening", "MADtv" in P.text(row("club", "Bryan Callen"))),
             ("a list gives only the words beside ours", P.text(row("list", "Yacht Kings")) == "Yacht Kings. Wed, Dec 30 | 8:00 PM. 21+ | Free Show. Riffs."),
             ("letters read in the wrong alphabet", fix_letters("Shrek\u00e2\u0080\u0099s caf\u00c3\u00a9") == "Shrek\u2019s caf\u00e9" and fix_letters("caf\u00e9") == "caf\u00e9"),
             ("no page, no text", P.text(row("nowhere")) == "")]
    for name, ok in tests:
        if not ok:
            print("WRONG", name)
    print("own_page selftest: %d of %d right" % (sum(ok for _, ok in tests), len(tests)))
    return 0 if all(ok for _, ok in tests) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(selftest())
