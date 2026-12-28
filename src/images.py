"""Pictures for news cards, first source that works:

1. Pexels stock photo (PEXELS_API_KEY), credited to the photographer.
2. Cloudflare Workers AI, FLUX.1 schnell (CF_ACCOUNT_ID + CF_API_TOKEN), labelled as AI-made.
3. Pollinations (no key), labelled as AI-made.
Returns None when all fail; the card then uses a plain theme background. Never the publisher's photo.
"""

import base64
import io
import os
from urllib.parse import quote

import requests
from PIL import Image

UA = {"User-Agent": "suresh4rl-threads-bot/1.0"}
AI_STYLE = ("editorial illustration, cinematic soft light, rich colour, shallow depth of field, "
            "no text, no letters, no words, no logos, no watermark, no faces, no real people")


def _open(data: bytes) -> Image.Image | None:
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        return im.convert("RGB") if min(im.size) >= 300 else None
    except Exception:
        return None


def pexels(query: str) -> dict | None:
    key = os.getenv("PEXELS_API_KEY", "").strip()
    if not key or not query:
        return None
    response = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                            params={"query": query, "per_page": 5, "orientation": "landscape"}, timeout=20)
    response.raise_for_status()
    for photo in response.json().get("photos", []):
        data = requests.get(photo["src"]["large"], headers=UA, timeout=30).content
        im = _open(data)
        if im:
            return {"image": im, "credit": f"Photo: {photo['photographer']} / Pexels", "ai": False, "source": "pexels"}
    return None


def cloudflare(prompt: str) -> dict | None:
    account, token = os.getenv("CF_ACCOUNT_ID", "").strip(), os.getenv("CF_API_TOKEN", "").strip()
    if not (account and token):
        return None
    response = requests.post(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/black-forest-labs/flux-1-schnell",
        headers={"Authorization": f"Bearer {token}"}, json={"prompt": prompt, "steps": 4}, timeout=60)
    response.raise_for_status()
    image = (response.json().get("result") or {}).get("image", "")
    im = _open(base64.b64decode(image)) if image else None
    return {"image": im, "credit": "AI-generated image", "ai": True, "source": "cloudflare"} if im else None


def pollinations(prompt: str) -> dict | None:
    response = requests.get(f"https://image.pollinations.ai/prompt/{quote(prompt[:400])}",
                            params={"width": 1024, "height": 640, "nologo": "true"}, headers=UA, timeout=90)
    response.raise_for_status()
    im = _open(response.content)
    return {"image": im, "credit": "AI-generated image", "ai": True, "source": "pollinations"} if im else None


def picture_for(query: str) -> dict | None:
    """A picture for the story's image query (a few plain words, no brand names)."""
    query = (query or "").strip()
    if not query:
        return None
    prompt = f"{query}, {AI_STYLE}"
    for name, call, arg in (("Pexels", pexels, query), ("Cloudflare FLUX", cloudflare, prompt),
                            ("Pollinations", pollinations, prompt)):
        try:
            found = call(arg)
            if found:
                print(f"Picture: {name} ({found['credit']})")
                return found
        except Exception as error:
            print(f"Picture source {name} failed: {str(error)[:150]}")
    return None
