"""Replay past weeks through the specials rule (tools/specials.py) and count what must never happen (2026-12-30).

For each week it prints what the Reel would show, what the home page's first rail would show, and what would lead each
day, then counts (a) regular nights shown while a special was free and (b) filler shown as a lead: something neither gay
nor a real citywide event. Both must be 0.

    python tools/replay_specials.py                      the last four weeks
    python tools/replay_specials.py 2026-W50 2026-W51
    python tools/replay_specials.py --data <folder>      read another data folder
Exit 0 when both counts are 0, 1 otherwise.
"""
from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import eotw_selector as ES  # noqa: E402
from tools import specials as S  # noqa: E402


def regular(book, e) -> bool:
    """A night that is on every week, asked without the label: the recurring table, the history, its own words."""
    return bool(ES.is_weekly(e, book.fresh) or book._table(e) == "weekly" or book.every(e))


def replay(week: str, data: Path) -> tuple[int, int]:
    book = S.Book(week, data)
    if not book.rows:
        raise SystemExit(f"replay: no list for {week} in {data}")
    free = S.confirmed_rows(book)
    picks = S.pick(book, confirmed=free)
    reel = picks if len(picks) >= S.FEWEST else []
    print(f"\n=== {week}")
    print(f"Reel: " + ("; ".join(f"{e['name']} [{lab}]" for e, lab in reel) if reel else f"not drawn, only {len(picks)} special(s): post town news"))
    print("Home rail: " + ("; ".join(f"{e['name']} [{lab}]" for e, lab in picks) if picks else "no rail, nothing special this week"))
    weekly = filler = 0
    for e, _ in picks:
        weekly += regular(book, e)
        filler += not S.relevant(e)
    for i in range(7):
        d = book.monday + timedelta(i)
        rows = S.day_order(book, d.isoformat(), confirmed=free)
        if not rows:
            print(f"  {d:%a %d}: no lead")
            continue
        lead = rows[0]
        special = [e for e in rows if book.label(e) and free(e)]
        bad_w = bool(special) and regular(book, lead) and not book.label(lead)
        bad_f = not S.relevant(lead)
        weekly += bad_w
        filler += bad_f
        print(f"  {d:%a %d}: {lead['name'][:60]} [{S.badge(book, lead) or 'no label'}]" + ("  <-- REGULAR NIGHT OVER A SPECIAL" if bad_w else "") + ("  <-- FILLER" if bad_f else ""))
    return weekly, filler


def main() -> int:
    import config
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("weeks", nargs="*")
    ap.add_argument("--data", default=str(S.DATA))
    o = ap.parse_args()
    weeks = o.weeks or [S.week_key(S.monday_of(config.current_week_key()) - timedelta(weeks=k)) for k in (3, 2, 1, 0)]
    weekly = filler = 0
    for w in weeks:
        a, b = replay(w, Path(o.data))
        weekly, filler = weekly + a, filler + b
    print(f"\nreplay: {len(weeks)} weeks, regular nights shown while a special was free: {weekly}, filler leads: {filler}")
    return 1 if weekly or filler else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
