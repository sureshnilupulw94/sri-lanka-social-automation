import os
from dataclasses import dataclass


def env(name: str, default: str | None = None, required: bool = False) -> str:
    value = os.getenv(name, default)
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value or ""


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_service_role_key: str
    buffer_api_key: str
    buffer_organization_id: str
    buffer_x_channel_id: str
    buffer_threads_channel_id: str
    x_bearer_token: str
    x_user_access_token: str
    x_user_id: str
    threads_access_token: str
    threads_user_id: str
    openrouter_api_key: str
    openrouter_model: str
    x_search_query: str
    automation_mode: str
    max_posts_per_run: int
    max_replies_per_run: int


def load_settings() -> Settings:
    return Settings(
        supabase_url=env("SUPABASE_URL", required=True),
        supabase_service_role_key=env("SUPABASE_SERVICE_ROLE_KEY", required=True),
        buffer_api_key=env("BUFFER_API_KEY", required=True),
        buffer_organization_id=env("BUFFER_ORGANIZATION_ID", required=True),
        buffer_x_channel_id=env("BUFFER_X_CHANNEL_ID", required=True),
        buffer_threads_channel_id=env("BUFFER_THREADS_CHANNEL_ID", required=True),
        x_bearer_token=env("X_BEARER_TOKEN", required=True),
        x_user_access_token=env("X_USER_ACCESS_TOKEN", required=True),
        x_user_id=env("X_USER_ID", required=True),
        threads_access_token=env("THREADS_ACCESS_TOKEN", required=True),
        threads_user_id=env("THREADS_USER_ID", required=True),
        openrouter_api_key=env("OPENROUTER_API_KEY", required=True),
        openrouter_model=env("OPENROUTER_MODEL", "google/gemma-4-31b-it:free"),
        x_search_query=env("X_SEARCH_QUERY", '(AI OR "artificial intelligence" OR "AI agents") lang:en -is:retweet -is:reply'),
        automation_mode=env("AUTOMATION_MODE", "REVIEW").upper(),
        max_posts_per_run=int(env("MAX_POSTS_PER_RUN", "1")),
        max_replies_per_run=int(env("MAX_REPLIES_PER_RUN", "2")),
    )
