"""docs/404.html: what a visitor gets at an address that isn't there (2026-12-31).

Every event has its own share page while its week is up, and the next build removes it, so a link shared last month, or one Google still
knows (103 of them on 2026-12-31), opened GitHub's own error page: grey, technical, no way back. This page says the night is over, with
its date when the address carries one, and shows what is still to come: the home page's event of the week and its "Not every week" row, read
back out of it, by the same rule, so a party that is over makes room for the next one. Only the date is taken from the address, never its words.

    python tools/gen_lost_page.py              write it (the page build does this too)
    python tools/gen_lost_page.py --check      fail when the menu, the row or a link is missing
"""
import html
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import gen_topic_pages as G  # noqa: E402

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
OUT = os.path.join(DOCS, "404.html")
SHOWN = 5
TITLE = "That Page Is Gone"
STYLE = """<style>
.lost-list{list-style:none;padding:0;margin:.5rem 0 1.6rem}
.about-content .lost-list li{display:grid;grid-template-columns:128px 1fr;gap:2px 18px;padding:15px 0;border-bottom:1px solid var(--line)}
.about-content .lost-list li::before{content:none}.about-content .lost-list li[hidden],.lost[hidden]{display:none}
.lost-list .t{color:var(--tg-pink);font-weight:700;line-height:1.45}
.lost-list b{display:block;font-size:1.08rem;line-height:1.35}.about-content .lost-list b a{color:var(--text-primary);text-decoration:none}.about-content .lost-list b a:hover{text-decoration:underline}
.lost-list .v{color:var(--text-muted);font-size:.95rem}
.lost-go{display:flex;flex-wrap:wrap;gap:10px}
.about-content .lost-go a{border:1px solid var(--line-strong);border-radius:999px;padding:13px 20px;color:var(--text-primary);text-decoration:none;font-weight:700}
.about-content .lost-go a:first-child{background:var(--tg-pink);border-color:var(--tg-pink);color:#17060c}
@media (max-width:560px){.about-content .lost-list li{grid-template-columns:86px 1fr;gap:2px 12px}}
</style>"""
# the row's rule is home-v2.js's: the reader's night (until 5 AM) has its own list, best first, and the next days fill it up
JS = """<script>(function(){var n=new Date(new Date().toLocaleString('en-US',{timeZone:'America/Chicago'})),p=function(x){return(x<10?'0':'')+x},
iso=function(d){return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())},today=iso(n),night=iso(new Date(n.getTime()-18e6)),m=n.getHours()*60+n.getMinutes(),
u=document.querySelector('.lost-list'),li=u?[].slice.call(u.children):[],days=[],show=[],
at=function(k,d){var x=(' '+k.dataset.on).split(' '+d+':')[1];return x===undefined?-1:parseInt(x,10)},
over=function(k){if(k.dataset.date>today)return false;if(k.dataset.date<night)return true;var x=k.dataset.date<today?m+1440:m,s=k.dataset.start,e=k.dataset.end;return s?x>(e?+e:+s+180):false};
li.forEach(function(k){k.dataset.on.split(' ').forEach(function(x){x=x.split(':')[0];if(x>=night&&days.indexOf(x)<0)days.push(x)})});
days.sort().forEach(function(d){li.filter(function(k){return at(k,d)>=0}).sort(function(a,b){return at(a,d)-at(b,d)}).forEach(function(k){if(show.length<%d&&show.indexOf(k)<0&&!over(k))show.push(k)})});
li.forEach(function(k){k.hidden=show.indexOf(k)<0});
show.sort(function(a,b){return a.dataset.date+p(+a.dataset.start>999?1:0)+a.dataset.start<b.dataset.date+p(+b.dataset.start>999?1:0)+b.dataset.start?-1:1}).forEach(function(k){u.appendChild(k)});
if(!show.length&&u)u.parentNode.hidden=true;
var a=/\\/e\\/.*?(20\\d\\d)-(\\d\\d)-(\\d\\d)/.exec(location.pathname),w=document.getElementById('lost-what');
if(a&&w){var d=new Date(+a[1],+a[2]-1,+a[3]),s=d.toLocaleDateString('en-US',{weekday:'long',month:'long',day:'numeric',year:'numeric'});
if(iso(d)<night)w.textContent='That one was '+s+', and it\\u2019s over. Tulsa isn\\u2019t.';else w.textContent='That one is down for '+s+', and its link has changed. Look for it in the week\\u2019s list.'}
})();</script>""" % SHOWN


def clock(minutes):
    """1260 -> '9pm', 1170 -> '7:30pm', the way the row writes it."""
    h, m = divmod(int(minutes) % 1440, 60)
    return f"{h % 12 or 12}" + (f":{m:02d}" if m else "") + ("pm" if h >= 12 else "am")


def event_of_the_week(page, days):
    """The box's event, one row for each of its nights, first on every day up to that night. The row under the box leaves it out."""
    box = re.search(r'<div class="eotw-box" data-nights="([^"]+)"(?: data-start="(\d+)")?(?: data-end="(\d+)")?>(.*?)<div class="eotw-next"', page, re.S)
    if not box:
        return []
    nights, plain = sorted(box[1].split(",")), lambda rx: html.unescape(re.sub(r"<[^>]+>", "", (re.search(rx, box[4], re.S) or ["", ""])[1])).strip()
    link, out, before = re.search(r'<a class="go" href="([^"]+)"', box[4]), [], ""
    for n in nights:
        on = [d for d in days if before < d <= n]
        if on:
            out.append({"date": n, "on": " ".join(f"{d}:0" for d in on), "start": box[2] or "", "end": box[3] or "", "day": f"{date.fromisoformat(n):%A}", "time": clock(box[2]) if box[2] else "",
                        "title": plain(r"<h3>(.*?)</h3>"), "link": html.unescape(link[1]) if link else "/", "where": plain(r'<span class="at">(.*?)</span>')})
        before = n
    return out


def rows(page):
    """[{date, on, start, end, day, time, title, link, where}]: the event of the week, then the home page's row, the whole week of it."""
    out = []
    for attrs, card in re.findall(r'<article class="spk"([^>]*)>(.*?)</article>', page, re.S):
        a = dict(re.findall(r'data-(\w+)="([^"]*)"', attrs))
        day, _, clock = html.unescape(re.search(r'<div class="wd">(.*?)</div>', card, re.S)[1]).partition(" \u00b7 ")
        link, name = re.search(r'<h4><a href="([^"]*)"[^>]*>(.*?)</a></h4>', card, re.S).groups()
        where = re.search(r'<div class="at">(.*?)</div>', card, re.S)
        out.append({"date": a["date"], "on": a["on"], "start": a.get("start", ""), "end": a.get("end", ""), "day": day.split(",")[0], "time": clock,
                    "title": html.unescape(re.sub(r"<[^>]+>", "", name)).strip(), "link": html.unescape(link), "where": html.unescape(re.sub(r"<[^>]+>", "", where[1])) if where else ""})
    return event_of_the_week(page, sorted({x.split(":")[0] for r in out for x in r["on"].split()})) + out


def render(week):
    esc = G.esc
    li = "".join(f'<li data-date="{r["date"]}" data-on="{r["on"]}" data-start="{r["start"]}" data-end="{r["end"]}"><span class="t">{esc(r["day"])}<br>{esc(r["time"])}</span>'
                 f'<div><b><a href="{html.escape(r["link"], quote=True)}"' + (' target="_blank" rel="noopener"' if r["link"].startswith("http") else "")
                 + f'>{esc(r["title"])}</a></b><span class="v">{esc(r["where"])}</span></div></li>' for r in week)
    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{TITLE} | Tulsa Gays</title>
<meta name="description" content="That page is gone. Here's what's still to come in gay Tulsa this week.">
<meta name="robots" content="noindex">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link rel="stylesheet" href="/style.css">
{G.GA}
{STYLE}
</head>
{G._header("404.html")}
<main class="container">
  <div class="week-header"><h1>{TITLE}</h1><div class="rainbow-bar rainbow-gradient"></div></div>
  <div class="about-content">
    <p class="topic-intro"><span id="lost-what">If you followed a link to an event, it's probably over. Tulsa isn't.</span></p>
    <section class="lost"><h2>Still to come this week</h2><ul class="lost-list">{li}</ul></section>
    <p class="lost-go"><a href="/">See the whole week</a><a href="/guides/every-week-in-gay-tulsa.html">The regular nights</a><a href="/guides/dates-worth-saving.html">Big dates ahead</a></p>
  </div>
</main>
{JS}
{G.FOOTER}"""


def build():
    with open(os.path.join(DOCS, "index.html"), encoding="utf-8") as f:
        week = rows(f.read())
    page = render(week)
    with open(OUT + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    os.replace(OUT + ".tmp", OUT)
    print(f"[lost-page] {len(week)} of the week's specials -> docs/404.html")
    return week


def check():
    bad = []
    try:
        with open(OUT, encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(DOCS, "index.html"), encoding="utf-8") as f:
            home = rows(f.read())
    except OSError as exc:
        print("[lost-page]", exc)
        return 1
    here = re.findall(r'<li data-date="([^"]*)" data-on="([^"]*)" data-start="([^"]*)"', page)
    if sorted(here) != sorted((r["date"], r["on"], r["start"]) for r in home):
        bad.append("its row is not the home page's (build it again)")
    if "noindex" not in page or 'rel="canonical"' in page:
        bad.append("it must stay out of search and stand for no address")
    if re.search("[\u2013\u2014]", re.sub(r"(?s)<(script|style).*?</\1>", " ", page)):
        bad.append("a dash the house style leaves out")
    for u in sorted(set(re.findall(r'(?:href|src)="([^"#]+)"', page))):
        if u.startswith(("http", "mailto:")):
            continue
        p = os.path.join(DOCS, *u.strip("/").split("/")) if u != "/" else os.path.join(DOCS, "index.html")
        if not u.startswith("/"):
            bad.append(f"{u}: only addresses from the root work, the page is shown at any depth")
        elif not (os.path.isfile(p) or os.path.isfile(os.path.join(p, "index.html"))):
            bad.append(f"{u}: leads nowhere")
    print("[lost-page] " + ("OK" if not bad else "; ".join(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    if "--check" not in sys.argv:
        build()
    sys.exit(check())
