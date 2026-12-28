"""
One-time Facebook login for the TulsaGays automation.

Opens real Google Chrome (plain chrome.exe, not a Playwright browser) on the
dedicated data/fb_auto_profile, at facebook.com/login. the owner logs in with the
account that manages the Tulsa Gays Page. The script then reads the live
session over the DevTools port, proves it in a separate headless browser, saves
it into data/fb_session.json (Facebook cookies only; the Instagram login in that
file is kept), closes the window, and runs the two-round restart test.

WHY (2026-10-22): this used to leave the login inside the persistent profile and
let the group blast reuse the profile. Chrome seals that profile's cookies with
DPAPI, and while DPAPI was broken (10/7-10/21) every Chrome exit dropped the
login, so this "one-time" step kept coming back. The jobs now read
data/fb_session.json (tools/group_session.py), which needs no DPAPI.
Root cause: ~/.claude/drafts/security/dpapi-2026-10-22.md

Usage: python tools/fb_profile_login.py [--wait MINUTES]
"""
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
VAULT_SCRIPTS = Path.home() / ".claude" / "scripts"


ROOT = Path(__file__).resolve().parent.parent


def groups_owed(today=None, posts=None):
    """This week's key when the Page post went out but no group got it, else None. Monday to Wednesday only.
    A dead login costs exactly this step, and the poster never comes back to it (2026-12-28)."""
    today = today or date.today()
    if today.weekday() > 2:
        return None
    y, w, _ = today.isocalendar()
    wk = f"{y}-W{w:02d}"
    folder = (posts or ROOT / "data" / "posts") / wk

    def read(name):
        try:
            return json.loads((folder / name).read_text(encoding="utf-8"))
        except Exception:
            return {}
    if read("post_results.json").get("outcome") not in ("OK", "PARTIAL"):
        return None
    counts = read("group_blast_results.json").get("counts") or {}
    return None if any(counts.get(k) for k in ("live", "submitted", "pending")) else wk


def post_missed_groups():
    wk = groups_owed()
    if not wk:
        return
    print(f"This week's group posts were waiting on this login. Posting {wk} to the groups now.", flush=True)
    subprocess.run([sys.executable, "-u", "posting/group_blast.py", "--week", wk], cwd=str(ROOT), timeout=2400)


def main():
    wait = 30
    if "--wait" in sys.argv:
        wait = int(sys.argv[sys.argv.index("--wait") + 1])
    sys.path.insert(0, str(VAULT_SCRIPTS))
    try:
        import storage_session
    except ImportError as e:
        print(f"Cannot load {VAULT_SCRIPTS / 'storage_session.py'}: {e}")
        return 2
    print("Log into Facebook in the Chrome window that opens (the account that manages the Tulsa Gays Page).")
    rc = storage_session.capture("tulsagays-fb", wait_min=wait)
    if rc == 0:
        post_missed_groups()
    return rc


if __name__ == "__main__":
    sys.exit(main())
