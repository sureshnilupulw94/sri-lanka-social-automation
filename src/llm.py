"""Free AI writers, tried in order until one answers.

1. Google Gemini Flash-Lite (GEMINI_API_KEY): fast and reliable.
2. Cloudflare Workers AI, Llama 3.3 70B (CF_ACCOUNT_ID + CF_API_TOKEN): 10,000 free neurons a day.
3. OVHcloud AI Endpoints, Llama 3.3 70B then Mistral Small (no key; 2 requests a minute per model).
4. Google Gemma models last: free but often busy (503) or empty.
The news bot also tries OpenRouter between steps 3 and 4 (see ai.chat). LAST_WRITER records who answered.
"""

import os
import re
import time

import requests

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
CF_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
OVH_BASE = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1"
OVH_MODELS = ["Meta-Llama-3_3-70B-Instruct", "Mistral-Small-3.2-24B-Instruct-2506"]
BACKUP_TIMEOUT = 25  # seconds; a slow backup must not stall a run
_MODELS_CACHE: list[str] | None = None
LAST_WRITER = ""


def _size(model_id: str) -> int:
    match = re.search(r"(\d+)b", model_id)
    return int(match.group(1)) if match else 0


def gemini_models(api_key: str) -> list[str]:
    """Free Google models: Flash-Lite first (reliable), then the biggest Gemma 4 and Gemma 3 27B."""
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
    chosen = lite + gemma4[:2] + gemma3
    if not chosen:
        chosen = ["gemini-flash-lite-latest", "gemma-3-27b-it"]
    _MODELS_CACHE = chosen
    print(f"Google AI models to try: {', '.join(chosen)}")
    return chosen


def _clean(text: str) -> str:
    text = re.sub(r"<(thought|think)>.*?</\1>", "", text or "", flags=re.DOTALL)
    return text.strip()


def _google(api_key: str, model: str, system: str, prompt: str, max_tokens: int) -> str:
    for attempt in range(2):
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
        text = _clean(((choices[0].get("message") or {}).get("content") or "") if choices else "")
        if not text:
            raise RuntimeError("empty answer")
        return text
    raise RuntimeError("still busy after a retry")


def _openai_compatible(base: str, model: str, system: str, prompt: str, max_tokens: int, headers: dict) -> str:
    response = requests.post(
        f"{base}/chat/completions",
        headers={**headers, "Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": 0.8,
            "max_tokens": min(max_tokens, 2000),
        },
        timeout=BACKUP_TIMEOUT,
    )
    if not response.ok:
        raise RuntimeError(f"error {response.status_code}: {response.text[:200]}")
    choices = response.json().get("choices") or []
    text = _clean(((choices[0].get("message") or {}).get("content") or "") if choices else "")
    if not text:
        raise RuntimeError("empty answer")
    return text


def _backups() -> list[tuple[str, callable]]:
    """Cloudflare (when its secrets exist), then OVHcloud's keyless models."""
    chain = []
    account, token = os.getenv("CF_ACCOUNT_ID", "").strip(), os.getenv("CF_API_TOKEN", "").strip()
    if account and token:
        base = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"
        chain.append((f"cloudflare/{CF_MODEL}", lambda s, p, m: _openai_compatible(
            base, CF_MODEL, s, p, m, {"Authorization": f"Bearer {token}"})))
    for model in OVH_MODELS:
        chain.append((f"ovhcloud/{model}", lambda s, p, m, model=model: _openai_compatible(OVH_BASE, model, s, p, m, {})))
    return chain


def gemini_chat(api_key: str, system: str, prompt: str, max_tokens: int = 1200,
                stages: tuple[str, ...] = ("lite", "backup", "gemma")) -> str:
    """Try the free writers in order and return the first answer. Records the winner in LAST_WRITER."""
    global LAST_WRITER
    errors = []
    google = gemini_models(api_key) if api_key else []
    steps: list[tuple[str, callable]] = []
    for stage in stages:
        if stage == "lite":
            steps += [(f"google/{m}", lambda s, p, n, m=m: _google(api_key, m, s, p, n)) for m in google if "gemma" not in m]
        elif stage == "backup":
            steps += _backups()
        elif stage == "gemma":
            steps += [(f"google/{m}", lambda s, p, n, m=m: _google(api_key, m, s, p, n)) for m in google if "gemma" in m]
    for name, call in steps:
        try:
            text = call(system, prompt, max_tokens)
            LAST_WRITER = name
            print(f"Writer: {name}")
            return text
        except Exception as error:
            errors.append(f"{name}: {str(error)[:200]}")
            print(f"Writer {name} failed, trying the next one: {str(error)[:200]}")
    raise RuntimeError("All free writers failed:\n" + "\n".join(errors))
