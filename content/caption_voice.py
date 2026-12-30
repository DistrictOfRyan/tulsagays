"""The voice of the weekly post's caption (the words above the slides).

2026-12-28: the Monday post went live opening "so uhh who's free Dec 28 - Jan 03?? new year, who dis".
The slides have used the house voice (generator.VOICE_SYS_PROMPT: RuPaul, Alicia Edwards, Dolly) since
June. The caption never did: it had its own March prompt ("texting their group chat ... a lil chaotic")
and a list of ten stock openers picked at random. Both are gone. This file is now the one place that
says how a caption sounds:

  system_prompt()            what the model is told (the house voice, plus the caption's own rules)
  problems(caption, events)  what is wrong with a caption; [] means none found. The writer retries on it
                             and tools/preflight_post.py BLOCKS the post on it
  fallback_caption(...)      the caption when no model answers: the slides' own copy, in full sentences
  opening_line(event, ...)   one plain in-voice sentence about a real event

  python content/caption_voice.py --selftest
  python content/caption_voice.py --check <post.json|caption.txt>
"""
import json
import re
import sys
from datetime import date, datetime

# Text-speak and stock lines. Event names are cut out of the text first, so "Lil' Shop of Horrors" is fine.
_SLANG = [
    (r"\bu+h+\b|\bu+m+\b", "uhh / umm"),
    (r"\bwho dis\b", "who dis"),
    (r"\bpov\b", "pov"),
    (r"\bbest(?:ie|ies)\b", "bestie"),
    (r"\blil\b|\bbc\b|\bidk\b|\btbh\b|\bngl\b|\bfr\b|\birl\b|\blol\b|\bomg\b|\bbtw\b|\bur\b|\bgonna be a vibe\b", "text-speak"),
    (r"\bvibes?\b", "vibe / vibes"),
    (r"\brise up\b", "rise up"),
    (r"\bbored\?", "bored?"),
    (r"\bwho(?:'|\u2019)?s free\b|\bwho wants plans\b|\bwe got plans\b", "who's free / who wants plans"),
    (r"\banother week,? another\b", "another week, another"),
    (r"\bwhole lot gayer\b|\bjust got (?:a lot |so much )?gayer\b", "just got gayer"),
    (r"\bdid the homework\b", "we did the homework"),
    (r"\bdon['\u2019]?t sleep on\b|\bobsessed\b|\bwe love this one\b|\byou already know\b", "stock hype"),
    (r"\b(?:plans|events) (?:are here|below)\b", "plans are here"),
    (r"\b(?:dont|doesnt|didnt|cant|youre|youll|theyre|thats|isnt|arent|yall)\b", "missing apostrophe"),
    (r"\?\?|!!", "doubled punctuation"),
    (r"\u2014|\s--\s", "a long dash"),
]
_ENDEARMENT = re.compile(r"\b(honey|sugar|darling|baby|y['\u2019]all)\b", re.I)
_ABBREV = re.compile(r"\b(?:[ap]\.m|vs|feat|ft|st|ave|blvd|dr|mr|ms|mrs|no|[A-Z])\.$", re.I)
_GENERIC = set("""tulsa tulsagays event events week weekend night nights show shows party live this that with from your
have year week's oklahoma club bar monday tuesday wednesday thursday friday saturday sunday free open every the and for
queer gays lgbtq lgbtqia community come here there what when where another plans best more just""".split())
_HOLIDAY = re.compile(r"\bnew year['\u2019]?s\b|\bhalloween\b|\bchristmas\b|\bhanukkah\b|\bthanksgiving\b|\bvalentine|"
                      r"\beaster\b|\bmardi gras\b|\bst\.? patrick|\bcinco de mayo\b|\bmemorial day\b|\bjuneteenth\b|"
                      r"\b(?:fourth|4th) of july\b|\blabor day\b|\bcoming out day\b|\bday of the dead\b|\bpride\b", re.I)
_LISTISH = re.compile(r"^\s*(?:[\W_]*\d+[.)]|event of the week|also on|pick of)", re.I)
MAX_OPENING = 260


def _names(events):
    out = []
    for e in events or []:
        out += [str(e.get(k)) for k in ("name", "shown_name", "venue") if e.get(k)]
    return sorted({n for n in out if len(n) > 3}, key=len, reverse=True)


def _body(caption):
    """The caption without its hashtags."""
    return re.sub(r"#\w+", " ", str(caption or "")).strip()


def opening(caption):
    """The words before the first event: the first paragraph, emoji and all."""
    return re.split(r"\n\s*\n", _body(caption), maxsplit=1)[0].strip()


def _tokens(text):
    return {re.sub(r"['\u2019]s$", "", w) for w in re.findall(r"[a-z][a-z'\u2019]{3,}", str(text).lower())} - _GENERIC


def _event_words(events):
    """Words that point at this week: event names, venues, and the names inside a pitch (performers)."""
    out = set()
    for e in events or []:
        for k in ("name", "shown_name", "venue"):
            out |= _tokens(e.get(k) or "")
        out |= _tokens(" ".join(re.findall(r"(?<=[a-z,] )[A-Z][A-Za-z'\u2019]{3,}", str(e.get("description") or ""))))
    return out


def _lower_starts(text):
    """Lines and sentences that begin with a small letter. Web addresses are allowed to."""
    bad = []
    for line in text.split("\n"):
        line = re.sub(r"^[^A-Za-z0-9]+", "", line)
        pos = 0
        for m in re.finditer(r"[.!?][\"'\u2019\u201d)]*\s+(?=[^A-Za-z0-9]*[A-Za-z0-9])", line):
            if m.group(0)[0] == "." and _ABBREV.search(line[:m.start() + 1]):
                continue
            bad.append(line[pos:m.start()]); pos = m.end()
        bad.append(line[pos:])
    out = []
    for s in bad:
        s = re.sub(r"^[^A-Za-z0-9]+", "", s)
        if s[:1].islower() and not re.match(r"[\w-]+\.(?:com|org|net|app)\b", s):
            out.append(s[:50])
    return out


def _runs(text, n=4):
    w = re.findall(r"[a-z0-9']+", str(text).lower().replace("\u2019", "'"))
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def recent_openings(week_key, count=8, posts_dir=None):
    """The openings of the last posted weeks before `week_key`, newest first, so a week never repeats one."""
    import glob
    import os
    posts_dir = posts_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "posts")
    out = []
    for f in sorted(glob.glob(os.path.join(posts_dir, "20*-W*", "all_post.json")), reverse=True):
        if os.path.basename(os.path.dirname(f)) >= week_key:
            continue
        try:
            out.append(opening(json.load(open(f, encoding="utf-8"))["caption"]))
        except Exception:
            continue
        if len(out) >= count:
            break
    return out


def asks(events):
    """Whether this week's opening should end in a question: always, unless it leads with a memorial."""
    return not (events and _solemn(events[0]))


def problems(caption, events=None, need_voice=False, recent=None, need_question=False):
    """Everything wrong with how a caption sounds, in words the writer can act on. need_question is the writer's own rule
    (one event, then one question); the pre-post check leaves it off, so a caption without one is never held back for it."""
    out, body = [], _body(caption)
    if not body:
        return ["the caption is empty"]
    plain = body
    for n in _names(events):
        plain = re.sub(re.escape(n), "Event", plain, flags=re.I)
    for rx, label in _SLANG:
        m = re.search(rx, plain, re.I)
        if m:
            out.append(f"uses {label!r}: \"{plain[max(0, m.start() - 15):m.end() + 15].strip()}\"".replace("\n", " "))
    low = _lower_starts(plain)
    if low:
        out.append(f"starts a sentence with a small letter: \"{low[0]}\"" + (f" and {len(low) - 1} more" if len(low) > 1 else ""))
    head = opening(caption)
    if _LISTISH.match(head):
        out.append("has no opening line, it goes straight into the list")
    elif len(head) > MAX_OPENING:
        out.append(f"opening is {len(head)} characters, keep it to one or two sentences")
    letters = re.sub(r"[^A-Za-z]", "", head)
    if len(letters) > 25 and letters.isupper():
        out.append("opening is all capital letters")
    if events and not (_tokens(head) & _event_words(events)) and not _HOLIDAY.search(head):
        out.append("opening names nothing from this week: say an event, a performer, a place or the holiday")
    if need_question and head.count("?") != 1:
        out.append("opening needs one short question a reader can answer in a comment" if "?" not in head
                   else "opening asks more than one question, keep the best one")
    for old in recent or []:
        same = _runs(head) & _runs(old)
        if same:
            out.append(f"opening repeats a recent week: \"{sorted(same)[0]}\"")
            break
    if need_voice and not _ENDEARMENT.search(body):
        out.append("has no term of endearment (honey, sugar, darling, baby)")
    return out


def system_prompt():
    try:
        from content.generator import VOICE_SYS_PROMPT
    except ImportError:
        from generator import VOICE_SYS_PROMPT
    return VOICE_SYS_PROMPT + """

THIS JOB: write the caption that sits above this week's slides on Facebook and Instagram. It must sound \
like the same person who wrote the slides. The Info line of each event is slide copy already in the voice: \
borrow its best images and lines instead of inventing new facts.

OPENING (the first thing anyone reads):
- Two short sentences, then a blank line. The first is about ONE event from this week, by name: the first event in the \
list. Never a list of events. The second is ONE question a reader can answer in a comment.
- The question fits this event and takes two words to answer. Never "who's free", never "are you ready".
- When the first event is a memorial or a vigil, no question: one plain, kind sentence instead.
- It has to make sense to a stranger who has never seen the page.
- The shape of a good one, from a week in January: "Rocky Horror is Friday at Circle Cinema, fishnets and all, sugar. \
Row three or the back wall?" Never reuse its words.

HOW IT READS:
- Full words, capital letters, whole sentences, real punctuation. This is Dolly at a microphone, not a text message.
- Never text-speak or internet slang (uhh, who dis, pov, bestie, lil, bc, vibes, obsessed, "don't sleep on"), \
never doubled punctuation (??), never a sentence that starts with a small letter.
- Never a line that could sit on top of any other week ("another week, another...", "plans are here", "bored?").
- One or two terms of endearment in the whole caption, not one per line.
- Three to six emojis in total.

FACTS (absolute):
- Only events from the list you are given. Never invent a name, date, time, venue, price or performer.
- Never mention Homo Hotel Happy Hour unless it is in the list. When it is, it goes first and gets the most love.
- If the list is short, write a shorter caption.

SHAPE:
- Opening. Blank line.
- "EVENT OF THE WEEK: <name>" for the first event in the list, then a line with day, date, time and venue, then one line of pitch.
- Then 3 to 5 more, numbered, each with the name, a line with day, date, time and venue, and one line of pitch. Blank line between them.
- One closing line that says every event is at tulsagays.com.
- Blank line, then the hashtags.

Return ONLY the caption. No preamble, no notes, no markdown, no asterisks."""


def _day(e):
    try:
        return datetime.strptime(str(e.get("date"))[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _title(e):
    return str(e.get("shown_name") or e.get("name") or "").strip()


def _when(e):
    d = _day(e)
    bits = [f"{d:%a} {d.month}/{d.day}" if d else "", str(e.get("time") or "").strip(),
            str(e.get("venue") or "").strip()]
    return ", ".join(b for b in bits if b)


def _solemn(event):
    try:
        try:
            from content.holiday_theme import is_solemn
        except ImportError:
            from holiday_theme import is_solemn
        return bool(is_solemn(event))
    except Exception:
        return bool(re.search(r"remembrance|vigil|memorial service|world aids day", _title(event), re.I))


# Nine, so the same one can't come back inside the eight weeks recent_openings looks at.
_ASK = ["Who are you bringing?", "Who's your plus-one?", "Are you early or fashionably late?", "Front row or the back wall?",
        "Who needs to be talked into it?", "What are you wearing?", "Who are you saving a seat for?",
        "Which friend always says maybe?", "Who in your group chat needs to see this?"]


def opening_line(event, note=""):
    """One plain in-voice line about a real event, then one question. Picked by its date, so a week always reads the same."""
    d, name = _day(event), _title(event)
    venue = str(event.get("venue") or "").split(",")[0].strip()
    at = f" at {venue}" if venue and venue.lower() not in name.lower() else ""
    day = f"{d:%A}" if d else "this week"
    if _solemn(event):
        return f"{name} is {day}{at}. This week we show up for each other."
    week = d.toordinal() // 7 if d else 0  # never the week number: that starts over in January
    line = [f"{name} is {day}{at}, honey.", f"Circle {day}, sugar: {name}{at}.",
            f"Start with {name} on {day}{at}, darling."][week % 3] + " " + _ASK[week % len(_ASK)]
    return (note.strip() + " " + line).strip()


def fallback_caption(events, hashtag_str="", note=""):
    """No model answered. Real events with the slides' own copy, never a stock hook."""
    hh = [e for e in events if "homo hotel" in (e.get("name") or "").lower()]
    picks = (hh + [e for e in events if e not in hh])[:5]
    if not picks:
        return ("Every LGBTQ+ event in Tulsa this week is at tulsagays.com, sugar.\n\n" + hashtag_str).strip()
    blocks = [opening_line(picks[0], note)]
    for i, e in enumerate(picks):
        head = f"EVENT OF THE WEEK: {_title(e)}" if i == 0 else f"{i}. {_title(e)}"
        blocks.append("\n".join(x for x in (head, _when(e), str(e.get("description") or "").strip()) if x))
    blocks.append(("" if _solemn(picks[0]) else "Bring the friend who always says maybe. ")
                  + "Every event this week is at tulsagays.com.")
    return "\n\n".join(blocks + ([hashtag_str] if hashtag_str else []))


# -- proof ---------------------------------------------------------------------
_WEEK = [
    {"name": "New Year's 2027 at Club Majestic", "date": "2026-12-31", "time": "9:00 PM", "venue": "Club Majestic, 124 N Boston Ave",
     "description": "DJ Konnect on the beat, Shanel Sterling serving drag, and you sparkling into 2027 like you planned it all year."},
    {"name": "GAYmes Night", "date": "2026-12-28", "time": "8:00 PM", "venue": "Yellow Brick Road",
     "description": "It hands your nervous fingers a job and your mouth an easy opener, sugar."},
    {"name": "Shrek Drag Brunch", "date": "2027-01-03", "time": "2:00 PM", "venue": "Bricktown Comedy Club",
     "description": "Ogres, drag, and a Sunday afternoon with layers."},
]
_BAD = [  # each one was live
    "so uhh who's free Dec 28 - Jan 03?? new year, who dis \u2728\n\nNYE at Club Majestic: Dance, Drag, Celebrate\nThu 12/31, 9PM\n\ntulsagays.com",
    "another week, another slate of LGBTQIA+ excellence out here in Tulsa, dressed up just a little for the season \U0001F384\n\ntulsagays.com",
    "all vibes incoming this week \U0001F384 happy holidays, Tulsa\n\ntulsagays.com",
    "y'all just got a whole lot gayer \U0001F384 tis the season, and this week is chill in the best way\n\ntulsagays.com",
]
_GOOD = ("\u2728 Sequins out, sugar. Three gay bars, one New Year's Eve, and you only have to pick one.\n\n"
         "EVENT OF THE WEEK: New Year's at Club Majestic \U0001FAA9\nThu 12/31, 9 PM, 124 N Boston Ave\n"
         "DJ Konnect on the beat, Shanel Sterling serving drag, and you sparkling into 2027 like you planned it all year.\n\n"
         "1. GAYmes Night, the last one of 2026\nTonight, Mon 12/28, 8 PM, Yellow Brick Road, 2630 E 15th St\n"
         "It hands your nervous fingers a job and your mouth an easy opener: \"So how do you play this?\"\n\n"
         "Tag the friend you want next to you at midnight, darling. Every event this week is at tulsagays.com.\n\n#TulsaGays #Tulsa")


def selftest():
    ok = True

    def check(name, cond, extra=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
        ok = ok and bool(cond)

    for b in _BAD:
        check(f"refuses \"{b[:48]}...\"", problems(b, _WEEK))
    p = problems(_GOOD, _WEEK, need_voice=True)
    check("passes the approved 2026-W53 rewrite", not p, p)
    generic = _GOOD.replace("Three gay bars, one New Year's Eve, and you only have to pick one.", "It is a good time to go out.")
    check("refuses an opening that fits any week", any("names nothing" in x for x in problems(generic, _WEEK)))
    check("refuses an opening a recent week already used",
          any("repeats" in x for x in problems(_GOOD, _WEEK, recent=["Boots on, honey. Three gay bars, one New Year's Eve."])))
    check("a fresh opening is fine beside last week's", not problems(_GOOD, _WEEK, recent=["Drag brunch and a movie, darling."]))
    lil = [{"name": "Lil' Shop of Horrors", "venue": "Club Majestic", "date": "2026-12-31", "description": ""}]
    check("an event's own name is not slang", not problems("Lil' Shop of Horrors is Thursday, honey.\n\nMore at tulsagays.com.", lil))
    check("'9 p.m. at' and web addresses are not small-letter starts",
          not _lower_starts("Doors at 9 p.m. at the Eagle. See you there.\ntulsagays.com has it all."))
    for w in (_WEEK, _WEEK[1:], _WEEK[2:]):
        c = fallback_caption(w, "#TulsaGays")
        check(f"no-model caption led by {w[0]['name']} passes its own check", not problems(c, w), problems(c, w))
        check(f"no-model caption led by {w[0]['name']} opens with one question", not problems(c, w, need_question=True), opening(c))
    check("no-model caption never says a stock hook", "gayer" not in fallback_caption(_WEEK))
    noq = "New Year's at Club Majestic has a dance floor waiting, darling.\n\nMore at tulsagays.com."
    check("the writer sends back an opening with no question", any("question" in x for x in problems(noq, _WEEK, need_question=True)))
    check("the pre-post check doesn't hold a caption back for it", not problems(noq, _WEEK))
    lines = [opening_line(dict(_WEEK[0], date=date.fromordinal(date(2027, 1, 7).toordinal() + 7 * n).isoformat())) for n in range(9)]
    check("nine weeks, nine different questions", len({x.rsplit(". ", 1)[1] for x in lines}) == 9, lines)
    tdor = [{"name": "Trans Day of Remembrance Vigil", "date": "2026-11-20", "venue": "Equality Center", "description": "Candles, names, and quiet company."}]
    check("a memorial never gets honey or sugar", not _ENDEARMENT.search(fallback_caption(tdor)), fallback_caption(tdor))
    check("a memorial never gets a question", not asks(tdor) and "?" not in opening(fallback_caption(tdor)) and asks(_WEEK))
    check("an empty week still says where to look", "tulsagays.com" in fallback_caption([]))
    sp = system_prompt()
    check("the model gets the same voice as the slides", "RuPaul" in sp and "Dolly" in sp and "group chat" not in sp)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--check" in sys.argv:
        path = sys.argv[sys.argv.index("--check") + 1]
        raw = open(path, encoding="utf-8").read()
        data = json.loads(raw) if path.endswith(".json") else {"caption": raw}
        found = problems(data["caption"], data.get("events"), need_voice=True)
        print(f"{len(found)} problems")
        for f in found:
            print(" -", f)
        sys.exit(1 if found else 0)
    print(__doc__)
