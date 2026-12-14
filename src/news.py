import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; threads-news-bot/1.0)"}


def fetch_feed(url: str, limit: int = 40) -> list[dict]:
    """Read a Google News RSS feed and return the newest stories first."""
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return parse_feed(response.content, limit)


def parse_feed(xml_bytes: bytes, limit: int = 40) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        guid = (item.findtext("guid") or link).strip()
        source = (item.findtext("source") or "").strip()
        published = item.findtext("pubDate") or ""
        if not title or not guid:
            continue
        # Google appends " - Publisher" to every headline; strip it for cleaner prompts.
        if source and title.endswith(f" - {source}"):
            title = title[: -len(f" - {source}")].strip()
        try:
            published_at = parsedate_to_datetime(published)
        except (TypeError, ValueError):
            published_at = None
        items.append(
            {
                "id": guid,
                "title": title,
                "link": link,
                "source": source,
                "published_at": published_at,
            }
        )
    items.sort(key=lambda i: i["published_at"].timestamp() if i["published_at"] else 0, reverse=True)
    return items[:limit]
