"""The daily "N free repos for X" list carousel (9:15pm Sri Lanka time), like the list posts that do well
in AI Threads: a big-number cover, the repos with their GitHub star counts, a follow slide.

Repos come from a GitHub search per topic (open licence, recently active, sorted by stars) or, for a few
topics, from a well-known "awesome" list. Topics rotate so the same list doesn't come back for weeks.
"""

import json
import os
import random
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

from . import ghfacts
from .brand import choose as choose_theme, theme
from .card import DISPLAY, DISPLAY_SEMI, LEFT, RIGHT, W, _bar, _frame, _pill, fit, follow_slide, font
from .config import env
from .hooks import add_follow_line, follow_line
from .storage import upload
from .supabase_db import insert_content, recent_post_details, recent_posts

PLATFORM = "ai_tools"
BAR = "@suresh4rl · FREE AI REPOS WORTH SAVING"
TOPICS = {
    "running AI models locally": ("topic:local-llm", None),
    "AI coding agents": ("topic:coding-agent", None),
    "building AI agents": ("topic:ai-agents", None),
    "MCP servers": ("topic:mcp-server", "punkpeye/awesome-mcp-servers"),
    "RAG and chat with your docs": ("topic:rag", None),
    "AI speech and voice": ("topic:text-to-speech", None),
    "AI image generation": ("topic:image-generation", None),
    "prompt engineering": ("topic:prompt-engineering", None),
    "LLM security": ("topic:llm-security", None),
    "AI workflow automation": ("topic:workflow-automation topic:ai", None),
    "Claude and agent skills": ("topic:claude-skills", "ComposioHQ/awesome-claude-skills"),
    "self-hosted AI apps": ("topic:self-hosted topic:llm", None),
}
OPEN = {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "GPL-3.0", "AGPL-3.0", "MPL-2.0", "LGPL-3.0", "ISC", "Unlicense"}

PROMPT = """You write a Threads list post for @suresh4rl, an AI enthusiast who shares free AI tools.
Voice: plain, specific, no hype, no hashtags, no emojis. Never ask people to follow, like or repost.

Topic: {topic}
Repos, in order (name - GitHub description):
{repos}

Reply with JSON only:
{{"title": "the promise on the cover, under 44 characters, starting with the number {n}, e.g. '{n} free repos for {topic}'",
 "hook": "first line of the post, under 90 characters, stating the promise; use the list formula: [N] free [things] every [role] should bookmark",
 "uses": ["for each repo in order, what it does in 2-5 plain words, lowercase, from its description"]}}"""


def _awesome(list_repo: str, limit: int = 40) -> list[str]:
    import requests

    try:
        text = requests.get(f"https://raw.githubusercontent.com/{list_repo}/HEAD/README.md", timeout=25).text
    except Exception:
        return []
    names = []
    for match in re.finditer(r"\]\(https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/?\)", text):
        name = match.group(1)
        if name.lower() != list_repo.lower() and name not in names:
            names.append(name)
    return names[:limit]


def candidates(topic: str) -> list[dict]:
    query, awesome = TOPICS[topic]
    since = (datetime.now(timezone.utc) - timedelta(days=120)).strftime("%Y-%m-%d")
    found = ghfacts.search(f"{query} stars:>800 pushed:>{since} archived:false", limit=20)
    if awesome and len(found) < 7:
        for name in _awesome(awesome):
            f = ghfacts.facts(name)
            if f and not f["archived"] and f["stars"] >= 300:
                found.append({"full_name": f["full_name"], "stars": f["stars"], "description": f["description"],
                              "licence": f["licence"], "url": f"https://github.com/{f['full_name']}", "archived": False})
            if len(found) >= 20:
                break
    keep = [r for r in found if r["licence"] in OPEN and r["description"] and not r["archived"]]
    keep.sort(key=lambda r: r["stars"], reverse=True)
    return keep[:7]


def write(topic: str, repos: list[dict]) -> dict:
    from . import ai
    from .llm import gemini_chat

    n = len(repos)
    listing = "\n".join(f"{i}. {r['full_name'].split('/')[-1]} - {r['description'][:150]}" for i, r in enumerate(repos, 1))
    fallback = {"title": f"{n} free repos for {topic}", "hook": f"{n} free repos for {topic}, worth a bookmark.",
                "uses": [" ".join(r["description"].split()[:5]).rstrip(".,").lower() for r in repos]}
    try:
        answer = gemini_chat(env("GEMINI_API_KEY"), ai.SYSTEM, PROMPT.format(topic=topic, repos=listing, n=n), 600,
                             stages=("lite", "backup", "gemma"))
        data = json.loads(re.search(r"\{.*\}", answer, re.DOTALL).group(0))
    except Exception as error:
        print(f"List writer fell back to the repo descriptions: {str(error)[:200]}")
        return fallback
    uses = [str(u).strip().rstrip(".")[:40] for u in (data.get("uses") or [])]
    if len(uses) != n or not data.get("title") or not data.get("hook") or not str(data["title"]).startswith(str(n)):
        print("List writer's answer didn't pass the checks; using the repo descriptions.")
        return fallback
    if re.search(r"follow|game[- ]?changer|revolutionary|#\w", json.dumps(data), re.I):
        return fallback
    fix_ai = lambda x: re.sub(r"\bai\b", "AI", str(x))  # the writer sometimes lowercases AI
    hook = fix_ai(data["hook"])[:110]
    return {"title": fix_ai(data["title"])[:48], "hook": hook[0].upper() + hook[1:], "uses": uses}


def cover(t: dict, n: int, title: str, page: str) -> Image.Image:
    im, d = _frame(t)
    _pill(d, t, "Free repos · Save this", page)
    nf = font(DISPLAY, 420)
    d.text((LEFT - 10, 150), str(n), font=nf, fill=t["accent"])
    rest = re.sub(rf"^{n}\s*", "", title)
    size, lines = fit(d, rest.upper(), DISPLAY, RIGHT - LEFT, 3, 96, 60)
    y = 640
    for line in lines:
        d.text((LEFT, y), line, font=font(DISPLAY, size), fill=t["head"])
        y += int(size * 1.08)
    d.rounded_rectangle((LEFT, y + 30, LEFT + 120, y + 40), 5, fill=t["accent"])
    d.text((LEFT, 1110), "Star counts from GitHub", font=font("Inter-Medium.otf", 26), fill=t["muted"])
    sf = font("Inter-SemiBold.otf", 26)
    d.text((RIGHT - d.textlength("Swipe →", font=sf), 1110), "Swipe →", font=sf, fill=t["accent"])
    _bar(d, t, BAR)
    return im


def list_slide(t: dict, items: list[tuple[int, dict, str]], page: str) -> Image.Image:
    im, d = _frame(t)
    _pill(d, t, "The list", page)
    y = 200
    tight = len(items) > 3  # four cards fit when each is a little shorter
    ph, step = (220, 236) if tight else (270, 300)
    for rank, repo, use in items:
        d.rounded_rectangle((LEFT, y, RIGHT, y + ph), 32, fill=t["panel"])
        d.text((LEFT + 36, y + 30), f"{rank:02d}", font=font(DISPLAY, 64), fill=t["accent"])
        name = repo["full_name"].split("/")[-1]
        size, lines = fit(d, name, DISPLAY, RIGHT - LEFT - 360, 1, 60, 36)
        d.text((LEFT + 150, y + 36), lines[0], font=font(DISPLAY, size), fill=t["head"])
        stars = f"★ {ghfacts.short(repo['stars'])}"
        sf = font("Inter-Bold.otf", 36)
        d.text((RIGHT - 36 - d.textlength(stars, font=sf), y + 50), stars, font=sf, fill=t["accent"])
        uf = font(DISPLAY_SEMI, 38 if tight else 40)
        d.text((LEFT + 150, y + (110 if tight else 125)), use[:34], font=uf, fill=t["text"])
        d.text((LEFT + 150, y + (165 if tight else 190)), f"github.com/{repo['full_name']}"[:46], font=font("Inter-Medium.otf", 26), fill=t["muted"])
        y += step
    _bar(d, t, BAR)
    return im


def caption(hook: str, repos: list[dict], uses: list[str], line: str) -> str:
    def build(k: int) -> str:
        rows = "\n".join(f"{i}. {r['full_name'].split('/')[-1]} ({ghfacts.short(r['stars'])} stars): {u}"
                         for i, (r, u) in enumerate(zip(repos[:k], uses[:k]), 1))
        return f"{hook}\n\n{rows}\n\n{line}"

    k = len(repos)
    while k > 3 and len(build(k)) > 495:
        k -= 1
    return build(k)


def run_list(db, supabase_url: str, dry_run: bool) -> str:
    from .threads_api import publish_carousel
    from .token_store import stored_threads_token

    recent = [(r.get("source_id") or "") for r in recent_posts(db, [PLATFORM], hours=24 * 45, limit=300)] if db else []
    used = {s.split(":", 2)[1] for s in recent if s.startswith("list:")}
    forced = env("LIST_TOPIC")
    topics = [forced] if forced in TOPICS else [t for t in TOPICS if t not in used] or list(TOPICS)
    random.shuffle(topics)
    for topic in topics:
        repos = candidates(topic)
        print(f"List topic '{topic}': {len(repos)} repos")
        if len(repos) >= 5:
            break
    else:
        return "nothing_new"
    words = write(topic, repos)
    palette, mode = choose_theme([])
    t = theme(palette, mode)
    items = [(i, r, u) for i, (r, u) in enumerate(zip(repos, words["uses"]), 1)]
    chunks = [items[:4], items[4:]] if len(items) == 7 else [items[k:k + 3] for k in range(0, len(items), 3)]
    total = 1 + len(chunks) + 1
    page = lambda i: f"{i} / {total}"
    slides = [cover(t, len(repos), words["title"], page(1))]
    for chunk in chunks:
        slides.append(list_slide(t, chunk, page(len(slides) + 1)))
    slides.append(follow_slide(t, "tool", page(len(slides) + 1), head="Save this. One free AI list a day."))
    texts = [r.get("processed_text") or "" for r in recent_post_details(db, 15)] if db else []
    line = follow_line("tool", texts, words["hook"])
    text = caption(words["hook"], repos, words["uses"], line)
    print(f"Theme {palette} ({mode}); post text:\n{text}\n")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    folder = "dryrun" if dry_run else "cards"
    urls = []
    with tempfile.TemporaryDirectory() as tmp:
        for n, im in enumerate(slides, 1):
            path = os.path.join(tmp, f"{n}.png")
            im.save(path)
            urls.append(upload(db, supabase_url, f"{folder}/{stamp}-list-{n}.png", Path(path).read_bytes(), "image/png"))
    for url in urls:
        print(f"Slide: {url}")
    if dry_run:
        print("DRY RUN: not publishing and not saving.")
        return "dry_run"
    token = stored_threads_token(db, env("THREADS_ACCESS_TOKEN", required=True))
    result = publish_carousel(token, env("THREADS_USER_ID", required=True), text, urls, topic_tag="AI Threads")
    week = datetime.now(timezone.utc).strftime("%G-W%V")
    insert_content(db, {
        "source_platform": PLATFORM, "source_id": f"list:{topic}:{week}", "source_text": f"{words['title']}\nlist",
        "target_platform": "threads", "processed_text": text, "status": "posted",
        "buffer_result": {"threads_post_id": result.get("id"), "kind": "list", "media": urls[0], "hook": "list_promise",
                          "topic": topic, "repos": [r["full_name"] for r in repos]},
    })
    print(f"Published to Threads: {result.get('id')} (list: {topic})")
    return "posted_list"
