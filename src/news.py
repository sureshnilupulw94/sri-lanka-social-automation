import time
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, quote_plus, urlparse

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8",
}
RETRY_STATUS = {429, 500, 502, 503, 504}


def fetch_feeds(
    urls: list[str], max_age_hours: int = 12, limit: int = 120, direct_max_age_hours: int = 36
) -> list[dict]:
    """Read every feed, skip ones that fail, and return fresh stories newest first.

    Feeds are tried independently, so if Google News rate-limits GitHub's servers
    the backup feeds still supply stories.
    """
    stories: list[dict] = []
    working = 0
    for url in urls:
        try:
            items = parse_feed(_get(url))
            working += 1
            print(f"Feed OK ({len(items)} stories): {url[:80]}")
            stories.extend(items)
        except Exception as error:
            print(f"Feed skipped ({error}): {url[:80]}")
    # Sites without a usable feed (TLDR AI, Future Tools news, Daily Zaps, The Batch), read from their pages.
    from .extra_news import gather_extra

    extra = gather_extra()
    if extra:
        working += 1
        stories.extend(extra)
    if not working:
        raise RuntimeError("All news feeds failed this run.")

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours)
    # Stories with the publisher's own link (Bing, TechCrunch) come with a photo and update less
    # often than Google News, so they may be a bit older and still count as fresh.
    direct_cutoff = now - timedelta(hours=direct_max_age_hours)
    fresh, seen_titles, seen_links = [], set(), set()
    for story in sorted(stories, key=_sort_key, reverse=True):
        title_key = story["title"].lower().strip()
        if title_key in seen_titles or story["link"] in seen_links:
            continue
        limit_time = cutoff if "news.google.com" in story["link"] else direct_cutoff
        if story["published_at"] and story["published_at"] < limit_time:
            continue
        seen_titles.add(title_key)
        seen_links.add(story["link"])
        fresh.append(story)
    return fresh[:limit]


def fetch_feed(url: str, limit: int = 40) -> list[dict]:
    return fetch_feeds([url], limit=limit)


def _get(url: str) -> bytes:
    last_error = None
    for wait in (0, 5, 15):
        if wait:
            time.sleep(wait)
        try:
            response = requests.get(url, headers=HEADERS, timeout=30)
        except requests.RequestException as error:
            last_error = error
            continue
        if response.status_code in RETRY_STATUS:
            last_error = f"HTTP {response.status_code}"
            continue
        response.raise_for_status()
        return response.content
    raise RuntimeError(str(last_error))


def parse_feed(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    channel_name = _clean_channel_name(root.findtext("./channel/title") or "")
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = _real_link((item.findtext("link") or "").strip())
        guid = (item.findtext("guid") or "").strip()
        source = (item.findtext("source") or _namespaced_text(item, "Source") or channel_name).strip()
        if not title or not link:
            continue
        if not source or "bing" in source.lower() or "google news" in source.lower():
            source = urlparse(link).netloc.removeprefix("www.")
        # Google appends " - Publisher" to every headline; strip it for cleaner prompts.
        if source and title.endswith(f" - {source}"):
            title = title[: -len(f" - {source}")].strip()
        try:
            published_at = parsedate_to_datetime(item.findtext("pubDate") or "")
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            published_at = None
        items.append(
            {
                "id": guid if guid and "news.google.com" in link else link,
                "title": title,
                "link": link,
                "source": source,
                "published_at": published_at,
            }
        )
    return items


def _real_link(link: str) -> str:
    # Bing wraps links in a click tracker; the publisher URL is in the "url" parameter.
    if "bing.com/news/apiclick" in link:
        target = parse_qs(urlparse(link).query).get("url")
        if target:
            return target[0]
    return link


def _namespaced_text(item: ET.Element, local_name: str) -> str:
    for child in item:
        if child.tag.split("}")[-1] == local_name and child.text:
            return child.text
    return ""


def _clean_channel_name(title: str) -> str:
    # "AI News & Artificial Intelligence | TechCrunch" -> "TechCrunch"
    return title.split("|")[-1].strip() if "|" in title else title.strip()


def _sort_key(story: dict) -> float:
    return story["published_at"].timestamp() if story["published_at"] else 0


def direct_link(story: dict) -> str:
    """Swap a Google News redirect for the publisher's own URL, so Threads can show the article photo.

    Google News links go through news.google.com, which Threads can't preview. We look the
    headline up on Bing News (whose feed carries the real publisher URL) and use the best match.
    Falls back to the original link if nothing matches closely.
    """
    link = story["link"]
    if "news.google.com" not in link:
        return link
    try:
        url = f"https://www.bing.com/news/search?q={quote_plus(story['title'])}&format=rss"
        best, best_score = None, 0.0
        for item in parse_feed(_get(url)):
            score = SequenceMatcher(None, item["title"].lower(), story["title"].lower()).ratio()
            if score > best_score and "bing.com" not in item["link"]:
                best, best_score = item, score
        if best and best_score >= 0.75:
            print(f"Direct link found ({best_score:.2f}): {best['link'][:90]}")
            return best["link"]
        print("No close direct-link match; keeping the Google News link.")
    except Exception as error:
        print(f"Direct link lookup failed ({error}); keeping the Google News link.")
    return link
