"""Data shapes shared by every stage. Author usernames are never stored."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Item:
    source: str
    id: str
    title: str
    url: str
    discussion_url: str
    points: int
    comments: int
    created_at: str
    tags: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict) -> Item:
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Topic:
    name: str
    keywords: list[str]
    weight: float


@dataclass(frozen=True)
class ScoredItem:
    item: Item
    fit: float
    topics: list[str]

    def to_dict(self) -> dict:
        return {**self.item.to_dict(), "fit": self.fit, "topics": self.topics}
