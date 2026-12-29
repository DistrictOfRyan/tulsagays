"""The weekly Reel: one scene a day in the site's look, cut to the beat, with the Golden Driller keeping time (2026-12-28).

The owner, 2026-12-28: "I still want slides, and more events for each day to show up in the video. I need more substance
in them. More information. Not repeated events unless it's the first one or something or we can't avoid it." So every day
gets a scene: its best event with a line about it, then up to three more, and a show appears once in the week. The same
day the owner picked this look over the neon road signs. It is drawn by content/brand/scenes.py.
The approved slide deck keeps posting as before; this is on top of it.

Why: carousel reach went from 372 (Oct 26) to 77 (Dec 21), and 2,200 of 2,535 views in 28 days came from people who
already follow. The account had never posted a Reel, which is the format Instagram shows to people who don't.
Pass mark, from the Dec 5 review: reach above 332 on at least 3 of the first 4.

    python tools/weekly_reel.py                 draw this week's reel and check the file; posts nothing
    python tools/weekly_reel.py --week 2026-W52
    python tools/weekly_reel.py --from 2026-12-29   leave out the days before that
    python tools/weekly_reel.py --try-upload    also let Instagram process it, unpublished
    python tools/weekly_reel.py --post          publish it. Only after this week's approved carousel is live

The approved deck (slide_manifest.json) goes first, then the website's own list, never an online one. It refuses
when the carousel is not up, when any line does not fit its scene, or when the file is not what Instagram asks for.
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
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

W, H, FPS = 1080, 1920, 30
TEMPO = 100
BAR = 240 / TEMPO
OPEN, DAY, CLOSE = BAR, 2.5 * BAR, 1.5 * BAR  # six seconds a day: four events take about five to read
PER_DAY = 4

# ------------------------------------------------------------------------- the events
def key(name):
    return re.sub(r"\W+", "", name.lower())[:30]


def monday_of(week):
    y, w = week.split("-W")
    return date.fromisocalendar(int(y), int(w), 1)


NOT_A_NIGHT_OUT = re.compile(r"\b(zoom|online|virtual|webinar|support|group|therapy|clinic|meeting|meditation|storytime|story time|book club|toddlers?|kids|seniors?|senior's)\b|cancel|postpon", re.I)


def tier(e, fresh=None):
    """The site's own order (Dec 23): new gay events, then citywide ones, then weekly bar nights, then small filler."""
    from eotw_selector import is_weekly_bar
    if is_weekly_bar(e, fresh):
        return 1
    if e.get("lgbtq_relevant") and (e.get("flamingo") or 0) >= 4:
        return 3
    return 2 if (e.get("flamingo") or 0) >= 2 else 0


STOPWORDS = set("the a an and at in of with for to on by tulsa eagle okla ok night nights live party presents show at new year years eve dj".split())


def words(name):
    return {w for w in re.sub(r"[^a-z0-9]+", " ", name.lower().replace("'", "")).split() if w not in STOPWORDS and len(w) > 1 and not re.fullmatch(r"20\d\d", w)}


def repeat(name, seen):
    a = words(name)
    return any(a == b or (a and b and len(a & b) / min(len(a), len(b)) >= .5) for b in seen)


def choose(manifest, site, fresh=None, first=None):
    """One list a day: the deck's best pick first, then the rest of the deck, then the website's list. Left out: anything
    online, a support group, a memorial (the jokes on these signs don't belong next to one), and a deck pick that has since
    left the website. On Dec 24 the deck still had a drag show at a bar that had closed for the night. Rocky Horror runs
    three nights in W53, so it gets one sign, and a second bar night at the same bar only fills a day that would be short."""
    from content.holiday_theme import is_solemn
    from content.image_maker import _flamingo_score
    from tools.venue_now import minutes
    still_on = {(e["date"], key(e["name"])) for e in site}
    lead = {(e["name"], e["date"]) for e in manifest.get("eotw") or []}
    place = lambda e: short_venue(e["venue"]).split(" at ")[-1]  # Riffs and Track 5 are both the Hard Rock
    ok = lambda e: (short_venue(e.get("venue")) and short_time(e.get("time")) and not e.get("never_feature") and (e["date"], key(e["name"])) in still_on
                    and not NOT_A_NIGHT_OUT.search(f"{e['name']} {e['venue']}") and not is_solemn(e))
    shown = {(e["date"], key(e["name"])): e["time"] for e in site if short_time(e.get("time"))}  # "Doors 9 PM, Show 11 PM" is 11:00 PM on the site
    deck = {}
    for rows in manifest["featured_by_day"].values():
        for i, e in enumerate(rows):
            e = dict(e, time=shown.get((e["date"], key(e["name"])), e.get("time")))
            if ok(e) and (not first or e["date"] >= first):
                deck.setdefault(e["date"], []).append((i, e))
    seen, days = [], []
    for d in sorted(deck):
        gay = [(9, e) for e in (dict(e, flamingo=_flamingo_score(e)) for e in site if e["date"] == d and ok(e)) if tier(e, fresh) == 3]  # leads only a day whose deck has nothing queer
        if any(tier(e, fresh) >= 2 and not repeat(e["name"], seen) for _, e in deck[d]):
            gay = []
        rows = sorted(deck[d] + gay, key=lambda x: ((x[1]["name"], x[1]["date"]) in lead, tier(x[1], fresh), x[1].get("flamingo") or 0, -x[0], minutes(x[1]["time"])), reverse=True)
        e = next((e for _, e in rows if not repeat(e["name"], seen)), None)
        if e:
            days.append([e])
            seen.append(words(e["name"]))
    for rows in days:
        d = rows[0]["date"]
        more = [e for _, e in sorted(deck[d], key=lambda x: x[0])]
        rest = [dict(e, flamingo=e.get("flamingo") or _flamingo_score(e)) for e in site if e["date"] == d and ok(e)]
        more += sorted(rest, key=lambda e: (tier(e, fresh) != 0, bool(e.get("lgbtq_relevant")), tier(e, fresh), e["flamingo"]), reverse=True)
        for same_bar in (False, True):
            for e in more:
                if len(rows) == PER_DAY:
                    break
                if repeat(e["name"], seen) or (not same_bar and place(e) in {place(x) for x in rows}):
                    continue
                rows.append(e)
                seen.append(words(e["name"]))
        rows[1:] = sorted(rows[1:], key=lambda e: minutes(e["time"]))
    return days


def short_time(t):
    p = re.findall(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M", t or "", re.I)
    f = lambda x: x[0] + (":" + x[1] if x[1] not in ("", "00") else "") + x[2].lower() + "m"
    return f(p[0]) if p else ""


def short_venue(v):
    from content.image_maker import clean_venue
    from tools.venue_now import venue_of
    bar = venue_of({"venue": v or ""})  # "1338 E 3rd St" is the Eagle
    name = bar["name"] if bar else clean_venue(v or "")
    name = name.strip().replace("Hard Rock Hotel & Casino Tulsa", "Hard Rock").replace("Dennis R. Neill Equality Center", "Equality Center")
    return "" if re.fullmatch(r"(main |upstairs )?(hall|room|lobby)|\d.*|tulsa(, ok)?", name, re.I) else name


def tidy(name):
    from tools.venue_now import nice
    s = nice(re.sub(r"\s*[\u2014\u2013|]\s*", ": ", re.sub(r"\s+:", ":", name)))
    return re.sub(r"\s*\((?:19|20)\d\d\)$", "", s)


def row_name(e):
    """The venue is on its own line, so the title doesn't say it again."""
    n, v = tidy(e["name"]), short_venue(e["venue"])
    n = re.sub(r"\s*(@|\bat)\s+" + re.escape(v) + r"$", "", n, flags=re.I)
    n = re.sub(r":[^:]* at " + re.escape(v.split()[0]) + r"\b[^:]*$", "", n, flags=re.I)  # Weekend Karaoke: Friday and Saturday Nights at Elote Café
    n = re.sub(r"^" + re.escape(v) + r"\s+(?=\w+ \w)", "", n, flags=re.I)
    return n[:1].upper() + n[1:]


def reason(e):
    """The first sentence of the line the deck's own checks passed."""
    if not e.get("voice_passed"):
        return ""
    t = re.split(r"(?<=[.!?])\s+", (e.get("slide_description") or "").strip())[0]
    return t if len(t) <= 150 else ""


def load(week, first=None):
    folder, why = ROOT / "data" / "posts" / week, []
    mf = folder / "slide_manifest.json"
    if not mf.exists():
        return None, [f"no deck for {week}"]
    m = json.loads(mf.read_text(encoding="utf-8"))
    from eotw_selector import Freshness
    r = ROOT / "data" / "events" / f"{week}_rendered.json"
    site = json.loads(r.read_text(encoding="utf-8"))["events"] if r.exists() else []
    ev = choose(m, site, Freshness.for_week(week), first)
    if len(ev) < 4:
        why.append(f"only {len(ev)} days have an event that fits")
    a, b = monday_of(week).isoformat(), (monday_of(week) + timedelta(6)).isoformat()
    why += [f"{e['name']} is dated {e['date']}, outside the week" for rows in ev for e in rows if not a <= e["date"] <= b]
    total = len(site)
    if not total:
        why.append("the website's list for the week is missing")
    return dict(days=ev, star=m.get("eotw") or [], total=total, monday=monday_of(week), first=date.fromisoformat(ev[0][0]["date"]) if ev else monday_of(week)), why


def write_caption(d):
    a, b = d["first"], d["monday"] + timedelta(6)
    out = [f"Your gay week in Tulsa, {a:%B} {a.day} to {b.strftime('%B ') if b.month != a.month else ''}{b.day}. Real pants required, honey.", ""]
    for rows in d["days"]:
        e = rows[0]
        also = "; ".join(f"{row_name(x)} ({short_venue(x['venue'])}, {short_time(x['time'])})" for x in rows[1:])
        out.append(f"{date.fromisoformat(e['date']):%A}: {row_name(e)}, {short_venue(e['venue'])}, {short_time(e['time'])}" + (f". Also: {also}" if also else ""))
    return "\n".join(out + ["", f"All {d['total']} events this week are at tulsagays.com.", "", "#TulsaGays #GayTulsa #TulsaLGBTQ #TulsaEvents #Route66"])


# ------------------------------------------------------------------------- the scenes
def stops(n_days):
    """When each scene starts, and the end of the reel."""
    t, out = 0.0, []
    for k in [OPEN] + [DAY] * n_days + [CLOSE]:
        out.append(round(t, 4))
        t += k
    return out, round(t, 4)


# ------------------------------------------------------------------------- the sound
def soundtrack(path, secs):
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
    n_bars = math.ceil((secs - .5) / BAR - 1e-6)
    for b in range(n_bars):
        root, ch = prog[b % 4]
        t0, end = b * BAR, b == n_bars - 1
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
def scenes_for(d):
    """The events as content/brand/scenes.py wants them."""
    from content.image_maker import _flamingo_score
    star = {(e["name"], e["date"]) for e in d.get("star") or []}
    return [[dict(day=date.fromisoformat(e["date"]), title=row_name(e), venue=short_venue(e["venue"]), time=short_time(e["time"]), why=reason(e),
                  star=(e["name"], e["date"]) in star, score=int(e.get("flamingo") or _flamingo_score(e))) for e in rows] for rows in d["days"]]


def build(d, dest):
    from content.brand import scenes as SC
    at, end = stops(len(d["days"]))
    secs = round(end + .5, 2)
    a, b = d["first"], d["monday"] + timedelta(6)
    when = f"{a:%B} {a.day} to {b.strftime('%B ') if b.month != a.month else ''}{b.day}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        SC.reel_frames(SC.reel_page(scenes_for(d), when, d["total"], at, secs, 60 / TEMPO), Path(tmp), int(secs * FPS), FPS)
        soundtrack(f"{tmp}/s.wav", secs)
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
    wrong += [] if 20 <= r["secs"] <= 75 else ["length"]
    wrong += [] if r["mean_db"] > -30 else ["silent"]
    return r, wrong


# ------------------------------------------------------------------------- Instagram
UPLOAD_FITS = 5_000_000  # bytes the second try may use


def shrink(video, limit=UPLOAD_FITS):
    """The same picture and sound in at most `limit` bytes (two passes, so the size is planned, not guessed)."""
    if video.stat().st_size <= limit:
        return video
    secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True).stdout)
    rate = int(limit * 8 * .95 / secs) - 128_000
    out = video.with_name(video.stem + "-upload.mp4")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        x = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-c:v", "libx264", "-b:v", str(rate), "-preset", "medium", "-profile:v", "high", "-pix_fmt", "yuv420p", "-g", "60",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-passlogfile", f"{tmp}/p"]
        subprocess.run([*x, "-pass", "1", "-an", "-f", "null", "-"], check=True, timeout=120)
        subprocess.run([*x, "-pass", "2", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)], check=True, timeout=120)
    return out


def send_in_pieces(uri, token, video, piece=1_000_000):
    """The file in pieces that each finish in a second or two; Instagram joins them after the last one.

    2026-12-29: one whole request was refused with HTTP 400 "Request processing failed" whenever it took over about 30 seconds (32 to 71 s), whatever
    the size, and went through under 18 s. The same 4.9 MB file sent in pieces reached FINISHED at 12:24 and was refused whole a minute later.
    One open connection keeps the pieces on one server; "Maximum accepted offset: N" (HTTP 412) means it lost some, so start again from N.
    """
    import requests
    data, at, bad = video.read_bytes(), 0, 0
    with requests.Session() as line:
        while True:
            part = data[at:at + piece]
            try:
                up = line.post(uri, headers={"Authorization": f"OAuth {token}", "offset": str(at), "file_size": str(len(data))}, data=part, timeout=180)
            except requests.RequestException:
                up = None
            if up is not None and up.status_code == 206 and at + len(part) < len(data):  # that piece is in, send the next
                at += len(part)
                continue
            if up is not None and up.ok:
                return up
            bad += 1
            if bad > 4:
                if up is None:
                    raise RuntimeError(f"no answer from Instagram at byte {at}")
                return up
            lost = re.search(r"Maximum accepted offset: (\d+)", up.text) if up is not None else None
            at = int(lost.group(1)) if lost else at
            time.sleep(3 * bad)


def upload(video, text, tries=2):
    """Uploads the bytes straight to Instagram and waits until it has processed them. Nothing is public yet."""
    import requests
    import tools.post_weekly as pw
    r = requests.post(f"{pw.API_BASE}/{pw.IG_ID}/media", data={"media_type": "REELS", "upload_type": "resumable", "caption": text, "share_to_feed": "true",
                                                              "thumb_offset": "900", "access_token": pw.PAGE_TOKEN}, timeout=60).json()
    if "id" not in r:
        raise RuntimeError((r.get("error") or {}).get("message", "no container"))
    up = send_in_pieces(r["uri"], pw.PAGE_TOKEN, video)
    if not up.ok or not up.json().get("success"):
        if tries > 1:  # nothing is public yet, so retrying cannot double post
            print(f"reel: upload refused, HTTP {up.status_code}: {up.text[:200]}; trying again with a smaller file")
            return upload(shrink(video), text, tries - 1)
        raise RuntimeError(f"upload refused, HTTP {up.status_code}: {up.text[:200]}")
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
    ap.add_argument("--from", dest="first", help="leave out the days before this one")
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
    d, why = load(o.week, o.first or (date.today().isoformat() if o.post else None))  # a Tuesday post never opens on Monday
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
