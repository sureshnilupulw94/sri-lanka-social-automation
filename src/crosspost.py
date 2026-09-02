from .config import load_settings
from .supabase_db import get_client, content_exists, insert_content
from .x_api import recent_search
from .ai import rewrite


def main() -> None:
    settings = load_settings()
    db = get_client(settings.supabase_url, settings.supabase_service_role_key)
    posts = recent_search(settings.x_bearer_token, settings.x_search_query, settings.max_posts_per_run * 5)
    processed = 0

    for post in posts:
        if processed >= settings.max_posts_per_run:
            break
        source_id = post["id"]
        if content_exists(db, source_id):
            continue

        original = post.get("text", "")
        rewritten = rewrite(settings.openrouter_api_key, settings.openrouter_model, original, "Threads and X")
        row = {
            "source_platform": "x",
            "source_id": source_id,
            "source_text": original,
            "target_platform": "threads",
            "processed_text": rewritten,
            "status": "review" if settings.automation_mode == "REVIEW" else "new",
        }
        insert_content(db, row)
        print(f"REVIEW CANDIDATE {source_id}: {rewritten}")
        processed += 1

    print(f"Processed {processed} candidate(s) in {settings.automation_mode} mode.")


if __name__ == "__main__":
    main()
