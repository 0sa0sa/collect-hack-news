import json

import pytest

from digest import handson
from digest.script import ScriptError

ENTRIES = [{"id": "a1", "url": "https://example.com/tool", "title": "A tool", "summary": "s", "points": ["p"]},
           {"id": "b2", "url": "https://example.com/news", "title": "News", "summary": "s", "points": ["p"]}]
RUN = {"id": "a1", "verdict": "run", "reason": "r", "safety": "s", "slug": "a-tool", "kind": "cli",
       "experiment": "e", "metrics": ["m1", "m2"], "fetch": ["https://example.com/tool.git"], "effort": "small"}
SKIP = {"id": "b2", "verdict": "skip", "reason": "news", "safety": "none"}


def test_a_verdict_is_kept_for_every_item_in_input_order():
    out = handson.parse({"items": [SKIP, RUN]}, ENTRIES)
    assert [v["id"] for v in out] == ["a1", "b2"]
    assert out[0]["slug"] == "a-tool" and out[0]["url"] == "https://example.com/tool"
    assert "slug" not in out[1]


@pytest.mark.parametrize("bad, problem", [
    ({**RUN, "slug": "A Tool"}, "slug"),
    ({**RUN, "metrics": ["only one"]}, "metrics"),
    ({**RUN, "kind": "paper"}, "kind"),
    ({**RUN, "verdict": "maybe"}, "verdict"),
    ({**RUN, "safety": ""}, "safety"),
])
def test_an_incomplete_run_verdict_is_refused(bad, problem):
    with pytest.raises(ScriptError) as e:
        handson.parse({"items": [bad, SKIP]}, ENTRIES)
    assert any(problem in p for p in e.value.problems)


def test_a_missing_item_is_refused():
    with pytest.raises(ScriptError) as e:
        handson.parse({"items": [RUN]}, ENTRIES)
    assert "b2: missing" in e.value.problems


def test_triage_only_asks_about_new_items_and_keeps_earlier_verdicts(tmp_path, monkeypatch):
    out = tmp_path / "data/handson/2026-12-15.json"
    out.parent.mkdir(parents=True)
    out.write_text(json.dumps({"items": [{**RUN, "url": ENTRIES[0]["url"], "title": "A tool"}]}))
    monkeypatch.setattr(handson, "list_days", lambda d: iter(["2026-12-15"]))
    monkeypatch.setattr(handson, "day_path", lambda d, day: out)
    monkeypatch.setattr(handson, "published", lambda d, t: {"2026-12-15": [
        type("S", (), {"item": type("I", (), {"url": e["url"]})}) for e in ENTRIES]})
    monkeypatch.setattr(handson, "load_topics", lambda p: [])
    sums = {handson.url_key(e["url"]): type("S", (), {**e, "status": "ok"}) for e in ENTRIES}
    monkeypatch.setattr(handson, "load_summaries", lambda d: sums)
    asked = []
    handson.triage(tmp_path, ask=lambda p: asked.append(p) or json.dumps({"items": [SKIP]}))
    assert "id: b2" in asked[0] and "id: a1" not in asked[0]
    items = json.loads(out.read_text())["items"]
    assert [(v["id"], v["verdict"]) for v in items] == [("a1", "run"), ("b2", "skip")]
