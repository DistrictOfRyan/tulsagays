"""Draw one piece of town news as a short slideshow (an opening, a closing, a first or a last). Posts nothing.

The row says what each card reads; every fact in it was found at its source first, and the sources are kept with the row.

    python tools/town_news.py ROW.json DIR
    python tools/town_news.py --selftest

ROW.json: {"kicker": "New in town", "title": "Dinner for one, or for twelve", "sub": "...", "cards": [{"title": "...", "items":
[{"left": "6pm", "head": "...", "text": "..."}]}], "caption": "...", "sources": [{"url": "...", "words": "...", "read": "2026-12-30"}],
"date": "2027-01-06"}
"""
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CSS = """.k{position:absolute;left:62px;top:128px;font:400 46px/1 Anton;text-transform:uppercase;color:var(--ac);letter-spacing:.02em}
.wm{position:absolute;left:62px;top:196px;width:940px;font:400 var(--w)/1.06 Anton;text-transform:uppercase;text-wrap:balance}
.p{position:absolute;left:62px;top:786px;width:600px;font:700 37px/1.3 "Hanken Grotesk";text-wrap:balance}
.r .w{color:var(--fg);opacity:1;font-weight:600}.top .it{font-size:46px}.r h3{color:var(--ac)}.one .t{display:none}.one.r{grid-template-columns:1fr}"""


def problems(row):
    bad = []
    cap = row.get("caption") or ""
    if "tulsagays.com" not in cap.lower():
        bad.append("the caption has no tulsagays.com")
    if "\u2014" in json.dumps(row, ensure_ascii=False):
        bad.append("an em dash")
    own = [s for s in row.get("sources") or [] if s.get("own")]
    outlets = {re.sub(r"^www\.", "", re.sub(r"^https?://", "", s["url"]).split("/")[0]) for s in row.get("sources") or []}
    if not own and len(outlets) < 2:
        bad.append("needs the place's own word, or two different outlets")
    if any(not (s.get("url") and s.get("words") and s.get("read")) for s in row.get("sources") or []):
        bad.append("a source without its address, its words or the day it was read")
    if len(row.get("sub") or "") > 92:
        bad.append("the line under the title is over 92 characters and would run into the web address")
    if not 1 <= len(row.get("cards") or []) <= 8:
        bad.append("one to eight cards")
    return bad


def tie(s):
    """Keep a date together and hours together, so a line never ends on 'January' or '6 to'."""
    s = re.sub(r"\b((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2})\b", lambda m: m[1].replace(" ", "\u00a0"), s)
    return re.sub(r"\b(\d{1,2}(?::\d\d)?(?:am|pm)?) to (\d{1,2}(?::\d\d)?(?:am|pm))\b", "\\1\u00a0to\u00a0\\2", s)


def draw(row, folder):
    from content.brand import scenes as SC, slides as SL
    bad = problems(row)
    if bad:
        raise SystemExit("REFUSED: " + "; ".join(bad))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    day = date.fromisoformat(row["date"])
    e = SL.e
    foot = lambda a, b: f'<div class="ft"><b>{e(a)}</b><span>{e(b)}</span></div>'
    size = 176 if len(row["title"]) > 22 else 206   # and smaller when it needs more rows than there is room for (data-tall, slides.FIT)
    pages = [("cover", SL._draw(f'{SL._art(day, "pink", 330)}<div class="k">{e(row["kicker"])}</div><div class="wm" data-tall="568" style="--w:{size}px">{e(row["title"])}</div>'
                                f'<div class="p">{e(tie(row["sub"]))}</div><div class="box"></div>' + foot("tulsagays.com", row.get("foot") or "Town news"), "pink", 10, css=CSS))]
    for n, c in enumerate(row["cards"]):
        pal = SC.ORDER[n % len(SC.ORDER)]
        items = "".join(f'<div class="r{"" if i.get("left") else " one"}"><span class="t">{e(i.get("left") or "")}</span><div><h3>{e(tie(i["head"]))}</h3><p class="w">{e(tie(i["text"]))}</p></div></div>' for i in c["items"])
        pages.append((c["title"], SL._draw(f'{SL._art(day, pal, 186)}<div class="top"><div class="an" data-fit="900">{e(c["title"])}</div></div><div class="box">{items}</div>'
                                           + foot(c.get("foot") or "tulsagays.com", c.get("note") or "Heard some news? events@tulsagays.com"), pal, 590, css=CSS)))
    out = []
    for i, (name, (im, said)) in enumerate(pages, 1):
        if i > 1 and (not said.get("fits") or said.get("lines")):
            raise SystemExit(f"slide {i} ({name}) does not fit: {said}")
        im.save(folder / f"{i:02d}.png")
        out.append(f"{name} x{round(said.get('k') or 1, 2)}")
    (folder / "caption.txt").write_text(row["caption"].strip() + "\n", encoding="utf-8")
    print(f"[town-news] {len(out)} slides -> {folder}: " + ", ".join(out))
    return out


def selftest():
    ok = {"caption": "x tulsagays.com", "cards": [{}], "sources": [{"url": "https://a.org/1", "words": "w", "read": "2026-12-30", "own": True}]}
    assert problems(ok) == []
    assert problems(dict(ok, sources=[dict(ok["sources"][0], own=False)])) == ["needs the place's own word, or two different outlets"]
    assert problems(dict(ok, sources=[dict(ok["sources"][0], own=False), {"url": "https://www.b.com/2", "words": "w", "read": "2026-12-30"}])) == []
    assert "an em dash" in problems(dict(ok, caption="a \u2014 tulsagays.com")) and problems(dict(ok, cards=[])) and problems(dict(ok, caption="x")) and problems(dict(ok, sub="x" * 93))
    print("town-news selftest OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        draw(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), sys.argv[2])
