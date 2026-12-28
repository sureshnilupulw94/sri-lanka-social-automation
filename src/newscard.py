"""Branded news card: picture on top, our own headline below, source, and the @suresh4rl Follow bar."""

from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageOps

from .card import DISPLAY, LEFT, RIGHT, W, _bar, _frame, fit, font

NEWS_BAR = "@suresh4rl · AI NEWS WITHOUT THE HYPE"
PIC = (80, 80, W - 80, 660)  # picture box


def _rounded(im: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius, fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask)
    return out


def draw_news_card(t: dict, headline: str, source: str, picture: dict | None) -> Image.Image:
    im, d = _frame(t)
    x0, y0, x1, y1 = PIC
    box = (x1 - x0, y1 - y0)
    if picture and picture.get("image") is not None:
        photo = ImageOps.fit(picture["image"], box, Image.LANCZOS, centering=(0.5, 0.45))
    else:
        # No picture: a soft two-colour wash in the theme's accents.
        photo = Image.new("RGB", box, t["accent"])
        wash = Image.linear_gradient("L").rotate(-90).resize(box)
        photo = Image.composite(Image.new("RGB", box, t["accent2"]), photo, wash)
    im.paste(_rounded(photo, 30), (x0, y0), _rounded(photo, 30))
    d = ImageDraw.Draw(im)

    # Pill over the picture, top-left.
    pf = font("Inter-Bold.otf", 24)
    label = "AI NEWS · " + datetime.now(timezone.utc).strftime("%d %b").upper()
    pw = d.textlength(label, font=pf)
    d.rounded_rectangle((x0 + 24, y0 + 24, x0 + 24 + pw + 44, y0 + 70), 23, fill=t["pill_bg"])
    d.text((x0 + 46, y0 + 34), label, font=pf, fill=t["pill_text"])

    # Picture credit, bottom-right on a dark chip.
    if picture and picture.get("credit"):
        cf = font("Inter-SemiBold.otf", 20)
        cw = d.textlength(picture["credit"], font=cf)
        overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(overlay).rounded_rectangle((x1 - cw - 44, y1 - 52, x1 - 16, y1 - 16), 18, fill=(0, 0, 0, 150))
        im = Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")
        d = ImageDraw.Draw(im)
        d.text((x1 - cw - 30, y1 - 46), picture["credit"], font=cf, fill=(255, 255, 255))

    # Headline in our own words, centred in the space between the picture and the bar.
    size, lines = fit(d, headline, DISPLAY, RIGHT - LEFT, 4, 70, 44)
    block = len(lines) * int(size * 1.12) + 92
    y = max(700, 700 + (1150 - 700 - block) // 2)
    for line in lines:
        d.text((LEFT, y), line, font=font(DISPLAY, size), fill=t["head"])
        y += int(size * 1.12)
    d.rounded_rectangle((LEFT, y + 22, LEFT + 110, y + 31), 5, fill=t["accent"])
    d.text((LEFT, y + 52), f"Source: {source}"[:60], font=font("Inter-SemiBold.otf", 30), fill=t["muted"])
    _bar(d, t, NEWS_BAR)
    return im


def card_headline(card_line: str, post: str) -> str:
    """The writer's CARD line, else the post's first sentence, kept short."""
    text = (card_line or "").strip().strip('"')
    if not 12 <= len(text) <= 90:
        first = (post.strip().splitlines() or [""])[0]
        text = first.split(". ")[0].strip()
    if len(text) > 90:
        text = text[:88].rsplit(" ", 1)[0] + "…"
    return text
