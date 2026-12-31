"""What people send to events@tulsagays.com or through the form: a calendar becomes one we read every week, and its events go up (2026-12-30).

  python tools/take_submissions.py               read the new links, keep their calendars, put this week's events on the site
  python tools/take_submissions.py --keep-only   the same without touching the website: the scrape that runs next reads the calendars itself
  python tools/take_submissions.py --dry-run     say what would happen, change nothing
  python tools/take_submissions.py --selftest    no network

The tips are data/event_tips_inbox.json, private and never in this repo. A tip with no link (only words, or a flyer) stays "pending_review"
for the weekly review. Each link's answer is written back into its tip under "links"; tools/ingest_email_events.py answers the sender from it.
Nothing goes on the website from Thursday 5pm to the end of Friday, and nothing is pushed unless the checks pass.
"""
import glob
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scraper")):
    if _p not in sys.path:
        sys.path.insert(0, _p) if _p == ROOT else sys.path.append(_p)
INBOX = os.path.join(ROOT, "data", "event_tips_inbox.json")
UP = ("source", "one")
PY = sys.executable
OURS = r"tulsagays\.com|aka\.ms|google\.com/(?:maps|url)|apps\.apple|play\.google|wa\.me|get\.?outlook|mail\.|unsubscribe|formspree"
# the weekly run's own order for the website and the lists other programs read (task-runner/tasks/tulsagays_weekly_prep.py). A new event can change
# the day's picks, and the slides on the page have to show the same ones: page, slides, page again. Its sentence is written first.
BUILD = (["tools/own_lines.py"], ["tools/gen_website_html.py"], ["tools/week_deck.py", "WEEK"], ["tools/gen_website_html.py"], ["tools/elevate_blog.py"], ["tools/build_events_api.py"], ["tools/export_feed.py"], ["tools/gen_topic_pages.py"], ["tools/gen_org_profiles.py"], ["tools/venue_now.py"],
         ["tools/gen_submit_page.py"], ["tools/refresh_sitemap_freshness.py"])
CHECKS = (["tools/check_home_v2.py", "hooks"], ["tools/specials.py", "--selftest"], ["scraper/community_sources.py", "--check"], ["tools/gen_submit_page.py", "--check"])


def links_of(tip):
    """The addresses a person sent, theirs only: no link of a mail program, no link back to us, three at most."""
    text = (tip.get("raw_text") or "") + "\n" + (tip.get("url") or "")
    got = re.findall(r"https?://[^\s<>()\"']+", text)
    got += [w for w in re.findall(r"(?<![@\w./])((?:[a-z0-9-]+\.)+(?:com|org|net|gay|bar|club|events?|io|co|us|biz|info|live|fun)(?:/[^\s<>()\"']*)?)", text, re.I) if not any(w.lower() in g.lower() for g in got)]
    out = []
    for u in got:
        u = u.rstrip(".,;:!?)")
        if not re.search(OURS, u, re.I) and u not in out:
            out.append(u)
    return out[:3]


SINCE = "2026-12-30"


def todo(tips):
    """Tips whose links nobody has read yet, or whose events passed but couldn't go up last time. An event that was approved on its own still
    has a calendar behind its link, so those are read too, from the day this began."""
    return [t for t in tips if links_of(t) and t.get("tries", 0) < 3 and (t.get("status") == "accepted" or not t.get("links") and (
            t.get("status") == "pending_review" or t.get("status") == "approved" and t.get("captured_at", "") >= SINCE))]


def quiet(now):
    """Why the website waits, or ''. Nothing is published from Thursday evening through Friday."""
    return "nothing goes on the site from Thursday evening through Friday; it goes up on Saturday" if now.weekday() == 4 or (now.weekday() == 3 and now.hour >= 17) else ""


def run(args, timeout=300):
    r = subprocess.run([PY, "-X", "utf8"] + args, cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8"), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout + "\n" + r.stderr).strip()


def git(*a, ok=True):
    r = subprocess.run(["git"] + list(a), cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if ok and r.returncode:
        raise RuntimeError("git %s: %s" % (a[0], (r.stderr or r.stdout).strip()[-300:]))
    return r.stdout.strip()


def live(words, page="submit.html", seconds=300):
    """Which of these words the public page shows, once GitHub has put the push up."""
    end = time.time() + seconds
    while True:
        try:
            req = urllib.request.Request("https://www.tulsagays.com/%s?t=%d" % (page, time.time()), headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"})
            text = html.unescape(urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace"))
            there = [w for w in words if w in text]
            if there or time.time() > end:
                return there
        except OSError:
            if time.time() > end:
                return []
        time.sleep(15)


def take(t):
    """Read one tip's links and write what became of each into the tip. The names of the calendars and events taken in."""
    import community_sources as CS
    t["links"] = []
    for u in links_of(t):
        try:
            a = CS.consider(u, words=(t.get("raw_text") or "")[:600], channel=t.get("channel") or "email")
        except Exception as e:  # noqa: BLE001
            a = {"result": "held", "name": "", "url": u, "count": 0, "titles": [], "note": "reading it failed: %s %s" % (type(e).__name__, str(e)[:120])}
        a = {k: v for k, v in a.items() if k != "source"}
        t["links"].append(a)
        print("%-7s %s | %s | %d events | %s" % (a["result"], a["name"][:50], a["url"], a["count"], a["note"]))
    if any(a["result"] in UP for a in t["links"]):
        t["status"] = "accepted"
    elif t["status"] == "approved":
        pass
    elif any(a["result"] == "known" for a in t["links"]):
        t["status"] = "known"
    return [a["name"] for a in t["links"] if a["result"] in UP]


def slides_off(wk, root=ROOT):
    """True when the page is hiding the week's slides because they were drawn from another list. That is every Monday: the post puts its own
    slides in the folder, and nobody drew the page's again until 2026-12-30. Before the post is out they are left alone."""
    read = lambda *p: json.load(open(os.path.join(root, "data", *p), encoding="utf-8")).get("list_digest") or ""
    try:
        return os.path.exists(os.path.join(root, "data", "posts", wk, "post_results.json")) and read("events", wk + "_rendered.json") != read("posts", wk, "slide_manifest.json")
    except (OSError, ValueError, AttributeError):
        return False


def nothing_sent(read, what):
    """The run's answer when nobody sent anything new. The slides are brought back on the way."""
    import config
    if not slides_off(config.current_week_key()) or quiet(datetime.now()):
        return {"read": read, "took": [], "ok": True, "what": what}
    try:
        ok, _, said = publish([], "The week's slides show what the page lists again")
    except Exception as e:  # noqa: BLE001
        ok, said = False, "%s: %s" % (type(e).__name__, str(e)[:200])
    return {"read": read, "took": [], "ok": ok, "what": "%s; the week's slides %s, %s" % (what, "drawn again" if ok else "NOT drawn again", said)}


def publish(names, title=""):
    """This week's events from every sent calendar, on the website. (ok, titles added, what happened)"""
    import community_local as LOCAL
    import config
    if git("rev-parse", "--abbrev-ref", "HEAD") != "main":
        return False, [], "this copy is not on main"
    if git("status", "--porcelain", "--", "docs"):
        return False, [], "docs has changes nobody committed; not building over them"
    git("fetch", "-q", "origin", "main")
    git("merge", "-q", "--ff-only", "origin/main")
    wk = config.current_week_key()
    week = os.path.join(config.EVENTS_DIR, "%s_all.json" % wk)
    # everything the build writes outside docs, so a failed one leaves the week exactly as it was
    ours = [week, os.path.join(config.EVENTS_DIR, "%s_rendered.json" % wk)] + [f for e in ("png", "json") for f in glob.glob(os.path.join(ROOT, "data", "posts", wk, "*." + e))]
    safe = tempfile.mkdtemp(prefix="submissions-")
    for n, f in enumerate(ours):
        if os.path.exists(f):
            shutil.copy2(f, os.path.join(safe, str(n)))

    def back(why):
        for n, f in enumerate(ours):
            if os.path.exists(os.path.join(safe, str(n))):
                shutil.copy2(os.path.join(safe, str(n)), f)
        git("checkout", "-q", "--", "docs", ok=False)
        git("clean", "-fdq", "--", "docs", ok=False)             # docs was clean when we started, so what is new in it is ours
        return False, [], why
    added = LOCAL.add_now(week, LOCAL.scrape())
    print("on this week's list: " + ("; ".join(added) or "nothing it didn't have"))
    for step in BUILD + CHECKS:
        rc, out = run([wk if x == "WEEK" else x for x in step], timeout=900)
        if rc:
            return back("%s failed: %s" % (" ".join(step), out[-300:]))
    p = subprocess.run([PY, "-X", "utf8", os.path.join(os.path.expanduser("~"), ".claude", "scripts", "city_repo_identity_check.py"), "--local"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if p.returncode:
        return back("the name check failed: " + p.stdout[-200:])
    git("add", "docs", "data/community_sources.json")
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0:
        return True, added, "nothing changed"
    git("commit", "-q", "-m", "%s\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>" % (title or "Events people sent us: " + ", ".join(names)[:120]))
    git("push", "-q", "origin", "HEAD:refs/heads/main")
    head = git("rev-parse", "HEAD")
    if not git("ls-remote", "origin", "refs/heads/main").startswith(head):
        return False, added, "the push didn't land"
    return True, added, "live at " + head[:7]


def main(argv=()):
    """{'read': links read, 'took': names, 'ok': bool, 'what': one line}"""
    from tools import add_tip
    dry, keep_only = "--dry-run" in argv, "--keep-only" in argv
    tips = add_tip._load(INBOX, [])
    work = todo(tips)
    if not work:
        return {"read": 0, "took": [], "ok": True, "what": "0 links to read"} if dry or keep_only else nothing_sent(0, "0 links to read")
    took, n = [], 0
    if dry:
        import community_sources as CS
        for t in work:
            for u in links_of(t):
                a = CS.consider(u, words=(t.get("raw_text") or "")[:600], channel=t.get("channel") or "email", save=False)
                print("%-7s %s | %s | %d events | %s" % (a["result"], a["name"][:50], a["url"], a["count"], a["note"]))
        return {"read": len(work), "took": [], "ok": True, "what": "dry run"}
    for t in work:
        if t["status"] == "accepted":
            took += [a["name"] for a in t.get("links", []) if a["result"] in UP]
        else:
            took += take(t)
            n += len(t["links"])

    def save():
        now = {x.get("id"): x for x in add_tip._load(INBOX, [])}
        now.update({t["id"]: t for t in work})
        add_tip._save(INBOX, list(now.values()))
    save()
    if not took:
        what = "%d links read, nothing new to put up" % n
        return {"read": n, "took": [], "ok": True, "what": what} if keep_only else nothing_sent(n, what)
    if keep_only:
        return {"read": n, "took": took, "ok": True, "what": "kept %s; the scrape reads it next" % ", ".join(took)}
    wait = quiet(datetime.now())
    if wait:
        return {"read": n, "took": took, "ok": True, "what": "kept %s; %s" % (", ".join(took), wait)}
    try:
        ok, added, what = publish(took)
    except Exception as e:  # noqa: BLE001
        ok, added, what = False, [], "%s: %s" % (type(e).__name__, str(e)[:200])
    for t in work:
        if t["status"] == "accepted":
            t["tries"] = t.get("tries", 0) + 1
            if ok:
                t.update(status="published", published_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), added=added, commit=what)
    save()
    if ok and what.startswith("live"):
        print("on tulsagays.com now: %s" % ("; ".join(live(took)) or "NOT SEEN YET"))
    return {"read": n, "took": took, "ok": ok, "what": "%s %s, %d new on this week's list, %s" % ("published" if ok else "NOT PUBLISHED", ", ".join(took), len(added), what)}


def selftest() -> int:
    a = {"status": "pending_review", "raw_text": "Our calendar is at www.cornerbar.com/events, thanks. Sent from https://aka.ms/ghei36"}
    b = {"status": "pending_review", "raw_text": "Drag bingo Friday 8pm at the Eagle"}
    box = tempfile.mkdtemp(prefix="slides-off-")
    for f, body in (("events/W_rendered.json", {"list_digest": "new"}), ("posts/W/slide_manifest.json", {"featured_by_day": {}})):
        os.makedirs(os.path.dirname(os.path.join(box, "data", f)), exist_ok=True)
        json.dump(body, open(os.path.join(box, "data", f), "w", encoding="utf-8"))
    off = [slides_off("W", box)]
    open(os.path.join(box, "data", "posts", "W", "post_results.json"), "w", encoding="utf-8").write("{}")
    off.append(slides_off("W", box))
    json.dump({"list_digest": "new"}, open(os.path.join(box, "data", "posts", "W", "slide_manifest.json"), "w", encoding="utf-8"))
    off.append(slides_off("W", box))
    shutil.rmtree(box, ignore_errors=True)
    ok = [("slides from another list are drawn again, but only once the week's post is out", off == [False, True, False]),
          ("an address typed without https counts, a mail program's own link doesn't", links_of(a) == ["www.cornerbar.com/events"]),
          ("an email address is not a website", links_of({"raw_text": "write me at maria@cornerbar.com"}) == []),
          ("our own address and the form service's are not theirs", links_of({"raw_text": "https://www.tulsagays.com/submit.html https://formspree.io/x"}) == []),
          ("the form's own link box counts", links_of({"raw_text": "Queer Prom", "url": "https://hall.example/prom"}) == ["https://hall.example/prom"]),
          ("words alone wait for the weekly review", todo([a, b]) == [a]),
          ("a link that was read is not read again", todo([dict(a, links=[{"result": "held"}])]) == []),
          ("an event approved on its own still gets its calendar read, but not last summer's", [len(todo([dict(a, status="approved", captured_at=d)])) for d in ("2027-01-02 02:30", "2026-07-19 18:30")] == [1, 0]),
          ("a rejected one is left alone", todo([dict(a, status="rejected")]) == []),
          ("one that passed but couldn't go up is tried again, three times at most", len(todo([dict(a, status="accepted", links=[{"result": "source"}], tries=1), dict(a, status="accepted", links=[1], tries=3)])) == 1),
          ("Thursday evening and Friday wait, Thursday noon and Saturday don't", [bool(quiet(datetime(2026, 12, d, h))) for d, h in ((31, 18), (25, 9), (31, 12), (26, 9))] == [True, True, False, False])]
    for n, g in ok:
        print("ok  " if g else "FAIL", n)
    print("take_submissions: %d of %d right" % (sum(bool(g) for _, g in ok), len(ok)))
    return 0 if all(g for _, g in ok) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    r = main(sys.argv[1:])
    print("submissions: " + r["what"])
    sys.exit(0 if r["ok"] else 1)
