"""Snippet posts: an image card, then a self-reply carrying a formatted text attachment.

Threads only allows text attachments on text-only posts, so the card goes in the main post and the
long, styled text (bold, italic, underline, highlight, strikethrough, up to 10,000 characters) goes
in the reply directly under it. Each post is a JSON file in posts/snippets/, posted once, oldest name first.
"""
import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from .brand import theme
from .config import env

BOT = "snippets"
PLATFORM = "snippet"
TOPIC_TAG = "AI Threads"
FOLDER = Path(__file__).resolve().parent.parent / "posts" / "snippets"
OPTIONAL_STYLES = ("underline", "strikethrough")  # not spelled out in Meta's docs; dropped if refused


def pick_file(db) -> Path | None:
    wanted = env("SNIPPET_FILE", "")
    if wanted:
        path = FOLDER / wanted
        return path if path.exists() else None
    done = set()
    if db:
        rows = db.table("content_items").select("source_id").eq("source_platform", PLATFORM).execute().data or []
        done = {r["source_id"] for r in rows}
    for path in sorted(FOLDER.glob("*.json")):
        if f"snippet:{path.stem}" not in done:
            return path
    return None


def draw(card: dict):
    from .tipcard import draw_tip
    t = theme(card.get("palette", "cornflower"), card.get("mode", "dark"))
    return draw_tip(card.get("style", "terminal"), t, 0, card["tool"], card["headline"], card.get("accent", ""),
                    card.get("terminal", ""), None, pill=card.get("pill", "AI EXPLAINED"))


def without_optional(att: dict) -> dict:
    ranges = []
    for r in att.get("text_with_styling_info", []):
        styles = [s for s in r["styling_info"] if s not in OPTIONAL_STYLES]
        if styles:
            ranges.append({**r, "styling_info": styles})
    return {**att, "text_with_styling_info": ranges}


def text_container(base: str, token: str, user_id: str, text: str, att: dict, reply_to: str = "") -> tuple[str, dict]:
    """Create a text container with the attachment. Returns (container id, attachment actually used)."""
    for attempt in (att, without_optional(att)):
        params = {"media_type": "TEXT", "text": text, "text_attachment": json.dumps(attempt), "access_token": token}
        if reply_to:
            params["reply_to_id"] = reply_to
        response = requests.post(f"{base}/{user_id}/threads", params=params, timeout=60)
        if response.ok:
            return response.json()["id"], attempt
        print(f"Text attachment refused: {response.text[:300]}")
        if attempt is not att:
            break
        print("Retrying without underline and strikethrough.")
    raise RuntimeError("Threads refused the text attachment")


def run(db, supabase_url: str) -> str:
    from .storage import upload
    from .threads_api import THREADS_BASE, _publish, publish_media
    from .token_store import stored_threads_token

    dry_run = env("DRY_RUN", "true").lower() in ("1", "true", "yes")
    path = pick_file(db)
    if not path:
        print("No snippet post waiting.")
        return "nothing_posted"
    spec = json.loads(path.read_text())
    att = spec["attachment"]
    print(f"Snippet post {path.name}: {len(att['plaintext'])} characters, {len(att.get('text_with_styling_info', []))} style ranges"
          f"{' (dry run)' if dry_run else ''}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "card.png"
        draw(spec["card"]).save(png)
        media = upload(db, supabase_url, f"{'dryrun' if dry_run else 'cards'}/{stamp}-snippet-{path.stem[:30]}.png",
                       png.read_bytes(), "image/png")
    print(f"Media: {media}")

    token = stored_threads_token(db, env("THREADS_ACCESS_TOKEN", required=True))
    user_id = env("THREADS_USER_ID", required=True)
    if dry_run:
        # An unpublished container is the only way to have Threads check the styling; it expires unused.
        cid, used = text_container(THREADS_BASE, token, user_id, spec["reply_text"], att)
        print(f"DRY RUN: Threads accepted the text attachment (unpublished container {cid}); "
              f"styles kept: {sorted({s for r in used['text_with_styling_info'] for s in r['styling_info']})}")
        return "dry_run"

    post = publish_media(token, user_id, spec["post_text"], image_url=media, topic_tag=TOPIC_TAG)
    post_id = post.get("id")
    print(f"Published card post: {post_id}")
    time.sleep(20)
    cid, used = text_container(THREADS_BASE, token, user_id, spec["reply_text"], att, reply_to=post_id)
    reply = _publish(token, user_id, cid)
    print(f"Published snippet reply: {reply.get('id')}")
    from .supabase_db import insert_content
    insert_content(db, {
        "source_platform": PLATFORM, "source_id": f"snippet:{path.stem}", "source_text": path.name,
        "target_platform": "threads", "processed_text": spec["post_text"], "status": "posted",
        "buffer_result": {"threads_post_id": post_id, "reply_id": reply.get("id"), "kind": "snippet", "media": media,
                          "styles": sorted({s for r in used["text_with_styling_info"] for s in r["styling_info"]})},
    })
    return "posted_snippet"


def main() -> None:
    from .supabase_db import get_client, log_run

    url = env("SUPABASE_URL", required=True)
    db = get_client(url, env("SUPABASE_SERVICE_ROLE_KEY", required=True))
    try:
        outcome = run(db, url)
    except Exception as error:
        log_run(db, BOT, "error", str(error))
        raise
    log_run(db, BOT, outcome, "")


if __name__ == "__main__":
    main()
