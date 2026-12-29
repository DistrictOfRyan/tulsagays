# Tulsa Gays — Design Standard

## TWO BRANDS — Keep them visually distinct

### BRAND 1: Tulsa Gays (@tulsagays)
The weekly LGBTQ+ event guide. Modern, clean, trendy.

### BRAND 2: HHHH (Homo Hotel Happy Hour)
The signature monthly event. Art Deco, classy, campy.

---

## TULSA GAYS Brand

### Style: bold type, flags and the Golden Driller (since 2026-12-28)

The owner picked this look on 2026-12-28 and approved it live. It replaced the Poiret One "Geometric Deco" look and the
flamingo. Everything is drawn from `content/brand/`, so change it there and nowhere else:

| File | What it holds |
|------|---------------|
| `kit.py` | colors, fonts, the Driller, the string of flags, the 1 to 5 score |
| `scenes.py` | stories and the weekly Reel |
| `slides.py` | the weekly slides (cover, days, closing, mid-week card) |
| `make_assets.py` | favicons, share image, profile picture, Facebook cover |
| `prove.py` | draws one of each for real and says whether the look is on it |

The site's own copy is the last block of `docs/home.css` and `docs/style.css`.

### Colors

| Color | Hex | Usage |
|-------|-----|-------|
| Night | `#0b0b0f` | main background |
| Surface | `#16161d` | cards and boxes |
| Cream | `#f6efe4` | main text; also a full background on some days |
| Pink | `#FF2D6F` | "GAYS", tags, times; also a full background on some days |

Cards take turns: night, pink, cream. No gold, no burnt orange and no rainbow bars (that is the HHHH brand).

### Type

| Element | Font |
|---------|------|
| Names, days, headings, times | Anton, capitals |
| Event names in lists, sentences | Hanken Grotesk |
| Dates and one-line asides | Cormorant Garamond italic |

### The Golden Driller

Always the full figure, one color, hand on his derrick, TULSA on his belt. Traced from a photo of the statue. He stands on the
skyline at the bottom right of a card; on the cover and the closing slide he is large. He never covers a word.
The score is 1 to 5 small Drillers with its name: Super gay, Very LGBTQIA+, LGBTQ-friendly, General interest, Mostly straight.

### The string of flags

It hangs across the top of everything and carries the season, read from `data/holiday_themes.json`:
the year around New Year's, hearts in early February and June, stars in July, ghosts, moons and bats in October, leaves in November,
trees and snowflakes in December, and derricks, stars and Route 66 shields the rest of the year.
**A memorial day (Trans Day of Remembrance, World AIDS Day) hangs no flags.**

### Rules

- The day's events run in start-time order; the box with the TOP PICK tab sits on the best one, wherever it falls.
- A time on a picture is the start of the show, the same as on the website.
- Text never drops below what reads on a phone: if a day does not fit, it shows fewer descriptions, not smaller type.
- If a drawing fails, the plain slide goes out and prints a `[look] WARNING`. Fix it before the next post.
- One exception: the Council Oak slide (`content/org_spotlight.py`) keeps that chorus's own flyer look.

### Tagline
"Tulsa's queer event guide."

---

## HHHH Brand (Homo Hotel Happy Hour)

### Style: Art Deco / Cocktail Lounge
Dark, sophisticated, geometric. Vintage cocktail lounge poster energy.

### Color Palette

| Color | Hex | Usage |
|-------|-----|-------|
| Background | `#0a0a0a` | All materials |
| Dark Gold | `#8B7234` | "HOMO HOTEL", deco lines, accents, diamond ornaments |
| Gold Light | `#A89050` | Secondary gold accents |
| Peacock | `#00838F` | "HAPPY HOUR", featured labels |
| Burnt Orange | `#BF5700` | "FIRST FRIDAY", top accent bar |
| Hunter Green | `#355E3B` | Bottom accent bar |
| Cream | `#F5E6C8` | Date/time, warm readable text |
| White | `#ffffff` | Event names |

### Typography

| Element | Font | Size | Color |
|---------|------|------|-------|
| "HOMO HOTEL" | Impact | 72pt | Dark Gold |
| "HAPPY HOUR" | Impact | 72pt / 56pt | Peacock / Cream |
| "FIRST FRIDAY" | Segoe UI Semibold | 16pt | Burnt Orange |
| Time / details | Segoe UI | 22pt | Cream |
| "THE QUEEREST HH IN T-TOWN" | Segoe UI Semibold | 18pt | Gold Light |

### Decorative Elements
- **Top bar**: 4px burnt orange line
- **Bottom bar**: 4px hunter green line
- **Deco double lines**: 1px gold double-rule (4px gap)
- **Diamond ornament**: Small gold diamond, centered section separator
- **Gold flamingo**: Used as accent/mascot element
- **4H grid**: Four colored H letters in boxes (burnt orange, gold, peacock, light gold)
- **Tulsa skyline silhouette**: Geometric buildings at bottom

### Logo Variants (in `slides/hhhh-unified.html`)
- **A: Full Banner** — deco frame, for covers/banners
- **B: Profile Pic** — circle with 4H grid, for IG/FB profile
- **C: Square Mark** — large 4H grid, for marketplace/print
- **D: Campy Fun** — flamingo + rainbow letters, for social posts

---

## Shared Rules

- **Anonymity**: the owner's name never appears anywhere
- **Tone**: Casual, warm, sassy, community-focused, authentically human
- **No**: em dashes, corporate speak, AI-tell words
- **HHHH always #1**: When both brands mention events, HHHH is always the top featured event on first-Friday weeks
- **Cross-promote**: Tulsa Gays mentions HHHH as a featured event. HHHH posts say "via @tulsagays" or "Follow @tulsagays for more events"

## Posting Schedule

- **Tulsa Gays weekly carousel**: Generated Sunday evening, posted Monday morning
- **HHHH monthly**: First announcement 3 weeks before, reminders at 1 week, 2 days, and morning-of
