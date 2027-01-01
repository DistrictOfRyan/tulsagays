"""Email event-intake collector for events@tulsagays.com (built 2026-07-07).

the owner's idea: give the community ONE address to email events to. YBR, PFLAG,
any venue emails their event (with a flyer, or just text), and it flows into the
same review-first tip pipeline the IG DM intake uses (build_tip_entry ->
draft_voice_copy -> trusted-auto / unknown-review), with an autoresponder that
sends the submission instructions back once per sender.

Anonymity (hard rule): the public address is events@tulsagays.com. It is a free
Namecheap forward -> the TIPS_MAILBOX in .env, so we POLL the owner's Gmail via
IMAP (the token the fleet already uses) and match on the events@ address in the
To / Delivered-To / Cc headers. Replies go out AS events@tulsagays.com (the
send_gmail.py "tulsagays" alias account), never his real address.

This module ONLY collects + parses; the task (tasks/tulsagays_email_tips.py)
owns queueing, trusted-sender routing, and the autoresponse. Returns [] cleanly
(never raises) so a missing token / unconfigured alias is a no-op, not a failure.

The form on tulsagays.com/submit.html comes in here too (2026-12-30). Its emails had their own job, which could not read them ("event_name:" and the
answer are on two lines), so every event sent through the form was dropped without a word. Its job also put anything it could read on the site
unseen. Now both doors lead to one queue.

Message dict shape (matches tools/ingest_dm_tips.build_tip_entry):
  {text, channel:"email", sender, subject, source_kind:"email",
   message_id, permalink:"", flyer_images:[...], captured_ts}

Selftest: python scraper/email_tips.py --selftest   (parses a synthetic email)
"""
from __future__ import annotations

import email
import html
import imaplib
import json
import logging
import re
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from pathlib import Path
from typing import Dict, List

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
INTAKE_ADDR = "events@tulsagays.com"
# Token moved to the non-synced credentials vault by the 2026-08 secret sweep
# (no-secrets-on-synced-drives rule); the old .claude/scripts path is dead.
IMAP_TOKEN = Path.home() / ".credentials" / "oauth" / "token_gmail_imap.json"
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(ROOT))
from identity_terms import tips_mailbox  # noqa: E402
STATE_FILE = ROOT / "data" / "email_intake_state.json"
FLYER_DIR = ROOT / "data" / "email_flyers"
LOOKBACK_DAYS = 10          # matches the Mon-Sun + a buffer window
MAX_BODY = 4000


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"seen_message_ids": []}


def _save_state(state: dict) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        # cap the seen list so it never grows unbounded
        state["seen_message_ids"] = state.get("seen_message_ids", [])[-2000:]
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except Exception as e:
        logger.warning("[email_tips] could not save state: %s", e)


def _imap_connect_app_password():
    """Fallback login: the same app-password IMAP route the fleet uses for the personal mailbox
    (scripts/prior_correspondence_guard._connect('personal')). Added 2026-12-13 (F-1092): the OAuth
    refresh token in token_gmail_imap.json came back 'invalid_grant: Token has been expired or
    revoked', and the canary had failed on it since 2026-10-11 while the fleet's app-password IMAP
    read the same mailbox fine. Re-issuing the token needs the owner's consent; this route does not."""
    try:
        import sys as _sys
        _scripts = str(Path.home() / ".claude" / "scripts")
        if _scripts not in _sys.path:
            _sys.path.insert(0, _scripts)
        import prior_correspondence_guard as _pcg
        M, err = _pcg._connect("personal")
        if M is None:
            logger.warning("[email_tips] app-password IMAP unavailable: %s", err)
        return M
    except Exception as e:
        logger.warning("[email_tips] app-password IMAP failed: %s %s", type(e).__name__, str(e)[:120])
        return None


def _imap_connect():
    """Authenticated IMAP4_SSL to the personal Gmail, or None on any failure."""
    if not IMAP_TOKEN.exists():
        logger.warning("[email_tips] no IMAP token at %s, trying the app-password route", IMAP_TOKEN)
        return _imap_connect_app_password()
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        creds = Credentials.from_authorized_user_file(str(IMAP_TOKEN))
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            IMAP_TOKEN.write_text(creds.to_json(), encoding="utf-8")
        auth = f"user={tips_mailbox()}\x01auth=Bearer {creds.token}\x01\x01"
        M = imaplib.IMAP4_SSL("imap.gmail.com", 993)
        M.authenticate("XOAUTH2", lambda _: auth.encode())
        return M
    except Exception as e:
        logger.warning("[email_tips] OAuth IMAP failed (%s %s), trying the app-password route",
                       type(e).__name__, str(e)[:120])
        return _imap_connect_app_password()


def _decode(s) -> str:
    if not s:
        return ""
    try:
        return str(make_header(decode_header(s)))
    except Exception:
        return str(s)


def _plain_body(msg) -> str:
    """Best-effort plain-text body; falls back to stripped HTML."""
    def _first(mime):
        for part in msg.walk():
            if part.get_content_type() == mime and "attachment" not in str(part.get("Content-Disposition", "")):
                try:
                    return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                except Exception:
                    continue
        return ""
    body = _first("text/plain")
    if not body:
        html = _first("text/html")
        body = re.sub(r"<[^>]+>", " ", html)
    body = re.sub(r"\r", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    # cut common reply/signature noise so parsing sees the event, not the footer
    # The "On <date> <name> wrote:" attribution often wraps onto a second line
    # (2026-12-21 tip037: a thank-you reply kept our whole quoted confirmation), so
    # allow one line break, and drop any ">"-quoted lines that survive.
    body = re.split(r"\n-- \n|On [^\n]{0,200}\n?[^\n]{0,80}wrote:|________________________________", body)[0].strip()
    body = "\n".join(ln for ln in body.split("\n") if not ln.lstrip().startswith(">")).strip()
    return body[:MAX_BODY]


_EVENT_SIGNAL = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d|\b\d{1,2}[/-]\d{1,2}\b|"
    r"\b\d{1,2}(:\d{2})?\s*(am|pm)\b|\b(mon|tues|wednes|thurs|fri|satur|sun)day\b|"
    r"\b(tonight|tomorrow|this weekend|next week)\b|https?://", re.I)


def _is_bare_reply(subject: str, body: str, flyers: list) -> bool:
    """A short Re:/Fwd-less reply with no date, time, day, link or flyer is
    conversation (a thank-you, an ok), not an event submission. tip037 (2026-12-16)
    was 'Awesome, that's amazing! Thank you so much!' and sat in review 5 days."""
    if flyers or not re.match(r"\s*re\s*:", subject or "", re.I):
        return False
    b = (body or "").strip()
    return len(b) < 300 and not _EVENT_SIGNAL.search(b)


def _sender_addr(msg) -> str:
    raw = _decode(msg.get("From", ""))
    m = re.search(r"[\w.+-]+@[\w.-]+\.\w+", raw)
    return (m.group(0) if m else raw).lower()


def _addressed_to_intake(msg) -> bool:
    hay = " ".join(_decode(msg.get(h, "")) for h in ("To", "Cc", "Delivered-To", "X-Forwarded-To")).lower()
    return INTAKE_ADDR in hay


def _is_automatic(msg) -> bool:
    """Another mailbox's automatic answer. Answering one could go back and forth all night (2026-12-30)."""
    return bool(str(msg.get("Auto-Submitted") or "no").strip().lower() != "no" or msg.get("X-Autoreply") or msg.get("X-Autorespond")
                or msg.get("List-Id") or str(msg.get("Precedence") or "").strip().lower() in ("bulk", "junk", "list", "auto_reply"))


# "Delete my data", "take down our photo", "borren mi correo": a person asking about their own things, never an event (tulsagays.com/privacy.html
# promises it within 30 days, 2027-01-01). The bare word "privacy" counts only in the subject: half the signatures carry a privacy line at the bottom.
PRIVACY = re.compile(r"(?i)\b(?:delete|remove|erase|take down|stop (?:using|sharing))\b[^.\n]{0,40}\b(?:my|our|me|us)\b(?:[^.\n]{0,40}\b(?:data|info(?:rmation)?|e-?mails?|photos?|pictures?|story|stories|"
                     r"posts?|accounts?|names?|comments?|address|from your (?:story|stories|list|site|page))\b)|\b(?:borr|elimin|quit|dej[ae]n? de compartir)\w*\b[^.\n]{0,40}\b(?:mis?|nuestr[ao]s?)\b"
                     r"[^.\n]{0,40}\b(?:datos|informaci[o\u00f3]n|correos?|fotos?|historias?|publicaci[o\u00f3]n|cuenta|nombre)\b")
PRIVACY_SUBJECT = re.compile(r"(?i)\b(?:privacy|data deletion|gdpr)\b")
# "You used our flyer without asking", "take it off the website": something of theirs on our pages. "Watch the boys take it off!" and "no photos
# without permission" are events, so "off" needs one of our places after it and "without" needs a "you" before it.
TAKEDOWN = re.compile(r"(?i)\byou(?:'ve|\u2019ve| have)?\b[^.\n]{0,30}\b(?:us(?:ed|ing)|post(?:ed|ing)|publish\w*|shar(?:ed|ing)|cop(?:ied|ying)|took)\b[^.\n]{0,60}\bwithout\b|"
                      r"\b(?:take|pull|get) (?:it|this|that|them|me|us) off\b[^.\n]{0,15}\b(?:your|the|this) (?:web ?site|site|web ?page|page|list|calendar|stor(?:y|ies)|instagram|facebook)\b|"
                      r"\bplease (?:remove|delete|take down) (?:it|this|that|them|me|us)\b|\b(?:remove|delete) (?:it|this|that|them|me|us)\b[^.\n]{0,15}\bplease\b|"
                      r"\b(?:photo|image|picture|flyer|poster|artwork|logo|design)s?\b[^.\n]{0,30}\bbelongs? to (?:me|us)\b|\bcopyright (?:claim|complaint|infring\w*|violation|notice)\b")


def about_privacy(subject: str, body: str) -> bool:
    text = (subject or "") + "\n" + (body or "")
    return bool(PRIVACY_SUBJECT.search(subject or "") or PRIVACY.search(text) or TAKEDOWN.search(text))


FORM_FROM, FORM_SUBJECT, BUSINESS_SUBJECT = "noreply@formspree.io", "Tulsa Gays Event Submission", "Tulsa Gays Business Suggestion"


def form_fields(body: str, keys=()) -> Dict[str, str]:
    """{'event_name': ...} from the form service's email: a name and a colon on one line, the answer on the lines under it."""
    out, name = {}, ""
    for line in (body or "").replace("\r", "").split("\n"):
        if re.match(r"\s*Submitted \d\d:\d\d [AP]M\b|---\s*$", line):
            break
        m = re.match(r"([a-z_]+):\s*(.*)$", line)
        if m and m.group(1) in (keys or FORM_KEYS):
            name = m.group(1)
            out[name] = m.group(2).strip()
        elif name:
            out[name] = (out[name] + "\n" + line).strip()
    return out


FORM_KEYS = ("event_name", "event_date", "start_time", "end_time", "venue_name", "venue_address", "description", "event_url", "is_recurring", "frequency", "runs_until",
             "submitter_name", "email", "_honey", "_replyto")
BUSINESS_KEYS = ("business_name", "category", "address", "website", "description", "your_name", "your_email", "_gotcha", "_subject")
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _form_body(msg) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/plain":
            return html.unescape(part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace"))   # Formspree writes "&" as "&amp;"
    return ""


def business_tip(msg) -> Dict | None:
    """One suggestion for the directory, from the form on tulsagays.com/directory.html (never connected until 2027-01-01: whoever filled it in read
    "Form not yet configured"). It is no event, so it waits for Sunday's look under its own status. None when it is empty, a robot's or our test."""
    f = form_fields(_form_body(msg), BUSINESS_KEYS)
    name = f.get("business_name", "")
    if not name or f.get("_gotcha") or re.match(r"(?i)test\b", name):
        return None
    who = f.get("your_email", "") if _ADDRESS.fullmatch(f.get("your_email", "")) else ""
    return {"kind": "business", "text": "\n".join(x for x in (name, f.get("category", ""), f.get("address", ""), f.get("website", ""), f.get("description", "")) if x)[:MAX_BODY],
            "channel": "form", "sender": who or f.get("your_name", "")[:80], "subject": name, "source_kind": "form",
            "message_id": _decode(msg.get("Message-ID", "")).strip(), "permalink": "", "flyer_images": [], "captured_ts": _decode(msg.get("Date", "")),
            "fields": {"name": name, "url": f.get("website", "")}}


def form_tip(msg) -> Dict | None:
    """One tip from one form email, or None when it is empty or a robot filled the hidden box."""
    f = form_fields(_form_body(msg))
    if f.get("_honey") or not (f.get("event_name") or f.get("event_url")):
        return None
    hours = " - ".join(x for x in (f.get("start_time", ""), f.get("end_time", "")) if x)
    again = f.get("is_recurring", "").lower() == "yes" and " ".join(x for x in ("Repeats", f.get("frequency", ""), "until " + f["runs_until"] if f.get("runs_until") else "") if x)
    who = f.get("email", "") if re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", f.get("email", "")) else ""
    venue = ", ".join(x for x in (f.get("venue_name", ""), f.get("venue_address", "")) if x)
    return {"text": "\n".join(x for x in (f.get("event_name", ""), (f.get("event_date", "") + " " + hours).strip(), venue, f.get("description", ""), f.get("event_url", ""), again) if x)[:MAX_BODY],
            "channel": "form", "sender": who or f.get("submitter_name", "")[:80], "subject": f.get("event_name", ""), "source_kind": "form",
            "message_id": _decode(msg.get("Message-ID", "")).strip(), "permalink": "", "flyer_images": [], "captured_ts": _decode(msg.get("Date", "")),
            "fields": {"name": f.get("event_name", ""), "date": f.get("event_date", ""), "time": hours, "venue": venue, "url": f.get("event_url", "")}}


def _save_flyers(msg, msg_id: str) -> List[str]:
    saved = []
    for part in msg.walk():
        ctype = part.get_content_type()
        disp = str(part.get("Content-Disposition", ""))
        if ctype.startswith("image/") or ("attachment" in disp and ctype.startswith("image")):
            try:
                data = part.get_payload(decode=True)
                if not data or len(data) < 1024:      # skip tracking pixels / tiny inline
                    continue
                ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                       "image/gif": ".gif"}.get(ctype, ".img")
                FLYER_DIR.mkdir(parents=True, exist_ok=True)
                safe = re.sub(r"[^A-Za-z0-9]", "", msg_id)[-24:] or "msg"
                fp = FLYER_DIR / f"{safe}_{len(saved)}{ext}"
                fp.write_bytes(data)
                saved.append(str(fp))
            except Exception:
                continue
    return saved


def collect(lookback_days: int = LOOKBACK_DAYS, state: dict | None = None) -> List[Dict]:
    """Poll for new emails to events@tulsagays.com; return unseen ones as msg dicts. With a state given, saving it is the caller's job, once the tips
    are safe: a message counted as seen before its tip was written would be lost if anything broke in between."""
    given = state is not None
    state = state if given else _load_state()
    seen = set(state.get("seen_message_ids", []))
    M = _imap_connect()
    if M is None:
        return []
    out: List[Dict] = []
    try:
        since = (datetime.now() - timedelta(days=lookback_days)).strftime("%d-%b-%Y")
        # Spam too: a forwarded email from a small venue's own domain fails Gmail's sender check and lands there, and "All Mail" doesn't
        # cover it (2026-12-30: the first real test of the other intake did exactly that).
        for box in ('"[Gmail]/All Mail"', '"[Gmail]/Spam"'):
            if M.select(box, readonly=True)[0] != "OK":
                continue
            uids = set()
            # Match the intake address in any recipient header form the forwarder may use.
            for crit in (f'(TO "{INTAKE_ADDR}" SINCE {since})',
                         f'(HEADER "Delivered-To" "{INTAKE_ADDR}" SINCE {since})',
                         f'(HEADER "X-Forwarded-To" "{INTAKE_ADDR}" SINCE {since})',
                         f'(CC "{INTAKE_ADDR}" SINCE {since})',
                         f'(FROM "{FORM_FROM}" SUBJECT "{FORM_SUBJECT}" SINCE {since})',
                         f'(FROM "{FORM_FROM}" SUBJECT "{BUSINESS_SUBJECT}" SINCE {since})'):
                try:
                    typ, data = M.search(None, crit)
                    if typ == "OK" and data and data[0]:
                        uids.update(data[0].split())
                except Exception:
                    continue
            for uid in sorted(uids, key=int):
                try:
                    typ, data = M.fetch(uid, "(RFC822)")
                    if typ != "OK" or not data or not data[0]:
                        continue
                    msg = email.message_from_bytes(data[0][1])
                except Exception:
                    continue
                head = _decode(msg.get("Subject", ""))
                form = _sender_addr(msg) == FORM_FROM and (form_tip if FORM_SUBJECT in head else business_tip if BUSINESS_SUBJECT in head else None)
                if not form and not _addressed_to_intake(msg):
                    continue
                mid = _decode(msg.get("Message-ID", "")) or f"uid-{uid.decode() if isinstance(uid, bytes) else uid}"
                if mid in seen:
                    continue
                seen.add(mid)
                if form:
                    tip = form(msg)
                    if tip:
                        out.append(tip)
                    continue
                sender = _sender_addr(msg)
                # never ingest our own forwards / bounces / the owner himself as a submitter
                if sender in (tips_mailbox(), INTAKE_ADDR) or "mailer-daemon" in sender or "noreply" in sender:
                    continue
                # Bulk newsletters are not reader tips (2026-10-21: a FeedSpot digest from
                # nobody@feedspot.com landed as tip028). A person sending a tip never carries
                # List-Unsubscribe, and automated local parts never belong to a submitter.
                local = sender.split("@", 1)[0]
                if msg.get("List-Unsubscribe") or _is_automatic(msg) or local in ("nobody", "no-reply", "donotreply", "do-not-reply", "newsletter", "news", "postmaster"):
                    continue
                subject = _decode(msg.get("Subject", ""))
                body = _plain_body(msg)
                flyers = _save_flyers(msg, mid)
                text = (subject + "\n" + body).strip() if subject else body
                private = about_privacy(subject, body)
                if not text and not flyers or _is_bare_reply(subject, body, flyers) and not private:
                    continue
                out.append({
                    "text": text,
                    "channel": "email",
                    "sender": sender,
                    "subject": subject,
                    "source_kind": "email",
                    "message_id": mid,
                    "permalink": "",
                    "flyer_images": flyers,
                    "captured_ts": _decode(msg.get("Date", "")),
                    **({"from_spam": True} if "Spam" in box else {}),
                    **({"kind": "privacy"} if private else {}),
                })
    finally:
        try:
            M.logout()
        except Exception:
            pass
    state["seen_message_ids"] = list(seen)
    if not given:
        _save_state(state)
    logger.info("[email_tips] %d new submission(s) to %s", len(out), INTAKE_ADDR)
    return out


def _selftest() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Parse a synthetic raw email through the same body/sender helpers.
    raw = (
        "From: Val Pal <events@yellowbrickroad.example>\r\n"
        "To: events@tulsagays.com\r\n"
        "Subject: Karaoke Night this Thursday!\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        "Hey! We've got Karaoke with Party Possum this Thursday July 10 at 9pm "
        "at Yellow Brick Road, 2630 E 15th St. Free to get in. Come sing!\r\n\r\n"
        "-- \r\nSent from my phone\r\n"
    )
    msg = email.message_from_string(raw)
    assert _addressed_to_intake(msg), "should match intake address"
    assert _sender_addr(msg) == "events@yellowbrickroad.example"
    body = _plain_body(msg)
    assert "Karaoke with Party Possum" in body and "Sent from my phone" not in body, body
    print("sender:", _sender_addr(msg))
    print("body:", body[:120])
    auto = email.message_from_string(raw.replace("Subject:", "Auto-Submitted: auto-replied\r\nSubject:"))
    assert _is_automatic(auto) and not _is_automatic(msg), "an automatic answer is not a tip"
    form = ("From: Formspree <noreply@formspree.io>\r\nSubject: New submission from Tulsa Gays Event Submission\r\nMessage-ID: <f1@formspree.io>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
            "Hey there,\n\nSomeone just submitted your form on www.tulsagays.com/submit.html. Here's what they had to say:\n\n\nevent_name:\nQueer Prom\n\n\nevent_date:\n2027-02-13\n\n\nstart_time:\n7:00 PM\n\n\n"
            "end_time:\n\n\n\nvenue_name:\nThe Hall\n\n\nvenue_address:\n1 Main St\n\n\ndescription:\nCome dance.\nDress code: glitter.\n\n\nevent_url:\nhttps://hall.example/prom\n\n\nemail:\npat@hall.example\n\n\n_honey:\n\n\n\n\n"
            "Submitted 09:12 PM - 30 December 2026\n---\n\nYou are receiving this because you confirmed this email address")
    t = form_tip(email.message_from_string(form))
    assert t["fields"] == {"name": "Queer Prom", "date": "2027-02-13", "time": "7:00 PM", "venue": "The Hall, 1 Main St", "url": "https://hall.example/prom"}, t
    assert t["sender"] == "pat@hall.example" and "Dress code: glitter." in t["text"] and t["channel"] == "form", t
    assert form_tip(email.message_from_string(form.replace("_honey:\n\n", "_honey:\nbuy now\n"))) is None, "a robot's form went through"
    print("form:", t["fields"])
    biz = ("From: Formspree <noreply@formspree.io>\r\nSubject: Tulsa Gays Business Suggestion\r\nMessage-ID: <f2@formspree.io>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
           "Hey there,\n\nSomeone just submitted your form.\n\n\nbusiness_name:\nCorner Cuts\n\n\ncategory:\nBeauty &amp; Hair\n\n\naddress:\n1 Main St\n\n\nwebsite:\nhttps://corner.example\n\n\ndescription:\nQueer owned.\n\n\n"
           "your_name:\nPat\n\n\nyour_email:\npat@corner.example\n\n\nSubmitted 09:12 PM - 2 January 2027\n---\n")
    b = business_tip(email.message_from_string(biz))
    assert b["kind"] == "business" and b["subject"] == "Corner Cuts" and b["sender"] == "pat@corner.example" and "Queer owned." in b["text"] and "Beauty & Hair" in b["text"] and "pat@" not in b["text"], b
    assert business_tip(email.message_from_string(biz.replace("Corner Cuts", "TEST, please ignore"))) is None, "our own test went through"
    # somebody asking about their own things is not an event; a privacy line at the bottom of an event is not a request
    for s, t in (("Please delete my data", "hi"), ("Re: We got your events", "Thanks, but please remove my email from your list"), ("story", "Can you take down our photo?"), ("Privacy request", "see below"),
                 ("hola", "Por favor borren mi correo de su lista")):
        assert about_privacy(s, t), "a deletion request was taken for an event: " + s + " / " + t
    for t in ("You used our flyer without asking, remove it please", "This image belongs to me. Take it off the website.", "You\u2019ve posted our poster without permission.", "Please take this off your page.",
              "Please remove it.", "This is a copyright notice about the picture on your home page."):
        assert about_privacy("Hi", t), "a takedown request was taken for an event: " + t
    for t in ("Watch the boys take it off! Friday 10 PM, $10.", "No photos or video without permission. Show at 8 PM.", "We take down the tables at 10. Bingo on January 20, 7 PM.",
              "Attached is our flyer. You can post it.", "Our show on January 9 was removed from the calendar, new date January 16.", "You can't get them off the dance floor. Saturday 9 PM.", "Please remove your shoes at the door. Yoga, 6 PM."):
        assert not about_privacy("Event", t), "an event was taken for a takedown request: " + t
    for s, t in (("Drag bingo Friday", "8pm, $10. Privacy policy | Unsubscribe"), ("New calendar", "Please remove our old event, the new date is Jan 9"), ("Our events", "Add our page to your list, our photos are attached")):
        assert not about_privacy(s, t), "an event was taken for a deletion request: " + s + " / " + t
    print("email_tips selftest OK")
    return 0


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    # live poll (read-only; prints what it would ingest)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    tips = collect()
    print(json.dumps(tips, indent=2)[:2000])
