"""The week as a night drive: five neon signs along Route 66, one event each (2026-12-24).

Why: carousel reach went from 372 (Oct 26) to 77 (Dec 21), and 2,200 of 2,535 views in 28 days came from people who
already follow. The account had never posted a Reel, which is the format Instagram shows to people who don't.
Pass mark, from the Dec 5 review: reach above 332 on at least 3 of the first 4.

    python tools/weekly_reel.py                 draw this week's reel and check the file; posts nothing
    python tools/weekly_reel.py --week 2026-W52
    python tools/weekly_reel.py --try-upload    also let Instagram process it, unpublished
    python tools/weekly_reel.py --post          publish it. Only after this week's approved carousel is live

It shows only events from the approved deck (slide_manifest.json), at most one a day, never an online one. It refuses
when the carousel is not up, when any line does not fit its sign, or when the file is not what Instagram asks for.
The sound is synthesized here. Exit 0 = ok or nothing to do, 1 = failed, 2 = refused.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

W, H, FPS = 1080, 1920, 30
TEMPO = 100
BAR = 240 / TEMPO
STOP, GO = BAR, .46  # one bar per sign, the last .46s of it is the drive to the next
GAP = 1500           # distance between signs
GROUND = 1560
PINK, LAV, SKY_, MINT, ROSE, WHITE = (255, 20, 147), (190, 150, 255), (90, 200, 255), (120, 255, 190), (255, 120, 150), (255, 255, 255)
COLORS = [PINK, SKY_, LAV, MINT, ROSE, PINK, LAV]
WIN = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def font(kind, size):
    return ImageFont.truetype(str({"deco": ROOT / "fonts" / "PoiretOne-Regular.ttf", "bold": WIN / "segoeuib.ttf", "semi": WIN / "seguisb.ttf"}[kind]), size)


# ------------------------------------------------------------------------- the events
def key(name):
    return re.sub(r"\W+", "", name.lower())[:30]


def monday_of(week):
    y, w = week.split("-W")
    return date.fromisocalendar(int(y), int(w), 1)


NOT_A_NIGHT_OUT = re.compile(r"\b(zoom|online|virtual|webinar|support|group|therapy|clinic|meeting|meditation)\b|cancel|postpon", re.I)


def tier(e, fresh=None):
    """The site's own order (Dec 23): new gay events, then citywide ones, then weekly bar nights, then small filler."""
    from eotw_selector import is_weekly_bar
    if is_weekly_bar(e, fresh):
        return 1
    if e.get("lgbtq_relevant") and (e.get("flamingo") or 0) >= 4:
        return 3
    return 2 if (e.get("flamingo") or 0) >= 2 else 0


def choose(manifest, still_on, fresh=None):
    """The best pick of each day, then the best five days, in date order. Left out: anything online, a support group, a
    memorial (the jokes on these signs don't belong next to one), and a deck pick that has since left the website. On
    Dec 24 the deck still had a drag show at a bar that had closed for the night."""
    from content.holiday_theme import is_solemn
    lead = {(e["name"], e["date"]) for e in manifest.get("eotw") or []}
    pool = [(i, e) for rows in manifest["featured_by_day"].values() for i, e in enumerate(rows)
            if short_venue(e.get("venue")) and short_time(e.get("time")) and not e.get("never_feature") and (e["date"], key(e["name"])) in still_on
            and not NOT_A_NIGHT_OUT.search(f"{e['name']} {e['venue']}") and not is_solemn(e)]
    pool.sort(key=lambda x: ((x[1]["name"], x[1]["date"]) in lead, tier(x[1], fresh), x[1].get("flamingo") or 0, -x[0]), reverse=True)
    days, shows, out = set(), set(), []
    for _, e in pool:  # one a day, and each show once: Hamlet ran three nights in W45
        if len(out) < 5 and e["date"] not in days and key(e["name"]) not in shows:
            days.add(e["date"])
            shows.add(key(e["name"]))
            out.append(e)
    return sorted(out, key=lambda e: e["date"])


def short_time(t):
    p = re.findall(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M", t or "", re.I)
    f = lambda x: x[0] + (":" + x[1] if x[1] not in ("", "00") else "") + x[2].lower() + "m"
    return f(p[0]) if p else ""


def short_venue(v):
    from content.image_maker import clean_venue
    from tools.venue_now import venue_of
    bar = venue_of({"venue": v or ""})  # "1338 E 3rd St" is the Eagle
    name = bar["name"] if bar else clean_venue(v or "")
    return "" if re.fullmatch(r"(main |upstairs )?(hall|room|lobby)|\d.*", name.strip(), re.I) else name.strip()


def tidy(name):
    from tools.venue_now import nice
    s = nice(re.sub(r"\s*[\u2014\u2013|]\s*", ": ", re.sub(r"\s+:", ":", name)))
    return re.sub(r"\s*\((?:19|20)\d\d\)$", "", s)


def load(week):
    folder, why = ROOT / "data" / "posts" / week, []
    mf = folder / "slide_manifest.json"
    if not mf.exists():
        return None, [f"no deck for {week}"]
    m = json.loads(mf.read_text(encoding="utf-8"))
    from eotw_selector import Freshness
    r = ROOT / "data" / "events" / f"{week}_rendered.json"
    site = json.loads(r.read_text(encoding="utf-8"))["events"] if r.exists() else []
    ev = choose(m, {(e["date"], key(e["name"])) for e in site}, Freshness.for_week(week))
    if len(ev) < 4:
        why.append(f"only {len(ev)} events fit a reel this week")
    a, b = monday_of(week).isoformat(), (monday_of(week) + timedelta(6)).isoformat()
    why += [f"{e['name']} is dated {e['date']}, outside the week" for e in ev if not a <= e["date"] <= b]
    total = len(site)
    if not total:
        why.append("the website's list for the week is missing")
    return dict(events=ev, total=total, monday=monday_of(week)), why


def write_caption(d):
    a, b = d["monday"], d["monday"] + timedelta(6)
    out = [f"Your gay week in Tulsa, {a:%B} {a.day} to {b.strftime('%B ') if b.month != a.month else ''}{b.day}. Real pants required, honey.", ""]
    out += [f"{date.fromisoformat(e['date']):%A}: {tidy(e['name'])}, {short_venue(e['venue'])}, {short_time(e['time'])}" for e in d["events"]]
    return "\n".join(out + ["", f"All {d['total']} events this week are at tulsagays.com.", "", "#TulsaGays #GayTulsa #TulsaLGBTQ #TulsaEvents #Route66"])


# ------------------------------------------------------------------------- the signs
def glow(tubes):
    """Tubes on black in, lit neon out: a hot core with three sizes of halo."""
    small = tubes.resize((tubes.width // 4, tubes.height // 4))
    far = small.filter(ImageFilter.GaussianBlur(14)).resize(tubes.size)
    mid = small.filter(ImageFilter.GaussianBlur(5)).resize(tubes.size)
    near = tubes.filter(ImageFilter.GaussianBlur(5))
    out = ImageChops.screen(ImageChops.screen(far.point(lambda v: min(255, int(v * 1.1))), mid.point(lambda v: min(255, int(v * .75)))), near)
    return ImageChops.screen(out, tubes)


def wrap(text, f, width):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if f.getlength(t) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur]


def fit(text, kind, big, small, width, rows, tall=9999):
    for s in range(big, small - 1, -3):
        f = font(kind, s)
        ls = wrap(text, f, width)
        if len(ls) <= rows and len(ls) * int(s * 1.13) <= tall and all(f.getlength(x) <= width for x in ls):
            return f, ls
    raise ValueError(f"does not fit its sign: {text}")


SW, SH = 1080, 1160  # one sign's own canvas; its panel is inset by 70


def panel_box():
    return 70, 60, SW - 70, SH - 60


def sign(kind, color, **k):
    """Returns (dark panel with alpha, lit tubes). Text is measured first, so a line that won't fit stops the run."""
    x0, y0, x1, y1 = panel_box()
    dark = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dark)
    cut = 90
    shape = [(x0 + cut, y0), (x1 - cut, y0), (x1, y0 + cut), (x1, y1 - cut), (x1 - cut, y1), (x0 + cut, y1), (x0, y1 - cut), (x0, y0 + cut)]
    dd.polygon(shape, fill=(16, 11, 24, 255), outline=(60, 48, 80, 255), width=6)
    t = Image.new("RGB", (SW, SH), 0)
    d = ImageDraw.Draw(t)
    inner = [(x + (34 if x < SW / 2 else -34) * (1 if x in (x0, x1) else .6), y + (34 if y < SH / 2 else -34) * (1 if y in (y0, y1) else .6)) for x, y in shape]
    d.line(inner + inner[:2], fill=color, width=7, joint="curve")

    def center(y, text, f, fill, stroke=0):
        d.text((SW / 2, y), text, font=f, fill=fill, anchor="ma", stroke_width=stroke, stroke_fill=fill)

    wide = x1 - x0 - 150
    if kind == "open":
        f, _ = fit(f"{k['n']} REASONS", "deco", 190, 120, wide, 1)
        center(y0 + 150, f"{k['n']} REASONS", f, PINK, 4)
        f, ls = fit("to put on real pants this week", "bold", 100, 70, wide, 3)
        y = y0 + 400
        for ln in ls:
            center(y, ln, f, WHITE)
            y += int(f.size * 1.18)
        a, b = k["monday"], k["monday"] + timedelta(6)
        center(y1 - 235, f"TULSA · {a:%b} {a.day} to {b.strftime('%b ')}{b.day}".upper().replace(" TO ", " to "), fit(f"TULSA · {a:%b} {a.day} to {b:%b} {b.day}", "bold", 56, 40, wide, 1)[0], SKY_)
    elif kind == "close":
        center(y0 + 105, "TULSA", font("deco", 210), WHITE, 5)
        center(y0 + 330, "GAYS", font("deco", 210), PINK, 5)
        center(y0 + 620, f"{k['total']} things to do this week", fit(f"{k['total']} things to do this week", "bold", 72, 50, wide, 1)[0], WHITE)
        center(y0 + 735, "tulsagays.com", font("bold", 96), SKY_)
        center(y1 - 150, "Send this to your hermit friend", fit("Send this to your hermit friend", "semi", 50, 36, wide, 1)[0], LAV)
    else:
        e = k["event"]
        day = date.fromisoformat(e["date"])
        f, _ = fit(f"{day:%A}".upper(), "deco", 170, 90, wide, 1)
        center(y0 + 105, f"{day:%A}".upper(), f, color, 4)
        f, ls = fit(tidy(e["name"]), "bold", 108, 54, wide, 5, 385)
        step = int(f.size * 1.13)
        y = y0 + 318 + max(0, (400 - step * len(ls)) // 2)
        for ln in ls:
            center(y, ln, f, WHITE)
            y += step
        center(y0 + 722, short_time(e["time"]), font("deco", 142), color, 4)
        center(y1 - 122, short_venue(e["venue"]), fit(short_venue(e["venue"]), "bold", 56, 34, wide, 1)[0], WHITE)
    return dark, glow(t)


def bulbs(phase):
    """The chasing marquee bulbs round the edge of every sign."""
    x0, y0, x1, y1 = panel_box()
    cut, im = 90, Image.new("RGB", (SW, SH), 0)
    p = [(x0 + cut, y0), (x1 - cut, y0), (x1, y0 + cut), (x1, y1 - cut), (x1 - cut, y1), (x0 + cut, y1), (x0, y1 - cut), (x0, y0 + cut)]
    d, n = ImageDraw.Draw(im), 0
    for (ax, ay), (bx, by) in zip(p, p[1:] + p[:1]):
        k = max(1, round(math.hypot(bx - ax, by - ay) / 47))
        for i in range(k):
            x, y = ax + (bx - ax) * i / k, ay + (by - ay) * i / k
            c = (255, 214, 140) if n % 3 == phase else (96, 66, 34)
            r = 9 if n % 3 == phase else 7
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)
            n += 1
    return ImageChops.screen(im.resize((SW // 3, SH // 3)).filter(ImageFilter.GaussianBlur(6)).resize((SW, SH)), im)


# ------------------------------------------------------------------------- the road
def backdrop():
    g = np.linspace(0, 1, H)[:, None]
    a = np.array([9, 7, 20])[None] * (1 - g) + np.array([58, 16, 62])[None] * g
    im = Image.fromarray(np.repeat(a[:, None, :], W, 1).astype("uint8"))
    d, r = ImageDraw.Draw(im), np.random.default_rng(66)
    for _ in range(170):
        x, y, s = int(r.integers(0, W)), int(r.integers(0, 1250)), int(r.integers(90, 230))
        d.ellipse((x, y, x + (2 if s > 170 else 1), y + (2 if s > 170 else 1)), fill=(s, s, min(255, s + 20)))
    return im


def skyline(width):
    """Stepped art deco blocks, not real buildings."""
    im = Image.new("RGBA", (width, 620), (0, 0, 0, 0))
    d, r, x = ImageDraw.Draw(im), np.random.default_rng(1926), 0
    while x < width:
        w, h = int(r.integers(90, 190)), int(r.integers(150, 520))
        for s in range(3):
            i = s * w // 7
            top = 620 - h + (2 - s) * -34 + 68
            d.rectangle((x + i, top, x + w - i, 620), fill=(25, 13, 40, 255))
        if h > 380:
            d.line((x + w / 2, 620 - h - 60, x + w / 2, 620 - h + 20), fill=(25, 13, 40, 255), width=6)
        for wy in range(620 - h + 90, 600, 30):
            for wx in range(x + 16, x + w - 16, 24):
                if r.random() < .22:
                    d.rectangle((wx, wy, wx + 7, wy + 12), fill=(255, 196, 120, 120))
        x += w + int(r.integers(4, 26))
    return im


def ease(x):
    x = min(1, max(0, x))
    return x * x * x * (x * (6 * x - 15) + 10)


def camera(t, n):
    i = min(n - 1, int(t / STOP))
    u = t - i * STOP
    go = ease((u - (STOP - GO)) / GO) if i < n - 1 else 0
    return (i + go) * GAP + 26 * (u / STOP - .5) * (1 - go), i, u


def power(i, t):
    """How lit sign i is: dead, two stutters as you roll up, then on."""
    if i == 0:
        return 1
    u = t - i * STOP + .16
    return 0 if u < 0 else 1 if u < .05 else .15 if u < .11 else .9 if u < .16 else .3 if u < .20 else 1


_S = {}


def _setup(folder):
    L = lambda n: Image.open(f"{folder}/{n}.png")
    n = len(list(Path(folder).glob("lit*.png")))
    _S.update(n=n, bg=L("bg").convert("RGB"), city=L("city"), dark=[L(f"dark{i}") for i in range(n)], lit=[L(f"lit{i}").convert("RGB") for i in range(n)],
              ref=[L(f"ref{i}").convert("RGB") for i in range(n)], bulbs=[L(f"bulb{i}").convert("RGB") for i in range(3)], dir=folder)


def _view(t):
    S = _S
    cam, _, _ = camera(t, S["n"])
    im = S["bg"].copy()
    c = int(cam * .22) % (S["city"].width - W)
    piece = S["city"].crop((c, 0, c + W, 620))
    im.paste(piece, (0, GROUND - 620), piece)
    d = ImageDraw.Draw(im)
    d.rectangle((0, GROUND, W, H), fill=(13, 9, 22))
    d.rectangle((0, GROUND, W, GROUND + 5), fill=(70, 45, 92))
    off = int(cam * 1.35) % 260
    for x in range(-260 - off, W + 260, 260):
        d.polygon([(x, GROUND + 196), (x + 150, GROUND + 196), (x + 140, GROUND + 212), (x - 10, GROUND + 212)], fill=(222, 178, 72))
    ph = int(t * TEMPO / 60 * 2) % 3
    for i in range(S["n"]):
        x = int(i * GAP - cam)
        if x <= -SW or x >= W:
            continue
        for px in (300, 760):
            d.rectangle((x + px, 1300, x + px + 22, GROUND + 2), fill=(38, 28, 54))
        im.paste(S["dark"][i], (x, 230), S["dark"][i])
        p = power(i, t)
        if p:
            box = (max(0, x), 230, min(W, x + SW), 230 + SH)
            src = (box[0] - x, 0, box[2] - x, SH)
            up = ImageChops.screen(S["lit"][i].crop(src), S["bulbs"][ph].crop(src))
            up = up if p == 1 else up.point(lambda v: int(v * p))
            im.paste(ImageChops.screen(im.crop(box), up), box[:2])
            rb = (box[0], GROUND + 6, box[2], H)
            rf = S["ref"][i].crop((src[0], 0, src[2], H - GROUND - 6))
            im.paste(ImageChops.screen(im.crop(rb), rf if p == 1 else rf.point(lambda v: int(v * p))), rb[:2])
    return im


def _shoot(rng):
    for f in range(*rng):
        t = f / FPS
        v = abs(camera(t + 1 / FPS, _S["n"])[0] - camera(t, _S["n"])[0])
        if v > 40:  # a real shutter smears a fast pan
            k = 11
            acc = sum(np.asarray(_view(t + j / k / FPS * .7), "float32") for j in range(k)) / k
            im = Image.fromarray(acc.astype("uint8"))
        else:
            im = _view(t)
        im.save(f"{_S['dir']}/f{f:05d}.jpg", quality=94, subsampling=0)


# ------------------------------------------------------------------------- the sound
def soundtrack(path, secs, stops):
    sr = 44100
    n = int(secs * sr)
    out, rng, beat = np.zeros((n + sr * 2, 2)), np.random.default_rng(1970), 60 / TEMPO
    f0 = lambda m: 440 * 2 ** ((m - 69) / 12)

    def saw(freq, k, harm=18):
        t = np.arange(k) / sr
        return sum(np.sin(2 * np.pi * freq * h * t + h) / h for h in range(1, harm) if freq * h < 9000)

    def lay(sig, at, g, pan=.5):
        i = int(at * sr)
        if 0 <= i < n:
            s = sig[: len(out) - i]
            out[i:i + len(s), 0] += g * s * math.cos(pan * math.pi / 2) * 1.41
            out[i:i + len(s), 1] += g * s * math.sin(pan * math.pi / 2) * 1.41

    fall = lambda k, d: np.exp(-np.arange(k) / (d * sr))
    prog = [(45, (57, 60, 64)), (41, (53, 57, 60)), (48, (55, 60, 64)), (43, (55, 59, 62))]
    kk = int(.3 * sr)
    kick = np.sin(2 * np.pi * np.cumsum(50 + 100 * np.exp(-np.arange(kk) / (.022 * sr))) / sr) * fall(kk, .11)
    sk = int(.26 * sr)
    snare = (np.diff(rng.standard_normal(sk), prepend=0) * .7 + np.sin(2 * np.pi * 185 * np.arange(sk) / sr)) * fall(sk, .07)
    hk = int(.05 * sr)
    hat = np.diff(np.diff(rng.standard_normal(hk), prepend=0), prepend=0) * fall(hk, .011)
    eighth = int(beat / 2 * sr * .92)
    for b in range(stops):
        root, ch = prog[b % 4]
        t0, end = b * BAR, b == stops - 1
        q = int((BAR if not end else secs - t0) * sr)
        pad = sum(saw(f0(m) * c, q, 7) for m in ch for c in (.997, 1.004)) * np.minimum(np.arange(q) / (.25 * sr), 1)
        lay(pad, t0, .04)
        for i in range(8):
            e = np.minimum(np.arange(eighth) / 90, 1) * fall(eighth, .16)
            lay(saw(f0(root - 12 if i % 4 != 3 else root), eighth, 9) * e, t0 + i * beat / 2, .08)
            if b:
                m = (ch + (ch[0] + 12,))[(i * 2) % 4 if i % 2 == 0 else (i + 2) % 4] + 12
                for echo, g in ((0, .15), (.375 * beat * 2, .06), (.75 * beat * 2, .028)):
                    lay(saw(f0(m), eighth, 6) * fall(eighth, .09), t0 + i * beat / 2 + echo, g, .25 if i % 2 else .75)
            lay(hat, t0 + i * beat / 2 + beat / 4, .10, .62)
        for i in range(4):
            lay(kick, t0 + i * beat, .34)
            if i % 2:
                lay(snare, t0 + i * beat, .15)
        if b:  # the tube catching
            z = int(.19 * sr)
            tt = np.arange(z) / sr
            lay(np.sign(np.sin(2 * np.pi * 120 * tt)) * rng.uniform(.3, 1, z) * ((tt < .05) | ((tt > .11) & (tt < .16)) | (tt > .175)), t0 - .16, .035)
    out = out[:n]
    out[-int(.6 * sr):] *= np.linspace(1, 0, int(.6 * sr))[:, None]
    out = np.tanh(1.3 * out / np.abs(out).max())
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((out / np.abs(out).max() * 30500).astype("<i2").tobytes())


# ------------------------------------------------------------------------- build and check
def build(d, dest):
    signs = [sign("open", PINK, monday=d["monday"], n=len(d["events"]))] + [sign("event", COLORS[i + 1], event=e) for i, e in enumerate(d["events"])] + [sign("close", PINK, total=d["total"])]
    secs = round(len(signs) * STOP + .5, 2)
    with tempfile.TemporaryDirectory() as tmp:
        backdrop().save(f"{tmp}/bg.png", compress_level=1)
        skyline(3600).save(f"{tmp}/city.png", compress_level=1)
        for i in range(3):
            bulbs(i).save(f"{tmp}/bulb{i}.png", compress_level=1)
        for i, (dark, lit) in enumerate(signs):
            dark.save(f"{tmp}/dark{i}.png", compress_level=1)
            lit.save(f"{tmp}/lit{i}.png", compress_level=1)
            wet = lit.crop((0, SH - (H - GROUND) - 60, SW, SH - 60)).transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(16))
            fade = np.linspace(.5, .05, wet.height)[:, None, None]
            Image.fromarray((np.asarray(wet) * fade).astype("uint8")).save(f"{tmp}/ref{i}.png", compress_level=1)
        n = int(secs * FPS)
        cuts = [(a, min(n, a + 24)) for a in range(0, n, 24)]
        with Pool(8, _setup, (tmp,)) as pool:
            pool.map(_shoot, cuts, chunksize=1)
        soundtrack(f"{tmp}/s.wav", secs, len(signs))
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{tmp}/f%05d.jpg", "-i", f"{tmp}/s.wav", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-profile:v", "high",
                        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-g", "60",
                        "-af", "highpass=f=42,bass=g=-6:f=110,equalizer=f=1800:t=q:w=0.8:g=3,loudnorm=I=-14:TP=-2,alimiter=limit=0.8:level=false,aresample=44100",  # a phone speaker plays nothing under about 150 Hz
                        "-c:a", "aac", "-b:a", "192k", "-t", str(secs), "-movflags", "+faststart", str(dest)], check=True, timeout=240)


def inspect(p):
    q = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p)], capture_output=True, text=True, check=True).stdout)
    v = [s for s in q["streams"] if s["codec_type"] == "video"][0]
    a = [s for s in q["streams"] if s["codec_type"] == "audio"]
    loud = re.search(r"mean_volume: (-?[\d.]+)", subprocess.run(["ffmpeg", "-i", str(p), "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr)
    r = {"path": str(p), "w": v["width"], "h": v["height"], "codec": v["codec_name"], "audio": a[0]["codec_name"] if a else None, "secs": round(float(q["format"]["duration"]), 1),
         "bytes": int(q["format"]["size"]), "mean_db": float(loud.group(1)) if loud else -99}
    wrong = [k for k, want in (("w", W), ("h", H), ("codec", "h264"), ("audio", "aac")) if r[k] != want]
    wrong += [] if 10 <= r["secs"] <= 30 else ["length"]
    wrong += [] if r["mean_db"] > -30 else ["silent"]
    return r, wrong


# ------------------------------------------------------------------------- Instagram
def upload(video, text):
    """Uploads the bytes straight to Instagram and waits until it has processed them. Nothing is public yet."""
    import requests
    import tools.post_weekly as pw
    r = requests.post(f"{pw.API_BASE}/{pw.IG_ID}/media", data={"media_type": "REELS", "upload_type": "resumable", "caption": text, "share_to_feed": "true",
                                                              "thumb_offset": "900", "access_token": pw.PAGE_TOKEN}, timeout=60).json()
    if "id" not in r:
        raise RuntimeError((r.get("error") or {}).get("message", "no container"))
    size = video.stat().st_size
    with open(video, "rb") as fh:
        up = requests.post(r["uri"], headers={"Authorization": f"OAuth {pw.PAGE_TOKEN}", "offset": "0", "file_size": str(size)}, data=fh, timeout=600)
    if not up.ok or not up.json().get("success"):
        raise RuntimeError(f"upload refused, HTTP {up.status_code}")
    stop = time.time() + 300
    while time.time() < stop:
        s = requests.get(f"{pw.API_BASE}/{r['id']}", params={"fields": "status_code,status", "access_token": pw.PAGE_TOKEN}, timeout=60).json()
        if s.get("status_code") == "FINISHED":
            return pw, r["id"]
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(s.get("status"))
        time.sleep(5)
    raise RuntimeError("Instagram was still processing after 5 minutes")


def main():
    import config
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--week", default=config.current_week_key())
    ap.add_argument("--try-upload", action="store_true")
    ap.add_argument("--post", action="store_true")
    o = ap.parse_args()
    folder = ROOT / "data" / "posts" / o.week
    receipt = folder / "reel_results.json"
    if o.post:
        if o.week != config.current_week_key() or datetime.now().weekday() > 2:
            print("reel: not posting, it only goes out Monday to Wednesday of its own week")
            return 0
        if receipt.exists():
            print("reel: already posted", receipt.read_text(encoding="utf-8")[:200])
            return 0
        pr = folder / "post_results.json"
        live = json.loads(pr.read_text(encoding="utf-8")) if pr.exists() else {}
        if live.get("dry_run") is not False or (live.get("channels") or {}).get("instagram", {}).get("status") != "ok":
            print("reel: not posting, this week's approved carousel is not on Instagram yet")
            return 0
    d, why = load(o.week)
    if why:
        print("reel: REFUSED:", "; ".join(why))
        return 2
    text = write_caption(d)
    from tools.preflight_post import BANNED_PHRASES
    import identity_terms
    hit = [p for p in BANNED_PHRASES if isinstance(p, str) and p.lower() in text.lower()]
    if hit or "\u2014" in text or identity_terms.SOFT_RE.search(text):
        print("reel: REFUSED: caption", hit)
        return 2
    video = folder / "reel.mp4"
    build(d, video)
    r, wrong = inspect(video)
    print(json.dumps(r))
    if wrong:
        print("reel: REFUSED: file is wrong on", ", ".join(wrong))
        return 2
    print(text)
    if o.try_upload or o.post:
        import requests
        pw, c = upload(video, text)
        print("reel: Instagram processed it (FINISHED)")
        if o.post:
            m = requests.post(f"{pw.API_BASE}/{pw.IG_ID}/media_publish", data={"creation_id": c, "access_token": pw.PAGE_TOKEN}, timeout=120).json()
            if "id" not in m:
                raise RuntimeError((m.get("error") or {}).get("message", "publish refused"))
            res = {"id": m["id"], "at": datetime.now().isoformat(timespec="seconds")}
            receipt.write_text(json.dumps(res), encoding="utf-8")  # before the read-back, so it can never go out twice
            res["url"] = requests.get(f"{pw.API_BASE}/{m['id']}", params={"fields": "permalink", "access_token": pw.PAGE_TOKEN}, timeout=60).json().get("permalink")
            receipt.write_text(json.dumps(res), encoding="utf-8")
            print("reel: POSTED", res["url"])
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
