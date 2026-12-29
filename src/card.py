"""Draws the feature cards: three templates (checklist, number, steps) and the carousel slides.

What never changes, so every post looks like the same account: the outer frame, the rounded card,
the Inter / Inter Display fonts, the pill top-left, the accent-coloured key words, the source line
and the @suresh4rl bar at the bottom. What rotates: the colour theme (src/brand.py), light or dark,
and the template. The video module calls draw_card() frame by frame with a "state" to animate it.
"""

import os
import random
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from .brand import BAR_TEXT, contrast, mix, theme

W, H = 1080, 1350
FONT_DIRS = ["/usr/share/fonts/opentype/inter", os.path.join(os.path.dirname(__file__), "..", "assets", "fonts")]
LEFT, RIGHT = 100, 980
TICK_SIZE, TICK_LINE = 40, 52
TEMPLATES = ("checklist", "number", "steps")
DISPLAY, DISPLAY_SEMI = "InterDisplay-Bold.otf", "InterDisplay-SemiBold.otf"


@lru_cache(maxsize=128)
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


def fit(draw, text: str, name: str, width: int, max_lines: int, start: int, smallest: int) -> tuple[int, list[str]]:
    """Largest font size (stepping down) at which text fits in max_lines lines of width."""
    size = start
    while size > smallest:
        lines = wrap(draw, text, font(name, size), width)
        if len(lines) <= max_lines and all(draw.textlength(x, font=font(name, size)) <= width for x in lines):
            return size, lines
        size -= 4
    return smallest, wrap(draw, text, font(name, smallest), width)[:max_lines]


def theme_of(fields: dict) -> dict:
    t = fields.get("theme")
    return t if isinstance(t, dict) else theme("kraft", "light")


def template_of(fields: dict) -> str:
    tpl = fields.get("template") or "checklist"
    if tpl == "number" and not (fields.get("badge_value") or "").strip():
        return "checklist"  # the number template only makes sense with a real number
    return tpl if tpl in TEMPLATES else "checklist"


# ---------------------------------------------------------------- layout

def layout(fields: dict, for_video: bool = False) -> dict:
    """Work out fonts and line breaks once, so animation frames never jump around."""
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    tpl = template_of(fields)
    headline = " ".join((fields.get("headline") or "").upper().split())
    head_size, head_lines = fit(probe, headline, DISPLAY, RIGHT - LEFT, 3, 92 if tpl == "checklist" else 80, 54)
    y = 180
    head = []
    for line in head_lines[:4]:
        head.append((LEFT, y, line))
        y += int(head_size * 1.1)
    sub = []
    y += 12
    for line in wrap(probe, (fields.get("subline") or "").upper(), font(DISPLAY, 40), RIGHT - LEFT)[:2]:
        sub.append((LEFT, y, line))
        y += 50
    y += 34
    source_y = 985 if for_video else 1110
    lay = {"template": tpl, "head_size": head_size, "head": head, "sub": sub, "source_y": source_y}
    ticks_in = [str(t) for t in (fields.get("ticks") or [])][:4]

    if tpl == "number":
        value = (fields.get("badge_value") or "").strip()
        num_size, _ = fit(probe, value, DISPLAY, RIGHT - LEFT, 1, 260, 120)
        tf = font("Inter-Medium.otf", TICK_SIZE)
        n_ticks = len(ticks_in[:3])
        block = num_size + 60 + 70 + n_ticks * (TICK_LINE + 22)
        top = y + max(0, ((source_y - 40) - y - block) // 2)
        lay.update(number_y=top, number_size=num_size)
        y = top + num_size + 60 + 70
        ticks = []
        for tick in ticks_in[:3]:
            ticks.append((y, wrap(probe, tick, tf, RIGHT - LEFT - 60)[:1]))
            y += TICK_LINE + 22
        lay["ticks"] = ticks
        return lay

    if tpl == "steps":
        sf = font("Inter-SemiBold.otf", 38)
        blocks = []
        for tick in ticks_in[:3]:
            lines = wrap(probe, tick, sf, RIGHT - LEFT - 150)[:2]
            h = 64 + 48 * len(lines)
            blocks.append([y, h, lines])
            y += h + 22
        free = (source_y - 40) - y
        if free > 0:
            for b in blocks:
                b[0] += free // 2
        lay["ticks"] = [tuple(b) for b in blocks]
        return lay

    has_badge = bool((fields.get("badge_value") or "").strip())
    tick_width = (650 if has_badge else RIGHT - LEFT) - 60
    tf = font("Inter-Medium.otf", TICK_SIZE)
    ticks = []
    for tick in ticks_in:
        lines = wrap(probe, tick, tf, tick_width)[:2]
        ticks.append((y, lines))
        y += TICK_LINE * len(lines) + 30
    free = (source_y - 40) - y
    if free > 0:
        shift = free // 2
        ticks = [(ty + shift, lines) for ty, lines in ticks]
        y += shift
    ticks_top = ticks[0][0] if ticks else y
    lay.update(ticks=ticks, badge=has_badge, badge_center=(865, max(ticks_top + 120, (ticks_top + y) // 2)))
    return lay


# ---------------------------------------------------------------- shared pieces

def _frame(t: dict) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = Image.new("RGB", (W, H), t["outer"])
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((40, 40, W - 40, H - 40), 40, fill=t["card"])
    return im, d


def _pill(d, t: dict, text: str, page: str = "") -> None:
    pf = font("Inter-Bold.otf", 24)
    text = text.upper()
    pw = d.textlength(text, font=pf)
    d.rounded_rectangle((LEFT, 100, LEFT + pw + 48, 148), 24, fill=t["pill_bg"])
    d.text((LEFT + 24, 111), text, font=pf, fill=t["pill_text"])
    if page:
        f = font("Inter-SemiBold.otf", 26)
        d.text((RIGHT - d.textlength(page, font=f), 112), page, font=f, fill=t["muted"])


def _bar(d, t: dict, text: str = BAR_TEXT, slide: float = 1.0, chip: bool = True) -> None:
    """The @suresh4rl bar at the bottom of every card, with a Threads-style "+ Follow" button on the right."""
    if slide <= 0:
        return
    offset = int((1 - slide) * 140)
    x0, y0, x1, y1 = 90, 1170 + offset, W - 90, 1255 + offset
    d.rounded_rectangle((x0, y0, x1, y1), 22, fill=t["bar"])
    right = x1 - 22
    if chip:
        cf = font("Inter-Bold.otf", 28)
        label = "Follow"
        cw = int(d.textlength(label, font=cf)) + 84
        cx0 = right - cw
        d.rounded_rectangle((cx0, y0 + 15, right, y1 - 15), 28, fill=t["bar_text"])
        px, py = cx0 + 30, (y0 + y1) // 2
        d.line((px - 9, py, px + 9, py), fill=t["bar"], width=5)
        d.line((px, py - 9, px, py + 9), fill=t["bar"], width=5)
        bb = d.textbbox((0, 0), label, font=cf)
        d.text((cx0 + 52, (y0 + y1) / 2 - (bb[1] + bb[3]) / 2), label, font=cf, fill=t["bar"])
        right = cx0 - 22
    left = x0 + 34 if chip else x0 + 30
    ft = font("Inter-Bold.otf", 32)
    text = text[:44]
    while d.textlength(text, font=ft) > right - left and ft.size > 20:
        ft = font("Inter-Bold.otf", ft.size - 2)
    while d.textlength(text, font=ft) > right - left and len(text) > 12:
        text = text[:-2].rstrip() + "…"
    bb = d.textbbox((0, 0), text, font=ft)
    x = left if chip else W / 2 - d.textlength(text, font=ft) / 2
    d.text((x, (y0 + y1) / 2 - (bb[1] + bb[3]) / 2), text, font=ft, fill=t["bar_text"])


def _source(d, t: dict, y: int, source: str, right_note: str = "") -> None:
    f = font("Inter-Medium.otf", 26)
    if source:
        d.text((LEFT, y), f"Source: {source}", font=f, fill=t["muted"])
    if right_note:
        fb = font("Inter-SemiBold.otf", 26)
        d.text((RIGHT - d.textlength(right_note, font=fb), y), right_note, font=fb, fill=t["accent"])


def _headline(d, t: dict, lay: dict, fields: dict, budget: int = 10**6) -> None:
    hf = font(DISPLAY, lay["head_size"])
    accent = {w.strip(".,!?:;\"'").upper() for w in (fields.get("accent") or "").split()}
    for x, y, line in lay["head"]:
        if budget <= 0:
            break
        shown = line[:budget]
        budget -= len(line) + 1
        cx = x
        words = shown.split(" ")
        for i, word in enumerate(words):
            colour = t["accent"] if word.strip(".,!?:;\"'") in accent else t["head"]
            piece = word + (" " if i < len(words) - 1 else "")
            d.text((cx, y), piece, font=hf, fill=colour)
            cx += d.textlength(piece, font=hf)


def _sub(d, t: dict, lay: dict) -> None:
    sf = font(DISPLAY, 40)
    for x, y, line in lay["sub"]:
        d.text((x, y), line, font=sf, fill=t["accent"])


def _appear(t: dict, colour, p: float):
    """Fade a colour in from the card background (p from 0 to 1)."""
    return mix(t["card"], colour, max(0.0, min(1.0, p)))


def _tick_mark(d, cx: int, cy: int, colour) -> None:
    d.line((cx - 14, cy, cx - 4, cy + 11, cx + 16, cy - 12), fill=colour, width=7, joint="curve")


def _steps(d, t: dict, blocks, shown: float = 99) -> None:
    sf = font("Inter-SemiBold.otf", 38)
    nf = font(DISPLAY, 40)
    for n, (y, h, lines) in enumerate(blocks):
        p = shown - n
        if p <= 0:
            break
        dx = int((1 - min(1.0, p)) * 40)
        d.rounded_rectangle((LEFT + dx, y, RIGHT + dx, y + h), 26, fill=_appear(t, t["panel"], p))
        cx, cy = LEFT + 62 + dx, y + h // 2
        d.ellipse((cx - 36, cy - 36, cx + 36, cy + 36), fill=_appear(t, t["badge"], p))
        num = str(n + 1)
        d.text((cx - d.textlength(num, font=nf) / 2, cy - 26), num, font=nf, fill=_appear(t, t["badge_text"], p))
        ty = y + (h - 48 * len(lines)) // 2 - 4
        for k, line in enumerate(lines):
            d.text((LEFT + 130 + dx, ty + 48 * k), line, font=sf, fill=_appear(t, t["head"], p))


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


def _caption(d, t: dict, caption) -> None:
    """Kinetic caption: a short chunk of the voice-over with the word being spoken highlighted."""
    if not caption:
        return
    text, hot = caption if isinstance(caption, tuple) else (caption, -1)
    cf = font("Inter-Bold.otf", 42)
    words = text.split()
    lines, line = [], []
    for i, w in enumerate(words):
        trial = " ".join(x for _, x in line + [(i, w)])
        if line and d.textlength(trial, font=cf) > 820:
            lines.append(line)
            line = []
        line.append((i, w))
    if line:
        lines.append(line)
    lines = lines[:2]
    top = 1040 if len(lines) == 1 else 1016
    d.rounded_rectangle((90, top, W - 90, top + 42 + 54 * len(lines)), 22, fill=t["caption_bg"])
    space = d.textlength(" ", font=cf)
    for k, ln in enumerate(lines):
        width = sum(d.textlength(w, font=cf) for _, w in ln) + space * (len(ln) - 1)
        x = W / 2 - width / 2
        for i, w in ln:
            d.text((x, top + 18 + 54 * k), w, font=cf, fill=t["caption_hot"] if i == hot else t["caption_text"])
            x += d.textlength(w, font=cf) + space


# ---------------------------------------------------------------- the three templates

def draw_card(fields: dict, lay: dict | None = None, state: dict | None = None) -> Image.Image:
    """state (video only): head_chars, sub, ticks (float: 2.5 = two shown, third half-way in),
    badge (0-1), bar (0-1 slide-in), caption ((text, hot word index)), progress (0-1)."""
    for_video = state is not None
    lay = lay or layout(fields, for_video)
    st = state or {}
    t = theme_of(fields)
    im, d = _frame(t)
    _pill(d, t, fields.get("pill") or "AI TOOL · TRY IT", fields.get("page", ""))
    if "progress" in st:
        d.rounded_rectangle((LEFT, 72, RIGHT, 80), 4, fill=mix(t["card"], t["muted"], 0.25))
        d.rounded_rectangle((LEFT, 72, LEFT + int((RIGHT - LEFT) * st["progress"]), 80), 4, fill=t["accent"])
    _headline(d, t, lay, fields, st.get("head_chars", 10**6))
    if st.get("sub", True):
        _sub(d, t, lay)
    shown = st.get("ticks", 99)
    badge_p = st.get("badge", 1.0)
    tpl = lay["template"]

    if tpl == "steps":
        _steps(d, t, lay["ticks"], shown)
    elif tpl == "number":
        if badge_p > 0:
            value = _count_up(fields.get("badge_value") or "", badge_p)
            size = lay["number_size"]
            vf = font(DISPLAY, size)
            ny = lay["number_y"]
            d.text((LEFT - 6, ny), value, font=vf, fill=_appear(t, t["accent"], badge_p * 1.5))
            label = (fields.get("badge_label") or "").upper()[:28]
            d.text((LEFT, ny + size + 14), label, font=font("Inter-Bold.otf", 34), fill=_appear(t, t["muted"], badge_p * 1.5))
        tf = font("Inter-Medium.otf", TICK_SIZE)
        for n, (y, lines) in enumerate(lay["ticks"]):
            p = shown - n
            if p <= 0:
                break
            dx = int((1 - min(1.0, p)) * 40)
            _tick_mark(d, LEFT + 18 + dx, y + 25, _appear(t, t["accent2"], p))
            for k, line in enumerate(lines):
                d.text((LEFT + 60 + dx, y + k * TICK_LINE), line, font=tf, fill=_appear(t, t["text"], p))
    else:
        tf = font("Inter-Medium.otf", TICK_SIZE)
        for n, (y, lines) in enumerate(lay["ticks"]):
            p = shown - n
            if p <= 0:
                break
            dx = int((1 - min(1.0, p)) * 40)
            _tick_mark(d, LEFT + 18 + dx, y + 25, _appear(t, t["accent2"], p))
            for k, line in enumerate(lines):
                d.text((LEFT + 60 + dx, y + k * TICK_LINE), line, font=tf, fill=_appear(t, t["text"], p))
        if lay["badge"] and badge_p > 0:
            bx, by = lay["badge_center"]
            r = int(100 * min(1.0, 0.6 + 0.4 * badge_p))
            d.ellipse((bx - r - 20, by - r - 20, bx + r + 20, by + r + 20), fill=t["badge_ring"])
            d.ellipse((bx - r, by - r, bx + r, by + r), fill=t["badge"])
            value = _count_up(fields.get("badge_value") or "", badge_p)
            size = 64
            while size > 26 and d.textlength(value, font=font(DISPLAY, size)) > 2 * r - 30:
                size -= 4
            vf = font(DISPLAY, size)
            d.text((bx - d.textlength(value, font=vf) / 2, by - size * 0.75), value, font=vf, fill=t["badge_text"])
            label = (fields.get("badge_label") or "").upper()[:18]
            lf = font("Inter-SemiBold.otf", 18)
            d.text((bx - d.textlength(label, font=lf) / 2, by + 24), label, font=lf, fill=t["badge_text"])

    _source(d, t, lay["source_y"], fields.get("source") or "", fields.get("swipe", ""))
    _caption(d, t, st.get("caption"))
    _bar(d, t, fields.get("follow_bar") or BAR_TEXT, st.get("bar", 1.0))
    return im


# ---------------------------------------------------------------- carousel slides

def _text_slide(t: dict, pill: str, page: str, title: str, body: str, source: str = "", note: str = "",
                link: str = "") -> Image.Image:
    im, d = _frame(t)
    _pill(d, t, pill, page)
    y = 200
    if title:
        size, lines = fit(d, title.upper(), DISPLAY, RIGHT - LEFT, 3, 88, 56)
        for line in lines:
            d.text((LEFT, y), line, font=font(DISPLAY, size), fill=t["head"])
            y += int(size * 1.1)
        d.rounded_rectangle((LEFT, y + 24, LEFT + 120, y + 34), 5, fill=t["accent"])
        y += 90
    if body:
        size, lines = fit(d, body, DISPLAY_SEMI, RIGHT - LEFT, 7, 76, 40)
        for line in lines:
            d.text((LEFT, y), line, font=font(DISPLAY_SEMI, size), fill=t["text"])
            y += int(size * 1.3)
    if link:
        y += 40
        lf = font(DISPLAY, 52)
        d.text((LEFT, y), f"→ {link}", font=lf, fill=t["accent"])
    _source(d, t, 1110, source, note)
    _bar(d, t)
    return im


def carousel_slides(fields: dict, tool_name: str, body: str, steps: list[str], catch: str,
                    question: str, domain: str, gh: dict | None = None, command: str = "",
                    preview=None, teaser: str = "") -> list[Image.Image]:
    """Cover, what it is, the proof (GitHub numbers), how to use it, the honest catch (if any),
    try it (the install command when there is one), the repo's GitHub card, then follow."""
    t = theme_of(fields)
    total = 5 + (1 if catch else 0) + (1 if gh else 0) + (1 if preview is not None else 0)
    page = lambda n: f"{n} / {total}"
    slides = [draw_card({**fields, "page": page(1), "swipe": "Swipe →"})]
    slides.append(_text_slide(t, "What it is", page(2), tool_name, body, fields.get("source") or ""))
    if gh:
        slides.append(proof_slide(t, page(len(slides) + 1), gh))

    im, d = _frame(t)
    _pill(d, t, "How to use it", page(len(slides) + 1))
    size, lines = fit(d, f"IN {len(steps[:3])} STEPS", DISPLAY, RIGHT - LEFT, 1, 88, 60)
    d.text((LEFT, 200), lines[0], font=font(DISPLAY, size), fill=t["head"])
    d.rounded_rectangle((LEFT, 200 + size + 30, LEFT + 120, 210 + size + 30), 5, fill=t["accent"])
    probe_y = 200 + size + 100
    sf = font("Inter-SemiBold.otf", 38)
    blocks = []
    for step in steps[:3]:
        ls = wrap(d, step, sf, RIGHT - LEFT - 150)[:2]
        h = 64 + 48 * len(ls)
        blocks.append((probe_y, h, ls))
        probe_y += h + 26
    _steps(d, t, blocks)
    _bar(d, t)
    slides.append(im)

    if catch:
        slides.append(_text_slide(t, "The honest catch", page(len(slides) + 1), "Worth knowing", catch))
    closing = f"Your turn: {question}" if question else "The link is in the post."
    if command:
        slides.append(install_slide(t, page(len(slides) + 1), tool_name, command, closing))
    else:
        slides.append(_text_slide(t, "Try it", page(len(slides) + 1), tool_name, closing, link=domain))
    if preview is not None:
        slides.append(preview_slide(t, page(len(slides) + 1), preview, gh["full_name"] if gh else domain))
    slides.append(follow_slide(t, "tool", page(len(slides) + 1), head=teaser))
    return slides


def _short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(n)


def proof_slide(t: dict, page: str, gh: dict) -> Image.Image:
    """Four big number tiles from GitHub: stars, licence, latest release (or last update), language."""
    from datetime import datetime

    def when(iso: str) -> str:
        try:
            return datetime.strptime(iso, "%Y-%m-%d").strftime("%b %Y")
        except ValueError:
            return ""

    tiles = [(_short(gh["stars"]), "GitHub stars")]
    tiles.append((gh["licence"] or "Open", "Licence" if gh["licence"] else "Source"))
    if gh.get("release") and when(gh.get("release_date", "")):
        tiles.append((when(gh["release_date"]), f"Latest release {gh['release'][:12]}"))
    elif when(gh.get("pushed", "")):
        tiles.append((when(gh["pushed"]), "Last updated"))
    tiles.append((gh["language"] or _short(gh["forks"]), "Main language" if gh["language"] else "Forks"))
    im, d = _frame(t)
    _pill(d, t, "The proof", page)
    size, lines = fit(d, "BY THE NUMBERS", DISPLAY, RIGHT - LEFT, 1, 88, 60)
    d.text((LEFT, 200), lines[0], font=font(DISPLAY, size), fill=t["head"])
    d.rounded_rectangle((LEFT, 200 + size + 30, LEFT + 120, 210 + size + 30), 5, fill=t["accent"])
    gap, top = 30, 200 + size + 90
    tw, th = (RIGHT - LEFT - gap) // 2, 300
    for i, (value, label) in enumerate(tiles[:4]):
        x = LEFT + (i % 2) * (tw + gap)
        y = top + (i // 2) * (th + gap)
        d.rounded_rectangle((x, y, x + tw, y + th), 32, fill=t["panel"])
        vs, vl = fit(d, value, DISPLAY, tw - 70, 1, 110, 44)
        d.text((x + 36, y + 50), vl[0], font=font(DISPLAY, vs), fill=t["accent"] if i == 0 else t["head"])
        lf = font("Inter-SemiBold.otf", 30)
        d.text((x + 36, y + th - 80), label[:24], font=lf, fill=t["muted"])
    _source(d, t, 1110, f"github.com/{gh['full_name']}")
    _bar(d, t)
    return im


def install_slide(t: dict, page: str, tool_name: str, command: str, closing: str) -> Image.Image:
    """Try it: the real install or run command in a terminal panel."""
    im, d = _frame(t)
    _pill(d, t, "Try it", page)
    size, lines = fit(d, tool_name.upper(), DISPLAY, RIGHT - LEFT, 2, 88, 52)
    y = 200
    for line in lines:
        d.text((LEFT, y), line, font=font(DISPLAY, size), fill=t["head"])
        y += int(size * 1.1)
    d.rounded_rectangle((LEFT, y + 24, LEFT + 120, y + 34), 5, fill=t["accent"])
    y += 100
    term_bg, term_text = (17, 19, 24), (232, 236, 241)
    mono_path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
    mf = ImageFont.truetype(mono_path, 34) if os.path.exists(mono_path) else font("Inter-Medium.otf", 34)
    cmd_lines = wrap(d, command, mf, RIGHT - LEFT - 110)[:4]
    box_h = 110 + 52 * len(cmd_lines) + 40
    d.rounded_rectangle((LEFT, y, RIGHT, y + box_h), 28, fill=term_bg)
    for k, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        d.ellipse((LEFT + 34 + k * 40, y + 32, LEFT + 58 + k * 40, y + 56), fill=c)
    cy = y + 100
    for k, line in enumerate(cmd_lines):
        prefix = "$ " if k == 0 else "  "
        d.text((LEFT + 40, cy), prefix + line, font=mf, fill=term_text)
        cy += 52
    y += box_h + 60
    size, lines = fit(d, closing, DISPLAY_SEMI, RIGHT - LEFT, 3, 56, 36)
    for line in lines:
        d.text((LEFT, y), line, font=font(DISPLAY_SEMI, size), fill=t["text"])
        y += int(size * 1.3)
    d.text((LEFT, 1110), "Link in the post", font=font("Inter-Medium.otf", 26), fill=t["muted"])
    _bar(d, t)
    return im


def preview_slide(t: dict, page: str, preview: Image.Image, label: str) -> Image.Image:
    """The repo's own GitHub card, framed: the same picture people see when the link is shared."""
    im, d = _frame(t)
    _pill(d, t, "On GitHub", page)
    size, lines = fit(d, "SEE IT ON GITHUB", DISPLAY, RIGHT - LEFT, 1, 88, 56)
    d.text((LEFT, 200), lines[0], font=font(DISPLAY, size), fill=t["head"])
    d.rounded_rectangle((LEFT, 200 + size + 30, LEFT + 120, 210 + size + 30), 5, fill=t["accent"])
    box_w = RIGHT - LEFT
    pic = preview.copy()
    pic.thumbnail((box_w, int(box_w * 0.6)))
    top = 200 + size + 110
    d.rounded_rectangle((LEFT - 6, top - 6, LEFT + pic.width + 6, top + pic.height + 6), 30, fill=t["panel"])
    mask = Image.new("L", pic.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, pic.width - 1, pic.height - 1), 24, fill=255)
    im.paste(pic, (LEFT, top), mask)
    lf = font("Inter-SemiBold.otf", 34)
    d.text((LEFT, top + pic.height + 50), f"github.com/{label}"[:44], font=lf, fill=t["accent"])
    _bar(d, t)
    return im


# ---------------------------------------------------------------- follow end slide

FOLLOW_COPY = {
    "tool": {
        "heads": ["Follow so tomorrow's tool finds you.", "Tomorrow: another free AI tool.",
                  "Part of a daily series. Don't miss the next.", "Your daily AI tool drop."],
        "perks": ["A free AI tool every day", "How to use it in 3 steps", "The honest catch, every time"],
        "ask": "Reply with a tool I should try next",
    },
    "design": {
        "heads": ["Your daily design drop.", "Save this. Follow for tomorrow's.",
                  "Free design resources, daily.", "Build prettier, faster."],
        "perks": ["Palettes with copy-ready CSS", "Gradients you can paste", "Open-licence icon packs"],
        "ask": "Reply with what I should feature next",
    },
}


def follow_slide(t: dict, kind: str = "tool", page: str = "", head: str = "") -> Image.Image:
    """Closing slide: a Threads-style profile card with a big Follow button and what people get."""
    copy = FOLLOW_COPY.get(kind, FOLLOW_COPY["tool"])
    head = head or random.choice(copy["heads"])
    im, d = _frame(t)
    _pill(d, t, "Before you go", page)
    y = 200
    size, lines = fit(d, head.upper(), DISPLAY, RIGHT - LEFT, 2, 92, 56)
    for line in lines:
        d.text((LEFT, y), line, font=font(DISPLAY, size), fill=t["head"])
        y += int(size * 1.1)
    d.rounded_rectangle((LEFT, y + 24, LEFT + 120, y + 34), 5, fill=t["accent"])

    # Profile card.
    top = max(y + 80, 500)
    d.rounded_rectangle((LEFT, top, RIGHT, top + 310), 36, fill=t["panel"])
    ax, ay, r = LEFT + 100, top + 105, 62
    d.ellipse((ax - r - 6, ay - r - 6, ax + r + 6, ay + r + 6), fill=t["accent2"])
    d.ellipse((ax - r, ay - r, ax + r, ay + r), fill=t["accent"])
    af = font(DISPLAY, 64)
    bb = d.textbbox((0, 0), "S", font=af)
    d.text((ax - (bb[0] + bb[2]) / 2, ay - (bb[1] + bb[3]) / 2), "S", font=af, fill=max((t["card"], t["head"]), key=lambda c: contrast(c, t["accent"])))
    d.text((ax + r + 34, ay - 52), "@suresh4rl", font=font("Inter-Bold.otf", 50), fill=t["head"])
    d.text((ax + r + 34, ay + 10), "AI enthusiast · daily drops", font=font("Inter-Medium.otf", 30), fill=t["muted"])
    by0, by1 = top + 200, top + 278
    d.rounded_rectangle((LEFT + 40, by0, RIGHT - 40, by1), 40, fill=t["head"])
    bf = font("Inter-Bold.otf", 40)
    label = "Follow"
    bw = d.textlength(label, font=bf) + 56
    bx = W / 2 - bw / 2
    px, py = bx + 16, (by0 + by1) // 2
    d.line((px - 13, py, px + 13, py), fill=t["card"], width=7)
    d.line((px, py - 13, px, py + 13), fill=t["card"], width=7)
    bb = d.textbbox((0, 0), label, font=bf)
    d.text((bx + 56, (by0 + by1) / 2 - (bb[1] + bb[3]) / 2), label, font=bf, fill=t["card"])
    # A tap ripple on the button.
    tx, ty = RIGHT - 130, by1 - 6
    for rr, w in ((44, 4), (28, 5)):
        d.ellipse((tx - rr, ty - rr, tx + rr, ty + rr), outline=t["accent"], width=w)
    d.ellipse((tx - 12, ty - 12, tx + 12, ty + 12), fill=t["accent"])

    # What they get.
    pf = font("Inter-SemiBold.otf", 38)
    py = top + 360
    for perk in copy["perks"]:
        if py + 50 > 1140:
            break
        _tick_mark(d, LEFT + 18, py + 24, t["accent2"])
        d.text((LEFT + 62, py), perk, font=pf, fill=t["text"])
        py += 64
    _bar(d, t, copy["ask"], chip=False)
    return im
