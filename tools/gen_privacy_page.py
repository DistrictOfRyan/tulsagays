"""docs/privacy.html: what Tulsa Gays keeps about people, and how to have it deleted (2027-01-01).

Facebook lets a posting app go public only with a page like this one and reads it again from time to time, so the address must never change. The part "Using this site" (#use) is the terms address in the app's settings.
Every sentence is something the site or one of its jobs really does. When one of them starts keeping something new, say it here first.
What it promises, and who keeps the promise: an email asking for deletion is put on the work list instead of being answered like an event
(scraper/email_tips.py about_privacy, and the job that reads the mailbox).

    python tools/gen_privacy_page.py            write the page, the link in every footer and the sitemap's line
    python tools/gen_privacy_page.py --check    fail on a missing address, a dash, a dead link, or a footer without the link
"""
import html
import os
import re
import sys
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools import gen_topic_pages as G, site_menu  # noqa: E402

DOCS = os.path.join(ROOT, "docs")
OUT = os.path.join(DOCS, "privacy.html")
URL = "https://www.tulsagays.com/privacy.html"
ADDRESS = "events@tulsagays.com"
TITLE = "Privacy at Tulsa Gays"
DESC = "What Tulsa Gays keeps when you read the site, get the newsletter, send us an event or comment on a post, and how to have it deleted."
LEDE = "No account, no sign-up to read anything, and we don't sell anything about you. This is everything we keep."
PARTS = [
    ("read", "When you read the site",
     ["We count visits with Google Analytics. It puts a cookie in your browser and shows us which pages people open, roughly which town they're in and what kind of device they use. It doesn't show us who you are.",
      "The lettering, the maps and the \u201cpreferred source\u201d button come from Google too, so Google sees your device ask for them."]),
    ("newsletter", "When you get the newsletter",
     ["Kit sends it for us. Kit keeps your email address, your first name if you gave one, the day you signed up, and which of our emails you opened or clicked. We use that to send the newsletter and to see what people like.",
      "Every email has an unsubscribe link at the bottom. One click and you're off the list."]),
    ("email", "When you send us an event or a business",
     ["Our software reads your email or form, with the help of AI, to find what belongs on the site. Formspree passes the forms on to us, and Brevo sends our answers. We keep what you wrote.",
      "What goes on the site is the event or the business: its name, date, place, price, link and flyer. Your own name and address don't."]),
    ("social", "On Facebook and Instagram",
     ["Our posts go out through a small app of our own, Tulsa Gays Auto Poster. You can't sign in to it, and it never posts as you.",
      "Through it we see what every page owner sees: the likes, comments, shares and messages our own page gets. We count them, and we don't keep lists of who liked what. If your comment or message tells us about an event, we keep it with your @name."]),
    ("use", "Using this site",
     ["It's free and you don't need an account. Dates, times and prices come from the venues' and organizers' own pages and from what people send us. They can change after we've read them, so look at the venue's page before you go.",
      "Event names, flyers and photos belong to the people who made them. If something of yours shouldn't be here, write to us and we'll take it down."]),
    ("delete", "Have something deleted",
     ["Write to us and say what it is: an email you sent, a comment, your @name, your newsletter address, something about you on the site or in a post. We delete it within 30 days.",
      "Cookies you can delete yourself, in your browser's settings."]),
]
CHANGED = "Last changed on January 2, 2027."
STYLE = """<style>
.about-content h2{scroll-margin-top:90px}
.pv-mail{border:1px solid var(--line-strong);border-radius:14px;padding:20px 22px;margin:0 0 1.6rem}
.about-content .pv-mail a{display:block;font-weight:800;font-size:clamp(1.2rem,5.4vw,1.7rem);line-height:1.25;color:var(--tg-pink);text-decoration:none;overflow-wrap:anywhere;padding:6px 0}
.about-content .pv-mail a:hover{text-decoration:underline}
.about-content .pv-changed{color:var(--text-muted);font-size:.95rem;margin-top:2rem}
</style>"""


def render():
    esc = G.esc
    mail = f"mailto:{ADDRESS}?subject={quote('Please delete something of mine')}"
    parts = "".join(f'\n    <section id="{i}"><h2>{esc(h)}</h2>' + "".join(f"<p>{esc(p)}</p>" for p in ps)
                    + (f'<div class="pv-mail"><a href="{mail}">{ADDRESS}</a></div>' if i == "delete" else "") + "</section>" for i, h, ps in PARTS)
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{TITLE}</title>
<meta name="description" content="{html.escape(DESC, quote=True)}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{URL}">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link rel="stylesheet" href="/style.css">
{G.GA}
{STYLE}
</head>
{G._header("privacy.html")}
<main class="container">
  <div class="week-header"><h1>{TITLE}</h1><div class="rainbow-bar rainbow-gradient"></div></div>
  <div class="about-content">
    <p class="topic-intro">{esc(LEDE)}</p>{parts}
    <p class="pv-changed">{esc(CHANGED)}</p>
  </div>
</main>
{G.FOOTER}"""


def build():
    page = render()
    with open(OUT + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    os.replace(OUT + ".tmp", OUT)
    n = site_menu.footers()
    path = os.path.join(DOCS, "sitemap.xml")
    with open(path, encoding="utf-8", newline="") as f:
        xml = f.read()
    if URL not in xml:
        nl = "\r\n" if "\r\n" in xml else "\n"
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(xml.replace("</urlset>", f"  <url>{nl}    <loc>{URL}</loc>{nl}    <changefreq>yearly</changefreq>{nl}    <priority>0.1</priority>{nl}  </url>{nl}</urlset>"))
    import gen_share_cards
    gen_share_cards.build(DOCS)   # a page just written has no share picture in it
    print(f"[privacy] docs/privacy.html written, the link added to {len(n)} footer(s)")


def check():
    bad = []
    try:
        with open(OUT, encoding="utf-8") as f:
            page = f.read()
    except OSError as exc:
        print("[privacy]", exc)
        return 1
    for need in ("mailto:" + ADDRESS, 'id="delete"', 'id="use"', "Google Analytics", "Tulsa Gays Auto Poster", "Kit", "Formspree", URL):
        if need not in page:
            bad.append(f"{need} is missing")
    words = re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", page)
    if re.search("[\u2013\u2014]", words):
        bad.append("a dash the house style leaves out")
    if not 70 <= len(DESC) <= 165 or len(TITLE) > 62:
        bad.append(f"title {len(TITLE)}, description {len(DESC)} characters")
    for u in sorted(set(re.findall(r'(?:href|src)="(/[^"#]*)"', page))):
        p = os.path.join(DOCS, *u.strip("/").split("/")) if u != "/" else os.path.join(DOCS, "index.html")
        if not (os.path.isfile(p) or os.path.isfile(os.path.join(p, "index.html"))):
            bad.append(f"{u} leads nowhere")
    without = site_menu.footers(check=True)
    if without:
        bad.append(f"no link to it at the bottom of {len(without)} page(s): " + ", ".join(without[:5]))
    with open(os.path.join(DOCS, "sitemap.xml"), encoding="utf-8") as f:
        if URL not in f.read():
            bad.append("not in the sitemap")
    print("[privacy] " + ("OK" if not bad else "; ".join(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--check" not in sys.argv:
        build()
    sys.exit(check())
