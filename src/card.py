"""Draws the hook card in Suresh's chosen style (white card, big headline, tick list, number badge,
follow bar). The video module calls draw_card() frame by frame with a state to animate it."""

import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350
NAVY = (22, 34, 56)
GREEN = (22, 128, 84)
MINT = (232, 245, 238)
MUTED = (90, 102, 120)
TEXT = (40, 48, 62)
OUTER = (17, 17, 17)
FONT_DIRS = ["/usr/share/fonts/opentype/inter", os.path.join(os.path.dirname(__file__), "..", "assets", "fonts")]
LEFT, RIGHT = 100, 980
TICK_SIZE, TICK_LINE = 40, 52


@lru_cache(maxsize=64)
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for folder in FONT_DIRS:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if "Bold" in name else "DejaVuSans.ttf", size)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=fnt) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def layout(fields: dict, for_video: bool = False) -> dict:
    """Work out fonts and line breaks once, so animation frames never jump around."""
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    headline = " ".join((fields.get("headline") or "").upper().split())
    size = 92
    while size > 54:
        hf = font("InterDisplay-Bold.otf", size)
        lines = wrap(probe, headline, hf, RIGHT - LEFT)
        if len(lines) <= 3 and all(probe.textlength(line, font=hf) <= RIGHT - LEFT for line in lines):
            break
        size -= 4
    hf = font("InterDisplay-Bold.otf", size)
    head_lines = wrap(probe, headline, hf, RIGHT - LEFT)[:4]
    y = 180
    head_pos = []
    for line in head_lines:
        head_pos.append((LEFT, y, line))
        y += int(size * 1.1)
    sf = font("InterDisplay-Bold.otf", 40)
    sub_lines = wrap(probe, (fields.get("subline") or "").upper(), sf, RIGHT - LEFT)[:2]
    y += 12
    sub_pos = []
    for line in sub_lines:
        sub_pos.append((LEFT, y, line))
        y += 50
    y += 34
    has_badge = bool((fields.get("badge_value") or "").strip())
    tick_width = (650 if has_badge else RIGHT - LEFT) - 60
    tf = font("Inter-Medium.otf", TICK_SIZE)
    ticks = []
    for tick in (fields.get("ticks") or [])[:4]:
        lines = wrap(probe, tick, tf, tick_width)[:2]
        ticks.append((y, lines))
        y += TICK_LINE * len(lines) + 30
    source_y = 985 if for_video else 1110
    # Centre the tick list (and badge) in the space left above the source line.
    free = (source_y - 40) - y
    if free > 0:
        shift = free // 2
        ticks = [(ty + shift, lines) for ty, lines in ticks]
        y += shift
    ticks_top = ticks[0][0] if ticks else y
    badge_cy = max(ticks_top + 120, (ticks_top + y) // 2)
    return {
        "head_size": size,
        "head": head_pos,
        "sub": sub_pos,
        "ticks": ticks,
        "badge": has_badge,
        "badge_center": (865, badge_cy),
        "source_y": source_y,
    }


def draw_card(fields: dict, lay: dict | None = None, state: dict | None = None) -> Image.Image:
    """state (video only): head_chars, sub, ticks, badge (0-1), bar (0-1 slide-in), caption."""
    for_video = state is not None
    lay = lay or layout(fields, for_video)
    st = state or {}
    im = Image.new("RGB", (W, H), OUTER)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((40, 40, W - 40, H - 40), 40, fill=(255, 255, 255))

    # Tag pill
    pf = font("Inter-Bold.otf", 24)
    pill = (fields.get("pill") or "AI TOOL · TRY IT").upper()
    pw = d.textlength(pill, font=pf)
    d.rounded_rectangle((LEFT, 100, LEFT + pw + 48, 148), 24, fill=MINT)
    d.text((LEFT + 24, 111), pill, font=pf, fill=GREEN)

    # Headline, key words in green, typed in letter by letter in videos
    hf = font("InterDisplay-Bold.otf", lay["head_size"])
    accent = {w.strip(".,!?:;\"'").upper() for w in (fields.get("accent") or "").split()}
    budget = st.get("head_chars", 10**6)
    for x, y, line in lay["head"]:
        if budget <= 0:
            break
        shown = line[:budget]
        budget -= len(line) + 1
        cx = x
        for i, word in enumerate(shown.split(" ")):
            colour = GREEN if word.strip(".,!?:;\"'") in accent else NAVY
            piece = word + (" " if i < len(shown.split(" ")) - 1 else "")
            d.text((cx, y), piece, font=hf, fill=colour)
            cx += d.textlength(piece, font=hf)

    if st.get("sub", True):
        sf = font("InterDisplay-Bold.otf", 40)
        for x, y, line in lay["sub"]:
            d.text((x, y), line, font=sf, fill=GREEN)

    tf = font("Inter-Medium.otf", TICK_SIZE)
    for n, (y, lines) in enumerate(lay["ticks"]):
        if n >= st.get("ticks", 99):
            break
        cx, cy = LEFT + 18, y + 25
        d.line((cx - 14, cy, cx - 4, cy + 11, cx + 16, cy - 12), fill=GREEN, width=7, joint="curve")
        for k, line in enumerate(lines):
            d.text((LEFT + 60, y + k * TICK_LINE), line, font=tf, fill=TEXT)

    progress = st.get("badge", 1.0)
    if lay["badge"] and progress > 0:
        bx, by = lay["badge_center"]
        r = int(100 * min(1.0, 0.6 + 0.4 * progress))
        d.ellipse((bx - r - 20, by - r - 20, bx + r + 20, by + r + 20), fill=MINT)
        d.ellipse((bx - r, by - r, bx + r, by + r), fill=GREEN)
        value = _count_up(fields.get("badge_value") or "", progress)
        size = 64
        while size > 26 and d.textlength(value, font=font("InterDisplay-Bold.otf", size)) > 2 * r - 30:
            size -= 4
        vf = font("InterDisplay-Bold.otf", size)
        d.text((bx - d.textlength(value, font=vf) / 2, by - size * 0.75), value, font=vf, fill="white")
        label = (fields.get("badge_label") or "").upper()[:18]
        lf = font("Inter-SemiBold.otf", 18)
        d.text((bx - d.textlength(label, font=lf) / 2, by + 24), label, font=lf, fill=(220, 245, 232))

    source = fields.get("source") or ""
    if source:
        d.text((LEFT, lay["source_y"]), f"Source: {source}", font=font("Inter-Medium.otf", 26), fill=MUTED)

    caption = st.get("caption")
    if caption:
        cf = font("Inter-Bold.otf", 40)
        lines = wrap(d, caption, cf, 820)[:2]
        top = 1040 if len(lines) == 1 else 1020
        d.rounded_rectangle((90, top, W - 90, top + 40 + 52 * len(lines)), 22, fill=(17, 24, 39))
        for k, line in enumerate(lines):
            d.text((W / 2 - d.textlength(line, font=cf) / 2, top + 18 + 52 * k), line, font=cf, fill="white")

    slide = st.get("bar", 1.0)
    if slide > 0:
        offset = int((1 - slide) * 140)
        d.rounded_rectangle((90, 1170 + offset, W - 90, 1255 + offset), 22, fill=NAVY)
        ft = font("Inter-Bold.otf", 32)
        bar = (fields.get("follow_bar") or "FOLLOW @suresh4rl FOR DAILY AI TOOLS")[:44]
        while d.textlength(bar, font=ft) > W - 240 and ft.size > 22:
            ft = font("Inter-Bold.otf", ft.size - 2)
        d.text((W / 2 - d.textlength(bar, font=ft) / 2, 1194 + offset), bar, font=ft, fill="white")
    return im


def _count_up(value: str, progress: float) -> str:
    """Animate the leading number in a badge value ("4/270" -> "2/270" -> "4/270")."""
    if progress >= 1:
        return value
    digits = ""
    for ch in value:
        if ch.isdigit() or (ch == "." and digits):
            digits += ch
        else:
            break
    if not digits:
        return value
    try:
        target = float(digits)
    except ValueError:
        return value
    current = target * progress
    shown = f"{current:.1f}" if "." in digits else str(int(current))
    return shown + value[len(digits):]
