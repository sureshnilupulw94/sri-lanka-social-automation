"""Every run: read the news feeds, pick the best new AI story, write it in the brief's style, and post it to Threads."""

import random
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import llm
from . import snippet as snippets
from .brand import PALETTES, theme
from .hooks import add_follow_line as add_hook, follow_line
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
    recent_post_details,
    recent_posts,
    recent_titles,
)
from .storage import upload
from .threads_api import publish_media, publish_text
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
    log_run(db, BOT, outcome, f"writer {llm.LAST_WRITER}" if llm.LAST_WRITER else "")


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
    # Skip aggregators and AI-written news sites: one wrong headline costs more trust than ten right ones earn.
    fresh = [s for s in fresh if not AGGREGATORS.search(f"{s['source']} {s['link']}")]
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
    latest = recent_post_details(db, 10)
    openings = [((r.get("processed_text") or "").strip().splitlines() or [""])[0][:90] for r in latest]
    last_format = next(
        ((r.get("buffer_result") or {}).get("format", "") for r in latest if r.get("source_platform") == "google_news"), ""
    )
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
                openings=openings,
                last_format=last_format,
            )
        except RuntimeError as error:
            # Busy free models are normal; log it and try again next run instead of failing red.
            print(f"No AI model available this run: {str(error)[:600]}")
            return "ai_unavailable"
        if choice is None:
            print("Nothing worth posting this run (model chose SKIP).")
            break

        index, text, post_format, image_query, card_line = choice
        story = candidates[index]
        print(f"Picked: {story['title']} ({story['source']})")
        print(f"Post: {text}")
        link = direct_link(story)
        text = add_source_link(text, story["source"], link)
        line = follow_line("news", [r.get("processed_text") or "" for r in latest], text)
        text = add_hook(text, line)
        snip = news_snippet(story, link, text, line, latest, settings.dry_run)
        if snip and snip.get("caption"):
            text = snip["caption"]

        row = {
            "source_platform": "google_news",
            "source_id": story["id"],
            "source_text": f"{story['title']}\n{link}",
            "target_platform": "threads",
            "processed_text": text,
        }

        # Every other post (the rounds without a publisher photo) gets our own branded news card.
        card_url, picture = None, None
        if not photo_round or settings.dry_run:  # dry runs always preview the card
            card_url, picture = make_card(settings, db, text, card_line, image_query, story["source"])

        if settings.dry_run:
            if snip:
                snippets.validate(threads_token, settings.threads_user_id, {**snip["attachment"], "link_attachment_url": link})
            print("DRY RUN: not publishing and not saving.")
            return "dry_run"

        try:
            if card_url:
                result = publish_media(threads_token, settings.threads_user_id, text, image_url=card_url,
                                       topic_tag=topic_for_today(db), made_with_ai=bool(picture and picture["ai"]))
            else:
                result = publish_text(threads_token, settings.threads_user_id, text, link, topic_tag=topic_for_today(db))
        except Exception as error:  # record the failure so the same story is not retried forever
            insert_content(db, {**row, "status": "failed", "buffer_result": {"error": str(error)[:1000]}})
            raise
        reply_id = snippets.publish(threads_token, settings.threads_user_id, result.get("id"), snip, link=link) if snip else None

        insert_content(
            db,
            {
                **row,
                "status": "posted",
                "buffer_result": {"threads_post_id": result.get("id"), "source": story["source"], "link": link,
                                  "format": post_format, "writer": llm.LAST_WRITER, "card": bool(card_url),
                                  "picture": (picture or {}).get("source", "none") if card_url else None,
                                  "snippet": bool(reply_id), "snippet_id": reply_id,
                                  "teaser": (snip or {}).get("teaser")},
            },
        )
        print(f"Published to Threads: {result.get('id')}")
        posted += 1
        recent.insert(0, story["title"])
        fresh = [s for s in fresh if s["id"] != story["id"]]

    print(f"Done. Posted {posted} item(s).")
    return "posted" if posted else "nothing_posted"


def news_snippet(story: dict, link: str, text: str, line: str, latest: list[dict], dry_run: bool) -> dict | None:
    """The 60-second version for the reply, written from the article itself plus a web search.

    Never copies the article: the writer summarises in its own words. Skipped when the page can't be read
    and the search finds little, because a long snippet from a headline alone would be guesswork.
    """
    if not snippets.wanted(dry_run):
        return None
    from . import factcheck

    body = snippets.article_text(link)
    found = factcheck.search(f"News: {story['title']}", story["title"])
    print(f"Snippet facts: article {len(body)} characters, web search {len(found)} characters.")
    if len(body) < 600 and len(found) < 800:
        print("Snippet skipped: too little to go on beyond the headline.")
        return None
    facts = f"Headline: {story['title']}\nPublisher: {story['source']}\n"
    if body:
        facts += f"\nArticle text:\n{body}\n"
    if found:
        facts += f"\nWeb search:\n{found}"
    snip = snippets.write("news", text, facts, story["title"], [r.get("processed_text") or "" for r in latest])
    if not snip:
        return None
    with_teaser = snippets.add_teaser(text, snip["teaser"], line)
    snip["caption"] = with_teaser if len(with_teaser) <= 500 else text
    print(f"Snippet:\n{snip['attachment']['plaintext']}\n")
    return snip


AGGREGATORS = re.compile(
    r"(dailyhunt|bol ?news|bolnews|newsgpt|newsbreak|inshorts|flipboard|ground\.news|headtopics|biztoc|"
    r"newsnow|newsbytes|msn\.com|opindia|latestly|knowtechie)",
    re.IGNORECASE,
)


def add_source_link(text: str, source: str, link: str) -> str:
    """Swap the final 'via X' line for the source name and, at the very bottom, the article link.

    Google News redirect links are long and ugly, so those posts keep only the name (the preview
    card still links to the story).
    """
    lines = text.rstrip().splitlines()
    if lines and lines[-1].lower().startswith("via "):
        source = lines[-1][4:].strip() or source
        lines = lines[:-1]
    body = "\n".join(lines).rstrip()
    if "news.google.com" in link:
        return f"{body}\n\nSource: {source}"
    return f"{body}\n\nSource: {source}\n{link}"


def make_card(settings, db, text: str, card_line: str, image_query: str, source: str) -> tuple[str | None, dict | None]:
    """Draw and upload the news card. Any failure returns (None, None) so the post goes out as text."""
    try:
        from .images import picture_for
        from .newscard import card_headline, draw_news_card

        picture = picture_for(image_query or card_line)
        palette = random.choice(list(PALETTES))
        mode = random.choice(["light", "dark"])
        headline = card_headline(card_line, text)
        print(f"News card: {headline!r}, theme {palette} ({mode})")
        im = draw_news_card(theme(palette, mode), headline, source, picture)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
        folder = "dryrun" if settings.dry_run else "cards"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "news.png"
            im.save(path)
            url = upload(db, settings.supabase_url, f"{folder}/{stamp}-news.png", path.read_bytes(), "image/png")
        print(f"News card: {url}")
        return url, picture
    except Exception as error:
        print(f"News card failed, posting as text: {str(error)[:300]}")
        return None, None


def topic_for_today(db) -> str:
    """Alternate between the two communities the audience follows most."""
    return "AI Threads" if posted_count(db) % 2 else "Tech Threads"


if __name__ == "__main__":
    main()
