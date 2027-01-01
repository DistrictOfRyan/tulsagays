"""A share picture for every page of the site, in the site's own look (2026-12-31).

A page shared in a Facebook group or a chat shows the picture named in its og:image. 55 pages had none and 13 named a file that was never
made, the guide to the gay bars among them; six more had the old thin type. A page with a photo of its own keeps it.

  python tools/gen_share_cards.py             draw what is new or has a new title, and put the tags in the pages
  python tools/gen_share_cards.py --check     every page people can open names a picture that exists
  python tools/gen_share_cards.py --selftest

Runs after the pages are written (tools/take_submissions.py BUILD, tools/refresh_seo.py, the Monday prep). The picture's name carries a
fingerprint of its words, so a new title gets a new picture and the old file goes.
"""
import glob
import hashlib
import html
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "content" / "brand"))
SITE = "https://www.tulsagays.com/"
A, B = "<!-- share-card:start -->", "<!-- share-card:end -->"
LOOK = "1"   # change it and every card is drawn again
SPARE = "images/og-event.png"
SAY = {"newsletter.html": "Queer Tulsa in your inbox, once a week"}   # where the page's own title says too little on a card
GENERIC = ("favicon-512.png", "tulsagays_logo.png")   # not a picture of anything
OG = r'<meta[^>]*?(?:content="([^"]+)"[^>]*?property="{0}"|property="{0}"[^>]*?content="([^"]+)")[^>]*>'


def meta(head, prop):
    m = re.search(OG.format(re.escape(prop)), head)
    return html.unescape(m.group(1) or m.group(2)) if m else ""


def pages(docs):
    """[(path under docs, whole page)] of the pages people can open: no redirects, nothing hidden from search, no share page of one event."""
    for p in sorted(glob.glob(str(docs) + "/**/*.html", recursive=True)):
        rel = os.path.relpath(p, docs).replace("\\", "/")
        if rel.startswith("e/") or rel.startswith("google"):
            continue
        with open(p, encoding="utf-8", errors="replace", newline="") as f:
            t = f.read()
        if not re.search(r'(?i)http-equiv="refresh"|noindex', t.split("</head>")[0]):
            yield rel, t


def words(rel, head):
    """(label, title) for the card."""
    title = meta(head, "og:title") or html.unescape((re.findall(r"(?is)<title[^>]*>(.*?)</title>", head) or [""])[0])
    title = re.sub(r"\s*(?:\||\u00b7|\s-)\s*(?:The )?Tulsa Gays(?: Blog)?\s*$", "", re.sub(r"\s+", " ", title)).strip()
    title = re.sub(r"\s+-\s+LGBTQ\+ Tulsa$", "", re.sub(r"\s*\([^)]{25,}\)\s*$", "", title))   # the joke in brackets belongs on the page
    title = SAY.get(rel, title)
    label = {"blog": "Good to know", "guides": "Guide", "org": "In Tulsa"}.get(rel.split("/")[0] if "/" in rel else "", "Queer Tulsa, every week")
    return label, title


def own_picture(rel, head, docs):
    """The page's own picture when it has a real one that exists. The general picture is fine for the front pages, not for an article."""
    u = meta(re.sub(re.escape(A) + r"[\s\S]*?" + re.escape(B), "", head), "og:image")
    article = "/" in rel and not rel.endswith("index.html")
    if not u.startswith("http") or u.split("/")[-1] in GENERIC or "/blog/og/" in u or (article and u == SITE + SPARE):
        return ""
    return u if not u.startswith(SITE) or (Path(docs) / u[len(SITE):].split("?")[0]).exists() else ""


def drawn(f):
    """A picture, not the empty file a stopped browser leaves behind (2027-01-01: the privacy page's was 0 bytes, and "it exists" was the whole check)."""
    return Path(f).exists() and Path(f).stat().st_size > 5000


def name_of(rel, label, title):
    key = re.sub(r"[^a-z0-9]+", "-", rel[:-5].lower()).strip("-")
    return f"{key}-{hashlib.sha1(f'{LOOK}|{label}|{title}'.encode()).hexdigest()[:6]}.jpg"


def card_html(label, title):
    import kit
    import scenes as SC
    css = """body{width:1200px;height:630px}.s{position:relative;width:1200px;height:630px;overflow:hidden;background:var(--bg);color:var(--fg)}.flags{position:absolute;left:0;top:0}
.sky{left:560px;right:auto;width:640px;bottom:0}.st{position:absolute;right:56px;bottom:-8px;height:500px;width:auto}
.lb{position:absolute;left:64px;top:134px;font:700 27px/1.2 "Hanken Grotesk";letter-spacing:.15em;text-transform:uppercase;color:var(--ac)}
.tt{position:absolute;left:62px;top:178px;width:730px;font:400 116px/1.08 Anton;text-transform:uppercase;text-wrap:balance}.url{position:absolute;left:64px;bottom:40px;font:400 44px/1 Anton;color:var(--ac)}"""
    fit = ("window.fit=()=>{const t=document.querySelector('.tt');let z=116;const wide=()=>t.scrollWidth>t.clientWidth;"
           "for(;(t.getBoundingClientRect().height>330||wide())&&z>40;){z-=3;t.style.fontSize=z+'px'}return {size:z,h:t.getBoundingClientRect().height,wide:wide()}}")
    st = kit.statue("st", "var(--bg)")
    return (f'{SC.HEAD}<style>{SC.BASE}{css}</style><section class="s" style="{SC.vars_of("night")}"><div class="dusk"></div><div class="sky">{SC.city()}</div>'
            f'{kit.flags(1200, 14, 104)}{st}<div class="lb">{html.escape(label)}</div><div class="tt">{html.escape(title)}</div><div class="url">tulsagays.com</div></section><script>{fit}</script>')


def draw(todo, folder):
    """{file name: (label, title)} -> pictures, with one browser for all of them."""
    import scenes as SC
    from playwright.sync_api import sync_playwright
    os.makedirs(folder, exist_ok=True)
    small = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        g = b.new_page(viewport={"width": 1200, "height": 630})
        for name, (label, title) in todo.items():
            g.set_content(card_html(label, title), wait_until="load")
            if not g.evaluate(SC.READY):
                raise RuntimeError("the fonts did not load, so nothing was drawn")
            said = g.evaluate("window.fit()")
            if said["wide"] or said["h"] > 332:
                raise RuntimeError(f"{name}: the title does not fit: {title}")
            if said["size"] < 56:
                small.append((said["size"], title))
            g.screenshot(path=os.path.join(folder, name), type="jpeg", quality=82)
        b.close()
    return small


def tagged(page, picture):
    """The page with its share tags: the picture, and the title, text and address where it had none."""
    head, rest = page.split("</head>", 1)
    head = re.sub(re.escape(A) + r"[\s\S]*?" + re.escape(B) + r"\r?\n?", "", head)
    head = re.sub(r'(?i)[ \t]*<meta[^>]*?(?:property="og:image(?::\w+)?"|name="twitter:(?:image|card)")[^>]*>\r?\n?', "", head)
    nl = "\r\n" if "\r\n" in head else "\n"
    title = html.unescape((re.findall(r"(?is)<title[^>]*>(.*?)</title>", head) or [""])[0]).strip()
    m = re.search(r'<meta[^>]*?(?:content="([^"]*)"[^>]*?name="description"|name="description"[^>]*?content="([^"]*)")', head)
    about = html.unescape((m.group(1) or m.group(2) or "")) if m else ""
    c = re.search(r'<link[^>]*?(?:href="([^"]+)"[^>]*?rel="canonical"|rel="canonical"[^>]*?href="([^"]+)")', head)
    q = lambda s: html.escape(s, quote=True)
    rows = []
    for prop, value in (("og:title", title), ("og:description", about), ("og:url", (c.group(1) or c.group(2)) if c else ""), ("og:type", "website")):
        if value and not meta(head, prop):
            rows.append(f'<meta property="{prop}" content="{q(value)}"/>')
    rows += [f'<meta property="og:image" content="{picture}"/>', '<meta property="og:image:width" content="1200"/>', '<meta property="og:image:height" content="630"/>',
             '<meta name="twitter:card" content="summary_large_image"/>', f'<meta name="twitter:image" content="{picture}"/>']
    head = head.replace('"image": "https://www.tulsagays.com/logo/tulsagays_logo.png"', f'"image": "{picture}"')
    return head.rstrip(" \t") + ("" if head.endswith("\n") else nl) + A + nl + nl.join(rows) + nl + B + nl + "</head>" + rest


def build(docs):
    docs = Path(docs)
    folder, todo, plan = docs / "share", {}, []
    for rel, t in pages(docs):
        head = t.split("</head>")[0]
        if own_picture(rel, head, docs):
            continue
        label, title = words(rel, head)
        name = name_of(rel, label, title)
        plan.append((rel, t, name))
        if not drawn(folder / name):
            todo[name] = (label, title)
    small = []
    if todo:
        try:
            small = draw(todo, folder)
        except Exception as e:  # no browser or no fonts here: the page gets the site's general picture until the next run draws its own
            print(f"[share-cards] could not draw: {type(e).__name__}: {str(e)[:160]}")
    changed = 0
    for rel, t, name in plan:
        new = tagged(t, f"{SITE}share/{name}" if drawn(folder / name) else SITE + SPARE)
        if new != t:
            with open(docs / rel, "w", encoding="utf-8", newline="") as f:
                f.write(new)
            changed += 1
    keep = {n for _, _, n in plan}
    gone = [x for x in (os.listdir(folder) if folder.exists() else []) if x not in keep]
    for x in gone:   # a card this tool drew for a title that changed
        os.remove(folder / x)
    print(f"[share-cards] {len(plan)} pages with a card: {len(todo)} drawn, {changed} pages written, {len(gone)} old cards gone" + (f"; small type: {small}" if small else ""))
    return 0


def check(docs):
    bad = []
    for rel, t in pages(docs):
        u = meta(t.split("</head>")[0], "og:image")
        if not u:
            bad.append(f"{rel}: no share picture")
        elif u.startswith(SITE) and not drawn(Path(docs) / u[len(SITE):].split("?")[0]):
            bad.append(f"{rel}: its share picture does not exist or is empty ({u[len(SITE):]})")
    print(f"share cards: {len(bad)} page(s) without a picture" + ("" if not bad else ": " + "; ".join(bad[:8])))
    return 1 if bad else 0


def selftest():
    one = '<html><head>\n<title>Drag in Tulsa: Every Show (All the tea, honey, and then some) | Tulsa Gays</title>\n<meta content="old" property="og:image"/>\n<meta content="Every show." name="description"/>\n</head>\n<body>x</body></html>'
    assert words("blog/drag.html", one.split("</head>")[0]) == ("Good to know", "Drag in Tulsa: Every Show")
    new = tagged(one, SITE + "share/a.jpg")
    assert new.count('property="og:image"') == 1 and "share/a.jpg" in new and 'content="old"' not in new and 'property="og:title"' in new and new.endswith("</head>\n<body>x</body></html>")
    assert tagged(new, SITE + "share/a.jpg") == new, "a second run changes nothing"
    assert tagged(new, SITE + "share/b.jpg").count("share-card:start") == 1
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + "/blog/img")
        open(d + "/blog/a.html", "w", encoding="utf-8").write(one)
        open(d + "/blog/img/p.jpg", "w").write("x")
        open(d + "/blog/b.html", "w", encoding="utf-8").write(one.replace('content="old"', f'content="{SITE}blog/img/p.jpg"'))
        open(d + "/blog/c.html", "w", encoding="utf-8").write(one.replace("<title>", '<meta name="robots" content="noindex">\n<title>'))
        got = dict(pages(d))
        assert sorted(got) == ["blog/a.html", "blog/b.html"], sorted(got)
        new_b = tagged(one, SITE + SPARE)
        assert not own_picture("blog/a.html", new_b.split("</head>")[0], d), "a page on the general picture gets its own card on the next run"
        assert own_picture("blog/b.html", got["blog/b.html"].split("</head>")[0], d) and not own_picture("blog/a.html", one.split("</head>")[0], d)
    assert name_of("blog/a.html", "x", "y") != name_of("blog/a.html", "x", "z")
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + "/share")
        open(d + "/p.html", "w", encoding="utf-8").write(tagged(one, SITE + "share/p.jpg"))
        open(d + "/share/p.jpg", "wb").close()
        assert check(d) == 1, "an empty picture is no picture"
        open(d + "/share/p.jpg", "wb").write(b"x" * 9000)
        assert check(d) == 0
    print("gen_share_cards selftest: passed")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    d = ROOT / "docs"
    sys.exit(check(d) if "--check" in sys.argv else build(d))
