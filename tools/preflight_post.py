"""
Pre-post preflight for the Tulsa Gays weekly carousel.

HARD GATE that must pass before any Monday post goes out. It verifies the
generated slides against the owner's rules and catches the failures that broke
past weeks:

  EVENTS    - Event(s) of the Week present; manual override honored; no
              service/never-feature event in any featured top-3; everything
              in the current Mon-Sun week.
  TEXT      - No overlapping/overflowing slide text (reads layout_report.json
              emitted by image_maker during render).
  VOICE     - Descriptions are present, in-voice (sassy, encouraging, no AI
              tells, no em dashes, no raw scraper junk). EOTW copy held to a
              higher bar (substantive + second-person "get off the couch" voice).
  LINKS     - Featured event URLs are well-formed; EOTW links reachable.

Usage:
    python tools/preflight_post.py [WEEK_KEY]      # defaults to current week
Exit code 0 = safe to post. Exit code 1 = BLOCKED (see printed report +
preflight_status.json in the week's posts dir).
"""
import json
import os
import re
import sys
from datetime import date, datetime

# Windows scheduled tasks / cp1252 consoles can't encode the emoji and special
# chars that appear in event names and report lines. Without this, the report
# print() raises UnicodeEncodeError and crashes the whole gate (and any caller
# such as post_weekly.py) instead of returning a clean pass/fail. errors=replace
# keeps the gate alive on any console.
for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

_this = os.path.dirname(os.path.abspath(__file__))
_root = os.path.dirname(_this)
if _root not in sys.path:
    sys.path.insert(0, _root)

import config  # noqa: E402

# ── Voice policy (the rules, in code) ──────────────────────────────────────
BANNED_PHRASES = [
    "vibrant community", "safe space", "don't miss out", "dont miss out",
    "something for everyone", "whether you're", "whether you are",
    "nestled", "look no further", "let yourself feel things",
    "come one come all", "fun for all ages",
    # Flat motivational filler (the owner 2026-06-17: "wasted space", "too generic").
    "make sure to go", "make sure you go", "actually go", "be sure to go",
    "put this on your calendar", "put it on your calendar",
    "you will thank yourself", "zero excuses", "no excuses not to",
    "you'll only know that if you show up", "your people, and",
]
ARTIFACT_PATTERNS = [
    re.compile(r"^\s*\w+\s+\d{1,2},\s*\d{4}\s*\|"),     # "June 5, 2026 | 6:00 pm ..."
    re.compile(r"we are thrilled to share", re.I),
    re.compile(r"\bwellness room\b", re.I),
    re.compile(r"<[a-z/][^>]*>"),                        # stray HTML
    re.compile(r"\bticket options may be available\b", re.I),
]
VOICE_MARKERS = ("you", "your", "honey", "baby", "sweetheart", "girl",
                 "darling", "go ", "get ")  # second-person / encouraging cues

# Signatures of TEMPLATED / fallback copy (rule-based templates + dedupe pool
# openers). On a FEATURED slide these read as filler, not the hand-written
# RuPaul x Dolly voice — flag them (warning) so the Monday voice-pass rewrites
# them. Not a hard block (dedupe already guarantees uniqueness); a quality nudge.
TEMPLATE_SIGNATURES = [
    "put this on your calendar and actually go",
    "the people in that room are your people",
    "arrive before it starts. find a spot",
    "clear your calendar, because",
    "here is your permission slip",
    "nobody ever regretted going to",
    "if you do one thing this week",
    "is calling and the answer is yes",
    "do future-you a favor",
    "treat yourself to",
    "stop scrolling and go be among your people",
    # Retired 2026-07-06 dedupe pool (the owner: name-plus-vibes filler that says
    # nothing about the event; W28 shipped "main-character energy" on 3 slides).
    "has main-character energy",
    "gets you off the couch",
    "is where the fun ones will be",
    "let the night do something unexpected",
    "a soft yes that turns into",
    "your sign to put on something cute",
    "proof that leaving the house was the right move",
    "where the good trouble starts",
]


def _bank_signatures():
    """Distinctive opening fragments of the rule-based _VOICE_BANK variants, so
    preflight can RECOGNIZE floor copy on a slide (the old signature list only
    knew the retired dedupe pool, so current rule-based copy sailed through).
    Cached; degrades to empty on any import problem."""
    global _BANK_SIG_CACHE
    try:
        return _BANK_SIG_CACHE
    except NameError:
        pass
    sigs = []
    try:
        from content.generator import _VOICE_BANK
        for _cat, _lines in _VOICE_BANK.items():
            for _l in _lines:
                frag = " ".join((_l or "").lower().split())[:45]
                if len(frag) > 20:
                    sigs.append(frag)
    except Exception:
        sigs = []
    _BANK_SIG_CACHE = sigs
    return sigs


def _looks_templated(text):
    low = " ".join((text or "").strip().lower().split())
    if any(sig in low for sig in TEMPLATE_SIGNATURES):
        return True
    # Rule-based floor copy: a bank variant appears verbatim (rule enrich returns
    # bank text, sometimes with a grounded clause prepended/appended).
    return any(sig in low for sig in _bank_signatures())

# ── Anonymity policy ────────────────────────────────────────────────────────
# The account is ANONYMOUS — nothing posted may reveal who runs it. Block any
# operator name or "I run this account" style self-identification.
# Hard block: full operator names + handles (unambiguous identity leaks).
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import identity_terms as _idt  # noqa: E402  (the words, stored encoded)
IDENTITY_TERMS_HARD = _idt.HARD
# Soft (warn + eyeball): standalone first names / surname — could be a real
# performer ("scavenger hunt", a DJ with the same first name), so warn rather than block.
IDENTITY_TERMS_SOFT = _idt.SOFT
# Real Tulsa venues/events whose OWN NAME contains a soft identity term. These
# are verified public places, not the operator, so the soft warning is pure
# noise on them and buries the warnings that matter. Only the SOFT list is
# suppressed here — IDENTITY_TERMS_HARD and OPERATOR_PHRASES are never masked,
# so a genuine leak (the full name, "I run this") still blocks even inside one of
# these strings. Add a venue ONLY after verifying it exists (The Hunt Club:
# 224 N Main St, Tulsa — confirmed on downtowntulsa.com 2026-08-10).
IDENTITY_SOFT_ALLOWLIST = [
    "the hunt club",
    "scavenger hunt",
    "house hunt",
]
OPERATOR_PHRASES = [
    "i run this", "i run the", "i created this", "i started this", "i curate",
    "my account", "account is run by", "run by me", "founder of this",
    "i'm the organizer", "i am the organizer", "i'm the admin", "dm me",
    "message me personally", "reach out to me", "the person behind",
    "who runs this", "my name is", "i manage this", "i'm the one behind",
]


def _word(term, low):
    return re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", low) is not None


def _check_anonymity(text, where, errors, warnings):
    """Flag anything that could reveal the operator's identity (account is anonymous)."""
    if not text:
        return
    low = text.lower()
    for term in IDENTITY_TERMS_HARD:
        if term in low:
            errors.append(f"[anonymity] {where} reveals operator identity '{term}' — account MUST stay anonymous")
    for phrase in OPERATOR_PHRASES:
        if phrase in low:
            errors.append(f"[anonymity] {where} self-identifies the operator ('{phrase}') — account MUST stay anonymous")
    # Blank out known real-venue names before the soft scan so a legitimate
    # venue ("The Hunt Club") stops crying wolf every week. The hard checks
    # above already ran against the UNMASKED text.
    soft_low = low
    for allowed in IDENTITY_SOFT_ALLOWLIST:
        soft_low = soft_low.replace(allowed, " ")
    for term in IDENTITY_TERMS_SOFT:
        if _word(term, soft_low):
            warnings.append(f"[anonymity] {where} contains '{term}' — verify it's a real event detail, not the operator")


def _week_range(week_key):
    try:
        y, w = week_key.split("-W")
        monday = date.fromisocalendar(int(y), int(w), 1)
        return monday, date.fromisocalendar(int(y), int(w), 7)
    except Exception:
        today = date.today()
        mon = today.fromordinal(today.toordinal() - today.weekday())
        return mon, date.fromordinal(mon.toordinal() + 6)


_DAYNAMES = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "weds": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
# "Mon 9/8" / "Tues 9/9," / "Thurs 9/10"
_DN_SLASH = re.compile(
    r"\b(" + "|".join(sorted(_DAYNAMES, key=len, reverse=True)) + r")\b\.?,?\s+(\d{1,2})/(\d{1,2})\b",
    re.IGNORECASE)
# "Friday, Sept 11" / "Sat Oct 4"
_DN_MONTH = re.compile(
    r"\b(" + "|".join(sorted(_DAYNAMES, key=len, reverse=True)) + r")\b\.?,?\s+(" +
    "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\s+(\d{1,2})\b",
    re.IGNORECASE)


_DAY_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_DAY_SHORT = ["Mon", "Tues", "Wed", "Thurs", "Fri", "Sat", "Sun"]


def _near_week(week_key, month, day):
    """The date a bare "1/3" means in this week's caption: the one closest to the week. The year used to be the
    Monday's, so 2026-W53's "Sunday 1/3" (2027) was read as 2026 and "corrected" to Saturday (2026-12-28)."""
    monday = _week_range(week_key)[0]
    monday = monday.date() if hasattr(monday, "date") else monday
    days = []
    for y in (monday.year - 1, monday.year, monday.year + 1):
        try:
            days.append(date(y, month, day))
        except ValueError:
            continue
    if not days:
        raise ValueError("no such day")
    return min(days, key=lambda d: abs((d - monday).days))


def correct_daynames(text, week_key):
    """-> (text, fixes). Rewrite a caption's day name to match the date next to
    it, using the same patterns _check_daynames blocks on (2026-10-27).

    The date is the trustworthy half: it comes from the event record, while the
    caption model works the weekday out itself (W37 "Mon 9/8" for a Tuesday; the
    W44 replay "Thurs 10/30" for a Friday). main.py runs this on every generated
    caption, so a wrong day name is fixed before the gate ever sees it."""
    if not text:
        return text, []
    try:
        year = _week_range(week_key)[0].year
    except Exception:
        return text, []
    fixes = []

    def _swap(m, said, actual):
        real = actual.weekday()
        if real == _DAYNAMES[said.lower()]:
            return m.group(0)
        new = _DAY_FULL[real] if len(said) >= 6 else (_DAY_SHORT[real] if len(said) > 3 else _DAY_FULL[real][:3])
        if said.isupper():
            new = new.upper()
        elif said.islower():
            new = new.lower()
        fixes.append(f"{said} -> {new} ({m.group(0).strip()})")
        return new + m.group(0)[len(said):]

    def _slash(m):
        try:
            return _swap(m, m.group(1), _near_week(week_key, int(m.group(2)), int(m.group(3))))
        except ValueError:
            return m.group(0)

    def _month(m):
        try:
            return _swap(m, m.group(1), _near_week(week_key, _MONTHS[m.group(2).lower()], int(m.group(3))))
        except (ValueError, KeyError):
            return m.group(0)

    text = _DN_SLASH.sub(_slash, text)
    text = _DN_MONTH.sub(_month, text)
    return text, fixes


def _check_caption_voice(cap, where, events, errors, warnings):
    """HARD BLOCK a caption that does not sound like the slides. 2026-12-28: "so uhh who's free Dec 28 -
    Jan 03??" went live because nothing read the caption for voice; 29 of the year's 30 weekly captions
    would have been stopped here. The writer runs the same check first, so this should never fire."""
    try:
        from content.caption_voice import problems
        found = problems(cap, events)
    except Exception as e:
        warnings.append(f"[caption-voice] check did not run ({e})")
        return
    errors.extend(f"[caption-voice] {where} {p}" for p in found)


def _check_daynames(text, week_key, where, errors, warnings):
    """HARD BLOCK a caption whose weekday label disagrees with its own date.

    Added 2026-09-07. The W37 deck shipped preflight with 0 errors while saying
    "Tulsa Area Prime Timers, Mon 9/8" (9/8 was a Tuesday) and "HotMess Kickball,
    Tues 9/9" (a Wednesday). The scraped source data had both dates right; the
    caption's day names were a day early. Nothing in the pipeline compared the
    two, so a reader planning by day name would have shown up on the wrong day.

    Every other date check here validates the EVENT RECORDS. This one validates
    the prose a human actually reads, which is the only thing the audience sees.
    """
    if not text:
        return
    try:
        monday, _sunday = _week_range(week_key)
        year = monday.year
    except Exception:
        return

    def _flag(said, real, datestr, snippet):
        errors.append(
            f"[dayname] {where} says '{said} {datestr}' but {datestr} is a {real}. "
            f"Fix the day name or the date: ...{snippet}...")

    for m in _DN_SLASH.finditer(text):
        said, mm, dd = m.group(1).lower(), int(m.group(2)), int(m.group(3))
        try:
            actual = _near_week(week_key, mm, dd)
        except ValueError:
            continue
        if actual.weekday() != _DAYNAMES[said]:
            _flag(m.group(1), actual.strftime("%A"), f"{mm}/{dd}",
                  text[max(0, m.start() - 40):m.end() + 20].replace("\n", " "))

    for m in _DN_MONTH.finditer(text):
        said, mon_s, dd = m.group(1).lower(), m.group(2).lower(), int(m.group(3))
        try:
            actual = _near_week(week_key, _MONTHS[mon_s], dd)
        except (ValueError, KeyError):
            continue
        if actual.weekday() != _DAYNAMES[said]:
            _flag(m.group(1), actual.strftime("%A"), f"{m.group(2)} {dd}",
                  text[max(0, m.start() - 40):m.end() + 20].replace("\n", " "))


def _check_desc(ev, errors, warnings, is_eotw=False, posted=True, page=False):
    # "page" = the deck was drawn from the home page's list (tools/page_deck.py): its short copy is one sentence checked
    # against the event's own page, so a short one is not a thin one, and the long copy is only on the website: warnings.
    # "posted" = this event appears on a carousel slide (featured) or is an EOTW,
    # i.e. it actually goes out in the FB/IG post. Website-only filler events
    # (scraped civic/community items that only populate the full site list, never
    # a slide) are gated leniently: their copy gaps are WARNINGS, not hard blocks,
    # so a thin farmers-market listing can't stop the whole week's post. Anonymity
    # and harness-leak leaks are STILL hard-gated for every event in the dedicated
    # loops below — those protect the published site too, not just the slides.
    sink = errors if posted else warnings
    name = ev.get("name", "?")
    short = (ev.get("description") or "").strip()
    longd = (ev.get("website_description") or "").strip()
    tag = "EOTW" if is_eotw else "event"
    # SHORT description is rendered onto the carousel slide -> it IS posted to
    # FB/IG, so hard-gate it for slide/EOTW events.
    if not short:
        sink.append(f"[desc] {tag} '{name}' has NO short description")
    # LONG (website_description) only ever appears on the website, never in the
    # FB/IG post. Gate only what's posted: hard-block a missing long desc only
    # for the EOTW hero (held to a high bar); everyone else is a warning.
    if not longd:
        (errors if is_eotw and not page else warnings).append(
            f"[desc] {tag} '{name}' has NO website (long) description")
    for field, txt in (("short", short), ("long", longd)):
        low = txt.lower()
        if "—" in txt or " - - " in txt:
            sink.append(f"[voice] {tag} '{name}' {field} contains an em dash")
        for p in BANNED_PHRASES:
            if p in low:
                sink.append(f"[voice] {tag} '{name}' {field} uses banned phrase '{p}'")
        for rx in ARTIFACT_PATTERNS:
            if rx.search(txt):
                sink.append(f"[voice] {tag} '{name}' {field} looks like raw scraper text / junk")
                break
    # Voice-quality nudge: a posted (slide/EOTW) event leaning on templated
    # fallback copy should be rewritten by the Monday voice-pass.
    if posted and _looks_templated(short):
        warnings.append(f"[voice-quality] {tag} '{name}' uses templated/fallback copy "
                        f"— rewrite in the RuPaul x Dolly voice (Monday STEP 2.1)")
    # Rung 4: channel length contracts (slide-safe short, substantive EOTW long).
    if posted:
        try:
            from tools.channel_copy import contract_violations
            for v in contract_violations(ev, is_eotw=is_eotw):
                warnings.append(f"[channel-contract] {v}")
        except Exception:
            pass
    if len(short) > 240:
        warnings.append(f"[voice] {tag} '{name}' short desc is {len(short)} chars (long for a slide)")
    if is_eotw:
        thin = warnings if page else errors
        if len(short) < 50:
            thin.append(f"[voice] EOTW '{name}' short desc too thin ({len(short)} chars) — needs real sass")
        if len(longd) < 200:
            thin.append(f"[voice] EOTW '{name}' long desc too thin ({len(longd)} chars)")
        if not any(m in short.lower() for m in VOICE_MARKERS):
            warnings.append(f"[voice] EOTW '{name}' short desc lacks an encouraging/second-person hook")


def run(week_key=None):
    week_key = week_key or config.current_week_key()
    post_dir = os.path.join(config.DATA_DIR, "posts", week_key)
    errors, warnings = [], []

    manifest_path = os.path.join(post_dir, "slide_manifest.json")
    if not os.path.exists(manifest_path):
        errors.append(f"[setup] No slide_manifest.json in {post_dir} — run generate first")
        return _finish(week_key, post_dir, errors, warnings)
    manifest = json.load(open(manifest_path, encoding="utf-8"))

    monday, sunday = _week_range(week_key)
    eotw = manifest.get("eotw", [])
    featured_by_day = manifest.get("featured_by_day", {})
    all_shown = manifest.get("all_shown", [])
    page_deck = manifest.get("drawn_from") == "homepage"

    # ── EVENTS ──────────────────────────────────────────────────────────
    if not eotw:
        errors.append("[events] No Event(s) of the Week selected")
    for m in manifest.get("manual_eotw_keys", []):
        frag = (m.get("match") or "").lower()
        # a cover that names the week's specials keeps its pins there: any card on it counts (2026-12-30)
        if frag and not any(frag in (e.get("name") or "").lower() for e in eotw + (manifest.get("cover_specials") or [])):
            errors.append(f"[events] manual EOTW '{frag}' was pinned but is not in the cover EOTW set")

    # WEEKLY BAR NIGHT AS EVENT OF THE WEEK (the owner 2026-12-23: "try not to
    # make bar events that happen every week the event of the week. that's not
    # special at all."). W52 shipped DRAGNIFICENT, a show listed in 4 of the
    # last 4 weeks, and tools/eotw_replay.py --check had already flagged it; no
    # gate ran that check before posting. An auto-picked weekly bar night is a
    # BLOCK when the current selector would pick something else from the same
    # week (the deck was built by older logic, or by hand); it is only a WARN
    # when the selector itself has nothing better (a thin week keeps a hero).
    try:
        import eotw_selector as _es
        _pins = bool(manifest.get("manual_eotw_keys"))
        _fresh = _es.Freshness.for_week(week_key)
        _wb = [e for e in eotw if not _pins and _es.is_weekly_bar(e, _fresh)]
        if _wb:
            _rows = []
            _ap = os.path.join(config.DATA_DIR, "events", f"{week_key}_all.json")
            if os.path.exists(_ap):
                _raw = json.load(open(_ap, encoding="utf-8"))
                _rows = [r for r in (_raw.get("events") if isinstance(_raw, dict) else _raw) or []
                         if isinstance(r, dict) and _es._in_week(r, week_key)]
            try:
                from tools.truth_status import load as _tload
                _conf = _tload(week_key).featurable
            except Exception:
                _conf = None
            # Judged as a regenerate would pick NOW (real today), so a mid-week
            # refresh is never blocked by a special that already happened.
            _now = _es.select_eotw_list(_rows, week_key=week_key, confirmed=_conf, fresh=_fresh) if _rows else []
            _better = [p for p in _now if not _es.is_weekly_bar(p, _fresh)]
            for e in _wb:
                _why = _fresh.info(e)["reason"]
                if _better:
                    errors.append(
                        f"[events] Event of the Week '{e.get('name')}' is a weekly bar night ({_why}); "
                        f"the selector picks '{_better[0].get('name')}' from this week instead. "
                        f"Regenerate the deck (main.py generate) so the cover leads with it.")
                else:
                    warnings.append(
                        f"[events] Event of the Week '{e.get('name')}' is a weekly bar night ({_why}); "
                        f"nothing else this week qualified, so it stays as the last resort.")
    except Exception as _wbe:
        warnings.append(f"[events] weekly-bar EOTW check could not run ({_wbe})")

    # A REGULAR NIGHT OVER A SPECIAL (the owner 2026-12-30: "highlight special events first and foremost ... then just
    # fill in the gaps with any repeating events"). Hard block, unless the week is pinned by hand.
    try:
        from tools.specials import lead_problems as _lead_problems
        _pinned = [(e.get("name"), e.get("date")) for e in eotw] if manifest.get("manual_eotw_keys") else []
        errors += _lead_problems(week_key, featured_by_day, pinned=_pinned)
    except Exception as _spe:
        errors.append(f"[events] the specials check could not run ({_spe})")

    # FINAL DECK REVIEW — rule layer (the owner 2026-07-08/09). One shared
    # implementation in tools/final_deck_review.py, re-run LIVE on every gate
    # check so a signal added after Monday's generate still retroactively
    # protects the deck (W28 shipped "(Cancelled) Clothing Swap!" + the same
    # Elote brunch twice because this gate trusted flags persisted at scrape
    # time). Covers: cancelled/never-feature in featured+EOTW, duplicate
    # events in the featured 3 AND the full shown list, recurring-over-one-off
    # warnings. An import failure is a BLOCK, not a silent skip — this layer
    # replaced the inline checks, so losing it would mean losing the gate.
    try:
        try:
            from tools.final_deck_review import deterministic_pass as _fdr_pass
        except ImportError:
            from final_deck_review import deterministic_pass as _fdr_pass  # run from tools/
        _fe, _fw = _fdr_pass(manifest)
        errors.extend(_fe)
        warnings.extend(_fw)
    except Exception as _e:
        errors.append(f"[final] final deck review rule layer failed to run ({_e}) — fix tools/final_deck_review.py before posting")

    # LLM-editor findings persisted by the generate-time final review run.
    _fr_path = os.path.join(post_dir, "final_review.json")
    if not os.path.exists(_fr_path):
        warnings.append("[final] no final_review.json — run tools/final_deck_review.py for the LLM editor pass")
    else:
        try:
            _fr = json.load(open(_fr_path, encoding="utf-8"))
            _mt = _fr.get("manifest_mtime")
            if _mt and abs(_mt - os.path.getmtime(manifest_path)) > 1:
                warnings.append("[final] final_review.json is STALE (deck regenerated since) — re-run tools/final_deck_review.py")
            else:
                for _line in _fr.get("errors", []):
                    if _line.startswith("[final-llm]") and _line not in errors:
                        errors.append(_line)
                for _line in _fr.get("warnings", []):
                    if _line.startswith("[final-llm]") and _line not in warnings:
                        warnings.append(_line)
        except Exception:
            warnings.append("[final] final_review.json unreadable — re-run tools/final_deck_review.py")

    featured_all = []
    for day, evs in featured_by_day.items():
        # HARD RULE (the owner): every day must have at least 3 featured events.
        if len(evs) < 3:
            errors.append(f"[events] {day} has only {len(evs)} featured event(s) — HARD RULE requires >=3 per day (fix scrape supply)")
        if len(evs) > 3:
            warnings.append(f"[events] {day} has {len(evs)} featured (>3)")
        for e in evs:
            featured_all.append(e)
            # Quality guards (insurance behind tools/clean_event_data.py): a
            # featured event is on a slide, so flag artifacts that should have
            # been cleaned. Warnings, not blocks, so they never death-spiral.
            _nm = e.get("name", "")
            if "—" in _nm or "–" in _nm:
                warnings.append(f"[quality] featured '{_nm}' title still has an em dash — run clean_event_data.py")
            _u = (e.get("url") or "")
            if re.search(r"google\.[a-z.]+/search|bing\.com/search|/search\?", _u, re.I):
                warnings.append(f"[quality] featured '{_nm}' has a placeholder search URL — run clean_event_data.py")
            d = e.get("date", "")
            try:
                dd = datetime.strptime(d, "%Y-%m-%d").date()
                if not (monday <= dd <= sunday):
                    errors.append(f"[events] {day} features out-of-week event '{e.get('name')}' ({d})")
            except Exception:
                errors.append(f"[events] featured event '{e.get('name')}' has bad/missing date '{d}'")

    # The cover names the week's specials (2026-12-30), so each of them is held to what a day's picks are held to: inside the week,
    # confirmed by its source, not called off. They are nearly always that day's pick already; the ones that aren't are added here.
    _known = {(e.get("name"), e.get("date")) for e in featured_all}
    for _c in manifest.get("cover_specials") or []:
        try:
            _ok = monday <= datetime.strptime(_c.get("date") or "", "%Y-%m-%d").date() <= sunday
        except ValueError:
            _ok = False
        if not _ok:
            errors.append(f"[events] the cover names '{_c.get('name')}' ({_c.get('date')}), which is not in this week")
        if (_c.get("name"), _c.get("date")) not in _known:
            featured_all.append(next((e for e in all_shown if (e.get("name"), e.get("date")) == (_c.get("name"), _c.get("date"))), _c))

    if featured_all:
        gay = sum(1 for e in featured_all if e.get("flamingo", 0) >= 4 or e.get("lgbtq_relevant"))
        pct = gay / len(featured_all)
        if pct < 0.60:
            warnings.append(f"[events] only {pct:.0%} of featured events are clearly LGBTQ (target >=60%)")

    # ── VENUE STALENESS (the "wrong venue shipped" class) ──────────────────
    # Recurring events whose location rotates month to month (Queer Women's
    # Collective, etc.) cannot carry a trustworthy hardcoded/scraped venue.
    # data/venue_overrides.json lists those names in `venue_varies`; each month
    # an `overrides` entry supplies the real venue. Featuring such an event with
    # NO confirmed venue for this month is a hard block -- that is exactly how the
    # stale Equality Center venue went out. Resurfaced-ledger venues get eyeballed.
    try:
        from scraper.venue_overrides import (load_venue_varies, has_override_for,
                                              override_venue_mismatch)
        _varies = load_venue_varies()
        for e in eotw + featured_all:
            nm = e.get("name", "?")
            low = nm.lower()
            d = e.get("date", "")
            # OUTCOME CHECK (2026-08-03): an override EXISTING is not the same as the
            # deck USING it. Overrides are applied during scrape; a per-week deck built
            # before the override was added keeps the stale venue while this gate goes
            # green. That nearly shipped "Equality Center, 5:00 PM" for W32 when the
            # confirmed venue was "The Starlite Bar, 5:30 PM". Verify the rendered
            # value, not just the precondition.
            _mm = override_venue_mismatch(e)
            if _mm:
                errors.append(
                    f"[venue] featured/EOTW '{nm}' carries venue '{_mm[1]}' but the CONFIRMED "
                    f"override for {d} is '{_mm[0]}' -- the deck was built before the override "
                    f"was added. Re-apply overrides to data/events/<week>_all.json and regenerate "
                    f"before posting (do NOT just re-run preflight)")
            elif any(v in low for v in _varies) and not has_override_for(nm, d):
                # The check is scoped by the EVENT's month (has_override_for reads
                # d[:7]); the message must name that month too. It used to print the
                # post's Monday month, so W49 (Mon Nov 30, events in December) said
                # "no confirmed venue for 2026-11" and invited a fake November entry
                # that could never clear the block (2026-11-30).
                _ev_month = d[:7] if re.match(r"^\d{4}-\d{2}", d or "") else monday.strftime('%Y-%m')
                errors.append(
                    f"[venue] featured/EOTW '{nm}' rotates venue monthly and has NO confirmed "
                    f"venue for {_ev_month} (the event's month, {d or 'no date'}) -- add an entry "
                    f"to data/venue_overrides.json (match + month + venue) before posting (its "
                    f"scraped venue is likely stale)")
            elif e.get("resurfaced_from_upcoming") or e.get("from_upcoming_ledger"):
                warnings.append(
                    f"[venue] featured '{nm}' was resurfaced from the upcoming ledger; its venue "
                    f"'{(e.get('venue') or '').strip() or '(blank)'}' may be weeks old -- confirm it's correct")
    except Exception as _ve:
        warnings.append(f"[venue] venue-staleness check failed: {_ve}")

    # ── VENUE SELF-CONTRADICTION (added 2026-08-04) ─────────────────────────
    # The slide is ONE claim. If an event's own title or copy names a venue and
    # the venue line under it names a different building, the slide is wrong no
    # matter which half is right -- and a reader trusts the address.
    #
    # W32 shipped exactly this on the CAROUSEL COVER: title "Homo Hotel Happy
    # Hour at Courtyard Downtown" over "@ Dennis R. Neill Equality Center,
    # 621 E 4th St". Every other venue gate passed, because each checked the
    # venue field against an EXTERNAL source; none checked the slide against
    # ITSELF. This one needs no source of truth, so it can never be stale.
    try:
        from scraper.runner import _same_venue_place, _venue_place_tokens

        # "... at Courtyard Downtown" / "... @ The Starlite" / "takes over the
        # Courtyard Downtown" / "lands at the Campbell Hotel"
        _hint_res = [
            re.compile(r"\b(?:at|@)\s+([A-Z][\w'&.\- ]{2,40})", re.U),
            re.compile(r"\b(?:takes over|lands at|moves to|is at)\s+(?:the\s+)?([A-Z][\w'&.\- ]{2,40})", re.I | re.U),
        ]

        # Only a hint that names a venue KNOWN to this week counts as a venue
        # claim. "at Courtyard Downtown" matters because Courtyard is a real
        # venue somewhere in the week's data; "at The Sunday Showdown" (an event
        # name) and other incidental capitalized phrases must not fire the gate.
        #
        # CRITICAL: the vocabulary is built from the RAW week file + the
        # confirmed overrides, NOT just the deck manifest. The W32 merge ERASED
        # 'Courtyard' from every manifest venue field (that was the bug) -- a
        # vocabulary drawn only from the manifest can't vouch for the very venue
        # the merge destroyed, and the gate would go quiet exactly when needed.
        _known_venue_tokens = set()
        for _ke in eotw + featured_all + (all_shown or []):
            _known_venue_tokens |= _venue_place_tokens(_ke.get("venue") or "")
        try:
            _rawp = os.path.join(config.DATA_DIR, "events", f"{week_key}_all.json")
            with open(_rawp, "r", encoding="utf-8") as _rf:
                _rawdoc = json.load(_rf)
            for _re_ in (_rawdoc.get("events", _rawdoc) if isinstance(_rawdoc, (dict, list)) else []):
                if isinstance(_re_, dict):
                    _known_venue_tokens |= _venue_place_tokens(_re_.get("venue") or "")
        except Exception:
            pass
        try:
            from scraper.venue_overrides import _load_doc as _vo_doc
            for _ov in _vo_doc().get("overrides", []):
                _known_venue_tokens |= _venue_place_tokens(_ov.get("venue") or "")
        except Exception:
            pass

        for e in eotw + featured_all:
            nm = e.get("name", "?")
            ven = (e.get("venue") or "").strip()
            if not ven:
                continue
            vtok = _venue_place_tokens(ven)
            if not vtok:
                continue

            # A duplicate-merge that refused to relocate the venue leaves this.
            for _conf in (e.get("venue_conflict") or []):
                errors.append(
                    f"[venue] featured/EOTW '{nm}' merged with a duplicate carrying a DIFFERENT "
                    f"venue: kept '{ven}', conflicting '{_conf}'. Two sources disagree on where "
                    f"this event is -- confirm against the organizer's own listing and set a "
                    f"data/venue_overrides.json entry before posting")

            for _field, _text in (("title", nm), ("copy", e.get("description") or "")):
                for _re in _hint_res:
                    for _m in _re.finditer(_text):
                        htok = _venue_place_tokens(_m.group(1))
                        if not htok:
                            continue
                        # The phrase must name a venue this deck actually knows,
                        # otherwise it's an event name / turn of phrase, not a claim.
                        if not (htok & _known_venue_tokens):
                            continue
                        # A venue claim that shares nothing with the event's own
                        # venue line = the slide contradicts itself.
                        if not _same_venue_place(_m.group(1), ven):
                            errors.append(
                                f"[venue] featured/EOTW '{nm}' CONTRADICTS ITSELF: its {_field} says "
                                f"'{_m.group(1).strip()}' but its venue line says '{ven}'. One of the two "
                                f"is wrong and the address is what readers act on. Fix the event record "
                                f"(confirm against the organizer's own listing) and regenerate -- do NOT "
                                f"just re-run preflight")
                            break
    except Exception as _vc:
        warnings.append(f"[venue] venue self-contradiction check failed: {_vc}")

    # ── RECURRING EVENT VERIFICATION (still happening? still here?) ─────────
    # Every recurring event carries a confirmation freshness clock (ledger:
    # data/recurring_confirmations.json, refreshed by scraper/recurring_verify
    # each scrape). TIERED: a FEATURED recurring event that's merely stale
    # (>stale_after_days since last confirmed) WARNS; one unconfirmed past
    # block_after_days (default 180d) is BLOCKED from being featured -- it can
    # still sit in the website list, but it won't headline a slide unverified.
    try:
        from scraper.recurring_verify import load_ledger, lookup_tier
        _rled = load_ledger()
        _rtoday = date.today().isoformat()
        for e in eotw + featured_all:
            nm = e.get("name", "?")
            is_tracked, tier, days, entry = lookup_tier(nm, _rtoday, _rled)
            if not is_tracked:
                continue
            _lv = (entry or {}).get("last_verified") or "never"
            _vv = (entry or {}).get("verified_venue") or (e.get("venue") or "").strip() or "(blank)"
            if tier == "expired":
                errors.append(
                    f"[recurring] featured/EOTW '{nm}' has NOT been confirmed (still happening + "
                    f"venue still '{_vv}') since {_lv} -- past the {_rled.get('block_after_days', 180)}-day "
                    f"limit. Confirm it in data/recurring_confirmations.json (or set status dead/paused) "
                    f"before featuring it")
            elif tier == "stale":
                warnings.append(
                    f"[recurring] featured '{nm}' last confirmed {_lv} ({days}d ago) -- verify it still "
                    f"runs and is still at '{_vv}', then stamp data/recurring_confirmations.json")
            _conf = (entry or {}).get("pending_venue_conflict")
            if _conf:
                warnings.append(
                    f"[recurring] featured '{nm}' may have MOVED: a live scrape shows "
                    f"'{_conf.get('live_venue')}' ({_conf.get('source')}) vs known "
                    f"'{_conf.get('known_venue')}' -- confirm the venue before posting "
                    f"(stamp data/recurring_confirmations.json to resolve)")
    except Exception as _re:
        warnings.append(f"[recurring] verification check failed: {_re}")

    # ── SANITY (the W24 'Owasso city council' class of nonsense) ───────────
    # Re-apply the sanity drop rules to what is about to POST: a featured/EOTW
    # event matching a drop rule is a hard block; website-shown junk warns.
    try:
        from tools.sanity_check_events import rules_pass as _sanity_rules
        _, _dropped, _ = _sanity_rules([dict(e) for e in eotw + featured_all])
        for _e, _r in _dropped:
            errors.append(f"[sanity] featured/EOTW event is off-topic junk ({_r}): '{_e.get('name')}'")
        _, _dropped2, _ = _sanity_rules([dict(e) for e in all_shown])
        _featured_keys = {(e.get("name"), e.get("date")) for e in eotw + featured_all}
        for _e, _r in _dropped2:
            if (_e.get("name"), _e.get("date")) not in _featured_keys:
                warnings.append(f"[sanity] shown event is off-topic junk ({_r}): '{_e.get('name')}'")
        # Surface scrape-time sanity flags (implausible times, truncated names)
        for _e in eotw + featured_all:
            for _f in _e.get("sanity_flags") or []:
                warnings.append(f"[sanity] featured '{_e.get('name')}': {_f}")
    except Exception as _ex:
        warnings.append(f"[sanity] could not run sanity rules: {_ex}")
    _sanity_report = os.path.join(config.DATA_DIR, "events", f"{week_key}_sanity_report.json")
    if not os.path.exists(_sanity_report):
        warnings.append("[sanity] no sanity report for this week — "
                        "run tools/sanity_check_events.py after the scrape")

    # ── SOURCE-OF-TRUTH RE-VERIFICATION (2026-09-15) ──────────────────
    # Every gate above validates the deck against ITSELF. W38 passed preflight
    # with 0 errors and shipped a 2025 Fringe Festival as Event of the Week,
    # 39 Facebook times an hour early, 10 Meetup times five hours early and a
    # 2025 "Escandalo": the owner heard about it from the organisers.
    # tools/verify_week_truth.py re-reads every row's SOURCE and writes
    # truth_report.json. Here: a confirmed, unfixed disagreement on a
    # featured/EOTW row is a HARD BLOCK; on any other shown row a warning; a
    # missing report is a HARD BLOCK (the prep chain writes it; by hand it is
    # `python tools/verify_week_truth.py --fix`, ~3 minutes).
    _truth_path = os.path.join(post_dir, "truth_report.json")
    _fk = {(e.get("name"), e.get("date")) for e in eotw + featured_all}
    if not os.path.exists(_truth_path):
        errors.append("[truth] no truth_report.json for this week — run "
                      "`python tools/verify_week_truth.py --fix` after the scrape "
                      "(source re-verification is mandatory since 2026-09-15)")
    else:
        try:
            import time as _time
            _tr = json.load(open(_truth_path, encoding="utf-8"))
            _age_h = (_time.time() - os.path.getmtime(_truth_path)) / 3600.0
            if _age_h > 24:
                warnings.append(f"[truth] truth_report.json is {_age_h:.0f}h old — re-run verify_week_truth.py")
            # 2026-09-15 (tightened same day): a confirmed, unfixed disagreement
            # blocks on ANY row, not just featured/EOTW. The website lists every
            # row, and the owner's inbox filled with organisers of NON-featured
            # events (Ecstatic Dance, Meetup groups). Only organizer-submitted
            # rows (review_only) stay warnings: their word beats a web page.
            _n_block = 0
            for _f in _tr.get("findings", []):
                if _f.get("fixed"):
                    continue
                _line = (f"[truth] {_f.get('verdict')}: '{_f.get('name')}' {_f.get('date')} "
                         f"{_f.get('time') or ''} — {_f.get('reason')}")
                if _f.get("review_only") and (_f.get("name"), _f.get("date")) not in _fk:
                    warnings.append(_line + " (organizer-submitted: confirm with them)")
                    continue
                _where = "featured/EOTW" if (_f.get("name"), _f.get("date")) in _fk else "website row"
                errors.append(_line + f" ({_where}: re-run verify_week_truth.py --fix, or fix/drop the row)")
                _n_block += 1
            # A FEATURED or EOTW slot must be POSITIVELY confirmed: by its source
            # (truth 'confirmed') or by a recorded human check on the row
            # (human_verified with an evidence_url). "Nobody found it wrong" is
            # not enough for the cover people act on (2026-09-15: W38's corrected
            # EOTW was a Google Form link no machine could read).
            if "confirmed" not in _tr:
                errors.append("[truth] truth_report.json predates positive confirmations — re-run verify_week_truth.py")
            else:
                # ONE definition of "confirmed" (tools/truth_status.py, 2026-10-27),
                # shared with the featured picker, the EOTW pick and the healer. It
                # accepts: the truth_report "confirmed" list; human_verified with an
                # evidence_url on the row in {week}_all.json; or a recurring event
                # tracked FRESH/STALE in the recurring-confirmations ledger (matched by
                # NAME, because a live-scraped duplicate can win the merge over the
                # hardcoded `recurring` row and inherit its name without its source).
                # W40-W44 each blocked here because the picker had no idea this rule
                # existed; now both sides read it from the same place.
                from tools.truth_status import load as _truth_load
                _ts = _truth_load(week_key)
                for _k in sorted(_fk, key=lambda k: (str(k[1]), str(k[0]))):
                    if _ts.confirmed({"name": _k[0], "date": _k[1]}):
                        continue
                    errors.append(f"[truth] featured/EOTW '{_k[0]}' {_k[1]} is not confirmed by its source or a "
                                  f"recorded human check — verify it (set human_verified with evidence_url) or unfeature it")
        except Exception as _te:
            errors.append(f"[truth] truth_report.json unreadable ({_te}) — re-run verify_week_truth.py")

    # Per-row tripwires that need no network: a weekday name in the copy that
    # contradicts the row's own date (stale yearless page), and a time still
    # carrying a foreign time-zone label (the runner's tz fix did not run).
    try:
        from scraper.tz_guard import weekday_mismatch_in_text as _wd_mis, foreign_tz_label as _ftz
        _fk_all = eotw + featured_all
        _fk_set = {(e.get("name"), e.get("date")) for e in _fk_all}
        for _e in _fk_all + [x for x in all_shown if (x.get("name"), x.get("date")) not in _fk_set]:
            _is_f = (_e.get("name"), _e.get("date")) in _fk_set
            _txt = " ".join(str(_e.get(k) or "") for k in
                            ("name", "description", "website_description", "slide_description"))
            _r = _wd_mis(_txt, _e.get("date") or "")
            if _r:
                (errors if _is_f else warnings).append(
                    f"[dayname] {'featured' if _is_f else 'shown'} '{_e.get('name')}': {_r}")
            _lab = _ftz(_e.get("time") or "", _e.get("date") or "")
            if _lab:
                (errors if _is_f else warnings).append(
                    f"[tz] {'featured' if _is_f else 'shown'} '{_e.get('name')}' time '{_e.get('time')}' "
                    f"carries foreign tz label {_lab} — the hour is shifted; re-run the scrape/tz fix")
            elif re.search(r"(?<![A-Za-z])(UTC|GMT|[ECMP][SD]T)(?![A-Za-z])", _e.get("time") or ""):
                warnings.append(f"[tz] '{_e.get('name')}' time '{_e.get('time')}' still carries a tz label — normalize it")
    except Exception as _tz_e:
        warnings.append(f"[tz] tripwire skipped: {_tz_e}")

    # ── SLIDE COPY VOICE (the hero cards people actually see) ──
    # The W24 embarrassment was templated filler ON THE SLIDES. That is the
    # hard block: FEATURED + EOTW copy must be real Alicia/RuPaul/Dolly voice,
    # written in the Monday voice pass (Step 2.1), never pool filler.
    # Rule-based copy is the ACCEPTED FLOOR for the hundreds of non-featured
    # website listings (the automated pipeline does not run nested-LLM
    # enrichment over all 213), so the full-file ratio is only a warning now.
    # (Re-scoped 2026-06-15 — see feedback_tulsagays_featured_gay_first.)
    _slide_events = list(eotw) + list(featured_all)
    if _slide_events:
        # STRICT (2026-07-11, the owner: "enforce this, it's been generic and dry"):
        # a FEATURED/EOTW slide that ships templated/rule-based copy WITHOUT having
        # been run through the voice pass is the exact silent-generic failure. Hard
        # block it. The automatic voice pass (tools/voice_pass.py) marks every slide
        # it touches voice_passed=True, so LLM copy AND a deliberate rule fallback
        # both clear this gate; only un-voiced template filler trips it.
        # (a deck drawn from the page prints one sentence per pick and nothing else, so that is what is judged)
        _printed = ("slide_description",) if page_deck else ("description", "website_description")
        _silent_generic = [
            e for e in _slide_events
            if not (e.get("voice_passed") and not page_deck)
            and any(_looks_templated(e.get(f)) for f in _printed)]
        if _silent_generic:
            _names = ", ".join(f"'{e.get('name')}'" for e in _silent_generic[:6])
            errors.append(
                f"[voice] {len(_silent_generic)}/{len(_slide_events)} FEATURED/EOTW slides ship "
                f"generic/templated copy and never went through the voice pass: {_names}. "
                f"Run `python tools/voice_pass.py` (or hand-write them in the RuPaul x Dolly "
                f"voice) before posting. The slides are the hero content.")
        # Degraded-quality WARNING (not a block, so an LLM outage can't stall the
        # post): the voice pass ran but had to fall back to rule-based copy.
        _rule_fb = [e for e in _slide_events if e.get("voice_source") == "rule"]
        if _rule_fb:
            warnings.append(
                f"[voice] {len(_rule_fb)}/{len(_slide_events)} slides used the rule-based "
                f"fallback (LLM voice pass could not reach them) — copy is acceptable but not "
                f"bespoke; check the claude CLI / token if this persists.")
    try:
        _all_path = os.path.join(config.DATA_DIR, "events", f"{week_key}_all.json")
        with open(_all_path, encoding="utf-8") as _af:
            _all_data = json.load(_af)
        _all_events = _all_data.get("events", []) if isinstance(_all_data, dict) else _all_data
        if _all_events:
            _tpl = sum(
                1 for e in _all_events
                if _looks_templated(e.get("description"))
                or _looks_templated(e.get("website_description")))
            _ratio = _tpl / len(_all_events)
            if _ratio > 0.10:
                warnings.append(
                    f"[voice] {_tpl}/{len(_all_events)} ({_ratio:.0%}) website-tail descriptions are "
                    f"rule-based filler — acceptable as a floor; improve via the voice pass over time")
    except FileNotFoundError:
        warnings.append(f"[voice] no {week_key}_all.json — cannot check website copy")
    except Exception as _ve:
        warnings.append(f"[voice] website copy check failed: {_ve}")

    # ── DESCRIPTIONS / VOICE ────────────────────────────────────────────
    # "gate only what's posted": featured (slide) events + EOTW are hard-gated;
    # website-only filler events are gated as warnings (see _check_desc).
    eotw_names = {(e.get("name"), e.get("date")) for e in eotw}
    featured_names = {(e.get("name"), e.get("date")) for e in featured_all}
    for e in eotw:
        _check_desc(e, errors, warnings, is_eotw=True, posted=True, page=page_deck)
    if page_deck:
        # all_shown carries the page's titles and featured_by_day the raw ones, so the picks are checked on their own records
        featured_names |= {(e.get("shown_name"), e.get("date")) for e in featured_all}
        for e in featured_all:
            if (e.get("shown_name") or e.get("name"), e.get("date")) not in eotw_names:
                _check_desc(e, errors, warnings, is_eotw=False, posted=True, page=True)
    for e in all_shown:
        if (e.get("name"), e.get("date")) in eotw_names:
            continue
        on_slide = (e.get("name"), e.get("date")) in featured_names
        if on_slide and page_deck:
            continue
        _check_desc(e, errors, warnings, is_eotw=False, posted=on_slide)

    # ── DUPLICATE COPY (the 2026-06-08 embarrassment: 6 slides shared the same
    # "Put this on your calendar and actually go..." fallback line). A repeated
    # description on the carousel is a hard defect — block it. tools/
    # dedupe_descriptions.py resolves dups before this runs, so this is a
    # structural backstop, not the primary fix.
    def _norm(s):
        return re.sub(r"\s+", " ", (s or "").strip().lower())
    # Dedupe the posted set by event identity first, so the EOTW (which appears
    # in both `eotw` and `featured_all`) is never compared against itself.
    posted_events, _seen_ids = [], set()
    for e in list(eotw) + list(featured_all):
        _eid = (e.get("name"), e.get("date"), e.get("time"))
        if _eid in _seen_ids:
            continue
        _seen_ids.add(_eid)
        posted_events.append(e)
    for field, label in (("description", "short"), ("website_description", "long")):
        seen = {}
        for e in posted_events:
            key = _norm(e.get(field))
            if not key or len(key) < 25:
                continue
            if page_deck and seen.get(key) in (e.get("name"), e.get("shown_name")):
                continue   # the same show on two nights says the same thing
            if key in seen:
                errors.append(
                    f"[duplicate] {label} copy is reused on slides: "
                    f"'{seen[key]}' and '{e.get('name')}' share the same text "
                    f"— run tools/dedupe_descriptions.py")
            else:
                seen[key] = e.get("name")

    # ── HARNESS / INTERNAL MARKER LEAK (never let agent/system text post) ──
    HARNESS_MARKERS = [
        "SUPERVISOR_TASK_COMPLETE", "SUPERVISOR:", "system-reminder",
        "</system-reminder>", "TASK_COMPLETE", "As an AI", "I cannot",
        "assistant:", "<commentary>", "tool_use", "ANTHROPIC",
    ]
    try:
        from content.generator import CLI_FAILURE_SIGNATURES as _CLI_SIGS
    except Exception:
        _CLI_SIGS = ("spend limit", "usage limit", "raise it at", "claude.ai/settings", "api error",
                     "failed to authenticate", "session expired", "rate limit", "credit balance")

    def _scan_harness(text, where):
        if not text:
            return
        for m in HARNESS_MARKERS:
            if m.lower() in text.lower():
                errors.append(f"[harness-leak] {where} contains internal marker '{m}' — must NEVER post")
        # LLM/CLI status text saved as copy (W26 "API Error: Unable to connect";
        # W38 2026-09-15 caption "You've hit your monthly spend limit · raise it
        # at claude.ai/settings/usage", which passed this gate).
        for s in _CLI_SIGS:
            if s in text.lower():
                errors.append(f"[harness-leak] {where} contains CLI status text '{s}' — an LLM error was saved as copy")
                break
    for e in eotw + all_shown:
        _scan_harness(e.get("description", ""), f"'{e.get('name')}' short")
        _scan_harness(e.get("website_description", ""), f"'{e.get('name')}' long")
    # Captions: the Monday post is a claude-tier task that is itself told to emit
    # SUPERVISOR_TASK_COMPLETE, so that marker periodically leaks onto the END of
    # the generated caption. Hard-blocking the whole week's post on it is brittle
    # (post_weekly.py also strips markers at post time). So here we SELF-HEAL: cut
    # the trailing marker block, write the cleaned caption back, and warn. Only if
    # a marker survives the scrub (i.e. embedded mid-caption contamination, which
    # is genuinely unsafe) do we hard-error.
    import glob as _g2
    for cap_path in _g2.glob(os.path.join(post_dir, "*_post.json")):
        try:
            cdata = json.load(open(cap_path, encoding="utf-8"))
        except Exception:
            continue
        cap = cdata.get("caption")
        if not isinstance(cap, str) or not cap:
            continue
        cleaned = re.split(
            r"\s*(?:SUPERVISOR_TASK_COMPLETE|SUPERVISOR:|TASK_COMPLETE)\b.*$",
            cap, flags=re.S)[0].rstrip()
        if cleaned != cap:
            cdata["caption"] = cleaned
            try:
                json.dump(cdata, open(cap_path, "w", encoding="utf-8"),
                          ensure_ascii=False, indent=2)
                warnings.append(f"[harness-leak] caption ({os.path.basename(cap_path)}) "
                                f"had a trailing internal marker — auto-scrubbed before post")
            except Exception:
                pass
        _scan_harness(cleaned, f"caption ({os.path.basename(cap_path)})")
        # A model note posted above the real caption: W37 (2026-09-07) went out on
        # Instagram and the Page opening with "HHHH is in this week's list (event
        # #5/#9), so it leads with full hype per the rules." then a '---' line.
        # W45 (2026-11-09) shipped "Writing this week's Tulsa Gays caption, curating
        # from the real event list (...)" with no '---', so neither pattern below saw
        # it. The shared shape check from the generator now runs on the first paragraph.
        try:
            from content.generator import looks_like_model_narration as _narr
        except Exception:
            _narr = lambda _p: False
        if re.match(r"^[^\n]{0,400}\n\s*\n?\s*-{3,}\s*\n", cleaned) or re.search(
                r"\b(per the rules|as instructed|here is the caption|here's the caption|draft caption)\b",
                cleaned[:400], re.I) or _narr(cleaned.split("\n\n", 1)[0]):
            errors.append(f"[harness-leak] caption ({os.path.basename(cap_path)}) opens with a model note / "
                          f"'---' separator above the real copy: {cleaned[:90]!r}")
        # A real weekly caption points people to the site. A caption that does not
        # mention tulsagays.com is not the generated post copy (2026-09-15).
        if "tulsagays.com" not in cleaned.lower():
            errors.append(f"[caption] {os.path.basename(cap_path)} does not mention tulsagays.com — "
                          f"not real post copy (starts: {cleaned[:60]!r})")
        _check_caption_voice(cleaned, os.path.basename(cap_path), eotw + all_shown, errors, warnings)

    # ── ANONYMITY (account must never reveal who runs it) ───────────────
    for e in eotw + all_shown:
        nm = e.get("name", "?")
        _check_anonymity(e.get("description", ""), f"'{nm}' short desc", errors, warnings)
        _check_anonymity(e.get("website_description", ""), f"'{nm}' long desc", errors, warnings)
    # Scan the generated caption(s) too.
    import glob as _glob
    for cap_path in _glob.glob(os.path.join(post_dir, "*_post.json")):
        try:
            cap = json.load(open(cap_path, encoding="utf-8")).get("caption", "")
            _check_anonymity(cap, f"caption ({os.path.basename(cap_path)})", errors, warnings)
            _check_daynames(cap, week_key, f"caption ({os.path.basename(cap_path)})",
                            errors, warnings)
        except Exception:
            pass

    # ── LINKS ───────────────────────────────────────────────────────────
    for e in featured_all:
        url = (e.get("url") or "").strip()
        if url and not re.match(r"^https?://", url):
            errors.append(f"[links] '{e.get('name')}' has malformed URL: {url}")
    # A contact link glued onto a domain ("https://okeq.orgmailto:...") shipped as
    # a broken "more info" link on W38 website cards (2026-09-15). Any shown row.
    for e in eotw + all_shown:
        for u in [e.get("url")] + list(e.get("source_urls") or []):
            if re.search(r"https?://[^/\s]+(?:mailto:|tel:)", str(u or ""), re.I):
                errors.append(f"[links] '{e.get('name')}' has a contact link glued onto a domain: {u}")
                break
    # EOTW links should actually resolve (best-effort; network issues = warning).
    try:
        import requests
        for e in eotw:
            url = (e.get("url") or "").strip()
            if not url:
                warnings.append(f"[links] EOTW '{e.get('name')}' has no URL")
                continue
            try:
                r = requests.head(url, timeout=10, allow_redirects=True,
                                  headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code >= 400:
                    r = requests.get(url, timeout=10, allow_redirects=True, stream=True,
                                     headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code >= 400:
                    warnings.append(f"[links] EOTW '{e.get('name')}' URL returned {r.status_code}: {url}")
            except Exception as ex:
                warnings.append(f"[links] EOTW '{e.get('name')}' URL not reachable ({str(ex)[:50]}): {url}")
    except ImportError:
        warnings.append("[links] requests not available — skipped live link check")

    # ── FRAGMENTS AND RAW SCRAPER CHROME ────────────────────────────────
    # Added 2026-09-07 after both shipped onto the W37 Wednesday slide:
    #   "...the crowd they pull skews curious, inclusive, and."   (fragment)
    #   "If you are seeing the showtime you want to attend is SOLD OUT - Click
    #    Here to join our Wait List! ... All shows are 18+ with valid ID unless
    #    stated otherwise."                                       (website chrome)
    # The length and voice checks passed both: the fragment was long enough and
    # carried no banned phrase, and the ticketing boilerplate reads like ordinary
    # prose. Neither is a description of an event.
    # DELIBERATELY NARROW. English ends sentences with prepositions all the time
    # ("that is what these evenings are for", "how you become part of that"), and
    # a first pass at this list flagged three such lines as fragments. A gate that
    # cries wolf gets ignored, so this holds only the words that essentially never
    # close a well-formed sentence.
    _DANGLE = ("and", "or", "but", "the", "a", "an", "because", "which",
               "while", "than", "whose", "into")
    _CHROME = ("click here", "join our wait list", "you will be notified",
               "unless stated otherwise", "see website for details",
               "tickets available online", "no refunds or exchanges",
               "doors open at the time listed on your ticket",
               "read more", "learn more »", "buy tickets now", "sign up here",
               "subscribe to our newsletter", "all sales are final")
    for _e in (list(eotw) + featured_all):
        _nm = _e.get("name") or ""
        # Judge only what a READER actually sees. image_maker draws
        # `slide_description or description`, and the website shows
        # website_description; the raw scraped `description` is an input, not
        # output, so checking it directly produced a false block on Damon
        # Darling (whose slide copy was already clean).
        _fields = {"website_description": (_e.get("website_description") or "").strip()}
        _fields["slide (rendered)"] = ((_e.get("slide_description") or "").strip()
                                       or (_e.get("description") or "").strip())
        for _fld, _v in _fields.items():
            if not _v:
                continue
            _last = _v.rstrip().rstrip(".!?").split()
            if _last and _last[-1].strip(",;:").lower() in _DANGLE:
                errors.append(
                    f"[fragment] '{_nm}' {_fld} ends mid-clause on '{_last[-1]}' — "
                    f"a truncated sentence, not copy: \"...{_v[-70:]}\"")
            _hits = [c for c in _CHROME if c in _v.lower()]
            if _hits:
                errors.append(
                    f"[chrome] '{_nm}' {_fld} is raw website boilerplate, not a "
                    f"description (contains {_hits[:2]})")

    # ── A SLIDE MUST NOT CONTRADICT ITSELF ──────────────────────────────
    # Added 2026-09-07. The W37 COVER rendered "First Friday. The DoubleTree.
    # The gays." immediately below a venue line reading "@ Hilton Garden Inn
    # Tulsa South" - for Friday SEPTEMBER 11, the second Friday. Three
    # contradictions on one slide, about the owner's own event, from a hardcoded
    # description written months earlier. Every existing check passed it: the
    # copy was long enough, in voice, and carried no banned phrase. Nothing
    # compared the WORDS against the event's own date and venue fields.
    #
    # These two checks are cheap and purely factual, so they cannot nag: a
    # "first Friday" claim is checked against the day of the month, and a
    # rotating-venue event's copy is checked for a DIFFERENT venue name.
    import calendar as _cal
    _ROT_VENUE_WORDS = ("doubletree", "double tree", "campbell hotel", "aloft",
                        "courtyard", "hilton garden", "the mayo", "hyatt",
                        "marriott", "holiday inn", "equality center",
                        "tulsa artist fellowship", "starlite", "hunt club",
                        "mother road")
    for _e in (list(eotw) + featured_all):
        _nm = _e.get("name") or ""
        _dsc = " ".join(str(_e.get(k) or "") for k in
                        ("description", "website_description", "slide_description")).lower()
        _ven = (_e.get("venue") or "").lower()
        _dt = str(_e.get("date") or "")
        if not _dsc:
            continue
        # 1) "first Friday" (or first/second/third <weekday>) vs the real date.
        _m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", _dt)
        if _m and "first friday" in _dsc:
            _dayn = int(_m.group(3))
            if _dayn > 7:
                _wk = (_dayn - 1) // 7 + 1
                _ord = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}.get(_wk, f"{_wk}th")
                # Copy that NAMES the real week is not contradicting itself, it is
                # explaining a move. W37's 4H legitimately reads "Labor Day stole
                # our First Friday, so September's Homo Hotel Happy Hour moves to
                # the SECOND Friday" - flagging that would train the gate to be
                # ignored, which is worse than not having it.
                _acknowledges = (f"{_ord} friday" in _dsc
                                 or "moves to" in _dsc or "moved to" in _dsc
                                 or "not the first" in _dsc or "not first" in _dsc)
                if not _acknowledges:
                    errors.append(
                        f"[contradiction] '{_nm}' copy says 'first Friday' but the event falls on "
                        f"{_dt}, day {_dayn} — the {_ord} week of the month, and the copy never "
                        f"says so. Stale hardcoded copy.")
        # 2) A rotating-venue event whose copy names a DIFFERENT venue.
        _named = [w for w in _ROT_VENUE_WORDS if w in _dsc]
        _wrong = [w for w in _named if w not in _ven]
        if _wrong and _ven:
            errors.append(
                f"[contradiction] '{_nm}' is at '{_e.get('venue')}' but its copy names "
                f"{_wrong} — the slide contradicts its own venue line")

    # ── IS THIS DECK ACTUALLY GAY? ──────────────────────────────────────
    # Added 2026-09-07. the owner, on the W37 slides: "We're not really highlighting
    # gay events. They're like 1 and 2 stars for a lot of days, and there's nothing
    # really gay on them." The selection logic was only half the story - that
    # morning ALL NINE venue Instagram accounts returned zero posts, so the gay
    # bars contributed nothing and the ranker had only civic and cinema filler to
    # choose from. Thinness like that used to ship in silence. Surface it, and
    # name the most likely cause so the reader is not left guessing.
    try:
        import json as _json
        _thin = []
        for _day, _evs in featured_by_day.items():
            if _evs and max((_e.get("flamingo") or 0) for _e in _evs) < 4:
                _thin.append(_day)
        if _thin:
            _hint = ""
            try:
                _h = _json.load(open(os.path.join(os.path.dirname(post_dir), "..",
                                                  "ig_scrape_health.json"), encoding="utf-8"))
                if _h.get("fetch_failed") or _h.get("venues_with_posts", 1) == 0:
                    _hint = (f" — venue Instagram was DARK on the last scrape "
                             f"({_h.get('venues_with_posts')}/{_h.get('venues_attempted')} "
                             f"venues returned posts), which is almost certainly why. "
                             f"Re-run scraper/instagram_orgs.py before posting.")
            except Exception:
                pass
            warnings.append(f"[gay-density] {len(_thin)} day(s) have no featured event above "
                            f"3 flamingos ({', '.join(_thin)}){_hint}")
    except Exception:
        pass

    # ── FACEBOOK TRUTH (date + city, from Facebook itself) ──────────────
    # Added 2026-09-07. A Facebook event id is a permanent handle to Facebook's
    # own record, so we can ask it what the event's real date and city are. On
    # W37 that question found 20 wrong rows in a 47-event Facebook set: eight
    # events from 2023/2024/2025 projected onto this week, four dated months
    # away, and eight outside the Tulsa metro entirely (Puerto Vallarta, plus
    # HotMess Sports chapters in Mobile, Columbia, Charleston and Knoxville).
    # Every other layer was blind to all of it - geo_guard is a blocklist and a
    # facebook.com/events/<id> URL carries no geography, and July's stale-date
    # fix only ever covered Instagram.
    #
    # ONLY featured/EOTW slots block. A wrong event in the long tail is a website
    # bug worth a warning; a wrong event on a SLIDE is a ghost we publish. Cards
    # are cached 30 days, so this is a handful of live fetches, and an
    # unverifiable event is a warning, never a block: a Facebook outage must not
    # empty the deck. See tools/fb_event_truth.py.
    try:
        from tools.fb_event_truth import audit as _fb_audit
        _res = _fb_audit(week_key)
        _featured_keys = {(e.get("name"), e.get("date")) for e in featured_all}
        for _f in _res["findings"]:
            _where = "featured" if (_f["name"], _f["date"]) in _featured_keys else "listing"
            _line = (f"[fb-truth] {_f['verdict']} on {_where} event "
                     f"'{_f['name']}' ({_f['date']}): {_f['reason']}")
            if _f["verdict"] == "unknown" or _where != "featured":
                warnings.append(_line)
            else:
                errors.append(_line)
    except Exception as _e:
        warnings.append(f"[fb-truth] could not verify Facebook events against "
                        f"Facebook ({str(_e)[:90]}) — ghosts would not be caught this run")

    # ── TEXT OVERFLOW / OVERLAP ─────────────────────────────────────────
    layout_path = os.path.join(post_dir, "layout_report.json")
    try:
        with open(layout_path, encoding="utf-8") as lf:
            raw = lf.read().strip()
        layout = json.loads(raw) if raw else {"warnings": []}
        for w in layout.get("warnings", []):
            errors.append(f"[overlap] slide '{w.get('slide')}': {w.get('issue')}")
    except FileNotFoundError:
        warnings.append("[overlap] no layout_report.json found — cannot confirm text fit")
    except (ValueError, OSError):
        warnings.append("[overlap] layout_report.json unreadable — cannot confirm text fit")

    return _finish(week_key, post_dir, errors, warnings)


# ── HARD vs SOFT (2026-10-27) ────────────────────────────────────────────────
# Exactly ONE error class is SOFT: a featured/EOTW row that a machine could not
# positively confirm. It is "unread", not "wrong" — the wrong classes (stale year,
# foreign city, cancelled, duplicate, a source that disagrees with our date) all
# have their own HARD errors above. Everything not matched here is HARD.
#
# A SOFT-only deck still FAILS this gate by default (exit 1), so every existing
# caller keeps blocking. It passes only when the prep degrade ladder
# (task-runner/tasks/tulsagays_weekly_prep.py) has already tried auto-verify, the
# final healer round and a confirmed-only rebuild, and wrote approval_status.json
# with mode "fallback_confirmed_only" listing these exact lines in
# accepted_soft_errors. A different or extra soft line re-blocks, so a deck that
# changes after the ladder certified it cannot ride the old acceptance.
_SOFT_ERROR_RE = re.compile(
    r"^\[truth\] featured/EOTW '.*' \S* is not confirmed by its source or a recorded human check")
FALLBACK_MODE = "fallback_confirmed_only"


def is_soft_error(line: str) -> bool:
    return bool(_SOFT_ERROR_RE.match(line or ""))


def split_errors(errors):
    """-> (hard, soft)."""
    soft = [e for e in errors if is_soft_error(e)]
    return [e for e in errors if not is_soft_error(e)], soft


def _fallback_accepts(post_dir, soft) -> bool:
    try:
        with open(os.path.join(post_dir, "approval_status.json"), encoding="utf-8") as f:
            a = json.load(f)
    except Exception:
        return False
    if a.get("mode") != FALLBACK_MODE:
        return False
    return bool(soft) and set(soft) <= set(a.get("accepted_soft_errors") or [])


def _finish(week_key, post_dir, errors, warnings):
    hard, soft = split_errors(errors)
    accepted = bool(soft) and not hard and _fallback_accepts(post_dir, soft)
    if accepted:
        warnings = [f"[soft-accepted] {s} (degrade ladder: {FALLBACK_MODE})" for s in soft] + list(warnings)
        errors = []
    passed = len(errors) == 0
    status = {
        "week_key": week_key,
        "passed": passed,
        "errors": errors,
        "warnings": warnings,
        "hard_errors": hard,
        "soft_errors": soft,
        "soft_only": bool(soft) and not hard,
        "fallback_accepted": accepted,
        "checked_at": None,  # stamped by caller env if needed
    }
    try:
        os.makedirs(post_dir, exist_ok=True)
        with open(os.path.join(post_dir, "preflight_status.json"), "w", encoding="utf-8") as f:
            json.dump(status, f, indent=2, ensure_ascii=False)
    except Exception:
        pass

    print("=" * 68)
    print(f"PRE-POST PREFLIGHT - {week_key}")
    print("=" * 68)
    if errors:
        print(f"\n[X] {len(errors)} BLOCKING ERROR(S):")
        for e in errors:
            print(f"   - {e}")
    if warnings:
        print(f"\n[!] {len(warnings)} warning(s):")
        for w in warnings:
            print(f"   - {w}")
    if passed and accepted:
        print(f"\n[PASS-FALLBACK] {len(soft)} unconfirmed featured row(s) accepted by the "
              f"degrade ladder ({FALLBACK_MODE}); no HARD error.")
    elif passed:
        print(f"\n[PASS] safe to post (with {len(warnings)} warning(s) to eyeball).")
    else:
        print(f"\n[BLOCKED] fix the {len(errors)} error(s) above before posting "
              f"({len(hard)} HARD, {len(soft)} SOFT).")
    print("=" * 68)
    return passed


def _selftest_split() -> int:
    """Offline proof of the HARD/SOFT split and the fallback acceptance rule."""
    import tempfile
    soft1 = ("[truth] featured/EOTW 'TAFF 2024' 2026-10-27 is not confirmed by its source or a "
             "recorded human check — verify it (set human_verified with evidence_url) or unfeature it")
    soft2 = soft1.replace("TAFF 2024", "The Sunday Spotlight (Club Majestic & Kallaya)").replace("10-27", "11-01")
    hard = [
        "[anonymity] caption reveals operator identity 'ryan'",
        "[truth] stale_page: 'Fringe' 2026-09-18 7:00 PM — Facebook says 2025 (featured/EOTW: ...)",
        "[truth] no truth_report.json for this week — run `python tools/verify_week_truth.py --fix`",
        "[events] Sunday has only 2 featured event(s) — HARD RULE requires >=3 per day (fix scrape supply)",
        "[harness-leak] caption contains CLI status text 'You've hit your monthly spend limit'",
    ]
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("  ok   " if cond else "  FAIL ") + msg)
        ok = ok and bool(cond)

    check(is_soft_error(soft1) and is_soft_error(soft2), "unconfirmed featured rows are SOFT (apostrophes in names too)")
    check(not any(is_soft_error(h) for h in hard), "anonymity / stale page / missing report / <3 featured / CLI text are HARD")
    d = tempfile.mkdtemp(prefix="pf_split_")
    _stdout = sys.stdout
    try:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        p1 = _finish("2026-W44", d, [soft1, soft2], [])
        st1 = json.load(open(os.path.join(d, "preflight_status.json"), encoding="utf-8"))
        with open(os.path.join(d, "approval_status.json"), "w", encoding="utf-8") as f:
            json.dump({"mode": FALLBACK_MODE, "accepted_soft_errors": [soft1, soft2]}, f)
        p2 = _finish("2026-W44", d, [soft1, soft2], [])
        st2 = json.load(open(os.path.join(d, "preflight_status.json"), encoding="utf-8"))
        p3 = _finish("2026-W44", d, [soft1, soft2, hard[0]], [])
        soft3 = soft1.replace("TAFF 2024", "Some New Filler")
        p4 = _finish("2026-W44", d, [soft1, soft3], [])
        with open(os.path.join(d, "approval_status.json"), "w", encoding="utf-8") as f:
            json.dump({"accepted_soft_errors": [soft1, soft2]}, f)
        p5 = _finish("2026-W44", d, [soft1, soft2], [])
    finally:
        sys.stdout.close()
        sys.stdout = _stdout
    check(p1 is False and st1["soft_only"] is True and st1["hard_errors"] == [], "soft-only still BLOCKS by default and says soft_only")
    check(p2 is True and st2["fallback_accepted"] and st2["errors"] == [], "the ladder's certified soft list passes")
    check(p3 is False, "any HARD error blocks even under the fallback mode")
    check(p4 is False, "a soft line the ladder never certified re-blocks")
    check(p5 is False, "acceptance needs mode fallback_confirmed_only, not just a list")
    cap = ("Costume Contest both Thurs 10/30 at DVL. Round two Fri 10/31. "
           "Queer Crafters Thursday, Oct 29 at 6pm. MONDAY 10/26 movie night.")
    fixed, fx = correct_daynames(cap, "2026-W44")
    errs = []
    _check_daynames(fixed, "2026-W44", "caption", errs, [])
    check("Fri 10/30" in fixed and "Sat 10/31" in fixed and len(fx) == 2,
          f"wrong caption day names are rewritten to match the date: {fx}")
    check("Thursday, Oct 29" in fixed and "MONDAY 10/26" in fixed, "correct ones are left alone")
    check(not errs, "and the [dayname] gate passes the corrected caption")
    print("split selftest OK" if ok else "split selftest FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest-split" in sys.argv:
        sys.exit(_selftest_split())
    wk = sys.argv[1] if len(sys.argv) > 1 else None
    sys.exit(0 if run(wk) else 1)
