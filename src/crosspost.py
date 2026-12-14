"""Every run: read the news feeds, pick the best new AI story, write it in the brief's style, and post it to Threads."""

from .ai import free_requests_left, pick_and_write
from .config import load_settings
from .news import direct_link, fetch_feeds
from .supabase_db import existing_source_ids, get_client, insert_content, recent_titles
from .threads_api import publish_text
from .token_store import current_threads_token

CANDIDATES_PER_RUN = 15
MIN_FREE_REQUESTS = 3  # skip the run rather than burn the last free AI requests on failures


def main() -> None:
    settings = load_settings()
    db = get_client(settings.supabase_url, settings.supabase_service_role_key)
    threads_token = current_threads_token(db, settings.threads_access_token)

    left = free_requests_left(settings.openrouter_api_key)
    if left is not None:
        print(f"OpenRouter free requests left today: {left}")
        if left < MIN_FREE_REQUESTS:
            print("Free AI allowance nearly used up for today; skipping this run.")
            return

    stories = fetch_feeds(settings.news_feed_urls)
    print(f"Feeds returned {len(stories)} fresh stories.")
    seen = existing_source_ids(db, [s["id"] for s in stories])
    fresh = [s for s in stories if s["id"] not in seen]
    print(f"{len(fresh)} not posted before.")

    posted = 0
    recent = recent_titles(db)
    while posted < settings.max_posts_per_run and fresh:
        candidates = fresh[:CANDIDATES_PER_RUN]
        choice = pick_and_write(settings.openrouter_api_key, settings.openrouter_model, candidates, recent)
        if choice is None:
            print("Nothing worth posting this run (model chose SKIP).")
            break

        index, text = choice
        story = candidates[index]
        print(f"Picked: {story['title']} ({story['source']})")
        print(f"Post: {text}")
        link = direct_link(story)

        row = {
            "source_platform": "google_news",
            "source_id": story["id"],
            "source_text": f"{story['title']}\n{link}",
            "target_platform": "threads",
            "processed_text": text,
        }

        if settings.dry_run:
            print("DRY RUN: not publishing and not saving.")
            break

        try:
            result = publish_text(threads_token, settings.threads_user_id, text, link)
        except Exception as error:  # record the failure so the same story is not retried forever
            insert_content(db, {**row, "status": "failed", "buffer_result": {"error": str(error)[:1000]}})
            raise

        insert_content(
            db,
            {
                **row,
                "status": "posted",
                "buffer_result": {"threads_post_id": result.get("id"), "source": story["source"], "link": link},
            },
        )
        print(f"Published to Threads: {result.get('id')}")
        posted += 1
        recent.insert(0, story["title"])
        fresh = [s for s in fresh if s["id"] != story["id"]]

    print(f"Done. Posted {posted} item(s).")


if __name__ == "__main__":
    main()
