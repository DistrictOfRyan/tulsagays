"""2026-12-22 one-off: repair 4 glued venue names in the live W52 build.
Same fix the generator now applies (_unglue_venue). Current-week files only."""
import glob, re, sys
GLUED = {"Guthrie Green": "111 E Reconciliation Way", "Saturn Room": "209 N Boulder",
         "The Hunt Club": "224 N Main", "Tulsa Artist Fellowship": "109 N ML King Blvd"}
files = ["docs/index.html", "docs/api/events.json", "docs/api/feed.json",
         "docs/data/events-current.json", "docs/data/events/2026-W52_all.json",
         "data/events/2026-W52_all.json"] + glob.glob("docs/e/*.html")
dry = "--apply" not in sys.argv
total = 0
for f in files:
    s = open(f, encoding="utf-8").read(); o = s
    for v, st in GLUED.items():
        g = v + st
        s = s.replace(f'"name": "{g}", "address": {{"@type": "PostalAddress", ',
                      f'"name": "{v}", "address": {{"@type": "PostalAddress", "streetAddress": "{st}", ')
        s = s.replace(g, f"{v}, {st}")
    if s != o:
        n = sum(o.count(v + st) for v, st in GLUED.items()); total += n
        print(f"{f}: {n}")
        if not dry: open(f, "w", encoding="utf-8", newline="").write(s)
print("total", total, "DRY" if dry else "APPLIED")
