"""Dedupe/merge and daily JSON files under data/daily/YYYY-MM-DD.json."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

from digest.models import Item, ScoredItem


def url_key(url: str) -> str:
    """Normalize a URL for dedupe: drop scheme, www., fragment, trailing slash."""
    p = urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.")
    path = p.path.rstrip("/")
    query = f"?{p.query}" if p.query else ""
    return f"{host}{path}{query}"


def merge(existing: list[Item], fresh: list[Item]) -> list[Item]:
    """Dedupe by URL. A fresh copy of the same (source, id) replaces the old one
    (updated points/comments); a different source with the same URL is dropped,
    so the first source seen keeps the slot."""
    by_key: dict[str, Item] = {}
    for item in [*existing, *fresh]:
        key = url_key(item.url)
        old = by_key.get(key)
        if old is None or (old.source, old.id) == (item.source, item.id):
            by_key[key] = item
    return list(by_key.values())


def today() -> str:
    """The digest's day. Days turn over at midnight in Japan, where it is read, so the morning run fills today's page."""
    return datetime.now(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m-%d")


def day_path(data_dir: Path, day: str) -> Path:
    return data_dir / "daily" / f"{day}.json"


def load_day(path: Path) -> list[Item]:
    if not path.exists():
        return []
    return [Item.from_dict(d) for d in json.loads(path.read_text(encoding="utf-8"))["items"]]


def write_day(path: Path, day: str, scored: list[ScoredItem]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"date": day, "items": [s.to_dict() for s in scored]}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def list_days(data_dir: Path) -> list[str]:
    return sorted((p.stem for p in (data_dir / "daily").glob("*.json")), reverse=True)
