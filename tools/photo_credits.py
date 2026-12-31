"""Every borrowed photo names the person who took it, and nobody else.

The photos in docs/blog/img/wikimedia come from Wikimedia Commons. Most may be used only with the photographer's name and
the licence next to them. On 2026-12-31 one article credited somebody else's name and licence, one called a
photographer's own work a public-domain nomination paper, and five captions had no name where the licence asks for one.

WHO is the table, copied from each photo's own page on Commons. A new photo goes in there first.
  python tools/photo_credits.py            reads every page under docs/ (no network)
  python tools/photo_credits.py --open     asks Commons again for every photo in the table
  python tools/photo_credits.py --selftest
"""
import glob, html, json, os, re, sys, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREE = "CC0"
# file in img/wikimedia: (title on Commons, name to print, licence)
WHO = {
    "AdahRobinsonHouse3.jpg": ("AdahRobinsonHouse3.jpg", "David Stapleton", "CC BY-SA 3.0"),
    "Boston_Avenue_Methodist_Episcopal_Church_Tulsa_78002270.jpg": ("Boston Avenue Methodist Episcopal Church Tulsa 78002270.jpg", "Joseph Zdanowski", "CC BY-SA 4.0"),
    "Boston_Avenue_Methodist_Episcopal_Church__Tulsa__OK__Exterior__North_07.JPG": ("Boston Avenue Methodist Episcopal Church, Tulsa, OK, Exterior, North 07.JPG", "Sarah J Malerich", "CC BY-SA 3.0"),
    "Downtown_Tulsa_At_Night_From_Chandler_Park.jpg": ("Downtown Tulsa At Night From Chandler Park.jpg", "Jordan Michael Winn", FREE),
    "Downtown_Tulsa_Skyline.jpg": ("Downtown Tulsa Skyline.jpg", "Jordan Michael Winn", FREE),
    "Gathering_Place_-_45581648835.jpg": ("Gathering Place - 45581648835.jpg", "Paul Sableman", "CC BY 2.0"),
    "Mayo_Hotel_Tulsa.jpg": ("Mayo Hotel Tulsa.jpg", "Camerafiend", "CC BY-SA 3.0"),
    "New_Gilcrease_Museum_rendering_in_Tulsa__OK.jpg": ("New Gilcrease Museum rendering in Tulsa, OK.jpg", "Mara3229", FREE),
    "Philbrook_Museum_of_Art.jpg": ("Philbrook Museum of Art.jpg", "Cwfordo", "CC BY-SA 3.0"),
    "Philbrook_Museum_of_Art_entrance_Tulsa_Oklahoma_DSC_0897.jpg": ("Philbrook Museum of Art entrance Tulsa Oklahoma DSC 0897.jpg", "Adavyd", "CC BY 4.0"),
    "Philbrook_Museum_of_Art_garden_Tulsa_Oklahoma_DSC_0916.jpg": ("Philbrook Museum of Art garden Tulsa Oklahoma DSC 0916.jpg", "Adavyd", "CC BY 4.0"),
    "Sunday_morning_kickball_game_on_the_Active_Oval_at_Piedmont_Park_in_early_March.jpg": ("Sunday morning kickball game on the Active Oval at Piedmont Park in early March.jpg", "Marc Merlin", "CC BY-SA 4.0"),
    "Sunset_Lanes_bowling_alley_-_Beaverton__OR__2015_.jpg": ("Sunset Lanes bowling alley - Beaverton, OR (2015).jpg", "Steve Morgan", "CC BY-SA 3.0"),
    "The_Gathering_Place_-_46426790372.jpg": ("The Gathering Place - 46426790372.jpg", "Paul Sableman", "CC BY 2.0"),
    "Tulsa_Club_Hotel_ballroom_looking_down_Tulsa_OK_2024-11-09_11-51-37.jpg": ("Tulsa Club Hotel ballroom looking down Tulsa OK 2024-11-09 11-51-37.jpg", "G. Edward Johnson", "CC BY 4.0"),
    "Tulsa_Club_building_front_360_photo_Tulsa_OK_2025-10-23_13-34-28_1.jpg": ("Tulsa Club building front 360 photo Tulsa OK 2025-10-23 13-34-28 1.jpg", "G. Edward Johnson", "CC BY 4.0"),
    "Tulsa_Oklahoma_Downtown_Buildings.jpg": ("Tulsa Oklahoma Downtown Buildings.jpg", "Tim Morgan", "CC BY-SA 3.0"),
    "Tulsa_River_Skyline.jpg": ("Tulsa River Skyline.jpg", "Camerafiend", "CC BY-SA 3.0"),
    "Tulsa__Oklahoma.jpg": ("Tulsa, Oklahoma.jpg", "Caleb Long", "CC BY-SA 2.5"),
    "Tulsa_s_Gathering_Place_-_46443394242.jpg": ("Tulsa's Gathering Place - 46443394242.jpg", "Paul Sableman", "CC BY 2.0"),
    "Woody_Guthrie_Center.jpg": ("Woody Guthrie Center.jpg", "Peter Greenberg", "CC BY-SA 3.0"),
    "Woody_Guthrie_Center_Tulsa_OK20220414_150921835.jpg": ("Woody Guthrie Center Tulsa OK20220414 150921835.jpg", "bobistraveling", "CC BY 2.0"),
}
SAME_PERSON = {"G. Edward Johnson": "Lorax"}          # his account name on Commons, his real name on his newer photos
LIST_PAGES = {"docs/blog/index.html": "Photo credits are on each article"}


def captions(page):
    """(photo file, caption) for every borrowed photo on the page; a caption belongs to the picture right before it."""
    for m in re.finditer(r'<img[^>]*src="[^"]*img/wikimedia/([^"?]+)[^"]*"[^>]*>(.{0,900})', page, re.S):
        c = re.search(r"<figcaption[^>]*>(.*?)</figcaption>", m[2], re.S)
        own = c and "<img" not in m[2][:c.start()] and "</figure>" not in m[2][:c.start()]
        yield m[1], re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c[1]))).strip() if own else ""


def problems(page, name):
    out, note = [], LIST_PAGES.get(name)
    for photo, cap in captions(page):
        if photo not in WHO:
            out.append(f"{name}: {photo} is not in the table (look up its page on Wikimedia Commons first)"); continue
        _, who, lic = WHO[photo]
        if note:
            if note not in page: out.append(f'{name}: small pictures without a name, and the line "{note}" is missing')
            continue
        said = re.search(r"(?:Photo|Picture)\s*[:,]\s*([^/.,]+(?:\. [A-Z][a-z]+ [A-Z][a-z]+)?)\s*/\s*(CC0|CC BY(?:-SA)? \d\.\d|[^(.]+)", cap)
        if lic == FREE and not said: continue             # a CC0 photo needs no name, a wrong one is still wrong
        if who not in cap or lic not in cap: out.append(f'{name}: {photo} is by {who}, {lic}. The caption says: "{cap[:120]}"')
    return list(dict.fromkeys(out))


def ask(names):
    u = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "titles": "|".join("File:" + WHO[n][0] for n in names),
        "prop": "imageinfo", "iiprop": "extmetadata", "format": "json", "redirects": 1})
    j = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "tulsagays-credit-check/1.0"}), timeout=40))
    got = {}
    for p in j["query"]["pages"].values():
        e = (p.get("imageinfo") or [{}])[0].get("extmetadata") or {}
        got[p["title"][5:]] = (re.sub(r"<[^>]+>", "", e.get("Artist", {}).get("value", "")), e.get("LicenseShortName", {}).get("value", ""))
    return got


def selftest():
    fig = lambda f, c: f'<figure><img src="img/wikimedia/{f}" alt="x"/><figcaption>{c}</figcaption></figure>'
    night, tim = "Downtown_Tulsa_At_Night_From_Chandler_Park.jpg", "Tulsa_Oklahoma_Downtown_Buildings.jpg"
    t = [("the wrong name of 12/31", fig(night, "Photo: Wikishire / CC BY-SA 4.0 (Wikimedia Commons). Downtown."), 1),
         ("the right name", fig(night, "Photo: Jordan Michael Winn / CC0 (Wikimedia Commons). Downtown."), 0),
         ("CC0 without a name", fig(night, "Downtown Tulsa at night."), 0),
         ("no name on a photo that needs one", fig(tim, "Photo: Wikimedia Commons. Downtown Tulsa"), 1),
         ("its name and licence", fig(tim, "Photo: Tim Morgan / CC BY-SA 3.0 (Wikimedia Commons). Downtown Tulsa"), 0),
         ("the next picture's name doesn't count", f'<figure><img src="img/wikimedia/{tim}"/></figure>' + fig(tim, "Photo: Tim Morgan / CC BY-SA 3.0"), 1),
         ("a photo nobody looked up", fig("New.jpg", "Photo: Somebody / CC BY 4.0"), 1)]
    bad = [n for n, p, k in t if len(problems(p, "docs/blog/x.html")) != k]
    print(f"photo_credits selftest: {len(t) - len(bad)}/{len(t)}" + (f" FAILED: {bad}" if bad else ""))
    return bool(bad)


def main(a):
    if "--selftest" in a: return selftest()
    if "--open" in a:
        got = ask(list(WHO)); bad = []
        for f, (title, who, lic) in WHO.items():
            g = got.get(title, ("", ""))
            if not (who in g[0] or SAME_PERSON.get(who, "\0") in g[0]) or g[1] != lic: bad.append(f"{f}: Commons says {g}, the table says {(who, lic)}")
        print("\n".join(bad)); print(f"photo_credits: {len(WHO)} photos asked, {len(bad)} differ"); return bool(bad)
    out, n = [], 0
    for f in sorted(glob.glob(os.path.join(ROOT, "docs", "**", "*.html"), recursive=True)):
        page = open(f, encoding="utf-8", errors="replace").read()
        if "img/wikimedia/" in page: n += 1; out += problems(page, os.path.relpath(f, ROOT).replace("\\", "/"))
    print("\n".join(out)); print(f"photo_credits: {'OK, ' if not out else ''}{n} pages with borrowed photos, {len(out)} captions to fix")
    return bool(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace"); sys.exit(main(sys.argv[1:]))
