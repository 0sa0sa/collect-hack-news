"""Static site generator: data/daily/*.json + content/posts/*.md -> _site/."""
from __future__ import annotations

import os
import shutil
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import markdown

from digest.models import ScoredItem, Topic
from digest.scoring import rank
from digest.store import day_path, list_days, load_day

SITE_TITLE = "Tech Digest"
PICKS_N = 10
TOP_N = 15
SOURCE_LABEL = {"hn": "Hacker News", "lobsters": "Lobsters"}
CSS = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")


def norm_base(base: str) -> str:
    base = "/" + base.strip("/")
    return base if base == "/" else base + "/"


@dataclass(frozen=True)
class Post:
    slug: str
    title: str
    date: str
    tags: list[str]
    summary: str
    html: str


def load_post(path: Path) -> Post:
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("+++", 2)
    meta = tomllib.loads(front)
    return Post(
        slug=path.stem,
        title=meta["title"],
        date=str(meta.get("date", path.stem[:10]))[:10],
        tags=list(meta.get("tags", [])),
        summary=meta.get("summary", ""),
        html=markdown.markdown(body, extensions=["fenced_code", "tables"]),
    )


class Site:
    def __init__(self, root: Path, out: Path, topics: list[Topic], base: str, site_url: str):
        self.root, self.out, self.topics = root, out, topics
        self.base = norm_base(base)
        self.site_url = site_url.rstrip("/")

    def u(self, path: str = "") -> str:
        return self.base + path.lstrip("/")

    def abs_u(self, path: str = "") -> str:
        return self.site_url + self.u(path) if self.site_url else self.u(path)

    def page(self, title: str, body: str) -> str:
        full = SITE_TITLE if title == SITE_TITLE else f"{title} | {SITE_TITLE}"
        return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(full)}</title>
<link rel="alternate" type="application/atom+xml" title="{SITE_TITLE}" href="{self.u('feed.xml')}">
<style>{CSS}</style></head>
<body><header class="site"><div class="wrap"><a class="brand" href="{self.u()}">{SITE_TITLE}</a>
<nav><a href="{self.u('archive/')}">アーカイブ</a><a href="{self.u('feed.xml')}">フィード</a></nav></div></header>
<main class="wrap">{body}</main>
<footer class="wrap">Hacker News / Lobsters の公開データから自動生成</footer></body></html>
"""

    def write(self, rel: str, content: str) -> None:
        path = self.out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def item_html(self, s: ScoredItem) -> str:
        i = s.item
        host = urlsplit(i.url).netloc.removeprefix("www.")
        chips = "".join(f'<span class="chip">{escape(t)}</span>' for t in s.topics)
        return (
            f'<li class="item"><a class="title" href="{escape(i.url)}">{escape(i.title)}</a> '
            f'<span class="host">({escape(host)})</span>'
            f'<div class="meta"><span class="src">{SOURCE_LABEL.get(i.source, i.source)}</span>'
            f"<span>{i.points} points</span><span>{i.comments} comments</span>"
            f'<span><a href="{escape(i.discussion_url)}">議論</a></span>'
            f"<span>fit {s.fit:.2f}</span></div>"
            + (f'<div class="chips">{chips}</div>' if chips else "")
            + "</li>"
        )

    def items_html(self, scored: list[ScoredItem]) -> str:
        return '<ol class="items">' + "".join(self.item_html(s) for s in scored) + "</ol>"

    def posts_html(self, posts: list[Post]) -> str:
        if not posts:
            return '<p class="muted">まだありません。</p>'
        return '<ul class="plain">' + "".join(
            f'<li><a href="{self.u(f"posts/{p.slug}/")}">{escape(p.title)}</a> '
            f'<span class="muted">{p.date}</span>'
            + (f'<br><span class="muted">{escape(p.summary)}</span>' if p.summary else "")
            + "</li>"
            for p in posts
        ) + "</ul>"

    def build(self) -> None:
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        data_dir = self.root / "data"
        days = list_days(data_dir)
        ranked = {d: rank(load_day(day_path(data_dir, d)), self.topics) for d in days}
        posts = sorted(
            (load_post(p) for p in (self.root / "content/posts").glob("*.md")),
            key=lambda p: (p.date, p.slug),
            reverse=True,
        )

        for d, scored in ranked.items():
            self.write(f"daily/{d}/index.html", self.page(
                f"{d} のダイジェスト",
                f"<h1>{d} のダイジェスト</h1><p class='muted'>{len(scored)} 件・fit 順</p>"
                + self.items_html(scored)))

        for p in posts:
            tags = "".join(f'<span class="chip">{escape(t)}</span>' for t in p.tags)
            self.write(f"posts/{p.slug}/index.html", self.page(
                p.title,
                f'<article class="post"><h1>{escape(p.title)}</h1>'
                f'<p class="muted">{p.date} {tags}</p>{p.html}</article>'))

        body = "<h1>Tech Digest</h1>"
        if days:
            latest = days[0]
            scored = ranked[latest]
            by_points = sorted(scored, key=lambda s: -s.item.points)[:TOP_N]
            body += (
                f"<h2>あなたへのおすすめ（{latest}）</h2>" + self.items_html(scored[:PICKS_N])
                + "<h2>人気の記事</h2>" + self.items_html(by_points)
                + f'<p><a href="{self.u(f"daily/{latest}/")}">{latest} の全 {len(scored)} 件を見る →</a></p>'
            )
        else:
            body += '<p class="muted">まだデータがありません。</p>'
        body += "<h2>実験ノート</h2>" + self.posts_html(posts)
        self.write("index.html", self.page(SITE_TITLE, body))

        archive = "<h1>アーカイブ</h1><h2>デイリー</h2><ul class='plain'>" + "".join(
            f'<li><a href="{self.u(f"daily/{d}/")}">{d}</a> <span class="muted">{len(ranked[d])} 件</span></li>'
            for d in days) + "</ul><h2>実験ノート</h2>" + self.posts_html(posts)
        self.write("archive/index.html", self.page("アーカイブ", archive))

        self.write("feed.xml", self.feed(days[:30], ranked, posts[:30]))

        media = self.root / "content/media"
        if media.is_dir():
            shutil.copytree(media, self.out / "media")
        (self.out / ".nojekyll").touch()

    def feed(self, days: list[str], ranked: dict, posts: list[Post]) -> str:
        entries = []
        for d in days:
            top = "".join(
                f'<li><a href="{escape(s.item.url)}">{escape(s.item.title)}</a></li>'
                for s in ranked[d][:PICKS_N])
            entries.append((f"{d}T23:59:59Z", f"{d} のダイジェスト", f"daily/{d}/", f"<ol>{top}</ol>"))
        for p in posts:
            entries.append((f"{p.date}T00:00:00Z", p.title, f"posts/{p.slug}/", p.html))
        entries.sort(reverse=True)
        updated = entries[0][0] if entries else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        xml = "".join(
            f"<entry><title>{escape(t)}</title><link href=\"{self.abs_u(path)}\"/>"
            f"<id>{self.abs_u(path)}</id><updated>{ts}</updated>"
            f'<content type="html">{escape(content)}</content></entry>'
            for ts, t, path, content in entries)
        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{SITE_TITLE}</title>'
            f'<link href="{self.abs_u()}"/><link rel="self" href="{self.abs_u("feed.xml")}"/>'
            f"<id>{self.abs_u()}</id><updated>{updated}</updated>{xml}</feed>\n"
        )


def build_site(root: Path, out: Path, topics: list[Topic]) -> None:
    Site(root, out, topics, os.environ.get("BASE_URL", "/"), os.environ.get("SITE_URL", "")).build()
