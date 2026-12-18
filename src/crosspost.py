"""Every run: read the news feeds, pick the best new AI story, write it in the brief's style, and post it to Threads."""

from .ai import free_requests_left, pick_and_write
from .config import load_settings
from .dedupe import drop_repeats
from .news import direct_link, fetch_feeds
from .supabase_db import (
    existing_source_ids,
    get_client,
    insert_content,
    log_run,
    posted_count,
    recent_posts,
    recent_titles,
)
from .threads_api import publish_text
from .token_store import current_threads_token

CANDIDATES_PER_RUN = 15
MIN_DIRECT_CANDIDATES = 3  # need at least this many photo-ready stories to use the photo round
MIN_FREE_REQUESTS = 3  # skip the run rather than burn the last free AI requests on failures


BOT = "news"


def main() -> None:
    settings = load_settings()
    db = get_client(settings.supabase_url, settings.supabase_service_role_key)
    try:
        outcome = run(settings, db)
    except Exception as error:
        log_run(db, BOT, "error", str(error))
        raise
    log_run(db, BOT, outcome)


def run(settings, db) -> str:
    threads_token = current_threads_token(db, settings.threads_access_token)

    use_openrouter = bool(settings.openrouter_api_key)
    left = free_requests_left(settings.openrouter_api_key) if use_openrouter else None
    if left is not None:
        print(f"OpenRouter free requests left today: {left}")
        if left < MIN_FREE_REQUESTS:
            if not settings.gemini_api_key:
                print("Free AI allowance nearly used up for today; skipping this run.")
                return "skipped_quota"
            print("OpenRouter allowance nearly used up; writing with Google AI instead.")
            use_openrouter = False

    stories = fetch_feeds(settings.news_feed_urls)
    print(f"Feeds returned {len(stories)} fresh stories.")
    seen = existing_source_ids(db, [s["id"] for s in stories])
    fresh = [s for s in stories if s["id"] not in seen]
    # The same news often comes from several outlets with different links: drop look-alikes
    # of anything posted in the last 3 days, and duplicates within this batch.
    posted_titles = [(r.get("source_text") or "").split("\n")[0] for r in recent_posts(db, ["google_news"])]
    before = len(fresh)
    fresh = drop_repeats(fresh, posted_titles)
    print(f"{len(fresh)} not posted before ({before - len(fresh)} dropped as repeats of the same story).")

    # Every other post, only consider stories that already have the publisher's own link
    # (Bing, TechCrunch...), so the Threads preview card shows the article's photo.
    photo_round = posted_count(db) % 2 == 0
    if photo_round:
        direct = [s for s in fresh if "news.google.com" not in s["link"]]
        if len(direct) >= MIN_DIRECT_CANDIDATES:
            fresh = direct
            print(f"Photo round: choosing from {len(direct)} stories with direct publisher links.")
        else:
            print("Photo round, but too few direct-link stories; using all stories.")

    posted = 0
    recent = recent_titles(db)
    while posted < settings.max_posts_per_run and fresh:
        candidates = fresh[:CANDIDATES_PER_RUN]
        try:
            choice = pick_and_write(
                settings.openrouter_api_key,
                settings.openrouter_model,
                candidates,
                recent,
                gemini_key=settings.gemini_api_key,
                use_openrouter=use_openrouter,
            )
        except RuntimeError as error:
            # Busy free models are normal; log it and try again next run instead of failing red.
            print(f"No AI model available this run: {str(error)[:600]}")
            return "ai_unavailable"
        if choice is None:
            print("Nothing worth posting this run (model chose SKIP).")
            break

        index, text, follow_line = choice
        story = candidates[index]
        print(f"Picked: {story['title']} ({story['source']})")
        print(f"Post: {text}")
        link = direct_link(story)
        # Posts whose card shows the article photo (publisher link, not Google News) get the follow line.
        if follow_line and "news.google.com" not in link:
            text = add_follow_line(text, follow_line)
            print(f"Photo post, follow line added: {follow_line}")

        row = {
            "source_platform": "google_news",
            "source_id": story["id"],
            "source_text": f"{story['title']}\n{link}",
            "target_platform": "threads",
            "processed_text": text,
        }

        if settings.dry_run:
            print("DRY RUN: not publishing and not saving.")
            return "dry_run"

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
    return "posted" if posted else "nothing_posted"


def add_follow_line(text: str, follow_line: str) -> str:
    """Put the follow line just above the final 'via' credit line."""
    lines = text.rstrip().splitlines()
    if lines and lines[-1].lower().startswith("via "):
        return "\n".join(lines[:-1]).rstrip() + "\n\n" + follow_line + "\n" + lines[-1]
    return text.rstrip() + "\n\n" + follow_line


if __name__ == "__main__":
    main()
