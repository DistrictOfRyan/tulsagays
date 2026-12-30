"""The evening picks on December 31, 2026, with that day's real rows: a concert that is not a pick (Randy Rogers Band)
must never sit above the one-night parties. It did, because the sort asked for len(rows) while sorting rows."""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import tonight_story as T  # noqa: E402


def row(name, venue, time, score):
    return {"name": name, "venue": venue, "time": time, "date": "2026-12-31", "_venue": venue, "_t": 0, "_site_score": score}


ROWS = [row("New Year's 2027 at Club Majestic: Dance, Drag, Celebrate", "Club Majestic", "10:00 PM", 5),
        row("Randy Rogers Band @ Regent Bank Amphitheater", "Regent Bank Amphitheater", "8:00 PM", 2),
        row("New Year's Eve Karaoke at Yellow Brick Road", "Yellow Brick Road", "9:00 PM", 5),
        row("Tulsa Eagle NYE Bash", "Tulsa Eagle", "8:00 PM", 5)]


def test_a_row_that_is_not_a_pick_comes_last(tmp_path, monkeypatch):
    day = date(2026, 12, 31)
    folder = tmp_path / "data" / "events"
    folder.mkdir(parents=True)
    (folder / f"{T.week_key(day)}_rendered.json").write_text(json.dumps({"events": ROWS}), encoding="utf-8")
    monkeypatch.setattr(T, "ROOT", tmp_path)
    monkeypatch.setattr(T, "rows_from", lambda d: ([], [dict(r) for r in ROWS], len(ROWS)))
    problems, rows, _ = T.tonight(day)
    assert not problems
    assert rows[-1]["name"].startswith("Randy Rogers"), [r["name"] for r in rows]
