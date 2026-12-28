"""Does every holiday look on Tulsa Gays match the date it is shown on? No network, nothing posted.

  python tests/holiday/check_season.py

2026-12-28: "the Tulsa gays and stuff is still using the Christmas thing but it's after Christmas". The stories for
Dec 26 and 27 had ornaments and snow because one day was drawn with its whole week's theme. This walks four years of
days, checks each theme against dates worked out here (not read from the theme file), checks the weekly rule at the
edges, and proves the story, the day slides and the weekend cover really ask for the day's own theme."""
import os
import re
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
for k in ("TULSAGAYS_HOLIDAY_DATE", "TULSAGAYS_HOLIDAY"):
    os.environ.pop(k, None)
from content import holiday_theme as ht  # noqa: E402

bad = []
key = lambda t: (t or {}).get("key")  # noqa: E731


def want(d):
    nov1 = date(d.year, 11, 1)
    thanks = nov1 + timedelta(days=(3 - nov1.weekday()) % 7 + 21)
    md = (d.month, d.day)
    if md >= (12, 26) or md <= (1, 3):
        return "new_year"
    if thanks + timedelta(days=4) <= d <= date(d.year, 12, 25):
        return "holidays"
    if nov1 <= d <= thanks + timedelta(days=3):
        return "friendsgiving"
    if d.month == 10:
        return "halloween"
    if (7, 1) <= md <= (7, 5):
        return "independence_day"
    if d.month == 6:
        return "pride"
    if (2, 1) <= md <= (2, 14):
        return "valentines"
    return None


# 1. every day for four years: a story and that day's slide
names, d = {}, date(2026, 1, 1)
while d < date(2030, 1, 1):
    ht.set_active_day(d)
    story = key(ht.theme_on())
    ht.set_active_week(d)
    slide = key(ht.slide_theme(d))
    for what, got in (("story", story), ("slide", slide), ("on", key(ht.theme_on(d)))):
        if got != want(d):
            bad.append(f"{what} for {d}: {got}, the calendar says {want(d)}")
    names[want(d)] = names.get(want(d), 0) + 1
    d += timedelta(days=1)
ht.set_active_week(None)

# 2. a deck drawn before its week starts still goes by the week it is about
ht.set_active_week(date(2027, 1, 4))
for wd in range(7):
    if ht.slide_theme(date(2026, 12, 28) + timedelta(days=wd)):
        bad.append(f"next week's deck picked up this week's theme on weekday {wd}")
ht.set_active_week(None)

# 3. the Monday cover, closing slide and caption, by the week's Thursday
for mon, k in ((date(2026, 11, 23), "friendsgiving"), (date(2026, 11, 30), "holidays"), (date(2026, 12, 21), "holidays"),
               (date(2026, 12, 28), "new_year"), (date(2027, 1, 4), None), (date(2027, 2, 8), "valentines"),
               (date(2027, 2, 15), None), (date(2027, 6, 28), "independence_day"), (date(2027, 7, 5), None),
               (date(2026, 10, 26), "halloween"), (date(2026, 11, 2), "friendsgiving")):
    for day in range(7):
        ht.set_active_week(mon + timedelta(days=day))
        if key(ht.theme_for()) != k:
            bad.append(f"week of {mon}: cover theme {key(ht.theme_for())}, expected {k}")
            break
ht.set_active_week(None)

# 4. the pieces that are about one day ask for that day, and no old month rule is left in the file
src = {f: open(os.path.join(ROOT, f), encoding="utf-8").read() for f in
       ("tools/tonight_story.py", "content/image_maker.py", "tools/weekend_carousel.py", "data/holiday_themes.json")}
if "set_active_week(" in src["tools/tonight_story.py"] or src["tools/tonight_story.py"].count("set_active_day(day)") != 2:
    bad.append("tonight_story.py does not pin the theme to its own day")
if "_ht.slide_theme(_day_date)" not in src["content/image_maker.py"]:
    bad.append("the day slides do not use their own date")
if "_ht.set_active_day(fri)" not in src["tools/weekend_carousel.py"] or "ref=_fri" not in src["tools/weekend_carousel.py"]:
    bad.append("the weekend post does not go by its Friday")
if re.search(r'"(?:months|until_day)"', src["data/holiday_themes.json"]):
    bad.append("a theme still runs by month instead of by date")

for b in bad[:20]:
    print("SEASON", b)
print(f"season check: {sum(names.values())} days walked, {len(bad)} problems |", {str(k): v for k, v in names.items()})
sys.exit(1 if bad else 0)
