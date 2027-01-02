"""Acceptance checks for the v2 homepage (body.tgv2), 2026-12-11.

    python tools/check_home_v2.py hooks     # markup: v2 parts present, every pipeline hook kept
    python tools/check_home_v2.py legacy    # a page without body.tgv2 still gets the old markup
    python tools/check_home_v2.py browser   # 1440 + 390: no errors, no sideways scroll, controls work
    python tools/check_home_v2.py port      # the v2 layout: full lists, stacking filters, key, lines, images, nav
    python tools/check_home_v2.py tests     # tests/test_pipeline.py passes
    python tools/check_home_v2.py review    # an independent reviewer scored it 8+ (pass)
    python tools/check_home_v2.py commit    # the work is committed on site-format-v2

Exit 0 = met. Each check prints what it saw, so a failure says why.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
INDEX = os.path.join(DOCS, "index.html")
DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
REVIEW = os.environ.get("TG_REVIEW_FILE", os.path.join(os.environ.get("TEMP", "/tmp"), "claude", "s", "851659707428",
                                                          "scratchpad", "tg_design_review.json"))


def _week():
    sys.path.insert(0, ROOT)
    import config
    return config.current_week_key()


def deck_misses(rendered, featured_by_day):
    """Deck picks that are neither a card (by name, a merged twin's name, or a folded run's day) nor in the
    build's left_out list with a reason."""
    # the page writes a range dash as "to" ("2026 - 2027" -> "2026 to 2027"), so compare without either
    nn = lambda x: re.sub(r"[^a-z0-9]+", "", re.sub(r"\bto\b", " ", (x or "").lower()))
    on = set()
    for e in rendered.get("events", []):
        for n in [e.get("name", "")] + list(e.get("_merged_from") or []):
            on.add((nn(n), e.get("date", "")))
            for d in e.get("_run_dates") or []:
                on.add((nn(n), d))
    out = {(nn(x.get("name")), x.get("date", "")) for x in rendered.get("left_out", [])}
    miss = []
    for picks in featured_by_day.values():
        for p in picks or []:
            k = (nn(p.get("name")), p.get("date", ""))
            if k not in on and k not in out:
                miss.append(f"{p.get('date', '')} {p.get('name', '')[:40]}")
    return miss


def hooks():
    h = open(INDEX, encoding="utf-8").read()
    bad = []
    need = ['<body class="tgv2"', 'href="home.css"', "family=Anton", "<!-- FLAGS -->", "<!-- /FLAGS -->", "<!-- EVENTS-START -->", "<!-- EOTW-START -->",
            "<!-- EOTW-END -->", "<!-- DATE-RANGE -->", "<!-- /DATE-RANGE -->", "<!-- UPDATED -->", "<!-- /UPDATED -->",
            "<!-- COVERAGE -->", "<!-- /COVERAGE -->", "<!-- STATS -->", "<!-- /STATS -->", "data-nl-inline",
            "data-nl-link", "<footer", "gps-preferred-source", "function shareEvent(btn)", "function _slugify(s)",
            "document.querySelector('nav').classList.toggle('open')", 'src="js/home-v2.js"']
    bad += [f"missing {n}" for n in need if n not in h]
    a = h.find("<!-- EVENTS-START -->")
    if a < 0 or h.find("</main>", a) < 0:
        bad.append("no </main> after EVENTS-START")
    # every day comment is followed, before the next day, by the list the community injector writes into
    pos = [h.find(f"<!-- {d} -->") for d in DAYS]
    for i, d in enumerate(DAYS):
        if pos[i] < 0:
            bad.append(f"no <!-- {d} -->")
            continue
        nxt = min([p for p in pos if p > pos[i]] + [len(h)])
        if h.find('<div class="events-list">', pos[i], nxt) < 0:
            bad.append(f"{d}: no events-list before the next day")
    cards = re.findall(r'<li class="event-card ev[^"]*" id="([^"]+)" data-date="(\d{4}-\d\d-\d\d)" data-time="[^"]*"', h)
    rendered = json.load(open(os.path.join(ROOT, "data", "events", f"{_week()}_rendered.json"), encoding="utf-8"))["count"]
    if len(cards) != rendered:
        bad.append(f"cards {len(cards)} != rendered {rendered}")
    if len({c[0] for c in cards}) != len(cards):
        bad.append("duplicate card ids")
    nofile = [c[0] for c in cards if not os.path.exists(os.path.join(DOCS, "e", c[0] + ".html"))]
    if nofile:
        bad.append(f"{len(nofile)} cards with no /e/ page, e.g. {nofile[:2]}")
    for cls in ("event-name", "share-btn", "event-time-col"):
        n = h.count(f'class="{cls}') + h.count(f' {cls}"') + h.count(f' {cls} ')
        if n < len(cards) * (0.5 if cls == "event-time-col" else 1):
            bad.append(f"{cls} on only {n} of {len(cards)} cards")
    v2 = {"day tiles": h.count('class="day-tab'), "picks boxes": h.count('class="dpicks'),
          "agenda days": h.count('class="day-section agenda-day'), "legend tiers": h.count('class="tier"'),
          "stats": h.count('class="stat"'), "eotw box": h.count('class="eotw-box"')}
    want = {"day tiles": 8, "picks boxes": 7, "agenda days": 7, "legend tiers": 5, "stats": 4, "eotw box": 1}
    bad += [f"{k}: {v2[k]} (want {want[k]})" for k in want if v2[k] != want[k]]
    wk = _week()
    slides = sorted(glob.glob(os.path.join(DOCS, "posts", wk, "all__[0-9][0-9].png")))
    g = h.count('class="gcard"')
    if slides and g != len(slides):
        bad.append(f"gallery {g} of {len(slides)} slides")
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', h, re.S):
        try:
            json.loads(m.group(1))
        except Exception as e:
            bad.append(f"JSON-LD does not parse: {e}")
    for src in re.findall(r'<img[^>]+src="([^"]+)"', h):
        if not src.startswith(("http", "data:")) and not os.path.exists(os.path.join(DOCS, src.lstrip("/").split("?")[0])):
            bad.append(f"missing image {src}")
    if "\U0001F9A9" in h:
        bad.append("emoji flamingo still on the page")
    # every event the week's slide deck features is on the list, or the build says why it is not (2026-12-11
    # review: Bad Boys On The Block, Shake It Up Saturday and the Queer Affinity Book Club were on the slides and
    # missing from a list that promised every event)
    man = os.path.join(ROOT, "data", "posts", wk, "slide_manifest.json")
    if os.path.exists(man):
        rj = json.load(open(os.path.join(ROOT, "data", "events", f"{wk}_rendered.json"), encoding="utf-8"))
        miss = deck_misses(rj, json.load(open(man, encoding="utf-8")).get("featured_by_day") or {})
        if miss:
            bad.append(f"{len(miss)} deck pick(s) neither listed nor accounted for: {miss[:4]}")
    if re.search(r"\b[a-z0-9]+\. (org|com|net)\b", h):
        bad.append("a domain split by the sentence splitter: " + re.search(r".{30}\b[a-z0-9]+\. (org|com|net)\b", h).group(0))
    r5 = round5_markup(h, wk)
    bad += r5
    r6 = round6_markup(h, wk)
    bad += r6
    r7 = round7_markup(h, wk)
    bad += r7
    r8 = round8_markup(h, wk)
    bad += r8
    r9 = rail_markup(h) + front_markup(h)
    bad += r9
    print({"cards": len(cards), "rendered": rendered, **v2, "gallery": g, "slides": len(slides), "round5 problems": len(r5),
           "round6 problems": len(r6), "round7 problems": len(r7), "round8 problems": len(r8), "row problems": len(r9)})
    for b in bad:
        print("FAIL", b)
    return not bad


def _visible_text(html):
    import html as _h
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def _ld_descriptions(html):
    out = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "description" and isinstance(v, str):
                    out.append(v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            walk(json.loads(m.group(1)))
        except Exception:
            pass
    return out


def round5_markup(h, wk):
    """Locks for the 2026-12-11 round-5 review (7.1), read off the built page. Each line names the finding it guards."""
    sys.path.insert(0, ROOT)
    from datetime import date, timedelta
    from tools import site_list as sl
    from tools import home_v2 as hv
    bad = []
    rj = json.load(open(os.path.join(ROOT, "data", "events", f"{wk}_rendered.json"), encoding="utf-8"))
    evs = rj.get("events") or []
    # 1 the event of the week, once its run is over: a wrapped note and the picks still ahead, specials first, each group in time order
    m = re.search(r'<div class="eotw-box"[^>]*data-nights="([^"]+)"', h)
    if not m:
        bad.append("R5-1: the event-of-the-week box carries no data-nights")
    else:
        nights = [x for x in m.group(1).split(",") if x]
        mon = date.fromisoformat(nights[0]) - timedelta(days=date.fromisoformat(nights[0]).weekday())
        sun = (mon + timedelta(days=6)).isoformat()
        nxt = re.search(r'<div class="eotw-next"[^>]*>(.*?)</div>', h, re.S)
        if nights[-1] < sun:
            items = re.findall(r'<p class="nx" data-date="([\d-]+)"(?: data-start="(\d+)")?(?: data-end="\d+")?(?: data-special="(\d)")?', nxt.group(1)) if nxt else []
            keyed = [(int(sp or 4), d, int(s or 1200)) for d, s, sp in items]   # the order home_v2.next_rank gives: a bar's special never before one away from the bars
            if not nxt or 'class="wr"' not in nxt.group(1) or not items:
                bad.append(f"R5-1: the run ends {nights[-1]}, before Sunday, and the box has no wrapped note with picks still ahead")
            elif any(d <= nights[-1] for _, d, _ in keyed) or keyed != sorted(keyed):
                bad.append(f"R5-1: the picks after the run are out of order or not after it: {keyed[:5]}")
    # 2 the slides: shown only when drawn from this list, and every day's slide matches the day's picks and count
    if 'class="gcard"' in h:
        man_p = os.path.join(ROOT, "data", "posts", wk, "slide_manifest.json")
        man = json.load(open(man_p, encoding="utf-8")) if os.path.exists(man_p) else {}
        if not rj.get("list_digest") or man.get("list_digest") != rj.get("list_digest"):
            bad.append(f"R5-2: the gallery shows slides drawn from another list ({man.get('list_digest')} vs {rj.get('list_digest')})")
        for d, day in (rj.get("deck") or {}).items():
            page = [(x["name"], x.get("shown_time", ""), x.get("score"), x.get("venue", ""), x.get("line", ""))
                    for x in day.get("rows", []) if x.get("pick")]
            chk = (man.get("deck_check") or {}).get(d) or {}
            slide = [(x.get("name"), x.get("time", ""), x.get("score"), x.get("venue", ""), x.get("line", ""))
                     for x in chk.get("shown", [])]
            n_page = len(re.findall(rf'<li class="event-card[^"]*" id="[^"]+" data-date="{day.get("date")}"', h))
            if slide != page:
                bad.append(f"R5-2: {d} slide shows {slide[:3]} but the page picks {page[:3]}")
            if chk.get("total") != day.get("count") or n_page != day.get("count"):
                bad.append(f"R5-2: {d} slide counts {chk.get('total')} events, the page lists {n_page} (deck says {day.get('count')})")
            # the manifest's featured_by_day is what preflight, the newsletter and the deck review read: full records of
            # the same picks, with the time, venue and line the slide prints (a bare name and date broke them)
            recs = (man.get("featured_by_day") or {}).get(d) or []
            want = [(x.get("raw_name") or x["name"], x.get("time", ""), x.get("venue", ""), x.get("line", ""))
                    for x in day.get("rows", []) if x.get("pick")]
            got = [(f.get("name"), f.get("time", ""), f.get("venue", ""), f.get("slide_description", "")) for f in recs]
            if got != want or any(not f.get("source") for f in recs):
                bad.append(f"R5-2: {d} manifest featured_by_day {got[:2]} is not the page's picks {want[:2]} as full records")
    # 3 the /e/ share pages: the homepage's label, a source link, never the old blanket 'LGBTQ+ Event'
    ids = re.findall(r'<li class="event-card ev[^"]*" id="([^"]+)"', h)
    no_src, blanket = [], []
    for cid in ids:
        f = os.path.join(DOCS, "e", cid + ".html")
        if not os.path.exists(f):
            continue
        t = open(f, encoding="utf-8").read()
        if "LGBTQ+ Event" in t:
            blanket.append(cid)
        if not re.search(r'<a[^>]+href="https?://[^"]+"[^>]*>\s*Source: ', t):
            no_src.append(cid)
    if blanket:
        bad.append(f"R5-3: {len(blanket)} /e/ pages still say 'LGBTQ+ Event', e.g. {blanket[:2]}")
    if no_src:
        bad.append(f"R5-3: {len(no_src)} /e/ pages have no Source link, e.g. {no_src[:2]}")
    # 4 copy: no drag-mother endearment or stock phrase in a row line, a pick card, an /e/ page or the JSON-LD
    texts = [("row", x) for x in re.findall(r'<p class="ln event-description">(.*?)</p>', h)]
    texts += [("pick", x) for a in re.findall(r'<article class="dpick[^"]*"[^>]*>(.*?)</article>', h, re.S)
              for x in re.findall(r"<p>(.*?)</p>", a, re.S)]
    texts += [("json-ld", x) for x in _ld_descriptions(h)]
    for cid in ids:
        f = os.path.join(DOCS, "e", cid + ".html")
        if os.path.exists(f):
            texts.append((f"/e/{cid}", _visible_text(open(f, encoding="utf-8").read())))
    voiced = []
    import html as _h
    for where, t in texts:
        for sent in hv.split_sentences(_h.unescape(re.sub(r"<[^>]+>", " ", t))):
            why = sl.generator_voice(sent)
            if why in ("persona", "stock"):
                voiced.append(f"{where}: {why}: {sent[:60]}")
    if voiced:
        bad.append(f"R5-4: {len(voiced)} generator-voice sentences ship: {voiced[:3]}")
    # 9 a host the title hides is said on the row ("10th Annual Pride Invitational" is Pride Gymnastics Academy's meet)
    hosts = sorted({e["_host"] for e in evs if e.get("_host") and (e.get("venue") or "").strip()})
    missing = [x for x in hosts if f"Hosted by {_h.escape(x, quote=False)}" not in h and f"Hosted by {x}" not in h]
    if missing:
        bad.append(f"R5-9: rows with a named host do not say it: {missing[:3]}")
    # 10 standing deals and members' meetings are noted outside the count, never listed
    names_on = {(sl.norm_name(n), d) for n, d in ((e.get("name"), e.get("date")) for e in evs)}
    listed = [x for x in rj.get("left_out", []) if (sl.norm_name(x.get("name")), x.get("date")) in names_on]
    if listed:
        bad.append(f"R5-10: rows left out of the count are still listed: {[x.get('name') for x in listed][:3]}")
    stand = [x for x in rj.get("left_out", []) if x.get("why") in ("a standing deal", "a members' meeting", "a private group",
                                                                    "a troop's own meeting", "art on the walls during opening hours")]
    if stand and 'id="standing"' not in h:
        bad.append(f"R5-10: {len(stand)} standing rows left out but no 'Standing deals' note says so")
    # 11 the phone nav folds into a menu; 8 the coverage paragraph sits below the list
    if 'class="nav-more"' not in h:
        bad.append("R5-11: no phone nav menu button")
    if h.find('<p class="scale-note">') < h.find("</main>"):
        bad.append("R5-8: the coverage paragraph is above the list again")
    # 13 the Share fallback restores the icon (innerHTML) and says so when the copy fails
    fn = h[h.find("function shareEvent(btn)"):h.find("function shareEvent(btn)") + 2600]
    if "btn.innerHTML = orig" not in fn or "Copy failed" not in fn:
        bad.append("R5-13: the Share fallback no longer restores the icon or reports a failed copy")
    # 17 a tracked queer bar with nothing dated this week is named in a note
    quiet = sl.quiet_bars(evs)
    note = re.search(r'<div class="side-note" id="quiet">(.*?)</div>', h, re.S)
    gone = [q for q in quiet if not note or _h.escape(q, quote=False) not in note.group(1) and q not in note.group(1)]
    if gone:
        bad.append(f"R5-17: quiet bars not named on the page: {gone}")
    return bad


# Copy the 2026-12-12 round-6 review caught on pick cards, slides and share pages: words no source wrote.
_R6_TAINT = re.compile(r"chill vibes|candlelight|millions of synchronized|sing the season home|feels like home|"
                       r"every question and every doubt|last chance", re.I)
# Words a reader types for what a type chip holds (round 6: "trans" found 0 of the Trans chip's 3 rows).
_R6_SEARCH = {"trans": ["trans", "transgender", "nonbinary"], "women": ["women", "lesbian"], "drag": ["drag", "queens"]}


def _cards(h):
    """Each event row on the page: id, date, time, score, type, search text, share title, shown title, place line."""
    import html as _h
    out = []
    for m in re.finditer(r'<li class="event-card ev[^"]*" (id="[^"]+".*?)</li>', h, re.S):
        a, body = m.group(1), m.group(0)
        g = lambda k: _h.unescape((re.search(k + r'="([^"]*)"', a) or [None, ""])[1])
        title = re.search(r'class="title event-name"[^>]*>(.*?)</a>|<span class="title event-name"[^>]*>(.*?)</span>', body, re.S)
        at = re.search(r'<div class="at event-venue">(.*?)</div>', body, re.S)
        share = re.search(r'class="share-btn[^"]*"[^>]*data-title="([^"]*)"', body)
        out.append({"id": g("id"), "date": g("data-date"), "time": g("data-time"), "s": int(g("data-s") or 0), "c": g("data-c"),
                    "q": g("data-q"), "share": _h.unescape(share.group(1)) if share else None,
                    "title": _h.unescape(re.sub(r"<[^>]+>", "", (title.group(1) or title.group(2)) if title else "")).strip(),
                    "at": _h.unescape(re.sub(r"<[^>]+>", " ", at.group(1))).strip() if at else "",
                    "at_lead": _h.unescape(re.split(r"<", at.group(1))[0]).strip() if at else "", "html": body})
    return out


def round6_markup(h, wk):
    """Locks for the 2026-12-12 round-6 review (7.6), read off the built page. Each line names the finding it guards."""
    import html as _h
    sys.path.insert(0, ROOT)
    from tools import site_list as sl
    from tools import home_v2 as hv
    bad = []
    rj = json.load(open(os.path.join(ROOT, "data", "events", f"{wk}_rendered.json"), encoding="utf-8"))
    cards = _cards(h)
    by_id = {c["id"]: c for c in cards}
    # 1 a row never sits at a time the place's own page gives to a meeting the page leaves out (All Souls' Sunday
    # services are 9:00 and 11:00; 10:00 to 11:00 on Dec 13 is the members' bylaws vote)
    # (only the services: its book club on Jan 10 at 1:00 PM failed this and would have stopped every correction that week, 2026-12-31)
    souls = [c for c in cards if c["id"].startswith("event-all-souls") and "service" in c["id"]]
    souls_times = sorted({c["time"].split(" - ")[0] for c in souls})
    if souls and souls_times != ["11:00 AM", "9:00 AM"]:
        bad.append(f"R6-1: All Souls rows sit at {souls_times}, its services are 9:00 and 11:00 AM")
    week_rows = json.load(open(os.path.join(ROOT, "data", "events", f"{wk}_all.json"), encoding="utf-8"))
    week_rows = week_rows.get("events") if isinstance(week_rows, dict) else week_rows
    src = {(sl.norm_name(e.get("name")), e.get("date")): e for e in week_rows or []}
    clash = []
    # (a members' meeting only: the Equality Center runs several open groups at 7 PM in different rooms, and a private
    # group beside them is not a clash)
    for x in [x for x in rj.get("left_out", []) if x.get("why") == "a members' meeting"]:
        e = src.get((sl.norm_name(x.get("name")), x.get("date")))
        if not e or not (e.get("venue") or "").strip():
            continue
        start = (e.get("time") or "").split(" - ")[0].strip().upper()
        for r in rj.get("events", []):
            if (r.get("date") == e.get("date") and sl.venue_key(r.get("venue") or "") == sl.venue_key(e["venue"])
                    and start and (r.get("time") or "").split(" - ")[0].strip().upper() == start
                    and sl.norm_name(r.get("name")) != sl.norm_name(e.get("name"))):
                clash.append(f"{r.get('name')} / {e.get('name')} {e.get('date')} {start}")
    if clash:
        bad.append(f"R6-1: a listed row shares its place and start with a meeting the notes leave out: {clash[:3]}")
    # 2 no link on the page or a share page goes to a page the build's link check found dead (404 or 410)
    st_path = os.path.join(ROOT, "data", "link_status.json")
    if not os.path.exists(st_path):
        bad.append("R6-2: no data/link_status.json; the build's link check did not run")
    else:
        status = sl.link_status(st_path)
        pages = [("index", h)] + [(os.path.basename(f), open(f, encoding="utf-8").read())
                                   for f in glob.glob(os.path.join(DOCS, "e", "*.html"))]
        dead = sorted({(w, u) for w, t in pages for u in re.findall(r'href="(https?://[^"]+)"', t)
                       if (status.get(_h.unescape(u)) or {}).get("status") in sl.DEAD})
        if dead:
            bad.append(f"R6-2: {len(dead)} links to dead pages, e.g. {dead[:3]}")
    for u in ("okeq.org/okeq-events/tulsa-area-prime-timers", "upcoming-events/upcoming-events/yuletide-market"):
        if u in h:
            bad.append(f"R6-2: the page still links {u}")
    # and the rule itself: a row whose own link is dead falls back to its listing page, else to no link at all
    probe = {"url": "https://example.org/gone", "source_urls": ["https://example.org/gone"], "listing_page": "https://example.org/list"}
    keep = sl._LINK_STATUS
    try:
        sl._LINK_STATUS = {"https://example.org/gone": {"status": 404}}
        got = sl.best_link(probe)
        sl._LINK_STATUS = {"https://example.org/gone": {"status": 410}, "https://example.org/list": {"status": 404}}
        got2 = sl.best_link(probe)
    finally:
        sl._LINK_STATUS = keep
    if got != "https://example.org/list" or got2 != "":
        bad.append(f"R6-2: best_link kept a dead link ({got!r}, {got2!r})")
    # 3 times from the calendar entry: EBA Exchange 9:00 AM; They Have Five Dreams' show at 7:30 with doors at 7:00
    eba = [c for c in cards if c["id"].startswith("event-eba-exchange")]
    if eba and any(not c["time"].startswith("9:00 AM") for c in eba):
        bad.append(f"R6-3: EBA Exchange shows {[c['time'] for c in eba]}, the calendar says 9:00 AM")
    dreams = [c for c in cards if c["id"].startswith("event-they-have-five-dreams")]
    if dreams and any(not c["time"].startswith("7:30 PM") or "Doors 7:00 PM" not in c["html"] for c in dreams):
        bad.append(f"R6-3: They Have Five Dreams shows {[c['time'] for c in dreams]} without its doors time")
    pm = lambda t: (lambda m: (int(m.group(1)) % 12 + (12 if m.group(3).upper() == "PM" else 0)) * 60 + int(m.group(2) or 0)
                    if m else 9999)(re.match(r"\s*(\d{1,2})(?::(\d\d))?\s*([AP]M)", t or "", re.I))
    show, doors = sl.doors_fix({"time": "7:00 PM", "description": "Doors open at 7 and show at 7:30. Suggested $5 donation."}, pm)
    if (show, doors) != ("7:30 PM", "7:00 PM"):
        bad.append(f"R6-3: doors_fix reads 'Doors open at 7 and show at 7:30' as {(show, doors)}")
    # 4 search finds what a type chip holds, by the words a reader types
    for typ, words in _R6_SEARCH.items():
        for c in [c for c in cards if c["c"] == typ]:
            miss = [w for w in words if w not in c["q"]]
            if miss:
                bad.append(f"R6-4: {c['id']} sits under {typ} but searching {miss} misses it")
    # (round 7: the chip's first noun, "games" or "stage"; the activities a chip also lists, trivia or karaoke, are
    # not the row's own words, and made the symphony answer to "bingo")
    lab = [c["id"] for c in cards if c["c"] != "other"
           and hv.TYPES.get(c["c"], "").lower().split(",")[0].split(" and ")[0].split()[0] not in c["q"].split()]
    if lab:
        bad.append(f"R6-4: {len(lab)} rows do not answer to their own type's name, e.g. {lab[:2]}")
    if 'href="#notes"' not in h or 'id="notes"' not in h:
        bad.append("R6-4: the empty search state does not point to the notes under the list")
    # 5 one title everywhere: the share text and the share page say what the row says
    off = [c["id"] for c in cards if c["share"] is not None and c["share"] != c["title"] and not _word_cut(c["share"], c["title"])]
    if off:
        bad.append(f"R6-5: {len(off)} Share buttons use another title than the row, e.g. {off[:2]}")
    pg_off = []
    for c in cards:
        f = os.path.join(DOCS, "e", c["id"] + ".html")
        if not os.path.exists(f):
            continue
        t = open(f, encoding="utf-8").read()
        h1 = re.search(r'class="ev-name">([^<]*)<', t)
        ti = re.search(r"<title>([^<]*?) \| Tulsa Gays</title>", t)
        tt = _h.unescape(ti.group(1)).strip() if ti else ""
        # the <title> may cut a long name at a word and say so with an ellipsis; it never says another name
        if not h1 or _h.unescape(h1.group(1)).strip() != c["title"] or not (tt == c["title"] or tt.endswith("\u2026")
                                                                             and c["title"].startswith(tt[:-1].rstrip())):
            pg_off.append(c["id"])
        # 11 the share page's place line is the row's
        v = re.search(r'class="ev-venue">([^<]*)<', t)
        vt = _h.unescape(v.group(1)).strip() if v else ""
        if not vt or vt.count("(") != vt.count(")") or (c["at_lead"] and c["at_lead"] not in vt):
            bad.append(f"R6-11: {c['id']} share page place line {vt!r} is not the row's {c['at_lead']!r}")
    if pg_off:
        bad.append(f"R6-5: {len(pg_off)} share pages carry another title than the row, e.g. {pg_off[:2]}")
    if re.search(r"Drag Brunch : dec|data-title=\"[A-Z0-9 /&!'-]{12,}\"", h):
        bad.append("R6-5: a raw or all-caps source title is still in the Share text")
    # 6 copy no source wrote: not on the page, a share page or the week's slides
    texts = [("index", _visible_text(h))] + [(os.path.basename(f), _visible_text(open(f, encoding="utf-8").read()))
                                              for f in glob.glob(os.path.join(DOCS, "e", "*.html"))]
    man_p = os.path.join(ROOT, "data", "posts", wk, "slide_manifest.json")
    man = json.load(open(man_p, encoding="utf-8")) if os.path.exists(man_p) else {}
    texts += [("slides", json.dumps(man.get("deck_check") or {}, ensure_ascii=False))]
    spot = json.load(open(os.path.join(ROOT, "data", "spotlight_orgs.json"), encoding="utf-8"))
    texts += [("spotlight", json.dumps(spot, ensure_ascii=False))]
    tainted = [(w, _R6_TAINT.search(t).group(0)) for w, t in texts if _R6_TAINT.search(t)]
    if tainted:
        bad.append(f"R6-6: copy no source wrote ships: {tainted[:3]}")
    for phrase in ("Chill vibes, good food, friendly crowd.", "Gay men's chorus, carols, candlelight warmth.",
                   "Last chance to hear Council Oak sing the season home."):
        if sl.generator_voice(phrase) != "stock":
            bad.append(f"R6-6: the voice filter lets {phrase!r} through")
    # 7 a retitle never contradicts its own line: the book club's November Meeting stays November
    for c in cards:
        mo = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) Meeting\b",
                       c["title"])
        ln = re.search(r'<p class="ln[^"]*">(.*?)</p>', c["html"], re.S)
        if mo and ln and re.search(r"\b(?!%s)(January|February|March|April|May|June|July|August|September|October|November|December)\b"
                                   % mo.group(1), ln.group(1)) and mo.group(1) not in ln.group(1):
            bad.append(f"R6-7: {c['id']} is titled {mo.group(0)!r} but its line names another month")
    # songkick titles do not repeat the venue under them
    rep_v = [c["id"] for c in cards if " @ " in c["title"] and c["at_lead"] and
             sl.venue_key(c["title"].split(" @ ", 1)[1]) == sl.venue_key(c["at_lead"])]
    if rep_v:
        bad.append(f"R6-7: titles repeat the venue under them: {rep_v[:3]}")
    # 8 coverage: the two the review found missing, and every OKEQ row this week listed or left out with a reason
    for name in ("Transgender Women", "Christmas in Tulsa") if wk == "2026-W50" else ():   # that week's two rows
        if not any(name.lower() in c["title"].lower() for c in cards):
            bad.append(f"R6-8: {name} is not on the list")
    listed = {(sl.norm_name(n), e.get("date")) for e in rj.get("events", []) for n in [e.get("name")] + list(e.get("_merged_from") or [])}
    out = {(sl.norm_name(x.get("name")), x.get("date")) for x in rj.get("left_out", [])}
    lost = [f"{e.get('date')} {e.get('name')}" for e in week_rows or [] if e.get("source") in ("okeq", "okeq_calendar")
            and not e.get("hide_from_site") and (sl.norm_name(e.get("name")), e.get("date")) not in listed | out]
    if lost:
        bad.append(f"R6-8: OKEQ rows neither listed nor accounted for: {lost[:3]}")
    if not sl.opposed_audience("Transgender Women's Support Group", "Transgender Men's Support Group"):
        bad.append("R6-8: the dedup would fold the women's support group into the men's")
    # 9 the type chips: a comedian, an MMA card, a concert and an Imperial Court night are not "Other"
    want = {"event-joey-diaz": "comedy", "event-xfn-": "fitness", "event-marc-ford": "music", "event-icao-": "drag"}
    for pre, typ in want.items():
        for c in [c for c in cards if c["id"].startswith(pre)]:
            if c["c"] != typ:
                bad.append(f"R6-9: {c['id']} sits under {c['c']}, not {typ}")
    # 10 a place the source has not posted is its own note, never "Elsewhere in Oklahoma"
    else_note = re.search(r'<div class="side-note" id="elsewhere">(.*?)</div>', h, re.S)
    if else_note and re.search(r"Location (?:emailed|not posted)", else_note.group(1)):
        bad.append("R6-10: a session with no posted place sits under 'Elsewhere in Oklahoma'")
    unpl = [x for x in rj.get("left_out", []) if x.get("why") == "place not posted yet"]
    if unpl and 'id="unplaced"' not in h:
        bad.append("R6-10: rows with no posted place are left out but no note says so")
    # 12 the deck: the cover's apostrophe, the last slide's label, and the slides' pick order is the page's
    themes = open(os.path.join(ROOT, "data", "holiday_themes.json"), encoding="utf-8").read()
    if re.search(r"(?<![’'A-Za-z])Tis the season", themes):
        bad.append("R6-12: the cover's 'Tis' has lost its apostrophe")
    if 'class="gcard"' in h and "The week ahead" in h:
        bad.append("R6-12: the last slide is labeled 'The week ahead'; it asks for events by DM")
    # the slides and the page show the same picks in the same order with the same Top pick, gallery shown or not (a
    # list the deck was not drawn from already fails the gallery check above; this one names the pick that moved)
    if True:
        dc = man.get("deck_check") or {}
        for d, day in (rj.get("deck") or {}).items():
            page = [x["name"] for x in day.get("rows", []) if x.get("pick")]
            arts = _pick_cards(h, day.get("date"))
            drawn, top = (dc.get(d) or {}).get("drawn"), (dc.get(d) or {}).get("top")
            if drawn is None:
                bad.append(f"R6-12: the manifest does not record {d}'s drawn pick order; redraw with tools/week_deck.py")
                continue
            if [a["name"] for a in arts] != drawn:
                bad.append(f"R6-12: {d} pick cards read {[a['name'] for a in arts]}, the slide draws {drawn}")
            tops = [a["name"] for a in arts if a["top"]]
            if arts and tops != ([top] if top else []):   # a day with nothing worth a box has none, on the page or the slide
                bad.append(f"R6-12: {d} top pick on the page {tops}, on the slide {top!r}")
            if sorted(page) != sorted(a["name"] for a in arts):
                bad.append(f"R6-12: {d} pick cards {[a['name'] for a in arts]} are not the deck's picks {page}")
    # 13 within a time band, rows run by start time (round 7 replaced round 6's queer-first order, which read 5 PM,
    # 8 PM, 8 PM, 6 PM); the four- and five-flamingo rows carry an LGBTQ+ badge instead, and only they do
    for blk in re.findall(r'<div class="blk"[^>]*>(.*?)</ul>', h, re.S):
        ts = [_band_minutes(_h.unescape(x)) for x in re.findall(r'<li class="event-card ev[^"]*"[^>]*data-time="([^"]*)"', blk)]
        if ts != sorted(ts):
            bad.append(f"R6-13: a time band runs out of clock order: {ts}")
            break
    badge = [c["id"] for c in cards if (c["s"] >= 4) != ('class="tag-q"' in c["html"])]
    if badge:
        bad.append(f"R6-13: {len(badge)} rows carry the LGBTQ+ badge wrongly (4 and 5 only), e.g. {badge[:2]}")
    # 14 the stale-week banner is in the page, keyed to the week's Sunday, with the archive link
    stale = re.search(r'<p class="stale-week" id="stale" data-end="([\d-]+)" hidden[^>]*>(.*?)</p>', h, re.S)
    days_ = sorted(set(re.findall(r'class="day-tab[^"]*"[^>]*data-d="(\d{4}-\d\d-\d\d)"', h)))
    if not stale or not days_ or stale.group(1) != days_[-1] or 'href="archive.html"' not in stale.group(2):
        bad.append("R6-14: no stale-week banner keyed to Sunday with an archive link")
    if "today first" in _visible_text(h):
        bad.append("R6-14: the kicker still promises 'today first'")
    # 15 every pick card carries its date and, when known, its start, so the page can mark it over
    picks = re.findall(r'<article class="dpick[^"]*"([^>]*)>', h)
    if not picks or any('data-date="' not in a for a in picks):
        bad.append("R6-15: pick cards carry no date for the 'Over' mark")
    return bad


def _word_cut(short, full):
    """`short` is `full` cut at a word with an ellipsis: 'Adam Davis: ... installation at Tulsa…' (round 7)."""
    if not short.endswith("\u2026"):
        return False
    head = short[:-1].rstrip()
    return bool(head) and full.startswith(head) and len(full) > len(head) and not full[len(head)].isalnum()


def _band_minutes(t):
    """Minutes after midnight for a row's start, with 12 to 4:59 AM counted after 11 PM (a late-night row)."""
    m = re.match(r"\s*(\d{1,2})(?::(\d{2}))?\s*([AP])\.?M", t or "", re.I)
    if not m:
        return 9999
    v = (int(m.group(1)) % 12 + (12 if m.group(3).upper() == "P" else 0)) * 60 + int(m.group(2) or 0)
    return v + 1440 if v < 300 else v


def _side_note(h, nid):
    import html as _h
    m = re.search(r'<div class="side-note" id="%s">(.*?)</div>' % re.escape(nid), h, re.S)
    return _h.unescape(re.sub(r"<[^>]+>", " ", m.group(1))) if m else ""


def round7_markup(h, wk):
    """Locks for the 2026-12-12 round-7 review (7.8), read off the built page and the rules behind it."""
    import html as _h
    sys.path.insert(0, ROOT)
    from tools import site_list as sl
    from tools import home_v2 as hv
    bad = []
    cards = _cards(h)
    w50 = wk == "2026-W50"
    rows = json.load(open(os.path.join(ROOT, "data", "events", f"{wk}_all.json"), encoding="utf-8"))
    rows = rows.get("events") if isinstance(rows, dict) else rows
    # 1 a Facebook row with no posted place takes the city off Facebook's own card; out of town goes to Elsewhere
    from tools.fb_event_truth import parse_og
    og = parse_og("Event in Oklahoma City, OK, United States by The Imperial Court All Oklahoma, Inc. on Saturday, December 12 2026")
    if (og.get("city") or "").lower() != "oklahoma city" or og.get("state") != "OK":
        bad.append(f"R7-1: parse_og misses an English 'City, ST, United States' card: {og}")
    gen = open(os.path.join(ROOT, "tools", "gen_website_html.py"), encoding="utf-8").read()
    if "card_city(" not in gen:
        bad.append("R7-1: the build no longer reads the Facebook card's city for a row with no place")
    if w50:
        if any(re.search(r"King.s Gambit", c["title"]) for c in cards):
            bad.append("R7-1: ICAO's King's Gambit (Oklahoma City) is a counted Tulsa row")
        if not re.search(r"King.s Gambit", _side_note(h, "elsewhere")):
            bad.append("R7-1: ICAO's King's Gambit is not in the Elsewhere note")
    # 2 an event page that says it was canceled supplies no row; the parade is one row from its own site
    can = '<script type="application/ld+json">{"@type":"Event","eventStatus":"https://schema.org/EventCancelled"}</script>'
    try:
        from tools.link_check import page_says_cancelled
        if not page_says_cancelled(can) or page_says_cancelled(can.replace("EventCancelled", "EventScheduled")):
            bad.append("R7-2: link_check does not read a page's schema.org EventCancelled")
        if not sl.page_cancelled({"url": "https://x.test/e"}, {"https://x.test/e": {"status": 200, "cancelled": True}}):
            bad.append("R7-2: site_list.page_cancelled misses a canceled event page")
        if sl.page_cancelled({"name": "(Cancelled) Bar Crawl", "url": "https://x.test/e"}, {"https://x.test/e": {"status": 200, "cancelled": True}}):
            bad.append("R7-2: a night already marked as called off loses its line in the note once its own page confirms it")
    except Exception as e:
        bad.append(f"R7-2: no canceled-page check ({type(e).__name__}: {e})")
    from bs4 import BeautifulSoup
    from scraper.eventbrite_meetup import MeetupScraper
    item = {"@type": "Event", "name": "Tulsa Christmas Parade outing", "startDate": "2026-12-12T10:00:00-06:00",
            "url": "https://www.meetup.com/tulsa-group/events/1/", "eventStatus": "https://schema.org/EventCancelled",
            "location": {"@type": "Place", "name": "Downtown Tulsa", "address": {"addressLocality": "Tulsa", "addressRegion": "OK"}}}
    stub = type("Stub", (), {"source_name": "meetup", "make_event": lambda self, **k: k})()
    try:
        got = MeetupScraper._extract_json_ld(stub, BeautifulSoup(
            '<script type="application/ld+json">' + json.dumps(item) + "</script>", "html.parser"))
    except Exception as e:
        got = [f"{type(e).__name__}: {e}"]
    if got:
        bad.append(f"R7-2: the Meetup scraper keeps a canceled event: {got}")
    from content.generator import strip_em_dashes
    if strip_em_dashes("Tulsa Christmas Parade \u2014 100 Years of Cheer!") != "Tulsa Christmas Parade, 100 Years of Cheer!":
        bad.append("R7-2: the dash stripper turns a subtitle dash into 'to'")
    if w50:
        par = [c for c in cards if c["title"].startswith("Tulsa Christmas Parade")]
        if len(par) != 1 or par[0]["time"] != "11:00 AM" or "tulsachristmasparade.org" not in par[0]["html"]:
            bad.append(f"R7-2: the parade is {[(c['title'], c['time']) for c in par]}, want one 11:00 AM row from its site")
        if "317540658" in h:
            bad.append("R7-2: the canceled Meetup outing is still linked")
    # 3 'Over' keys on the last show or the end: picks carry data-start = the last start, data-end when the source
    # gives one; the script reads data-end
    try:
        if (hv.over_times({"time": "11:00 AM", "shows": ["11:00 AM", "1:30 PM"]}, _band_minutes) != (810, None)
                or hv.over_times({"time": "10:00 AM - 1:00 PM"}, _band_minutes) != (600, 780)
                or hv.over_times({"time": "10:00 AM", "source_description": "One-day anime convention, 10 AM to 5 PM Sunday."}, _band_minutes) != (600, 1020)):
            bad.append("R7-3: over_times does not key on the last show and the end of a range")
        bar = {"venue": "Club Majestic, 124 N Boston Ave", "source": "club_majestic_ig"}
        if ([hv.over_times(dict(bar, time=t), _band_minutes) for t in ("9:00 PM", "11:30 PM", "2:00 PM", "9:00 PM - 11:00 PM")] != [(1260, 1560), (1410, 1590), (840, None), (1260, 1380)]
                or hv.over_times({"time": "9:00 PM", "venue": "Tulsa Performing Arts Center"}, _band_minutes) != (1260, None)):
            bad.append("R9-6: a bar night with no posted end must stay on till closing time, and nothing else may")
    except Exception as e:
        bad.append(f"R7-3: no over_times rule ({type(e).__name__}: {e})")
    js = open(os.path.join(DOCS, "js", "home-v2.js"), encoding="utf-8").read()
    if 'getAttribute("data-end")' not in js:
        bad.append("R7-3: the Over rule does not read a pick's end time")
    for a in re.findall(r'<article class="dpick[^"]*"([^>]*)>', h):
        st, en = re.search(r'data-start="(\d+)"', a), re.search(r'data-end="(\d+)"', a)
        if en and (not st or int(en.group(1)) <= int(st.group(1))):
            bad.append(f"R7-3: a pick ends before its last start: {a.strip()[:90]}")
    if w50:
        for d, nm, want in (("2026-12-12", "Drag Brunch", 810),):
            m = re.search(r'<article class="dpick[^"]*" data-date="%s"([^>]*)>(?:(?!</article>).)*%s' % (d, nm), h, re.S)
            if m and f'data-start="{want}"' not in m.group(1):
                bad.append(f"R7-3: {nm}'s pick does not key 'Over' on its 1:30 PM show")
    # 6 times from the venues' own pages; second shows kept; sold out said
    try:
        from scraper.runner import _merge_showtimes
        a, b = {"source": "circle", "time": "7:00 PM"}, {"source": "circle", "time": "9:45 PM"}
        if _merge_showtimes(a, b) != ["7:00 PM", "9:45 PM"] or _merge_showtimes(a, dict(b, source="other")):
            bad.append("R7-6: dedup drops a same-source second show, or merges two sources' times")
    except Exception as e:
        bad.append(f"R7-6: dedup has no second-show rule ({type(e).__name__}: {e})")
    try:
        from content.textclean import split_sold_out
        if split_sold_out("*SOLD OUT* Holiday Jazz Affair") != ("Holiday Jazz Affair", True) or split_sold_out("Sold Out Sundays Comedy Night")[1]:
            bad.append("R7-6: split_sold_out misreads a sold-out mark")
    except Exception as e:
        bad.append(f"R7-6: no sold-out reader ({type(e).__name__}: {e})")
    specs = json.load(open(os.path.join(ROOT, "data", "rendered_site_specs.json"), encoding="utf-8"))
    specs = specs if isinstance(specs, list) else (specs.get("sites") or specs.get("specs") or [])
    zoo = [x for x in specs if isinstance(x, dict) and "zoo" in (x.get("name") or "").lower()]
    if not zoo or not zoo[0].get("detail_time_re") or not re.search(zoo[0]["detail_time_re"], "Saturday, December 12, 2026 10 a.m. - 1 p.m.", re.I):
        bad.append("R7-6: the Tulsa Zoo spec does not read a time off the event page")
    if w50:
        want = [("Sweets with Santa", "2026-12-12", "10:00 AM - 1:00 PM"), ("Holiday Jazz Affair", "2026-12-12", "8:00 PM"),
                ("Chuj\" Mackey", "2026-12-11", "8:00 PM"), ("Autumn Ragland", "2026-12-12", "8:00 PM"),
                ("RAVE ON MAIN", "2026-12-11", "9:00 PM")]
        for nm, d, t in want:
            rs = [r for r in rows if nm.lower() in (r.get("name") or "").lower() and r.get("date") == d]
            if not rs or not (rs[0].get("time") or "").startswith(t):
                bad.append(f"R7-6: {nm} {d} reads {[r.get('time') for r in rs]}, its page says {t}")
        jz = [c for c in cards if "Holiday Jazz" in c["title"]]
        if not jz or "tag-soldout" not in jz[0]["html"]:
            bad.append("R7-6: the Holiday Jazz Affair row does not say sold out")
        for nm, shows in (("White Christmas", "Shows at 2:30 PM and 6:00 PM"), ("DC Young Fly", "Shows at 7:00 PM and 9:45 PM")):
            cs = [c for c in cards if c["title"].startswith(nm) and c["date"] == "2026-12-12"]
            if not cs or shows not in _h.unescape(re.sub(r"<[^>]+>", " ", cs[0]["html"])):
                bad.append(f"R7-6: {nm} on Saturday does not list both shows ({shows})")
    # 7 OKEQ: every calendar entry is listed or noted; the support groups say a first visit starts with an interview
    if w50:
        notes = " ".join(_side_note(h, n) for n in ("unplaced", "appt", "standing", "elsewhere", "called-off"))
        listed = " ".join(c["title"] for c in cards)
        for nm in ("MAST", "Fair Housing"):
            if nm not in notes and nm not in listed:
                bad.append(f"R7-7: OKEQ's {nm} entry is neither listed nor noted")
        for nm in ("Gender Support Group", "Transgender Women", "Non-binary Support Group"):
            cs = [c for c in cards if c["title"].startswith(nm)]
            if cs and "tag-first" not in cs[0]["html"]:
                bad.append(f"R7-7: {nm} does not say a first visit starts with an interview")
    try:
        if sl.first_timer_note({"source_description": "New members must complete a first-time interview. Please arrive 30 minutes early."}) \
                != "First visit: an interview first, come 30 minutes early":
            bad.append("R7-7: first_timer_note misreads the interview line")
    except Exception as e:
        bad.append(f"R7-7: no first-visit note ({type(e).__name__}: {e})")
    # 8 search: a row answers to its own words, its type's own nouns and its venue's names, never the chip's
    # activities; a search that finds nothing offers the nearest real word
    for w in ("bingo", "karaoke", "trivia"):
        wrong = [c["title"] for c in cards if w in c["q"].split()
                 and w not in _h.unescape(re.sub(r'data-q="[^"]*"|<[^>]+>', " ", c["html"])).lower()]
        if wrong:
            bad.append(f"R7-8: '{w}' finds rows that never say it: {wrong[:3]}")
    if 'id="wdym"' not in h or "Did you mean" not in js:
        bad.append("R7-8: no did-you-mean for a search that finds nothing")
    # 9 types: a sing-along is not a game; the symphony is music
    for nm, typ in (("White Christmas Sing-A-Long", "games"), ("Signature Symphony", "games")):
        if any(c["title"].startswith(nm) and c["c"] == typ for c in cards):
            bad.append(f"R7-9: {nm} sits under {typ}")
    if hv.event_type({"name": "White Christmas Sing-A-Long"}) == "games":
        bad.append("R7-9: the type rules still read a sing-along as a game")
    if w50:
        t = [c for c in cards if c["title"].startswith("TCC Musical Theatre Showcase")]
        if not t or "22936" not in t[0]["html"] or t[0]["time"] != "6:30 PM":
            bad.append("R7-9: the TCC showcase is not the 6:30 PM row from TCC's own calendar entry")
    # 10 titles a person wrote: no 'DJ |', no 'w/', nothing over 100 characters; shares cut at a word; no 'at Online'
    for c in cards:
        if re.search(r"\b(?:DJ|KJ|MC) \|", c["title"]) or re.search(r"(?<![\w/])w/(?!o\b)", c["title"], re.I):
            bad.append(f"R7-10: a scraper title ships: {c['title']!r}")
        if len(c["title"]) > 100:
            bad.append(f"R7-10: a {len(c['title'])}-character title: {c['title'][:50]!r}")
    if re.search(r'data-text="[^"]*\bat Online\b', h):
        bad.append("R7-10: a Share text says 'at Online'")
    if hv.display_name("Rock w/o Roll") != "Rock w/o Roll" or hv.display_name("DJ | Kelevra") != "DJ Kelevra":
        bad.append("R7-10: tidy_title mangles 'w/o' or keeps 'DJ |'")
    if hv.display_name("BINGO FOR A BENEFIT") != "Bingo for a Benefit":
        bad.append(f"R7-10: a shouted title keeps a capital small word: {hv.display_name('BINGO FOR A BENEFIT')!r}")
    # 11 the slide manifest's featured rows: the shown title, and only copy their sources support
    man = os.path.join(ROOT, "data", "posts", wk, "slide_manifest.json")
    if os.path.exists(man):
        for d, recs in (json.load(open(man, encoding="utf-8")).get("featured_by_day") or {}).items():
            for r in recs:
                if r.get("shown_name") != hv.shown_title(r):
                    bad.append(f"R7-11: {d} {r.get('name')!r} has shown_name {r.get('shown_name')!r}")
                for f in ("description", "website_description"):
                    txt = r.get(f) or ""
                    if txt and getattr(sl, "supported_copy", lambda r, t: "")(r, txt) != txt:
                        bad.append(f"R7-11: {d} {r.get('name')!r} {f} carries copy its source does not support")
    if getattr(sl, "supported_copy", lambda *a, **k: "")({"voice_source": "llm", "source_description": "Queer book club. Reading optional."},
                         "No pressure. Grab a seat near the circle, that's where the best side chats happen.") != "No pressure.":
        bad.append("R7-11: supported_copy keeps a room detail the source never gave")
    # 12 a show page the venue took down falls back to the venue's calendar (Cain's answers 410 once a show is past)
    keep = sl._LINK_STATUS
    try:
        sl._LINK_STATUS = {"https://www.cainsballroom.com/event/x/": {"status": 410}, "https://cainsballroom.com/events/": {"status": 200}}
        got = sl.best_link({"url": "https://www.cainsballroom.com/event/x/"})
    finally:
        sl._LINK_STATUS = keep
    if got != "https://cainsballroom.com/events/":
        bad.append(f"R7-12: a dead Cain's show page falls back to {got!r}, not the venue calendar")
    # 14 the score select gets the same pink focus ring as the search box
    css = open(os.path.join(DOCS, "home.css"), encoding="utf-8").read()
    if not re.search(r"select:focus-visible[^{]*\{[^}]*outline:2px solid var\(--pink\)", css):
        bad.append("R7-14: the score select has no pink focus ring")
    return bad


def _mins(t):
    """'7:00 PM' -> page minutes (12:30 AM is minute 1470 of the night before), 9999 with no clock time. A stand-in for
    the build's parser (tools/gen_website_html is a build script: importing it rebuilds docs/)."""
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m", t or "", re.I)
    if not m:
        return 9999
    v = (int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)) * 60 + int(m.group(2) or 0)
    return v + 1440 if v < 300 else v


def _fmt(t):
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m", t or "", re.I)
    return (f"{m.group(1)}:{m.group(2) or '00'}", m.group(3).upper() + "M") if m else ("", "")


def round8_markup(h, wk):
    """Locks for the 2026-12-12 round-8 review (8.2). Each finding's rule is called directly, so undoing a fix fails
    here before any rebuild; the W50 lines then check the built page, the rendered list and the slide manifest."""
    import html as _h
    import inspect
    from datetime import datetime, timedelta
    sys.path.insert(0, ROOT)
    from tools import site_list as sl
    from tools import home_v2 as hv
    bad = []
    cards = _cards(h)
    w50 = wk == "2026-W50"
    rj = json.load(open(os.path.join(ROOT, "data", "events", f"{wk}_rendered.json"), encoding="utf-8"))
    man_p = os.path.join(ROOT, "data", "posts", wk, "slide_manifest.json")
    man = json.load(open(man_p, encoding="utf-8")) if os.path.exists(man_p) else {}
    gen = open(os.path.join(ROOT, "tools", "gen_website_html.py"), encoding="utf-8").read()
    txt = lambda s: _h.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    card = lambda rx, d: [c for c in cards if re.search(rx, c["title"]) and c["date"] == d]
    ctx = {"minutes": _mins, "format_time": _fmt}

    # 1 the event-of-the-week box gives every show still ahead its own line: Rose Rock's 7:00 PM after the matinee
    got = hv.next_items({"name": "Rose Rock", "time": "2:00 PM", "shows": ["2:00 PM", "7:00 PM"]}, "2026-12-12", ctx)
    if [w for _, _, w in got] != ["2:00 PM", "7:00 PM"] or got[0][:2] != (840, 840):
        bad.append(f"R8-1: a two-show pick gives the box {got}, not one line per show")
    if w50:
        nx = re.findall(r'<p class="nx" data-date="2026-12-12" data-start="(\d+)"[^>]*>(.*?)</p>', h, re.S)
        if not any(st == "1140" and "Wonderful Life" in txt(b) and "7:00 PM" in txt(b) for st, b in nx):
            bad.append("R8-1: the event-of-the-week box has no line for Rose Rock's 7:00 PM show on Saturday")

    # 2 a venue's own record wins a merge over a listings site; Cain's own page gives the start and the doors
    a = {"name": "Silverada @ Cain's Ballroom", "date": "2026-12-12", "time": "8:00 PM", "venue": "Cain's Ballroom",
         "url": "https://www.songkick.com/concerts/1-silverada", "source": "songkick", "description": "x" * 400}
    b = {"name": "Silverada, Vandoliers, Jason Scott & The High Heat", "date": "2026-12-12", "time": "7:30 PM",
         "time_doors": "6:30 PM", "venue": "Cain's Ballroom", "url": "https://www.cainsballroom.com/event/silverada/",
         "source": "rendered_sites"}
    kept, _ = sl.merge_day([dict(a), dict(b)], lambda e: 2, lambda v: v or "", _mins)
    if len(kept) != 1 or "cainsballroom" not in (kept[0].get("url") or "") or kept[0].get("time") != "7:30 PM" \
            or kept[0].get("time_doors") != "6:30 PM" or "Vandoliers" not in kept[0].get("name", ""):
        bad.append(f"R8-2: a listings site's record beats the venue's own in a merge: "
                   f"{[(k.get('name'), k.get('time'), k.get('time_doors'), k.get('url')) for k in kept]}")
    from scraper.rendered_sites import RenderedSitesScraper
    spec = next((s for s in json.load(open(os.path.join(ROOT, "data", "rendered_site_specs.json"), encoding="utf-8"))
                 if "cainsballroom" in (s.get("url") or "")), {})
    rs = object.__new__(RenderedSitesScraper)
    page = ('<script type="application/ld+json">{"@type":"MusicEvent","startDate":"2026-12-12T19:30:00-0600"}</script>'
            "<div><p>Doors: 6:30 pm</p></div>")
    rs.session = type("S", (), {"get": lambda self, u, timeout=20: type("R", (), {"status_code": 200, "text": page})()})()
    evs = [{"url": "https://www.cainsballroom.com/event/x/", "date": datetime.now().strftime("%Y-%m-%d"), "time": ""}]
    try:
        rs._detail_times(spec, evs)
    except Exception as e:
        evs[0]["err"] = str(e)
    if evs[0].get("time") != "7:30 PM" or evs[0].get("time_doors") != "6:30 PM":
        bad.append(f"R8-2: Cain's spec reads {evs[0]} off a show page that says 19:30 and 'Doors: 6:30 pm'")
    if w50:
        s = card(r"^Silverada", "2026-12-12")
        if len(s) != 1 or not re.search(r"Vandoliers.*Jason Scott", s[0]["title"]) or s[0]["time"] != "7:30 PM" \
                or "Doors 6:30 PM" not in txt(s[0]["html"]) or "cainsballroom.com" not in s[0]["html"]:
            bad.append(f"R8-2: the Silverada row is {[(c['title'], c['time'], c['at']) for c in s]}")

    # 3 a hand-kept recurring listing is confirmed by the ledger (a seed stamp is not a confirmation) or it moves to a
    # 'Not confirmed for this week' note; the OSU group was re-checked against OSU's own calendar feed
    from scraper.recurring_verify import listing_confirmed, load_ledger
    led = load_ledger()
    if listing_confirmed({"status": "active", "last_verified": "2026-12-01", "verified_by": "seed-baseline"}, "2026-12-12", led):
        bad.append("R8-3: a seed-baseline stamp counts as confirming a recurring listing")
    if not listing_confirmed({"status": "active", "last_verified": "2026-12-01", "verified_by": "live-scrape:x"}, "2026-12-12", led):
        bad.append("R8-3: a fresh live confirmation does not confirm a recurring listing")
    if not re.search(r"row_confirmed as (\w+)", gen) or not re.search(r"source'\) == 'recurring' and not _recurring_ok\(_e\):\s*"
                                                                       r"site_notes\['unconfirmed'\]\.append", gen):
        bad.append("R8-3: the build no longer moves unconfirmed recurring rows to their note")
    if w50:
        if [c for c in cards if c["title"].startswith("OSU Tulsa Queer Support Group")]:
            bad.append("R8-3: the OSU Tulsa Queer Support Group is a listed row")
        if "OSU Tulsa Queer Support Group" not in _side_note(h, "unconfirmed"):
            bad.append("R8-3: the OSU group is not in the 'Not confirmed for this week' note")
        if not (led["events"].get("osu tulsa queer support group") or {}).get("last_checked"):
            bad.append("R8-3: the ledger has no dated re-check of the OSU group")

    # 4 two Santa events at two places stay two rows; AllEvents rows read their time off the event's own page
    from scraper.runner import deduplicate
    z = {"name": "Sweets with Santa", "date": "2026-12-12", "time": "10:00 AM - 1:00 PM", "venue": "Tulsa Zoo",
         "url": "https://www.tulsazoo.org/santa", "source": "rendered_sites", "priority": 2}
    g = {"name": "Free Photos with Santa!", "date": "2026-12-12", "time": "2:00 PM", "venue": "Gathering Place",
         "url": "https://www.gatheringplace.org/parkcalendar/", "source": "rendered_sites", "priority": 2}
    if len(deduplicate([dict(z), dict(g)])) != 2:
        bad.append("R8-4: the Tulsa Zoo's and the Gathering Place's Santa events merge into one row")
    from bs4 import BeautifulSoup
    from scraper.community_calendars import CommunityCalendarScraper
    cc = object.__new__(CommunityCalendarScraper)
    d1 = datetime.now() + timedelta(days=1)
    line = f"<p>{d1:%a}, {d1.day} {d1:%b}, {d1.year} at 11:30 am to 01:30 pm</p>"
    cc.fetch_page = lambda u, *a, **k: BeautifulSoup(line, "html.parser")
    cc._random_delay = lambda *a, **k: None
    ae = [{"name": "Wildcard", "date": d1.strftime("%Y-%m-%d"), "time": "", "url": "https://allevents.in/tulsa/x/1"}]
    try:
        cc._allevents_times(ae)
    except Exception as e:
        ae[0]["err"] = str(e)
    if ae[0].get("time") != "11:30 AM - 1:30 PM":
        bad.append(f"R8-4: an AllEvents row whose page says '11:30 am to 01:30 pm' gets {ae[0].get('time')!r}")
    if "_allevents_times(" not in inspect.getsource(CommunityCalendarScraper._scrape_allevents):
        bad.append("R8-4: the AllEvents reader no longer reads untimed rows' times off their own pages")
    if w50:
        for d in ("2026-12-12", "2026-12-13"):
            if [c["time"] for c in card(r"Photos with Santa", d)] != ["2:00 PM"]:
                bad.append(f"R8-4: the Gathering Place's Santa photos on {d}: {[(c['title'], c['time']) for c in card(r'Santa', d)]}")
        if [c["time"] for c in card(r"^Wildcard Collective", "2026-12-11")] != ["11:30 AM - 1:30 PM"]:
            bad.append("R8-4: the Wildcard Collective workshop has no time")

    # 5 a later activity the source posts (a dance competition at 12:30 AM) is when the pick is over, not the show's end
    bb = {"time": "9:30 PM - 10:30 PM", "description": "Showtime 9:30pm to 10:30pm. Dance, Party, and enter our dance "
                                                          "competition after the show. Competition at 12:30am."}
    if hv.over_times(bb, _mins) != (1470, None) or hv.over_times({"time": "7:00 PM - 9:00 PM", "description": "Doors 6:30 pm."}, _mins) != (1140, 1260):
        bad.append(f"R8-5: Bad Boys On The Block's Over rule gives {hv.over_times(bb, _mins)}, not the 12:30 AM competition")
    if w50 and not re.search(r'<article class="dpick[^"]*"[^>]*data-date="2026-12-11"[^>]*data-start="1470"[^>]*>\s*'
                             r'(?:(?!</article>).)*Bad Boys', h, re.S):
        bad.append("R8-5: Bad Boys On The Block's pick card does not run to its 12:30 AM competition")

    # 6 and 11 picks are confirmed first; a login-walled or bare-profile pick stays only when no checkable row can take
    # its place, and a day short of three says why. Never padded with a service, a support meeting or a deal.
    fb = lambda n, i: {"name": n, "date": "2026-12-13", "time": "6:00 PM", "venue": "Tulsa Eagle", "s": 5,
                       "url": f"https://www.facebook.com/events/11{i}2233445566/"}
    web = lambda n, u: {"name": n, "date": "2026-12-13", "time": "7:00 PM", "venue": "Lynn Riggs Theatre", "s": 4, "url": u}
    pc = {"off_links": {}, "eotw_keys": set(), "featured_by_day": {"Sunday": [{"name": "Bingo Night", "date": "2026-12-13"}]},
          "score": lambda e: e["s"], "minutes": _mins}
    p = hv.day_picks(pc, "Sunday", [fb("Bingo Night", 1), fb("Karaoke Night", 2),
                                    web("Play One", "https://roserocktheatrecompany.thundertix.com/events/273937"),
                                    web("Concert Two", "https://www.counciloak.org/concerts")])
    note = (pc.get("pick_notes") or {}).get("Sunday", "")
    if sorted(e["name"] for e, _ in p) != ["Bingo Night", "Concert Two", "Play One"] or not note.startswith("no checkable alternative: Bingo Night"):
        bad.append(f"R8-6: a Facebook pick holds a slot a checkable row could take: {[e['name'] for e, _ in p]}, note {note!r}")
    pc["featured_by_day"] = {}
    p = hv.day_picks(pc, "Wednesday", [web("Play One", "https://roserocktheatrecompany.thundertix.com/events/273937"),
                                       dict(web("x", "https://okeq.org/x"), name="Gender Support Group", s=5),
                                       dict(web("y", "https://allsoulschurch.org/visiting"), name="All Souls: The Point Humanist Service", s=5)])
    note = (pc.get("pick_notes") or {}).get("Wednesday", "")
    if [e["name"] for e, _ in p] != ["Play One"] or not note.startswith("1 of 3: only 1 Wednesday row"):
        bad.append(f"R8-11: a short day is padded or gives no reason: {[e['name'] for e, _ in p]}, note {note!r}")
    # 2026-12-30 a show one of the week's slides already carries waits on the next day until nothing new is left
    show = lambda n, d: dict(web(n, "https://www.counciloak.org/" + n.lower().replace(" ", "-")), date=d)
    week = {d: [] for d in hv.DAYS}
    week["Friday"] = [show("Big Wig Ball", "2026-12-11")]
    for new in (3, 1):
        week["Saturday"] = [show("Big Wig Ball", "2026-12-12")] + [show(n, "2026-12-12") for n in ("Opening Gala", "Quilt Auction", "Lantern Walk")[:new]]
        pc = {"off_links": {}, "eotw_keys": set(), "featured_by_day": {}, "score": lambda e: e["s"], "minutes": _mins,
              "events_by_day": week, "week_key": "2026-W50"}
        got = [e["name"] for e, _ in hv.day_picks(pc, "Saturday", week["Saturday"])]
        if ("Big Wig Ball" in got) != (new == 1):
            bad.append(f"R9-1: Friday's show on Saturday's slide, with {new} new thing(s) on: {got}")
    if w50:
        for day, v in (rj.get("deck") or {}).items():
            picks = [r for r in v["rows"] if r.get("pick")]
            why = (rj.get("pick_notes") or {}).get(day) or ""
            if any(sl.link_rank(r.get("url") or "") not in (0, 1, 2) for r in picks) and "no checkable alternative" not in why:
                bad.append(f"R8-6: {day} has a pick resting on a page a reader cannot check, with no reason recorded")
            if len(picks) < 3 and not re.search(r"\b%d of 3\b" % len(picks), why):
                bad.append(f"R8-11: {day} has {len(picks)} pick(s) and no recorded reason")
        g8 = card(r"^Gaymer Night", "2026-12-07")
        mm = card(r"^Monday Movie Night", "2026-12-07")
        if not g8 or "instagram.com/p/DgqBmuyBBc7" not in g8[0]["html"] or not mm or mm[0]["time"] != "5:00 PM":
            bad.append("R8-6: Gaymer Night and Monday Movie Night do not rest on the Eagle's Dec 7 post (double feature @5)")

    # 7 a note that says the source gives the time prints it (OKEQ's calendar header survives the copy pass)
    if sl.note_time({"calendar_head": "December 10, 2026 | 6:30 pm - 8:30 pm", "date": "2026-12-10", "time": "6:30 PM",
                     "description": "This space is the heartbeat of Tulsa's LGBTQIA+ community."}, _fmt) != "6:30 to 8:30 PM" \
            or not re.search(r"\['calendar_head'\]\s*=", gen):
        bad.append("R8-7: a calendar's own time header is lost before the note prints it")
    if w50 and not re.search(r"MAST\s*,\s*6:30 to 8:30 PM", re.sub(r"\s+", " ", _side_note(h, "unplaced"))):
        bad.append(f"R8-7: the MAST note prints no time: {_side_note(h, 'unplaced')[:160]!r}")

    # 8 titles a reader can read: the venue tail and lowercase description off a work's title, a bundle of shows led by
    # its venue, a deal's offer in plain case, a bare month-meeting placed in its month, 'at a local restaurant'
    adam = {"name": "ADAM DAVIS: BROTHERS IN LIFE & THE ARENA an outdoor installation at Tulsa Artist Fellowship",
            "venue": "Tulsa Artist Fellowship109 N ML King Blvd, Tulsa, OK, United States"}
    dyl = {"name": "Permanent Exhibits and \u201cThin Wild Mercury: Dylan 1966\u201d + \u201cFace Value\u201d at Bob Dylan Center",
           "venue": "Bob Dylan Center116 Reconciliation Way, Tulsa, OK, United States"}
    chow = ("Happy Hour: $1 off glass of wine & local beers \u2013 $4.50 mules AND 1/2 price apps with any bar purchase! at The Chowhouse",
            "The Chowhouse18 E Reconciliation Way, Tulsa, OK, United States")
    sc = {"clean_venue": lambda v: v or "", "format_time": _fmt}
    checks = [("Adam Davis title", hv.row_title(adam), "ADAM DAVIS: BROTHERS IN LIFE & THE ARENA"),
              ("its tag", sl.title_descriptor("ADAM DAVIS: BROTHERS IN LIFE & THE ARENA an outdoor installation")[1], "Outdoor installation"),
              ("Dylan Center bundle", hv.row_title(dyl), "Bob Dylan Center: Thin Wild Mercury, Face Value and the permanent exhibits"),
              ("Chowhouse offer", sl.deal_parts(*chow)[1], "$1 off glass of wine & local beers, $4.50 mules and 1/2 price apps with any bar purchase"),
              ("book club month", sl.month_note("November Meeting", "2026-12-13", "Let's meet and discuss our November book"),
               "Meets Sun Dec 13 to discuss the November book"),
              ("Bears share text", hv.share_text(sc, {"name": "Green Country Bears Monthly Meetup", "date": "2026-12-10", "time": "7:00 PM",
                                                     "venue": "A local restaurant (see the club's calendar)"}).split(" | ")[1],
               "at a local restaurant (see the club's calendar)")]
    for what, have, want in checks:
        if have != want:
            bad.append(f"R8-8: {what} reads {have!r}, not {want!r}")
    if w50:
        pages = [h] + [open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(DOCS, "e", "*.html"))]
        for rx in (r"an outdoor installation at Tulsa Artist Fellowship", r"AND 1/2 price", r"Happy Hour at in the raw",
                   r"\bat A local\b", r"Permanent Exhibits and .{0,8}Thin Wild Mercury"):
            if any(re.search(rx, _h.unescape(x)) for x in pages):
                bad.append(f"R8-8: the page or a share page still reads /{rx}/")
        bc = [c for c in cards if "November Meeting" in c["title"] and c["date"] == "2026-12-13"]
        if not bc or "the November book" not in txt(bc[0]["html"]) or not bc[0]["title"].startswith("Tulsa Page Turners"):
            bad.append("R8-8: the Dec 13 book club row is not placed in its month or named for its group")

    # 9 the cover line fits the week (no NYE line with no New Year's event); the slide row gives every show; carried
    # slide copy keeps only what its source supports
    from content import holiday_theme as ht
    th = ht.theme_for(datetime(2026, 12, 10).date())
    plain = ht.pick_line(th, "footer_note", events=[{"name": "Drag Brunch"}]) or ""
    nye = ht.pick_line(th, "footer_note", events=[{"name": "NYE Bash at the Eagle"}]) or ""
    if re.search(r"\bNYE\b", plain) or not re.search(r"\bNYE\b", nye):
        bad.append(f"R8-9: the December cover footer ignores the week's events: {plain!r} / {nye!r}")
    inv = "Sugar, the only homework at this book club is showing up, reading is strictly optional."
    if re.search(r"optional|homework", sl.supported_copy({"voice_source": "llm", "source_description": "Queer book club."}, inv)):
        bad.append("R8-9: supported_copy keeps a reading-is-optional claim its source never made")
    wd = open(os.path.join(ROOT, "tools", "week_deck.py"), encoding="utf-8").read()
    if not re.search(r'carry = \[dict\(r, \*\*\{f: _sl\.supported_copy\(r, r\[f\]\) for f in \("description", "website_description", "slide_description"\)', wd) \
            or "for _f in ('description', 'website_description', 'slide_description')" not in gen:
        bad.append("R8-9: carried deck rows skip the copy check on slide_description")
    if '" & ".join(' not in inspect.getsource(hv.week_deck_spec):
        bad.append("R8-9: the slide row no longer lists every show")
    if w50:
        cov = (man.get("cover_tagline") or "") + " | " + (man.get("cover_footer") or "")
        has_nye = any(re.search(r"new year|\bnye\b", r["name"], re.I) for v in (rj.get("deck") or {}).values() for r in v["rows"])
        if not man.get("cover_tagline") or not man.get("cover_footer") or (re.search(r"\bNYE\b|New Year", cov) and not has_nye):
            bad.append(f"R8-9: the cover reads {cov!r}")
        sat = [r for r in (man.get("slide_picks") or {}).get("Saturday", []) if r.get("name", "").startswith("Rose Rock")]
        if not sat or "7:00 PM" not in sat[0].get("time", ""):
            bad.append(f"R8-9: the Saturday Rose Rock slide row gives {[r.get('time') for r in sat]}")
        if re.search(r"strictly optional|only homework", json.dumps(man, ensure_ascii=False)):
            bad.append("R8-9: the slide manifest carries the book club's invented copy")

    # 12 Eventbrite's LGBTQ category: cards read by aria-label, each at its own occurrence, scrolled until the tagged
    # cards load; a domain that now serves a for-sale page is a dead link
    from scraper.playwright_scrapers import EventbriteJSScraper as EJ
    frag = ('<a href="https://www.eventbrite.com/e/brave-the-strength-tickets-2003554791315?aff=ebdssbdestsearch" '
            'aria-label="View BRAVE: THE STRENGTH OF SOFT MASCULINITY" data-event-id="2003554859519"><h3></h3></a>')
    cl = [(n, u) for _, n, u in EJ._card_links(BeautifulSoup(frag, "html.parser"))]
    canon = BeautifulSoup('<link rel="canonical" href="https://www.eventbrite.com/e/brave-tickets-2003554791315">', "html.parser")
    occ = EJ._occurrence_url("https://www.eventbrite.com/e/2003554859519", canon, "https://www.eventbrite.com/e/brave-tickets-2003554791315")
    if cl != [("BRAVE: THE STRENGTH OF SOFT MASCULINITY", "https://www.eventbrite.com/e/2003554859519")] or not occ.endswith("2003554859519"):
        bad.append(f"R8-12: the Eventbrite reader takes the series for the Dec 12 occurrence: {cl} / {occ}")
    if "scroll_steps=" not in inspect.getsource(EJ):
        bad.append("R8-12: the Eventbrite reader no longer scrolls the category list")
    from tools.link_check import page_is_parked
    if not page_is_parked('<script>window.location.href="/lander"</script>', "https://clubmajestic.com/") \
            or page_is_parked("<html><title>Cain's Ballroom</title></html>", "https://www.cainsballroom.com/") \
            or not sl.is_dead("https://clubmajestic.com/", {"https://clubmajestic.com/": {"status": 200, "parked": True}}):
        bad.append("R8-12: a domain-for-sale page counts as a live link")
    hits = [f for f in glob.glob(os.path.join(DOCS, "**", "*.html"), recursive=True)
            if "clubmajestic.com" in open(f, encoding="utf-8", errors="ignore").read().lower()]
    if hits or "clubmajestic.com" in open(os.path.join(ROOT, "content", "image_maker.py"), encoding="utf-8").read():
        bad.append(f"R8-12: a link still points at clubmajestic.com: {hits[:3]}")
    if w50:
        br = card(r"^BRAVE", "2026-12-12")
        if len(br) != 1 or not br[0]["time"].startswith("12:00 PM") or "Positive Space" not in br[0]["at"] \
                or "2003554859519" not in br[0]["html"]:
            bad.append(f"R8-12: the BRAVE row is {[(c['title'], c['time'], c['at']) for c in br]}")

    # 13 a skip link, the first thing a keyboard reaches, jumps to the list
    body = h[h.find('<body class="tgv2">'):]
    first = re.search(r"<a\b[^>]*>", body)
    css = open(os.path.join(DOCS, "home.css"), encoding="utf-8").read()
    if not first or 'class="skip"' not in first.group(0) or 'href="#agenda"' not in first.group(0) \
            or not re.search(r'id="agenda"[^>]*tabindex="-1"', h) or not re.search(r"\.skip:focus\{[^}]*top:var\(--s3\)", css):
        bad.append("R8-13: no skip link to the list as the page's first link")
    return bad


def rail_markup(h):
    """"Not every week" (2026-12-31): every day still to come has its own list, and no list holds an event from before that day."""
    bad, rows = [], [dict(re.findall(r'data-(on|date|start|end)="([^"]*)"', a)) for a in re.findall(r'<article class="spk"([^>]*)>', h)]
    if not rows:
        return bad
    on = {}
    for x in rows:
        for y in x.get("on", "").split():
            on.setdefault(y.split(":")[0], []).append((int(y.split(":")[1]), x["date"]))
    days = [d for d in _week_dates() if d >= min(on, default="9")]
    if sorted(on) != days:
        bad.append(f"R9-1: the 'Not every week' row has lists for {sorted(on)}, the days still to come are {days}")
    for d, got in on.items():
        if any(x < d for _, x in got) or sorted(n for n, _ in got) != list(range(len(got))) or len(got) > 5:
            bad.append(f"R9-1: the list for {d} holds {sorted(got)}")
    return bad


def front_markup(h):
    """The first screen (2026-12-31): one place for tonight's picks, an event of the week that says a thing once, a row under it that starts with
    something else, and no score earned by the name of a street."""
    import html as _h
    sys.path.insert(0, ROOT)
    from content.image_maker import _flamingo_score
    from tools.home_v2 import says_more, split_sentences
    bad = []
    if h.count('id="now"') != 1 or not h.find('id="now"') < h.find('class="ctas"'):
        bad.append("R9-2: the place for tonight's picks is not above the buttons, once")
    box = re.search(r'<div class="eotw-box".*?<div class="eotw-next"', h, re.S)
    name = _h.unescape(re.sub(r"<[^>]+>", "", re.search(r"<h3>(.*?)</h3>", box.group(0), re.S).group(1))).strip() if box else ""
    for copy in re.findall(r'<p class="d"[^>]*>(.*?)</p>', box.group(0) if box else "", re.S):
        sents = split_sentences(_h.unescape(copy))
        long = [(k, x) for k, x in enumerate(sents) if k and len(x) > 60]
        bad += [f"R9-3: the event of the week says it twice: {x!r}" for k, x in long if not says_more(x, " ".join(sents[:k]))]
    if name and name in [_h.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r'<article class="spk".*?<h4>(.*?)</h4>', h, re.S)]:
        bad.append(f"R9-4: the row under the event of the week repeats it ({name})")
    if _flamingo_score({"name": "New Years Eve Skate Party", "venue": "Skates, 401 E Broadway Ct, Sand Springs", "source": "facebook_events"}) >= 4:
        bad.append("R9-5: a rink on Broadway Court scores as a Broadway show")
    return bad


def rail_browser(b, url):
    """The same row in a browser: on no day still to come does it show a night that is over."""
    import datetime as _dt
    bad, out = [], {}
    stay = {"show": 45, "out": 90}   # minutes a play or a class can still be joined; a bar night three hours, or its posted end
    gone = lambda st, en, kind, mins: (en if en and kind != "show" else st + stay.get(kind, 180)) < mins
    for d in _week_dates():
        for hm in ("03:00", "12:00", "18:30", "22:00"):
            ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, timezone_id="America/Chicago")
            pg = ctx.new_page()
            pg.clock.install(time=_dt.datetime.fromisoformat(f"{d}T{hm}:00-06:00"))
            pg.goto(url, wait_until="load")
            got = pg.evaluate("[...document.querySelectorAll('#specials .spk')].filter(e => e.offsetParent).map(e => [e.dataset.date, +(e.dataset.start || 1439), +(e.dataset.end || 0)])")
            built = pg.evaluate("[...document.querySelectorAll('#specials .spk')].map(e => e.dataset.on.slice(0, 10)).sort()[0] || ''")
            tonight = pg.evaluate("(() => {const n = document.getElementById('now'); return n && n.offsetParent ? [n.dataset.day, [...n.querySelectorAll('li')].map(e => [+(e.dataset.start || 1439), +(e.dataset.end || 0), e.dataset.kind, e.dataset.weekly, e.querySelector('.bd a').textContent, (e.querySelector('.hk') || {}).textContent || '', e.querySelector('.sub').lastChild.textContent]), Math.round(n.getBoundingClientRect().top), n.querySelector('.now-h b').textContent] : null})()")
            # why to go stands on the day's pick cards: the box has to say the same, word for word
            hooks = dict(pg.evaluate("[...document.querySelectorAll('.dpick.say')].map(p => [p.dataset.date + p.dataset.short, p.querySelector('.hk').textContent])"))
            others = pg.evaluate("d => JSON.parse((document.querySelector('.dpicks[data-day=\"' + d + '\"]') || {dataset: {}}).dataset.next || '[]')", tonight[0]) if tonight else []
            ctx.close()
            # the first screen names what is on, and nothing that is over (R9-2)
            if not tonight and (d, hm) != (_week_dates()[-1], "22:00"):
                bad.append(f"R9-2: on {d} at {hm} the first screen names nothing")
            elif tonight:
                mins = int(hm[:2]) * 60 + (1440 if tonight[0] < d else 0)
                rows = tonight[1]
                if tonight[0] <= d and any(gone(st, en, kind, mins) for st, en, kind, *_ in rows) or tonight[2] > 700:
                    bad.append(f"R9-2: on {d} at {hm} the first screen shows {tonight}")
                if any(hooks.get(tonight[0] + name, hk) != hk for *_, name, hk, _v in rows):
                    bad.append(f"R9-6: on {d} at {hm} the first screen leaves out why to go: {rows}")
                # one bar night at most while anything else is on, and nothing to choose from is left out (2027-01-01)
                here = [x for x in others if tonight[0] <= d and not gone(x["s"], x["e"], x["k"], mins)]
                free = [x for x in here if x["k"] != "bar" and x["v"] not in {r[6] for r in rows}]
                bars = [r for r in rows if r[2] == "bar"]
                if len(bars) > 1 and (free or any(r[3] for r in bars[1:])):
                    bad.append(f"R9-7: on {d} at {hm} the first screen shows {len(bars)} bar nights: {[r[4] for r in bars]}")
            if not built or d < built:   # built later in the week: nothing to show for the days before
                continue
            out[f"{d} {hm}"] = len(got)
            late = [x for x in got if x[0] < d and hm != "03:00" or (x[0] == d and hm == "22:00" and (x[2] or x[1] + 180) < 22 * 60)]
            if late:
                bad.append(f"R9-1: on {d} at {hm} the 'Not every week' row still shows {late}")
    print("rail:", out)
    return bad


def round8_browser(b, url):
    """Locks for the 2026-12-12 round-8 review (8.2) that need a browser and a clock."""
    import datetime as _dt
    bad, out = [], {}
    days = _week_dates()

    def at(iso, w=1280):
        ctx = b.new_context(viewport={"width": w, "height": 900}, timezone_id="America/Chicago")
        pg = ctx.new_page()
        pg.clock.install(time=_dt.datetime.fromisoformat(iso))
        pg.goto(url, wait_until="load")
        pg.wait_for_timeout(300)
        return ctx, pg

    if "2026-12-12" in days:
        # 1 at 6:30 PM Saturday, and 4:45 PM, the box names Rose Rock's 7:00 PM show, not its 2:00 PM matinee
        for iso, want in (("2026-12-12T18:30:00-06:00", r"Wonderful Life.*7:00 PM"), ("2026-12-12T16:45:00-06:00", r"Wonderful Life.*7:00 PM")):
            ctx, pg = at(iso)
            t = pg.evaluate("(() => {const n = [...document.querySelectorAll('.eotw-box .nx')].find(x => !x.hidden); return n ? n.textContent : ''})()")
            ctx.close()
            out[iso[11:16]] = t
            if not re.search(want, t):
                bad.append(f"R8-1: at {iso[11:16]} Saturday the box says {t!r}")
        # 5 at 11:15 PM Friday and 12:45 AM Saturday the dance competition (12:30 AM) is on: Bad Boys is not Over
        for iso in ("2026-12-11T23:15:00-06:00", "2026-12-12T00:45:00-06:00"):
            ctx, pg = at(iso)
            r = pg.evaluate("[...document.querySelectorAll('.dpick[data-date=\"2026-12-11\"]')].map(p => [p.querySelector('h4').textContent, p.classList.contains('over')])")
            ctx.close()
            out["bad boys " + iso[11:16]] = r
            if not any("Bad Boys" in t for t, _ in r) or any(o and "Bad Boys" in t for t, o in r):
                bad.append(f"R8-5: at {iso[:16]} Bad Boys On The Block's pick reads {r}")
    # 10 the search hint fits its box at every width from 320 to 1440
    cut = []
    pg = b.new_page(viewport={"width": 320, "height": 900})   # one page made wider, not 75 loads: the script refits on every resize
    pg.goto(url, wait_until="load")
    for w in sorted(set(list(range(320, 1441, 16)) + [360, 375, 390, 414, 768, 1024, 1440])):
        pg.set_viewport_size({"width": w, "height": 900})
        pg.wait_for_timeout(40)
        r = pg.evaluate("""(() => {const i = document.getElementById('wq'); const c = document.createElement('canvas').getContext('2d');
            const s = getComputedStyle(i); c.font = s.fontStyle + ' ' + s.fontWeight + ' ' + s.fontSize + ' ' + s.fontFamily;
            return {need: Math.ceil(c.measureText(i.placeholder).width),
                    have: Math.floor(i.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight)), ph: i.placeholder}})()""")
        if r["need"] > r["have"]:
            cut.append((w, r["ph"], r["need"], r["have"]))
    pg.close()
    out["hint cut"] = cut
    if cut:
        bad.append(f"R8-10: the search hint is cut off at {cut[:4]}")
    # 13 the first Tab reaches a visible skip link; taking it, the next Tab is in the first event row
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(url, wait_until="load")
    pg.keyboard.press("Tab")
    first = pg.evaluate("(() => {const a = document.activeElement, r = a.getBoundingClientRect(); return {t: a.textContent.trim(), href: a.getAttribute('href'), vis: r.width > 1 && r.height > 1 && r.top >= 0}})()")
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(300)
    pg.keyboard.press("Tab")
    nxt = pg.evaluate("(() => {const c = document.activeElement.closest('.event-card'); return c ? c.id : document.activeElement.tagName})()")
    pg.close()
    out["skip"] = [first, nxt]
    if first.get("href") != "#agenda" or not first.get("vis") or "skip" not in first.get("t", "").lower() or not str(nxt).startswith("event-"):
        bad.append(f"R8-13: the first Tab stop is {first} and the next after it is {nxt!r}")
    print({"round8": out})
    return bad


def _pick_cards(h, iso):
    """The pick cards of one day, in page order: title, and whether it is the Top pick."""
    import html as _h
    m = re.search(r'<div class="dpicks[^"]*"[^>]*data-day="%s"' % re.escape(iso or ""), h)
    if not m:
        return []
    seg = h[m.end():]
    nxt = re.search(r'<div class="dpicks|<section|<div class="day-section', seg)
    seg = seg[:nxt.start()] if nxt else seg
    out = []
    for a in re.finditer(r'<article class="(dpick[^"]*)"[^>]*>(.*?)</article>', seg, re.S):
        t = re.search(r"<h4>(.*?)</h4>", a.group(2), re.S)
        out.append({"name": _h.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else "", "top": " top" in a.group(1) + " "})
    return out


def legacy():
    """Run the generator on the pre-v2 page and confirm it still writes the old markup (other cities)."""
    before = os.path.join(os.path.dirname(REVIEW), "tg_index_before.html")
    keep = INDEX + ".v2keep"
    shutil.copy(INDEX, keep)
    try:
        shutil.copy(before, INDEX)
        r = subprocess.run([sys.executable, os.path.join("tools", "gen_website_html.py")], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        h = open(INDEX, encoding="utf-8").read()
        ok = (r.returncode == 0 and 'class="flamingo-legend"' in h and 'class="featured-label"' in h
              and "agenda-day" not in h and 'class="day-tab' not in h and h.count('<div class="event-card') > 100)
        print({"rc": r.returncode, "legend": 'class="flamingo-legend"' in h, "v2 leaked": "agenda-day" in h,
               "cards": h.count('<div class="event-card')})
        if re.search(r"\b[a-z0-9]+\. (org|com|net)\b", h):
            print("FAIL legacy banner still splits a domain")
            ok = False
        return ok
    finally:
        shutil.move(keep, INDEX)
        subprocess.run([sys.executable, os.path.join("tools", "gen_website_html.py")], cwd=ROOT, capture_output=True,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def first_browser(b, url):
    """1440 + 390: no errors, no sideways scroll; the day tiles, search and clear work; a deep link lands."""
    bad = []
    for w, hgt, mob in ((1440, 900, False), (390, 844, True)):
        pg = b.new_page(viewport={"width": w, "height": hgt}, is_mobile=mob)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "127.0.0.1" in (m.location or {}).get("url", "127.0.0.1") else None)
        pg.goto(url, wait_until="load")
        pg.wait_for_timeout(500)
        sw = pg.evaluate("document.documentElement.scrollWidth")
        if sw > w:
            bad.append(f"{w}: page is {sw}px wide")
        vis = lambda: pg.evaluate("[...document.querySelectorAll('.agenda-day .event-card')].filter(e=>e.offsetParent).length")
        total = pg.evaluate("document.querySelectorAll('.agenda-day .event-card').length")
        d0 = vis()
        # round 6: on a phone the days already gone start behind one button at the end of the list. The button must
        # state exactly how many rows it holds, and every other row must show (stricter than "all rows show": the
        # hidden ones are counted, named by the button and one tap away; see past_group_ok)
        past0, why0 = past_group_ok(pg, mob)
        if why0:
            bad.append(f"{w}: {why0}")
        busiest = pg.evaluate("[...document.querySelectorAll('.day-tab[data-d]')].filter(t=>t.dataset.d).sort((a,b)=>parseInt(b.querySelector('.dct').textContent)-parseInt(a.querySelector('.dct').textContent))[0].dataset.d")
        on_day = pg.evaluate(f"document.querySelectorAll('.agenda-day .event-card[data-date=\"{busiest}\"]').length")
        pg.click(f'.day-tab[data-d="{busiest}"]')
        pg.wait_for_timeout(150)
        d_day = vis()
        pg.click('.day-tab[data-d=""]')
        pg.wait_for_timeout(150)
        d_all = vis()
        want_q = pg.evaluate("[...document.querySelectorAll('.agenda-day .event-card')].filter(c=>(c.dataset.q||'').includes('drag')).length")
        pg.fill("#wq", "drag")
        pg.wait_for_timeout(150)
        d_q = vis()
        pg.click("#wclear")
        pg.wait_for_timeout(150)
        d_clear = vis()
        sel = pg.evaluate("[...document.querySelectorAll('.day-tab[aria-selected=true]')].map(t=>t.dataset.d)")
        print({"w": w, "scrollW": sw, "cards": total, "default visible": d0, f"day {busiest}": [d_day, on_day],
               "all week": d_all, "search drag": [d_q, want_q], "after clear": d_clear, "selected after clear": sel,
               "errors": errs[:3]})
        if errs:
            bad.append(f"{w}: errors {errs[:3]}")
        if not (total and d0 == total - past0 and d_day == on_day and d_all == total and d_q == want_q and d_q
                and d_clear == total and sel == [""]):
            bad.append(f"{w}: controls misbehave")
        pg.close()
    # a deep link to the last card on the page lands on it, visible
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(url, wait_until="load")
    target = pg.evaluate("(()=>{const c=[...document.querySelectorAll('.agenda-day .event-card[id]')];return c.length?c[c.length-1].id:''})()")
    pg.goto(url + "?event=" + target, wait_until="load")
    pg.wait_for_timeout(1500)
    ok = bool(target) and pg.evaluate(f"(()=>{{const t=document.getElementById('{target}');if(!t||!t.offsetParent)return false;const r=t.getBoundingClientRect();return r.top>=0&&r.top<innerHeight}})()")
    print({"deep link": target, "lands": ok})
    if not ok:
        bad.append("deep link to the last card does not land on it")
    return bad


BROWSER_PARTS = ("widths_low_browser", "widths_high_browser", "round6_browser", "round7_browser", "rail_browser", "round5_browser", "first_browser", "round8_browser")


def _part(name, url):
    """One part with a browser of its own: (what it found wrong, what it printed)."""
    import contextlib
    import io
    import time as _time
    from playwright.sync_api import sync_playwright
    began, said = _time.time(), io.StringIO()
    with contextlib.redirect_stdout(said), sync_playwright() as p:
        b = p.chromium.launch()
        try:
            bad = globals()[name](b, url)
        except Exception as e:  # noqa: BLE001  a part that stops is a finding, and the others still say theirs
            bad = [f"{name} stopped: {type(e).__name__}: {str(e).splitlines()[0][:160]}"]
        b.close()
    return bad, said.getvalue() + f"[{name} took {_time.time() - began:.0f}s]\n"


def browser():
    """Every browser part, four at a time: one after another they took 225 seconds, and a publish ran out of time over it (2026-12-31)."""
    from concurrent.futures import ProcessPoolExecutor
    url = os.environ.get("TG_URL", "http://127.0.0.1:8742/")
    bad = []
    with ProcessPoolExecutor(4) as box:
        for wrong, said in box.map(_part, BROWSER_PARTS, [url] * len(BROWSER_PARTS)):
            print(said, end="")
            bad += wrong
    for x in bad:
        print("FAIL", x)
    return not bad


def past_group_ok(pg, mob):
    """The phone's past-days group (round 6), checked at page load: on a phone with days gone and days ahead, one button
    at the end of the list, shut, whose text states exactly how many rows sit behind it, and no other row hidden; on a
    wide screen, or with nothing gone, no button and nothing hidden. Returns (rows behind the button, problem or "")."""
    r = pg.evaluate("""() => {
      const secs = [...document.querySelectorAll('#agenda .agenda-day')];
      const past = secs.filter(s => s.classList.contains('past')), ahead = secs.filter(s => !s.classList.contains('past'));
      const rows = l => l.reduce((n, s) => n + s.querySelectorAll('.event-card').length, 0);
      const hid = l => l.reduce((n, s) => n + [...s.querySelectorAll('.event-card')].filter(e => !e.offsetParent).length, 0);
      const b = document.querySelector('.past-toggle'), last = secs.filter(s => !s.classList.contains('past')).pop();
      return {pastRows: rows(past), pastHidden: hid(past), aheadHidden: hid(ahead), ahead: ahead.length,
              btn: b ? {text: b.textContent, expanded: b.getAttribute('aria-expanded'), seen: !!b.offsetParent,
                        after: !!last && !!(last.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)} : null,
              others: [...document.querySelectorAll('[aria-expanded=false]')].filter(e => !e.closest('.site-header') && !e.classList.contains('past-toggle')).length};
    }""")
    if r["aheadHidden"]:
        return 0, f"past group: {r['aheadHidden']} rows of the days ahead are hidden"
    if r["others"]:
        return 0, f"past group: {r['others']} other folded controls"
    if mob and r["pastRows"] and r["ahead"]:
        b = r["btn"]
        n = r["pastRows"]
        want = f"{n} event" + ("" if n == 1 else "s")
        if not b or not b["seen"] or b["expanded"] != "false" or want not in b["text"] or not b["after"]:
            return 0, f"past group: the button {b} does not state the {n} rows behind it, shut, after the days ahead"
        if r["pastHidden"] != n:
            return 0, f"past group: {r['pastHidden']} of {n} past rows behind the button"
        return n, ""
    if r["btn"] and r["btn"]["seen"] or r["pastHidden"]:
        return 0, f"past group: folded where it should not be {r}"
    return 0, ""


def _week_dates():
    """The page's own week, Monday first, read from the day tiles' data-d dates in the built page."""
    h = open(INDEX, encoding="utf-8").read()
    return sorted(set(re.findall(r'class="day-tab[^"]*"[^>]*data-d="(\d{4}-\d\d-\d\d)"', h)))


def round5_browser(b, url):
    """Locks for the 2026-12-11 round-5 review (7.1) that need a browser and a fixed clock."""
    import datetime as _dt
    bad, out = [], {}
    days = _week_dates()
    if len(days) != 7:
        return [f"R5: the day tiles carry {len(days)} dates"]
    at = lambda d, hm: _dt.datetime.fromisoformat(f"{d}T{hm}:00-06:00")

    def page(w, h, mob, when):
        ctx = b.new_context(viewport={"width": w, "height": h}, timezone_id="America/Chicago", is_mobile=mob, has_touch=mob)
        pg = ctx.new_page()
        pg.clock.install(time=when)
        pg.goto(url, wait_until="load")
        pg.wait_for_timeout(700)
        return ctx, pg
    box_js = """() => {const b = document.querySelector('.eotw-box'), n = b.querySelector('.eotw-next');
      const seen = e => !!(e && e.offsetParent);
      return {wrapped: b.classList.contains('wrapped'), next: seen(n),
              ahead: [...b.querySelectorAll('.eotw-next .nx')].filter(seen).map(e => e.textContent.trim()),
              text: [...b.querySelectorAll('.l, .r')].filter(seen).map(e => e.innerText).join(' '),
              tickets: [...b.querySelectorAll('a.go')].some(seen)}}"""
    # 1 the event of the week: its last night, then the next day; the box never sells a run that is over
    nights = None
    ctx, pg = page(390, 844, True, at(days[0], "09:00"))
    nights = pg.evaluate("(document.querySelector('.eotw-box').dataset.nights || '').split(',').filter(Boolean)")
    ctx.close()
    if nights:
        last = nights[-1]
        ctx, pg = page(390, 844, True, at(last, "15:00"))
        before = pg.evaluate(box_js)
        ctx.close()
        out["eotw last night 3pm"] = {k: before[k] for k in ("wrapped", "next", "tickets")}
        if before["wrapped"] or not before["tickets"]:
            bad.append(f"R5-1: on its last night the event of the week is already retired {before}")
        if last < days[6]:
            nxt = days[days.index(last) + 1]
            ctx, pg = page(390, 844, True, at(nxt, "12:00"))
            after = pg.evaluate(box_js)
            ctx.close()
            out["eotw next day noon"] = {k: after[k] for k in ("wrapped", "next", "tickets", "ahead")}
            if not after["wrapped"] or not after["next"] or after["tickets"] or re.search(r"last chance|closing night|tonight",
                                                                                          after["text"], re.I):
                bad.append(f"R5-1: the day after its run the event of the week still sells it {after}")
    # 11 the phone nav and the day strip; 12 the sticky Filters button; 8 how far down the first rows sit
    fri = days[4]
    for w, h, mob in ((320, 640, True), (390, 844, True), (1440, 900, False)):
        ctx, pg = page(w, h, mob, at(fri, "15:00"))
        # round 6: on a phone the past days start behind one button; it states their count, and one tap shows them all
        n_past, why = past_group_ok(pg, mob)
        if why:
            bad.append(f"R6-past {w}: {why}")
        if n_past:
            pg.click(".past-toggle")
            pg.wait_for_timeout(200)
        r = pg.evaluate("""() => {
          const q = s => document.querySelector(s), top = e => e ? Math.round(e.getBoundingClientRect().top + scrollY) : null;
          const first = [...document.querySelectorAll('#agenda .event-card')].find(e => e.offsetParent);
          const d = q('#days'), t = d.querySelector('.day-tab .hoy'), tile = t && t.closest('.day-tab');
          const a = d.getBoundingClientRect(), tb = tile ? tile.getBoundingClientRect() : null;
          return {header: Math.round(q('.site-header').getBoundingClientRect().height), hero: Math.round(q('.hero').getBoundingClientRect().height),
                  eotw: top(q('.featured-banner')), firstRow: top(first),
                  todayInStrip: !!tb && tb.left >= a.left - 1 && tb.right <= a.right + 1,
                  past: document.querySelectorAll('#agenda .agenda-day.past').length,
                  pastRow: (() => { const p = [...document.querySelectorAll('#agenda .agenda-day.past .event-card')], f = [...document.querySelectorAll('#agenda .agenda-day:not(.past) .event-card')];
                                    const avg = l => l.length ? l.reduce((n, e) => n + e.getBoundingClientRect().height, 0) / l.length : 0;
                                    return [Math.round(avg(p)), Math.round(avg(f)), p.filter(e => !e.offsetParent).length]; })()};
        }""")
        pg.evaluate("window.scrollTo(0, document.querySelector('#agenda .agenda-day:nth-of-type(3)').getBoundingClientRect().top + scrollY)")
        pg.wait_for_timeout(500)
        barbox = pg.evaluate("(()=>{const b=document.getElementById('wbar');if(!b||b.hidden)return null;const r=b.getBoundingClientRect();"
                             "const l=document.querySelector('#agenda').getBoundingClientRect();return {left:r.left,right:r.right,listRight:l.right}})()")
        r["bar"] = barbox
        if barbox:
            pg.click("#wbar button")
            # a smooth scroll back from Sunday takes about 1.5 s on a phone; wait for it to settle
            last = None
            for _ in range(20):
                pg.wait_for_timeout(250)
                y = pg.evaluate("Math.round(scrollY)")
                if y == last:
                    break
                last = y
            r["daysTopAfterFilters"] = pg.evaluate("Math.round(document.getElementById('days').getBoundingClientRect().top)")
        ctx.close()
        out[w] = r
        if w <= 640:
            if r["header"] > 130:
                bad.append(f"R5-11 {w}: the header is {r['header']}px tall")
            if not r["todayInStrip"]:
                bad.append(f"R5-11 {w}: today's tile is off screen in the day strip")
        if not barbox:
            bad.append(f"R5-12 {w}: the sticky bar never showed in the list")
        elif r.get("daysTopAfterFilters", -1) < 0:
            bad.append(f"R5-12 {w}: Filters scrolls past the day tiles (top {r.get('daysTopAfterFilters')})")
        if w >= 1420 and barbox and barbox["left"] < barbox["listRight"]:
            bad.append(f"R5-12 {w}: the pill sits over the list instead of the gutter {barbox}")
        # the first rows: the event of the week inside the first screen on desktop, and far less scrolling than round 5
        limits = {320: 2750, 390: 2500, 1440: 2700}  # round 6 tightened 320 from 3000 and 390 from 2600
        if r["firstRow"] is None or r["firstRow"] > limits[w]:
            bad.append(f"R5-8 {w}: the first row starts at {r['firstRow']}px (limit {limits[w]})")
        if w == 1440 and (r["hero"] > 650 or r["eotw"] >= h):
            bad.append(f"R5-8 1440: hero {r['hero']}px, event of the week at {r['eotw']}px")
        # 16 the days already gone: every row still shows, set lighter than the days ahead
        pr = r["pastRow"]
        if r["past"] != 4 or pr[2] or not pr[0] or pr[0] >= pr[1]:
            bad.append(f"R5-16 {w}: past days {r['past']}, row heights past/ahead/hidden {pr}")
    # 13 Share without the Web Share API: copies, then the icon comes back
    ctx = b.new_context(viewport={"width": 1280, "height": 800})
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=url.rstrip("/"))
    ctx.add_init_script("Object.defineProperty(Navigator.prototype, 'share', {value: undefined, configurable: true});")
    pg = ctx.new_page()
    pg.goto(url, wait_until="load")
    pg.wait_for_timeout(500)
    btn = pg.locator("#agenda .event-card .share-btn").first
    btn.scroll_into_view_if_needed()
    btn.click()
    pg.wait_for_timeout(300)
    during = btn.text_content().strip()
    pg.wait_for_timeout(2300)
    after = btn.inner_html()
    ctx.close()
    out["share"] = {"during": during, "icon back": "<svg" in after}
    if during not in ("Copied!", "Copy failed") or "<svg" not in after:
        bad.append(f"R5-13: Share fallback showed {during!r} and the icon is {'back' if '<svg' in after else 'gone'}")
    print({"round5": out})
    return bad


def round6_browser(b, url):
    """Locks for the 2026-12-12 round-6 review (7.6) that need a browser and a fixed clock."""
    import datetime as _dt
    bad, out = [], {}
    days = _week_dates()
    if len(days) != 7:
        return [f"R6: the day tiles carry {len(days)} dates"]
    at = lambda d, hm: _dt.datetime.fromisoformat(f"{d}T{hm}:00-06:00")

    def page(w, h, mob, when, path="", js=True):
        ctx = b.new_context(viewport={"width": w, "height": h}, timezone_id="America/Chicago", is_mobile=mob, has_touch=mob,
                            java_script_enabled=js)
        pg = ctx.new_page()
        if js:
            pg.clock.install(time=when)
        pg.goto(url + path, wait_until="load")
        pg.wait_for_timeout(700)
        return ctx, pg
    vis = "[...document.querySelectorAll('.agenda-day .event-card')].filter(e=>e.offsetParent).length"
    tot = "document.querySelectorAll('.agenda-day .event-card').length"
    sat = days[5]
    # 5 the past days on a phone: shut behind one button, one tap opens them all, a filter opens them and clear keeps
    # them open; a deep link to a past row lands on it; JavaScript off and a wide screen show every row
    ctx, pg = page(390, 844, True, at(sat, "12:00"))
    n_past, why = past_group_ok(pg, True)
    t0, v0 = pg.evaluate(tot), pg.evaluate(vis)
    h0 = pg.evaluate("document.documentElement.scrollHeight")
    res = {"rows": t0, "shown": v0, "behind button": n_past, "page px": h0}
    if why or not n_past or v0 != t0 - n_past:
        bad.append(f"R6-5: past group at 390 on Saturday {res} {why}")
    else:
        pg.click(".past-toggle")
        pg.wait_for_timeout(150)
        res["one tap"] = pg.evaluate(vis)
        pg.click(".past-toggle")
        pg.wait_for_timeout(150)
        pg.click(f'.day-tab[data-d="{days[0]}"]')
        pg.wait_for_timeout(150)
        res["monday tile"] = pg.evaluate(vis)
        pg.click('.day-tab[data-d=""]')
        pg.wait_for_timeout(150)
        res["all after a tile"] = pg.evaluate(vis)
        pg.fill("#wq", "drag")
        pg.wait_for_timeout(120)
        pg.click("#wclear")
        pg.wait_for_timeout(120)
        res["after clear"] = pg.evaluate(vis)
        mon = pg.evaluate(f"document.querySelectorAll('.agenda-day .event-card[data-date=\"{days[0]}\"]').length")
        if res["one tap"] != t0 or res["monday tile"] != mon or res["all after a tile"] != t0 or res["after clear"] != t0:
            bad.append(f"R6-5: the past group does not open and stay open {res}")
        # drop last-chance wording: no pick card on a past day says last chance
        lc = pg.evaluate("[...document.querySelectorAll('.dpick')].filter(p=>/last chance/i.test(p.textContent)).length")
        if lc:
            bad.append(f"R6-5: {lc} pick cards still say last chance")
    first_past = pg.evaluate("(document.querySelector('.agenda-day.past .event-card[id]')||{}).id||''")
    ctx.close()
    out["390 saturday"] = res
    if first_past:
        ctx, pg = page(390, 844, True, at(sat, "12:00"), "?event=" + first_past)
        pg.wait_for_timeout(1200)
        ok = pg.evaluate(f"(()=>{{const t=document.getElementById('{first_past}');if(!t||!t.offsetParent)return false;const r=t.getBoundingClientRect();return r.top>=0&&r.top<innerHeight}})()")
        ctx.close()
        out["deep link past row 390"] = ok
        if not ok:
            bad.append(f"R6-5: a deep link to the past row {first_past} does not land on a phone")
    for w, h, mob, js in ((390, 844, True, False), (1440, 900, False, True), (1024, 768, False, True)):
        ctx, pg = page(w, h, mob, at(sat, "12:00"), js=js)
        n, v = pg.evaluate(tot), pg.evaluate(vis)
        btn = pg.evaluate("!!document.querySelector('.past-toggle')")
        ctx.close()
        out[f"{w} js={js}"] = [v, n, btn]
        if v != n or btn:
            bad.append(f"R6-5: at {w} with JavaScript {'on' if js else 'off'} {v} of {n} rows show (button: {btn})")
    # 15 picks marked over three hours after they start: Saturday 9:30 PM
    ctx, pg = page(1440, 900, False, at(sat, "21:30"))
    pg.click(f'.day-tab[data-d="{sat}"]')
    pg.wait_for_timeout(150)
    picks = pg.evaluate("""() => [...document.querySelectorAll('.dpicks:not([hidden]) .dpick')].map(p => ({
        start: p.dataset.start === undefined ? null : +p.dataset.start, over: p.classList.contains('over'),
        tag: !!p.querySelector('.over-tag'), name: (p.querySelector('h4') || {}).textContent}))""")
    ctx.close()
    wrong = [p for p in picks if p["start"] is not None and (p["over"] != (21 * 60 + 30 > p["start"] + 180) or p["over"] != p["tag"])]
    out["picks at 9:30 PM"] = [(p["name"], p["over"]) for p in picks]
    if not picks or wrong:
        bad.append(f"R6-15: picks at Saturday 9:30 PM marked wrong: {wrong or 'no picks'}")
    # and the rule's edge: one minute before three hours after a pick's start it is not over, one minute after it is
    timed = [p for p in picks if p["start"] is not None]
    if timed:
        p0 = timed[0]
        for dm, want in ((179, False), (181, True)):
            t = p0["start"] + dm
            ctx, pg = page(1440, 900, False, at(sat, f"{t // 60:02d}:{t % 60:02d}"))
            got = pg.evaluate(f"""[...document.querySelectorAll('.dpick[data-date="{sat}"]')].filter(p => p.dataset.start === '{p0["start"]}')
                                  .map(p => p.classList.contains('over'))""")
            ctx.close()
            out[f"{p0['name']} at +{dm} min"] = got
            if got != [want]:
                bad.append(f"R6-15: {p0['name']} {dm} minutes after its start reads over={got}, want {want}")
    # 14 the week is over (Monday 10:00 after it): the banner leads the page, every row shows, the archive is linked
    nxt_mon = (_dt.date.fromisoformat(days[6]) + _dt.timedelta(days=1)).isoformat()
    for w, h, mob in ((390, 844, True), (1440, 900, False)):
        ctx, pg = page(w, h, mob, at(nxt_mon, "10:00"))
        st = pg.evaluate("""() => {const s = document.getElementById('stale'), hero = document.querySelector('.hero');
            return {seen: !!(s && s.offsetParent), before: !!(s && hero && (s.compareDocumentPosition(hero) & Node.DOCUMENT_POSITION_FOLLOWING)),
                    archive: !!(s && s.querySelector('a[href="archive.html"]')), top: s ? Math.round(s.getBoundingClientRect().top + scrollY) : null}}""")
        n, v = pg.evaluate(tot), pg.evaluate(vis)
        ctx.close()
        st["rows"] = [v, n]
        out[f"stale {w}"] = st
        if not (st["seen"] and st["before"] and st["archive"]) or v != n or st["top"] is None or st["top"] > 200:
            bad.append(f"R6-14: Monday after the week at {w}: {st}")
    ctx, pg = page(390, 844, True, at(sat, "12:00"))
    if pg.evaluate("!!(document.getElementById('stale')||{}).offsetParent"):
        bad.append("R6-14: the stale-week banner shows during the week")
    ctx.close()
    # 4 search: each type's words find every row under that chip
    ctx, pg = page(1440, 900, False, at(sat, "12:00"))
    found = {}
    for typ, words in _R6_SEARCH.items():
        ids = pg.evaluate(f"[...document.querySelectorAll('.agenda-day .event-card[data-c=\"{typ}\"]')].map(e=>e.id)")
        for wd in words[:2]:
            pg.fill("#wq", wd)
            pg.wait_for_timeout(100)
            shown = pg.evaluate("[...document.querySelectorAll('.agenda-day .event-card')].filter(e=>e.offsetParent).map(e=>e.id)")
            found[wd] = [len(set(ids) & set(shown)), len(ids)]
            if set(ids) - set(shown):
                bad.append(f"R6-4: searching {wd!r} misses {sorted(set(ids) - set(shown))[:3]} under {typ}")
    pg.click("#wclear")
    ctx.close()
    out["search"] = found
    # layout at 320 and 390: search and score fully on screen, the hint not cut off, the key says to swipe
    for w, h in ((320, 640), (390, 844)):
        ctx, pg = page(w, h, True, at(sat, "12:00"))
        lay = pg.evaluate("""() => {const q = document.getElementById('wq'), m = document.getElementById('wmin');
            const r = e => e.getBoundingClientRect(), c = document.createElement('canvas').getContext('2d');
            const cs = getComputedStyle(q); c.font = cs.fontSize + ' ' + cs.fontFamily;
            const room = q.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
            const opt = m.options[m.selectedIndex].text, ms = getComputedStyle(m); c.font = ms.fontSize + ' ' + ms.fontFamily;
            const mroom = m.clientWidth - parseFloat(ms.paddingLeft) - parseFloat(ms.paddingRight);
            c.font = cs.fontSize + ' ' + cs.fontFamily; const hint = c.measureText(q.placeholder).width;
            c.font = ms.fontSize + ' ' + ms.fontFamily; const sel = c.measureText(opt).width;
            const kh = getComputedStyle(document.getElementById('flkey-h'), '::after').content;
            return {q: [Math.round(r(q).left), Math.round(r(q).right)], m: [Math.round(r(m).left), Math.round(r(m).right)],
                    hint: [Math.round(hint), Math.round(room)], sel: [Math.round(sel), Math.round(mroom)], swipe: /swipe/.test(kh),
                    vw: innerWidth, sw: document.documentElement.scrollWidth,
                    first: Math.round([...document.querySelectorAll('#agenda .event-card')].find(e => e.offsetParent).getBoundingClientRect().top + scrollY)}}""")
        # with every past day open too: nothing may push the page wider than the phone (the past-days button did at 320)
        pg.evaluate("document.querySelector('.past-toggle') && document.querySelector('.past-toggle').click()")
        lay["sw open"] = pg.evaluate("document.documentElement.scrollWidth")
        ctx.close()
        out[f"tools {w}"] = lay
        # the first row on a Saturday: round 6 found it at 2,450px at 320
        if lay["first"] > {320: 2400, 390: 2250}[w]:
            bad.append(f"R6-layout {w}: the first row starts at {lay['first']}px on Saturday")
        if (lay["sw"] > w or lay["sw open"] > w or lay["vw"] != w
                or lay["q"][0] < 0 or lay["q"][1] > lay["vw"] or lay["m"][0] < 0 or lay["m"][1] > lay["vw"]
                or lay["hint"][0] > lay["hint"][1] or lay["sel"][0] > lay["sel"][1] or not lay["swipe"]):
            bad.append(f"R6-layout {w}: search or score cut off, or no swipe cue {lay}")
    # the sticky bar at 1024 and 1280 docks across the top: never over the Share or score column of the rows below it
    for w, h in ((1024, 768), (1280, 800)):
        ctx, pg = page(w, h, False, at(sat, "12:00"))
        hits = []
        for k in (2, 4, 6):
            pg.evaluate(f"document.documentElement.style.scrollBehavior='auto';window.scrollTo(0, document.querySelector('#agenda').getBoundingClientRect().top + scrollY + innerHeight * {k} / 2)")
            pg.wait_for_timeout(400)
            hits.append(pg.evaluate("""() => {const b = document.getElementById('wbar'); if (!b || b.hidden) return null;
                const r = b.getBoundingClientRect();
                // the Share buttons and scores in the lower part of the screen, where a reader looks: none under the bar
                const low = [...document.querySelectorAll('.agenda-day .event-card .share-btn, .agenda-day .event-card .fl')].filter(e => {
                    const q = e.getBoundingClientRect(); return q.top > innerHeight / 3 && q.bottom < innerHeight;});
                const under = low.filter(e => {const q = e.getBoundingClientRect();
                    return q.bottom > r.top && q.top < r.bottom && q.right > r.left && q.left < r.right;}).length;
                return {top: Math.round(r.top), bottom: Math.round(r.bottom), low: low.length, under}}"""))
        ctx.close()
        out[f"bar {w}"] = hits
        if any(x is None or x["top"] != 0 or x["bottom"] > 64 or x["under"] or not x["low"] for x in hits):
            bad.append(f"R6-pill {w}: the bar is not docked at the top {hits}")
    print({"round6": out})
    return bad


WIDTHS = sorted(set(list(range(320, 1441, 16)) + [768, 1024, 1280, 1440]))


def _widths(b, url, widths):
    """R7-5: no sideways scroll at any width from 320 to 1440."""
    wide = []
    for w in widths:
        pg = b.new_page(viewport={"width": w, "height": 900})
        pg.goto(url, wait_until="load")
        sw = pg.evaluate("document.documentElement.scrollWidth")
        if sw != w:
            wide.append((w, sw))
        pg.close()
    print({"widths": [widths[0], widths[-1], len(widths)], "too wide": wide})
    return [f"R7-5: the page scrolls sideways at {wide[:6]}"] if wide else []


def widths_low_browser(b, url):
    return _widths(b, url, WIDTHS[::2])


def widths_high_browser(b, url):
    return _widths(b, url, WIDTHS[1::2])


def round7_browser(b, url):
    """Locks for the 2026-12-12 round-7 review (7.8) that need a browser."""
    import datetime as _dt
    bad, out = [], {}   # its item 5, the widths, is widths_low_browser and widths_high_browser
    # 4 a shared link at 768 to 1280 lands with the row's title below the docked filter bar
    pg = b.new_page(viewport={"width": 1024, "height": 900})
    pg.goto(url, wait_until="load")
    ids = pg.evaluate("[...document.querySelectorAll('.agenda-day .event-card[id]')].map(c => c.id)")
    pg.close()
    land = []
    for w in (768, 1024, 1280):
        for cid in (ids[len(ids) // 4], ids[len(ids) // 2], ids[-3]):
            pg = b.new_page(viewport={"width": w, "height": 800})
            pg.goto(url + "?event=" + cid, wait_until="load")
            pg.wait_for_timeout(1400)
            r = pg.evaluate("""(id) => {const t = document.getElementById(id).querySelector('.title'); const bar = document.getElementById('wbar');
                const bb = bar && !bar.hidden && getComputedStyle(bar).display !== 'none' ? bar.getBoundingClientRect() : null;
                return {top: Math.round(t.getBoundingClientRect().top), bar: bb && bb.height ? Math.round(bb.bottom) : 0}}""", cid)
            if r["top"] < r["bar"] + 4 or r["top"] > 400:
                land.append((w, cid[:32], r))
            pg.close()
    if land:
        bad.append(f"R7-4: a shared link lands with the title under the bar or off screen: {land[:3]}")
    # 14 the score select's keyboard focus ring is the search box's pink ring
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(url, wait_until="load")
    pg.focus("#wq")
    q = pg.evaluate("getComputedStyle(document.getElementById('wq')).outlineColor")
    pg.keyboard.press("Tab")
    f = pg.evaluate("(() => {const a = document.activeElement, s = getComputedStyle(a); return {id: a.id, w: s.outlineWidth, st: s.outlineStyle, c: s.outlineColor}})()")
    out["focus"] = f
    if f["id"] != "wmin" or f["st"] != "solid" or f["w"] != "2px" or f["c"] != q:
        bad.append(f"R7-14: the score select's focus ring is {f}, the search box's is {q}")
    # 8 a misspelt search offers the word the week actually uses, and taking it finds rows
    for typo, want in (("karoke", "karaoke"), ("majestc", "majestic")):
        pg.fill("#wq", typo)
        pg.dispatch_event("#wq", "input")
        pg.wait_for_timeout(200)
        txt = pg.evaluate("(() => {const d = document.getElementById('wdym'); return d && !d.hidden ? d.textContent : ''})()")
        btn = pg.query_selector("#wdym button")
        shown = 0
        if btn:
            btn.click()
            pg.wait_for_timeout(200)
            shown = pg.evaluate("document.querySelectorAll('.agenda-day .event-card:not([hidden])').length")
        if want not in txt.lower() or not shown:
            bad.append(f"R7-8: '{typo}' offers {txt!r} and taking it shows {shown} rows")
    pg.close()
    # 3 at 2:15 PM on Saturday the drag brunch's 1:30 show is on: its pick is not Over
    days = _week_dates()
    if "2026-12-12" in days:
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, timezone_id="America/Chicago")
        pg = ctx.new_page()
        pg.clock.install(time=_dt.datetime.fromisoformat("2026-12-12T14:15:00-06:00"))
        pg.goto(url, wait_until="load")
        pg.wait_for_timeout(300)
        r = pg.evaluate("[...document.querySelectorAll('.dpick[data-date=\"2026-12-12\"]')].map(p => [p.querySelector('h4').textContent, p.classList.contains('over')])")
        ctx.close()
        out["over 2:15"] = r
        if any(o and ("Brunch" in t or "Wonderful" in t) for t, o in r):
            bad.append(f"R7-3: at 2:15 PM a pick whose last show is later reads Over: {r}")
    print({"round7": out})
    return bad


def port():
    """The v2 layout and functions, checked on the rendered page (items 1 to 6 of the 2026-12-11 brief).

    1 every list in full: no hidden or folded rows by default, no fold buttons, and the same with JavaScript off
    2 filters that stack: day + type + score + search combine with AND, the live count follows, clear-all restores
    3 the flamingo key sits with the filters: five levels, each with a meaning; the full legend has five tiers
    4 one line per event: never empty, never the title, never generated filler
    5 pictures: every event image has alt text, its size in the markup, lazy loading and a fixed box
    6 the nav never clips: every link fully on screen at 1280, 1440 and 1920; at 390 (and 1024) a sideways
      scroller where every link scrolls fully into view; no link twice
    Also: no em dash anywhere in the visible text, no sideways page scroll."""
    from playwright.sync_api import sync_playwright
    sys.path.insert(0, ROOT)
    from tools import home_v2
    url = os.environ.get("TG_URL", "http://127.0.0.1:8742/")
    bad = []
    raw = open(INDEX, encoding="utf-8").read()
    # 1, in the markup itself: no row ships hidden, and there is nothing to unfold
    li_hidden = re.findall(r'<li class="event-card[^>]*\shidden[\s>]', raw)
    folds = [k for k in ("blk-more", "day-more", "show more", "Show more", "Show all") if k in raw]
    if li_hidden:
        bad.append(f"1: {len(li_hidden)} event rows ship hidden in the HTML")
    if folds:
        bad.append(f"1: fold controls still in the HTML: {folds}")
    nav_js = """() => {
      const nav = document.querySelector('.site-header nav'), nr = nav.getBoundingClientRect();
      const cs = getComputedStyle(nav), scroller = nav.scrollWidth > nav.clientWidth + 1;
      const out = [];
      for (const a of nav.querySelectorAll('a')) {
        if (scroller) { // swipe the link to the middle of the strip, as a reader would
          const r0 = a.getBoundingClientRect(), n0 = nav.getBoundingClientRect();
          nav.scrollLeft += (r0.left + r0.right) / 2 - (n0.left + n0.right) / 2;
        }
        // the box the link can show in: the viewport, cut down by every ancestor that clips its overflow
        let c = {l: 0, t: 0, r: innerWidth, b: innerHeight};
        for (let el = a.parentElement; el && el !== document.body; el = el.parentElement) {
          const s = getComputedStyle(el);
          if (s.overflowX !== 'visible' || s.overflowY !== 'visible') {
            const e = el.getBoundingClientRect();
            c = {l: Math.max(c.l, e.left), t: Math.max(c.t, e.top), r: Math.min(c.r, e.right), b: Math.min(c.b, e.bottom)};
          }
        }
        if (scroller) c.r -= 28; // the strip fades out over its last 28px, so a link under the fade counts as cut
        const r = a.getBoundingClientRect();
        const cut = r.width < 1 || r.height < 1 || r.left < c.l - 0.5 || r.right > c.r + 0.5 || r.top < c.t - 0.5 || r.bottom > c.b + 0.5
          || a.scrollWidth > a.clientWidth + 1 || getComputedStyle(a).visibility === 'hidden';
        if (cut) out.push(a.textContent.trim() + ' ' + JSON.stringify([Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom), Math.round(c.l), Math.round(c.t), Math.round(c.r), Math.round(c.b)]));
      }
      nav.scrollLeft = 0;
      const links = [...nav.querySelectorAll('a')];
      return {links: links.length, scroller, overflowX: cs.overflowX, navH: Math.round(nr.height), clipped: out,
              hrefs: links.map(a => a.getAttribute('href')), texts: links.map(a => a.textContent.trim().toLowerCase()),
              toggle: getComputedStyle(document.querySelector('.nav-toggle')).display};
    }"""
    with sync_playwright() as p:
        b = p.chromium.launch()
        for w, hgt, mob in ((1280, 800, False), (1440, 900, False), (1920, 1080, False), (1024, 768, False), (390, 844, True)):
            pg = b.new_page(viewport={"width": w, "height": hgt}, is_mobile=mob)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(url, wait_until="load")
            pg.wait_for_timeout(500)
            r = {"w": w}
            # 6 the nav. Under 640px Archive through Linktree fold into a menu (round 5: the nav wrapped to three rows at
            # 390, four at 320): shut, This Week, Submit Event and Newsletter share one row with the menu button; open,
            # all nine links show and the clipping rule below applies to every one of them
            menu = pg.evaluate("""() => {
              const m = document.querySelector('.site-header nav .nav-more button');
              if (!m || !m.offsetParent) return null;
              const vis = () => [...document.querySelectorAll('.site-header nav a')].filter(a => a.offsetParent);
              const shut = vis(), lis = shut.map(a => a.closest('li')).concat([m.closest('li')]);
              const rows = new Set(lis.map(l => Math.round(l.getBoundingClientRect().top / 8))).size;
              m.click();
              return {shut: shut.map(a => a.textContent.trim().toLowerCase()), rows, open: vis().length,
                      expanded: m.getAttribute('aria-expanded')};
            }""")
            r["menu"] = menu
            if w <= 640 and (not menu or sorted(menu["shut"]) != ["newsletter", "submit event", "this week"]
                             or menu["rows"] != 1 or menu["open"] != 9 or menu["expanded"] != "true"):
                bad.append(f"6 {w}: the phone nav menu {menu}")
            if w > 640 and menu:
                bad.append(f"6 {w}: the phone nav menu shows on a wide screen")
            nv = pg.evaluate(nav_js)
            r["nav"] = {k: nv[k] for k in ("links", "scroller", "overflowX", "navH", "clipped", "toggle")}
            if nv["links"] != 9 or nv["clipped"] or nv["navH"] < 20:
                bad.append(f"6 {w}: nav links {nv['links']}, clipped {nv['clipped']}, height {nv['navH']}")
            if w >= 1280 and nv["scroller"]:
                bad.append(f"6 {w}: the nav overflows its row at a desktop width")
            if nv["scroller"] and nv["overflowX"] not in ("auto", "scroll"):
                bad.append(f"6 {w}: the nav overflows but does not scroll")
            if len(set(nv["hrefs"])) != len(nv["hrefs"]) or len(set(nv["texts"])) != len(nv["texts"]):
                bad.append(f"6 {w}: a nav link appears twice {nv['hrefs']}")
            sw = pg.evaluate("document.documentElement.scrollWidth")
            if sw > w:
                bad.append(f"{w}: page is {sw}px wide")
            # 1 the default view: every row visible, nothing folded
            st = pg.evaluate("""() => {
              const c = [...document.querySelectorAll('.agenda-day .event-card')];
              return {total: c.length, visible: c.filter(e => e.offsetParent).length, hiddenAttr: c.filter(e => e.hidden).length,
                      sections: document.querySelectorAll('.agenda-day:not([hidden])').length,
                      folds: [...document.querySelectorAll('.blk-more,.day-more,[aria-expanded=false]')]
                               .filter(e => !e.closest('.site-header')).length,
                      count: document.getElementById('wcount').textContent.trim()};
            }""")
            # every event sits under exactly one type chip, and the chip counts add up to the week
            chipsum = pg.evaluate("""() => {
              const chips = [...document.querySelectorAll('#wtypes .chip')].filter(b => b.dataset.c);
              const have = new Set(chips.map(b => b.dataset.c));
              const c = [...document.querySelectorAll('.agenda-day .event-card')];
              return {sum: chips.reduce((n, b) => n + +b.querySelector('.c').textContent, 0), orphans: c.filter(e => !have.has(e.dataset.c)).length};
            }""")
            st["chips"] = chipsum
            if chipsum["sum"] != st["total"] or chipsum["orphans"]:
                bad.append(f"2 {w}: type chips do not cover the week {chipsum}")
            r["default"] = st
            # round 6: on a phone the days already gone start behind one button at the end of the list. Rule 1 holds
            # there in this stricter form: every row is in the page, none carries hidden, the button is the only folded
            # control, its text states exactly how many rows it holds, all other rows show, and one tap shows all of them
            n_past, why = past_group_ok(pg, mob)
            r["past group"] = n_past
            if why:
                bad.append(f"1 {w}: {why}")
            if n_past:
                st["folds"] -= 1
                if st["visible"] != st["total"] - n_past:
                    bad.append(f"1 {w}: {st['total'] - st['visible']} rows hidden, the past-days button holds {n_past}")
                pg.click(".past-toggle")
                pg.wait_for_timeout(150)
                st["visible"] = pg.evaluate("[...document.querySelectorAll('.agenda-day .event-card')].filter(e=>e.offsetParent).length")
                st["after one tap"] = pg.evaluate("document.querySelector('.past-toggle').getAttribute('aria-expanded')")
                if st["after one tap"] != "true":
                    bad.append(f"1 {w}: the past-days button did not open")
            if not st["total"] or st["visible"] != st["total"] or st["hiddenAttr"] or st["sections"] != 7 or st["folds"]:
                bad.append(f"1 {w}: default view hides rows {st}")
            if st["count"] != f"Showing all {st['total']} events":
                bad.append(f"2 {w}: count reads {st['count']!r} with no filter on")
            # 2 stacking: the busiest day, then its busiest type, then a 3+ score, then a word; each narrows with AND
            stack = pg.evaluate("""() => {
              const c = [...document.querySelectorAll('.agenda-day .event-card')];
              const by = (f) => c.filter(f).length, per = {};
              c.forEach(e => per[e.dataset.date] = (per[e.dataset.date] || 0) + 1);
              const day = Object.keys(per).sort((a, b) => per[b] - per[a])[0], types = {};
              c.filter(e => e.dataset.date === day).forEach(e => types[e.dataset.c] = (types[e.dataset.c] || 0) + 1);
              const chips = new Set([...document.querySelectorAll('#wtypes .chip')].map(b => b.dataset.c));
              const typ = Object.keys(types).filter(t => chips.has(t)).sort((a, b) => types[b] - types[a])[0];
              const dt = e => e.dataset.date === day && e.dataset.c === typ;
              return {day, typ, nDay: per[day], nType: by(e => e.dataset.c === typ), nDayType: by(dt),
                      nDayTypeMin: by(e => dt(e) && +e.dataset.s >= 3)};
            }""")
            vis = lambda: pg.evaluate("[...document.querySelectorAll('.agenda-day .event-card')].filter(e=>e.offsetParent).length")
            num = lambda: pg.evaluate("(()=>{const m=document.getElementById('wcount').textContent.match(/(\\d+)/);return m?+m[1]:-1})()")
            seen = {}
            pg.click(f'.day-tab[data-d="{stack["day"]}"]')
            pg.wait_for_timeout(120)
            seen["day"] = [vis(), num(), stack["nDay"]]
            pg.click(f'#wtypes .chip[data-c="{stack["typ"]}"]')
            pg.wait_for_timeout(120)
            seen["day+type"] = [vis(), num(), stack["nDayType"]]
            pg.select_option("#wmin", "3")
            pg.wait_for_timeout(120)
            seen["day+type+3"] = [vis(), num(), stack["nDayTypeMin"]]
            word = pg.evaluate(f"""(() => {{
              const c = [...document.querySelectorAll('.agenda-day .event-card')].filter(e => e.offsetParent);
              if (!c.length) return '';
              const w = (c[0].querySelector('.event-name').textContent.toLowerCase().match(/[a-z]{{4,}}/g) || [''])[0];
              return w;
            }})()""")
            want_word = pg.evaluate(f"[...document.querySelectorAll('.agenda-day .event-card')].filter(e=>e.dataset.date==='{stack['day']}'&&e.dataset.c==='{stack['typ']}'&&+e.dataset.s>=3&&(e.dataset.q||'').includes('{word}')).length") if word else 0
            pg.fill("#wq", word)
            pg.wait_for_timeout(120)
            seen[f"+search {word}"] = [vis(), num(), want_word]
            dayless = pg.evaluate(f"[...document.querySelectorAll('.agenda-day .event-card')].filter(e=>e.dataset.c==='{stack['typ']}'&&+e.dataset.s>=3&&(e.dataset.q||'').includes('{word}')).length")
            pg.click('.day-tab[data-d=""]')
            pg.wait_for_timeout(120)
            seen["week (type+3+search)"] = [vis(), num(), dayless]
            clear_shown = pg.evaluate("!document.getElementById('wclear').hidden")
            pg.click("#wclear")
            pg.wait_for_timeout(120)
            seen["clear all"] = [vis(), num(), st["total"]]
            after = pg.evaluate("({q: document.getElementById('wq').value, min: document.getElementById('wmin').value, "
                                "chip: (document.querySelector('#wtypes .chip[aria-pressed=true]')||{}).dataset?.c, "
                                "clearHidden: document.getElementById('wclear').hidden})")
            r["stack"] = {"day": stack["day"], "type": stack["typ"], **seen}
            wrong = {k: v for k, v in seen.items() if not (v[0] == v[1] == v[2])}
            if wrong:
                bad.append(f"2 {w}: visible / count / expected disagree {wrong}")
            if not (stack["nDay"] > stack["nDayType"] and seen["day+type"][2] != seen["day"][2]):
                bad.append(f"2 {w}: the type filter did not narrow the day {stack}")
            if not clear_shown or after != {"q": "", "min": "0", "chip": "", "clearHidden": True}:
                bad.append(f"2 {w}: clear-all did not reset every filter {after} (shown before: {clear_shown})")
            # 3 the key at the filter, and the full legend
            key = pg.evaluate("""() => {
              const k = [...document.querySelectorAll('#wtools #flkey > li.flk')];
              return {items: k.length, levels: k.map(li => (li.className.match(/\\bs(\\d)\\b/) || [])[1]),
                      empty: k.filter(li => { const b = li.querySelector(':scope > b'), m = li.querySelector(':scope > .flm'); return !b || !b.textContent.trim() || !m || m.textContent.trim().length < 15 || !li.querySelector('.fl'); }).length,
                      visible: k.filter(li => li.offsetParent).length, tiers: document.querySelectorAll('#score .tier').length,
                      nearFilter: !!document.querySelector('#wtools #wmin') && !!document.querySelector('#wtools #flkey')};
            }""")
            r["key"] = key
            if key["items"] != 5 or key["levels"] != ["5", "4", "3", "2", "1"] or key["empty"] or key["visible"] != 5 or key["tiers"] != 5 or not key["nearFilter"]:
                bad.append(f"3 {w}: flamingo key {key}")
            # 4 the one line under each event
            lines = pg.evaluate("""() => [...document.querySelectorAll('.agenda-day .event-card')].filter(e => e.offsetParent).map(e => {
              const ln = e.querySelector('.ln'), t = e.querySelector('.event-name');
              return ln ? [t ? t.textContent.trim() : '', ln.textContent.trim(), ln.offsetParent ? 1 : 0, ln.scrollHeight > ln.clientHeight + 2 ? 1 : 0] : null;
            }).filter(Boolean)""")
            norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
            ln_bad = [l for l in lines if not l[1] or norm(l[1]) == norm(l[0]) or norm(l[1]).startswith(norm(l[0]) + " ") and len(norm(l[1])) < len(norm(l[0])) + 12
                      or not l[2] or l[3]]
            filler = [l[1] for l in lines if any(home_v2.is_filler(s) for s in home_v2.split_sentences(l[1]))]
            r["lines"] = {"shown": len(lines), "of": st["total"], "bad": len(ln_bad), "filler": len(filler)}
            if ln_bad or filler:
                bad.append(f"4 {w}: bad lines {ln_bad[:3]} filler {filler[:3]}")
            # 5 pictures in the data, plus a probe row proving the box holds its size before the image loads
            img = pg.evaluate("""() => {
              const im = [...document.querySelectorAll('.agenda-day .event-card img')];
              const bad = im.filter(i => !(i.getAttribute('alt') || '').trim() || !i.getAttribute('width') || !i.getAttribute('height')
                                         || i.getAttribute('loading') !== 'lazy' || !i.closest('.th'));
              const list = document.querySelector('.agenda-day .evlist'), li = document.createElement('li');
              li.className = 'event-card ev has-th';
              li.innerHTML = '<div class="tm"></div><div class="bd"><a class="title">probe</a></div><div class="rt"><a class="th"><img src="/does-not-exist.jpg" alt="Flyer for probe" loading="lazy" width="72" height="72"></a></div>';
              list.appendChild(li);
              const box = li.querySelector('.th').getBoundingClientRect(), ib = li.querySelector('img').getBoundingClientRect();
              li.remove();
              return {images: im.length, bad: bad.length, probeBox: [Math.round(box.width), Math.round(box.height)],
                      probeImg: [Math.round(ib.width), Math.round(ib.height)]};
            }""")
            r["images"] = img
            side = 60 if w <= 640 else 72
            if img["bad"] or img["probeBox"] != [side, side] or img["probeImg"] != [side, side]:
                bad.append(f"5 {w}: images {img}")
            # visible copy carries no em dash
            dash = pg.evaluate("(document.body.innerText.match(/\\u2014/g) || []).length")
            if dash:
                bad.append(f"{w}: {dash} em dashes in the visible text")
            if errs:
                bad.append(f"{w}: errors {errs[:3]}")
            r["em dashes"] = dash
            print(r)
            pg.close()
        # 1 with JavaScript off, every event is still on the page
        ctx = b.new_context(java_script_enabled=False, viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        pg.goto(url, wait_until="load")
        nojs = pg.evaluate("(()=>{const c=[...document.querySelectorAll('.agenda-day .event-card')];return [c.length,c.filter(e=>e.offsetParent).length]})()")
        print({"javascript off": {"cards": nojs[0], "visible": nojs[1]}})
        if not nojs[0] or nojs[0] != nojs[1]:
            bad.append(f"1: with JavaScript off {nojs[1]} of {nojs[0]} rows show")
        ctx.close()
        b.close()
    # 5 the image rule, unit level: only an https URL or a file already in docs/, nothing else
    probe = os.path.join(DOCS, "images")
    have = next((f for f in (os.listdir(probe) if os.path.isdir(probe) else []) if f.lower().endswith((".png", ".jpg", ".webp"))), "")
    cases = {"https": (home_v2.event_image({"image": "https://example.org/a.jpg"}, DOCS), "https://example.org/a.jpg"),
             "http refused": (home_v2.event_image({"image": "http://example.org/a.jpg"}, DOCS), ""),
             "script refused": (home_v2.event_image({"flyer": "javascript:alert(1)"}, DOCS), ""),
             "missing file refused": (home_v2.event_image({"image_url": "images/nope-nope.jpg"}, DOCS), ""),
             "no field": (home_v2.event_image({"name": "x"}, DOCS), "")}
    if have:
        cases["file in docs"] = (home_v2.event_image({"img": "images/" + have}, DOCS), "/images/" + have)
    wrong = {k: v for k, v in cases.items() if v[0] != v[1]}
    print({"image rule": {k: v[0] == v[1] for k, v in cases.items()}})
    if wrong:
        bad.append(f"5: image rule {wrong}")
    for x in bad:
        print("FAIL", x)
    return not bad


def tests():
    r = subprocess.run([sys.executable, os.path.join("tests", "test_pipeline.py")], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=900)
    out = r.stdout + r.stderr
    fails = [l for l in out.splitlines() if re.search(r"\bFAIL\b", l)]
    print("rc", r.returncode, "fail lines", len(fails))
    for l in fails[:10]:
        print(" ", l)
    allowed = os.environ.get("TG_ALLOWED_FAILS", "")
    real = [l for l in fails if not (allowed and re.search(allowed, l))]
    return not real


def review():
    try:
        r = json.load(open(REVIEW, encoding="utf-8"))
    except Exception as e:
        print("no review file", e)
        return False
    print({k: r.get(k) for k in ("reviewer", "score", "verdict")})
    return r.get("verdict") == "pass" and float(r.get("score", 0)) >= 8 and r.get("reviewer") != "builder"


def commit():
    g = lambda *a: subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True).stdout.strip()
    branch = g("rev-parse", "--abbrev-ref", "HEAD")
    ahead = g("log", "--oneline", "origin/main..HEAD")
    dirty = g("status", "--porcelain", "--", "tools/home_v2.py", "tools/gen_website_html.py", "docs/home.css",
              "docs/js/home-v2.js", "docs/index.html", "tools/check_home_v2.py")
    print({"branch": branch, "ahead": ahead.splitlines()[:3], "dirty": dirty.splitlines()[:5]})
    return branch == "site-format-v2" and bool(ahead) and not dirty


if __name__ == "__main__":
    fn = {"hooks": hooks, "legacy": legacy, "browser": browser, "port": port, "tests": tests, "review": review, "commit": commit}
    sys.exit(0 if fn[sys.argv[1]]() else 1)
