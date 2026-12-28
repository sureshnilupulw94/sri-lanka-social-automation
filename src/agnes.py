"""Agnes AI video clips (free, OpenAI-compatible API) for moving backgrounds.

Optional extra: callers must carry on without a clip if this fails. Follows the agnes-video-2.5-flash
docs (mode "text", size "720P", aspect_ratio, seconds), logs what Agnes answers, and looks for the
video link wherever it appears in the reply.
"""

import json
import os
import time

import requests

BASE = os.getenv("AGNES_BASE", "https://apihub.agnes-ai.com").rstrip("/")
MODEL = os.getenv("AGNES_VIDEO_MODEL", "agnes-video-2.5-flash")
URL_KEYS = ("video_url", "url", "download_url", "output_url", "result_url", "file_url", "uri")
DONE = {"completed", "succeeded", "success", "finished", "done"}
FAILED = {"failed", "error", "cancelled", "canceled", "rejected"}


def _headers() -> dict:
    return {"Authorization": f"Bearer {os.environ['AGNES_API_KEY']}", "Content-Type": "application/json"}


def _short(obj) -> str:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return text[:600]


def find_url(obj):
    """The first http(s) link in the reply that looks like the finished video."""
    if isinstance(obj, dict):
        for key in URL_KEYS:
            value = obj.get(key)
            if isinstance(value, str) and value.startswith("http"):
                return value
        for value in obj.values():
            found = find_url(value)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_url(value)
            if found:
                return found
    elif isinstance(obj, str) and obj.startswith("http") and (".mp4" in obj or "video" in obj):
        return obj
    return None


def _find(obj, keys):
    if isinstance(obj, dict):
        for key in keys:
            value = obj.get(key)
            if isinstance(value, (str, int)) and str(value):
                return str(value)
        for value in obj.values():
            found = _find(value, keys)
            if found:
                return found
    return None


def _submit(prompt: str, aspect: str, seconds: int, log) -> str:
    """Create a text-to-video task (agnes-video-2.5-flash: 720P only, 4 to 12 seconds)."""
    body = {"model": MODEL, "prompt": prompt, "mode": "text", "seconds": str(max(4, min(12, seconds))),
            "size": "720P", "aspect_ratio": aspect}
    deadline = time.time() + 600
    while True:
        response = requests.post(f"{BASE}/v1/videos", headers=_headers(), json=body, timeout=60)
        log(f"Agnes submit: HTTP {response.status_code} {_short(response.text)}")
        # The free queue is often full: wait and try again for up to 10 minutes.
        if response.status_code in (429, 503) and time.time() < deadline:
            time.sleep(30)
            continue
        break
    response.raise_for_status()
    data = response.json()
    task = _find(data, ("video_id", "task_id", "id"))
    if not task:
        raise RuntimeError(f"Agnes gave no task id: {_short(data)}")
    return task


def _poll(task: str, timeout: int, log) -> str:
    urls = [f"{BASE}/agnesapi?video_id={task}&model_name={MODEL}", f"{BASE}/v1/videos/{task}"]
    start, logged = time.time(), 0
    while time.time() - start < timeout:
        for url in urls:
            try:
                response = requests.get(url, headers=_headers(), timeout=30)
            except requests.RequestException as error:
                log(f"Agnes poll error: {error}")
                continue
            if response.status_code == 404:
                continue
            try:
                data = response.json()
            except ValueError:
                continue
            status = (_find(data, ("status", "state")) or "").lower()
            if time.time() - logged > 45:
                log(f"Agnes status after {int(time.time() - start)}s: {status or '?'} {_short(data)}")
                logged = time.time()
            link = find_url(data)
            if link and status not in FAILED:
                return link
            if status in FAILED:
                raise RuntimeError(f"Agnes video failed: {_short(data)}")
            if status in DONE:
                return f"{BASE}/v1/videos/{task}/content"
        time.sleep(8)
    raise TimeoutError(f"Agnes video not ready after {timeout}s")


def make_clip(prompt: str, out_path: str, aspect: str = "9:16", seconds: int = 5,
              timeout: int = 480, log=print) -> str:
    """Generate one clip (720P, aspect 9:16, 3:4, 1:1, 4:3, 16:9 or 21:9) and save it as MP4. Raises on failure."""
    task = _submit(prompt, aspect, seconds, log)
    log(f"Agnes task: {task}")
    link = _poll(task, timeout, log)
    headers = _headers() if link.startswith(BASE) else {}
    response = requests.get(link, headers=headers, timeout=120)
    response.raise_for_status()
    if len(response.content) < 10_000:
        raise RuntimeError(f"Agnes download too small ({len(response.content)} bytes): {_short(response.text)}")
    with open(out_path, "wb") as f:
        f.write(response.content)
    log(f"Agnes clip saved: {len(response.content) // 1024} KB")
    return out_path
