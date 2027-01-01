"""The weekly carousel in the site's look (kit.py): the cover, a slide a day, the closing slide and the mid-week card.

content/image_maker.py decides what a slide says (the pick, the order, the season's lines, the fallbacks) and calls these
to draw it. Each returns a 1080x1080 picture and what the drawing measured, so the checks before a post still have the
numbers they need. Text is never cut: the biggest type that fits is used, then the line about each event goes.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit  # noqa: E402
import scenes as SC  # noqa: E402

e = SC.e
CSS = SC.BASE + """
body{width:1080px;height:1080px}.sky{left:330px;right:auto;width:600px}.st{right:34px;bottom:18px}
.top{position:absolute;left:62px;right:62px;top:118px;display:flex;align-items:flex-end;justify-content:space-between;gap:24px}.top .an{font-size:128px;line-height:1.08;white-space:nowrap}
.top .it{font-size:52px;text-align:right;padding-bottom:16px;line-height:1.02}.top .it b{display:block;font:700 25px/1.2 "Hanken Grotesk";letter-spacing:.08em;text-transform:uppercase;color:var(--ac);margin-bottom:5px}
.box{position:absolute;left:62px;right:62px;top:276px;height:var(--lim);display:flex;flex-direction:column;justify-content:space-between}
.r{display:grid;grid-template-columns:calc(170px*var(--k)) 1fr;column-gap:20px;align-items:start;padding:0 8px}
.t{font:400 calc(50px*var(--k))/1.06 Anton;color:var(--ac);white-space:nowrap}h3{font:800 calc(44px*var(--k))/1.08 "Hanken Grotesk";letter-spacing:-.012em;text-wrap:balance}
.v{margin-top:4px;font:700 calc(31px*var(--k))/1.18 "Hanken Grotesk";opacity:.88}.w{margin-top:7px;font:500 calc(29px*var(--k))/1.27 "Hanken Grotesk";opacity:.94;text-wrap:pretty}
.v .sh{margin-left:.7em;vertical-align:-.28em;font-size:calc(23px*var(--k))}
.ld{position:relative;border:4px solid var(--ac);border-radius:24px;padding:calc(30px*var(--k)) 30px calc(22px*var(--k));background:color-mix(in srgb,var(--ac) 11%,var(--bg))}
.ld u{position:absolute;top:0;left:28px;transform:translateY(-52%);text-decoration:none;background:var(--ac);color:var(--bg);font:400 27px/1 Anton;letter-spacing:.03em;text-transform:uppercase;padding:8px 15px 9px;border-radius:8px}
.ld h2{font:400 calc(58px*var(--k))/1.12 Anton;text-transform:uppercase;text-wrap:balance}.ld .v{font-size:calc(35px*var(--k));opacity:1}.ld .v b{font:400 1.2em/1 Anton;color:var(--ac);margin-right:.4em}.ld .sh{margin-top:calc(14px*var(--k))}
.ld .nm{font:800 calc(37px*var(--k))/1.15 "Hanken Grotesk";margin-top:calc(8px*var(--k))}.v .nm{font-weight:800;opacity:1;color:var(--ac)}
.t .sh{display:block;margin-top:calc(7px*var(--k));font-size:calc(22px*var(--k))}
.nw .w{display:none}.nw .ld .w{display:block}.nl .w{display:none}
.ft{position:absolute;left:62px;bottom:44px;width:720px}.ft b{display:block;font:400 50px/1.1 Anton;text-transform:uppercase;color:var(--ac)}.ft span{display:block;margin-top:4px;font:700 29px/1.25 "Hanken Grotesk"}
.pill{display:inline-block;font:700 27px/1 "Hanken Grotesk";letter-spacing:.13em;text-transform:uppercase;border:2px solid color-mix(in srgb,var(--fg) 34%,transparent);border-radius:99px;padding:14px 24px}
"""
# k is the type size; tries go from big to small, first with every line about the events, then without some of them (a regular night's goes
# first: data-d), then with only the pick's, then none. A day used to lose every line at once when one was too many (2026-12-30).
FIT = """window.fit=()=>{const x=document.querySelector('.box'),s=document.querySelector('.s'),L=LIMIT,G=GAP,used=()=>{x.style.height='auto';const h=x.getBoundingClientRect().height+G*(x.children.length-1);x.style.height='';return h},
wide=()=>[...x.querySelectorAll('*')].some(q=>{const r=q.getBoundingClientRect();return r.width&&r.right>1022});document.querySelectorAll('[data-fit]').forEach(b=>{const w=b.scrollWidth;if(w>+b.dataset.fit)b.style.fontSize=parseFloat(getComputedStyle(b).fontSize)*b.dataset.fit/w+'px'});
document.querySelectorAll('[data-tall]').forEach(b=>{for(let z=parseFloat(getComputedStyle(b).fontSize);b.getBoundingClientRect().height>+b.dataset.tall&&z>60;){z-=4;b.style.fontSize=z+'px'}});
const W=[...x.querySelectorAll('.r .w')].sort((a,b)=>(+a.dataset.d||0)-(+b.dataset.d||0)),T=[['',TOPK,.8,0]];for(let i=1;i<W.length;i++)T.push(['',TOPK,.86,i]);T.push(['nw',1.1,.72,0],['nl',1.05,.6,0]);
let hit=null;for(const [c,hi,lo,cut] of T){x.className='box '+c;W.forEach((w,i)=>w.style.display=i<cut?'none':'');for(let k=hi;k>=lo&&!hit;k-=.02){s.style.setProperty('--k',k);if(used()<=L&&!wide())hit={k,lines:c||(cut?'less '+cut:'')}}if(hit)break}
const n=x.children.length,free=hit?(L-used()+G*(n-1))/Math.max(1,n-1):0;if(hit&&(n<2||free>84)){x.style.justifyContent=n<2?'flex-start':'space-evenly'}
const q=a=>{const r=a.getBoundingClientRect();return [r.top,r.bottom]},ld=x.querySelector('.ld'),u=x.querySelector('.ld u');
return {fits:!!hit,...(hit||{}),text:s.innerText,spans:[...x.children].map(q),box:ld?q(ld):null,tag:u?q(u):null,head:document.querySelector('.top')?q(document.querySelector('.top'))[1]:0,foot:q(document.querySelector('.ft'))[0]}}"""


def _draw(body: str, pal: str, limit: int, gap=26, topk=1.24, css="", fit=True):
    from PIL import Image
    page = (f'{SC.HEAD}<style>{CSS}{css}</style><section class="s" style="{SC.vars_of(pal)};--k:1;--lim:{limit}px"><div class="dusk"></div>{body}</section>'
            f'<script>{FIT.replace("LIMIT", str(limit)).replace("GAP", str(gap)).replace("TOPK", str(topk))}</script>')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        said = SC.shoot(page, (1080, 1080), Path(tmp) / "s.png", fit="window.fit()" if fit else None)
        im = Image.open(Path(tmp) / "s.png").convert("RGB")
        im.load()
    return im, said or {}


def _art(day, pal, tall, solemn=False, extra=""):
    st = kit.statue("st", "var(--bg)").replace("<svg ", f'<svg style="height:{tall}px{extra}" ', 1)
    return f'<div class="sky">{SC.city()}</div>{SC.flags(day, 1080, 112, 12, pal, solemn)}{st}'


def short_name(name):
    """The event's name under a headline, without a tail that only names the host: "... Dance Lessons @ TCWDA"."""
    return re.sub(r"\s+@\s+\S.*$", "", name)


def _lead(x, tag, own=True):
    """With a headline (tools/day_plan.py) the reason to go is the big type and the event's name stands under it (2026-12-31, the owner: "very dry
    and boring ... It just says 'New Year's, New Year's' at different bars")."""
    hook = x.get("hook") if own else ""
    return (f'<div class="ld">{f"<u>{e(tag)}</u>" if tag else ""}<h2>{e(hook or x["title"])}</h2>{f"<p class=nm>{e(short_name(x['title']))}</p>" if hook else ""}<p class="v"><b>{e(x["when"])}</b>{e(x["venue"])}</p>'
            + (f'<p class="w">{e(x["why"])}</p>' if x.get("why") and own else "") + (kit.score(x["score"]) if x["score"] >= 3 else "") + "</div>")


def together(venue) -> str:
    """A short venue name stays on one line: "VFW Post / 577" left the number alone on its own (2026-12-31)."""
    return f'<span style="white-space:nowrap">{e(venue)}</span>' if venue and len(venue) <= 30 else e(venue)


def _row(x, drop=0):
    when = e(x["when"]).replace(" + ", " +<br>")  # two shows: the second hour goes under the first, or it runs into the title (2026-12-31)
    hook, name, tag = x.get("hook") or "", x["title"], x.get("tag") or ""
    if hook:
        name = short_name(name)
    said = (f"<span class=nm>{e(name)}</span> \u00b7 " if hook else "") + (f"<b>{e(tag)}</b> \u00b7 " if tag and tag.lower() not in name.lower() else "")
    # the drillers stand under the hour: behind a headline's name, reason and place they wrapped onto a line of their own
    return (f'<div class="r"><span class="t">{when}{kit.score(x["score"], label=False) if x["score"] >= 4 else ""}</span><div><h3>{e(hook or x["title"])}</h3><p class="v">{said}{together(x["venue"])}</p>'
            + (f'<p class="w" data-d="{drop}">{e(x["why"])}</p>' if x.get("why") else "") + "</div></div>")


def day_slide(day: dt.date, cards: list, pick: int, more: int, holiday=None, solemn=False):
    """cards are in start-time order; `pick` is the index of the day's best one, which gets the box."""
    pal = "night" if solemn else SC.ORDER[day.weekday()]
    # which line goes first when they don't all fit: a regular night's, then the least gay one, the latest of the day first
    order = sorted(range(len(cards)), key=lambda i: (not str(cards[i].get("tag") or "").startswith(("Every ", "Most ", "Some ")), cards[i]["score"], -i))
    rows = "".join(_lead(x, "" if x.get("plain") else x.get("tag") or "Top pick") if i == pick else _row(x, order.index(i)) for i, x in enumerate(cards)) or '<div class="r"><span></span><h3>Check tulsagays.com for events</h3></div>'
    line = f"+{more} more today" if more > 0 else "Your full queer week"
    return _draw(f'{_art(day, pal, 186, solemn)}<div class="top"><div class="an" data-fit="{560 if holiday else 660}">{day:%A}</div><div class="it">{f"<b>{e(holiday)}</b>" if holiday else ""}{day:%B} {day.day}</div></div>'
                 f'<div class="box">{rows}</div><div class="ft"><b>{line}</b><span>See them all at tulsagays.com</span></div>', pal, 590)


def cover(day: dt.date, head: str, when: str, tagline: str, label: str, cards: list, foot: str, solemn=False):
    """One event of the week fills the box; two sit side by side."""
    two = len(cards) > 1
    css = """.hd{position:absolute;left:62px;top:128px;font:700 27px/1.2 "Hanken Grotesk";letter-spacing:.15em;text-transform:uppercase;color:var(--ac)}.wm{position:absolute;left:58px;top:166px;font:400 212px/.98 Anton}.wm i{font-style:normal;color:var(--ac)}
.tg{position:absolute;left:62px;top:590px;width:800px;font:italic 600 42px/1.12 "Cormorant Garamond";text-wrap:balance}.box{top:706px}.ft{bottom:30px;width:940px;display:flex;align-items:baseline;gap:26px}.ft b{font-size:44px}.ft span{font-size:24px;opacity:.86}
.wd{position:absolute;left:470px;top:0}.two{display:grid;grid-template-columns:1fr 1fr;gap:26px}.two .ld{padding:calc(32px*var(--k)) 24px calc(18px*var(--k))}.two .ld h2{font-size:calc(43px*var(--k))}.two .ld .v{font-size:calc(29px*var(--k))}.two .ld .w{font-size:calc(25px*var(--k))}
.date{position:absolute;left:62px;top:0}"""
    boxes = "".join(_lead(x, x.get("tag") or (label if not i else "Also this week")) for i, x in enumerate(cards))
    # the box starts under the line of copy; a long line takes two rows, so the type of the box gives way, never the words
    body = (f'{_art(day, "night", 470, solemn, ";top:112px;bottom:auto;right:44px")}<div class="hd">{e(head)}</div><div class="wm">TULSA<br><i>GAYS</i></div>'
            f'<div class="tg">{e(tagline)} <span style="white-space:nowrap;color:var(--ac)">{e(when)}</span></div><div class="box">{f"<div class=two>{boxes}</div>" if two else boxes}</div>'
            f'<div class="ft"><b>tulsagays.com</b><span>{e(foot)}</span></div>')
    return _draw(body, "night", 288, topk=1.12, css=css)


def cover_five(day: dt.date, head: str, when: str, cards: list, foot: str, small_top=False):
    """The week's specials, best first, three to five of them (the plan the owner approved 2026-12-30: "the Reel and the cover show five things at
    most (new, one night only, about to end), best first, each with reason, place, price"). cards: day, tag, title, time, venue, price, why.
    The best one gets the box, and its reason. small_top shrinks the name and the driller, so a long list keeps type a phone can show."""
    name, tall, line_at, box_at, room = (112, 268, 368, 436, 546) if small_top else (148, 356, 456, 532, 448)
    css = """.hd{position:absolute;left:62px;top:122px;font:700 25px/1.2 "Hanken Grotesk";letter-spacing:.15em;text-transform:uppercase;color:var(--ac)}.wm{position:absolute;left:58px;top:152px;font:400 NAMEpx/1 Anton}.wm i{font-style:normal;color:var(--ac)}
.tg{position:absolute;left:62px;top:LINEpx;width:660px;font:italic 600 43px/1.1 "Cormorant Garamond";white-space:nowrap}.tg span{color:var(--ac)}.box{top:BOXpx}.ft{bottom:26px;width:956px;display:flex;align-items:baseline;gap:24px}.ft b{font-size:44px}.ft span{font-size:25px;opacity:.9}
.f{display:grid;grid-template-columns:calc(112px*var(--k)) 1fr;column-gap:18px;align-items:start;padding:0 6px}.f .t{font:400 calc(44px*var(--k))/1.12 Anton;text-transform:uppercase}.f h3{font-size:calc(37px*var(--k));line-height:1.1}.f .v{font-size:calc(26px*var(--k));margin-top:2px;line-height:1.2}.f .v b{color:var(--ac)}
.ld{padding:calc(27px*var(--k)) 26px calc(16px*var(--k))}.ld h2{font-size:calc(50px*var(--k))}.ld .v{font-size:calc(29px*var(--k));margin-top:2px}.ld .w{font-size:calc(26px*var(--k));margin-top:4px}.ld u{font-size:25px}""".replace("NAME", str(name)).replace("LINE", str(line_at)).replace("BOX", str(box_at))
    where = lambda x: " \u00b7 ".join(v for v in (x["venue"], x.get("price") or "") if v)
    top = cards[0]
    lead = (f'<div class="ld"><u>{e(top["tag"])}</u><h2>{e(top["title"])}</h2><p class="v"><b>{e(f"{top['day']:%a} {top['time']}".strip())}</b>{e(where(top))}</p>'
            + (f'<p class="w">{e(top["why"])}</p>' if top.get("why") else "") + "</div>")
    rows = "".join(f'<div class="f"><span class="t">{x["day"]:%a}</span><div><h3>{e(x["title"])}</h3><p class="v"><b>{e(x["tag"])}</b> \u00b7 {e(" \u00b7 ".join(v for v in (x["time"], where(x)) if v))}</p></div></div>'
                   for x in cards[1:])
    body = (f'{_art(day, "night", tall, False, ";top:104px;bottom:auto;right:52px")}<div class="hd">{e(head)}</div><div class="wm">TULSA<br><i>GAYS</i></div>'
            f'<div class="tg">Not every week. <span>{e(when)}</span></div><div class="box">{lead}{rows}</div>'
            f'<div class="ft"><b>tulsagays.com</b><span>{e(foot)}</span></div>')
    return _draw(body, "night", room, gap=14, topk=1.3, css=css)


def closing(day: dt.date, line: str):
    css = """.wm{position:absolute;left:62px;top:140px;font:400 200px/1.05 Anton;text-transform:uppercase}.wm small{display:block;font:italic 600 62px/1.2 "Cormorant Garamond";text-transform:none}.wm i{font-style:normal;color:var(--ac)}
.p{position:absolute;left:62px;top:716px;width:430px;font:700 37px/1.3 "Hanken Grotesk";text-wrap:balance}.ft{bottom:54px}.ft b{font-size:62px}.ft span{font-size:31px}"""
    body = (f'{_art(day, "pink", 420)}<div class="wm"><small>Know about an event?</small>DM us<br><i data-fit="940">@tulsagays</i></div><div class="p">{e(line)}</div><div class="box"></div>'
            '<div class="ft"><b>tulsagays.com</b><span>The whole list, every week</span></div>')
    return _draw(body, "pink", 10, css=css)


def card(day: dt.date, label: str, headline: str, subhead: str, text: str, solemn=False):
    """The mid-week card: a headline and a few lines."""
    css = """.lb{position:absolute;left:62px;top:136px;background:var(--ac);color:var(--bg);font:400 34px/1 Anton;letter-spacing:.04em;text-transform:uppercase;padding:11px 18px 12px;border-radius:9px}.box{top:226px}.q{display:grid;gap:calc(20px*var(--k))}
.q h1{font:400 calc(88px*var(--k))/1.1 Anton;text-transform:uppercase;text-wrap:balance}.q h4{font:italic 600 calc(50px*var(--k))/1.12 "Cormorant Garamond"}.q p{font:600 calc(36px*var(--k))/1.36 "Hanken Grotesk";width:88%;text-wrap:pretty}"""
    pal = "night" if solemn else SC.ORDER[day.weekday()]
    body = (f'{_art(day, pal, 262, solemn)}<div class="lb">{e(label)}</div><div class="box"><div class="q"><h1>{e(headline)}</h1>{f"<h4>{e(subhead)}</h4>" if subhead else ""}<p>{e(text)}</p></div></div>'
            '<div class="ft"><b>tulsagays.com</b><span>Every queer night in Tulsa, in one place</span></div>')
    return _draw(body, pal, 640, css=css)
