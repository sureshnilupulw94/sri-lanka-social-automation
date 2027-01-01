"""Snippets: a formatted text attachment in a self-reply under a post (see prompts/snippet_style.md).

The free writers mark up text with **bold**, *italic*, __underline__, ==highlight== and ~~strike~~;
to_attachment() turns that into Threads' plain text plus style ranges, so no model ever counts characters.
Threads only allows text attachments on text-only posts, so the snippet always goes in a reply.
"""

import json
import random
import re
import time

import requests

from .config import env

STYLE_PATH = __import__("pathlib").Path(__file__).resolve().parent.parent / "prompts" / "snippet_style.md"
THREADS_BASE = "https://graph.threads.net/v1.0"
MAX_CHARS = 9500
MAX_URLS = 4  # Threads allows 5 links per post; the snippet's own link takes one
MARKS = (("**", "bold"), ("__", "underline"), ("==", "highlight"), ("~~", "strikethrough"), ("*", "italic"))
OPTIONAL_STYLES = ("underline", "strikethrough")
BANNED = re.compile(r"(you won't believe|read more to|game[- ]?changer|changes? everything|mind-blowing|plot twist|follow @|@suresh4rl|"
                    r"comment (yes|below|\w+ below)|#\w|\bdelve\b)", re.I)
REPLY_LINES = ["The full breakdown:", "Everything in one place:", "The details, for anyone who wants them:",
               "Here's the whole thing:", "Tap to read the full version:", "The longer version:"]
FALLBACK_TEASERS = {
    "news": ["The part nobody's talking about is in the breakdown", "The number that matters is in the full version",
             "What happens next is the interesting bit"],
    "tip": ["The step most people skip is in the full walkthrough", "The exact prompt is in the reply",
            "The common mistake is in the breakdown"],
    "tool": ["The install command and the catch are in the reply", "Who it's really for is in the breakdown"],
    "palette": ["All the hex codes are in the reply, ready to copy"],
}

PROMPT = """You write the snippet for a Threads post by @suresh4rl, an AI enthusiast: a formatted text attachment
shown in the reply under the post. Follow this style guide exactly.

=== STYLE GUIDE ===
{guide}
=== END STYLE GUIDE ===

Layout to use: {kind}
The post it sits under (do not repeat it word for word; go deeper):
<<<
{caption}
>>>

Facts you may use (nothing else):
<<<
{facts}
>>>
{feedback}
Reply in exactly this format:
TEASER: <the teaser line for the caption, under 90 characters, no arrow>
SNIPPET:
<the snippet with marks>"""


def wanted(dry_run: bool = False) -> bool:
    """Half the posts get a snippet for the first weeks, so insights can compare with and without."""
    return dry_run or random.random() < float(env("SNIPPET_SHARE", "0.5") or 0.5)


def guide() -> str:
    try:
        return STYLE_PATH.read_text(encoding="utf-8")
    except OSError:
        return "Bold title, highlighted takeaway, 3-5 sections with bold labels, a closing question in italics."


def _balanced(text: str) -> str:
    """Drop any mark opened but never closed on its line, so one slip doesn't style the rest of the text."""
    lines = []
    for line in text.split("\n"):
        for mark, _ in MARKS[:4]:
            if line.count(mark) % 2:
                line = line.replace(mark, "")
        if re.sub(r"\*\*", "", line).count("*") % 2:
            line = re.sub(r"(?<!\*)\*(?!\*)", "", line)
        lines.append(line)
    return "\n".join(lines)


def tidy(marked: str) -> str:
    text = marked.strip().strip("`").strip()
    text = re.sub(r"^\s*#{1,6}\s*(.+)$", r"**\1**", text, flags=re.M)      # headings -> bold lines
    text = re.sub(r"^(\s*)[*-]\s+", r"\1• ", text, flags=re.M)             # bullet stars -> dots
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)         # [text](url) -> text
    text = re.sub(r"\*{4,}", "", text)
    text = re.sub(r"~{3,}", "~~", text)
    text = re.sub(r"={3,}", "==", text)
    urls = re.findall(r"https?://\S+", text)
    for extra in urls[MAX_URLS:]:
        text = text.replace(extra, "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return _balanced(text)


def to_attachment(marked: str, link: str = "") -> dict:
    """Marked-up text -> {"plaintext", "text_with_styling_info", "link_attachment_url"}."""
    text = tidy(marked)
    plain, styles, active, i = [], [], set(), 0
    while i < len(text):
        for mark, style in MARKS:
            if text.startswith(mark, i):
                active ^= {style}
                i += len(mark)
                break
        else:
            plain.append(text[i])
            styles.append(frozenset(active))
            i += 1
    plaintext = "".join(plain)
    # Trim surrounding whitespace without losing the style positions.
    start = len(plaintext) - len(plaintext.lstrip())
    plaintext, styles = plaintext.strip(), styles[start:start + len(plaintext.strip())]
    plaintext, styles = plaintext[:MAX_CHARS], styles[:MAX_CHARS]
    ranges, run_start = [], 0
    for pos in range(1, len(styles) + 1):
        if pos == len(styles) or styles[pos] != styles[run_start]:
            if styles[run_start]:
                segment = plaintext[run_start:pos]
                lead = len(segment) - len(segment.lstrip())
                trail = len(segment) - len(segment.rstrip())
                if segment.strip():
                    ranges.append({"offset": run_start + lead, "length": pos - run_start - lead - trail,
                                   "styling_info": sorted(styles[run_start])})
            run_start = pos
    att = {"plaintext": plaintext, "text_with_styling_info": ranges}
    if link:
        att["link_attachment_url"] = link
    return att


def parse(answer: str) -> tuple[str, str]:
    teaser = re.search(r"^\s*TEASER:\s*(.+)$", answer, re.I | re.M)
    body = re.search(r"SNIPPET:\s*\n?(.+)", answer, re.I | re.S)
    teaser = re.sub(r"[*_=~]+", "", teaser.group(1)).strip().strip('"').rstrip("↓ ").strip() if teaser else ""
    return teaser[:100], (body.group(1).strip() if body else "")


def problems_with(teaser: str, marked: str, plain: str) -> list[str]:
    found = []
    if not (700 <= len(plain) <= MAX_CHARS):
        found.append(f"the snippet is {len(plain)} characters; it must be 900 to 2,500")
    if "**" not in marked or "==" not in marked:
        found.append("start with a **bold title** and a ==highlighted takeaway==")
    hit = BANNED.search(teaser + "\n" + plain)
    if hit:
        found.append(f"banned phrase: {hit.group(0)}")
    if not teaser or len(teaser) > 100:
        found.append("the teaser line is missing or over 90 characters")
    return found


def write(kind: str, caption: str, facts: str, query: str, recent: list[str] | None = None) -> dict | None:
    """Write, check and fact-check a snippet. Returns {"teaser", "marked", "attachment"} or None."""
    from . import ai, factcheck
    from .llm import gemini_chat

    if len(facts.strip()) < 300:
        print("Snippet skipped: not enough facts to write a full version.")
        return None
    feedback = ""
    key = env("GEMINI_API_KEY")
    for attempt in range(2):
        try:
            answer = gemini_chat(key, ai.SYSTEM, PROMPT.format(guide=guide(), kind=kind, caption=caption.strip(),
                                                               facts=facts.strip()[:7000], feedback=feedback),
                                 1800, stages=("lite", "backup", "gemma"))
        except Exception as error:
            print(f"Snippet writer failed: {str(error)[:200]}")
            return None
        teaser, marked = parse(answer)
        att = to_attachment(marked)
        found = problems_with(teaser, marked, att["plaintext"])
        if not found:
            wrong = factcheck.review(att["plaintext"], facts, query, key)
            found = [f'"{s}" is not supported by the facts ({r})' for s, r in wrong]
        if not found:
            if any(teaser.lower()[:40] in (r or "").lower() for r in (recent or [])):
                teaser = random.choice(FALLBACK_TEASERS.get(kind, FALLBACK_TEASERS["news"]))
            print(f"Snippet ready: {len(att['plaintext'])} characters, {len(att['text_with_styling_info'])} styled ranges. "
                  f"Teaser: {teaser}")
            return {"teaser": teaser, "marked": marked, "attachment": att}
        print(f"Snippet draft {attempt + 1} failed: {'; '.join(found)[:400]}")
        feedback = "\nYour previous answer had these problems, fix them: " + "; ".join(found) + "\n"
    print("Snippet dropped after two tries; the post goes out without one.")
    return None


def add_teaser(text: str, teaser: str, line: str) -> str:
    """Put the teaser (with an arrow) just above the follow line, or above the link if there's no follow line."""
    teaser = f"{teaser.rstrip('.').strip()} ↓"
    if line and line in text:
        return text.replace(line, f"{teaser}\n\n{line}", 1)
    return f"{text.rstrip()}\n\n{teaser}"


def _container(token: str, user_id: str, text: str, att: dict, reply_to: str = "") -> str:
    """Create the text container. Threads often answers a reply made right after its post with a transient
    'retry later' error, so those are retried with growing waits; a real refusal drops the optional styles once."""
    current = att
    for wait in (0, 20, 45, 90):
        time.sleep(wait)
        params = {"media_type": "TEXT", "text": text, "text_attachment": json.dumps(current), "access_token": token}
        if reply_to:
            params["reply_to_id"] = reply_to
        response = requests.post(f"{THREADS_BASE}/{user_id}/threads", params=params, timeout=60)
        if response.ok:
            return response.json()["id"]
        body = response.text
        print(f"Text attachment refused: {body[:300]}")
        if '"is_transient":true' in body.replace(" ", ""):
            continue
        if current is att:
            current = _without_optional(att)
            continue
        break
    raise RuntimeError("Threads refused the text attachment")


def _without_optional(att: dict) -> dict:
    ranges = [{**r, "styling_info": [s for s in r["styling_info"] if s not in OPTIONAL_STYLES]}
              for r in att.get("text_with_styling_info", [])]
    return {**att, "text_with_styling_info": [r for r in ranges if r["styling_info"]]}


def validate(token: str, user_id: str, att: dict) -> bool:
    """Dry runs: have Threads check the attachment with an unpublished container (it expires unused)."""
    try:
        cid = _container(token, user_id, random.choice(REPLY_LINES), att)
        print(f"Threads accepted the snippet (unpublished container {cid}).")
        return True
    except Exception as error:
        print(f"Snippet check failed: {str(error)[:200]}")
        return False


def publish(token: str, user_id: str, post_id: str, snip: dict, link: str = "") -> str | None:
    """Post the snippet as a reply under post_id. Never raises: the main post is already out."""
    from .threads_api import _publish

    att = dict(snip["attachment"])
    if link:
        att["link_attachment_url"] = link
    try:
        time.sleep(30)
        cid = _container(token, user_id, random.choice(REPLY_LINES), att, reply_to=post_id)
        reply = _publish(token, user_id, cid)
        print(f"Snippet reply published: {reply.get('id')}")
        return reply.get("id")
    except Exception as error:
        print(f"Snippet reply failed (the post itself is up): {str(error)[:300]}")
        return None


def article_text(url: str, limit: int = 6000) -> str:
    """The article's main text, for news snippets. '' if the page can't be read (paywall, blocked, no library)."""
    if not url or "news.google.com" in url:
        return ""
    try:
        import trafilatura

        html = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (compatible; suresh4rl-bot/1.0)"}).text
        text = trafilatura.extract(html, include_comments=False, include_tables=False) or ""
        return re.sub(r"\n{3,}", "\n\n", text).strip()[:limit]
    except Exception as error:
        print(f"Article text unavailable: {str(error)[:150]}")
        return ""
