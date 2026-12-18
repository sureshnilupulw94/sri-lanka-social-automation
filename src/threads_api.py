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


def refresh_token(access_token: str) -> str:
    """Swap a long-lived token (at least a day old) for a fresh 60-day one."""
    response = requests.get(
        "https://graph.threads.net/refresh_access_token",
        params={"grant_type": "th_refresh_token", "access_token": access_token},
        timeout=30,
    )
    _raise(response)
    return response.json()["access_token"]


def publish_text(access_token: str, user_id: str, text: str, link: str | None = None) -> dict:
    """Create a text post (with an optional link preview card) and publish it."""
    text = fit_text(text)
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


def fit_text(text: str, limit: int = MAX_TEXT) -> str:
    """Trim to Threads' limit without cutting mid-sentence, keeping the credit and follow lines."""
    text = text.strip()
    if len(text) <= limit:
        return text
    lines = text.splitlines()
    tail = []
    # Keep the final 'via' credit line, and the follow line just above it if there is one.
    if lines and lines[-1].lower().startswith("via "):
        tail.insert(0, lines.pop())
        if lines and "@suresh4rl" in lines[-1].lower() and len(lines[-1]) <= 120:
            tail.insert(0, lines.pop())
    credit = "\n".join(tail)
    body = "\n".join(lines).rstrip() if credit else text
    room = limit - (len(credit) + 1 if credit else 0)
    cut = body[:room]
    for mark in ("\n", ". ", "! ", "? "):
        pos = cut.rfind(mark)
        if pos > room // 2:
            cut = cut[: pos + (1 if mark != "\n" else 0)]
            break
    cut = cut.rstrip()
    return f"{cut}\n{credit}" if credit else cut
