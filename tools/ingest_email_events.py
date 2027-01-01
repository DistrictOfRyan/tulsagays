"""Shared email-intake core: poll events@tulsagays.com -> route -> add to the site.

Called BOTH by the scheduled task (task-runner/tasks/tulsagays_email_tips.py) AND
by main.py cmd_scrape (so every scrape pulls the latest emailed events before it
runs — the owner 2026-07-07: "when we do the scrape, make sure we're looking in
there and adding them"). Idempotent: the collector dedups by Message-ID, and
approve dedups by name+date.

Routing:
  - TRUSTED sender (data/trusted_submitters.json) + safe + valid -> auto-publish
    to manual_events.json (which the scrape reads) with a ONE-TIME priority boost.
  - everyone else -> held pending_review (spam/hate gate too).
  - the form on tulsagays.com/submit.html comes in here too, never auto-published: the address typed there proves nothing.
  - an email that landed in Gmail's spam folder is never auto-published either: its sender check failed.
A link in any of them is read by tools/take_submissions.py, which keeps the calendar and puts its events up.
Autoresponse (instructions) fires once per sender, from the events@ alias, HELD
until data/email_intake_config.json alias_verified=true (anonymity). Once the owner has approved the texts in data/event_answers.json
("answers_approved": true in the config) each email gets the answer it earned instead (answer_tips), after its links were read.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path.home() / ".claude" / "scripts"
TRUSTED_FILE = ROOT / "data" / "trusted_submitters.json"
CONFIG_FILE = ROOT / "data" / "email_intake_config.json"
AUTOREPLY_LOG = ROOT / "data" / "email_autoreply_log.json"
AUTORESPONSE_TXT = ROOT / "data" / "email_autoresponse.txt"
ANSWERS = ROOT / "data" / "event_answers.json"
WEEKLY_MAX = 3
NO_EVENT = ("privacy", "business")   # somebody's own data to delete, a place for the directory: never on the calendar, never answered like an event
_EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")

_UNSAFE = (
    "make money", "crypto", "investor", "mlm", "passive income", "forex",
    "work from home", "weight loss", "viagra", "casino", "loan",
    "faggot", "tranny", "groomer", "degenerate",
)

# Recurrence hints in a submission -> NOT a one-time event (no priority boost).
_RECURRING_HINTS = ("every ", "weekly", "each week", "each month", "monthly",
                    "recurring", "every monday", "every tuesday", "every wednesday",
                    "every thursday", "every friday", "every saturday", "every sunday")


def _load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _is_trusted(sender: str, trusted: dict) -> bool:
    s = (sender or "").lower()
    if s in {a.lower() for a in trusted.get("addresses", [])}:
        return True
    dom = s.split("@")[-1] if "@" in s else ""
    return dom in {d.lower() for d in trusted.get("domains", [])}


def _is_safe(entry: dict) -> bool:
    blob = " ".join(str(entry.get(k, "")) for k in ("name", "raw_text", "description", "website_description")).lower()
    return not any(bad in blob for bad in _UNSAFE)


def _is_one_time(entry: dict) -> bool:
    blob = (str(entry.get("raw_text", "")) + " " + str(entry.get("name", ""))).lower()
    return not any(h in blob for h in _RECURRING_HINTS)


def _autorespond(senders: set, now: datetime) -> str:
    """Auto-reply with submission instructions, from events@tulsagays.com via Brevo
    (anonymous; never the owner's address). Once per sender."""
    log = _load(AUTOREPLY_LOG, {"replied": []})
    already = {a.lower() for a in log.get("replied", [])}
    fresh = [s for s in senders if s and _EMAIL.fullmatch(s) and s.lower() not in already]
    if not fresh:
        return "0"
    from tools import brevo_send
    if not brevo_send._key():
        return f"HELD ({len(fresh)} - no Brevo key)"
    body = AUTORESPONSE_TXT.read_text(encoding="utf-8")
    sent = 0
    for s in fresh:
        ok, detail = brevo_send.send(s, "Thanks for sending us your event", body)
        if ok:
            log.setdefault("replied", []).append(s); sent += 1
        else:
            logger.warning("[email] autoresponse to %s failed: %s", s, detail)
    AUTOREPLY_LOG.write_text(json.dumps(log, indent=2), encoding="utf-8")
    return f"{sent} sent"


def answers_on() -> bool:
    return bool(_load(CONFIG_FILE, {}).get("answers_approved") and ANSWERS.exists())


def answer_tips(send=None, now: datetime | None = None) -> str:
    """One answer per email or form, once its links were read: what we read, how many events belong on the site, or what is still missing.
    Never to a DM, never before it is true, and never more than three a week to one address."""
    if not answers_on():
        return "off"
    from tools import add_tip, brevo_send
    sys.path.append(str(ROOT / "scraper"))
    import community_sources
    texts, log = _load(ANSWERS, {}), _load(AUTOREPLY_LOG, {"replied": []})
    done, now, sent = {a["id"] for a in log.get("answered", [])}, now or datetime.now(), 0
    for t in add_tip._load(add_tip.INBOX_FILE, []):
        to = (t.get("submitted_by") or "").strip()
        if t.get("status") in NO_EVENT or t.get("channel") not in ("email", "form") or t["id"] in done or not _EMAIL.fullmatch(to) or t.get("captured_at", "") < texts.get("since", "9"):
            continue
        week = [a for a in log.get("answered", []) if a["to"] == to.lower() and a["at"] > (now - timedelta(days=7)).isoformat()]
        body = community_sources.answer_for(t, texts)
        if not body or len(week) >= WEEKLY_MAX:
            continue
        ok, detail = (send or brevo_send.send)(to, "We got your events", body)
        if not ok:
            logger.warning("[email] answer to %s failed: %s", t["id"], detail)
            continue
        log.setdefault("answered", []).append({"id": t["id"], "to": to.lower(), "at": now.isoformat(timespec="seconds")})
        if to not in log.setdefault("replied", []):
            log["replied"].append(to)
        AUTOREPLY_LOG.write_text(json.dumps(log, indent=2), encoding="utf-8")
        sent += 1
    return f"{sent} sent"


def ingest(auto_publish: bool = True) -> dict:
    """Poll, route, and (for trusted senders) add events to manual_events.json.
    Returns {collected, auto_published:[ids], held:[ids], autoresponses}."""
    sys.path.insert(0, str(ROOT))
    from scraper import email_tips
    from tools import add_tip, ingest_dm_tips, enrich_tip_links

    state = email_tips._load_state()
    msgs = email_tips.collect(state=state)
    inbox = add_tip._load(add_tip.INBOX_FILE, [])
    have = {e.get("message_id") for e in inbox if e.get("message_id")}
    msgs = [m for m in msgs if m.get("message_id") not in have]
    if not msgs:
        email_tips._save_state(state)
        return {"collected": 0, "auto_published": [], "held": [], "autoresponses": "0", "privacy": [], "business": []}

    trusted = _load(TRUSTED_FILE, {})
    now = datetime.now()

    new_ids, sender_by_id, other = [], {}, {k: [] for k in NO_EVENT}
    for m in msgs:
        entry = ingest_dm_tips.build_tip_entry(m, inbox, now)
        entry["channel"] = m.get("channel") or "email"
        if m.get("kind") in NO_EVENT:
            entry.update(status=m["kind"], name=(m.get("subject") or "")[:80], date="", time="", venue="", url=(m.get("fields") or {}).get("url", ""), needs_voice_polish=False)
            inbox.append(entry)
            other[m["kind"]].append(entry["id"])
            continue
        for k, v in (m.get("fields") or {}).items():          # the form says which answer is which; no guessing
            if v:
                entry[k] = (add_tip.parse_time(v) or v) if k == "time" else v
        if m.get("from_spam"):
            entry["from_spam"] = True
        try:
            entry = enrich_tip_links.enrich_tip(entry)
        except Exception:
            pass
        entry = ingest_dm_tips.draft_voice_copy(entry)
        # One-time events are the priority (the owner 2026-07-07: "one-time events
        # are way more important than repeating"). Boost emailed one-offs so the
        # featuring logic floats them up; recurring submissions stay ordinary.
        entry["priority"] = 3 if _is_one_time(entry) else 2
        entry["one_time"] = _is_one_time(entry)
        inbox.append(entry)
        new_ids.append(entry["id"])
        sender_by_id[entry["id"]] = m.get("sender", "")
    add_tip._save(add_tip.INBOX_FILE, inbox)
    email_tips._save_state(state)

    entries = {e["id"]: e for e in add_tip._load(add_tip.INBOX_FILE, [])}
    auto, held = [], []
    for tid in new_ids:
        e = entries.get(tid, {})
        if auto_publish and e.get("channel") == "email" and not e.get("from_spam") and _is_trusted(sender_by_id.get(tid, ""), trusted) and _is_safe(e):
            class _A: pass
            a = _A(); a.id = tid
            try:
                ok = add_tip.cmd_approve(a) == 0
            except Exception as ex:
                logger.warning("[email] auto-publish %s failed: %s", tid, ex); ok = False
            (auto if ok else held).append(tid)
        else:
            held.append(tid)

    # nobody in the spam folder gets the standard letter: a forged sender would send our mail to a stranger
    replies = "after the links are read" if answers_on() else _autorespond({s for i, s in sender_by_id.items() if not entries.get(i, {}).get("from_spam")}, now)
    return {"collected": len(msgs), "auto_published": auto, "held": held, "autoresponses": replies, **other}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(ingest(), indent=2))
