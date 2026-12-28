"""Palette of the day: 10 single-image palette posts a day, each drawn in one of four layouts.

Layouts (see the "Palette Posts" design system page):
  blocks  - numbered colour blocks with name, HEX, RGB and CMYK
  stripes - stacked gradient bands, dark to light, with name, HEX and RGB
  story   - rows with a colour name, its role in a design, tints and HEX
  cards   - rounded swatch cards on near-black, with a brand gradient card
Layouts rotate in that order. Run by the "Palette posts" workflow; DRY_RUN=true draws and uploads only.
"""

import colorsys
import json
import os
import random
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .card import W, H, fit, font
from .config import env

PLATFORM = "palette"
LAYOUTS = ("blocks", "stripes", "story", "cards")
HANDLE = "@suresh4rl"
FOOTER = "10 palettes a day"
MONO = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]
DISPLAY_MED, DISPLAY_SEMI = "InterDisplay-Medium.otf", "InterDisplay-SemiBold.otf"


# ---------------------------------------------------------------- colour helpers

def rgb(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def hexs(c) -> str:
    return "#%02X%02X%02X" % tuple(c)


def mix(a, b, t: float):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def lum(c) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = c
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def ink_on(c, dark=(24, 26, 32), light=(255, 255, 255)):
    return dark if contrast(dark, c) >= contrast(light, c) else light


def chroma(c) -> int:
    return max(c) - min(c)


def dist(a, b) -> float:
    return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5


def cmyk(c) -> str:
    r, g, b = (v / 255 for v in c)
    k = 1 - max(r, g, b)
    if k >= 1:
        return "0 0 0 100"
    return " ".join(str(round(v * 100)) for v in ((1 - r - k) / (1 - k), (1 - g - k) / (1 - k), (1 - b - k) / (1 - k), k))


def mono(size: int):
    from PIL import ImageFont

    for path in MONO:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return font("Inter-Medium.otf", size)


def expand(colours: list[str], n: int) -> list[tuple[int, int, int]]:
    """Make n colours from a 4-6 colour palette by adding a deep shade and a soft tint as needed."""
    cs = [rgb(c) for c in colours][:n]
    base = list(cs)
    candidates = [mix(c, (255, 255, 255), 0.55) for c in base] + [mix(c, (0, 0, 0), 0.5) for c in base if lum(c) < 0.3]
    while len(cs) < n:  # add the candidate that differs most from every colour already in
        best = max(candidates, key=lambda x: min(dist(x, c) for c in cs))
        cs.append(best)
        candidates.remove(best)
    return cs


def order_for(layout: str, cs: list) -> list:
    """Put the colours where each layout expects them."""
    by_lum = sorted(cs, key=lum)
    vivid = sorted(cs, key=chroma, reverse=True)
    if layout == "blocks":  # big dark block, two bright ones, a dark neutral, the lightest last
        big = max(by_lum[:2], key=chroma)
        rest = [c for c in cs if c != big]
        light = max(rest, key=lum)
        rest.remove(light)
        rest.sort(key=chroma, reverse=True)
        return [big, rest[0], rest[1], rest[-1], light]
    if layout == "stripes":  # dark to light, most vivid colour as the last band
        accent = vivid[0]
        return [c for c in by_lum if c != accent][:5] + [accent]
    if layout == "story":  # dark to light, most vivid fourth
        accent = vivid[0]
        rest = [c for c in by_lum if c != accent]
        return rest[:3] + [accent] + rest[3:4]
    # cards: vivid big card, lightest, darkest, second darkest, a mid tone, a light tint
    v = vivid[0]
    rest = [c for c in by_lum if c != v]
    return [v, rest[-1], rest[0], rest[1], rest[len(rest) // 2], mix(v, (255, 255, 255), 0.7)]


# ---------------------------------------------------------------- colour names (fallback when the AI is unavailable)

HUES = [(15, "Red"), (40, "Orange"), (65, "Amber"), (85, "Lime"), (150, "Green"), (175, "Mint"), (195, "Teal"),
        (215, "Azure"), (245, "Blue"), (275, "Indigo"), (300, "Violet"), (335, "Rose"), (360, "Red")]


def auto_names(cs: list) -> list[str]:
    out = []
    for c in cs:
        name = auto_name(c)
        if name in out:
            hue = name.split()[-1]
            name = next((f"{w} {hue}" for w in ("Dusk", "Mist", "Ink", "Haze", "Shade", "Glow") if f"{w} {hue}" not in out), name)
        out.append(name)
    return out


def auto_name(c) -> str:
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in c))
    if s < 0.12:
        return "Off White" if l > 0.85 else "Cool Grey" if l > 0.45 else "Charcoal" if l > 0.12 else "Onyx"
    hue = next(name for limit, name in HUES if h * 360 <= limit)
    tone = "Pale" if l > 0.8 else "Soft" if l > 0.62 else "Deep" if l < 0.25 else "Dark" if l < 0.38 else "Bright" if s > 0.75 else "Calm"
    return f"{tone} {hue}"


ROLE_WORDS = ["Foundation", "Structure", "Clarity", "Energy", "Canvas"]
ROLE_TEXT = ["The deepest tone. Use it for headers, navigation and anything that needs weight.",
             "A supporting shade for cards, panels and secondary buttons.",
             "A calm mid tone for links, charts and highlights that shouldn't shout.",
             "The accent. Save it for the one thing you want people to click.",
             "Background and breathing room. Most of the screen lives here."]


# ---------------------------------------------------------------- shared drawing bits

def text(d, xy, s, fnt, fill):
    d.text(xy, s, font=fnt, fill=fill)


def follow_chip(d, x: int, y: int, ink, bg, label: str = "Follow") -> int:
    """A small Threads-style '+ Follow' chip. Returns its right edge."""
    f = font("Inter-Bold.otf", 24)
    w = int(d.textlength(label, font=f)) + 70
    d.rounded_rectangle((x, y, x + w, y + 46), 23, fill=bg)
    cx, cy = x + 24, y + 23
    d.line((cx - 8, cy, cx + 8, cy), fill=ink, width=4)
    d.line((cx, cy - 8, cx, cy + 8), fill=ink, width=4)
    d.text((x + 42, y + 9), label, font=f, fill=ink)
    return x + w


def handle_line(d, x: int, y: int, colour_under) -> None:
    ink = ink_on(colour_under)
    f = font("Inter-SemiBold.otf", 24)
    d.text((x, y + 10), f"{HANDLE} · {FOOTER}", font=f, fill=ink)
    end = x + int(d.textlength(f"{HANDLE} · {FOOTER}", font=f)) + 18
    follow_chip(d, end, y, colour_under, ink)


def h_gradient(w: int, h: int, left, right, glow=None) -> Image.Image:
    xs = np.linspace(0, 1, w, dtype=np.float32) ** 1.4
    a, b = np.array(left, np.float32), np.array(right, np.float32)
    row = a[None, :] + (b - a)[None, :] * xs[:, None]
    img = np.repeat(row[None, :, :], h, axis=0)
    if glow is not None:  # soft light from the right
        ys, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.sqrt(((xx - w * 0.8) / (w * 0.6)) ** 2 + ((ys - h * 0.6) / (h * 1.4)) ** 2)
        k = np.clip(1 - r, 0, 1)[..., None] * 0.35
        img = img * (1 - k) + np.array(glow, np.float32) * k
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")


# ---------------------------------------------------------------- layout 1: numbered blocks

def draw_blocks(cs: list, names: list[str]) -> Image.Image:
    foot = 80
    im = Image.new("RGB", (W, H), cs[0])
    d = ImageDraw.Draw(im)
    half, split, bottom, end = W // 2, 520, 905, H - foot
    boxes = [(0, 0, half, bottom), (half, 0, W, split), (half, split, W, bottom), (0, bottom, half, end), (half, bottom, W, end)]
    for n, (box, c, name) in enumerate(zip(boxes, cs, names), 1):
        d.rectangle(box, fill=c)
        ink = ink_on(c)
        x0, y0, x1, y1 = box
        big = n == 1
        size, lines = fit(d, name, DISPLAY_MED, x1 - x0 - 70, 2, 62 if big else 54, 36)
        y = y0 + 34
        for line in lines:
            text(d, (x0 + 34, y), line, font(DISPLAY_MED, size), ink)
            y += int(size * 1.08)
        y = y0 + (250 if big else y - y0 + 40 if n in (2, 3) else y - y0 + 26)
        label, value = font("Inter-Regular.otf", 28 if big else 22), font("Inter-Bold.otf", 28 if big else 22)
        for key, val in (("HEX: ", hexs(c)), ("RGB: ", " ".join(map(str, c))), ("CMYK: ", cmyk(c))):
            text(d, (x0 + 34, y), key, label, ink)
            text(d, (x0 + 34 + d.textlength(key, font=label), y), val, value, ink)
            y += 36 if big else 30
        num = f"{n:02d}"
        nf = font(DISPLAY_MED, 230 if big else 120)
        bb = d.textbbox((0, 0), num, font=nf)
        text(d, (x1 - 34 - bb[2], y1 - 30 - bb[3]), num, nf, ink)
    handle_line(d, 34, H - 64, cs[0])
    return im


# ---------------------------------------------------------------- layout 2: gradient stripes

def draw_stripes(cs: list, names: list[str]) -> Image.Image:
    im = Image.new("RGB", (W, H))
    band = H // len(cs)
    prev = mix(cs[0], (0, 0, 0), 0.5)
    for n, (c, name) in enumerate(zip(cs, names), 1):
        y0 = (n - 1) * band
        h = band if n < len(cs) else H - y0
        left = mix(prev, c, 0.25)
        tile = h_gradient(W, h, left, c, glow=mix(c, (255, 255, 255), 0.35))
        im.paste(tile, (0, y0))
        prev = c
    d = ImageDraw.Draw(im)
    small, label = font("Inter-Medium.otf", 22), font("Inter-Medium.otf", 24)
    for n, (c, name) in enumerate(zip(cs, names), 1):
        y0 = (n - 1) * band
        ink_left = ink_on(mix(mix(cs[n - 2] if n > 1 else cs[0], (0, 0, 0), 0.3), c, 0.25))
        ink_right = ink_on(c)
        text(d, (30, y0 + 26), f"{n:02d}", small, ink_left)
        text(d, (790 - d.textlength(name.upper(), font=label), y0 + 26), name.upper(), label, ink_right)
        text(d, (820, y0 + 26), hexs(c), label, ink_right)
        text(d, (820, y0 + 58), "RGB " + " ".join(map(str, c)), small, ink_right)
    handle_line(d, 30, H - 70, cs[-1])
    return im


# ---------------------------------------------------------------- layout 3: story rows

def draw_story(cs: list, names: list[str], roles: list[str]) -> Image.Image:
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    row = H // len(cs)
    main_w, side_x, right_x = 700, 700, 820
    for n, (c, name, role) in enumerate(zip(cs, names, roles), 1):
        y0 = (n - 1) * row
        y1 = y0 + row if n < len(cs) else H
        ink = ink_on(c)
        d.rectangle((0, y0, main_w, y1), fill=c)
        text(d, (34, y0 + 28), name, font("Inter-Medium.otf", 38), ink)
        rf = font("Inter-Regular.otf", 22)
        lines, line = [], ""
        for word in role.split():
            trial = (line + " " + word).strip()
            if d.textlength(trial, font=rf) > 300 and line:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        for k, ln in enumerate(lines[:4]):
            text(d, (370, y0 + 34 + k * 30), ln, rf, ink)
        text(d, (34, y1 - 52), hexs(c), font("Inter-Medium.otf", 24), ink)
        # Side strip: a pale tint on top, a neighbouring palette colour below.
        tint = mix(c, (255, 255, 255), 0.72)
        other = cs[(n + 1) % len(cs)]
        d.rectangle((side_x, y0, right_x, y0 + int(row * 0.25)), fill=tint)
        d.rectangle((side_x, y0 + int(row * 0.25), right_x, y1), fill=other)
        muted = mix(c, (255, 255, 255), 0.5)
        d.rectangle((right_x, y0, W, y1), fill=muted)
        if n < len(cs):
            text(d, (right_x + 24, y1 - 52), hexs(muted), font("Inter-Medium.otf", 22), ink_on(muted))
    # Follow hook on the last row's right column.
    last = mix(cs[-1], (255, 255, 255), 0.5)
    lf = font("Inter-SemiBold.otf", 22)
    text(d, (right_x + 24, H - row + 30), HANDLE, lf, ink_on(last))
    text(d, (right_x + 24, H - row + 60), FOOTER, font("Inter-Regular.otf", 20), ink_on(last))
    follow_chip(d, right_x + 24, H - 76, last, ink_on(last))
    return im


# ---------------------------------------------------------------- layout 4: swatch cards

def draw_cards(cs: list, names: list[str]) -> Image.Image:
    bg = mix(cs[2], (6, 6, 8), 0.85)
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    white, muted = (245, 245, 245), (150, 152, 158)
    text(d, (60, 62), "Color palette", font("Inter-SemiBold.otf", 40), white)
    hf = mono(24)
    text(d, (W - 60 - d.textlength(HANDLE, font=hf), 72), HANDLE, hf, muted)
    d.line((60, 140, W - 60, 140), fill=(48, 50, 56), width=2)

    def card(box, c, name, gradient=None):
        x0, y0, x1, y1 = box
        if gradient:
            tile = h_gradient(x1 - x0, y1 - y0, gradient[0], gradient[-1])
            stops = np.array(gradient, np.float32)
            xs = np.linspace(0, 1, x1 - x0)
            pos = np.linspace(0, 1, len(stops))
            row = np.stack([np.interp(xs, pos, stops[:, ch]) for ch in range(3)], axis=1)
            tile = Image.fromarray(np.repeat(row[None], y1 - y0, axis=0).astype(np.uint8), "RGB")
            mask = Image.new("L", tile.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, tile.width - 1, tile.height - 1), 28, fill=255)
            im.paste(tile, (x0, y0), mask)
            ink, sub = (255, 255, 255), (210, 214, 220)
        else:
            outline = (58, 60, 66) if contrast(c, bg) < 1.4 else None
            d.rounded_rectangle(box, 28, fill=c, outline=outline, width=2)
            ink = ink_on(c, dark=(20, 20, 22))
            sub = mix(ink, c, 0.45)
        text(d, (x0 + 26, y0 + 24), name, font("Inter-Bold.otf", 34 if x1 - x0 > 400 else 30), ink)
        if gradient:
            for k, g in enumerate(gradient):
                gx = x0 + 26 + k * 140
                under = tuple(int(v) for v in row[min(gx + 50 - x0, len(row) - 1)])  # the gradient behind this label
                ink_k = ink_on(under, dark=(20, 20, 22))
                text(d, (gx, y1 - 82), f"Color {k + 1}:", mono(17), mix(ink_k, under, 0.3))
                text(d, (gx, y1 - 54), hexs(g), mono(20), ink_k)
            return
        lab, val = mono(17), mono(22)
        if x1 - x0 > 400:
            text(d, (x0 + 26, y1 - 84), "HEX", lab, sub)
            text(d, (x0 + 26, y1 - 56), hexs(c), val, ink)
            text(d, (x0 + 196, y1 - 84), "RGB", lab, sub)
            text(d, (x0 + 196, y1 - 56), ", ".join(map(str, c)), val, ink)
        else:
            text(d, (x0 + 26, y1 - 112), "HEX " + hexs(c), val, ink)
            text(d, (x0 + 26, y1 - 76), "RGB", lab, sub)
            text(d, (x0 + 26, y1 - 52), ", ".join(map(str, c)), mono(20), ink)

    vivid, light, darkest, dark2, mid, tint = cs
    gap, left, right = 24, 60, W - 60
    big_w = 620
    card((left, 170, left + big_w, 500), vivid, names[0])
    card((left + big_w + gap, 170, right, 500), light, names[1])
    card((left, 524, left + big_w, 834), None, "Brand gradient", gradient=[g for k, g in enumerate([(0, 0, 0), darkest, vivid, tint]) if k == 0 or dist(g, (0, 0, 0)) > 30])
    card((left + big_w + gap, 524, right, 834), darkest, names[2])
    third = (right - left - 2 * gap) // 3
    for k, (c, name) in enumerate(((dark2, names[3]), (mid, names[4]), (tint, names[5]))):
        x = left + k * (third + gap)
        card((x, 858, x + third, 1188), c, name)
    text(d, (60, 1238), f"Copy the HEX codes · {FOOTER}", font("Inter-Medium.otf", 24), muted)
    follow_chip(d, W - 60 - 150, 1226, (20, 20, 22), white)
    return im


def draw(layout: str, cs: list, names: list[str], roles: list[str]) -> Image.Image:
    if layout == "blocks":
        return draw_blocks(cs, names)
    if layout == "stripes":
        return draw_stripes(cs, names)
    if layout == "story":
        return draw_story(cs, names, roles)
    return draw_cards(cs, names)


SIZES = {"blocks": 5, "stripes": 6, "story": 5, "cards": 6}


# ---------------------------------------------------------------- words

PROMPT = """You name colours and write one short Threads post for @suresh4rl, an AI enthusiast who shares
free design resources for developers. Voice: first person, plain, specific, no hype, no hashtags, at most
one emoji. Never ask people to follow, like, repost or comment (the bot adds that line itself).

Colours in this palette, in order: {colours}

Reply with JSON only:
{{"palette": "2-3 word name for the whole palette",
 "names": ["a 2-word evocative name for each colour, in the same order, e.g. Soft Navy, Lime Signal"],
 "roles": ["one sentence under 90 characters for each colour: where it works in a UI"],
 "hook": "first line under 90 characters: what you'd build with this palette",
 "body": "one sentence under 160 characters on why the colours work together",
 "question": "one short specific question about using it, or empty"}}"""

BANNED = re.compile(r"(follow|like and|repost|comment below|game[- ]?changer|plot twist|#\w)", re.I)


def words(cs: list, layout: str) -> dict:
    from . import ai
    from .llm import gemini_chat

    n = len(cs)
    fallback = {"palette": "", "names": auto_names(cs),
                "roles": (ROLE_TEXT * 2)[:n], "hook": "A palette I'd happily build a whole app around.",
                "body": "Dark anchors, one bright accent and plenty of light space, so it stays readable.",
                "question": ""}
    try:
        answer = gemini_chat(env("GEMINI_API_KEY"), ai.SYSTEM, PROMPT.format(colours=", ".join(hexs(c) for c in cs)),
                             700, stages=("lite", "backup", "gemma"))
        match = re.search(r"\{.*\}", answer, re.DOTALL)
        data = json.loads(match.group(0)) if match else {}
    except Exception as error:
        print(f"Palette words fell back to automatic names: {str(error)[:200]}")
        return fallback
    names = [" ".join(w[:1].upper() + w[1:] for w in str(x).split())[:22] for x in (data.get("names") or [])]
    roles = [str(x).strip()[:110] for x in (data.get("roles") or [])]
    if len(names) != n or not all(names) or BANNED.search(json.dumps(data)) or not data.get("hook"):
        print("Palette words didn't pass the checks; using automatic names.")
        return fallback
    return {"palette": str(data.get("palette", "")).strip()[:30], "names": names,
            "roles": roles if len(roles) == n else fallback["roles"], "hook": str(data["hook"]).strip(),
            "body": str(data.get("body", "")).strip(), "question": str(data.get("question", "")).strip()}


def compose(w: dict, cs: list, credit: str, url: str) -> str:
    codes = " · ".join(hexs(c) for c in cs)
    parts = [w["hook"], w["body"], f"Colours: {codes}"]
    if w.get("question"):
        parts.append(w["question"])
    return "\n\n".join(p for p in parts if p) + f"\n\nSource: {credit}\n{url}"


# ---------------------------------------------------------------- run

def pick_palette(db) -> dict:
    from .design import colorhunt_palettes, yourpalettes
    from .supabase_db import existing_source_ids

    pools = []
    try:
        pools.append(colorhunt_palettes())
    except Exception as error:
        print(f"Color Hunt unavailable: {str(error)[:150]}")
    try:
        pools.append(random.sample(yourpalettes(), 80))
    except Exception as error:
        print(f"YourPalettes unavailable: {str(error)[:150]}")
    for pool in pools:
        seen = existing_source_ids(db, [p["id"] for p in pool]) if db else set()
        fresh = [p for p in pool if p["id"] not in seen]
        if fresh:
            return fresh[0] if fresh[0]["source"] == "Color Hunt" else random.choice(fresh)
    raise RuntimeError("No new palettes")


def layout_for(db, forced: str) -> str:
    if forced in LAYOUTS:
        return forced
    if not db:
        return random.choice(LAYOUTS)
    result = db.table("content_items").select("id", count="exact").eq("source_platform", PLATFORM).execute()
    return LAYOUTS[(result.count or 0) % len(LAYOUTS)]


def run(db, supabase_url: str) -> str:
    from .hooks import add_follow_line, follow_line
    from .storage import upload
    from .supabase_db import insert_content, recent_post_details

    dry_run = env("DRY_RUN", "false").lower() in ("1", "true", "yes")
    layout = layout_for(db, env("PALETTE_LAYOUT", "auto").lower())
    item = pick_palette(db)
    cs = order_for(layout, expand(item["colours"], SIZES[layout]))
    print(f"Palette {item['id']} from {item['source']}, layout {layout}{' (dry run)' if dry_run else ''}")
    w = words(cs, layout)
    im = draw(layout, cs, w["names"], w["roles"])
    text_out = compose(w, cs, item["source"], item["url"])
    recent = [r.get("processed_text") or "" for r in recent_post_details(db, 15)] if db else []
    line = follow_line("design", recent, text_out)
    text_out = add_follow_line(text_out, line)
    if len(text_out) > 500:  # Threads limit: drop the question first, then the middle sentence
        w["question"] = ""
        text_out = add_follow_line(compose(w, cs, item["source"], item["url"]), line)
    if len(text_out) > 500:
        w["body"] = ""
        text_out = add_follow_line(compose(w, cs, item["source"], item["url"]), line)
    print(f"Post text:\n{text_out}\n")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    folder = "dryrun" if dry_run else "cards"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "palette.png"
        im.save(path)
        media = upload(db, supabase_url, f"{folder}/{stamp}-palette-{layout}.png", path.read_bytes(), "image/png")
    print(f"Media: {media}")
    if dry_run:
        print("DRY RUN: not publishing and not saving.")
        return "dry_run"
    from .threads_api import publish_media
    from .token_store import stored_threads_token

    token = stored_threads_token(db, env("THREADS_ACCESS_TOKEN", required=True))
    result = publish_media(token, env("THREADS_USER_ID", required=True), text_out, image_url=media,
                           topic_tag="Design Threads")
    insert_content(db, {
        "source_platform": PLATFORM, "source_id": item["id"], "source_text": f"{w['palette'] or 'palette'}\n{item['url']}",
        "target_platform": "threads", "processed_text": text_out, "status": "posted",
        "buffer_result": {"threads_post_id": result.get("id"), "layout": layout, "media": media},
    })
    print(f"Published to Threads: {result.get('id')} (palette, {layout})")
    return f"posted_palette_{layout}"


def main() -> None:
    from . import llm
    from .supabase_db import get_client, log_run

    url = env("SUPABASE_URL", required=True)
    db = get_client(url, env("SUPABASE_SERVICE_ROLE_KEY", required=True))
    try:
        outcome = run(db, url)
    except Exception as error:
        log_run(db, "palettes", "error", str(error))
        raise
    log_run(db, "palettes", outcome, f"writer {llm.LAST_WRITER}" if llm.LAST_WRITER else "")


if __name__ == "__main__":
    main()
