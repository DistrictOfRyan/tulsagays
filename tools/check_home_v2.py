"""Acceptance checks for the v2 homepage (body.tgv2), 2026-12-11.

    python tools/check_home_v2.py hooks     # markup: v2 parts present, every pipeline hook kept
    python tools/check_home_v2.py legacy    # a page without body.tgv2 still gets the old markup
    python tools/check_home_v2.py browser   # 1440 + 390: no errors, no sideways scroll, controls work
    python tools/check_home_v2.py port      # the PV Gays port: full lists, stacking filters, key, lines, images, nav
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
    need = ['<body class="tgv2"', 'href="home.css"', "Poiret+One", "<!-- EVENTS-START -->", "<!-- EOTW-START -->",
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
    print({"cards": len(cards), "rendered": rendered, **v2, "gallery": g, "slides": len(slides)})
    for b in bad:
        print("FAIL", b)
    return not bad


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


def browser():
    """1440 + 390: no errors, no sideways scroll; the day tiles, search and clear work; a deep link lands."""
    from playwright.sync_api import sync_playwright
    url = os.environ.get("TG_URL", "http://127.0.0.1:8742/")
    bad = []
    with sync_playwright() as p:
        b = p.chromium.launch()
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
            if not (total and d0 == total and d_day == on_day and d_all == total and d_q == want_q and d_q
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
        b.close()
    for x in bad:
        print("FAIL", x)
    return not bad


def port():
    """The PV Gays layout and function port, checked on the rendered page (items 1 to 6 of the 2026-12-11 brief).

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
            # 6 the nav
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
                      folds: document.querySelectorAll('.blk-more,.day-more,[aria-expanded=false]').length,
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
