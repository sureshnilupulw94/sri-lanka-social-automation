import re

import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM = """You write short, natural social-media text.
Be casual and concise. Do not invent facts. Do not argue.
For a rewrite, preserve the meaning but make it original and suitable for the destination platform.
For a reply, answer questions directly and sound human, not corporate.
Skip spam, harassment, politics, sexual content, unsafe requests, or anything uncertain.
Return only the requested text or SKIP."""

PICK_PROMPT = """You run a Threads account that shares the most interesting AI news.

Candidate stories (newest first):
{candidates}

Already posted recently (do NOT pick another story about the same news):
{recent}

Choose the ONE candidate that is most newsworthy and interesting for people who follow AI.
Skip clickbait, ads, press-release fluff, stock tips, politics, and anything not really about AI.
Then write a Threads post about it:
- In your own words, 1-3 short sentences, under 400 characters.
- Say why it matters or add a quick take. Only use facts from the headline.
- Casual, human tone. No hashtags, no emojis at the start, no links (the link is attached separately).
- End with "(via {{source}})" using the story's source name.

Reply in exactly this format:
PICK: <number>
POST: <the post text>

If none of the candidates are worth posting, reply with just: SKIP"""


def chat(api_key: str, model: str, user_prompt: str, max_tokens: int = 300) -> str:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "max_tokens": max_tokens,
    }
    response = requests.post(OPENROUTER_URL, headers=headers, json=payload, timeout=60)
    if not response.ok:
        raise RuntimeError(f"OpenRouter error {response.status_code}: {response.text[:500]}")
    return (response.json()["choices"][0]["message"]["content"] or "").strip()


def rewrite(api_key: str, model: str, text: str, target: str) -> str:
    return chat(api_key, model, f"Rewrite this for {target}. Keep it concise.\n\n{text}")


def pick_and_write(api_key: str, model: str, candidates: list[dict], recent_titles: list[str]) -> tuple[int, str] | None:
    """Ask the model to choose the best story and draft the post. Returns (index, text) or None to skip."""
    listing = "\n".join(f"{n}. {c['title']} ({c['source']})" for n, c in enumerate(candidates, 1))
    recent = "\n".join(f"- {t}" for t in recent_titles) or "- (nothing yet)"
    answer = chat(api_key, model, PICK_PROMPT.format(candidates=listing, recent=recent), max_tokens=350)
    return parse_pick(answer, len(candidates))


def parse_pick(answer: str, count: int) -> tuple[int, str] | None:
    if not answer or answer.strip().upper().startswith("SKIP"):
        return None
    pick = re.search(r"PICK:\s*(\d+)", answer, re.IGNORECASE)
    post = re.search(r"POST:\s*(.+)", answer, re.IGNORECASE | re.DOTALL)
    if not pick or not post:
        return None
    index = int(pick.group(1)) - 1
    text = post.group(1).strip().strip('"').strip()
    if not (0 <= index < count) or len(text) < 20:
        return None
    return index, text
