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


OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
FALLBACK_MODELS_TO_TRY = 6
FREE_ROUTER = "openrouter/free"  # OpenRouter picks whichever free model is available


def chat(api_key: str, model: str, user_prompt: str, max_tokens: int = 300) -> str:
    """Call the chosen model; if it is busy or gone, fall back to other free models."""
    errors = []
    # Failed calls count toward OpenRouter's daily free quota, so keep the chain short:
    # your chosen model, then OpenRouter's own free-model router, then two more free models.
    chain = [model] + [m for m in [FREE_ROUTER] if m != model]
    chain += [m for m in _free_fallbacks(model) if m not in chain][:2]
    for candidate in chain:
        try:
            text = _chat_once(api_key, candidate, user_prompt, max_tokens)
            if candidate != model:
                print(f"Used fallback model: {candidate}")
            return text
        except RuntimeError as error:
            errors.append(f"{candidate}: {str(error)[:200]}")
            print(f"Model failed, trying another: {candidate}")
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
