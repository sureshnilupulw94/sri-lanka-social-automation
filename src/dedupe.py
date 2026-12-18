"""Spot the same story told by different outlets, so it isn't posted twice."""

import re
from difflib import SequenceMatcher

STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "its", "it's", "is", "are", "was",
    "be", "by", "at", "as", "from", "that", "this", "new", "now", "after", "over", "into", "than", "how",
    "why", "what", "will", "can", "says", "said", "report", "reports", "about", "just", "more", "has", "have",
}


def _words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2 and w not in STOP}


def same_story(a: str, b: str) -> bool:
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    overlap = len(wa & wb) / min(len(wa), len(wb))
    return overlap >= 0.6 or SequenceMatcher(None, a.lower(), b.lower()).ratio() >= 0.75


def drop_repeats(items: list[dict], posted_titles: list[str], key: str = "title") -> list[dict]:
    """Remove items that look like a story already posted (or one already earlier in the list)."""
    kept: list[dict] = []
    for item in items:
        title = item.get(key) or ""
        if any(same_story(title, t) for t in posted_titles):
            continue
        if any(same_story(title, k.get(key) or "") for k in kept):
            continue
        kept.append(item)
    return kept
