"""Public media hosting on Supabase Storage (bucket "media"), with a 7-day clean-up."""

from datetime import datetime, timedelta, timezone

BUCKET = "media"


def upload(db, supabase_url: str, path: str, data: bytes, content_type: str) -> str:
    db.storage.from_(BUCKET).upload(path, data, {"content-type": content_type, "upsert": "true"})
    return f"{supabase_url.rstrip('/')}/storage/v1/object/public/{BUCKET}/{path}"


def clean_old(db, days: int = 7) -> None:
    """Threads keeps its own copy once a post is live, so old files can go."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    for folder in ("cards", "videos", "dryrun"):
        try:
            entries = db.storage.from_(BUCKET).list(folder, {"limit": 200})
            old = []
            for entry in entries or []:
                created = entry.get("created_at")
                if created and datetime.fromisoformat(created.replace("Z", "+00:00")) < cutoff:
                    old.append(f"{folder}/{entry['name']}")
            if old:
                db.storage.from_(BUCKET).remove(old)
                print(f"Removed {len(old)} old file(s) from {folder}/")
        except Exception as error:
            print(f"Clean-up of {folder}/ skipped: {str(error)[:150]}")
