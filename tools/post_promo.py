# -*- coding: utf-8 -*-
"""Post ONE standalone promo image (Facebook Page + Instagram) for a single event.

Built 2026-12-02 for the Council Oak "Comfort & Joy" weekend post, written so any
future one-off spotlight uses it instead of another hand-rolled post_<event>.py.

    python tools/post_promo.py --dir data/posts/2026-W49/comc_standalone --slug comc-comfort-joy-2026
    python tools/post_promo.py --dir ... --slug ... --live      # real post

The folder holds the image (*.png) and caption.txt. A live post also needs
approval.json in that folder ({"approved": true, "approved_words": "<the owner's
words>"}), because nothing on TulsaGays goes out without his OK. Dry run is the
default and never pushes, uploads or calls Instagram.

Guards: no posting Thursday night or Friday (Central), caption must carry
tulsagays.com and no em dash or names, a channel that already posted is never
posted twice (post_results.json is written the moment each channel succeeds),
and Instagram only ever gets a URL that ig_media_guard proved serves the bytes.
Exit 0 = every channel posted, 3 = partial, 1 = nothing posted / refused.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

API_BASE = "https://graph.facebook.com/v25.0"


def _central_now() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Chicago"))
    except Exception:  # no tz database on this box: December is CST, UTC-6
        return datetime.now(timezone(timedelta(hours=-6)))


def day_guard(now: datetime) -> str:
    """TulsaGays never posts Thursday night or Friday (the Fri 8am weekend preview is
    the weekly pipeline's own, not a promo)."""
    if now.weekday() == 4:
        return "it is Friday (Central): promos never post on Fridays"
    if now.weekday() == 3 and now.hour >= 17:
        return "it is Thursday night (Central): promos never post Thursday nights"
    return ""


def _name_in(cap: str) -> bool:
    import os as _os, sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    import identity_terms
    return bool(identity_terms.SOFT_RE.search(cap))


def caption_problems(cap: str) -> list[str]:
    bad = []
    if "—" in cap:
        bad.append("caption has an em dash")
    if _name_in(cap) or re.search(r"(^|\s)I\s", cap):
        bad.append("caption breaks anonymity (a name or a first-person 'I')")
    if "tulsagays.com" not in cap.lower():
        bad.append("caption has no tulsagays.com")
    if not cap.strip():
        bad.append("caption is empty")
    return bad


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True)


def _raw_base(sha: str, rel: str) -> str:
    remote = (_git("remote", "get-url", "origin").stdout or "").strip()
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", remote)
    return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{sha}/{rel}" if (m and sha) else ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args(argv)

    d = (ROOT / a.dir) if not Path(a.dir).is_absolute() else Path(a.dir)
    imgs = [p for p in sorted(d.glob("*.png"))]
    if len(imgs) != 1:
        print(f"REFUSED: need exactly one .png in {d}, found {len(imgs)}")
        return 1
    img = imgs[0]
    cap = (d / "caption.txt").read_text(encoding="utf-8").strip()
    probs = caption_problems(cap)
    if probs:
        print("REFUSED: " + "; ".join(probs))
        return 1

    results_path = d / "post_results.json"
    results = json.loads(results_path.read_text(encoding="utf-8")) if results_path.exists() else {"channels": {}}
    done = {k for k, v in results.get("channels", {}).items() if v.get("status") == "ok"}

    def record(channel: str, **kw):
        results.setdefault("channels", {})[channel] = {"at": _central_now().isoformat(timespec="seconds"), **kw}
        results_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    now = _central_now()
    why = day_guard(now)
    if why:
        print(f"REFUSED: {why}")
        return 1

    from tools import ig_media_guard as g
    if not a.live:
        tmp = d / "_dryrun_ig"
        asset = g.prepare_asset(img, tmp)
        print(f"[DRY RUN] image {img.name} -> IG JPEG {asset.width}x{asset.height} {asset.size // 1024}KB ok")
        print(f"[DRY RUN] caption {len(cap)} chars, checks clean; already posted: {sorted(done) or 'none'}")
        shutil.rmtree(tmp, ignore_errors=True)
        return 0

    appr_path = d / "approval.json"
    appr = json.loads(appr_path.read_text(encoding="utf-8")) if appr_path.exists() else {}
    if not (appr.get("approved") is True and (appr.get("approved_words") or "").strip()):
        print(f"REFUSED: no approval.json with approved:true and his words in {d}")
        return 1

    import requests
    import config
    token = config.TULSAGAYS_PAGE_ACCESS_TOKEN
    meta = json.loads((ROOT / "meta_api_config.json").read_text(encoding="utf-8"))
    page_id, ig_id = meta["page_id"], meta["instagram_business_account_id"]
    if not token:
        print("REFUSED: no TulsaGays page token (config.TULSAGAYS_PAGE_ACCESS_TOKEN)")
        return 1

    # ── Facebook Page photo ────────────────────────────────────────────────
    if "facebook" not in done:
        with open(img, "rb") as f:
            r = requests.post(f"{API_BASE}/{page_id}/photos",
                              data={"caption": cap, "published": "true", "access_token": token},
                              files={"source": (img.name, f, "image/png")}, timeout=180)
        j = r.json()
        if "error" in j:
            print(f"[FB] FAILED: {j['error'].get('message')}")
            record("facebook", status="failed", error=j["error"].get("message"))
        else:
            post_id = j.get("post_id") or j.get("id")
            record("facebook", status="ok", id=post_id, url=f"https://www.facebook.com/{post_id}")
            print(f"[FB] OK {post_id}")
            done.add("facebook")

    # ── Instagram single image ─────────────────────────────────────────────
    if "instagram" not in done:
        try:
            rel = f"docs/promos/{a.slug}"
            out = ROOT / rel
            out.mkdir(parents=True, exist_ok=True)
            shutil.copy2(img, out / img.name)
            asset = g.prepare_asset(img, out)
            _git("add", rel)
            c = _git("commit", "-m", f"promo: host {a.slug} image for Instagram", "--", rel)
            if c.returncode != 0 and "nothing" not in (c.stdout + c.stderr):
                print(f"WARN: commit: {(c.stdout + c.stderr).strip()[:200]}")
            p = _git("push", "origin", "main")
            sha = (_git("rev-parse", "HEAD").stdout or "").strip()
            print(f"[IG] hosted at {sha[:7]} (push {'ok' if p.returncode == 0 else 'FAILED: ' + p.stderr.strip()[:200]})")
            site = (getattr(config, "SITE_URL", "") or "https://www.tulsagays.com").rstrip("/")
            url = g.resolve_public_urls([asset], f"{site}/promos/{a.slug}", _raw_base(sha, rel), budget_s=300)[0]
            r = requests.post(f"{API_BASE}/{ig_id}/media",
                              data={"image_url": url, "caption": cap, "access_token": token}, timeout=120).json()
            if "error" in r:
                raise RuntimeError(r["error"].get("message"))
            cid = r["id"]
            for _ in range(20):  # wait for the container to finish processing
                st = requests.get(f"{API_BASE}/{cid}", params={"fields": "status_code", "access_token": token},
                                  timeout=60).json().get("status_code")
                if st == "FINISHED":
                    break
                if st == "ERROR":
                    raise RuntimeError("Instagram container status ERROR")
                time.sleep(6)
            pub = requests.post(f"{API_BASE}/{ig_id}/media_publish",
                                data={"creation_id": cid, "access_token": token}, timeout=120).json()
            if "error" in pub:
                raise RuntimeError(pub["error"].get("message"))
            mid = pub["id"]
            link = requests.get(f"{API_BASE}/{mid}", params={"fields": "permalink", "access_token": token},
                                timeout=60).json().get("permalink", "")
            record("instagram", status="ok", id=mid, url=link)
            print(f"[IG] OK {mid} {link}")
            done.add("instagram")
        except Exception as e:  # noqa: BLE001
            print(f"[IG] FAILED: {e}")
            record("instagram", status="failed", error=str(e)[:300])

    ok = {"facebook", "instagram"} <= done
    results["outcome"] = "OK" if ok else ("PARTIAL" if done else "FAILED")
    results_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"OUTCOME {results['outcome']}")
    return 0 if ok else (3 if done else 1)


if __name__ == "__main__":
    sys.exit(main())
