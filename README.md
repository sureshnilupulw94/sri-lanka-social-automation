# Sri Lanka X ↔ Threads Social Automation

Beginner starter project for GitHub Actions + Supabase + Buffer + X + Threads + OpenRouter.

## What this version does
- Runs in REVIEW mode by default.
- Searches recent X posts using X API.
- Stores source IDs in Supabase to prevent duplicates.
- Uses OpenRouter for rewriting/classification.
- Sends posts to Buffer for scheduling/publishing when AUTO is enabled.
- Contains a separate review-oriented engagement workflow scaffold.

## Secrets expected in GitHub
BUFFER_API_KEY
BUFFER_ORGANIZATION_ID
BUFFER_X_CHANNEL_ID
BUFFER_THREADS_CHANNEL_ID
X_BEARER_TOKEN
X_USER_ACCESS_TOKEN
X_USER_ID
THREADS_ACCESS_TOKEN
THREADS_USER_ID
SUPABASE_URL
SUPABASE_SERVICE_ROLE_KEY
OPENROUTER_API_KEY
OPENROUTER_MODEL
X_SEARCH_QUERY
AUTOMATION_MODE
MAX_POSTS_PER_RUN
MAX_REPLIES_PER_RUN

## Safety defaults
AUTOMATION_MODE=REVIEW
MAX_POSTS_PER_RUN=1
MAX_REPLIES_PER_RUN=2

Do not commit .env files or secrets.
