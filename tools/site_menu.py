"""One menu for the whole site: the same links, in the same words and order, on every page (2026-12-30).

It had grown four versions: the blog had no way to the guides, and the guides had no way to send in an event.

    python tools/site_menu.py            put the menu on every page that has one
    python tools/site_menu.py --check    exit 1 when a page's menu differs
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
LINKS = [("This Week", "/", ""), ("Archive", "/archive.html", ""), ("Blog", "/blog/index.html", ""), ("Directory", "/directory.html", ""),
         ("Guides", "/guides/index.html", ""), ("About", "/about.html", ""), ("Linktree", "https://linktr.ee/tulsagays", ""),
         ("Submit Event", "/submit.html", "submit-cta"), ("Newsletter", "/newsletter.html", "newsletter-cta")]
MENU = re.compile(r"(<nav>\s*<ul>)(.*?)(</ul>\s*</nav>)", re.S)


def items(path=""):
    """The menu's rows for the page at `path` (from docs/), with the page's own section marked."""
    path = "/" + path.replace("\\", "/").lstrip("/")
    here = "/" if path == "/index.html" else "/blog/index.html" if path.startswith("/blog/") else "/guides/index.html" if path.startswith("/guides/") else path
    out = []
    for name, url, cls in LINKS:
        cls = " ".join(c for c in (cls, "active" if url == here else "") if c)
        out.append(f'<li><a href="{url}"' + (f' class="{cls}"' if cls else "") + (' target="_blank" rel="noopener"' if url.startswith("http") else "") + f">{name}</a></li>")
    return "\n                ".join(out)


def _names(html):
    m = MENU.search(html)
    return None if not m else [(re.sub(r"<[^>]+>", "", t).strip(), re.sub(r"^(?:\.\./)+|^/", "", u)) for u, t in re.findall(r'<a [^>]*?href="([^"]*)"[^>]*>(.*?)</a>', m[2], re.S)]


def pages():
    return [p for p in sorted(glob.glob(os.path.join(DOCS, "**", "*.html"), recursive=True)) if os.sep + "e" + os.sep not in p]


def run(check=False):
    want, changed = [(n, u.lstrip("/")) for n, u, _ in LINKS], []
    for p in pages():
        html = open(p, encoding="utf-8", newline="").read()
        rel = os.path.relpath(p, DOCS).replace("\\", "/")
        if _names(html) in (None, want):
            continue
        changed.append(rel)
        if not check:
            nl = "\r\n" if "\r\n" in html else "\n"
            new = MENU.sub(lambda m: "<nav><ul>" + ("\n                " + items(rel) + "\n            ").replace("\n", nl) + "</ul></nav>", html, count=1)
            open(p, "w", encoding="utf-8", newline="").write(new)
    print(f"[site-menu] {len(changed)} page(s) " + ("with another menu" if check else "changed") + (": " + ", ".join(changed[:6]) if changed else ""))
    return changed


if __name__ == "__main__":
    sys.exit(1 if run(check="--check" in sys.argv) and "--check" in sys.argv else 0)
