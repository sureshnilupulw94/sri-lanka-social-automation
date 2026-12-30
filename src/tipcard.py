"""The AI tip card: one 1080 x 1350 image that shows little (the tool, a 3-7 word headline, "AI TIP #N",
the handle and a follow chip) so the caption carries the value. Three styles rotate:

  solid    - a flat brand palette colour with a huge headline
  ai_bg    - an AI picture (Pollinations, then Cloudflare FLUX) under a dark overlay
  terminal - a dark editor window holding the prompt or command

The picture model never draws words (AI images garble text): every letter is drawn here.
"""

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .card import DISPLAY, DISPLAY_SEMI, W, H, fit, font, wrap

HANDLE = "@suresh4rl"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
STYLES = ("solid", "ai_bg", "terminal")
PAD = 90


def _mono(size: int):
    return ImageFont.truetype(MONO, size) if os.path.exists(MONO) else font("Inter-Medium.otf", size)


def _pill(d, x: int, y: int, text: str, bg, ink) -> int:
    f = font("Inter-Bold.otf", 30)
    w = int(d.textlength(text, font=f)) + 56
    d.rounded_rectangle((x, y, x + w, y + 60), 30, fill=bg)
    d.text((x + 28, y + 13), text, font=f, fill=ink)
    return x + w


def _footer(d, ink, chip_bg, chip_ink, line: str) -> None:
    f = font("Inter-SemiBold.otf", 32)
    y = H - 150
    d.text((PAD, y + 12), f"{HANDLE} · {line}", font=f, fill=ink)
    cf = font("Inter-Bold.otf", 30)
    label = "Follow"
    cw = int(d.textlength(label, font=cf)) + 90
    x1 = W - PAD
    x0 = x1 - cw
    d.rounded_rectangle((x0, y, x1, y + 64), 32, fill=chip_bg)
    px, py = x0 + 32, y + 32
    d.line((px - 10, py, px + 10, py), fill=chip_ink, width=5)
    d.line((px, py - 10, px, py + 10), fill=chip_ink, width=5)
    d.text((x0 + 56, y + 14), label, font=cf, fill=chip_ink)


def _headline(d, text: str, top: int, bottom: int, ink, accent=None, accent_word: str = "") -> None:
    size, lines = fit(d, text.upper(), DISPLAY, W - 2 * PAD, 5, 150, 70)
    while size > 56 and int(size * 1.04) * len(lines) > bottom - top:  # keep clear of the footer
        size -= 6
        lines = wrap(d, text.upper(), font(DISPLAY, size), W - 2 * PAD)
    lh = int(size * 1.04)
    y = top + max(0, (bottom - top - lh * len(lines)) // 2)
    for line in lines:
        x = PAD
        for word in line.split(" "):
            colour = accent if accent is not None and accent_word and word.strip(".,:!?").lower() == accent_word.lower() else ink
            d.text((x, y), word, font=font(DISPLAY, size), fill=colour)
            x += d.textlength(word + " ", font=font(DISPLAY, size))
        y += lh


def _cover(pic: Image.Image) -> Image.Image:
    scale = max(W / pic.width, H / pic.height)
    pic = pic.resize((int(pic.width * scale) + 1, int(pic.height * scale) + 1), Image.LANCZOS)
    left, top = (pic.width - W) // 2, (pic.height - H) // 2
    return pic.crop((left, top, left + W, top + H))


def draw_tip(style: str, t: dict, number: int, tool: str, headline: str, accent_word: str = "",
             terminal: str = "", picture: Image.Image | None = None, footer: str = "AI tips daily",
             pill: str = "") -> Image.Image:
    pill = pill or f"AI TIP #{number}"
    if style == "ai_bg" and picture is not None:
        im = _cover(picture.convert("RGB"))
        ys = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        shade = np.clip(0.35 + 0.55 * ys, 0, 0.9)  # darker toward the bottom, where the words are
        arr = np.asarray(im, dtype=np.float32) * (1 - shade) + np.array([8, 10, 14], np.float32) * shade
        im = Image.fromarray(arr.astype(np.uint8), "RGB")
        d = ImageDraw.Draw(im)
        white, soft = (255, 255, 255), (220, 224, 230)
        _pill(d, PAD, PAD, pill, white, (14, 16, 20))
        d.text((PAD, PAD + 90), tool[:40], font=font("Inter-SemiBold.otf", 40), fill=soft)
        _headline(d, headline, 520, H - 200, white, t["accent"], accent_word)
        _footer(d, soft, white, (14, 16, 20), footer)
        return im

    if style == "terminal":
        bg, ink, soft = (13, 15, 19), (240, 242, 245), (150, 156, 166)
        im = Image.new("RGB", (W, H), bg)
        d = ImageDraw.Draw(im)
        _pill(d, PAD, PAD, pill, t["accent"], (14, 16, 20) if sum(t["accent"]) > 380 else (255, 255, 255))
        size, lines = fit(d, headline.upper(), DISPLAY, W - 2 * PAD, 3, 96, 60)
        y = PAD + 110
        for line in lines:
            d.text((PAD, y), line, font=font(DISPLAY, size), fill=ink)
            y += int(size * 1.06)
        top = y + 50
        max_bottom = H - 210
        body = terminal or headline
        mf_size = 40
        while mf_size > 26:
            mf = _mono(mf_size)
            rows = []
            for para in body.split("\n"):
                rows += wrap(d, para, mf, W - 2 * PAD - 90) or [""]
            if top + 100 + len(rows) * int(mf_size * 1.45) < max_bottom - 30:
                break
            mf_size -= 2
        win_bottom = min(max_bottom, top + 100 + len(rows) * int(mf_size * 1.45) + 50)
        d.rounded_rectangle((PAD, top, W - PAD, win_bottom), 30, fill=(28, 31, 38), outline=(52, 56, 66), width=2)
        for k, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            d.ellipse((PAD + 34 + k * 40, top + 30, PAD + 58 + k * 40, top + 54), fill=c)
        d.text((PAD + 180, top + 26), tool[:30], font=font("Inter-SemiBold.otf", 28), fill=soft)
        cy = top + 100
        for k, row in enumerate(rows):
            if cy + mf_size > win_bottom - 30:
                break
            d.text((PAD + 45, cy), row, font=mf, fill=t["accent"] if k == 0 and body.startswith(("$", ">")) else ink)
            cy += int(mf_size * 1.45)
        _footer(d, soft, ink, bg, footer)
        return im

    # solid
    bg = t["card"]
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    _pill(d, PAD, PAD, pill, t["head"], bg)
    d.text((PAD, PAD + 90), tool[:40], font=font("Inter-SemiBold.otf", 40), fill=t["muted"])
    _headline(d, headline, 360, H - 260, t["head"], t["accent"], accent_word)
    d.rounded_rectangle((PAD, H - 230, PAD + 140, H - 218), 6, fill=t["accent"])
    _footer(d, t["muted"], t["head"], bg, footer)
    return im
