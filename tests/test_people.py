import re
import json
from pathlib import Path

import pytest

from digest.people import load_people, load_reports, merge_snapshots, parse_output, write_report
from digest.privacy import find_leaks
from digest.script import ScriptError
from digest.site import Site

PEOPLE = """
[[person]]
handle = "alice"
name = "Alice"
about = "コンパイラの人"

[[person]]
handle = "bob"
name = "Bob"
about = "DB の人"

[[person]]
handle = "acme"
name = "Acme AI"
about = "モデルを作る会社"
group = "org"
"""
A1 = "https://x.com/alice/status/1"
A2 = "https://x.com/alice/status/2"


def snapshot(**people) -> dict:
    return {"taken_at": "2026-12-22T22:00:00.000Z", "since": "2026-12-21T22:00:00.000Z",
            "people": {h: {"status": "ok", "posts": ps} for h, ps in people.items()}}


def post(url: str, time: str = "2026-12-22T10:00:00.000Z", text: str = "新しいパーサを公開した") -> dict:
    return {"url": url, "time": time, "text": text, "quote": "", "links": [], "likes": 3}


def project(tmp_path: Path, snaps: list[dict]) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "config/people.toml").write_text(PEOPLE, encoding="utf-8")
    (tmp_path / "private/x-people").mkdir(parents=True)
    for i, s in enumerate(snaps):
        (tmp_path / f"private/x-people/{i}.json").write_text(json.dumps(s), encoding="utf-8")
    return tmp_path


def answer(**over) -> str:
    out = {"overview": "パーサの話題が中心でした。",
           "people": [{"handle": "alice", "summary": "パーサを公開しました。", "highlights": [{"url": A1, "note": "公開の告知"}]}]}
    return json.dumps({**out, **over}, ensure_ascii=False)


def test_merge_keeps_tracked_own_posts_in_the_window():
    snap = snapshot(alice=[post(A1), post(A1), post(A2, time="2026-12-20T00:00:00.000Z"),
                           post("https://x.com/mallory/status/9")],
                    mallory=[post("https://x.com/mallory/status/8")])
    since, until, posts, failed = merge_snapshots([snap], {"alice", "bob"})
    assert (since, until) == ("2026-12-21T22:00:00.000Z", "2026-12-22T22:00:00.000Z")
    assert [p["url"] for p in posts["alice"]] == [A1] and set(posts) == {"alice"} and failed == []


@pytest.mark.parametrize("bad, problem", [
    ({"handle": "carol"}, "not one of the handles with posts"),
    ({"highlights": [{"url": "https://x.com/alice/status/999", "note": "作り話"}]}, "not one of alice's post URLs"),
    ({"summary": "@mallory と議論しました。"}, "x handle"),
])
def test_output_must_stay_inside_the_input(bad, problem):
    person = {"handle": "alice", "summary": "s", "highlights": [{"url": A1, "note": "n"}], **bad}
    with pytest.raises(ScriptError) as e:
        parse_output({"overview": "o", "people": [person]}, {"alice": [post(A1)]}, {"alice", "bob"})
    assert any(problem in p for p in e.value.problems)


def test_tracked_handle_may_be_named():
    person = {"handle": "alice", "summary": "@bob の提案に答えました。", "highlights": [{"url": A1, "note": "n"}]}
    overview, people = parse_output({"overview": "o", "people": [person]}, {"alice": [post(A1)]}, {"alice", "bob"})
    assert people[0]["handle"] == "alice"


def test_report_is_written_retried_once_and_snapshots_removed(tmp_path):
    root = project(tmp_path, [snapshot(alice=[post(A1)], bob=[])])
    replies = iter([answer(people=[{"handle": "alice", "summary": "s", "highlights": [{"url": A2, "note": "n"}]}]), answer()])
    prompts = []

    def ask(p):
        prompts.append(p)
        return next(replies)

    assert write_report(root, ask) == 0
    assert "not one of alice's post URLs" in prompts[1]
    report = load_reports(root / "data")["2026-12-23"]  # 22:00Z is the next morning in Japan
    assert [p.handle for p in report.people] == ["alice"] and report.quiet == ["bob", "acme"]
    assert report.people[0].highlights[0].url == A1
    assert not list((root / "private/x-people").glob("*.json"))
    assert find_leaks(root) == []


def test_privacy_gate_refuses_untracked_handles_in_reports(tmp_path):
    root = project(tmp_path, [])
    (root / "data/people").mkdir(parents=True)
    (root / "data/people/2026-12-23.json").write_text('{"overview": "@alice と @mallory"}', encoding="utf-8")
    assert [l.rsplit(": ", 1)[-1] for l in find_leaks(root)] == ["@mallory"]


def test_site_renders_report_and_links_it(tmp_path):
    root = project(tmp_path, [snapshot(alice=[post(A1)])])
    write_report(root, lambda p: answer())
    out = tmp_path / "_site"
    Site(root, out, [], "/", "").build()
    page = (out / "people/2026-12-23/index.html").read_text(encoding="utf-8")
    assert "パーサの話題が中心でした。" in page and f'href="{A1}"' in page
    assert 'href="https://x.com/alice"' in page and re.search(r'class="quiet-list">.*Bob</li>', page)
    for other in ("index.html", "archive/index.html", "people/index.html"):
        assert 'href="/people/2026-12-23/"' in (out / other).read_text(encoding="utf-8")


def test_report_groups_org_accounts_before_engineers(tmp_path):
    root = project(tmp_path, [snapshot(alice=[post(A1)], acme=[post("https://x.com/acme/status/5")])])
    prompts = []

    def ask(p):
        prompts.append(p)
        return answer(people=[
            {"handle": "alice", "summary": "s", "highlights": [{"url": A1, "note": "n"}]},
            {"handle": "acme", "summary": "新モデルを公開しました。", "highlights": [{"url": "https://x.com/acme/status/5", "note": "公開"}]}])

    write_report(root, ask)
    body = prompts[0][prompts[0].index("# 投稿"):]
    assert body.index("## LLM 企業・ツール") < body.index("### acme") < body.index("## エンジニア") < body.index("### alice")
    report = load_reports(root / "data")["2026-12-23"]
    assert {p.handle: p.group for p in report.people} == {"alice": "engineer", "acme": "org"}
    Site(root, tmp_path / "_site", [], "/", "").build()
    page = (tmp_path / "_site/people/2026-12-23/index.html").read_text(encoding="utf-8")
    assert page.index('id="g-org"') < page.index(">Acme AI<") < page.index('id="g-engineer"') < page.index(">Alice<")


def test_unknown_group_is_refused(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/people.toml").write_text('[[person]]\nhandle = "x"\nname = "X"\nabout = "a"\ngroup = "company"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="group"):
        load_people(tmp_path)
