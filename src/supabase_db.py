from datetime import datetime, timedelta, timezone

from supabase import create_client, Client


def get_client(url: str, service_role_key: str) -> Client:
    return create_client(url, service_role_key)


def content_exists(db: Client, source_id: str) -> bool:
    result = db.table("content_items").select("id").eq("source_id", source_id).limit(1).execute()
    return bool(result.data)


def existing_source_ids(db: Client, source_ids: list[str]) -> set[str]:
    found: set[str] = set()
    # Google News IDs are long, so check in small batches to keep request URLs short.
    for start in range(0, len(source_ids), 10):
        batch = source_ids[start : start + 10]
        result = db.table("content_items").select("source_id").in_("source_id", batch).execute()
        found.update(row["source_id"] for row in result.data or [])
    return found


def recent_titles(db: Client, limit: int = 15) -> list[str]:
    result = (
        db.table("content_items")
        .select("source_text")
        .eq("source_platform", "google_news")
        .eq("status", "posted")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return [(row.get("source_text") or "").split("\n")[0] for row in result.data or []]


def insert_content(db: Client, item: dict) -> None:
    db.table("content_items").insert(item).execute()


def insert_engagement(db: Client, item: dict) -> None:
    db.table("engagement_items").insert(item).execute()


def get_secret(db: Client, key: str) -> tuple[str, datetime] | None:
    result = db.table("app_secrets").select("value, updated_at").eq("key", key).limit(1).execute()
    if not result.data:
        return None
    row = result.data[0]
    updated = datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))
    return row["value"], updated


def set_secret(db: Client, key: str, value: str) -> None:
    db.table("app_secrets").upsert(
        {"key": key, "value": value, "updated_at": datetime.now(timezone.utc).isoformat()}
    ).execute()


def posted_count(db: Client) -> int:
    result = (
        db.table("content_items")
        .select("id", count="exact")
        .eq("source_platform", "google_news")
        .eq("status", "posted")
        .limit(1)
        .execute()
    )
    return result.count or 0


def recent_posts(db: Client, platforms: list[str], hours: int = 72, limit: int = 80) -> list[dict]:
    """Posted rows from the last few days (title line + time), for duplicate checks."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    result = (
        db.table("content_items")
        .select("source_text, created_at, source_platform")
        .in_("source_platform", platforms)
        .eq("status", "posted")
        .gte("created_at", since)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return result.data or []


def last_posted_at(db: Client, platform: str) -> datetime | None:
    result = (
        db.table("content_items")
        .select("created_at")
        .eq("source_platform", platform)
        .eq("status", "posted")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if not result.data:
        return None
    return datetime.fromisoformat(result.data[0]["created_at"].replace("Z", "+00:00"))


def log_run(db: Client, bot: str, outcome: str, detail: str = "") -> None:
    """One row per run in bot_runs, so quiet failures show up. Never breaks a run."""
    try:
        db.table("bot_runs").insert({"bot": bot, "outcome": outcome, "detail": detail[:1000]}).execute()
    except Exception as error:
        print(f"Could not log the run: {str(error)[:200]}")


def recent_post_details(db: Client, limit: int = 10) -> list[dict]:
    """The latest posts from both bots (text and stored details), newest first."""
    result = (
        db.table("content_items")
        .select("processed_text, buffer_result, source_platform")
        .eq("status", "posted")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return result.data or []
