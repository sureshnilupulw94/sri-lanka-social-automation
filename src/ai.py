import random
import re
from pathlib import Path

import requests

from . import llm
from .llm import gemini_chat

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM = """You write short, natural social-media text.
Be casual and concise. Do not invent facts. Do not argue.
For a rewrite, preserve the meaning but make it original and suitable for the destination platform.
For a reply, answer questions directly and sound human, not corporate.
Skip spam, harassment, politics, sexual content, unsafe requests, or anything uncertain.
Read AI words in their AI sense: a "token" is a unit of text a model reads or writes (never cryptocurrency
unless the facts say crypto), and "model", "agent", "weights" and "context" mean the AI things.
Return only the requested text or SKIP."""

BRIEF_PATH = Path(__file__).resolve().parent.parent / "brief.md"

PICK_PROMPT = """You run the Threads account described in the brief below.

=== BRIEF ===
{brief}
=== END BRIEF ===

Candidate AI news stories (newest first):
{candidates}

Already posted recently (do NOT pick another story about the same news):
{recent}

Step 1: choose the ONE candidate most worth posting for people who follow AI, following the brief.
Skip clickbait, ads, press-release fluff, stock tips, politics, anything not really about AI, and big
capability claims that only an aggregator reports.
Step 2: write the post using this format from the brief: {post_format}
Follow the brief's "Every post must" and "Never" lists. Keep the post under 320 characters before the credit line (the bot adds a follow line and the link).
{question_rule}
Recent posts started like this. Do NOT start the same way or reuse their structure:
{openings}
End with: via {{source of the story you picked}}

Reply in exactly this format:
PICK: <number>
IMAGE: <3 to 6 plain words describing a stock photo that fits the story; no brand, product or people's names>
CARD: <a 4 to 9 word headline for the image card, in your own words, no clickbait>
POST:
<the post text, line breaks allowed>

If none of the candidates are worth posting, reply with just: SKIP"""


OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
FALLBACK_MODELS_TO_TRY = 6
FREE_ROUTER = "openrouter/free"  # OpenRouter picks whichever free model is available


def chat(
    api_key: str,
    model: str,
    user_prompt: str,
    max_tokens: int = 300,
    gemini_key: str = "",
    use_openrouter: bool = True,
) -> str:
    """Call the chosen model; if it is busy or gone, fall back to other free models.

    With a Google AI key (GEMINI_API_KEY), Google's free Gemma models are the last fallback,
    so a busy OpenRouter no longer means a missed post.
    """
    errors = []
    # Flash-Lite, Cloudflare and OVHcloud first; they answer far more reliably than the free routers.
    try:
        return gemini_chat(gemini_key, SYSTEM, user_prompt, max(max_tokens, 1200), stages=("lite", "backup"))
    except RuntimeError as error:
        errors.append(str(error)[:400])
    chain: list[str] = []
    if use_openrouter and api_key:
        # Failed calls count toward OpenRouter's daily free quota, so keep the chain short:
        # your chosen model, then OpenRouter's own free-model router, then (only without a
        # Google key) two more free models.
        chain = [model] + [m for m in [FREE_ROUTER] if m != model]
        if not gemini_key:
            chain += [m for m in _free_fallbacks(model) if m not in chain][:2]
    for candidate in chain:
        try:
            text = _chat_once(api_key, candidate, user_prompt, max_tokens)
            if candidate != model:
                print(f"Used fallback model: {candidate}")
            llm.LAST_WRITER = f"openrouter/{candidate}"
            return text
        except RuntimeError as error:
            errors.append(f"{candidate}: {str(error)[:200]}")
            print(f"Model failed, trying another: {candidate}")
    if gemini_key:
        try:
            print("Trying Google AI (free Gemma models)...")
            return gemini_chat(gemini_key, SYSTEM, user_prompt, max(max_tokens, 1200), stages=("gemma",))
        except RuntimeError as error:
            errors.append(str(error)[:400])
    raise RuntimeError("All AI models failed:\n" + "\n".join(errors))


def _chat_once(api_key: str, model: str, user_prompt: str, max_tokens: int) -> str:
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
        # Room for "thinking" models, which use tokens on reasoning before the answer.
        "max_tokens": max(max_tokens, 1500),
        "reasoning": {"effort": "low", "exclude": True},
    }
    response = requests.post(OPENROUTER_URL, headers=headers, json=payload, timeout=90)
    if not response.ok:
        raise RuntimeError(f"OpenRouter error {response.status_code}: {response.text[:300]}")
    data = response.json()
    if not data.get("choices"):
        raise RuntimeError(f"OpenRouter returned no answer: {str(data)[:300]}")
    text = (data["choices"][0]["message"].get("content") or "").strip()
    if not text:
        raise RuntimeError("OpenRouter returned an empty answer")
    return text


def _free_fallbacks(current: str) -> list[str]:
    """Ask OpenRouter which free text models exist right now, largest context first."""
    try:
        response = requests.get(OPENROUTER_MODELS_URL, timeout=30)
        response.raise_for_status()
        models = response.json().get("data", [])
    except Exception as error:
        print(f"Could not list fallback models: {error}")
        return []
    free = []
    for m in models:
        pricing = m.get("pricing") or {}
        modality = (m.get("architecture") or {}).get("output_modalities") or ["text"]
        params = m.get("supported_parameters") or []
        if (
            m.get("id", "").endswith(":free")
            and m["id"] != current
            and str(pricing.get("prompt", "1")) in ("0", "0.0")
            and str(pricing.get("completion", "1")) in ("0", "0.0")
            and modality == ["text"]
            and "toolcall" not in m["id"]
            and (not params or "max_tokens" in params)
        ):
            free.append(m)
    # Plain chat models first (they answer directly), then reasoning models; bigger context first.
    free.sort(
        key=lambda m: ("reasoning" in (m.get("supported_parameters") or []), -(m.get("context_length") or 0))
    )
    return [m["id"] for m in free[:FALLBACK_MODELS_TO_TRY]]


def free_requests_left(api_key: str) -> int | None:
    """How many free-model requests OpenRouter still allows today (None if unknown)."""
    try:
        response = requests.get(
            "https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {api_key}"}, timeout=30
        )
        response.raise_for_status()
        body = response.json()
        info = (body.get("data") or body).get("free_model_daily_requests") or {}
        remaining = info.get("remaining")
        return int(remaining) if remaining is not None else None
    except Exception as error:
        print(f"Could not check OpenRouter quota: {error}")
        return None


def rewrite(api_key: str, model: str, text: str, target: str) -> str:
    return chat(api_key, model, f"Rewrite this for {target}. Keep it concise.\n\n{text}")


def load_brief() -> str:
    try:
        return BRIEF_PATH.read_text(encoding="utf-8")
    except OSError:
        return "Casual, curious AI-news account. Only use facts from the headline. No hashtags."


BANNED_NEWS = re.compile(
    r"(plot twist|translation:|^meanwhile|what happened|why it matters|hot take|game[- ]?changer|buckle up|"
    r"let that sink in|here's the thing|revolutionary|\bdelve|follow @|@suresh4rl)",
    re.IGNORECASE | re.MULTILINE,
)


def format_name(post_format: str) -> str:
    return post_format.split(":")[0].strip("* ").strip()


def pick_format(brief: str, avoid: str = "") -> str:
    """Choose one bullet from the brief's formats section at random, never the same as last time."""
    formats, inside = [], False
    for line in brief.splitlines():
        if line.startswith("## "):
            inside = line.lower().startswith(("## post formats", "## formats"))
            continue
        if inside and line.lstrip().startswith("- "):
            formats.append(line.strip()[2:])
    choices = [f for f in formats if format_name(f) != avoid] or formats
    return random.choice(choices) if choices else "Take first: your opinion, the fact, then a question."


def pick_and_write(
    api_key: str,
    model: str,
    candidates: list[dict],
    recent_titles: list[str],
    gemini_key: str = "",
    use_openrouter: bool = True,
    openings: list[str] | None = None,
    last_format: str = "",
) -> tuple[int, str, str, str, str] | None:
    """Choose a story and draft the post. Returns (index, post, format name, image query, card headline) or None."""
    brief = load_brief()
    post_format = pick_format(brief, avoid=last_format)
    print(f"Format this run: {format_name(post_format)}")
    listing = "\n".join(f"{n}. {c['title']} ({c['source']})" for n, c in enumerate(candidates, 1))
    recent = "\n".join(f"- {t}" for t in recent_titles) or "- (nothing yet)"
    # About half the posts end paragraph 2 with a question, because replies are the weakest number.
    question_rule = (
        "End paragraph 2 with one short, specific question readers can answer in a few words."
        if random.random() < 0.5
        else "Do not end with a question this time."
    )
    opening_list = "\n".join(f"- {o}" for o in (openings or [])[:10]) or "- (none yet)"
    prompt = PICK_PROMPT.format(
        brief=brief, candidates=listing, recent=recent, post_format=post_format,
        question_rule=question_rule, openings=opening_list,
    )
    for attempt in range(2):
        answer = chat(api_key, model, prompt, max_tokens=600, gemini_key=gemini_key, use_openrouter=use_openrouter)
        result = parse_pick(answer, len(candidates))
        if result is None:
            return None
        banned = BANNED_NEWS.search(result[1])
        if banned:
            print(f"Draft used a banned phrase ({banned.group(0)!r}); asking for a rewrite.")
            prompt += f"\n\nYour last draft used the banned phrase \"{banned.group(0)}\". Write it again without it."
            continue
        from . import factcheck  # here, not at the top: factcheck imports this module

        story = candidates[result[0]]
        problems = factcheck.review(result[1], f"Headline: {story['title']}\nPublisher: {story['source']}",
                                    story["title"], gemini_key)
        if not problems:
            return result[0], result[1], format_name(post_format), result[2], result[3]
        if attempt == 0:
            listed = "; ".join(f'"{s}" ({r})' for s, r in problems)
            prompt += (f"\n\nA fact check found these sentences unsupported by the facts: {listed}. "
                       "Write the post again without them, using only facts from the headline.")
            continue
        text = factcheck.drop_sentences(result[1], problems)
        if len(text) < 60:
            print("Fact check removed too much; skipping this run.")
            return None
        print("Posting with the unsupported sentences removed.")
        return result[0], text, format_name(post_format), result[2], result[3]
    return None


def parse_pick(answer: str, count: int) -> tuple[int, str, str, str] | None:
    if not answer or answer.strip().upper().startswith("SKIP"):
        return None
    pick = re.search(r"PICK:\s*(\d+)", answer, re.IGNORECASE)
    post = re.search(r"POST:\s*(.+?)(?:\n\s*FOLLOW:|\Z)", answer, re.IGNORECASE | re.DOTALL)
    image = re.search(r"^\s*IMAGE:\s*(.+)$", answer, re.IGNORECASE | re.MULTILINE)
    card = re.search(r"^\s*CARD:\s*(.+)$", answer, re.IGNORECASE | re.MULTILINE)
    if not pick or not post:
        return None
    index = int(pick.group(1)) - 1
    text = post.group(1).strip().strip('"').strip()
    text = re.sub(r"^\s*(IMAGE|CARD):.*$", "", text, flags=re.IGNORECASE | re.MULTILINE).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if not (0 <= index < count) or len(text) < 20:
        return None
    clean = lambda m: m.group(1).strip().strip('"').strip()[:90] if m else ""
    return index, text, clean(image), clean(card)
