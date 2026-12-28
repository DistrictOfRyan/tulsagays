"""
Daily keepalive for the Facebook group-blast browser session.

Run every day. It loads the saved session headlessly, touches Facebook, and
re-saves the rotated cookies so FB does not expire an idle login. This is what
keeps the Monday group blast working WITHOUT a weekly manual re-login.

If the session is genuinely dead (FB logged it out / password change), it can't
self-heal — only a human login can. In that case it:
  - writes data/GROUP_AUTH_DEAD.flag (group_blast + Monday pre-check read this)
  - appends a one-command re-auth note to pending-william-actions.md, which the
    daily Telegram pusher surfaces to the owner with lead time BEFORE Monday.

Exit 0 = session healthy (refreshed). Exit 3 = dead (human re-auth needed).
Exit 4 = Facebook could not be loaded after 3 tries: the login is unknown, not dead,
so no flag and no re-auth note (2026-12-27 15:00: a network drop filed a false
"login expired" card; the same session was healthy at the next look).
"""
import sys
import time
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import group_session  # noqa: E402
from tools.group_session import refresh, AUTH_PATH  # noqa: E402

TRIES, RETRY_WAIT_S = 3, 20   # 3 x 45s page timeout + 2 waits fits the task's 300s limit

DEAD_FLAG = ROOT / "data" / "GROUP_AUTH_DEAD.flag"
PENDING = Path.home() / ".claude" / "pending-william-actions.md"

REAUTH_NOTE = """
## [{ts}] TulsaGays FB group login expired - 2-min re-auth needed
- The saved Facebook session for the group blast went dead (FB logged it out). The daily keepalive cannot self-heal a true logout.
- Until you re-auth, the Monday carousel will post to FB page + Instagram + website automatically, but NOT to the 11 FB groups.
- FIX (2 min, any time before Monday): run `cd C:\\Users\\willi\\tulsagays && python tools/fb_profile_login.py` and log into Facebook in the Chrome window that opens. The window closes itself once the session is saved to data/fb_session.json and proven headless.
- NOTE (2026-10-22): the old "logged out every ~2 weeks" pattern was DPAPI, not Facebook: the persistent profile lost its cookies on every Chrome exit while Windows could not open its DPAPI keys (10/7-10/21). The session now lives in data/fb_session.json, which needs no DPAPI, so a login only has to happen again if Facebook itself ends the session.
"""


def _flag_dead():
    try:
        DEAD_FLAG.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    except Exception:
        pass
    # Append a re-auth note to pending actions (deduped: skip if a live note exists today)
    try:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        today = datetime.now().strftime("%Y-%m-%d")
        existing = PENDING.read_text(encoding="utf-8") if PENDING.exists() else ""
        if f"TulsaGays FB group login expired" in existing and today in existing:
            return  # already flagged today; don't spam
        with open(PENDING, "a", encoding="utf-8") as f:
            f.write(REAUTH_NOTE.format(ts=ts))
    except Exception as e:
        print(f"[keepalive] could not write pending note: {e}")


def main():
    if not AUTH_PATH.exists():
        print("[keepalive] no saved session (data/fb_session.json) - run tools/fb_profile_login.py once.")
        _flag_dead()
        return 3
    for i in range(TRIES):
        ok = refresh()
        if ok or not group_session.last_error:
            break                       # a real verdict: logged in, or Facebook showed a login page
        print(f"[keepalive] try {i + 1}/{TRIES}: Facebook did not load ({group_session.last_error})")
        if i + 1 < TRIES:
            time.sleep(RETRY_WAIT_S)
    if ok:
        # Session healthy: clear any stale dead-flag.
        if DEAD_FLAG.exists():
            try:
                DEAD_FLAG.unlink()
            except Exception:
                pass
        print(f"[keepalive] session healthy, cookies refreshed ({datetime.now():%Y-%m-%d %H:%M})")
        return 0
    if group_session.last_error:
        print(f"[keepalive] login UNKNOWN, Facebook unreachable: {group_session.last_error}"[:150])
        return 4
    print("[keepalive] session DEAD - human re-auth required")
    _flag_dead()
    return 3


if __name__ == "__main__":
    sys.exit(main())
