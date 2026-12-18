"""Extra AI news sources that have no usable RSS feed, read from their web pages.

Each returns stories in the same shape as news.parse_feed(): id, title, link, source, published_at
(plus a short summary when the page has one). Every source is tried on its own, so one site
changing its layout never stops a run.
"""

import html
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
}


def _get(url: str) -> str:
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.text


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _clean_link(link: str) -> str:
    """Drop tracking parameters (utm_*, ref) so links are tidy and de-duplicate properly."""
    link = html.unescape(link)
    if "?" not in link:
        return link
    base, query = link.split("?", 1)
    keep = [p for p in query.split("&") if p and not re.match(r"(utm_[a-z]+|ref|sp)=", p)]
    return base + ("?" + "&".join(keep) if keep else "")


def page_meta(url: str) -> dict:
    """Title, description and publish time from a page's meta tags or JSON-LD."""
    page = _get(url)

    def meta(name):
        m = re.search(rf'<meta[^>]+(?:property|name)="{name}"[^>]+content="([^"]*)"', page) or re.search(
            rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{name}"', page
        )
        return html.unescape(m.group(1)).strip() if m else ""

    raw_date = meta("article:published_time") or (re.search(r'"datePublished"\s*:\s*"([^"]+)"', page) or [None, ""])[1]
    published = None
    if raw_date:
        try:
            published = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except ValueError:
            published = None
    return {"title": meta("og:title"), "description": meta("og:description") or meta("description"), "published_at": published}


def tldr_ai(issues: int = 1) -> list[dict]:
    """Stories from the latest TLDR AI issue(s): each has the article's own link and a summary."""
    feed = _get("https://tldr.tech/api/rss/ai")
    stories = []
    for item in re.findall(r"<item>(.*?)</item>", feed, re.DOTALL)[:issues]:
        link = re.search(r"<link>([^<]+)</link>", item).group(1).strip()
        try:
            day = parsedate_to_datetime(re.search(r"<pubDate>([^<]+)</pubDate>", item).group(1))
        except (AttributeError, TypeError, ValueError):
            day = None
        page = _get(link)
        for block in re.findall(r"<article[^>]*>(.*?)</article>", page, re.DOTALL):
            href = re.search(r'href="([^"]+)"', block)
            title = re.search(r"<h3[^>]*>(.*?)</h3>", block, re.DOTALL)
            if not href or not title:
                continue
            title_text = _text(title.group(1))
            if "(sponsor)" in title_text.lower():
                continue
            title_text = re.sub(r"\s*\(\d+ minute read\)\s*$", "", title_text)
            summary = _text(block[title.end():])[:400]
            url = _clean_link(href.group(1))
            stories.append(
                {
                    "id": url,
                    "title": title_text,
                    "link": url,
                    "source": "TLDR AI",
                    "published_at": day,
                    "summary": summary,
                }
            )
    return stories


def future_tools_news() -> list[dict]:
    """The AI news list on futuretools.io ("MODEL RELEASE · 6H AGO Title...")."""
    page = _get("https://www.futuretools.io/")
    now = datetime.now(timezone.utc)
    stories = []
    for href, inner in re.findall(r'<a[^>]+href="([^"]+utm_source=futuretools\.io[^"]*)"[^>]*>(.*?)</a>', page, re.DOTALL):
        text = _text(inner)
        m = re.match(r"(.+?)\s*·\s*(\d+)\s*([HMD])\s*AGO\s+(.+)|(.+?)\s*·\s*YESTERDAY\s+(.+)", text, re.I)
        if not m:
            continue
        if m.group(4):
            amount, unit, title = int(m.group(2)), m.group(3).upper(), m.group(4)
            age = {"M": timedelta(minutes=amount), "H": timedelta(hours=amount), "D": timedelta(days=amount)}[unit]
        else:
            age, title = timedelta(hours=30), m.group(6)
        url = _clean_link(href)
        stories.append({"id": url, "title": title.strip(), "link": url, "source": "Future Tools", "published_at": now - age})
    return stories


def _listed_pages(home: str, pattern: str, skip: re.Pattern, limit: int, source: str) -> list[dict]:
    page = _get(home)
    origin = re.match(r"https?://[^/]+", home).group(0)
    paths = []
    for path in re.findall(pattern, page):
        if path not in paths and not skip.search(path):
            paths.append(path)
    stories = []
    for path in paths[:limit]:
        url = path if path.startswith("http") else origin + path
        try:
            info = page_meta(url)
        except Exception as error:
            print(f"{source}: could not read {url[:70]} ({str(error)[:80]})")
            continue
        if info["title"] and info["published_at"]:
            stories.append(
                {
                    "id": url,
                    "title": info["title"].split(" | ")[0].strip(),
                    "link": url,
                    "source": source,
                    "published_at": info["published_at"],
                    "summary": info["description"][:400],
                }
            )
    return stories


def daily_zaps() -> list[dict]:
    return _listed_pages(
        "https://www.dailyzaps.com/", r'href="(/p/[a-z0-9-]+)"', re.compile(r"job-board|sponsor|advertis"), 6, "Daily Zaps"
    )


def the_batch() -> list[dict]:
    return _listed_pages(
        "https://www.deeplearning.ai/the-batch/",
        r'href="(/the-batch/[a-z0-9-]+/?)"',
        re.compile(r"/the-batch/(issue-|about|search|tag|introducing|page)"),
        6,
        "The Batch",
    )


SOURCES = [tldr_ai, future_tools_news, daily_zaps, the_batch]


def gather_extra() -> list[dict]:
    stories = []
    for source in SOURCES:
        try:
            items = source()
            print(f"Page source OK ({len(items)} stories): {source.__name__}")
            stories.extend(items)
        except Exception as error:
            print(f"Page source skipped ({str(error)[:120]}): {source.__name__}")
    return stories


def json_ld(page: str) -> list[dict]:
    """All JSON-LD objects on a page, with @graph lists flattened."""
    found = []
    for raw in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.DOTALL):
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue
        for obj in data if isinstance(data, list) else [data]:
            if isinstance(obj, dict):
                found.append(obj)
                found.extend(o for o in obj.get("@graph", []) if isinstance(o, dict))
    return found
