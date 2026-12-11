"""Generate a hand-sketched line drawing of the Tulsa skyline as SVG.

Same pen-on-paper approach as the PV Gays skyline: every outline gets a small
smooth wobble and a short overshoot. Landmarks, left to right: an oil derrick
and the Golden Driller with his hand on it, a prairie sunset, Philtower and its
pyramid roof, the Philcade, Mid-Continent Tower, BOK Tower, First Place Tower,
the zigzag-deco spire of Boston Avenue Methodist Church, the Blue Dome, a
Route 66 shield, the arches of the Cyrus Avery Route 66 bridge over the
Arkansas River, cottonwoods and scissor-tailed flycatchers (the state bird).
"""
import math
import random
import sys

W, H = 1600, 520
rng = random.Random(7)
fills = []    # occluding shapes (drawn first, background colour)
strokes = []  # (d, weight)


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def bez(p0, p1, p2, p3, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def seg(a, b, n=None):
    d = math.dist(a, b)
    n = n or max(2, int(d / 14))
    return [lerp(a, b, i / n) for i in range(n + 1)]


def arc(cx, cy, r, a0, a1, n=20, ry=None):
    ry = ry or r
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def jitter(pts, amp, overshoot):
    if len(pts) < 2:
        return pts
    # overshoot the ends a touch, like a quick pen stroke
    (x0, y0), (x1, y1) = pts[0], pts[1]
    d = math.dist(pts[0], pts[1]) or 1
    start = (x0 - (x1 - x0) / d * overshoot, y0 - (y1 - y0) / d * overshoot)
    (xa, ya), (xb, yb) = pts[-2], pts[-1]
    d = math.dist(pts[-2], pts[-1]) or 1
    end = (xb + (xb - xa) / d * overshoot, yb + (yb - ya) / d * overshoot)
    pts = [start] + pts[1:-1] + [end] if len(pts) > 2 else [start, end]
    ph1, ph2 = rng.uniform(0, 6.28), rng.uniform(0, 6.28)
    f1, f2 = rng.uniform(0.08, 0.16), rng.uniform(0.25, 0.4)
    out = []
    for i, (x, y) in enumerate(pts):
        j = i - 1 if i else 1
        k = i + 1 if i < len(pts) - 1 else i - 1
        tx, ty = pts[k][0] - pts[j][0], pts[k][1] - pts[j][1]
        tl = math.hypot(tx, ty) or 1
        nx, ny = -ty / tl, tx / tl
        off = amp * (math.sin(i * f1 * 6 + ph1) * 0.7 + math.sin(i * f2 * 6 + ph2) * 0.3)
        out.append((x + nx * off, y + ny * off))
    return out


def to_d(pts):
    if len(pts) == 2:
        return f"M{pts[0][0]:.1f} {pts[0][1]:.1f}L{pts[1][0]:.1f} {pts[1][1]:.1f}"
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for i in range(1, len(pts) - 1):
        mx, my = (pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2
        d += f"Q{pts[i][0]:.1f} {pts[i][1]:.1f} {mx:.1f} {my:.1f}"
    d += f"L{pts[-1][0]:.1f} {pts[-1][1]:.1f}"
    return d


def ink(pts, weight=1.0, passes=1, amp=0.9, overshoot=2.5):
    passes = 1  # one clean line per stroke: the doubled pass read as a doodle
    amp, overshoot = amp * 0.55, overshoot * 0.5
    for p in range(passes):
        strokes.append((to_d(jitter(pts, amp * (1 + 0.4 * p), overshoot * (1 + 0.5 * p))), weight * (1 - 0.35 * p)))


def poly(points, weight=1.0, passes=1, closed=False, amp=0.8):
    pts = list(points) + ([points[0]] if closed else [])
    for a, b in zip(pts, pts[1:]):
        ink(seg(a, b), weight, passes, amp)


def occlude(points):
    fills.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points) + "Z")


GROUND = 392
SUN = (420, GROUND)
BRIDGE_X0 = 1272


def box(x0, y0, x1, y1, w=1.0):
    occlude([(x0, y1), (x0, y0), (x1, y0), (x1, y1)])
    poly([(x0, y1), (x0, y0), (x1, y0), (x1, y1)], w)


def vlines(x0, x1, y0, y1, step, w=0.4):
    x = x0 + step
    while x < x1 - step / 2:
        ink(seg((x, y0), (x, y1)), w, 1, 0.25, 0.4)
        x += step


def hlines(x0, x1, y0, y1, step, w=0.4):
    y = y0 + step
    while y < y1 - step / 2:
        ink(seg((x0 + 4, y), (x1 - 4, y)), w, 1, 0.25, 0.4)
        y += step


def scissortail(x, y, s):
    ink(bez((x - 11 * s, y - 3 * s), (x - 7 * s, y - 9 * s), (x - 3 * s, y - 6 * s), (x, y), 8), 0.8)
    ink(bez((x, y), (x + 3 * s, y - 6 * s), (x + 7 * s, y - 9 * s), (x + 11 * s, y - 3 * s), 8), 0.8)
    ink(bez((x, y), (x + 10 * s, y + 3 * s), (x + 22 * s, y + 3 * s), (x + 34 * s, y + 1 * s), 10), 0.55)
    ink(bez((x, y), (x + 10 * s, y + 6 * s), (x + 20 * s, y + 10 * s), (x + 31 * s, y + 13 * s), 10), 0.55)


def cottonwood(x, h, r):
    """Round, bumpy cottonwood crown on a short trunk."""
    cy = GROUND - h + r * 0.85
    ink(seg((x - 2, GROUND), (x - 1, cy + r * 0.55)), 0.9)
    ink(seg((x + 3, GROUND), (x + 2, cy + r * 0.55)), 0.6)
    ink(seg((x, cy + r * 0.62), (x - r * 0.3, cy + r * 0.25)), 0.5)
    pts = []
    for i in range(0, 73):
        t = math.radians(i * 5)
        bump = 1 + 0.09 * abs(math.sin(t * 4.5))
        pts.append((x + r * bump * math.cos(t), cy + r * 0.78 * bump * math.sin(t)))
    occlude(pts)
    ink(pts, 0.8, 1, 0.5, 0)


# ---------------- sky -----------------
ink(arc(*SUN, 44, 180, 360, 30), 1.2)
for a in range(195, 350, 18):
    r0, r1 = 60, 60 + (14 if a % 36 else 24)
    ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
    ink(seg((SUN[0] + r0 * ca, SUN[1] + r0 * sa), (SUN[0] + r1 * ca, SUN[1] + r1 * sa), 2), 0.7, 1)
for w, y in [(80, 404), (58, 414), (38, 424), (20, 434)]:
    ink(seg((SUN[0] - w / 2 + rng.uniform(-4, 4), y), (SUN[0] + w / 2, y)), 0.6, 1)
for bx, by, s in [(486, 214, 1.0), (532, 196, 0.8), (1262, 150, 0.9), (1318, 172, 0.7)]:
    scissortail(bx, by, s)

# ---------------- prairie, derrick, Golden Driller -----------------
ink(bez((0, 362), (40, 360), (90, 384), (146, GROUND), 18), 0.8, 1)
for x in range(8, 140, 13):
    y = 362 + (x / 146) ** 1.6 * 30 + rng.uniform(4, 10)
    ink(seg((x, y), (x + 3, y - 7), 2), 0.45, 1, 0.2)
ink(seg((0, GROUND), (BRIDGE_X0, GROUND)), 1.0)

DL, DR, DT = (150, 206), (172, 186), 204          # derrick legs: base x, top x
ink(seg((DL[0], GROUND), (DR[0], DT)), 1.1)
ink(seg((DL[1], GROUND), (DR[1], DT)), 1.1)
levels = [GROUND - k * 31 for k in range(0, 7)] + [DT]


def leg_x(y, side):
    t = (GROUND - y) / (GROUND - DT)
    return DL[side] + (DR[side] - DL[side]) * t


for ya, yb in zip(levels, levels[1:]):
    ink(seg((leg_x(yb, 0), yb), (leg_x(yb, 1), yb)), 0.6, 1, 0.3)
    ink(seg((leg_x(ya, 0), ya), (leg_x(yb, 1), yb)), 0.45, 1, 0.3)
    ink(seg((leg_x(ya, 1), ya), (leg_x(yb, 0), yb)), 0.45, 1, 0.3)
box(167, 194, 191, DT, 0.9)
ink(seg((179, 194), (179, 176)), 0.8)
poly([(179, 176), (194, 181), (179, 186)], 0.7)

# the Golden Driller: hard hat, belt buckle, one hand on the derrick
ink(arc(256, 239, 10, 0, 360, 20), 1.0)
ink(arc(256, 234, 12, 180, 360, 16), 1.1)
ink(seg((240, 234), (272, 234)), 1.1)
ink(seg((252, 249), (252, 256)), 0.8)
ink(seg((260, 249), (260, 256)), 0.8)
ink([(236, 258)] + bez((236, 258), (238, 275), (240, 288), (241, 300), 10)[1:], 1.1)
ink([(278, 258)] + bez((278, 258), (276, 275), (273, 288), (272, 300), 10)[1:], 1.1)
ink(seg((236, 258), (278, 258)), 1.0)
ink(seg((240, 300), (273, 300)), 1.0)
ink(seg((240, 306), (273, 306)), 1.0)
box(252, 299, 261, 307, 0.8)
ink(seg((240, 306), (233, GROUND)), 1.1)
ink(seg((254, 322), (248, GROUND)), 1.0)
ink(seg((259, 322), (265, GROUND)), 1.0)
ink(seg((273, 306), (281, GROUND)), 1.1)
ink(bez((254, 322), (255, 318), (258, 318), (259, 322), 6), 0.9)
for bx in (228, 262):
    ink(seg((bx, GROUND - 1), (bx + 21, GROUND - 1)), 1.3)
ink([(237, 262), (217, 240), (189, 220)], 1.1)
ink([(242, 272), (222, 250), (193, 228)], 1.0)
ink([(278, 262), (292, 282), (275, 300)], 1.1)
ink([(274, 270), (284, 283), (272, 293)], 0.9)

# ---------------- downtown -----------------
box(588, 300, 676, GROUND)                         # Philtower base
hlines(588, 676, 300, GROUND, 14)
box(600, 168, 664, 300)                            # Philtower shaft
vlines(600, 664, 176, 296, 9)
occlude([(600, 168), (632, 110), (664, 168)])
poly([(600, 168), (632, 110), (664, 168)], 1.1)   # the pyramid roof
for k in range(1, 4):
    y = 168 - k * 13
    dx = (168 - y) * 32 / 58
    ink(seg((600 + dx, y), (664 - dx, y)), 0.45, 1, 0.2)
box(626, 98, 638, 112, 0.9)
ink(seg((632, 98), (632, 82)), 0.8)

phil = [(676, 300), (690, 300), (690, 292), (704, 292), (704, 284), (736, 284), (736, 292),
        (750, 292), (750, 300), (764, 300), (764, GROUND)]
occlude([(676, GROUND)] + phil)
poly(phil, 1.0)                                    # Philcade, stepped deco top
hlines(676, 764, 300, GROUND, 13)

box(770, 290, 866, GROUND)                         # Mid-Continent: Cosden base
hlines(770, 866, 290, GROUND, 14)
box(786, 150, 850, 290)                            # the tower
vlines(786, 850, 158, 286, 8)
poly([(792, 150), (792, 136), (844, 136), (844, 150)], 1.0)
poly([(800, 136), (800, 124), (836, 124), (836, 136)], 0.9)
for px in (792, 844):
    poly([(px - 4, 136), (px, 120), (px + 4, 136)], 0.8)
poly([(813, 124), (818, 98), (823, 124)], 0.9)

box(880, 86, 958, GROUND)                          # BOK Tower, the tall one
ink(seg((884, 94), (954, 94)), 0.6)
vlines(880, 958, 98, GROUND - 4, 6, 0.38)

box(976, 176, 1040, GROUND)                        # First Place Tower
hlines(976, 1040, 176, GROUND, 10)

# Boston Avenue Methodist Church: zigzag-deco spire over the nave
box(1064, 330, 1216, GROUND)
zz = []
for i, x in enumerate(range(1068, 1214, 8)):
    zz.append((x, 340 if i % 2 == 0 else 347))
ink(zz, 0.6, 1, 0.2, 0)
for x in range(1076, 1212, 18):
    ink(seg((x, 356), (x, 384)), 0.45, 1, 0.2)
box(1122, 186, 1158, 330)
for x in (1129, 1135, 1140, 1145, 1151):
    ink(seg((x, 190), (x, 326)), 0.45, 1, 0.2)
box(1126, 168, 1154, 186, 0.9)
for x in (1133, 1140, 1147):
    ink(seg((x, 170), (x, 184)), 0.4, 1, 0.1)
box(1131, 152, 1149, 168, 0.9)
box(1135, 140, 1145, 152, 0.8)
poly([(1135, 140), (1140, 104), (1145, 140)], 0.9)

box(1238, 338, 1296, GROUND)                        # the Blue Dome
ink(arc(1267, 338, 24, 180, 360, 20, 17), 1.0)
ink(seg((1267, 321), (1267, 309)), 0.8)
ink(arc(1267, 307, 2.5, 0, 360, 8), 0.6)
for x in (1250, 1267, 1284):
    ink(seg((x, 352), (x, 380)), 0.45, 1, 0.2)

cottonwood(1404, 90, 36)
cottonwood(1478, 70, 27)
cottonwood(1556, 84, 33)

# Route 66 shield on its post
ink(seg((1340, GROUND), (1340, 300)), 1.0)
ink(seg((1344, GROUND), (1344, 300)), 0.6)
shield = (bez((1316, 250), (1322, 244), (1332, 244), (1342, 250), 8) +
          bez((1342, 250), (1352, 244), (1362, 244), (1368, 250), 8)[1:] +
          seg((1368, 250), (1368, 272))[1:] +
          bez((1368, 272), (1368, 288), (1352, 296), (1342, 302), 10)[1:] +
          bez((1342, 302), (1332, 296), (1316, 288), (1316, 272), 10)[1:] +
          seg((1316, 272), (1316, 250))[1:])
occlude(shield)
ink(shield, 1.1)
ink(seg((1320, 258), (1364, 258)), 0.5)
for cx in (1334, 1350):
    ink(bez((cx + 5, 264), (cx - 2, 262), (cx - 6, 270), (cx - 5, 278), 10), 0.9)
    ink(arc(cx, 280, 5, 0, 360, 14), 0.9)

# ---------------- Cyrus Avery Route 66 bridge over the Arkansas -----------------
ink(seg((BRIDGE_X0, 398), (W, 398)), 0.8)
ink(seg((BRIDGE_X0, 404), (W, 404)), 1.1)
ink(seg((BRIDGE_X0, 412), (W, 412)), 1.0)
for x in range(BRIDGE_X0 + 4, W, 11):
    ink(seg((x, 398), (x, 404)), 0.4, 1, 0.1, 0)
piers = list(range(BRIDGE_X0 + 18, W + 60, 64))
for px in piers:
    ink(seg((px - 4, 412), (px - 4, 462)), 0.8)
    ink(seg((px + 4, 412), (px + 4, 462)), 0.8)
for a, b in zip(piers, piers[1:]):
    ink(arc((a + b) / 2, 462, (b - a) / 2 - 4, 180, 360, 20, 38), 0.9)

# ---------------- the Arkansas River -----------------
for y in range(418, 512, 20):
    x = rng.uniform(-40, 20) + (y % 40) * 1.5
    while x < W:
        w = rng.uniform(18, 30)
        near_sun = abs(x - SUN[0]) < 70 and y < 440
        under_bridge = x + w > BRIDGE_X0 - 6 and y < 470
        if not (near_sun or under_bridge):
            ink(bez((x, y), (x + w * 0.3, y - 5), (x + w * 0.6, y - 5), (x + w, y), 8), 0.55, 1, 0.3, 1)
        x += w + rng.uniform(60, 150)

svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice" '
       'class="tg-skyline" aria-hidden="true" focusable="false">',
       '<defs><radialGradient id="tgSun" cx="420" cy="392" r="420" gradientUnits="userSpaceOnUse">'
       '<stop offset="0" stop-color="#ff5fa2" stop-opacity=".22"/>'
       '<stop offset=".5" stop-color="#b9a6ff" stop-opacity=".07"/>'
       '<stop offset="1" stop-color="#b9a6ff" stop-opacity="0"/></radialGradient></defs>',
       # colors live in the file so it works as a plain <img> (the homepage loads it that way)
       '<style>.occlude path{fill:#0a0a0a}.ink path{stroke:#f3e9f2;stroke-opacity:.62}</style>',
       f'<rect x="0" y="0" width="{W}" height="{H}" fill="url(#tgSun)"/>',
       '<g class="occlude">' + "".join(f'<path d="{d}"/>' for d in fills) + "</g>",
       '<g class="ink" fill="none" stroke-linecap="round" stroke-linejoin="round">']
for d, wgt in strokes:
    svg.append(f'<path d="{d}" stroke-width="{wgt:.2f}"/>')
svg.append("</g></svg>")
out = sys.argv[1] if len(sys.argv) > 1 else "skyline.svg"
with open(out, "w", encoding="utf-8") as f:
    f.write("".join(svg))
print(out, len(strokes), "strokes", len(fills), "fills")
