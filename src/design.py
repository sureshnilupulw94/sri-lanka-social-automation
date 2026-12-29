"""Design-resource carousels for developers: colour palettes, gradients and icon packs.

Three posts a day (in slots that used to be single tool cards), one of each type, rotating times:
- palette: a popular Color Hunt palette (fallback: the YourPalettes open dataset) shown as stripes,
  contrast-checked text pairings, a mock UI, gradients made from it, and copy-ready CSS / Tailwind.
- gradients: four uiGradients (MIT) shown big with their CSS.
- icons: an open-licence icon pack from Iconify, drawn from its real SVGs, with how to install it.
The slides use the same frame, pill, fonts and @suresh4rl bar as every other card, in a neutral
theme so the colours being showcased are the star.
"""

import io
import json
import os
import random
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw

from .brand import contrast, rgb, theme
from .card import DISPLAY, LEFT, RIGHT, _bar, _frame, _pill, _source, fit, follow_slide, font, wrap

PLATFORM = "design"
DESIGN_BAR = "@suresh4rl · FREE DESIGN RESOURCES FOR DEVS"
TYPES = ("palette", "gradients", "icons")
ROTATION = ("gradients", "icons")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; suresh4rl-design-bot/1.0)"}
OPEN_LICENCES = {"MIT", "Apache-2.0", "ISC", "CC-BY-4.0", "CC-BY-3.0", "CC-BY-SA-4.0", "OFL-1.1", "CC0-1.0",
                 "BSD-3-Clause", "BSD-2-Clause", "Unlicense"}
MONO_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]


def mono(size: int):
    from PIL import ImageFont

    for path in MONO_FONTS:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return font("Inter-Medium.otf", size)


def hexs(c) -> str:
    return "#%02X%02X%02X" % tuple(c)


def ink_on(c):
    """Black or white text, whichever reads better on colour c."""
    black, white = (17, 17, 17), (255, 255, 255)
    return black if contrast(black, c) >= contrast(white, c) else white


# ---------------------------------------------------------------- sources

def colorhunt_palettes() -> list[dict]:
    out = []
    for step in range(3):
        response = requests.post(
            "https://colorhunt.co/php/feed.php",
            data={"step": step, "sort": "popular", "tags": "", "timeframe": 30},
            headers=HEADERS, timeout=20,
        )
        response.raise_for_status()
        for item in response.json():
            code = item.get("code", "")
            if len(code) == 24:
                colours = ["#" + code[i : i + 6].upper() for i in range(0, 24, 6)]
                out.append({"id": f"palette:{code}", "colours": colours, "likes": int(item.get("likes") or 0),
                            "url": f"https://colorhunt.co/palette/{code}", "source": "Color Hunt", "name": ""})
    return out


def yourpalettes() -> list[dict]:
    data = requests.get(
        "https://raw.githubusercontent.com/NSTechBytes/yourpalettes-website/main/api/colorpalettes.json",
        headers=HEADERS, timeout=30,
    ).json()
    out = []
    for item in data:
        colours = [c.upper() for c in item.get("colors", []) if re.fullmatch(r"#[0-9A-Fa-f]{6}", c)]
        if 4 <= len(colours) <= 6:
            code = "".join(c[1:] for c in colours).lower()
            out.append({"id": f"palette:{code}", "colours": colours, "likes": 0, "name": item.get("name", ""),
                        "url": "https://github.com/NSTechBytes/yourpalettes-website", "source": "YourPalettes"})
    return out


def ui_gradients() -> list[dict]:
    data = requests.get("https://raw.githubusercontent.com/ghosh/uiGradients/master/gradients.json",
                        headers=HEADERS, timeout=30).json()
    return [{"id": f"gradient:{g['name'].lower()}", "name": g["name"], "colours": [c.upper() for c in g["colors"]]}
            for g in data if 2 <= len(g.get("colors", [])) <= 4]


def iconify_packs() -> list[dict]:
    data = requests.get("https://api.iconify.design/collections", headers=HEADERS, timeout=30).json()
    packs = []
    for prefix, info in data.items():
        licence = (info.get("license") or {}).get("spdx", "")
        category = info.get("category") or ""
        if info.get("hidden") or info.get("palette") or licence not in OPEN_LICENCES:
            continue
        if not category.startswith("UI") or info.get("total", 0) < 150:
            continue
        packs.append({
            "id": f"icons:{prefix}", "prefix": prefix, "name": info.get("name", prefix), "total": info.get("total", 0),
            "licence": (info.get("license") or {}).get("title", licence), "author": (info.get("author") or {}).get("name", ""),
            "url": f"https://icon-sets.iconify.design/{prefix}/", "source": "Iconify",
        })
    return packs


def icon_svgs(prefix: str, count: int = 24) -> list[tuple[str, str]]:
    """(name, svg) for a varied sample of icons from a pack."""
    listing = requests.get("https://api.iconify.design/collection", params={"prefix": prefix},
                           headers=HEADERS, timeout=30).json()
    groups = list((listing.get("categories") or {}).values()) or [listing.get("uncategorized") or []]
    # Spread the sample across the whole pack and keep one icon per stem ("sparkles", "display"),
    # so the slides don't fill up with variants of the same icon.
    pool = [n for g in groups for n in g[:: max(1, len(g) // max(1, count // len(groups) + 1))]]
    pool += [n for g in groups for n in g]
    names, stems = [], set()
    for n in pool:
        stem = re.split(r"[-_]", n)[0]
        if stem in stems or re.search(r"\d$", n) or n in names:
            continue
        names.append(n)
        stems.add(stem)
        if len(names) >= count:
            break
    data = requests.get(f"https://api.iconify.design/{prefix}.json", params={"icons": ",".join(names)},
                        headers=HEADERS, timeout=30).json()
    out = []
    for name in names:
        icon = data.get("icons", {}).get(name)
        if not icon:
            continue
        w, h = icon.get("width", data.get("width", 16)), icon.get("height", data.get("height", 16))
        left, top = icon.get("left", data.get("left", 0)), icon.get("top", data.get("top", 0))
        out.append((name, f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{left} {top} {w} {h}">{icon["body"]}</svg>'))
    return out


# ---------------------------------------------------------------- drawing helpers

def neutral(mode: str = "dark") -> dict:
    return theme("neutral", mode)


def gradient_image(w: int, h: int, colours: list[str], angle: float = 90.0) -> Image.Image:
    """A CSS-style linear-gradient(angle, colours...) as an image."""
    a = np.radians(angle)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = np.sin(a), -np.cos(a)
    half = abs(w * dx) / 2 + abs(h * dy) / 2
    t = ((xs - w / 2) * dx + (ys - h / 2) * dy) / max(half, 1e-6)
    t = np.clip((t + 1) / 2, 0, 1)
    stops = np.array([rgb(c) for c in colours], dtype=np.float32)
    pos = np.linspace(0, 1, len(stops))
    out = np.zeros((h, w, 3), dtype=np.float32)
    for ch in range(3):
        out[..., ch] = np.interp(t, pos, stops[:, ch])
    return Image.fromarray(out.astype(np.uint8), "RGB")


def paste_round(im: Image.Image, tile: Image.Image, xy: tuple[int, int], radius: int = 28) -> None:
    mask = Image.new("L", tile.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, tile.size[0] - 1, tile.size[1] - 1), radius, fill=255)
    im.paste(tile, xy, mask)


def code_box(d, t: dict, box: tuple[int, int, int, int], lines: list[str], size: int = 30) -> None:
    d.rounded_rectangle(box, 24, fill=t["panel"])
    f = mono(size)
    y = box[1] + 28
    for line in lines:
        d.text((box[0] + 30, y), line, font=f, fill=t["head"])
        y += int(size * 1.45)


def title(d, t: dict, text: str, y: int = 190, start: int = 80) -> int:
    size, lines = fit(d, text.upper(), DISPLAY, RIGHT - LEFT, 2, start, 52)
    for line in lines:
        d.text((LEFT, y), line, font=font(DISPLAY, size), fill=t["head"])
        y += int(size * 1.1)
    d.rounded_rectangle((LEFT, y + 18, LEFT + 120, y + 28), 5, fill=t["accent"])
    return y + 70


def render_icon(svg: str, colour: str, px: int) -> Image.Image:
    import cairosvg

    svg = svg.replace("currentColor", colour)
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=px, output_height=px)
    return Image.open(io.BytesIO(png)).convert("RGBA")


# ---------------------------------------------------------------- palette carousel

def palette_slides(p: dict, name: str) -> list[Image.Image]:
    colours = p["colours"]
    t = neutral("dark")
    total = 5
    page = lambda n: f"{n} / {total}"
    slides = []

    # 1. Stripes with codes.
    im, d = _frame(t)
    _pill(d, t, "Colour palette", page(1))
    y = title(d, t, name or "Today's palette", start=76)
    top, bottom = y, 1130
    band = (bottom - top) // len(colours)
    stripes = Image.new("RGB", (RIGHT - LEFT + 20, band * len(colours)))
    sd = ImageDraw.Draw(stripes)
    for i, c in enumerate(colours):
        y0 = i * band
        sd.rectangle((0, y0, stripes.width, y0 + band), fill=rgb(c))
        ink = ink_on(rgb(c))
        sd.text((32, y0 + band // 2 - 36), c, font=font(DISPLAY, 46), fill=ink)
        sd.text((32, y0 + band // 2 + 18), "RGB " + " ".join(str(v) for v in rgb(c)), font=mono(24), fill=ink)
    paste_round(im, stripes, (LEFT - 10, top), 28)
    _source(d, t, 1135, "", "Swipe →")
    _bar(d, t, DESIGN_BAR)
    slides.append(im)

    # 2. Text pairings that pass contrast.
    pairs = []
    for fg in colours:
        for bg in colours:
            if fg != bg:
                ratio = contrast(rgb(fg), rgb(bg))
                if ratio >= 3:
                    pairs.append((ratio, fg, bg))
    pairs.sort(reverse=True)
    picked, used_bg = [], {}
    for ratio, fg, bg in pairs:
        if used_bg.get(bg, 0) < 2 and len(picked) < 6:
            picked.append((ratio, fg, bg))
            used_bg[bg] = used_bg.get(bg, 0) + 1
    # Fewer than four passing pairs: show each colour with plain black or white text too.
    for bg in colours:
        if len(picked) >= 4:
            break
        fg = hexs(ink_on(rgb(bg)))
        if not any(b == bg and f == fg for _, f, b in picked):
            picked.append((contrast(rgb(fg), rgb(bg)), fg, bg))
    im, d = _frame(t)
    _pill(d, t, "Pairings that pass", page(2))
    y = title(d, t, "Readable combos", start=76)
    tw, th, gap = (RIGHT - LEFT - 30) // 2, 240, 24
    for k, (ratio, fg, bg) in enumerate(picked):
        x0 = LEFT + (k % 2) * (tw + 30)
        y0 = y + (k // 2) * (th + gap)
        paste_round(im, Image.new("RGB", (tw, th), rgb(bg)), (x0, y0), 26)
        d.text((x0 + 28, y0 + 22), "Aa", font=font(DISPLAY, 96), fill=rgb(fg))
        grade = "AAA" if ratio >= 7 else "AA" if ratio >= 4.5 else "AA large"
        d.text((x0 + 28, y0 + 140), f"{ratio:.1f}:1 · {grade}", font=font("Inter-Bold.otf", 30), fill=rgb(fg))
        d.text((x0 + 28, y0 + 186), f"{fg} on {bg}", font=mono(22), fill=rgb(fg))
    if not picked:
        d.text((LEFT, y), "No pair reaches 3:1. Use these with black or white text.", font=font("Inter-Medium.otf", 40), fill=t["text"])
    _bar(d, t, DESIGN_BAR)
    slides.append(im)

    # 3. In a UI.
    ui = theme_from(colours)
    im, d = _frame(t)
    _pill(d, t, "In a real UI", page(3))
    y = title(d, t, "How it looks", start=76)
    x0, x1, y1 = LEFT, RIGHT, 1120
    paste_round(im, Image.new("RGB", (x1 - x0, y1 - y), ui["card"]), (x0, y), 30)
    d.rounded_rectangle((x0, y, x1, y + 80), 30, fill=ui["bar"])
    d.rectangle((x0, y + 50, x1, y + 80), fill=ui["bar"])
    d.text((x0 + 36, y + 22), "Acme", font=font(DISPLAY, 36), fill=ui["bar_text"])
    for k, label in enumerate(("Docs", "Pricing", "Blog")):
        d.text((x1 - 330 + k * 105, y + 28), label, font=font("Inter-SemiBold.otf", 26), fill=ui["bar_text"])
    hy = y + 130
    d.text((x0 + 40, hy), "Ship faster", font=font(DISPLAY, 70), fill=ui["head"])
    d.text((x0 + 40, hy + 86), "with less code", font=font(DISPLAY, 70), fill=ui["accent"])
    for k, wd in enumerate((620, 560, 420)):
        d.rounded_rectangle((x0 + 40, hy + 200 + k * 34, x0 + 40 + wd, hy + 216 + k * 34), 8, fill=ui["muted"])
    by = hy + 330
    d.rounded_rectangle((x0 + 40, by, x0 + 300, by + 84), 42, fill=ui["accent"])
    label_ink = ink_on(ui["accent"])
    d.text((x0 + 82, by + 22), "Get started", font=font("Inter-Bold.otf", 32), fill=label_ink)
    d.rounded_rectangle((x0 + 330, by, x0 + 590, by + 84), 42, outline=ui["head"], width=4)
    d.text((x0 + 380, by + 22), "Learn more", font=font("Inter-Bold.otf", 32), fill=ui["head"])
    cy = by + 130
    for k in range(3):
        cx = x0 + 40 + k * 280
        d.rounded_rectangle((cx, cy, cx + 250, cy + 150), 22, fill=ui["panel"])
        d.ellipse((cx + 24, cy + 24, cx + 68, cy + 68), fill=ui["badge"])
        d.rounded_rectangle((cx + 24, cy + 90, cx + 200, cy + 104), 7, fill=ui["muted"])
        d.rounded_rectangle((cx + 24, cy + 116, cx + 150, cy + 128), 6, fill=ui["muted"])
    _bar(d, t, DESIGN_BAR)
    slides.append(im)

    # 4. Gradients made from it.
    im, d = _frame(t)
    _pill(d, t, "As gradients", page(4))
    y = title(d, t, "Blend it", start=76)
    combos = [(colours[0], colours[1], 90), (colours[1], colours[-1], 135), (colours[0], colours[-1], 45)]
    gh = 170
    for k, (a, b, ang) in enumerate(combos):
        gy = y + k * (gh + 92)
        paste_round(im, gradient_image(RIGHT - LEFT, gh, [a, b], ang), (LEFT, gy), 26)
        d.text((LEFT, gy + gh + 18), f"linear-gradient({ang}deg, {a}, {b})", font=mono(26), fill=t["text"])
    _bar(d, t, DESIGN_BAR)
    slides.append(im)

    # 5. Copy the codes.
    im, d = _frame(t)
    _pill(d, t, "Copy the codes", page(5))
    y = title(d, t, "Use it today", start=76)
    css = [":root {"] + [f"  --color-{i + 1}: {c};" for i, c in enumerate(colours)] + ["}"]
    code_box(d, t, (LEFT, y, RIGHT, y + 70 + 44 * len(css)), css, 30)
    y2 = y + 100 + 44 * len(css)
    tw_lines = ["// tailwind.config.js", "colors: {"] + [f"  brand{i + 1}: '{c}'," for i, c in enumerate(colours)] + ["}"]
    code_box(d, t, (LEFT, y2, RIGHT, y2 + 70 + 44 * len(tw_lines)), tw_lines, 30)
    _source(d, t, 1135, p["source"])
    _bar(d, t, DESIGN_BAR)
    slides.append(im)
    return slides


def theme_from(colours: list[str]) -> dict:
    from . import brand

    key = "_showcase"
    brand.PALETTES_EXTRA[key] = list(colours)
    return brand.theme(key, "light")


# ---------------------------------------------------------------- gradients carousel

def gradient_slides(items: list[dict]) -> list[Image.Image]:
    t = neutral("dark")
    total = len(items) + 1
    page = lambda n: f"{n} / {total}"
    slides = []
    im, d = _frame(t)
    _pill(d, t, "Gradients", page(1))
    y = title(d, t, f"{len(items)} gradients to steal", start=76)
    tw, th = (RIGHT - LEFT - 30) // 2, (1110 - y - 30) // 2
    for k, g in enumerate(items[:4]):
        x0 = LEFT + (k % 2) * (tw + 30)
        y0 = y + (k // 2) * (th + 30)
        paste_round(im, gradient_image(tw, th, g["colours"], 135), (x0, y0), 26)
        d.text((x0 + 24, y0 + th - 64), g["name"], font=font(DISPLAY, 38), fill=ink_on(rgb(g["colours"][-1])))
    _source(d, t, 1135, "uiGradients (MIT)", "Swipe →")
    _bar(d, t, DESIGN_BAR)
    slides.append(im)
    for n, g in enumerate(items, 2):
        im, d = _frame(t)
        _pill(d, t, g["name"], page(n))
        paste_round(im, gradient_image(RIGHT - LEFT, 640, g["colours"], 135), (LEFT, 190), 30)
        y = 870
        d.text((LEFT, y), " → ".join(g["colours"]), font=font(DISPLAY, 40), fill=t["head"])
        css = f"background: linear-gradient(135deg, {', '.join(g['colours'])});"
        lines = wrap(d, css, mono(28), RIGHT - LEFT - 60)
        code_box(d, t, (LEFT, y + 70, RIGHT, y + 110 + 41 * len(lines)), lines, 28)
        _bar(d, t, DESIGN_BAR)
        slides.append(im)
    return slides


# ---------------------------------------------------------------- icon pack carousel

def icon_slides(pack: dict, icons: list[tuple[str, str]], accent_theme: dict) -> list[Image.Image]:
    t = neutral("light")
    total = 4
    page = lambda n: f"{n} / {total}"
    slides = []
    ink = hexs(t["head"])

    im, d = _frame(t)
    _pill(d, t, "Icon pack", page(1))
    y = title(d, t, pack["name"], start=80)
    meta = f"{pack['total']:,} icons · {pack['licence']}" + (f" · by {pack['author']}" if pack["author"] else "")
    for line in wrap(d, meta, font("Inter-SemiBold.otf", 34), RIGHT - LEFT)[:2]:
        d.text((LEFT, y), line, font=font("Inter-SemiBold.otf", 34), fill=t["muted"])
        y += 46
    y += 30
    cell = (RIGHT - LEFT) // 4
    for k, (_, svg) in enumerate(icons[:12]):
        cx, cy = LEFT + (k % 4) * cell, y + (k // 4) * cell
        d.rounded_rectangle((cx + 10, cy + 10, cx + cell - 10, cy + cell - 10), 26, fill=t["panel"])
        ic = render_icon(svg, ink, 96)
        im.paste(ic, (cx + (cell - 96) // 2, cy + (cell - 96) // 2), ic)
    _source(d, t, 1135, "Iconify", "Swipe →")
    _bar(d, t, DESIGN_BAR)
    slides.append(im)

    im, d = _frame(t)
    _pill(d, t, "A closer look", page(2))
    y = title(d, t, f"{min(24, len(icons))} of {pack['total']:,}", start=76)
    cell = (RIGHT - LEFT) // 6
    for k, (name, svg) in enumerate(icons[:24]):
        cx, cy = LEFT + (k % 6) * cell, y + (k // 6) * (cell + 34)
        ic = render_icon(svg, ink, 72)
        im.paste(ic, (cx + (cell - 72) // 2, cy + 10), ic)
        label = name[:12]
        lf = font("Inter-Medium.otf", 18)
        d.text((cx + cell / 2 - d.textlength(label, font=lf) / 2, cy + 92), label, font=lf, fill=t["muted"])
    _bar(d, t, DESIGN_BAR)
    slides.append(im)

    dark = neutral("dark")
    im, d = _frame(dark)
    _pill(d, dark, "In your colours", page(3))
    y = title(d, dark, "Recolour in one line", start=76)
    swatches = [accent_theme["accent"], accent_theme["accent2"], dark["head"], accent_theme["badge"]]
    cell = (RIGHT - LEFT) // 4
    for k, (_, svg) in enumerate(icons[:12]):
        cx, cy = LEFT + (k % 4) * cell, y + (k // 4) * cell
        colour = swatches[k % len(swatches)]
        d.rounded_rectangle((cx + 10, cy + 10, cx + cell - 10, cy + cell - 10), 26, fill=dark["panel"])
        ic = render_icon(svg, hexs(colour), 88)
        im.paste(ic, (cx + (cell - 88) // 2, cy + (cell - 88) // 2), ic)
    _bar(d, dark, DESIGN_BAR)
    slides.append(im)

    im, d = _frame(t)
    _pill(d, t, "How to use it", page(4))
    y = title(d, t, "Use it in code", start=76)
    first = icons[0][0] if icons else "home"
    blocks = [
        ["# install the icon data", f"npm i -D @iconify-json/{pack['prefix']}"],
        ["// React (with @iconify/react)", f'<Icon icon="{pack["prefix"]}:{first}" />'],
        ["<!-- or plain SVG, no build step -->", f"api.iconify.design/{pack['prefix']}/", f"  {first}.svg"],
    ]
    for lines in blocks:
        h = 60 + 42 * len(lines)
        code_box(d, t, (LEFT, y, RIGHT, y + h), lines, 28)
        y += h + 26
    _source(d, t, 1135, f"{pack['licence']} licence", "")
    _bar(d, t, DESIGN_BAR)
    slides.append(im)
    return slides


# ---------------------------------------------------------------- post text

TEXT_PROMPT = """You write one Threads post for @suresh4rl, an AI enthusiast who shares free resources for
developers and designers. Voice: first person, plain, specific, no hype, no hashtags, at most one emoji.
Never ask people to follow, like, repost or comment. Use only the facts below, and never say a
resource is new, just released or launched unless the facts say so.

Resource type: {kind}
Facts:
{facts}

Reply with JSON only:
{{"name": "{name_rule}", "hook": "first line, under 90 characters", "body": "1-2 sentences on where you'd use it, under 200 characters", "question": "one short specific question, or empty"}}"""


def write_text(ask, parse, kind: str, facts: str, want_name: bool) -> dict:
    name_rule = "2-3 word evocative name for this palette" if want_name else "empty string"
    answer = ask(TEXT_PROMPT.format(kind=kind, facts=facts, name_rule=name_rule), 400) if ask else None
    data = parse(answer) if answer else None
    banned = re.compile(r"(follow|like and|repost|comment|game[- ]?changer|plot twist|#)", re.I)
    if data and data.get("hook") and data.get("body") and not banned.search(json.dumps(data)):
        return data
    key = {"colour palette": "palette", "CSS gradients": "gradients", "icon pack": "icons"}.get(kind, kind)
    fallback = {
        "palette": ("A palette I'd build a dashboard around.", "Pairings, a mock UI, gradients and copy-ready CSS are in the slides."),
        "gradients": ("Four gradients worth saving for your next hero section.", "Each one comes with the CSS, ready to paste."),
        "icons": ("A free icon pack that's actually consistent.", "Open licence, installable in one line, and easy to recolour."),
    }.get(key, ("A free design resource worth bookmarking.", "Everything you need is in the slides."))
    return {"name": "", "hook": fallback[0], "body": fallback[1], "question": ""}


def compose(data: dict, url: str, credit: str) -> str:
    parts = [data["hook"].strip(), data["body"].strip()]
    if (data.get("question") or "").strip():
        parts.append(data["question"].strip())
    return "\n\n".join(parts) + f"\n\nSource: {credit}\n{url}"


# ---------------------------------------------------------------- run

def design_type_for_now(hours: tuple[int, ...]) -> str:
    now = datetime.now(timezone.utc)
    slot = sorted(hours).index(now.hour) if now.hour in hours else 0
    rotation = ROTATION  # palettes now have their own bot (src/palette_posts.py)
    return rotation[(now.timetuple().tm_yday + slot) % len(rotation)]


def make_post(db, supabase_url: str, dry_run: bool, kind: str, ask, parse, upload, existing_source_ids,
              recent_theme: dict) -> dict:
    """Pick a resource, draw the slides and write the text. Returns everything needed to publish."""
    rng = random.Random()
    if kind == "palette":
        try:
            pool = colorhunt_palettes()
        except Exception as error:
            print(f"Color Hunt unavailable ({str(error)[:120]}); using YourPalettes.")
            pool = []
        if not pool:
            pool = rng.sample(yourpalettes(), 60)
        seen = existing_source_ids(db, [p["id"] for p in pool])
        pool = [p for p in pool if p["id"] not in seen]
        if not pool:
            raise RuntimeError("No new palettes")
        item = pool[0] if pool[0]["source"] == "Color Hunt" else rng.choice(pool)
        facts = f"Colours: {', '.join(item['colours'])}. Source: {item['source']}." + (
            f" {item['likes']} likes on Color Hunt this month." if item["likes"] else "")
        text_data = write_text(ask, parse, "colour palette", facts, want_name=not item["name"])
        name = item["name"] or text_data.get("name") or ""
        slides = palette_slides(item, name)
        ids, url, credit = [item["id"]], item["url"], item["source"]
        label = name or "palette"
    elif kind == "gradients":
        pool = ui_gradients()
        seen = existing_source_ids(db, [g["id"] for g in pool])
        pool = [g for g in pool if g["id"] not in seen]
        items = rng.sample(pool, 4)
        facts = "Gradients: " + "; ".join(f"{g['name']} ({' to '.join(g['colours'])})" for g in items) + ". From uiGradients, MIT licence."
        text_data = write_text(ask, parse, "CSS gradients", facts, want_name=False)
        slides = gradient_slides(items)
        ids, url, credit, label = [g["id"] for g in items], "https://uigradients.com", "uiGradients", "gradients"
    else:
        pool = iconify_packs()
        seen = existing_source_ids(db, [p["id"] for p in pool])
        pool = [p for p in pool if p["id"] not in seen]
        pack = rng.choice(pool)
        icons = icon_svgs(pack["prefix"])
        if len(icons) < 12:
            raise RuntimeError(f"Too few icons in {pack['prefix']}")
        facts = (f"Icon pack: {pack['name']}, {pack['total']} icons, {pack['licence']} licence"
                 + (f", by {pack['author']}" if pack["author"] else "") + ". Install data with npm i -D @iconify-json/" + pack["prefix"])
        text_data = write_text(ask, parse, "icon pack", facts, want_name=False)
        slides = icon_slides(pack, icons, recent_theme)
        ids, url, credit, label = [pack["id"]], pack["url"], f"{pack['name']} via Iconify", pack["prefix"]

    slides.append(follow_slide(neutral("light" if kind == "icons" else "dark"), "design"))
    text = compose(text_data, url, credit)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:30] or kind
    folder = "dryrun" if dry_run else "cards"
    urls = []
    with tempfile.TemporaryDirectory() as tmp:
        for n, im in enumerate(slides, 1):
            path = os.path.join(tmp, f"{n}.png")
            im.save(path)
            urls.append(upload(db, supabase_url, f"{folder}/{stamp}-design-{slug}-{n}.png", Path(path).read_bytes(), "image/png"))
    return {"text": text, "urls": urls, "ids": ids, "kind": kind, "url": url, "label": label}
