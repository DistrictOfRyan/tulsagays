"""Acceptance checks for the v2 homepage (body.tgv2), 2026-12-11.

    python tools/check_home_v2.py hooks     # markup: v2 parts present, every pipeline hook kept
    python tools/check_home_v2.py legacy    # a page without body.tgv2 still gets the old markup
    python tools/check_home_v2.py browser   # 1440 + 390: no errors, no sideways scroll, controls work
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
            d0 = vis()
            pg.click('.day-tab[data-d=""]')
            pg.wait_for_timeout(150)
            d_all = vis()
            more = pg.evaluate("[...document.querySelectorAll('.day-more')].filter(e=>!e.hidden).length")
            pg.fill("#wq", "drag")
            pg.wait_for_timeout(150)
            d_q = vis()
            sel = pg.evaluate("document.querySelectorAll('.day-tab[aria-selected=true]').length")
            pg.click("#wclear")
            pg.wait_for_timeout(150)
            sel2 = pg.evaluate("document.querySelectorAll('.day-tab[aria-selected=true]').length")
            # open a day, unfold it
            busiest = pg.evaluate("[...document.querySelectorAll('.day-tab[data-d]')].filter(t=>t.dataset.d).sort((a,b)=>parseInt(b.querySelector('.dct').textContent)-parseInt(a.querySelector('.dct').textContent))[0].dataset.d")
            pg.click(f'.day-tab[data-d="{busiest}"]')
            pg.wait_for_timeout(150)
            before = vis()
            fold = pg.query_selector(".agenda-day:not([hidden]) .blk-more:not([hidden])")
            after = before
            if fold:
                fold.click()
                pg.wait_for_timeout(150)
                after = vis()
            print({"w": w, "scrollW": sw, "default": d0, "all-week": d_all, "day-doors": more, "search drag": d_q,
                   "tiles selected while searching": sel, "after clear": sel2, "folded": before, "unfolded": after,
                   "errors": errs[:3]})
            if errs:
                bad.append(f"{w}: errors {errs[:3]}")
            if not (d0 and d_all and more == 7 and d_q and sel == 0 and sel2 == 1):
                bad.append(f"{w}: controls misbehave")
            if not fold or after <= before:
                bad.append(f"{w}: the busiest day has no working fold")
            pg.close()
        # deep link to a card that starts folded must land on it, visible
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(url, wait_until="load")
        target = pg.evaluate("(()=>{const c=[...document.querySelectorAll('.agenda-day .event-card')].find(e=>!e.offsetParent);return c?c.id:''})()")
        if target:
            pg.goto(url + "?event=" + target, wait_until="load")
            pg.wait_for_timeout(1200)
            ok = pg.evaluate(f"(()=>{{const t=document.getElementById('{target}');if(!t||!t.offsetParent)return false;const r=t.getBoundingClientRect();return r.top>=0&&r.top<innerHeight}})()")
            print({"deep link": target, "lands": ok})
            if not ok:
                bad.append("deep link to a folded card does not land on it")
        b.close()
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
    fn = {"hooks": hooks, "legacy": legacy, "browser": browser, "tests": tests, "review": review, "commit": commit}
    sys.exit(0 if fn[sys.argv[1]]() else 1)
