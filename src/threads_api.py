import time

import requests

THREADS_BASE = "https://graph.threads.net/v1.0"
MAX_TEXT = 500
TOPIC_TAG = "AI"  # puts posts in front of the AI Threads community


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


def publish_text(
    access_token: str, user_id: str, text: str, link: str | None = None, topic_tag: str | None = TOPIC_TAG
) -> dict:
    """Create a text post (with an optional link preview card) and publish it."""
    params = {"media_type": "TEXT", "text": fit_text(text), "access_token": access_token}
    if link:
        params["link_attachment"] = link
    creation_id = _create_container(user_id, params, topic_tag)
    return _publish(access_token, user_id, creation_id)


def publish_reply(access_token: str, user_id: str, text: str, reply_to_id: str) -> dict:
    """A text reply under one of our own posts (needs the threads_manage_replies permission)."""
    params = {"media_type": "TEXT", "text": fit_text(text), "reply_to_id": reply_to_id, "access_token": access_token}
    response = requests.post(f"{THREADS_BASE}/{user_id}/threads", params=params, timeout=60)
    _raise(response)
    creation_id = response.json()["id"]
    return _publish(access_token, user_id, creation_id)


def publish_media(
    access_token: str,
    user_id: str,
    text: str,
    image_url: str | None = None,
    video_url: str | None = None,
    topic_tag: str | None = TOPIC_TAG,
    made_with_ai: bool = False,
) -> dict:
    """Publish an image or video post. Videos are processed by Threads first, so wait for them."""
    params = {"text": fit_text(text), "access_token": access_token}
    if video_url:
        params.update(media_type="VIDEO", video_url=video_url)
    else:
        params.update(media_type="IMAGE", image_url=image_url)
    if made_with_ai:
        params["is_made_with_ai"] = "true"
    creation_id = _create_container(user_id, params, topic_tag)
    _wait_until_ready(access_token, creation_id, timeout=600 if video_url else 120)
    return _publish(access_token, user_id, creation_id)


def publish_carousel(
    access_token: str, user_id: str, text: str, image_urls: list[str], topic_tag: str | None = TOPIC_TAG
) -> dict:
    """Publish a carousel: one container per image, then a carousel container that holds them."""
    children = []
    for url in image_urls[:20]:
        response = requests.post(
            f"{THREADS_BASE}/{user_id}/threads",
            params={"media_type": "IMAGE", "image_url": url, "is_carousel_item": "true", "access_token": access_token},
            timeout=60,
        )
        _raise(response)
        child = response.json()["id"]
        _wait_until_ready(access_token, child, timeout=120)
        children.append(child)
    if len(children) < 2:
        raise RuntimeError("A carousel needs at least two images")
    params = {"media_type": "CAROUSEL", "children": ",".join(children), "text": fit_text(text), "access_token": access_token}
    creation_id = _create_container(user_id, params, topic_tag)
    _wait_until_ready(access_token, creation_id, timeout=180)
    return _publish(access_token, user_id, creation_id)


def _create_container(user_id: str, params: dict, topic_tag: str | None) -> str:
    if topic_tag:
        response = requests.post(
            f"{THREADS_BASE}/{user_id}/threads", params={**params, "topic_tag": topic_tag}, timeout=60
        )
        if response.ok:
            return response.json()["id"]
        print(f"Post with topic tag refused, retrying without it: {response.text[:200]}")
    response = requests.post(f"{THREADS_BASE}/{user_id}/threads", params=params, timeout=60)
    if not response.ok and "is_made_with_ai" in params:
        print(f"Post with AI label refused, retrying without it: {response.text[:200]}")
        params = {k: v for k, v in params.items() if k != "is_made_with_ai"}
        response = requests.post(f"{THREADS_BASE}/{user_id}/threads", params=params, timeout=60)
    _raise(response)
    return response.json()["id"]


def _wait_until_ready(access_token: str, creation_id: str, timeout: int) -> None:
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        response = requests.get(
            f"{THREADS_BASE}/{creation_id}",
            params={"fields": "status,error_message", "access_token": access_token},
            timeout=30,
        )
        if response.ok:
            body = response.json()
            status = body.get("status", "")
            if status == "FINISHED":
                return
            if status in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Threads could not process the media: {body.get('error_message', status)}")
        time.sleep(5)
    raise RuntimeError(f"Threads media still not ready after {timeout}s (status {status or 'unknown'})")


def _publish(access_token: str, user_id: str, creation_id: str) -> dict:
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
    """Trim to Threads' limit without cutting mid-sentence, keeping the credit, link and follow lines."""
    text = text.strip()
    if len(text) <= limit:
        return text
    lines = text.splitlines()
    tail = []
    # Keep the final 'via' credit (or link) line, and the follow line just above it if there is one.
    if lines and (lines[-1].lower().startswith(("via ", "source:")) or "http" in lines[-1]):
        tail.insert(0, lines.pop())
        if "http" in tail[0] and lines and lines[-1].lower().startswith("source:"):
            tail.insert(0, lines.pop())
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and "@suresh4rl" in lines[-1].lower() and len(lines[-1]) <= 120:
            tail.insert(0, lines.pop())
    # The follow line sits a blank line above the source / link block.
    if len(tail) > 1 and "@suresh4rl" in tail[0].lower():
        credit = tail[0] + "\n\n" + "\n".join(tail[1:])
    else:
        credit = "\n".join(tail)
    body = "\n".join(lines).rstrip() if credit else text
    room = limit - (len(credit) + 2 if credit else 0)
    cut = body[:room]
    for mark in ("\n", ". ", "! ", "? "):
        pos = cut.rfind(mark)
        if pos > room // 2:
            cut = cut[: pos + (1 if mark != "\n" else 0)]
            break
    cut = cut.rstrip()
    return f"{cut}\n\n{credit}" if credit else cut
