"""The weekly caption, the no-model caption, the newsletter opener and the pre-post block all share one voice.

Replays 2026-12-28, when "so uhh who's free Dec 28 - Jan 03?? new year, who dis" was posted.
Run: python tests/test_caption_voice.py
"""
import json
import os
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from content import caption_voice as cv
from content import generator as gen
from tools import preflight_post as pp

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if not cond else ""))
    if not cond:
        fails.append(name)


check("voice self-test", cv.selftest() == 0)

# the pre-post gate
for bad in cv._BAD:
    errs = []
    pp._check_caption_voice(bad, "all_post.json", cv._WEEK, errs, [])
    check(f"pre-post check blocks {bad[:30]!r}", errs)
errs = []
pp._check_caption_voice(cv._GOOD, "all_post.json", cv._WEEK, errs, [])
check("pre-post check lets the approved caption through", not errs, errs)

# the writer: slang is sent back with reasons, and three misses means the slides' own copy
mon = datetime.now().date() - timedelta(days=datetime.now().weekday())
week = [dict(e, date=(mon + timedelta(days=i * 3)).isoformat(), source="manual", priority=1, lgbtq_relevant=True)
        for i, e in enumerate(cv._WEEK)]
real, asked = gen._call_claude, []


def run(drafts):
    asked.clear()
    it = iter(drafts)

    def fake(prompt):
        asked.append(prompt)
        return next(it, "")
    gen._call_claude = fake
    try:
        return gen.generate_post_caption(week, "all", "this week")["caption"]
    finally:
        gen._call_claude = real


good = cv._GOOD.replace("Three gay bars, one New Year's Eve, and you only have to pick one.", "New Year's at Club Majestic has the big dance floor. Who are you bringing?")
out = run([cv._BAD[0], good])
check("a slangy draft is refused and rewritten", len(asked) == 2 and "Sequins out" in out, out[:80])
check("the rewrite is told what was wrong", "who dis" in asked[1] and "refused" in asked[1])
out = run([cv._BAD[0]] * 5)
check("three misses: built from the slides' copy", len(asked) == 3 and not cv.problems(out, week), cv.problems(out, week))
out = run([])
check("model down: a real caption, never an empty one", "tulsagays.com" in out and not cv.problems(out, week), out[:80])
check("no stock openers left in the writer", not hasattr(gen, "_HOOK_TEMPLATES") and "group chat" not in asked[0])

# posting never edits an approved caption
from posting.instagram import humanize_caption
check("posting leaves the caption alone", all(humanize_caption(cv._GOOD) == cv._GOOD for _ in range(200)))

# the newsletter
from tools import send_newsletter as nl
for wk in ("2026-W53", "2026-W52"):
    if (nl.ROOT / "data" / "posts" / wk / "slide_manifest.json").exists():
        body = nl.build_email(wk)[2]
        first = body.split("<strong>", 1)[1].split("</strong>", 1)[0]
        check(f"newsletter {wk} opens in voice: {first[:60]!r}", not cv.problems(first), cv.problems(first))

print("ALL PASS" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
