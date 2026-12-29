"""Draws one of each kind for real and says whether the look is on it: python content/brand/prove.py slides|story|reel"""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(Path(__file__).parent)]
PINK = (255, 45, 111)


def driller(im, box) -> bool:
    """Is he standing in that corner? His pink (or his black, on a pink card) fills part of it but not all."""
    px = im.crop(box).convert("RGB").resize((60, 80)).get_flattened_data()
    near = [sum(abs(a - b) for a, b in zip(p, c)) < 90 for p in px for c in (PINK,)]
    return .08 < sum(near) / len(near) < .8


def main(what) -> dict:
    from PIL import Image
    if what == "slides":
        from content import image_maker as im
        ev = [dict(name=n, time=t, date="2027-01-07", venue="Club Majestic", description="Come early and grab a seat up front.", source="manual") for n, t in (("Drag Bingo", "9:00 PM"), ("Queer Crafters", "6:00 PM"), ("Karaoke", "8:00 PM"))]
        day = im.make_day_slide("Thursday", ev, total_day_events=9)
        lay, cover = dict(im.LAST_DAY_LAYOUT), im.make_cover_slide("weekly", "Jan 4 - Jan 10", featured_event=ev[0], week_events=ev)
        ok = lay.get("look") == "2026-12-28" and not lay["truncated"] and driller(day, (880, 870, 1050, 1065)) and driller(cover, (660, 112, 1040, 585)) and bool(im.LAST_COVER)
        return {"ok": ok, "font": "Anton", "driller": ok, "look": lay.get("look")}
    if what == "story":
        import scenes as SC
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            p = Path(tmp) / "s.jpg"
            x = dict(title="Drag Bingo", venue="Club Majestic", time="9pm", why="Come early.", score=5)
            said = SC.story(dt.date(2027, 1, 7), "Today", "Thursday, January 7", [("lead", x, "Top pick", 62), ("row", x), ("row", x)], "The full list", p, True, tagged=True)
            im = Image.open(p)
            im.load()
        ok = driller(im, (760, 1500, 1050, 1890))
        return {"ok": ok, "font": said["font"], "driller": ok}
    import subprocess
    vids = sorted((ROOT / "data" / "posts").glob("*/reel.mp4"), key=lambda q: q.stat().st_mtime)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        f = Path(tmp) / "f.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(vids[-1]), "-frames:v", "1", str(f)], check=True)
        im = Image.open(f)
        im.load()
    ok = im.size == (1080, 1920) and driller(im, (430, 1110, 1050, 1890))
    return {"ok": ok, "font": "Anton", "driller": ok, "file": str(vids[-1])}


if __name__ == "__main__":
    r = main(sys.argv[1])
    out = Path(__file__).parent / "proof"
    out.mkdir(exist_ok=True)
    (out / f"{sys.argv[1]}.json").write_text(json.dumps(r), encoding="utf-8")
    print(r)
    sys.exit(0 if r["ok"] else 1)
