from datetime import datetime, timezone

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
        .eq("status", "posted")
        .limit(1)
        .execute()
    )
    return result.count or 0
