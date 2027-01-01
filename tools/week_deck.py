"""Draw the week's slides from the homepage's own list (round 5, 2026-12-11).

The review found the gallery under "This week, in ten slides" showing Monday's deck: other times, venues, flamingo
scores, picks and day counts than the list above it. This draws the deck from data/events/<wk>_rendered.json
(written by tools/gen_website_html.py from the page it just built): per day, the page's picks in order (top pick
first, the slide's pink box), then every other row, each with the page's title, time, venue, score and line.

It writes the PNGs and their Instagram copies to docs/posts/<wk>/ and a manifest whose list_digest is the page's,
so the gallery shows these slides and nothing else. It never posts anything.

  python tools/week_deck.py 2026-W50
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def slide_event(r):
    """One page row as the slide renderer reads it."""
    return {"name": r["name"], "date": r["date"], "time": r.get("shown_time") or r.get("time") or "",
            "venue": r.get("venue") or "", "url": r.get("url") or "", "description": r.get("line") or "",
            "slide_description": r.get("line") or "", "_site_score": int(r["score"]), "source": "homepage",
            "_pick": bool(r.get("pick")), "badge": r.get("badge") or "", "hook": r.get("hook") or "",   # the edited day's headline (tools/day_plan.py)
            "_no_pick": bool(r.get("plain"))}   # neither special, gay nor citywide: listed, never boxed


def build(wk, root=ROOT, out_dir=None):
    rendered = json.load(open(os.path.join(root, "data", "events", f"{wk}_rendered.json"), encoding="utf-8"))
    deck, digest = rendered.get("deck") or {}, rendered.get("list_digest") or ""
    if not deck or not digest:
        raise SystemExit("the rendered list has no deck spec; rebuild the homepage first (tools/gen_website_html.py)")
    events_by_day = {d: [slide_event(r) for r in deck[d]["rows"]] for d in DAYS}
    eotw = []
    for x in rendered.get("eotw") or []:
        hit = next((e for e in events_by_day.get(_day_of(x["date"]), []) if e["date"] == x["date"]
                    and e["name"] == x["name"]), None)
        eotw.append(hit or slide_event(dict(x, pick=True)))

    from content import image_maker as im
    drawn = {}
    real = im.make_day_slide

    def spy(day, events, also_happening=None, total_day_events=0):
        # the slide shows the page's picks and nothing else: a day with one pick shows one, and the count covers
        # the rest (round 5: Wednesday's slide topped up with two museum listings the page does not pick)
        events = [e for e in events if e.get("_pick")]
        drawn[day] = {"shown": [{"name": e["name"], "time": e.get("time", ""), "venue": e.get("venue", ""),
                                 "score": im._flamingo_score(e), "line": e.get("slide_description", ""), "hook": e.get("hook", "")}
                                for e in events if not im._is_garbage(e)][:4],
                      "total": total_day_events}
        img = real(day, events, also_happening=also_happening, total_day_events=total_day_events)
        # the order the slide actually drew its picks in (start time) and which one carries the pink TOP PICK box, so
        # tools/check_home_v2.py can hold the page's pick cards to the same order (round 6: they disagreed)
        lay = dict(im.LAST_DAY_LAYOUT)
        order = lay.get("order") or []
        drawn[day]["drawn"] = [e.get("name") for e in order]
        at = lay.get("feat_idx", 0)
        drawn[day]["top"] = order[at].get("name") if order and at >= 0 else ""   # -1: no box that day
        drawn[day]["text"] = lay.get("text", "")   # the words as the drawn slide shows them, so a check can read the picture and not the plan
        return img

    im.make_day_slide = spy
    from tools.home_v2 import LABELS
    labels0, legend0 = dict(im.FLAMINGO_LABELS), dict(im.LEGEND_LABELS)
    im.FLAMINGO_LABELS.update({n: LABELS[n] for n in range(1, 6)})
    im.LEGEND_LABELS.update({n: LABELS[n] for n in range(1, 6)})
    try:
        dates = sorted(deck[d]["date"] for d in DAYS)
        from datetime import datetime
        d0, d1 = (datetime.strptime(x, "%Y-%m-%d") for x in (dates[0], dates[-1]))
        date_range = f"{d0.strftime('%b')} {d0.day} - {d1.strftime('%b')} {d1.day}"
        logo = os.path.join(root, "assets", "logo.png")
        images = im.create_carousel({}, "all", date_range, logo if os.path.exists(logo) else None,
                                    events_by_day=events_by_day, featured_event=eotw[0] if eotw else None,
                                    featured_events=eotw or None,
                                    day_totals={d: deck[d]["count"] for d in DAYS},
                                    specials=rendered.get("specials"), week_count=rendered.get("count"))
    finally:
        im.make_day_slide = real
        im.FLAMINGO_LABELS.update(labels0)
        im.LEGEND_LABELS.update(legend0)

    out_dir = out_dir or os.path.join(root, "docs", "posts", wk)
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if f.startswith("all__") and (f.endswith(".png") or f.endswith(".ig.jpg")):
            os.remove(os.path.join(out_dir, f))
    paths = im.save_carousel(images, out_dir, "all_")
    from pathlib import Path
    from tools.ig_media_guard import prepare_asset
    for p in paths:
        prepare_asset(Path(p), Path(out_dir))
    lr = os.path.join(out_dir, "layout_report.json")
    layout = json.load(open(lr, encoding="utf-8")) if os.path.exists(lr) else {}
    if os.path.exists(lr):
        os.remove(lr)  # docs/ is published; the report belongs with the manifest

    man_path = os.path.join(root, "data", "posts", wk, "slide_manifest.json")
    old = {}
    if os.path.exists(man_path):
        old = json.load(open(man_path, encoding="utf-8"))
        keep = man_path.replace(".json", ".before-week-deck.json")
        if not os.path.exists(keep):
            shutil.copy2(man_path, keep)
    carry = old.get("carry_rows")
    if carry is None:
        carry = list(old.get("all_shown") or []) + [r for rows in (old.get("featured_by_day") or {}).values() for r in rows]
    from tools import site_list as _sl
    # the carried rows go through the same copy check as the picks: a model-written rule of the night the source never
    # gave comes out (round 8: "reading is strictly optional" sat in two carried copies of the book club's row)
    carry = [dict(r, **{f: _sl.supported_copy(r, r[f]) for f in ("description", "website_description", "slide_description") if r.get(f)})
             if isinstance(r, dict) else r for r in (carry or [])]

    # featured_by_day is read as full event records by preflight_post, send_newsletter, final_deck_review and the
    # pipeline tests (time, venue, source, descriptions), so each page pick carries its own record from the week
    # file or the first deck, not just a name and a date; its slide_description is the line the slide prints
    full = {}
    week_file = os.path.join(root, "data", "events", f"{wk}_all.json")
    week_rows = json.load(open(week_file, encoding="utf-8")) if os.path.exists(week_file) else []
    if isinstance(week_rows, dict):
        week_rows = week_rows.get("events") or []
    # the week file (with its snapshot fixes) first; the first deck's rows only for what the week file lost
    for e in list(week_rows) + list(carry or []):
        if isinstance(e, dict) and e.get("name"):
            full.setdefault((e["name"], e.get("date", "")), []).append(e)
    from tools import site_list as _sl

    def record(r, e):
        raw = r.get("raw_name") or r["name"]
        cands = full.get((raw, r["date"])) or [{}]
        # the record for the place the page lists (W50 Rose Rock: the Equality Center's 6:00 PM entry and the theatre's
        # corrected 7:00 PM one share a title), and always the page's own time, venue and link, which the slide prints
        base = dict(next((c for c in cands if _sl.venue_key(c.get("venue", "")) == _sl.venue_key(r.get("venue", ""))), cands[0]))
        base.update({"name": raw, "date": r["date"], "time": r.get("time") or "", "venue": r.get("venue") or "",
                     "url": r.get("url") or base.get("url") or "", "slide_description": r.get("line") or "", "hook": r.get("hook") or "",
                     "flamingo": r.get("score", base.get("flamingo"))})
        base.setdefault("source", "homepage")
        # the title as the page shows it ("Bingo for a Benefit", not "BINGO FOR A BENEFIT"); `name` stays the raw title
        # because home_v2.day_picks finds the pick again by it (round 7)
        from tools.home_v2 import shown_title
        base["shown_name"] = shown_title(base)
        # only what the copy's source supports: OKEQ's calendar header with its own time, and model-written room
        # details the source never gave, come out; the house voice stays (round 7, tools/site_list.supported_copy)
        for f in ("description", "website_description"):
            if base.get(f):
                base[f] = _sl.supported_copy(base, base[f])
        # the sentence the slide prints, checked against the event's own page (tools/own_lines.py), is the pick's short copy
        # everywhere: Tuesday's newsletter prints this field, and it used to print the first deck's unchecked one (2026-12-30)
        # Without one it prints nothing: the stock sentence called David Spade "where you go to be around your people" (2026-12-31)
        base["description"] = r.get("line") or ("" if base.get("voice_source") != "llm" else base.get("description") or "")
        # and its long copy is what its own page prints, not the paragraph written before anyone had read the source
        # ("have one song request ready", for a casino band nobody had looked up)
        if base.get("own_line"):
            from tools.home_v2 import event_line
            base["website_description"] = event_line(base, limit=320)
        if r.get("hook"):   # the edited day's sentence: a second reader has held it against the event's own page (tools/day_plan.py)
            base["own_line"] = " ".join(x for x in (r.get("line"), base.get("own_line")) if x)
        return base

    def slim(e):
        from tools.home_v2 import shown_title
        return {k: e.get(k, "") for k in ("name", "date", "time", "venue", "url", "description", "slide_description")} | {
            "flamingo": im._flamingo_score(e), "source": "homepage", "shown_name": shown_title(e)}

    def hero(e, x):
        """The event of the week, with the long copy its own page shows (the check before posting reads it)."""
        r = record(x, e)
        return slim(e) | {k: r[k] for k in ("website_description", "voice_passed", "voice_source", "human_verified") if r.get(k)}
    picks = {d: [slim(e) for e, r in zip(events_by_day[d], deck[d]["rows"]) if r["pick"]] for d in DAYS}
    manifest = {"week_key": wk, "post_type": "all", "date_range": date_range,
                "eotw": [hero(e, x) for e, x in zip(eotw, rendered.get("eotw") or [])], "manual_eotw_keys": old.get("manual_eotw_keys") or [],
                # the page's picks, by their raw titles so home_v2.day_picks finds them again on the next build, top
                # pick first, each a full record
                "featured_by_day": {d: [record(r, e) for e, r in zip(events_by_day[d], deck[d]["rows"]) if r["pick"]]
                                    for d in DAYS},
                "slide_picks": picks,
                "all_shown": [slim(e) for d in DAYS for e in events_by_day[d]],
                "slide_count": len(paths), "list_digest": digest, "drawn_from": "homepage",
                "deck_check": {d: {"shown": drawn.get(d, {}).get("shown", []), "total": drawn.get(d, {}).get("total", 0),
                                   "drawn": drawn.get(d, {}).get("drawn", []), "top": drawn.get(d, {}).get("top", ""),
                                   "text": drawn.get(d, {}).get("text", ""),
                                   "page_count": deck[d]["count"]} for d in DAYS},
                "layout_warnings": layout.get("warnings", []),
                # the cover's seasonal lines as drawn, so a line that names a kind of event can be held to the week
                # (round 8: the cover promised "NYE plans" on a week with none)
                "cover_tagline": (im.LAST_COVER or {}).get("tagline", ""),
                "cover_footer": (im.LAST_COVER or {}).get("footer", ""),
                # what the cover names, best first ([] when it leads with the event of the week alone)
                "cover_specials": (im.LAST_COVER or {}).get("specials", []),
                "carry_rows": carry}
    os.makedirs(os.path.dirname(man_path), exist_ok=True)
    json.dump(manifest, open(man_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return manifest, paths


def _day_of(iso):
    from datetime import datetime
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%A")


if __name__ == "__main__":
    wk = sys.argv[1] if len(sys.argv) > 1 else None
    if not wk:
        raise SystemExit("usage: python tools/week_deck.py <week key, e.g. 2026-W50>")
    m, ps = build(wk)
    print(f"[week_deck] {wk}: {len(ps)} slides drawn from the homepage list (digest {m['list_digest']})")
    for d in DAYS:
        c = m["deck_check"][d]
        print(f"  {d}: page {c['page_count']}, slide shows {len(c['shown'])} + {max(0, c['total'] - len(c['shown']))} more")
    if m["layout_warnings"]:
        print(f"  layout warnings: {len(m['layout_warnings'])}")
