"""Where the feature-posts bot finds new AI tools people can try.

Four free, public sources, each tried on its own so one failing doesn't stop a run:
Hacker News "Show HN" launches, Hugging Face trending Spaces (apps you can use in the browser),
new AI projects gaining stars on GitHub, and Product Hunt launches.
"""

import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; suresh4rl-threads-bot/1.0; +https://www.threads.net/@suresh4rl)"}
AI_WORDS = re.compile(
    r"\b(ai|a\.i\.|llm|llms|gpt|chatgpt|claude|gemini|gemma|llama|mistral|qwen|deepseek|agent|agents|"
    r"agentic|copilot|genai|generative|diffusion|transformer|rag|embedding|embeddings|whisper|tts|"
    r"text-to-speech|speech-to-text|voice clone|chatbot|prompt|prompts|ml|machine learning|neural|"
    r"model|models|mcp|openai|anthropic|ollama|vision|ocr)\b",
    re.IGNORECASE,
)
SKIP_WORDS = re.compile(r"\b(crypto|token sale|nft|casino|betting|adult|nsfw|porn|onlyfans|forex|airdrop)\b", re.I)


def _get(url: str, **kwargs) -> requests.Response:
    headers = {**UA, **kwargs.pop("headers", {})}
    for wait in (0, 4):
        time.sleep(wait)
        response = requests.get(url, headers=headers, timeout=30, **kwargs)
        if response.status_code not in (429, 500, 502, 503):
            break
    response.raise_for_status()
    return response


def hacker_news(hours: int = 48) -> list[dict]:
    since = int((datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp())
    data = _get(
        "https://hn.algolia.com/api/v1/search_by_date",
        params={"tags": "show_hn", "hitsPerPage": 100, "numericFilters": f"created_at_i>{since},points>=5"},
    ).json()
    items = []
    for hit in data.get("hits", []):
        title = re.sub(r"^show hn:\s*", "", hit.get("title") or "", flags=re.I).strip()
        if not title or not AI_WORDS.search(title):
            continue
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit['objectID']}"
        items.append(
            {
                "id": f"hn:{hit['objectID']}",
                "name": title,
                "url": url,
                "description": _strip_html(hit.get("story_text") or "")[:400],
                "source": "Hacker News",
                "score": int(hit.get("points") or 0),
            }
        )
    return items


def hugging_face_spaces() -> list[dict]:
    data = _get(
        "https://huggingface.co/api/spaces", params={"sort": "trendingScore", "direction": -1, "limit": 40, "full": "true"}
    ).json()
    items = []
    for space in data:
        card = space.get("cardData") or {}
        sid = space.get("id", "")
        if card.get("disable_embedding") or space.get("private"):
            continue
        desc = card.get("short_description") or card.get("title") or ""
        items.append(
            {
                "id": f"hf:{sid}",
                "name": card.get("title") or sid.split("/")[-1],
                "url": f"https://huggingface.co/spaces/{sid}",
                "description": desc[:400],
                "source": "Hugging Face",
                "score": int(space.get("likes") or 0),
                "readme": f"https://huggingface.co/spaces/{sid}/raw/main/README.md",
            }
        )
    return items


def github_new_repos(days: int = 10) -> list[dict]:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    headers = {"Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    items = []
    for topic in ("llm", "ai-agents", "generative-ai"):
        data = _get(
            "https://api.github.com/search/repositories",
            params={"q": f"topic:{topic} created:>{since} stars:>40", "sort": "stars", "order": "desc", "per_page": 15},
            headers=headers,
        ).json()
        for repo in data.get("items", []):
            items.append(
                {
                    "id": f"gh:{repo['full_name'].lower()}",
                    "name": repo["full_name"],
                    "url": repo["html_url"],
                    "description": (repo.get("description") or "")[:400],
                    "source": "GitHub",
                    "score": int(repo.get("stargazers_count") or 0),
                    "readme": f"https://raw.githubusercontent.com/{repo['full_name']}/HEAD/README.md",
                }
            )
    return items


def product_hunt() -> list[dict]:
    root = ET.fromstring(_get("https://www.producthunt.com/feed").content)
    items = []
    for entry in root.iter():
        tag = entry.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        title = link = desc = ""
        for child in entry:
            ctag = child.tag.split("}")[-1]
            if ctag == "title":
                title = (child.text or "").strip()
            elif ctag == "link":
                link = (child.get("href") or child.text or "").strip()
            elif ctag in ("description", "content", "summary"):
                desc = _strip_html(child.text or "")
        if title and link and AI_WORDS.search(f"{title} {desc}"):
            items.append(
                {
                    "id": f"ph:{link.rstrip('/').split('/')[-1]}",
                    "name": title,
                    "url": link,
                    "description": desc[:400],
                    "source": "Product Hunt",
                    "score": 0,
                }
            )
    return items


def _directory(home: str, source: str, limit: int = 12) -> list[dict]:
    """AI tool directories (Future Tools, Here's My AI): the tools on their homepage, with each
    tool's own description and website taken from its page's structured data."""
    from .extra_news import _clean_link, json_ld

    page = _get(home).text
    slugs = []
    for slug in re.findall(r'href="(?:https?://[^/"]+)?(/tools/[a-z0-9-]+)"', page):
        if slug not in slugs:
            slugs.append(slug)
    origin = re.match(r"https?://[^/]+", home).group(0)
    items = []
    for rank, slug in enumerate(slugs[:limit]):
        try:
            data = next(
                (o for o in json_ld(_get(origin + slug).text) if "SoftwareApplication" in str(o.get("@type"))), None
            )
        except Exception as error:
            print(f"{source}: could not read {slug} ({str(error)[:80]})")
            continue
        if not data or not data.get("name"):
            continue
        site = _clean_link(str(data.get("url") or origin + slug))
        items.append(
            {
                "id": f"tool:{site.lower().rstrip('/').split('//')[-1]}",
                "name": str(data["name"]),
                "url": site,
                "description": str(data.get("description") or "")[:400],
                "source": source,
                "score": limit - rank,  # higher on the homepage = more popular
            }
        )
    return items


def future_tools() -> list[dict]:
    return _directory("https://www.futuretools.io/", "Future Tools")


def heres_my_ai() -> list[dict]:
    return _directory("https://heresmyai.com/", "Here's My AI")


def github_trending() -> list[dict]:
    """Today's trending repositories on GitHub that are about AI."""
    page = _get("https://github.com/trending", params={"since": "daily"}).text
    items = []
    for block in re.findall(r'<article class="Box-row">(.*?)</article>', page, re.DOTALL):
        repo = re.search(r'<h2[^>]*>.*?href="/([^"/]+/[^"/]+)"', block, re.DOTALL)
        if not repo:
            continue
        desc = re.search(r"<p[^>]*>(.*?)</p>", block, re.DOTALL)
        description = _strip_html(desc.group(1)) if desc else ""
        today = re.search(r"([\d,]+)\s+stars today", block)
        name = repo.group(1)
        if not AI_WORDS.search(f"{name} {description}"):
            continue
        items.append(
            {
                "id": f"gh:{name.lower()}",
                "name": name,
                "url": f"https://github.com/{name}",
                "description": description[:400],
                "source": "GitHub Trending",
                "score": int(today.group(1).replace(",", "")) if today else 0,
                "readme": f"https://raw.githubusercontent.com/{name}/HEAD/README.md",
            }
        )
    return items


def tldr_launches() -> list[dict]:
    """New AI products and tools from today's TLDR AI issue (its news items are left to the news bot)."""
    from .extra_news import tldr_ai

    items = []
    for story in tldr_ai():
        text = f"{story['title']} {story.get('summary', '')}"
        if re.search(r"\b(launch|launched|releases?d?|introduc|open[- ]source|now available|try|app|tool|agent)\w*", text, re.I):
            items.append(
                {
                    "id": f"tldr:{story['link'].lower()}",
                    "name": story["title"],
                    "url": story["link"],
                    "description": story.get("summary", "")[:400],
                    "source": "TLDR AI",
                    "score": 0,
                }
            )
    return items


def trendshift() -> list[dict]:
    """Trendshift's daily list: repos ranked by momentum (stars plus the discussion around them)."""
    page = _get("https://trendshift.io/").text
    items, seen = [], set()
    for rank, match in enumerate(re.finditer(r'href="(?:https://trendshift\.io)?/repositories/(\d+)"', page)):
        window = _strip_html(page[match.end(): match.end() + 600])
        name = re.search(r"\b([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\b", window)
        if not name or name.group(1).lower() in seen:
            continue
        repo = name.group(1)
        seen.add(repo.lower())
        if not AI_WORDS.search(window[:400]):
            continue
        items.append({
            "id": f"gh:{repo.lower()}", "name": repo, "url": f"https://github.com/{repo}",
            "description": window[window.find(repo) + len(repo):400].strip(" >"), "source": "Trendshift",
            "score": max(0, 100 - rank), "readme": f"https://raw.githubusercontent.com/{repo}/HEAD/README.md",
        })
        if len(items) >= 15:
            break
    return items


def hf_daily_papers() -> list[dict]:
    """Today's upvoted papers on Hugging Face that ship a GitHub repo (research you can actually run)."""
    data = _get("https://huggingface.co/api/daily_papers", params={"limit": 50}).json()
    items = []
    for entry in data:
        paper = entry.get("paper") or entry
        found = re.search(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", json.dumps(entry))
        if not found:
            continue
        repo = found.group(0).split("github.com/")[1].rstrip(".")
        items.append({
            "id": f"gh:{repo.lower()}", "name": repo, "url": f"https://github.com/{repo}",
            "description": f"{paper.get('title', '')}: {(paper.get('summary') or '')[:300]}",
            "source": "Hugging Face Daily Papers", "score": int(paper.get("upvotes") or 0),
            "readme": f"https://raw.githubusercontent.com/{repo}/HEAD/README.md",
        })
    return items


def my_tools_list() -> list[dict]:
    """Tools Suresh adds to tools_list.md himself (one per line: name | link | what it is). Featured first."""
    path = os.path.join(os.path.dirname(__file__), "..", "tools_list.md")
    if not os.path.exists(path):
        return []
    items = []
    for line in open(path, encoding="utf-8"):
        if line.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in line.strip().lstrip("-* ").split("|")]
        if len(parts) >= 2 and parts[1].startswith("http"):
            repo = re.search(r"github\.com/([^/]+/[^/#?]+)", parts[1])
            items.append({
                "id": f"mine:{parts[1].lower().rstrip('/')}", "name": parts[0], "url": parts[1],
                "description": parts[2] if len(parts) > 2 else "", "source": "My tools list", "score": 10**6,
                "readme": f"https://raw.githubusercontent.com/{repo.group(1)}/HEAD/README.md" if repo else "",
            })
    return items


SOURCES = [my_tools_list, future_tools, heres_my_ai, github_trending, trendshift, hf_daily_papers, hugging_face_spaces,
           tldr_launches, hacker_news, github_new_repos, product_hunt]


def gather() -> list[dict]:
    """All candidates from every source that answers, safe topics only, de-duplicated by link."""
    found, seen = [], set()
    for source in SOURCES:
        try:
            items = source()
            print(f"Source OK ({len(items)} tools): {source.__name__}")
        except Exception as error:
            print(f"Source skipped ({str(error)[:150]}): {source.__name__}")
            continue
        for item in items:
            key = item["url"].lower().rstrip("/")
            if key in seen or SKIP_WORDS.search(f"{item['name']} {item['description']}"):
                continue
            seen.add(key)
            found.append(item)
    if not found:
        raise RuntimeError("Every tool source failed this run.")
    return found


def details(item: dict, limit: int = 5000) -> str:
    """Facts for the writer: the project's README, or the readable text of its page."""
    parts = [f"Name: {item['name']}", f"Link: {item['url']}", f"Found on: {item['source']}"]
    if item.get("description"):
        parts.append(f"Short description: {item['description']}")
    text = ""
    for url in [item.get("readme"), item["url"]]:
        if not url:
            continue
        try:
            response = _get(url)
            raw = response.text
            text = _clean_markdown(raw) if url.endswith(".md") else page_text(raw)
            if len(text) > 300:
                break
        except Exception as error:
            print(f"Could not read {url[:80]}: {str(error)[:120]}")
    if text:
        parts.append("Page text:\n" + text[:limit])
    return "\n".join(parts)


class _TextGrabber(HTMLParser):
    KEEP = {"p", "li", "h1", "h2", "h3", "td", "blockquote"}
    SKIP = {"script", "style", "nav", "footer", "header", "noscript", "svg", "form"}

    def __init__(self):
        super().__init__()
        self.chunks: list[str] = []
        self.meta: list[str] = []
        self._stack: list[str] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            a = dict(attrs)
            if (a.get("name") or a.get("property") or "").lower() in ("description", "og:description"):
                self.meta.append(a.get("content") or "")
        self._stack.append(tag)
        if tag in self.KEEP:
            self._buf = []

    def handle_endtag(self, tag):
        if tag in self.KEEP and not any(t in self.SKIP for t in self._stack):
            line = " ".join("".join(self._buf).split())
            if len(line) > 25:
                self.chunks.append(line)
        if tag in self._stack:
            while self._stack and self._stack.pop() != tag:
                pass

    def handle_data(self, data):
        if self._stack and not any(t in self.SKIP for t in self._stack):
            self._buf.append(data)


def page_text(raw_html: str) -> str:
    grabber = _TextGrabber()
    try:
        grabber.feed(raw_html)
    except Exception:
        pass
    meta = " ".join(m for m in grabber.meta if m)[:500]
    return (meta + "\n" + "\n".join(grabber.chunks)).strip()


def _strip_html(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def _clean_markdown(text: str) -> str:
    text = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.DOTALL)  # Hugging Face front matter
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)  # images and badges
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # keep link text
    text = re.sub(r"\x60{3}.*?\x60{3}", "", text, flags=re.DOTALL)  # code blocks
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())
