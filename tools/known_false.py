"""Things this site published that were wrong, so they can't come back (2026-12-31).

"The Arts District runs along East 2nd to 6th" had been copied from one article into a dozen, because every new article learns from the old ones.
Each row below is a mistake that really stood here, with what is true and where that was read. Fix one, add a row.

    python tools/known_false.py [FILE...]    every page without FILE; exit 1 names the page, the sentence and the truth
    python tools/known_false.py --selftest
"""
import glob
import html
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (what must not be said in one sentence, unless the sentence also has this, what is true)
FALSE = [
    (r"\bEagle\b.*Arts District|Arts District.*\bEagle\b|1338 E.{0,60}Arts District", r"Pearl|mile|short ride|short drive|parking|just east|route went", "The Eagle, 1338 E 3rd St, is in the Pearl District, just east of downtown (OpenStreetMap)."),
    (r"(?:Equality Center|621 E\.? 4th).*(?:in|,)\s+(?:the\s+)?(?:Tulsa'?s?\s+)?Arts District", r"East Village|just east|outside", "The Equality Center, 621 E 4th St, is in the East Village (OpenStreetMap)."),
    (r"Arts District.{0,40}(?:East 2nd|E 2nd).{0,12}(?:6th)", None, "The Tulsa Arts District is the part of downtown north of the tracks."),
    (r"514 S\.? Boston.{0,40}Arts District|Elote.{0,60}in (?:the |Tulsa's )?Arts District", None, "Elote, 514 S Boston Ave, is in the Deco District."),
    (r"Circle Cinema.{0,80}Arts District|Arts District.{0,40}Circle Cinema", r"Kendall|two miles|close to|its own evening|film festival", "Circle Cinema, 10 S Lewis Ave, is in Kendall-Whittier, about two miles east of downtown."),
    (r"Pony Coffee.{0,30}in the Arts District", r"Riverview|1623", "Pony Coffee is at 1623 S Main St."),
    (r"\bICAO\b.{0,60}(?:leather|kink)", None, "ICAO is the Imperial Court of All Oklahoma, a drag court that raises money for charity."),
    (r"\bEagle\b.{0,90}(?:national|bar) (?:chain|network)|\bEagle\b.{0,120}started in Chicago|\bEagle\b.{0,60}part of (?:a|that|the) (?:national )?(?:chain|network)", r"not a chain|isn't a chain|never a chain", "The first Eagle was the Eagle's Nest in New York, 1970; every bar with the name is its own business (NBC News, 2017-10-24)."),
    (r"\bEagle\b.{0,80}\b[Dd]rag\b.{0,40}\bFridays?\b|\bFridays?\b.{0,40}\b[Dd]rag\b.{0,60}\bEagle\b", r"\bnot\b|happy hour|Majestic", "The Eagle has no weekly drag night: Friday is happy hour until 8 and a different party at 10 (its own posts, Nov 6 to Dec 30, 2026)."),
    (r"\bEagle\b.{0,60}karaoke.{0,20}\b8 ?(?:pm|:00)", None, "Tuesday karaoke at the Eagle starts at 9; the bartenders change at 8."),
    (r"Oklahoma's longest[- ]running drag brunch", None, "Its owner calls Elote's Tulsa's longest running (Tulsa Flyer, 2026)."),
    (r"(?:newsletter|inbox|delivered).{0,40}\bevery Monday|\bevery Monday\b.{0,30}(?:inbox|newsletter)", None, "The post is Monday, the newsletter Tuesday at 10am."),
    (r"(?:Yellow Brick Road|\bYBR\b|2630 E\.? 15th).{0,70}Cherry Street|Cherry Street.{0,70}(?:Yellow Brick|\bYBR\b|2630 E)", r"east of|between Lewis|[Ff]arther|[Ff]urther|down the street|down 15th|past Utica|not on Cherry|\?$", "Yellow Brick Road, 2630 E 15th St, is between Lewis and Harvard; Cherry Street runs from Peoria to Utica (travelok.com)."),
    (r"only lesbian bar (?:left )?in (?:the state|Oklahoma)\b|\bthe state's (?:only |last )?lesbian bar|Oklahoma's (?:only|last|lone) lesbian bar", None, "Oklahoma has two bars on the Lesbian Bar Project's list: Yellow Brick Road in Tulsa and Frankie's in Oklahoma City."),
    (r"(?i)\bGoff\b.{0,90}\b(?:23 years old|at (?:age )?23\b)|\b23[- ]year[- ]old\b.{0,60}\bGoff\b", None, "Bruce Goff was 21: the Tulsa Club's drawings were ready by November 1925 (the Goff Map)."),
    (r"(?i)Tulsa Club.{0,400}(?:original (?:art )?deco detail\w*|(?:plasterwork|zigzag motifs|tilework) (?:is|are) intact)", None, "Much of the Tulsa Club's old inside was too far gone to save; the terrazzo and hardwood floors were restored (Preservation Magazine, summer 2019)."),
    (r"(?i)Christ the King.{0,120}Goff designed the interior|Goff.{0,60}(?:interior furniture, altars,? and mosaics)", None, "Christ the King is Barry Byrne's; Goff did the side altar mosaics, a throne and a bench (the Goff Map)."),
    (r"(?:newsletter|inbox).{0,50}\bMonday mornings?\b|\bMonday mornings?\b.{0,50}(?:newsletter|inbox)", None, "The newsletter comes Tuesdays at 10am."),
    (r"Saturn Room.{0,40}drag bingo|drag bingo.{0,40}Saturn Room", None, "Saturn Room's bingo was never a drag bingo; that event was made up."),
    (r"Lambda (?:Bowling|League).{0,60}(?:Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)s?\b", r"Monday", "Lambda Bowling League plays Mondays at 7."),
    (r"(?:Yellow Brick Road|YBR).{0,60}(?:Tuesday karaoke|karaoke (?:on |every )?Tuesdays?)", None, "YBR moves its nights and names them in its own posts each week."),
    (r"Catrina.{0,40}\bgay bar\b", None, "Not a gay bar."),
    (r"Vitus.{0,90}(?:18th and Boston|18th & Boston|Brookside|S(?:outh|\.)? Boston)|1707 S(?:outh|\.)? Boston", r"Elgin", "St. Vitus is at 112 S Elgin Ave, downtown (its own site)."),
    (r"\b[Ii]l Seme\b.{0,90}(?:Cherry Street|15th St)|Cherry Street.{0,70}\b[Ii]l Seme\b|1635 E\.? 15th", r"W 5th|downtown|Downtown", "Il Seme is at 15 W 5th St, downtown (its own site)."),
    (r"Ambassador.{0,70}[Mm]idtown|1324 S\.? Main.{0,20}[Mm]idtown", None, "The Ambassador Hotel, 1324 S Main St, is downtown (its own site)."),
    (r"May 14,? 2026.{0,80}(?:SB|Senate Bill) 904|(?:SB|Senate Bill) 904.{0,60}(?:signed|law).{0,30}May 14|Stitt signed (?:it|the bill|the law).{0,12}May 14", None, "SB 904 was approved by the governor on May 12, 2026 (oklegislature.gov)."),
    (r"(?:HB|House Bill) ?3586.{0,220}(?:protects? (?:parents|families) who support|for (?:being )?(?:willing to support|supporting) a child)", r"backwards|wrong way", "HB 3586 protects adoptive parents who REFUSE to support a child's transition (section 2 of the enrolled bill)."),
    (r"(?:HB|House Bill) ?1219.{0,160}(?:still (?:sitting|pending|alive|moving)|next February|not yet|could be called)|(?:pride flag (?:ban|bill)).{0,120}(?:still (?:sitting|pending|alive)|next February)", None, "HB 1219 died with the 60th Legislature in May 2026; a new Legislature starts on February 1, 2027."),
    (r"(?i)\b(?:queer|gay|lgbt\w*\+?)[- ]owned (?:\w+ ){0,2}(?:coffee|roaster|ice cream)", r"(?i)don't know|used to call|is there a", "No Tulsa coffee or ice cream shop's owner says so in public (Pony Coffee, Cherry & Bark and four more read on Dec 31, 2026)."),
    (r"(?i)city[- ]sanctioned (?:list|director)", None, "The lists are the Equality Center's own, okeq.org/food-drink and okeq.org/eba."),
    (r"Queer Women's Collective.{0,120}\b5(?::00)?(?: ?pm)? ?(?:to|-) ?6:30", None, "The group's own posts say 5:30 to 7:30; OkEq's calendar shows an old hour."),
]


def sentences(h):
    """Every sentence a reader or a search engine gets: the text, the descriptions and the answers in the structured data."""
    meta = " \n".join(re.findall(r'<meta[^>]+(?:name|property)="(?:description|og:description|twitter:description)"[^>]*>', h) + re.findall(r'alt="[^"]*"', h))
    h = re.sub(r"(?s)<style\b.*?</style>|<!--.*?-->", "", h)
    h = re.sub(r'(?s)<script(?! type="application/ld\+json")\b.*?</script>', "", h) + "\n" + re.sub(r'[<>]|\b(?:meta|name|property|content|alt)=', " ", meta)
    h = re.sub(r"</(?:p|h[1-6]|li|div|tr|figcaption|script|td)>|\"\}|\", \"", "\n", h)
    h = re.sub(r"\n(?=\s*[a-z])", " ", re.sub(r"[ \t\r]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))))
    return [re.sub(r"\s+", " ", s).strip() for l in h.split("\n") for s in re.split(r"(?<=[.!?])\s+", l) if s.strip()]


def previews(h):
    """What a shared link or a search result shows, each line whole behind the page's title: "Leather bar. Drag on Fridays." says nothing
    false until you know which bar (2026-12-31)."""
    title = html.unescape(" ".join(re.findall(r"(?s)<title>(.*?)</title>", h)))
    shown = [html.unescape(m) for t in re.findall(r'<meta[^>]+(?:name|property)="(?:og:|twitter:)?description"[^>]*>', h) for m in re.findall(r'content="([^"]*)"', t)]
    return [re.sub(r"\s+", " ", f"{title}: " + re.sub(r"[.!?]\s+", "; ", d)).strip() for d in dict.fromkeys(shown)]


def wrong(h):
    out = []

    def look(s, told=()):
        for bad, unless, truth in FALSE:
            if re.search(bad, s) and not (unless and re.search(unless, s)) and truth not in told:
                out.append((s[:260], truth))
                return
    for s in dict.fromkeys(sentences(h)):
        look(s)
    for s in previews(h):   # a preview adds only what no sentence of the page showed yet
        look(s, {truth for _, truth in out})
    return out


def pages():
    ps = [p.replace("\\", "/") for p in glob.glob(os.path.join(ROOT, "docs", "**", "*.html"), recursive=True)]
    return sorted(p for p in ps if "/docs/e/" not in p and "/archive" not in p and "/newsletter/" not in p)


def main(argv):
    n, files = 0, argv or pages()
    for p in files:
        with open(p, encoding="utf-8") as f:
            for s, truth in wrong(f.read()):
                n += 1
                print(f"{os.path.relpath(p, ROOT)}: {s}\n    true: {truth}")
    print(f"known_false: {len(files)} pages, {n} sentences to fix" if n else f"known_false: OK, {len(files)} pages")
    return 1 if n else 0


def selftest():
    say = lambda s: len(wrong(f"<p>{s}</p>"))
    ok = [say("The Tulsa Eagle is a leather bar in the Arts District."), say("1338 E 3rd St, Arts District"), say("The ICAO, a national leather and kink organization, holds nights."), say("Get the newsletter every Monday."),
          say("The Tulsa Eagle is part of the national Eagle bar chain."), say("The Eagle runs drag on Fridays year-round."), say("Elote is at 514 S Boston Avenue in Tulsa's Arts District."), say("The Tulsa Arts District (East 2nd to East 6th, roughly) is the center."),
          say("Yellow Brick Road (YBR) 2630 E 15th St, Cherry Street"), say("From a leather bar to the only lesbian bar in the state, here they are."), say("Get it in your inbox on Monday mornings."),
          say("The Tulsa Club Hotel, designed by Bruce Goff in 1927 at age 23."), say("The Tulsa Club Hotel is a gorgeous property with a restored ballroom and original deco detailing throughout."), say("Goff designed the interior furniture, altars, and mosaics here in 1928.")]
    fine = [say("Club Majestic is in the Arts District, and the Tulsa Eagle is about a mile east in the Pearl District."), say("It isn't a chain, and the Eagle is its own bar."), say("The Eagle's happy hour runs until 8pm on Fridays."), say("Gypsy Coffee House in the Arts District opens early."),
            say("Lambda Bowling League plays every Monday at 7, not Thursday."), say("Lambda Unity, an open AA meeting, is here on Saturdays at 5 pm."), say("Yellow Brick Road is on East 15th Street, east of Cherry Street."), say("Tulsa's only lesbian bar, and everybody is welcome."), say("Bruce Goff was 21 when the Tulsa Club's drawings were done."), say("Goff did the mosaics behind the two side altars at Christ the King."), wrong('<meta name="description" content="A first-timer\'s guide to the Tulsa Eagle"/>') and 1 or 0]
    eagle = "<title>Your First Time at the Tulsa Eagle | Tulsa Gays</title>"
    ok += [len(wrong(eagle + '<meta content="Leather bar. Drag on Fridays. Great patio." property="og:description"/>')),
           len(wrong(eagle + '<meta name="twitter:description" content="Leather bar. Open daily. The Arts District."/>'))]
    fine += [len(wrong(eagle + '<meta content="Leather bar. Karaoke at 9 on Tuesdays. Happy hour until 8 on Fridays. The Pearl District." property="og:description"/>')),
             len(wrong('<title>Club Majestic, first time</title><meta content="Two floors. Drag on Fridays. The Arts District." property="og:description"/>'))]
    good = all(x == 1 for x in ok) and not any(fine) and len(wrong('<meta name="description" content="The Tulsa Eagle, a bar in the Arts District"/>')) == 1
    print("known_false selftest:", "PASS" if good else ("FAIL", ok, fine))
    return 0 if good else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main(sys.argv[1:]))
