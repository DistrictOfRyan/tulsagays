"""
tools/venue_flyer_dig.py — AUTONOMOUS venue flyer dig.

The venues (YBR, Majestic, Eagle, Elote, House of Drag) post their events as
IMAGE FLYERS on Instagram. The caption scraper misses them. This tool closes
that gap with ZERO hands, and it is scheduled-task safe (headless, no window):

  1. scraper/instagram_web.py drives the authed Chrome profile HEADLESS and
     returns each recent post's caption + IMAGE URL + date (proven 2026-07-11).
  2. For each recent post, download the flyer and read the events off it with
     `claude` vision (its Read tool views the image; subscription token, no API key).
  3. Emit structured events to a REVIEW queue (data/venue_dig_candidates.json) —
     never auto-published (review-first rule); a promote step adds the good ones
     to data/manual_events.json.

Proven end-to-end 2026-07-11: read YBR's monthly-events flyer and extracted all
10 events as clean JSON, unattended.

Usage:
  python tools/venue_flyer_dig.py --venue ybr_ig --days 21
  python tools/venue_flyer_dig.py --all --days 21          # every configured venue
  python tools/venue_flyer_dig.py --selftest
"""
import argparse
import json
import re
import os
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scraper import instagram_web as iw  # noqa: E402

CANDIDATES = ROOT / "data" / "venue_dig_candidates.json"

# venue source_name -> (instagram handle, display venue name)
VENUES = {
    "ybr_ig": ("tulsaybr", "Yellow Brick Road, 2630 E 15th St"),
    "club_majestic_ig": ("clubmajestictulsa", "Club Majestic, 124 N Boston Ave"),
    "tulsa_eagle_ig": ("tulsaeagle", "Tulsa Eagle, 1338 E 3rd St"),
    "elote_ig": ("elotetulsa", "Elote Cafe, 514 S Boston Ave"),
    "house_of_drag_ig": ("tulsahouseofdrag", "Tulsa House of Drag"),
}


def _claude_token() -> str:
    """The PERSONAL-account token only. TulsaGays is personal work, and the fleet
    rule (task-runner claude_handler._safe_chain, gap G406) forbids billing it to
    the other-work token. This used to return PRIMARY first, which is other-work:
    on 2026-09-15 that account was at its monthly spend limit (HTTP 429), so every
    flyer read returned the limit message and the dig found 0 events."""
    try:
        from content.generator import personal_claude_token
        return personal_claude_token()
    except Exception:
        return ""


_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
_MONTHS.update({m[:3]: i for m, i in list(_MONTHS.items())})
_MONTHS["sept"] = 9


def _caption_dates(caption: str, post_date: str) -> set:
    """Explicit 'Month Day' dates written in the caption, as YYYY-MM-DD.

    Added 2026-12-14: vision read Elote's reel DfvNRBeuZP5 as 'Drag Brunch
    2026-12-14' while its own caption said 'our next brunch on December 12th',
    and the misdated row reached the W51 featured slot. The caption is the
    venue's own words, so it outranks the model's reading of the image."""
    import re as _re
    out = set()
    year = int((post_date or datetime.now().strftime("%Y"))[:4])
    pm = int((post_date or "0000-01")[5:7] or 1)
    for mon, day in _re.findall(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b",
                                (caption or "").lower()):
        m, d = _MONTHS[mon], int(day)
        if not 1 <= d <= 31:
            continue
        y = year + 1 if m < pm - 6 else year
        out.add(f"{y:04d}-{m:02d}-{d:02d}")
    return out


def _caption_conflict(event_date: str, caption_dates: set) -> bool:
    """True when the caption names a date in the event's month and none of them is the event's date."""
    same_month = {c for c in caption_dates if c[:7] == (event_date or "")[:7]}
    return bool(same_month) and event_date not in same_month


VISION_STATS = {"calls": 0, "failed": 0, "last_error": ""}


def _vision_fail(msg: str) -> list:
    # 2026-12-21 sunday-ops: a failed read used to return [] exactly like "no events",
    # so the 12/21 01:06 dig reported 0 candidates (avg ~20/wk) as a SUCCESS.
    VISION_STATS["failed"] += 1
    VISION_STATS["last_error"] = msg[:200]
    print(f"    [vision] FAILED: {msg[:200]}")
    return []


def _vision_events(image_path: str, venue: str, post_date: str, caption: str) -> list:
    """Run `claude` vision on a flyer image and return a list of event dicts."""
    VISION_STATS["calls"] += 1
    claude_bin = shutil.which("claude") or r"C:\Users\willi\.local\bin\claude"
    env = os.environ.copy()
    for k in list(env):
        if k.startswith("CLAUDE_CODE_") or k in ("CLAUDECODE", "CLAUDE_EFFORT",
                                                 "CLAUDE_CHROME_PERMISSION_MODE"):
            env.pop(k, None)
    tok = _claude_token()
    if tok:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = tok
    env["CLAUDE_FLEET_TASK_RUN"] = "1"  # headless data call: exempt from interactive Stop gates
    prompt = (
        f"Read the image file at {image_path} . It is an Instagram event flyer from "
        f"{venue}. The post was made on {post_date}. Caption: {caption[:300]}\n\n"
        "Extract every SPECIFIC DATED event you can see (a one-off show, party, or "
        "special with an actual date). Resolve relative dates using the post date. "
        "IGNORE the generic weekly/monthly recurring schedule (we already have that). "
        "If there is no specific dated one-off event, return an empty array.\n"
        'Output ONLY a JSON array, each item {"name":..., "date":"YYYY-MM-DD", '
        '"time":..., "notes":...}. No prose, no markdown fences.'
    )
    try:
        r = subprocess.run([claude_bin, "-p", "--model", "sonnet", "--tools", "Read",
                            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}'],
                           input=prompt, capture_output=True, text=True, timeout=240, env=env,
                           encoding="utf-8", errors="replace")  # captions carry emoji; cp1252 crashed stdin (2026-09-15)
    except Exception as e:
        return _vision_fail(f"error: {e}")
    if r.returncode != 0:
        return _vision_fail(f"rc={r.returncode} {(r.stdout or '')[:120]} {(r.stderr or '')[:120]}")
    out = (r.stdout or "").strip()
    if out.startswith("```"):
        out = out.split("```")[1].lstrip("json").strip() if "```" in out[3:] else out.strip("`")
    try:
        data = json.loads(out)
        return data if isinstance(data, list) else _vision_fail(f"non-list: {out[:120]}")
    except Exception:
        return _vision_fail(f"non-JSON output: {out[:160]}")


def _graph_posts(handle: str, limit: int = 12) -> list:
    """Venue posts WITH image URLs through Meta's business_discovery edge.

    Fallback added 2026-09-15. The dig read only the automation Chrome profile,
    whose Instagram login had lapsed, so every Sunday dig since 2026-09-06 read
    0 posts and filed 'IG login dead, needs the owner'. Meanwhile the main scraper
    read 12 posts per venue through the Graph API on the live page token. That
    route never needs a browser login; it only lacks personal accounts."""
    import urllib.parse
    token = os.environ.get("TULSAGAYS_PAGE_ACCESS_TOKEN", "")
    if not token:
        try:
            import config  # loads .env
            token = getattr(config, "TULSAGAYS_PAGE_ACCESS_TOKEN", "") or ""
        except Exception:
            token = ""
    try:
        ig_id = str(json.loads((ROOT / "meta_api_config.json").read_text(encoding="utf-8"))
                    .get("instagram_business_account_id") or "")
    except Exception:
        ig_id = ""
    if not token or not ig_id:
        return []
    fields = (f"business_discovery.username({handle}){{media.limit({limit})"
              f"{{caption,timestamp,permalink,media_type,media_url,thumbnail_url,children{{media_url}}}}}}")
    url = f"https://graph.facebook.com/v21.0/{ig_id}?" + urllib.parse.urlencode(
        {"fields": fields, "access_token": token})
    try:
        media = ((json.loads(urllib.request.urlopen(url, timeout=30).read())
                  .get("business_discovery") or {}).get("media") or {}).get("data") or []
    except Exception as e:
        print(f"    [graph] @{handle} unavailable: {str(e)[:100]}")
        return []
    posts = []
    for m in media:
        img = m.get("media_url") if m.get("media_type") != "VIDEO" else m.get("thumbnail_url")
        kids = ((m.get("children") or {}).get("data") or [])
        if not img and kids:
            img = kids[0].get("media_url")
        posts.append({"caption": (m.get("caption") or "").strip(), "url": m.get("permalink") or "",
                      "posted_on": (m.get("timestamp") or "")[:10], "image_url": img or ""})
    return posts


def dig_venue(source_name: str, days: int = 21) -> list:
    handle, venue = VENUES[source_name]
    posts = iw.posts_for(source_name, [handle])
    via = "web session"
    if not posts:
        posts = _graph_posts(handle)
        via = "graph api"
    print(f"  {source_name} @{handle} [{via}]: {len(posts)} posts")
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    sp = Path(os.environ.get("TEMP", "/tmp")) / "venue_flyers"
    sp.mkdir(parents=True, exist_ok=True)
    events = []
    for p in posts:
        img = p.get("image_url")
        pdate = p.get("posted_on") or ""
        if not img or (pdate and pdate < cutoff):
            continue
        fp = sp / f"{source_name}_{p.get('url','').rstrip('/').split('/')[-1] or 'x'}.jpg"
        try:
            req = urllib.request.Request(img, headers={"User-Agent": "Mozilla/5.0"})
            fp.write_bytes(urllib.request.urlopen(req, timeout=30).read())
        except Exception as e:
            print(f"    download failed: {e}")
            continue
        found = _vision_events(str(fp), venue, pdate, p.get("caption", ""))
        cap_dates = _caption_dates(p.get("caption", ""), pdate)
        for e in found:
            if e.get("name") and e.get("date") and _caption_conflict(e["date"], cap_dates):
                print(f"    DROP {e.get('name')} {e.get('date')}: caption says {sorted(cap_dates)}")
                continue
            if e.get("name") and e.get("date"):
                e["venue"] = venue
                e["source"] = "venue_flyer_dig"
                e["url"] = p.get("url", "")
                e["from_post"] = pdate
                events.append(e)
        if found:
            print(f"    {pdate}: +{len([e for e in found if e.get('date')])} dated event(s)")
    return events


def run_dig(source_names: list, days: int = 21) -> dict:
    all_events = []
    for s in source_names:
        try:
            all_events.extend(dig_venue(s, days))
        except Exception as e:
            print(f"  {s}: FAILED {e}")
    # dedup by (name, date)
    seen, deduped = set(), []
    for e in all_events:
        k = (e.get("name", "").lower().strip(), e.get("date"))
        if k not in seen:
            seen.add(k)
            deduped.append(e)
    payload = {"generated_at": None, "count": len(deduped), "events": deduped}
    CANDIDATES.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def _name_words(name: str) -> set:
    w = re.sub(r"'s\b", "", (name or "").lower())
    return {t for t in re.findall(r"[a-z0-9]+", w) if t not in {"the", "a", "with", "and", "at", "of"}}


def _rephrased_dupe(name: str, date: str, url: str, manual: list) -> bool:
    """2026-12-21 sunday-ops: vision words the same flyer differently each week, so the
    exact (name, date) check let 'Elote's Holiday Dinner & Drag Show' and 'Elote Holiday
    Dinner & Drag Show' (same reel, same date) both into manual_events. Same date + same
    post URL + mostly the same words = the same event."""
    a = _name_words(name)
    for m in manual:
        if m.get("date") != date or not url or m.get("url") != url:
            continue
        b = _name_words(m.get("name", ""))
        if a and b and len(a & b) / min(len(a), len(b)) >= 0.6:
            return True
    return False


def promote_candidates() -> dict:
    """Move FUTURE-dated dig captures into data/manual_events.json (the site's
    trusted manual feed), deduped. Only future events, only from the trusted
    venue accounts. The Monday preflight + sanity gates remain the safety net,
    mirroring the email intake's trusted-sender auto-publish pattern."""
    manual_path = ROOT / "data" / "manual_events.json"
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        cand = json.loads(CANDIDATES.read_text(encoding="utf-8")).get("events", [])
    except Exception:
        return {"promoted": 0, "reason": "no candidates"}
    try:
        raw = json.loads(manual_path.read_text(encoding="utf-8"))
        manual = raw.get("events", raw) if isinstance(raw, dict) else raw
    except Exception:
        manual, raw = [], []
    have = {((e.get("name") or "").lower().strip(), e.get("date")) for e in manual}
    promoted = 0
    for e in cand:
        name, date = (e.get("name") or "").strip(), e.get("date")
        if not name or not date or date < today:
            continue
        if (name.lower(), date) in have or _rephrased_dupe(name, date, e.get("url", ""), manual):
            continue
        manual.append({
            "name": name, "date": date, "time": e.get("time", ""),
            "venue": e.get("venue", ""), "url": e.get("url", ""),
            "source": "venue_flyer_dig", "priority": 2,
        })
        have.add((name.lower(), date))
        promoted += 1
    if promoted:
        if isinstance(raw, dict):
            raw["events"] = manual
            manual_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            manual_path.write_text(json.dumps(manual, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"promoted": promoted}


def _selftest() -> int:
    assert "ybr_ig" in VENUES
    assert callable(_vision_events) and callable(dig_venue)
    cap = "Join us for our next brunch on December 12th. Tickets at elotetulsa.com"
    cd = _caption_dates(cap, "2026-11-14")
    assert cd == {"2026-12-12"}, cd
    assert _caption_conflict("2026-12-14", cd)          # the real W51 miss
    assert not _caption_conflict("2026-12-12", cd)
    assert not _caption_conflict("2027-01-09", cd)      # other month: caption silent
    assert not _caption_conflict("2026-12-14", set())   # no caption date: trust vision
    assert _caption_dates("New Year's Eve party Dec 31st", "2026-12-20") == {"2026-12-31"}
    assert _caption_dates("see you January 9", "2026-12-20") == {"2027-01-09"}
    _m = [{"name": "Elote's Holiday Dinner & Drag Show", "date": "2026-12-26", "url": "u1"}]
    assert _rephrased_dupe("Elote Holiday Dinner & Drag Show", "2026-12-26", "u1", _m)
    assert not _rephrased_dupe("Elote Holiday Dinner & Drag Show", "2026-12-27", "u1", _m)
    assert not _rephrased_dupe("Bingo Night", "2026-12-26", "u1", _m)
    assert _rephrased_dupe("Golden Gays NYE Karaoke with @effontanez", "2026-12-31", "u2",
                           [{"name": "Golden Gays Karaoke NYE with @effontanez", "date": "2026-12-31", "url": "u2"}])
    print("venue_flyer_dig selftest OK")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--venue", help="one source_name, e.g. ybr_ig")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--days", type=int, default=21)
    ap.add_argument("--promote", action="store_true", help="also add future captures to manual_events.json")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(_selftest())
    srcs = list(VENUES) if a.all else ([a.venue] if a.venue else ["ybr_ig"])
    res = run_dig(srcs, a.days)
    print(f"\n{res['count']} candidate dated events -> {CANDIDATES.name}")
    vs = VISION_STATS
    print(f"vision reads: {vs['calls']} calls, {vs['failed']} failed")
    if vs["calls"] and vs["failed"] * 2 >= vs["calls"]:
        print(f"VISION BROKEN: {vs['failed']}/{vs['calls']} flyer reads failed; last: {vs['last_error']}")
        if a.promote:
            promote_candidates()
        sys.exit(3)
    for e in res["events"]:
        print(f"  {e.get('date')} | {e.get('name')} @ {e.get('venue','')[:25]}")
    if a.promote:
        pr = promote_candidates()
        print(f"promoted {pr['promoted']} future event(s) into manual_events.json")


if __name__ == "__main__":
    main()
