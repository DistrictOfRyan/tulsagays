"""Stories, the weekly Reel and the weekly slides, drawn as web pages in the site's look (kit.py) and photographed.

    story(...)   one 1080x1920 story: a title, rows and boxes, room at the foot for the link sticker
    reel(...)    the weekly Reel, cut to the beat
    slide(...)   one 1080x1080 carousel slide

Nothing is ever cut off: the biggest type that fits is used, then the site's line about each event is dropped, then the
last row. A picture is refused when the fonts did not load, so an ugly fallback can never be posted.
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import functools
import html as H
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit  # noqa: E402

LOOK = "2026-12-28"  # part of a held story's fingerprint: change it and every story already with Meta is swapped for the new look
ROOT = Path(__file__).resolve().parents[2]
PAL = {"night": ("#0b0a0f", "#f6efe4", "#FF2D6F", "#ff7a59"), "pink": ("#FF2D6F", "#fff7ec", "#0b0a0f", "#ffc36b"), "cream": ("#f6efe4", "#0b0a0f", "#e0195a", "#FF2D6F")}
ORDER = ["night", "pink", "cream", "night", "pink", "cream", "night"]
e = lambda s: H.escape(str(s or ""), quote=False)


@functools.lru_cache(None)
def city() -> str:
    s = (ROOT / "docs" / "images" / "tulsa-skyline.svg").read_text(encoding="utf-8")
    return re.sub(r"<defs>.*?</defs>|<style>.*?</style>|<rect[^>]*/>", "", s, flags=re.S)


def flags(day, w, h, n, pal="night", solemn=False):
    if solemn:
        return ""
    y, t = kit.season_flags(day)
    f = kit.flags(w, n, h, year=y, theme=t, ground="var(--bg)", cls="fg")
    return f.replace(kit.PINK, "var(--f1)").replace(kit.CREAM, "var(--f2)")


def vars_of(pal):
    bg, fg, ac, sun = PAL[pal]
    dusk = ("radial-gradient(70% 34% at 14% 100%,rgba(255,148,102,.42),rgba(255,148,102,0) 72%),radial-gradient(86% 40% at 88% 100%,rgba(255,45,111,.36),rgba(255,45,111,0) 74%),linear-gradient(180deg,#0b0a0f 0%,#0e0b14 46%,#1f1222 74%,#2b1526 100%)"
            if pal == "night" else f"linear-gradient(to top,color-mix(in srgb,{sun} 40%,transparent),transparent 46%)")
    return f"--dusk:{dusk};--bg:{bg};--fg:{fg};--ac:{ac};--sun:{sun};--f1:{ac if pal != 'cream' else '#FF2D6F'};--f2:{fg if pal != 'cream' else '#0b0a0f'}"


BASE = f"""*{{margin:0;box-sizing:border-box}}body{{overflow:hidden;background:#0b0a0f;font-family:"Hanken Grotesk";-webkit-font-smoothing:antialiased}}
.s{{position:absolute;inset:0;background:var(--bg);color:var(--fg);overflow:hidden}}
.fg{{position:absolute;top:0;left:0;width:100%;height:auto;display:block}}
.sky{{position:absolute;left:-60px;right:-60px;bottom:0}}.sky svg{{width:100%;height:auto;display:block}}.sky .occlude path{{fill:var(--bg)}}.sky .ink path{{stroke:var(--fg);stroke-opacity:.5}}
.sun{{position:absolute;border-radius:50%;background:var(--sun)}}.dusk{{position:absolute;inset:0;background:var(--dusk)}}
.st{{position:absolute;color:var(--ac);width:auto;display:block}}
.an{{font-family:Anton;font-weight:400;text-transform:uppercase;line-height:1.08}}.it{{font:italic 600 60px/1.1 "Cormorant Garamond"}}
.sh{{display:inline-flex;align-items:center;gap:.6em;font-size:calc(26px*var(--k));color:var(--fg)}}.sh>span{{display:inline-flex;gap:.12em}}.sh i{{display:inline-flex;color:color-mix(in srgb,var(--fg) 24%,transparent)}}.sh i.on{{color:var(--ac)}}
.sh svg{{height:1.55em;width:auto;display:block}}.sh b{{font-weight:700;letter-spacing:.1em;text-transform:uppercase;font-size:.86em}}"""
HEAD = f'<!doctype html><meta charset="utf-8"><link href="{kit.FONTS.replace("wght@400;500;600;700&", "wght@500;600;700;800&")}" rel="stylesheet">'
READY = ("Promise.all(['400 40px Anton','800 40px \"Hanken Grotesk\"','700 40px \"Hanken Grotesk\"','600 40px \"Hanken Grotesk\"','italic 600 40px \"Cormorant Garamond\"'].map(f=>document.fonts.load(f)))"
         ".then(()=>document.fonts.ready).then(()=>['400 40px Anton','800 40px \"Hanken Grotesk\"','italic 600 40px \"Cormorant Garamond\"'].every(f=>[...document.fonts].some(x=>f.includes(x.family.replace(/\"/g,''))&&x.status=='loaded')))")


# ---------------------------------------------------------------- one still picture
def shoot(page_html: str, size, out: Path, fit="window.fit()", quality=94):
    """Draws the page and returns what its fit() said."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            g = b.new_page(viewport={"width": size[0], "height": size[1]})
            g.set_content(page_html, wait_until="load")
            if not g.evaluate(READY):
                raise RuntimeError("the fonts did not load, so nothing was drawn")
            said = g.evaluate(fit) if fit else None
            g.screenshot(path=str(out), **({"type": "jpeg", "quality": quality} if str(out).lower().endswith((".jpg", ".jpeg")) else {}))
        finally:
            b.close()
    return said


STORY_CSS = BASE + """
body{width:1080px;height:1920px}.top{position:absolute;left:70px;right:70px;top:182px}.top .an{font-size:142px;color:var(--ac);line-height:1.1;white-space:nowrap;width:max-content;transform-origin:0 50%}
.top .it{margin-top:2px;font-size:58px}.box{position:absolute;left:70px;right:70px;top:438px;height:var(--lim);display:flex;flex-direction:column;justify-content:space-between}
.r{display:grid;grid-template-columns:calc(178px*var(--k)) 1fr;column-gap:22px;align-items:start}.r+.r{border-top:2px solid color-mix(in srgb,var(--fg) 20%,transparent);padding-top:calc(16px*var(--k))}
.t{font:400 calc(52px*var(--k))/1.05 Anton;color:var(--ac);white-space:nowrap}h3{font:800 calc(46px*var(--k))/1.08 "Hanken Grotesk";letter-spacing:-.012em;text-wrap:balance}
.v{margin-top:6px;font:700 calc(33px*var(--k))/1.18 "Hanken Grotesk";opacity:.86}.w{margin-top:8px;font:500 calc(30px*var(--k))/1.26 "Hanken Grotesk";opacity:.9;text-wrap:pretty}
.nm{margin-top:8px;font:800 calc(34px*var(--k))/1.14 "Hanken Grotesk";color:var(--ac)}.ld .nm{font-size:calc(42px*var(--k));color:var(--fg);margin-top:12px}.nm+.v{margin-top:4px}
.hd{font:400 calc(40px*var(--k))/1.1 Anton;text-transform:uppercase;color:var(--ac);padding-top:6px}
.ld{position:relative;border:4px solid var(--ac);border-radius:26px;padding:calc(34px*var(--k)) 36px calc(28px*var(--k));background:linear-gradient(120deg,color-mix(in srgb,var(--ac) 17%,var(--bg)),color-mix(in srgb,var(--fg) 5%,var(--bg)))}
.ld:first-child:has(u){margin-top:16px}.ld u{position:absolute;top:0;left:30px;transform:translateY(-52%);text-decoration:none;background:var(--ac);color:var(--bg);font:400 30px/1 Anton;letter-spacing:.03em;text-transform:uppercase;padding:9px 16px 10px;border-radius:8px}
.ld h2{font:400 calc(var(--h,66px)*var(--k))/1.1 Anton;text-transform:uppercase;text-wrap:balance}.ld .v{font-size:calc(39px*var(--k));opacity:1;color:var(--ac)}.ld .v b{font:400 1.18em/1 Anton;margin-right:.35em}
.ld .w{font-size:calc(33px*var(--k))}.ld .sh{margin-top:calc(18px*var(--k))}.nw .w{display:none}.nw .ld .w{display:none}
.ft{position:absolute;left:70px;top:1506px;font:700 32px/1.2 "Hanken Grotesk";opacity:.9}.url{position:absolute;left:70px;top:1560px;font:400 74px/1 Anton;color:var(--ac)}
"""
STORY_JS = """window.fit=()=>{const x=document.querySelector('.box'),r=document.querySelector('.s'),t=document.querySelector('.top .an');t.style.fontSize=Math.min(142,142*940/t.scrollWidth)+'px';
const used=()=>{x.style.height='auto';const h=x.getBoundingClientRect().height+GAP*(x.children.length-1);x.style.height='';return h},wide=()=>[...x.querySelectorAll('*')].some(q=>q.getBoundingClientRect().right>1012);
const tries=[];const top=x.children.length<3?1.6:1.4;for(let k=top;k>=(r.querySelector(".nm")?.78:.86);k-=.03)tries.push([k,0]);for(let k=1.25;k>=.6;k-=.03)tries.push([k,1]);
for(const [k,nw] of tries){r.style.setProperty('--k',k);x.classList.toggle('nw',!!nw);if(used()<=LIMIT&&!wide()){const free=LIMIT-used()+GAP*(x.children.length-1),n=x.children.length;
 if(n<2||free/(n-1)>64){x.style.justifyContent='flex-start';x.style.gap=(n<2?0:64)+'px'}
 const end=x.lastElementChild.getBoundingClientRect().bottom,ft=document.querySelector('.ft'),st=document.querySelector('.st');const f=FOOT||Math.min(1506,end+30);ft.style.top=f+'px';
 st.style.height=Math.max(372,Math.min(TALL,1920-22-(end+100)))+'px';return {k,blurbs:!nw,rows:n}}}return null}"""


def _name(x):
    """An edited day's headline is the reason to go, so the event's own name gets its own line under it (2026-12-31)."""
    return f'<p class="nm">{e(x["name"])}</p>' if x.get("name") else ""


def _row(x):
    hours = e(x["time"]).replace(" + ", " +<br>")  # two shows: the second hour under the first, or it runs into the title
    return (f'<div class="r"><span class="t">{hours}</span><div><h3>{e(x["title"])}</h3>' + _name(x) + f'<p class="v">{e(x["venue"])}</p>'
            + (f'<p class="w">{e(x["why"])}</p>' if x.get("why") else "") + "</div></div>")


def _lead(x, tag="", size=66):
    return (f'<div class="ld" style="--h:{size}px">' + (f"<u>{e(tag)}</u>" if tag else "") + f'<h2>{e(x["title"])}</h2>' + _name(x) + f'<p class="v"><b>{e(x["time"])}</b>{e(x["venue"])}</p>'
            + (f'<p class="w">{e(x["why"])}</p>' if x.get("why") else "") + (kit.score(x["score"]) if (x.get("score") or 0) >= 3 else "") + "</div>")


def story(day: dt.date, title: str, when: str, blocks: list, foot: str, out: Path, link: bool, solemn=False, tagged=False) -> dict:
    """blocks: ("row", x) | ("lead", x, tag, size) | ("head", words), x = title, venue, time, why, score.
    tagged: venue tags will sit at 74% of the height and the link at 84% (bs_story.py), so the words end above the tags."""
    blocks = list(blocks)
    while True:
        inner = "".join(_row(b[1]) if b[0] == "row" else _lead(*b[1:]) if b[0] == "lead" else f'<div class="hd">{e(b[1])}</div>' for b in blocks)
        gap = 11 if len(blocks) > 7 else 22 if len(blocks) > 5 else 30
        page = (f'{HEAD}<style>{STORY_CSS}</style><section class="s" style="{vars_of("night")};--k:1;--lim:{936 if tagged else 1046}px"><div class="dusk"></div><div class="sky">{city()}</div>'
                f'{kit.statue("st", "var(--bg)").replace("<svg ", "<svg style=\"right:30px;bottom:22px;height:372px\" ", 1)}{flags(day, 1080, 150, 12, solemn=solemn)}'
                f'<div class="top"><div class="an">{e(title)}</div><div class="it">{e(when)}</div></div><div class="box">{inner}</div>'
                f'<div class="ft">{e(foot)}</div>{"" if link else "<div class=url>TULSAGAYS.COM</div>"}</section><script>{STORY_JS.replace("GAP", str(gap)).replace("LIMIT", "936" if tagged else "1046").replace("FOOT", "1488" if tagged else "0").replace("TALL", "600" if tagged else "1010")}</script>')
        said = shoot(page, (1080, 1920), out)
        if said:
            return {**said, "font": "Anton", "driller": True, "dropped": 0}
        last = max((i for i, b in enumerate(blocks) if b[0] == "row"), default=None)
        if last is None or sum(b[0] == "row" for b in blocks) <= 2:
            raise RuntimeError("the frame does not fit the story")
        blocks.pop(last)


# ---------------------------------------------------------------- the Reel
REEL_CSS = BASE + """
body{width:1080px;height:1920px}.s{visibility:hidden}.sky{bottom:-4px}.sun{width:430px;height:430px;left:120px;bottom:-40px}
b.b{font:400 200px/1.04 Anton;display:block;white-space:nowrap;transform-origin:0 60%;width:max-content;text-transform:uppercase}
.hook{position:absolute;left:80px;top:226px}.p{color:var(--ac)}.hs{padding-top:18px;width:900px}.hs em{display:block;font:italic 600 88px/1.04 "Cormorant Garamond";text-wrap:balance}.hs span{display:block;margin-top:16px;font:700 44px/1.2 "Hanken Grotesk"}
.day{position:absolute;left:80px;top:214px;height:236px;display:flex;align-items:flex-end}.dt{position:absolute;left:84px;top:462px;font:italic 600 58px/1 "Cormorant Garamond"}
.box{position:absolute;left:80px;top:550px;width:920px}h2,h3{font-family:"Hanken Grotesk";font-weight:800;letter-spacing:-.015em;text-wrap:balance}h2{font-size:74px;line-height:1.03}h3{font-size:46px;line-height:1.08}
.lead u{display:inline-block;text-decoration:none;font:400 31px/1 Anton;letter-spacing:.03em;text-transform:uppercase;background:var(--ac);color:var(--bg);padding:10px 16px 11px;border-radius:8px;margin-bottom:14px}
.m{display:flex;align-items:center;gap:22px;margin-top:14px;font:700 42px/1.1 "Hanken Grotesk"}.m strong{font:400 74px/1.04 Anton;color:var(--ac);white-space:nowrap}
.why{margin-top:12px;font:600 38px/1.22 "Hanken Grotesk";opacity:.94}.lead .sh{margin-top:16px;--k:1.15}
ul{list-style:none;padding:0;margin-top:22px;border-top:4px solid var(--ac)}li{display:flex;gap:24px;align-items:center;padding:16px 0;border-bottom:2px solid color-mix(in srgb,var(--fg) 26%,transparent)}li:last-child{border:0}
li strong{font:400 50px/1.04 Anton;color:var(--ac);white-space:nowrap;width:176px;flex:none}li span{display:block;margin-top:5px;font:700 35px/1.15 "Hanken Grotesk";opacity:.88}
.pips{position:absolute;left:84px;top:190px;display:flex;gap:12px}.pips i{width:54px;height:9px;border-radius:9px;background:var(--fg);opacity:.25}.pips i.on{background:var(--ac);opacity:1}
.st{right:36px;bottom:24px;height:400px;transform-origin:58% 100%}.big .st{height:790px;right:26px;bottom:26px}.big .sky{bottom:-4px}
"""
REEL_JS = """const B=BEAT,T=TIMES,END=SECS,S=[...document.querySelectorAll('.s')],Z=S.length-1,cl=(x,a,b)=>Math.min(b,Math.max(a,x)),ez=x=>1-Math.pow(1-cl(x,0,1),4),back=x=>{x=cl(x,0,1);const c=1.9;return 1+(c+1)*Math.pow(x-1,3)+c*Math.pow(x-1,2)};
window.fit=()=>{document.querySelectorAll('[data-fit]').forEach(b=>{b.style.fontSize=Math.min(200*+b.dataset.fit/b.getBoundingClientRect().width,+b.dataset.max)+'px'});
 document.querySelectorAll('.box').forEach(x=>{const h=x.querySelector('h2'),y=x.querySelector('.why'),v=x.closest('.s');v.style.visibility='visible';const over=()=>x.getBoundingClientRect().bottom>1476;let f=74;while(f>54&&(h.scrollHeight>f*2.2||over()))h.style.fontSize=(f-=2)+'px';
  let g=46;while(g>39&&over()){g-=1;x.querySelectorAll('h3').forEach(q=>q.style.fontSize=g+'px')}if(over()&&y)y.remove();v.style.visibility=''});
 const bad=[];S.forEach(s=>{s.style.visibility='visible';s.querySelectorAll('b.b,h2,h3,li,li span,li strong,.m,.why,.dt,.hs em,.hs span').forEach(x=>{const r=x.getBoundingClientRect();if(r.right>1004||(r.bottom>1480))bad.push(s.dataset.s+': '+x.textContent.slice(0,40)+' '+Math.round(r.right)+'x'+Math.round(r.bottom))});s.style.visibility=''});return bad};
window.seek=t=>{let n=0;while(n<Z&&t>=T[n+1]-1e-6)n++;const lead=.1,beat=(t/B)%1,pun=Math.exp(-beat*5),step=Math.floor(t/B+1e-6);
 S.forEach((s,i)=>{const st=T[i],nx=i<Z?T[i+1]:END,on=t>=st-lead&&(i===n||i===n+1||i===n-1&&t<nx+.12);s.style.visibility=on?'visible':'hidden';if(!on)return;const u=(t-st)/B;
  const w=i?ez((t-st+lead)/.24):1;s.style.clipPath=i%2?`inset(${(1-w)*100}% 0 0 0)`:`inset(0 0 0 ${(1-w)*100}%)`;s.style.zIndex=i;const k=cl((t-st)/(nx-st),0,1);
  s.querySelector('.sun').style.transform=`translateY(${-150+k*200}px) scale(${1+.03*pun})`;s.querySelector('.sky').style.transform=`translateX(${24-k*48}px)`;
  s.querySelector('.st').style.transform=`rotate(${(step%2?1:-1)*(1.7-1.7*Math.exp(-beat*9))*(1-.35*beat)}deg) scale(${1+.02*pun},${1-.03*pun})`;  // he bounces on every beat, hips first
  s.querySelectorAll('.fg g').forEach((f,j)=>{f.style.transformBox='fill-box';f.style.transformOrigin='50% 0';f.style.transform=`rotate(${Math.sin(t*3.1+j*.8)*3.2}deg) scaleY(${1+.05*pun})`});
  s.querySelectorAll('[data-in]').forEach(x=>{const v=(u-x.dataset.in)*B;if(i===0){x.style.transform=`scale(${1+(v>=0?.05*Math.exp(-v*7):0)})`;return}  // the first frame is the cover, so the whole title is there from the start
   if(v<-.001){x.style.opacity=0;return}x.style.opacity=cl(v/.07+.2,0,1);if(x.tagName==='B')x.style.transform=`scale(${1.42-.42*back(v/.26)})`;else x.style.transform=`translateY(${(1-ez(v/.34))*70}px)`})})};"""


def reel_page(days, when, total, times, secs, beat) -> str:
    """days: lists of x = day, title, venue, time, why, star, score; the first of each list is the day's lead."""
    first, n = days[0][0]["day"], sum(len(r) for r in days)

    def scene(i, pal, inner, day, kind=""):
        return (f'<section class="s {kind}" data-s="{i}" style="{vars_of(pal)};--k:1"><div class="dusk"></div><div class="sun"></div><div class="sky">{city()}</div>{kit.statue("st", "var(--bg)")}'
                f'{flags(day, 1080, 150, 12, pal)}{inner}</section>')

    out = [scene(0, "night", '<div class="hook"><b class="b" data-in="0" data-fit="760" data-max="380">Gay</b><b class="b p" data-in="1" data-fit="900" data-max="380">Tulsa</b>'
                 f'<div class="hs"><em data-in="2">{len(days)} days,<br>{n} things to do</em><span data-in="3" style="width:420px">{e(when).replace(" to ", " to<br>")}</span></div></div>', first, "big")]
    for i, rows in enumerate(days):
        r, k = rows[0], rows[0]["day"].weekday()
        pips = '<div class="pips">' + "".join(f'<i class="{"on" if j <= k else ""}"></i>' for j in range(7)) + "</div>"
        more = "".join(f'<li data-in="{2 + j * .75}"><strong>{e(x["time"])}</strong><div><h3>{e(x["title"])}</h3><span>{e(x["venue"])}</span></div></li>' for j, x in enumerate(rows[1:]))
        out.append(scene(i + 1, ORDER[k], f'{pips}<div class="day"><b class="b" data-in="0" data-fit="920" data-max="214">{r["day"]:%A}</b></div><div class="dt" data-in=".25">{r["day"]:%B} {r["day"].day}</div>'
                         f'<div class="box"><div class="lead" data-in=".5">{"<u>Event of the week</u>" if r.get("star") else ""}<h2>{e(r["title"])}</h2><p class="m"><strong>{e(r["time"])}</strong>{e(r["venue"])}</p>'
                         + (f'<p class="why">{e(r["why"])}</p>' if r.get("why") else "") + (kit.score(r["score"]) if r["score"] >= 4 else "") + f"</div><ul>{more}</ul></div>", r["day"]))
    out.append(scene(len(days) + 1, "night", f'<div class="hook"><b class="b p" data-in="0" data-fit="560" data-max="400">{total}</b><b class="b" data-in="1" data-fit="900" data-max="190">events this week</b><b class="b p" data-in="2" data-fit="900" data-max="190">tulsagays.com</b>'
                     '<div class="hs"><em data-in="3" style="font-size:62px;width:470px">Nothing to do in Tulsa? Sounds like a straight person problem.</em></div></div>', days[-1][0]["day"], "big"))
    js = REEL_JS.replace("BEAT", str(beat), 1).replace("TIMES", json.dumps(times), 1).replace("SECS", str(secs), 1)
    return f'{HEAD}<style>{REEL_CSS}</style>{"".join(out)}<script>{js}</script>'


FIVE_CSS = """
.kick{display:inline-block;font:800 44px/1 "Hanken Grotesk";background:var(--fg);color:var(--bg);padding:14px 22px;border-radius:8px;margin-bottom:26px}
.tag{position:absolute;left:80px;top:270px;height:236px;display:flex;align-items:flex-end}.pips{align-items:center;top:196px}.pips span{font:800 38px/1 "Hanken Grotesk";margin-right:12px}.pips i{width:76px;height:10px}
.five{position:absolute;left:80px;top:532px;width:920px}.five .on{font:italic 600 60px/1.1 "Cormorant Garamond"}.five h2{font-size:140px;line-height:1;letter-spacing:-.02em;margin-top:26px;overflow-wrap:break-word}
.five .when{font:400 116px/1.04 Anton;color:var(--ac);margin-top:32px;text-transform:uppercase;white-space:nowrap;width:max-content}.five .at{font:800 54px/1.14 "Hanken Grotesk";margin-top:14px}
.five .why{margin-top:26px;padding-top:26px;border-top:4px solid var(--ac);font:600 60px/1.16 "Hanken Grotesk";text-wrap:balance;opacity:1}.f .st{height:300px}
"""
FIVE_FIT = """window.fit=()=>{document.querySelectorAll('[data-fit]').forEach(b=>{b.style.fontSize=Math.min(200*+b.dataset.fit/b.getBoundingClientRect().width,+b.dataset.max)+'px'});
 document.querySelectorAll('.five').forEach(x=>{const h=x.querySelector('h2'),y=x.querySelector('.why'),w=x.querySelector('.when'),a=x.querySelector('.at'),v=x.closest('.s');v.style.visibility='visible';const over=()=>x.getBoundingClientRect().bottom>1452;
  let q=116;while(q>76&&w.scrollWidth>920)w.style.fontSize=(q-=2)+'px';let r=54;while(r>44&&a.scrollHeight>r*1.3)a.style.fontSize=(r-=1)+'px';
  let f=140,g=60;while(f>64&&(h.scrollHeight>f*3.1||h.scrollWidth>921||over()))h.style.fontSize=(f-=2)+'px';while(y&&g>42&&over())y.style.fontSize=(g-=2)+'px';v.style.visibility=''});
 const bad=[];S.forEach(s=>{s.style.visibility='visible';s.querySelectorAll('b.b,h2,.when,.at,.why,.on,.kick,.hs em,.hs span').forEach(x=>{const r=x.getBoundingClientRect();if(r.right>1006||r.bottom>1480)bad.push(s.dataset.s+': '+x.textContent.slice(0,40)+' '+Math.round(r.right)+'x'+Math.round(r.bottom))});s.style.visibility=''});return bad};
window.seek="""


def five_page(rows, hook, when, total, times, secs, beat) -> str:
    """The week's specials, best first (2026-12-30, "Five specials, best first"): why it is worth this week, then what, when, where and the price.
    rows: x = tag, title, day, time, venue, price, why. hook: up to three words or short lines that name the best one; it is also the cover."""
    n = len(rows)

    def scene(i, pal, inner, day, kind=""):
        return (f'<section class="s {kind}" data-s="{i}" style="{vars_of(pal)};--k:1"><div class="dusk"></div><div class="sun"></div><div class="sky">{city()}</div>{kit.statue("st", "var(--bg)")}'
                f'{flags(day, 1080, 150, 12, pal)}{inner}</section>')

    big = "".join(f'<b class="b {"p" if i == 0 else ""}" data-in="{i}" data-fit="920" data-max="236">{e(x)}</b>' for i, x in enumerate(hook))
    out = [scene(0, "night", f'<div class="hook"><span class="kick" data-in="0">Not every week</span>{big}<div class="hs"><em data-in="2.4" style="width:560px">and {n - 1} more this week</em>'
                 f'<span data-in="2.8" style="width:520px">Gay Tulsa,<br>{e(when)}</span></div></div>', rows[0]["day"], "big")]
    for i, r in enumerate(rows):
        pips = f'<div class="pips"><span>{i + 1} of {n}</span>' + "".join(f'<i class="{"on" if j <= i else ""}"></i>' for j in range(n)) + "</div>"
        out.append(scene(i + 1, ["pink", "night", "cream", "night", "pink"][i % 5], f'{pips}<div class="tag"><b class="b" data-in="0" data-fit="920" data-max="226">{e(r["tag"])}</b></div>'
                         f'<div class="five"><p class="on" data-in=".25">{r["day"]:%A, %B} {r["day"].day}</p><h2 data-in=".5">{e(r["title"])}</h2><p class="when" data-in="1">{r["day"]:%A} {e(r["time"])}</p>'
                         f'<p class="at" data-in="1.25">{" \u00b7 ".join(e(v) for v in (r["venue"], r["price"]) if v)}</p>{f'<p class="why" data-in="2">{e(r["why"])}</p>' if r["why"] else ""}</div>', r["day"], "f"))
    out.append(scene(n + 1, "night", f'<div class="hook"><b class="b p" data-in="0" data-fit="{560 if total else 900}" data-max="{400 if total else 230}">{total or "The whole"}</b><b class="b" data-in="1" data-fit="900" data-max="{190 if total else 230}">{"events this week" if total else "week is at"}</b><b class="b p" data-in="2" data-fit="900" data-max="190">tulsagays.com</b>'
                     '<div class="hs"><em data-in="3" style="font-size:72px;width:470px">Send it to the friend you\'d take</em></div></div>', rows[-1]["day"], "big"))
    js = REEL_JS[:REEL_JS.index("window.fit=")] + FIVE_FIT + REEL_JS[REEL_JS.index("window.seek=") + len("window.seek="):]
    js = js.replace("BEAT", str(beat), 1).replace("TIMES", json.dumps(times), 1).replace("SECS", str(secs), 1)
    return f'{HEAD}<style>{REEL_CSS}{FIVE_CSS}</style>{"".join(out)}<script>{js}</script>'


def _frames(a):
    src, i0, i1, folder, fps = a
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        g = b.new_page(viewport={"width": 1080, "height": 1920})
        g.goto(Path(src).as_uri())
        if not g.evaluate(READY):
            raise RuntimeError("the fonts did not load, so nothing was drawn")
        bad = g.evaluate("window.fit()")
        for f in range(i0, i1):
            g.evaluate(f"window.seek({f / fps})")
            g.screenshot(path=f"{folder}/f{f:05d}.jpg", type="jpeg", quality=95)
        b.close()
    return bad


def reel_frames(page_html: str, folder: Path, n: int, fps: int, parts=6, only=None) -> None:
    src = Path(folder) / "reel.html"
    src.write_text(page_html, encoding="utf-8")
    jobs = [(str(src), f, f + 1, str(folder), fps) for f in only] if only else [(str(src), n * i // parts, n * (i + 1) // parts, str(folder), fps) for i in range(parts)]
    with cf.ProcessPoolExecutor(parts) as ex:
        bad = sorted({x for r in ex.map(_frames, jobs) for x in r})
    if bad:
        raise RuntimeError(f"text runs out of its box: {bad}")
