#!/usr/bin/env python
"""Liveness check for the Instagram/Facebook AUTOMATION PROFILE session.

Why this exists (2026-09-02, tulsagays-campus-sources-verify):
    @tcc_pride returned 0 events and 0 happened to be the correct answer that
    week, so nothing looked wrong. It was luck. All three Instagram tiers were
    dead, and an in-week event would have returned 0 too. The web-session tier
    failed because `data/fb_auto_profile`'s cookie jar was COMPLETELY EMPTY
    (0 cookies), and no health check in the repo looked at it, so the outage was
    invisible for an unknown stretch.

    `tools/check_fb_session.py` does NOT cover this. That checks
    `data/fb_session.json`, the Playwright storage_state used for FB page/group
    SCRAPING. This checks the persistent real-Chrome profile that
    `scraper/instagram_web.py` (IG tier 3) and `posting/group_blast.py` (the FB
    group blast) both drive. Two different credentials, and conflating them is
    the trap [[feedback_tulsagays_fb_group_reauth]] warns about.

Reads the profile's cookie sqlite directly. Does NOT launch a browser, so it is
safe inside a scheduled run (scheduled tasks are barred from opening windows)
and cannot fight another process for the profile lock.

Exit codes:  0 = session present   1 = session missing/expired   2 = probe error

Run:  python tools/check_ig_profile_session.py [--json] [--selftest]
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PROFILE = REPO / "data" / "fb_auto_profile"
COOKIE_DB = PROFILE / "Default" / "Network" / "Cookies"
# 2026-10-22: instagram_web.py and group_blast.py no longer drive the persistent
# profile. Both load data/fb_session.json (Playwright storage_state) via
# tools/group_session.py, because the profile's cookies depended on DPAPI and were
# lost on every Chrome exit while DPAPI was broken (10/7-10/21). probe() with no
# argument therefore checks that store. The sqlite path stays for an explicit
# cookie-DB argument (the selftest's synthetic jars).
STATE = REPO / "data" / "fb_session.json"

# ds_user_id is the cookie scraper/instagram_web.py itself gates on; c_user is
# the Facebook equivalent the group blast needs. Track both, because the
# 2026-09-02 failure took out BOTH at once and only IG was noticed.
# 2026-12-26: Instagram leaves ds_user_id behind when it signs a browser out, so that cookie said OK while the page
# showed the login chooser. sessionid is the one that goes away.
REQUIRED = {"instagram": "sessionid", "facebook": "c_user"}
FIX = "python tools/ig_profile_login.py"


def probe_state(state_path: Path = STATE) -> dict:
    """Verdict for the storage_state store the automation actually uses. Never raises."""
    out = {"ok": False, "profile": str(state_path), "total_cookies": 0,
           "sites": {}, "detail": "", "fix": FIX}
    try:
        cookies = json.loads(Path(state_path).read_text(encoding="utf-8")).get("cookies", [])
    except FileNotFoundError:
        out["detail"] = f"no saved session at {state_path}"
        return out
    except Exception as e:                       # noqa: BLE001 - never break a run
        out["detail"] = f"probe error: {e}"
        out["error"] = True
        return out
    out["total_cookies"] = len(cookies)
    now = time.time()
    for site, cookie in REQUIRED.items():
        host = [c for c in cookies if site in c.get("domain", "")]
        out.setdefault("host_cookie_counts", {})[site] = len(host)
        hit = [c for c in host if c.get("name") == cookie and c.get("value")]
        if not hit:
            out["sites"][site] = (f"MISSING({cookie}); {len(host)} other {site} cookie(s) present"
                                  if host else f"MISSING({cookie}); no {site} cookies at all")
        elif all(0 < c.get("expires", -1) < now for c in hit):
            out["sites"][site] = f"EXPIRED({cookie})"
        else:
            out["sites"][site] = "present"
    return _finish(out)


def _finish(out: dict) -> dict:
    if out["total_cookies"] == 0:
        out["detail"] = ("cookie jar is EMPTY (0 cookies) - both the Instagram "
                         "web-session tier and the FB group blast are dark")
        return out
    bad = [s for s, v in out["sites"].items() if v != "present"]
    if bad and out["total_cookies"]:
        good = [s for s, v in out["sites"].items() if v == "present"]
        if good:
            # Built-in control: another site authenticating from the SAME jar proves
            # the store, the read and the decrypt path are all fine, so the
            # failure is that one site's auth, not the mechanism.
            out["control"] = (f"CONTROL: {', '.join(sorted(good))} IS authenticated from this "
                              f"same store, so the store is healthy; the gap is "
                              f"{', '.join(sorted(bad))} auth specifically.")
    if bad:
        out["detail"] = "no valid session for: " + ", ".join(sorted(bad))
        return out
    out["ok"] = True
    out["detail"] = "instagram + facebook sessions present"
    return out


def probe(cookie_db: Path = None) -> dict:
    """Return a verdict dict. Never raises. No argument = the live storage_state store."""
    if cookie_db is None:
        return probe_state(STATE)
    out = {"ok": False, "profile": str(PROFILE), "total_cookies": 0,
           "sites": {}, "detail": "", "fix": FIX}
    if not cookie_db.exists():
        out["detail"] = f"no cookie DB at {cookie_db}"
        return out
    tmp = Path(tempfile.gettempdir()) / f"ig_profile_ck_{os.getpid()}.db"
    try:
        # Copy first: Chrome holds a lock, and we must never write to the real jar.
        # RETRY THE COPY (2026-09-09). On Windows a RUNNING Chrome can hold
        # Default\Network\Cookies exclusively, so shutil.copy raises
        # PermissionError - and that landed in the generic handler below as
        # "probe error: [Errno 13] Permission denied", which scraper_health_check
        # then wrote verbatim into blocked_on_william.json as a login the owner had
        # to perform. He had that false blocker on his plate from 2026-09-02 to
        # 2026-09-09 while the Instagram session was in fact ALIVE the whole time
        # (verified: 11 instagram cookies, sessionid present, page HTML reports
        # class "logged-in"). A transient lock is a RETRY, never a credential
        # problem, and it must never be reported as one.
        last_err = None
        for attempt in range(4):
            try:
                shutil.copy(cookie_db, tmp)
                last_err = None
                break
            except (PermissionError, OSError) as e:
                last_err = e
                time.sleep(1.5)
        if last_err is not None:
            out["detail"] = (
                "profile BUSY: Chrome is running and holding the cookie DB "
                f"({type(last_err).__name__}). This says nothing about the "
                "session - re-run when the automation profile is idle. NOT a "
                "login problem, so do not route it to the owner.")
            out["busy"] = True
            return out
        con = sqlite3.connect(str(tmp))
        try:
            out["total_cookies"] = con.execute(
                "SELECT COUNT(*) FROM cookies").fetchone()[0]
            now_us = int((time.time() + 11644473600) * 1_000_000)  # Chrome epoch
            for site, cookie in REQUIRED.items():
                row = con.execute(
                    "SELECT expires_utc FROM cookies "
                    "WHERE host_key LIKE ? AND name = ? "
                    "ORDER BY expires_utc DESC LIMIT 1",
                    (f"%{site}%", cookie)).fetchone()
                # Count every cookie for the host too. A bare "MISSING" reads as
                # "no cookies at all for this site", which sends the next reader
                # hunting a broken profile. On 2026-09-08 instagram showed MISSING
                # while the jar held 5 live instagram.com cookies - all pre-login
                # device cookies (csrftoken, datr, ig_did, mid, wd) with the auth
                # cookie absent. Naming the cookie makes that distinction obvious.
                host_n = con.execute(
                    "SELECT COUNT(*) FROM cookies WHERE host_key LIKE ?",
                    (f"%{site}%",)).fetchone()[0]
                out.setdefault("host_cookie_counts", {})[site] = host_n
                if not row:
                    out["sites"][site] = (
                        f"MISSING({cookie}); {host_n} other {site} cookie(s) present"
                        if host_n else f"MISSING({cookie}); no {site} cookies at all")
                elif row[0] and row[0] < now_us:
                    out["sites"][site] = f"EXPIRED({cookie})"
                else:
                    out["sites"][site] = "present"
        finally:
            con.close()
    except Exception as e:                       # noqa: BLE001 - never break a run
        out["detail"] = f"probe error: {e}"
        out["error"] = True
        return out
    finally:
        tmp.unlink(missing_ok=True)
    return _finish(out)


def _selftest() -> int:
    """Prove BOTH directions against synthetic jars, per house convention."""
    import datetime
    ok = True
    d = Path(tempfile.mkdtemp())

    def build(rows):
        p = d / f"ck{len(list(d.iterdir()))}.db"
        con = sqlite3.connect(str(p))
        con.execute("CREATE TABLE cookies (host_key TEXT, name TEXT, "
                    "expires_utc INTEGER)")
        con.executemany("INSERT INTO cookies VALUES (?,?,?)", rows)
        con.commit()
        con.close()
        return p

    future = int((time.time() + 86400 * 30 + 11644473600) * 1_000_000)
    past = int((time.time() - 86400 + 11644473600) * 1_000_000)

    # 1. The real 2026-09-02 failure: an existing but empty jar.
    v = probe(build([]))
    ok &= (not v["ok"] and "EMPTY" in v["detail"])
    print(f"  empty jar            -> ok={v['ok']} :: {v['detail'][:60]}")

    # 2. Healthy: both sessions present and unexpired.
    v = probe(build([(".instagram.com", "sessionid", future),
                     (".facebook.com", "c_user", future)]))
    ok &= v["ok"]
    print(f"  both present         -> ok={v['ok']} :: {v['detail'][:60]}")

    # 3. IG alive, FB gone - the blast breaks while scraping still works.
    v = probe(build([(".instagram.com", "sessionid", future),
                     (".instagram.com", "csrftoken", future)]))
    ok &= (not v["ok"] and "facebook" in v["detail"])
    print(f"  facebook missing     -> ok={v['ok']} :: {v['detail'][:60]}")

    # 4. Cookies exist but are expired - must NOT read as healthy.
    v = probe(build([(".instagram.com", "sessionid", past),
                     (".facebook.com", "c_user", past)]))
    ok &= (not v["ok"] and "instagram" in v["detail"])
    print(f"  expired              -> ok={v['ok']} :: {v['detail'][:60]}")

    # 5. Missing file is an honest failure, never a pass.
    v = probe(d / "nope.db")
    ok &= (not v["ok"])
    print(f"  no db                -> ok={v['ok']} :: {v['detail'][:60]}")

    # 6-7. The storage_state store (the default since 2026-10-22), both directions.
    exp = time.time() + 86400 * 30
    st = d / "state.json"
    st.write_text(json.dumps({"cookies": [
        {"name": "sessionid", "value": "1", "domain": ".instagram.com", "expires": exp},
        {"name": "c_user", "value": "1", "domain": ".facebook.com", "expires": exp}]}), encoding="utf-8")
    v = probe_state(st)
    ok &= v["ok"]
    print(f"  state both present   -> ok={v['ok']} :: {v['detail'][:60]}")
    st.write_text(json.dumps({"cookies": [
        {"name": "sessionid", "value": "1", "domain": ".instagram.com", "expires": exp},
        {"name": "datr", "value": "1", "domain": ".facebook.com", "expires": exp}]}), encoding="utf-8")
    v = probe_state(st)
    ok &= (not v["ok"] and "facebook" in v["detail"])
    print(f"  state fb missing     -> ok={v['ok']} :: {v['detail'][:60]}")

    shutil.rmtree(d, ignore_errors=True)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return _selftest()

    v = probe()
    if a.json:
        print(json.dumps(v, indent=2))
    else:
        state = "OK" if v["ok"] else "BLOCKED"
        print(f"[ig-profile-session] {state}: {v['detail']}")
        print(f"  profile: {v['profile']}")
        print(f"  cookies: {v['total_cookies']} total  sites: {v['sites']}")
        if not v["ok"]:
            print(f"  FIX (the owner's hands, it is a login): {v['fix']}")
            if "instagram" in str(v.get("detail", "")):
                # 2026-09-08: an IG security alert fired for a "new login" from this machine
                # (Windows/Chrome, Puerto Vallarta) while THIS profile still had no session.
                # The login had gone into the real Chrome "Default" profile, which held a live
                # sessionid + ds_user_id, so the automation stayed dead and it looked like the
                # login had simply failed. Check that before asking him to log in again.
                for _l in (
                    "  NOTE: a login can land in the WRONG Chrome profile and look like a failure here.",
                    "        Before asking him again, check whether a real Chrome profile already has one:",
                    "          %LOCALAPPDATA%/Google/Chrome/User Data/<profile>/Network/Cookies",
                    "          select name from cookies where host_key like '%instagram.com%';",
                    "        sessionid + ds_user_id there = he DID log in, just not into this",
                    "        automation profile. Re-run the fix against THIS profile path.",
                ):
                    print(_l)
            print("  Affects: instagram_orgs tier 3 (@tcc_pride and every IG-only "
                  "org) AND posting/group_blast.py")
    if v.get("error"):
        return 2
    return 0 if v["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
