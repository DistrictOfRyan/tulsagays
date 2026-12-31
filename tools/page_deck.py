"""The deck and the caption that go out are the page's own list (2026-12-30).

A rehearsal of the week of January 4 found three different answers to "what is special this week": the home page led with
an opening night, a new drag theme and a free first night of dodgeball, while the slides and the caption, picked by
main.py on their own, boxed Tea Party Tuesday, Thirsty Thursday and a Friday show that is on every Friday, and called a
monthly meeting the event of the week. The owner: "I want to highlight special events first and foremost as primary events,
and then just fill in the gaps with any repeating events". So the page's list is drawn, and nothing else is posted.

    python tools/page_deck.py [2027-W01]            redraw the week's posted deck and caption from the page's list
    python tools/page_deck.py 2027-W01 --caption    show the caption it would write, change nothing
    python tools/page_deck.py 2027-W01 --undo       put the first deck back
    python tools/page_deck.py --selftest

Run tools/gen_website_html.py before it (that writes data/events/<week>_rendered.json) and again after it, so the page shows
these slides. The first deck is kept in data/posts/<week>/first_deck/. Nothing here posts anything.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
KEEP = ("all_post.json", "slide_manifest.json", "layout_report.json", "final_review.json")
CAPTION_MOST = 6


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _slides(d: Path) -> list:
    return sorted(p for p in d.glob("all__*") if p.suffix in (".png", ".jpg"))


def keep_first(posts: Path) -> bool:
    """Copy the deck main.py drew aside, once per build: a deck already drawn from the page is never the first one."""
    if _json(posts / "slide_manifest.json").get("drawn_from") == "homepage" or not _slides(posts):
        return False
    aside = posts / "first_deck"
    aside.mkdir(exist_ok=True)
    for p in _slides(aside):
        p.unlink()
    for p in _slides(posts) + [posts / n for n in KEEP if (posts / n).exists()]:
        shutil.copy2(p, aside / p.name)
    return True


def undo(posts: Path) -> bool:
    aside = posts / "first_deck"
    if not (aside / "slide_manifest.json").exists():
        return False
    for p in _slides(posts):
        p.unlink()
    for p in aside.iterdir():
        shutil.copy2(p, posts / p.name)
    return True


def caption_events(rendered: dict) -> list:
    """What the caption writes about, best first: the page's event of the week, then its specials, then (in a thin week) the days' own
    leads that are not on every week. Each in the page's words, with why it is worth going this week."""
    deck = rendered.get("deck") or {}
    rows = [dict(r, day=d, lead=i == 0) for d in DAYS for i, r in enumerate((deck.get(d) or {}).get("rows") or [])]
    by_key = {}
    for r in rows:
        for n in (r.get("raw_name"), r.get("name")):
            by_key.setdefault((n, r.get("date")), r)
    top = (rendered.get("eotw") or [{}])[0]
    specials = rendered.get("specials") or []
    is_top = lambda c: (c["name"], c["date"]) in ((top.get("raw_name"), top.get("date")), (top.get("name"), top.get("date")))
    cards = sorted(specials, key=lambda c: 0 if is_top(c) else 1)   # stable: the rest stay best first
    out = []
    for c in cards:
        r = by_key.get((c["name"], c["date"])) or {}
        out.append({"name": c["title"], "date": c["date"], "time": r.get("shown_time") or r.get("time") or c["time"], "venue": r.get("venue") or c["venue"],
                    "price": c.get("price") or "", "why_now": c["tag"], "description": r.get("line") or c.get("short") or "", "url": r.get("url") or ""})
    have = {(c["name"], c["date"]) for c in cards}
    for r in rows:
        if len(out) >= 4 or not r["lead"] or not r.get("pick") or r.get("plain"):
            continue
        if (r.get("raw_name"), r.get("date")) in have or (r.get("name"), r.get("date")) in have or (r.get("badge") or "").startswith("Every "):
            continue
        out.append({"name": r["name"], "date": r["date"], "time": r.get("shown_time") or r.get("time") or "", "venue": r.get("venue") or "", "price": "",
                    "why_now": r.get("badge") or "", "description": r.get("line") or "", "url": r.get("url") or ""})
    return out[:CAPTION_MOST]


def misses(caption: str, events: list) -> list:
    """The events a caption leaves out, by the words of their title that carry it."""
    import re
    low = set(re.findall(r"[a-z0-9]+", caption.lower().replace("\u00e9", "e")))
    words = lambda n: [w for w in re.findall(r"[a-z0-9]+", n.lower().replace("\u00e9", "e")) if len(w) > 3 and w not in ("tulsa", "with", "night")]
    return [e["name"] for e in events if words(e["name"]) and sum(w in low for w in words(e["name"])) * 2 < len(words(e["name"]))]


def write_caption(week: str, rendered: dict, date_range: str) -> str:
    from content.generator import generate_post_caption
    from tools.preflight_post import correct_daynames
    events, best = caption_events(rendered), ""
    if not events:
        return ""
    for n in range(3):
        cap = generate_post_caption(events, "all", date_range, keep_order=True, count=rendered.get("count"))["caption"].replace("**", "")
        gone = misses(cap, events)
        if not gone:
            best = cap
            break
        best = best or cap
        print(f"[page_deck] caption {n + 1} of 3 leaves out {', '.join(gone)}")
    fixed, notes = correct_daynames(best, week)
    for x in notes:
        print(f"[page_deck] caption day name corrected: {x}")
    return fixed


def build(week: str, caption=write_caption) -> dict:
    from tools import week_deck
    posts = ROOT / "data" / "posts" / week
    rendered = _json(ROOT / "data" / "events" / f"{week}_rendered.json")
    if not rendered.get("deck") or not rendered.get("list_digest"):
        raise SystemExit("[page_deck] the page has not been built for this week; run tools/gen_website_html.py first")
    posts.mkdir(parents=True, exist_ok=True)
    kept = keep_first(posts)
    manifest, paths = week_deck.build(week)
    for p in _slides(posts):
        p.unlink()
    for p in paths:
        shutil.copy2(p, posts / os.path.basename(p))
    (posts / "layout_report.json").write_text(json.dumps({"warnings": manifest.get("layout_warnings") or []}, indent=2, ensure_ascii=False), encoding="utf-8")
    post = _json(posts / "all_post.json")
    new = caption(week, rendered, manifest["date_range"])
    post.update({"week": week, "post_type": "all", "date_range": manifest["date_range"], "caption": new or post.get("caption") or "",
                 "image_paths": [str(posts / os.path.basename(p)) for p in paths], "events_count": rendered.get("count") or post.get("events_count"),
                 "generated_at": datetime.now().isoformat(), "drawn_from": "homepage", "list_digest": rendered["list_digest"]})
    (posts / "all_post.json").write_text(json.dumps(post, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[page_deck] {week}: {len(paths)} slides and the caption now come from the page's list" + (" (the first deck is kept in first_deck/)" if kept else ""))
    for i, c in enumerate(manifest.get("cover_specials") or [], 1):
        print(f"  cover {i}. [{c['tag']}] {c['title']} | {c['date']} {c['time']} | {c['venue']} | {c['price']}")
    for d in DAYS:
        k = manifest["deck_check"][d]
        print(f"  {d}: {' / '.join(k['drawn'])} (box: {k['top'] or 'none'})")
    return manifest


def selftest() -> int:
    import tempfile
    row = lambda name, day, **kw: dict({"name": name, "raw_name": name, "date": day, "time": "8:00 PM", "venue": "Tulsa Eagle", "line": "A line.", "url": "https://x", "score": 5, "pick": True, "badge": ""}, **kw)
    card = lambda name, day, tag, **kw: dict({"name": name, "title": name, "date": day, "time": "8pm", "venue": "Tulsa Eagle", "price": "", "short": "", "tag": tag}, **kw)
    r = {"eotw": [{"name": "Homo Hotel Happy Hour", "raw_name": "HHHH raw", "date": "2027-01-08"}],
         "specials": [card("Les Miserables", "2027-01-08", "Opening night"), card("HHHH raw", "2027-01-08", "Once a month", title="Homo Hotel Happy Hour", price="Free")],
         "deck": {"Monday": {"rows": [row("Gaymer Night", "2027-01-04", badge="Every Monday")]}, "Tuesday": {"rows": [row("Two-step lessons", "2027-01-05")]},
                  "Wednesday": {"rows": [row("Casino DJ", "2027-01-06", plain=True)]}, "Friday": {"rows": [row("Homo Hotel Happy Hour", "2027-01-08", raw_name="HHHH raw", line="Name tags."), row("Les Miserables", "2027-01-08")]}}}
    ev = caption_events(r)
    assert [e["name"] for e in ev] == ["Homo Hotel Happy Hour", "Les Miserables", "Two-step lessons"], ev   # the banner first; no weekly night, no casino DJ
    assert ev[0]["why_now"] == "Once a month" and ev[0]["price"] == "Free" and ev[0]["description"] == "Name tags.", ev[0]
    assert misses("Les Mis\u00e9rables opens Friday. Two-step lessons too.", ev) == ["Homo Hotel Happy Hour"]
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        for n in ("all__01.png", "all__10.png"):
            (d / n).write_text("first " + n)
        (d / "slide_manifest.json").write_text('{"a": 1}')
        (d / "all_post.json").write_text('{"caption": "first"}')
        assert keep_first(d) and (d / "first_deck" / "all__10.png").read_text() == "first all__10.png"
        for p in _slides(d):
            p.unlink()
        (d / "all__01.png").write_text("page")
        (d / "slide_manifest.json").write_text('{"drawn_from": "homepage"}')
        (d / "all_post.json").write_text('{"caption": "page"}')
        assert not keep_first(d) and (d / "first_deck" / "all__01.png").read_text() == "first all__01.png"   # a second run never overwrites it
        assert undo(d) and [p.name for p in _slides(d)] == ["all__01.png", "all__10.png"] and _json(d / "all_post.json")["caption"] == "first"
        assert (d / "all__01.png").read_text() == "first all__01.png" and not undo(d / "nowhere")
    print("page_deck selftest OK")
    return 0


def main() -> int:
    import config
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--selftest" in sys.argv:
        return selftest()
    week = args[0] if args else config.current_week_key()
    if "--undo" in sys.argv:
        ok = undo(ROOT / "data" / "posts" / week)
        print(f"[page_deck] {week}: " + ("the first deck is back" if ok else "no first deck was kept"))
        return 0 if ok else 1
    if "--caption" in sys.argv:
        r = _json(ROOT / "data" / "events" / f"{week}_rendered.json")
        for e in caption_events(r):
            print("-", e["name"], "|", e["date"], e["time"], "|", e["venue"], "|", e["why_now"], "|", e["price"], "|", e["description"])
        print()
        print(write_caption(week, r, "this week"))
        return 0
    m = build(week)
    return 0 if m.get("slide_count") else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
