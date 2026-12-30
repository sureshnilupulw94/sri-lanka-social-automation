"""Reads each post's numbers from the Threads Insights API, 24 and 72 hours after it went out, and keeps
them on the post's row (buffer_result.stats_24h / stats_72h) for the weekly review. Also logs the
account's follower count once a day. For posts with a snippet reply it also keeps the reply's numbers and
the expand rate (reply views / post views) as snippet_stats_24h / snippet_stats_72h. Needs the token's threads_manage_insights permission; without it,
it says so in the log and does nothing else.

Runs as the last step of the feature-bot workflow, so it needs no schedule of its own.
"""

from datetime import datetime, timedelta, timezone

import requests

from .config import env
from .supabase_db import get_client, log_run
from .token_store import stored_threads_token

BASE = "https://graph.threads.net/v1.0"
METRICS = "views,likes,replies,reposts,quotes,shares"
PLATFORMS = ["google_news", "ai_tools", "design", "palette", "ai_tips", "snippet"]


def post_stats(token: str, post_id: str) -> dict | None:
    response = requests.get(f"{BASE}/{post_id}/insights", params={"metric": METRICS, "access_token": token}, timeout=30)
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
    out = {}
    for item in response.json().get("data", []):
        values = item.get("values") or []
        value = values[0].get("value") if values else (item.get("total_value") or {}).get("value")
        out[item.get("name")] = int(value or 0)
    return out


def stamp(d: datetime) -> str:
    """A UTC time with a Z, not +00:00: a '+' in a query string turns into a space."""
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def followers(token: str) -> int | None:
    response = requests.get(f"{BASE}/me/threads_insights", params={"metric": "followers_count", "access_token": token},
                            timeout=30)
    if response.status_code != 200:
        print(f"Follower count unavailable: HTTP {response.status_code} {response.text[:150]}")
        return None
    for item in response.json().get("data", []):
        return int(((item.get("total_value") or {}).get("value")) or 0)
    return None


def collect(db) -> str:
    token = stored_threads_token(db, env("THREADS_ACCESS_TOKEN", required=True))
    now = datetime.now(timezone.utc)
    rows = (db.table("content_items").select("id, buffer_result, created_at").eq("status", "posted")
            .in_("source_platform", PLATFORMS).gte("created_at", stamp(now - timedelta(days=5)))
            .lte("created_at", stamp(now - timedelta(hours=24))).limit(400).execute().data or [])
    print(f"{len(rows)} posts are 1-5 days old.")
    done = 0
    for row in rows:
        b = row.get("buffer_result") or {}
        post_id = b.get("threads_post_id")
        if not post_id:
            continue
        age = now - datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
        key = "stats_72h" if age >= timedelta(hours=72) else "stats_24h"
        if b.get(key):
            continue
        try:
            stats = post_stats(token, post_id)
        except RuntimeError as error:
            if "permission" in str(error).lower() or "OAuth" in str(error) or "(#10)" in str(error):
                print(f"Insights need the threads_manage_insights permission on the token: {str(error)[:200]}")
                return "no_permission"
            print(f"Insights for {post_id} failed: {str(error)[:150]}")
            continue
        b[key] = {**stats, "at": now.isoformat(timespec="minutes")}
        # Snippet replies: their views against the post's views give the expand rate for the weekly review.
        reply_id = b.get("snippet_id") or (b.get("reply_id") if b.get("kind") == "snippet" else None)
        if reply_id:
            try:
                reply = post_stats(token, reply_id)
                b[f"snippet_{key}"] = reply
                if stats.get("views"):
                    b[f"snippet_{key}"]["expand_rate"] = round(reply.get("views", 0) / stats["views"], 3)
            except RuntimeError as error:
                print(f"Snippet insights for {reply_id} failed: {str(error)[:150]}")
        db.table("content_items").update({"buffer_result": b}).eq("id", row["id"]).execute()
        done += 1
    today = now.strftime("%Y-%m-%d")
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    seen = (db.table("bot_runs").select("id").eq("bot", "insights").eq("outcome", "followers")
            .gte("ran_at", stamp(day_start)).limit(1).execute().data)
    if not seen:
        count = followers(token)
        if count is not None:
            log_run(db, "insights", "followers", f"followers {count} on {today}")
            print(f"Followers today: {count}")
    print(f"Insights saved for {done} posts.")
    return f"saved_{done}"


def main() -> None:
    db = get_client(env("SUPABASE_URL", required=True), env("SUPABASE_SERVICE_ROLE_KEY", required=True))
    try:
        print(collect(db))
    except Exception as error:
        print(f"Insights step failed (the post itself is unaffected): {str(error)[:300]}")


if __name__ == "__main__":
    main()
