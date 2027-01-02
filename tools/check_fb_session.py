"""Check and refresh the saved Facebook session before Monday's scrape.

Run this Sunday night (or any time) to verify the session is still valid.
If valid: refreshes the saved cookies so the 90-day expiry resets.
If expired: exits with code 1 so the caller knows to alert the owner.

Usage:
    python tools/check_fb_session.py
Exit codes:
    0 -- session valid and refreshed
    1 -- session expired or missing (needs manual re-login)
    2 -- playwright not installed
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

SESSION_FILE = os.path.join(config.DATA_DIR, "fb_session.json")

# --- SECOND STORE (added 2026-09-04) -------------------------------------
# TulsaGays has TWO independent Facebook sessions and this script historically
# only knew about one, so a green verdict here could co-exist with a completely
# dead group blast:
#   * fb_session.json  (Playwright storage_state) -- event SCRAPER + page posting
#   * data/fb_auto_profile (persistent Chrome profile) -- GROUP blast
#     (tools/group_session.py), re-authed with tools/fb_profile_login.py
# Root cause of gap G646's week: the group profile was logged out for weeks while
# this checker reported only on the storage_state half, and its remediation line
# sent the reader to fb_login.py, which does not touch the group profile at all.
PROFILE_COOKIES = os.path.join(
    config.DATA_DIR, "fb_auto_profile", "Default", "Network", "Cookies"
)


def check_group_profile():
    """Health of the store the group blast actually uses.

    Since 2026-10-22 the group blast (tools/group_session.py) loads THIS file,
    data/fb_session.json, instead of the persistent data/fb_auto_profile, whose
    cookies depended on DPAPI and were lost on every Chrome exit while DPAPI was
    broken (10/7-10/21; ~/.claude/drafts/security/dpapi-2026-10-22.md). So the
    group half is healthy exactly when this store holds c_user + xs; main()'s
    live check below then proves the session itself.

    Returns (ok: bool, detail: str). Never raises.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from tools.group_session import STATE_PATH, state_path
        if os.path.abspath(str(STATE_PATH)) == os.path.abspath(SESSION_FILE):
            return (bool(state_path()),
                    "group blast shares data/fb_session.json"
                    + ("" if state_path() else " -- no c_user/xs saved; run tools/fb_profile_login.py"))
    except Exception:
        pass
    return check_legacy_profile()


def check_legacy_profile():
    """Read the old group-blast Chrome profile's cookie jar directly.

    Returns (ok: bool, detail: str). Never raises -- a store we cannot read is
    reported as unknown rather than silently passing.
    """
    import shutil
    import sqlite3
    import tempfile

    if not os.path.exists(PROFILE_COOKIES):
        return False, f"no cookie store at {PROFILE_COOKIES}"
    tmp = os.path.join(tempfile.gettempdir(), "tg_fb_profile_cookies.db")
    try:
        shutil.copy(PROFILE_COOKIES, tmp)
    except PermissionError:
        return False, ("cookie store is LOCKED -- Chrome is still running on this "
                       "profile. Cookies only flush on a clean exit, so close that "
                       "window before trusting any verdict here.")
    except Exception as exc:
        return False, f"could not read cookie store: {exc}"
    try:
        con = sqlite3.connect(tmp)
        names = {
            r[0] for r in con.execute(
                "select name from cookies where host_key like '%facebook%'"
            )
        }
        con.close()
    except Exception as exc:
        return False, f"could not query cookie store: {exc}"
    if "c_user" in names and "xs" in names:
        return True, "c_user + xs present"
    missing = [n for n in ("c_user", "xs") if n not in names]
    return False, f"missing {', '.join(missing)} -- re-run tools/fb_profile_login.py"


def heal_scraper_from_profile(p):
    """Re-seed fb_session.json from the live group-blast profile.

    Added 2026-10-15: both stores are the same Facebook account, so one login in
    tools/fb_profile_login.py can feed both. Before this, a dead scraper store sent
    the owner to fb_login.py for a SECOND manual login even while the profile was live.
    Returns True only when the exported state carries c_user + xs. Never raises.
    """
    try:
        ctx = p.chromium.launch_persistent_context(
            os.path.join(config.DATA_DIR, "fb_auto_profile"),
            channel="chrome", headless=True, viewport={"width": 1280, "height": 900},
        )
    except Exception as exc:
        print(f"heal skipped: profile unavailable ({str(exc)[:80]})")
        return False
    try:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.facebook.com/", timeout=30000, wait_until="domcontentloaded")
        import time as _t
        _t.sleep(4)
        names = {c["name"] for c in ctx.cookies("https://www.facebook.com")}
        if "c_user" in names and "xs" in names:
            ctx.storage_state(path=SESSION_FILE)
            return True
        return False
    except Exception as exc:
        print(f"heal failed: {str(exc)[:80]}")
        return False
    finally:
        try:
            ctx.close()
        except Exception:
            pass


LOGIN_MARKERS = [
    'id="loginbutton"',
    'name="login"',
    "log in to facebook",
    "you must log in",
    '"loginform"',
]


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("ERROR: playwright not installed.")
        print("Run: pip install playwright && playwright install chromium")
        sys.exit(2)

    group_ok, group_detail = check_group_profile()
    print(f"[group blast  ] data/fb_session.json: "
          f"{'OK' if group_ok else 'DEAD'} ({group_detail})")
    from scraper.facebook_events import pause
    if pause() == "rest":   # every visit keeps Facebook's "going too fast" going; the saved cookies say enough for a day or two (2027-01-02)
        print("NOT OPENED: Facebook told this login to slow down. The saved login is " + ("complete." if group_ok else "NOT complete."))
        sys.exit(0 if group_ok else 1)
    print("[scraper/page ] data/fb_session.json: checking...")

    if not os.path.exists(SESSION_FILE):
        print(f"No session file at {SESSION_FILE}")
        if group_ok:
            with sync_playwright() as p:
                if heal_scraper_from_profile(p):
                    print("HEALED: scraper/page store seeded from the live group profile.")
        if not os.path.exists(SESSION_FILE):
            print("Run tools/fb_profile_login.py (one login feeds both stores).")
            sys.exit(1)

    print(f"Checking FB session: {SESSION_FILE}")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        context = browser.new_context(
            storage_state=SESSION_FILE,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/134.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )
        page = context.new_page()

        try:
            page.goto("https://www.facebook.com/", timeout=20000, wait_until="domcontentloaded")
            import time as _t
            _t.sleep(3)
            html = page.content()
        except Exception as e:
            # 2026-12-14: a page that will not load is an error (exit 2), not an expired login.
            # Exiting 1 here filed a "re-login to Facebook" card for the owner on a 03:06 network
            # timeout while the session was valid all along.
            print(f"ERROR: Could not load facebook.com: {e}")
            browser.close()
            sys.exit(2)

        sample = html[:5000].lower()
        marker_hit = any(m in sample for m in LOGIN_MARKERS)

        # AUTHORITATIVE CHECK (added 2026-09-04): the c_user cookie is Facebook's own
        # "you are logged in as this user ID" cookie. Its absence is definitive proof
        # of no active session, regardless of what the logged-out homepage's HTML
        # happens to contain. The 5 hardcoded LOGIN_MARKERS string-matched the *page*
        # and false-positived "valid" on a session that had already lost its c_user/xs
        # cookies (Facebook silently changed the logged-out markup so none of the 5
        # strings appeared). Found via a raw cookie audit that directly contradicted
        # this script's own "Session valid" verdict on 2026-09-04 -- see
        # blocker_evidence.py receipt tulsagays-fb-reauth.
        cookies = context.cookies()
        has_login_cookie = any(
            c.get("name") == "c_user" and ".facebook.com" in c.get("domain", "")
            for c in cookies
        )
        expired = marker_hit or not has_login_cookie

        if expired:
            reason = "Facebook showed a login wall" if marker_hit else "no c_user auth cookie present"
            print(f"SESSION EXPIRED (scraper/page store) -- {reason}.")
            browser.close()
            if group_ok and heal_scraper_from_profile(p):
                print("HEALED: scraper/page store re-seeded from the live group "
                      "profile (no second login needed).")
                print("OVERALL: PASS -- both Facebook stores are live.")
                sys.exit(0)
            print("Re-run: python tools/fb_profile_login.py (ONE login feeds both "
                  "stores; the next run of this checker re-seeds fb_session.json "
                  "from it, so fb_login.py is no longer needed)")
            sys.exit(1)

        # Session is valid -- save refreshed cookies
        context.storage_state(path=SESSION_FILE)
        print("Scraper/page session valid. Cookies refreshed successfully.")
        browser.close()
        if not group_ok:
            # Do NOT exit 0 here. A green scraper session with a dead group
            # profile is exactly the state that let the Monday group blast go
            # dark for weeks while this script reported success.
            print("OVERALL: FAIL -- group blast profile is dead "
                  "(re-run python tools/fb_profile_login.py)")
            sys.exit(1)
        print("OVERALL: PASS -- both Facebook stores are live.")
        sys.exit(0)


if __name__ == "__main__":
    main()
