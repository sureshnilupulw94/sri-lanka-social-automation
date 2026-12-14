import time

import requests

THREADS_BASE = "https://graph.threads.net/v1.0"
MAX_TEXT = 500


def get_me(access_token: str) -> dict:
    response = requests.get(
        f"{THREADS_BASE}/me",
        params={"fields": "id,username,name", "access_token": access_token},
        timeout=30,
    )
    _raise(response)
    return response.json()


def publish_text(access_token: str, user_id: str, text: str, link: str | None = None) -> dict:
    """Create a text post (with an optional link preview card) and publish it."""
    text = text.strip()[:MAX_TEXT]
    params = {"media_type": "TEXT", "text": text, "access_token": access_token}
    if link:
        params["link_attachment"] = link
    container = requests.post(f"{THREADS_BASE}/{user_id}/threads", params=params, timeout=30)
    _raise(container)
    creation_id = container.json()["id"]

    # Meta advises a short pause before publishing a freshly created container.
    last = None
    for wait in (3, 10, 20):
        time.sleep(wait)
        last = requests.post(
            f"{THREADS_BASE}/{user_id}/threads_publish",
            params={"creation_id": creation_id, "access_token": access_token},
            timeout=30,
        )
        if last.ok:
            return last.json()
    _raise(last)
    return {}


def _raise(response: requests.Response) -> None:
    if not response.ok:
        raise RuntimeError(f"Threads API error {response.status_code}: {response.text[:500]}")
