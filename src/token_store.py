"""Keeps the Threads access token alive.

Threads long-lived tokens last 60 days. The live token is kept in the Supabase table
`app_secrets` and renewed once a week, so it never expires. If you paste a brand-new token
into the THREADS_ACCESS_TOKEN GitHub secret, the bot notices and switches to it.
"""

import hashlib
from datetime import datetime, timedelta, timezone

from .supabase_db import get_secret, set_secret
from .threads_api import refresh_token

TOKEN_KEY = "threads_access_token"
SOURCE_KEY = "threads_token_from_github"  # fingerprint of the GitHub secret we last adopted
REFRESH_EVERY = timedelta(days=7)


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_threads_token(db, github_token: str) -> str:
    stored = get_secret(db, TOKEN_KEY)
    source = get_secret(db, SOURCE_KEY)
    github_fp = _fingerprint(github_token)

    # First run, or you pasted a new token into GitHub: use that one from now on.
    if not stored or not source or source[0] != github_fp:
        set_secret(db, TOKEN_KEY, github_token)
        set_secret(db, SOURCE_KEY, github_fp)
        print("Threads token: using the token from GitHub secrets.")
        return github_token

    token, updated_at = stored
    if datetime.now(timezone.utc) - updated_at >= REFRESH_EVERY:
        try:
            token = refresh_token(token)
            set_secret(db, TOKEN_KEY, token)
            print("Threads token: renewed for another 60 days.")
        except Exception as error:
            print(f"Threads token: renewal failed, using the current one ({str(error)[:200]})")
    return token


def stored_threads_token(db, github_token: str) -> str:
    """Read-only version for the feature-posts bot: the news bot alone renews the token."""
    stored = get_secret(db, TOKEN_KEY)
    return stored[0] if stored else github_token
