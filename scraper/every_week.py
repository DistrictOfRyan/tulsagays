"""Which regular nights are still on, read from the bars and groups themselves.

data/every_week.json is the one list of them. Each night keeps where it is said (the venue's account or page) and the exact
words; refresh() reads them all again and moves 'seen', the last day the words were there. Three things use it, so they
can't disagree: the week's rows (scraper/recurring.py), the page and the pinned slides (tools/gen_every_week.py).

Until 2026-12-30 the week's rows came from a table nothing ever read again. A row somebody typed for June 1 vouched for that
night in December, so a Thursday show Club Majestic last named in October was still promised every week, an hour early.

    python scraper/every_week.py              read every source again and say what is gone
    python scraper/every_week.py --selftest
"""
import concurrent.futures as cf
import html
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

DATA = os.path.join(config.PROJECT_DIR, "data", "every_week.json")
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHLY = {"1st": "First", "2nd": "Second", "3rd": "Third", "4th": "Fourth", "last": "Last", "month": "One", "1st+3rd": "First and third"}
KEEP = {"weekly": 24, "most": 24, "some": 45}   # days a night stays in the guide after its venue last said it; a monthly one 62
KEEP_FACT = 45
DATED = 15   # a weekly night is a dated row of the week only when it was announced this recently (monthly: 45)
HOLIDAYS = ((12, 24), (12, 25), (12, 31), (1, 1))   # bars drop or replace the weekly night on these


def load():
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ reading the sources again

def flat(s):
    """Letters and digits only, so a dash, a curly quote, an emoji or a line break between two words never decides."""
    s = "".join(c for c in unicodedata.normalize("NFKD", html.unescape(html.unescape(s or ""))) if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", " ", s.lower()).strip()


def stands(say, text):
    """Every word group is in the text, in its source or once the tags are taken out."""
    a, b = flat(text), flat(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", text or "")))
    want = [flat(w) for w in ([say] if isinstance(say, str) else say)]
    return bool(want) and all(want) and (all(w in a for w in want) or all(w in b for w in want))


def read_page(url):
    # one public Instagram post shows its words to a link preview; a browser gets an empty page and a sign-in box
    ours = re.search(r"instagram\.com/(?:p|reel)/", url)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "tulsagays.com fact check/1.0" if ours else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
        return pdf_words(raw) if raw.lstrip()[:5] == b"%PDF-" else raw.decode("utf-8", "replace")
    except Exception as ex:  # noqa: BLE001
        print(f"[every-week] not read: {url} ({str(ex)[:80]})")
        return None


def pdf_words(raw):
    """The words of a PDF: a law as signed, a state notice (2026-12-31: an article had told a law backwards; its text is a PDF)."""
    import io
    from pypdf import PdfReader
    return html.escape("\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages))


def read_account(handle):
    """[(day posted, in Tulsa, words)], newest first, through Meta's own API with the page's key."""
    with open(os.path.join(config.PROJECT_DIR, "meta_api_config.json"), encoding="utf-8") as f:
        me = json.load(f)["instagram_business_account_id"]
    fields = f"business_discovery.username({handle}){{media.limit(60){{caption,timestamp}}}}"
    q = urllib.parse.urlencode({"fields": fields, "access_token": config.TULSAGAYS_PAGE_ACCESS_TOKEN})
    try:
        with urllib.request.urlopen(f"https://graph.facebook.com/v25.0/{me}?{q}", timeout=60) as r:
            posts = json.load(r)["business_discovery"]["media"]["data"]
    except Exception as ex:  # noqa: BLE001
        print(f"[every-week] not read: @{handle} ({re.sub(r'EAA[A-Za-z0-9]+', '***', str(ex))[:80]})")
        return None
    day = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z").astimezone(timezone(timedelta(hours=-6))).date()
    return [(day(p["timestamp"]), p.get("caption") or "") for p in posts]


def claims(doc):
    """Every dict that names a place and the words to look for there."""
    for n in doc["nights"]:
        yield n["name"], n["proof"]
        for k in ("who", "cost", "tip"):
            if n.get(k):
                yield n["name"], n[k]
    for r in doc["rides"]:
        yield r["h"], r


def refresh(doc, today=None, page=read_page, account=read_account):
    """Move every claim's 'seen' to the last day its words were there. A source that doesn't open changes nothing."""
    today = today or date.today()
    at = {c["at"] for _, c in claims(doc)}
    with cf.ThreadPoolExecutor(8) as pool:
        got = dict(zip(sorted(at), pool.map(lambda a: account(a[3:]) if a.startswith("ig:") else page(a), sorted(at))))
    lost = []
    for name, c in claims(doc):
        src = got[c["at"]]
        if src is None:
            continue
        if c["at"].startswith("ig:"):
            hit = max((d for d, words in src if stands(c["say"], words)), default=None)
        else:
            hit = today if stands(c["say"], src) else None
        if hit:
            c["seen"] = max(hit.isoformat(), c.get("seen") or "")
        else:
            lost.append(f"{name}: {c['say']!r} not at {c['at']}")
    doc["checked"] = today.isoformat()
    return lost


# ------------------------------------------------------------------ what may be printed

def fresh(c, days, today):
    try:
        return bool(c) and 0 <= (today - date.fromisoformat(c.get("seen") or "")).days <= days
    except ValueError:
        return False


def begun(n, today):
    """A season with a "from" day (a watch party) shows from six days before its first night, never earlier."""
    return not n.get("from") or date.fromisoformat(n["from"]) <= today + timedelta(days=6)


def minutes(t):
    """'7pm' -> 1140; no hour given sorts last."""
    m = re.match(r"(\d{1,2})(?::(\d\d))?([ap])m", t)
    return 9999 if not m else (int(m[1]) % 12 + (12 if m[3] == "p" else 0)) * 60 + int(m[2] or 0)


def nights(today=None, doc=None):
    """Nights still announced, by weekday, earliest first."""
    today, doc = today or date.today(), doc or load()
    out = {d: [] for d in DAYS}
    for n in doc["nights"]:
        if not fresh(n["proof"], KEEP.get(n["freq"], 62), today) or not begun(n, today):
            continue
        place, street, url = doc["places"][n["place"]] if isinstance(n["place"], str) else n["place"]
        fact = {k: n[k]["text"] if fresh(n.get(k), KEEP_FACT, today) else "" for k in ("who", "cost", "tip")}
        every = (f"{MONTHLY[n['freq']]} {n['day']} {'a' if n['freq'] == 'month' else 'of the'} month" if n["freq"] in MONTHLY else
                 {"weekly": "Every ", "most": "Most ", "some": "Some "}[n["freq"]] + n["day"] + ("" if n["freq"] == "weekly" else "s"))
        out[n["day"]].append(dict(fact, brief=fact["tip"] and n["tip"].get("brief", ""), name=n["name"], start=n["start"], time=n["time"], every=every, freq=n["freq"], place=place, street=street, url=url,
                                  slide=n.get("slide", True), drag=bool(n.get("drag")), seen=date.fromisoformat(n["proof"]["seen"])))
    for rows in out.values():
        rows.sort(key=lambda r: (minutes(r["start"]), r["name"]))
    return out


def rides(today=None, doc=None, slides=False):
    """How to get there and home. A row with "slide": false stays off the pinned slides."""
    today, doc = today or date.today(), doc or load()
    return [r for r in doc["rides"] if fresh(r, 62, today) and not (slides and r.get("slide") is False)]


def last_said(name, doc=None):
    """(the day the night was last announced, where), or (None, None) when it isn't in the list or was never seen."""
    for n in (doc or load())["nights"]:
        if n["name"] == name and n["proof"].get("seen"):
            return date.fromisoformat(n["proof"]["seen"]), n["proof"]["at"]
    return None, None


def holidays_on(day, seen, today):
    """How many of the night's own weekdays since `seen` were holidays. In 2026 Christmas Eve and New Year's Eve were both
    Thursdays, so Club Majestic's Thursday show went 20 days unannounced without missing a single regular week."""
    return sum(1 for i in range((today - seen).days) for d in [seen + timedelta(days=i)] if (d.month, d.day) in HOLIDAYS and DAYS[d.weekday()] == day)


def on_this_week(name, today=None, doc=None):
    """May this night be a dated row of the week? Only when its venue announced it lately; a holiday on the night's own
    weekday doesn't count against it. -> (yes, seen, where)"""
    today, doc = today or date.today(), doc or load()
    night = next((n for n in doc["nights"] if n["name"] == name), {})
    seen, at = last_said(name, doc)
    if not seen:
        return False, seen, at
    room = DATED + 7 * holidays_on(night.get("day"), seen, today) if night.get("freq") in KEEP else 45
    return (today - seen).days <= room, seen, at


def write_doc(doc):
    """One night, one claim a line, so a change in git shows what changed."""
    one = lambda x: json.dumps(x, ensure_ascii=False)
    night = lambda n: "  {" + ", ".join(f'"{k}": {one(v)}' for k, v in n.items() if not isinstance(v, dict)) + "".join(f',\n   "{k}": {one(v)}' for k, v in n.items() if isinstance(v, dict)) + "}"
    text = ('{\n "about": ' + one(doc["about"]) + ',\n "checked": ' + one(doc["checked"]) + ',\n "places": {\n' + ",\n".join(f'  "{k}": {one(v)}' for k, v in doc["places"].items())
            + '\n },\n "nights": [\n' + ",\n".join(night(n) for n in doc["nights"]) + '\n ],\n "rides": [\n' + ",\n".join("  " + one(r) for r in doc["rides"]) + "\n ]\n}\n")
    assert json.loads(text) == doc
    with open(DATA + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(DATA + ".tmp", DATA)


def selftest():
    say = lambda words, at="ig:bar", **k: dict({"at": at, "say": words, "text": k.pop("text", "")}, **k)
    base = dict(day="Monday", freq="weekly", start="7pm", time="7pm", place=["Bar", "1 St", "https://bar.example"])
    doc = {"about": "", "checked": "", "places": {}, "rides": [], "nights": [
        dict(base, name="On", proof=say("Movie Night"), tip=say("$5 wells", text="$5 wells")),
        dict(base, name="Stopped", proof=say("Old Night")),
        dict(base, name="Both words", start="5pm", proof=say(["Monday", "Show 11pm"])),
        dict(base, name="Monthly", freq="1st", proof=say("Monthly do")),
        dict(base, name="On a page", proof=say("every Monday", at="https://a.example/")),
        dict(base, name="Page that won't open", proof=say("x", at="https://down.example/", seen="2026-12-20"))]}
    posts = [(date(2026, 12, 28), "MONDAY: Movie Night 7!"), (date(2026, 12, 21), "Monday! Doors 9 • Show 11PM"), (date(2026, 11, 10), "Old   night & Monthly-Do, $5 WELLS")]
    lost = refresh(doc, date(2026, 12, 30), page=lambda u: "<p>We meet <b>every</b> Monday</p>" if "a.example" in u else None, account=lambda h: posts)
    got = [r["name"] for r in nights(date(2026, 12, 30), doc)["Monday"]]
    assert got == ["Both words", "Monthly", "On", "On a page", "Page that won't open"], got
    assert not lost, lost
    on = next(r for r in nights(date(2026, 12, 30), doc)["Monday"] if r["name"] == "On")
    assert on["tip"] == "" and on["seen"] == date(2026, 12, 28), on      # a price last said 50 days ago is not printed
    assert not nights(date(2027, 3, 30), doc)["Monday"], "nothing stays for ever"
    assert refresh(doc, date(2026, 12, 31), page=lambda u: "<p>closed</p>", account=lambda h: [])  # words gone are reported
    assert on_this_week("On", date(2027, 1, 4), doc)[0] and not on_this_week("On", date(2027, 1, 14), doc)[0]
    # Christmas Eve and New Year's Eve were both Thursdays: the Thursday show, last announced on December 15, is on again on January 7
    thu = {"about": "", "checked": "", "places": {}, "rides": [], "nights": [dict(base, name="Thursday show", day="Thursday", proof=say("x", seen="2026-12-15")), dict(base, name="Friday show", day="Friday", proof=say("x", seen="2026-12-10"))]}
    assert on_this_week("Thursday show", date(2027, 1, 4), thu)[0] and not on_this_week("Thursday show", date(2027, 1, 14), thu)[0]
    assert holidays_on("Friday", date(2026, 12, 10), date(2027, 1, 4)) == 2 and on_this_week("Friday show", date(2027, 1, 4), thu)[0]
    assert holidays_on("Monday", date(2026, 12, 10), date(2027, 1, 4)) == 0
    race = {"about": "", "checked": "", "places": {}, "rides": [], "nights": [dict(base, **{"from": "2027-01-08"}, name="Season", day="Friday", proof=say("x", seen="2026-12-30")),
                                                                              dict(base, name="Twice", day="Wednesday", freq="1st+3rd", proof=say("x", seen="2026-12-16"))]}
    assert not nights(date(2027, 1, 1), race)["Friday"] and nights(date(2027, 1, 2), race)["Friday"], "a season shows from six days before it starts"
    assert nights(date(2027, 1, 5), race)["Wednesday"][0]["every"] == "First and third Wednesday of the month"
    assert on_this_week("Monthly", date(2026, 12, 20), doc)[0] and not on_this_week("Nobody", date(2026, 12, 30), doc)[0]
    real = load()
    assert all(n["day"] in DAYS and (n["freq"] in KEEP or n["freq"] in MONTHLY) and (minutes(n["start"]) < 1440 or n["freq"] == "month") for n in real["nights"])
    assert not re.search("[\u2014\u2013]", json.dumps([[n["name"], n["time"]] + [n[k]["text"] for k in ("who", "cost", "tip") if n.get(k)] for n in real["nights"]] + [r["text"] for r in real["rides"]], ensure_ascii=False))
    print("every_week selftest OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        d = load()
        for line in refresh(d):
            print("gone or changed:", line)
        write_doc(d)
        print(sum(map(len, nights(doc=d).values())), "of", len(d["nights"]), "nights still announced")
