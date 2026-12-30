"""
Tulsa Gays - Main Orchestrator
Coordinates scraping, content generation, image creation, posting, and blog updates.

Usage:
    py main.py scrape               # Run all scrapers
    py main.py verify [2026-W18]    # Run pre-slide verification (optional week arg)
    py main.py generate             # Generate content for this week
    py main.py post-weekday         # Post weekday events
    py main.py post-weekend         # Post weekend events
    py main.py update-blog          # Update the blog with current events
    py main.py discover             # Discover new event sources
    py main.py report               # Generate engagement report
    py main.py full-run             # Run the complete weekly pipeline
    py main.py test                 # Test run without posting
"""

import sys
import os
import re
import json
import time
import random
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config


def get_date_range(post_type):
    """Get the date range string for the current week's post type."""
    today = datetime.now()
    # Always use the current week's Monday (Monday=0 in weekday())
    monday = today - timedelta(days=today.weekday())

    if post_type == "weekday":
        start = monday
        end = monday + timedelta(days=3)  # Mon-Thu
    elif post_type == "all":
        start = monday
        end = monday + timedelta(days=6)  # Mon-Sun
    else:
        start = monday + timedelta(days=4)  # Friday
        end = monday + timedelta(days=6)  # Sunday

    return f"{start:%b} {start.day} - {end:%b} {end.day}"


def cmd_scrape():
    """Run all event scrapers."""
    print("=" * 50)
    print("SCRAPING EVENTS")
    print("=" * 50)

    # Pull emailed events (events@tulsagays.com) into manual_events BEFORE scraping,
    # so every scrape "looks in there" and surfaces good submissions (the owner
    # 2026-07-07). Best-effort: an intake hiccup must never abort the scrape.
    try:
        from tools import ingest_email_events
        _em = ingest_email_events.ingest()
        if _em.get("collected"):
            print(f"[email-intake] {_em['collected']} emailed submission(s): "
                  f"{len(_em['auto_published'])} auto-published, {len(_em['held'])} held for review")
        from tools import take_submissions
        print("[submissions] " + take_submissions.main(["--keep-only"])["what"])   # calendars people sent: this scrape reads them
    except Exception as _e:
        print(f"[email-intake] skipped ({type(_e).__name__}: {str(_e)[:80]})")

    from scraper.runner import main as run_scrapers
    events = run_scrapers()
    print(f"\nTotal events found: {len(events) if events else 0}")

    # SOURCE-OF-TRUTH PASS (2026-09-15). Re-read every row's source page and
    # adopt the source's date/time (or hide stale / out-of-week / foreign rows)
    # BEFORE anything renders or gets mirrored to docs/. W38 shipped Fringe Fest
    # a year late, every Meetup time 5h late and Facebook times 1h early because
    # nothing compared the output to the source. Writes truth_report.json, which
    # preflight_post.py requires. Non-fatal here: preflight is the hard gate.
    try:
        import subprocess, sys as _sys
        _repo = os.path.dirname(os.path.abspath(__file__))
        _tr = subprocess.run([_sys.executable, "tools/verify_week_truth.py", "--fix", "--quiet"],
                             cwd=_repo, timeout=1200, capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        print(_tr.stdout[-2000:])
        if _tr.returncode not in (0, 1):
            print(f"WARN: verify_week_truth exited {_tr.returncode}: {_tr.stderr[-500:]}")
    except Exception as _te:
        print(f"WARN: source-of-truth pass failed to run ({_te}); preflight will block")

    # On Mondays, mirror the snapshot + full events JSON into docs/ so the
    # GitHub Actions mid-week workflows (lastminute, spotlight) can read them.
    # data/ is gitignored, so anything that lives only there is invisible to
    # GHA runners. The git push at the bottom is best-effort: if the working
    # tree is dirty or the remote is unreachable, the scrape still succeeds.
    if datetime.now().weekday() == 0:
        try:
            week_key = config.current_week_key()
            repo_root = os.path.dirname(os.path.abspath(__file__))
            snap_filename = f"{week_key}_monday_snapshot.json"
            full_filename = f"{week_key}_all.json"
            snap_local = os.path.join(config.EVENTS_DIR, snap_filename)
            docs_snap_dir = os.path.join(repo_root, "docs", "snapshots")
            docs_data_dir = os.path.join(repo_root, "docs", "data", "events")
            os.makedirs(docs_snap_dir, exist_ok=True)
            os.makedirs(docs_data_dir, exist_ok=True)
            docs_snap_path = os.path.join(docs_snap_dir, snap_filename)
            docs_full_path = os.path.join(docs_data_dir, full_filename)
            live_path = os.path.join(config.EVENTS_DIR, full_filename)

            if os.path.exists(live_path):
                with open(live_path, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                live_events = payload.get("events", payload) if isinstance(payload, (dict, list)) else []
                snapshot = {
                    "captured_at": datetime.now().isoformat(timespec="seconds"),
                    "week": week_key,
                    "count": len(live_events),
                    "event_keys": sorted({
                        f"{e.get('date','')}|{(e.get('name','') or '').strip().lower()}|{(e.get('venue','') or '').strip().lower()}"
                        for e in live_events if isinstance(e, dict)
                    }),
                }
                for path in (snap_local, docs_snap_path):
                    with open(path, "w", encoding="utf-8") as f:
                        json.dump(snapshot, f, indent=2, ensure_ascii=False)
                with open(docs_full_path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False, indent=2)
                print(
                    f"Monday snapshot + events committed: "
                    f"{docs_snap_path} + {docs_full_path} ({snapshot['count']} events)"
                )

                try:
                    import subprocess

                    subprocess.run(
                        ["git", "add",
                         os.path.relpath(docs_snap_path, repo_root),
                         os.path.relpath(docs_full_path, repo_root)],
                        cwd=repo_root, check=True,
                    )
                    diff = subprocess.run(
                        ["git", "diff", "--cached", "--quiet"], cwd=repo_root
                    )
                    if diff.returncode != 0:
                        subprocess.run(
                            ["git", "commit", "-m",
                             f"events: Monday snapshot + full week JSON ({week_key})"],
                            cwd=repo_root, check=True,
                        )
                        subprocess.run(
                            ["git", "pull", "--rebase", "origin", "main"],
                            cwd=repo_root, check=False,
                        )
                        subprocess.run(
                            ["git", "push", "origin", "HEAD:main"],
                            cwd=repo_root, check=True,
                        )
                        print(f"events: pushed snapshot + {week_key}_all.json to main")
                except Exception as e:
                    print(f"WARN: git push of events data failed (non-fatal): {e}")
        except Exception as e:
            print(f"WARN: monday snapshot save failed: {e}")

    return events


def cmd_verify(week=None):
    """Run pre-generation verification checks on the week's events.

    Loads events from data/events/<week>_all.json and runs six checks:
      A - Same-venue/time/date duplicates
      B - HHHH venue validation (auto-fixes DoubleTree)
      C - Day-of-week description mismatches
      D - Garbage event filter
      E - Flamingo score sanity
      F - Never-feature event ordering

    Exits with code 1 if any FAIL check is found (WARN = auto-fixed = OK).
    """
    import sys as _sys
    from tools.verify_week import run_verification

    week_key = week or config.current_week_key()
    exit_code = run_verification(week_key)
    if exit_code != 0:
        print("\n[STOP] Verification failed. Fix the issues above before generating slides.")
        _sys.exit(exit_code)


# Hoisted to module level 2026-08-04 so the W32 venue-relocation regression
# test can call it directly. It uses no state from cmd_generate; it was nested
# only by history. The bug it now guards against (a field-by-field "best of"
# merge that took the title from one record and the venue from another) shipped
# a wrong address on a live carousel precisely because nothing tested this.
#
# `confirmed` (added 2026-11-23): an optional callable, row -> bool, that says
# whether a row is source-confirmed (cmd_generate passes TruthStatus.featurable).
# When a duplicate is confirmed and the record we were keeping is not, the
# confirmed record becomes the one we keep and the other is folded into it with
# the same enrich-never-relocate rules. The kept row is then the exact record
# the truth check read, so nothing is copied onto a row that was never checked.
#
# Live failure: W48's Elote show was in data/events twice, "Céline Dion Dinner &
# Drag" (manual, an Instagram flyer, unverifiable) and "Dinner & Drag: Nov. 27th -
# CÉLINE Dion!" (Elote's own page, CONFIRMED in truth_report.json). The manual row
# came first, so it won the merge, the deck carried a row truth_status could not
# confirm by (name, date), and the confirmed-first Event of the Week picker fell
# back to a weaker pick while the website (separate dedup) headlined the show.
def _plain(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower().replace("'", "").replace("\u2019", "")).strip()


def _pinned_names(week_key):
    """Names pinned as this week's cover events in data/manual_eotw.json."""
    try:
        with open(os.path.join(config.DATA_DIR, "manual_eotw.json"), encoding="utf-8") as f:
            pins = json.load(f).get(week_key) or []
        return [_plain(p.get("match")) for p in pins if isinstance(p, dict) and p.get("match")]
    except Exception:
        return []


def _different_address(a, b):
    """True when two differently named rows give two different street addresses."""
    st = [re.search(r'\b(\d{2,5})\s+[A-Za-z]', (e.get('venue') or '')) for e in (a, b)]
    name = [re.sub(r'\W+', ' ', (e.get('name') or '').lower()).strip() for e in (a, b)]
    return bool(st[0] and st[1]) and st[0].group(1) != st[1].group(1) and name[0] != name[1]


def _dedup_day(ev_list, confirmed=None):
    def _norm(s):
        return re.sub(r'\W+', ' ', (s or '').lower()).strip()

    def _has_address(venue):
        v = venue or ''
        return ',' in v or any(c.isdigit() for c in v)

    from difflib import SequenceMatcher as _SM

    def _fuzzy_same(a, b):
        """Two SAME-DATE names that point at one real event scraped twice.
        Tuned (2026-06-29) to catch 'DRAGNIFICENT! at Club Majestic' vs
        'DRAGNIFICENT! Drag Show' and 'First Friday Art Crawl (Downtown
        Tulsa)' vs '... in Tulsa Arts District', WITHOUT merging distinct
        events like 'DJ | Gus' vs 'DJ | Sir Juice' or two different markets."""
        na, nb = _norm(a), _norm(b)
        if not na or not nb:
            return False
        if na == nb:
            return True
        if (na in nb or nb in na) and min(len(na), len(nb)) >= 10:
            return True
        ta, tb = na.split(), nb.split()
        if ta and tb and ta[0] == tb[0] and len(ta[0]) >= 8:  # shared distinctive lead token
            return True
        if _SM(None, na, nb).ratio() >= 0.80:
            return True
        sa, sb = set(ta), set(tb)
        if sa and sb and len(sa & sb) / len(sa | sb) >= 0.55:
            return True
        return False

    seen = {}   # key -> index in result
    result = []
    for ev in ev_list:
        name_norm = _norm(ev.get('name', ''))
        date = ev.get('date', '')
        venue_norm = _norm(ev.get('venue', ''))
        # Collapse all HHHH + co-hosted Pride Kickoff variants into one
        # bucket. On the combined First-Friday Pride Kickoff date (6/5), the
        # Tulsa Artist Fellowship First Fridays / Flagpole Go-Go events are
        # the SAME night and fold into the one combined event.
        _taf_first_friday = (
            date == '2026-06-05'
            and ('first friday' in name_norm or 'flagpole' in name_norm
                 or 'go go' in name_norm
                 or 'tulsa artist fellowship' in venue_norm
                 or 'flagship' in venue_norm)
        )
        if ('homo hotel' in name_norm or 'hhhh' in name_norm
                or 'pride kickoff' in name_norm or _taf_first_friday):
            key = ('__hhhh__', date)
        else:
            key = (name_norm[:40], date)

        idx = seen.get(key)
        # Same guard on the exact-key path: a suppressed record and a live one
        # are never the same event for merge purposes, even under an identical key.
        if idx is not None and bool(result[idx].get('never_feature')) != bool(ev.get('never_feature')):
            idx = None
        if idx is None:
            # Fuzzy fallback: a near-identical name on the SAME date is the
            # same real event scraped twice — OR same venue + date with
            # overlapping name words (W28: 'Elote Drag Brunch' vs 'Drag
            # Brunch : jul. 11th - stars, stripes & sequins', one brunch
            # under two titles that took two featured slots).
            try:
                from scraper.runner import _same_event_by_venue as _sev
            except Exception:
                _sev = lambda _a, _b: False
            for _j, _ex in enumerate(result):
                # A SUPPRESSED record must never merge with a live one
                # (added 2026-09-07). never_feature means "we decided not to
                # publish this", and a record we refuse to publish has no
                # business donating its fields to one we do.
                #
                # Live failure: W37 Wednesday shipped "HotMess Kickball Fall 2026
                # Free Open Play" at "Kanis Park Rd, Little Rock, AR". The real
                # Tulsa event (source hotmess_sports, McClure Park Softball
                # Field) was fuzzy-matched against "HotMess Sports Columbia: Free
                # Kickball Open Play" - a DIFFERENT city's chapter that
                # fb_event_truth had already suppressed as foreign - because the
                # two names share hotmess/free/kickball/open/play and clear the
                # 0.55 token-overlap bar. The merge then adopted the Little Rock
                # address as a venue "upgrade" and the slide would have sent
                # Tulsa readers to Arkansas.
                #
                # Suppression is a decision, so honour it here too: it must not
                # be quietly undone by a name-similarity heuristic.
                if bool(_ex.get('never_feature')) != bool(ev.get('never_feature')):
                    continue
                # A lookalike name at a different street address is a different
                # event (2026-12-28: "GAYmes Night" at Yellow Brick Road merged
                # into "Gaymer Night" at the Eagle, and Monday was left with two
                # events, which blocked the post). An identical name still merges.
                if _different_address(ev, _ex):
                    continue
                if _ex.get('date', '') == date and (
                        _fuzzy_same(ev.get('name', ''), _ex.get('name', ''))
                        or _sev(ev, _ex)):
                    idx = _j
                    break
        if idx is None:
            seen[key] = len(result)
            result.append(dict(ev))
        else:
            # Keep the SOURCE-CONFIRMED record (2026-11-23, see the note above
            # the def). Arrival order must not decide which of two duplicates
            # the deck shows when only one of them was checked against its source.
            _conf_kept = _conf_new = False
            if confirmed is not None:
                try:
                    _conf_kept = bool(confirmed(result[idx]))
                    _conf_new = bool(confirmed(ev))
                except Exception:
                    _conf_kept = _conf_new = False
            if _conf_new and not _conf_kept:
                _donor = result[idx]
                _winner = dict(ev)
                # Facts the old record held that must survive the swap: a venue
                # conflict it already recorded (preflight blocks on it), a time
                # the confirmed record lacks, and the LGBTQ flag.
                for _vc in (_donor.get('venue_conflict') or []):
                    _wc = _winner.setdefault('venue_conflict', [])
                    if _vc not in _wc:
                        _wc.append(_vc)
                if _donor.get('time') and not _winner.get('time'):
                    _winner['time'] = _donor['time']
                if _donor.get('lgbtq_relevant'):
                    _winner['lgbtq_relevant'] = True
                print(f"  [dedup] kept source-confirmed '{_winner.get('name', '?')}' over "
                      f"unconfirmed '{_donor.get('name', '?')}' ({date})")
                result[idx] = _winner
                # The old record is now the duplicate folded in below.
                ev = _donor
                _conf_kept, _conf_new = True, False
            existing = result[idx]
            # Prefer the more informative title (one that names a venue via
            # " at ") -- but ONLY when that title's venue agrees with the record
            # we're keeping. Adopting "... at Courtyard Downtown" onto a record
            # whose venue line says "Dennis R. Neill Equality Center" is how W32
            # shipped a slide that contradicted itself (2026-08-04).
            # Never rename a confirmed record to an unconfirmed duplicate's
            # title: the confirmation is keyed on (name, date), so the rename
            # would throw it away (2026-11-23).
            _en = existing.get('name', '') or ''
            _nn = ev.get('name', '') or ''
            if (' at ' in _nn.lower() and ' at ' not in _en.lower()
                    and not (_conf_kept and not _conf_new)):
                try:
                    from scraper.runner import _same_venue_place as _svp_n
                except Exception:
                    _svp_n = lambda _a, _b: True
                _claimed = _nn.lower().split(' at ', 1)[1]
                _cur_venue = existing.get('venue') or ev.get('venue') or ''
                if not _cur_venue or _svp_n(_claimed, _cur_venue):
                    existing['name'] = _nn
            # Keep the canonical "Pride Kickoff" name for the combined event.
            # (Read from ev, not name_norm: after a confirmed-record swap above,
            # ev is the folded-in duplicate, and its name is the one to test.)
            if 'pride kickoff' in _norm(ev.get('name', '')) and 'pride kickoff' not in _norm(existing.get('name', '')):
                existing['name'] = ev.get('name', existing.get('name'))
            new_venue = ev.get('venue') or ''
            old_venue = existing.get('venue') or ''
            # VENUE: enrich, NEVER relocate (fixed 2026-08-04).
            #
            # The old rule was "the venue string with a comma or a digit in it
            # wins, and failing that the LONGER one wins" -- pure formatting
            # heuristics, never a check that the two strings named the same
            # building. Combined with the field-by-field merge above (title from
            # whichever record says " at ", copy from whichever is longest), it
            # built a slide out of three different records: W32's cover shipped
            # "Homo Hotel Happy Hour at Courtyard Downtown" over "@ Dennis R.
            # Neill Equality Center, 621 E 4th St" -- a different building a mile
            # away, for the owner's own event.
            #
            # Now a venue is only adopted when it names the SAME place (adding
            # street detail) or when there is no venue yet. A genuinely different
            # place is refused and recorded, so preflight blocks instead of the
            # carousel picking one at random.
            try:
                from scraper.runner import _same_venue_place as _svp
            except Exception:
                _svp = lambda _a, _b: False
            try:
                from scraper.runner import _venue_place_tokens as _vpt
            except Exception:
                _vpt = lambda _v: set()
            if new_venue and not old_venue:
                existing['venue'] = new_venue
            elif new_venue and old_venue and not _vpt(old_venue) and _vpt(new_venue):
                # The kept venue is all generic/geographic words ("Tulsa, OK") --
                # it identifies no building, so a distinctive venue from the
                # duplicate is an upgrade, not a relocation.
                existing['venue'] = new_venue
            elif new_venue and old_venue and _svp(old_venue, new_venue):
                if _has_address(new_venue) and not _has_address(old_venue):
                    existing['venue'] = new_venue
                elif _has_address(new_venue) and len(new_venue) > len(old_venue):
                    existing['venue'] = new_venue
            elif new_venue and old_venue:
                # Two sources disagree on the building. Never let arrival order
                # decide -- that is a coin flip on an address readers will drive to.
                # If an operator has CONFIRMED this event's venue for this month
                # (data/venue_overrides.json, sourced from the organizer's own
                # listing), that value wins outright. Otherwise keep what we have and
                # record the disagreement so preflight HARD-BLOCKS rather than
                # shipping a guess.
                _confirmed = None
                try:
                    from scraper.venue_overrides import override_venue_for
                    _confirmed = override_venue_for(
                        existing.get('name', '') or ev.get('name', ''), date)
                except Exception:
                    _confirmed = None
                if _confirmed:
                    if existing.get('venue') != _confirmed:
                        print(f"  [dedup] venue conflict on '{existing.get('name','?')}' "
                              f"({date}) resolved by CONFIRMED override -> '{_confirmed}'")
                    existing['venue'] = _confirmed
                    existing['venue_override_applied'] = True
                else:
                    _c = existing.setdefault('venue_conflict', [])
                    if new_venue not in _c:
                        _c.append(new_venue)
                    print(f"  [dedup] VENUE CONFLICT on '{existing.get('name','?')}' "
                          f"({date}): kept '{old_venue}', refused '{new_venue}' "
                          f"(no confirmed override -- preflight will block)")
            # Take longest/best description (keep sassy copy) -- unless we are
            # keeping the source-confirmed record and the duplicate is not
            # confirmed: then the confirmed record's own text stays (2026-11-23).
            # W48: the manual row's longer blurb ("...the rare plan that costs no
            # energy...") replaced Elote's own "drag performances" description,
            # and with it went the only drag keyword the hero tiers could see.
            _keep_own_text = _conf_kept and not _conf_new and (existing.get('description') or '').strip()
            if (len(ev.get('description') or '') > len(existing.get('description') or '')
                    and not _keep_own_text):
                existing['description'] = ev['description']
            # Take URL if missing
            if ev.get('url') and not existing.get('url'):
                existing['url'] = ev['url']
    return result


def cmd_generate(post_type="weekday"):
    """Generate content (caption + images) for a post."""
    print("=" * 50)
    print(f"GENERATING {post_type.upper()} CONTENT")
    print("=" * 50)

    config.ensure_dirs()
    week_key = config.current_week_key()

    # Load events for this post type
    events_file = os.path.join(config.EVENTS_DIR, f"{week_key}_{post_type}.json")
    if not os.path.exists(events_file):
        print(f"No events file found at {events_file}")
        print("Run 'py main.py scrape' first.")
        return None

    with open(events_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Handle both formats: list of events or dict with 'events' key
    if isinstance(data, dict):
        events = data.get("events", [])
    else:
        events = data

    if not events:
        print("No events found for this period.")
        return None

    # Sanity rules (defense-in-depth): the scraper sanitizes before saving,
    # but late additions (Wednesday last-minute, manual injects) re-enter via
    # these files. Drop off-topic junk before it costs enrichment calls or
    # reaches a slide. Rules only — fast, deterministic, idempotent.
    try:
        from tools.sanity_check_events import rules_pass as _sanity_rules
        events, _dropped, _ = _sanity_rules(events)
        if _dropped:
            print(f"[sanity] dropped {len(_dropped)} off-topic/junk events before generation:")
            for _e, _r in _dropped:
                print(f"  - [{_r}] {(_e.get('name') or '')[:60]}")
    except Exception as _ex:
        print(f"[sanity] rules pass skipped: {_ex}")

    if not events:
        print("No events left after sanity rules.")
        return None

    # A lone "12:00 AM" is a calendar feed's all-day marker (W40: a weeks-long
    # McFarlin Library exhibit), not a start time. Blank it so it neither renders
    # on a slide nor sorts ahead of every timed event of the day.
    for _ev in events:
        if re.fullmatch(r"\s*12:00\s*a\.?m\.?\s*", _ev.get("time") or "", re.I):
            _ev["time"] = ""

    # the weekday carousel draws all seven days, so its cover and caption say Monday to Sunday
    date_range = get_date_range("all" if post_type == "weekday" else post_type)

    # Enrich events with exciting descriptions.
    # TULSAGAYS_SKIP_ENRICH=1 renders slides straight from the copy already in
    # {week}_all.json WITHOUT re-enriching — this is the Step 2.1 path: the agent
    # hand-writes the featured/EOTW blurbs in-voice, saves them, then re-renders
    # so the enricher (which force-rewrites OKEQ copy) can't clobber the rewrites.
    if os.environ.get("TULSAGAYS_SKIP_ENRICH", "").strip().lower() in ("1", "true", "yes"):
        print("\nTULSAGAYS_SKIP_ENRICH set — rendering from existing copy (no re-enrichment)")
    else:
        print("\nEnriching event descriptions...")
        try:
            from content.generator import enrich_event_descriptions
            events = enrich_event_descriptions(events)
            print(f"Enriched {len(events)} events with compelling descriptions")
            # Save enriched descriptions back to JSON so website and other tools use them
            with open(events_file, "w", encoding="utf-8") as _f:
                json.dump(events, _f, ensure_ascii=False, indent=2)
            print(f"Enriched descriptions saved to {events_file}")
        except Exception as e:
            print(f"Event enrichment skipped: {e}")

    # Generate caption
    print("\nGenerating caption...")
    # The caption names 3-5 events in the model's own words, chosen from the list
    # it is handed, and no gate checks them against their source. Replaying W44
    # with its 10/26 hand-checks stripped, the caption opened with two unconfirmed
    # rows and rewrote the stale "TAFF 2024" row as "TAFF 2026 lands at Twisted
    # Arts Tulsa tomorrow" (2026-10-27). Hand it only confirmed, featurable rows
    # (tools/truth_status.py) whenever the week has enough of them.
    _caption_events = events
    try:
        from tools.truth_status import load as _cap_truth_load
        _cap_ts = _cap_truth_load(week_key)
        _cap_pool = [e for e in events if not e.get("never_feature")
                     and not e.get("hide_from_site") and _cap_ts.featurable(e)]
        if len(_cap_pool) >= 8:
            _caption_events = _cap_pool
            print(f"  [truth] caption drawn from {len(_cap_pool)} confirmed rows (of {len(events)})")
    except Exception as _cte:
        print(f"  [truth] caption pool not narrowed ({_cte})")
    try:
        from content.generator import generate_post_caption
        # The cover's pinned events must be in the caption, and Instagram shows "**bold**" as asterisks
        # (2026-12-28: one build dropped the Sunday headliner and starred every event name).
        _pins = _pinned_names(week_key)
        _caption_events = sorted(_caption_events, key=lambda e: not any(p in _plain(e.get("name")) for p in _pins))
        for _try in range(3):
            result = generate_post_caption(_caption_events, post_type, date_range)
            caption = result["caption"].replace("**", "")
            _missing = [p for p in _pins if any(w not in _plain(caption) for w in p.split() if len(w) > 3)]
            if not _missing:
                break
            print(f"  [caption] left out the cover event {_missing}; attempt {_try + 1} of 3")
        category_events = result["category_events"]
        print(f"Caption generated ({len(caption)} chars)")
        # A day name that contradicts its own date HARD-blocks preflight; the date
        # comes from the record, so fix the day name (2026-10-27).
        try:
            from tools.preflight_post import correct_daynames as _fix_days
            caption, _dfix = _fix_days(caption, week_key)
            if _dfix:
                print(f"  [dayname] corrected {len(_dfix)} caption day name(s): {'; '.join(_dfix)}")
        except Exception as _dfe:
            print(f"  [dayname] caption day-name check skipped ({_dfe})")
    except Exception as e:
        print(f"Caption generation failed: {e}")
        print("Using fallback template...")
        caption = _fallback_caption(events, post_type, date_range)
        category_events = _categorize_events(events)

    # Build events_by_day — only events within THIS week's Mon-Sun date range
    # AND only events that pass eotw_selector._is_skip() (the single source of
    # truth for banned events: bowling leagues, support groups, health
    # clinics, AA, "open for business" hours announcements, etc.). Without
    # this filter, banned events showed up on slides as #2/#3 (W22: EBA:
    # Open for Business on Thursday).
    try:
        from eotw_selector import _is_skip as _eotw_is_skip
    except Exception as _e:
        print(f"WARNING: eotw_selector import failed ({_e}); slides will NOT "
              f"filter banned events. Review every slide before posting.")
        def _eotw_is_skip(_ev):
            return False

    days_of_week = ["Monday", "Tuesday", "Wednesday", "Thursday",
                    "Friday", "Saturday", "Sunday"]
    events_by_day = {day: [] for day in days_of_week}
    no_date_events = []
    _today = datetime.now().date()
    _week_monday = _today - timedelta(days=_today.weekday())
    _week_sunday = _week_monday + timedelta(days=6)
    _skipped_count = 0
    # LGBTQ-FIRST MODE: slides show 3 events per day, with LGBTQ events
    # prioritized at the top. Community events fill remaining slots when
    # the week is light on explicit LGBTQ programming. Only HARD-banned
    # events (AA privacy, generic weekly bar promos) are excluded — recurring
    # OKEQ community programming (TTRPG, support groups, clinics) shows
    # as filler at the bottom of day slides via the tier system.
    try:
        from eotw_selector import _is_hard_skip as _slide_skip
    except ImportError:
        _slide_skip = _eotw_is_skip
    for ev in events:
        if _slide_skip(ev):
            _skipped_count += 1
            continue
        date_str = ev.get("date", "")
        if date_str:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
                ev_date = dt.date()
                if not (_week_monday <= ev_date <= _week_sunday):
                    continue
                day_name = dt.strftime("%A")
                if day_name in events_by_day:
                    events_by_day[day_name].append(ev)
            except ValueError:
                no_date_events.append(ev)
        else:
            no_date_events.append(ev)
    print(f"[slides] Filtered out {_skipped_count} banned/recurring events "
          f"via eotw_selector._is_skip()")
    # Priority sort: LGBTQ non-bar non-recurring first, bars and non-LGBTQ last.
    # Within each tier, sort by actual time (AM/PM parsed correctly, untimed last).
    _BAR_VENUES = {"1338 e 3rd", "302 south frankfort", "302 s. frankfort",
                   "302 s frankfort", "124 n boston", "frequency lounge", "sutures bar"}
    _BAR_NAME_FRAGMENTS = {"touchtunes", "leather night", "shenanigans", "eagle bingo",
                           "derby watch party", "derby hat"}
    _LGBTQ_KEYWORDS = {
        "lgbtq", "queer", "gay", "lesbian", "trans", "drag", "pride",
        "bisexual", "nonbinary", "non-binary", "equality", "homo hotel",
        "hhhh", "two-spirit", "pflag", "okeq", "rainbow", "gender outreach",
        "lambda bowling", "lambda league",
    }
    # Known gay bars / LGBTQ venues — events here are LGBTQ even without keywords
    _LGBTQ_VENUES = {"dennis r. neill", "dennis r neill", "oklahomans for equality",
                     "positive space", "okeq",
                     "1338 e 3rd",        # Tulsa Eagle
                     "302 south frankfort", "302 s frankfort", "302 s. frankfort",  # DVL
                     "124 n boston",      # Club Majestic
                     }
    _LGBTQ_SOURCES = {"homo_hotel", "okeq", "community_groups"}
    _RECURRING_SOURCES = {"recurring"}
    _RECURRING_NAME_FRAGMENTS = {
        "bowling league", "support group", "lambda unity",
        "outreach group", "monthly meeting",
        "happy hour!",   # generic bar open-door entries (DVL, etc.) — not real events
        "touchtunes",    # weekly Eagle promo, every Friday
        "ttrpg",         # weekly/recurring tabletop RPG sessions
        "tabletop",      # generic tabletop gaming — recurring
        "hope testing",  # recurring 2nd/4th Tuesday HIV testing clinic
        "health clinic", # recurring clinic appointments
        "health outreach",  # recurring outreach services
        "zoom only",     # online-only, not a real in-person recurring event
    }
    # These events should never appear in the top 3 — deprioritize to T6+
    _ALWAYS_DEPRIORITIZE = {
        "mix and mingle",     # straight networking, not a community event
        "aa meeting",         # valuable but not a highlight event
        "aa meetings",
        "book club - tulsa",  # org-specific book clubs (Tulsa SWE, etc.)
        "shut up & write",    # productivity meetup
        "raise your spiritual iq",  # generic self-help
        "okeq senior",        # seniors program — important but never the featured event
        "girl scout",         # troop meetings — community but not a featured highlight
        "hope testing",       # recurring HIV testing clinic — valuable service, never featured
        "health outreach",    # recurring health outreach services
        "okeq health",        # recurring clinic — never feature
        "zoom only",          # online-only events — not in-person community events
        "midweek meditation", # recurring online meditation
        # CIVIC / INFORMATIONAL, added 2026-09-07. the owner, on seeing the W37
        # deck: "the immigration updates town hall series is not an event that I
        # would go to. It's not a fun thing. I'm not sure why that's on there."
        # These matter to the community and belong on the WEBSITE; they are just
        # never the thing you put on a slide to sell somebody's Tuesday night.
        # Deprioritized, never dropped.
        "town hall",
        "updates - town hall",
        "info session",
        "information session",
        "informational meeting",
        "public forum",
        "listening session",
        "know your rights",
        "legislative update",
        "candidate forum",
        "board meeting",
        "annual meeting",
        "orientation",
        "volunteer training",
        "tax prep",
        "job fair",
        "resume workshop",
        "fafsa",
        # Academic talks, added 2026-09-28: W40 replay put "CSG Guest Speaker
        # Event: Proceduralism in Film & Games" (University of Tulsa) in the
        # TOP PICK box because "film" is a fun word.
        "guest speaker",
        "speaker series",
        "speaker event",
        "lecture",
        "colloquium",
        "symposium",
        "state of the university",
    }
    # Venue-level deprioritization REMOVED 2026-06-12 (the owner): Majestic and
    # other gay-bar special events are featurable. Weekly bar filler is still
    # held back by the recurring/never-feature rules above.
    _DEPRIORITIZE_VENUES = set()
    # Cultural/entertainment events get a sub-tier boost so they float above
    # generic T5 events even when their start time is later
    _CULTURAL_KEYWORDS = {
        "concert", "symphony", "musical", "opera", "ballet",
        "film", "cinema", "silent film", "live music",
        "guthrie green", "cain's ballroom", "performing arts center",
    }

    def _parse_time_minutes(t):
        # Range-aware START extraction: '6 - 10 PM' means 6 PM (the start
        # inherits the end's meridiem). The old split-then-parse failed on the
        # bare '6' and sorted the event as untimed.
        if not t:
            return 9999
        import re as _re
        import unicodedata as _ud
        t = ''.join(' ' if _ud.category(c) == 'Zs' else c for c in t.strip().upper())
        t = _re.sub(r'[‐‑‒–—―−]', '-', t)
        m = _re.search(r'(\d{1,2}(?::\d{2})?)\s*(AM|PM)?', t)
        if not m:
            return 9999
        num, mer = m.group(1), m.group(2)
        if not mer:
            m2 = _re.search(r'(?<![A-Z])(AM|PM)(?![A-Z])', t[m.end():])
            mer = m2.group(1) if m2 else None
        tok = f"{num} {mer}" if mer else num
        for fmt in ("%I:%M %p", "%I %p", "%H:%M"):
            try:
                dt_parsed = datetime.strptime(tok, fmt)
                return dt_parsed.hour * 60 + dt_parsed.minute
            except ValueError:
                continue
        return 9999

    def _slide_priority(e):
        venue  = (e.get("venue") or "").lower()
        name   = (e.get("name") or "").lower()
        src    = (e.get("source") or "").lower()
        desc   = (e.get("description") or "").lower()
        combo  = f"{name} {desc} {venue} {src}"
        is_bar = (src == "bars"
                  or any(bv in venue for bv in _BAR_VENUES)
                  or any(bf in name  for bf in _BAR_NAME_FRAGMENTS))
        # Use strict eotw_selector check (name/venue only, no description),
        # so events like "Zoolightful at Tulsa Zoo" and "Open Meditation"
        # don't get tagged LGBTQ because their description mentions
        # "affirming spaces for LGBTQIA+ people".
        try:
            from eotw_selector import _is_lgbtq_strict as _strict_lgbtq
            is_lgbtq = _strict_lgbtq(e)
        except Exception:
            is_lgbtq = (any(kw in combo for kw in _LGBTQ_KEYWORDS)
                        or any(v in combo for v in _LGBTQ_VENUES)
                        or src in _LGBTQ_SOURCES)
        is_recurring = (src in _RECURRING_SOURCES
                        or any(kw in name for kw in _RECURRING_NAME_FRAGMENTS))
        # Authoritative never-feature guard: the BROAD eotw skip list
        # (health clinics, support groups, bowling, AA, sound baths, etc.).
        # Anything matching it can never lead a day, regardless of source.
        try:
            from eotw_selector import _is_skip as _eotw_broad_skip
            _never_feature = _eotw_broad_skip(e)
        except Exception:
            _never_feature = False
        is_deprioritized = (
            _never_feature
            or any(kw in name for kw in _ALWAYS_DEPRIORITIZE)
            or any(v in venue for v in _DEPRIORITIZE_VENUES)
        )
        # Cultural events float above generic events at the same tier
        is_cultural = any(kw in combo for kw in _CULTURAL_KEYWORDS)
        sub_tier = 0 if is_cultural else 1
        minutes = _parse_time_minutes(e.get("time", ""))
        # Drag/performance shows at bars still rank high — they're worth featuring
        _PERFORMANCE_KEYWORDS = {
            "drag", "talent night", "open talent", "cabaret", "variety show",
            "twisted arts drag", "inner circle drag",
        }
        is_drag_show = any(kw in combo for kw in _PERFORMANCE_KEYWORDS) and is_lgbtq
        if is_lgbtq and not is_bar and not is_recurring:
            tier = 1   # LGBTQ, non-bar, non-recurring — always show first
        elif is_drag_show and is_bar:
            tier = 2   # Drag/performance at a bar — worth featuring
        elif is_lgbtq and is_bar and not is_recurring:
            tier = 3   # LGBTQ bar, special one-off
        elif not is_lgbtq and not is_bar:
            tier = 4   # Non-LGBTQ cultural (concerts, art, film)
        elif is_lgbtq and not is_bar and is_recurring:
            tier = 5   # HARD RULE: recurring events (bowling, support groups) never lead a day
        elif is_lgbtq and is_bar:
            tier = 6   # Regular bar programming
        else:
            tier = 7   # Non-LGBTQ bar or generic catch-all
        # Deprioritized events never beat real events — sink to T6 minimum
        if is_deprioritized:
            tier = max(tier, 6)
        return (tier, sub_tier, minutes)

    # Fun / featured-worthy signals — the cool, inclusive, everyone-welcome stuff.
    _FUN_KW = (
        "drag", "party", "festival", "fest", "concert", "dance", "brunch",
        "show", "crawl", "pride", "market", "comedy", "karaoke", "trivia",
        "live music", "bingo", "mixer", "social", "cabaret", "disco", "ball",
        "prom", "kickoff", "celebration", "rooftop", "go-go", "art crawl",
        "happy hour", "night", "gala", "premiere", "screening", "open mic",
        # adult-appealing cultural/nightlife signals (so author talks, album
        # releases, comedy, tastings, pop-ups surface over kids' library hours)
        "an evening with", "author", "reading", "in conversation", "book signing",
        "album release", "album", "ep release", "improv", "stand-up", "standup",
        "tasting", "pop up", "pop-up", "movie night", "film", "exhibit",
        "opening reception", "art opening", "burlesque", "variety", "talent",
        # W40 (2026-09-28): "2nd Annual Gay Ole Opry: Comin Out Country" hit
        # none of the words above, so the week's biggest one-off queer show lost
        # Thursday's third slot to the weekly DRAGNIFICENT on the fun tiebreak.
        "opry", "hoedown", "rodeo", "annual",
    )
    # Listings that are not a night out for the reader at all: a call for
    # performers, a donor/member dinner. W40 put "Songwriter Showcase Auditions"
    # in Tuesday's TOP PICK box and a Philbrook donor recognition dinner on
    # Wednesday. They stay on the website; they never take a slide slot.
    _NOT_AN_OUTING_KW = (
        "audition", "tryout", "try-out", "casting call", "call for artists",
        "call for entries", "call for submissions", "call for vendors",
        "recognition dinner", "donor", "members only", "members-only",
        "invitation only", "invite only", "private event",
    )
    # An ongoing exhibition is a place, not a night: it runs for weeks, its feed
    # time is a midnight all-day marker, and "exhibit" made it read as a fun
    # one-off. Only its opening/closing reception is a hero-worthy event.
    _EXHIBIT_KW = ("exhibition", "exhibit")
    _EXHIBIT_EVENT_KW = ("opening", "reception", "closing", "artist talk", "unveiling")
    # Kids' / daytime-library / family filler — real events, but they belong on
    # the website list, NOT in the featured slots over adult-appealing events.
    _KIDS_FILLER_KW = (
        "dino", "dinosaur", "pet rock", "weather show", "story time", "storytime",
        "toddler", "preschool", "baby", "kids", "children", "kid-friendly",
        "little explorers", "garden explorers",   # W40: Philbrook's Little Garden Explorers
        "make and take", "corn husk", "corn-husk", "balloon-twisting",
        "balloon twisting", "bubble stage", "teen craft", "inspyral circus",
        "lego", "family fun", "homeschool", "sensory",
    )
    _AGGREGATOR_SRC = {"meetup", "extended_calendars", "eventbrite"}

    # Titles that already LED a day earlier this week. A multi-day cinema run
    # ("Cars 20th Anniversary", "Late Fame") is one event per day as far as the
    # scraper is concerned, and _dedup_day only collapses WITHIN a day, so the
    # same movie held a featured slot on Monday, Tuesday AND Wednesday of W37.
    # the owner, 2026-09-07, looking at that deck: "We're not really highlighting
    # gay events. They're like 1 and 2 stars for a lot of days, and there's
    # nothing really gay on them." Repeating one 2-flamingo screening three days
    # running is what made the week look empty. Demote, never ban: on a genuinely
    # thin day a repeat still beats a blank slot.
    _featured_titles_used: set = set()

    # CONFIRMED FIRST (2026-10-27). preflight hard-blocks any featured/EOTW row a
    # machine or a recorded check never confirmed, and this picker used to ignore
    # that entirely: W40, W41, W42, W43 and W44 each featured a different
    # unconfirmable filler and blocked, while W44's own truth_report.json listed
    # 118 source-confirmed rows. The picker now reads the SAME definition the gate uses
    # (tools/truth_status.py) and draws the featured 3 from confirmed rows,
    # touching an unconfirmed row only when a day has fewer than 3 confirmed.
    # TULSAGAYS_CONFIRMED_ONLY=1 is the prep degrade ladder's last rebuild: the
    # Event of the Week then also has to be confirmed (no flagship exemption).
    _confirmed_only = os.environ.get("TULSAGAYS_CONFIRMED_ONLY", "").strip().lower() in ("1", "true", "yes")
    try:
        from tools.truth_status import load as _truth_load
        _truth = _truth_load(week_key)
        print(f"  [truth] {len(_truth.confirmed_keys)} source-confirmed rows; featured picks prefer them"
              + (" (CONFIRMED-ONLY rebuild)" if _confirmed_only else ""))
    except Exception as _te:
        print(f"  [truth] confirmation status unavailable ({_te}); featured picks ignore it")
        _truth = None

    def _featurable(e) -> bool:
        return _truth is None or _truth.featurable(e)

    # Weekly-bar test for the TOP PICK box (2026-12-23), with the same freshness
    # memory the Event of the Week uses. Fails soft: no memory, no demotion.
    try:
        from eotw_selector import (Freshness as _HeroFresh, is_weekly_bar as _hero_is_weekly_bar,
                                   is_weekly as _hero_is_weekly, is_bar_venue as _hero_is_bar)
        _hero_fresh = _HeroFresh.for_week(week_key)
    except Exception as _hfe:
        print(f"  [hero] weekly-bar memory unavailable ({_hfe}); TOP PICK uses source/name only")
        _hero_is_weekly_bar, _hero_fresh, _hero_is_weekly, _hero_is_bar = None, None, None, None

    def _norm_title(e) -> str:
        import re as _re
        return _re.sub(r"[^a-z0-9]+", " ", (e.get("name") or "").lower()).strip()

    def _rebalance_featured(day_events):
        """Pick the 3 BEST featured events per day, per the owner's rules:
          - never service/recurring junk (therapy, clinics, support groups, AA,
            girl scouts, bowling) in the featured 3;
          - prefer FUN, one-off, inclusive events over weekly/recurring ones;
          - keep generic non-LGBTQ aggregator noise out of the featured 3;
          - aim for >=60% genuinely LGBTQ (>=2 of 3) when the day allows.
        Events below the top 3 keep their priority order (still on the website).
        """
        if len(day_events) <= 1:
            return day_events
        try:
            from eotw_selector import _is_lgbtq_strict, _is_skip
        except Exception:
            return day_events

        def _recurring(e):
            src = (e.get("source") or "").lower()
            nm = (e.get("name") or "").lower()
            return src in _RECURRING_SOURCES or any(f in nm for f in _RECURRING_NAME_FRAGMENTS)

        # Clearly off-topic / spammy non-community noise — never featured.
        _JUNK_KW = ("career", "blueprint", "investor", "founders", "real estate",
                    "make money", "webinar", "mlm", "networking for", "side hustle",
                    "crypto", "franchise", "sales training")

        def _eligible(e):
            # Hard-exclude services / girl scouts / therapy / AA / clinics.
            if _is_skip(e) or e.get("never_feature"):
                return False
            # Belt-and-braces: the scrape-time NON_LGBTQ blocklist also bars the
            # slide (data scraped BEFORE a blocklist addition still carries the
            # event — W28's "Trans-Miss" golf led Tuesday this way).
            # Same for never-feature: recompute LIVE, never trust only the flag
            # persisted at scrape time — W28's "(Cancelled) Clothing Swap!" was
            # scraped before the cancelled signal existed, so its stale flag
            # sailed it into Saturday's featured 3.
            try:
                from scraper.runner import NON_LGBTQ_BLOCKLIST as _BL, _is_never_feature as _live_nf
                if _live_nf(e):
                    return False
                _c = ((e.get("name") or "") + " " + (e.get("venue") or "")).lower()
                if any(kw in _c for kw in _BL):
                    return False
            except Exception:
                pass
            # Classify on NAME + VENUE, never the generated description — so writing
            # voice copy can't reshuffle which events get featured (stable selection).
            combo = ((e.get("name") or "") + " " + (e.get("venue") or "")).lower()
            # Exclude clear off-topic business/seminar spam.
            if not _is_lgbtq_strict(e) and any(k in combo for k in _JUNK_KW):
                return False
            # Auditions, donor dinners, invite-only: nothing for a reader to go to.
            if any(k in combo for k in _NOT_AN_OUTING_KW):
                return False
            # Everything else — LGBTQ events AND inclusive one-off community /
            # cultural happenings (art, festivals, concerts, markets, etc.) — is
            # featured-eligible. _rank still floats the fun, one-off picks up top.
            return True

        def _is_junk_name(nm):
            """A scraped sentence-fragment / cryptic promo line is a bad HERO name
            even when the event is real, so demote it out of the highlight slot
            (the owner 2026-06-29: 'why is the first event always the highlighted
            one?'). It still appears as a regular card, it just won't lead the day."""
            n = (nm or "").strip()
            low = n.lower()
            if not n:
                return True
            JUNK = ("the only time", "go together", " includes ", "join us", "come see",
                    "don't miss", "for more info", "click here", "stay tuned", "...",
                    "informaci", "detalles", "entradas")
            if any(s in low for s in JUNK):
                return True
            words = n.split()
            # Reads like a sentence, not a title: long, lowercase connectors, no event noun.
            if (len(words) >= 9
                    and any(c in f" {low} " for c in (" and ", " the ", " to ", " for "))
                    and not any(k in low for k in _FUN_KW)):
                return True
            return False

        # Routine bar-utility programming (open darts, free pool, trivia,
        # karaoke, generic bingo) — weekly filler even when scraped as a dated
        # IG post, so recurrence detection alone misses it. Ranked DOWN, never
        # banned: it still lists, still featurable on a thin day (the owner
        # 2026-07-22: "open darts should never be the event of the day").
        _BAR_UTILITY_KW = (
            "free pool", "pool & darts", "pool and darts", "darts",
            "trivia", "karaoke", "happy hour", "bingo", "game night",
            "pool night", "billiards", "open pool", "open mic",
        )

        def _bar_utility(e):
            combo = ((e.get("name") or "") + " " + (e.get("venue") or "")).lower()
            if any(k in combo for k in ("drag", "talent", "cabaret", "burlesque",
                                        "revue", "showcase", "show")):
                return False  # performance nights are marquee, never demoted
            return any(k in combo for k in _BAR_UTILITY_KW)

        # BIG THINGS ONLY (the owner 2026-11-11, after the gay-first fix: "Some
        # things are okay if they're big things but like some are not"). A
        # non-gay event earns a featured slot by being big and citywide
        # (scraper.welcome.is_big_event: the curated major-events list, a
        # festival, parade, Route 66 Centennial event, art crawl, State Fair),
        # a gay-oriented concert or show ("Only if they're gay oriented ... pop
        # stars and gay friendly artists"), or a play / musical / ballet / opera
        # ("You can do plays in theaters"). A small one (a Circle Cinema
        # screening, a Philbrook tour, a comedy-club set) fills a slot only when
        # the day has fewer than 3 gay or big events, because the 3-per-day
        # HARD rule in preflight would otherwise block the whole post.
        def _big(e):
            try:
                from scraper.welcome import earns_slide_without_being_gay as _eswbg
                return bool(_eswbg(e))
            except Exception:
                return False

        def _flamingo(e):
            try:
                from content.image_maker import _flamingo_score as _flsc
                return _flsc(e)
            except Exception:
                return 4 if _is_lgbtq_strict(e) else 1

        def _venue_only_queer(e):
            # VENUE-INHERITED queerness is weaker than queerness of the event
            # itself. Circle Cinema is an affirming venue, so _is_lgbtq_strict
            # says True for every screening it hosts - which floated "Cars 20th
            # Anniversary" and "Gumby in 4K" into featured slots as though they
            # were gay events (the owner 2026-09-07: "there's nothing really gay on
            # them"). If the event's own NAME carries no queer signal and its
            # flamingo score is only 2, its queerness is the room's, not its own.
            _own_queer_signal = any(k in (e.get("name") or "").lower() for k in (
                "drag", "queer", "gay", "lgbt", "pride", "trans", "lesbian", "dyke",
                "sapphic", "bi-con", "bicon", "homo", "gaymer", "ball", "cabaret",
                "burlesque", "talent night", "open talent", "showcase", "revue",
                "rocky horror"))
            return _is_lgbtq_strict(e) and not _own_queer_signal and _flamingo(e) < 4

        def _civic(e):
            # CIVIC / INFORMATIONAL sinks below anything you would actually go out
            # for. _ALWAYS_DEPRIORITIZE only reached tiebreak #8 via
            # _slide_priority, which is far too late to stop a 1-flamingo town hall
            # taking a slide (W37 Tuesday). Give it a bucket of its own, above the
            # flamingo bucket, so "not a fun thing" outranks "technically queer".
            return any(kw in (e.get("name") or "").lower() for kw in _ALWAYS_DEPRIORITIZE)

        def _ongoing_exhibit(e):
            nm = (e.get("name") or "").lower()
            return (any(k in nm for k in _EXHIBIT_KW)
                    and not any(k in nm for k in _EXHIBIT_EVENT_KW))

        def _rank(e):
            # Classify on NAME + VENUE, never the generated description — so writing
            # voice copy can't reshuffle which events get featured (stable selection).
            combo = ((e.get("name") or "") + " " + (e.get("venue") or "")).lower()
            lg = _is_lgbtq_strict(e)
            # A weekly DRAG / performance show is still marquee (domain rule: drag
            # is tier-2 + EOTW priority #3), so it must not be sunk as "recurring"
            # below a one-off craft club (the owner 2026-06-29: auto-pick the best).
            _is_perf = lg and any(k in combo for k in (
                "drag", "talent night", "open talent", "cabaret", "variety",
                "burlesque", "ball", "revue", "showcase"))
            rec = _recurring(e) and not _is_perf
            fun = any(k in combo for k in _FUN_KW)
            kids = any(k in combo for k in _KIDS_FILLER_KW)
            junk = _is_junk_name(e.get("name"))
            # GAY-FIRST (the owner 2026-06-15: "feature gay ones"), then a CLEAN title
            # leads over a cryptic scraped one (the owner 2026-06-29), then ONE-TIME
            # events lead over recurring ones (the owner 2026-07-07: "one-time events
            # are WAY more important than repeating"), then keep kids' filler OUT,
            # then fun. A submitted/emailed one-off (source submission/manual/email)
            # is surfaced alongside the best scraped one-offs.
            submitted = (e.get("source") or "").lower() in ("submission", "manual", "email")
            # Queerness bucket (the owner 2026-07-20: "a lot of events that aren't
            # really gay in there that are one pink flamingo ... replace those").
            # Among the community backfill, a gay-friendly 2-3 flamingo event
            # (art opening, Pride-adjacent, affirming venue) beats a pure-straight
            # 1-flamingo filler (farmers market, brewery bingo, generic jazz).
            _fl = _flamingo(e)
            fl_bucket = 0 if _fl >= 4 else (1 if _fl >= 2 else 2)
            venue_only_queer = _venue_only_queer(e)
            # A title that already led an earlier day this week sinks behind
            # anything fresh, so one multi-day cinema run cannot own the deck.
            repeat_lead = _norm_title(e) in _featured_titles_used
            civic = _civic(e)
            return (
                0 if lg else 1,            # 1) gay events lead, always
                0 if (lg or _big(e)) else 1,  # 1') then BIG non-gay events; small ones only fill a gap
                1 if civic else 0,         # 1a) fun beats civic/informational, always
                1 if repeat_lead else 0,   # 1b) a fresh event beats one that already led a day
                1 if venue_only_queer else 0,  # 1c) queer-in-itself beats queer-by-venue
                fl_bucket,                 # 2) gay-friendly (2-3🦩) beats mostly-straight (1🦩)
                1 if junk else 0,          # 3) clean-titled events lead over junk-named ones
                1 if rec else 0,           # 4) ONE-TIME events lead over weekly/recurring (top signal)
                1 if _bar_utility(e) else 0,  # 4b) routine bar-utility (darts/trivia/karaoke) sinks below real events
                0 if (submitted and not rec) else 1,  # 5) a good emailed one-off gets surfaced
                1 if kids else 0,          # 6) kids/library filler sinks below adult events
                0 if fun else 1,           # 7) fun, leave-the-house events first
                _slide_priority(e),        # 8) existing tier/time tiebreak
            )

        # Only eligible (fun / one-off / inclusive, non-service) events ever
        # reach the slide. Services/never-feature/aggregator-noise are dropped
        # from the slide list entirely — they still appear on the website's
        # full listing, just never on a carousel card.
        eligible = [e for e in day_events if _eligible(e)]
        feat_pool = sorted(eligible, key=_rank)
        target = min(3, len(feat_pool))

        # GAY-FIRST OUTRANKS CONFIRMED-FIRST (2026-11-25 fix, W48 regression).
        # The old code filled ALL `target` slots from confirmed_pool before ever
        # looking at unconfirmed_pool — including confirmed NON-gay rows. Gay bar
        # programming is scraped from Facebook/Instagram (facebook_events, manual,
        # club_majestic_ig, tulsa_house_of_drag), and verify_week_truth.py treats
        # Instagram as structurally unverifiable and Facebook routinely blocks its
        # crawler ("served no event metadata"), so those rows almost never land in
        # truth_report.json's confirmed list. Meanwhile mainstream events with a
        # ticketing/arts-district URL confirm easily. Result (W48): 30+ dated,
        # correctly-tagged LGBTQ-strict events (RED RIBBON REVUE UNDERWEAR AUCTION,
        # LEFTOVERS & LEGENDS, LATIN NIGHT, Pandora's Box, The Sunday Showcase,
        # Turkeyoke — all at the Eagle/Majestic/YBR) sat in unconfirmed_pool and
        # were never reached, because confirmed_pool alone already had 3 non-gay
        # rows (Marlon Wayans, Dreamland Festival, the Thanksgiving Eve Bar Crawl)
        # per day. Featured gay ratio: 5/21 = 23.8%, below the 40% floor.
        #
        # Fix: partition by GAY STATUS FIRST (that is the gay-first rule), and use
        # confirmed-vs-unconfirmed only as a tiebreaker WITHIN each gay/non-gay
        # group — never let a confirmed non-gay row crowd out an unconfirmed gay
        # one. Confirmation still determines what preflight will accept without a
        # human check; it must not also decide what counts as "featured" at all.
        gay_pool = [e for e in feat_pool if _is_lgbtq_strict(e)]
        other_pool = [e for e in feat_pool if not _is_lgbtq_strict(e)]

        def _says_monthly(e):
            """Its own name says it isn't weekly, even when a feed repeats it."""
            import re as _re
            return bool(_re.search(r"(?i)\b(monthly|annual|quarterly|yearly)\b", e.get("name") or ""))

        def _wk(e):
            if _says_monthly(e):
                return False
            try:
                return bool(_hero_is_weekly and _hero_is_weekly(e, _hero_fresh))
            except Exception:
                return False

        def _confirmed_first(pool):
            # and within each group, what doesn't happen every week goes first
            # (the owner 2026-12-25: "I want special events to have more weight")
            return sorted(pool, key=lambda e: (not _featurable(e), _wk(e)))

        confirmed_pool = [e for e in feat_pool if _featurable(e)]  # kept for _hero_rank below
        ordered_pool = _confirmed_first(gay_pool) + _confirmed_first(other_pool)

        # The featured 3 must be 3 DISTINCT events. _dedup_day runs first, but
        # if a rename slips past it (W28: the Elote brunch under two titles
        # filled two of Saturday's three slots), never seat the same real
        # event twice — same venue + date + overlapping name words = one event.
        def _dup_of_picked(e, picked):
            try:
                from scraper.runner import _same_event_by_venue as _sev
            except Exception:
                return False
            return any(_sev(e, p) for p in picked)

        # FEATURE GAY EVENTS FIRST (the owner 2026-06-15). Fill every featured slot
        # with genuinely LGBTQ events when the day has them, confirmed ones ahead
        # of unconfirmed; only backfill with inclusive community events when
        # there aren't enough gay events that day at all.
        top, seen = [], set()
        for e in ordered_pool:
            if len(top) >= target:
                break
            if id(e) in seen or _dup_of_picked(e, top):
                continue
            top.append(e); seen.add(id(e))
        # TOP PICK QUALITY GATE (the owner 2026-07-20, recurring feedback finally
        # coded in): the pink TOP PICK box is the day's editorial hero, and a
        # weekly bar-utility night ("Free Pool & Darts", "Trivia Night", happy
        # hour, bingo) must NEVER headline the day when anything genuinely fun
        # and unique exists — it makes the city look dead, the opposite of the
        # site's whole purpose. Bar-utility nights STAY in the featured 3 (gay
        # events still weight heavily); they just can't be slot #1 unless the
        # day truly has nothing better. Drag/performance nights are marquee and
        # exempt. Hero preference: one-off LGBTQ > one-off fun community >
        # recurring LGBTQ performance > recurring LGBTQ non-utility > the rest.
        #
        # QUALITY FLOORS on the two "one-off" classes (2026-09-28, W40). The
        # "fun" test is a keyword match, so on its own it handed the TOP PICK
        # box to a 1-flamingo "Songwriter Showcase Auditions" (Tue), a
        # 1-flamingo Cain's concert (Wed) and a weeks-long student art exhibit
        # whose feed time was a 12:00 AM all-day marker (Mon), each over the
        # day's 5-flamingo Eagle night. A non-gay one-off now has to be at least
        # gay-friendly (2+ flamingos) and a real night out (not civic, kids,
        # an ongoing exhibit, or the title that already led an earlier day)
        # to take the box; a "one-off gay event" has to be queer in itself,
        # not only by venue (a Circle Cinema screening is not a gay event).
        #
        # GAY EVENTS OWN THE BOX (the owner 2026-11-11: "My Tulsa gays posts are
        # showing a lot of things that aren't even gay ... I think we should show
        # more gay things"). This used to rank "one-off fun community event" ABOVE
        # every recurring gay event, so a 2-flamingo straight one-off beat the
        # weekly drag show and the queer socials. W46 shipped Sunday's TOP PICK as
        # "Homecoming Weekend Brunch for Parents, Families & Alumni" (University of
        # Tulsa) over the Black Queer Tulsa brunch and Club Majestic's talent night.
        # Now every gay event that is not weekly bar filler outranks every non-gay
        # event. Bar-utility nights (darts, trivia, karaoke) still never headline
        # over a real outing (the owner 2026-07-20/22), and a non-gay one-off only
        # gets the box on a day with no gay event at all.
        # WEEKLY BAR NIGHTS ARE NOT THE EVENT OF THE DAY (the owner 2026-12-23:
        # "try not even to make them the event of the day. fix the algorithm.").
        # _recurring() only knows source == "recurring" and a few name
        # fragments, so DRAGNIFICENT (community_groups, every Thursday at Club
        # Majestic) scored as a ONE-OFF gay event, class 0, and took Thursday's
        # TOP PICK every week. eotw_selector.is_weekly_bar uses the same
        # freshness memory as the Event of the Week (listed 2+ of the last 4
        # weeks, a weekly name, a recurring.py row) plus a bar venue. A weekly
        # bar night now ranks below every other gay event and below a big
        # citywide event; it still beats small straight filler (the owner
        # 2026-11-11: gay events own the box) and still fills a thin day.
        def _weekly_bar(e):
            if _hero_is_weekly_bar is None:
                return False
            try:
                if _hero_is_weekly_bar(e, _hero_fresh):
                    return True
            except Exception:
                return False
            venue = (e.get("venue") or "").lower()
            name = (e.get("name") or "").lower()
            main_bar = ((e.get("source") or "").lower() == "bars"
                        or any(bv in venue for bv in _BAR_VENUES)
                        or any(bf in name for bf in _BAR_NAME_FRAGMENTS))
            return main_bar and _recurring(e)

        def _low_key(e):
            """A meeting, business mixer or quiet group. Fine to list, never the
            event of the day over a real outing (W46-W50 replay, 2026-12-25)."""
            import re as _re
            return bool(_re.search(r"(?i)\b(networking|business alliance|eba|quarterly mixer|town hall|meditat\w*|journal\w*"
                                   r"|circle(?! cinema)|discussion|support|meeting|committee|canasta|zoom)\b", e.get("name") or ""))

        def _at_bar(e):
            try:
                return bool(_hero_is_bar and _hero_is_bar(e))
            except Exception:
                return False

        def _hero_rank(e):
            lg_e = _is_lgbtq_strict(e)
            rec_e = _recurring(e)
            util = _bar_utility(e)
            wbar = _weekly_bar(e)
            combo = ((e.get("name") or "") + " " + (e.get("venue") or "")).lower()
            perf = any(k in combo for k in ("drag", "talent night", "open talent",
                                            "cabaret", "burlesque", "revue"))
            fun = any(k in combo for k in _FUN_KW)
            kids = any(k in combo for k in _KIDS_FILLER_KW)
            real_night_out = not (_civic(e) or kids or _ongoing_exhibit(e)
                                  or _norm_title(e) in _featured_titles_used)
            own_gay = lg_e and not _venue_only_queer(e)
            # SPECIAL OUTRANKS WEEKLY, AND NOT ONLY AT BARS (the owner 2026-12-25:
            # "we keep highlighting events that happen every weekend as the top of
            # events of the days ... I want special events to have more weight ...
            # pick events that are not just bar events but like actual good events
            # that don't happen all the time"). Until then only weekly BAR nights
            # sank: a weekly club or a nightly festival could still lead, and the
            # box went to weekly programming on 24 of the 49 days W46-W52. Now a
            # one-off gay event leads, away from a bar before a bar party; then
            # gay events outside the bars (gay events own the box, 2026-11-11);
            # then a big or clearly gay-friendly (3+ flamingos) one-off; and only
            # then what happens every week. Weekly nights still fill the featured
            # 3 and still beat small straight filler, so a quiet day keeps them.
            weekly = _wk(e) or ((rec_e or wbar) and not _says_monthly(e))
            at_bar = _at_bar(e)
            low = _low_key(e)
            if own_gay and not weekly and not util and not low and real_night_out:
                cls = 1 if at_bar else 0   # one-off gay event
            elif own_gay and perf and not at_bar and not util:
                cls = 2          # repeating drag/performance away from a bar
            elif own_gay and not at_bar and not util and not low:
                cls = 3          # other repeating gay event (socials, queer clubs)
            elif _big(e) and not weekly and not util and real_night_out:
                cls = 4          # big citywide event (Route 66 Centennial, State Fair)
            elif not lg_e and not weekly and fun and not util and real_night_out and _flamingo(e) >= 3:
                cls = 5          # small one-off that is clearly gay-friendly
            elif _big(e) and not util and real_night_out:
                cls = 6          # a citywide festival that runs night after night
            elif own_gay and not util and low:
                cls = 7          # a meeting, a business mixer, a meditation
            elif own_gay and perf and not util:
                cls = 8          # weekly drag night at a bar (DRAGNIFICENT)
            elif own_gay and not util:
                cls = 9          # other weekly gay-bar night (movie night, theme night)
            elif lg_e and not util:
                cls = 10         # queer only by venue (an affirming cinema's screening)
            elif lg_e:
                cls = 11         # weekly gay-bar utility night
            elif not rec_e and fun and not util and real_night_out and _flamingo(e) >= 2:
                cls = 12         # small one-off, gay-friendly community event
            elif not util:
                cls = 13
            else:
                cls = 14         # non-gay bar utility: hero only if nothing else
            return (cls, 0 if _featurable(e) else 1, _rank(e))

        if top:
            # The hero box is a featured slot too: draw it from confirmed rows
            # whenever the day has any, plus the rows already seated in the 3.
            # A seated row faces the same preflight confirmation gate either way,
            # so a one-off waiting on its check may lead over a weekly night
            # (2026-12-25; within a class, confirmed still goes first).
            _seated = {id(t) for t in top}
            hero = min([e for e in feat_pool if _featurable(e) or id(e) in _seated] or feat_pool, key=_hero_rank)
            if id(hero) != id(top[0]) and _hero_rank(hero) < _hero_rank(top[0]):
                if id(hero) in {id(t) for t in top}:
                    top = [hero] + [t for t in top if id(t) != id(hero)]
                elif not _dup_of_picked(hero, top):
                    top = ([hero] + [t for t in top if id(t) != id(hero)])[:target]
                seen = {id(t) for t in top}

        # Remaining eligible events keep their rank order behind the featured 3
        # (they drive the "N more events" count). Services never appear here.
        tail = [e for e in feat_pool if id(e) not in seen]
        # Remember what led this day so later days prefer something fresh.
        for _t in top:
            _featured_titles_used.add(_norm_title(_t))
        return top + tail

    # Deduplicate FIRST (collapse same-event variants, incl. the combined
    # Friday Pride Kickoff), THEN sort + select featured — so the featured 3 are
    # 3 distinct events, not the same event twice.
    for day in days_of_week:
        before = len(events_by_day[day])
        # Prefer the source-confirmed record when two duplicates merge, so the
        # row the featured/EOTW pickers see keeps its confirmation (2026-11-23).
        events_by_day[day] = _dedup_day(
            events_by_day[day],
            confirmed=(_truth.featurable if _truth is not None else None))
        after = len(events_by_day[day])
        if before != after:
            print(f"  [dedup] {day}: {before} -> {after} events (collapsed {before - after} duplicates)")

    # Now sort + pick the featured (fun, one-off, inclusive) events per day.
    for day in days_of_week:
        events_by_day[day].sort(key=_slide_priority)
        events_by_day[day] = _rebalance_featured(events_by_day[day])

    # Validate: warn if any day has zero events (expected for some days)
    days_with_events = [d for d in days_of_week if events_by_day[d]]
    print(f"\nEvents per day: { {d: len(events_by_day[d]) for d in days_of_week} }")
    if len(days_with_events) < 4:
        print(f"WARNING: Only {len(days_with_events)} days have events. "
              "Check scrapers — some sources may have failed.")

    # Pre-select EOTW from deduplicated events_by_day so the cover uses
    # the merged record (correct venue/address) rather than raw category_events.
    _all_deduped = [e for d in days_of_week for e in events_by_day[d]]
    from eotw_selector import select_eotw_list as _select_eotw_list
    _eotw_list = _select_eotw_list(_all_deduped, week_key=week_key,
                                   confirmed=(_featurable if _truth is not None else None),
                                   strict=_confirmed_only)
    # The cover and each day's top pick follow the week's specials (tools/specials.py, 2026-12-30): what does not
    # happen every week comes first. A pin by hand still wins.
    from tools import specials as _sp
    _sp_conf = _featurable if _truth is not None else None
    _eotw_list = _sp.heroes(week_key, _all_deduped, _eotw_list, _sp_conf)
    _preselected_eotw = _eotw_list[0] if _eotw_list else None
    if _eotw_list:
        for _i, _ev in enumerate(_eotw_list):
            print(f"  [eotw {_i+1}] {_ev.get('name')} @ {_ev.get('venue')} ({_ev.get('date')})")
    else:
        print("  [eotw] WARNING: No suitable LGBTQ event found for EOTW — cover slide will show generic fallback")

    # The EOTW is the cover hero AND the highlight of its own day. Promote each
    # EOTW to the FRONT of its day so it renders as that day's hero (the owner
    # 2026-06-29: 'Friday ... doesn't highlight or even show the event happening
    # that week'). It is NOT a duplicate to strip — the cover is the week's
    # headline, the day slide is where that event actually happens. (Genuine
    # same-event dups like the two DRAGNIFICENT entries are collapsed in
    # _dedup_day, which is separate.)
    def _ekey(e):
        return (re.sub(r'\W+', ' ', (e.get('name') or '').lower()).strip(), e.get('date', ''))
    _eotw_keys = {_ekey(e) for e in (_eotw_list or [])}
    if _eotw_keys:
        for _day in days_of_week:
            _evs = events_by_day[_day]
            _front = [e for e in _evs if _ekey(e) in _eotw_keys]
            if _front:
                _rest = [e for e in _evs if _ekey(e) not in _eotw_keys]
                events_by_day[_day] = _front + _rest
                print(f"  [eotw-hero] {_day}: '{_front[0].get('name')}' promoted to day hero")

    _book = _sp.Book(week_key, rows=_all_deduped)
    _pinned = _eotw_keys if _sp.ES.load_manual_eotw(week_key) else set()   # a pin keeps its own day, not the others
    for _day in days_of_week:
        _evs = events_by_day[_day]
        if _evs and _ekey(_evs[0]) not in _pinned:
            _lead = _sp.day_lead(_book, _evs[0].get("date"), _evs, current=_evs[0], confirmed=_sp_conf)
            if _lead is not _evs[0]:
                events_by_day[_day] = [_lead] + [e for e in _evs if e is not _lead]
                print(f"  [specials] {_day}: '{_lead.get('name')}' leads")
        for _e in events_by_day[_day]:
            _e["_badge"] = _sp.badge(_book, _e)   # "One night only", "Every Friday": printed on the slide
        if events_by_day[_day] and not _sp.relevant(events_by_day[_day][0]):
            events_by_day[_day][0]["_no_pick"] = True   # a casino DJ is listed, never boxed as the day's pick

    # Generate carousel images
    print("\nGenerating carousel images...")
    try:
        from content.image_maker import create_carousel, save_carousel
        logo_path = config.LOGO_PATH if os.path.exists(config.LOGO_PATH) else None
        images = create_carousel(
            category_events, post_type, date_range, logo_path,
            events_by_day=events_by_day,
            featured_event=_preselected_eotw,
            featured_events=_eotw_list,
        )
        output_dir = os.path.join(config.DATA_DIR, "posts", week_key)
        os.makedirs(output_dir, exist_ok=True)
        image_paths = save_carousel(images, output_dir, f"{post_type}_")
        print(f"Generated {len(image_paths)} carousel slides")
        # Sanity check: alert if any day slide appears blank (0 events)
        blank_days = [d for d in days_of_week if not events_by_day[d]]
        if blank_days:
            print(f"NOTE: Blank slides for days with no events: {', '.join(blank_days)}")

        # ── Emit slide manifest (exactly what each slide shows) for preflight ──
        try:
            from content.image_maker import _flamingo_score as _flscore
        except Exception:
            _flscore = lambda e: 0
        def _featured_for_day(day):
            evs = [e for e in events_by_day.get(day, [])]
            # Mirror image_maker: promote any EOTW for this day to the front.
            for feat in reversed(_eotw_list or []):
                hit = [e for e in evs if e.get("name") == feat.get("name")
                       and e.get("date") == feat.get("date")]
                if hit:
                    evs = [hit[0]] + [e for e in evs if e is not hit[0]]
            return evs[:3]
        def _slim(e):
            return {
                "name": e.get("name", ""), "date": e.get("date", ""),
                "time": e.get("time", ""), "venue": e.get("venue", ""),
                "source": e.get("source", ""), "url": e.get("url", ""),
                "description": e.get("description", ""),
                "website_description": e.get("website_description", ""),
                # THE FIELD THAT ACTUALLY RENDERS ON THE SLIDE (added 2026-09-07).
                # content/image_maker.py draws `slide_description or description`,
                # but _slim never copied slide_description, so the manifest
                # preflight validates showed an empty slot and preflight fell back
                # to judging the RAW scraped `description`. That is wrong in both
                # directions: it flags raw ticketing chrome that never renders, and
                # it cannot see a bad slide_description that does. Carry it.
                "slide_description": e.get("slide_description", ""),
                "flamingo": _flscore(e),
                "badge": e.get("_badge", ""),
                "never_feature": bool(e.get("never_feature")),
                "lgbtq_relevant": bool(e.get("lgbtq_relevant")),
                # carry the voice-pass provenance so preflight + the newsletter can
                # see whether a slide's copy went through the LLM voice pass.
                "voice_passed": bool(e.get("voice_passed")),
                "voice_source": e.get("voice_source", ""),
            }
        manifest = {
            "week_key": week_key,
            "post_type": post_type,
            "date_range": date_range,
            "eotw": [_slim(e) for e in (_eotw_list or [])],
            "manual_eotw_keys": [m for m in []],  # filled below
            "featured_by_day": {d: [_slim(e) for e in _featured_for_day(d)] for d in days_of_week},
            "all_shown": [_slim(e) for d in days_of_week for e in events_by_day.get(d, [])],
            "slide_count": len(image_paths),
        }
        try:
            from eotw_selector import load_manual_eotw
            manifest["manual_eotw_keys"] = load_manual_eotw(week_key)
        except Exception:
            pass
        with open(os.path.join(output_dir, "slide_manifest.json"), "w", encoding="utf-8") as _mf:
            json.dump(manifest, _mf, indent=2, ensure_ascii=False)
        print(f"Wrote slide_manifest.json ({len(manifest['all_shown'])} shown events)")
    except Exception as e:
        print(f"Image generation failed: {e}")
        image_paths = []

    # Save the post content
    post_data = {
        "week": week_key,
        "post_type": post_type,
        "date_range": date_range,
        "caption": caption,
        "image_paths": image_paths,
        "events_count": len(events),
        "generated_at": datetime.now().isoformat(),
    }

    post_file = os.path.join(config.DATA_DIR, "posts", week_key, f"{post_type}_post.json")
    os.makedirs(os.path.dirname(post_file), exist_ok=True)
    with open(post_file, "w") as f:
        json.dump(post_data, f, indent=2)

    print(f"\nPost content saved to {post_file}")
    # Encode-safe preview: Windows cp1252 consoles crash on emoji (rainbow, etc.).
    _preview = f"\n--- CAPTION PREVIEW ---\n{caption[:500]}..."
    try:
        print(_preview)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((_preview + "\n").encode("utf-8", "replace"))

    # FINAL DECK REVIEW (the owner 2026-07-09): the last set of eyes on the
    # finished deck — no cancelled events, no double events, no recurring
    # filler over available one-offs, best-pick audit (deterministic rules +
    # LLM editor per day). Persists final_review.json in the week's post dir;
    # preflight_post.py re-runs the rule layer and reads the LLM findings, so
    # a deck that failed its final review cannot post. Never crashes generation.
    try:
        from tools.final_deck_review import run_for_week as _final_review
        _final_review(week_key, use_llm=True)
    except Exception as _e:
        print(f"[final] deck review failed to run: {_e}")

    return post_data


def cmd_post(post_type):
    """Post to Instagram."""
    print("=" * 50)
    print(f"POSTING {post_type.upper()} TO INSTAGRAM")
    print("=" * 50)

    week_key = config.current_week_key()
    post_file = os.path.join(config.DATA_DIR, "posts", week_key, f"{post_type}_post.json")

    if not os.path.exists(post_file):
        print(f"No post content found. Run 'py main.py generate' first.")
        return False

    with open(post_file, "r") as f:
        post_data = json.load(f)

    if not config.META_ACCESS_TOKEN or not config.META_IG_USER_ID:
        print("ERROR: Meta API credentials not configured.")
        print("Set META_ACCESS_TOKEN and META_IG_USER_ID environment variables.")
        return False

    # Humanize: random delay before posting (1-5 minutes)
    delay = random.randint(60, 300)
    print(f"Humanization delay: waiting {delay} seconds...")
    time.sleep(delay)

    try:
        from posting.instagram import post_carousel, humanize_caption
        caption = humanize_caption(post_data["caption"])
        image_paths = post_data["image_paths"]

        if not image_paths:
            print("No images to post.")
            return False

        result = post_carousel(
            image_paths, caption,
            config.META_ACCESS_TOKEN, config.META_IG_USER_ID
        )
        print(f"Posted successfully! Media ID: {result.get('id', 'unknown')}")

        # Log the post
        from self_improve.engagement_tracker import log_post
        log_post(
            post_id=result.get("id", ""),
            post_type=post_type,
            events_featured=post_data["events_count"],
            caption_style="carousel",
        )
        return True
    except Exception as e:
        print(f"Posting failed: {e}")
        return False


def cmd_update_blog():
    """Update the blog with current events."""
    print("=" * 50)
    print("UPDATING BLOG")
    print("=" * 50)

    # HONEST NO-OP (2026-07-11): the old `from blog.update_blog import update_blog`
    # never resolved (docs/ is not a package), so this step SILENTLY did nothing.
    # On inspection the legacy renderer docs/update_blog.py is architecturally stale
    # anyway: it reads `{week}.json` (the pipeline now writes `{week}_all.json`) and
    # expects an old categorized-dict format with per-event `category` fields that no
    # longer exists, so it would render an empty blog. The live blog is maintained by
    # tools/elevate_blog.py and the scheduled Wednesday blog task. Rather than
    # resurrect dead code or fail silently, report clearly and skip.
    print("[blog] Skipped: the legacy docs/update_blog.py index renderer is stale "
          "(expects an old data format the pipeline no longer produces). The live "
          "blog is handled by tools/elevate_blog.py + the Wednesday blog task.")
    return True


def cmd_discover():
    """Discover new event sources."""
    print("=" * 50)
    print("DISCOVERING NEW SOURCES")
    print("=" * 50)

    try:
        from self_improve.source_discovery import discover_new_sources
        new_sources = discover_new_sources()
        if new_sources:
            print(f"\nFound {len(new_sources)} new potential sources:")
            for src in new_sources:
                print(f"  - {src}")
        else:
            print("No new sources found.")
    except Exception as e:
        print(f"Source discovery failed: {e}")


def cmd_report():
    """Generate engagement report."""
    print("=" * 50)
    print("ENGAGEMENT REPORT")
    print("=" * 50)

    try:
        from self_improve.engagement_tracker import get_weekly_report
        report = get_weekly_report()
        print(report)
    except Exception as e:
        print(f"Report generation failed: {e}")


def cmd_full_run():
    """Run the complete weekly pipeline."""
    print("*" * 60)
    print("  TULSA GAYS - FULL WEEKLY RUN")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("*" * 60)

    # Step 1: Scrape
    cmd_scrape()

    # Step 2: Verify (runs after scrape, before any slide generation)
    # Exits with code 1 on hard failures, auto-fixes WARN issues in the JSON
    cmd_verify()

    # Step 3: Generate weekday content
    cmd_generate("weekday")

    # Step 4: Generate weekend content
    cmd_generate("weekend")

    # Step 5: Update blog
    cmd_update_blog()

    # Step 6: Discover new sources
    cmd_discover()

    print("\n" + "=" * 60)
    print("FULL RUN COMPLETE")
    print("Posts are ready. Use 'py main.py post-weekday' or 'post-weekend' to publish.")
    print("=" * 60)


def cmd_post_hhhh():
    """Post a caption (and optional images) to the HHHH Facebook Page.

    Usage:
        py main.py post-hhhh "caption text"
        py main.py post-hhhh "caption text" path/to/img1.jpg path/to/img2.jpg
    """
    from posting.facebook import post_to_hhhh, FacebookPostError

    if len(sys.argv) < 3:
        print("Usage: py main.py post-hhhh <caption> [image_path ...]")
        sys.exit(1)

    caption = sys.argv[2]
    image_paths = sys.argv[3:] or None

    if not config.HHHH_PAGE_ID or not config.HHHH_PAGE_ACCESS_TOKEN:
        print("ERROR: HHHH_PAGE_ID and HHHH_PAGE_ACCESS_TOKEN must be set in .env")
        sys.exit(1)

    try:
        result = post_to_hhhh(caption, image_paths=image_paths)
    except FacebookPostError as exc:
        print(f"HHHH post failed: {exc}")
        sys.exit(1)

    print(f"Posted to HHHH Page. Response: {result}")


def cmd_test():
    """Test run - scrape and generate without posting."""
    print("*" * 60)
    print("  TULSA GAYS - TEST RUN (no posting)")
    print("*" * 60)

    cmd_scrape()
    cmd_generate("weekday")
    cmd_generate("weekend")
    print("\nTest run complete! Check data/posts/ for generated content.")


def _categorize_events(events):
    """Simple event categorization fallback."""
    categories = {"featured": [], "community": [], "arts": [], "nightlife": []}
    for event in events:
        source = event.get("source", "").lower()
        priority = event.get("priority", 3)
        if "homo_hotel" in source:
            categories["featured"].append(event)
        elif source in ("okeq", "all_souls", "church_restoration"):
            categories["community"].append(event)
        elif "twisted" in source:
            categories["arts"].append(event)
        elif priority <= 2:
            categories["community"].append(event)
        else:
            categories["nightlife"].append(event)
    return categories


def _fallback_caption(events, post_type, date_range):
    """The caption when the writer itself crashed: this week's real events in the slides' own copy."""
    from content.caption_voice import fallback_caption
    monday = datetime.now().date() - timedelta(days=datetime.now().weekday())
    week = {(monday + timedelta(days=n)).isoformat() for n in range(7)}
    picks = [e for e in events if str(e.get("date"))[:10] in week and not e.get("never_feature")
             and not e.get("hide_from_site")]
    tags = random.sample(config.HASHTAGS, min(10, len(config.HASHTAGS)))
    return fallback_caption(picks, " ".join(tags))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1].lower().replace("_", "-")
    commands = {
        "scrape": cmd_scrape,
        "verify": lambda: cmd_verify(sys.argv[2] if len(sys.argv) > 2 else None),
        "generate": lambda: cmd_generate(sys.argv[2] if len(sys.argv) > 2 else "weekday"),
        "generate-all": lambda: cmd_generate("all"),
        "post-weekday": lambda: cmd_post("weekday"),
        "post-weekend": lambda: cmd_post("weekend"),
        "post-hhhh": cmd_post_hhhh,
        "update-blog": cmd_update_blog,
        "discover": cmd_discover,
        "report": cmd_report,
        "full-run": cmd_full_run,
        "test": cmd_test,
    }

    if command in commands:
        commands[command]()
    else:
        print(f"Unknown command: {command}")
        print(__doc__)
        sys.exit(1)
