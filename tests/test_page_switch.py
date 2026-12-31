"""Acting as the Page: Facebook's account menu lists two Pages and keeps the rest behind "See all profiles". A made-up copy of it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "posting"))
import group_blast as gb
from playwright.sync_api import sync_playwright

# "What's on your mind, X" names who is posting, and only a click on a menu row changes X. Rows are labelled the way Facebook labels them.
HTML = """<!doctype html><meta charset="utf-8"><body><div id="ask"></div>
<div role="button" aria-label="Account, your profile" onclick="show(SHORT, true)">me</div>
<div role="dialog" aria-label="Your profile" id="menu"></div><a href="#">Tulsa Gays</a><script>
const SHORT = %s, ALL = %s, who = () => localStorage.who || 'Somebody';
const page = label => label.replace('Switch to ', '').replace(/, \\d+ notifications?.*$/, '');
document.getElementById('ask').textContent = "What's on your mind, " + who() + "?";
function show(rows, more) { const m = document.getElementById('menu'); m.innerHTML = '';
  for (const label of rows) { const d = document.createElement('div'); d.setAttribute('role', 'button'); d.setAttribute('aria-label', label); d.textContent = page(label);
    d.onclick = () => { localStorage.who = page(label); }; m.append(d); }
  if (more) { const s = document.createElement('div'); s.textContent = 'See all profiles'; s.onclick = () => show(ALL, false); m.append(s); } }
</script>"""
OTHERS = ["Tulsa Gays Bowling, 1 notification", "A Hotel Happy Hour, Inc., 3 notifications"]  # near names must never be taken for it
CASES = [
    ("on the short list", ["Switch to New Page", "Switch to Tulsa Gays"], OTHERS, True),
    ("only on the full list", ["Switch to New Page", "Switch to Other Page"], OTHERS + ["Tulsa Gays, 2 notifications"], True),
    ("on the full list with nothing unread", ["Switch to New Page"], ["Tulsa Gays"] + OTHERS, True),
    ("not one of the login's Pages", ["Switch to New Page"], OTHERS, False),
]
gb.PAGE_NAME = "Tulsa Gays"
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for name, short, full, want in CASES:
        ctx = b.new_context()
        page = ctx.new_page()
        page.set_default_timeout(4000)
        made_up = HTML % (json.dumps(short), json.dumps(full))
        page.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html", body=made_up))  # nothing real is opened
        page.wait_for_timeout = lambda ms: None  # nothing here loads slowly
        got = gb._switch_to_page(page)
        assert got is want, (name, got, page.evaluate("localStorage.who"))
        ctx.close()
    b.close()
print("ALL PASS", len(CASES))
