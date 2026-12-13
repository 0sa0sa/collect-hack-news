import json

from digest.models import Item, Topic
from digest.scoring import popularity, rank, score
from digest.store import day_path, load_day, merge, url_key, write_day

TOPICS = [
    Topic("LLM agents", ["agent", "llm", "mcp"], 1.0),
    Topic("Rust", ["rust"], 0.5),
    Topic("日本語", ["生成ai"], 0.7),
]


def item(id="1", title="t", url="https://example.com/a", source="hn", points=10, comments=0):
    return Item(source, id, title, url, f"https://d/{id}", points, comments, "2026-12-13T00:00:00Z", [])


def test_keyword_match_title_and_url_weighted():
    s = score(item(title="Building an LLM agent", url="https://blog.rust-lang.org/x"), TOPICS)
    assert s.topics == ["LLM agents", "Rust"]
    assert s.fit == round(1.5 + 0.5 * popularity(s.item), 3)


def test_keyword_needs_word_boundary():
    assert score(item(title="Trusty magent tools"), TOPICS).topics == []


def test_topic_counts_once_and_cjk_substring():
    s = score(item(title="LLM agent with MCP 生成AIの話", points=0), TOPICS)
    assert s.topics == ["LLM agents", "日本語"]
    assert s.fit == 1.7


def test_popularity_log_scaled_and_capped():
    assert popularity(item(points=0)) == 0
    assert 0 < popularity(item(points=50)) < popularity(item(points=200)) < 1
    assert popularity(item(points=10_000)) == 1.0
    assert popularity(item(source="lobsters", points=50)) == 1.0


def test_rank_orders_by_fit():
    ranked = rank([item("1", "cooking", points=500), item("2", "rust news", url="https://x/b")], TOPICS)
    assert [r.item.id for r in ranked] == ["2", "1"]


def test_url_key_normalizes():
    assert url_key("https://www.Example.com/a/#frag") == url_key("http://example.com/a")
    assert url_key("https://e.com/a?x=1") != url_key("https://e.com/a")


def test_merge_dedupes_and_updates():
    old = [item("1", points=10), item("2", url="https://e.com/b")]
    fresh = [
        item("1", points=99),  # same story, updated points
        item("x", source="lobsters", url="http://www.example.com/a/"),  # same URL other source
        item("3", url="https://e.com/c"),
    ]
    merged = merge(old, fresh)
    assert [(i.source, i.id, i.points) for i in merged] == [("hn", "1", 99), ("hn", "2", 10), ("hn", "3", 10)]


def test_rerun_same_day_is_stable(tmp_path):
    path = day_path(tmp_path, "2026-12-13")
    fetched = [item("1"), item("2", url="https://e.com/b")]
    for _ in range(3):
        write_day(path, "2026-12-13", rank(merge(load_day(path), fetched), TOPICS))
    assert len(json.loads(path.read_text())["items"]) == 2
    assert "author" not in json.loads(path.read_text())["items"][0]


def test_failing_source_is_skipped():
    from digest.sources import fetch_all

    def boom():
        raise OSError("down")

    assert fetch_all({"bad": boom, "ok": lambda: [item("1")]}) == [item("1")]
