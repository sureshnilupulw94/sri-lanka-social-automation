"""Brand kit: the colour palettes Suresh chose, turned into readable light and dark card themes.

Every card, carousel slide and video frame takes its colours from theme(). Layout, fonts, the pill,
the handle and the bottom bar never change, so posts stay recognisable while the colours rotate.
Each palette is five colours; roles (background, headline, accent...) are worked out automatically
and checked against WCAG contrast, darkening or lightening a colour only as much as needed.
"""

import colorsys

HANDLE = "@suresh4rl"
BAR_TEXT = "@suresh4rl · AI TOOLS I'D ACTUALLY TRY"

PALETTES = {
    "kraft": ["#C29A6B", "#24324A", "#D4AF37", "#8A6240", "#F6F2EA"],
    "puerto_rico": ["#46B5AE", "#F2CF4A", "#7766C9", "#1E1C30", "#F5F2FA"],
    "westar": ["#E4DAD1", "#A7ABAC", "#918B7D", "#87BAD7", "#FCCF3E"],
    "lunar_green": ["#3B492F", "#548FDE", "#DA98C3", "#F9B320", "#F3DFD8"],
    "gothic": ["#7A8FA6", "#E9DDC9", "#3D4B5C", "#C98B6B", "#F7F4EE"],
    "cornflower": ["#8DC7E2", "#026E8C", "#479DB8", "#FDFDFD", "#F7C77D"],
    "celtic": ["#133824", "#91325D", "#5E7585", "#869E39", "#F0EBD9"],
    "baltic_sea": ["#2D2A2B", "#95474A", "#C92D21", "#717F9E", "#D9E1F4"],
    "cloud_burst": ["#1E2F5A", "#1E4D5A", "#2B1E5A", "#7C93C3", "#E9EEF6"],
    "port_gore": ["#2C2850", "#EDBFD6", "#B99BC9", "#7F65BE", "#F6F5FC"],
    "big_stone": ["#1F2A44", "#F25C54", "#F7B267", "#F4F1DE", "#3E8E7E"],
    "link_water": ["#DCE6EE", "#7A93AC", "#2C3E50", "#F2C14E", "#FBFAF7"],
    "dawn_pink": ["#EEE9E3", "#5D6113", "#75140B", "#DA170C", "#1A1007"],
}

# Not in the rotation: "neutral" frames design posts so the colours being showcased stand out;
# design.py also drops the palette it is showcasing in here to build a mock UI from it.
PALETTES_EXTRA = {"neutral": ["#111214", "#3A3D44", "#8A8F98", "#5B7CFA", "#FAFAF8"]}

Colour = tuple[int, int, int]


def rgb(hex_code: str) -> Colour:
    h = hex_code.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def mix(a: Colour, b: Colour, t: float) -> Colour:
    """t=0 gives a, t=1 gives b."""
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def luminance(c: Colour) -> float:
    def channel(v: int) -> float:
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: Colour, b: Colour) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def chroma(c: Colour) -> float:
    _, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
    return s * v


def reach(c: Colour, toward: Colour, against: Colour, target: float) -> tuple[Colour, float]:
    """Move c toward another colour just until it has target contrast against against."""
    for step in range(0, 101, 2):
        t = step / 100
        candidate = mix(c, toward, t)
        if contrast(candidate, against) >= target:
            return candidate, t
    return toward, 1.0


def _pick_accents(candidates: list[Colour], bg: Colour, push: Colour, head: Colour) -> list[Colour]:
    """Rank colours by vividness, preferring ones that are readable without much adjusting
    and that stand apart from the headline colour (an accent the same as the headline is no accent)."""
    scored = []
    for c in candidates:
        adjusted, t = reach(c, push, bg, 3.2)
        score = chroma(c) * (1 - 1.6 * t) + 0.05
        if contrast(adjusted, head) < 1.8 and chroma(adjusted) < 0.3:
            score *= 0.2
        scored.append((score, adjusted))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored]


def theme(name: str, mode: str = "light") -> dict:
    colours = [rgb(h) for h in {**PALETTES, **PALETTES_EXTRA}.get(name, PALETTES["kraft"])]
    ordered = sorted(colours, key=luminance)
    darkest, lightest = ordered[0], ordered[-1]
    black, white = (12, 12, 14), (255, 255, 255)
    # A palette without a true dark (Westar) gets an ink made from its darkest colour.
    ink, _ = reach(darkest, black, lightest, 9.0)
    paper = lightest if contrast(lightest, ink) >= 9 else reach(lightest, white, ink, 9.0)[0]
    middle = [c for c in colours if c not in (darkest, lightest)]

    if mode == "dark":
        bg, head = ink, paper
        accents = _pick_accents(middle + [lightest], bg, paper, head)
    else:
        bg, head = paper, ink
        accents = _pick_accents(middle + ([darkest] if darkest != ink else []), bg, ink, head)
    accent = accents[0]
    accent2 = accents[1] if len(accents) > 1 else accent

    text = mix(head, bg, 0.06)
    muted, _ = reach(mix(head, bg, 0.5), head, bg, 4.6)
    pill_bg = mix(accent, bg, 0.84)
    panel = mix(accent, bg, 0.86) if mode == "light" else mix(paper, bg, 0.9)
    pill_text, _ = reach(accent, head, pill_bg, 4.6)
    badge_text = max((bg, head, black, white), key=lambda c: contrast(c, accent2))
    if mode == "dark":
        bar, bar_text = accent, max((bg, head, black, white), key=lambda c: contrast(c, accent))
    else:
        bar = head
        bar_text = accent if contrast(accent, head) >= 4.6 else paper
    return {
        "name": name,
        "mode": mode,
        "outer": mix(ink, black, 0.45),
        "card": bg,
        "head": head,
        "accent": accent,
        "accent2": accent2,
        "text": text,
        "muted": muted,
        "pill_bg": pill_bg,
        "panel": panel,
        "pill_text": pill_text,
        "badge": accent2,
        "badge_text": badge_text,
        "badge_ring": mix(accent2, bg, 0.8),
        "bar": bar,
        "bar_text": bar_text,
        "caption_bg": mix(ink, black, 0.2) if mode == "light" else mix(paper, ink, 0.9),
        "caption_text": paper,
        "caption_hot": accent if mode == "dark" else reach(accent, paper, mix(ink, black, 0.2), 4.6)[0],
    }


def check(t: dict) -> list[str]:
    """Contrast problems in a theme (empty list means every pairing is readable)."""
    pairs = [
        ("headline", t["head"], t["card"], 7.0),
        ("accent words", t["accent"], t["card"], 3.0),
        ("body text", t["text"], t["card"], 7.0),
        ("source line", t["muted"], t["card"], 4.5),
        ("pill", t["pill_text"], t["pill_bg"], 4.5),
        ("badge", t["badge_text"], t["badge"], 3.0),
        ("bar", t["bar_text"], t["bar"], 4.5),
        ("captions", t["caption_text"], t["caption_bg"], 4.5),
    ]
    return [f"{label} {contrast(a, b):.1f}" for label, a, b, need in pairs if contrast(a, b) < need]


def choose(recent: list[tuple[str, str]]) -> tuple[str, str]:
    """Next palette and mode: the least recently used palette, and the opposite mode to last time."""
    used = [p for p, _ in recent]
    fresh = [p for p in PALETTES if p not in used]
    if fresh:
        name = fresh[0]
    else:
        # All used: take the one used longest ago.
        name = max(PALETTES, key=lambda p: used.index(p) if p in used else 10**6)
    last_mode = recent[0][1] if recent else "dark"
    return name, "light" if last_mode == "dark" else "dark"
