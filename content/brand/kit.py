"""The Tulsa Gays look, in one place: colors, type, the Golden Driller, the flag banner and the wordmark.

The owner, 2026-12-28: bold type and flags like the approved card style, and "use the Tulsa big statue guy, the oil
driller" as the mark. The site (tools/home_v2.py), the daily story, the weekly Reel and the weekly slides all read this
file, so a change here changes everywhere. The driller is traced from a photo of the statue at Expo Square: hard hat,
TULSA on the belt, one hand on the derrick, the other on his hip. He scores every event (one to five drillers).

    python content/brand/kit.py out.html     every piece on one page
"""
import math
import sys

NIGHT, SURFACE, LINE, LINE2 = "#0b0a0f", "#15131b", "#25212d", "#363140"
CREAM, INK, MUTED, FAINT, PINK, DUSK = "#f6efe4", "#d9d2c7", "#a29aa9", "#5d5766", "#FF2D6F", "#ff7a59"
FONTS = ("https://fonts.googleapis.com/css2?family=Anton&family=Hanken+Grotesk:wght@400;500;600;700&"
         "family=Cormorant+Garamond:ital,wght@0,500;0,600;1,500;1,600&display=swap")
VARS = (f"--night:{NIGHT};--surface:{SURFACE};--line:{LINE};--line-2:{LINE2};--cream:{CREAM};--ink:{INK};--muted:{MUTED};"
        f"--faint:{FAINT};--pink:{PINK};"
        '--display:"Anton",Impact,sans-serif;--serif:"Cormorant Garamond",Georgia,serif;--sans:"Hanken Grotesk","Segoe UI",sans-serif')
LABELS = {5: "Super gay", 4: "Very LGBTQIA+", 3: "LGBTQ-friendly", 2: "General interest", 1: "Mostly straight"}

# ---- the Golden Driller, traced (photo pixels, shifted so the statue starts at 0,0) ----
X0, Y0, S = 344, 100, 32 / 744
BODY = [(668, 196), (662, 214), (640, 221), (600, 226), (566, 236), (553, 226), (552, 206), (541, 188), (518, 180), (494, 181), (478, 191),
        (478, 211), (497, 219), (506, 234), (520, 260), (545, 276), (570, 280), (592, 274), (612, 302), (631, 334), (638, 356), (628, 384),
        (611, 450), (591, 540), (573, 640), (565, 740), (562, 760), (542, 770), (512, 789), (507, 807), (597, 808), (599, 760), (608, 738),
        (637, 622), (663, 532), (692, 464), (722, 532), (770, 640), (811, 738), (825, 762), (827, 826), (846, 837), (913, 837), (909, 806),
        (880, 786), (873, 756), (866, 730), (836, 620), (800, 500), (770, 420), (751, 386), (768, 381), (799, 371), (797, 356), (847, 333),
        (864, 316), (847, 283), (813, 250), (780, 230), (742, 222), (714, 214), (708, 196)]
GAP = [(781, 290), (808, 314), (770, 337), (750, 343), (757, 318)]          # daylight between the arm and the waist
FACE = [(655, 171), (658, 186), (668, 199), (684, 206), (701, 199), (710, 186), (713, 171)]
HAT = [(640, 150), (643, 126), (655, 108), (672, 100), (684, 98), (697, 100), (714, 108), (726, 126), (729, 150), (740, 158), (738, 164), (684, 160), (630, 164), (628, 158)]
RIDGE = [(676, 100), (684, 97), (692, 100), (690, 140), (678, 140)]


def _p(x, y, s=S):
    return (x - X0) * s, (y - Y0) * s


def _path(pts, s=S, smooth=True):
    """A closed outline through the points; smooth = rounded through the midpoints, like cast concrete."""
    q = [_p(x, y, s) for x, y in pts]
    if not smooth:
        return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in q) + "Z"
    n, d = len(q), ""
    for i in range(n):
        (x, y), (u, v) = q[i], q[(i + 1) % n]
        mx, my = (x + u) / 2, (y + v) / 2
        d += (f"M{(q[-1][0] + x) / 2:.2f} {(q[-1][1] + y) / 2:.2f}" if not i else "") + f"Q{x:.2f} {y:.2f} {mx:.2f} {my:.2f}"
    return d + "Z"


def _derrick(rows, w, rail):
    """The oil derrick under his hand: two legs, cross braces, the crown platform. rows = how many X's fit the size."""
    top, bot, l0, l1, r0, r1 = 262, 834, 456, 350, 545, 562
    at = lambda t: (l0 + (l1 - l0) * t, r0 + (r1 - r0) * t, top + (bot - top) * t)
    seg = lambda a, b, c, e: f"M{_p(a, b)[0]:.2f} {_p(a, b)[1]:.2f}L{_p(c, e)[0]:.2f} {_p(c, e)[1]:.2f}"
    d = seg(l0, top, l1, bot) + seg(r0, top, r1, bot)
    ts = [1 - (1 - i / rows) ** 1.25 if rows > 3 else i / rows for i in range(rows + 1)]
    for a, b in zip(ts, ts[1:]):
        (la, ra, ya), (lb, rb, yb) = at(a), at(b)
        d += seg(la, ya, rb, yb) + seg(ra, ya, lb, yb) + (seg(lb, yb, rb, yb) if rows > 3 or b == 1 else "")
    d += seg(430, 254, 570, 254)
    if rail:
        d += seg(434, 214, 434, 254) + seg(434, 214, 478, 214) + seg(566, 240, 566, 254)
    return f'<path d="{d}" fill="none" stroke="currentColor" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'


# small: used at 12 to 40 px, so three braces and a belt you can see
SMALL = (f'<path fill="currentColor" fill-rule="evenodd" d="{_path(BODY)}{_path(GAP)}"/>'
         f'<path fill="currentColor" d="{_path(FACE)}"/><path fill="currentColor" d="{_path(HAT)}"/>{_derrick(3, .95, False)}')
SYMBOL = ('<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">'
          f'<symbol id="tgdr" viewBox="0 0 24.6 32">{SMALL}</symbol></svg>')


def icon(cls=""):
    return f'<svg{f" class={cls!r}" if cls else ""} viewBox="0 0 24.6 32" aria-hidden="true">{SMALL}</svg>'


def statue(cls="statue", belt="var(--night)"):
    """Large: the full derrick, his belt and the TULSA buckle."""
    (bx, by), (bx2, by2) = _p(634, 340), _p(752, 354)
    (kx, ky), (kx2, ky2) = _p(658, 325), _p(728, 360)
    return (f'<svg class="{cls}" viewBox="0 0 24.6 32" aria-hidden="true"><path fill="currentColor" fill-rule="evenodd" '
            f'd="{_path(BODY)}{_path(GAP)}"/><path fill="currentColor" d="{_path(FACE)}"/>'
            f'<path fill="currentColor" d="{_path(HAT)}"/><path fill="none" stroke="{belt}" stroke-width=".2" d="{_path(RIDGE)}"/>'
            f'<path fill="none" stroke="{belt}" stroke-width=".42" d="M{bx:.2f} {(by + by2) / 2:.2f}L{bx2:.2f} {(by + by2) / 2 - .1:.2f}"/>'
            f'<rect x="{kx:.2f}" y="{ky:.2f}" width="{kx2 - kx:.2f}" height="{ky2 - ky:.2f}" rx=".22" fill="{belt}"/>'
            f'<text x="{(kx + kx2) / 2:.2f}" y="{ky2 - .34:.2f}" text-anchor="middle" font-family="Anton,Impact,sans-serif" font-size="1.18" '
            f'letter-spacing=".03" fill="currentColor">TULSA</text>{_derrick(7, .3, True)}</svg>')


def score(n, label=True):
    """One to five drillers: how queer it is, not how good it is."""
    n = max(1, min(5, int(n or 1)))
    icons = "".join(f'<i class="{"on" if k < n else "off"}">{icon()}</i>' for k in range(5))
    return f'<span class="sh s{n}"><span>{icons}</span>{f"<b>{LABELS[n]}</b>" if label else ""}</span>'


# ---- the flags ----
def star(cx, cy, r, inner=.42):
    p = [(cx + (r if k % 2 == 0 else r * inner) * math.sin(k * math.pi / 5), cy - (r if k % 2 == 0 else r * inner) * math.cos(k * math.pi / 5)) for k in range(10)]
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p) + "Z"


def _cut(kind, cx, cy, r, col, ground):
    """What is punched out of a flag: a derrick, a Route 66 shield, a star, or the season's own shape."""
    t = lambda s, size, dy: (f'<text x="{cx:.1f}" y="{cy + dy:.1f}" text-anchor="middle" font-family="Anton,Impact,sans-serif" '
                             f'font-size="{size:.1f}" fill="{ground}">{s}</text>')
    if len(kind) == 1:
        return t(kind, r * 2.1, r * 1.0)
    if kind == "derrick":
        a, b, top, bot = r * .72, r * .2, cy - r, cy + r
        w = lambda q: b + (a - b) * q
        d = f"M{cx - b:.1f} {top:.1f}L{cx - a:.1f} {bot:.1f}M{cx + b:.1f} {top:.1f}L{cx + a:.1f} {bot:.1f}M{cx - b * 2.2:.1f} {top:.1f}L{cx + b * 2.2:.1f} {top:.1f}"
        for q, z in ((0, .36), (.36, .68), (.68, 1)):
            y, u = top + 2 * r * q, top + 2 * r * z
            d += f"M{cx - w(q):.1f} {y:.1f}L{cx + w(z):.1f} {u:.1f}M{cx + w(q):.1f} {y:.1f}L{cx - w(z):.1f} {u:.1f}"
        return f'<path d="{d}" fill="none" stroke="{ground}" stroke-width="{r * .17:.1f}" stroke-linecap="round"/>'
    if kind == "66":
        x, y = cx, cy
        d = (f"M{x - r * .86:.1f} {y - r * .7:.1f}Q{x - r * .45:.1f} {y - r * .72:.1f} {x:.1f} {y - r:.1f}Q{x + r * .45:.1f} {y - r * .72:.1f} "
             f"{x + r * .86:.1f} {y - r * .7:.1f}Q{x + r * 1.02:.1f} {y + r * .5:.1f} {x:.1f} {y + r * 1.02:.1f}Q{x - r * 1.02:.1f} {y + r * .5:.1f} {x - r * .86:.1f} {y - r * .7:.1f}Z")
        return f'<path d="{d}" fill="{ground}"/>' + t("66", r * 1.02, r * .42).replace(f'fill="{ground}"', f'fill="{col}"')
    if kind == "burst":
        rays = "".join(f"M{cx + r * .34 * math.cos(a):.1f} {cy + r * .34 * math.sin(a):.1f}L{cx + r * (1 if k % 2 == 0 else .7) * math.cos(a):.1f} "
                       f"{cy + r * (1 if k % 2 == 0 else .7) * math.sin(a):.1f}" for k in range(12) for a in [k * math.pi / 6])
        return f'<path d="{rays}" stroke="{ground}" stroke-width="{r * .15:.1f}" stroke-linecap="round" fill="none"/>'
    if kind == "heart":
        d = (f"M{cx:.1f} {cy + r * .85:.1f}C{cx - r * 1.5:.1f} {cy - r * .1:.1f} {cx - r * .7:.1f} {cy - r * 1.15:.1f} {cx:.1f} {cy - r * .35:.1f}"
             f"C{cx + r * .7:.1f} {cy - r * 1.15:.1f} {cx + r * 1.5:.1f} {cy - r * .1:.1f} {cx:.1f} {cy + r * .85:.1f}Z")
        return f'<path d="{d}" fill="{ground}"/>'
    if kind == "snow":
        d = ""
        for k in range(6):
            a = k * math.pi / 3
            u, v = math.cos(a), math.sin(a)
            d += f"M{cx:.1f} {cy:.1f}L{cx + r * u:.1f} {cy + r * v:.1f}"
            for side in (.7, -.7):
                d += f"M{cx + r * .55 * u:.1f} {cy + r * .55 * v:.1f}L{cx + r * .55 * u + r * .38 * math.cos(a + side):.1f} {cy + r * .55 * v + r * .38 * math.sin(a + side):.1f}"
        return f'<path d="{d}" stroke="{ground}" stroke-width="{r * .15:.1f}" stroke-linecap="round" fill="none"/>'
    if kind == "tree":
        p = lambda a, b: f"{cx + a * r:.1f} {cy + b * r:.1f}"
        d = f"M{p(0, -1.08)}L{p(.52, -.36)}L{p(.28, -.36)}L{p(.72, .22)}L{p(.4, .22)}L{p(.92, .8)}L{p(.17, .8)}L{p(.17, 1.12)}L{p(-.17, 1.12)}L{p(-.17, .8)}L{p(-.92, .8)}L{p(-.4, .22)}L{p(-.72, .22)}L{p(-.28, -.36)}L{p(-.52, -.36)}Z"
        return f'<path d="{d}" fill="{ground}"/>'
    if kind == "ghost":
        p = lambda a, b: f"{cx + a * r:.1f} {cy + b * r:.1f}"
        d = f"M{p(-.76, 1)}V{cy - r * .2:.1f}A{r * .76:.1f} {r * .84:.1f} 0 0 1 {p(.76, -.2)}V{cy + r:.1f}L{p(.38, .7)}L{p(0, 1)}L{p(-.38, .7)}Z"
        return f'<path d="{d}" fill="{ground}"/><circle cx="{cx - r * .28:.1f}" cy="{cy - r * .2:.1f}" r="{r * .13:.1f}" fill="{col}"/><circle cx="{cx + r * .28:.1f}" cy="{cy - r * .2:.1f}" r="{r * .13:.1f}" fill="{col}"/>'
    if kind == "moon":
        return f'<path d="M{cx + r * .5:.1f} {cy - r * .86:.1f}A{r:.1f} {r:.1f} 0 1 0 {cx + r * .5:.1f} {cy + r * .86:.1f}A{r * .92:.1f} {r * .92:.1f} 0 0 1 {cx + r * .5:.1f} {cy - r * .86:.1f}Z" fill="{ground}"/>'
    if kind == "bat":
        p = lambda a, b: f"{cx + a * r:.1f} {cy + b * r:.1f}"
        half = lambda s: f"L{p(.16 * s, -.42)}L{p(.3 * s, -.1)}Q{p(.74 * s, -.62)} {p(1.18 * s, -.42)}Q{p(.98 * s, -.02)} {p(1.02 * s, .3)}Q{p(.74 * s, .06)} {p(.52 * s, .36)}Q{p(.26 * s, .16)} {p(0, .62)}"
        return f'<path d="M{p(0, -.2)}{half(1)}Z" fill="{ground}"/><path d="M{p(0, -.2)}{half(-1)}Z" fill="{ground}"/>'
    if kind == "leaf":
        p = lambda a, b: f"{cx + a * r:.1f} {cy + b * r:.1f}"
        return (f'<path d="M{p(0, -1.05)}C{p(.95, -.5)} {p(.85, .5)} {p(0, .8)}C{p(-.85, .5)} {p(-.95, -.5)} {p(0, -1.05)}Z" fill="{ground}"/>'
                f'<path d="M{p(0, -.6)}L{p(0, 1.1)}M{p(0, .1)}L{p(.42, -.25)}M{p(0, .1)}L{p(-.42, -.25)}M{p(0, .48)}L{p(.4, .16)}M{p(0, .48)}L{p(-.4, .16)}" stroke="{col}" stroke-width="{r * .1:.1f}" fill="none"/>'
                f'<path d="M{p(0, .74)}L{p(0, 1.14)}" stroke="{ground}" stroke-width="{r * .15:.1f}" stroke-linecap="round"/>')
    return f'<path d="{star(cx, cy, r)}" fill="{ground}"/>'


# the season's own shapes, by the theme names in data/holiday_themes.json; the plain string is Tulsa's: derrick, star, Route 66
CUTS = {"": ["derrick", "star", "66", "star"], "valentines": ["heart", "derrick", "heart", "66"], "pride": ["heart", "star", "66", "heart"],
        "independence_day": ["star", "burst", "66", "star"], "halloween": ["ghost", "moon", "bat", "moon"],
        "friendsgiving": ["leaf", "derrick", "leaf", "66"], "holidays": ["tree", "snow", "star", "snow"]}


def flags(width=1080, n=12, height=130, year=None, theme="", ground=NIGHT, seed=0, cls="flags"):
    """A string of swallow-tail flags across the top, pink and cream, with the shapes cut out. `year` spells the new year."""
    sag = lambda x: height * .12 + height * .17 * (1 - ((x / width) * 2 - 1) ** 2)
    step, out = width / n, []
    kinds = (["burst"] + list(str(year)) + ["burst"]) if year else CUTS.get(theme, CUTS[""])
    k = height / 130
    for i in range(n):
        x, w, h = i * step + step * .08, step * .84, 70 * k
        y = sag(x + w / 2)
        col = PINK if (i + seed) % 2 == 0 else CREAM
        cx = x + w / 2
        body = f"M{x:.1f} {y:.1f}H{x + w:.1f}V{y + h:.1f}L{cx:.1f} {y + h * .82:.1f}L{x:.1f} {y + h:.1f}Z"
        out.append(f'<g><path d="{body}" fill="{col}"/>{_cut(kinds[i % len(kinds)], cx, y + h * .43, min(w, h) * .27, col, ground)}</g>')
    line = "M" + "L".join(f"{q * width / 48:.1f} {sag(q * width / 48):.1f}" for q in range(49))
    return (f'<svg class="{cls}" viewBox="0 0 {width} {height}" aria-hidden="true"><path d="{line}" fill="none" stroke="{CREAM}" '
            f'stroke-opacity=".45" stroke-width="1.6"/>{"".join(out)}</svg>')


def season_flags(day):
    """(year, theme) for a day, from the one calendar every holiday touch uses (content/holiday_theme.py): the new year is
    spelled out, and each season hangs its own shapes."""
    try:
        sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
        from content import holiday_theme as HT
        key = (HT.theme_on(day) or {}).get("key") or ""
    except Exception:  # noqa: BLE001
        key = ""
    if key == "new_year":
        return day.year + (day.month == 12), ""
    return None, key


if __name__ == "__main__":
    import datetime as dt
    y, t = season_flags(dt.date.today())
    page = (f'<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="{FONTS}"><style>:root{{{VARS}}}body{{margin:0;background:var(--night);color:var(--cream);'
            'font:400 18px var(--sans);width:1200px}.r{display:flex;gap:40px;align-items:flex-end;padding:30px}.pk{color:var(--pink)}'
            '.sh{display:inline-flex;align-items:center;gap:10px}.sh i{display:inline-flex;margin-right:3px;color:var(--line-2)}.sh i.on{color:var(--pink)}.sh svg{width:24px;height:31px}</style>'
            f'{flags(1200, 14, 120, year=y, theme=t)}{"".join(flags(1200, 12, 118, theme=k) for k in CUTS)}<div class="r"><span class="pk" style="height:640px">{statue().replace("<svg ", "<svg style=height:640px ", 1)}</span>'
            + "".join(f'<span style="color:{c}">{icon().replace("<svg ", f"<svg style=height:{h}px ", 1)}</span>' for h, c in ((200, CREAM), (96, PINK), (48, CREAM), (34, PINK), (21, PINK), (16, PINK)))
            + "</div><div class=r>" + "".join(score(n) for n in (5, 4, 3)) + "</div>")
    open(sys.argv[1] if len(sys.argv) > 1 else "kit.html", "w", encoding="utf-8").write(page)
