"""Change the words on a Facebook post that is already live, and prove it.

  python tools/edit_fb_caption.py --week 2026-W53 --file data/posts/2026-W53/caption_rewrite.txt [--live]

Dry run unless --live. Saves the old words next to the new ones first (caption_before_edit_<time>.txt), edits
through the Graph API (photos, likes and comments stay), then reads the post back and compares every character.
Instagram has no API for this: edit it in the app or on instagram.com as @tulsagays."""
import argparse, json, sys, time
from pathlib import Path
import requests
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402
API = "https://graph.facebook.com/v21.0"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    d = ROOT / "data" / "posts" / a.week
    res = json.loads((d / "post_results.json").read_text(encoding="utf-8"))
    pid = res.get("fb_post_id")
    if not pid:
        sys.exit(f"no Facebook post id in post_results.json (keys: {list(res)})")
    tok = {"access_token": config.TULSAGAYS_PAGE_ACCESS_TOKEN}
    new = Path(a.file).read_text(encoding="utf-8").strip()
    r = requests.get(f"{API}/{pid}", params={"fields": "message,permalink_url", **tok}, timeout=30).json()
    if "message" not in r:
        sys.exit(f"could not read the post: {(r.get('error') or {}).get('message')}")
    print("live now:", r["message"].split("\n")[0], "|", r["permalink_url"])
    if not a.live:
        print("would become:", new.split("\n")[0], "(dry run)")
        return
    (d / f"caption_before_edit_{time.strftime('%Y%m%d%H%M')}.txt").write_text(r["message"], encoding="utf-8")
    e = requests.post(f"{API}/{pid}", data={"message": new, **tok}, timeout=60).json()
    back = requests.get(f"{API}/{pid}", params={"fields": "message", **tok}, timeout=30).json().get("message", "")
    ok = back.strip() == new
    print("edit:", e.get("success") or (e.get("error") or {}).get("message"), "| reads back exactly:", ok, "|", back.split("\n")[0])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
