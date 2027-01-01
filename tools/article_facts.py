"""No fact in an article without a page that says it (2026-12-31).

By December this site had put the Tulsa Eagle in the wrong neighborhood in 47 places and given its name a made-up history: new articles were written from
memory and from the old ones. So an article that is new or reworked brings a fact sheet, data/article_facts/SLUG.json, one row per fact:

    {"claim": "opens at 2pm", "url": "https://...", "words": "Open daily 2 PM"}          claim: as the article prints it. words: as that page prints it
    {"claim": "karaoke at 9", "ig": "tulsaeagle", "words": "Karaoke at 9PM"}             a venue's own post (its last 60 are read through Meta's API)
    {"claim": "21+", "with": "Majestic", "url": ..., "words": ...}                       only where "Majestic" stands in the same paragraph, heading or title
    {"claim": "Pearl District", "with": "Eagle", "url": "https://nominatim.openstreetmap.org/reverse?lat=36.1564540&lon=-95.9738725&format=jsonv2", "words": "Pearl District"}   the map
    {"claim": "Give yourself 20 minutes", "advice": true}                                advice with a number in it; never a time, price, date or address
    {"claim": ..., "url": ..., "words": ..., "by_hand": "2026-12-31, in the browser"}    the page refuses scripts; five of these at most
    {"claim": "never weekly", "ig": ..., "words": ..., "same": "all 60 posts read, two shows"}   the words prove it in another way (a never, a PM written as an emoji); five at most

A regular night of data/every_week.json (read again at the venue every week) needs no row: its day, hour and price are backed where the article names it
next to its venue, and stop being backed the week the list changes. _shared.json holds what many articles say (addresses, doors, hours). _older.json names the articles from before this rule; take one off when it gets a sheet.

    python tools/article_facts.py docs/blog/SLUG.html --list    the sentences that still need a page; opens nothing
    python tools/article_facts.py docs/blog/SLUG.html           the same, then opens every page in the sheet and looks for its words, then a second reader
    python tools/article_facts.py --sheets                      every article: has a sheet or is an older one, and no sentence is left (opens nothing)
    python tools/article_facts.py --selftest
"""
import concurrent.futures as cf
import datetime as dt
import glob
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scraper import every_week as E  # noqa: E402
from scraper.every_week import flat, read_account, read_page, stands  # noqa: E402

SHEETS = os.path.join(ROOT, "data", "article_facts")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
ORDER = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
COUNT = {w: i for i, w in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}
DAY = r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day"
WORDS = [
    r"Arts District|Pearl District|Blue Dome|East Village|Deco District|Kendall[- ]Whittier|Brookside|Cherry Street|Greenwood|Riverview|Midtown",   # where
    r"\b(?:oldest|longest[- ]running|largest|biggest|founded|established|opened in|started in|named (?:after|for)|owned by|co-?owned|chain|award|the only (?:gay|queer|lesbian|lgbt\w*|drag|leather))\b",   # records
    rf"\b(?:every|each|most) {DAY}s?\b|\b{DAY}s\b|\b(?:weekly|nightly|monthly)\b",   # how often
    r"\b(?:laws?|bills?|ban(?:s|ned)?|illegal|legal|statutes?|ordinances?|nondiscrimination|protected class)\b",   # the law
]


def tokens(s):
    """Hours, prices, dates and numbers in one spelling: 8pm = 8:00 PM = 20:00, 1st = first, $10 = 10.00."""
    s = html.unescape(s or "").lower().replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
    s = re.sub(r"\bnoon\b", "12pm", re.sub(r"\bmidnight\b", "12am", s))
    s = re.sub(r"\b(\d{1,2}(?::\d\d)?)(\s*(?:-|to|until|till|and)\s*)(\d{1,2}(?::\d\d)?)\s*([ap])\.?\s?m\b", r"\1\4m\2\3\4m", s)
    s = re.sub(r"\b(\d{1,2}(?::\d\d)?)(\s*-\s*)(\d{1,2}(?::\d\d)?)([ap])\b(?!\.?\s?m)", r"\1\4m\2\3\4m", s)   # "Mon - Thur 4-9p"
    out = set()

    def hour(m):
        out.add(f"{int(m[1]) % 12 + (12 if m[3] == 'p' else 0):02d}:{m[2] or '00'}")
        return " "

    def date(m):
        out.add(f"{m[1][:3]} {int(m[2])}")
        return " "
    s = re.sub(r"\b(0?[1-9]|1[0-2])/(0?[1-9]|[12]\d|3[01])/(20\d\d)\b", lambda m: out.update((f"{MONTHS[int(m[1]) - 1]} {int(m[2])}", m[3])) or " ", s)   # a date as the state writes it: 05/12/2026
    s = re.sub(r"\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?\s?m\b\.?", hour, s)
    s = re.sub(rf"\b({'|'.join(MONTHS)})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", date, s)
    s = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", lambda m: out.add(f"{int(m[1]):02d}:{m[2]}") or " ", s)
    s = re.sub(rf"\b({'|'.join(ORDER)})\s+(?=(?:and |or |{'|'.join(ORDER)}|{DAY.lower()}|street|friday))", lambda m: f"{ORDER[m[1]]} ", s)
    s = re.sub(rf"\b({'|'.join(COUNT)})\s+(?=(?:\w+ )?(?:bars|clubs|venues|churches|blocks|miles|years|nights|shows|groups|rooms|floors|minutes)\b)", lambda m: f"{COUNT[m[1]]} ", s)
    for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s.replace("route 66", " ")):
        n = n.replace(",", "").rstrip(".")
        n = re.sub(r"\.0+$", "", n)
        out.add(n.lstrip("0") or "0")
    # the site's own years need no page ("checked in December 2026"). Counted from the current year, "2026" became a claim in 15 sentences at
    # midnight on New Year's Eve, and every publish would have stopped (2027-01-01)
    return out - {str(y) for y in range(2026, dt.date.today().year + 2)}


# tools/photo_credits.py checks the name and the licence
CREDIT = r"(?:Photo|Picture): [^/]{2,60} / (?:CC0|CC BY(?:-SA)? \d\.\d) \(Wikimedia Commons\)[.,]?"


def passages(h):
    """(sentence, everything it stands next to), the preview lines last. Blocks our own tools write, menus, footers and code are left out."""
    title = " ".join(re.findall(r"(?s)<title>(.*?)</title>", h))
    shown = dict.fromkeys(re.sub(r"\s+", " ", html.unescape(m)).strip() for t in re.findall(r'<meta[^>]+(?:name|property)="(?:og:|twitter:)?description"[^>]*>', h) for m in re.findall(r'content="([^"]*)"', t))
    h = re.sub(r"(?s)<!-- ?([A-Z][A-Z0-9-]+):START ?-->.*?<!-- ?\1:END ?-->", " ", h)
    h = re.sub(r"(?s)<head\b.*?</head>|<(script|style|nav|footer|header|noscript)\b.*?</\1>|<!--.*?-->", " ", h)
    out, head = [], ""
    for m in re.finditer(r"(?s)<(h[1-6]|p|li|td|th|dt|dd|figcaption|summary|blockquote|div)\b[^>]*>((?:(?!<(?:h[1-6]|p|li|td|th|dt|dd|figcaption|summary|blockquote|div)\b).)*?)</\1>", h):
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m[2]))).strip()
        if not t:
            continue
        if m[1][0] == "h":
            head = t
        for s in re.split(r"(?<=[.!?])[\"\u201d]?\s+(?=[A-Z0-9\"\u201c$@])", re.sub(rf"^{CREDIT}\s*", "", t)):   # "G. Edward Johnson" is one name, not two sentences
            if s.strip():
                out.append((s.strip(), flat(" ".join((title, head, t)))))
    for d in shown:   # what a search result or a shared link shows (2026-12-31: the Eagle's preview still promised Friday drag)
        out += [(s.strip(), flat(f"{title} {d}")) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$@])", d)]
    return out


def nights(doc=None):
    """The regular nights as backing: [(venue word, words that name the night, its hours and prices, how often)]."""
    doc = doc or E.load()
    out = []
    for n in doc["nights"]:
        place = doc["places"][n["place"]][0] if isinstance(n["place"], str) else n["place"][0]
        said = " ".join([n["start"], n["time"]] + [n[k]["text"] for k in ("cost", "tip", "who") if n.get(k)])
        names = [w for w in flat(re.sub(rf"(?i)\b(?:{DAY}s?|night|party|tulsa|eagle|the|at|and)\b", " ", n["name"])).split() if len(w) > 3]
        d, nth = n["day"], {"1st+3rd": {"1", "3"}, "last": set()}.get(n["freq"], tokens(n["freq"]))
        often = {"weekly": [f"{d}s", f"every {d}", f"each {d}", f"every {d}s", "weekly"], "most": [f"{d}s", f"most {d}s", f"most {d}"]}.get(n["freq"], ["monthly"])
        out.append((flat(re.sub(r"(?i)\b(?:tulsa|club|cafe|the)\b", " ", place)), names + (["drag"] if n.get("drag") else []), tokens(said) | nth, [flat(o) for o in often]))
    return out


def left(s, near, rows, regular=()):
    """What this sentence says that no row backs."""
    if s.endswith("?") or "min read" in s or re.fullmatch(r"\w+ \d+, \d{4}\W+Tulsa Gays", s) or re.fullmatch(CREDIT, s):
        return []
    s = re.sub(r"(?i)\b(?:this )?weekly (?=(?:events?|guide|page|post|calendar|list|newsletter)\b)", "", s)   # our own pages
    mine = [r for r in rows if flat(r["claim"]) in flat(s) and flat(r.get("with", "")) in near]
    have, said = set().union(*(tokens(r["claim"]) for r in mine)) if mine else set(), " | ".join(flat(r["claim"]) for r in mine)
    for venue, names, nums, often in regular:
        if venue in near and any(w in flat(s).split() for w in names):
            have, said = have | nums, " | ".join([said, *often])
    return sorted(t for t in tokens(s) if t not in have) + list(dict.fromkeys(m for pat in WORDS for m in re.findall(pat, s, re.I) if flat(m) not in said))


def bad_rows(rows):
    out = []
    for r in rows:
        if r.get("advice"):
            if re.search(r"\d\s*[ap]\.?m\b|\$|\d(?:st|nd|rd|th) |\b[NSEW]\.? \d", r["claim"], re.I) or any(re.search(p, r["claim"], re.I) for p in WORDS):
                out.append(f"not advice, it needs a page: {r['claim']}")
        elif not (r.get("url") or r.get("ig")) or not r.get("words"):
            out.append(f"no page or no words: {r['claim']}")
        else:
            words = r["words"] if isinstance(r["words"], str) else " . ".join(r["words"])
            more = tokens(r["claim"]) - tokens(words)
            if more and not r.get("same"):
                out.append(f"the page's words don't have {', '.join(sorted(more))}: \"{r['claim']}\" from \"{words}\"")
    for k in ("by_hand", "same"):
        n = sum(bool(r.get(k)) for r in rows)
        if n > 5:
            out.append(f'{n} rows with "{k}", five at most')
    return out


def open_page(url):
    if "nominatim.openstreetmap.org" not in url:   # the map's own rule: say who asks, one question a second
        return read_page(url)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "tulsagays.com fact check/1.0"}), timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as ex:  # noqa: BLE001
        return print(f"not read: {url} ({str(ex)[:80]})")


def not_there(rows, page=open_page, account=read_account, draw=None):
    """Rows whose words are not on their page today. A page that a script reads empty is opened in a browser once."""
    rows = [r for r in rows if not r.get("advice") and not r.get("by_hand")]
    igs, sites = sorted({r["ig"] for r in rows if r.get("ig")}), {}
    for u in sorted({r["url"] for r in rows if r.get("url")}):
        sites.setdefault(re.sub(r"^https?://(?:www\.)?", "", u).split("/")[0], []).append(u)

    def one_site(us):   # one page of a site after the other, a second apart
        got = {}
        for i, u in enumerate(us):
            time.sleep(1.1 if i and page is open_page else 0)
            got[u] = page(u)
        return got
    with cf.ThreadPoolExecutor(8) as pool:
        text, posts = {u: x for d in pool.map(one_site, sites.values()) for u, x in d.items()}, dict(zip(igs, pool.map(account, igs)))
    out = []
    for r in rows:
        if r.get("ig"):
            ok = all(any(stands(w, c) for _, c in posts[r["ig"]] or []) for w in ([r["words"]] if isinstance(r["words"], str) else r["words"]))
        else:
            ok = stands(r["words"], text[r["url"]] or "")
            if not ok and draw:
                text[r["url"]] = (text[r["url"]] or "") + "\n" + (draw(r["url"]) or "")
                ok = stands(r["words"], text[r["url"]])
        if not ok:
            out.append(f"not on {r.get('url') or '@' + r['ig']}: \"{r['words']}\"")
    return out


def rendered(url):
    from scraper import calendar_reader as C
    try:
        p = C.render(url)
        return getattr(p, "text", None) or (p if isinstance(p, str) else "")
    except Exception as ex:  # noqa: BLE001
        return print(f"not opened in a browser: {url} ({str(ex)[:80]})")


def seal(r):
    return hashlib.sha1(json.dumps([r["claim"], r.get("words")], ensure_ascii=False).encode()).hexdigest()[:8]


def doubts(got, n):
    """{line number: why}. It sometimes lists a line only to say that it's fine (2026-12-31: "115 W 5th St": no issue); that's no doubt."""
    fine = r"(?i)\b(?:no (?:real )?issues?|no problem|(?:so|is|are|it's|support(?:s|ed) it,?) fine)\b"
    return {int(m[1]): m[2].strip() for m in re.finditer(r"(?m)^\W*(\d+)\W+(.+)$", got) if int(m[1]) < n and not re.search(fine, m[2])}


def second_reader(rows):
    """Another model reads claim beside words. It names the rows where the article says more than its page. A row it let pass is sealed ("ok") and is
    asked again only when its claim or its words change."""
    from content.generator import _call_claude_cli
    ask = [r for r in rows if not r.get("advice") and not r.get("same") and r.get("ok") != seal(r)]
    if not ask:
        return []
    lines = "\n".join(f"{i}. ARTICLE: {r['claim']} | PAGE: {r['words'] if isinstance(r['words'], str) else ' ... '.join(r['words'])}" for i, r in enumerate(ask))
    got = _call_claude_cli(lines, system_prompt="Each line has words from a city guide article and the words of the page they rest on. Name only the lines where the ARTICLE words claim something the PAGE words "
                           "don't say or contradict (another number, place, day, price, or a stronger claim). Different wording, abbreviations and 8pm for 8:00 PM are fine. Answer with one line each: NUMBER: why, "
                           "in under 15 words. If all lines are fine answer OK.", model="sonnet", timeout=240) or ""
    if not got.strip():
        return ["the second reader didn't answer, run it again"]
    doubt = doubts(got, len(ask))
    for i, r in enumerate(ask):
        if i not in doubt:
            r["ok"] = seal(r)
    return [f"second reader: \"{ask[i]['claim']}\": {why}" for i, why in doubt.items()]


def load(name):
    p = os.path.join(SHEETS, name + ".json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def slug(p):
    return os.path.splitext(os.path.basename(p))[0]


def look(p, say=print):
    rows, regular = (load(slug(p)) or []) + (load("_shared") or []), nights()
    n = 0
    for s, near in dict.fromkeys(passages(open(p, encoding="utf-8").read())):
        gap = left(s, near, rows, regular)
        if gap:
            n += 1
            say(f"  needs a page [{', '.join(gap)}]: {s[:300]}")
    return n


def main(argv):
    if "--sheets" in argv:
        older, bad = set(load("_older") or []), 0
        arts = [p for p in sorted(glob.glob(os.path.join(ROOT, "docs", "blog", "*.html"))) if slug(p) != "index" and 'http-equiv="refresh"' not in open(p, encoding="utf-8").read(4000)]
        for p in arts:
            if load(slug(p)) is None:
                if slug(p) not in older:
                    bad += 1
                    print(f"{slug(p)}: a new article without a fact sheet")
                continue
            n = look(p, say=lambda m: print(f"{slug(p)}:{m}")) + len(bad_rows(load(slug(p))))
            bad += n
        have = sum(load(slug(p)) is not None for p in arts)
        print(f"article facts: {'OK' if not bad else str(bad) + ' to fix'}, {have} of {len(arts)} articles have a sheet, {len(older)} older ones wait for theirs")
        return 1 if bad else 0
    p = next(a for a in argv if a.endswith(".html"))
    rows = load(slug(p)) or []
    n, bad = look(p), bad_rows(rows)
    if "--list" not in argv and not n and not bad:
        used = rows + [r for r in load("_shared") or [] if any(flat(r["claim"]) in flat(s) and flat(r.get("with", "")) in near for s, near in passages(open(p, encoding="utf-8").read()))]
        bad = not_there(used, draw=rendered) + second_reader(rows)
        if rows:
            for r in rows if not bad else []:
                if not r.get("advice"):
                    r["read"] = dt.date.today().isoformat()
            with open(os.path.join(SHEETS, slug(p) + ".json"), "w", encoding="utf-8", newline="\n") as f:
                f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n")
    for b in bad:
        print("  " + b)
    print(f"{slug(p)}: " + (f"{n} sentences need a page, {len(bad)} rows to fix" if n or bad else f"OK, {len(rows)} facts" + (", sheet complete" if "--list" in argv else ", every page opened and says so")))
    return 1 if n or bad else 0


def selftest():
    t = lambda s: tokens(s)
    week = {"places": {"eagle": ["Tulsa Eagle", "1338 E 3rd St", ""]}, "nights": [{"day": "Tuesday", "freq": "weekly", "start": "9pm", "time": "9pm", "name": "Tuesday Karaoke", "place": "eagle"},
                                                                                  {"day": "Saturday", "freq": "1st+3rd", "start": "3pm", "time": "3pm", "name": "Eagle Bingo", "place": "eagle"}]}
    page = ('<title>Your First Time at the Tulsa Eagle</title><nav><p>Since 1999</p></nav><h2>When to go</h2><p>It opens at 2pm. Karaoke starts at 9 on Tuesdays. Give yourself 20 minutes. Is it 21+?</p>'
            '<!-- THIS-WEEK-AT:START --><p>Friday, 10pm</p><!-- THIS-WEEK-AT:END --><p>Oklahoma\'s oldest leather bar, in the Pearl District.</p>')
    rows = [{"claim": "opens at 2pm", "url": "a", "words": "Open daily 2 PM"}, {"claim": "Karaoke starts at 9 on Tuesdays", "ig": "x", "words": "Tuesday Karaoke 9pm"}, {"claim": "Give yourself 20 minutes", "advice": True},
            {"claim": "Pearl District", "with": "Eagle", "url": "b", "words": "Pearl District"}]
    gaps = [g for s, near in passages(page) for g in left(s, near, rows)]
    tests = {
        "one spelling for an hour": t("8pm") == t("8:00 PM") == t("20:00") == {"20:00"}, "a range's first hour": t("8-10pm") == {"20:00", "22:00"}, "noon": t("noon") == {"12:00"}, "price": t("$10") == t("10.00"),
        "the site's own years": t("checked in December 2026, for 2027") == set() and t("open since 2019") == {"2019"}, "date": t("March 6, 2027") == {"mar 6"}, "ordinal": t("first Saturday") == {"1"} == t("1st Saturday"), "address": t("1338 E 3rd St") == {"1338", "3"}, "a written number": t("four gay bars") == {"4"},
        "only the unproven record is left": gaps == ["oldest"], "a question asks, it doesn't claim": left("Is it 21+?", "", []) == [], "menus and our own blocks are left out": not any("1999" in s or "10pm" in s for s, _ in passages(page)),
        "a line it calls fine is no doubt": doubts("3: Trivial formatting aside, no issue.\n1: matches, so fine; no issue.\n0: Page says private shows; no small dinners.\n2: Page doesn't say the city sets the limit.", 4) == {0: "Page says private shows; no small dinners.", 2: "Page doesn't say the city sets the limit."}, "a photo credit has its own check": left("Photo: Tim Morgan / CC BY-SA 3.0 (Wikimedia Commons).", "", []) == [], "a middle initial in a photo credit": [x for x, _ in passages("<title>T</title><figcaption>Photo: G. Edward Johnson / CC BY 4.0 (Wikimedia Commons). The club in 1927.</figcaption>")] == ["The club in 1927."], "our own weekly page is no claim": left("Check the weekly events guide.", "", []) == [], "the date line": left("July 8, 2026 \u25c7 Tulsa Gays", "", []) == [], "a place needs a page": left("The bar is in the Arts District.", "", []) == ["Arts District"], "the other bar's row doesn't count": left("It is 21+.", flat("Club Majestic"), [{"claim": "21+", "with": "Eagle", "url": "a", "words": "21+"}]) == ["21"],
        "a regular night backs its own day and hour": left("Karaoke starts at 9pm on Tuesdays.", flat("Tulsa Eagle"), [], nights(week)) == [], "but not another hour": left("Karaoke starts at 8pm on Tuesdays.", flat("Tulsa Eagle"), [], nights(week)) == ["20:00"],
        "nor another bar": left("Karaoke starts at 9pm on Tuesdays.", flat("Club Majestic"), [], nights(week)) == ["21:00", "Tuesdays"], "first and third Saturday": left("Bingo at 3pm on the first and third Saturday.", flat("the Eagle"), [], nights(week)) == [],
        "a number the page doesn't have": len(bad_rows([{"claim": "opens at 3pm", "url": "a", "words": "Open daily 2 PM"}])) == 1, "advice can't hide a price": len(bad_rows([{"claim": "Bring $20", "advice": True}])) == 1,
        "a row without a page": len(bad_rows([{"claim": "since 2009"}])) == 1, "good rows": bad_rows([rows[0], rows[2], rows[3], {"claim": "Plan on 21, and bring your ID", "advice": True}]) == [],
        "the words are looked for": not_there(rows, page={"a": "<p>Open daily, 2 PM</p>", "b": "elsewhere"}.get, account=lambda h: [(None, "Tuesday Karaoke 9PM!")]) == ['not on b: "Pearl District"'],
        "a page a script can't read is opened": not_there(rows[3:], page=lambda u: None, draw=lambda u: "in the Pearl District") == [],
    }
    for k, ok in tests.items():
        if not ok:
            print("FAIL", k)
    print(f"article_facts selftest: {sum(tests.values())} of {len(tests)}")
    return 0 if all(tests.values()) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(selftest() if "--selftest" in sys.argv else main(sys.argv[1:]))
