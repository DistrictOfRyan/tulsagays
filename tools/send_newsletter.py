"""
TulsaGays weekly newsletter -> Kit (nextlevel Rung 2: Owned Audience).

Builds the week's email from the SAME cleaned/deduped event data the carousel
uses (slide_manifest.json) and creates a Kit broadcast. DRAFT BY DEFAULT — it
never sends without the explicit --send flag, because a broadcast is an outward
publish to the owned list (approval-gated by policy). So this prepares a
one-click-ready draft in Kit; the owner hits send (or passes --send after his ok).

Usage:
  python tools/send_newsletter.py            # create/refresh this week's DRAFT
  python tools/send_newsletter.py --send     # actually broadcast (needs the owner's go)
  python tools/send_newsletter.py --week 2026-W24
"""
import json
import sys
import urllib.request
import urllib.error
from datetime import date, datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402

KIT = json.loads((Path.home() / ".credentials" / "kit_config.json").read_text(encoding="utf-8"))
API = "https://api.kit.com/v4"
# Host from config.SITE_URL (city-specific, NEVER_SYNC) so it matches docs/CNAME.
# See the 2026-09-08 note in tools/post_weekly.py.
SITE = (getattr(config, "SITE_URL", "") or "").rstrip("/")
# Tulsa Gays is an anonymous account. Through W48 every broadcast went out from
# the account owner's personal Gmail, name and all, because Kit's default sender
# was that address. Fixed 2026-12-05: events@tulsagays.com (from name "Tulsa
# Gays") is confirmed and default in Kit, and every broadcast pins it here, so a
# later change to Kit's default cannot quietly put the personal address back.
SENDER = getattr(config, "NEWSLETTER_SENDER", "") or "events@tulsagays.com"


def sender_ok():
    """True when SENDER is a confirmed Kit sending address. A real send refuses otherwise."""
    req = urllib.request.Request(API + "/account", headers=_hdr())
    try:
        d = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        return False, f"could not read Kit sending addresses ({e})"
    rows = d.get("sending_addresses") or d.get("account", {}).get("sending_addresses") or []
    for r in rows:
        if (r.get("email_address") or "").lower() == SENDER.lower():
            if r.get("status") == "confirmed":
                return True, f"{SENDER} confirmed (from name {r.get('from_name')!r})"
            return False, f"{SENDER} is {r.get('status')} in Kit, not confirmed"
    return False, f"{SENDER} is not a Kit sending address"


def _hdr():
    return {"X-Kit-Api-Key": KIT["api_key"].strip(), "Accept": "application/json",
            "Content-Type": "application/json"}


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _opening(week_key, eotw):
    """The email opens with the same line as the week's post. If that line is missing or would not pass the
    voice check, it opens with a plain line about the event of the week (2026-12-28: until then
    every Tuesday opened with the same fixed line of internet slang)."""
    from content import caption_voice as cv
    try:
        cap = json.loads((ROOT / "data" / "posts" / week_key / "all_post.json").read_text(encoding="utf-8"))["caption"]
        head = cv.opening(cap)
        if not cv.problems(head):
            return head
    except Exception:
        pass
    return cv.opening_line(eotw) if eotw.get("name") else "Every LGBTQ+ event in Tulsa this week, hand-picked, sugar."


def _day(iso):
    """'2026-12-31' as 'Thursday, December 31'."""
    try:
        d = date.fromisoformat(iso)
        return f"{d:%A, %B} {d.day}"
    except ValueError:
        return iso


def build_email(week_key):
    man = json.loads((ROOT / "data" / "posts" / week_key / "slide_manifest.json").read_text(encoding="utf-8"))
    eotw = (man.get("eotw") or [{}])[0]
    by_day = man.get("featured_by_day", {})
    today = date.today().isoformat()
    DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    subj = f"This week in queer Tulsa: {eotw.get('name', 'your LGBTQ+ calendar')}"
    preview = "Your hand-picked LGBTQ+ events for the week. Get off the couch."

    parts = ['<div style="font-family:Helvetica,Arial,sans-serif;max-width:600px;margin:0 auto;color:#222;line-height:1.6">']
    # the site's look since 2026-12-28: black plate, big type, the Golden Driller (apple-touch-icon.png is his picture)
    parts.append('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0b0b0f;border-radius:10px"><tr>'
                 '<td style="padding:18px 20px;font-family:Anton,Impact,\'Arial Narrow\',sans-serif;font-size:36px;line-height:1.05;letter-spacing:.01em">'
                 '<a href="https://www.tulsagays.com/" style="text-decoration:none;color:#f6efe4">TULSA <span style="color:#FF2D6F">GAYS</span></a></td>'
                 '<td align="right" style="padding:10px 20px"><img src="https://www.tulsagays.com/apple-touch-icon.png" width="56" height="56" alt="The Golden Driller" style="display:block;border-radius:10px"></td>'
                 '</tr></table>')
    parts.append(f'<p style="font-size:18px"><strong>{_esc(_opening(week_key, eotw))}</strong></p>')
    # EOTW hero
    if eotw.get("name"):
        parts.append('<div style="border:2px solid #d81b5c;border-radius:10px;padding:16px;margin:16px 0">')
        parts.append('<div style="color:#d81b5c;font-size:12px;letter-spacing:.1em;text-transform:uppercase">Event of the Week</div>')
        parts.append(f'<h2 style="margin:6px 0">{_esc(eotw.get("shown_name") or eotw.get("name"))}</h2>')
        when = " · ".join(x for x in [_day(eotw.get("date", "")), eotw.get("time", "")] if x)
        ven = (eotw.get("venue") or "").split(",")[0].strip()
        parts.append(f'<p style="color:#666;margin:2px 0">{_esc(when)}{" · " + _esc(ven) if ven else ""}</p>')
        parts.append(f'<p>{_esc(eotw.get("website_description") or eotw.get("description") or "")}</p>')
        if (eotw.get("url") or "").startswith("http"):
            parts.append(f'<a href="{_esc(eotw["url"])}" style="color:#d81b5c">Tickets / info &rarr;</a>')
        parts.append('</div>')
    # day-by-day featured
    for day in DAYS:
        # a week can have two Events of the Week and the box above holds one: the other opens its own day (W53, Shrek Drag Brunch)
        more = [e for e in (man.get("eotw") or [])[1:] if _day(e.get("date", "")).startswith(day)
                and e.get("name") not in {x.get("name") for x in by_day.get(day, [])}]
        evs = [e for e in more + by_day.get(day, []) if (e.get("date") or "9") >= today]  # it goes out on Tuesday: Monday is over
        if not evs:
            continue
        parts.append(f'<h3 style="border-bottom:1px solid #eee;padding-bottom:4px;margin-top:22px">{day}</h3>')
        for e in evs:
            when = " · ".join(x for x in [e.get("time", "")] if x)
            ven = (e.get("venue") or "").split(",")[0].strip()
            # the title as the page shows it; the raw one ("SUNDAY SERENADE KARAOKE W/KJ THOMAS") is the match key
            name, meta = e.get("shown_name") or e.get("name", ""), " · ".join(x for x in [when, ven] if x)
            # the edited day's headline first, as on the slide, and the name under it (tools/day_plan.py, 2026-12-31)
            line = f'<strong>{_esc(e.get("hook") or name)}</strong>'
            if e.get("hook"):
                line += f'<br><span style="color:#d81b5c">{_esc(name)}</span>'
            if meta:
                line += f' <span style="color:#888">· {_esc(meta)}</span>'
            parts.append(f'<p style="margin:8px 0">{line}<br>'
                         f'<span style="color:#444">{_esc(e.get("description",""))}</span></p>')
    parts.append(f'<p style="margin-top:26px"><a href="{SITE}" style="background:#d81b5c;color:#fff;'
                 f'padding:10px 18px;border-radius:6px;text-decoration:none">See every event at tulsagays.com &rarr;</a></p>')
    parts.append('<p style="color:#999;font-size:12px;margin-top:24px">You\'re getting this because you '
                 'wanted Tulsa\'s queer calendar in your inbox. Pace yourself, hydrate, look out for each other.</p>')
    parts.append('</div>')
    # Voice rule #1: strip em/en dashes from everything a subscriber reads. Safe on
    # the inline CSS (only touches em/en dashes, not the ASCII hyphens in styles).
    try:
        from content.generator import strip_em_dashes as _sed
    except Exception:
        _sed = lambda t: (t or "").replace(" — ", ", ").replace("—", ", ").replace("–", "-")
    return _sed(subj), _sed(preview), _sed("\n".join(parts))


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def content_guard(week_key):
    """Safety gate for the AUTOMATED Tuesday send. Returns (ok, reason, stats).

    A broken/empty week must NEVER blast to the owned list. Aborts the send when
    the Monday pipeline didn't produce a usable manifest:
      - manifest missing/unreadable
      - no EOTW hero
      - fewer than 5 of 7 days have a featured event
      - fewer than 10 featured events total
    """
    man_path = ROOT / "data" / "posts" / week_key / "slide_manifest.json"
    if not man_path.exists():
        return False, f"no slide_manifest.json for {week_key} (Monday pipeline didn't run?)", {}
    try:
        man = json.loads(man_path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return False, f"manifest unreadable: {e}", {}
    eotw = (man.get("eotw") or [{}])[0]
    by_day = man.get("featured_by_day", {})
    days_with = [d for d in DAYS if by_day.get(d)]
    total = sum(len(by_day.get(d, [])) for d in DAYS)
    stats = {"eotw": eotw.get("name"), "days_populated": len(days_with), "events": total}
    if not eotw.get("name"):
        return False, "no EOTW in manifest", stats
    if len(days_with) < 5:
        return False, f"only {len(days_with)}/7 days populated", stats
    if total < 10:
        return False, f"only {total} featured events (need >=10)", stats
    # FACT GATES (2026-09-15). W38's newsletter "This week in queer Tulsa:
    # Fringe Festival" auto-sent Tuesday 10 AM, after the social posts had been
    # retracted for a 2025 festival and wrong times, because this guard only
    # checked that a manifest existed. A send now needs the same proof a post does.
    post_dir = ROOT / "data" / "posts" / week_key
    pf = post_dir / "preflight_status.json"
    try:
        pfd = json.loads(pf.read_text(encoding="utf-8"))
    except Exception:
        return False, "no readable preflight_status.json: preflight has not passed this deck", stats
    if pfd.get("errors"):
        return False, f"preflight has {len(pfd['errors'])} blocking error(s)", stats
    if pf.stat().st_mtime < man_path.stat().st_mtime:
        return False, "preflight predates the current slide_manifest.json (deck changed since it passed)", stats
    try:
        tr = json.loads((post_dir / "truth_report.json").read_text(encoding="utf-8"))
        if "confirmed" not in tr:
            return False, "truth_report.json predates positive confirmations; re-run verify_week_truth.py", stats
    except Exception:
        return False, "no truth_report.json (source re-verification never ran)", stats
    retraction = post_dir / "retraction_log.json"
    if retraction.exists() and retraction.stat().st_mtime > pf.stat().st_mtime:
        return False, "this week was retracted and no preflight has passed since", stats
    sent = post_dir / "newsletter_sent.json"
    if sent.exists():
        return False, f"a newsletter already went out for {week_key} ({sent.name}); pass --force for a deliberate correction", stats
    return True, "ok", stats


def main():
    args = sys.argv[1:]
    # With no option this makes a real draft in Kit, so a mistyped option must stop here (2026-12-28: "--help" made one).
    odd = [x for i, x in enumerate(args) if x not in ("--send", "--dry-run", "--force", "--week") and not (i and args[i - 1] == "--week")]
    if odd:
        print(f"unknown option {odd}. Use --dry-run (nothing is made), --send, --force, --week <2026-W53>, or nothing for a draft.")
        return 2
    send = "--send" in args
    dry_run = "--dry-run" in args
    force = "--force" in args
    week = config.current_week_key()
    if "--week" in args:
        week = args[args.index("--week") + 1]

    # Automated/real send is gated on content sanity (skippable with --force for a
    # manual override). Draft creation is never gated.
    if (send or dry_run) and not force:
        ok, reason, stats = content_guard(week)
        print(f"content guard [{week}]: {'PASS' if ok else 'BLOCK'} - {reason} | {stats}")
        if not ok:
            print("ABORTED: not sending a broken/empty newsletter. Fix the Monday pipeline and re-run.")
            return 2

    if dry_run:
        subj, preview, html = build_email(week)
        ok, why = sender_ok()
        print(f"sender check: {'PASS' if ok else 'BLOCK'} - {why}")
        print(f"DRY RUN (no send): would send '{subj}' ({len(html)} bytes) for {week} from {SENDER}")
        return 0 if ok else 2

    ok, why = sender_ok()
    print(f"sender check: {'PASS' if ok else 'BLOCK'} - {why}")
    if send and not ok:
        print("ABORTED: will not send from any address but the Tulsa Gays sender (anonymity).")
        return 2

    subj, preview, html = build_email(week)
    payload = {"subject": subj, "preview_text": preview, "content": html, "public": False}
    if ok:
        payload["email_address"] = SENDER
    if send:
        payload["send_at"] = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    req = urllib.request.Request(API + "/broadcasts", method="POST",
                                 data=json.dumps(payload).encode("utf-8"), headers=_hdr())
    try:
        d = json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as e:
        print("FAILED:", e.code, e.read().decode()[:300])
        return 1
    b = d.get("broadcast", d)
    if send:
        try:
            (ROOT / "data" / "posts" / week / "newsletter_sent.json").write_text(json.dumps(
                {"week": week, "broadcast_id": b.get("id"), "subject": subj,
                 "sent_at": payload.get("send_at")}, indent=2), encoding="utf-8")
        except Exception:
            pass
    print(f"{'SENT' if send else 'DRAFT created'}: broadcast id={b.get('id')} | status={b.get('status')}")
    print(f"  subject: {subj}")
    print(f"  edit/send in Kit: https://app.kit.com/broadcasts/{b.get('id')}")
    if not send:
        print("  -> review in Kit and hit Send, or run with --send after the owner's go.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
