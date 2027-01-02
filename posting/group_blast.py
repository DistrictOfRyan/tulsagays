"""Self-driving Facebook GROUP blaster for the Tulsa Gays weekly carousel.

Posts the weekly group caption (tools.group_caption) into every group in the
curated registry (tools.fb_groups) AS the Tulsa Gays Page -- never a personal
account. Meta's Graph API can't post to groups (publish_to_groups deprecated
2024), so this drives the FB web UI via Playwright using a saved login.

WHY THIS IS SAFE (anonymity is the #1 rule):
  Before EVERY post, the script confirms the composer is acting as "Tulsa Gays".
  If it can't confirm, it SKIPS that group rather than risk a personal-account
  post. It also re-runs the page "Switch Now" step at startup.

One-time setup (on the machine that will run the blast):
    pip install playwright && playwright install chromium
    python -m posting.group_blast --setup        # headed login, saves auth

Weekly use:
    python -m posting.group_blast --dry-run       # plan + caption, no FB
    python -m posting.group_blast                  # live blast (headless)
    python -m posting.group_blast --headed         # live, visible (debug)
    python -m posting.group_blast --list           # dump joined groups

Outputs a ledger: data/posts/<week>/group_blast_results.json
Cooldown: a group posted within COOLDOWN_DAYS (from any prior ledger) is skipped.
"""

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.fb_groups import (  # noqa: E402
    FB_PAGE_URL, get_post_targets, get_group_url,
)
from tools.group_caption import build_group_caption, _current_week  # noqa: E402

AUTH_PATH = ROOT / "data" / "fb_group_auth.json"
COOLDOWN_DAYS = 5
PACE_SECONDS = 25          # gap between posts (spam-safety)
PAGE_NAME = "Tulsa Gays"
# Every status that means we clicked Post in that group. All of them put the group on
# cooldown, so a rerun can never post the same deck into it twice (W38 went out twice).
POSTED_STATUSES = ("live", "pending", "submitted", "removed", "declined")
CONFIRM_WINDOW_MIN = 30
# A content-view entry reads "Tulsa Gays | posted to | <group> | 13 minutes ago | ...".
# Older entries render an obfuscated timestamp, so only a fresh post matches.
# 2026-12-28: the label grew a short form and a link ("24m, 24 minutes ago, view post"), so this matched nothing
# and every live post since W50 was logged only as "submitted". Both wordings match now.
_FRESH_ENTRY = re.compile(r"posted to \| [^|]+\| (?:[^,|]{1,12}, )?(just now|a minute ago|"
                          r"(\d+) (seconds?|secs?|minutes?|mins?) ago)(?:, view post)? \|")


def _gate(image_paths) -> None:
    """HARD graphic gate (the owner 2026-06-21). Refuse to blast tofu / blank /
    broken slides into any group. Run ONCE up front: if the 9 slides are broken,
    abort the whole blast before touching a single group. Fail-CLOSED on a real
    block (raises); fail-OPEN if the gate tooling is unavailable."""
    if not image_paths:
        return
    try:
        from tools.preflight_image import gate_images
    except Exception:
        try:
            from preflight_image import gate_images
        except Exception as e:
            print(f"[gate] WARNING: image preflight unavailable ({e}) - blasting ungated")
            return
    gate_images([str(p) for p in image_paths])


# ───────────────────────── auth / ledger helpers ──────────────────────────
def _ensure_pw():
    try:
        from playwright.sync_api import sync_playwright  # noqa
    except ImportError:
        raise SystemExit("pip install playwright && playwright install chromium")


def setup_auth():
    # 2026-06-26: The old Playwright-Chromium login here was a TRAP. Google blocks
    # sign-in inside an automation-controlled browser at the verification step, so
    # this flow could NEVER complete (the owner re-ran it ~30 times, hours each, same
    # Google block every time). Worse: the blast uses the durable REAL-Chrome
    # persistent profile (data/fb_auto_profile) whenever it exists, and IGNORES the
    # storage_state this used to write - so even a "successful" --setup did nothing.
    # The ONLY method that works is logging into the dedicated profile with REAL
    # Chrome (Google trusts it; login persists for months). So --setup now just runs
    # tools/fb_profile_login.py. See memory: feedback_tulsagays_fb_group_reauth.
    import subprocess
    script = ROOT / "tools" / "fb_profile_login.py"
    print("[--setup] Using the REAL-Chrome profile login (the only method that works).")
    print("Playwright-Chromium login is disabled: Google blocks automation browsers.")
    return subprocess.call([sys.executable, str(script)])


def _recent_posts_by_group():
    """group_id -> latest ISO datetime we successfully posted (any prior ledger)."""
    seen = {}
    for ledger in (ROOT / "data" / "posts").glob("*/group_blast_results.json"):
        try:
            data = json.loads(ledger.read_text(encoding="utf-8"))
        except Exception:
            continue
        for r in data.get("results", []):
            if r.get("status") in POSTED_STATUSES:
                gid, ts = r.get("id"), r.get("at")
                if gid and ts and (gid not in seen or ts > seen[gid]):
                    seen[gid] = ts
    return seen


def _write_ledger(week, header: dict, results: list):
    """Write data/posts/<week>/group_blast_results.json, MERGING with what is
    already there. A straggler pass used to overwrite the week's ledger with only
    its own results, erasing pass 1's live/pending groups and with them the
    cooldown that stops a third run from posting the deck again (2026-09-15)."""
    ledger = ROOT / "data" / "posts" / week / "group_blast_results.json"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    merged = {}
    try:
        for r in json.loads(ledger.read_text(encoding="utf-8")).get("results", []):
            if r.get("id"):
                merged[r["id"]] = r
    except Exception:
        pass
    for r in results:
        prev = merged.get(r.get("id"))
        # Never let a later error/skip entry hide an earlier post.
        if prev and prev.get("status") in POSTED_STATUSES and r.get("status") not in POSTED_STATUSES:
            continue
        merged[r.get("id")] = r
    body = dict(header)
    body["results"] = list(merged.values())
    try:
        ledger.write_text(json.dumps(body, indent=2), encoding="utf-8")
    except Exception:
        pass
    return ledger


def _on_cooldown(group, recent, now):
    ts = recent.get(group["id"])
    if not ts:
        return False
    try:
        last = datetime.fromisoformat(ts)
    except ValueError:
        return False
    return (now - last) < timedelta(days=COOLDOWN_DAYS)


# ───────────────────────── browser actions ────────────────────────────────
def _acting_as_page(page) -> bool:
    """True if the session is currently acting as the Tulsa Gays Page. Checked on
    the HOME page, whose menu shows 'Professional dashboard'/'Meta Business Suite'
    + the page name ONLY when acting as a managed Page (verified 2026-06-23)."""
    try:
        page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        body = page.inner_text("body", timeout=8000).lower()
    except Exception:
        return False
    # 2026-10-27: FB renamed the Page menu item "Professional dashboard" to "Business
    # dashboard", so a successful switch still read as a failure. The feed composer
    # prompt names who is posting and never appears in the switcher preview, so it is
    # the stronger signal; the dashboard labels stay as the fallback.
    name = PAGE_NAME.lower()
    if re.search(rf"what['’]s on your mind, {re.escape(name)}(?!\s*\w)", body):  # and not a longer name that starts the same
        return True
    return (name in body
            and any(m in body for m in ("professional dashboard", "business dashboard",
                                        "meta business suite")))


def _pick_profile(page) -> bool:
    """In the open account menu, click the row that is exactly this Page.

    2026-12-30: the menu lists only the two Pages used last and keeps the rest behind "See all profiles". A Page made that
    evening pushed another one off the short list, and the switch then found nothing to click. The full list labels its rows
    "<Page>" or "<Page>, 2 notifications"."""
    exact = re.compile(rf"^(Switch to )?{re.escape(PAGE_NAME)}(, \d+ notifications?(, currently selected)?)?$")
    for step in ("short list", "full list"):
        if step == "full list":
            try:
                page.get_by_text("See all profiles", exact=True).first.click(timeout=4000)
                page.wait_for_timeout(2500)
            except Exception:
                return False
        for row in page.locator('[role="dialog"] [aria-label]').all():
            try:
                if exact.match(row.get_attribute("aria-label") or "") and row.is_visible():
                    row.scroll_into_view_if_needed(timeout=3000)
                    row.click(timeout=4000)
                    return True
            except Exception:
                continue
    return False


def _switch_to_page(page):
    """Make the session act as the Tulsa Gays Page via the ACCOUNT SWITCHER.

    2026-06-29 ROOT-CAUSE FIX: the old FB_PAGE_URL 'Switch Now' method silently
    failed and left the session acting as the HHHH page ('Tulsa's Homosexual Hotel
    Happy Hour, Inc.'), so EVERY group skipped on the per-group anonymity guard
    ('not acting as Page') and 0/17 landed for weeks. The account that owns this
    profile manages several pages (Tulsa Gays, HHHH, Lexington Gays...) and was
    defaulting to HHHH. The reliable switch is: open the avatar 'Select profile'
    panel and click the exact 'Tulsa Gays' row. Verified the group composer then
    posts AS 'Tulsa Gays'. The per-group _composer_is_page check stays the real
    guard.
    """
    def _do_switch():
        try:
            page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            # 2026-10-27: FB relabelled the avatar button "Account, your profile" (role=
            # button) and moved "Your profile" onto an inner <svg>. The two exact-match
            # selectors below then matched nothing, the switcher never opened, and the
            # blast aborted on the anonymity guard for W42-W44 (0 of 17 groups). The
            # persistent profile it used before 10/22 already acted as a Page, which hid
            # the stale selectors. Prefix match first, legacy labels kept as fallbacks.
            for sel in ('div[role="button"][aria-label^="Account"]',
                        '[aria-label="Your profile"]',
                        'div[aria-label="Your profile"]', 'div[aria-label="Account"]'):
                try:
                    page.locator(sel).first.click(timeout=4000); break
                except Exception:
                    continue
            page.wait_for_timeout(2000)
            clicked = _pick_profile(page)
            if not clicked:  # a menu labelled some new way: the row whose words are exactly the Page's name
                try:
                    page.locator('[role="dialog"]').get_by_text(PAGE_NAME, exact=True).first.click(timeout=3000)
                    clicked = True
                except Exception:
                    pass
            page.wait_for_timeout(5000)
            # FB sometimes shows a "Switch to <Page>?" confirm.
            for sel in ('div[role="button"]:has-text("Switch")', 'span:has-text("Switch Now")'):
                try:
                    b = page.locator(sel).first
                    if b.count() and b.is_visible():
                        b.click(timeout=3000); page.wait_for_timeout(3000); break
                except Exception:
                    continue
            return clicked
        except Exception:
            return False

    # The account-switcher is authoritative — always run it (the persistent profile
    # tends to default back to HHHH). _acting_as_page can false-positive (the name
    # appears in the switcher preview), so we don't trust it to skip the switch.
    _do_switch()
    return _acting_as_page(page)


def _confirm_outcome(page, url):
    """Where did the post we just submitted land? Reads the Page's own content views
    for the group (they list only Tulsa Gays' posts, newest first) and returns
    live / pending / removed / declined for the first view whose newest entry is fresh,
    or None when no view shows it.

    2026-10-27: the old check called a post "live" whenever the page said "Comment as
    Tulsa Gays", which shows under EVERY post in a group feed while acting as the Page.
    W44 logged 8 live; these views showed 5 published, 2 pending, and Okie Gays had
    removed its post within minutes."""
    base = url.rstrip("/")
    for view, status in (("my_posted_content", "live"), ("my_pending_content", "pending"),
                         ("my_removed_content", "removed"), ("my_declined_content", "declined")):
        try:
            page.goto(f"{base}/{view}", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(4000)
            main = page.locator('div[role="main"]')
            txt = (main.first if main.count() else page.locator("body")).inner_text(timeout=6000)
        except Exception:
            continue
        m = _FRESH_ENTRY.search(txt.replace("\n", " | ").lower())
        if m and (not m.group(2) or m.group(3).startswith("sec")
                  or int(m.group(2)) <= CONFIRM_WINDOW_MIN):
            return status
    return None


def _composer_is_page(page) -> bool:
    """True only if the open Create-post dialog is posting AS the Tulsa Gays Page."""
    try:
        dlg = page.locator('div[role="dialog"]').filter(has_text="Create post").first
        txt = dlg.inner_text(timeout=4000)
    except Exception:
        return False
    return PAGE_NAME.lower() in txt.lower()


def _post_to_group(page, group, image_paths):
    """Upload the weekly carousel GRAPHICS (the 9 slides) to one group AS the
    Tulsa Gays Page. GRAPHICS ONLY — never a text/caption post (the owner's hard
    rule, 2026-06-15). Every Playwright op is bounded so a single group can never
    silently wedge the whole run. Returns a result dict."""
    url = get_group_url(group)
    res = {"name": group["name"], "id": group["id"], "url": url}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2500)

        # Open composer. Groups vary in the entry label ("Write something",
        # "Discuss something", "Start a discussion", "Anonymous post"...) and the
        # entry can load off-screen, so scroll to top first. (2026-06-29: the bare
        # 3-selector list missed 2 groups with "composer not found".)
        _COMPOSER_OPENERS = (
            'div[role="button"]:has-text("Write something")',
            'span:has-text("Write something")',
            'div[role="button"]:has-text("Discuss something")',
            'span:has-text("Discuss something")',
            'div[role="button"]:has-text("Start a discussion")',
            'div[role="button"]:has-text("Create post")',
            'div[role="button"]:has-text("Anonymous post")',
        )
        try:
            page.keyboard.press("Home")
        except Exception:
            pass
        opened = False
        for sel in _COMPOSER_OPENERS:
            try:
                loc = page.locator(sel).first
                loc.scroll_into_view_if_needed(timeout=3000)
                loc.click(timeout=4000)
                opened = True
                break
            except Exception:
                continue
        if not opened:
            # Distinguish a real failure from an ADMIN-APPROVAL group that is at its
            # pending-content limit: FB hides the composer once your queued posts hit
            # the cap, so prior weeks' carousels are already submitted and just await
            # the group's admins. That is not our bug and not fixable from here.
            try:
                _b = page.inner_text("body", timeout=4000).lower()
            except Exception:
                _b = ""
            if "limit for pending content" in _b or ("pending admin approval" in _b):
                res["status"] = "pending"
                res["error"] = "admin-approval group at pending limit (prior posts awaiting their admins)"
            else:
                res["status"] = "error"; res["error"] = "composer not found"
            return res
        page.wait_for_timeout(1500)

        # ANONYMITY GATE: must be acting as the Page, else SKIP (never expose the owner).
        # Recovery: if the per-group navigation dropped the Page context, re-switch
        # to the Page once and reopen before giving up (transient identity loss).
        if not _composer_is_page(page):
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
            _switch_to_page(page)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2000)
            except Exception:
                pass
            reopened = False
            for sel in _COMPOSER_OPENERS:
                try:
                    page.locator(sel).first.click(timeout=4000); reopened = True; break
                except Exception:
                    continue
            page.wait_for_timeout(1500)
            if not (reopened and _composer_is_page(page)):
                try:
                    page.keyboard.press("Escape")
                except Exception:
                    pass
                res["status"] = "skipped"; res["error"] = "not acting as Page (anonymity guard)"
                return res

        # GRAPHICS ONLY: reveal the photo input (click Photo/video), then push the
        # 9 slide files onto the hidden <input type=file>. No caption is typed.
        for sel in ('div[aria-label="Photo/video"]',
                    'div[role="button"]:has-text("Photo/video")',
                    'div[aria-label*="Photo"][role="button"]'):
            try:
                page.locator(sel).first.click(timeout=4000)
                break
            except Exception:
                continue
        page.wait_for_timeout(1200)
        uploaded = False
        for sel in ('div[role="dialog"] input[type="file"][accept*="image"]',
                    'div[role="dialog"] input[type="file"]',
                    'input[type="file"][accept*="image"]',
                    'input[type="file"]'):
            try:
                page.locator(sel).first.set_input_files(image_paths, timeout=8000)
                uploaded = True
                break
            except Exception:
                continue
        if not uploaded:
            res["status"] = "error"; res["error"] = "photo input not found (graphics upload failed)"; return res

        # Wait (bounded) for the slide thumbnails to finish processing.
        try:
            page.wait_for_selector(
                'div[role="dialog"] img[src*="scontent"], div[role="dialog"] img[src^="blob:"]',
                timeout=25000)
        except Exception:
            pass
        page.wait_for_timeout(4000)

        # Submit the graphics-only post.
        submitted = False
        for sel in ('div[role="dialog"] div[aria-label="Post"]',
                    'div[aria-label="Post"][role="button"]'):
            try:
                page.locator(sel).first.click(timeout=5000)
                submitted = True
                break
            except Exception:
                continue
        if not submitted:
            res["status"] = "error"; res["error"] = "Post button not found"; return res
        submitted_at = time.monotonic()

        # Verify outcome: the Page's own content views are authoritative; the
        # composer's "pending" notice is the fallback. "submitted" = Post was clicked
        # but no view shows the post (still on cooldown, never counted as landed).
        page.wait_for_timeout(5000)
        try:
            body = page.inner_text("body", timeout=5000).lower()
        except Exception:
            body = ""
        dialog_pending = "your post is pending" in body or "awaiting admin approval" in body
        res["status"] = _confirm_outcome(page, url) or ("pending" if dialog_pending else "submitted")
        res["_since_submit"] = time.monotonic() - submitted_at
        return res
    except Exception as e:
        res["status"] = "error"; res["error"] = str(e)[:200]
        return res


# 2027-01-01: Facebook answered every click with "You're Temporarily Blocked ... going too fast" (error 3252001) and showed nothing on
# the page. Each further try keeps such a block going, so the run stops at the first one and the groups left over wait for a later run.
BLOCKED = re.compile(r'"error":3252001\b|"errorSummary":"[^"]*Temporarily Blocked')
ANSWERS = []   # what Facebook answered this group's own requests; only read when the group failed


def told_to_stop(answers=None) -> bool:
    for r in ANSWERS if answers is None else answers:
        try:
            if BLOCKED.search(r.text()):
                return True
        except Exception:  # the answer is no longer there
            continue
    return False


# ───────────────────────── orchestration ──────────────────────────────────
def run(dry_run=False, headed=False, week=None):
    week = week or _current_week()
    caption = build_group_caption(week)
    # GRAPHICS ONLY (the owner's hard rule, 2026-06-15): the group post is the 9
    # carousel slides, never a text/caption post. Validate they exist up front.
    post_dir = ROOT / "data" / "posts" / week
    image_paths = [str(post_dir / f"all__{i:02d}.png") for i in range(1, 10)]
    missing = [p for p in image_paths if not Path(p).exists()]
    if missing and not dry_run:
        raise SystemExit(f"GRAPHICS MISSING: {len(missing)}/9 slides not in {post_dir} "
                         f"— generate the carousel before blasting.")
    if not dry_run:
        _gate(image_paths)  # abort the whole blast if any slide is tofu/broken
    targets = get_post_targets()
    now = datetime.now(timezone.utc)
    recent = _recent_posts_by_group()

    plan, skipped_cd = [], []
    for g in targets:
        (skipped_cd if _on_cooldown(g, recent, now) else plan).append(g)

    print(f"=== Tulsa Gays group blast :: {week} ===")
    print(f"caption: {len(caption)} chars | targets: {len(targets)} | "
          f"to post: {len(plan)} | on cooldown: {len(skipped_cd)}\n")
    for g in plan:
        print(f"  POST  [{g['type']:9}] {g['name']}")
    for g in skipped_cd:
        print(f"  SKIP  (cooldown) {g['name']}")

    if dry_run:
        print("\n--- caption preview ---")
        sys.stdout.buffer.write((caption + "\n").encode("utf-8", "replace"))
        return {"week": week, "dry_run": True, "planned": [g["name"] for g in plan]}

    _ensure_pw()
    from playwright.sync_api import sync_playwright
    from tools.group_session import open_context, state_path
    if not state_path():
        raise SystemExit("No FB session saved in data/fb_session.json. One-time login: "
                         "python tools/fb_profile_login.py")

    results = []
    with sync_playwright() as pw:
        # 2026-10-22: real Chrome, in-memory context, loaded from data/fb_session.json
        # (the store the scraper/page posting/keepalive share). The old persistent
        # profile (data/fb_auto_profile) depended on DPAPI to keep its cookies and
        # lost the login on every Chrome exit while DPAPI was broken (10/7-10/21).
        # Nothing is saved back after the blast: the run switches to "acting as the
        # Page", and that switch must not leak into the shared store.
        b, ctx = open_context(pw, headless=not headed)
        page = ctx.new_page()
        ANSWERS.clear()
        page.on("response", lambda r: ANSWERS.append(r) if "/ajax/" in r.url or "graphql" in r.url else None)

        # AUTH PRE-CHECK: detect an expired session up front and fail LOUDLY,
        # instead of silently erroring "composer not found" on all 17 groups
        # (which is exactly how the 2026-06-08 silent failure looked). Writes a
        # flag the Monday agent / keepalive read to alert the owner for re-auth.
        page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
        _names = {c["name"] for c in ctx.cookies()}
        _login_form = False
        try:
            _login_form = page.locator('input[name="email"]').count() > 0
        except Exception:
            pass
        if "c_user" not in _names or _login_form:
            b.close()
            try:
                (ROOT / "data" / "GROUP_AUTH_DEAD.flag").write_text(
                    datetime.now(timezone.utc).isoformat(), encoding="utf-8")
            except Exception:
                pass
            raise SystemExit(
                "AUTH_DEAD: Facebook group session is logged out — 0 groups posted. "
                "Re-auth (2 min): python tools/fb_profile_login.py  "
                "(REAL Chrome — Google trusts it; do NOT use capture_group_auth.py, "
                "its Chrome-for-Testing browser is blocked at Google login).")

        acting = _switch_to_page(page)
        if not acting and told_to_stop():
            b.close()
            raise SystemExit(f"TOO FAST: Facebook paused this login before the first group. {len(plan)} groups wait for a later run.")
        if not acting:
            # Keep what FB showed: W42-W44 died here with nothing on disk, and the
            # cause (renamed FB menu labels) took a separate debugging session to find.
            shot = post_dir / "group_blast_switch_fail.png"
            try:
                page.screenshot(path=str(shot))
            except Exception:
                shot = "none"
            b.close()
            raise SystemExit("Could not confirm 'acting as Tulsa Gays Page'. "
                             "Aborting (anonymity guard). If FB is logged in, its menu labels "
                             f"changed: check _switch_to_page/_acting_as_page. Screenshot: {shot}")
        print(f"\n[ok] acting as {PAGE_NAME}\n")

        # Bounded ops so a single group can never wedge the whole run (the
        # recurring silent 15-min hang). Plus a hard wall-clock cap on the loop.
        page.set_default_timeout(20000)
        page.set_default_navigation_timeout(35000)
        loop_deadline = time.monotonic() + 1200   # 20 min hard cap (fits all ~17 groups in one pass; still bounded so it can never silently hang)

        for i, g in enumerate(plan):
            if time.monotonic() > loop_deadline:
                print("  [aborted]  10-min wall-clock cap hit — stopping (no silent hang)")
                results.append({"name": g["name"], "id": g["id"], "status": "error",
                                "error": "run wall-clock cap hit before this group",
                                "at": datetime.now(timezone.utc).isoformat()})
                break
            ANSWERS.clear()
            r = _post_to_group(page, g, image_paths)
            since_submit = r.pop("_since_submit", 0)
            r["at"] = datetime.now(timezone.utc).isoformat()
            results.append(r)
            # Record each group the moment it posts (2026-09-15). The ledger was
            # written only after the loop, so W38's first blast, which never
            # reached that line, left no cooldown trace and a rerun posted the
            # deck a second time into all 14 groups.
            _write_ledger(week, {"week": week, "ran_at": now.isoformat(), "page": PAGE_NAME,
                                 "partial": True}, results)
            print(f"  [{r['status']:9}] {g['name']}"
                  + (f"  ({r.get('error')})" if r.get("error") else ""))
            if r["status"] == "error" and told_to_stop():
                print(f"TOO FAST: Facebook paused this login at '{g['name']}'. {len(plan) - i} groups wait for a later run.")
                break
            if i < len(plan) - 1:
                # spam-safe pacing between Post clicks; outcome checks count toward it
                time.sleep(max(0, PACE_SECONDS - since_submit))
        b.close()

    out = {
        "week": week,
        "ran_at": now.isoformat(),
        "page": PAGE_NAME,
        "counts": {s: sum(1 for r in results if r["status"] == s)
                   for s in {r["status"] for r in results}},
        "skipped_cooldown": [g["name"] for g in skipped_cd],
        "results": results,
    }
    ledger = _write_ledger(week, {k: v for k, v in out.items() if k != "results"}, results)
    print(f"\nledger -> {ledger}")
    print(f"counts: {out['counts']}")
    return out


def list_joined(headed=False):
    """Discovery helper: dump the Page's joined groups (id :: name)."""
    _ensure_pw()
    from playwright.sync_api import sync_playwright
    from tools.group_session import open_context, state_path
    if not state_path():
        raise SystemExit("No FB session. One-time login: python tools/fb_profile_login.py")
    with sync_playwright() as pw:
        b, ctx = open_context(pw, headless=not headed)
        page = ctx.new_page()
        _switch_to_page(page)
        page.goto("https://www.facebook.com/groups/joins/", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        rows = page.eval_on_selector_all(
            'a[href*="/groups/"]',
            """els => {
                const seen=new Set(), out=[];
                for (const a of els){
                  const m=a.href.match(/groups\\/([^/?]+)/); if(!m) continue;
                  const id=m[1];
                  if(['joins','feed','discover','create','category'].includes(id)) continue;
                  const name=(a.textContent||'').trim().slice(0,50);
                  if(!name||name.length<3||seen.has(id)) continue;
                  seen.add(id); out.push(id+' :: '+name);
                }
                return out;
            }""")
        b.close()
    for r in rows:
        print(r)
    print(f"\n{len(rows)} groups")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--week")
    a = ap.parse_args()
    if a.setup:
        setup_auth()
    elif a.list:
        list_joined(headed=a.headed)
    else:
        run(dry_run=a.dry_run, headed=a.headed, week=a.week)
