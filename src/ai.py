import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM = """You write short, natural social-media text.
Be casual and concise. Do not invent facts. Do not argue.
For a rewrite, preserve the meaning but make it original and suitable for the destination platform.
For a reply, answer questions directly and sound human, not corporate.
Skip spam, harassment, politics, sexual content, unsafe requests, or anything uncertain.
Return only the requested text or SKIP."""


def chat(api_key: str, model: str, user_prompt: str) -> str:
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
        "max_tokens": 250,
    }
    response = requests.post(OPENROUTER_URL, headers=headers, json=payload, timeout=60)
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"].strip()


def rewrite(api_key: str, model: str, text: str, target: str) -> str:
    return chat(api_key, model, f"Rewrite this for {target}. Keep it concise.\n\n{text}")
