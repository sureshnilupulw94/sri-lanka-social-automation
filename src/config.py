import os
from dataclasses import dataclass

DEFAULT_NEWS_FEED_URL = (
    "https://news.google.com/rss/search?"
    "q=%22artificial+intelligence%22+OR+%22AI+agents%22+OR+OpenAI+OR+Anthropic+OR+Gemini+when:2h"
    "&hl=en-US&gl=US&ceid=US:en"
)
# Backups, used together with the main feed so a single blocked feed doesn't stop a run.
BACKUP_FEED_URLS = [
    "https://www.bing.com/news/search?q=%22artificial+intelligence%22&format=rss",
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://www.techmeme.com/feed.xml",  # all tech; the AI picker skips non-AI stories
    "https://www.latent.space/feed",
    "https://huggingface.co/blog/feed.xml",
]
DEFAULT_OPENROUTER_MODEL = "google/gemma-4-31b-it:free"


def env(name: str, default: str = "", required: bool = False) -> str:
    # GitHub passes unset secrets as empty strings, so treat "" the same as missing.
    value = (os.getenv(name) or "").strip() or default
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_service_role_key: str
    threads_access_token: str
    threads_user_id: str
    openrouter_api_key: str
    openrouter_model: str
    gemini_api_key: str
    news_feed_urls: list[str]
    max_posts_per_run: int
    dry_run: bool


def load_settings() -> Settings:
    try:
        max_posts = int(env("MAX_POSTS_PER_RUN", "1"))
    except ValueError:
        max_posts = 1
    return Settings(
        supabase_url=env("SUPABASE_URL", required=True),
        supabase_service_role_key=env("SUPABASE_SERVICE_ROLE_KEY", required=True),
        threads_access_token=env("THREADS_ACCESS_TOKEN", required=True),
        threads_user_id=env("THREADS_USER_ID", required=True),
        openrouter_api_key=env("OPENROUTER_API_KEY"),
        openrouter_model=env("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL),
        gemini_api_key=env("GEMINI_API_KEY"),
        # NEWS_FEED_URL may hold one feed or several separated by commas or new lines.
        news_feed_urls=[u for u in env("NEWS_FEED_URL", DEFAULT_NEWS_FEED_URL).replace(",", "\n").split() if u]
        + BACKUP_FEED_URLS,
        # Safety cap: never more than 3 posts in one run, whatever the secret says.
        max_posts_per_run=max(1, min(max_posts, 3)),
        dry_run=env("DRY_RUN", "false").lower() in ("1", "true", "yes"),
    )
