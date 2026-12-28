"""A group post counts as live only when the Page's own view shows a fresh entry. Real labels from Facebook."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "posting"))
from group_blast import _FRESH_ENTRY

NOW = "published | newest first | tulsa gays | posted to | gay tulsa | 22m, 22 minutes ago, view post | monday, december 28"
CASES = [
    (NOW, 22), (NOW.replace("22m, 22 minutes ago", "1m, a minute ago"), "a minute ago"),
    (NOW.replace("22m, 22 minutes ago", "just now, just now"), "just now"),
    (NOW.replace("22m, 22 minutes ago", "40s, 40 seconds ago"), 40),
    ("tulsa gays | posted to | gay tulsa | 3 minutes ago | see more", 3),          # the October wording
    (NOW.replace("22m, 22 minutes ago", "7d, 7 days ago"), None),                  # last week's post is not this one
    (NOW.replace("22m, 22 minutes ago", "2h, 2 hours ago"), None),
    ("comment as tulsa gays | write something", None),
]
for text, want in CASES:
    m = _FRESH_ENTRY.search(text)
    got = None if not m else (int(m.group(2)) if m.group(2) else m.group(1))
    assert got == want, (text, got, want)
print("ALL PASS", len(CASES))
