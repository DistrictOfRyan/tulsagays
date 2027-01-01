"""The daily @tulsagays story: tonight's three picks, then a "More tonight" list, each with a tappable tulsagays.com link.

  python tools/tonight_story.py --frame picks                      draw tonight's story; posts nothing
  python tools/tonight_story.py --frame list --date 2026-12-26     draw another day (never posts)
  python tools/tonight_story.py --frame picks --publish            post it (needs the approval on file)
  python tools/tonight_story.py --selftest                         the posting window, no network

Why (2026-12-24): the weekly slideshow holds three picks a day and the feed is quiet on the other days. The story
carries that evening, and its link sticker is the only tappable link Instagram allows from a computer.

What it lists: the website's finished list for the week (data/events/<week>_rendered.json), so the story never shows a
row the site dropped, merged or called off. On top of that a row must start at 5 PM or later, name a place, be
confirmed by its source (tools/truth_status.py, the same rule the slides use), not be cancelled, and not be a service
or a support meeting. LGBTQ+ rows come first, by the website's own score.
Closed computer: --hold hands the story to Meta days ahead (~/.claude/scripts/story_ahead.py does the whole week), and
--publish then only checks that Meta posted it, posting it from here if Meta didn't.
When it posts: 4 PM to 6 PM Central every day, Thursday before 5 PM. Fridays since 2026-12-25, for this
story only; everything else keeps the no-Friday rule.
How: ~/.claude/scripts/bs_story.py through Meta Business Suite (the Graph API can't add a link sticker). If that fails
before sharing, the story goes out through the Graph API with the address printed on it. Exit 0 ok, 1 failed, 2 refused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import config  # noqa: E402
import truth_status  # noqa: E402
from content import holiday_theme as HT  # noqa: E402
from content import image_maker as IM  # noqa: E402
from post_promo import _central_now  # noqa: E402
from scraper import runner as R  # noqa: E402

HOME = Path.home() / ".tulsagays-social"
STATE, APPROVAL = HOME / "tonight_story.json", HOME / "tonight_story_approval.json"
BS_STORY = Path.home() / ".claude" / "scripts" / "bs_story.py"
FIRST_DAY = date(2026, 12, 25)
LINK = "https://www.tulsagays.com/?utm_source=instagram&utm_medium=story&utm_campaign="
EVENING = 17 * 60
NOT_A_NIGHT_OUT = re.compile(r"\b(support group|study & support|aa meeting|al-anon|meeting|zoom|virtual|worship|sunday service|clinic|"
                             r"webinar|class|workshop|gather for good)\b", re.I)
# Venue words -> Instagram account. Each account was read back from Instagram on 2026-12-24 and names the venue itself
# (@circle_cinema, for one, is a different business). A venue that is not here is simply not tagged.
HANDLES = {"club majestic": "clubmajestictulsa", "tulsa eagle": "tulsaeagle", "elote": "elotetulsa", "philbrook": "philbrookmuseum",
           "mercury lounge": "mercuryloungetulsa", "lowdown": "lowdowntulsa", "vanguard": "vanguardtulsa",
           "bricktown comedy": "bricktowncomedytulsa", "hard rock": "hardrocktulsa", "guthrie green": "guthriegreen",
           "circle cinema": "circlecinema", "cain's ballroom": "cainsballroom", "equality center": "oklahomansforequality",
           "magic city books": "magiccitybooks", "dvl": "dvltulsa", "performing arts center": "tulsapac", "open eye yoga": "openeyeyoga"}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def handle_for(venue: str):
    v = venue.lower().replace("\u2019", "'")
    return next((h for k, h in HANDLES.items() if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", v)), None)


def wrong_day(name: str, day: date) -> bool:
    """'Weekend Karaoke: Friday and Saturday Nights' listed on a Sunday (2026-12-27) is not on tonight."""
    named = {w for w in WEEKDAYS if re.search(rf"\b{w}s?\b", name.lower())}
    return bool(named) and WEEKDAYS[day.weekday()] not in named


def confirmed_live(e: dict) -> bool:
    """A bar's own Instagram post or a Facebook event card, read now, that agrees with the row's date. The weekly pass
    runs on Monday, so a post from Tuesday is never in its confirmed list."""
    import auto_verify_featured as AV
    import fb_event_truth as FT
    for u in dict.fromkeys([e.get("url") or ""] + list(e.get("source_urls") or [])):
        try:
            if re.search(r"instagram\.com/(p|reel)/", u):
                text, title, err = AV.fetch(u)
                if not err and AV.judge(e, text, title, single_post=True).get("ok"):
                    return True
            elif "facebook.com/events/" in u:
                og = FT.parse_og(FT.fetch_og(u) or "")
                if og and og.get("year") and FT.verdict_for(e, og, FT._metro())[0] == "ok":
                    return True
        except Exception:
            continue
    return False


def week_key(day: date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def scores(wk: str) -> dict:
    """(name, date) -> the score the website shows, from the week's finished deck rows and share pages."""
    out = {}
    d = json.loads((ROOT / "data" / "events" / f"{wk}_rendered.json").read_text(encoding="utf-8"))
    for block in (d.get("deck") or {}).values():
        for r in block.get("rows") or []:
            out[(r.get("raw_name") or r.get("name"), r.get("date"))] = r.get("score") or 0
    return out


def shown_name(name: str) -> str:
    """Whole name when it is short, else as many of its leading parts as fit: 'Dinner & Drag: Dec. 26th - ...' -> 'Dinner & Drag'."""
    n = re.sub(r"\s*\((all ages|21\+|18\+)\)\s*$", "", IM.clean_text(name), flags=re.I)
    if len(n) <= 42:
        return n
    best = ""
    for m in list(re.finditer(r"\s*[:|]\s+|\s+-\s+|\s+@\s+", n)):
        head = n[:m.start()].strip()
        if 9 <= len(head) <= 42 and not re.search(r"\d(st|nd|rd|th)$", head):
            best = head
    return best or n


def to_come(e, start: int):
    """The row's hours from `start` on, or "" when it is over. A day with two shows is two hours: Les Miserables' Saturday, 2:00 PM
    and 7:30 PM, went by its first one and would have been missing from the evening's story (2026-12-31)."""
    from content.textclean import show_times
    from tools.site_list import showtimes   # the two hours a source gives in its own words, as the page reads them
    shows = [x for x in (e.get("shows") or []) if x]
    shows = shows if len(shows) > 1 else show_times(e.get("time")) or showtimes(" ".join(str(e.get(f) or "") for f in ("source_description", "description")))
    if len(shows) < 2:
        return e.get("time", "") if start <= IM._parse_event_time(e.get("time", "")) < 9999 else ""
    return " & ".join(x for m, x in sorted({(IM._parse_event_time(x), x) for x in shows}) if start <= m < 9999)


def rows_from(day: date, start: int = EVENING, all_day: bool = False):
    """(problems, the day's rows we may show that start at `start` or later, how many the website has). morning_story.py
    asks from an earlier hour; the rules are the same. all_day: what has no hour because it is simply open (an exhibit) too."""
    wk = week_key(day)
    p = ROOT / "data" / "events" / f"{wk}_rendered.json"
    if not p.exists():
        return [f"the website list for {wk} is missing"], [], 0
    ev = [e for e in json.loads(p.read_text(encoding="utf-8"))["events"] if e.get("date") == day.isoformat()]
    ts, site = truth_status.load(wk), scores(wk)
    evening = [e for e in ev if (to_come(e, start) or all_day and not (e.get("time") or "").strip()) and not R._is_clearly_not_lgbtq(e)]
    rows = []
    for e in evening:
        text = f"{e.get('name', '')} {e.get('venue', '')}"
        venue = IM.clean_venue(e.get("venue") or "")
        if (IM._is_garbage(e) or e.get("_hide_reason") or R._is_never_feature(e) or not venue or NOT_A_NIGHT_OUT.search(text)
                or wrong_day(e.get("name", ""), day) or HT.is_solemn(e)):
            continue
        s = site.get((e.get("name"), e.get("date"))) or IM._flamingo_score(e)
        if any(R._same_event_by_venue(e, x) for x in rows):
            continue
        if not (ts.featurable(e) or (s >= 4 and confirmed_live(e))):
            continue
        hours = to_come(e, start)
        rows.append(dict(e, time=hours, _site_score=s, _venue=venue, _t=IM._parse_event_time(hours) if hours else start))
    return [], rows, len(evening)


def tonight(day: date):
    """(problems, rows best first, how many evening rows the website has)."""
    problems, rows, total = rows_from(day)
    if problems:
        return problems, [], 0
    # The order the slides, the page and the Reel use (tools/specials.py): specials, then other things that are not on
    # every week, then the regular nights; small straight filler last. At most two rows per venue, three picks, three venues.
    from tools import specials as S
    wk = week_key(day)
    everything = json.loads((ROOT / "data" / "events" / f"{wk}_rendered.json").read_text(encoding="utf-8"))["events"]
    book = S.Book(wk, rows=everything)
    order = {id(e): n for n, e in enumerate(S.day_order(book, day.isoformat(), rows, confirmed=lambda e: True))}
    last = len(order)   # not len(rows): a list reads as empty while it is being sorted, which put filler second
    rows.sort(key=lambda e: (order.get(id(e), last), -e["_site_score"], e["_t"]))
    for e in rows:
        e["_badge"] = S.badge(book, e)
        e["_weekly"] = book.weekly(e)
        e["_no_pick"] = not (book.label(e) or S.relevant(e))
    place = lambda e: handle_for(e["_venue"]) or " ".join(e["_venue"].lower().split()[:2])
    first, more, seen = [], [], {}
    for e in rows:
        k = place(e)
        seen[k] = seen.get(k, 0) + 1
        if seen[k] == 1 and len(first) < 3:
            first.append(e)
        elif seen[k] <= 2:
            more.append(e)
    out = first + more
    return [], out, total


def card(e, name="", why=None) -> dict:
    """One event as content/brand/scenes.py wants it. Stock copy says nothing, so only the line written for this event is shown."""
    from content.textclean import short_clock
    own = e.get("voice_passed") and e.get("voice_source") == "llm"
    venue = re.sub(r" Hotel & Casino Tulsa$", " Casino", e["_venue"])
    if e.get("_weekly") and e.get("_badge"):
        venue += f" · {e['_badge']}"   # a regular night filling a gap says so
    return dict(title=name or shown_name(e["name"]), venue=venue, tag=e.get("_badge") or "", no_pick=bool(e.get("_no_pick")), time=short_clock(e["time"]),
                why=(IM.clean_text(e.get("slide_description") or "") if own else "") if why is None else why, score=e["_site_score"])


def picks_story(day: date, title: str, foot: str, cards: list, out: Path, link: bool) -> Path:
    """Three picks in start-time order. The box is on the day's best one, wherever it falls."""
    from content.brand import scenes
    order = sorted(range(len(cards)), key=lambda i: cards[i][0])
    blocks = [("lead", cards[i][1], cards[i][1].get("tag") or "Top pick", 62) if i == 0 and not cards[i][1].get("no_pick")
              else ("row", cards[i][1]) for i in order]
    scenes.story(day, title, f"{day:%A}, {day:%B} {day.day}", blocks, foot, out, link, tagged=True)
    return out


def draw_picks(rows, total, day: date, out: Path, link=True) -> Path:
    return picks_story(day, "Tonight", "Everything else tonight", [(e["_t"], card(e)) for e in rows[:3]], out, link)


def draw_list(rows, left, day: date, out: Path, link=True) -> Path:
    from content.brand import scenes
    rows = sorted(rows, key=lambda e: e["_t"])
    scenes.story(day, "More tonight", f"{day:%A}, {day:%B} {day.day}", [("row", card(e)) for e in rows], f"+{left} more on the full list" if left > 0 else "The full list", out, link)
    return out


def tags_for(rows) -> list:
    return list(dict.fromkeys(h for h in (handle_for(e["_venue"]) for e in rows[:3]) if h))


def window(now: datetime) -> str:
    """'' = post now, otherwise why not."""
    if now.date() < FIRST_DAY:
        return f"the first Tulsa story is {FIRST_DAY}"
    why = "it is Thursday night (Central)" if now.weekday() == 3 and now.hour >= 17 else ""
    if why:
        return why
    return "" if 16 <= now.hour < 18 else f"it is {now:%H:%M} Central; the story goes out between 16:00 and 18:00"


SLOT = {"picks": 20, "list": 24}  # minutes past 4 PM Central


def slot(day: date, frame: str) -> datetime:
    return datetime(day.year, day.month, day.day, 16, SLOT[frame])


def signature(rows, extra) -> str:
    """Changes when what the story says changes: that is when a held story has to be swapped. The "N more" counter is left
    out: a count moving by one is not worth taking a story down for."""
    body = [[shown_name(e["name"]), e["time"], e["_venue"], e.get("slide_description") or ""] for e in rows]
    from content.brand.scenes import LOOK  # a new look swaps the stories Meta is already holding
    return hashlib.sha1(json.dumps([body, extra, LOOK]).encode()).hexdigest()[:16]


def save(st: dict, key: str) -> None:
    """Write this one key into the file as it is now: the hold run and the posting run can overlap."""
    HOME.mkdir(parents=True, exist_ok=True)
    now = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if key in st:
        now[key] = st[key]
    else:
        now.pop(key, None)
    STATE.write_text(json.dumps(now, indent=1), encoding="utf-8")


def bs():
    sys.path.insert(0, str(BS_STORY.parent))
    import bs_story
    return bs_story


def settle(st: dict, key: str) -> str:
    """A story Meta was holding: did it post? '' = it didn't and nothing is held any more, so post it here."""
    at, now = datetime.fromisoformat(st[key]["held"]), _central_now().replace(tzinfo=None)
    mid = bs().posted_at("tulsa", at)
    if mid:
        st[key].update(id=mid, how="link sticker", at=f"{at:%Y-%m-%dT%H:%M}")
        save(st, key)
        return f"POSTED {mid} link sticker by Meta at {at:%H:%M} tags {st[key].get('tags')}"
    if now < at + timedelta(minutes=6):
        return f"NOTHING TO DO: Meta is holding it for {at:%H:%M}"
    if not bs().unhold("tulsa", at):
        return "FAILED: Meta still lists it as scheduled after its time, look before posting again"
    if bs().posted_at("tulsa", at):  # it can go out while we look
        return settle(st, key)
    st.pop(key)
    save(st, key)
    return ""


def hold(st, key, day, frame, make, sig, tags) -> int:
    """2026-12-27: a closed computer must never skip a night. Every story is handed to Meta ahead of time, and Meta posts
    it whether or not this computer is on. A changed lineup takes the old one down before the new one goes up."""
    at, now, old = slot(day, frame), _central_now().replace(tzinfo=None), st.get(key) or {}
    if not APPROVAL.exists():
        print("REFUSED: the approval is not on file")
        return 2
    if old.get("id") or old.get("check"):
        print("NOTHING TO DO: already posted")
        return 0
    if old.get("held") and old.get("sig") in (sig, None):
        print("HELD already for", old["held"])
        return 0
    if at < now + timedelta(minutes=25):  # Meta needs 20 minutes' notice
        print("NOTHING TO DO: too close to its time, the regular run posts it")
        return 0
    if old.get("held"):
        if not bs().unhold("tulsa", datetime.fromisoformat(old["held"])):
            far = at > now + timedelta(hours=24)  # retried every two hours; a late swap is only a failure once it's close
            print("WAITING, will retry:" if far else "FAILED:", "the lineup changed but the held story would not come down:", old["held"])
            return 0 if far else 1
        st.pop(key)
        save(st, key)
        print("lineup changed: old story taken down")
    r = share_with_link(make(True), frame, tags, at)
    if r.get("scheduled") or r.get("exit") == 4:  # exit 4: it may be held, so never schedule a second one
        st[key] = {"id": None, "held": f"{at:%Y-%m-%dT%H:%M}", "sig": sig, "tags": r.get("mentions") or [], "how": "held by Meta"}
        save(st, key)
    print(f"HELD by Meta for {at:%Y-%m-%d %H:%M}" if r.get("scheduled") else f"FAILED: {r.get('error')}")
    return 0 if r.get("scheduled") else 1


def share_with_link(img: Path, frame: str, tags: list, at: datetime | None = None) -> dict:
    cmd = [sys.executable, "-X", "utf8", str(BS_STORY), "--city", "tulsa", "--image", str(img), "--link", LINK + ("tonight" if frame == "picks" else "more-tonight"),
           "--text", "tulsagays.com", "--share"]
    for t in tags[:3]:
        cmd += ["--mention", t]
    if at:
        cmd += ["--at", f"{at:%Y-%m-%dT%H:%M}"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=540)
        return json.loads((p.stdout or "").strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {"exit": 4, "error": "Business Suite did not finish in time"}
    except Exception as ex:
        return {"exit": 3, "error": f"the link route did not start: {ex}"}


def graph(path, token, data=None, method=None, **q):
    q["access_token"] = token
    u = "https://graph.facebook.com/v21.0/" + path
    body = urllib.parse.urlencode({**data, **q}).encode() if data is not None else None
    req = urllib.request.Request(u if body else u + "?" + urllib.parse.urlencode(q), data=body, method=method)
    try:
        return json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}")


def publish_plain(img: Path) -> str:
    """Fallback without a link sticker: hosted as an unpublished Page photo, posted by the Graph API, then removed."""
    import requests
    token, page, ig = config.TULSAGAYS_PAGE_ACCESS_TOKEN if hasattr(config, "TULSAGAYS_PAGE_ACCESS_TOKEN") else None, "1086906044497675", "17841441654786297"
    if not token:
        import os
        token = os.environ.get("TULSAGAYS_PAGE_ACCESS_TOKEN")
    if not token:
        raise RuntimeError("no Page token")
    with open(img, "rb") as f:
        r = requests.post(f"https://graph.facebook.com/v21.0/{page}/photos", data={"published": "false", "access_token": token},
                          files={"source": f}, timeout=90).json()
    if "id" not in r:
        raise RuntimeError(f"picture upload refused: {(r.get('error') or {}).get('message')}")
    try:
        url = max(graph(r["id"], token, fields="images")["images"], key=lambda i: i.get("width", 0))["source"]
        c = graph(f"{ig}/media", token, {"media_type": "STORIES", "image_url": url})
        if "id" not in c:
            raise RuntimeError(f"story refused: {(c.get('error') or {}).get('message')}")
        for _ in range(40):
            s = graph(c["id"], token, fields="status_code").get("status_code")
            if s == "FINISHED":
                break
            if s in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram could not process the story ({s})")
            time.sleep(3)
        m = graph(f"{ig}/media_publish", token, {"creation_id": c["id"]})
        for _ in range(6):
            if m.get("id") in {x["id"] for x in graph(f"{ig}/stories", token, fields="id").get("data", [])}:
                return m["id"]
            time.sleep(5)
        raise RuntimeError(f"story {m.get('id')} is not in our stories")
    finally:
        graph(r["id"], token, method="DELETE")


def selftest() -> int:
    from zoneinfo import ZoneInfo
    at = lambda mo, d, h, m=0, y=2026: datetime(y, mo, d, h, m, tzinfo=ZoneInfo("America/Chicago"))
    cases = [(at(12, 24, 16), False), (at(12, 25, 16), True), (at(12, 25, 18), False), (at(12, 26, 16), True), (at(12, 26, 15, 59), False), (at(12, 27, 17, 59), True),
             (at(12, 28, 18), False), (at(12, 31, 16, 30), True), (at(12, 31, 17), False), (at(1, 1, 16, y=2027), True)]
    wrong = [str(n) for n, want in cases if (window(n) == "") != want]
    names = [("Night 5: A Charlie Brown Christmas - The music of Vince Guaraldi (All Ages)", "Night 5: A Charlie Brown Christmas"),
             ("Dinner & Drag: Dec. 26th - There's some Ho Ho Ho's in this house!", "Dinner & Drag"), ("Heralds", "Heralds")]
    wrong += [a for a, b in names if shown_name(a) != b]
    more = [("Fri/Sat karaoke is not a Sunday event", wrong_day("Weekend Karaoke: Friday and Saturday Nights at Elote Cafe", date(2026, 12, 27))),
            ("it is a Saturday event", not wrong_day("Weekend Karaoke: Friday and Saturday Nights at Elote Cafe", date(2026, 12, 26))),
            ("a matinee is over by the evening, its second show is not", [to_come({"time": "2:00 PM & 7:30 PM"}, h * 60) for h in (9, 16, 20)] == ["2:00 PM & 7:30 PM", "7:30 PM", ""]),
            ("one hour, a range and two brunches", [to_come(x, 16 * 60) for x in ({"time": "9:00 PM"}, {"time": "5:00 PM - 10:00 PM"}, {"time": "2:00 PM"}, {"time": "11:00 AM", "shows": ["11:00 AM", "1:30 PM"]}, {"time": ""})]
             == ["9:00 PM", "5:00 PM - 10:00 PM", "", "", ""]),
            ("Elote is tagged", handle_for("Elote Cafe & Catering") == "elotetulsa"), ("an unknown room is not", handle_for("Garden Deva Sculpture") is None)]
    wrong += [n for n, ok in more if not ok]
    total = len(cases) + len(names) + len(more)
    print(f"selftest {total - len(wrong)}/{total}", wrong or "")
    return 1 if wrong else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", choices=("picks", "list"), default="picks")
    ap.add_argument("--date")
    ap.add_argument("--out")
    ap.add_argument("--plain", action="store_true", help="draw the version without the link sticker")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--hold", action="store_true", help="hand the story for --date to Meta now; Meta posts it on time even if this computer is off")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    now = _central_now()
    day = date.fromisoformat(a.date) if a.date else now.date()
    key = f"{day}-{a.frame}"
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if a.publish:
        if day != now.date() or not APPROVAL.exists():
            print("REFUSED: only today's story can be posted, and only with the approval on file")
            return 2
        if (st.get(key) or {}).get("held") and not st[key].get("id"):
            res = settle(st, key)
            if res:
                print(res)
                return 1 if res.startswith("FAILED") else 0
            print("Meta did not post it, so it goes out from here")
        if key in st:
            print("NOTHING TO DO: already posted today")
            return 0
        why = window(now)
        if why:
            print("NOTHING TO DO:", why)
            return 0
    problems, rows, total = tonight(day)
    if problems:
        print("REFUSED:", "; ".join(problems))
        return 2
    picks, rest = rows[:3], rows[3:11]
    if (a.frame == "picks" and len(picks) < 2) or (a.frame == "list" and len(rest) < 3):
        print(f"NOTHING TO DO: {len(rows)} confirmed evening events, too few for the {a.frame} frame")
        return 0
    tags = tags_for(picks) if a.frame == "picks" else []
    out = Path(a.out) if a.out else Path(tempfile.gettempdir()) / f"tulsagays_{key}.jpg"
    make = (lambda link: draw_picks(rows, total, day, out, link)) if a.frame == "picks" else (lambda link: draw_list(rest, total - 3 - len(rest), day, out, link))
    if a.hold:
        return hold(st, key, day, a.frame, make, signature(picks if a.frame == "picks" else rest, tags), tags)
    make(not a.plain)
    print(f"{key}: {out} | tags: {', '.join('@' + t for t in tags) or 'nobody'}")
    if not a.publish:
        for e in (picks if a.frame == "picks" else rest):
            print("  ", e["_site_score"], e["time"], "|", shown_name(e["name"]), "|", e["_venue"])
        return 0
    HOME.mkdir(parents=True, exist_ok=True)
    r = share_with_link(out, a.frame, tags)
    mid, how = r.get("id"), "link sticker"
    if not mid and r.get("exit") == 4:  # it may be live: a second copy is worse than a gap
        st[key] = {"id": None, "check": r.get("error"), "at": now.isoformat(timespec="minutes")}
        save(st, key)
        print("FAILED: shared but not seen on Instagram, look before posting again:", r.get("error"))
        return 1
    if not mid:
        print("no link sticker this time:", r.get("error"))
        try:
            mid, how = publish_plain(make(False)), "no link"
        except Exception as ex:
            print("FAILED:", ex)
            return 1
    st[key] = {"id": mid, "how": how, "tags": r.get("mentions") or [], "at": now.isoformat(timespec="minutes")}
    save(st, key)
    print("POSTED", mid, how, "tags", st[key]["tags"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
