"""The v2 homepage week (2026-12-11): day tiles and filters in Tulsa's own look.

gen_website_html.py calls into this module only when docs/index.html opts in with
<body class="tgv2">. Every other city page (index.html is NEVER_SYNC) keeps the old
markup, so syncing tools/ to another city cannot change its homepage.

What it writes, inside the generator's existing regions:
  EVENTS region  day tiles, search and driller filters that stack, a live count, a
                 driller legend at the filter, the day's three picks (the slide deck's
                 own featured_by_day), every event of every day in a time-blocked agenda
                 with nothing folded away, this week's slides, and the full driller scale.
  EOTW region    the event of the week as the cover slide's pink box.
  STATS region   four counts, each computed from the week's data.

Pipeline contracts it keeps (see tools/check_home_v2.py hooks): the day comments, one
<div class="events-list"> per day (tools/inject_community_events.py writes into it),
.event-card rows carrying id / data-date / data-time, .event-name, .event-time-col
.event-time and .share-btn, the card ids the generator already assigned (so /e/<id>.html
share pages and the Event JSON-LD still line up), and .day-section for deep links.
"""
import glob
import json
import os
import re

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SHORT = {d: d[:3].lower() for d in DAYS}
# Tier 2 said "Gay-friendly" until 2026-12-11, stamped on 101 of 162 rows the legend itself defines as having no
# queer angle (Rhema Christmas Lights, the Tulsa Farm Show). It asserts nothing now.
LABELS = ["", "Mostly straight", "General interest", "LGBTQ-friendly", "Very LGBTQIA+", "Super gay"]
BLOCKS = [("Morning", "Before noon"), ("Afternoon", "Noon to 5pm"), ("Evening", "5pm to 9pm"),
          ("Late", "9pm and later"), ("All day", ""), ("Time not posted", "")]

# The Golden Driller, one symbol for every score on the page. He is drawn in content/brand/kit.py (never an emoji).
from content.brand.kit import SYMBOL  # noqa: E402
from scraper.calendar_reader import FINE_PRINT, no_fine_print  # noqa: E402

# What each score means, read off tools/gen_website_html.py _flamingo_score (and FLAMINGO_RULES.md): it scores the
# event's name and venue, in this order, and stops at the first match. (n, the short key by the filter, the full line)
LEGEND = [
    (5, "Drag, Pride parties, queer nights, LGBTQ+ and trans support groups, gay bars.",
     "Drag of any kind; a Pride party, show or crawl; a night queer by name (queer night, sapphic social); a queer, "
     "LGBTQ+, trans, gender or nonbinary support group, or PFLAG; the city's own queer regulars (Homo Hotel Happy "
     "Hour, Lambda Bowling, Green Country Bears, Tulsa Area Prime Timers); or anything at Club Majestic, the Tulsa Eagle or Yellow Brick Road."),
    (4, "LGBTQ+ in the name or behind it, other support groups, DVL Club & Lounge, musicals.",
     "LGBTQ+, queer, lesbian, bi, trans, nonbinary or Pride in the name (a Pride at Expo Square or the BOK Center "
     "needs a second sign); any other support group; the Equality Center, PFLAG, HRC or another LGBTQ+ group behind "
     "it; DVL Club & Lounge or Elote; a musical, opera or Broadway show; or a listing from the Equality Center's "
     "calendar or our own community list."),
    (3, "Theater, ballet, symphony, choirs, cabaret, art crawls.",
     "The stage: theater, ballet, symphony and orchestra, choirs and chorales, cabaret and recitals, plus art crawls "
     "and All Souls Unitarian. A concert at a hall called a theater is not the stage; the event itself has to be."),
    (2, "Concerts, comedy, film, karaoke, holiday lights, with no queer angle.",
     "Everything else: concerts, comedy, art, film, karaoke, trivia, festivals, holiday lights and bar crawls. Open to "
     "anyone, with no queer angle in its name or venue."),
    (1, "Car shows, racing, farm shows, wrestling, gun shows.",
     "Car shows and racing, monster trucks, farm and livestock shows, rodeos, kids' character shows, cheer, "
     "gymnastics, wrestling and gun shows. Names a keyword could misread, held to one."),
]

# Event types, sorted for Tulsa's listings. Read only from the event's own
# name, venue and its usable line (never the template copy), first match wins; nothing certain means "other".
TYPES = {"drag": "Drag", "bar": "Bar nights", "party": "Dance parties", "music": "Live music",
         "stage": "Stage, film and art", "comedy": "Comedy", "games": "Games, trivia and karaoke",
         "community": "Community and health", "classes": "Classes and crafts", "fitness": "Sports and fitness", "food": "Food and brunch",
         "market": "Markets", "holiday": "Holiday", "women": "Women and sapphic", "trans": "Trans and nonbinary",
         "charity": "Fundraisers", "other": "Other"}
_TYPE_RULES = [  # read against the event's own name and line
    ("women", r"lesbian|sapphic|queer women|women'?s night|girls'? night"),
    ("trans", r"\btrans(gender)?\b|non-?binary|gender (support|outreach|correction)"),
    # the Imperial Court system's nights are drag and pageant shows (round 6: ICAO's "The King's Gambit" sat under Other)
    ("drag", r"\bdrag\b|dragnificent|\bqueens\b|imperial court|\bicao\b"),
    ("charity", r"fundrais|\bbenefit\b|toy drive|toys for tots|donat|charity|clothing drive"),
    ("comedy", r"comedy|comedian|stand.?up|improv\b"),
    ("community", r"support (group|circle)|\baa\b|recovery|clinic|therapy|meeting|meetup|prime timers|senior|scout|"
                  r"bible study|zine|supper|book club|discussion|legal aid|housing|\bhiv\b|testing|mixer|meditation|"
                  r"sound bath|sunday services|worship"),
    # a sing-along is a film or a concert the crowd sings to, not a game (round 7: White Christmas Sing-A-Long and the
    # Signature Symphony sat under "Games, trivia and karaoke"); it reads below as music or stage
    ("games", r"game night|gaymer|trivia|bingo|karaoke|canasta|board games?|ttrpg|tabletop|d&d"),
    ("fitness", r"yoga|bowling|mobility|\brun\b|\b5k\b|hike|softball|volleyball|wrestling|gymnastics|cheerleading|"
                r"sporting event"),
    ("bar", r"happy hour|bar crawl|pub crawl|tea party|brewpub|tavern|saloon"),
    ("party", r"\bdj\b|dance party|\brave\b|\bdisco\b|\bparty\b|dance night"),
    ("music", r"concert|live music|\bband\b|jazz|blues|orchestra|symphony|serenade|album|recording|world tour"),
    ("stage", r"theat(er|re)|\bfilms?\b|cinema|movie|screening|gallery|exhibit|art crawl|art show|open mic|"
              r"story ?slam|storytell|\bstories\b|poetry|author|opera|ballet|choir|chorale|chorus|musical|docent|installation|"
              r"sing.?a.?long"),
    ("market", r"market|\bsale\b|bazaar|craft fair"),
    ("classes", r"craft|workshop|\bclass(es)?\b|lessons?\b|training|\bwrite\b|writing|stained glass"),
    ("food", r"brunch|dinner|lunch|breakfast|tasting|comfort food"),
    ("holiday", r"christmas|holiday|santa|winterfest|\blights\b|yule|jingle|hanukkah|kwanzaa|new year"),
]
# A title that is only an act's or a promotion's name says nothing a keyword can read, so its kind comes from a page
# that says it (round 6: a comedian, an MMA card and a concert sat under Other). Each line names its source.
_SOURCED_TYPES = [
    ("comedy", r"\bjoey diaz\b"),  # pabsttheatergroup.com/events/detail/joey-diaz-2026: "stand-up comedy", same tour
    ("fitness", r"^\s*xfn\s*\d+\b|xtreme fight night"),  # newson6.com: XFN is an "MMA and kickboxing promotion"
]


def _is_concert(e):
    """A Songkick concert page or a performer the source types as a MusicGroup (Marc Ford @ VFW Post 577)."""
    if re.search(r"songkick\.com/concerts/", " ".join([e.get("url") or ""] + list(e.get("source_urls") or [])), re.I):
        return True
    return any(isinstance(p, dict) and re.search(r"music", str(p.get("@type") or ""), re.I) for p in (e.get("performer") or []))


_VENUE_TYPES = [  # then, when the name says nothing, a venue that only does one thing
    ("comedy", r"comedy club|loony bin"),
    ("bar", r"tulsa eagle|club majestic|yellow brick|1338 e 3rd|124 n boston"),
    ("music", r"cain'?s ballroom|the vanguard|mercury lounge|belafonte|lowdown|the cove"),
    ("stage", r"circle cinema|living arts|tulsa pac|performing arts center"),
    ("community", r"meditation cent|equality center"),
]


# A venue that settles the type before any keyword does (round 5): the casino's lounge DJs and cover bands are live
# music, not "Dance parties", and a Club Majestic night is a drag show or a dance night whatever its holiday title
# ("Merry Christmas Mommie Dearest" sat under Holiday, so the Drag chip showed two events).
_VENUE_FIRST = [
    (r"hard rock hotel|hard rock live|hard rock casino", lambda own: "music"),
    (r"club majestic|124 n boston", lambda own: ("drag" if re.search(r"\bdrag\b|dragnificent|\bqueens?\b", own)
                                                  else "party" if re.search(r"\bdance|\bparty\b|\bdj\b", own)
                                                  else "drag" if re.search(r"\bshow(?:s|time|times)?\b", own)
                                                  else "party")),
]


def event_type(e, line=""):
    own = " ".join([e.get("name", "") or "", line or "", e.get("category", "") or "", e.get("_host", "") or ""]).lower()
    venue = " ".join([e.get("venue", "") or "", e.get("location", "") or ""]).lower()
    for rx, pick in _VENUE_FIRST:
        if re.search(rx, venue):
            return pick(" ".join([own, (e.get("description") or "").lower()]))
    return (next((k for k, rx in _TYPE_RULES if re.search(rx, own)), None)
            or next((k for k, rx in _SOURCED_TYPES if re.search(rx, own)), None)
            or ("music" if _is_concert(e) else None)
            or next((k for k, rx in _VENUE_TYPES if re.search(rx, venue)), "other"))


def event_image(e, docs_dir=""):
    """The event's own flyer, only when the event data carries one: an https URL or a file already in docs/.
    Nothing is looked up, guessed or borrowed from another listing."""
    for k in ("image", "image_url", "flyer", "flyer_url", "img"):
        v = (e.get(k) or "").strip() if isinstance(e.get(k), str) else ""
        if v.startswith("https://"):  # an http:// image would be blocked on the https page
            return v
        if v and docs_dir and os.path.exists(os.path.join(docs_dir, v.lstrip("/"))):
            return "/" + v.lstrip("/")
    return ""


def drillers(score, label=True):
    n = max(1, min(5, int(score or 1)))
    g = "".join(f'<svg class="{"on" if i < n else "off"}" aria-hidden="true"><use href="#tgdr"/></svg>' for i in range(5))
    lab = f"<b>{LABELS[n]}</b>" if label else ""
    return (f'<span class="fl s{n}" title="{n} of 5 drillers: {LABELS[n]}" aria-label="{n} of 5 drillers, '
            f'{LABELS[n]}">{g}{lab}</span>')


_SENT = re.compile(r"(?<!\s[A-Z]\.)(?<!^[A-Z]\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bAve\.)"
                   r"(?<!\bJr\.)(?<!\bvs\.)(?<!\bNo\.)(?<!\bMt\.)(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def split_sentences(text):
    return [x for x in _SENT.split(text or "") if x.strip()]


def sentences(text, n):
    """The first n sentences. Splits only where a sentence really ends, so a domain
    like counciloak.org never breaks into 'counciloak. org' (the old banner did)."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return ""
    parts = split_sentences(text)
    out = " ".join(parts[:n]).strip()
    return out if re.search(r"[.!?]['\"]?$", out) else out + "."


_KEEP_CAPS = {"LGBT", "LGBTQ", "LGBTQIA", "LGBTQIA+", "OKEQ", "TCC", "OSU", "OU", "TU", "UCC", "DJ", "DJS", "KJ", "AA", "NA",
              "HIV", "PFLAG", "COMC", "YBR", "USA", "BOK", "PAC", "NYE", "RSVP", "BBQ", "OK", "CEO", "TV", "UK", "QPOC", "BIPOC", "TECHMAS",
              "VFW", "TCC", "ACLU", "GLSEN", "TPAC", "OSU-Tulsa"}
# proper nouns a SHOUTED blurb keeps capitalized when it comes down to sentence case
_PROPER = {"tulsa", "oklahoma", "okc", "santa", "claus", "christmas", "december", "january", "route", "cherry", "street",
           "brady", "greenwood", "hanukkah", "kwanzaa", "pride", "opera"}
_SMALL = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with", "w", "de", "la", "el", "y"}
_WORD = re.compile(r"[^\W\d_]+(?:[\u2019'][^\W\d_]+)?")


def tidy_caps(name):
    """A venue's SHOUTED title in the page's own case: 'HOLIDAY DISCO REMIX PARTY W/DJ MARKZ' reads as
    'Holiday Disco Remix Party w/DJ Markz'. Only titles with two or more shouted words change, so 'DRAGNIFICENT!'
    and acronyms (OKEQ, TCC, DJ) stay as the organizer wrote them. Display only: ids, search and data keep the raw name."""
    name = name or ""
    shout = [w for w in _WORD.findall(name) if len(w) >= 4 and w.isupper() and w not in _KEEP_CAPS]
    if len(shout) < 2 and not (shout and re.match(r"THE\s+[A-Z]{4,}", name)):   # a shouted THE is no acronym: 'THE PLUMBERS'
        return name

    def fix(m):
        w = m.group(0)
        # a small word inside the title reads small, one letter or more ('BINGO FOR A BENEFIT' -> 'Bingo for a Benefit')
        if m.start() > 0 and w.isupper() and w not in _KEEP_CAPS and w.lower() in _SMALL:
            return w.lower()
        if not w.isupper() or w in _KEEP_CAPS or len(w) < 2:
            return w
        return w[0] + w[1:].lower()
    return _WORD.sub(fix, name)


_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"


def display_name(name):
    """How a title reads on the page. 'Drag Brunch : dec. 12th - Christmas queens' -> 'Drag Brunch: Christmas Queens'
    (the date is already on the row), and shouted titles come down to the page's case. Display only."""
    n = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+", "", (name or "")).strip()
    n = re.sub(r"\s*[-\u2013\u2014|]\s*\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*$", "", n)
    n = re.sub(r"\s+:\s*", ": ", n.strip())
    n = re.sub(r":\s*" + _MON + r"\s*\d{1,2}(?:st|nd|rd|th)?\s*[-\u2013\u2014]\s*", ": ", n, flags=re.I)
    m = re.match(r"^(.+?:\s)([A-Za-z][^A-Z]*\s[^A-Z]+)$", n)
    if m:  # an all-lowercase subtitle gets the title's case
        n = m.group(1) + " ".join(w[:1].upper() + w[1:] if w.lower() not in _SMALL or i == 0 else w
                                  for i, w in enumerate(m.group(2).split(" ")))
    n = re.sub(r"\b(Vfw|Okeq|Pflag|Lgbtq\+?|Ybr|Tcc|Hiv)\b", lambda m: m.group(1).upper(), tidy_caps(n))
    return tidy_title(n)


def tidy_title(n):
    """Listing shorthand in words a reader says (round 7): 'DJ | Kelevra' -> 'DJ Kelevra', 'Party w/DJ Markz' ->
    'Party with DJ Markz', and a title that strings three exhibitions together with '+' (191 characters for the Woody
    Guthrie Center) keeps the first and says how many more."""
    n = re.sub(r"^\s*(DJ|KJ|MC)\s*\|\s*", r"\1 ", n or "")
    n = re.sub(r"(?i)(?<![\w/])w/(?!o\b)\s*", "with ", n)
    parts = [x.strip() for x in re.split(r"\s+\+\s+", n)]
    if len(n) > 100 and len(parts) > 1:
        first = re.sub(r",(\u201d|\")?$", r"\1", parts[0].rstrip())
        n = f"{first} plus {len(parts) - 1} more"
    if len(n) > 100:
        n = short_title(n, 100)
    return n


def quick_name(e, ctx) -> str:
    """The event in a few words, for the box on a phone's first screen: the cover's own title when the week's five have it, else a long
    name without its tail. "Homo Hotel Happy Hour - New Year at The Campbell" took three lines there and pushed the list down (2026-12-31)."""
    t = re.sub(r"(?i)^(?:night \d+\s*:\s*)?(?:an )?evening with\s+(?=\S+\s+\S)", "", shown_title(e))
    for x, card in week_specials(ctx):
        if x is e or (x.get("name"), x.get("date")) == (e.get("name"), e.get("date")):
            return card.get("title") or t
    head = re.split(r"\s+[-\u2013|@]\s+|:\s+", t, maxsplit=1)[0].strip()
    return head if len(t) > 34 and len(head) >= 8 else t


def short_title(t, limit):
    """t cut to at most `limit` characters at a word, with an ellipsis, never mid-word (round 7: share titles were
    cut at 80 characters mid-phrase)."""
    t = (t or "").strip()
    if len(t) <= limit:
        return t
    cut = t[:limit - 1]
    cut = cut[:cut.rfind(" ")] if " " in cut else cut
    return cut.rstrip(" ,;:-\u2013\u2014&+") + "\u2026"


_MD = [(re.compile(r"\*\*\s*\[([^\]]+)\]\((?:https?://)?[^)]*\)\s*\*\*"), r"\1"),
       (re.compile(r"\[([^\]]+)\]\((?:https?://)?[^)]*\)"), r"\1"),
       (re.compile(r"\*\*([^*]+)\*\*"), r"\1"), (re.compile(r"(?<!\w)__([^_]+)__(?!\w)"), r"\1"),
       (re.compile(r"(?m)^\s*#{1,6}\s+"), ""), (re.compile(r"\*{2,}|_{2,}"), "")]


def clean_desc(text, common=frozenset()):
    """Scraped markdown comes out, and a sentence the week repeats on four or more rows (a venue blurb, a stock
    opener) is dropped, so each row says something about its own event or says nothing."""
    t = text or ""
    for rx, to in _MD:
        t = rx.sub(to, t)
    t = re.sub(r"\[\s*click here[^\]]*\]?|\bclick here\b[^.!?]*[.!?]?", "", t, flags=re.I)
    t = _brackets(t)  # a bracket left open or closed by itself
    # OKEQ's calendar puts its cost field in front of the text: "Free The program is providing support ..." (round 6)
    t = re.sub(r"^\s*(Free|By donation|Donations? welcome)\s+(?=[A-Z][a-z])", r"\1. ", t)
    # a host's announcement wrapper around the fact: "We are thrilled to share the news that AFFIRM ... is now available"
    t = re.sub(r"^\s*We(?: are|'re) (?:thrilled|excited|happy|pleased|proud) to (?:share|announce)(?: the news)? that\s+",
               "", t, flags=re.I)
    t = re.sub(r"\s*It's an? \w+ thing(?:, (?:doors )?around [^,.]+)?(?:, over at (?:[^.]|\b(?:Jr|St|Dr|Ave|Mt|No|Blvd|Rd)\.)+)?(?<!\bJr)(?<!\bSt)(?<!\bDr)(?<!\bAve)(?<!\bMt)(?<!\bNo)\.", "", t)
    t = re.sub(r"([a-z]{4,})(This|The|Join|Come|We|Our|It|Tickets|Doors|Free|Bring|Please|All|Each|Every)\b", r"\1 \2", t)
    t = _uncamel(t)
    letters = [ch for ch in t if ch.isalpha()]
    loud = len(letters) > 30 and sum(ch.isupper() for ch in letters) / len(letters) > 0.5
    t = "\n".join(_calm(x, force=loud) for x in t.split("\n"))
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+\\?\*\s+", " \u00b7 ", t)  # "* FUN! * FRIENDS!" bullets
    t = re.sub(r"\\\*", "", t)  # a stray escaped asterisk
    keep = " ".join(_calm(x) for x in split_sentences(t) if x.strip() not in common and not _LOGISTICS.search(x.strip())).strip()
    return no_fine_print(keep) if FINE_PRINT.search(keep) else keep


def _calm(sent, force=False):
    """A SHOUTED sentence ('HOW DOES A STORY SLAM WORK?') in sentence case, proper nouns and acronyms kept."""
    letters = [ch for ch in sent if ch.isalpha()]
    if not letters or (not force and (len(letters) < 12 or sum(ch.isupper() for ch in letters) / len(letters) <= 0.6)):
        return sent

    def low(m):
        w = m.group(0)
        if w in _KEEP_CAPS or w == "I":
            return w
        return w.capitalize() if w.lower() in _PROPER else w.lower()
    out = re.sub(r"\b[A-Z][A-Z']*\b", low, sent)
    # capitals come back at a sentence start, after a bullet, and inside an opening bracket
    return re.sub(r"(^[^A-Za-z]*|[.!?]\)?\s+|\u00b7\s+|\(\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)


_CAMEL_OK = {"YouTube", "TikTok", "LinkedIn", "PayPal", "WordPress", "GoFundMe", "EventBrite", "PrideFest", "SantaCon",
             "OkEq", "McDonald", "McNellie", "MacArthur", "iPhone", "DeVille", "LaFortune", "McBirney"}


def _uncamel(t):
    """'Tulsa Artist FellowHong Hong, presented byCentral Standard' -> two words where a scrape glued them."""
    def fix(m):
        w = m.group(0)
        return w if any(k in w for k in _CAMEL_OK) else m.group(1) + " " + m.group(2)
    return re.sub(r"\b([a-z]{2,}|[A-Z][a-z]{2,})([A-Z][a-z]{2,})\b", fix, t)


def _brackets(t):
    out, depth = [], 0
    for i, ch in enumerate(t):
        if ch == "[":
            if "]" in t[i + 1:]:
                depth += 1
                out.append(ch)
        elif ch == "]":
            if depth:
                depth -= 1
                out.append(ch)
        else:
            out.append(ch)
    return "".join(out)


# "It's a Friday thing, around 7:00 PM, over at The Vanguard." repeats the row's own day, time and venue
_LOGISTICS = re.compile(r"^(It's an? \w+ thing\b|Doors around\b|Around \d|Check[- ]in\b)|\bis the heartbeat of Tulsa\b|"
                        r":\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*,? (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d|"
                        r"^Life genuinely gets better\b|\b20\d\d-\d\d-\d\d(?:T|\b)", re.I)


def common_sentences(events, n=3):
    c, names = {}, {}
    for e in events:
        t = clean_desc(e.get("website_description") or e.get("description") or "")
        for x in set(split_sentences(t)):
            x = x.strip()
            if len(x.split()) >= 2:  # "Walk in." repeated on 18 rows is as much filler as a long blurb
                c[x] = c.get(x, 0) + 1
                names.setdefault(x, set()).add((e.get("name") or "").strip().lower())
    return frozenset(x for x, k in c.items() if k >= n and len(names[x]) >= 2)


# ---- the one line under every event --------------------------------------------------------------
# What it is and why you'd go, from the event's own short description. The pipeline fills a missing
# description with template copy (content/generator.py's voice bank and category lines, the website
# closers, tools/dedupe_descriptions.py's frames, preflight's retired signatures). Those sentences are
# read straight out of that code here, so a template sentence never reaches the page as if it were a
# fact about the event, and a new template line is recognized the day it is added.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HOLE = "Zqxhole"  # a {placeholder} or f-string field in a template; capitalized so a sentence still splits before it
_FILLER = None


def _norm(s):
    s = (s or "").lower().replace("’", "").replace("'", "")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _tpl_text(node):
    import ast
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else _HOLE for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _tpl_text(node.left), _tpl_text(node.right)
        return None if a is None or b is None else a + b
    return None


_PLAIN_CAPS = {"Tulsa", "Tulsas", "LGBTQIA", "LGBTQ", "I"}


def _generic(tpl):
    """A category line names nothing but Tulsa: no venue, group or person. 'LGBTQIA+ bowling leagues are pure
    community gold' is filler on any bowling night; 'AFFIRM is Cognitive Behavioral Therapy built for LGBTQ+
    youth' says what one event is, so it stays."""
    for sent in split_sentences(tpl.replace(_HOLE, " ")):
        for w in re.findall(r"[A-Za-z][A-Za-z'’]*", sent)[1:]:
            if w[0].isupper() and w.replace("'", "").replace("’", "") not in _PLAIN_CAPS:
                return False
    return True


def _filler():
    """(regex of template sentences, list of retired signature fragments), read from the pipeline's code."""
    global _FILLER
    if _FILLER is not None:
        return _FILLER
    import ast
    tpls, sigs = [], []

    def tree(rel):
        try:
            return ast.parse(open(os.path.join(_ROOT, rel), encoding="utf-8").read())
        except Exception:
            return None
    gen = tree(os.path.join("content", "generator.py"))
    for node in (gen.body if gen else []):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "_VOICE_BANK" for t in node.targets):
            try:
                tpls += [x for lines in ast.literal_eval(node.value).values() for x in lines]
            except Exception:
                pass
        if isinstance(node, ast.FunctionDef) and node.name == "_rule_based_enrich":
            for r in ast.walk(node):
                t = _tpl_text(r.value) if isinstance(r, ast.Return) and r.value is not None else None
                if t and _generic(t):
                    tpls.append(t)
        if isinstance(node, ast.FunctionDef) and node.name == "_rule_based_website_description":
            for r in ast.walk(node):
                if isinstance(r, ast.List) and r.elts and all(_tpl_text(x) for x in r.elts):
                    tpls += [_tpl_text(x) for x in r.elts]
    ded = tree(os.path.join("tools", "dedupe_descriptions.py"))
    for node in (ded.body if ded else []):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") in ("OPENERS", "WHERE", "CLOSERS") for t in node.targets):
            try:
                tpls += [re.sub(r"\{[a-z_]+\}", _HOLE, x) for x in ast.literal_eval(node.value)]
            except Exception:
                pass
    pre = tree(os.path.join("tools", "preflight_post.py"))
    for node in (pre.body if pre else []):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "TEMPLATE_SIGNATURES" for t in node.targets):
            try:
                sigs += [_norm(x) for x in ast.literal_eval(node.value)]
            except Exception:
                pass
    alts = set()
    for t in tpls:
        for sent in split_sentences(t):
            hole = _HOLE.lower()
            parts = [re.escape(p) for p in _norm(sent).split(hole)]
            rx = r"[a-z0-9 ]*?".join(parts).replace(r"\ ", " ")
            if len(_norm(sent).replace(hole, "").split()) >= 2:
                alts.add(rx)
    rx = re.compile("^(?:" + "|".join(sorted(alts, key=len, reverse=True)) + ")$") if alts else re.compile(r"(?!)")
    _FILLER = (rx, [s for s in sigs if s])
    return _FILLER


_JUNK = re.compile(r"https?://|\bwww\.|\b[\w.+-]+@[\w-]+\.\w+|\.(?:com|org|net)\b|\b[a-z0-9-]+\.(?:me|io|us|co|ly)/|"
                   r"\bshow\s*/\s*doors\b|\s\|\s|\(\d{3}\)\s*\d{3}-\d{4}|\b\d{3}[-.]\d{3}[-.]\d{4}\b|"
                   r"^\W*(?:tickets?|doors|admission|cost|price|location|address|where|when|join online)\s*:|"
                   r"[A-Za-z]/\d|·.*·", re.I)
_ISO = re.compile(r"\s*\b(?:at|on)?\s*\b20\d\d-\d\d-\d\dT\d\d:\d\d(?::\d\d)?(?:[-+]\d\d:?\d\d|Z)?")
_STOP = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with", "w", "s", "presents",
         "featuring", "live", "tulsa", "ok", "event"}


def is_filler(sent):
    """True for a template sentence the pipeline writes when it knows nothing about the event."""
    rx, sigs = _filler()
    n = _norm(sent)
    return bool(rx.match(n)) or any(s in n for s in sigs)


def _usable(sent, name, venue="", known=(), strict=False):
    s = sent.strip()
    n = _norm(s)
    if len(n.split()) < 4 or is_filler(s) or _JUNK.search(s) or _LOGISTICS.search(s):
        return False
    # the enrichment model's voice (round 5: 15 of 51 row lines, four on pick cards): a drag-mother endearment, a
    # stock phrase, or a line that talks to "you" and names nothing; and a line that only names the acts and venue
    from tools.site_list import generator_voice, lineup_only
    known = [name, venue] + list(known)
    if generator_voice(s, known) or lineup_only(s, known):
        return False
    # a pick card carries no line that talks to the reader at all
    if strict and re.search(r"\b(?:you|your|yourself)\b", s, re.I):
        return False
    # a sentence that only says the title and venue back ("Wade Forster at Cain's Ballroom.") tells the reader
    # nothing the row does not already show
    known = set(_norm(display_name(_off_tag(name)[1])).split()) | set(_norm(name).split()) | set(_norm(venue).split())
    if len([w for w in n.split() if w not in known and w not in _STOP]) < 2:
        return False
    # a run of scraped headings glued into one "sentence": mostly Capitalized Words, no verb rhythm
    long_words = [w for w in re.findall(r"[A-Za-z][A-Za-z'\u2019]+", s) if len(w) >= 4]
    if len(long_words) >= 12 and sum(w[0].isupper() for w in long_words) / len(long_words) > 0.6:
        return False
    return True


LINE_MAX = 200


_CONNECT = {"and", "with", "by", "of", "the", "a", "&", "at", "for", "from", "in", "on", "to"}


def _tidy_line(x, name=""):
    x = re.sub(r"^(?:hey|hi|hello)\s+(?:everyone|everybody|all|y'all|friends|folks)\s*[,!.]\s*", "", x, flags=re.I)
    x = re.sub(r"^\([^)]{0,40}\)\s*", "", x)  # a leading aside: "(Can you believe it???!!)"
    # "Stepping Into the Unknown: Films From the Bob Dylan Center Screening and Conversation with Director Steven
    # Jenkins ... Spanning decades and musical styles, this program ...": the title and a run of glued headings
    # come off, and the line starts where the real sentence does
    words, title = x.split(), _norm(name).split()
    if title and _norm(" ".join(words[:len(title) + 2])).split()[:len(title)] == title:
        k, j, caps = 0, 0, 0
        rest = [w for w in words]
        # skip the title's words
        while rest and k < len(title):
            k += len(_norm(rest[0]).split()) or 1
            rest.pop(0)
        for j, w in enumerate(rest):
            bare = re.sub(r"[^\w&]", "", w)
            if bare.lower() in _CONNECT:
                continue
            if bare[:1].isupper():
                caps += 1
                continue
            break
        if caps >= 4 and j > 0:
            start = max(i for i in range(j) if re.sub(r"[^\w&]", "", rest[i])[:1].isupper())
            x = " ".join(rest[start:])
    return x[:1].upper() + x[1:] if x else x


def _stale(sent, iso):
    # "comes to the Circle starting Wed 11/25" on a Dec 9 showing was written for another week (2026-12-11)
    from tools.site_list import stale_date_in
    return stale_date_in(sent, iso)


def _performers(e):
    out = []
    for p in (e.get("performer") or []):
        if isinstance(p, dict) and p.get("name"):
            out.append(p["name"])
        elif isinstance(p, str):
            out.append(p)
    return out


_SAID_STOP = set("with from that this they them their your into have will been just also only then than when what where here there some more most very".split())


def says_more(sent, said):
    """Does a sentence tell the reader something the words before it didn't? At least two new words, and half of what it says. (2026-12-31: the
    event of the week named the DJ, the drag host and the toast, then named all three again in the bar's words.)"""
    key = lambda t: {w[:4] for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if (len(w) > 3 or w.isdigit()) and w not in _SAID_STOP}  # noqa: E731
    new = key(sent)
    return len(new - key(said)) >= max(2, len(new) / 2)


def event_line(e, common=frozenset(), limit=LINE_MAX, fields=("source_description", "description", "website_description"),
               strict=False, said=""):
    """One line: what the event is and why you'd go, from its own short description (then the longer site copy
    if the short one held nothing real). Template filler, scraped junk and a line that repeats the title are
    dropped sentence by sentence. Nothing usable means no line at all, never a stand-in."""
    name = e.get("name", "") or ""
    venue = " ".join([e.get("venue", "") or "", e.get("location", "") or ""])
    # a sentence written from the event's own page and checked against it (tools/own_lines.py, 2026-12-30) comes first; the
    # event's own page has room for the organizer's words after it
    if e.get("own_line"):
        rest = event_line({k: v for k, v in e.items() if k not in ("own_line", "description", "website_description")}, common, limit - len(e["own_line"]), said=f"{e['own_line']} {name}") if limit > LINE_MAX else ""
        return (e["own_line"] + " " + rest).strip()
    from tools.site_list import generator_voice
    for field in fields:
        raw = _ISO.sub("", (e.get(field) or "").replace("`", "'"))
        sents = split_sentences(clean_desc(raw, common))
        # a field with one drag-mother endearment or stock phrase in it was written by the enrichment model, so none of
        # it is the source's: the Affinity Book Club's "Sugar, the only homework ... is showing up" paragraph lost
        # its "Sugar" and "baby" sentences and still put "Didn't crack the spine? It's a small, easy way to swap the
        # couch ..." on a pick card (round 5). Our own manual copy is filtered sentence by sentence instead.
        # (read before clean_desc, which strips the boilerplate sentences repeated across rows and with them the tell)
        if e.get("source") != "manual" and any(generator_voice(x) in ("persona", "stock") for x in split_sentences(raw)):
            continue
        keep = [_tidy_line(x.strip(), name) for x in sents]
        keep = [x for x in keep if _usable(x, name, venue, _performers(e), strict) and not _stale(x, e.get("date")) and (not said or says_more(x, said))]
        if not keep:
            continue
        line = keep[0]
        for x in keep[1:]:
            # a second sentence only while the line is still short; a question the line never answers stays off
            if len(line) >= limit * 0.45 or len(line) + 1 + len(x) > limit or x.endswith("?"):
                break
            line += " " + x
        if len(line) > limit + 40:  # one long sentence: cut at a word, say so with an ellipsis
            line = line[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        return line
    return ""


def _off_tag(name):
    """'Postponed Until January - Second Supper' -> ('Postponed until January', 'Second Supper')."""
    m = re.match(r"^\(?\s*(postponed|cancell?ed)\b([^-\u2013\u2014:)]*)\)?\s*[-\u2013\u2014:]?\s*(.+)$", name or "", re.I)
    if not m:
        return "", name
    return (m.group(1).capitalize() + re.sub(r"\b(Until|To|Till)\b", lambda x: x.group(1).lower(), m.group(2).rstrip())).strip(), m.group(3).strip()


_BARE_MEETING = re.compile(r"^" + _MON + r"\s+(?:meeting|meetup|gathering|session)s?$", re.I)


def row_title(e, keep_place=False):
    """'November Meeting' on Dec 13 reads wrong on its own (2026-12-11 review): a bare month-meeting title carries its
    group's name, 'Tulsa Page Turners: November Meeting' (round 8: the group's own name from its event page, not the
    URL slug 'tulsa-book-club-meetup'). Display only. keep_place keeps a title's ' at <venue>' for a note line, which
    prints no venue of its own."""
    n = (e.get("name") or "").strip()
    if _BARE_MEETING.match(n):
        grp = (e.get("group_name") or "").strip()
        if not grp:
            m = re.search(r"meetup\.com/([a-z0-9-]+)/", (e.get("url") or "").lower())
            grp = re.sub(r"(?:^|-)meetup(?:-|$)", "-", m.group(1)).replace("-", " ").strip().title() if m else ""
        if grp:
            n = f"{grp}: {n}"
    from tools.site_list import month_fixed_title, venue_in_title, title_note, exhibit_bundle, title_descriptor
    n = month_fixed_title(n, e.get("date"), " ".join(str(e.get(f) or "") for f in ("source_description", "description")))
    # 'Emo Orchestra @ Tulsa Theater' over 'Tulsa Theater', and 'UTulsa Alumni Exhibition closes Thursday' (round 6);
    # '... an outdoor installation at Tulsa Artist Fellowship' over that venue (round 8)
    v = e.get("venue") or e.get("location") or ""
    n = venue_in_title(n, v, at_form=not keep_place) or n
    # 'Tulsa Eagle Tuesday Karaoke' over 'Tulsa Eagle' (2026-12-30)
    lead = re.match(r"^%s\s+(?=[A-Z0-9]\S*\s+\S)" % re.escape(v.split(",")[0].strip()), n, re.I) if len(v.split(",")[0].strip()) > 5 and not keep_place else None
    n = n[lead.end():] if lead else n
    # round 8: three shows strung into one title lead with their venue; a work's lowercase description goes on a tag
    n = exhibit_bundle(n, v) or n
    n = title_descriptor(n)[0] or n
    return title_note(n)[0] or n


def shown_title(e):
    """The title exactly as the row shows it: the share text, the /e/ page and the slides use this one too (round 6:
    the top pick shared as 'Drag Brunch : dec. 12th - Christmas queens' and the Eagle's nights in capitals)."""
    return display_name(_off_tag(row_title(e))[1])


def venue_line(ctx, e):
    """The row's place line as plain text, the same words the row shows, 'Venue not posted, see the listing'
    included, for the /e/ page (round 6: four share pages had no venue line and one read 'Restaurant (varies')."""
    raw_v, glued = unglue_venue(ctx["clean_venue"](e.get("venue", "") or ""))
    loc = ctx["clean_venue"](e.get("location", "") or "")
    v = (f"{raw_v} \u00b7 {loc}" if raw_v else loc) if loc and loc.lower() not in raw_v.lower() else raw_v
    addr = ctx["extract_address"](e.get("location", "") or "") or ctx["extract_address"](e.get("venue", "") or "") or glued
    if addr and addr.lower() in v.lower():
        addr = ""
    host = (e.get("_host") or "").strip()
    if v:
        return ", ".join(x for x in (v, addr) if x) + (f". Hosted by {host}" if host else "")
    if addr:
        return addr
    return f"Venue not posted. Hosted by {host}" if host else "Venue not posted, see the listing"


def show_list(e, minutes):
    """[(start, '2:00 PM'), (start, '7:00 PM')] in page minutes for every show of the row (its shows, or the two a
    source names in its own words), in order; the row's one start when it has one; [] with no clock time."""
    from tools.site_list import showtimes
    shows = [x for x in (e.get("shows") or []) if x]
    if len(shows) < 2:
        shows = showtimes(" ".join(str(e.get(f) or "") for f in ("source_description", "description"))) or shows
    out = sorted({(m, x) for x in shows for m in [minutes(x)] if m < 9998})
    if not out:
        m = minutes(e.get("time"))
        out = [(m, (e.get("time") or "").strip())] if m < 9998 else []
    return out


_CLOCK = re.compile(r"\b(\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\.?)(?![a-z])", re.I)


def later_activity(e, minutes, after):
    """The latest clock time the row's own source posts after `after` and within eight hours of its first start, in
    page minutes (12:30 AM is minute 1470 of the night before), else None. Round 8: Bad Boys On The Block listed
    '9:30 PM - 10:30 PM' and read Over at 10:45 PM while its post says 'enter our dance competition after the show
    ... Competition at 12:30am'."""
    first = minutes(e.get("time"))
    if first >= 9998:
        return None
    text = " ".join(str(e.get(f) or "") for f in ("source_description", "description"))
    later = [x for x in (minutes(t) for t in _CLOCK.findall(text)) if x < 9998 and after < x <= first + 480]
    return max(later) if later else None


_HOURS = re.compile(r"(\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\.?)\s*(?:-|\u2013|\bto\b|\btill?\b|\buntil\b)\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\.?)", re.I)


def over_times(e, minutes):
    """(last start, end) in page minutes for the Over rule: the latest of the row's showtimes, and the end of a time
    range when the row has one, else None. A later activity its source posts (a competition after the show) moves
    the last start to it and drops the range's end (round 8)."""
    starts = [m for m, _ in show_list(e, minutes)] or [minutes(e.get("time"))]
    last = max(starts)
    m = re.search(r"(?:-|\u2013|\bto\b)\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m\.?)\s*$", e.get("time") or "", re.I)
    end = minutes(m.group(1)) if m else None
    if end is None and last < 9998:   # its own text gives the hours: "10 AM to 5 PM" was read as a second start at 5 (Tulsa Anime-Fest)
        for f in ("source_description", "description"):
            for x, y in _HOURS.findall(str(e.get(f) or "")):
                if end is None and minutes(x) == last:
                    end = minutes(y)
    if end is not None and (end >= 9998 or end <= last):
        end = None
    if last < 9998:
        later = later_activity(e, minutes, max(last, end or 0))
        if later is not None:
            return later, None
        # a night at a bar that posts no end goes till closing time: at 12:01 on New Year's the page said Club Majestic's party had wrapped (2026-12-31)
        if end is None and last >= 1200 and _at_a_bar(e):
            end = max(1560, last + 180)
    return last, end


def _at_a_bar(e):
    try:
        from eotw_selector import is_bar_venue
        return is_bar_venue(e)
    except Exception:
        return False


def _titled(name, esc):
    name = display_name(name)
    m = re.match(r"^(.{3,60}?):\s+(.{3,})$", name or "")
    return f"{esc(m.group(1))}: <em>{esc(m.group(2))}</em>" if m else esc(name)


def _minutes(t, parse):
    m = parse(t or "")
    if m >= 9998:
        return m
    return m + 1440 if m < 300 else m  # 12:30am belongs to the night before


def _block(t, parse):
    m = _minutes(t, parse)
    if m >= 9998:
        return "All day" if re.search(r"all\s*day", t or "", re.I) else "Time not posted"
    if m < 720:
        return "Morning"
    if m < 1020:
        return "Afternoon"
    if m < 1260:
        return "Evening"
    return "Late"


def _timebox(t, fmt, esc, cls="tm"):
    hour, ampm = fmt(t or "")
    if hour:
        small = f'<small class="event-ampm">{esc(ampm)}</small>' if ampm else ""
        return f'<div class="{cls} event-time-col"><b class="event-time">{esc(hour)}</b>{small}</div>'
    word = "All day" if re.search(r"all\s*day", t or "", re.I) else "TBA"
    return f'<div class="{cls}"><b class="w">{word}</b></div>'


def _never_feature():
    """What may be listed but never picked: the scraper's own list, and the slides' standing one (TouchTunes, Eagle
    Bingo and the like). Since the slides are drawn from this page's picks the page has to keep both (2026-12-30)."""
    try:
        from eotw_selector import _is_hard_skip
        from scraper.runner import _is_never_feature
        return lambda e: bool(e.get("never_feature")) or _is_never_feature(e) or _is_hard_skip(e)
    except Exception:
        return lambda e: bool(e.get("never_feature"))


_LISTING = re.compile(r"\b(season|closes|closing|exhibition|exhibit|on view|tba|tbd)\b", re.I)


def _listing(e):
    return not (e.get("time") or "").strip() and bool(_LISTING.search(e.get("name", "") or ""))


_CLOSED_NOTICE = re.compile(r"\b(?:closed|closing early|closes? (?:at |early|\d))", re.I)


def closed_notice(name):
    """'OKEQ Close 4pm' is an opening-hours note. It was Christmas Eve's top pick (2026-12-24)."""
    return bool(_CLOSED_NOTICE.search(name or ""))


# a room people go out for. A one-off there is worth a slot ahead of a regular gay night; a casino lounge's band or a comic nobody
# here vouches for is not (2026-12-30: the rehearsal for January 8 put a stand-up ahead of Club Majestic's contest)
_ROOM = re.compile(r"(?i)hard rock live|cain'?s ballroom|bok center|tulsa theater|performing arts center|river spirit|\bthe cove\b|amphitheat|"
                   r"circle cinema|philbrook|gilcrease|woody guthrie|living arts|church studio|guthrie green|lynn riggs")
_STANDUP = re.compile(r"(?i)\bcomedy (?:club|show|night)\b|\bstand-?up\b|\bcomedians?\b|\bcomics?\b")
_DEAL = re.compile(r"(?i)\bhappy hour\b|\bthirsty\b|\btea party\b|\bdrink|\bspecials?\b")
_SHOW = re.compile(r"(?i)\bdrag\b|\bshow\b|\bcontest\b|\bcompetition\b|\btalent\b|\bdance\b|\bball\b")


def worth_it(e):
    from tools import specials as S
    return S.stage(e) or bool(_ROOM.search(e.get("venue") or ""))


def one_offs(ctx, day, rows, picks, nf, checkable, since=17):
    """Things that aren't on every week and aren't a gay night, from `since` o'clock on. Before 5 PM only what we have a checked sentence for."""
    from eotw_selector import rarity
    deck = [p.get("name") for p in (ctx["featured_by_day"].get(day) or [])]
    taken = {id(ep[0]) for ep in picks}
    ok = [e for e in rows if id(e) not in taken and not nf(e) and checkable(e) and ctx["score"](e) == 2
          and rarity(e, ctx["fresh"]) == 0 and since * 60 <= ctx["minutes"](e.get("time")) < 9999
          and (ctx["minutes"](e.get("time")) >= 17 * 60 or e.get("own_line"))]
    ok.sort(key=lambda e: (not worth_it(e), bool(_STANDUP.search(f"{e.get('name')} {e.get('venue')}")), e.get("name") not in deck, ctx["minutes"](e.get("time"))))
    return [(e, {}) for e in ok]


def one_off_fill(ctx, day, rows, picks, nf, checkable):
    """A day short of three picks gets real one-offs away from the bars before it gets an empty slot
    (2026-12-25: "not just bar events but like actual good events that don't happen all the time"). Evening only, 2
    drillers or more, with a page a reader can check; the slide deck's own picks go first."""
    return one_offs(ctx, day, rows, picks, nf, checkable)[:3 - len(picks)]


def specials_book(ctx):
    """tools/specials.py read over the rows this page shows, so the page, the slides and the Reel name the same specials."""
    if "book" not in ctx:
        from tools import specials
        week = ctx.get("week_key") or __import__("config").current_week_key()
        by_day = ctx.get("events_by_day")
        if by_day is None:   # a check that hands day_picks one day's rows and nothing else
            return specials.Book(week, rows=[])
        ctx["book"] = specials.Book(week, rows=[e for d in DAYS for e in by_day[d]])
    return ctx["book"]


def week_specials(ctx, first=None):
    """[(row, card)]: the week's specials among the rows this page shows. The rail shows what is still ahead; the build writes the whole
    week's list down (data/events/<wk>_rendered.json) for the slides, so the cover never names what the page doesn't."""
    from tools import specials as S
    return S.chosen(specials_book(ctx), first=first, pool=_special_pool(ctx))


def _special_pool(ctx):
    book, nf0, offs = specials_book(ctx), _never_feature(), ctx.get("off_links") or {}
    return [e for e in book.rows if not (nf0(e) or _off_tag(e.get("name", ""))[0] or (e.get("date", ""), _link(e)) in offs
                                         or _listing(e) or closed_notice(e.get("name", "")))]


def box_rows(ctx):
    """The rows of the "this week" box in the articles (docs/js/week-box.js): the front page's "Not every week" for each day still to come, with
    the event of the week. Until 2026-12-31 the box took the first eight rows of the week: it opened New Year's Eve with a Zoom meditation
    and a weekly bar night, both over."""
    from tools import specials as S, venue_now as V
    out = []
    for e, card, on in specials_by_day(ctx, above=False):
        out.append({"name": card["title"], "venue": e.get("venue", ""), "place": card["venue"], "date": e["date"], "day_short": f'{S._day(e["date"]):%a}'.upper(), "time": e.get("time", ""),
                    "when": V.when(e.get("time")), "why": card["tag"], "url": _link(e) or "", "till": V.till(e), "on": on, "lgbtq_relevant": bool(S.gay(e))})
    return sorted(out, key=lambda r: (r["date"], V.minutes(r["time"]), r["name"]))


def specials_by_day(ctx, above=True):
    """[(row, card, ["2027-01-01:0", ...])]: for every day still to come, that day's own list and the row's place in it. The page is built
    once or twice a week, so home-v2.js shows the reader's day; before, the row still opened on New Year's Eve on January 2."""
    from tools import specials as S
    book, pool, out = specials_book(ctx), _special_pool(ctx), {}
    # the box right above this row already has the event of the week, with more room for it: the row starts with the next best (2026-12-31)
    above = ((ctx.get("eotw_shown") or ("",))[0] or "").strip().lower() if above else ""
    shown_above = lambda e: bool(above) and (e.get("name") or "").strip().lower() == above  # noqa: E731
    others = [e for e in pool if not shown_above(e)]
    today = ctx["day_dates"][ctx["days_ordered"][0]].isoformat()
    for d in sorted(x.isoformat() for x in ctx["day_dates"].values() if x.isoformat() >= today):
        got = [x for x in S.chosen(book, first=d, pool=pool) if not shown_above(x[0])]
        if len(got) < S.FEWEST and d > today:   # a week written by hand runs short by the weekend: the rule fills it up
            more = [(e, S.card(book, e, lab)) for e, lab in S.pick(book, d, others) if not any(S.same_show(e, x) for x, _ in got)]
            got = got + more[:S.FEWEST - len(got)]
        for n, (e, card) in enumerate(got):
            out.setdefault(id(e), (e, card, []))[2].append(f"{d}:{n}")
    return list(out.values())


def specials_rail(ctx):
    """The page's first rail: what is still ahead this week that doesn't happen every week, best first, with why."""
    from tools import specials as S
    esc = ctx["esc"]
    today = ctx["day_dates"][ctx["days_ordered"][0]].isoformat()
    picks = specials_by_day(ctx)
    if not picks:
        return ""
    cards = []
    for e, card, on in picks:
        st, en = over_times(e, ctx["minutes"])
        cid, url = ctx["card_id"](e), _link(e)
        href, ext = (esc(url), ' target="_blank" rel="noopener"') if url else (f"/e/{cid}.html", "")
        day = S._day(e["date"])
        where = " \u00b7 ".join(x for x in (card["venue"], card["price"]) if x)
        line = card["short"]
        title = _titled(row_title(e), esc) if card["title"] == S.title_of(e) else esc(card["title"])
        cards.append(f'<article class="spk" data-date="{e["date"]}" data-on="{" ".join(on)}"' + (f' data-start="{st}"' if st < 9998 else "")
                     + (f' data-end="{en}"' if en else "") + ("" if on[0].startswith(today) else " hidden") + f'><span class="why">{esc(card["tag"])}</span>'
                     f'<div class="wd">{day:%A}, {day:%b} {day.day} \u00b7 {esc(card["time"])}</div>'
                     f'<h4><a href="{href}"{ext}>{title}</a></h4><div class="at">{esc(where)}</div>'
                     + (f"<p>{esc(line)}</p>" if line else "")
                     + f'<div class="bot">{drillers(ctx["score"](e), label=False)}<a href="#{cid}" data-jump="{cid}">On the list</a></div></article>')
    return ('<div class="sprail" id="specials"><div class="sp-head"><h3>Not every week</h3>'
            '<span class="sub">Best first \u00b7 <a href="guides/every-week-in-gay-tulsa.html">The regular nights</a> \u00b7 <a href="guides/dates-worth-saving.html">Months ahead</a></span></div><div class="sp-row">' + "".join(cards) + "</div></div>")


def boxed(ctx, e):
    """May this first pick carry the box and the "Top pick" tag, on the slide and on the page alike? Something special, gay or citywide
    may; a regular night never does, so a day that has only those has no box ("I don't want to keep highlighting events that
    happen every week", the owner, 2026-12-30)."""
    from tools import specials as S
    if (e.get("name", "") or "").strip().lower() in {n.strip().lower() for n, _ in (ctx.get("eotw_keys") or set())}:
        return True
    book = specials_book(ctx)
    return book.kind(e) != 2 and bool(S.badge(book, e) or S.relevant(e))


def picked_before(ctx, day):
    """The rows that took a slot on an earlier day of this week. A show seen on Friday's slide waits on Saturday until
    nothing new is left (2026-12-30: Rocky Horror took a slot on both nights)."""
    by_day = ctx.get("events_by_day")
    if by_day is None or day not in DAYS:
        return []
    memo, out = ctx.setdefault("picked_on", {}), []
    for d in DAYS[:DAYS.index(day)]:
        if d not in memo:
            memo[d] = [e for e, _ in day_picks(ctx, d, by_day[d])]
        out += memo[d]
    return out


def edited_picks(ctx, day, rows):
    """The edited day (tools/day_plan.py): three kinds of outing, each with a headline that says why to go. What the week's cover announces
    for that night has to be among them, or the cover would promise what the day's slide doesn't show, and it leads."""
    from tools import day_plan as DP, specials as S
    iso = ctx["day_dates"][day].isoformat() if "day_dates" in ctx else next((e.get("date", "") for e in rows), "")
    nf, offs, sure = _never_feature(), ctx.get("off_links") or {}, S.confirmed_rows(specials_book(ctx))
    # an exhibit without an hour is no pick of the page's own (_listing), but the editor is only offered one on a day with fewer than three choices
    usable = lambda e: not (nf(e) or _off_tag(e.get("name", ""))[0] or (e.get("date", ""), _link(e)) in offs or closed_notice(e.get("name", ""))) and sure(e)
    edited = DP.picks(iso, rows, usable=usable) if iso else []
    if not edited:
        return []
    name = lambda e: (e.get("name") or "").strip().lower()
    eotw = {n.strip().lower() for n, _ in (ctx.get("eotw_keys") or set())}
    cover = [name(e) for e, _ in week_specials(ctx) if e.get("date") == iso] if ctx.get("events_by_day") is not None else []
    due = [name(e) for e in rows if name(e) in eotw] + cover
    gone = [n for n in due if n not in {name(e) for e, _ in edited}]
    if gone:
        ctx.setdefault("plan_misses", {})[day] = gone
        return []
    ctx.setdefault("pick_notes", {})[day] = "the edited day"
    return sorted(edited, key=lambda ep: due.index(name(ep[0])) if name(ep[0]) in due else len(due))


def day_picks(ctx, day, rows):
    """The day's three: the edited day when there is one, topped up with (or else made of) what drafted_picks finds."""
    edited = edited_picks(ctx, day, rows)
    if len(edited) >= 3:
        return edited
    drafted = drafted_picks(ctx, day, rows)
    if not edited:
        return drafted
    has, at = {(e.get("name") or "").strip().lower() for e, _ in edited}, {(e.get("venue") or "").strip().lower() for e, _ in edited}
    more = [ep for ep in drafted if (ep[0].get("name") or "").strip().lower() not in has]
    from tools.specials import outing
    bar = any(outing(e) == "bar" for e, _ in edited)   # one bar night a day at most, so a second one fills the day only when nothing else is left
    return edited + sorted(more, key=lambda ep: (bar and outing(ep[0]) == "bar", (ep[0].get("venue") or "").strip().lower() in at))[:3 - len(edited)]


def drafted_picks(ctx, day, rows):
    """The day's three, straight from the deck (slide_manifest featured_by_day), each one
    re-checked live, topped up from the day's highest scores if the deck's pick is gone."""
    nf0 = _never_feature()
    offs = ctx.get("off_links") or {}
    nf = lambda e: nf0(e) or bool(_off_tag(e.get("name", ""))[0]) or (e.get("date", ""), _link(e)) in offs or _listing(e) or closed_notice(e.get("name", ""))
    by_key = {(e.get("name", ""), e.get("date", "")): e for e in rows}
    picks, seen = [], set()
    eotw = {n.strip().lower() for n, _ in (ctx.get("eotw_keys") or set())}
    is_eotw = lambda e: (e.get("name", "") or "").strip().lower() in eotw
    # the event of the week on its own night leads that day (Council Oak's closing night, Friday)
    for e in rows:
        if is_eotw(e) and not nf(e) and id(e) not in seen:
            picks.append((e, {}))
            seen.add(id(e))
    # then what doesn't happen every week (tools/specials.py), whatever its score
    from tools import specials as S
    book = specials_book(ctx)
    iso = ctx["day_dates"][day].isoformat() if "day_dates" in ctx else next((e.get("date", "") for e in rows), "")
    before = picked_before(ctx, day)
    told = lambda e: book.repeats_this_week(e) or any(book.same_night(e, x) for x in before)
    again = []   # a night the week has already shown (a weekly karaoke, or a special's second night) waits until nothing new is left
    for e in S.day_order(book, iso, rows):
        if book.label(e) and id(e) not in seen and not nf(e):
            (again if told(e) else picks).append((e, {}))
            seen.add(id(e))
    for p in (ctx["featured_by_day"].get(day) or []):
        e = by_key.get((p.get("name", ""), p.get("date", "")))
        # the deck's pick is re-scored live: W50's Sunday slide featured the "Pride Invitational", a competition at
        # Expo Square that scores 2 once "Pride" there needs a second sign (2026-12-11 review)
        if e is not None and id(e) not in seen and not nf(e) and ctx["score"](e) >= 3 and not told(e):
            # a deck drawn from an edited day has headlines in it; without that day's plan the row is an ordinary pick again (the page build
            # stopped here in a rehearsal, 2026-12-31)
            picks.append((e, {k: v for k, v in p.items() if k != "hook"}))
            seen.add(id(e))
    # top-ups: one-off nights before the weekly regulars, then by score, then by time
    weekly = lambda x: 1 if (x.get("source") == "recurring" or re.search(r"\b(weekly|every week)\b", (x.get("description") or "").lower())) else 0
    for e in sorted(rows, key=lambda x: (weekly(x), -ctx["score"](x), ctx["minutes"](x.get("time")))):
        if id(e) not in seen and not nf(e) and ctx["score"](e) >= 3:
            (again if told(e) else picks).append((e, {}))
            seen.add(id(e))
    # confirmed first (round 8): a pick is the page's recommendation, so a row whose link a reader can open and check
    # (the event's own page, a dated post, the organizer's site) goes before one resting on a login-walled Facebook
    # event or a bare Instagram profile that names no date. The latter is kept only when the day has no checkable row
    # to take its place, and the build records why (ctx["pick_notes"], written to the rendered list).
    from tools.site_list import link_rank
    checkable = lambda e: link_rank(_link(e) or "") in (0, 1, 2)
    # and a row its own source backs up before one nobody could check: the slides are drawn from these picks, and the check
    # before posting stops a slide that names an unconfirmed one (tools/truth_status.py; 2026-12-30)
    conf = S.confirmed_rows(book)
    sure = lambda e: 0 if conf(e) else 1
    lead = [ep for ep in picks if is_eotw(ep[0])]

    def slot(ep):   # a page a reader can check first; then a special that has none, ahead of a checkable weekly night
        e, kind = ep[0], book.kind(ep[0])
        if kind == 0 and S.tier_of(book.label(e)) < 2:
            return 0   # an opening, a one-night party or a new theme: the Eagle's New Year's Eve gave way to a film (W53)
        if kind < 2 and (checkable(e) or kind == 0):
            return 0 if checkable(e) else 1
        if kind == 1 and S.gay(e) and conf(e):
            return 1.5   # The Max's drag show, first and third Wednesday, links to the bar's Instagram only: still before a weekly night (2026-12-31)
        # the regular nights that fill what is left: something to see before a drink price, and a gay bar whose night was read off its
        # own posts isn't put behind a book group for linking to Instagram only (2026-12-30)
        if kind == 2 and S.gay(e) and (checkable(e) or conf(e)):
            return 2.5 if _DEAL.search(e.get("name") or "") else 2 if _SHOW.search(e.get("name") or "") else 2.2
        if kind == 3 and S.gay(e) and conf(e):
            return 2.3   # Queer Crafters Club is an evening with people; Thirsty Thursday is a price
        return 2.7 if checkable(e) else 3
    from eotw_selector import Freshness, rarity
    if "fresh" not in ctx:
        try:
            ctx["fresh"] = Freshness.for_week(ctx.get("week_key") or __import__("config").current_week_key())
        except Exception:
            ctx["fresh"] = None
    why = []
    picks = lead + sorted((ep for ep in picks if not is_eotw(ep[0])), key=lambda ep: (sure(ep[0]), slot(ep)))
    again.sort(key=lambda ep: sure(ep[0]))
    # repeats only fill leftover space (2026-12-30): when a weekly night would take a slot, the day's best evening one-off
    # takes one first (New Year's Day at Cain's gave way to the Eagle's Friday happy hour). One, so the page stays gay.
    late = [ep for ep in again if book.kind(ep[0]) == 0]   # a special's second night: after anything new, before a weekly night
    again = [ep for ep in again if book.kind(ep[0]) != 0]
    fresh = lambda e: nf(e) or told(e) or not conf(e)
    if any(book.kind(e) == 2 for e, _ in picks[:3]):
        once = [ep for ep in one_offs(ctx, day, rows, picks[:2], fresh, checkable) if worth_it(ep[0])][:1] or late[:1]
        if once:
            late = [ep for ep in late if ep[0] is not once[0][0]]
            k = next(i for i, (e, _) in enumerate(picks[:3]) if book.kind(e) == 2)
            picks[k:k] = once
            why.append("a one-off ahead of a weekly night: " + display_name(row_title(once[0][0])))
    # and never two regular nights on one day while something else is on, an afternoon included (2026-12-31, the owner: "it looks like
    # we're still just posting bar events"). Tuesday's slide had two Eagle nights and left out a free bird day at Gathering Place.
    # From January 4 one bar night or party a day at most, special or not: his yes of the same day, and the same for an edited day.
    from tools.day_plan import START
    if iso >= START:   # the first bar night keeps its place, the others go behind everything else in line (the opening of a play, say)
        later = [ep for ep in picks if S.outing(ep[0]) == "bar"][1:]
        picks = [ep for ep in picks if not any(ep is x for x in later)] + later

    def second():
        if iso < START:   # the week of December 28 is posted: its page keeps the three its slides show
            return []
        regular = [i for i, (e, _) in enumerate(picks[:3]) if book.kind(e) == 2]
        bars = [i for i, (e, _) in enumerate(picks[:3]) if S.outing(e) == "bar"]
        return (regular[1:] or bars[1:])[:1]

    while second():
        # never a casino lounge band or a comic: that is one more bar, and a checked sentence means there is something to say about it
        other = [ep for ep in one_offs(ctx, day, rows, picks[:3], fresh, checkable, since=9) if ep[0].get("own_line")
                 and S.outing(ep[0]) != "bar" and not re.search(r"(?i)riffs|track 5|amp bar|casino|\bbar\b|lounge", ep[0].get("venue") or "")
                 and not _STANDUP.search(f"{ep[0].get('name')} {ep[0].get('venue')}")][:1]
        if not other:
            break
        k = second()[0]
        picks[k:k] = other
        why.append("something else ahead of a second weekly night: " + display_name(row_title(other[0][0])))
    picks = picks[:3]
    unchk = [ep[0] for ep in picks if not checkable(ep[0])]
    if unchk:
        kind = {3: "a Facebook event, which asks a reader to log in", 4: "the venue's Instagram profile, which names no date"}
        why.append("no checkable alternative: " + "; ".join(
            f"{display_name(row_title(e))} links only {kind.get(link_rank(_link(e) or ''), 'no page a reader can open')}"
            for e in unchk) + f", and no other {day} row that qualifies has a page a reader can check")
    fill = one_off_fill(ctx, day, rows, picks, fresh, checkable) if len(picks) < 3 else []
    if fill:
        why.append("one-offs away from the bars filling the day: " + "; ".join(display_name(row_title(e)) for e, _ in fill))
    picks += fill
    picks += late[:3 - len(picks)]
    picks += again[:3 - len(picks)]
    if len(picks) < 3:
        # three every day is the owner's rule. What is left is only listed things, so the slide shows one without a box: the exhibition
        # at Gathering Place on a Monday with two real nights out. Never a service, a meeting, a closing note or a row nobody confirmed.
        got = {id(ep[0]) for ep in picks}
        spare = [e for e in rows if id(e) not in got and not nf0(e) and not _off_tag(e.get("name", ""))[0] and not closed_notice(e.get("name", ""))
                 and (e.get("date", ""), _link(e)) not in offs and _link(e) and conf(e) and ctx["score"](e) >= 2 and not told(e)]
        spare.sort(key=lambda e: (bool(_STANDUP.search(f"{e.get('name')} {e.get('venue')}")), not worth_it(e), not (17 * 60 <= ctx["minutes"](e.get("time")) < 9999), ctx["minutes"](e.get("time"))))
        spare = spare[:3 - len(picks)] if ctx.get("events_by_day") is not None else []
        if spare:
            why.append("listed things filling the day, never boxed: " + "; ".join(display_name(row_title(e)) for e in spare))
        picks += [(e, {}) for e in spare]
    if len(picks) < 3:
        n = sum(1 for e in rows if not nf(e) and ctx["score"](e) >= 3)
        one = n == 1
        why.append(f"{len(picks)} of 3: only {n} {day} row{'' if one else 's'} score{'s' if one else ''} 3 drillers or more "
                   f"and {'is' if one else 'are'} a night out, not a service, a support meeting, a standing deal or an "
                   "unconfirmed listing")
    ctx.setdefault("pick_notes", {})[day] = ". ".join(why)
    # the top pick is the strongest of the three: the event of the week first, then the deck's own picks before
    # top-ups, then by score, then by time
    # 2026-12-25: what doesn't happen every week beats what does, whatever its score (a weekly drag night scores 5 and led
    # every Thursday); the slide deck's own top pick settles a tie, so the page and the slides agree
    deck_top = next((p.get("name") for p in (ctx["featured_by_day"].get(day) or [])), None)
    # a one-off that isn't gay (a film, a rock show) never leads over a gay event, even a quiet monthly group's
    kind = lambda e: 1.75 if book.kind(e) == 1 and ctx["score"](e) < 3 else book.kind(e)
    picks.sort(key=lambda ep: (0 if is_eotw(ep[0]) else 1, kind(ep[0]),
                               ctx["score"](ep[0]) < 3, rarity(ep[0], ctx["fresh"]) // 2,
                               0 if ep[1] and ep[0].get("name") == deck_top else 1, -ctx["score"](ep[0]), ctx["minutes"](ep[0].get("time")),
                               0 if ep[1] else 1))
    return picks


def stand_ins(ctx, rows, picks):
    """What the first screen names once the day's three are over, best first. At 6:30 PM on a Saturday with 21 events it named one, and at
    9:30 PM it was already on to Sunday while the bars were filling up (rehearsal of January 9, seen 2027-01-01). Queer things first, then
    what isn't on every week, then anything away from the bars. From the rest of town only a one-off on a real stage: never a comic or a
    casino lounge band. Never a service, a closing note or a row nobody confirmed."""
    from tools import specials as S
    book, nf = specials_book(ctx), _never_feature()
    offs, conf, mins = ctx.get("off_links") or {}, S.confirmed_rows(book), ctx["minutes"]
    taken = {id(e) for e, _ in picks}
    ok = [e for e in rows if id(e) not in taken and not nf(e) and not _off_tag(e.get("name", ""))[0] and (e.get("date", ""), _link(e)) not in offs
          and not S.blocked(e) and conf(e) and mins(e.get("time")) < 9998
          and (S.gay(e) and ctx["score"](e) >= 3 or worth_it(e) and book.kind(e) < 2 and not _STANDUP.search(f"{e.get('name')} {e.get('venue')}")
               and not re.search(r"(?i)riffs|track 5|amp bar|casino|\bbar\b|lounge", e.get("venue") or ""))]
    return sorted(ok, key=lambda e: (not S.gay(e), book.kind(e), S.outing(e) == "bar", -ctx["score"](e), mins(e.get("time"))))


def shows_attr(e, ctx):
    """Every start of a row with two shows, so the first screen names the one still to come: at 6:30 PM it gave a play's matinee time."""
    shows = show_list(e, ctx["minutes"])
    return [[m, *ctx["format_time"](label)] for m, label in shows] if len(shows) > 1 else []


def next_rows(ctx, rows, picks):
    """The stand-ins as the page's script reads them: name, place, link, label, start and end in minutes, kind of outing, and "r" for one that
    is on every week."""
    from tools import specials as S
    out = []
    for e in stand_ins(ctx, rows, picks)[:12]:
        st, en = over_times(e, ctx["minutes"])
        hour, ampm = ctx["format_time"](e.get("time"))
        venue = unglue_venue(ctx["clean_venue"](e.get("venue", "") or "") or ctx["clean_venue"](e.get("location", "") or ""))[0]
        out.append({"n": quick_name(e, ctx), "v": venue, "u": _link(e) or f"/e/{ctx['card_id'](e)}.html", "w": S.badge(specials_book(ctx), e) or "",
                    "s": st, "e": en or 0, "k": S.outing(e), "r": int(specials_book(ctx).kind(e) > 1), "h": hour, "a": ampm, "sh": shows_attr(e, ctx)})
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def unglue_venue(v):
    """'Woody Guthrie Center102 E Reconciliation Way' -> ('Woody Guthrie Center', '102 E Reconciliation Way')."""
    from tools.site_list import tidy_venue
    v = tidy_venue(v)
    m = re.match(r"^(.*?(?:[^\W\d_]|\)))(\d{2,5}\s+[NSEW]?\.?\s*\S.*)$", v or "")
    return (m.group(1).strip(), m.group(2).strip()) if m else (v or "", "")


def share_text(ctx, e):
    """'Name | at Venue | Friday, December 11 | 9:30 PM', exactly as the old cards built it."""
    from datetime import datetime
    parts = [shown_title(e)]
    v = ctx["clean_venue"](e.get("venue", "") or "") or ctx["clean_venue"](e.get("location", "") or "")
    v = unglue_venue(v)[0]
    if re.match(r"^\s*(online|virtual|zoom)\b", v or "", re.I):
        # "Online, on Zoom" is not a place to be at (round 7: Lambda Unity shared as "at Online")
        parts.append("on Zoom" if re.search(r"zoom", v, re.I) else "online")
    elif v:
        # 'A local restaurant (see the club's calendar)' is a description, not a name: 'at a local restaurant' (round 8)
        parts.append("at " + re.sub(r"^(A|An|The)\s+(?=[a-z])", lambda m: m.group(1).lower() + " ", v))
    try:
        d = datetime.strptime(e.get("date", ""), "%Y-%m-%d")
        parts.append(d.strftime("%A, %B ") + str(d.day))
    except Exception:
        pass
    hour, ampm = ctx["format_time"](e.get("time") or "")
    if hour:
        parts.append(f"{hour} {ampm}".strip())
    return " | ".join(parts)


def _link(e):
    from tools.site_list import best_link
    return best_link(e)


def off_links(events):
    """(date, link) -> 'Postponed until January' for every postponed or cancelled row, so its twin under another
    name ('Second Supper Community Dinner @ OKEQ / Dec 2026') says the same thing and is never a pick."""
    out = {}
    for e in events:
        off, _ = _off_tag(e.get("name", ""))
        if off and _link(e):
            out[(e.get("date", ""), _link(e))] = off
    return out


SHARE_ICON = ('<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" fill="none" '
              'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12v7a1 1 0 0 0 1 '
              '1h14a1 1 0 0 0 1-1v-7"/><path d="M12 3v12"/><path d="M7.5 7.5 12 3l4.5 4.5"/></svg>')


# Words a reader types that the row's own text may not hold (round 6: "trans" found none of the Trans chip's three
# rows, "drag" one of the Drag chip's two). Each type adds its label and these; a bar adds what people call it.
# what a type is called, never the other activities that share its chip: "karaoke" found the symphony and Gaymer
# Night, and "bingo" found ten rows, because every games row carried "games trivia karaoke bingo" (round 7)
# What a reader calls each type: the chip's own nouns and their plain synonyms, never the activities inside it
# ("Games, trivia and karaoke" made the symphony and Gaymer Night answer to "bingo"; round 7).
_TYPE_WORDS = {"trans": "trans transgender nonbinary non-binary", "women": "women lesbian sapphic",
               "drag": "drag queens", "bar": "bar bars", "party": "party dance party",
               "music": "music live music", "comedy": "comedy", "fitness": "sports fitness",
               "community": "community", "games": "games", "stage": "stage", "classes": "classes class",
               "food": "food", "market": "market markets", "holiday": "holiday", "charity": "fundraiser fundraisers"}
_VENUE_WORDS = [(r"yellow brick", "ybr"), (r"club majestic|124 n boston", "majestic club majestic"),
                (r"tulsa eagle|1338 e 3rd", "tulsa eagle eagle"), (r"equality center|621 e 4th", "okeq equality center"),
                (r"elote", "elote"), (r"\bdvl\b", "dvl")]


def search_terms(e, typ, score, line, venue_bits):
    """What a row answers to in the search box: what it shows, plus what its type is called, its driller label,
    its host and what people call its venue. Not the type chip's label: "Games, trivia and karaoke" made every games
    row answer to "karaoke" (round 7)."""
    place = " ".join(venue_bits).lower()
    extra = [_TYPE_WORDS.get(typ, typ if typ != "other" else ""), LABELS[max(1, min(5, int(score or 1)))],
             (e.get("_host") or "")] + [w for rx, w in _VENUE_WORDS if re.search(rx, place + " " + (e.get("name") or "").lower())]
    if score >= 4:
        extra.append("lgbtq queer gay")
    return " ".join([shown_title(e)] + list(venue_bits) + [line] + extra).lower()


def _row(ctx, e, rank, is_eotw):
    esc = ctx["esc"]
    cid = ctx["card_id"](e)
    t = (e.get("time") or "").strip()
    name = e.get("name", "")
    raw_v, glued = unglue_venue(ctx["clean_venue"](e.get("venue", "") or ""))
    venue = esc(raw_v)
    loc = e.get("location", "") or ""
    loc_clean = esc(ctx["clean_venue"](loc))
    venue_str = (f"{venue} &middot; {loc_clean}" if venue else loc_clean) if loc_clean and loc_clean.lower() not in venue.lower() else venue
    addr = ctx["extract_address"](loc) or ctx["extract_address"](e.get("venue", "") or "")
    if glued and not addr:
        addr = glued
    addr_txt = addr if addr and addr.lower() not in venue_str.lower() else ""
    addr = esc(addr_txt)
    line = (ctx.get("lines") or {}).get(id(e))
    if line is None:
        line = event_line(e, ctx.get("common", frozenset()))
    typ = (ctx.get("types") or {}).get(id(e)) or event_type(e, line)
    off, shown = _off_tag(row_title(e))
    if not off:
        off = e.get("_off") or (ctx.get("off_links") or {}).get((e.get("date", ""), _link(e)), "")
    url = _link(e)
    href = esc(url) if url else f"/e/{cid}.html"
    ext = ' target="_blank" rel="noopener"' if url else ""
    score = ctx["score"](e)
    # search reads what the row shows: the mapped venue name ("Tulsa Eagle"), not only the raw address the scraper
    # kept ("1338 E 3rd St"), which is why "eagle" found 5 of the 10 Eagle rows (2026-12-11 review)
    q = search_terms(e, typ, score, line, [raw_v, ctx["clean_venue"](loc), addr_txt])
    share = share_text(ctx, e)
    adr_html = f'<span class="adr event-address">{addr}</span>' if addr else ""
    run = f'<span class="tag-run">{esc(e["_run"])}</span>' if e.get("_run") else ""
    from tools.site_list import title_note
    note = title_note(e.get("name") or "")[1]
    if note and not e.get("_run"):  # 'closes Thursday' came off the title; the run tag says it when there is one
        run += f'<span class="tag-run">{esc(note)}</span>'
    from tools.site_list import title_descriptor, venue_in_title, month_note
    work = title_descriptor(venue_in_title(name, e.get("venue") or e.get("location") or "") or name)[1]
    if work:  # 'an outdoor installation' came off the title (round 8)
        run += f'<span class="tag-run">{esc(work)}</span>'
    mn = month_note(name, e.get("date"), " ".join(str(e.get(f) or "") for f in ("source_description", "description")))
    if mn:  # the source titles the Dec 13 meeting 'November Meeting' and says why: it discusses the November book
        run += f'<span class="tag-run tag-month">{esc(mn)}</span>'
    from tools.site_list import first_timer_note
    ft = first_timer_note(e)
    if ft:  # OKEQ's support groups ask first-timers for an interview first, and say how (round 7)
        run += f'<span class="tag-run tag-first">{esc(ft)}</span>'
    if e.get("sold_out"):  # the venue says so in its listing (round 7: LowDown's Holiday Jazz Affair)
        run += '<span class="tag-off tag-soldout">Sold out</span>'
    if e.get("time_doors"):  # the start is the show; the doors time the source gives goes on a tag (round 6)
        run += f'<span class="tag-run tag-doors">Doors {esc(e["time_doors"])}</span>'
    shows = [x for x in (e.get("shows") or []) if x]
    if len(shows) > 1:  # "Shows at 9:30 PM and 11:00 PM": the club posted two (round 5)
        run += f'<span class="tag-run tag-shows">Shows at {esc(", ".join(shows[:-1]))} and {esc(shows[-1])}</span>'
    tag = (('<span class="pick">Event of the week</span>' if is_eotw else "")
           + ('<span class="tag-q" title="Four or five drillers">LGBTQ+</span>' if score >= 4 else "")
           + (f'<span class="tag-off">{esc(off)}</span>' if off else ""))
    img = event_image(e, ctx.get("docs_dir", ""))
    # the flyer sits in a fixed 72px box with its size in the markup, so nothing moves when it loads
    th = (f'<a class="th" href="{esc(img)}" target="_blank" rel="noopener"><img src="{esc(img)}" '
          f'alt="Flyer for {esc(display_name(shown))}" loading="lazy" decoding="async" width="72" height="72"></a>') if img else ""
    host_v = (e.get("_host") or "").strip()
    # who puts it on, when the source names a host the title hides ("10th Annual Pride Invitational" is Pride
    # Gymnastics Academy's meet, a "Sporting Event" on Expo Square's page; round 5)
    host_html = (f'<span class="adr host">Hosted by {esc(host_v)}' + (f', {esc(e["category"].lower())}' if e.get("category") else "")
                 + '</span>') if host_v and venue_str else ""
    if venue_str:
        at = f'<div class="at event-venue">{venue_str}{adr_html}{host_html}{run}</div>'
    elif addr:
        at = f'<div class="at event-address">{addr}{run}</div>'
    else:  # only an LGBTQ+ row lists with no place (tools/site_list.exclusion); say so, and the link has it
        host = (e.get("_host") or "").strip()
        at = (f'<div class="at nov">Venue not posted. Hosted by {esc(host)}{run}</div>' if host
              else f'<div class="at nov">Venue not posted, see the listing{run}</div>')
    return (f'<li class="event-card ev{" featured" if is_eotw else ""}{" has-th" if img else ""}" id="{cid}" '
            f'data-date="{e.get("date", "")}" data-time="{esc(t)}" data-s="{score}" data-r="{rank}" data-c="{typ}" data-q="{esc(q)}">'
            f'{_timebox(t, ctx["format_time"], esc)}'
            f'<div class="bd">{tag}<a class="title event-name" href="{href}"{ext}>{esc(display_name(shown))}</a>'
            + at
            + (f'<p class="ln event-description">{esc(line)}</p>' if line else "")
            + f'</div><div class="rt">{th}{drillers(score)}'
            f'<button class="share-btn sh" type="button" onclick="shareEvent(this)" data-title="{esc(short_title(shown_title(e), 80))}" '
            f'data-text="{esc(share)}" aria-label="Share {esc(display_name(shown)[:60])}" title="Share">{SHARE_ICON}</button></div></li>')


def render_week(ctx):
    from collections import Counter
    esc, by_day, dates = ctx["esc"], ctx["events_by_day"], ctx["day_dates"]
    eotw_keys = ctx["eotw_keys"]
    # every night of the event of the week carries the tag, not only the one night the selector picked
    eotw_names = {n.strip().lower() for n, _ in eotw_keys}
    week = [e for d in DAYS for e in by_day[d]]
    ctx["common"] = common_sentences(week)
    ctx["off_links"] = off_links(week)
    ctx["lines"] = {id(e): event_line(e, ctx["common"]) for e in week}
    ctx["types"] = {id(e): event_type(e, ctx["lines"][id(e)]) for e in week}
    total = len(week)
    lgbtq = sum(1 for e in week if ctx["score"](e) >= 4)
    first = ctx["days_ordered"][0]
    out = [SYMBOL, '<section class="s wk" id="week" aria-labelledby="week-h"><div class="wrap">',
           '<div class="shead"><span class="snum">The week</span>'
           '<h2 class="h" id="week-h">The week in Tulsa, <em>day by day</em></h2>'
           f'<p class="kicker">All {total} events, {lgbtq} of them LGBTQ+ by name, venue or organizer (four drillers and '
           'up). The days still ahead come first, and the filters stack.</p></div>']
    # a build that is late on Monday leaves last week's list up: the page's script shows this once the week is over
    # (round 6: at Mon 10:00 every day read as past and the kicker still said "today first")
    sun = dates[DAYS[-1]]
    out.append(f'<p class="stale-week" id="stale" data-end="{sun.isoformat()}" hidden role="status">This is last week\'s '
               f'list, {dates[DAYS[0]].strftime("%B")} {dates[DAYS[0]].day} to {sun.strftime("%B")} {sun.day}. This week\'s list '
               'is on its way. Earlier weeks are in the <a href="archive.html">archive</a>.</p>')
    rail = specials_rail(ctx)   # with it on the page, a day's three picks wait until that day is tapped
    out.append(rail)
    # day tiles, Monday to Sunday; the page's script marks today and the days already gone. They filter (and stack
    # with the other filters); the All tile, on by default, shows every day's full list.
    tiles = [f'<button class="day-tab d-all" role="tab" type="button" data-d="" aria-selected="true">'
             f'<span class="dn">All</span><span class="dd">Week</span><span class="dct">{total} events</span></button>']
    for d in DAYS:
        iso = dates[d].isoformat()
        n = len(by_day[d])
        tiles.append(f'<button class="day-tab d-{SHORT[d]}{"" if n else " empty"}" role="tab" type="button" data-d="{iso}" '
                     f'aria-selected="false"><span class="dn">{d[:3]}</span>'
                     f'<span class="dd">{dates[d].day}</span><span class="dct">{n} {"event" if n == 1 else "events"}</span></button>')
    out.append('<div class="days" id="days" role="tablist" aria-label="Pick a day">' + "".join(tiles) + "</div>")
    # type chips: every type the week has, busiest first, and "Other" last, so every event sits under a chip
    tc = Counter(ctx["types"].values())
    kinds = sorted((k for k in TYPES if k != "other" and tc[k]), key=lambda k: (-tc[k], list(TYPES).index(k)))
    kinds += ["other"] if tc["other"] else []
    chips = [f'<button class="chip on" type="button" data-c="" aria-pressed="true">All types<span class="c">{total}</span></button>']
    chips += [f'<button class="chip" type="button" data-c="{k}" aria-pressed="false">{TYPES[k]}<span class="c">{tc[k]}</span></button>'
              for k in kinds]
    key = "".join(f'<li class="flk s{n}">{drillers(n, label=False)}<b>{LABELS[n]}</b><span class="flm">{short}</span></li>'
                  for n, short, _ in LEGEND)
    out.append('<div class="tools" id="wtools">'
               '<div class="trow"><label class="sr" for="wq">Search this week</label>'
               '<input id="wq" class="search" type="search" autocomplete="off" '
               'placeholder="Search the week: drag, karaoke, a bar\'s name">'
               '<label class="sr" for="wmin">Minimum driller score</label><select id="wmin" class="select">'
               '<option value="0">Any driller score</option><option value="3">3 and up: LGBTQ-friendly or more</option>'
               '<option value="4">4 and up: Very LGBTQIA+ or more</option><option value="5">5 only: Super gay</option></select></div>'
               '<div class="flkey-wrap"><p class="flkey-h" id="flkey-h">What the drillers mean</p>'
               f'<ol class="flkey" id="flkey" aria-labelledby="flkey-h">{key}</ol></div>'
               '<div class="chips" id="wtypes" role="group" aria-label="Type of event">' + "".join(chips) + "</div>"
               f'<div class="wstat"><p class="wcount" id="wcount" role="status" aria-live="polite">Showing all <b>{total}</b> events</p>'
               '<p class="wdym" id="wdym" hidden></p>'
               '<button class="clear" id="wclear" type="button" hidden>Clear all filters</button></div>'
               '</div>')
    # the day's three picks
    for d in DAYS:
        rows = by_day[d]
        picks = day_picks(ctx, d, rows)
        if not picks:
            continue
        iso = dates[d].isoformat()
        cards = []
        # the picks read in time order, like the day's slide; the strongest keeps the Top pick tag wherever it falls
        # (round 6: the slides drew the picks as a timeline and the page in strength order, so they disagreed)
        order = sorted(range(len(picks)), key=lambda k: (ctx["minutes"](picks[k][0].get("time")), k))
        for pos, k in enumerate(order):
            e, p = picks[k]
            # the deck's own copy for this pick (voice-passed for the slide) when it is about the event, else the
            # event's own line; template copy never stands in for either
            # the event's own line, never the deck's voice copy: W50's top pick read "a cozy Christmas play with the
            # easiest exit in town, darling" while the ticket page calls it a live radio play (2026-12-11 review)
            # strict: a pick card is the page's recommendation, so a sentence addressing the reader is left out even
            # when the source wrote it (round 5: "This one's got your name on it, sugar" led Saturday's top pick)
            hook = (p or {}).get("hook") or ""
            desc = p["line"] if hook else event_line(e, ctx["common"], strict=True)
            v = esc(unglue_venue(ctx["clean_venue"](e.get("venue", "") or "") or ctx["clean_venue"](e.get("location", "") or ""))[0])
            cid = ctx["card_id"](e)
            url = _link(e)
            href, ext = (esc(url), ' target="_blank" rel="noopener"') if url else (f"/e/{cid}.html", "")
            # say why the top pick leads when it is not simply the highest score: the event of the week leads its night
            from tools import specials as S
            why = S.badge(specials_book(ctx), e)   # "One night only", "Every Friday"
            lead = why or ("Event of the week" if (e.get("name", "") or "").strip().lower() in eotw_names else "Top pick")
            worth = bool(hook) or boxed(ctx, e)   # a matcha night that is neither gay nor citywide is listed, never called the top pick
            tag = f'<span class="tag">{lead}</span>' if (k == 0 and worth) or why else ""
            # the page's script marks a pick "Over" once its end has passed, or three hours after its LAST start
            # (round 7: Rose Rock's 2:00 and 7:00 shows read Over at 5 PM, the brunch's 1:30 show at 2:15)
            st, en = over_times(e, ctx["minutes"])
            cards.append(f'<article class="dpick{" top" if k == 0 and worth else ""}{" say" if hook else ""}" data-date="{e.get("date", "")}" data-short="{esc(quick_name(e, ctx))}"'
                         + (f' data-start="{st}"' if st < 9998 else "") + (f' data-end="{en}"' if en else "") + f' data-kind="{S.outing(e)}"' + (' data-weekly="1"' if specials_book(ctx).kind(e) > 1 else "") + (f' data-shows="{esc(json.dumps(shows_attr(e, ctx)))}"' if shows_attr(e, ctx) else "") + f'>{tag}'
                         f'<div class="hd">{_timebox(e.get("time"), ctx["format_time"], esc)}<span class="n">{pos + 1:02d}</span></div>'
                         + (f'<p class="hk">{esc(hook)}</p>' if hook else "")   # why to go, big; the name under it, as on the slide
                         + f'<h4><a href="{href}"{ext}>{_titled(row_title(e), esc)}</a></h4>'
                         + (f'<div class="at">{v}</div>' if v else "")
                         + (f'<p>{esc(desc)}</p>' if desc else "")
                         + f'<div class="bot">{drillers(ctx["score"](e), label=False)}<a href="#{cid}" data-jump="{cid}">On the list</a></div></article>')
        out.append(f'<div class="dpicks d-{SHORT[d]}" data-day="{iso}" data-next="{esc(next_rows(ctx, rows, picks))}"{"" if d == first and not rail else " hidden"}>'
                   f'<div class="dp-head"><h3>{d}: <small>{("our pick", "our two picks", "our three picks")[len(cards) - 1]}</small></h3>'
                   f'<span class="sub">Picked from {len(rows)} events on {dates[d].strftime("%b")} {dates[d].day}</span></div>'
                   + "".join(cards) + "</div>")
    ctx["deck"], ctx["list_digest"] = week_deck_spec(ctx)
    # the agenda: today first in the page itself, so a reader without scripts starts on now; every row of every day
    # is in the page and none is folded away
    # the skip link at the top of the page lands here, so the next Tab is the first event row (round 8: 39 tab stops)
    out.append('<div class="agenda" id="agenda" tabindex="-1">')
    past_label = False
    for d in ctx["days_ordered"]:
        rows = by_day[d]
        iso = dates[d].isoformat()
        if d in ctx["days_past"] and not past_label and any(by_day[x] for x in ctx["days_past"]):
            out.append('<div class="earlier-this-week"><span>Earlier this week</span></div>')
            past_label = True
        pick_ids = {id(e) for e, _ in day_picks(ctx, d, rows)}
        nf = _never_feature()

        def strength(e):
            # the order within a time: the event of the week, the deck's picks, then real nights out
            # before services (therapy, clinics, support groups score high but are not a night out)
            key = (e.get("name", ""), e.get("date", ""))
            return (0 if key in eotw_keys else 1, 0 if id(e) in pick_ids else 1, -ctx["score"](e), 1 if nf(e) else 0,
                    0 if ctx["lines"].get(id(e)) else 1, ctx["minutes"](e.get("time")))
        rank = {id(e): k for k, e in enumerate(sorted(rows, key=strength))}
        out.append(f"<!-- {d.upper()} -->")
        out.append(f'<section class="day-section agenda-day d-{SHORT[d]}" data-day="{iso}" style="--day-color:var(--day-{SHORT[d]})">'
                   f'<h3>{d} <small>{dates[d].strftime("%B")} {dates[d].day}</small>'
                   f'<span class="n" data-n="{len(rows)}">{len(rows)} {"event" if len(rows) == 1 else "events"}</span></h3>')
        # no day-header taglines: the deck's static weekday lines read wrong on a page that is open all week ("The
        # weekend peaked" under tomorrow, "Are you there or on the couch again?" under Monday, read on Friday)
        out.append('<div class="events-list">')
        if not rows:
            out.append('<p class="empty">Nothing listed yet. Know of something? <a href="submit.html">Send it in</a>.</p>')
        groups = {}
        for e in rows:
            groups.setdefault(_block(e.get("time"), ctx["parse_minutes"]), []).append(e)
        for b, span in BLOCKS:
            if b not in groups:
                continue
            # a band reads in start-time order; the four- and five-driller rows carry an LGBTQ+ badge instead of
            # jumping the queue (round 7: an 11 AM row sat above the 8 AM ones; round 6 had sorted them to the top)
            lst = sorted(groups[b], key=lambda e: (ctx["minutes"](e.get("time")), rank[id(e)]))
            span_html = f"<span>{span}</span>" if span else ""
            out.append(f'<div class="blk" data-blk="{b}"><div class="block-h">{b}{span_html}</div>'
                       '<ul class="evlist">'
                       + "".join(_row(ctx, e, rank[id(e)], (e.get("name", "") or "").strip().lower() in eotw_names) for e in lst)
                       + "</ul></div>")
        out.append("</div>")
        out.append('<p class="day-none" hidden>Nothing on this day matches the filters.</p>')
        out.append("</section>")
    out.append("</div>")
    from tools import gen_big_dates
    # The next big dates come after the week's list (2026-12-30): above it they pushed the first row 260px down a phone.
    # The picks' heading links to the page that has them all.
    out.append(gen_big_dates.strip(sun))
    out.append(_notes(ctx))
    out.append('<p class="empty" id="wnone" hidden>Nothing matches. Try a shorter word, another type or a lower driller '
               'score, or <button class="linkish" type="button" data-clear>clear all filters</button>.'
               + (' Some places had nothing dated this week, and some rows sit outside the count: see '
                  '<a href="#notes">the notes under the list</a>.' if 'class="side-notes"' in out[-1] else "") + '</p>')
    out.append('<p class="note">Every listing links to the page it came from. The drillers score how queer an event is, '
               'not how good it is (<a href="#score">how the score works</a>). Missing something? '
               '<a href="submit.html">Submit an event</a>. The nights that come round on their own are listed in '
               '<a href="guides/every-week-in-gay-tulsa.html">every week in gay Tulsa</a>.</p>')
    out.append("</div></section>")
    out.append(render_gallery(ctx))
    out.append('<section class="s" id="score" aria-labelledby="score-h"><div class="wrap"><div class="shead">'
               '<span class="snum">The score</span><h2 class="h" id="score-h">Five <em>drillers</em></h2>'
               '<p class="kicker">Every event gets one to five for how queer it is, read from its name and its venue. '
               'The first rule that fits sets the score, starting from five.</p></div><div class="legend">'
               + "".join(f'<div class="tier">{drillers(n, label=False)}<h3>{LABELS[n]}</h3><p>{esc(t)}</p></div>'
                         for n, _, t in LEGEND)
               + "</div></div></section>")
    return "\n".join(out)


def week_deck_spec(ctx):
    """What the week's slides must say, read off the page itself (round 5: the slides were drawn Monday from another
    list, with other times, venues, scores, picks and day counts). Per day: the page's picks in order (top pick
    first), then every other row in agenda order, each as the page shows it. tools/week_deck.py draws the slides
    from this, and the gallery shows only slides whose list_digest matches the page's."""
    import hashlib
    deck = {}
    for d in DAYS:
        rows = ctx["events_by_day"][d]
        chosen = day_picks(ctx, d, rows)
        picks, plan = [e for e, _ in chosen], {id(e): p for e, p in chosen if p and p.get("hook")}
        pid = {id(e) for e in picks}
        rest = sorted((e for e in rows if id(e) not in pid), key=lambda e: (ctx["minutes"](e.get("time")), row_title(e)))

        eotw = {n.strip().lower() for n, _ in (ctx.get("eotw_keys") or set())}

        def item(e, pick):
            from tools import specials as S
            why, ed = S.badge(specials_book(ctx), e), plan.get(id(e)) if pick else None
            # the same rule as the page's pick card; an edited day always has a lead
            plain = pick and bool(picks) and e is picks[0] and not ed and not boxed(ctx, e)
            hour, ampm = ctx["format_time"](e.get("time") or "")
            shown = f"{hour} {ampm}".strip() if hour else ""
            shows = show_list(e, ctx["minutes"])
            if len(shows) > 1:  # every show the row lists (round 8: Saturday's slide gave Rose Rock's 2:00 PM only)
                shown = " & ".join(" ".join(x for x in ctx["format_time"](lab) if x) for _, lab in shows)
            return {"name": display_name(row_title(e)), "raw_name": e.get("name", ""), "date": e.get("date", ""),
                    "time": (e.get("time") or "").strip(),
                    "shown_time": shown, "venue": unglue_venue(ctx["clean_venue"](e.get("venue", "") or "")
                                                                                   or ctx["clean_venue"](e.get("location", "") or ""))[0],
                    "url": _link(e), "score": int(ctx["score"](e)), "pick": pick, "card": ctx["card_id"](e),
                    "badge": why, "plain": plain, "hook": ed["hook"] if ed else "",
                    "line": ed["line"] if ed else event_line(e, ctx["common"], strict=True) if pick else ctx["lines"].get(id(e), "")}
        deck[d] = {"date": ctx["day_dates"][d].isoformat(), "count": len(rows),
                   "rows": [item(e, True) for e in picks] + [item(e, False) for e in rest]}
    # a pick's line is on its slide, so a changed line is a changed deck
    sig = [(d, deck[d]["count"], [(r["name"], r["time"], r["venue"], r["score"], r["pick"], (r["hook"] and r["hook"] + " / ") + r["line"] if r["pick"] else "")
                                  for r in deck[d]["rows"]])
           for d in DAYS] + [sorted(ctx.get("eotw_keys") or [])]
    return deck, hashlib.sha1(json.dumps(sig, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def _notes(ctx):
    """Rows that are on the page but are not events this week in Tulsa, so they are never in the count: the called-off
    ones (postponed or cancelled, with their twin under another title merged in) and the out-of-town ones."""
    esc, notes = ctx["esc"], ctx.get("notes") or {}
    from datetime import datetime

    def when(e):
        try:
            d = datetime.strptime(e.get("date", ""), "%Y-%m-%d")
            return f"{d.strftime('%a %b')} {d.day}"
        except Exception:
            return ""

    from tools.site_list import note_time, deal_parts, _bare_venue

    def item(e, extra, url=None, name=None, timed=True):
        url = _link(e) if url is None else url
        # a note line prints no venue of its own, so its title keeps ' at <venue>' (round 8)
        nm = esc(display_name(name or _off_tag(row_title(e, keep_place=True))[1]))
        title = f'<a href="{esc(url)}" target="_blank" rel="noopener">{nm}</a>' if url else nm
        # the time the source gives, printed (round 8: the MAST note said OKEQ's calendar gives the time and showed none)
        tm = note_time(e, ctx["format_time"]) if timed else ""
        tm_html = f'<span class="nt">, {esc(tm)}</span>' if tm else ""
        return f'<li><span class="nd">{when(e)}</span> {title}{tm_html}<span class="nx">{esc(extra)}</span></li>'

    def deal(e, why):
        """'Happy Hour at The Chowhouse' with the offer beside it, for a standing deal whose calendar title is the whole
        offer and its venue (round 8: 'Happy Hour: $1 off ... AND 1/2 price apps with any bar...', 'Happy Hour at in
        the raw vu'). A venue styled in lowercase follows a colon, so the line never reads 'at in the raw'."""
        v = _bare_venue(e.get("venue") or e.get("location") or "")
        head, offer = deal_parts(e.get("name") or "", v)
        if not v or head == (e.get("name") or "").strip():
            return item(e, why)
        name = f"{head}: {v}" if v[:1].islower() else f"{head} at {v}"
        return item(e, f"{offer}; {why}" if offer else why, name=name)
    out = []
    off = sorted(notes.get("off") or [], key=lambda e: e.get("date", ""))
    def off_url(e):
        # link the page that says it is off: a title the calendar itself marks "Postponed Until January" links that
        # calendar, not the ticket page that never says so (round 5: the Eventbrite page shows no postponement)
        if _off_tag(e.get("name", ""))[0] and e.get("listing_page"):
            return e["listing_page"]
        return _link(e)
    if off:
        out.append('<div class="side-note" id="called-off"><h3>Called off this week</h3><ul>'
                   + "".join(item(e, e.get("_off") or _off_tag(e.get("name", ""))[0], off_url(e), timed=False) for e in off) + "</ul></div>")
    far = sorted(notes.get("elsewhere") or [], key=lambda e: e.get("date", ""))
    if far:
        # the place as the source gives it, parenthetical and all ("location emailed after registration")
        out.append('<div class="side-note" id="elsewhere"><h3>Elsewhere in Oklahoma</h3><ul>'
                   + "".join(item(e, (e.get("venue") or e.get("location") or e.get("city") or "").strip()) for e in far)
                   + "</ul></div>")
    unplaced = sorted(notes.get("unplaced") or [], key=lambda e: e.get("date", ""))
    if unplaced:
        # round 6: Freedom Oklahoma's zine session sat under "Elsewhere in Oklahoma" though its page names no city
        out.append('<div class="side-note" id="unplaced"><h3>Place not posted yet</h3><ul>'
                   + "".join(item(e, ". ".join(x for x in ((e.get("_host") or "").strip(), (e.get("venue") or "").strip(),
                                                           (e.get("place_note") or "").strip()) if x))
                             for e in unplaced) + "</ul></div>")
    appt = sorted(notes.get("appt") or [], key=lambda e: e.get("date", ""))
    if appt:
        # round 7: OKEQ's off-site Fair Housing hours with Legal Aid were dropped as "not held at a place"
        from tools.site_list import appointment_note
        out.append('<div class="side-note" id="appt"><h3>By appointment</h3><ul>'
                   + "".join(item(e, appointment_note(e)) for e in appt) + "</ul></div>")
    unconf = sorted(notes.get("unconfirmed") or [], key=lambda e: (e.get("date", ""), e.get("name", "")))
    if unconf:
        # round 8: a weekly listing from our own table that nothing checked this week (the OSU Tulsa group listed on a
        # July seed stamp while OSU Tulsa's calendar showed no such group) is never a dated row
        out.append('<div class="side-note" id="unconfirmed"><h3>Not confirmed for this week</h3><ul>'
                   + "".join(item(e, "a recurring listing we could not confirm for this date")
                             for e in unconf) + "</ul></div>")
    stand = sorted(notes.get("standing") or [], key=lambda ew: ew[0].get("date", ""))
    if stand:
        out.append('<div class="side-note" id="standing"><h3>Standing deals and members\' meetings</h3><ul>'
                   + "".join(deal(e, why) if why == "a standing deal" else item(e, why) for e, why in stand) + "</ul></div>")
    quiet = notes.get("quiet") or []
    if quiet:
        out.append('<div class="side-note" id="quiet"><h3>Nothing posted this week</h3><ul>'
                   + "".join(f'<li>{esc(q)}</li>' for q in quiet) + "</ul></div>")
    return ('<div class="side-notes" id="notes"><p class="sn-k">Not in the count above</p>' + "".join(out) + "</div>") if out else ""


def deck_digest(root, week_key):
    try:
        m = json.load(open(os.path.join(root, "data", "posts", week_key, "slide_manifest.json"), encoding="utf-8"))
        return m.get("list_digest") or ""
    except Exception:
        return ""


def render_gallery(ctx):
    wk, docs = ctx["week_key"], ctx["docs_dir"]
    pngs = sorted(glob.glob(os.path.join(docs, "posts", wk, "all__[0-9][0-9].png")))
    if not pngs:
        return ""  # slides publish after the Monday build; the next build picks them up
    # only slides drawn from this exact list (round 5: Monday's slides sat under "This week, in ten slides" with
    # times, venues, scores and picks the list above no longer had). tools/week_deck.py redraws them.
    if deck_digest(os.path.dirname(docs), wk) != ctx.get("list_digest"):
        print(f"[gallery] slides for {wk} were drawn from another list; the gallery is left off until "
              f"tools/week_deck.py redraws them")
        return ""
    n = len(pngs)
    # the last slide asks for events by DM (content/image_maker.make_closing_slide); round 6 found it labeled
    # "The week ahead"
    names = (["Cover", "Spotlight"] if n == 10 else ["Cover"]) + DAYS + ["Send us an event"]
    if len(names) != n:
        names = [f"Slide {i + 1}" for i in range(n)]
    cards = []
    for i, p in enumerate(pngs):
        base = os.path.basename(p)
        jpg = base.replace(".png", ".ig.jpg")
        img = jpg if os.path.exists(os.path.join(docs, "posts", wk, jpg)) else base
        cards.append(f'<a class="gcard" href="posts/{wk}/{base}" target="_blank" rel="noopener">'
                     f'<img src="posts/{wk}/{img}" alt="This week\'s Tulsa Gays slide: {names[i]}" loading="lazy" width="1080" height="1080">'
                     f'<span><b>{i + 1:02d}</b> {names[i]}</span></a>')
    return ('<section class="cards-band" aria-labelledby="cards-h"><div class="wrap"><div class="shead">'
            '<span class="snum">The slides</span><h2 class="h" id="cards-h">This week, <em>in ten slides</em></h2>'
            '<p class="kicker">The same week as a deck, one slide a day. Tap one to open it full size, then save or share it.</p>'
            '</div></div><div class="gallery">' + "".join(cards) + "</div></section>").replace(
        "in ten slides", f"in {n} slides" if n != 10 else "in ten slides")


def render_eotw(e, ctx):
    esc = ctx["esc"]
    name = e.get("name", "")
    raw_venue = (e.get("venue") or "").strip() or (e.get("location") or "").strip()
    venue = raw_venue.split(",")[0].strip() if raw_venue else ""
    addr = ctx["extract_address"](raw_venue)
    url = (e.get("url") or "").strip()
    common = ctx.get("common", frozenset())
    desc = event_line(e, common, limit=320)
    from datetime import datetime
    try:
        dt = datetime.strptime(e.get("date", ""), "%Y-%m-%d")
        dow, num, mon, long = dt.strftime("%a"), dt.day, dt.strftime("%b"), dt.strftime("%A, %B ") + str(dt.day)
    except Exception:
        dow = num = mon = ""
        long = e.get("date", "")
    hour, ampm = ctx["format_time"](e.get("time") or "")
    when = f"{long} &middot; {esc(hour)} {esc(ampm)}".strip() if hour else long
    where = esc(venue) if venue else ("Venue not listed by the organizer." if url else f"Venue not announced yet. {esc(ctx['city'])}.")
    link = (f'<a class="go" href="{esc(url)}" target="_blank" rel="noopener">Tickets and details</a>' if url else "")
    st = f'<span class="st">{esc(hour)} {esc(ampm)}</span>' if hour else ""
    stub = (f'<div class="stub" aria-hidden="true"><span class="sd">{dow}</span><span class="sn">{num}</span>'
            f'<span class="sm">{mon}</span>{st}</div>') if num else ""
    addr_html = f'<span class="addr">{esc(addr)}</span>' if addr else ""
    # a show that runs several nights lists them all; the page's script strikes the past ones and marks tonight
    runs, key, night = [], (name or "").strip().lower(), {}
    for lst in (ctx.get("events_by_day") or {}).values():
        for x in lst:
            if (x.get("name") or "").strip().lower() == key and x.get("date"):
                runs.append(x["date"])
                night.setdefault(x["date"], x)
    runs = sorted(set(runs))
    runs_html = ""
    start_min = ctx["minutes"](e.get("time"))
    copies = {}
    for r in runs:  # a night whose copy names another night ("a Thursday crowd") shows only on that night
        c = event_line(night[r], common, limit=320)
        if c:
            copies[r] = c
    desc_html = f'<p class="d">{esc(desc)}</p>' if desc else ""
    if len(set(copies.values())) > 1:
        desc_html = "".join(f'<p class="d" data-date="{r}"{"" if r == e.get("date") else " hidden"}>{esc(c)}</p>' for r, c in copies.items())
    if len(runs) > 1:
        def lbl(iso):
            d = datetime.strptime(iso, "%Y-%m-%d")
            return f"{d.strftime('%a %b')} {d.day}"
        runs_html = ('<p class="runs" aria-label="Every night of the run">'
                     + "".join(f'<span data-date="{r}">{lbl(r)}</span>' for r in runs) + "</p>")
        stub = stub.replace('<div class="stub"', f'<div class="stub" data-runs="{",".join(runs)}"'
                            + (f' data-start="{start_min}"' if start_min < 9998 else ""), 1)
        when = f"{len(runs)} nights" + (f" &middot; {esc(hour)} {esc(ampm)} each night" if hour else "")
    nights = runs or ([e["date"]] if e.get("date") else [])
    till = over_times(e, ctx["minutes"])[1] if start_min < 9998 else None   # a posted end, or a bar's closing time
    return (f'\n        <div class="featured-banner"><div class="eotw-box" data-nights="{",".join(nights)}"'
            + (f' data-start="{start_min}"' if start_min < 9998 else "")
            + (f' data-end="{till}"' if till else "")
            + f'><span class="badge">Event of the week</span>'
            f'<div class="l"><h3>{_titled(name, esc)}</h3><span class="at">{where}</span>'
            f'<span class="when">{when}</span>{runs_html}{desc_html}'
            f'<div class="foot">{drillers(ctx["score"](e))}{link}</div></div>'
            f'<div class="r">{stub}{addr_html}</div>{eotw_next(e, nights, ctx)}</div></div>\n        ')


def eotw_next(e, nights, ctx):
    """What the box says once the last night is over (round 5): the run has wrapped, said once, and the picks of
    each day still to come, so a weekend visitor never opens on 'Last chance' beside 'The run has ended'. The page's
    script shows the first pick not yet over; with none left it says only that it wrapped."""
    esc = ctx["esc"]
    last = max(nights) if nights else ""
    items = []
    for d in DAYS:
        iso = ctx["day_dates"][d].isoformat()
        if not last or iso <= last:
            continue
        # every pick of the day, in time order: the script shows the first one not yet over, so Sunday evening still
        # names Sunday's last pick rather than nothing
        # one line per show, every show of the day's picks in time order (round 8)
        picks = [ep[0] for ep in day_picks(ctx, d, ctx["events_by_day"].get(d) or [])]
        lines = sorted(((9999 if st is None else st, k, p, st, en, when) for k, p in enumerate(picks)
                        for st, en, when in next_items(p, iso, ctx)), key=lambda x: (x[0], x[1]))
        for _, _, p, st, en, when in lines:
            items.append((next_rank(p, ctx), _next_line(p, iso, ctx, st, en, when)))
    items = [x for _, x in sorted(items, key=lambda x: x[0])]   # specials first, whatever the day: the line named a weekly karaoke while Saturday's drag brunch was still ahead (2026-12-30)
    return (f'<div class="eotw-next" hidden><p class="wr">{esc(display_name(e.get("name", "")))} has wrapped for this '
            f'week.</p>{"".join(items)}</div>')


def next_rank(p, ctx) -> int:
    """0 a gay special away from the bars, 1 another special away from the bars, 2 a bar's special, 3 anything else. On Saturday January 2, 2027 the
    line named the Eagle's monthly leather night, which the box above it had already, and not Sunday's Shrek Drag Brunch, first among the specials below it."""
    from tools import specials as S
    return 3 if specials_book(ctx).kind(p) else 2 if S.outing(p) == "bar" else 0 if S.gay(p) else 1


def next_items(p, iso, ctx):
    """[(start, end or None, time text)] for the box's 'Still ahead' lines, one per show (round 8: at Sat 6:30 PM the
    box named Rose Rock's 2:00 PM matinee while its 7:00 PM show was still to come, because the line printed the first
    show's time over the last show's start). A show with a later one after it is ahead until it starts; the last
    one, or a single start, keeps the pick card's rule: its end, three hours after a later activity its source
    posts, or three hours after it starts."""
    mins = ctx["minutes"]
    shows = show_list(p, mins)
    last, end = over_times(p, mins)
    if not shows:
        return [(None, None, "")]
    out = []
    for k, (m, label) in enumerate(shows):
        hour, ampm = ctx["format_time"](label)
        txt = f"{hour} {ampm}".strip() if hour else ""
        if k < len(shows) - 1:
            out.append((m, m, txt))
        else:
            out.append((m, end if end else (last + 180 if last > m else None), txt))
    return out


def _next_line(p, iso, ctx, st, en, when):
    from datetime import datetime
    esc = ctx["esc"]
    cid = ctx["card_id"](p)
    dt = datetime.strptime(iso, "%Y-%m-%d")
    v = unglue_venue(ctx["clean_venue"](p.get("venue", "") or ""))[0]
    bits = [f"{dt.strftime('%a %b')} {dt.day}"] + ([when] if when else []) + ([v] if v else [])
    return (f'<p class="nx" data-date="{iso}"' + (f' data-start="{st}"' if st is not None else "")
            + (f' data-end="{en}"' if en else "") + ("" if next_rank(p, ctx) == 3 else f' data-special="{next_rank(p, ctx) + 1}"') + ' hidden>'
            f'<span class="nl">Still ahead this week:</span> <a href="#{cid}" data-jump="{cid}">{esc(display_name(row_title(p)))}</a> '
            f'<span>{esc(" &middot; ".join(bits)).replace("&amp;middot;", "&middot;")}</span></p>')


def _next_item(p, iso, ctx):
    return "".join(_next_line(p, iso, ctx, st, en, when) for st, en, when in next_items(p, iso, ctx))


def render_stats(n_events, n_venues, n_five, n_sources):
    stat = lambda n, l: f'<div class="stat"><b>{n}</b><span>{l}</span></div>'
    cells = [stat(n_events, "events this week"), stat(n_venues, "venues this week"), stat(n_five, "super gay events")]
    if n_sources:
        cells.append(stat(n_sources, "sources we watch"))
    return '<div class="band"><div class="wrap stats">' + "".join(cells) + "</div></div>"


def manifest_picks(root, week_key):
    try:
        m = json.load(open(os.path.join(root, "data", "posts", week_key, "slide_manifest.json"), encoding="utf-8"))
        return m.get("featured_by_day") or {}
    except Exception:
        return {}
