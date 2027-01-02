"""One-command verify gate for the TulsaGays pipeline.

  python verify_all.py

Compiles every Python module (syntax gate) and runs the regression suite.
Exit 0 = safe to ship. Exit 1 = something is broken — do NOT push or post.
This is the gate the CI workflow runs on every push (.github/workflows/
pipeline-tests.yml), so a regression in the hardened pipeline can't ship unnoticed.
"""
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}

# Core modules whose syntax must always be valid.
CORE = [
    "config.py", "main.py", "eotw_selector.py", "run_weekly.py", "verify_all.py",
    "content/generator.py", "content/image_maker.py",
    "tools/preflight_post.py", "tools/gen_website_html.py", "tools/postrun_verify.py",
    "tools/clean_event_data.py", "tools/send_newsletter.py", "posting/group_blast.py",
    "tests/test_pipeline.py", "tools/eotw_replay.py",
    "scraper/tz_guard.py", "tools/verify_week_truth.py", "posting/group_retract.py",
    "scraper/eventbrite_meetup.py", "scraper/okeq_calendar.py",
    "tools/schema_fields.py", "tools/directory_schema.py",
    "scraper/base.py", "scraper/manual_input.py",
]

# Fact-accuracy guards (2026-09-15, after W38 shipped a 2025 festival, every
# Meetup time 5h late and Facebook times 1h early). tz_guard's selftest also
# fails if any scraper reintroduces raw ISO time slicing.
SELFTESTS = [
    ("tz_guard selftest", ["scraper/tz_guard.py"]),
    ("verify_week_truth selftest", ["tools/verify_week_truth.py", "--selftest"]),
    ("still_on selftest", ["tools/still_on.py", "--selftest"]),
    # Event of the Week freshness (2026-11-23): weekly shows, repeat series and
    # the same building must not keep taking the hero slot.
    ("eotw_selector selftest", ["eotw_selector.py", "--selftest"]),
    # Scraper health guard (2026-12-01): time budget writes SKIP instead of the
    # nightly task dying at its timeout, the confirm pass re-probes only the
    # regressed sources, and TulsaGo's Elfsight parse still splits name | venue.
    ("scraper_health_check selftest", ["tools/scraper_health_check.py", "--selftest"]),
    # Event schema from the listings' own markup (2026-12-15): same day/time/name or nothing, a listing's
    # price 0 is never free, placeholder and Tulsa Gays organizers dropped, template descriptions refused.
    ("event_ld selftest", ["tools/event_ld.py", "--selftest"]),
    # 2026-12-30: people send a calendar once and we keep reading it. The mail and form reader, the calendar reader, what may go up, and publishing.
    ("email_tips selftest", ["scraper/email_tips.py", "--selftest"]),
    ("calendar_reader selftest", ["scraper/calendar_reader.py", "--selftest"]),
    ("community_sources selftest", ["scraper/community_sources.py", "--selftest"]),
    ("community_local selftest", ["scraper/community_local.py", "--selftest"]),
    ("take_submissions selftest", ["tools/take_submissions.py", "--selftest"]),
    ("submit page check", ["tools/gen_submit_page.py", "--check"]),
    # 2026-12-30: a regular night stays only while its venue announces it, and acting as the Page survives Facebook's short menu.
    ("every_week selftest", ["scraper/every_week.py", "--selftest"]),
    ("recurring_verify selftest", ["scraper/recurring_verify.py", "--selftest"]),
    ("every-week page selftest", ["tools/gen_every_week.py", "--selftest"]),
    ("big dates selftest", ["tools/gen_big_dates.py", "--selftest"]),
    ("next shows selftest", ["tools/next_shows.py", "--selftest"]),
    ("known false selftest", ["tools/known_false.py", "--selftest"]),
    ("no fixed mistake came back", ["tools/known_false.py"]),
    ("owners said so selftest", ["tools/owned_by.py", "--selftest"]),
    ("nobody is called queer-owned without their word", ["tools/owned_by.py"]),
    ("photo credits selftest", ["tools/photo_credits.py", "--selftest"]),
    ("every borrowed photo names its photographer", ["tools/photo_credits.py"]),
    ("article facts selftest", ["tools/article_facts.py", "--selftest"]),
    ("no article without its fact sheet", ["tools/article_facts.py", "--sheets"]),
    ("big dates feed selftest", ["scraper/big_dates.py", "--selftest"]),
    ("one menu on every page", ["tools/site_menu.py", "--check"]),
    ("privacy page, and its link in every footer", ["tools/gen_privacy_page.py", "--check"]),
    ("what people send: events, businesses, deletions", ["scraper/email_tips.py", "--selftest"]),
    ("a way back from an old link", ["tools/gen_lost_page.py", "--check"]),
    ("town_news selftest", ["tools/town_news.py", "--selftest"]),
    # one checked sentence per event, from the event's own page (2026-12-30)
    ("own_page selftest", ["content/own_page.py"]),
    ("own_lines selftest", ["tools/own_lines.py", "--selftest"]),
    ("page switch", ["tests/test_page_switch.py"]),
    ("group posts rest when Facebook says too fast", ["tests/test_group_pause.py"]),
    ("page picks", ["tests/test_page_picks.py"]),
    ("venue_overrides selftest", ["scraper/venue_overrides.py"]),
    ("page deck selftest", ["tools/page_deck.py", "--selftest"]),
    ("venue and group pages selftest", ["tools/gen_org_profiles.py", "--selftest"]),
    ("share cards selftest", ["tools/gen_share_cards.py", "--selftest"]),
    ("a share picture on every page", ["tools/gen_share_cards.py", "--check"]),
    ("saved future events", ["tests/test_upcoming_ledger.py"]),
    ("group confirm", ["tests/test_group_confirm.py"]),
]


def run(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main():
    fails = []
    print("=== verify_all: syntax gate ===")
    present = [m for m in CORE if os.path.exists(os.path.join(ROOT, m))]
    r = run([PY, "-m", "py_compile", *present])
    if r.returncode != 0:
        fails.append("py_compile")
        print(r.stdout + r.stderr)
    else:
        print(f"  [ok] {len(present)} core modules compile")

    # CI runs on a clean checkout. A test that reads an UNTRACKED fixture passes
    # here and fails there: pipeline-tests #74/#75 (2026-09-15) broke because
    # tests/fixtures/tulsa_eagle_ig_captions_2026-09-09.json was never committed
    # while the test that reads it was. Fail locally before that can ship.
    print("=== verify_all: test files tracked by git ===")
    r = run(["git", "ls-files", "--others", "--exclude-standard", "tests"])
    untracked = [l for l in (r.stdout or "").splitlines() if l.strip()]
    if r.returncode == 0 and untracked:
        fails.append("untracked test files")
        print("  [X] untracked files under tests/ (CI will not have them): " + ", ".join(untracked)
              + "\n      git add them, or remove the tests that depend on them.")
    else:
        print("  [ok] every file under tests/ is tracked")

    # The suite and the selftests share nothing, so they run side by side (one after another they took over two minutes).
    pool = ThreadPoolExecutor(6)
    suite = pool.submit(run, [PY, "tests/test_pipeline.py"])
    jobs = [(label, pool.submit(run, [PY, *args])) for label, args in SELFTESTS]

    print("=== verify_all: regression suite ===")
    r = suite.result()
    sys.stdout.write(r.stdout)
    if r.returncode != 0:
        fails.append("test_pipeline")
        sys.stderr.write(r.stderr)

    print("=== verify_all: fact-accuracy guards ===")
    for label, job in jobs:
        r = job.result()
        if r.returncode != 0:
            fails.append(label)
            print(r.stdout[-3000:] + r.stderr[-1000:])
        else:
            print(f"  [ok] {label}")

    print()
    if fails:
        print(f"[X] VERIFY FAILED: {', '.join(fails)} — do not ship.")
        sys.exit(1)
    print("[OK] verify_all green — safe to ship.")
    sys.exit(0)


if __name__ == "__main__":
    main()
