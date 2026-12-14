"""Pure scoring: fit = interest + POPULARITY_WEIGHT * popularity.

- interest: sum of weights of topics with at least one keyword hit in
  title + URL host/path (each topic counts once).
- popularity: log1p(points) / log1p(reference points for the source), capped at 1.
  Per-source references make HN, Lobsters and X scores comparable. X points are the
  summed likes of the posts that shared a link; tech links there routinely reach a few
  hundred likes and a big one a few thousand, so its reference is 1000.
"""
from __future__ import annotations

import math
import re
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from digest.models import Item, ScoredItem, Topic

POPULARITY_WEIGHT = 0.5
POPULARITY_REF = {"hn": 500, "lobsters": 50, "x": 1000}
DEFAULT_REF = 100


def load_topics(path: Path) -> list[Topic]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return [
        Topic(t["name"], [k.lower() for k in t.get("keywords", [])], float(t.get("weight", 1.0)))
        for t in data.get("topic", [])
    ]


def _haystack(item: Item) -> str:
    parts = urlsplit(item.url)
    return f"{item.title} {parts.netloc} {parts.path}".lower()


def _hit(keyword: str, text: str) -> bool:
    if not keyword.isascii():  # CJK etc.: no word boundaries, plain substring
        return keyword in text
    return re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", text) is not None


def popularity(item: Item) -> float:
    ref = POPULARITY_REF.get(item.source, DEFAULT_REF)
    return min(1.0, math.log1p(max(item.points, 0)) / math.log1p(ref))


def score(item: Item, topics: list[Topic]) -> ScoredItem:
    text = _haystack(item)
    matched = [t for t in topics if any(_hit(k, text) for k in t.keywords)]
    interest = sum(t.weight for t in matched)
    fit = round(interest + POPULARITY_WEIGHT * popularity(item), 3)
    return ScoredItem(item, fit, [t.name for t in matched])


def rank(items: list[Item], topics: list[Topic]) -> list[ScoredItem]:
    return sorted((score(i, topics) for i in items), key=lambda s: (-s.fit, -s.item.points))
