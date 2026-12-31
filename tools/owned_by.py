"""Who this site may call queer-owned, and who a member of the Equality Business Alliance (2026-12-31).

By December the directory called 29 places members of the alliance (13 were) and three shops queer-owned whose owners had never said so. That is a claim
about real people, so it takes a name in one of these lists, with the page where the owners, or a magazine that asked them, say it.

    python tools/owned_by.py             every card, sentence and preview; exit 1 names the place. Opens nothing
    python tools/owned_by.py --open      the same, then opens the pages: does each one still say it, is every member still on the alliance's page?
    python tools/owned_by.py --selftest

A new one: open the page, copy the words, add a row. "LGBTQ+ friendly" on a map, a Yelp search page and our own older articles are no source.
"""
import glob
import html
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
from known_false import pages, previews, sentences  # noqa: E402

TT = "https://www.tastingtable.com/1298097/great-lgbtq-owned-restaurants-visit-us/"
GOOGLE = "2026-12-31: its Google listing says \"Identifies as LGBTQ+ owned\", a label only the business can add"
# how the name stands in a sentence: (page, its words) or (None, where a person read it)
OWNED = {
    r"Il Seme": (TT, "Owned by wives Lisa Becklund and Linda Ford"),
    r"FarmBar": (TT, "Owned by wives Lisa Becklund and Linda Ford"),
    r"Keys For Life": ("https://keysforlifellc.com/about", "As a black, LGBTQ+ owned and operated business"),
    r"Claiborne": ("https://okeq.org/real-estate/", "Founded and developed by members of the LGBT community, Claiborne & Company"),
    r"People'?s Bakery": ("https://okeq.org/food-drink/", "bakery owned and operated by and for queer, neurodivergent, disabled Tulsans"),
    r"Crybaby Ink": (None, GOOGLE),
    r"QueerLit": (None, GOOGLE),
}
ALLIANCE = "https://okeq.org/eba/"
MEMBERS = {   # how we write it: how the alliance's page writes it, in its text or in a logo's name
    "UniComm Solutions": "unicomm", "Yoga Quest": "yoga quest", "Doc J's": "doc js", "Littleton Legal": "littleton legal", "Edgewood Veterinary": "edgewood veterinary", "OsteoStrong": "osteostrong",
    "Keys For Life": "keys for life", "Guiding Right": "guiding right", "Apollo Wellness": "apollo wellness", "Webb Wellness": "webb wellness", "Breck Aesthetics": "breck aesthetics",
    "Chrysalis": "chrysalis salon", "Taste the World": "taste the world", "Kenya's Way": "kenyas way", "Marketing Manifold": "marketing manifold", "Running Dogs": "running dogs",
}
SAYS_OWNED = r"(?i)\b(?:queer|gay|lesbian|trans|lgbt\w*\+?|2slgbt\w*\+?)[- ](?:owned|run)\b"
SAYS_MEMBER = r"(?i)\b(?:equality business alliance|eba)\b[^.]{0,30}\bmembers?\b|\bmembers? of (?:the |okeq'?s? )?(?:equality business alliance|eba)\b|formally joined"
TAKEN_BACK = r"(?i)used to call|couldn't back|took it back|don't know|isn't automatically|doesn't mean|whose owners say|we claim no more|not the same|missed\?|should be covering"


def cards(h):
    """(name, badge, text) of every listing in the directory."""
    for m in re.finditer(r'(?s)<div class="biz-card"[^>]*>(.*?)\n\s*</div>\s*(?=\n)', h.replace("\r\n", "\n")):
        n = re.search(r'(?s)<div class="biz-name">(.*?)</div>', m[1])
        if n:
            b = re.search(r'class="biz-badge"[^>]*>([^<]*)<', n[1])
            clean = lambda t: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()
            yield clean(re.sub(r'(?s)<span class="biz-badge".*?</span>', "", n[1])), (b[1] if b else ""), clean(" ".join(re.findall(r'(?s)<div class="biz-desc">(.*?)</div>', m[1])))


def listed(name, rows):
    return any(re.search(k, name) for k in rows)


def wrong_cards(h):
    for name, badge, text in cards(h):
        if (re.search(SAYS_OWNED, badge) or re.search(SAYS_OWNED, text)) and not re.search(TAKEN_BACK, text) and not listed(name, OWNED):
            yield f"{name}: called queer-owned, and nobody in OWNED says so"
        if re.search(SAYS_MEMBER, text) and not re.search(TAKEN_BACK, text) and not listed(name, MEMBERS):
            yield f"{name}: called a member, and it isn't in MEMBERS"


def about(s, m):
    """The part of the sentence a claim speaks of: what follows "businesses like", nothing for "queer-owned businesses" in general, else its neighbors."""
    tail = s[m.end():]
    g = re.match(r"\s+(?:(?:and|or) [\w+-]+ )?(?:\w+ ){0,2}(?:businesses|spots|places|restaurants|shops)\b", tail)
    if g:
        like = re.match(r",?\s+(?:like|such as|including)\s+(.{0,90})", tail[g.end():])
        return like[1] if like else ""
    return s[max(0, m.start() - 80):m.end() + 60]


def wrong_text(h, names):
    """A sentence that says it of a business we know by name."""
    for s in dict.fromkeys(sentences(h) + previews(h)):
        if re.search(TAKEN_BACK, s):
            continue
        for rx, rows, what in ((SAYS_OWNED, OWNED, "queer-owned"), (SAYS_MEMBER, MEMBERS, "a member")):
            near = " | ".join(about(s, m) for m in re.finditer(rx, s))
            for n in names:
                if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", near) and not listed(n, rows):
                    yield f"{n}: called {what} in \"{s[:200]}\""


def known_names(directory):
    out = {re.sub(r"\s*\(.*|\s+(?:CLOSED|Tulsa)$", "", n).strip() for n, _, _ in cards(directory)}
    out |= {"Pony Coffee", "Mom's Closet", "Triangle Coffee Roasters", "Big Dipper Creamery", "Nothing Bundt Cakes", "Tonsorial", "Jo & June", "Donut Hole", "Oren", "Juniper", "Queenie's", "PRHYME"}
    return sorted((n for n in out if len(n) > 3 and not re.search(r"(?i)oklahomans for equality|equality center|^okeq|tulsa gays|alliance", n)), key=len, reverse=True)


def main(argv):
    d = open(os.path.join(ROOT, "docs", "directory.html"), encoding="utf-8").read()
    bad, names = [f"directory: {x}" for x in wrong_cards(d)], known_names(d)
    for p in pages():
        if not p.endswith("/directory.html"):
            with open(p, encoding="utf-8") as f:
                bad += [f"{os.path.relpath(p, ROOT)}: {x}" for x in wrong_text(f.read(), names)]
    if "--open" in argv:
        from scraper.every_week import read_page, stands
        for k, (u, w) in OWNED.items():
            if u and not stands(w, read_page(u) or ""):
                bad.append(f"{k}: {u} no longer says \"{w}\"")
        h = urllib.request.urlopen(urllib.request.Request(ALLIANCE, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read().decode("utf-8", "replace")
        page = re.sub(r"[^a-z0-9]+", " ", html.unescape(" ".join(re.findall(r'(?:alt|src)="([^"]*)"', h)) + " " + re.sub(r"<[^>]+>", " ", h)).lower().replace("'", "").replace("\u2019", ""))
        bad += [f"{k}: no longer on {ALLIANCE}" for k, w in MEMBERS.items() if w not in page]
    print("\n".join(bad))
    print(f"owned_by: {len(bad)} to fix" if bad else f"owned_by: OK, {len(OWNED)} owners and {len(MEMBERS)} members" + (", every page opened" if "--open" in argv else ""))
    return 1 if bad else 0


def selftest():
    card = lambda n, b, t: f'<div class="biz-card">\n<div class="biz-name">{n} <span class="biz-badge">{b}</span></div>\n<div class="biz-desc">{t}</div>\n</div>\n\n'
    c = lambda *a: len(list(wrong_cards(card(*a))))
    t = lambda s: len(list(wrong_text(f"<p>{s}</p>", ["Pony Coffee", "Il Seme", "The Max", "Keys For Life", "Big Dipper Creamery"])))
    ok = [c("Pony Coffee", "Queer-Owned", "Coffee."), c("Fuentes Flooring", "LGBTQ-Owned", "Floors."), c("The Max", "", "Arcade bar. Equality Business Alliance member."), t("Pony Coffee is queer-owned."),
          t("Queer-owned Il Seme and Pony Coffee are both downtown."), t("Big Dipper Creamery is an OkEq Equality Business Alliance member."), t("Is there a gay-owned coffee shop? Yes, Pony Coffee is LGBTQ-owned."),
          t("Tulsa has LGBTQ-owned and queer-friendly businesses, including Il Seme and Pony Coffee.")]
    fine = [c("Il Seme", "Queer-Owned", "Italian."), c("Pony Coffee", "Queer-Friendly", "Coffee."), c("Yoga Quest", "LGBTQ+ Ally", "Equality Business Alliance member."), t("This page used to call Pony Coffee queer-owned."), t("Il Seme is queer-owned."),
            t("Pony Coffee is open at 6:30am."), t("A business joins the Equality Business Alliance for $400 a year."),
            t("The Max is a block away, and our guide to LGBTQ-owned businesses has more."), t("Buy from queer-owned Tulsa businesses like Il Seme and Keys For Life.")]
    good = all(x == 1 for x in ok) and not any(fine)
    print("owned_by selftest:", "PASS" if good else ("FAIL", ok, fine))
    return 0 if good else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(selftest() if "--selftest" in sys.argv else main(sys.argv[1:]))
