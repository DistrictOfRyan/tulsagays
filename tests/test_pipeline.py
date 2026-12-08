"""Regression-proofing test suite for the TulsaGays weekly pipeline.

Plain-Python (no pytest dependency): run `python tests/test_pipeline.py`.
Exit 0 = all green. Exit 1 = a regression. Every check below locks in a real
bug fixed during the 2026-06-15 hardening so it can never silently come back.

Covers:
  * classifier regression locks (drag-racing, "Dragon", real drag, gay venues,
    multi-city portability, closure-notice skip)
  * config contract (GAY_VENUE_SIGNATURES present + city-specific knobs exist)
  * generated-manifest invariants (>=3 featured/day, gay-first, no templated
    filler on featured cards) when a manifest exists
  * monetization slot is a safe no-op without data/sponsor.json
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("PYTHONUTF8", "1")

import config                       # noqa: E402
import eotw_selector as es          # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    status = "ok " if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" — {detail}" if (detail and not cond) else ""))
    if not cond:
        FAILS.append(name)


def ev(name, venue=""):
    return {"name": name, "venue": venue}


# ── 1. Classifier regression locks (pure, fast, deterministic) ───────────────
def test_classifier():
    print("classifier regression locks:")
    # car drag RACING must never count as gay (Fun Friday Drags Night @ Raceway)
    check("drag-racing @ raceway is NOT gay",
          es._is_lgbtq_strict(ev("Fun Friday Drags Night", "Tulsa Raceway Park")) is False)
    check("Motorama drag strip car show is NOT gay",
          es._is_lgbtq_strict(ev("Motorama at the Drag Strip - Car Show", "StubHub")) is False)
    # "Dragon" / "Dragonfly" substring must NOT trip the drag keyword
    check("'Dragon Paper Craft' is NOT gay",
          es._is_lgbtq_strict(ev("Dragon Paper Craft", "Kendall-Whittier Library")) is False)
    check("'Dragonfly Yoga' is NOT gay",
          es._is_lgbtq_strict(ev("Dragonfly Yoga", "Guthrie Green")) is False)
    # real drag performances MUST count as gay
    check("'DRAGNIFICENT!' is gay", es._is_lgbtq_strict(ev("DRAGNIFICENT!", "Club Majestic")) is True)
    check("'Benefit Drag Show' is gay", es._is_lgbtq_strict(ev("Benefit Drag Show", "Tulsa Eagle")) is True)
    # gay-venue signature: neutral title at a gay venue counts as gay
    check("neutral title @ Tulsa Eagle is gay (via config)",
          es._is_lgbtq_strict(ev("Monday Movie Night", "1338 E 3rd St")) is True)
    check("neutral title @ DVL is gay", es._is_lgbtq_strict(ev("Karaoke Brunch", "302 South Frankfort")) is True)
    # multi-city portability: an OKC bar is NOT auto-gay under Tulsa's config
    check("OKC 'The Boom' neutral title NOT gay under Tulsa config (portable)",
          es._is_lgbtq_strict(ev("Trivia Night", "The Boom, 2218 NW 39th, OKC")) is False)
    # closure notices + services must be skipped (never featured)
    check("'OKEQ Closed' is skipped", es._is_skip(ev("OKEQ Closed", "Dennis R. Neill Equality Center")) is True)
    check("support group is skipped", es._is_skip(ev("Gender Outreach Support Group", "Equality Center")) is True)


# ── 2. Config contract (city-specific knobs the shared code depends on) ──────
def test_config_contract():
    print("config contract:")
    for knob in ("GAY_VENUE_SIGNATURES", "TRUE_GAY_BAR_VENUES", "SIGNATURE_EVENT", "ANCHOR_CULTURAL_EVENT"):
        check(f"config.{knob} exists", hasattr(config, knob))
    check("GAY_VENUE_SIGNATURES non-empty", bool(getattr(config, "GAY_VENUE_SIGNATURES", ())))


# ── 3. Generated-manifest invariants (guards the featured selection output) ──
def test_manifest_invariants():
    print("generated-manifest invariants:")
    wk = config.current_week_key()
    man_path = os.path.join(ROOT, "data", "posts", wk, "slide_manifest.json")
    if not os.path.exists(man_path):
        print(f"  [skip] no manifest for {wk} (run generate-all to enable)")
        return
    man = json.load(open(man_path, encoding="utf-8"))
    fbd = man.get("featured_by_day", {})
    check("manifest has 7 days", len(fbd) == 7, f"{len(fbd)} days")
    try:
        from tools.preflight_post import _looks_templated
    except Exception:
        _looks_templated = lambda _t: False
    gay = tot = tpl = 0
    for day, evs in fbd.items():
        check(f"{day} has >=3 featured", len(evs) >= 3, f"{len(evs)}")
        for e in evs:
            tot += 1
            if es._is_lgbtq_strict(e):
                gay += 1
            if _looks_templated(e.get("description")) or _looks_templated(e.get("website_description")):
                tpl += 1
    if tot:
        check("featured templated-filler ratio <=25%", tpl / tot <= 0.25, f"{tpl}/{tot}")
        # gay-first: when the week has gay events at all, they should dominate featured
        check("featured gay ratio >=40% (gay-first)", gay / tot >= 0.40, f"{gay}/{tot}")


# ── 4. Monetization slot is a safe no-op without config ──────────────────────
def test_sponsor_slot_safe():
    print("monetization slot safety:")
    # The slot must be GUARDED (renders only if data/sponsor.json exists) so it is
    # a no-op by default AND safe once a sponsor is signed. Verify the guard exists
    # rather than asserting absence of a sponsor (which would break when monetized).
    gw = open(os.path.join(ROOT, "tools", "gen_website_html.py"), encoding="utf-8").read()
    check("website sponsor slot is guarded by sponsor.json existence check",
          "sponsor.json" in gw and "os.path.exists(_sp_path)" in gw)
    check("sponsor template is documented", os.path.exists(os.path.join(ROOT, "drafts", "sponsor", "sponsor.json.template")))


def test_venue_artifact():
    print("venue-artifact cleaner:")
    from tools.clean_event_data import is_venue_artifact
    # the bug: venue echoes the event name with no real-venue signal -> artifact
    check("'Starlight Concert Band -' venue is an artifact",
          is_venue_artifact("Starlight Concert Band - Above and Below", "Starlight Concert Band -") is True)
    check("full-name-as-venue is an artifact",
          is_venue_artifact("Velvet Chair Poetry Night at Gypsy", "Velvet Chair Poetry Night at Gypsy") is True)
    # real venues must be KEPT (address or venue-type word present)
    check("real venue w/ address is kept",
          is_venue_artifact("Drag Bingo", "Tulsa Eagle, 1338 E 3rd St") is False)
    check("real venue-type word is kept",
          is_venue_artifact("Story Time", "Pratt Library") is False)


def test_classifier_golden():
    print("golden classification cases (frozen verdicts):")
    fx = os.path.join(ROOT, "tests", "fixtures", "classifier_cases.json")
    if not os.path.exists(fx):
        print("  [skip] no fixture")
        return
    cases = json.load(open(fx, encoding="utf-8"))["cases"]
    bad = 0
    for c in cases:
        e = ev(c["name"], c.get("venue", ""))
        got_lg = bool(es._is_lgbtq_strict(e))
        got_sk = bool(es._is_skip(e))
        if got_lg != c["lgbtq_strict"] or got_sk != c["skip"]:
            bad += 1
            print(f"  [FAIL] {c['name'][:40]!r}: lgbtq {got_lg} (want {c['lgbtq_strict']}), "
                  f"skip {got_sk} (want {c['skip']})")
    check(f"all {len(cases)} golden classification cases match", bad == 0, f"{bad} mismatched")


def test_classifier_fuzz():
    print("classifier property/fuzz (generated matrix):")
    # Property 1: ANY car-racing context is never gay, regardless of prefix.
    racing_ctx = ["drag strip", "drag racing", "raceway", "speedway", "motorama", "dragway"]
    prefixes = ["Friday", "Annual", "Summer", "Big", "Pride", "Tulsa", "Fun"]
    p1 = all(not es._is_lgbtq_strict(ev(f"{p} {r} night", "Speedway Park"))
             for p in prefixes for r in racing_ctx)
    check("property: no racing-context event is ever classified gay", p1)
    # Property 2: 'dragon'/'dragonfly' words never trip the gay 'drag' path.
    p2 = all(not es._is_lgbtq_strict(ev(f"{w} {p}", "Some Library"))
             for w in ["Dragon", "Dragonfly", "Dragons", "Dragonboat"] for p in ["Craft", "Story", "Club"])
    check("property: 'dragon*' words never classify gay", p2)
    # Property 3: real drag-performance phrases always classify gay (any venue).
    p3 = all(es._is_lgbtq_strict(ev(f"Weekly {d}", v))
             for d in ["Drag Show", "Drag Brunch", "Drag Queen Bingo", "Drag King Revue"]
             for v in ["Anywhere", "Some Bar", ""])
    check("property: real drag-performance phrases always classify gay", p3)
    # Property 4: neutral title at ANY configured gay venue classifies gay.
    p4 = all(es._is_lgbtq_strict(ev("Open Night", sig)) for sig in getattr(config, "GAY_VENUE_SIGNATURES", ()))
    check("property: neutral title at every config gay-venue classifies gay", p4)


def test_quality_trend():
    print("quality-trend guard:")
    p = os.path.join(ROOT, "data", "description_scores.jsonl")
    if not os.path.exists(p):
        print("  [skip] no description_scores.jsonl yet (populated as weeks run)")
        return
    rows = [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
    if not rows:
        print("  [skip] scores file empty")
        return
    last = rows[-1]
    avg = last.get("avg") or last.get("average") or last.get("avg_score")
    if avg is None:
        print("  [skip] latest row has no avg score field")
        return
    # Floor guard: a catastrophic drop (avg < 40/100) means enrichment/voice broke.
    check(f"latest weekly voice-score avg >= 40 (was {avg})", float(avg) >= 40)


def test_featured_selection_golden():
    print("featured-selection golden (W25 lineup anchor):")
    gp = os.path.join(ROOT, "tests", "golden", "2026-W25_featured.json")
    man_path = os.path.join(ROOT, "data", "posts", "2026-W25", "slide_manifest.json")
    if not (os.path.exists(gp) and os.path.exists(man_path)):
        print("  [skip] golden or W25 manifest absent")
        return
    golden = json.load(open(gp, encoding="utf-8"))["featured_by_day"]
    man = json.load(open(man_path, encoding="utf-8"))["featured_by_day"]
    cur = {d: [e.get("name") for e in evs] for d, evs in man.items()}
    # Only meaningful while the W25 fixture data is in place; compares the exact
    # featured lineup so a selection-logic change that silently reorders/drops the
    # shipped W25 cards is caught. (Drift on a fresh scrape is expected — re-snapshot.)
    drift = [d for d in golden if cur.get(d) != golden[d]]
    check("W25 featured lineup matches golden snapshot", not drift,
          f"drifted days: {drift}")


def test_youth_screen():
    print("youth/under-18 non-gay screen:")
    yn = es._is_youth_nongay
    # under-18 programming, not gay -> screened OUT
    for n in ["Adopt a Pet Rock", "Dino Discovery", "Toddler Storytime",
              "Balloon-Twisting Workshop With Joe Coover", "Teen Craft Time",
              "Native Culture Make and Take: Corn-Husk Dolls", "2 News Weather Show!"]:
        check(f"DROP youth: {n[:34]}", yn(ev(n)) is True)
    # explicitly-gay youth programming -> PROTECTED (kept)
    for n, v in [("Drag Queen Story Hour", "Central Library"),
                 ("Queer Youth Group", "Equality Center"),
                 ("GSA Teen Meetup", "Dennis R. Neill")]:
        check(f"KEEP queer youth: {n[:30]}", yn(ev(n, v)) is False)
    # adult events -> never screened as youth
    for n, v in [("David Sedaris", "Magic City Books"), ("Pride Day Bingo", "Tulsa Eagle"),
                 ("Saturday Board Games at the Library", "Central Library")]:
        check(f"KEEP adult: {n[:30]}", yn(ev(n, v)) is False)


def test_gpra_source_registered():
    print("GPRA source wired:")
    ds = os.path.join(ROOT, "data", "dynamic_sources.json")
    if os.path.exists(ds):
        blob = open(ds, encoding="utf-8").read().lower()
        check("Great Plains Rodeo registered in dynamic_sources", "great plains rodeo" in blob)


def test_graphic_gate():
    """Lock in the 2026-06-21 fix: a cheap 'boxes with X's' (tofu) graphic must
    be structurally un-postable. Every low-level posting primitive must DEFINE a
    _gate AND CALL it, and the gate must block the known-bad fixture and pass the
    clean one. Regresses the bug where the Saturday IG image shipped ungated."""
    print("graphic gate (tofu / broken-image) locks:")
    fx = os.path.join(ROOT, "tests", "fixtures")
    bad = os.path.join(fx, "tofu_weekend_live.png")
    good = os.path.join(fx, "clean_weekend_ref.png")

    # detector + shared chokepoint
    try:
        from tools.preflight_image import gate_images
        import tools.detect_tofu as dt
        check("detector flags the known-bad tofu fixture",
              os.path.exists(bad) and not dt.scan_image(bad)["clean"])
        check("detector passes the known-good fixture",
              os.path.exists(good) and dt.scan_image(good)["clean"])
        raised = False
        try:
            gate_images([bad])
        except RuntimeError:
            raised = True
        check("gate_images raises on the bad image", raised)
        try:
            gate_images([good]); ok = True
        except Exception:
            ok = False
        check("gate_images passes the clean image", ok)
    except Exception as e:
        check("gate tooling importable", False, str(e))

    # every posting primitive must DEFINE _gate AND CALL it (call site present)
    primitives = {
        "posting/facebook.py": "posting.facebook",
        "posting/instagram.py": "posting.instagram",
        "posting/group_post.py": "posting.group_post",
        "posting/group_blast.py": "posting.group_blast",
    }
    for relpath, modname in primitives.items():
        src = open(os.path.join(ROOT, relpath), encoding="utf-8").read()
        has_def = "def _gate(" in src
        # >=1 call beyond the definition itself
        has_call = src.count("_gate(") >= 2
        check(f"{relpath} defines AND calls _gate", has_def and has_call,
              f"def={has_def} call={has_call}")
        try:
            mod = __import__(modname, fromlist=["_gate"])
            r = False
            try:
                mod._gate([bad])
            except RuntimeError:
                r = True
            check(f"{modname}._gate blocks the bad image", r)
        except Exception as e:
            check(f"{modname} importable for gate check", False, str(e))


def test_ybr_highlighting():
    """Lock in William 2026-06-21 + VENUE_FACTS.md: Yellow Brick Road events must
    be featured (any event at YBR counts as LGBTQ even with a neutral title) and
    framed as inclusive / everyone-welcome."""
    print("YBR highlighting (feature + inclusive framing):")
    check("YBR in config.GAY_VENUE_SIGNATURES",
          any("yellow brick" in s or s == "ybr" for s in getattr(config, "GAY_VENUE_SIGNATURES", ())))
    check("neutral-title YBR event is featurable",
          es._is_lgbtq_strict({"name": "Karaoke Night", "venue": "Yellow Brick Road, 2630 E 15th St"}) is True)
    check("YBR Pub event is featurable",
          es._is_lgbtq_strict({"name": "Dance Night", "venue": "YBR Pub"}) is True)
    check("a random sports bar is still NOT gay",
          es._is_lgbtq_strict({"name": "Trivia", "venue": "Some Sports Bar"}) is False)
    try:
        import content.generator as g
        out = g._apply_ybr_inclusive_note([{"name": "Karaoke", "venue": "Yellow Brick Road",
                                            "description": "Friday karaoke."}])
        check("YBR description gains inclusive framing",
              "everyone is welcome" in out[0]["description"].lower())
        non = g._apply_ybr_inclusive_note([{"name": "Trivia", "venue": "Sports Bar",
                                            "description": "Pub trivia."}])
        check("non-YBR description untouched", non[0]["description"] == "Pub trivia.")
    except Exception as e:
        check("inclusive-note helper importable", False, str(e))


# ── W28 Saturday carousel failures (William 2026-07-08): the same Elote drag
# brunch featured twice under two titles + a cancelled event as the third
# highlight. Locks: cross-source venue dedup, cancelled detection, and that
# neither guard over-fires on legit distinct events / ticket boilerplate.
def test_w28_saturday_dedup_and_cancelled():
    print("W28 Saturday dedup + cancelled locks:")
    try:
        from scraper.runner import (_same_event_by_venue, _is_cancelled,
                                    _is_never_feature, deduplicate)
    except Exception as e:
        check("runner dedup/cancelled helpers importable", False, str(e))
        return
    a = {"name": "Elote Drag Brunch", "date": "2026-07-11",
         "venue": "Elote Cafe & Catering, 514 S Boston Ave",
         "priority": 1, "source": "recurring"}
    b = {"name": "Drag Brunch : jul. 11th - stars, stripes & sequins",
         "date": "2026-07-11", "venue": "Elote Cafe & Catering",
         "priority": 2, "source": "community_groups"}
    check("Elote brunch under two titles = ONE event", _same_event_by_venue(a, b))
    check("deduplicate() collapses the Elote pair", len(deduplicate([dict(a), dict(b)])) == 1)
    check("'(Cancelled) Clothing Swap!' is cancelled",
          _is_cancelled({"name": "(Cancelled) Clothing Swap!", "description": ""}))
    check("cancelled implies never_feature",
          _is_never_feature({"name": "CANCELED: Pride Picnic", "description": ""}))
    check("'has been cancelled' in description caught",
          _is_cancelled({"name": "Movie Night",
                         "description": "This event has been cancelled due to weather."}))
    # Must-NOT-fire cases
    check("two different DJs same bar NOT merged",
          not _same_event_by_venue(
              {"name": "DJ | Gus", "date": "2026-07-11", "venue": "Club Majestic"},
              {"name": "DJ | Sir Juice", "date": "2026-07-11", "venue": "Club Majestic"}))
    check("same event name on DIFFERENT dates NOT venue-merged",
          not _same_event_by_venue(
              {"name": "Elote Drag Brunch", "date": "2026-07-11", "venue": "Elote Cafe & Catering"},
              {"name": "Elote Drag Brunch", "date": "2026-07-12", "venue": "Elote Cafe & Catering"}))
    check("'free cancellation' ticket boilerplate NOT flagged",
          not _is_cancelled({"name": "Comedy Show",
                             "description": "Free cancellation up to 24 hours. Flexible cancellation policy."}))
    # Real W28 near-misses surfaced by the dry-run: distinct same-venue events
    # sharing only GENERIC words or the VENUE's own name must never merge.
    eq = "Dennis R. Neill Equality Center, 621 E 4th St"
    check("two different support groups NOT merged",
          not _same_event_by_venue(
              {"name": "Gender Outreach Support Group", "date": "2026-07-08", "venue": eq},
              {"name": "Non-binary Support Group", "date": "2026-07-08", "venue": eq}))
    sat = "Saturn Room209 N Boulder, Tulsa, OK, United States"
    check("venue name in two titles NOT merge evidence",
          not _same_event_by_venue(
              {"name": "Happy Hour at Saturn Room", "date": "2026-07-06", "venue": sat},
              {"name": "Record Night at Saturn Room", "date": "2026-07-06", "venue": sat}))
    ybr = "Yellow Brick Road, 2630 E 15th St"
    check("'Clothing Swap' vs 'Monthly Clothing Swap at YBR' IS merged",
          _same_event_by_venue(
              {"name": "Clothing Swap", "date": "2026-07-06", "venue": ybr},
              {"name": "Monthly Clothing Swap at YBR", "date": "2026-07-06", "venue": ybr}))


def test_w40_top_pick_quality():
    """Regression lock, 2026-09-28 (W40): the TOP PICK box went to non-events.

    The shipped W40 deck led Monday with a weeks-long student art exhibit whose
    feed time was a 12:00 AM all-day marker, led Tuesday with 1-flamingo
    "Songwriter Showcase Auditions", put a donor-only Philbrook dinner and an
    under-5 play session on Wednesday, rated "Tulsa Pagan Pride Day" Super Gay,
    and left the one-off "2nd Annual Gay Ole Opry" off Thursday for the weekly
    DRAGNIFICENT. Replays a synthetic week through the real cmd_generate
    selection, sandboxed (temp data dir; no images, LLM or final review).
    """
    print("W40 TOP PICK quality locks:")
    import tempfile
    from datetime import datetime as _dt, timedelta as _td
    from content.textclean import clean_time
    from content.image_maker import _flamingo_score
    from scraper.runner import _is_junk_name

    pagan = ev("Tulsa Pagan Pride Day", "Tulsa, OK")
    check("'Tulsa Pagan Pride Day' is NOT gay", es._is_lgbtq_strict(pagan) is False)
    check("'Tulsa Pagan Pride Day' is not Super Gay", _flamingo_score(pagan) < 4)
    check("real Pride still gay", es._is_lgbtq_strict(ev("Miami NEOK Pride", "Riverview Park")) is True)
    check("lone 12:00 AM is an all-day marker", clean_time("12:00 AM") == "")
    check("'Discover events' is a junk name", _is_junk_name("Discover events"))
    check("'Little Garden Explorers' is youth programming",
          es._is_youth_nongay(ev("Little Garden Explorers", "Philbrook Museum of Art")) is True)
    check("support circle never featured",
          es._is_skip(ev("Community Care Providers Support Circle", "Equality Center")) is True)

    import config as _cfg
    import main as _main
    import content.image_maker as _im
    import content.generator as _gen
    import tools.final_deck_review as _fdr

    mon = (_dt.now() - _td(days=_dt.now().weekday())).date()
    day = lambda n: (mon + _td(days=n)).isoformat()
    eagle = "Tulsa Eagle, 1338 E 3rd St"
    week = [
        # Monday: recurring Eagle nights vs a fake-midnight exhibit, an audition
        # call and an academic talk
        {"name": "Monday Movie Night", "venue": eagle, "date": day(0), "time": "7:00 PM", "source": "recurring"},
        {"name": "Gaymer Night", "venue": eagle, "date": day(0), "time": "8:00 PM", "source": "recurring"},
        {"name": "Spotlight Student Art Exhibition", "venue": "McFarlin Library", "date": day(0),
         "time": "12:00 AM", "source": "extended_calendars"},
        {"name": "Songwriter Showcase Auditions", "venue": "Tulsa Community College", "date": day(0),
         "time": "", "source": "rendered_sites"},
        {"name": "CSG Guest Speaker Event: Proceduralism in Film & Games", "venue": "University of Tulsa",
         "date": day(0), "time": "", "source": "rendered_sites"},
        {"name": "Discover events", "venue": "Las Vegas", "date": day(0), "time": "", "source": "facebook_events"},
        # Tuesday: the annual queer show vs the weekly drag night
        {"name": "Sapphic Dance Party", "venue": "473 Bar & Backyard", "date": day(1),
         "time": "9:00 PM", "source": "manual"},
        {"name": "PUNK ROCK PAJAMA PARTY w/GHOUL FRIENDS Queer Cabaret", "venue": "The Campbell Hotel",
         "date": day(1), "time": "6:00 PM", "source": "eventbrite"},
        {"name": "2nd Annual Gay Ole Opry: Comin Out Country",
         "venue": "Dennis R. Neill Equality Center, 621 E 4th St", "date": day(1), "time": "7:00 PM",
         "source": "okeq"},
        {"name": "DRAGNIFICENT! at Club Majestic", "venue": "Club Majestic, 124 N Boston Ave",
         "date": day(1), "time": "", "source": "qlist"},
        # Wednesday: donor dinner, toddler program, 1-flamingo concert, Pagan Pride
        {"name": "Tea Party Wednesday", "venue": eagle, "date": day(2), "time": "2:00 PM - 8:00 PM",
         "source": "recurring"},
        {"name": "Phillips Society Recognition Dinner", "venue": "Philbrook Museum of Art",
         "date": day(2), "time": "5:30 PM", "source": "philbrook_museum"},
        {"name": "Little Garden Explorers", "venue": "Philbrook Museum of Art", "date": day(2),
         "time": "9:30 AM", "source": "philbrook_museum"},
        {"name": "Cameron Whitcomb", "venue": "Cain's Ballroom", "date": day(2), "time": "",
         "source": "cains_ballroom"},
        {"name": "Tulsa Pagan Pride Day", "venue": "Tulsa, OK", "date": day(2), "time": "9:00 AM",
         "source": "facebook_events"},
        # The real W40 events of the week, so EOTW promotion cannot be what
        # seats the Opry on Tuesday.
        {"name": "Homo Hotel Happy Hour", "venue": "Mayo Hotel, 115 W 5th St, Tulsa", "date": day(4),
         "time": "6:00 PM - 8:00 PM", "source": "homo_hotel"},
        {"name": "Miami NEOK Pride", "venue": "George E. Francis Riverview Park, 700 S Main St, Miami, OK",
         "date": day(5), "time": "12:00 PM", "source": "okeq"},
    ]
    for e in week:
        e.setdefault("description", "")
        e.setdefault("url", "")

    cap = {}
    saved = (_cfg.DATA_DIR, _cfg.EVENTS_DIR, _im.create_carousel, _im.save_carousel,
             _gen.generate_post_caption, _fdr.run_for_week, os.environ.get("TULSAGAYS_SKIP_ENRICH"))

    def _fake_carousel(*a, events_by_day=None, **k):
        cap["ebd"] = events_by_day
        return []

    def _no_caption(*a, **k):
        raise RuntimeError("no LLM in tests")

    with tempfile.TemporaryDirectory() as tmp:
        try:
            _cfg.DATA_DIR = tmp
            _cfg.EVENTS_DIR = os.path.join(tmp, "events")
            os.makedirs(_cfg.EVENTS_DIR, exist_ok=True)
            with open(os.path.join(_cfg.EVENTS_DIR, f"{_cfg.current_week_key()}_all.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"events": week}, f)
            _im.create_carousel = _fake_carousel
            _im.save_carousel = lambda *a, **k: []
            _gen.generate_post_caption = _no_caption
            _fdr.run_for_week = lambda *a, **k: None
            os.environ["TULSAGAYS_SKIP_ENRICH"] = "1"
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                _main.cmd_generate("all")
        except Exception as e:
            check("W40 replay runs", False, repr(e))
            return
        finally:
            (_cfg.DATA_DIR, _cfg.EVENTS_DIR, _im.create_carousel, _im.save_carousel,
             _gen.generate_post_caption, _fdr.run_for_week, _skip) = saved
            if _skip is None:
                os.environ.pop("TULSAGAYS_SKIP_ENRICH", None)
            else:
                os.environ["TULSAGAYS_SKIP_ENRICH"] = _skip

    ebd = cap.get("ebd") or {}
    names = lambda d: [e.get("name") for e in ebd.get(d, [])]
    m, t, w = names("Monday"), names("Tuesday"), names("Wednesday")
    check("Monday TOP PICK is an Eagle night, not the exhibit/audition/lecture",
          bool(m) and m[0] in ("Monday Movie Night", "Gaymer Night"), f"Monday: {m[:3]}")
    check("audition call never on a slide", "Songwriter Showcase Auditions" not in m, f"Monday: {m}")
    check("'Discover events' never on a slide", "Discover events" not in m, f"Monday: {m}")
    check("fake 12:00 AM time blanked",
          all(not e.get("time") for e in ebd.get("Monday", [])
              if e.get("name") == "Spotlight Student Art Exhibition"))
    check("annual Gay Ole Opry featured over weekly DRAGNIFICENT",
          "2nd Annual Gay Ole Opry: Comin Out Country" in t[:3], f"Tuesday: {t[:3]}")
    check("Wednesday TOP PICK is the gay event, not a 1-flamingo concert",
          bool(w) and w[0] == "Tea Party Wednesday", f"Wednesday: {w[:3]}")
    check("donor-only dinner never on a slide", "Phillips Society Recognition Dinner" not in w, f"Wednesday: {w}")
    check("toddler program never on a slide", "Little Garden Explorers" not in w, f"Wednesday: {w}")


def test_w46_gay_first_and_welcoming():
    """Regression lock, 2026-11-11 (W46). William: "My Tulsa gays posts are
    showing a lot of things that aren't even gay in the events and that the
    average gay person probably would not be welcome at."

    The shipped W46 deck led Sunday with "Homecoming Weekend Brunch for Parents,
    Families & Alumni" (University of Tulsa) over the Black Queer Tulsa brunch and
    Club Majestic's talent night, badged a straight singles mixer and a Route 66
    "VIP Party" Gay-Friendly ('art' matched inside 'party'), and the week's list
    carried campus ministry lunches, Bible studies and a private wedding reception.
    Replays a synthetic week through the real cmd_generate selection, sandboxed.
    """
    print("W46 gay-first + welcoming locks:")
    import tempfile
    from datetime import datetime as _dt, timedelta as _td
    from content.image_maker import _flamingo_score
    from scraper.welcome import unwelcoming_reason

    # Pure locks: the welcome rule and the honest flamingo badge.
    def w(name, venue="", url="", source="rendered_sites", desc=""):
        return {"name": name, "venue": venue, "url": url, "source": source, "description": desc}
    check("campus ministry lunch is not welcoming",
          bool(unwelcoming_reason(w("Baptist Collegiate Ministries Free Lunch Monday", "University of Tulsa"))))
    check("Bible study is not welcoming",
          bool(unwelcoming_reason(w("Asbury Campus Fellowship Bible Study", "University of Tulsa"))))
    check("straight singles mixer is not welcoming",
          bool(unwelcoming_reason(w("Intelligent Singles Mixer in Tulsa OK", "Roof Sixty-Six Rooftop Bar"))))
    check("private wedding reception is dropped even at the Equality Center",
          bool(unwelcoming_reason(w("Alistair Wedding Reception",
                                    "Dennis R. Neill Equality Center, 621 E 4th St", source="okeq"))))
    check("affirming congregation's worship stays",
          not unwelcoming_reason(w("Sunday Worship", "All Souls Unitarian Church")))
    check("Boston Avenue UMC (affirming) stays",
          not unwelcoming_reason(w("Advent Worship Service", "Boston Avenue United Methodist")))
    check("a public campus recital stays",
          not unwelcoming_reason(w("David B. Waters Trust String Quartet Recital", "University of Tulsa")))
    check("a queer event on campus stays",
          not unwelcoming_reason(w("TU Pride Alumni Mixer", "University of Tulsa")))
    check("a gay singles night stays", not unwelcoming_reason(w("Gay Singles Mixer", "Tulsa Eagle, 1338 E 3rd St")))
    check("'VIP Party' is not Gay-Friendly ('art' inside 'party')",
          _flamingo_score(w("Oklahoma Route 66 Centennial Celebration VIP Party", "OKPOP Museum")) == 1)
    check("rooftop singles mixer is not Gay-Friendly",
          _flamingo_score(w("Intelligent Singles Mixer in Tulsa OK", "Roof Sixty-Six Rooftop Bar")) == 1)
    check("drag brunch still Super Gay",
          _flamingo_score(w("Drag Brunch : nov. 11th - gone cuntry", "Elote Cafe & Catering",
                            source="community_groups")) == 5)
    check("Eagle karaoke still Super Gay",
          _flamingo_score(w("Tulsa Eagle Tuesday Karaoke", "Tulsa Eagle, 1338 E 3rd St", source="recurring")) == 5)
    from scraper.welcome import is_big_event
    check("Route 66 Centennial crawl is big", is_big_event(w("Route 66 Centennial Crawl", "Guthrie Green")))
    check("State Fair is big", is_big_event(w("Tulsa State Fair", "Expo Square")))
    check("a curated major event is big",
          is_big_event(w("Zeeco Oktoberfest Tulsa", "River West Festival Park", source="major_tulsa")))
    check("a Circle Cinema screening is not big",
          not is_big_event(w("The One", "Circle Cinema, 10 S Lewis Ave", source="circle_cinema")))
    check("a comedy-club set is not big", not is_big_event(w("Ari Matti", "Bricktown Comedy Club Tulsa")))
    check("'$5 First Friday at LowDown' is not big", not is_big_event(w("$5 First Friday at LowDown", "LowDown")))
    from scraper.welcome import earns_slide_without_being_gay as slide_ok
    check("a gay-oriented pop show earns a slot ('pop stars and gay friendly artists')",
          slide_ok(w("Chappell Roan", "Cain's Ballroom")))
    check("an arena show by a non-gay-oriented act does not", not slide_ok(w("Koe Wetzel", "BOK Center")))
    check("a play at a theatre company earns a slot ('plays in theaters')", slide_ok(w("Rent", "Theatre Tulsa")))
    check("a rock show at Tulsa Theater is not a play",
          not slide_ok(w("W.A.S.P. -1984 TO HEADLESS", "Tulsa Theater")))
    check("an art sale is still Gay-Friendly",
          _flamingo_score(w("Red Heat Ceramics 6th Annual Ceramic Art Sale", "Tulsa, OK")) == 2)

    import config as _cfg
    import main as _main
    import content.image_maker as _im
    import content.generator as _gen
    import tools.final_deck_review as _fdr

    mon = (_dt.now() - _td(days=_dt.now().weekday())).date()
    day = lambda n: (mon + _td(days=n)).isoformat()
    eagle = "Tulsa Eagle, 1338 E 3rd St"
    majestic = "Club Majestic, 124 N Boston Ave"
    week = [
        {"name": "Monday Movie Night", "venue": eagle, "date": day(0), "time": "7:00 PM", "source": "recurring"},
        {"name": "Baptist Collegiate Ministries Free Lunch Monday", "venue": "University of Tulsa",
         "date": day(0), "time": "11:30 AM", "source": "rendered_sites", "url": "https://calendar.utulsa.edu/"},
        {"name": "Yoga With Bea", "venue": "University of Tulsa", "date": day(0), "time": "5:00 PM",
         "source": "rendered_sites", "url": "https://calendar.utulsa.edu/"},
        # Wednesday: no gay event at all. Big citywide events must fill the
        # slide ahead of small welcoming ones ("Some things are okay if they're
        # big things but like some are not", William 2026-11-11).
        {"name": "Route 66 Tulsa Birthday Bash & Veterans Day Parade", "venue": "Downtown Tulsa",
         "date": day(2), "time": "", "source": "major_tulsa"},
        {"name": "Route 66 Centennial Crawl", "venue": "Guthrie Green", "date": day(2), "time": "6:00 PM",
         "source": "rendered_sites"},
        {"name": "Tulsa State Fair", "venue": "Expo Square, 4145 E 21st St", "date": day(2), "time": "10:00 AM",
         "source": "rendered_sites"},
        {"name": "The One", "venue": "Circle Cinema, 10 S Lewis Ave, Tulsa", "date": day(2), "time": "7:00 PM",
         "source": "circle_cinema"},
        {"name": "Docent-Led Tour: Collection Highlights", "venue": "Philbrook Museum of Art, 2727 S Rockford Rd",
         "date": day(2), "time": "2:00 PM", "source": "philbrook_museum"},
        {"name": "Ari Matti", "venue": "Bricktown Comedy Club Tulsa", "date": day(2), "time": "7:00 PM",
         "source": "rendered_sites"},
        {"name": "DRAGNIFICENT! Drag Show", "venue": majestic, "date": day(3), "time": "10:00 PM",
         "source": "community_groups"},
        {"name": "Intelligent Singles Mixer in Tulsa OK", "venue": "Roof Sixty-Six Rooftop Bar",
         "date": day(3), "time": "6:00 PM", "source": "eventbrite"},
        # The week's real Event-of-the-Week candidates, on Friday/Saturday, so EOTW
        # promotion cannot be what seats a gay event in Sunday's box.
        {"name": "Homo Hotel Happy Hour", "venue": "Mayo Hotel, 115 W 5th St, Tulsa", "date": day(4),
         "time": "6:00 PM - 8:00 PM", "source": "homo_hotel"},
        {"name": "Miami NEOK Pride", "venue": "George E. Francis Riverview Park, 700 S Main St, Miami, OK",
         "date": day(5), "time": "12:00 PM", "source": "okeq"},
        # Sunday: two recurring gay events vs a straight one-off "fun" festival
        # (the class that used to outrank every recurring gay event for the box),
        # the TU homecoming brunch, and a private booking on the OKEQ calendar.
        {"name": "Sunday Showdown Open Talent Night", "venue": majestic, "date": day(6),
         "time": "Doors 9 PM, Show 11 PM", "source": "recurring"},
        {"name": "Black Queer Tulsa Monthly Brunch", "venue": "Various locations, Tulsa", "date": day(6),
         "time": "", "source": "recurring"},
        {"name": "Fall Harvest Art Festival", "venue": "Guthrie Green", "date": day(6), "time": "11:00 AM",
         "source": "rendered_sites"},
        {"name": "Homecoming Weekend Brunch for Parents, Families & Alumni", "venue": "University of Tulsa",
         "date": day(6), "time": "", "source": "rendered_sites", "url": "https://calendar.utulsa.edu/"},
        {"name": "Alistair Wedding Reception", "venue": "Dennis R. Neill Equality Center, 621 E 4th St",
         "date": day(6), "time": "3:00 PM", "source": "okeq"},
    ]
    for e in week:
        e.setdefault("description", "")
        e.setdefault("url", "")

    cap = {}
    saved = (_cfg.DATA_DIR, _cfg.EVENTS_DIR, _im.create_carousel, _im.save_carousel,
             _gen.generate_post_caption, _fdr.run_for_week, os.environ.get("TULSAGAYS_SKIP_ENRICH"))

    def _fake_carousel(*a, events_by_day=None, featured_events=None, **k):
        cap["ebd"] = events_by_day
        cap["eotw"] = featured_events
        return []

    def _no_caption(*a, **k):
        raise RuntimeError("no LLM in tests")

    with tempfile.TemporaryDirectory() as tmp:
        try:
            _cfg.DATA_DIR = tmp
            _cfg.EVENTS_DIR = os.path.join(tmp, "events")
            os.makedirs(_cfg.EVENTS_DIR, exist_ok=True)
            with open(os.path.join(_cfg.EVENTS_DIR, f"{_cfg.current_week_key()}_all.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"events": week}, f)
            _im.create_carousel = _fake_carousel
            _im.save_carousel = lambda *a, **k: []
            _gen.generate_post_caption = _no_caption
            _fdr.run_for_week = lambda *a, **k: None
            os.environ["TULSAGAYS_SKIP_ENRICH"] = "1"
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                _main.cmd_generate("all")
        except Exception as e:
            check("W46 replay runs", False, repr(e))
            return
        finally:
            (_cfg.DATA_DIR, _cfg.EVENTS_DIR, _im.create_carousel, _im.save_carousel,
             _gen.generate_post_caption, _fdr.run_for_week, _skip) = saved
            if _skip is None:
                os.environ.pop("TULSAGAYS_SKIP_ENRICH", None)
            else:
                os.environ["TULSAGAYS_SKIP_ENRICH"] = _skip

    ebd = cap.get("ebd") or {}
    names = lambda d: [e.get("name") for e in ebd.get(d, [])]
    shown = {n for d in ebd for n in names(d)}
    eotw = [e.get("name") for e in (cap.get("eotw") or [])]
    sun = names("Sunday")
    check("Sunday TOP PICK is a gay event, not the straight festival or homecoming brunch",
          bool(sun) and sun[0] in ("Sunday Showdown Open Talent Night", "Black Queer Tulsa Monthly Brunch"),
          f"Sunday: {sun[:3]}")
    check("both Sunday gay events are in the featured 3",
          {"Sunday Showdown Open Talent Night", "Black Queer Tulsa Monthly Brunch"} <= set(sun[:3]),
          f"Sunday: {sun[:3]}")
    for gone in ("Homecoming Weekend Brunch for Parents, Families & Alumni", "Alistair Wedding Reception",
                 "Intelligent Singles Mixer in Tulsa OK", "Baptist Collegiate Ministries Free Lunch Monday",
                 "Yoga With Bea"):
        check(f"'{gone}' is on no slide", gone not in shown)
    check("a private wedding reception is never Event of the Week",
          "Alistair Wedding Reception" not in eotw, f"EOTW: {eotw}")
    wed = names("Wednesday")
    big3 = {"Route 66 Tulsa Birthday Bash & Veterans Day Parade", "Route 66 Centennial Crawl", "Tulsa State Fair"}
    check("a day with no gay event features the BIG events, not small filler",
          set(wed[:3]) == big3, f"Wednesday: {wed[:3]}")
    check("small welcoming events stay off the slide when big ones fill it",
          not ({"The One", "Docent-Led Tour: Collection Highlights", "Ari Matti"} & set(wed[:3])),
          f"Wednesday: {wed[:3]}")


# ── Final deck review (William 2026-07-09): the last-eyes pass over the
# generated deck — cancelled, dupes, recurring-vs-one-off, best picks.
def test_ig_date_anchor_contract():
    """W33 (2026-08-10) was HARD-BLOCKED by a Saturday duplicate because the IG
    caption extractor resolved BARE weekday captions against the CURRENT WEEK
    instead of the post date. A 'SATURDAY NIGHT!' post made 2026-08-06 (for 8/08)
    landed on 8/15 and collided with the real 8/15 flyer event; 'SUNDAY NIGHT!'
    posted 8/07 (for 8/09) landed on 8/16.

    The behaviour lives in a prompt, so this locks the CONTRACT: the anchoring
    rules must stay in the prompt and the system line must not reintroduce
    'today's date' as a co-equal anchor. Verified live 2026-08-10 against the real
    captions: bare weekdays resolved to 8/08 and 8/09, while the explicit
    'SATURDAY 8/15' and the 18-day-out 'THURSDAY AUGUST 27TH' were preserved.
    Do not weaken without re-running that check. See gap G428.
    """
    print("IG caption date-anchor contract:")
    try:
        src = os.path.join(ROOT, "scraper", "instagram_orgs.py")
        with open(src, encoding="utf-8") as f:
            code = f.read()
    except Exception as e:
        check("instagram_orgs.py readable", False, str(e))
        return

    check("anchors on the POST DATE, not the current week",
          "against THE POST DATE, never against the current week" in code)
    check("explicit dates win over a bare weekday",
          "EXPLICIT date in the caption ALWAYS wins" in code)
    check("bare weekday = first occurrence ON OR AFTER the post date",
          "FIRST such weekday ON OR AFTER the post date" in code)
    check("never emits a date before the post date",
          "NEVER output a date BEFORE the post date" in code)
    # The old wording is what produced the W33 collision.
    check("old 'post date and today's date' anchor is gone",
          "against the post date and today's" not in code)
    # The window must stay loose enough for real advance announcements
    # ('THURSDAY AUGUST 27TH' posted 8/09 = 18 days out is legitimate).
    try:
        sys.path.insert(0, os.path.join(ROOT, "scraper"))
        from scraper.instagram_orgs import InstagramOrgScraper as IOS
        check("announce window still allows a real advance post",
              IOS._within_announce_window("2026-08-27", "2026-08-09") is True)
        check("announce window still rejects a pre-post date",
              IOS._within_announce_window("2026-08-01", "2026-08-09") is False)
    except Exception as e:
        check("instagram_orgs importable", False, str(e))


def test_tulsa_eagle_ig_extraction():
    """The Tulsa Eagle's OWN captions, and what the extractor must do with them.

    MEASURED 2026-09-09 against 14 real @tulsaeagle posts (2026-08-27..09-08),
    read from the venue's live post pages and stored verbatim in
    tests/fixtures/tulsa_eagle_ig_captions_2026-09-09.json.

    The standing diagnosis said the Eagle "publishes no dated events" and that
    its programming was undated recurring nights. That was WRONG, and it had the
    module's comment block and the domain SKILL.md agreeing with it. What the
    Eagle actually does is post ONCE A DAY, ON THE DAY, at ~12:03pm CT (all 12
    image posts land within a two-minute window at 17:03 UTC), and each caption
    names 2-3 real events with real times. Extraction works fine; the venue
    simply gives ZERO days of forward notice, so a weekly deck built on Monday
    can only ever see the days that have already happened.

    This test locks the four real defects found in that measurement:
      1. NO FABRICATED EVENTS. The 2026-08-30 caption says "after your brunchin
         & lunchin" and announces no brunch at all; substring cue matching found
         "brunch" inside "brunchin" and the regex path emitted "Drag Brunch at
         Tulsa Eagle" - a party that did not exist, on the public deck.
      2. NO GREETING BANNERS AS EVENT NAMES. Three of twelve regex-path events
         were named "HAPPY MONDAY DIRTY BIRDS !!!" / "Happy Thursday Boys and
         Girls !!!!" / "Happy HumpDay you Dirty Birds !! !", and one of those
         was in-week and would have shipped.
      3. NO STAFF-SHIFT PROSE AS EVENT NAMES ("ISAAC opens today @2 to get your
         week started with $5 well cocktails all day").
      4. NO DATE THE CAPTION DOES NOT CLAIM. The LLM tier dated the Sunday
         2026-09-06 "LABOR DAY COOKOUT @4" to Monday 2026-09-07 because that was
         Labor Day; the announce window (+1 day) and the in-week filter both
         waved it through.

    Both directions are checked: real dated events survive, and undatable or
    unsupported ones are still dropped.
    """
    print("Tulsa Eagle IG extraction (real captions, 2026-09-09):")
    from scraper.instagram_orgs import InstagramOrgScraper as IOS

    fx = os.path.join(ROOT, "tests", "fixtures",
                      "tulsa_eagle_ig_captions_2026-09-09.json")
    try:
        with open(fx, encoding="utf-8") as f:
            posts = json.load(f)
    except Exception as e:
        check("Eagle caption fixture readable", False, str(e))
        return
    check("fixture holds the 14 measured captions", len(posts) == 14, f"got {len(posts)}")

    VENUE = "Tulsa Eagle, 1338 E 3rd St"
    by_date = {p["posted_on"]: p["caption"] for p in posts}
    names = {d: IOS._derive_event_name(c, VENUE) for d, c in by_date.items()}

    # ---- 1. never invent an event -------------------------------------------
    brunch_caption = by_date["2026-08-30"]
    check("2026-08-30 caption really does say 'brunchin'",
          "brunchin" in brunch_caption)
    check("2026-08-30 caption announces no drag brunch",
          "drag" not in brunch_caption.lower())
    check("no fabricated 'Drag Brunch' from 'brunchin & lunchin'",
          "Drag Brunch" not in names["2026-08-30"], names["2026-08-30"])
    check("a bare 'brunch' cue never prints 'Drag'",
          "Drag" not in IOS._derive_event_name("sunday brunch at 11", VENUE))
    check("a real drag brunch still reads as one",
          IOS._derive_event_name("DRAG BRUNCH sunday at 11", VENUE)
          == "Drag Brunch at Tulsa Eagle")

    # ---- 2. greeting banners are never event names --------------------------
    for d in ("2026-09-07", "2026-09-03", "2026-09-02", "2026-08-30"):
        n = names[d]
        check(f"{d}: greeting is not the event name",
              not n.lower().startswith(("happy", "its ", "it's ", "welcome to")), n)
    check("bare greeting line is rejected as a title",
          IOS._looks_like_a_title("HAPPY MONDAY DIRTY BIRDS") is False)

    # ---- 3. staff-shift prose is never an event name ------------------------
    for d, n in names.items():
        low = n.lower()
        check(f"{d}: name is not shift prose",
              not any(w in low for w in (" opens ", " opens", "has got you",
                                         "takes over", "to get your")), n)

    # ---- 4. the venue's OWN name for the night wins -------------------------
    expected = {
        "2026-09-08": "Tulsa Eagle Tuesday Karaoke",
        "2026-09-07": "Monday Movie Night",
        "2026-09-05": "LEATHER NIGHT",
        "2026-09-04": "TouchTunes Friday",
        "2026-09-03": "Thirsty Thursday",
        "2026-09-02": "Underwear Night",
        "2026-08-29": "ICAO: COMEDY SHOW",
        "2026-08-28": "ROBO-TECHNO PARTY",
    }
    for d, want in expected.items():
        check(f"{d}: named '{want}'", names[d] == want, f"got {names[d]!r}")

    # A caption that names nothing must fall back to the venue label, never to
    # a sentence of caption prose.
    check("undated 'THIS WEEKEND' post yields the generic venue label",
          names["2026-08-27"] == "Event at Tulsa Eagle", names["2026-08-27"])

    # ---- 5. every caption's date must resolve to its own post date ----------
    # The Eagle posts day-of, so this is the whole ballgame: a caption dated to
    # any other day is a mis-date.
    for d, c in by_date.items():
        got = IOS._resolve_relative_date(c.lower(), d)
        check(f"{d}: no-LLM date resolves to the post date or not at all",
              got in (d, ""), f"got {got!r}")

    # ---- 6. caption-support guard: both directions --------------------------
    cookout = by_date["2026-09-06"]
    check("the real mis-date is refused (Sun cookout dated Mon)",
          IOS._date_supported_by_caption("2026-09-07", cookout, "2026-09-06") is False)
    check("the honest same-day date is accepted",
          IOS._date_supported_by_caption("2026-09-06", cookout, "2026-09-06") is True)
    check("a real advance post with an explicit date survives (Majestic 8/27)",
          IOS._date_supported_by_caption(
              "2026-08-27", "THURSDAY AUGUST 27TH Tulsa Supreme Beach Party",
              "2026-08-09") is True)
    check("an explicit slash date survives",
          IOS._date_supported_by_caption("2026-08-15", "SATURDAY 8/15 doors at 9",
                                         "2026-08-01") is True)
    check("a bare weekday named in the caption survives",
          IOS._date_supported_by_caption("2026-09-11", "join us FRIDAY for the party",
                                         "2026-09-09") is True)
    check("the WRONG weekday is refused",
          IOS._date_supported_by_caption("2026-09-12", "join us FRIDAY for the party",
                                         "2026-09-09") is False)
    check("'tomorrow' survives",
          IOS._date_supported_by_caption("2026-09-10", "dance party tomorrow at 9",
                                         "2026-09-09") is True)
    check("a date the caption never claims is refused",
          IOS._date_supported_by_caption("2026-09-11", "come hang with us @2 today",
                                         "2026-09-09") is False)

    # ---- 7. the announce window is NOT what loses the Eagle ----------------
    # Verified rather than assumed (it was the prime suspect): every one of the
    # Eagle's day-of posts has gap 0, so the window drops nothing here. Do not
    # loosen MAX_ANNOUNCE_GAP_DAYS "to make the Eagle work" - it is not the cause.
    for d in by_date:
        check(f"{d}: announce window keeps a day-of post",
              IOS._within_announce_window(d, d) is True)

    # ---- 8. truncation must not silently discard a good extraction ---------
    src = os.path.join(ROOT, "scraper", "instagram_orgs.py")
    with open(src, encoding="utf-8") as f:
        code = f.read()
    check("extraction token budget is large enough for a daily poster",
          "MAX_EXTRACT_TOKENS = 4000" in code)
    check("max_tokens=1500 is gone from both LLM tiers",
          "max_tokens=1500" not in code and '"max_tokens": 1500' not in code)
    check("truncated LLM JSON salvages its complete events",
          "salvaged" in code and "LLM JSON truncated" in code)

    # ---- 9. the web-session tier must survive an HTML (walled) response ----
    # On 2026-09-09 all 9 venues logged "Unexpected token '<'" and the web tier
    # returned 0 posts while the session was in fact alive (ds_user_id present):
    # Instagram answers a walled/rate-limited API call with HTTP 200 + an HTML
    # login page, so `await r.json()` threw SyntaxError, and that exception
    # escaped PAST the topsearch fallback into the outer catch. A fallback you
    # can never reach is not a fallback.
    # 2026-10-23 (68dfca8) the tier stopped hand-building API calls and now reads
    # the app's own PolarisProfilePostsQuery response, parsed in Python. Same
    # invariant, new markers: the json.loads sits in a try that names the failure,
    # and a walled page is identified from the page state, not a parse error.
    web = os.path.join(ROOT, "scraper", "instagram_web.py")
    with open(web, encoding="utf-8") as f:
        wcode = f.read()
    check("every JSON parse in the web tier is guarded",
          "posts query returned non-JSON" in wcode)
    check("no unguarded await r1.json() remains",
          "await r1.json()" not in wcode)
    check("an HTML wall is reported as such, not as a SyntaxError",
          "login wall (session not accepted)" in wcode)


def test_ig_per_handle_trail():
    """IG feed fix, 2026-11-11 (William: "fix the instagram feeds").

    W40-W46 showed 0 events from most venue handles and the health file could
    not say why: it held only {posts, events} per venue, the Graph tier logged
    its failures at DEBUG, and nothing recorded which guard dropped what. This
    locks the four changes that came out of that:
      1. A post's time comes from its SHORTCODE (media id >> 23 = ms since
         Instagram's epoch). Proven on all 14 real fixture posts. The logged-out
         reader no longer opens each post page to read taken_at, so a handle the
         login can't see (@tulsaybr) costs ONE logged-out page load, not ~13.
      2. Post dates are Tulsa's calendar day. Graph's `timestamp[:10]` is the UTC
         day; 16 of the 57 venue posts behind past IG events went up after 6pm
         CST / 7pm CDT, so their "tonight" landed a day late, and a Sunday-night
         post's "tonight" became Monday in the NEXT week's deck.
      3. Every handle's trail is written to data/ig_scrape_health.json: the tier
         and handle that answered, posts read, newest post, candidates, each
         guard's drops, in-week events, and each failed tier's reason (Meta's
         own error code, e.g. 190 = dead token, 110 = personal account).
      4. The runner adds what its quality filter and dedup did per venue, since a
         venue's night merged into a Facebook row counts as 0 for the venue.
    """
    print("IG per-handle trail (2026-11-11):")
    import io
    import tempfile
    import time as _time
    import urllib.error
    import urllib.request
    from datetime import datetime as _dt, timezone as _tz
    from scraper import instagram_orgs as io_mod
    from scraper import instagram_web as iw
    from scraper.instagram_orgs import InstagramOrgScraper as IOS
    from scraper.tz_guard import local_date_from_epoch, local_date_from_iso

    fx = os.path.join(ROOT, "tests", "fixtures", "tulsa_eagle_ig_captions_2026-09-09.json")
    with open(fx, encoding="utf-8") as f:
        eagle = json.load(f)

    # ---- 1. shortcode -> post time, against 14 real posts -------------------
    hits = 0
    for p in eagle:
        code = p["url"].rstrip("/").split("/")[-1]
        hits += local_date_from_epoch(iw.shortcode_taken_at(code)) == p["posted_on"]
    check("shortcode date matches the post page on all 14 real Eagle posts",
          hits == len(eagle) == 14, f"{hits}/{len(eagle)}")
    ts = iw.shortcode_taken_at("DdCLZsqFM8J")          # 2026-09-08 post
    check("decoded time is the Eagle's scheduled 17:03 UTC slot",
          _dt.fromtimestamp(ts, _tz.utc).strftime("%H:%M") == "17:03", str(ts))
    check("a long (share) code decodes from its first 11 chars",
          iw.shortcode_taken_at("DdCLZsqFM8J" + "x" * 28) == ts)
    check("garbage is not a post time",
          iw.shortcode_taken_at("x") == 0 and iw.shortcode_taken_at("ZZZZZZZZZZZ") == 0
          and iw.shortcode_taken_at("") == 0)

    # ---- 2. Tulsa's calendar day, not UTC's ---------------------------------
    check("Sun 7:31pm CST post (01:31 UTC Mon) is dated Sunday",
          local_date_from_iso("2026-11-09T01:31:00+0000") == "2026-11-08")
    check("Sun 11:30pm CDT post (04:30 UTC Mon) is dated Sunday",
          local_date_from_iso("2026-09-14T04:30:00+0000") == "2026-09-13")
    check("a midday post keeps its day", local_date_from_iso("2026-09-14T17:03:00Z") == "2026-09-14")
    check("unreadable stamp is empty, never guessed", local_date_from_iso("soon") == "")

    # ---- 3. Graph tier: local anchor, answered_by, Meta's error code --------
    org = {"username": "dvltulsa", "source_name": "dvl_ig", "default_venue": "DVL"}
    real_open, real_tok = urllib.request.urlopen, getattr(config, "TULSAGAYS_PAGE_ACCESS_TOKEN", "")
    config.TULSAGAYS_PAGE_ACCESS_TOKEN = "test-token"
    try:
        body = json.dumps({"business_discovery": {"media": {"data": [
            {"caption": "TONIGHT emo night", "timestamp": "2026-11-09T01:31:00+0000",
             "permalink": "https://www.instagram.com/p/DfY1YZPx7w-/"}]}}}).encode()
        urllib.request.urlopen = lambda *a, **k: io.BytesIO(body)
        sc = IOS(org)
        got = sc._fetch_via_graph()
        check("graph post made Sunday evening is anchored to Sunday",
              bool(got) and got[0]["posted_on"] == "2026-11-08", str(got[:1]))
        check("graph tier records which handle answered",
              sc.answered_by == ("graph", "dvltulsa"), str(sc.answered_by))

        def _dead_token(*a, **k):
            raise urllib.error.HTTPError(
                "https://graph.facebook.com", 400, "Bad Request", {},
                io.BytesIO(b'{"error":{"message":"Error validating access token: '
                           b'Session has expired","code":190}}'))
        urllib.request.urlopen = _dead_token
        sc = IOS(org)
        check("a dead token yields no posts", sc._fetch_via_graph() == [])
        check("the dead token is recorded with Meta's code, not swallowed at DEBUG",
              any("code 190" in e for e in sc.tier_errors.get("graph", [])),
              str(sc.tier_errors))
    finally:
        urllib.request.urlopen = real_open
        config.TULSAGAYS_PAGE_ACCESS_TOKEN = real_tok

    # ---- 4. logged-out read: one page load, dates from the codes ------------
    grid = {"x": {iw.LOGGED_OUT_CONN: {"edges": [
        {"node": {"code": "DdCLZsqFM8J", "caption": {"text": "karaoke @8"}}},   # no taken_at
        {"node": {"code": "", "caption": {"text": "alt only"},
                  "accessibility_caption": "Photo by Ybr Tulsa on October 24, 2026."}},
        {"node": {"code": "", "caption": {"text": "no date anywhere"}}},
    ]}}}

    class _Page:
        def __init__(self):
            self.loads = 0

        def goto(self, *a, **k):
            self.loads += 1

        def wait_for_timeout(self, *a):
            pass

        def evaluate(self, js):
            return [json.dumps(grid)]
    pg = _Page()
    real_sleep = _time.sleep
    _time.sleep = lambda *a: None
    try:
        items, err = iw._loggedout_posts(pg, "tulsaybr")
    finally:
        _time.sleep = real_sleep
    check("logged-out read is ONE page load (no per-post loads)", pg.loads == 1, str(pg.loads))
    check("logged-out read reports no error", err == "", err)
    dates = [i["posted_on"] for i in items]
    check("a post with no taken_at is dated from its shortcode",
          "2026-09-08" in dates, str(dates))
    check("a post with no code still uses its alt-text date",
          "2026-10-24" in dates, str(dates))
    check("a post with no readable date is dropped, never guessed",
          len(items) == 2, str(dates))

    # ---- 5. scrape(): the per-handle trail adds up --------------------------
    week = (_dt(2026, 9, 7), _dt(2026, 9, 13, 23, 59, 59))
    real_wr = IOS._week_range
    IOS._week_range = staticmethod(lambda: week)
    try:
        sc = IOS({"username": "tulsaeagle", "source_name": "tulsa_eagle_ig",
                  "default_venue": "Tulsa Eagle, 1338 E 3rd St"})

        def _graph():
            sc.answered_by = ("graph", "tulsaeagle")
            return [dict(p) for p in eagle]
        sc._fetch_via_graph = _graph
        sc._extract_with_llm = lambda posts: None        # offline: regex tier
        out = sc.scrape()
        h = sc.health
    finally:
        IOS._week_range = real_wr
    check("trail names the tier and handle", h.get("tier") == "graph"
          and h.get("handle") == "tulsaeagle", str(h.get("tier")))
    check("trail counts posts and newest post", h.get("posts") == 14
          and h.get("newest_post") == "2026-09-08", f"{h.get('posts')} {h.get('newest_post')}")
    check("trail names the extractor", h.get("extractor") == "regex", h.get("extractor"))
    parts = (h.get("dropped_announce_window", 0) + h.get("dropped_unsupported_date", 0)
             + h.get("dropped_out_of_week", 0) + h.get("in_week", 0))
    check("every candidate is accounted for (drops + in-week = candidates)",
          parts == h.get("candidates") and h.get("candidates", 0) > 0,
          f"{parts} vs {h.get('candidates')}")
    check("in_week matches what scrape() returned", h.get("in_week") == len(out) > 0,
          f"{h.get('in_week')} vs {len(out)}")

    # ---- 6. module scrape() writes it, tier errors included -----------------
    tmp = tempfile.mkdtemp()
    hp = os.path.join(tmp, "ig_scrape_health.json")
    saved = (io_mod.ORGS, io_mod.HEALTH_PATH, IOS._fetch_via_graph, IOS._fetch_via_web,
             IOS._fetch_public, IOS._fetch_via_session, IOS._extract_with_llm, _time.sleep)
    try:
        io_mod.ORGS = [{"username": "pflagtulsa", "source_name": "pflag_ig"},
                       {"username": "tulsaybr", "alt_usernames": ["ybrtulsa"],
                        "source_name": "ybr_ig"}]
        io_mod.HEALTH_PATH = hp
        _time.sleep = lambda *a: None

        def _g(self):
            if self.username == "pflagtulsa":
                self.answered_by = ("graph", "pflagtulsa")
                return [{"caption": "x", "url": "u", "posted_on": "2026-09-01"}]
            self._note("graph", "@tulsaybr: code 110: Invalid user id")
            return []

        def _w(self):
            self._note("web", "@tulsaybr: not visible to this login; logged out: login wall")
            return []
        IOS._fetch_via_graph, IOS._fetch_via_web = _g, _w
        IOS._fetch_public = lambda self: []
        IOS._fetch_via_session = lambda self: []
        IOS._extract_with_llm = lambda self, posts: None   # never a live LLM call in tests
        io_mod.scrape()
        with open(hp, encoding="utf-8") as f:
            rec = json.load(f)
    finally:
        (io_mod.ORGS, io_mod.HEALTH_PATH, IOS._fetch_via_graph, IOS._fetch_via_web,
         IOS._fetch_public, IOS._fetch_via_session, IOS._extract_with_llm, _time.sleep) = saved
    pv = rec.get("per_venue", {})
    check("health keeps the keys preflight + the outcome check read",
          all(k in rec for k in ("fetch_failed", "venues_with_posts", "venues_attempted"))
          and all("posts" in v and "events" in v for v in pv.values()))
    check("health names the answering tier per handle",
          pv.get("pflag_ig", {}).get("tier") == "graph", str(pv.get("pflag_ig")))
    ybr = pv.get("ybr_ig", {})
    check("a dark handle carries each tier's reason",
          "code 110" in json.dumps(ybr.get("tier_errors"))
          and "login wall" in json.dumps(ybr.get("tier_errors")), str(ybr)[:200])
    check("health lists the configured handles", ybr.get("configured") == ["tulsaybr", "ybrtulsa"])

    # ---- 7. runner half: filter + dedup survival per venue -------------------
    a = {"source": "dvl_ig", "name": "Emo Night", "url": "https://www.instagram.com/p/AAA/",
         "source_urls": ["https://www.instagram.com/p/AAA/"]}
    b = {"source": "dvl_ig", "name": "Dating Game", "url": "https://www.instagram.com/p/BBB/",
         "source_urls": ["https://www.instagram.com/p/BBB/"]}
    fb = {"source": "facebook_events", "name": "DVL Dating Game",
          "url": "https://facebook.com/events/1",
          "source_urls": ["https://facebook.com/events/1", "https://www.instagram.com/p/BBB/"]}
    web_twisted = {"source": "twisted_arts", "name": "Kimya Dawson",
                   "url": "https://twistedfest.org/kimya-dawson/"}
    with open(hp, "w", encoding="utf-8") as f:
        json.dump({"per_venue": {"dvl_ig": {"posts": 12, "events": 2},
                                 "twisted_arts": {"posts": 0, "events": 0}}}, f)
    trail = io_mod.record_pipeline_survival([a, b, fb, web_twisted], [a, b, fb, web_twisted],
                                            [a, fb, web_twisted], path=hp)
    d = trail.get("dvl_ig", {})
    check("dedup survival counts the venue's own rows",
          d.get("after_quality_filter") == 2 and d.get("after_dedup") == 1, str(d))
    check("dedup survival names the source that absorbed the venue's night",
          d.get("merged_into") == ["facebook_events"], str(d.get("merged_into")))
    check("a website row sharing the source name is not counted as Instagram",
          "twisted_arts" not in trail, str(list(trail)))


def test_studio66_local_post_dates():
    """Studio 66 dated every post by UTC (Graph `timestamp[:10]`, instagrapi's UTC
    `taken_at`) or by the scrape machine's zone (`fromtimestamp`, Puerto Vallarta).
    A post made after 6pm CST / 7pm CDT carried the NEXT day, the anchor its
    "tonight" resolves to. Same defect and fix as instagram_orgs (2026-11-11).
    One Sunday 7:31pm CST post (2026-11-09 01:31 UTC) is fed through each of the
    three tiers that build posted_on; all must say Sunday. No live network call."""
    print("Studio 66 post dates are Tulsa-local (2026-11-11):")
    import io
    import pathlib
    import urllib.request
    from datetime import datetime as _dt, timezone as _tz
    import requests
    from scraper.studio66 import Studio66Scraper, _local_date

    SUN_EVE_UTC = 1794187860                 # 2026-11-09T01:31:00Z = Sun 11/8 7:31pm CST
    caption = "TONIGHT bimbo summit afterparty"
    sc = Studio66Scraper()

    # Graph API tier: token from .env, posts from business_discovery.
    real_read, real_open = pathlib.Path.read_text, urllib.request.urlopen

    def _read(self, *a, **k):
        if self.name == ".env":
            return "TULSAGAYS_PAGE_ACCESS_TOKEN=test-token\n"
        return real_read(self, *a, **k)
    body = json.dumps({"business_discovery": {"media": {"data": [
        {"caption": caption, "timestamp": "2026-11-09T01:31:00+0000",
         "permalink": "https://www.instagram.com/p/DfY1YZPx7w-/"}]}}}).encode()
    try:
        pathlib.Path.read_text = _read
        urllib.request.urlopen = lambda *a, **k: io.BytesIO(body)
        g = sc._fetch_via_graph_api()
    finally:
        pathlib.Path.read_text, urllib.request.urlopen = real_read, real_open
    check("graph tier dates a Sunday-evening post Sunday",
          bool(g) and g[0]["posted_on"] == "2026-11-08", str(g[:1]))

    # Public web-profile tier: taken_at_timestamp is UTC epoch seconds.
    class _Resp:
        status_code = 200

        def json(self):
            return {"data": {"user": {"edge_owner_to_timeline_media": {"edges": [
                {"node": {"shortcode": "DfY1YZPx7w-", "taken_at_timestamp": SUN_EVE_UTC,
                          "edge_media_to_caption": {"edges": [{"node": {"text": caption}}]}}}]}}}}
    real_get = requests.get
    try:
        requests.get = lambda *a, **k: _Resp()
        p = sc._fetch_public()
    finally:
        requests.get = real_get
    check("public tier dates it Sunday, not by the scrape machine's zone",
          bool(p) and p[0]["posted_on"] == "2026-11-08", str(p[:1]))

    # instagrapi tier: taken_at is an aware UTC datetime (naive is read as UTC).
    class _Media:
        caption_text, code = caption, "DfY1YZPx7w-"

        def __init__(self, aware):
            t = _dt.fromtimestamp(SUN_EVE_UTC, _tz.utc)
            self.taken_at = t if aware else t.replace(tzinfo=None)

    class _Client:
        def user_id_from_username(self, u):
            return "1"

        def user_medias(self, uid, amount=12):
            return [_Media(True), _Media(False)]
    real_client = Studio66Scraper._client
    try:
        Studio66Scraper._client = lambda self: _Client()
        s = sc._fetch_via_session()
    finally:
        Studio66Scraper._client = real_client
    check("instagrapi tier dates it Sunday (aware and naive UTC)",
          [x["posted_on"] for x in s] == ["2026-11-08", "2026-11-08"],
          str([x["posted_on"] for x in s]))
    check("a midday post keeps its own day",
          _local_date(int(_dt(2026, 11, 8, 18, 0, tzinfo=_tz.utc).timestamp())) == "2026-11-08")


def test_anonymity_allowlist():
    """The account is anonymous, so preflight warns on any standalone 'ryan' /
    'william' / 'hunt'. Real Tulsa venues carry those words in their own names
    ('The Hunt Club', 224 N Main St), which fired a false warning EVERY week and
    buried the warnings that matter -- W33's real blocker was a Saturday
    duplicate while the alert text led with the Hunt Club flag.

    IDENTITY_SOFT_ALLOWLIST masks those venue strings for the SOFT scan only.
    The point of this lock: masking must NEVER reach the hard checks. A genuine
    operator leak has to keep blocking even when it sits inside an allowlisted
    string. Never weaken these assertions.
    """
    print("anonymity allowlist (soft-only masking):")
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from preflight_post import _check_anonymity
    except Exception as e:
        check("preflight_post importable", False, str(e))
        return

    def scan(text):
        errs, warns = [], []
        _check_anonymity(text, "t", errs, warns)
        return errs, warns

    # Real venue names: fully clean, no noise.
    for txt in ("Taco Tuesday at The Hunt Club, 224 N Main St",
                "Open Mic Comedy Night at The Hunt Club runs 8 to 10",
                "A scavenger hunt through the Arts District"):
        e, w = scan(txt)
        check(f"clean: {txt[:38]}", not e and not w)

    # Hard leaks still BLOCK -- including inside an allowlisted venue string.
    for txt, why in (
        ("This account is run by Ryan Hunt", "operator full name"),
        ("Open mic at The Hunt Club, hosted by William Hunt", "full name beside allowlisted venue"),
        ("I run this account, dm me", "operator self-ID phrase"),
    ):
        e, _ = scan(txt)
        check(f"still blocks ({why})", len(e) > 0, f"got 0 errors for {txt!r}")

    # Un-allowlisted soft terms still warn (the guard is not globally disabled).
    for txt, term in (("The hunt for the best taco in Tulsa", "hunt"),
                      ("DJ Ryan spins at 10", "ryan"),
                      ("Hosted by William, your local drag mother", "william")):
        _, w = scan(txt)
        check(f"still warns on bare '{term}'", len(w) > 0)


def test_final_deck_review():
    print("final deck review selftest:")
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import final_deck_review as fdr
        check("final_deck_review selftest passes", fdr._selftest() == 0)
    except Exception as e:
        check("final_deck_review importable", False, str(e))


def test_w32_venue_relocation():
    """W32 shipped the WRONG ADDRESS for Homo Hotel Happy Hour on the carousel
    cover slide: title 'Homo Hotel Happy Hour at Courtyard Downtown' printed over
    '@ Dennis R. Neill Equality Center, 621 E 4th St' -- a different building a
    mile from the real one, for William's OWN event.

    Cause: deduplicate()'s venue backfill treated 'has a comma or a digit' as
    'is a better venue' and copied the loser's venue onto the winner without ever
    checking the two strings named the same building. An address ENRICHMENT
    silently became an address RELOCATION."""
    print("W32 venue-relocation locks:")
    try:
        from scraper.runner import (_same_venue_place, _venue_place_tokens,
                                    deduplicate)
        from scraper.venue_overrides import load_venue_varies, has_override_for
    except Exception as e:
        check("runner/venue helpers importable", False, str(e))
        return

    # --- the comparator ---
    check("Courtyard vs Equality Center = DIFFERENT places",
          not _same_venue_place("Courtyard Tulsa Downtown",
                                "Dennis R. Neill Equality Center, 621 E 4th St"))
    check("same venue + street detail = SAME place",
          _same_venue_place("Courtyard Tulsa Downtown",
                            "Courtyard Downtown, 415 S Boston Ave"))
    check("Elote enrichment still reads as same place",
          _same_venue_place("Elote Cafe & Catering",
                            "Elote Cafe & Catering, 514 S Boston Ave"))
    check("venues that are only generic words never match",
          not _same_venue_place("The Bar", "The Hotel"))
    check("'downtown'/'tulsa' alone don't prove a shared venue",
          not _same_venue_place("Tulsa Downtown", "Downtown Tulsa Center"))

    # --- THE PATH THAT ACTUALLY SHIPPED IT: main._dedup_day's __hhhh__ bucket ---
    # All HHHH variants on a date collapse into one bucket, then fields were taken
    # "best of" independently: the title from whichever record said " at ", the
    # venue from whichever address string was longest, the copy from whichever was
    # longest. Three records, one slide, no consistency check between them.
    try:
        from main import _dedup_day as _dd
    except Exception as e:
        check("main._dedup_day importable (hoisted for testing)", False, str(e))
        _dd = None

    w32_records = [
        {"name": "Homo Hotel Happy Hour", "date": "2026-08-07", "venue": "",
         "time": "6:00 PM - 8:00 PM", "priority": 1, "source": "homo_hotel",
         "description": "First Friday means the Homo Hotel throws its doors wide open."},
        {"name": "Homo Hotel Happy Hour (4H)", "date": "2026-08-07",
         "venue": "Dennis R. Neill Equality Center, 621 E 4th St", "time": "6:00 PM",
         "priority": 1, "source": "okeq",
         "description": "Leave the phone in your pocket, baby."},
        {"name": "Homo Hotel Happy Hour at Courtyard Downtown", "date": "2026-08-07",
         "venue": "Courtyard Tulsa Downtown", "time": "11:00 PM", "priority": 2,
         "source": "meetup", "description": "Dress up a little, honey."},
        {"name": "HHHH First Friday: PFLAG Tulsa Fundraiser", "date": "2026-08-07",
         "venue": "Courtyard Downtown, 415 S Boston Ave", "time": "6:00 PM - 8:00 PM",
         "priority": 3, "source": "manual",
         "description": "Homo Hotel Happy Hour takes over the Courtyard Downtown, and "
                        "this month every dollar raised goes to PFLAG Tulsa."},
    ]
    if _dd:
        got = _dd([dict(r) for r in w32_records])
        check("the four HHHH records still collapse to one", len(got) == 1,
              f"got {len(got)}")
        if got:
            v = (got[0].get("venue") or "")
            n = (got[0].get("name") or "")
            check("merged HHHH is NOT at the Equality Center",
                  "Dennis" not in v and "621 E 4th" not in v, f"venue={v!r}")
            check("merged HHHH slide does not contradict itself",
                  ("courtyard" in n.lower()) <= ("ourtyard" in v.lower()),
                  f"name={n!r} venue={v!r}")
    # A blank venue must still be filled, and same-place detail still enriches.
    blank = deduplicate([
        {"name": "Drag Brunch", "date": "2026-08-08", "venue": "",
         "priority": 1, "source": "a"},
        {"name": "Drag Brunch", "date": "2026-08-08",
         "venue": "Elote Cafe & Catering, 514 S Boston Ave", "priority": 2, "source": "b"},
    ])
    check("a BLANK venue is still backfilled",
          blank and "Elote" in (blank[0].get("venue") or ""))
    enrich = deduplicate([
        {"name": "Drag Brunch", "date": "2026-08-08", "venue": "Elote Cafe & Catering",
         "priority": 1, "source": "a"},
        {"name": "Drag Brunch", "date": "2026-08-08",
         "venue": "Elote Cafe & Catering, 514 S Boston Ave", "priority": 2, "source": "b"},
    ])
    check("same-place street detail is still adopted",
          enrich and "514 S Boston" in (enrich[0].get("venue") or ""))

    # --- HHHH is now a registered rotating venue with a confirmed August venue ---
    check("'homo hotel' registered in venue_varies",
          "homo hotel" in load_venue_varies())
    check("HHHH has a CONFIRMED venue for August 2026",
          has_override_for("Homo Hotel Happy Hour", "2026-08-07"))
    # 2099, not a near month: 2026-12 was "the future" when this was written, and
    # 4cc066ca (2026-11-30) correctly added a real December HHHH override, which
    # turned this check red with no defect anywhere.
    check("HHHH with no override for a future month would BLOCK",
          not has_override_for("Homo Hotel Happy Hour", "2099-12-04"))


def test_w48_confirmed_row_wins_dedup():
    """W48 (2026-11-23): Elote's Céline Dion dinner-and-drag show was in the week's
    events twice. 'Céline Dion Dinner & Drag' (manual, an Instagram flyer no machine
    can read) came first; 'Dinner & Drag: Nov. 27th - CÉLINE Dion!' (Elote's own
    page) was CONFIRMED by verify_week_truth. main._dedup_day kept the first one, so
    the deck row could not be confirmed by (name, date) and the confirmed-first
    Event of the Week picker fell back to 'Friendsgiving with NASA'. The merge also
    replaced Elote's 'drag performances' text with the manual row's longer blurb,
    which took away the only drag keyword the hero tiers could see.

    The rows below are the real W48 records, trimmed (data/ is not in git)."""
    print("W48 confirmed-row dedup locks:")
    import unittest.mock as _mock
    from datetime import date as _date
    try:
        from main import _dedup_day as _dd
        from tools.truth_status import TruthStatus
    except Exception as e:
        check("W48: main._dedup_day + TruthStatus importable", False, str(e))
        return

    manual = {"name": "Céline Dion Dinner & Drag", "date": "2026-11-27", "time": "6:30 PM",
              "venue": "Elote Cafe, 514 S Boston Ave", "priority": 2, "source": "manual",
              "url": "https://www.instagram.com/p/Df2mzKrpQwt/", "lgbtq_relevant": True,
              "description": "Céline Dion Dinner & Drag is the rare plan that costs no energy: "
                             "come as you are, stay an hour, and leave whenever you want. "
                             "That's the whole deal. Catch it at Elote Cafe on 2026-11-27, 6:30 PM."}
    elote = {"name": "Dinner & Drag: Nov. 27th - CÉLINE Dion!", "date": "2026-11-27",
             "time": "6:30 PM", "venue": "Elote Cafe & Catering", "priority": 2,
             "source": "community_groups", "lgbtq_relevant": True,
             "url": "https://www.elotetulsa.com/events/drag-sing-a-long-gaga-vs-madonna-8hy4r-g52j2-x4mhs-weygn",
             "description": "Enjoy dinner, Celine Dion sing-alongs, drag performances, "
                            "cocktails, sequins, and dramatic air-drumming"}
    nasa = {"name": "Friendsgiving with NASA", "date": "2026-11-23", "time": "5:30 PM - 7:30 PM",
            "venue": "Metro Fireplace Lounge", "priority": 2, "source": "tcc_pride",
            "lgbtq_relevant": True, "url": "https://www.instagram.com/p/Df2cHxcAFWb/",
            "description": "TCC Pride is the LGBTQ+ student organization at Tulsa Community College.",
            "human_verified": {"evidence_url": "https://www.instagram.com/p/Df2cHxcAFWb/",
                               "action": "verified"}}
    # truth_report.json "confirmed" for W48 held Elote's row, not the manual one.
    ts = TruthStatus("2026-W48", confirmed_keys={(elote["name"], elote["date"])},
                     rows_by_key={}, report_present=True, report_has_confirmed=True, ledger=None)

    got = _dd([dict(manual), dict(elote)], confirmed=ts.featurable)
    row = got[0] if got else {}
    check("W48: the two Céline rows still collapse to one", len(got) == 1, f"got {len(got)}")
    check("W48: kept row is Elote's source-confirmed record",
          row.get("name") == elote["name"] and row.get("url") == elote["url"]
          and row.get("source") == "community_groups", f"kept {row.get('name')!r}")
    check("W48: kept row is featurable by (name, date)", ts.featurable(row))
    check("W48: confirmed row keeps its own description (drag keyword survives)",
          "drag performances" in (row.get("description") or ""), (row.get("description") or "")[:80])
    check("W48: same-place street address still enriches the confirmed row",
          "514 S Boston" in (row.get("venue") or ""), f"venue={row.get('venue')!r}")
    rev = _dd([dict(elote), dict(manual)], confirmed=ts.featurable)
    check("W48: arrival order no longer decides (confirmed-first gives the same row)",
          len(rev) == 1 and rev[0].get("name") == elote["name"]
          and rev[0].get("description") == row.get("description"))
    # The " at <venue>" title rule would rename the kept row (and so drop its
    # (name, date) confirmation); it still fires when nothing is confirmed.
    at_dup = dict(manual, name="Dinner & Drag Nov. 27th - Céline Dion at Elote Cafe")
    ren = _dd([dict(elote), dict(at_dup)], confirmed=ts.featurable)
    ren_plain = _dd([dict(elote), dict(at_dup)])
    check("W48: a confirmed row is never renamed to an unconfirmed ' at ' title",
          len(ren) == 1 and ren[0].get("name") == elote["name"]
          and len(ren_plain) == 1 and ren_plain[0].get("name") == at_dup["name"],
          f"confirmed={[r.get('name') for r in ren]} plain={[r.get('name') for r in ren_plain]}")
    old = _dd([dict(manual), dict(elote)])
    check("W48: without a truth callable the merge is unchanged",
          len(old) == 1 and old[0].get("name") == manual["name"])

    # The pick itself, hermetic: no manual pins (week_key=None), no partners,
    # no on-disk history (fresh=False), and a fixed 'today' inside W48.
    _saved_today = es._TODAY_OVERRIDE
    es._TODAY_OVERRIDE = _date(2026, 11, 23)
    try:
        with _mock.patch.object(es, "_load_partner_matchers", lambda: []):
            before = es.select_eotw_list([dict(r) for r in old] + [dict(nasa)], week_key=None,
                                         confirmed=ts.featurable, fresh=False)
            after = es.select_eotw_list([dict(r) for r in got] + [dict(nasa)], week_key=None,
                                        confirmed=ts.featurable, fresh=False)
    finally:
        es._TODAY_OVERRIDE = _saved_today
    check("W48: old merge reproduces the Friendsgiving fallback",
          [p.get("name") for p in before] == [nasa["name"]], str([p.get("name") for p in before]))
    check("W48: Event of the Week on the deduped rows is the Céline show",
          [p.get("name") for p in after] == [elote["name"]], str([p.get("name") for p in after]))


def test_event_schema_end_dates():
    """Regression lock, 2026-11-03 (ledger slug tulsagays-schema-gaps).

    The 2026-10-27 AI-search audit: 0 of 191 homepage Event items carried endDate.
    The rules (tools/schema_fields.py): endDate ONLY when the record carries an end
    time (explicit end_time, or a range in `time`); a lone start, "Evening", or an
    unparseable end gives NO endDate; performer ONLY from a performer field. Also
    locks the UTC offset: the generator hard-coded -05:00 (CDT) on every event, so
    every November-March startDate was one hour off (Tulsa is -06:00 in CST).
    """
    print("event schema endDate / performer / offset:")
    from tools.schema_fields import (iso_start, iso_end, parse_times,
                                     add_optional_event_fields, event_performers)

    def obj_for(ev):
        return add_optional_event_fields({"@type": "Event", "name": ev.get("name", "x")}, ev)

    # -- endDate appears only when an end time exists --------------------------
    o = obj_for({"date": "2026-11-08", "time": "7:00 PM - 9:00 PM"})
    check("range in `time` -> endDate (CST offset in November)",
          o.get("endDate") == "2026-11-08T21:00:00-06:00", o.get("endDate"))
    o = obj_for({"date": "2026-07-04", "time": "6:00 PM", "end_time": "8:00 PM"})
    check("explicit end_time -> endDate (CDT offset in July)",
          o.get("endDate") == "2026-07-04T20:00:00-05:00", o.get("endDate"))
    for label, ev in [("lone start time", {"date": "2026-11-08", "time": "7:00 PM"}),
                      ("'Evening'", {"date": "2026-11-08", "time": "Evening"}),
                      ("'Afternoon - late'", {"date": "2026-11-08", "time": "Afternoon - late"}),
                      ("no time at all", {"date": "2026-11-08", "time": ""}),
                      ("end_time but NO start time", {"date": "2026-11-08", "time": "", "end_time": "9:00 PM"}),
                      ("two times that are not a range", {"date": "2026-11-08", "time": "Doors 7:00 PM, Show 8:00 PM"}),
                      ("unparseable end_time", {"date": "2026-11-08", "time": "7:00 PM", "end_time": "late"})]:
        check(f"no endDate key when {label}", "endDate" not in obj_for(ev), obj_for(ev).get("endDate"))
    check("no start time -> startDate stays date-only",
          iso_start("2026-11-08", "Evening") == "2026-11-08")
    # -- overnight and bad data ------------------------------------------------
    check("10 PM - 2 AM ends the NEXT day",
          iso_end("2026-11-07", "10:00 PM - 2:00 AM") == "2026-11-08T02:00:00-06:00")
    check("end 23h after start (typo '7 PM - 6 PM') is omitted, not guessed",
          iso_end("2026-11-07", "7:00 PM - 6:00 PM") is None)
    check("explicit end_date earlier than start is omitted",
          iso_end("2026-07-04", "7:00 PM", "9:00 PM", "2026-07-03") is None)
    check("explicit end_date on a later day is honoured",
          iso_end("2026-07-04", "7:00 PM", "1:00 AM", "2026-07-05") == "2026-07-05T01:00:00-05:00")
    check("shared-meridiem range '7-9 PM' reads start 7 PM (was read as 9 PM)",
          parse_times("7-9 PM") == ((19, 0), (21, 0)))
    check("'9 Amazing' is not 9 AM", parse_times("9 Amazing") == (None, None))
    # -- offset follows DST on the event's own date ----------------------------
    check("offset: Mar 7 2026 is CST, Mar 8 (DST starts) is CDT",
          iso_start("2026-03-07", "1:00 PM").endswith("-06:00")
          and iso_start("2026-03-08", "1:00 PM").endswith("-05:00"))
    check("offset: Oct 31 2026 is CDT, Nov 2 (after DST ends Nov 1) is CST",
          iso_start("2026-10-31", "7:00 PM").endswith("-05:00")
          and iso_start("2026-11-02", "7:00 PM").endswith("-06:00"))
    # -- performer only from the record's own field ----------------------------
    check("no performer inferred from the event name",
          "performer" not in obj_for({"name": "DJ Oreo", "date": "2026-11-07", "time": "6:00 PM"}))
    check("performer string -> Person",
          event_performers({"performer": "Bedouine"}) == {"@type": "Person", "name": "Bedouine"})
    check("performers list keeps source type and drops duplicates",
          event_performers({"performers": [{"name": "A", "type": "MusicGroup"}, "B", "a"]})
          == [{"@type": "MusicGroup", "name": "A"}, {"@type": "Person", "name": "B"}])
    check("empty performer field -> none", event_performers({"performer": ""}) is None)

    # -- the generator actually uses it (text lock like the sponsor-slot test) --
    gw = open(os.path.join(ROOT, "tools", "gen_website_html.py"), encoding="utf-8").read()
    check("homepage Event builder calls add_optional_event_fields",
          "_add_event_opt(_obj, _ev)" in gw)
    check("generator no longer hard-codes a -05:00 startDate offset",
          'T{h:02d}:{int(m.group(2) or 0):02d}:00-05:00' not in gw)

    # -- scraper keeps the source's own endDate / performer --------------------
    from bs4 import BeautifulSoup
    from scraper.base import BaseScraper
    html = ('<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "Event", "name": "Showcase Night",
        "startDate": "2026-11-07T19:00:00-06:00", "endDate": "2026-11-07T21:30:00-06:00",
        "performer": [{"@type": "MusicGroup", "name": "The Teague Brothers"}],
        "location": {"@type": "Place", "name": "Cain's Ballroom"}}) + '</script>'
        '<script type="application/ld+json">' + json.dumps({
        "@type": "Event", "name": "No End Listed", "startDate": "2026-11-07T20:00:00-06:00",
        "location": {"@type": "Place", "name": "Mercury Lounge"}}) + '</script>'
        '<script type="application/ld+json">' + json.dumps({
        "@type": "Event", "name": "Garbage End", "startDate": "2026-11-07T20:00:00-06:00",
        "endDate": "not a date", "location": {"@type": "Place", "name": "Mercury Lounge"}}) + '</script>')
    evs = {e["name"]: e for e in BaseScraper()._extract_json_ld_from_soup(BeautifulSoup(html, "html.parser"))}
    check("scraper: all three JSON-LD events still extracted", len(evs) == 3, list(evs))
    check("scraper: source endDate kept as end_time",
          evs["Showcase Night"].get("end_time") == "9:30 PM", evs["Showcase Night"].get("end_time"))
    check("scraper: same-day end carries no end_date", "end_date" not in evs["Showcase Night"])
    check("scraper: source performer kept",
          evs["Showcase Night"].get("performer") == [{"@type": "MusicGroup", "name": "The Teague Brothers"}])
    check("scraper: no endDate in source -> no end_time key", "end_time" not in evs["No End Listed"])
    check("scraper: unparseable endDate -> no end_time and no crash", "end_time" not in evs["Garbage End"])
    # end to end: the scraped record produces startDate + endDate through the same
    # builder, after the runner's own time normaliser (step 5e turns "19:00" into
    # "7:00 PM") exactly as it does before the website is generated.
    from scraper.runner import _normalize_time_str
    rec = {**evs["Showcase Night"]}
    rec["time"] = _normalize_time_str(rec["time"])
    built = obj_for(rec)
    check("scraped record -> endDate 2026-11-07T21:30 CST",
          built.get("endDate") == "2026-11-07T21:30:00-06:00", built.get("endDate"))
    check("scraped record -> performer reaches the Event object",
          built.get("performer") == {"@type": "MusicGroup", "name": "The Teague Brothers"},
          built.get("performer"))


def test_directory_schema_contacts():
    """Regression lock, 2026-11-03 (ledger slug tulsagays-schema-gaps).

    The 2026-10-27 audit: 0 telephone / 0 openingHours on every directory entry,
    because docs/directory.html is hand-edited and had no source for them.
    data/directory_contacts.json is that source (every value carries a `source`),
    tools/directory_schema.py merges it. Locks: the page and the source stay in sync,
    values are never invented or overwritten, Organization never gets openingHours.
    """
    print("directory JSON-LD telephone / openingHours:")
    import re
    from tools.directory_schema import (apply_contacts, load_contacts, validate_contact,
                                        DIRECTORY_HTML, _LD_RX)
    contacts = load_contacts()
    html = open(DIRECTORY_HTML, encoding="utf-8").read()
    new_html, rep = apply_contacts(html, contacts)
    check("directory.html already carries every sourced contact (run tools/directory_schema.py)",
          new_html == html and not rep["applied"], rep["applied"])
    check("every contacts key matches a directory entry (no stale keys)",
          not rep["unmatched"], rep["unmatched"])
    check("no conflict between page and source", not rep["conflicts"], rep["conflicts"])

    ld = next(json.loads(m.group(2)) for m in _LD_RX.finditer(html) if '"ItemList"' in m.group(2))
    items = [i["item"] for i in ld["itemListElement"]]
    by_name = {i["name"]: i for i in items}
    check("directory has telephone on at least the sourced entries",
          sum("telephone" in i for i in items) >= sum(1 for c in contacts.values() if c.get("telephone")))
    check("openingHours only on LocalBusiness",
          all(i["@type"] == "LocalBusiness" for i in items if "openingHours" in i))
    check("no null or empty values in any directory entry",
          not [i["name"] for i in items if any(v in (None, "") for v in i.values())])
    check("no entry is named with a bare phone number (Trans Lifeline regression)",
          not [i["name"] for i in items if re.fullmatch(r"[\d\s()+.-]+", i["name"])],
          [i["name"] for i in items])
    check("numberOfItems matches the ListItems", ld.get("numberOfItems") == len(items),
          f"{ld.get('numberOfItems')} vs {len(items)}")
    check("no JSON-LD description cut mid-word at the 300-char cap",
          not [i["name"] for i in items if len(i.get("description", "")) == 300
               and not i["description"].rstrip().endswith((".", "!", "?"))],
          [i["name"] for i in items if len(i.get("description", "")) == 300])

    # -- the tool's own rules, on a synthetic page -----------------------------
    def page(item_type):
        data = {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "item": {"@type": item_type, "name": "Acme"}}]}
        return '<script type="application/ld+json">\n' + json.dumps(data, indent=2) + '\n</script>'
    src = {"Acme": {"telephone": "+1-918-555-0100", "openingHours": ["Mo-Fr 09:00-17:00"],
                    "hours_as_of": "2026-11", "source": "test"}}
    out, r = apply_contacts(page("LocalBusiness"), src)
    item = json.loads(_LD_RX.search(out).group(2))["itemListElement"][0]["item"]
    check("LocalBusiness gets telephone and openingHours",
          item.get("telephone") == "+1-918-555-0100" and item.get("openingHours") == "Mo-Fr 09:00-17:00")
    out2, r2 = apply_contacts(out, src)
    check("re-applying is a no-op (idempotent)", out2 == out and not r2["applied"])
    out3, r3 = apply_contacts(page("Organization"), src)
    item3 = json.loads(_LD_RX.search(out3).group(2))["itemListElement"][0]["item"]
    check("Organization gets telephone but never openingHours",
          item3.get("telephone") and "openingHours" not in item3 and len(r3["skipped"]) == 1)
    clash = json.loads(_LD_RX.search(out).group(2))
    clash["itemListElement"][0]["item"]["telephone"] = "+1-918-555-9999"
    _, r4 = apply_contacts('<script type="application/ld+json">' + json.dumps(clash) + '</script>', src)
    check("a different value already on the page is a CONFLICT, never overwritten",
          len(r4["conflicts"]) == 1)
    check("a contact with no `source` is rejected",
          bool(validate_contact("X", {"telephone": "+1-918-555-0100"})))
    check("a malformed phone is rejected",
          bool(validate_contact("X", {"telephone": "918-555-0100", "source": "t"})))
    check("hours without hours_as_of are rejected",
          bool(validate_contact("X", {"openingHours": ["Mo-Fr 09:00-17:00"], "source": "t"})))
    check("a non-schema hours string is rejected",
          bool(validate_contact("X", {"openingHours": ["Tue-Sat 5-9pm"], "hours_as_of": "t", "source": "t"})))
    check("every real contact entry validates",
          not [p for n, c in contacts.items() for p in validate_contact(n, c)])


def main():
    print("=== TulsaGays pipeline regression suite ===")
    test_classifier()
    test_config_contract()
    test_manifest_invariants()
    test_sponsor_slot_safe()
    test_venue_artifact()
    test_classifier_golden()
    test_classifier_fuzz()
    test_quality_trend()
    test_featured_selection_golden()
    test_youth_screen()
    test_gpra_source_registered()
    test_graphic_gate()
    test_ybr_highlighting()
    test_w28_saturday_dedup_and_cancelled()
    test_w40_top_pick_quality()
    test_w46_gay_first_and_welcoming()
    test_w32_venue_relocation()
    test_w48_confirmed_row_wins_dedup()
    test_ig_date_anchor_contract()
    test_tulsa_eagle_ig_extraction()
    test_ig_per_handle_trail()
    test_studio66_local_post_dates()
    test_anonymity_allowlist()
    test_final_deck_review()
    test_topic_page_events()
    test_event_schema_end_dates()
    test_directory_schema_contacts()
    # Defined below the __main__ guard until 2026-09-15, so main() never ran it.
    print("html entities in event names:")
    try:
        test_html_entities_never_ship_in_event_names()
        check("event names carry no HTML entities", True)
    except AssertionError as e:
        check("event names carry no HTML entities", False, str(e))
    print()
    if FAILS:
        print(f"[X] {len(FAILS)} FAILED: {', '.join(FAILS)}")
        sys.exit(1)
    print("[OK] all regression checks passed.")
    sys.exit(0)


def test_topic_page_events():
    """Regression lock, 2026-09-15: guide pages listed events that had already happened.

    /guides/gay-bars-in-tulsa.html, regenerated 09-15, said "Happening this week"
    over three 09-07 events: gen_topic_pages read docs/events-current.json (the
    8-item blog widget file) and never filtered by date. It also let a bare "bar"
    keyword pull generic happy hours onto the gay-bars guide, and a "boston ave"
    alias pull Club Majestic drag shows onto the churches guide.
    """
    print("guide page events:")
    from tools import gen_topic_pages as g
    orgs = [{"id": "eagle", "name": "Tulsa Eagle", "aliases": []},
            {"id": "buumc", "name": "Boston Avenue UMC", "aliases": ["boston ave"]},
            {"id": "dvl", "name": "DVL Club & Lounge", "aliases": ["302 south frankfort"]}]
    events = [
        {"name": "Old Bingo", "date": "2026-09-07", "venue": "Tulsa Eagle"},
        {"name": "Tea Party Tuesday", "date": "2026-09-15", "venue": "Tulsa Eagle"},
        {"name": "Happy Hour!", "date": "2026-09-16", "venue": "302 South Frankfort Avenue"},
        {"name": "Happy Hour at PRHYME Bar", "date": "2026-09-15", "venue": "PRHYME"},
        {"name": "Drag Night", "date": "2026-09-17", "venue": "Club Majestic, 124 N Boston Ave"},
        {"name": "Far Future Bingo", "date": "2026-09-30", "venue": "Tulsa Eagle"},
    ]
    topic = {"event_kw": ["bar", "happy hour"], "venue_only": True}
    names = [e["name"] for e in g._select_events(topic, events, orgs, today="2026-09-15")]
    check("past events are never listed", "Old Bingo" not in names, names)
    check("events past the 7-day window are not listed", "Far Future Bingo" not in names, names)
    check("events at the guide's own venues are listed", "Tea Party Tuesday" in names, names)
    check("address alias with a house number matches", "Happy Hour!" in names, names)
    check("venue_only guides ignore bare keyword hits", "Happy Hour at PRHYME Bar" not in names, names)
    check("a bare street alias never matches other venues", "Drag Night" not in names, names)
    check("rendered text carries no en or em dash",
          "–" not in g.esc("Vintage Barbie Museum – Pop Up Shop")
          and "—" not in g.esc("a—b"))


def test_html_entities_never_ship_in_event_names():
    """Regression lock, 2026-09-02: HTML entities leaked into event NAMES.

    Found by tulsagays-campus-sources-verify. "August OK So: LET&#8217;S GET IT
    ON" (Living Arts, via rendered_sites) and "&#8220;A Dozen Loops&#8221;"
    (Woody Guthrie Center, via extended_calendars) had shipped in stored event
    data for six consecutive weeks (W30-W35, 20 files). Two DIFFERENT scrapers
    produced it, which is why the fix is central (runner.clean_html_artifacts,
    step 5e, last transform before save) rather than per-scraper. Never move
    this cleanup back into individual scrapers -- there are ~250 sources and the
    next WordPress-backed one added would leak again.
    """
    from scraper.runner import clean_html_artifacts, _deentitize

    # The two real names that shipped.
    assert _deentitize("August OK So: LET&#8217;S GET IT ON") == \
        "August OK So: LET’S GET IT ON"
    assert _deentitize("The Beginnings of &#8220;A Dozen Loops&#8221;") == \
        "The Beginnings of “A Dozen Loops”"
    # Double-escaped survives (needs more than one unescape pass).
    assert _deentitize("Men&amp;#8217;s Soccer") == "Men’s Soccer"
    # Clean text is untouched (idempotent).
    assert _deentitize("Drag Brunch at Elote") == "Drag Brunch at Elote"

    # Descriptions get TAGS stripped too: some sources escape raw HTML into the
    # body, so a bare unescape would inject literal markup into slide copy.
    events = [{
        "name": "Pride Night &#8211; Fall Kickoff",
        "venue": "Metro Campus &amp; Student Union",
        "description": "&lt;p&gt;Join us &amp;amp; friends&lt;/p&gt;",
        "website_description": "&lt;strong&gt;Come as you are&lt;/strong&gt;",
    }]
    clean_html_artifacts(events)
    ev = events[0]
    assert ev["name"] == "Pride Night – Fall Kickoff"
    assert ev["venue"] == "Metro Campus & Student Union"
    assert "<" not in ev["description"]          # tags stripped, not decoded in
    assert ev["description"] == "Join us & friends"
    assert ev["website_description"] == "Come as you are"

    # Running twice changes nothing.
    snapshot = dict(ev)
    clean_html_artifacts(events)
    assert events[0] == snapshot


if __name__ == "__main__":
    main()
