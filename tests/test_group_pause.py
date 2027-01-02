"""Facebook says "You're Temporarily Blocked ... going too fast": the group posts stop at the first refusal and the rest wait, and the event
reader, which uses the same login, rests with them. Offline.

python tests/test_group_pause.py   exit 0 = all right
"""
import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "posting")]
import group_blast as gb  # noqa: E402
import playwright.sync_api as PW  # noqa: E402
from tools import group_session as GS  # noqa: E402


class Answer:
    def __init__(self, body):
        self.url, self.body = "https://www.facebook.com/ajax/bootloader-endpoint/", body

    def text(self):
        if self.body is None:
            raise RuntimeError("the answer is no longer there")
        return self.body


REFUSED = Answer('for (;;);{"__ar":1,"error":3252001,"errorSummary":"You\\u2019re Temporarily Blocked","errorDescription":{}}')
FINE = Answer('{"data":{"text":"a post about being Temporarily Blocked"}}')


class Page:
    """Enough of a browser page for run(): it only listens and says who is signed in."""
    def on(self, event, f): self.heard = f
    def goto(self, *a, **k): pass
    def locator(self, *a): return type("L", (), {"count": lambda s: 0})()
    def set_default_timeout(self, *a): pass
    set_default_navigation_timeout = set_default_timeout
    screenshot = goto


def blast(refused_at, acting=True):
    """(groups tried, groups in the ledger, what was printed) when Facebook refuses from the given group on."""
    page, tried, book = Page(), [], []
    ctx = type("C", (), {"new_page": lambda s: page, "cookies": lambda s: [{"name": "c_user"}]})()

    def post(p, g, images):
        tried.append(g["name"])
        p.heard(FINE)
        if refused_at is not None and len(tried) > refused_at:
            p.heard(REFUSED)
            return {"name": g["name"], "id": g["id"], "status": "error", "error": "composer not found"}
        return {"name": g["name"], "id": g["id"], "status": "error" if g["name"] == "G1" else "posted"}

    def switch(p):
        if not acting:
            p.heard(REFUSED)
        return acting

    fake = {"_ensure_pw": lambda: None, "_gate": lambda x: None, "_switch_to_page": switch, "_post_to_group": post, "PACE_SECONDS": 0,
            "build_group_caption": lambda w: "x", "_recent_posts_by_group": lambda: {}, "get_post_targets": lambda: [{"name": f"G{i}", "id": str(i), "type": "x"} for i in range(5)],
            "_write_ledger": lambda w, h, r: book.append(list(r)) or "ledger", "Path": lambda *a: type("P", (), {"exists": lambda s: True})()}
    keep = {k: getattr(gb, k) for k in fake}, PW.sync_playwright, GS.open_context, GS.state_path
    for k, v in fake.items():
        setattr(gb, k, v)
    PW.sync_playwright = lambda: contextlib.nullcontext(None)
    GS.open_context, GS.state_path = (lambda pw, headless=True: (type("B", (), {"close": lambda s: None})(), ctx)), lambda: "x"
    said = io.StringIO()
    try:
        with contextlib.redirect_stdout(said):
            gb.run(week="2027-W01")
    except SystemExit as e:
        said.write(str(e))
    finally:
        for k, v in keep[0].items():
            setattr(gb, k, v)
        PW.sync_playwright, GS.open_context, GS.state_path = keep[1:]
    return tried, [r["name"] for r in (book or [[]])[-1]], said.getvalue()


def read(how, blocked_at=None):
    """(pages opened, pauses between them, browser started, what the pause book heard) for one reading of Facebook's event pages."""
    from scraper import facebook_events as fe
    opened, slept, started, told = [], [], [], []

    def page_text(self, url, always_include):
        opened.append(url)
        if blocked_at is not None and len(opened) > blocked_at:
            told.append("blocked")
            raise fe.TooFast("too fast")
        return []
    fake = {"_start_browser": lambda s: started.append(1) or setattr(s, "_context", type("C", (), {"storage_state": lambda *a, **k: None, "close": lambda *a: None})()),
            "_stop_browser": lambda s: None, "_scrape_search_page": page_text}
    keep, keep_fn = {k: getattr(fe.FacebookEventsScraper, k) for k in fake}, (fe.pause, fe.time.sleep)
    for k, v in fake.items():
        setattr(fe.FacebookEventsScraper, k, v)
    fe.pause, fe.time.sleep = (lambda: how), slept.append
    try:
        fe.FacebookEventsScraper().safe_scrape()
    finally:
        for k, v in keep.items():
            setattr(fe.FacebookEventsScraper, k, v)
        fe.pause, fe.time.sleep = keep_fn
    return opened, slept, bool(started), told


def look(group_ok):
    """(exit code, what it said) of the daily login check while the login rests; starting a browser would raise."""
    from scraper import facebook_events as fe
    from tools import check_fb_session as CS
    keep, said = (fe.pause, CS.check_group_profile, PW.sync_playwright, GS.state_path), io.StringIO()
    fe.pause, CS.check_group_profile, PW.sync_playwright, GS.state_path = (lambda: "rest"), (lambda: (group_ok, "x")), None, (lambda: "x")
    try:
        with contextlib.redirect_stdout(said):
            CS.main()
    except SystemExit as e:
        return e.code, said.getvalue(), GS._visit(5, True), GS.last_error
    finally:
        fe.pause, CS.check_group_profile, PW.sync_playwright, GS.state_path = keep
    return None, said.getvalue(), None, ""


from scraper import facebook_events as FE  # noqa: E402
whole, torn = look(True), look(False)
rest, slow, quiet, hit = read("rest"), read("slow"), read(""), read("", blocked_at=3)
all_, some, none = blast(None), blast(2), blast(None, acting=False)
checks = [
    ("the refusal is recognized, a post that talks about one is not", gb.told_to_stop([FINE, REFUSED]) and not gb.told_to_stop([FINE, Answer(None)])),
    ("a quiet day tries every group, and one group's own failure stops nothing", all_[0] == ["G0", "G1", "G2", "G3", "G4"] and "TOO FAST" not in all_[2]),
    ("refused at the third group: it stops there and says how many wait", some[0] == ["G0", "G1", "G2"] and "TOO FAST" in some[2] and "3 groups wait" in some[2]),
    ("the two before it stay in the ledger, so the next run skips what was posted", some[1] == ["G0", "G1", "G2"]),
    ("refused before the first group: no group is tried", none[0] == [] and "TOO FAST" in none[2] and "5 groups wait" in none[2]),
    ("the event reader opens nothing while the login rests", rest == ([], [], False, [])),
    ("the day after, it reads the queer searches and the venues' pages, with air between them",
     slow[0] == [u for u, _ in FE.SEARCH_URLS[:6]] + FE.PAGE_URLS and len(slow[1]) == len(slow[0]) and min(slow[1]) >= 6),
    ("on any other day it reads everything", len(quiet[0]) == len(FE.SEARCH_URLS) + len(FE.PAGE_URLS) + len(FE.GROUP_URLS) and quiet[1] == []),
    ("and it stops at the first refusal", len(hit[0]) == 4 and hit[3] == ["blocked"]),
    ("the login check judges the saved login without opening Facebook while it rests", whole[:2] == (0, whole[1]) and "NOT OPENED" in whole[1] and torn[0] == 1),
    ("keeping it warm waits too, and says why instead of calling it a logout", whole[2] is False and whole[3].startswith("not opened")),
]
for name, ok in checks:
    print("ok  " if ok else "FAIL", name)
sys.exit(0 if all(ok for _, ok in checks) else 1)
