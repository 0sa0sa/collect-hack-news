"""Source registry: name -> fetch function returning list[Item].

Each fetcher may raise; `fetch_all` is the single error boundary.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone

from digest.models import Item

log = logging.getLogger(__name__)
USER_AGENT = "tech-digest-bot/0.1"
TIMEOUT = 20


def get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.load(resp)


def _hn_item(hit: dict) -> Item:
    oid = str(hit["objectID"])
    discussion = f"https://news.ycombinator.com/item?id={oid}"
    title = hit.get("title") or ""
    tags = [t for t in ("ask", "show") if title.lower().startswith(f"{t} hn")]
    return Item(
        source="hn",
        id=oid,
        title=title,
        url=hit.get("url") or discussion,
        discussion_url=discussion,
        points=int(hit.get("points") or 0),
        comments=int(hit.get("num_comments") or 0),
        created_at=hit.get("created_at") or "",
        tags=tags,
    )


def fetch_hn() -> list[Item]:
    since = int(time.time()) - 86400
    urls = [
        "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=60",
        "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=60"
        f"&numericFilters=points%3E100,created_at_i%3E{since}",
    ]
    items: dict[str, Item] = {}
    for url in urls:
        for hit in get_json(url).get("hits", []):
            if hit.get("title"):
                items[str(hit["objectID"])] = _hn_item(hit)
    return list(items.values())


def fetch_lobsters() -> list[Item]:
    out = []
    for s in get_json("https://lobste.rs/hottest.json"):
        created = datetime.fromisoformat(s["created_at"]).astimezone(timezone.utc)
        out.append(
            Item(
                source="lobsters",
                id=s["short_id"],
                title=s["title"],
                url=s.get("url") or s["comments_url"],
                discussion_url=s["comments_url"],
                points=int(s.get("score") or 0),
                comments=int(s.get("comment_count") or 0),
                created_at=created.isoformat().replace("+00:00", "Z"),
                tags=list(s.get("tags") or []),
            )
        )
    return out


SOURCES: dict[str, Callable[[], list[Item]]] = {
    "hn": fetch_hn,
    "lobsters": fetch_lobsters,
}


def fetch_all(sources: dict[str, Callable[[], list[Item]]] = SOURCES) -> list[Item]:
    items: list[Item] = []
    for name, fetch in sources.items():
        try:
            got = fetch()
        except Exception as e:  # one broken source must not stop the run
            log.warning("source %s failed: %s", name, e)
            continue
        log.info("source %s: %d items", name, len(got))
        items.extend(got)
    return items
