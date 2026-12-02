"""Org spotlight slides, styled after the org's own flyer.

the owner, 2026-12-02: "We do this every time Council Oak has something that they're doing,
so they should be highlighted." Whenever an org listed in data/spotlight_orgs.json has a
public event in the deck's week, create_carousel() puts one extra slide right behind the
cover, drawn in that org's look (Council Oak: black ground, metallic gold serif, gold
hairlines, snowflake and map-pin icons, from their "Comfort & Joy" flyer).

This slide deliberately breaks the TulsaGays "no gold" rule: it is the org's look, by
the owner's ask, and it only ever appears on the spotlight slide.

    python content/org_spotlight.py --selftest
    python content/org_spotlight.py --week 2026-W50 --out <png> [--standalone]
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from typing import Dict, Iterable, List, Optional

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC_PATH = os.path.join(ROOT, "data", "spotlight_orgs.json")
FONTS = os.path.join(ROOT, "fonts")
WIN_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")

NEON_PINK = "#FF1493"
MAX_SPOTLIGHTS_PER_DECK = 1   # cover + spotlight + 7 days + closing = 10, Instagram's cap

try:
    from content import holiday_theme as _ht
except ImportError:  # run as a script from content/
    sys.path.insert(0, ROOT)
    from content import holiday_theme as _ht


# ── spec + matching ───────────────────────────────────────────────────────

def load_spec(path: str = SPEC_PATH) -> List[Dict]:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("orgs", [])
    except (OSError, ValueError):
        return []


def _blob(e: Dict) -> str:
    return " ".join(str(e.get(k) or "") for k in ("name", "source")).lower()


def match_org(event: Dict, org: Dict) -> bool:
    name = (event.get("name") or "").lower()
    if any(x in name for x in org.get("exclude", [])):
        return False
    blob = _blob(event)
    if (event.get("source") or "").lower() in [s.lower() for s in org.get("sources", [])]:
        return True
    return any(re.search(r"\b" + re.escape(m.lower()) + r"\b", blob) for m in org.get("match", []))


def _series_for(event: Dict, org: Dict) -> Optional[Dict]:
    name = (event.get("name") or "").lower()
    for s in org.get("series", []):
        if s.get("match", "").lower() in name:
            return s
    return None


def _flatten(events_by_day) -> List[Dict]:
    if isinstance(events_by_day, dict):
        out = []
        for evs in events_by_day.values():
            out.extend(evs or [])
        return out
    return list(events_by_day or [])


def find_spotlights(events_by_day, orgs: Optional[List[Dict]] = None) -> List[Dict]:
    """Group this week's org events into spotlights (one per org + series/show)."""
    orgs = load_spec() if orgs is None else orgs
    groups: Dict[tuple, Dict] = {}
    for e in _flatten(events_by_day):
        if not (e.get("date") or "")[:4].isdigit():
            continue
        for org in orgs:
            if not match_org(e, org):
                continue
            series = _series_for(e, org)
            key = (org["key"], (series or {}).get("match") or re.sub(r"\W+", " ", (e.get("name") or "").lower()).strip())
            g = groups.setdefault(key, {"org": org, "series": series, "events": []})
            # one row per night: a scraped twin of a manual row ("Comfort & Joy" from
            # both manual_events.json and a scraper) must not list the date twice
            if not any(x.get("date") == e.get("date") for x in g["events"]):
                g["events"].append(e)
            break
    out = []
    for g in groups.values():
        g["events"].sort(key=lambda x: (x.get("date") or "", x.get("time") or ""))
        out.append(g)
    out.sort(key=lambda g: g["events"][0].get("date") or "")
    return out


# ── text helpers ──────────────────────────────────────────────────────────

def _font(name: str, size: int, weight: Optional[str] = None) -> ImageFont.FreeTypeFont:
    files = {"playfair": "PlayfairDisplay.ttf", "cinzel": "Cinzel.ttf"}
    if name in files:
        f = ImageFont.truetype(os.path.join(FONTS, files[name]), size)
        if weight:
            try:
                f.set_variation_by_name(weight)
            except Exception:
                pass
        return f
    sysf = {"segoe": "segoeui.ttf", "segoe-light": "segoeuil.ttf", "segoe-semi": "seguisb.ttf"}
    p = os.path.join(WIN_FONTS, sysf.get(name, "segoeui.ttf"))
    return ImageFont.truetype(p, size) if os.path.exists(p) else ImageFont.load_default()


def _tw(draw: ImageDraw.ImageDraw, text: str, font, spacing: int = 0) -> int:
    if not text:
        return 0
    return int(draw.textlength(text, font=font)) + spacing * max(0, len(text) - 1)


def _fit(draw, text: str, name: str, size: int, max_w: int, weight=None, spacing=0, floor=14):
    f = _font(name, size, weight)
    while size > floor and _tw(draw, text, f, spacing) > max_w:
        size -= 2
        f = _font(name, size, weight)
    return f


def _wrap(draw, text: str, font, max_w: int) -> List[str]:
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if _tw(draw, t, font) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _hex(c: str):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _tracked(draw, xy, text, font, fill, spacing: int):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + spacing
    return x


def _gold_text(img: Image.Image, xy, text: str, font, style: Dict, spacing: int = 0) -> int:
    """Metallic gold text: a vertical hi-mid-lo-mid gradient clipped to the glyphs."""
    d = ImageDraw.Draw(img)
    w = _tw(d, text, font, spacing) + 8
    asc, desc = font.getmetrics()
    h = asc + desc + 8
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    if spacing:
        _tracked(md, (2, 2), text, font, 255, spacing)
    else:
        md.text((2, 2), text, font=font, fill=255)
    hi, mid, lo = _hex(style["gold_hi"]), _hex(style["gold_mid"]), _hex(style["gold_lo"])
    grad = Image.new("RGB", (w, h))
    gd = ImageDraw.Draw(grad)
    stops = [(0.0, hi), (0.45, mid), (0.75, lo), (1.0, mid)]
    for yy in range(h):
        t = yy / max(1, h - 1)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                k = (t - t0) / max(1e-6, t1 - t0)
                col = tuple(int(c0[i] + (c1[i] - c0[i]) * k) for i in range(3))
                break
        gd.line([(0, yy), (w, yy)], fill=col)
    img.paste(grad, (int(xy[0]) - 2, int(xy[1]) - 2), mask)
    return int(xy[0]) + w - 8


def _hairline(draw, x0, x1, y, style, width=2):
    draw.line([(x0, y), (x1, y)], fill=style["gold_mid"], width=width)


def _pin(draw, cx, cy, r, color):
    """Map pin: a circle with a point below and a hole."""
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    draw.polygon([(cx - r * 0.86, cy + r * 0.45), (cx + r * 0.86, cy + r * 0.45), (cx, cy + r * 2.1)], fill=color)
    hr = r * 0.42
    draw.ellipse([cx - hr, cy - hr, cx + hr, cy + hr], fill=(10, 9, 7))


def _glows(img: Image.Image, spots, color: str):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    rgb = _hex(color)
    for cx, cy, r, a in spots:
        ld.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgb + (a,))
    layer = layer.filter(ImageFilter.GaussianBlur(radius=max(img.size) // 22))
    base = img.convert("RGBA")
    base.alpha_composite(layer)
    img.paste(base.convert("RGB"))


def _snowflakes(img: Image.Image, flakes, style: Dict):
    """Thin gold-line snowflakes, supersampled 3x for clean lines (holiday_theme's motif)."""
    ss = 3
    W, H = img.size
    layer = Image.new("RGBA", (W * ss, H * ss), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for cx, cy, r, lw, key in flakes:
        col = _hex(style[key]) + (255,)
        _ht._snowflake(ld, cx * ss, cy * ss, r * ss, col, max(1, int(lw * ss)))
    layer = layer.resize((W, H), Image.LANCZOS)
    base = img.convert("RGBA")
    base.alpha_composite(layer)
    img.paste(base.convert("RGB"))


# ── content ───────────────────────────────────────────────────────────────

def _date_line(events: List[Dict]) -> str:
    ds = []
    for e in events:
        try:
            ds.append(datetime.strptime(e["date"], "%Y-%m-%d"))
        except (KeyError, ValueError):
            pass
    if not ds:
        return ""
    if len(ds) <= 3:
        return "  ·  ".join(f"{d:%a} {d:%b} {d.day}" for d in ds)
    return f"{ds[0]:%a} {ds[0]:%b} {ds[0].day} to {ds[-1]:%a} {ds[-1]:%b} {ds[-1].day}"


def _time_line(events: List[Dict]) -> str:
    times = []
    for e in events:
        t = (e.get("time") or "").strip()
        if t and t not in times:
            times.append(t)
    return times[0] if len(times) == 1 else " / ".join(times[:3])


def content_for(spot: Dict) -> Dict:
    org, s, evs = spot["org"], spot.get("series") or {}, spot["events"]
    first = evs[0]
    venue_raw = (first.get("venue") or "").strip()
    vparts = [p.strip() for p in venue_raw.split(",") if p.strip()]
    title = s.get("title_lines") or [re.sub(r"(?i)^council oak men'?s chorale\s*[:\-]?\s*", "", first.get("name", "")).strip() or first.get("name", "")]
    return {
        "org_name": org["name"].upper(),
        "title_lines": title,
        "subtitle": s.get("subtitle", ""),
        "tagline": s.get("tagline") or (first.get("description") or "")[:140],
        "dates": _date_line(evs),
        "time": _time_line(evs),
        "venue": s.get("venue_short") or (vparts[0] if vparts else ""),
        "address": s.get("address") or ", ".join(vparts[1:3]),
        "price": s.get("price", ""),
        "tickets": s.get("tickets") or re.sub(r"^https?://(www\.)?", "", first.get("url") or "").rstrip("/"),
        "nights": len(evs),
    }


# ── render ────────────────────────────────────────────────────────────────

def render(spot: Dict, size=(1080, 1080), standalone: bool = False, warn=None) -> Image.Image:
    """Draw the flyer-matched slide. size (1080,1080) = carousel; standalone = 1080x1350 post."""
    if standalone:
        size = (1080, 1350)
    W, H = size
    style = spot["org"]["style"]
    c = content_for(spot)
    img = Image.new("RGB", size, _hex(style["bg"]))
    d = ImageDraw.Draw(img)
    sc = H / 1080.0 if not standalone else 1.0
    X0 = 84
    text_w = 600

    # candlelight + snowflakes on the right, kept clear of the text column
    _glows(img, [(W - 120, int(H * 0.78), 230, 70), (W - 300, int(H * 0.92), 160, 55),
                 (W - 40, int(H * 0.30), 140, 40)], style["glow"])
    flakes = [(W - 175, int(H * 0.30), 185, 3.2, "gold_mid"),
              (W - 95, int(H * 0.62), 58, 2.0, "gold_lo"),
              (W - 265, int(H * 0.52), 26, 1.4, "gold_mid")]
    if not standalone:  # on the tall post this corner holds the "N NIGHTS ONLY" badge
        flakes.append((W - 330, int(H * 0.09), 34, 1.6, "gold_lo"))
    _snowflakes(img, flakes, style)
    d = ImageDraw.Draw(img)
    g = 1.0 if not standalone else 1.45   # the tall post spends its extra height on air

    y = 58 if not standalone else 70
    kick = _font("segoe-semi", 21)
    _tracked(d, (X0, y), "TULSA GAYS SPOTLIGHT", kick, NEON_PINK, 5)
    y += 50
    org_f = _fit(d, c["org_name"], "cinzel", 30, text_w, "Bold", spacing=3)
    _gold_text(img, (X0, y), c["org_name"], org_f, style, spacing=3)
    y += 52
    _hairline(d, X0, X0 + text_w - 60, y, style)
    y += int(26 * g)

    # Title lines are placed by their INK box, not the font's line box: Playfair
    # carries a deep ascent and long descenders, so line-box stacking left a gap
    # above "Comfort" and drove the J and y of "& Joy" into the subtitle.
    big = 156 if not standalone else 178
    ink_bottom = y
    for i, line in enumerate(c["title_lines"][:2]):
        f = _fit(d, line, "playfair", big, text_w + 40, "Regular")
        bb = f.getbbox(line)
        ty = (y if i == 0 else ink_bottom + int(f.size * 0.10)) - bb[1]
        _gold_text(img, (X0 - 6, ty), line, f, style)
        ink_bottom = ty + bb[3]
    y = ink_bottom + int(16 * g)
    if c["subtitle"]:
        sf = _font("playfair", 40, "Regular")
        sb = sf.getbbox(c["subtitle"])
        d.text((X0, y - sb[1]), c["subtitle"], font=sf, fill=style["ink"])
        y += (sb[3] - sb[1]) + int(20 * g)
    _hairline(d, X0, X0 + 300, y, style)
    y += int(26 * g)

    tf = _font("segoe-light", 29 if not standalone else 32)
    for line in _wrap(d, c["tagline"], tf, text_w - 40)[:3]:
        d.text((X0, y), line, font=tf, fill=style["ink"])
        y += int(tf.size * 1.32)
    y += int(20 * g)
    _hairline(d, X0, X0 + text_w - 60, y, style)
    y += int(30 * g)

    # dates + time, with a snowflake icon
    icon_x = X0 + 18
    _snowflakes(img, [(icon_x, y + 24, 19, 2.2, "gold_mid")], style)
    d = ImageDraw.Draw(img)
    df = _fit(d, c["dates"], "playfair", 34, text_w - 60, "Medium")
    _gold_text(img, (X0 + 56, y), c["dates"], df, style)
    y += 46
    if c["time"]:
        d.text((X0 + 56, y), c["time"], font=_font("playfair", 32, "Regular"), fill=style["ink"])
        y += int(58 * g)
    else:
        y += 16

    # venue, with a map-pin icon
    _pin(d, icon_x, y + 16, 13, style["gold_mid"])
    vf = _fit(d, c["venue"].upper(), "cinzel", 30, text_w - 60, "Bold", spacing=1)
    _gold_text(img, (X0 + 56, y), c["venue"].upper(), vf, style, spacing=1)
    y += 44
    if c["address"]:
        d.text((X0 + 56, y), c["address"], font=_font("segoe", 24), fill=style["muted"])
        y += int(52 * g)

    ticket_line = "  ·  ".join(x for x in [f"{c['price']} tickets" if c["price"] else "", c["tickets"]] if x)
    if ticket_line:
        tkf = _fit(d, ticket_line, "segoe-semi", 25, text_w + 60)
        d.text((X0, y), ticket_line, font=tkf, fill=style["ink"])
        y += 44

    if standalone:
        if c["nights"] > 1:
            badge = f"{c['nights']} NIGHTS ONLY"
            bf = _font("segoe-semi", 24)
            bw = _tw(d, badge, bf, 4) + 44
            bx, by = W - bw - 70, 78
            d.rounded_rectangle([bx, by, bx + bw, by + 50], radius=25, outline=style["gold_mid"], width=2)
            _tracked(d, (bx + 22, by + 10), badge, bf, style["gold_hi"], 4)
        band_h = 84
        d.rectangle([0, H - band_h, W, H], fill=NEON_PINK)
        ff = _font("segoe-semi", 30)
        msg = "FIND EVERY TULSA GAY EVENT AT TULSAGAYS.COM"
        mw = _tw(d, msg, ff, 2)
        _tracked(d, ((W - mw) // 2, H - band_h + 22), msg, ff, "#FFFFFF", 2)
        limit = H - band_h - 20
    else:
        wm = _font("segoe", 14)
        d.text((W - int(d.textlength("TULSA GAYS", font=wm)) - 28, H - 36), "TULSA GAYS", font=wm, fill="#555555")
        limit = H - 40

    if y > limit and warn:
        warn("spotlight", f"spotlight text runs to y={y}, past the safe line {limit}")
    if y > limit:
        print(f"[org_spotlight] WARNING: text runs to y={y}, past {limit}", file=sys.stderr)
    img.info["text_bottom"], img.info["safe_line"] = y, limit
    return img


def spotlight_slides(events_by_day, size=(1080, 1080), limit: int = MAX_SPOTLIGHTS_PER_DECK, warn=None) -> List[Image.Image]:
    return [render(s, size=size, warn=warn) for s in find_spotlights(events_by_day)[:limit]]


# ── CLI / selftest ────────────────────────────────────────────────────────

def _week_events(week: str) -> List[Dict]:
    """This week's org rows: the scraped week file if it exists, plus manual_events.json."""
    y, w = week.split("-W")
    mon = datetime.strptime(f"{y}-W{int(w):02d}-1", "%G-W%V-%u").date()
    from datetime import timedelta
    days = {(mon + timedelta(days=i)).isoformat() for i in range(7)}
    rows = []
    for p in (os.path.join(ROOT, "data", "events", f"{week}_all.json"), os.path.join(ROOT, "data", "manual_events.json")):
        try:
            data = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        evs = data if isinstance(data, list) else data.get("events", [])
        rows.extend(e for e in evs if e.get("date") in days)
    return rows


def _selftest() -> int:
    orgs = load_spec()
    assert orgs and orgs[0]["key"] == "council_oak", "spec missing council_oak"
    comc = [
        {"name": "Council Oak Men's Chorale: Comfort & Joy", "date": "2026-12-08", "time": "7:30 PM",
         "venue": "Fellowship Congregational UCC, 2900 S Harvard Ave, Tulsa, OK", "source": "council_oak"},
        {"name": "Council Oak Men's Chorale: Comfort & Joy", "date": "2026-12-10", "time": "7:30 PM",
         "venue": "Fellowship Congregational UCC, 2900 S Harvard Ave, Tulsa, OK", "source": "council_oak"},
        {"name": "Council Oak Men's Chorale: Comfort & Joy", "date": "2026-12-11", "time": "7:30 PM",
         "venue": "Fellowship Congregational UCC, 2900 S Harvard Ave, Tulsa, OK", "source": "council_oak"},
    ]
    noise = [
        {"name": "Drag Bingo", "date": "2026-12-09", "time": "8:00 PM", "venue": "Elote", "source": "recurring"},
        {"name": "Council Oak Men's Chorale Rehearsal", "date": "2026-12-07", "time": "7:00 PM", "source": "council_oak"},
        {"name": "Oak Ridge Council Meeting", "date": "2026-12-07", "source": "city"},
        {"name": "Council Oak Men's Chorale: Comfort & Joy (CANCELLED)", "date": "2026-12-09", "source": "council_oak"},
    ]
    by_day = {"Tuesday": [comc[0], noise[0]], "Thursday": [comc[1]], "Friday": [comc[2]],
              "Monday": [noise[1], noise[2]], "Wednesday": [noise[3]]}
    spots = find_spotlights(by_day)
    assert len(spots) == 1, f"expected 1 spotlight, got {len(spots)}"
    assert [e["date"] for e in spots[0]["events"]] == ["2026-12-08", "2026-12-10", "2026-12-11"], "rehearsal/cancelled leaked or a night was lost"
    c = content_for(spots[0])
    assert c["dates"] == "Tue Dec 8  ·  Thu Dec 10  ·  Fri Dec 11", c["dates"]
    assert c["time"] == "7:30 PM" and c["venue"] == "Fellowship UCC" and c["price"] == "$25", c
    assert not find_spotlights({"Monday": noise}), "non-COMC week produced a spotlight"
    # a COMC show with no series entry still gets a spotlight in the standing style
    other = [{"name": "Council Oak Men's Chorale: Spring Fling", "date": "2027-04-10", "time": "7:00 PM",
              "venue": "All Souls Unitarian Church, 2952 S Peoria Ave, Tulsa", "source": "council_oak", "url": "https://www.counciloak.org/concerts"}]
    s2 = find_spotlights({"Saturday": other})
    assert len(s2) == 1 and content_for(s2[0])["title_lines"] == ["Spring Fling"], content_for(s2[0])
    sq = render(spots[0])
    tall = render(spots[0], standalone=True)
    s3 = render(s2[0])
    assert sq.size == (1080, 1080) and tall.size == (1080, 1350) and s3.size == (1080, 1080)
    # the slide must not be blank: lots of distinct pixels in the text column
    col = sq.crop((80, 150, 680, 900)).convert("L")
    assert len(set(col.tobytes())) > 40, "spotlight text column looks blank"
    # carousel hook: cover + spotlight + 7 days + closing stays within Instagram's 10
    sys.path.insert(0, ROOT)
    from content import image_maker as im
    slides = im.create_carousel({}, "weekly", "Dec 7 - Dec 13", events_by_day=by_day)
    assert len(slides) <= 10, f"carousel has {len(slides)} slides"
    assert slides[1].size == (1080, 1080) and slides[1].getpixel((5, 5)) == _hex(orgs[0]["style"]["bg"]), "spotlight is not slide 2"
    plain = im.create_carousel({}, "weekly", "Dec 7 - Dec 13", events_by_day={"Monday": noise})
    assert len(plain) == 9, f"a week without Council Oak should keep 9 slides, got {len(plain)}"
    print("org_spotlight selftest: PASS (grouping, exclusions, copy, both sizes, carousel slot 2, cap 10)")
    return 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--week")
    ap.add_argument("--out")
    ap.add_argument("--standalone", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.week and a.out:
        spots = find_spotlights(_week_events(a.week))
        if not spots:
            print(f"no spotlight org events in {a.week}")
            return 1
        img = render(spots[0], standalone=a.standalone)
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        img.save(a.out, "PNG", optimize=True)
        print(f"wrote {a.out} {img.size} ({len(spots[0]['events'])} nights)")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
