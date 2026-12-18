"""Watchdog run by the feature-posts bot: fails loudly (GitHub emails you) if the news bot has gone quiet."""

import sys
from datetime import datetime, timedelta, timezone

from .config import env
from .supabase_db import get_client, last_posted_at

QUIET_LIMIT = timedelta(hours=4)


def main() -> None:
    db = get_client(env("SUPABASE_URL", required=True), env("SUPABASE_SERVICE_ROLE_KEY", required=True))
    last = last_posted_at(db, "google_news")
    if last is None:
        print("The news bot has never posted.")
        sys.exit(1)
    quiet = datetime.now(timezone.utc) - last
    hours = quiet.total_seconds() / 3600
    print(f"News bot last posted {hours:.1f} hours ago.")
    if quiet > QUIET_LIMIT:
        print("WARNING: no news post for over 4 hours. Check the 'Social automation' runs in GitHub Actions.")
        sys.exit(1)


if __name__ == "__main__":
    main()
