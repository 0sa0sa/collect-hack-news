"""Static site generator: data/daily/*.json + content/posts/*.md -> _site/."""
from __future__ import annotations

import os
import re
import shutil
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, timezone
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
SOURCE_SHORT = {"hn": "HN", "lobsters": "Lobsters"}
VOICE_CREDIT = "VOICEVOX:ずんだもん"  # required by the voice license wherever the voice is used
WEEKDAYS = "月火水木金土日"
FONT_CSS = "https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@500;700&display=swap"
CSS = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")


def ja_date(d: str, year: bool = True) -> str:
    """'2026-12-13' -> '2026年12月13日（日）'."""
    try:
        dt = date.fromisoformat(d)
    except ValueError:
        return d
    head = f"{dt.year}年" if year else ""
    return f"{head}{dt.month}月{dt.day}日（{WEEKDAYS[dt.weekday()]}）"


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
    video: str = ""
    poster: str = ""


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
        html=wrap_tables(markdown.markdown(body, extensions=["fenced_code", "tables"])),
        video=meta.get("video", ""),
        poster=meta.get("poster", ""),
    )


def wrap_tables(html: str) -> str:
    """Let wide tables scroll sideways on phones instead of stretching the page."""
    html = re.sub(r"<table>", '<div class="table-scroll"><table>', html)
    return html.replace("</table>", "</table></div>")


class Site:
    def __init__(self, root: Path, out: Path, topics: list[Topic], base: str, site_url: str):
        self.root, self.out, self.topics = root, out, topics
        self.base = norm_base(base)
        self.site_url = site_url.rstrip("/")

    def u(self, path: str = "") -> str:
        return self.base + path.lstrip("/")

    def abs_u(self, path: str = "") -> str:
        return self.site_url + self.u(path) if self.site_url else self.u(path)

    def page(self, title: str, body: str, kind: str = "") -> str:
        full = SITE_TITLE if title == SITE_TITLE else f"{title} | {SITE_TITLE}"
        return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(full)}</title>
<link rel="alternate" type="application/atom+xml" title="{SITE_TITLE}" href="{self.u('feed.xml')}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONT_CSS}">
<style>{CSS}</style></head>
<body class="{kind}"><header class="site"><div class="wrap">
<a class="brand" href="{self.u()}">{SITE_TITLE}</a>
<nav><a href="{self.u('archive/')}">アーカイブ</a><a href="{self.u('feed.xml')}">フィード</a></nav>
</div></header>
<main class="wrap">{body}</main>
<footer class="site"><div class="wrap">Hacker News と Lobsters の公開データから自動で集めています。解説動画の音声は {VOICE_CREDIT}。</div></footer>
</body></html>
"""

    def write(self, rel: str, content: str) -> None:
        path = self.out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def item_html(self, rank: int, s: ScoredItem, top_fit: float) -> str:
        i = s.item
        host = urlsplit(i.url).netloc.removeprefix("www.")
        tags = "".join(f"<li>{escape(t)}</li>" for t in s.topics)
        width = 0 if top_fit <= 0 else max(0.0, min(1.0, s.fit / top_fit)) * 100
        return (
            f'<li class="item"><span class="rank">{rank}</span>'
            f'<div class="item-body"><a class="title" href="{escape(i.url)}">{escape(i.title)}</a>'
            f'<div class="meta"><span class="src src-{escape(i.source)}" title="{SOURCE_LABEL.get(i.source, i.source)}">'
            f"{SOURCE_SHORT.get(i.source, escape(i.source))}</span>"
            f'<span class="host">{escape(host)}</span>'
            f"<span>{i.points} ポイント</span>"
            f'<a href="{escape(i.discussion_url)}">議論 {i.comments} 件</a></div>'
            + (f'<ul class="topics">{tags}</ul>' if tags else "")
            + f'</div><div class="fit" title="fit（興味との一致度）"><span class="fit-n">{s.fit:.2f}</span>'
            f'<span class="fit-bar"><span style="width:{width:.0f}%"></span></span></div></li>'
        )

    def items_html(self, scored: list[ScoredItem], top_fit: float | None = None, cls: str = "") -> str:
        top = top_fit if top_fit is not None else max((s.fit for s in scored), default=0)
        return f'<ol class="items {cls}">' + "".join(
            self.item_html(n, s, top) for n, s in enumerate(scored, 1)) + "</ol>"

    def media_u(self, name: str) -> str:
        return self.u("media/" + name)

    def card_html(self, p: Post) -> str:
        if p.poster:
            thumb = f'<img src="{escape(self.media_u(p.poster))}" alt="" loading="lazy" decoding="async">'
        else:
            dt = date.fromisoformat(p.date) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.date) else None
            thumb = (f'<span class="thumb-date">{dt.month}<small>月</small>{dt.day}<small>日</small></span>'
                     if dt else "")
        badge = '<span class="badge">解説動画</span>' if p.video else ""
        return (
            f'<li class="card"><a href="{self.u(f"posts/{p.slug}/")}">'
            f'<div class="thumb{"" if p.poster else " thumb-empty"}">{thumb}{badge}</div>'
            f'<div class="card-text"><h3>{escape(p.title)}</h3>'
            f'<time datetime="{p.date}">{ja_date(p.date)}</time>'
            + (f'<p>{escape(p.summary)}</p>' if p.summary else "")
            + "</div></a></li>"
        )

    def posts_html(self, posts: list[Post]) -> str:
        if not posts:
            return '<p class="muted">まだ記事はありません。</p>'
        return '<ul class="cards">' + "".join(self.card_html(p) for p in posts) + "</ul>"

    def post_page(self, p: Post) -> str:
        tags = "".join(f"<li>{escape(t)}</li>" for t in p.tags)
        video = ""
        if p.video:
            poster = f' poster="{escape(self.media_u(p.poster))}"' if p.poster else ""
            video = (
                f'<figure class="explainer"><video controls preload="metadata" playsinline{poster} '
                f'src="{escape(self.media_u(p.video))}"></video>'
                f"<figcaption>解説動画。音声: {VOICE_CREDIT}</figcaption></figure>"
            )
        return (
            f'<article class="post"><header class="post-head">'
            f'<time datetime="{p.date}">{ja_date(p.date)}</time>'
            f"<h1>{escape(p.title)}</h1>"
            + (f'<p class="lede">{escape(p.summary)}</p>' if p.summary else "")
            + (f'<ul class="topics">{tags}</ul>' if tags else "")
            + f"</header>{video}<div class=\"post-body\">{p.html}</div></article>"
        )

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
                f'<header class="page-head"><h1>{ja_date(d)}のダイジェスト</h1>'
                f'<p class="muted">{len(scored)} 件。興味との一致度（fit）が高い順。</p></header>'
                + self.items_html(scored), "daily"))

        for p in posts:
            self.write(f"posts/{p.slug}/index.html", self.page(p.title, self.post_page(p), "post-page"))

        if days:
            latest = days[0]
            scored = ranked[latest]
            top_fit = max((s.fit for s in scored), default=0)
            by_points = sorted(scored, key=lambda s: -s.item.points)[:TOP_N]
            main = (
                f'<header class="page-head"><h1>{ja_date(latest)}</h1>'
                f'<p class="muted">Hacker News と Lobsters の {len(scored)} 件から、'
                "興味との一致度（fit）で選びました。</p></header>"
                '<section aria-labelledby="picks"><h2 id="picks">あなた向けピック</h2>'
                + self.items_html(scored[:PICKS_N], top_fit)
                + f'<p class="more"><a href="{self.u(f"daily/{latest}/")}">この日の {len(scored)} 件をすべて見る</a></p>'
                "</section>"
            )
            popular = ('<section aria-labelledby="popular"><h2 id="popular">ポイントが多い記事</h2>'
                       + self.items_html(by_points, top_fit, "compact") + "</section>")
        else:
            main = '<header class="page-head"><h1>まだデータがありません</h1><p class="muted">digest collect を実行すると、ここに最新のピックが並びます。</p></header>'
            popular = ""
        aside = '<section aria-labelledby="notes"><h2 id="notes">手を動かした記事</h2>' + self.posts_html(posts) + "</section>"
        body = f'<div class="home"><div class="home-main">{main}</div><aside class="home-side">{aside}{popular}</aside></div>'
        self.write("index.html", self.page(SITE_TITLE, body, "home-page"))

        archive = (
            '<header class="page-head"><h1>アーカイブ</h1></header>'
            '<div class="archive"><section aria-labelledby="a-notes"><h2 id="a-notes">手を動かした記事</h2>'
            + self.posts_html(posts) + '</section><section aria-labelledby="a-days"><h2 id="a-days">日ごとのダイジェスト</h2><ul class="days">'
            + "".join(f'<li><a href="{self.u(f"daily/{d}/")}">{ja_date(d)}</a><span class="muted">{len(ranked[d])} 件</span></li>'
                      for d in days)
            + "</ul></section></div>")
        self.write("archive/index.html", self.page("アーカイブ", archive, "archive-page"))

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
