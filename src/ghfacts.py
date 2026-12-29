"""Hard numbers about a GitHub repo, for the slides and the writer: stars, licence, latest release,
language, plus the install command from its README and its GitHub preview card image.

Uses the GitHub REST API with the workflow's GITHUB_TOKEN when there is one (1,000 requests an hour),
without it otherwise (60 an hour). Every function returns None or an empty value instead of raising,
so a post never fails because GitHub was slow.
"""

import io
import re
from datetime import datetime, timezone

import requests

from .config import env

API = "https://api.github.com"
UA = {"User-Agent": "suresh4rl-threads-bot/1.0", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
REPO_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
SKIP_OWNERS = {"features", "topics", "trending", "apps", "marketplace", "sponsors", "orgs", "settings", "login", "about"}
INSTALL_RE = re.compile(
    r"^\s*(?:\$\s*)?((?:pip3? install|uv (?:pip install|add|tool install)|uvx|pipx install|npm (?:i|install)|npx|pnpm (?:add|dlx)|"
    r"yarn (?:add|dlx)|bunx|brew install|cargo install|go install|docker (?:run|pull)|curl -[a-zA-Z]*s[a-zA-Z]* |"
    r"winget install|ollama (?:run|pull)|git clone)\b[^\n`]{0,90})",
    re.MULTILINE,
)


def _headers() -> dict:
    token = env("GITHUB_TOKEN")
    return {**UA, "Authorization": f"Bearer {token}"} if token else dict(UA)


def repo_of(url: str) -> str | None:
    """'owner/repo' from any github.com link, or None."""
    match = REPO_RE.search(url or "")
    if not match or match.group(1).lower() in SKIP_OWNERS:
        return None
    return f"{match.group(1)}/{re.sub(r'(\.git|[#?].*)$', '', match.group(2))}"


def short(n: int) -> str:
    """12345 -> 12.3k, 1200000 -> 1.2M (how stars are usually written)."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(n)


def facts(full_name: str) -> dict | None:
    """Stars, forks, licence, language, topics, dates and the latest release of one repo."""
    try:
        response = requests.get(f"{API}/repos/{full_name}", headers=_headers(), timeout=20)
        if response.status_code != 200:
            print(f"GitHub facts unavailable for {full_name}: HTTP {response.status_code}")
            return None
        repo = response.json()
    except Exception as error:
        print(f"GitHub facts unavailable for {full_name}: {str(error)[:120]}")
        return None
    out = {
        "full_name": repo.get("full_name") or full_name,
        "stars": int(repo.get("stargazers_count") or 0),
        "forks": int(repo.get("forks_count") or 0),
        "licence": ((repo.get("license") or {}).get("spdx_id") or "").replace("NOASSERTION", ""),
        "language": repo.get("language") or "",
        "topics": repo.get("topics") or [],
        "description": repo.get("description") or "",
        "homepage": repo.get("homepage") or "",
        "created": (repo.get("created_at") or "")[:10],
        "pushed": (repo.get("pushed_at") or "")[:10],
        "release": "",
        "release_date": "",
        "archived": bool(repo.get("archived")),
    }
    try:
        rel = requests.get(f"{API}/repos/{full_name}/releases/latest", headers=_headers(), timeout=15)
        if rel.status_code == 200:
            data = rel.json()
            out["release"] = data.get("tag_name") or ""
            out["release_date"] = (data.get("published_at") or "")[:10]
    except Exception:
        pass
    return out


def nice_date(iso: str) -> str:
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%b %-d, %Y")
    except ValueError:
        return ""


def days_since(iso: str) -> int | None:
    try:
        then = datetime.strptime(iso, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - then).days
    except ValueError:
        return None


def facts_text(f: dict) -> str:
    """The facts as lines the writer may quote (numbers written both ways so the number check passes)."""
    lines = [f"GitHub repository: {f['full_name']}", f"GitHub stars: {f['stars']:,} ({short(f['stars'])})",
             f"Forks: {f['forks']:,}"]
    if f["licence"]:
        lines.append(f"Licence: {f['licence']}")
    if f["language"]:
        lines.append(f"Main language: {f['language']}")
    if f["release"]:
        lines.append(f"Latest release: {f['release']} on {nice_date(f['release_date'])}")
    if f["created"]:
        lines.append(f"Repository created: {nice_date(f['created'])}")
    if f["topics"]:
        lines.append("Topics: " + ", ".join(f["topics"][:8]))
    return "\n".join(lines)


def install_command(readme: str) -> str:
    """The first install or run command in a README's code, or ''."""
    blocks = re.findall(r"```[a-zA-Z]*\n(.*?)```", readme or "", re.DOTALL)
    for text in blocks + [readme or ""]:
        match = INSTALL_RE.search(text)
        if match:
            command = match.group(1).strip().rstrip("\\").strip()
            if 8 <= len(command) <= 90 and "<" not in command:
                return command
    return ""


def preview_card(full_name: str):
    """GitHub's own social card for the repo (1200 x 600), as a PIL image, or None."""
    from PIL import Image

    try:
        response = requests.get(f"https://opengraph.githubassets.com/1/{full_name}", headers=UA, timeout=25)
        if response.status_code != 200 or "image" not in response.headers.get("content-type", ""):
            return None
        im = Image.open(io.BytesIO(response.content)).convert("RGB")
        return im if im.width >= 600 else None
    except Exception as error:
        print(f"Preview card unavailable for {full_name}: {str(error)[:120]}")
        return None


def search(query: str, limit: int = 12) -> list[dict]:
    """Repos for a GitHub search query, most stars first."""
    try:
        response = requests.get(f"{API}/search/repositories", headers=_headers(), timeout=25,
                                params={"q": query, "sort": "stars", "order": "desc", "per_page": limit})
        response.raise_for_status()
        items = response.json().get("items") or []
    except Exception as error:
        print(f"GitHub search failed ({query}): {str(error)[:150]}")
        return []
    return [{"full_name": r["full_name"], "stars": int(r.get("stargazers_count") or 0),
             "description": r.get("description") or "", "licence": ((r.get("license") or {}).get("spdx_id") or ""),
             "url": r.get("html_url") or f"https://github.com/{r['full_name']}", "archived": bool(r.get("archived"))}
            for r in items]
