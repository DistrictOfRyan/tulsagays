"""Generate Tulsa Gays Instagram carousel slides (1080x1080).

Brand: Modern Geometric Deco. Dark bg, Poiret One headers, Neon Pink accents.
NOT the HHHH brand — no burnt orange, no rainbow bars, no gold deco lines.
"""

import re
import sys
import os
import json
import textwrap
from datetime import datetime
from typing import List, Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
try:  # holiday touch (the owner 2026-11-18)
    from content import holiday_theme as _ht
except ImportError:  # callers that put content/ itself on sys.path
    import holiday_theme as _ht

# ── Paths ─────────────────────────────────────────────────────────────────
FONTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")

# ── Canvas ────────────────────────────────────────────────────────────────
SIZE = (1080, 1080)
W, H = SIZE
PAD = 96  # side padding

# Layout warnings collected during a carousel render (text overflow / collisions).
# save_carousel() writes these to layout_report.json so the pre-post preflight
# can hard-block on any overlapping/overflowing slide.
_LAYOUT_WARNINGS: List[Dict] = []

# Org spotlights the last create_carousel() drew (org key + the dated rows it shows),
# for any caller that needs to know which spotlight went into the deck.
LAST_SPOTLIGHTS: List[Dict] = []

# Geometry of the last day slide drawn (render order, which row carries the
# TOP PICK box, the box/label bounds, whether anything was cut at the footer),
# so tests can check the layout from the renderer itself.
LAST_DAY_LAYOUT: Dict = {}


def _record_layout_issue(slide: str, issue: str):
    _LAYOUT_WARNINGS.append({"slide": slide, "issue": issue})

# ── Tulsa Gays Color Palette ──────────────────────────────────────────────
BG            = (10, 10, 10)       # #0a0a0a — all slides
NEON_PINK     = "#FF1493"          # primary accent: "GAYS", bars, links, highlights
WHITE         = "#FFFFFF"          # "TULSA", primary text, event names
LIGHT_GRAY    = "#CCCCCC"          # descriptions, secondary text
GRAY          = "#888888"          # times, muted info
DARK_GRAY     = "#555555"          # dividers, subtle elements
STRIP_BG      = (18, 18, 18)       # "Also happening" section background

# Day accent colors — per DESIGN_STANDARD.md
DAY_ACCENTS = {
    "Monday":    "#A8D8A8",  # Bright Sage
    "Tuesday":   "#C0AEFF",  # Bright Lavender
    "Wednesday": "#FFD060",  # Warm Gold
    "Thursday":  "#F0A0B0",  # Bright Rose
    "Friday":    "#FF1493",  # Neon Pink
    "Saturday":  "#C0AEFF",  # Bright Lavender
    "Sunday":    "#80CCFF",  # Sky Blue
}

# Sassy cover taglines — rotate weekly
COVER_TAGLINES = [
    "Nothing to do in Tulsa? Sounds like a straight person problem.",
    "There's only nothing to do in Tulsa if you're boring.",
    "Bored in Tulsa? That's a straight-people problem.",
    "You said there's nothing to do? Girl, keep up.",
    "Boring people say Tulsa is boring. We stay booked.",
    "Tulsa has nothing to do? You're just not invited to the right things.",
]

SKIP_NAMES = {"event calendar", "events", "calendar", "untitled", "",
              "map", "google calendar", "get your tickets", "upcoming events",
              "okeq health clinic"}

# Substring patterns — any event whose name contains one of these is excluded.
# Used by _is_garbage() in addition to the exact SKIP_NAMES match.
SKIP_NAME_SUBSTRINGS = {
    "zoom only",          # online-only events — never on slides
    "hope testing",       # HIV testing clinic (privacy)
    "okeq health",        # OKEQ health clinic (privacy)
    "health clinic",      # any clinic variant (privacy)
    "health outreach",    # outreach services (privacy)
    "lambda unity",       # LGBTQ AA meeting (privacy)
    "girl scout",         # troop meetings (kids)
    "raise your spiritual iq",  # generic self-help
    "sold out",           # already-unavailable events frustrate viewers
    # NOTE: TTRPG, Shut Up & Write, scrabble, tabletop, bowling, midweek
    # meditation, etc. are NOT skipped here — they're fine as filler events
    # on day slides when the week is light on LGBTQ-headline programming.
}

FLAMINGO_LABELS = {
    1: "Mostly Straight",
    2: "Gay-Friendly",
    3: "Half Gay",
    4: "Very LGBTQIA+",
    5: "Super Gay",
}
# the cover's five-tier key; tools/week_deck.py swaps both for the homepage's own labels when it draws the deck
# from the page, so a slide and the list beside it name a score the same way (round 5)
LEGEND_LABELS = {5: "Super Gay", 4: "Very Queer", 3: "Half Gay", 2: "Gay-Friendly", 1: "Mostly Straight"}

# Unique footer taglines per day — FOMO-baiting, sassy, never the same line twice
DAY_FOOTER_TAGLINES = {
    "Monday":    "This is already happening. Are you there or are you on the couch again?",
    "Tuesday":   "Your friends went. You'll hear about it Wednesday. Or you could just go.",
    "Wednesday": "Half the week already poppin' and you're just now looking. Get in.",
    "Thursday":  "Thursday is warming up. The people who show up are the ones with the stories.",
    "Friday":    "Everyone you know is out tonight. You know that, right?",
    "Saturday":  "The weekend peaked. You were either there or you weren't.",
    "Sunday":    "You'll wake up Monday wishing you went. We're just saying.",
}


# ── Font Loading ──────────────────────────────────────────────────────────

def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    """Load a font. Checks project fonts/ dir first, then Windows system fonts."""
    project_map = {
        "poiret":   "PoiretOne-Regular.ttf",
        "cinzel":   "Cinzel.ttf",
        "playfair": "PlayfairDisplay.ttf",
    }
    if name.lower() in project_map:
        path = os.path.join(FONTS_DIR, project_map[name.lower()])
        if os.path.exists(path):
            return ImageFont.truetype(path, size)

    win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    system_map = {
        "segoe":         "segoeui.ttf",
        "segoe-light":   "segoeuil.ttf",
        "segoe-bold":    "segoeuib.ttf",
        "segoe-semi":    "seguisb.ttf",
        "segoe-emoji":   "seguiemj.ttf",
        "arial":         "arial.ttf",
        "arial-bold":    "arialbd.ttf",
    }
    filename = system_map.get(name.lower(), f"{name}.ttf")
    path = os.path.join(win_fonts, filename)
    if os.path.exists(path):
        return ImageFont.truetype(path, size)

    for fallback in ["segoeuil.ttf", "segoeui.ttf", "arial.ttf"]:
        fb = os.path.join(win_fonts, fallback)
        if os.path.exists(fb):
            return ImageFont.truetype(fb, size)
    return ImageFont.load_default()


# ── Text Utilities ────────────────────────────────────────────────────────

def clean_text(text: str) -> str:
    """Strip emoji, non-ASCII decorative chars, excess whitespace. Replace em/en dashes."""
    if not text:
        return ""
    text = re.sub(
        r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF'
        r'\U0001F1E0-\U0001F1FF\U00002702-\U000027B0\U0000FE00-\U0000FE0F'
        r'\U0001F900-\U0001F9FF\U00002600-\U000026FF\U0000200D'
        r'\U0001FA00-\U0001FA6F\U0001FA70-\U0001FAFF]+', '', text
    )
    text = text.replace('—', ',').replace('–', '-')  # em dash -> comma, en dash -> hyphen
    # Strip raw markdown link syntax — scrapers occasionally leave it in
    # descriptions like "**[Click here to learn more](https://...)**"
    text = re.sub(r'\*+\[([^\]]+)\]\([^)]+\)\*+', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'\*+([^*]+)\*+', r'\1', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return re.sub(r' ([,;.!?])(?= |$)', r'\1', text)   # "Journal Circle , a new program" (2026-12-30)


_VENUE_JUNK = ('shared by ', 'posted by ', 'reposted by ', 'event by ')
# Scraper button-text / truncation artifacts that are NOT venues (W28 slides
# showed "@ Obtener entradas" and "@ mar"). Exact-match, lowercased.
_VENUE_JUNK_EXACT = {
    'obtener entradas', 'entradas', 'detalles', 'informacion', 'información',
    'mas informacion', 'más información', 'get tickets', 'buy tickets',
    'tickets', 'tickets & info', 'more info', 'more information', 'mar',
    'tba', 'tbd', 'online', 'virtual',
}
# Relative-date leakage: Eventbrite / Google Events cards put "in 5 days",
# "Tomorrow" etc. where the venue should be. Pattern, not exact-match, because
# the number changes daily. Kept in sync with tools/gen_website_html.py.
_VENUE_JUNK_RE = re.compile(
    r'^(in\s+(a|an|\d+)\s+(day|days|hour|hours|week|weeks|month|months)'
    r'|today|tonight|tomorrow|yesterday|this\s+\w+|next\s+\w+)$', re.I)
# Known address fragments → display name. City-specific. Read from config.VENUE_NAME_MAP
# with safe empty fallback for new-city scaffolds.
_VENUE_NAME_MAP = getattr(config, "VENUE_NAME_MAP", {})

def clean_venue(raw: str) -> str:
    """Return a display-ready venue name, stripping raw addresses and scraper artifacts."""
    v = clean_text(raw or '').strip()
    if not v:
        return ''
    # Scraper artifact: a stray comma right before a closing paren, e.g.
    # "OKEQ (621 E 4th St,)" — strip it before the comma-split below runs,
    # else the split chops the string mid-address and drops the ")".
    v = re.sub(r',\s*\)', ')', v)
    low = v.lower()
    if any(low.startswith(j) for j in _VENUE_JUNK):
        return ''
    if low.rstrip('.!') in _VENUE_JUNK_EXACT:
        return ''
    if _VENUE_JUNK_RE.match(low.rstrip('.!')):
        return ''
    # Map known address fragments to business names
    for addr, name in _VENUE_NAME_MAP.items():
        if addr in low:
            return name
    parts = [p.strip() for p in v.split(',')]
    # "Business Name, Street, City, State" → keep business name
    if len(parts) >= 2 and parts[0] and not parts[0][0].isdigit():
        return parts[0]
    # Pure street address (starts with house number) — show street only (not city/state)
    if parts[0] and parts[0][0].isdigit():
        return parts[0]
    return v


# Generic FIVE-flamingo keywords (universal across cities — drag, pride spectacles,
# generic queer identity events). City-specific signature events, local org names,
# and city anchors come from config.FIVE_FL_KEYWORDS_CITY.
_FIVE_FL_KW_GENERIC = [
    # Drag / pride spectacle
    'drag show', 'drag bingo', 'drag brunch', 'drag queen', 'drag king', 'drag race',
    'drag sing', 'drag along', 'drag perform', 'drag night',
    'pride show', 'pride party', 'pride dance', 'pride night', 'queer night',
    'gay night', 'lgbtq+ night', 'rainbow night',
    'queer cabaret', 'dragnificent',
    # Explicitly queer identity/support spaces
    'queer support group', 'lgbtq support group', 'gender outreach support',
    'queer women', 'sapphic social', 'queer social', 'trans support group',
    'queer support', 'pflag',
    'bar crawl', 'pub crawl', 'pride crawl',
]
_FIVE_FL_KW = _FIVE_FL_KW_GENERIC + getattr(config, "FIVE_FL_KEYWORDS_CITY", [])

# True gay bars — events here automatically score 5. City-specific via config.
_GAY_BAR_VENUES = getattr(config, "TRUE_GAY_BAR_VENUES", set())

# Queer-friendly venues (not exclusively gay) → 4 flamingos. City-specific via config.
_FOUR_VENUES = getattr(config, "QUEER_FRIENDLY_VENUES", set())

# Generic FOUR-flamingo keywords. City-specific anchors come from config.FOUR_FL_KEYWORDS_CITY.
_FOUR_FL_KW_GENERIC = [
    'lgbtq', 'lgbt', 'queer', 'lesbian', 'bisexual', 'sapphic',
    'transgender', 'nonbinary', 'non-binary', 'gender outreach',
    'rainbow pride', 'pride month',
    'gay bar', 'gay club',
    'support group', 'trans support',
    'musical', 'the musical', 'pride', 'opera', 'broadway',
]
_FOUR_FL_KW = _FOUR_FL_KW_GENERIC + getattr(config, "FOUR_FL_KEYWORDS_CITY", [])

_LGBTQ_COMMUNITY_SOURCES = getattr(config, "LGBTQ_COMMUNITY_SOURCES", set())


def _is_signature_event(e: Dict) -> bool:
    """True if event matches the city's signature event configured in config.SIGNATURE_EVENT.
    No-op for cities without a signature event (returns False)."""
    sig = getattr(config, "SIGNATURE_EVENT", None) or {}
    if not sig:
        return False
    src_key = sig.get("source_key", "")
    if src_key and (e.get("source") or "").lower() == src_key.lower():
        return True
    name = (e.get("name") or "").lower()
    return any(kw.lower() in name for kw in sig.get("name_keywords", []))


def _is_anchor_cultural(e: Dict) -> bool:
    """True if event matches the city's anchor cultural event (config.ANCHOR_CULTURAL_EVENT).
    No-op for cities without an anchor (returns False)."""
    anchor = getattr(config, "ANCHOR_CULTURAL_EVENT", None) or {}
    if not anchor:
        return False
    src_key = anchor.get("source_key", "")
    if src_key and (e.get("source") or "").lower() == src_key.lower():
        return True
    combined = ((e.get("name") or "") + " " + (e.get("source") or "")).lower()
    return any(kw.lower() in combined for kw in anchor.get("name_keywords", []))
_COMMUNITY_KW = [
    'support', 'group', 'meeting', 'collective', 'social', 'community',
    'bowling', 'yoga', 'meditation', 'sound bath', 'seniors', 'testing', 'coffee',
]
# Generic THREE-flamingo (performing arts, etc.) + city-specific affirming venues
_THREE_FL_KW_GENERIC = [
    'first friday art crawl', 'art crawl',
    'ballet', 'symphony', 'orchestra', 'choir', 'chorale', 'choral',
    'performing arts', 'theatre', 'theater', 'cabaret',
    'live performance', 'stage production', 'dance performance',
    'recital', 'repertory', 'philharmonic',
]
_THREE_FL_KW = _THREE_FL_KW_GENERIC + getattr(config, "AFFIRMING_VENUE_KEYWORDS_CITY", [])
# 2 = "Gay-Friendly". That label is a CLAIM to the reader, so it has to be
# earned by the kind of event or the venue, not by an activity word. Until
# 2026-11-11 this list also held music, concert, comedy, dance, brunch, karaoke,
# trivia, open mic, rooftop, bingo, scavenger, sketch, craft, workshop and
# coffee, and it was matched as a SUBSTRING, so 'art' fired inside "party",
# "start" and "heart". The W46 deck badged "Intelligent Singles Mixer" (rooftop),
# "Homecoming Weekend Brunch for Parents, Families & Alumni" (brunch), an
# OSU-Tulsa student "Mobility Workshop" and a Route 66 "VIP Party" (p-ART-y)
# as Gay-Friendly. the owner: "a lot of things that aren't even gay". Drag
# brunches, gay-bar karaoke and queer socials are unaffected: they score 5 or 4
# on identity words, gay-bar venues and trusted queer sources above this tier.
_TWO_FL_KW = [
    'art', 'arts', 'gallery', 'poetry', 'film', 'cinema', 'festival', 'cultural',
    # Known Tulsa queer-friendly venues (consistent 2-flamingo rating regardless
    # of whether scraper captured "festival" in name vs. just the event title)
    'mother road market', 'guthrie green', 'magic city books', 'foolish things',
    '66 days of fun',
]
# Whole-word matching for the 3- and 2-flamingo tiers (plural 's' allowed).
from scraper.relevance import compile_keywords as _compile_kw  # noqa: E402
_THREE_FL_RX = _compile_kw(_THREE_FL_KW)
_TWO_FL_RX = _compile_kw(_TWO_FL_KW)

def _flamingo_score(ev: dict) -> int:
    # A deck drawn from the homepage (tools/week_deck.py) carries the page's own score, so a slide never rates an
    # event differently from the list beside it (round 5 review: Monday's slides and the page disagreed on scores)
    if isinstance(ev.get('_site_score'), int):
        return max(1, min(5, ev['_site_score']))
    name    = ev.get('name', '').lower()
    venue   = ev.get('venue', '').lower()   # raw, before address cleaning
    source  = ev.get('source', '')
    content = f"{name} {venue}"

    try:
        from eotw_selector import (_is_lgbtq_strict as _strict_lgbtq,
                                   strip_non_lgbtq_pride as _strip_pride)
        is_strict_lgbtq = _strict_lgbtq(ev)
        # "Tulsa Pagan Pride Day" is not a Pride event (W40 rated it Super Gay).
        name = _strip_pride(name)
        content = f"{name} {venue}"
    except Exception:
        is_strict_lgbtq = False

    # 5 — explicit queer-identity events. Any event with explicit identity
    # keywords in the NAME (not description) is by definition a queer event
    # and earns the top rating.
    _IDENTITY_KW = (
        'queer', 'lgbtq', 'lgbtqia',
        'gay', 'lesbian', 'sapphic', 'dyke',
        'trans ', 'transgender', 'nonbinary', 'non-binary', 'two-spirit', 'two spirit',
        'drag ', 'drag show', 'drag brunch', 'drag king', 'drag queen',
        'pride ', 'pride night', 'pride event', 'pride party',
        'homo hotel', 'hhhh',
        # The Imperial Court All Oklahoma is a drag court; its "ICAO - The
        # King's Gambit" rated 1 flamingo, Mostly Straight (2026-12-11).
        'imperial court', 'icao ',
    )
    if any(kw in name for kw in _IDENTITY_KW):
        return 5
    # 5 — city-specific named queer events / any event at a known gay bar
    if any(kw in content for kw in _FIVE_FL_KW):
        return 5
    if any(bar in venue for bar in _GAY_BAR_VENUES):
        return 5

    # 4 — trusted LGBTQ org or queer-friendly venue (strict LGBTQ gate prevents
    # Tulsa Zoo / Mother Road from inheriting OKEQ-tier rating via description fuzz)
    if is_strict_lgbtq:
        if any(kw in content for kw in _FOUR_FL_KW):
            return 4
        if any(v in venue for v in _FOUR_VENUES):
            return 4
        if source in _LGBTQ_COMMUNITY_SOURCES and source != 'manual':
            return 4
        # An event posted by an LGBTQ ORGANISATION'S OWN account is a queer event
        # even when it happens somewhere neutral (added 2026-09-07). Every rule
        # above reads the NAME or the VENUE, so "HotMess Kickball Fall 2026 Free
        # Open Play" at McClure Park Softball Field - the Tulsa LGBTQ rec league,
        # straight off @hotmesssportstulsa - fell all the way through to 1
        # flamingo and read on the slide as a mostly-straight event. the owner:
        # "They're like 1 and 2 stars for a lot of days, and there's nothing
        # really gay on them." The org that posted it IS the queer signal.
        try:
            from eotw_selector import _TRUSTED_LGBTQ_SRCS as _TRUSTED
            if (source or '').lower() in _TRUSTED:
                return 4
        except Exception:
            pass

    # 3 — affirming spaces: church/meditation/cultural venues that publicly welcome LGBTQ
    if _THREE_FL_RX.search(content):
        return 3

    # 2 — gay-friendly cultural / arts / community events at non-affirming-specific venues
    # (Mother Road Market, Magic City Books, Guthrie Green, etc.)
    if _TWO_FL_RX.search(content):
        return 2

    # 1 — truly generic events with no LGBTQ angle (Memorial Day Run, suburban events)
    return 1


def format_date(date_str: str) -> str:
    """Convert YYYY-MM-DD or similar to 'Mon, Apr 6' format."""
    if not date_str:
        return ""
    date_str = date_str.strip()
    for fmt in ["%Y-%m-%d", "%B %d, %Y", "%b %d, %Y",
                "%A, %B %d, %Y", "%B %d", "%b %d"]:
        try:
            dt = datetime.strptime(date_str, fmt)
            if dt.year == 1900:
                dt = dt.replace(year=datetime.now().year)
            return dt.strftime("%a, %b %#d") if os.name == "nt" else dt.strftime("%a, %b %-d")
        except ValueError:
            continue
    return date_str


def _text_width(draw: ImageDraw.Draw, text: str, font: ImageFont.FreeTypeFont) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]


def _text_height(draw: ImageDraw.Draw, text: str, font: ImageFont.FreeTypeFont) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[3] - bbox[1]


def _draw_flamingo_score(draw: ImageDraw.Draw, score: int, x: int, y: int, size: int = 18) -> int:
    """Draw flamingo emoji row + label text, centered; returns new y after drawing."""
    try:
        f_emoji = _font("segoe-emoji", size)
        f_label = _font("segoe", max(11, size - 4))
        flamingo = "\U0001F9A9"  # 🦩
        row = flamingo * score
        label = FLAMINGO_LABELS.get(score, "")

        tw = _text_width(draw, row, f_emoji)
        draw.text(((W - tw) // 2, y), row, font=f_emoji, fill="#e84fa0", embedded_color=True)
        y += _text_height(draw, row, f_emoji) + 2

        if label:
            lw = _text_width(draw, label, f_label)
            draw.text(((W - lw) // 2, y), label, font=f_label, fill="#e84fa0")
            y += _text_height(draw, label, f_label) + 6
        else:
            y += 6

        return y
    except Exception:
        return y


def _flamingo_score_height(draw: ImageDraw.Draw, score: int, size: int = 18) -> int:
    """Height _draw_flamingo_score adds, without drawing (keep the two in step)."""
    try:
        f_emoji = _font("segoe-emoji", size)
        f_label = _font("segoe", max(11, size - 4))
        h = _text_height(draw, "\U0001F9A9" * score, f_emoji) + 2
        label = FLAMINGO_LABELS.get(score, "")
        return h + (_text_height(draw, label, f_label) + 6 if label else 6)
    except Exception:
        return 0


def _draw_gay_scale(draw: ImageDraw.Draw, y: int, font_size: int = 13) -> int:
    """Draw a 5-tier gay scale legend as a two-column table. Returns new y."""
    try:
        f_emoji = _font("segoe-emoji", font_size)
        f_label = _font("segoe", font_size)
        flamingo = "\U0001F9A9"
        entries = [(s, LEGEND_LABELS[s]) for s in (5, 4, 3, 2, 1)]
        gap = 10  # px between emoji column and label column
        emoji_col_w = max(_text_width(draw, flamingo * s, f_emoji) for s, _ in entries)
        label_col_w = max(_text_width(draw, lbl, f_label) for _, lbl in entries)
        row_h = max(_text_height(draw, flamingo, f_emoji), _text_height(draw, "X", f_label))
        x_start = (W - emoji_col_w - gap - label_col_w) // 2
        for score, label in entries:
            emojis = flamingo * score
            ew = _text_width(draw, emojis, f_emoji)
            # Right-align emojis so the rightmost flamingo always lines up
            draw.text((x_start + emoji_col_w - ew, y), emojis, font=f_emoji, fill="#e84fa0", embedded_color=True)
            # Labels always start at the same x
            draw.text((x_start + emoji_col_w + gap, y), label, font=f_label, fill=LIGHT_GRAY)
            y += row_h + 4
        return y + 4
    except Exception:
        return y


def _wrap_to_width(draw: ImageDraw.Draw, text: str,
                   font: ImageFont.FreeTypeFont, max_px: int) -> List[str]:
    """Wrap text to fit within max_px. Returns list of lines."""
    words = clean_text(text).split()
    lines, current = [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if _text_width(draw, candidate, font) <= max_px:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _draw_centered(draw: ImageDraw.Draw, text: str, y: int,
                   font: ImageFont.FreeTypeFont, fill: str) -> int:
    """Draw horizontally centered text with visual top at y. Returns y after text."""
    bbox = draw.textbbox((0, 0), text, font=font)
    tw   = bbox[2] - bbox[0]
    # Draw with visual top at y (subtract bbox[1] offset so ink starts at y)
    draw.text(((W - tw) // 2, y - bbox[1]), text, font=font, fill=fill)
    # Advance by the actual visual height (bbox[3] - bbox[1])
    return y + (bbox[3] - bbox[1])


def _split_sentences(text: str) -> List[str]:
    """Split text into sentences, keeping the terminating punctuation."""
    import re as _re
    parts = _re.split(r"(?<=[.!?])\s+", clean_text(text).strip())
    return [p.strip() for p in parts if p.strip()]


def _fit_sentences(draw: ImageDraw.Draw, text: str,
                   font: ImageFont.FreeTypeFont, max_px: int,
                   max_lines: int) -> str:
    """Return the longest run of WHOLE sentences from text that wraps to
    <= max_lines. Never cuts mid-sentence. If even the first sentence is
    too long, return that first sentence trimmed to whole words with a
    clean trailing ellipsis (still never mid-word)."""
    sentences = _split_sentences(text)
    if not sentences:
        return ""
    kept = ""
    for s in sentences:
        candidate = (kept + " " + s).strip()
        if len(_wrap_to_width(draw, candidate, font, max_px)) <= max_lines:
            kept = candidate
        else:
            break
    if kept:
        return kept
    # First sentence alone overflows — trim to whole words that fit, add ellipsis.
    words = sentences[0].split()
    trimmed = ""
    for w in words:
        candidate = (trimmed + " " + w).strip()
        if len(_wrap_to_width(draw, candidate + "...", font, max_px)) <= max_lines:
            trimmed = candidate
        else:
            break
    return (trimmed + "...") if trimmed else sentences[0]


def _draw_wrapped(draw: ImageDraw.Draw, text: str, y: int,
                  font: ImageFont.FreeTypeFont, fill: str,
                  max_px: int = W - PAD * 2,
                  max_lines: int = 3, line_gap: int = 6) -> int:
    """Draw word-wrapped centered text. Returns y after last line.

    When the text is too long for max_lines, trims back to whole sentences
    (never a mid-sentence ellipsis) via _fit_sentences."""
    all_lines = _wrap_to_width(draw, text, font, max_px)
    if len(all_lines) > max_lines:
        text = _fit_sentences(draw, text, font, max_px, max_lines)
        all_lines = _wrap_to_width(draw, text, font, max_px)
    lines = all_lines[:max_lines]
    for line in lines:
        y = _draw_centered(draw, line, y, font, fill)
        y += line_gap
    return y


def _pink_bar(draw: ImageDraw.Draw, y: int, height: int = 3) -> int:
    """Draw a neon pink horizontal bar across the full width."""
    draw.rectangle([0, y, W, y + height - 1], fill=NEON_PINK)
    return y + height


def _thin_divider(draw: ImageDraw.Draw, y: int,
                  margin: int = PAD, color: str = "#2a2a2a") -> int:
    """Draw a subtle 1px divider. Returns y after."""
    draw.line([(margin, y), (W - margin, y)], fill=color, width=1)
    return y + 1


def _watermark(draw: ImageDraw.Draw):
    """Tiny 'TULSA GAYS' in bottom-right corner."""
    font = _font("segoe", 14)
    text = "TULSA GAYS"
    tw = _text_width(draw, text, font)
    draw.text((W - tw - 28, H - 36), text, font=font, fill=DARK_GRAY)


def _is_garbage(event: Dict) -> bool:
    name = clean_text(event.get("name", "")).lower().strip()
    if name in SKIP_NAMES or len(name) < 3:
        return True
    # Also exclude events containing any skip substring (recurring clinics, zoom-only, etc.)
    return any(sub in name for sub in SKIP_NAME_SUBSTRINGS)


def _parse_event_time(time_str: str) -> int:
    """Return minutes-since-midnight for sorting. Unknown times sort last.
    Handles ranges like '5:30 - 7:00 PM' (uses start time) and prefixes
    like 'Doors 7 PM, Show 8 PM' (uses first time found).
    """
    if not time_str:
        return 9999
    # Find first AM/PM time marker in the string
    m = re.search(r'(\d{1,2}):?(\d{0,2})\s*(AM|PM)', time_str, re.IGNORECASE)
    if not m:
        return 9999
    ampm = m.group(3).upper()
    # Check if there's an H:MM time before this AM/PM marker (range start)
    prefix = time_str[:m.start()]
    early_matches = list(re.finditer(r'(\d{1,2}):(\d{2})', prefix))
    m_early = early_matches[-1] if early_matches else None
    if m_early:
        hour   = int(m_early.group(1))
        minute = int(m_early.group(2))
        ref_h  = int(m.group(1))
        # If range start hour is less than ref hour, it's same meridiem
        if ampm == "PM" and hour < ref_h:
            hour += 12
        elif ampm == "AM" and hour == 12:
            hour = 0
    else:
        hour   = int(m.group(1))
        minute = int(m.group(2)) if m.group(2) else 0
        if ampm == "PM" and hour != 12:
            hour += 12
        if ampm == "AM" and hour == 12:
            hour = 0
    return hour * 60 + minute


# ── Slide Generators ──────────────────────────────────────────────────────

LAST_COVER: Dict = {}
# the smallest type the cover of the week's specials may use: at .92 its small line is 24 of 1080 pixels, which a phone still shows
COVER_TYPE_MIN = 0.92


def _plain_cover_slide(post_type: str, date_range: str,
                     featured_event: Optional[Dict] = None,
                     tagline: Optional[str] = None,
                     upcoming_event: Optional[Dict] = None,
                     featured_events: Optional[List[Dict]] = None,
                     headline: Optional[str] = None,
                     feature_label: Optional[str] = None,
                     footer_note: Optional[str] = None,
                     week_events: Optional[List[Dict]] = None) -> Image.Image:
    """Slide 1: Cover + Event of the Week.
    Top ~half: TULSA GAYS branding + date.
    Bottom half: featured event of the week with name, time, venue, pitch.

    headline / feature_label / footer_note override the week-framed strings so
    the same cover engine can front a weekend carousel ("THIS WEEKEND IN
    TULSA" / "PICK OF THE WEEKEND"). Defaults preserve the Monday deck exactly.
    """
    img = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(img)

    week_num = datetime.now().isocalendar()[1]
    # Holiday touch steps aside when the cover leads with a memorial or vigil.
    _cover_feats = [featured_event] + list(featured_events or [])
    _theme = _ht.theme_unless_solemn(_ht.theme_for(), _cover_feats)
    if tagline is None:
        if any(_ht.is_solemn(e) for e in _cover_feats if e):
            # A memorial leads the cover: no sass, no season (2026-W47 led with TDoR).
            tagline = "This week we show up for each other."
        else:
            tagline = (_ht.pick_line(_theme, "taglines", events=week_events)
                       or COVER_TAGLINES[week_num % len(COVER_TAGLINES)])

    f_week_label    = _font("segoe-semi", 44)
    f_date          = _font("segoe-light", 28)
    f_tulsa         = _font("poiret", 96)
    f_gays          = _font("poiret", 96)
    f_eotw_label    = _font("poiret", 30)
    f_eotw_name     = _font("poiret", 52)
    f_eotw_name2    = _font("poiret", 40)
    f_eotw_dt       = _font("segoe", 24)
    f_eotw_venue    = _font("segoe", 24)
    f_eotw_pitch    = _font("segoe", 21)
    f_footer        = _font("poiret", 36)
    f_upc_label     = _font("poiret", 28)
    f_upc_name      = _font("poiret", 46)
    f_upc_detail    = _font("segoe-light", 22)
    f_upc_link      = _font("segoe-semi", 26)

    _pink_bar(draw, 0, height=4)

    # ── Top branding block ────────────────────────────────────────────────
    y = 28
    y = _draw_centered(draw, headline or "YOUR LGBTQIA+ WEEK IN TULSA", y, f_week_label, WHITE)
    y += 6
    bar_accent_w = 180
    draw.rectangle([(W - bar_accent_w) // 2, y, (W + bar_accent_w) // 2, y + 3], fill=NEON_PINK)
    y += 16
    y = _draw_centered(draw, date_range.upper(), y, f_date, NEON_PINK)
    y += 10
    if tagline:
        f_tagline = _font("segoe", 19)
        y = _draw_wrapped(draw, tagline, y, f_tagline, LIGHT_GRAY,
                          max_px=W - PAD * 2, max_lines=1, line_gap=4)
    y += 24

    _wm_top = y
    y = _draw_centered(draw, "TULSA", y, f_tulsa, WHITE)
    y += 4
    y = _draw_centered(draw, "GAYS", y, f_gays, NEON_PINK)
    _ht.decorate_cover(img, _theme, _wm_top, y)
    y += 16

    bar_w = 240
    draw.rectangle([(W - bar_w) // 2, y, (W + bar_w) // 2, y + 3], fill=NEON_PINK)
    y += 3

    branding_bottom = y

    # ── Divider ───────────────────────────────────────────────────────────
    y += 24
    _thin_divider(draw, y, margin=PAD, color="#333333")
    y += 34

    # ── Event(s) of the Week ──────────────────────────────────────────────
    _evlist = [e for e in (featured_events or []) if e and not _is_garbage(e)]
    if not _evlist and featured_event and not _is_garbage(featured_event):
        _evlist = [featured_event]
    if len(_evlist) >= 2:
        # Two Events of the Week — compact stacked cards (the owner's "both on
        # the home page"). Sized to fit two cards above the footer; the flamingo
        # legend is suppressed in this mode. Generous line_gap = no glyph overlap.
        y = _draw_centered(draw, "TWO EVENTS OF THE WEEK", y, f_eotw_label, NEON_PINK)
        y += 10
        _f_name_lg = _font("poiret", 46)   # short names
        _f_name_md = _font("poiret", 36)   # medium
        _f_name_sm = _font("poiret", 30)   # long names (e.g. Council Oak Jukebox)
        for _ev in _evlist[:2]:
            _nm = clean_text(_ev.get("cover_name") or _ev.get("name", ""))
            _vn = clean_venue(_ev.get("venue", ""))
            _tm = _ev.get("time", "")
            _dt = format_date(_ev.get("date", ""))
            _pitch = (_ev.get("slide_description") or _ev.get("description")
                      or _ev.get("website_description", ""))
            _btop = y
            # Tightened vertical rhythm so two cards with long names + 2-line
            # pitches (e.g. a Fringe + PFLAG partner-hero week) fit above the
            # footer without overlap (the owner 2026-07-20).
            _yy = y + 8
            try:
                _wl = datetime.strptime(_ev.get("date", ""), "%Y-%m-%d").strftime("%A").upper()
            except Exception:
                _wl = ""
            if _wl:
                _yy = _draw_centered(draw, _wl, _yy, f_eotw_label, WHITE); _yy += 6
            _nf = _f_name_lg if len(_nm) <= 22 else (_f_name_md if len(_nm) <= 40 else _f_name_sm)
            _yy = _draw_wrapped(draw, _nm, _yy, _nf, WHITE, max_px=W - 150, max_lines=2, line_gap=8)
            _yy += 6
            if _vn:
                _yy = _draw_wrapped(draw, f"@ {_vn}", _yy, f_eotw_venue, NEON_PINK,
                                    max_px=W - 160, max_lines=1, line_gap=4); _yy += 4
            _dl = f"{_dt}  ·  {_tm}" if _dt and _tm else (_dt or _tm)
            if _dl:
                _yy = _draw_centered(draw, _dl, _yy, f_eotw_dt, GRAY); _yy += 4
            _yy = _draw_flamingo_score(draw, _flamingo_score(_ev), W // 2, _yy, size=16)
            if _pitch:
                _yy = _draw_wrapped(draw, _pitch, _yy, f_eotw_pitch, LIGHT_GRAY,
                                    max_px=W - 170, max_lines=2, line_gap=5); _yy += 3
            _url = _ev.get("url", "")
            if _url:
                _du = re.sub(r'^https?://', '', _url).split("?")[0]
                if len(_du) > 42: _du = _du[:42] + "..."
                _lbl = "MORE INFO" if _is_signature_event({"name": _nm}) else "TICKETS"
                _yy = _draw_centered(draw, f"{_lbl}  →  {_du}", _yy,
                                     _font("segoe-semi", 19), NEON_PINK)
            draw.rounded_rectangle([PAD - 22, _btop, W - PAD + 22, _yy + 9],
                                   radius=12, outline=NEON_PINK, width=3)
            y = _yy + 8
    elif featured_event and not _is_garbage(featured_event):
        ev_name  = clean_text(featured_event.get("cover_name") or featured_event.get("name", ""))
        ev_time  = featured_event.get("time", "")
        ev_venue = clean_venue(featured_event.get("venue", ""))
        # Cover uses the SHORT pitch (the long website_description belongs on the
        # website and overflows the cover's EOTW box / flamingo legend).
        ev_desc  = (featured_event.get("slide_description")
                    or featured_event.get("description")
                    or featured_event.get("website_description", ""))
        ev_date  = format_date(featured_event.get("date", ""))

        eotw_box_top = y - 10

        y = _draw_centered(draw, feature_label or "EVENT OF THE WEEK", y, f_eotw_label, WHITE)
        y += 16

        name_font = f_eotw_name if len(ev_name) <= 32 else f_eotw_name2
        y = _draw_wrapped(draw, ev_name, y, name_font, WHITE, max_px=W - 120, max_lines=2, line_gap=8)
        y += 12

        if ev_venue:
            y = _draw_wrapped(draw, f"@ {ev_venue}", y, f_eotw_venue, NEON_PINK,
                              max_px=W - 140, max_lines=2, line_gap=6)
            y += 10

        dt_line = f"{ev_date}  ·  {ev_time}" if ev_date and ev_time else (ev_date or ev_time)
        if dt_line:
            y = _draw_centered(draw, dt_line, y, f_eotw_dt, GRAY)
            y += 8

        # Flamingo score for the featured event
        eotw_score = _flamingo_score(featured_event)
        y = _draw_flamingo_score(draw, eotw_score, W // 2, y, size=20)

        if ev_desc:
            y = _draw_wrapped(draw, ev_desc, y, f_eotw_pitch, LIGHT_GRAY,
                              max_px=W - 160, max_lines=8, line_gap=7)
            y += 10

        ev_url = featured_event.get("url", "") if featured_event else ""
        if ev_url:
            f_eotw_link = _font("segoe-semi", 22)
            display_url = re.sub(r'^https?://', '', ev_url).split("?")[0]
            if len(display_url) > 55:
                display_url = display_url[:55] + "..."
            is_hhhh_event = _is_signature_event({"name": ev_name})
            link_label = "MORE INFO" if is_hhhh_event else "TICKETS"
            y = _draw_centered(draw, f"{link_label}  \u2192  {display_url}", y,
                               f_eotw_link, NEON_PINK)

        # Pink highlight box around the entire EOTW section
        draw.rounded_rectangle(
            [PAD - 22, eotw_box_top, W - PAD + 22, y + 14],
            radius=12,
            outline=NEON_PINK,
            width=3,
        )
    else:
        # No featured event — show tagline instead
        y = _draw_wrapped(draw, tagline, y, f_eotw_pitch, LIGHT_GRAY,
                          max_px=W - 160, max_lines=3, line_gap=8)

    # Overflow guard: in dual mode there is no legend (footer bar at H-100); in
    # single mode the flamingo legend starts at H-255. If EOTW content runs past
    # the safe limit, the cards collide with the legend/footer — record it so the
    # preflight hard-blocks posting.
    _safe_bottom = (H - 105) if len(_evlist) >= 2 else (H - 255)
    if y > _safe_bottom:
        _record_layout_issue("cover",
            f"Event-of-the-Week content bottom {int(y)}px exceeds safe limit "
            f"{_safe_bottom}px ({'dual' if len(_evlist) >= 2 else 'single'} mode) — text overlap risk")

    # ── Upcoming Featured Event ───────────────────────────────────────────────
    cover_footer_top = H - 76  # keep COMING UP content above the footer bar
    if upcoming_event and not _is_garbage(upcoming_event):
        upc_name   = clean_text(upcoming_event.get("name", ""))
        upc_date   = format_date(upcoming_event.get("date", ""))
        upc_hype   = upcoming_event.get("hype", "")
        upc_url    = upcoming_event.get("url", "")
        upc_img    = upcoming_event.get("image_path", "")

        if upc_name and y < cover_footer_top - 60:
            y += 18
            _thin_divider(draw, y, margin=PAD, color="#2a2a2a")
            y += 14

            if y < cover_footer_top:
                y = _draw_centered(draw, "COMING UP", y, f_upc_label, WHITE)
                y += 8

            # ── Optional event image ──────────────────────────────────────
            if upc_img and os.path.exists(upc_img) and y < cover_footer_top:
                try:
                    ev_img = Image.open(upc_img).convert("RGB")
                    max_w  = W - PAD * 2
                    max_h  = 100
                    scale  = min(max_w / ev_img.width, max_h / ev_img.height)
                    img_w  = int(ev_img.width * scale)
                    img_h  = int(ev_img.height * scale)
                    ev_img = ev_img.resize((img_w, img_h), Image.LANCZOS)
                    img.paste(ev_img, ((W - img_w) // 2, y))
                    y += img_h + 10
                except Exception:
                    pass  # silently skip if image fails to load

            if y < cover_footer_top:
                y = _draw_wrapped(draw, upc_name, y, f_upc_name, WHITE,
                                  max_px=W - 120, max_lines=2, line_gap=4)
                y += 4

            if upc_date and y < cover_footer_top:
                y = _draw_centered(draw, upc_date, y, f_upc_detail, GRAY)
                y += 4

            if upc_hype and y < cover_footer_top:
                y = _draw_wrapped(draw, upc_hype, y, f_upc_detail, LIGHT_GRAY,
                                  max_px=W - 140, max_lines=2, line_gap=4)
                y += 4

            if upc_url and y < cover_footer_top:
                ticket_line = f"GET TICKETS  \u2192  {upc_url}"
                y = _draw_wrapped(draw, ticket_line, y, f_upc_link, NEON_PINK,
                                  max_px=W - 80, max_lines=2, line_gap=4)

    # Gay scale legend — fixed above footer bar. Suppressed in dual-EOTW mode,
    # where two event cards need the full height (no room for the legend).
    if len(_evlist) < 2:
        scale_top = H - 255
        _thin_divider(draw, scale_top, margin=PAD, color="#2a2a2a")
        _draw_gay_scale(draw, scale_top + 12, font_size=16)

    # Footer — prominent TULSAGAYS.COM and what is there
    _pink_bar(draw, H - 100, height=2)
    _draw_centered(draw, "TULSAGAYS.COM", H - 88, f_footer, WHITE)
    f_footer_cta = _font("segoe", 17)
    # a seasonal line that names a kind of event prints only when the week has one (round 8: "NYE plans" on a week
    # with no New Year's Eve event); LAST_COVER keeps what was drawn for the slide manifest
    _foot = (footer_note or _ht.pick_line(_theme, "footer_note", events=week_events)
             or week_line())
    LAST_COVER.clear()
    LAST_COVER.update({"tagline": tagline or "", "footer": _foot})
    _draw_centered(draw, _foot, H - 48, f_footer_cta, LIGHT_GRAY)
    _pink_bar(draw, H - 10, height=3)
    _ht.finish(img)  # full-card holiday decoration, background pixels only
    _watermark(draw)
    return img


def make_featured_slide(event: Dict) -> Image.Image:
    """Slide 2: Featured event of the week."""
    img = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(img)

    name        = clean_text(event.get("name", ""))
    time_str    = event.get("time", "")
    venue       = clean_text(event.get("venue", ""))
    description = event.get("description", "")
    raw_date    = event.get("date", "")
    nice_date   = format_date(raw_date)

    # Is this the city's signature event?
    is_hhhh = _is_signature_event({"name": name})

    f_label  = _font("poiret", 40)
    f_name   = _font("poiret", 82)
    f_name2  = _font("poiret", 66)
    f_dt     = _font("segoe", 42)
    f_venue  = _font("segoe", 40)
    f_desc   = _font("segoe", 34)
    f_footer = _font("poiret", 26)

    # Top pink bar
    _pink_bar(draw, 0, height=4)

    # Vertically center the whole content block. Use city's signature event name as label
    # when the event matches it; otherwise fall back to generic.
    _sig_name = (getattr(config, "SIGNATURE_EVENT", None) or {}).get("name", "")
    label_text = _sig_name.upper() if (is_hhhh and _sig_name) else "FEATURED EVENT OF THE WEEK"
    name_font  = f_name if len(name) <= 30 else f_name2

    # Estimate content height
    name_lines = _wrap_to_width(draw, name, name_font, W - 120)[:3]
    est_h  = _text_height(draw, "X", f_label) + 14 + 2 + 48   # label + bar
    est_h += sum(_text_height(draw, ln, name_font) + 10 for ln in name_lines) + 24
    est_h += _text_height(draw, "X", f_dt) + 16
    est_h += _text_height(draw, "X", f_venue) * 2 + 20
    est_h += _text_height(draw, "X", f_desc) * 3 + 24

    y = max(80, (H - est_h) // 2 - 20)

    # Label
    y = _draw_centered(draw, label_text, y, f_label, WHITE)
    y += 14
    bar_w = 80
    draw.rectangle([(W - bar_w) // 2, y, (W + bar_w) // 2, y + 2], fill=NEON_PINK)
    y += 48

    # Event name
    y = _draw_wrapped(draw, name, y, name_font, WHITE,
                      max_px=W - 120, max_lines=3, line_gap=10)
    y += 24

    # Date / time
    if nice_date and time_str:
        dt_line = f"{nice_date}  ·  {time_str}"
    elif time_str:
        dt_line = time_str
    elif nice_date:
        dt_line = nice_date
    else:
        dt_line = ""
    if dt_line:
        y = _draw_centered(draw, dt_line, y, f_dt, GRAY)
        y += 16

    # Venue
    if venue:
        y = _draw_wrapped(draw, f"@ {venue}", y, f_venue, NEON_PINK,
                          max_px=W - 140, max_lines=2, line_gap=8)
        y += 20

    # Description
    if description:
        y = _draw_wrapped(draw, description, y, f_desc, LIGHT_GRAY,
                          max_px=W - 140, max_lines=4, line_gap=8)

    # Bottom
    _draw_centered(draw, "tulsagays.com", H - 60, f_footer, GRAY)
    _pink_bar(draw, H - 4, height=4)
    _ht.finish(img)  # full-card holiday decoration, background pixels only (no-op without a request)
    _watermark(draw)
    return img


def _day_fonts_at_scale(n: int, scale: float = 1.0):
    """Return (f_name, f_det, f_pitch, f_url, name_max_lines, pitch_max_lines, sep_gap, f_sep)."""
    def sz(b): return max(16, round(b * scale))
    if n <= 1:
        return (_font("poiret", sz(80)), _font("segoe-bold", sz(36)),
                _font("segoe-bold", sz(30)), _font("segoe", sz(26)),
                2, 20, 0, _font("segoe", sz(20)))
    elif n == 2:
        return (_font("poiret", sz(64)), _font("segoe-bold", sz(30)),
                _font("segoe-bold", sz(26)), _font("segoe", sz(24)),
                2, 12, 20, _font("segoe", sz(20)))
    elif n == 3:
        return (_font("poiret", sz(58)), _font("segoe-bold", sz(28)),
                _font("segoe-bold", sz(24)), _font("segoe", sz(22)),
                2, 8, 12, _font("segoe", sz(18)))
    elif n == 4:
        return (_font("poiret", sz(46)), _font("segoe-bold", sz(23)),
                _font("segoe-bold", sz(21)), _font("segoe", sz(20)),
                1, 5, 8, _font("segoe", sz(16)))
    else:
        return (_font("poiret", sz(38)), _font("segoe", sz(19)),
                _font("segoe", sz(17)), _font("segoe", sz(17)),
                1, 3, 6, _font("segoe", sz(14)))


_TOP_PICK_TAG = "TOP PICK"


def _top_pick_tag(draw):
    """Font, glyph bbox and the vertical room the TOP PICK label needs above the
    box's top border: 4px clear of whatever sits above, a 4px plate pad, the
    glyphs, 6px down to the border (the owner 2026-12-10: the old label used the
    text height without the font's top offset, so the border ran through the
    bottom of the letters and the plate covered the date line's accent bar)."""
    f = _font("segoe", 20)
    bb = draw.textbbox((0, 0), _TOP_PICK_TAG, font=f)
    return f, bb, (bb[3] - bb[1]) + 14


def _gap_around_pick(i: int, feat_idx: int, sep_gap: int, sep_h: int, tag_room: int) -> int:
    """Vertical advance after event i. Rows next to the TOP PICK box get no
    ○ ○ ○ divider (the border and label divide them) but enough room for the
    label above the box and a clear gap below its bottom border."""
    plain = 2 * sep_gap + sep_h
    if i + 1 == feat_idx:
        return max(plain, tag_room)
    if i == feat_idx:
        return max(plain, 27)   # box bottom sits 14px under the content, 3px border
    return plain


def _measure_events_height(draw, all_events: List[Dict], header_y: int,
                            f_name, f_det, f_pitch, f_url, f_sep,
                            name_max_lines: int, pitch_max_lines: int, sep_gap: int,
                            feat_idx: int = 0, tag_room: int = 0) -> int:
    """Dry-run the day slide layout; returns simulated final y (no drawing)."""
    y = header_y
    n = len(all_events)
    for i, event in enumerate(all_events):
        if i == feat_idx and i > 0:
            y += 10
        ev_name  = clean_text(event.get("name", ""))
        ev_time  = event.get("time", "")
        ev_venue = clean_venue(event.get("venue", ""))
        ev_pitch = event.get("slide_description") or event.get("description", "")
        ev_url   = event.get("url", "")
        nice_dt  = format_date(event.get("date", ""))
        # Every increment below mirrors the drawing loop in make_day_slide line
        # for line (2026-12-10). The old dry run used +4/+3 where the drawing
        # uses +5/+4 and a flat 42px flamingo row, so it under-measured, the
        # auto-scale kept fonts too big, and the last event ran into the footer
        # margin on 6 of 35 W46-W50 day slides.
        # Name (a clipped name gets an ellipsis, exactly as drawn)
        name_all = _wrap_to_width(draw, ev_name, f_name, W - PAD * 2)
        name_lines = name_all[:name_max_lines]
        if len(name_all) > name_max_lines and name_lines:
            name_lines[-1] = name_lines[-1].rstrip() + "\u2026"
        for ln in name_lines:
            y += _text_height(draw, ln, f_name) + 5
        y += 10
        # Venue (before time)
        if ev_venue:
            venue_line = f"@ {ev_venue}"
            if _text_width(draw, venue_line, f_det) > W - PAD * 2:
                vlines = _wrap_to_width(draw, venue_line, f_det, W - PAD * 2)[:2]
                y += sum(_text_height(draw, "X", f_det) + 4 for _ in vlines)
            else:
                y += _text_height(draw, "X", f_det) + 4
        # Time
        if nice_dt or ev_time:
            y += _text_height(draw, "X", f_det) + 4
        y += 8
        # Flamingo score row + label
        y += _flamingo_score_height(draw, _flamingo_score(event),
                                    max(12, round(16 * (f_det.size / 28))))
        # Pitch
        if ev_pitch:
            _fit = _fit_sentences(draw, ev_pitch, f_pitch, W - PAD * 2 - 40, pitch_max_lines)
            pitch_list = _wrap_to_width(draw, _fit, f_pitch, W - PAD * 2 - 40)[:pitch_max_lines]
            for pl in pitch_list:
                y += _text_height(draw, pl, f_pitch) + 5
            y += 8
        # URL
        if ev_url:
            y += _text_height(draw, "X", f_url) + 6
        # Separator (or the room the TOP PICK box needs next to it)
        if i < n - 1 and sep_gap > 0:
            y += _gap_around_pick(i, feat_idx, sep_gap,
                                  _text_height(draw, "○  ○  ○", f_sep), tag_room)
    return y


def _plain_day_slide(day_name: str, events: List[Dict],
                   also_happening: Optional[List[Dict]] = None,
                   total_day_events: int = 0) -> Image.Image:
    """Day slide: ALL events in a flowing layout with ○ ○ ○ separators.
    Font sizes scale with event count. No slot-based layout — content flows
    top to bottom, no wasted space.
    """
    LAST_DAY_LAYOUT.clear()
    img = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(img)

    # Merge ALL events — show every one as a full entry, not a tiny strip
    all_events = [e for e in events if not _is_garbage(e)]
    if also_happening:
        all_events.extend([e for e in also_happening if not _is_garbage(e)])
    all_events = all_events[:4]  # cap at 4 events — guarantees no overflow

    # The day's pick (the pink TOP PICK box) is the first event handed in:
    # main.py's _rebalance_featured puts the day's hero first, and
    # create_carousel puts the Event of the Week first on its own day. That
    # contract is unchanged. What changed is the DRAWING order (the owner
    # 2026-12-10): the box used to be drawn on row 1 every time (35 of 35 day
    # slides W46-W50), so it read as "the first event", not "the best one".
    # The slide now reads as the day's timeline, in start-time order, and the
    # box lands on the pick wherever it falls. Ties and unknown times keep the
    # upstream rank order (stable sort; unknown times go last).
    pick = all_events[0] if all_events else None
    all_events = sorted(all_events, key=lambda e: _parse_event_time(e.get("time", "")))
    feat_idx = next((i for i, e in enumerate(all_events) if e is pick), 0)

    n      = len(all_events)
    accent = DAY_ACCENTS.get(day_name, GRAY)

    f_day        = _font("poiret", 68)
    f_day_date   = _font("segoe-semi", 26)
    f_footer_big = _font("poiret", 44)
    f_cta        = _font("segoe-bold", 28)

    # Compute the calendar date for this day
    from datetime import timedelta as _td
    _today = _ht.preview_today() or datetime.now().date()  # preview env only shifts it
    _week_monday = _today - _td(days=_today.weekday())
    _day_offset = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"].index(day_name)
    _day_date = _week_monday + _td(days=_day_offset)
    day_date_str = f"{_day_date.month}/{_day_date.day}"

    # ── Header ────────────────────────────────────────────────────────────
    _pink_bar(draw, 0, height=4)
    y = 20
    y = _draw_centered(draw, day_name.upper(), y, f_day, accent)
    y += 4
    # Holiday touch: the holiday's own date carries its name on the date line
    # ("11/26  ·  THANKSGIVING"). Same line, same height, so nothing below moves.
    _hday = _ht.day_label(_day_date)
    _solemn_day = _ht.is_solemn_day(_day_date)
    _dbox = draw.textbbox((0, 0), day_date_str, font=f_day_date)
    _pre = day_date_str + "  ·  "
    _full_w = draw.textlength(_pre + (_hday or "").upper(), font=f_day_date)
    if _hday and _full_w <= W - 2 * 140:   # clear of the corner motifs
        _x0 = (W - _full_w) // 2
        _top = y - _dbox[1]
        draw.text((_x0, _top), _pre, font=f_day_date, fill=WHITE)
        draw.text((_x0 + draw.textlength(_pre, font=f_day_date), _top), _hday.upper(),
                  font=f_day_date, fill=LIGHT_GRAY if _solemn_day else NEON_PINK)
        y += _dbox[3] - _dbox[1]
    else:
        y = _draw_centered(draw, day_date_str, y, f_day_date, WHITE)
    y += 10
    bar_w = 60
    draw.rectangle([(W - bar_w) // 2, y, (W + bar_w) // 2, y + 3], fill=NEON_PINK)
    header_bottom = y + 3
    y += 3 + 18
    # When the pick is the first row, its TOP PICK label sits between the date's
    # accent bar and the box, so make room for it instead of covering the bar.
    _f_tag, _tag_bb, tag_room = _top_pick_tag(draw)
    if all_events and feat_idx == 0:
        y += max(0, header_bottom + tag_room - (y - 10))
    # Memorial dates (TDoR, World AIDS Day) and memorial events keep the slide plain.
    _ht.decorate_corners(img, None if _solemn_day else
                         _ht.theme_unless_solemn(_ht.slide_theme(_day_date), all_events))

    # ── Footer reserve (three-line block: FOMO tagline + CTA + site) ────────
    footer_big_h  = _text_height(draw, "SEE ALL AT TULSAGAYS.COM", f_footer_big)
    footer_cta_h  = _text_height(draw, "X", f_cta)
    footer_h      = footer_big_h + footer_cta_h + 52
    content_bottom = H - footer_h - 16  # safety margin above footer
    y_content_start = y

    # ── Auto-scale: pick the largest font set that fits ───────────────────
    _SCALES = [1.0, 0.92, 0.85, 0.78, 0.72, 0.66, 0.60]
    chosen_params = _day_fonts_at_scale(n, 0.60)
    for sc in _SCALES:
        params = _day_fonts_at_scale(n, sc)
        if n == 0:
            chosen_params = params
            break
        f_nm, f_dt, f_pt, f_ur, _nm, _pm, _sg, f_sp = params
        if _measure_events_height(draw, all_events, y_content_start,
                                  f_nm, f_dt, f_pt, f_ur, f_sp, _nm, _pm, _sg,
                                  feat_idx=feat_idx, tag_room=tag_room) <= content_bottom:
            chosen_params = params
            break
    f_name, f_det, f_pitch, f_url, name_max_lines, pitch_max_lines, sep_gap, f_sep = chosen_params
    y = y_content_start

    # ── Flow layout — all events top to bottom ────────────────────────────
    if n == 0:
        mid = y + (content_bottom - y) // 2
        _draw_centered(draw, "Check tulsagays.com for events", mid, _font("segoe", 26), GRAY)
    else:
        y_first_start = None
        y_first_end   = None
        spans = []           # (top, bottom) of each drawn event, for LAST_DAY_LAYOUT
        drawn = 0

        for i, event in enumerate(all_events):
            if y >= content_bottom:
                break

            # Extra gap before the featured event (if it's not the first rendered)
            if i == feat_idx and i > 0:
                y += 10

            if i == feat_idx:
                y_first_start = y - 10  # box padding above featured event
            span_top = y

            ev_name  = clean_text(event.get("name", ""))
            ev_time  = event.get("time", "")
            ev_venue = clean_venue(event.get("venue", ""))
            ev_pitch = event.get("slide_description") or event.get("description", "")
            ev_url   = event.get("url", "")
            nice_dt  = format_date(event.get("date", ""))

            # Name
            name_lines_all   = _wrap_to_width(draw, ev_name, f_name, W - PAD * 2)
            name_lines_drawn = name_lines_all[:name_max_lines]
            if len(name_lines_all) > name_max_lines and name_lines_drawn:
                # Mark the cut so a clipped name never reads as the full name
                # (e.g. "King Laylo York" silently becoming "King Laylo").
                name_lines_drawn[-1] = name_lines_drawn[-1].rstrip() + "…"
            for ln in name_lines_drawn:
                if y >= content_bottom:
                    break
                _draw_centered(draw, ln, y, f_name, WHITE)
                y += _text_height(draw, ln, f_name) + 5
            y += 10

            # Venue / address line (pink, before time)
            if ev_venue and y < content_bottom:
                venue_line = f"@ {ev_venue}"
                if _text_width(draw, venue_line, f_det) > W - PAD * 2:
                    venue_lines = _wrap_to_width(draw, venue_line, f_det, W - PAD * 2)[:2]
                    for vl in venue_lines:
                        if y >= content_bottom:
                            break
                        _draw_centered(draw, vl, y, f_det, NEON_PINK)
                        y += _text_height(draw, "X", f_det) + 4
                else:
                    _draw_centered(draw, venue_line, y, f_det, NEON_PINK)
                    y += _text_height(draw, "X", f_det) + 4

            # Time line (gray, after venue)
            if y < content_bottom:
                time_parts = []
                if nice_dt and ev_time:
                    time_parts.append(f"{nice_dt}  ·  {ev_time}")
                elif ev_time:
                    time_parts.append(ev_time)
                elif nice_dt:
                    time_parts.append(nice_dt)
                if time_parts:
                    _draw_centered(draw, time_parts[0], y, f_det, LIGHT_GRAY)
                    y += _text_height(draw, "X", f_det) + 4
            y += 8  # gap before flamingo score

            # Flamingo score
            if y < content_bottom:
                fl = _flamingo_score(event)
                fl_size = max(12, round(16 * (f_det.size / 28)))
                y = _draw_flamingo_score(draw, fl, W // 2, y, size=fl_size)

            # Pitch
            if ev_pitch and y < content_bottom:
                _fit = _fit_sentences(draw, ev_pitch, f_pitch, W - PAD * 2 - 40, pitch_max_lines)
                pitch_list = _wrap_to_width(draw, _fit, f_pitch, W - PAD * 2 - 40)[:pitch_max_lines]
                for pl in pitch_list:
                    if y >= content_bottom:
                        break
                    _draw_centered(draw, pl, y, f_pitch, LIGHT_GRAY)
                    y += _text_height(draw, pl, f_pitch) + 5
                y += 8

            # URL
            if ev_url and y < content_bottom:
                display_url = re.sub(r'^https?://', '', ev_url).split("?")[0]
                if len(display_url) > 50:
                    display_url = display_url[:50] + "..."
                _draw_centered(draw, display_url, y, f_url, NEON_PINK)
                y += _text_height(draw, "X", f_url) + 6

            # Track featured event bottom bound (for the highlight box)
            spans.append((span_top, y))
            drawn += 1
            if i == feat_idx:
                y_first_end = y + 14

            # ○ ○ ○ separator between events. Rows next to the TOP PICK box skip
            # the dots: the border and label already divide them.
            if i < n - 1 and y < content_bottom - sep_gap * 4:
                _sep_h = _text_height(draw, "\u25cb  \u25cb  \u25cb", f_sep)
                if feat_idx not in (i, i + 1):
                    _draw_centered(draw, "\u25cb  \u25cb  \u25cb", y + sep_gap, f_sep, "#555555")
                y += _gap_around_pick(i, feat_idx, sep_gap, _sep_h, tag_room)

        # -- Pink highlight box around the day's pick --------------------------
        tag_glyph = tag_plate = None
        if y_first_start is not None and y_first_end is not None:
            draw.rounded_rectangle(
                [PAD - 22, y_first_start,
                 W - PAD + 22, y_first_end],
                radius=12,
                outline=NEON_PINK,
                width=3
            )
            # "TOP PICK" label just above the box's top border, so the box reads
            # as a deliberate editorial pick (the owner 2026-07-06). Placed from the
            # real glyph bounds: glyphs end 6px above the border, on a black plate.
            _gw = _tag_bb[2] - _tag_bb[0]
            _g_bot = y_first_start - 6
            _g_top = _g_bot - (_tag_bb[3] - _tag_bb[1])
            _gx = (W - _gw) // 2
            tag_plate = (_g_top - 4, _g_bot + 3)
            tag_glyph = (_g_top, _g_bot)
            draw.rectangle([_gx - 14, tag_plate[0], _gx + _gw + 14, tag_plate[1]], fill="#000000")
            draw.text((_gx - _tag_bb[0], _g_top - _tag_bb[1]), _TOP_PICK_TAG,
                      font=_f_tag, fill=NEON_PINK)

        LAST_DAY_LAYOUT.clear()
        LAST_DAY_LAYOUT.update({
            "day": day_name, "order": all_events, "feat_idx": feat_idx,
            "box": (y_first_start, y_first_end), "tag_glyph": tag_glyph,
            "tag_plate": tag_plate, "header_bottom": header_bottom,
            "spans": spans, "content_bottom": content_bottom,
            "truncated": drawn < n or bool(spans and spans[-1][1] > content_bottom),
        })

    # ── Footer ── pink divider then "X more events today" CTA ───────────────
    footer_y = H - footer_h + 8
    _pink_bar(draw, footer_y, height=2)
    footer_y += 12
    more_count = max(0, total_day_events - len(events))
    cta_line1 = (f"{more_count} MORE EVENT{'S' if more_count != 1 else ''} TODAY"
                 if more_count > 0 else "YOUR FULL QUEER WEEK")
    _draw_centered(draw, cta_line1, footer_y, f_cta, NEON_PINK)
    footer_y += footer_cta_h + 10
    _draw_centered(draw, "SEE ALL AT TULSAGAYS.COM", footer_y, f_footer_big, WHITE)
    _ht.finish(img)  # full-card holiday decoration, background pixels only
    _watermark(draw)
    return img


def _plain_closing_slide() -> Image.Image:
    """Slide 10: CTA. DM us, follow, linktr.ee."""
    img = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(img)

    f_intro   = _font("segoe-semi", 42)
    f_handle  = _font("poiret", 88)
    f_sub     = _font("segoe", 36)
    f_link    = _font("segoe", 36)

    _pink_bar(draw, 0, height=4)

    # Estimate total content height to vertically center it
    intro_h  = _text_height(draw, "X", f_intro)
    handle_h = _text_height(draw, "DM US", f_handle)
    at_h     = _text_height(draw, "@TULSAGAYS", f_handle)
    sub_h    = _text_height(draw, "X", f_sub)
    link_h   = _text_height(draw, "X", f_link)
    total_h  = intro_h + 16 + handle_h + 10 + at_h + 32 + 2 + 32 + sub_h + 24 + link_h

    y = max(80, (H - total_h) // 2)

    y = _draw_centered(draw, "Know about an event?", y, f_intro, LIGHT_GRAY)
    y += 16
    y = _draw_centered(draw, "DM US", y, f_handle, WHITE)
    y += 10
    y = _draw_centered(draw, "@TULSAGAYS", y, f_handle, NEON_PINK)
    y += 32

    bar_w = 200
    draw.rectangle([(W - bar_w) // 2, y, (W + bar_w) // 2, y + 2], fill=NEON_PINK)
    y += 32

    _ctheme = _ht.theme_for()
    _ht.decorate_corners(img, _ctheme, y=40, size=110)
    y = _draw_centered(draw, _ht.pick_line(_ctheme, "closing_line")
                       or "Every event this week is on the site.", y, f_sub, LIGHT_GRAY)
    y += 10
    y = _draw_centered(draw, "Visit tulsagays.com to see the full list.", y, f_sub, LIGHT_GRAY)
    y += 24
    y = _draw_centered(draw, "tulsagays.com  \u00b7  linktr.ee/tulsagays", y, f_link, NEON_PINK)

    _pink_bar(draw, H - 4, height=4)
    _ht.finish(img)  # full-card holiday decoration, background pixels only (no-op without a request)
    _watermark(draw)
    return img


def make_category_slide(category_name: str, events: List[Dict],
                        accent_color: str = GRAY) -> Image.Image:
    """Legacy category slide — kept for backward compatibility."""
    day_equiv = {
        "community": "Monday",
        "arts": "Tuesday",
        "nightlife": "Thursday",
    }
    day = day_equiv.get(category_name.lower(), "Monday")
    return make_day_slide(day, events)


def make_homo_hotel_slide(event: Dict) -> Image.Image:
    """HHHH featured slide — delegates to make_featured_slide."""
    return make_featured_slide(event)


# ── Carousel Builder ──────────────────────────────────────────────────────

def create_carousel(events_by_category: Dict[str, List[Dict]],
                    post_type: str,
                    date_range: str,
                    logo_path: Optional[str] = None,
                    events_by_day: Optional[Dict[str, List[Dict]]] = None,
                    featured_event: Optional[Dict] = None,
                    upcoming_event: Optional[Dict] = None,
                    featured_events: Optional[List[Dict]] = None,
                    day_totals: Optional[Dict[str, int]] = None,
                    specials: Optional[List[Dict]] = None,
                    week_count: Optional[int] = None) -> List[Image.Image]:
    """Build full carousel: Cover → (extra Featured slides) → Mon-Sun → CTA.

    specials / week_count: the page's "Not every week" cards and its event count (tools/week_deck.py), for the cover and the last slide.

    featured_events: optional list of 1+ Events of the Week. The first leads the
    cover; any additional ones each get their own featured slide and lead their
    own day. Back-compatible: if omitted, falls back to [featured_event]."""
    slides: List[Image.Image] = []
    _LAYOUT_WARNINGS.clear()   # fresh layout-warning collection per render
    # Holiday touch: theme the deck by the week it covers (its Thursday), read from
    # the events themselves so a Monday render of Nov 30 - Dec 6 is a December deck.
    _wk_dates = sorted(e.get("date", "") for evs in (events_by_day or {}).values()
                       for e in evs if (e.get("date") or "")[:4].isdigit())
    try:
        _ht.set_active_week(datetime.strptime(_wk_dates[0], "%Y-%m-%d").date()
                            if _wk_dates else None)
    except ValueError:
        _ht.set_active_week(None)
    days_of_week = ["Monday", "Tuesday", "Wednesday", "Thursday",
                    "Friday", "Saturday", "Sunday"]

    # Normalize the featured-event list (manual two-EOTW override aware).
    _featured_list = [e for e in (featured_events or []) if e and not _is_garbage(e)]
    if not _featured_list and featured_event and not _is_garbage(featured_event):
        _featured_list = [featured_event]
    if _featured_list:
        featured_event = _featured_list[0]

    # Resolve featured event — priority order (configured per-city):
    # 1. Signature event (config.SIGNATURE_EVENT) — always wins if this week
    # 2. Anchor cultural event (config.ANCHOR_CULTURAL_EVENT)
    # 3. Drag/queer-performance events
    # 4. Any non-recurring special event
    # NEVER pick a recurring event (bowling, AA, support groups, etc.)
    eotw = featured_event
    if not eotw or _is_garbage(eotw):
        all_events_flat = [
            e for cat in events_by_category.values()
            for e in cat
            if not _is_garbage(e)
        ]
        # Also search events_by_day when categories are empty
        if not all_events_flat and events_by_day:
            all_events_flat = [
                e for day_evs in events_by_day.values()
                for e in day_evs
                if not _is_garbage(e)
            ]

        def _is_recurring(e: Dict) -> bool:
            src = (e.get("source") or "").lower()
            name = (e.get("name") or "").lower()
            # Generic recurring sources (work for any city)
            recurring_sources = {"recurring", "aa_meetings", "bars"}
            # Generic recurring keywords + city-specific community partner keywords
            # (e.g. Sonic Ray sound baths) which appear in COMMUNITY_PARTNER_KEYWORDS
            generic_recurring_kw = {
                "bowling", "aa meeting", "support group", "outreach group",
                "sound bath", "sound sanctuary", "sound meditation",
                "health clinic", "hope testing", "drop-in therapy",
                "therapy session", "free drop-in", "health outreach",
            }
            city_partner_kw = set(getattr(config, "COMMUNITY_PARTNER_KEYWORDS", []))
            recurring_keywords = generic_recurring_kw | {kw.lower() for kw in city_partner_kw}
            if src in recurring_sources:
                return True
            return any(kw in name for kw in recurring_keywords)

        # Generic queer-performance keywords (universal across cities). City-specific
        # production companies / drag collectives come from config.FIVE_FL_KEYWORDS_CITY.
        _QUEER_PERFORMANCE_GENERIC = [
            "drag", "drag show", "drag bingo", "drag brunch", "drag queen",
            "drag king", "drag race", "cabaret", "pride show", "pride event",
            "pride night", "queer night", "gay night", "lgbtq+ night",
            "rainbow", "pride dance", "pride party", "variety show",
        ]
        QUEER_PERFORMANCE_KEYWORDS = (
            _QUEER_PERFORMANCE_GENERIC +
            [kw.lower() for kw in getattr(config, "FIVE_FL_KEYWORDS_CITY", [])]
        )

        def _is_queer_performance(e: Dict) -> bool:
            combined = " ".join([
                (e.get("name") or ""), (e.get("description") or ""),
                (e.get("venue") or ""), (e.get("source") or "")
            ]).lower()
            return any(kw in combined for kw in QUEER_PERFORMANCE_KEYWORDS)

        # Compute this week's Monday-Sunday date range
        from datetime import timedelta
        today = datetime.now().date()
        week_monday = today - timedelta(days=today.weekday())
        week_sunday = week_monday + timedelta(days=6)

        def _event_in_week(e: Dict) -> bool:
            date_str = e.get("date", "")
            if not date_str:
                return False
            try:
                ev_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                return week_monday <= ev_date <= week_sunday
            except ValueError:
                return False

        # Priority 1: Signature event — only if it falls within THIS week
        sig_this_week = [e for e in all_events_flat if _is_signature_event(e) and _event_in_week(e)]
        sig_upcoming  = [e for e in all_events_flat if _is_signature_event(e) and not _event_in_week(e)]
        if sig_this_week:
            eotw = sig_this_week[0]
        else:
            # Signature event not this week — save it as upcoming teaser if no upcoming_event yet
            if not upcoming_event and sig_upcoming:
                upcoming_event = sig_upcoming[0]
            # Priority 2: Anchor cultural event (e.g. Council Oak Men's Chorale)
            anchor_evs = [e for e in all_events_flat if _is_anchor_cultural(e)]
            if anchor_evs:
                eotw = anchor_evs[0]
            else:
                # Priority 3: Drag shows, queer performances, explicitly LGBTQ events
                queer_perf = [e for e in all_events_flat
                              if _is_queer_performance(e) and not _is_recurring(e)]
                if queer_perf:
                    eotw = queer_perf[0]
                else:
                    # Priority 4: Best non-recurring special event
                    special = [e for e in all_events_flat if not _is_recurring(e)]
                    if special:
                        eotw = special[0]
                    elif all_events_flat:
                        eotw = all_events_flat[0]

    # The full set of events to feature/promote (cover + any extra EOTW).
    _promote = _featured_list if _featured_list else ([eotw] if eotw else [])

    # Slide 1: Cover — both Events of the Week render on the cover itself
    # (the owner's "both on the home page"), so no separate featured slides.
    slides.append(make_cover_slide(post_type, date_range, featured_event=eotw,
                                   upcoming_event=upcoming_event,
                                   featured_events=_promote,
                                   week_events=[e for _d in (events_by_day or {}).values() for e in (_d or [])] or None,
                                   specials=specials, week_count=week_count))

    # Slide 2 (only some weeks): an org spotlight styled after that org's own flyer.
    # the owner 2026-12-02: "We do this every time Council Oak has something that
    # they're doing, so they should be highlighted." Orgs + looks live in
    # data/spotlight_orgs.json; content/org_spotlight.py draws it. Capped at one, so
    # cover + spotlight + 7 days + closing stays at Instagram's 10. A render failure
    # never costs the week its deck.
    LAST_SPOTLIGHTS.clear()
    if events_by_day:
        try:
            from content import org_spotlight as _spot
            for _s in _spot.find_spotlights(events_by_day)[:_spot.MAX_SPOTLIGHTS_PER_DECK]:
                slides.append(_spot.render(_s, warn=_record_layout_issue))
                LAST_SPOTLIGHTS.append({"org": _s["org"]["key"],
                                        "events": [{k: e.get(k, "") for k in ("name", "date", "time", "venue", "url")}
                                                   for e in _s["events"]]})
        except Exception as _e:  # noqa: BLE001
            print(f"[spotlight] WARNING: spotlight slide skipped: {_e}")

    # Slides per day
    if events_by_day:
        for day in days_of_week:
            day_events = [e for e in events_by_day.get(day, [])
                          if not _is_garbage(e)]
            # Ensure each featured/EOTW event leads its own day slide.
            for feat in reversed(_promote):
                if not feat or not day_events:
                    continue
                feat_in_day = [e for e in day_events if e is feat or (
                    e.get("name") == feat.get("name")
                    and e.get("date") == feat.get("date")
                )]
                if feat_in_day:
                    lead = feat_in_day[0]
                    day_events = [lead] + [
                        e for e in day_events if e is not lead
                        and not (e.get("name") == lead.get("name")
                                 and e.get("date") == lead.get("date"))
                    ]
            # day_totals: a deck drawn from the homepage (tools/week_deck.py) counts the day the way the page does,
            # so "N MORE EVENTS TODAY" plus the three shown is the page's own count for that day. The slide still
            # never features a clinic or an AA meeting (_is_garbage); those count, they are just not drawn.
            _total = (day_totals or {}).get(day, len(day_events))
            slides.append(make_day_slide(day, day_events[:3], total_day_events=max(_total, len(day_events[:3]))))
    else:
        # Fallback: map categories to day slides
        cat_day_map = {"community": "Monday", "arts": "Wednesday", "nightlife": "Friday"}
        for cat, day in cat_day_map.items():
            ev = [e for e in events_by_category.get(cat, []) if not _is_garbage(e)]
            slides.append(make_day_slide(day, ev[:3], also_happening=ev[3:6] or None))
        # Fill remaining days
        filled = set(cat_day_map.values())
        for day in days_of_week:
            if day not in filled:
                slides.append(make_day_slide(day, []))

    # Slide 10: CTA
    slides.append(make_closing_slide(week_count))

    return slides


def save_carousel(images: List[Image.Image], output_dir: str,
                  prefix: str = "slide") -> List[str]:
    """Save slides as numbered PNGs. Returns list of file paths."""
    os.makedirs(output_dir, exist_ok=True)
    paths = []
    for i, img in enumerate(images, start=1):
        path = os.path.join(output_dir, f"{prefix}_{i:02d}.png")
        img.save(path, "PNG", optimize=True)
        paths.append(path)
    # Persist any layout/overflow warnings collected during this render so the
    # pre-post preflight can hard-block on overlapping slides. Write atomically
    # (temp + replace) so a concurrent read/hook never sees a half-written file.
    try:
        _payload = json.dumps({"warnings": list(_LAYOUT_WARNINGS)}, indent=2, ensure_ascii=False)
        _final = os.path.join(output_dir, "layout_report.json")
        _tmp = _final + ".tmp"
        with open(_tmp, "w", encoding="utf-8") as _lf:
            _lf.write(_payload)
        os.replace(_tmp, _final)
    except Exception:
        pass
    return paths


def _plain_engagement_slide(
    headline: str,
    body: str,
    post_type: str = "community",   # "community" | "lastminute" | "spotlight"
    subhead: Optional[str] = None,
) -> Image.Image:
    """Single 1080x1080 branded image for mid-week engagement posts.

    post_type controls accent color:
      community  -> Tuesday lavender
      lastminute -> Wednesday gold
      spotlight  -> Thursday rose
    """
    accent_map = {
        "community":  DAY_ACCENTS["Tuesday"],    # #C0AEFF lavender
        "lastminute": DAY_ACCENTS["Wednesday"],  # #FFD060 warm gold
        "spotlight":  DAY_ACCENTS["Thursday"],   # #F0A0B0 rose
    }
    type_label_map = {
        "community":  "COMMUNITY",
        "lastminute": "LAST MINUTE",
        "spotlight":  "SPOTLIGHT",
    }
    accent  = accent_map.get(post_type, NEON_PINK)
    label   = type_label_map.get(post_type, "TULSA GAYS")

    img  = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(img)

    f_label   = _font("segoe-semi", 32)
    f_tulsa   = _font("poiret", 88)
    f_gays    = _font("poiret", 88)
    f_head    = _font("poiret", 58)
    f_sub     = _font("segoe-semi", 26)
    f_body    = _font("segoe", 26)
    f_footer  = _font("poiret", 28)

    # top pink bar
    _pink_bar(draw, 0, height=4)

    y = 32

    # TYPE LABEL (e.g. "COMMUNITY" or "LAST MINUTE")
    draw.rectangle([(W - 320) // 2, y, (W + 320) // 2, y + 48],
                   fill=accent)
    label_w = _text_width(draw, label, f_label)
    draw.text(((W - label_w) // 2, y + 8), label, font=f_label,
              fill=BG)
    y += 64

    # TULSA / GAYS branding (holiday touch flanks it; steps aside for a memorial)
    _wm_top = y
    y = _draw_centered(draw, "TULSA", y, f_tulsa, WHITE)
    y += 2
    y = _draw_centered(draw, "GAYS", y, f_gays, NEON_PINK)
    _ht.decorate_cover(img, _ht.theme_unless_solemn(
        _ht.theme_on(), [{"name": headline, "description": f"{subhead or ''} {body}"}]), _wm_top, y)
    y += 12

    # thin accent bar
    bar_w = 200
    draw.rectangle([(W - bar_w) // 2, y, (W + bar_w) // 2, y + 3],
                   fill=accent)
    y += 24

    # HEADLINE
    y = _draw_wrapped(draw, clean_text(headline), y, f_head, WHITE,
                      max_px=W - PAD * 2, max_lines=3, line_gap=8)
    y += 16

    # Optional subhead
    if subhead:
        y = _draw_wrapped(draw, clean_text(subhead), y, f_sub, accent,
                          max_px=W - PAD * 2, max_lines=2, line_gap=6)
        y += 12

    # Divider
    _thin_divider(draw, y)
    y += 20

    # BODY TEXT
    y = _draw_wrapped(draw, clean_text(body), y, f_body, LIGHT_GRAY,
                      max_px=W - PAD * 2, max_lines=6, line_gap=6)

    # FOOTER
    _pink_bar(draw, H - 4, height=4)
    footer_text = "tulsagays.com"
    fw = _text_width(draw, footer_text, f_footer)
    draw.text(((W - fw) // 2, H - 52), footer_text, font=f_footer,
              fill=GRAY)

    _ht.finish(img)  # full-card holiday decoration, background pixels only
    return img


# ── The look of 2026-12-28 ────────────────────────────────────────────────────
# The owner picked bold type, flags and the Golden Driller (content/brand/). What a slide SAYS is still decided here;
# content/brand/slides.py draws it. If a drawing fails (no fonts, no browser), the plain slide above it goes out instead,
# with a printed warning, so a Monday never loses its deck to a picture.

def _card(ev: Dict, name_key: str = "name") -> Dict:
    t = re.split(r"\s*[-\u2013]\s*", ev.get("time") or "")[0]
    show = re.search(r"show[^0-9]*(\d{1,2}(?::\d\d)?\s*[AaPp]\.?[Mm])", ev.get("time") or "", re.I)  # "Doors 9 PM, Show 11 PM"
    t = (show.group(1) if show else t).replace(":00", "").replace(" ", "").replace(".", "").lower()
    # the two houses' long names took a second line, and the sentence about the show went to make room (2026-12-30)
    place = re.sub(r" Hotel & Casino Tulsa$", " Casino", clean_venue(ev.get("venue", ""))).replace("Dennis R. Neill Equality Center", "Equality Center")
    place = re.sub(r"^Tulsa Performing Arts Center(?:\s*[-,]\s*)?", lambda m: "Tulsa PAC" + (", " if m.end() < len(place) else ""), place)
    return {"title": clean_text(ev.get(name_key) or ev.get("name", "")), "venue": place,
            "when": t if re.match(r"\d", t) else "", "why": clean_text(ev.get("slide_description") or ev.get("description") or ""), "score": _flamingo_score(ev),
            "tag": ev.get("_badge") or ev.get("badge") or "", "plain": bool(ev.get("_plain"))}


def _week_day(day_name: str):
    from datetime import timedelta
    today = _ht.preview_today() or datetime.now().date()
    return today + timedelta(days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].index(day_name) - today.weekday())


def _event_day(events, fallback):
    try:
        return datetime.strptime(next(e["date"] for e in events if e and e.get("date")), "%Y-%m-%d").date()
    except Exception:
        return fallback


def make_day_slide(day_name: str, events: List[Dict], also_happening: Optional[List[Dict]] = None,
                   total_day_events: int = 0) -> Image.Image:
    """The day in start-time order, with the TOP PICK box on the day's best event wherever it falls (events[0] is the pick)."""
    rows = [e for e in list(events) + list(also_happening or []) if not _is_garbage(e)][:4]
    pick = rows[0] if rows else None
    late = lambda m: m + 1440 if m < 300 else m   # half past midnight is the end of the night, not the start of the day
    order = sorted(rows, key=lambda e: late(_parse_event_time(e.get("time", ""))))
    at = next((i for i, e in enumerate(order) if e is pick), 0)
    if pick and pick.get("_no_pick"):
        at = -1   # nothing that day is worth a "Top pick" box
    day = _event_day(rows, _week_day(day_name))
    if f"{day:%A}" != day_name:
        day = _week_day(day_name)
    try:
        from content.brand import slides as _look
        solemn = _ht.is_solemn_day(day) or any(_ht.is_solemn(e) for e in rows)
        img, m = _look.day_slide(day, [_card(e) for e in order], at if rows else -1, max(0, total_day_events - len(events)), _ht.day_label(day), solemn)
    except Exception as ex:  # noqa: BLE001
        print(f"[look] WARNING: {day_name} drawn plain: {ex}")
        return _plain_day_slide(day_name, events, also_happening, total_day_events)
    LAST_DAY_LAYOUT.clear()
    if rows:
        LAST_DAY_LAYOUT.update({"day": day_name, "order": order, "feat_idx": at, "box": tuple(m["box"] or (0, 0)), "tag_glyph": tuple(m["tag"] or (0, 0)), "tag_plate": tuple(m["tag"] or (0, 0)),
                                "header_bottom": m["head"], "spans": [tuple(s) for s in m["spans"]], "content_bottom": m["foot"], "look": "2026-12-28", "size": m.get("k"),
                                "truncated": not m["fits"] or m["spans"][-1][1] > m["foot"]})
        if LAST_DAY_LAYOUT["truncated"]:
            _record_layout_issue(day_name.lower(), "the day's events do not fit the slide")
    return img


def week_line(count: Optional[int] = None) -> str:
    """Under the web address. It said "Hundreds of fabulous events this week" on weeks with 70; now it is the page's own count, or no number."""
    return f"All {count} events this week, day by day" if count else "The whole week, day by day"


def _cover_of_specials(specials, date_range, feats, headline=None, footer_note=None, week_count=None):
    """The cover that lists the week's specials (tools/specials.py cards, best first), or None when it can't be drawn: fewer than three,
    a memorial leading the week, or type too small for a phone. As many of them as stay readable, five at most, never under three."""
    if len(specials or []) < 3 or any(_ht.is_solemn(e) for e in feats):
        return None
    try:
        from content.brand import slides as _look
        cards = [{"day": datetime.strptime(x["date"], "%Y-%m-%d").date(), "tag": x["tag"], "title": clean_text(x["title"]), "time": x.get("time") or "",
                  "venue": clean_text(x.get("venue") or ""), "price": x.get("price") or "", "why": clean_text(x.get("short") or "")} for x in specials[:5]]
        foot = footer_note or week_line(week_count)
        for n in range(len(cards), 2, -1):
            for small_top in ((True,) if n > 4 else (False, True)):
                img, m = _look.cover_five(cards[0]["day"], headline or "Your LGBTQIA+ week in Tulsa", date_range, cards[:n], foot, small_top)
                if m["fits"] and m["k"] >= COVER_TYPE_MIN:
                    LAST_COVER.clear()
                    LAST_COVER.update({"tagline": "Not every week.", "footer": foot, "size": m["k"],
                                       "specials": [{k: x.get(k) or "" for k in ("name", "title", "date", "time", "venue", "price", "tag", "short")} for x in specials[:n]]})
                    return img
    except Exception as ex:  # noqa: BLE001
        print(f"[look] WARNING: the cover of the week's specials was not drawn: {ex}")
        return None
    print("[look] the week's specials do not fit a readable cover; the event of the week gets it instead")
    return None


def make_cover_slide(post_type: str, date_range: str, featured_event: Optional[Dict] = None, tagline: Optional[str] = None,
                     upcoming_event: Optional[Dict] = None, featured_events: Optional[List[Dict]] = None, headline: Optional[str] = None,
                     feature_label: Optional[str] = None, footer_note: Optional[str] = None, week_events: Optional[List[Dict]] = None,
                     specials: Optional[List[Dict]] = None, week_count: Optional[int] = None) -> Image.Image:
    """Slide 1. headline / feature_label / footer_note let the same cover front something other than the week. specials: the week's
    three to five from tools/specials.py; with them the cover lists what does not happen every week, best first."""
    listed = _cover_of_specials(specials, date_range, [e for e in (featured_events or [featured_event]) if e], headline, footer_note, week_count)
    if listed is not None:
        return listed
    plain = lambda: _plain_cover_slide(post_type, date_range, featured_event, tagline, upcoming_event, featured_events, headline, feature_label, footer_note, week_events)
    feats = ([e for e in (featured_events or []) if e and not _is_garbage(e)] or ([featured_event] if featured_event and not _is_garbage(featured_event) else []))[:2]
    if not feats:
        return plain()
    try:
        from content.brand import slides as _look
        day = _event_day(feats + list(week_events or []), datetime.now().date())
        solemn = any(_ht.is_solemn(e) for e in feats)
        theme = _ht.theme_unless_solemn(_ht.theme_for(), feats)
        words = tagline or ("This week we show up for each other." if solemn else _ht.pick_line(theme, "taglines", events=week_events)
                            or COVER_TAGLINES[datetime.now().isocalendar()[1] % len(COVER_TAGLINES)])
        foot = footer_note or _ht.pick_line(theme, "footer_note", events=week_events) or week_line(week_count)
        cards = [dict(_card(e, "cover_name"), when=" \u00b7 ".join(x for x in (_event_day([e], day).strftime("%a"), _card(e)["when"]) if x)) for e in feats]
        img, m = _look.cover(day, headline or "Your LGBTQIA+ week in Tulsa", date_range, words, feature_label or "Event of the week", cards, foot, solemn)
    except Exception as ex:  # noqa: BLE001
        print(f"[look] WARNING: cover drawn plain: {ex}")
        return plain()
    if not m["fits"]:
        _record_layout_issue("cover", "the event of the week does not fit its box")
    LAST_COVER.clear()
    LAST_COVER.update({"tagline": words, "footer": foot})
    return img


def make_closing_slide(week_count: Optional[int] = None) -> Image.Image:
    try:
        from content.brand import slides as _look
        theme = _ht.theme_for()
        line = f"All {week_count} events this week are on the site." if week_count else "Every event this week is on the site."
        return _look.closing(_ht._ref_date(None) or datetime.now().date(), _ht.pick_line(theme, "closing_line") or line)[0]
    except Exception as ex:  # noqa: BLE001
        print(f"[look] WARNING: closing slide drawn plain: {ex}")
        return _plain_closing_slide()


def make_engagement_slide(headline: str, body: str, post_type: str = "community", subhead: Optional[str] = None) -> Image.Image:
    """One 1080x1080 card for a mid-week post: community, lastminute or spotlight."""
    try:
        from content.brand import slides as _look
        label = {"community": "Community", "lastminute": "Last minute", "spotlight": "Spotlight"}.get(post_type, "Tulsa Gays")
        solemn = _ht.is_solemn({"name": headline, "description": f"{subhead or ''} {body}"})
        img, m = _look.card(datetime.now().date(), label, clean_text(headline), clean_text(subhead or ""), clean_text(body), solemn)
        if not m["fits"]:
            raise RuntimeError("the text does not fit")
        return img
    except Exception as ex:  # noqa: BLE001
        print(f"[look] WARNING: card drawn plain: {ex}")
        return _plain_engagement_slide(headline, body, post_type, subhead)


# ── CLI test ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Generating Tulsa Gays carousel (corrected design)...")

    events_by_day = {
        "Monday": [
            {"name": "Lambda Bowling League", "time": "7:00 PM",
             "venue": "AMF Sheridan Lanes, 3121 S Sheridan",
             "description": "Tulsa's LGBTQ+ bowling league rolls every Monday. All skill levels. Show up at 7.",
             "url": "facebook.com/groups/tulsalambda",
             "date": "2026-04-06"},
            {"name": "Gay AA Meeting (Lambda Unity)", "time": "8:00 PM",
             "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
             "description": "LGBTQ+ AA meeting. All are welcome.",
             "url": "okeq.org",
             "date": "2026-04-06"},
            {"name": "All Souls Sunday Reset", "time": "Various times",
             "venue": "All Souls Unitarian, 2952 S Peoria",
             "description": "Missed Sunday? All Souls has multiple weekly gatherings. LGBTQ+ affirming community.",
             "url": "allsoulschurch.org",
             "date": "2026-04-06"},
        ],
        "Tuesday": [
            {"name": "Mamma Mia! Opening Night", "time": "7:30 PM",
             "venue": "Chapman Music Hall, Tulsa PAC",
             "description": "ABBA on a Broadway stage in Tulsa. The touring production opens tonight. The gay cultural event of the season.",
             "url": "tulsapac.com",
             "date": "2026-04-07"},
            {"name": "OSU Tulsa Queer Support Group", "time": "6:00 PM",
             "venue": "OSU Tulsa Campus, 700 N Greenwood",
             "description": "Free, open to all adults every Tuesday. Real people talking about real stuff in a safe space.",
             "url": "events.tulsa.okstate.edu",
             "date": "2026-04-07"},
            {"name": "Gender Outreach Support Group", "time": "7:00 PM",
             "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
             "description": "Free weekly support for trans, nonbinary, and gender-questioning folks. Run by OKEQ.",
             "url": "okeq.org",
             "date": "2026-04-07"},
        ],
        "Wednesday": [
            {"name": "Mamma Mia! (Wednesday)", "time": "7:30 PM",
             "venue": "Chapman Music Hall, Tulsa PAC",
             "description": "ABBA on Broadway, mid-week. Go before the weekend crowds. Still tickets available.",
             "url": "tulsapac.com",
             "date": "2026-04-08"},
            {"name": "Gender Outreach Support Group", "time": "7:00 PM - 9:00 PM",
             "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
             "description": "Free weekly support for trans, nonbinary, and gender-questioning folks. Run by OKEQ. No judgment.",
             "url": "okeq.org",
             "date": "2026-04-08"},
            {"name": "Queer Women's Collective", "time": "7:00 PM",
             "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
             "description": "1st Wednesday monthly. Space for queer women and femmes in Tulsa. Community, connection, good people.",
             "url": "okeq.org",
             "date": "2026-04-08"},
        ],
        "Thursday": [
            {"name": "DRAGNIFICENT! Drag Show", "time": "Doors 9 PM, Show 10 PM",
             "venue": "Club Majestic, 124 N Boston Ave",
             "description": "Tulsa's weekly Thursday drag institution hosted by Shanel Sterling. Rotating performers who come to slay. 18+ ($8/$4 cover).",
             "url": "instagram.com/clubmajestictulsa",
             "date": "2026-04-09"},
            {"name": "Mamma Mia! (Thursday)", "time": "7:30 PM",
             "venue": "Chapman Music Hall, Tulsa PAC",
             "description": "Thursday night Broadway. ABBA, dancing, a mystery dad. Catch it before the weekend shows sell out.",
             "url": "tulsapac.com",
             "date": "2026-04-09"},
            {"name": "Green Country Bears Monthly Meetup", "time": "7:00 PM",
             "venue": "Restaurant varies, check greencountrybears.com",
             "description": "Second Thursday. Tulsa's bear community gathers for food and good company. All bears and friends welcome.",
             "url": "greencountrybears.com",
             "date": "2026-04-09"},
        ],
        "Friday": [
            {"name": "Mamma Mia! (Friday Night)", "time": "8:00 PM",
             "venue": "Chapman Music Hall, Tulsa PAC",
             "description": "Friday night Broadway. ABBA, sequins, a wild story about who's the dad. Date night sorted.",
             "url": "tulsapac.com",
             "date": "2026-04-10"},
            {"name": "Tulsa Eagle Friday Night", "time": "9:00 PM",
             "venue": "Tulsa Eagle, 1820 E 5th Pl",
             "description": "The leather bar is open. Strong drinks, strong community. 21+.",
             "url": "tulsaeagle.com",
             "date": "2026-04-10"},
            {"name": "Yellow Brick Road Weekend", "time": "9:00 PM",
             "venue": "Yellow Brick Road, 2630 E 15th St",
             "description": "Tulsa's only lesbian bar is open and everyone's welcome. The dance floor is yours. Friday vibes.",
             "url": "facebook.com/ybrtulsa",
             "date": "2026-04-10"},
        ],
        "Saturday": [
            {"name": "Elote Drag Brunch", "time": "11:00 AM + 1:30 PM",
             "venue": "Elote Cafe, 514 S Boston Ave",
             "description": "Two seatings. Glitter as gospel, brunch as blessing. This sells out every time. Get tickets on Eventbrite now.",
             "url": "eloterestaurant.com",
             "date": "2026-04-11"},
            {"name": "Mamma Mia! (Saturday Shows)", "time": "2:00 PM + 8:00 PM",
             "venue": "Chapman Music Hall, Tulsa PAC",
             "description": "Two shows Saturday. Your last weekend chance. Book the matinee and be home for dinner, or do the 8pm for full glamour.",
             "url": "tulsapac.com",
             "date": "2026-04-11"},
            {"name": "Yellow Brick Road Saturday Night", "time": "9:00 PM",
             "venue": "Yellow Brick Road, 2630 E 15th St",
             "description": "Saturday at YBR, Tulsa's only lesbian bar and everyone's welcome. The main event. Full bar, dancing, and your people.",
             "url": "facebook.com/ybrtulsa",
             "date": "2026-04-11"},
        ],
        "Sunday": [
            {"name": "Mamma Mia! Closing Day", "time": "1:00 PM + 6:30 PM",
             "venue": "Chapman Music Hall, Tulsa PAC",
             "description": "Last day. Two shows. ABBA on Broadway. Your last shot. Don't let it slip away.",
             "url": "tulsapac.com",
             "date": "2026-04-12"},
            {"name": "Sunday Showdown Open Talent Night", "time": "Doors 9 PM, Show 11 PM",
             "venue": "Club Majestic, 124 N Boston Ave",
             "description": "Hosted by Shanel Sterling. Come watch or come perform. 18+. Sunday nights at Majestic are always a moment.",
             "url": "instagram.com/clubmajestictulsa",
             "date": "2026-04-12"},
            {"name": "All Souls Unitarian Sunday Services", "time": "10:00 AM + 11:15 AM",
             "venue": "All Souls Unitarian Church, 2952 S Peoria Ave",
             "description": "The largest UU congregation in the US. LGBTQ+ affirming since forever. Walk in as you are.",
             "url": "allsoulschurch.org",
             "date": "2026-04-12"},
        ],
    }

    featured = {
        "name": "Mamma Mia! (Broadway Touring)",
        "date": "2026-04-07",
        "time": "7:30 PM",
        "venue": "Chapman Music Hall, Tulsa PAC",
        "description": "ABBA on Broadway in Tulsa all week. The gay cultural event of the season. Runs Apr 7-12.",
        "url": "tulsapac.com",
    }

    slides = create_carousel(
        events_by_category={},
        post_type="weekday",
        date_range="April 6 - 12, 2026",
        events_by_day=events_by_day,
        featured_event=featured,
    )

    output = os.path.join("docs", "images", "weekly")
    paths = save_carousel(slides, output)
    print(f"Generated {len(paths)} slides:")
    for p in paths:
        print(f"  {os.path.basename(p)}")
