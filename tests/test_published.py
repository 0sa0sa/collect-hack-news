import json

from digest.models import Item, Topic
from digest.store import MAX_PER_DAY, day_path, published


def item(n, source="hn"):
    return Item(source=source, id=str(n), title=f"rust thing {n}", url=f"https://example.com/{n}",
                discussion_url=f"https://news.ycombinator.com/item?id={n}", points=1000 - n, comments=0,
                created_at="2026-12-13T00:00:00Z")


def write(tmp_path, day, items):
    p = day_path(tmp_path, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"date": day, "items": [i.to_dict() for i in items]}))


TOPICS = [Topic(name="rust", weight=1.0, keywords=["rust"])]


def test_a_day_shows_only_items_no_earlier_day_showed(tmp_path):
    tmp = tmp_path
    write(tmp, "2026-12-13", [item(1), item(2)])
    write(tmp, "2026-12-14", [item(2), item(3)])
    days = published(tmp, TOPICS)
    assert list(days) == ["2026-12-14", "2026-12-13"]
    assert [s.item.id for s in days["2026-12-14"]] == ["3"]


def test_a_day_shows_at_most_the_cap_and_the_rest_can_appear_later(tmp_path):
    write(tmp_path, "2026-12-13", [item(n) for n in range(MAX_PER_DAY + 5)])
    write(tmp_path, "2026-12-14", [item(n) for n in range(MAX_PER_DAY + 5)])
    days = published(tmp_path, TOPICS)
    assert len(days["2026-12-13"]) == MAX_PER_DAY
    assert [s.item.id for s in days["2026-12-14"]] == [str(n) for n in range(MAX_PER_DAY, MAX_PER_DAY + 5)]
