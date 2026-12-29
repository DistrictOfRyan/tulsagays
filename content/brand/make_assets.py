"""Site icons, the share card and the profile and cover art, drawn from kit.py. python content/brand/make_assets.py"""
import datetime as dt
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
import kit  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DOCS, LOGO = ROOT / "docs", ROOT / "logo"
DUSK = ("radial-gradient(60% 50% at 20% 92%,rgba(255,148,102,.34),rgba(255,148,102,0) 70%),radial-gradient(70% 55% at 78% 95%,"
        "rgba(255,45,111,.26),rgba(255,45,111,0) 70%),linear-gradient(180deg,#0b0a0f 0%,#110e19 30%,#221324 62%,#36182a 84%,#160f19 100%)")
WM = '<span style="color:var(--cream)">TULSA</span>{gap}<span style="color:var(--pink)">GAYS</span>'


def page(w, h, body, css=""):
    return (f'<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="{kit.FONTS}"><style>:root{{{kit.VARS}}}*{{box-sizing:border-box;margin:0}}'
            f'body{{width:{w}px;height:{h}px;overflow:hidden;position:relative;background:{DUSK};color:var(--cream);font:500 20px var(--sans)}}'
            f'svg{{display:block}}.d{{color:var(--pink);width:auto}}.wm{{font:400 100px/1 var(--display);white-space:nowrap}}'
            f'.tag{{font:italic 500 40px/1.2 var(--serif)}}{css}</style>{body}')


def art():
    s, i = kit.statue("d", "#1a1019"), kit.icon("d").replace("'", '"')
    sky = f'<img src="{(DOCS / "images" / "tulsa-skyline.svg").as_uri()}" style="position:absolute;left:0;right:0;bottom:0;width:100%;opacity:.75">'
    yield "icon", 512, 512, page(512, 512, f'<div style="position:absolute;inset:0;display:grid;place-items:center">{i}</div>', "body{background:#0b0a0f}.d{height:430px}")
    # the share card stays right all year, so its flags carry Tulsa's shapes and not a date
    yield "og", 1200, 630, page(1200, 630, kit.flags(1200, 14, 120) + sky + f'<div style="position:absolute;right:46px;bottom:20px">{s}</div>'
        f'<div style="position:absolute;left:64px;top:186px"><div class="wm" style="font-size:168px">{WM.format(gap=" ")}</div>'
        '<div class="tag" style="font-size:44px;margin-top:26px">Your weekly guide to queer Tulsa</div>'
        '<div style="margin-top:28px;font:600 22px var(--sans);letter-spacing:.2em;color:var(--pink)">TULSAGAYS.COM</div></div>', ".d{height:470px}")
    yield "profile", 1080, 1080, page(1080, 1080, f'<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;gap:34px">{s}'
        f'<div class="wm" style="font-size:196px;line-height:1.06">{WM.format(gap="<br>")}</div></div>', ".d{height:470px}")
    # Facebook's phone app keeps only the middle 57% of a cover (x 353-1288) and puts the profile circle over x 593-1047 from y 264 down,
    # so the driller stands clear of both and there are no words to cut off: the profile picture and the page name already say it
    yield "cover", 1640, 624, page(1640, 624, kit.flags(1640, 18, 130) + sky.replace("opacity:.75", "opacity:.95")
        + f'<div style="position:absolute;left:1038px;bottom:66px">{s}</div>', ".d{height:312px}")


def main():
    LOGO.mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name, w, h, html in art():
            tmp = LOGO / f"_{name}.html"
            tmp.write_text(html, encoding="utf-8")
            g = b.new_page(viewport={"width": w, "height": h})
            g.goto(tmp.as_uri())
            g.evaluate("document.fonts.ready")
            g.wait_for_timeout(500)
            out = {"og": DOCS / "images" / "og-event.png", "profile": LOGO / "driller_profile.png", "cover": LOGO / "driller_cover.png"}.get(name, LOGO / "driller_icon.png")
            g.screenshot(path=str(out))
            g.close()
            tmp.unlink()
        b.close()
    im = Image.open(LOGO / "driller_icon.png").convert("RGB")
    for f, n in (("favicon-512.png", 512), ("favicon-192.png", 192), ("apple-touch-icon.png", 180)):
        im.resize((n, n), Image.LANCZOS).save(DOCS / f, optimize=True)
    im.save(DOCS / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])


if __name__ == "__main__":
    main()
