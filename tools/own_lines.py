"""One checked sentence per event, written from the event's own page (2026-12-30).

The owner: "Let's really focus on the content here and try to make it great content that's useful ... if you're living in this town
... are you providing value or are you just showing me about all the activities that happen every week end and I already know about
those things?" That day the site listed 90 events and 44 had no sentence. The slides had one for each, but its writer knew only the
title: "A good chair, Rusty Meyers, and your cute face at Track 5".

So each sentence starts from facts: the event's own page (content/own_page.py), the organizer's text the scraper kept, and what we
checked about a regular night (data/every_week.json). A second reader then has to find every claim in those facts, and a sentence
that fails twice is dropped. An event with nothing to say gets no sentence. The slides, the website, the stories and the five
specials all use the same one (own_line, own_short). A sentence a person wrote after reading the page goes in data/hand_lines.json
and comes first.

  python tools/own_lines.py [--week 2027-W01]    write what is missing into the week's file (Monday's prep, before generate-all)
  python tools/own_lines.py --show               print every sentence next to its facts, change nothing
  python tools/own_lines.py --again              write them all again
  python tools/own_lines.py --selftest
Exit 0 ok (also when no model answers: the old copy stays), 2 when there is no week file.
"""
import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import config  # noqa: E402
from content import own_page  # noqa: E402

SAVED = os.path.join(config.DATA_DIR, "own_lines.json")
HAND = os.path.join(config.DATA_DIR, "hand_lines.json")
LINE, SHORT = (20, 140), (12, 60)
FILLER = re.compile(r"(?i)\b(vibes?|unforgettable|don'?t miss|must[- ]see|elevate[sd]?|immerse|nestled|hidden gem|tapestry|journey|delight(?:ful)?|"
                    r"whether you'?re|look no further|get ready|ultimate|experience|embark|curated|seamless|indulge|treat yourself|magic(?:al)?|unique|"
                    r"power move|something for everyone|good company|people-watching|main character)\b")
PET = re.compile(r"(?i)\b(honey|sugar|darling|baby|sweetheart|sweetie|babe)\b")
NAME = re.compile(r"(?<![.!?:\"“”‘(] )(?<!^)(?<![\w'’])([A-Z][^\W\d_]{3,})")
KNOWN = set("monday tuesday wednesday thursday friday saturday sunday january february march april june july august september october november "
            "december tulsa tulsan tulsans oklahoma oklahomans broadway spanish english america american".split())
WORDS = {2: "two|second|twice|double", 3: "three|third", 4: "four|fourth", 5: "five|fifth", 6: "six|sixth", 7: "seven|seventh", 8: "eight|eighth", 9: "nine|ninth",
         10: "ten|tenth", 12: "twelve|dozen", 20: "twenty", 30: "thirty", 40: "forty", 50: "fifty", 100: "hundred"}
WORDRX = {n: re.compile(r"(?i)\b(?:%s)\b" % w) for n, w in WORDS.items()}

SYSTEM = """You write the one sentence under each event on Tulsa Gays, the weekly LGBTQ+ guide to Tulsa, Oklahoma. The readers live here. They
have seen the bars' regular nights a hundred times, and many of them are a bit shy about going out.

Voice: RuPaul's sass and an Abbott Elementary teacher's mischief, with Dolly Parton's heart. A funny friend who knows what the night is
and is telling you why this one is worth getting dressed for. Never mean about the event, the acts or the crowd.

Hard rules:
0. THE FACT COMES FIRST. Before writing, find the ONE thing in the item that a Tulsan could not guess from the title: who hosts, who
   plays, what the film is about, what you win, what is free, what happens at a set hour, what is different this time. The sentence has
   to carry it, then one witty turn. "Lights low, drink in hand" says nothing. "The Widow Von Du hosts, and nobody leaves that swamp
   clean" says who, and why.
1. Use ONLY facts in the item (title, venue, when, page, notes, regular_night). Never invent a performer, a credit, a price, a prize, a
   time, a theme, a crowd, a room or a history. No number that is not in the item. The page is an advert: take its facts, leave its adjectives.
2. "line": one sentence, or two short ones, 60 to 135 characters. "short": the same fact in at most 58 characters, no wit needed.
3. No em dashes or en dashes, no hashtags, no emoji, at most one "!". None of: vibes, experience, unforgettable, elevate, ultimate,
   unique, magic, "don't miss", "whether you're", "people-watching", "come solo", "power move". No pet names (honey, sugar, baby,
   darling): the page refuses a sentence that has one.
4. Don't repeat the title, don't start with the venue's name, and don't spend the line on the time or the price: the row already shows
   them. "Free" is worth saying.
5. Health, recovery, support groups, meditation, church and memorials: warm and plain. Say what you get and that it's free if the item
   says so. No jokes.
6. Don't tell people to bring, book, reserve, wear or RSVP anything unless the item says so.
7. When the item has nothing beyond its title, place and time, answer with an empty line and an empty short. No filler. When all it has
   is that it's free or an age limit, say just that, plainly: "Free show, 21 and up."
8. "last_time" is what we printed for an earlier date of the same event. Say something else.
9. Every joke once. People read the whole list, so no two lines may lean on the same idea (a wallet that gets the night off, a couch,
   a disco nap, an excuse).

Answer with JSON only: {"lines": [{"i": <the item's i>, "line": "...", "short": "..."}]}, one entry per item, in order."""

CHECK = """You are a strict fact checker for a local events guide. Each item has a SOURCE (everything we know about the event) and what somebody
wrote from it (LINE and SHORT). A wrong fact embarrasses us in front of the venue. A joke does not.

Report a claim only when it is a FACT the source does not state or that it contradicts: who performs or hosts, what they won or did, how
many, where, a price, a prize, what is free, what happens when, what a film is about, what is new or last. Read quotes word by word.
Opinions, jokes, invitations and the plain meaning of the title are fine.

Answer with JSON only: {"checks": [{"i": <item>, "wrong": "<the exact words that have no support, or empty when all is well>"}]}, one entry
per item, in order."""


def fold(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def key(e):
    n = re.sub(r"[^a-z0-9]+", " ", fold(e.get("name"))).strip()
    return "%s|%s|%s" % (n, re.sub(r"[^a-z0-9]+", " ", fold((e.get("venue") or "").split(",")[0])).strip(), fold(e.get("time"))[:8].strip())


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def their_words(e):
    """The organizer's text the scraper kept. Our own enriched copy is not a source, so a field written in that voice is skipped."""
    from tools.home_v2 import is_filler, split_sentences
    from tools.site_list import generator_voice
    out = []
    for f in ("source_description",) + (() if e.get("voice_passed") else ("description",)):
        s = own_page.fix_letters(own_page.plain(e.get(f) or "")) if e.get(f) else ""
        bits = split_sentences(s)
        if len(s) < 25 or any(generator_voice(x) in ("persona", "stock") or is_filler(x) for x in bits):
            continue
        if not any(s[:80] in x for x in out):
            out.append(own_page.cut(s, 700))
    return " ".join(out)


def theirs(text):
    """False for the filler our own pipeline writes when it knows nothing. Such a sentence was kept as the event's source text, so the next
    step read it as the organizer's words ("Freedom Fest is where you go to be around your people", a cheerleading contest; 2026-12-31)."""
    from tools.home_v2 import is_filler, split_sentences
    from tools.site_list import generator_voice
    s = own_page.fix_letters(own_page.plain(text or ""))
    return bool(s.strip()) and not any(generator_voice(x) in ("persona", "stock") or is_filler(x) for x in split_sentences(s))


def regular_night(e, doc=None):
    """What we checked about a night that is on every week (data/every_week.json)."""
    doc = doc if doc is not None else load(os.path.join(config.DATA_DIR, "every_week.json"), {})
    try:
        day = dt.date.fromisoformat(e["date"][:10]).strftime("%A")
    except (KeyError, ValueError):
        return ""
    n, v = fold(e.get("name")), fold(e.get("venue"))
    for x in doc.get("nights") or []:
        at = doc.get("places", {}).get(x["place"], [x["place"]]) if isinstance(x.get("place"), str) else x.get("place") or []
        place = fold(str(at[0] if isinstance(at, list) else at.get("name") if isinstance(at, dict) else at))
        core = re.sub(r"^(the|tulsa eagle|club majestic) ", "", fold(x["name"]))
        if x.get("day") == day and core and core in n and (not v or place.split(",")[0][:12] in v or v[:12] in place):
            return "; ".join(str(x[k]["text"] if isinstance(x[k], dict) else x[k]) for k in ("who", "cost", "tip", "what") if x.get(k))
    return ""


def facts(e, pages, doc=None):
    # who puts it on, when the listing names a group: "'Meditations' by Marcus Aurelius" is a night of the "Feisty and Fifty Book Club for Men
    # and Women over 50", and no text about it said so (2026-12-31)
    group = (e.get("group_name") or "").strip()
    return {k: v for k, v in (("page", pages.text(e)), ("notes", their_words(e)), ("regular_night", regular_night(e, doc)), ("group", group and f'Put on by the group "{group}".')) if v}


def source(e, f):
    return " ".join([e.get("name") or "", e.get("venue") or "", e.get("time") or "", str(e.get("price") or ""), (e.get("date") or "")[8:10]] + list(f.values()))


def problems(e, line, short, src):
    from tools.preflight_post import BANNED_PHRASES
    from tools.site_list import generator_voice
    bad = []
    low = fold(src)
    for what, s, (lo, hi) in (("line", line, LINE), ("short", short, SHORT)):
        if not isinstance(s, str) or not lo <= len(s) <= hi:
            bad.append("%s length %d" % (what, len(s or "")))
            continue
        if re.search("[\u2013\u2014#]|https?:|\u2026$", s) or s.count("!") > 1:
            bad.append(what + " punctuation")
        extra = set(re.findall(r"\d+", s)) - set(re.findall(r"\d+", src))
        have = {n for n, rx in WORDRX.items() if rx.search(src)} | {int(x) for x in re.findall(r"\d+", src) if len(x) < 4}
        extra |= {n for n, rx in WORDRX.items() if rx.search(s)} - have - {len(re.findall(r",", src)) + 1}
        if extra:
            bad.append("%s numbers not in the source: %s" % (what, sorted(map(str, extra))))
        dull = [m[0] for m in [FILLER.search(s)] if m] + [p for p in BANNED_PHRASES if p.lower() in s.lower()] + {"stock": ["a stock phrase"], "persona": ["a pet name"]}.get(generator_voice(s), [])
        if dull:
            bad.append("%s filler: %s" % (what, dull[0]))
        who = {w for w in NAME.findall(s) if fold(w) not in KNOWN and fold(w).rstrip("s") not in low}
        if who:
            bad.append("%s names not in the source: %s" % (what, sorted(who)))
        for verb in re.findall(r"(?i)\b(bring|book|reserve|wear|rsvp)\b", s):
            if not re.search(r"\b" + verb[:4], src, re.I):
                bad.append("%s instruction not in the source: %s" % (what, verb))
    if line and line.rstrip()[-1:] not in ".!?\"”)":
        bad.append("line has no end")
    if line and fold(line).startswith(fold(e.get("venue") or "~")[:12]):
        bad.append("starts with the venue")
    return bad


COMMON = set("""about after again along another around because before being between bring brings comes could every finally first getting going great
half have here house just keep keeps last late later least leave leaves like little long look looking make makes mighty more most much need never next
night nights nobody once only other over people play plays properly quite ready right room same serious several show shows since some somebody someone
something song songs stage start starts stay still stuff such take takes than that their them then there these they thing things this those time times
today tonight until very wants week weekend well what when where which while whole will with without year years your crowd reasonable""".split())


def worn(lines, srcs, most=2):
    """{index: word} for a line that leans on a joke word the week has used `most` times already ("wallet", eight times on 2026-12-30)."""
    seen, out = collections.Counter(), {}
    for i in sorted(lines):
        words = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", fold(lines[i])) if w not in COMMON and w.rstrip("s") not in fold(srcs[i])}
        hit = sorted(w for w in words if seen[w] >= most)
        if hit:
            out[i] = ", ".join(hit)
        else:
            seen.update(words)
    return out


def by_hand(e, rows=None):
    """The sentence a person wrote for this event: same name and venue; "date" keeps it to that day."""
    k = key(dict(e, time="")).rstrip("|")
    return next((h for h in (load(HAND, []) if rows is None else rows)
                 if key({"name": h["name"], "venue": h.get("venue"), "time": ""}).rstrip("|") == k and h.get("date") in (None, e.get("date"))), None)


def saved_for(saved, e):
    """(what we saved for this very day, the newest sentence of the same event on another day). Until 2026-12-31 a sentence was saved
    without its day, so a film on three nights kept only one of them and every run wrote the other two again."""
    k, day = key(e), e.get("date")
    own = saved.get("%s|%s" % (k, day)) or (saved[k] if (saved.get(k) or {}).get("date") == day else None)
    other = [v for x, v in saved.items() if (x == k or x.startswith(k + "|")) and v.get("date") != day and v.get("line")]
    return own or {}, max(other, key=lambda v: v.get("date") or "", default={})


def ask(system, items, model, call=None):
    """The model's JSON answer as {i: entry}, {} when it gives none."""
    if call is None:
        from content.generator import _call_claude_cli as call
    got = call(json.dumps(items, ensure_ascii=False), system, model=model, timeout=300) or ""
    try:
        d = json.loads(got[got.index("{"):got.rindex("}") + 1])
        return {x["i"]: x for x in (d.get("lines") or d.get("checks") or []) if isinstance(x, dict) and isinstance(x.get("i"), int)}
    except (ValueError, KeyError, AttributeError):
        return {}


def write(rows, F, last, call=None, batch=12, workers=4, model="sonnet", others=()):
    """{index in rows: (line, short)} for every row a checked sentence could be written for, and why the others have none."""
    done, why, feedback = {}, {}, {}
    todo = [i for i, e in enumerate(rows) if F[i]]

    def item(i):
        e = rows[i]
        return dict({"i": i, "title": e.get("name"), "venue": (e.get("venue") or "").split(",")[0], "when": "%s %s" % (e.get("date"), e.get("time") or ""), "price": e.get("price") or ""},
                    **F[i], **({"last_time": last[i]} if last.get(i) else {}), **({"your_first_try": feedback[i][0], "what_was_wrong": feedback[i][1]} if i in feedback else {}))

    for turn in (0, 1):
        parts = [todo[k:k + batch] for k in range(0, len(todo), batch)]
        with cf.ThreadPoolExecutor(workers) as ex:
            wrote = {}
            for got in ex.map(lambda p: ask(SYSTEM, [item(i) for i in p], model, call), parts):
                wrote.update(got)
        good, again = [], []
        for i in todo:
            x = wrote.get(i) or {}
            line, short = (x.get("line") or "").strip(), (x.get("short") or "").strip().rstrip(".")
            if not line:
                why[i] = "nothing to say" if i in wrote else "no answer"
                continue
            bad = problems(rows[i], line, short, source(rows[i], F[i]))
            (again if bad else good).append(i)
            feedback[i] = (line + " / " + short, "; ".join(bad))
            why[i] = "; ".join(bad)
            if not bad:
                done[i] = (line, short)
        parts = [good[k:k + batch] for k in range(0, len(good), batch)]
        with cf.ThreadPoolExecutor(workers) as ex:
            checks = {}
            for got in ex.map(lambda p: ask(CHECK, [{"i": i, "SOURCE": source(rows[i], F[i]), "LINE": done[i][0], "SHORT": done[i][1]} for i in p], model, call), parts):
                checks.update(got)
        for i in good:
            wrong = (checks.get(i) or {}).get("wrong") if i in checks else "not checked"
            if wrong:
                feedback[i] = (" / ".join(done.pop(i)), "no support for: " + str(wrong))
                why[i] = feedback[i][1]
                again.append(i)
            else:
                why.pop(i, None)
        if turn == 0:  # the same joke on a third row goes back once for another one; the sentence stays if none comes
            kept = {-1 - k: x for k, x in enumerate(others)}
            for i, w in worn({**kept, **{i: x[0] for i, x in done.items()}}, collections.defaultdict(str, {i: source(rows[i], F[i]) for i in done})).items():
                if i >= 0:
                    feedback[i] = (" / ".join(done[i]), "other lines this week already joke about: %s. Another joke, or just the fact." % w)
                    again.append(i)
        todo = sorted(set(again))
        if not todo:
            break
    return done, why


def put(e, line, short):
    """The same sentence everywhere: the site and the specials read own_line/own_short, the slides and stories the older fields."""
    e.setdefault("source_description", e.get("description") if theirs(e.get("description")) else "")
    e.update(own_line=line, own_short=short, description=line, slide_description=line, voice_passed=True, voice_source="llm", copy_locked=True)


def run(week, again=False, show=False, call=None, log=print):
    path = os.path.join(config.EVENTS_DIR, "%s_all.json" % week)
    raw = load(path, None)
    if raw is None:
        log("own lines: no file for %s" % week)
        return 2
    everything = raw if isinstance(raw, list) else raw.get("events") or []
    rows = [e for e in everything if e.get("date") and not e.get("hide_from_site") and not re.match(r"\s*\(?(cancel|postpon)", e.get("name") or "", re.I)]
    pages, doc = own_page.Pages(rows=rows), load(os.path.join(config.DATA_DIR, "every_week.json"), {})
    F = [facts(e, pages, doc) for e in rows]
    saved, hand = load(SAVED, {}), load(HAND, [])
    n = collections.Counter()
    need, last = [], {}
    for i, e in enumerate(rows):
        h, (old, other) = by_hand(e, hand), saved_for(saved, e)
        if h:
            bad = problems(e, h["line"], h["short"], source(e, F[i]) + " " + (h.get("facts") or ""))
            if bad:
                log("own lines: the sentence written by hand for %r no longer fits (%s)" % (e["name"], "; ".join(bad)))
            else:
                put(e, h["line"], h["short"]); n["by hand"] += 1
                continue
        if not again and old and not problems(e, old["line"], old["short"], source(e, F[i]) + " " + (old.get("facts") or "")):
            put(e, old["line"], old["short"]); n["kept"] += 1
            continue
        if other:
            last[i] = other["line"]
        need.append(i)
    if show:
        for i, e in enumerate(rows):
            log("\n%s %s | %s\n   LINE  %s\n   SHORT %s\n   FACTS %s" % (e["date"], e["name"][:70], (e.get("venue") or "")[:30], e.get("own_line") or "-", e.get("own_short") or "-", json.dumps(F[i], ensure_ascii=False)[:500]))
        return 0
    sub = [rows[i] for i in need]
    done, why = write(sub, [F[i] for i in need], {need.index(i): v for i, v in last.items()}, call, others=[e["own_line"] for e in rows if e.get("own_line")])
    for j, (line, short) in done.items():
        put(sub[j], line, short)
        if (saved.get(key(sub[j])) or {}).get("date") == sub[j]["date"]:
            del saved[key(sub[j])]
        saved["%s|%s" % (key(sub[j]), sub[j]["date"])] = {"date": sub[j]["date"], "line": line, "short": short, "facts": " ".join(F[need[j]].values())[:1500]}
    old = (dt.date.today() - dt.timedelta(days=60)).isoformat()
    json.dump({k: v for k, v in sorted(saved.items()) if v["date"] >= old}, open(SAVED, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump(raw, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    n["written"] = len(done)
    n["no facts"] = sum(1 for i in need if not F[i])
    for j, w in sorted(why.items()):
        if j not in done:
            log("  no sentence: %s (%s)" % (sub[j]["name"][:60], w[:140]))
    log("own lines %s: %d of %d events have one (%s)" % (week, sum(1 for e in rows if e.get("own_line")), len(rows), ", ".join("%s %d" % x for x in n.items())))
    return 0


def selftest():
    e = {"name": "Shrek Drag Brunch", "venue": "Bricktown Comedy Club", "date": "2027-01-03", "time": "2:00 PM"}
    src = source(e, {"page": "The Widow Von Du hosts a drag brunch that takes the fairytale world straight into the gutter. 18+."})
    ok = ("The Widow Von Du hosts, and nobody leaves that swamp clean.", "The Widow Von Du hosts")
    shows = [("a sentence with its fact", problems(e, *ok, src) == []),
             ("an invented name", any("Trixie" in x for x in problems(e, "The Widow Von Du hosts with Trixie Mattel, and nobody leaves clean.", ok[1], src))),
             ("an invented number", bool(problems(e, "The Widow Von Du hosts 4 queens, and nobody leaves that swamp clean.", ok[1], src))),
             ("a number in words", bool(problems(e, "The Widow Von Du hosts seven queens, and nobody leaves that swamp clean.", ok[1], src))),
             ("a pet name the page refuses", bool(problems(e, "The Widow Von Du hosts, and nobody leaves that swamp clean, darling.", ok[1], src))),
             ("filler", bool(problems(e, "The Widow Von Du hosts an unforgettable afternoon in the swamp.", ok[1], src))),
             ("an instruction nobody gave", bool(problems(e, "The Widow Von Du hosts, so bring your green lipstick to that swamp.", ok[1], src))),
             ("too long for a slide", bool(problems(e, "The Widow Von Du hosts, " + "and nobody leaves that swamp clean " * 5 + ".", ok[1], src)))]
    calls = []

    def model(user, system, model=None, timeout=0):
        items = json.loads(user)
        calls.append((system[:20], len(items)))
        if system is CHECK or system == CHECK:
            return json.dumps({"checks": [{"i": x["i"], "wrong": "won Drag Race" if "won Drag Race" in x["LINE"] else ""} for x in items]})
        return "Here you go: " + json.dumps({"lines": [{"i": x["i"], "line": "" if x["title"] == "Night" else ok[0] if "what_was_wrong" in x or x["title"] != "Shrek Again" else
                                                        "The Widow Von Du hosts, and she won Drag Race by a mile.", "short": ok[1]} for x in items]})
    rows = [e, dict(e, name="Shrek Again"), dict(e, name="Night"), dict(e, name="Silent")]
    f = {"page": "The Widow Von Du hosts a drag brunch in the gutter of the fairytale world."}
    done, why = write(rows, [f, f, f, {}], {}, model)
    shows += [("a sentence the second reader rejects is written again", done.get(1) == ok), ("nothing to say means no sentence", 2 not in done and why[2] == "nothing to say"),
              ("no facts, no question asked", 3 not in done and all(n <= 3 for _, n in calls)),
              ("the third row with one joke is the one sent back", worn({0: "Free, so your wallet rests.", 1: "Free, and the wallet naps.", 2: "Free, so the wallet sings.", 3: "Free, and so is the balcony."},
                                                                       {i: "free" for i in range(4)}) == {2: "wallet"}),
              ("no model, no crash", write(rows[:1], [f], {}, lambda *a, **k: "")[0] == {})]
    three = {key(e): {"date": "2027-01-02", "line": "old"}, key(e) + "|2027-01-03": {"date": "2027-01-03", "line": "today"}, key(e) + "|2027-01-01": {"date": "2027-01-01", "line": "older"}}
    shows += [("each night keeps its own sentence", saved_for(three, e)[0]["line"] == "today" and saved_for(three, dict(e, date="2027-01-02"))[0]["line"] == "old"),
              ("the last one printed is known", saved_for(three, e)[1]["line"] == "old" and saved_for(three, dict(e, date="2027-01-09"))[1]["line"] == "today"
               and saved_for(three, dict(e, date="2027-01-09"))[0] == {})]
    row = dict(e, description="Ogres, drag, and layers")
    put(row, *ok)
    shows += [("the slides use it", row["slide_description"] == ok[0] and row["voice_passed"]), ("the first text is kept", row["source_description"] == "Ogres, drag, and layers"),
              ("a person's sentence is found on its day only", by_hand(e, [{"name": "Shrek Drag Brunch", "venue": "Bricktown Comedy Club", "date": "2027-01-03", "line": "x"}]) is not None
               and by_hand(e, [{"name": "Shrek Drag Brunch", "venue": "Bricktown Comedy Club", "date": "2027-01-10", "line": "x"}]) is None),
              ("filler is never kept as the source's words", not theirs("Freedom Fest is where you go to be around your people without performing for them. Soak it in, say hi to one person, call it a win.")
               and theirs("Ogres, drag, and layers")),
              ("our own old copy is not a fact", their_words({"source_description": "Going solo to Gaymer Night is a power move, sugar. Claim a corner, settle in, and stay.", "voice_passed": True}) == ""),
              ("what we checked about a regular night", "well cocktails" in regular_night({"name": "Gaymer Night", "venue": "Tulsa Eagle", "date": "2027-01-04"},
                                                                                          {"places": {"eagle": ["Tulsa Eagle"]}, "nights": [{"day": "Monday", "name": "Gaymer Night", "place": "eagle", "tip": {"text": "$5 well cocktails all day"}}]}))]
    for name, good in shows:
        if not good:
            print("WRONG", name)
    print("own_lines selftest: %d of %d right" % (sum(bool(g) for _, g in shows), len(shows)))
    return 0 if all(g for _, g in shows) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", default=config.current_week_key())
    for flag in ("--again", "--show", "--selftest"):
        ap.add_argument(flag, action="store_true")
    a = ap.parse_args()
    sys.exit(selftest() if a.selftest else run(a.week, a.again, a.show))
