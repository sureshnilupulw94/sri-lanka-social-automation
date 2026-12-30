"""Tips bot: 12 AI tips a day. A hook card for the eye (src/tipcard.py), the value in the caption: how to do
something with an AI tool, in 3-5 steps, with the tools and resources named.

Where a tip comes from (alternating):
  - official docs and changelogs of popular AI tools, read from their GitHub repos (TIP_DOCS)
  - today's tool candidates from the feature bot's sources, with their README
  - for "N free tools" tips, a GitHub search on one topic (src/roundup.py)
Every step is checked against those facts (src/factcheck.py) before posting. Run by .github/workflows/tips.yml.
"""

import json
import os
import random
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import ghfacts, hookbook
from .brand import PALETTES, theme
from .config import env
from .dedupe import same_story

PLATFORM = "ai_tips"
BOT = "tips"
TOPIC_TAG = "AI Threads"

# (tool, repo, file in the repo). Official, stable, readable as plain text.
TIP_DOCS = [
    ("Claude Code", "anthropics/claude-code", "README.md"),
    ("Claude Code", "anthropics/claude-code", "CHANGELOG.md"),
    ("OpenAI Codex CLI", "openai/codex", "README.md"),
    ("Gemini CLI", "google-gemini/gemini-cli", "README.md"),
    ("Ollama", "ollama/ollama", "README.md"),
    ("Ollama", "ollama/ollama", "docs/faq.md"),
    ("Open WebUI", "open-webui/open-webui", "README.md"),
    ("n8n", "n8n-io/n8n", "README.md"),
    ("Aider", "Aider-AI/aider", "README.md"),
    ("Cline", "cline/cline", "README.md"),
    ("Continue", "continuedev/continue", "README.md"),
    ("ComfyUI", "comfyanonymous/ComfyUI", "README.md"),
    ("whisper.cpp", "ggml-org/whisper.cpp", "README.md"),
    ("llama.cpp", "ggml-org/llama.cpp", "README.md"),
] + [("Prompt Engineering Guide", "dair-ai/Prompt-Engineering-Guide", f"pages/{page}.en.mdx") for page in (
    "techniques/cot", "techniques/fewshot", "techniques/zeroshot", "techniques/tot", "techniques/react",
    "techniques/consistency", "techniques/prompt_chaining", "techniques/knowledge", "introduction/tips",
    "introduction/examples")]

SHAPES = {
    "how_to": ("How to [result] with [tool], in 3 steps.", ("outcome", "problem_first", "save_you_from"), "solid"),
    "stop_doing": ("Stop doing X. Do Y instead, and why.", ("problem_first", "save_you_from", "outcome"), "solid"),
    "n_free_tools": ("[N] free tools for [job], one line each.", ("list_promise", "free_alternative"), "ai_bg"),
    "prompt_of_the_day": ("Prompt of the day: the full prompt, ready to copy.", ("outcome", "problem_first"), "terminal"),
    "hidden_setting": ("The setting, flag or shortcut most people miss in [tool].", ("save_you_from", "outcome", "small_but_mighty"), "terminal"),
}

PROMPT = """You write one AI tip for Threads for @suresh4rl, an AI enthusiast. The tip must be practical and
true: use ONLY the facts below (never invent features, flags, commands, prices or numbers).
Voice: first person, plain, specific, no hype, no hashtags, at most one emoji. Never ask people to follow,
like or repost (the bot adds that line).

Tool or topic: {tool}
Tip shape: {shape}
{hook_rule}
Rules for the steps: each step is something the reader can do right now (a command to run, a setting to change,
words to type, a file to add). Never "open the docs", "read the guide", "check the README", "select the technique"
or where the tool was found. Teach the trick itself, so someone who never clicks the link still learns it.
For a prompt tip, put the full ready-to-copy prompt in "terminal" and use the steps for when and how to use it.
Facts:
{facts}

Reply with JSON only:
{{"headline": "3-7 words for the card, the hook in short (e.g. 'Stop pasting files into the chat')",
 "accent": "one word from the headline to colour",
 "hook": "first line of the post, under 90 characters",
 "steps": ["3-5 numbered steps or items, each under 80 characters, naming the tool or command"],
 "resources": "tools or docs used, under 80 characters, e.g. 'Claude Code docs, CLAUDE.md'",
 "terminal": "for a prompt or command tip: the exact prompt or command, under 160 characters; else empty",
 "question": "one short specific question, or empty",
 "bg": "for the background picture: an abstract scene that fits the tip, no text, no people, under 20 words"}}"""

BANNED = re.compile(r"(follow|like and|repost|game[- ]?changer|revolutionary|mind-blowing|you won't believe|plot twist|#\w)", re.I)


def _raw(repo: str, path: str) -> str:
    import requests

    try:
        r = requests.get(f"https://raw.githubusercontent.com/{repo}/HEAD/{path}", timeout=25)
        return r.text if r.ok else ""
    except Exception:
        return ""


def _clean(md: str, limit: int = 5000) -> str:
    md = re.sub(r"<[^>]+>", " ", md)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()[:limit]


def _changelog_slice(md: str) -> str:
    """The newest few entries of a changelog, not the whole history."""
    parts = re.split(r"\n(?=##\s)", md)
    return "\n".join(parts[:4])


def tip_count(db) -> int:
    if not db:
        return 100
    result = db.table("content_items").select("id", count="exact").eq("source_platform", PLATFORM).execute()
    return result.count or 0


def recent_tips(db, days: int = 30) -> list[dict]:
    if not db:
        return []
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    result = (db.table("content_items").select("source_id, processed_text, buffer_result, created_at")
              .eq("source_platform", PLATFORM).gte("created_at", since).order("created_at", desc=True).limit(500).execute())
    return result.data or []


def pick_subject(db, number: int, shape: str, recent: list[dict]) -> dict | None:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    used_today: dict[str, int] = {}
    for r in recent:
        if (r.get("created_at") or "").startswith(today):
            tool = (r.get("buffer_result") or {}).get("tool", "")
            used_today[tool] = used_today.get(tool, 0) + 1
    recent_docs = [(r.get("buffer_result") or {}).get("doc", "") for r in recent[:6]]

    if shape == "n_free_tools":
        from .roundup import TOPICS, candidates

        topic = random.choice(list(TOPICS))
        repos = candidates(topic)[:4]
        if len(repos) >= 3:
            facts = "\n".join(f"- {r['full_name']}: {r['description'][:140]} ({ghfacts.short(r['stars'])} GitHub stars, "
                              f"{r['licence']} licence)" for r in repos)
            return {"tool": topic, "facts": f"Free open-source repos for {topic}:\n{facts}",
                    "link": repos[0]["url"], "doc": f"topic:{topic}"}

    if number % 3 != 0 or shape in ("prompt_of_the_day",):  # two in three tips come from well-known tools' docs
        docs = [d for d in TIP_DOCS if used_today.get(d[0], 0) < 2 and f"{d[1]}/{d[2]}" not in recent_docs]
        if shape == "prompt_of_the_day":
            docs = [d for d in docs if "rompt" in d[0]] or docs
        random.shuffle(docs)
        for tool, repo, path in docs:
            text = _raw(repo, path)
            if path.startswith("CHANGELOG"):
                text = _changelog_slice(text)
            if len(text) > 600:
                return {"tool": tool, "facts": f"Name: {tool}\nOfficial docs ({repo}/{path}):\n{_clean(text)}",
                        "link": f"https://github.com/{repo}", "doc": f"{repo}/{path}"}

    from .tools_sources import details, gather

    try:
        pool = [c for c in gather() if ghfacts.repo_of(c["url"]) and used_today.get(c["name"], 0) < 2
                and c["source"] != "Hugging Face Daily Papers"]  # research code makes poor everyday tips
    except Exception as error:
        print(f"Tool sources failed: {str(error)[:150]}")
        pool = []
    random.shuffle(pool)
    for item in pool[:10]:
        gh = ghfacts.facts(ghfacts.repo_of(item["url"]))
        if not gh or gh["stars"] < 2000 or gh["archived"]:  # tips are about tools people already use
            continue
        facts = details(item)
        if len(facts) > 800:
            return {"tool": item["name"].split("/")[-1], "facts": ghfacts.facts_text(gh) + "\n\n" + facts,
                    "link": item["url"], "doc": item["url"]}
    return None


def write(subject: dict, shape: str, hook: str) -> dict | None:
    from . import ai, factcheck
    from .llm import gemini_chat

    pattern = SHAPES[shape][0]
    feedback = ""
    for attempt in range(2):
        try:
            answer = gemini_chat(env("GEMINI_API_KEY"), ai.SYSTEM,
                                 PROMPT.format(tool=subject["tool"], shape=pattern, hook_rule=hookbook.rule(hook),
                                               facts=subject["facts"][:6000]) + feedback,
                                 900, stages=("lite", "backup", "gemma"))
            data = json.loads(re.search(r"\{.*\}", answer, re.DOTALL).group(0))
        except Exception as error:
            print(f"Tip writer failed: {str(error)[:200]}")
            return None
        problems = check(data, subject["facts"], shape)
        if not problems:
            draft = "\n".join([data["hook"], *data["steps"], data.get("terminal", ""), data.get("question", "")])
            wrong = factcheck.review(draft, subject["facts"], f"{subject['tool']} AI tip", env("GEMINI_API_KEY"))
            if not wrong:
                return data
            problems = [f'"{s}" is not supported by the facts ({r})' for s, r in wrong]
        print(f"Tip draft {attempt + 1} failed: {'; '.join(problems)}")
        feedback = "\n\nYour previous answer had these problems, fix them: " + "; ".join(problems)
    return None


def check(data, facts: str, shape: str = "") -> list[str]:
    if not isinstance(data, dict):
        return ["not valid JSON"]
    problems = []
    if shape in ("prompt_of_the_day", "hidden_setting") and len(str(data.get("terminal") or "").strip()) < 25:
        problems.append('put the exact, ready-to-copy prompt or command in "terminal"')
    steps = [str(s).strip() for s in (data.get("steps") or []) if str(s).strip()]
    if not data.get("hook") or not data.get("headline") or len(steps) < 3:
        problems.append("hook, headline and 3-5 steps are required")
    if len(str(data.get("hook", ""))) > 100:
        problems.append("hook over 90 characters")
    if len(str(data.get("headline", "")).split()) > 8:
        problems.append("headline over 7 words")
    text = json.dumps({k: data.get(k) for k in ("headline", "hook", "steps", "resources", "terminal", "question")})
    if BANNED.search(text):
        problems.append(f"banned phrase: {BANNED.search(text).group(0)}")
    norm = lambda x: x.lstrip("0") or "0"
    fact_numbers = {norm(n) for n in re.findall(r"\d+(?:\.\d+)?", facts.replace(",", ""))}
    for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")):
        if norm(n) not in fact_numbers and norm(n) not in {"0", "1", "2", "3", "4", "5"}:
            problems.append(f"the number {n} is not in the facts")
            break
    data["steps"] = steps[:5]
    return problems


def caption(data: dict, number: int, link: str, line: str, shape: str = "", teaser: str = "") -> str:
    """With a teaser, the full tip lives in the snippet reply: the caption keeps the hook, a two-step summary
    and the teaser pointing down to it."""
    show_code = shape in ("prompt_of_the_day", "hidden_setting") and data.get("terminal") and not teaser

    def build(k: int, with_question: bool, with_resources: bool) -> str:
        clean = [re.sub(r"^[0-9]+[.)]\s*", "", x) for x in data["steps"][:k]]
        steps = "\n".join(f"{i}. {x}" for i, x in enumerate(clean, 1))
        parts = [data["hook"].strip()]
        if show_code:
            parts.append(("Copy this prompt:\n" if shape == "prompt_of_the_day" else "Try this:\n") + str(data["terminal"]).strip())
        parts.append(steps)
        if with_resources and data.get("resources"):
            parts.append(f"Resources: {str(data['resources']).strip()}")
        if with_question and data.get("question") and not teaser:
            parts.append(str(data["question"]).strip())
        if teaser:
            parts.append(f"{teaser.rstrip('.').strip()} \u2193")
        parts.append(line)
        return "\n\n".join(parts) + f"\n\n{link}"

    plan = ((5, True, True), (5, False, True), (4, False, True), (4, False, False), (3, False, False), (2, False, False))
    if teaser:
        plan = ((2, False, False), (1, False, False))
    for k, q, r in plan:
        text = build(min(k, len(data["steps"])), q, r)
        if len(text) <= 498:
            return text
    return text[:498]


def background(prompt: str):
    from .images import cloudflare, pollinations

    full = f"{prompt}. Abstract, cinematic lighting, soft gradients, high detail. No text, no letters, no logos, no people."
    for name, fn in (("Pollinations", pollinations), ("Cloudflare FLUX", cloudflare)):
        try:
            found = fn(full)
            if found and found.get("image") is not None:
                print(f"Background from {name}")
                return found["image"]
        except Exception as error:
            print(f"{name} background failed: {str(error)[:150]}")
    return None


def run(db, supabase_url: str) -> str:
    from .hooks import follow_line
    from .storage import upload
    from .supabase_db import insert_content, recent_post_details
    from .tipcard import STYLES, draw_tip

    dry_run = env("DRY_RUN", "false").lower() in ("1", "true", "yes")
    number = tip_count(db) + 1
    recent = recent_tips(db)
    forced = env("TIP_SHAPE", "auto")
    recent_shapes = [(r.get("buffer_result") or {}).get("shape", "") for r in recent[:3]]
    shape = forced if forced in SHAPES else random.choice([s for s in SHAPES if s not in recent_shapes] or list(SHAPES))
    allowed = SHAPES[shape][1]
    hook = hookbook.pick([(r.get("buffer_result") or {}).get("hook", "") for r in recent], allowed)
    print(f"AI tip #{number}: shape {shape}, hook {hook}{' (dry run)' if dry_run else ''}")

    for _ in range(3):
        subject = pick_subject(db, number, shape, recent)
        if not subject:
            continue
        print(f"Subject: {subject['tool']} ({subject['doc']})")
        data = write(subject, shape, hook)
        if not data:
            continue
        old_hooks = [((r.get("processed_text") or "").splitlines() or [""])[0] for r in recent]
        if any(same_story(data["hook"], h) for h in old_hooks):
            print("Too close to a tip posted in the last 30 days; trying another subject.")
            continue
        break
    else:
        return "nothing_posted"

    style = env("TIP_STYLE", "auto")
    if style not in STYLES:
        style = SHAPES[shape][2] if random.random() < 0.6 else random.choice(STYLES)
    if style == "terminal" and not data.get("terminal"):
        style = "solid"
    palette = random.choice(list(PALETTES))
    t = theme(palette, "light" if style == "solid" and random.random() < 0.5 else "dark")
    picture = background(data.get("bg") or subject["tool"]) if style == "ai_bg" else None
    if style == "ai_bg" and picture is None:
        style = "solid"
    im = draw_tip(style, t, number, subject["tool"], data["headline"], data.get("accent", ""), data.get("terminal", ""), picture)

    texts = [r.get("processed_text") or "" for r in recent_post_details(db, 15)] if db else []
    line = follow_line("tip", texts, data["hook"], number)
    text = caption(data, number, subject["link"], line, shape)
    from . import snippet as snippets
    snip = None
    if snippets.wanted(dry_run):
        tip_facts = (f"The tip as written: {json.dumps({k: data.get(k) for k in ('hook', 'steps', 'terminal', 'resources')})}"
                     f"\n\nSource ({subject['tool']}, {subject['doc']}):\n{subject['facts'][:6000]}")
        snip = snippets.write("tip", text, tip_facts, f"{subject['tool']} AI tip", texts)
        if snip:
            text = caption(data, number, subject["link"], line, shape, teaser=snip["teaser"])
            print(f"Snippet:\n{snip['attachment']['plaintext']}\n")
    print(f"Style {style}, palette {palette}. Post text:\n{text}\n")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    folder = "dryrun" if dry_run else "cards"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tip.png"
        im.save(path)
        media = upload(db, supabase_url, f"{folder}/{stamp}-tip-{number}.png", path.read_bytes(), "image/png")
    print(f"Media: {media}")
    from .threads_api import publish_media
    from .token_store import stored_threads_token

    token = stored_threads_token(db, env("THREADS_ACCESS_TOKEN", required=True))
    user_id = env("THREADS_USER_ID", required=True)
    if dry_run:
        if snip:
            snippets.validate(token, user_id, {**snip["attachment"], "link_attachment_url": subject["link"]})
        print("DRY RUN: not publishing and not saving.")
        return "dry_run"
    result = publish_media(token, user_id, text, image_url=media, topic_tag=TOPIC_TAG, made_with_ai=picture is not None)
    reply_id = snippets.publish(token, user_id, result.get("id"), snip, link=subject["link"]) if snip else None
    slug = re.sub(r"[^a-z0-9]+", "-", subject["tool"].lower()).strip("-")[:30]
    insert_content(db, {
        "source_platform": PLATFORM, "source_id": f"tip:{number}:{slug}", "source_text": f"{subject['tool']}\n{subject['link']}",
        "target_platform": "threads", "processed_text": text, "status": "posted",
        "buffer_result": {"threads_post_id": result.get("id"), "kind": "tip", "shape": shape, "style": style, "hook": hook,
                          "tool": subject["tool"], "doc": subject["doc"], "media": media, "number": number,
                          "snippet": bool(reply_id), "snippet_id": reply_id, "teaser": (snip or {}).get("teaser")},
    })
    print(f"Published to Threads: {result.get('id')} (AI tip #{number})")
    return f"posted_tip_{style}"


def main() -> None:
    from . import llm
    from .supabase_db import get_client, log_run

    url = env("SUPABASE_URL", required=True)
    db = get_client(url, env("SUPABASE_SERVICE_ROLE_KEY", required=True))
    try:
        outcome = run(db, url)
    except Exception as error:
        log_run(db, BOT, "error", str(error))
        raise
    log_run(db, BOT, outcome, f"writer {llm.LAST_WRITER}" if llm.LAST_WRITER else "")


if __name__ == "__main__":
    main()
