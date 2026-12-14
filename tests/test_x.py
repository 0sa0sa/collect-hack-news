import json
from datetime import datetime, timezone
from pathlib import Path

from digest.models import Item, Topic
from digest.privacy import find_leaks
from digest.sources import fetch_x
from digest.x_links import (Post, aggregate, clean_url, denied, extract_posts, load_denylist,
                            merge_day, parse_title, to_items)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures/x_timeline.html"
TOPICS = [Topic("LLM agents", ["agent", "llm"], 1.0)]
NOW = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)


def test_extract_links_and_counts_only():
    posts = extract_posts(FIXTURE.read_text())
    assert posts == [
        Post(("https://github.com/example/agent-harness/tree/main",), 1204, 12),
        Post(("https://t.co/BBB222",), 40, 5),  # card: resolved over the network later
    ]
    flat = repr(posts)
    for private in ("sample_person", "Sample Person", "other_person", "status", "pbs.twimg", "words"):
        assert private not in flat


def test_bare_domain_text_is_not_trusted():
    html = '<article data-testid="tweet"><a href="https://t.co/x">example.com</a></article>'
    assert extract_posts(html) == [Post(("https://t.co/x",), 0, 0)]


def test_aggregate_sums_likes_and_counts_posts():
    rows = aggregate([
        Post(("https://a.dev/p", "https://www.a.dev/p/"), 10, 0),  # same link twice in one post
        Post(("https://a.dev/p",), 5, 0),
    ])
    assert rows == {"a.dev/p": ("https://a.dev/p", 15, 2)}


def test_clean_url_drops_tracking():
    assert clean_url("https://a.dev/p?utm_source=x&id=3#top") == "https://a.dev/p?id=3"


def test_denylist_file_domains_and_paths():
    deny = load_denylist(ROOT / "config/x_denylist.txt")
    for url in ("https://www.instagram.com/p/1", "https://kosodate.city.example.lg.jp/hataraku",
                "https://doda.jp/x", "https://www.youtube.com/shorts/abc", "https://www.digital.go.jp/"):
        assert denied(url, deny), url
    for url in ("https://www.youtube.com/watch?v=1", "https://github.com/a/b", "https://blog.example.com/llm"):
        assert not denied(url, deny), url


def test_to_items_filters_off_topic_denied_and_personal():
    rows = {
        "a.dev/agent": ("https://a.dev/agent", 30, 2),
        "b.dev/cats": ("https://b.dev/cats", 99, 1),
        "instagram.com/agent": ("https://instagram.com/agent", 50, 1),
        "c.dev/llm": ("https://c.dev/llm", 5, 1),
        "d.dev/agent": ("https://d.dev/agent", 5, 1),
    }
    titles = {"a.dev/agent": "Building an agent", "b.dev/cats": "Cats", "instagram.com/agent": "agent",
              "c.dev/llm": "LLM tips by @someone", "d.dev/agent": ""}
    items = to_items(rows, titles, TOPICS, ["instagram.com"], NOW)
    assert [(i.source, i.url, i.points, i.comments, i.created_at) for i in items] == [
        ("x", "https://a.dev/agent", 30, 2, "2026-12-13T06:00:00Z")]


def test_merge_day_is_idempotent():
    a = Item("x", "1", "T", "https://a.dev/p", "https://a.dev/p", 10, 1, "2026-12-13T00:00:00Z")
    again = Item("x", "1", "T2", "https://a.dev/p", "https://a.dev/p", 12, 1, "2026-12-13T06:00:00Z")
    once = merge_day([], [a])
    assert merge_day(once, [a]) == once
    assert merge_day(once, [again]) == [Item("x", "1", "T", "https://a.dev/p", "https://a.dev/p", 12, 1,
                                             "2026-12-13T00:00:00Z")]


def test_parse_title_prefers_og():
    assert parse_title('<title>Site</title><meta property="og:title" content="Real &amp; Title">') == "Real & Title"
    assert parse_title("<title>\n  Only  title </title>") == "Only title"


def _write(dir: Path, day: str, items: list[Item]):
    dir.mkdir(parents=True, exist_ok=True)
    (dir / f"{day}.json").write_text(json.dumps([i.to_dict() for i in items]))


def test_x_source_reads_last_48h(tmp_path):
    def it(id, created, points=1):
        return Item("x", id, f"t{id}", f"https://a.dev/{id}", f"https://a.dev/{id}", points, 1, created)
    _write(tmp_path, "2026-12-10", [it("old", "2026-12-10T00:00:00Z")])
    _write(tmp_path, "2026-12-11", [it("edge", "2026-12-11T05:00:00Z"), it("in", "2026-12-11T07:00:00Z")])
    _write(tmp_path, "2026-12-12", [it("in", "2026-12-11T07:00:00Z", points=9)])
    got = {i.id: i.points for i in fetch_x(tmp_path, NOW)}
    assert got == {"in": 9}


def test_privacy_gate_scans_data_x(tmp_path):
    _write(tmp_path / "data/x", "2026-12-13", [Item("x", "1", "by @someone", "https://a.dev", "", 0, 1, "")])
    assert any("data/x" in l for l in find_leaks(tmp_path))


def test_snapshot_format_from_own_chrome_parses():
    from digest.x_links import extract_posts
    html = ('<article data-testid="tweet"><a href="https://t.co/abc">example.com/post</a>'
            '<a href="https://blog.example.org/x"></a>'
            '<button data-testid="like" aria-label="1,204 Likes. Like"></button>'
            '<button data-testid="retweet" aria-label="31 reposts. Repost"></button></article>\n'
            '<article data-testid="tweet"><a href="https://x.com/someone"></a></article>')
    posts = extract_posts(html)
    assert len(posts) == 1
    assert posts[0].likes == 1204 and posts[0].reposts == 31
    assert "https://blog.example.org/x" in posts[0].links


def test_links_from_promoted_posts_are_denied():
    from digest.x_links import denied
    assert denied("https://shop.example.com/p/1?twclid=2abc", [])
    assert not denied("https://blog.example.org/post?id=3", [])
