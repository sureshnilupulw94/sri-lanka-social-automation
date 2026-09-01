from supabase import create_client, Client


def get_client(url: str, service_role_key: str) -> Client:
    return create_client(url, service_role_key)


def content_exists(db: Client, source_id: str) -> bool:
    result = db.table("content_items").select("id").eq("source_id", source_id).limit(1).execute()
    return bool(result.data)


def insert_content(db: Client, item: dict) -> None:
    db.table("content_items").insert(item).execute()


def insert_engagement(db: Client, item: dict) -> None:
    db.table("engagement_items").insert(item).execute()
