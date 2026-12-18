"""Google AI Studio (free Gemma / Gemini models) through its OpenAI-compatible endpoint.

Used as the main writer for the feature-posts bot and as the backup writer for the news bot
when OpenRouter's free models are busy. Needs the GEMINI_API_KEY GitHub secret.
"""

import re
import time

import requests

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
_MODELS_CACHE: list[str] | None = None


def _size(model_id: str) -> int:
    match = re.search(r"(\d+)b", model_id)
    return int(match.group(1)) if match else 0


def gemini_models(api_key: str) -> list[str]:
    """Free models worth trying, best first: biggest Gemma 4, then Gemma 3 27B, then Flash-Lite."""
    global _MODELS_CACHE
    if _MODELS_CACHE is not None:
        return _MODELS_CACHE
    ids: list[str] = []
    try:
        response = requests.get(
            f"{GEMINI_BASE}/models", headers={"Authorization": f"Bearer {api_key}"}, timeout=30
        )
        response.raise_for_status()
        ids = [m["id"].replace("models/", "") for m in response.json().get("data", [])]
    except Exception as error:
        print(f"Could not list Google AI models: {str(error)[:200]}")
    gemma4 = sorted([i for i in ids if i.startswith("gemma-4") and i.endswith("-it")], key=_size, reverse=True)
    gemma3 = [i for i in ids if i == "gemma-3-27b-it"]
    lite = sorted([i for i in ids if "flash-lite" in i and "preview" not in i and "tts" not in i], reverse=True)[:1]
    chosen = gemma4[:2] + gemma3 + lite
    if not chosen:
        chosen = ["gemma-3-27b-it", "gemini-flash-lite-latest"]
    _MODELS_CACHE = chosen
    print(f"Google AI models to try: {', '.join(chosen)}")
    return chosen


def gemini_chat(api_key: str, system: str, prompt: str, max_tokens: int = 1200) -> str:
    """Ask Google's free models, trying the next one if a model is busy or answers empty."""
    errors = []
    for model in gemini_models(api_key):
        for attempt in range(2):
            try:
                # Gemma models don't accept a separate system message, so it goes first in the prompt.
                payload = {
                    "model": model,
                    "messages": [{"role": "user", "content": f"{system}\n\n{prompt}"}],
                    "temperature": 0.8,
                    "max_tokens": max_tokens,
                }
                response = requests.post(
                    f"{GEMINI_BASE}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=120,
                )
                if response.status_code in (429, 500, 503) and attempt == 0:
                    time.sleep(8)
                    continue
                if not response.ok:
                    raise RuntimeError(f"error {response.status_code}: {response.text[:200]}")
                choices = response.json().get("choices") or []
                text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
                text = re.sub(r"<thought>.*?</thought>", "", text, flags=re.DOTALL).strip()
                if not text:
                    raise RuntimeError("empty answer")
                print(f"Google AI answered with {model}")
                return text
            except Exception as error:
                errors.append(f"{model}: {str(error)[:200]}")
                print(f"Google AI {model} failed, trying the next model: {str(error)[:200]}")
                break
    raise RuntimeError("Google AI failed:\n" + "\n".join(errors))
