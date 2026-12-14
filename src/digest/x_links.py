"""Pure half of the X crawler: posts in, publishable link Items out.

Data shape:
  Post(links, likes, reposts)   one X post as seen in the browser; lives in memory only.
                                links are external URLs (or t.co URLs still to resolve).
  Item(source="x", ...)         one external link, written to data/x/YYYY-MM-DD.json:
                                points = summed likes of the posts that shared it,
                                comments = number of distinct posts that shared it.

Post text, author names, handles and status ids are never part of either shape.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from digest.models import Item, Topic
from digest.privacy import PATTERNS
from digest.scoring import score
from digest.store import url_key

INTERNAL_HOSTS = ("x.com", "twitter.com", "twimg.com", "t.co")
TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|ref_src|ref_url)$")


@dataclass(frozen=True)
class Post:
    links: tuple[str, ...]
    likes: int
    reposts: int


def _host_matches(host: str, domains) -> bool:
    host = host.lower().removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in domains)


def is_internal(url: str) -> bool:
    return _host_matches(urlsplit(url).netloc, INTERNAL_HOSTS)


def needs_resolve(url: str) -> bool:
    return urlsplit(url).netloc.lower() == "t.co"


def _count(label: str) -> int:
    m = re.search(r"\d[\d,.]*", label or "")
    return int(re.sub(r"[,.]", "", m.group())) if m else 0


def _url_from_text(text: str) -> str | None:
    """X shows an expanded link as e.g. 'https://github.com/a/b…' (hidden scheme span
    included in textContent). Trust it only when it carries a path or was truncated;
    a bare domain or a card headline is resolved over the network instead."""
    t = text.strip().rstrip("…").strip()
    if not t or " " in t or "." not in t:
        return None
    if not t.startswith(("http://", "https://")):
        t = "https://" + t
    p = urlsplit(t)
    if "." not in p.netloc or (p.path in ("", "/") and not text.strip().endswith("…")):
        return None
    return t


class _PostParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.posts: list[Post] = []
        self.depth = 0  # nesting of <article data-testid="tweet">
        self._links: list[str] = []
        self._likes = self._reposts = 0
        self._anchor: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article":
            if self.depth or a.get("data-testid") == "tweet":
                if self.depth == 0:
                    self._links, self._likes, self._reposts = [], 0, 0
                self.depth += 1
            return
        if not self.depth:
            return
        testid = a.get("data-testid", "")
        if tag == "button" or a.get("role") == "button":
            if testid in ("like", "unlike"):
                self._likes = _count(a.get("aria-label", ""))
            elif testid in ("retweet", "unretweet"):
                self._reposts = _count(a.get("aria-label", ""))
        if tag == "a" and a.get("href"):
            self._anchor = (unescape(a["href"]), [])

    def handle_data(self, data):
        if self._anchor:
            self._anchor[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._anchor:
            href, text = self._anchor
            self._anchor = None
            if href.startswith("http") and not (is_internal(href) and not needs_resolve(href)):
                url = _url_from_text("".join(text)) if needs_resolve(href) else href
                if url and is_internal(url):
                    return
                link = url or href
                if link not in self._links:
                    self._links.append(link)
        elif tag == "article" and self.depth:
            self.depth -= 1
            if self.depth == 0:
                self.posts.append(Post(tuple(self._links), self._likes, self._reposts))


def extract_posts(html: str) -> list[Post]:
    """Posts with at least one external link, from X timeline HTML."""
    p = _PostParser()
    p.feed(html)
    return [post for post in p.posts if post.links]


def clean_url(url: str) -> str:
    """Drop fragments and tracking parameters so the same article dedupes."""
    p = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)])
    return urlunsplit((p.scheme or "https", p.netloc, p.path, query, ""))


def load_denylist(path: Path) -> list[str]:
    lines = (l.split("#", 1)[0].strip().lower() for l in path.read_text(encoding="utf-8").splitlines())
    return [l.removeprefix("*.") for l in lines if l]


def is_ad(url: str) -> bool:
    """X appends twclid to links clicked from promoted posts."""
    return any(k == "twclid" for k, _ in parse_qsl(urlsplit(url).query))


def denied(url: str, denylist: list[str]) -> bool:
    """Ads (twclid) and denylist entries: domains (suffix match) or domain/path-prefix."""
    if is_ad(url):
        return True
    p = urlsplit(url)
    host = p.netloc.lower().removeprefix("www.")
    for entry in denylist:
        dom, _, path = entry.partition("/")
        if _host_matches(host, [dom]) and (not path or p.path.lower().lstrip("/").startswith(path)):
            return True
    return False


def parse_title(html: str) -> str:
    m = re.search(r"<meta[^>]+property=[\"']og:title[\"'][^>]*>", html, re.I)
    if m:
        c = re.search(r"content=[\"']([^\"']*)", m.group(), re.I)
        if c and c.group(1).strip():
            return " ".join(unescape(c.group(1)).split())
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    return " ".join(unescape(m.group(1)).split()) if m else ""


def aggregate(posts: list[Post]) -> dict[str, tuple[str, int, int]]:
    """url_key -> (url, summed likes, distinct posts). Each post counts once per link."""
    out: dict[str, tuple[str, int, int]] = {}
    for post in posts:
        firsts: dict[str, str] = {}
        for u in post.links:
            firsts.setdefault(url_key(u), u)
        for key, url in firsts.items():
            old_url, likes, n = out.get(key, (url, 0, 0))
            out[key] = (old_url, likes + post.likes, n + 1)
    return out


def leaks(text: str) -> bool:
    return any(rx.search(text) for rx in PATTERNS.values())


def to_items(rows: dict[str, tuple[str, int, int]], titles: dict[str, str], topics: list[Topic],
             denylist: list[str], now: datetime | None = None) -> list[Item]:
    """Publishable Items: titled, not denylisted, on >=1 topic, no personal-looking text."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = []
    for key, (url, likes, n) in rows.items():
        title = titles.get(key, "")
        if not title or denied(url, denylist) or leaks(f"{title} {url}"):
            continue
        item = Item("x", hashlib.sha1(key.encode()).hexdigest()[:12], title, url, url, likes, n, stamp)
        if score(item, topics).topics:
            items.append(item)
    return items


def merge_day(existing: list[Item], fresh: list[Item]) -> list[Item]:
    """Idempotent: a re-crawl sees the same posts again, so counts take the max, the
    first title and first-seen time stay."""
    by_key = {url_key(i.url): i for i in existing}
    for i in fresh:
        old = by_key.get(url_key(i.url))
        by_key[url_key(i.url)] = i if old is None else Item(
            "x", old.id, old.title, old.url, old.discussion_url,
            max(old.points, i.points), max(old.comments, i.comments), old.created_at)
    return sorted(by_key.values(), key=lambda i: (-i.points, i.url))
