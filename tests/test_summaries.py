import json

import pytest

from digest.models import Item, ScoredItem, Topic
from digest.site import Site
from digest.store import write_day
from digest.summaries import (PROMPT_VERSION, Source, SummaryError, parse_output, summarize,
                              summary_id, summary_path)

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 675"><rect width="1200" height="675" fill="#fff"/></svg>'
ARTICLE = "The quick brown fox jumps over the lazy dog near the riverbank every single morning. " * 20
ITEM = Item("hn", "1", "Fast foxes", "https://www.example.com/fox/", "https://news.ycombinator.com/item?id=1",
            120, 30, "2026-12-14T00:00:00Z")


def output(**over):
    out = {"summary": "キツネが毎朝川辺で犬を跳び越える様子を観察した記事。" * 12,
           "points": ["要点その一", "要点その二", "要点その三"],
           "why_you": "観察の自動化に関心があるあなたに関係する。",
           "discussion": "観察方法の妥当性をめぐって意見が分かれた。",
           "diagram_svg": SVG, "diagram_caption": "観察の流れ"}
    return {**out, **over}


def problems(obj, article=ARTICLE, has_discussion=True):
    with pytest.raises(SummaryError) as e:
        parse_output(obj, article, has_discussion)
    return " | ".join(e.value.problems)


def test_valid_output_parses():
    assert parse_output(output(), ARTICLE, True)["points"][2] == "要点その三"


def test_rejects_bad_shape_quotes_handles_and_unsafe_svg():
    msg = problems(output(points=["一つだけ"], diagram_svg=SVG.replace("<rect", '<rect onload="x()"'),
                          why_you="「" + "あ" * 41 + "」と @someone が言った"))
    assert "3-5" in msg and "event attributes" in msg and "quote longer" in msg and "x handle" in msg
    assert "self-contained" in problems(output(diagram_svg=SVG.replace("<rect", '<image href="https://x.test/a.png"/><rect')))


def test_rejects_verbatim_copy_and_length():
    copied = output(summary="記事によると " + ARTICLE[:300])
    assert "verbatim" in problems(copied)
    assert "write 400-700" in problems(output(summary="短い"))


def test_unavailable_needs_no_diagram_but_discussion_must_match_input():
    parse_output(output(diagram_svg=None, diagram_caption=None), None, True)
    assert "must be null" in problems(output(), article=None, has_discussion=False)
    assert "diagram_svg is required" in problems(output(diagram_svg=None, diagram_caption=None))


def test_summarize_writes_once_and_skips_current(tmp_path):
    calls = []

    def ask(prompt):
        calls.append(prompt)
        return json.dumps(output())

    pick = ScoredItem(ITEM, 1.5, ["動物"])
    fetch = lambda item: Source(ARTICLE, "- comment", 2)
    assert summarize(tmp_path, "2026-12-14", [pick], ask=ask, fetch=fetch) == 0
    path = summary_path(tmp_path, ITEM.url)
    saved = json.loads(path.read_text())
    assert saved["status"] == "ok" and saved["prompt_version"] == PROMPT_VERSION and saved["id"] == path.stem
    assert "一致したトピック: 動物" in calls[0]
    summarize(tmp_path, "2026-12-14", [pick], ask=ask, fetch=fetch)
    assert len(calls) == 1
    path.write_text(json.dumps({**saved, "prompt_version": "pick-summary.v0"}))
    summarize(tmp_path, "2026-12-14", [pick], ask=ask, fetch=fetch)
    assert len(calls) == 2


def test_retry_once_with_problems_then_skip(tmp_path):
    calls = []

    def ask(prompt):
        calls.append(prompt)
        return json.dumps(output(points=[]))

    failed = summarize(tmp_path, "2026-12-14", [ScoredItem(ITEM, 1.5, [])], ask=ask,
                       fetch=lambda item: Source(ARTICLE, "", 2))
    assert failed == 1 and len(calls) == 2 and "points must be" in calls[1]
    assert not summary_path(tmp_path, ITEM.url).exists()


def site_with_summary(tmp_path, **over):
    write_day(tmp_path / "data/daily/2026-12-14.json", "2026-12-14", [ScoredItem(ITEM, 1.5, ["動物"])])
    record = {"id": summary_id(ITEM.url), "url": ITEM.url, "title": ITEM.title, "source": "hn",
              "discussion_url": ITEM.discussion_url, "picked_on": "2026-12-14", "fetched_at": "2026-12-14T01:00:00Z",
              "status": "ok", "reading_minutes": 4, "model": "claude-opus-5-5", "prompt_version": PROMPT_VERSION,
              **output(summary="**キツネ**の観察記録。<script>alert(1)</script> [罠](javascript:x)" + "続き。" * 100),
              **over}
    (tmp_path / "data/summaries").mkdir(parents=True)
    (tmp_path / f"data/summaries/{record['id']}.json").write_text(json.dumps(record, ensure_ascii=False))
    out = tmp_path / "_site"
    Site(tmp_path, out, [Topic("動物", ["foxes"], 1.0)], "/repo/", "").build()
    return out, record["id"]


def test_index_links_pick_page_with_excerpt(tmp_path):
    out, sid = site_with_summary(tmp_path)
    index = (out / "index.html").read_text()
    assert f'href="/repo/picks/{sid}/">Fast foxes' in index
    assert '<p class="excerpt">' in index and "キツネの観察記録" in index
    assert 'href="https://www.example.com/fox/">example.com ↗' in index
    assert f"/repo/picks/{sid}/" in (out / "daily/2026-12-14/index.html").read_text()
    assert f"picks/{sid}/" in (out / "feed.xml").read_text()


def test_pick_page_sections_credit_and_no_raw_html(tmp_path):
    out, sid = site_with_summary(tmp_path)
    page = (out / f"picks/{sid}/index.html").read_text()
    for text in ("元記事を読む", "<h2>要約</h2>", "<h2>要点</h2>", "<h2>あなたにとって</h2>",
                 "<h2>議論の傾向</h2>", "<h2>出典</h2>", "要約: Claude Opus 5.5（自動生成）", "<strong>キツネ</strong>", "動物"):
        assert text in page
    assert "<script>alert" not in page and 'href="javascript' not in page
    assert '<img src="diagram.svg"' in page and (out / f"picks/{sid}/diagram.svg").read_text() == SVG
    assert page.index('<img src="diagram.svg"') < page.index("<h2>要約</h2>")  # the diagram leads the page
    assert "本文は取得できませんでした" not in page


def test_unavailable_pick_says_so(tmp_path):
    out, sid = site_with_summary(tmp_path, status="unavailable", reading_minutes=None,
                                 diagram_svg=None, diagram_caption=None)
    page = (out / f"picks/{sid}/index.html").read_text()
    assert "本文は取得できませんでした" in page and "diagram.svg" not in page
    assert not (out / f"picks/{sid}/diagram.svg").exists()


def test_github_pdf_blob_is_fetched_raw_and_short_text_is_unavailable(monkeypatch):
    from digest import summaries
    seen = []

    def get(url, retries=1):
        seen.append(url)
        if "algolia" in url:
            return "application/json", json.dumps({"children": [{"type": "comment", "author": "alice", "text": "<p>Nice &amp; tidy</p>"}]}).encode()
        return "text/html", b"<html><body><p>Subscribe to read.</p></body></html>"

    monkeypatch.setattr(summaries, "http_get", get)
    item = Item("hn", "9", "Paper", "https://github.com/o/r/blob/main/paper.pdf", "https://news.ycombinator.com/item?id=9", 1, 1, "")
    src = summaries.fetch_source(item)
    assert "https://github.com/o/r/raw/main/paper.pdf" in seen
    assert src.article is None and src.discussion == "- Nice & tidy" and "alice" not in src.discussion


def test_a_speakerdeck_deck_is_read_from_its_slide_transcript():
    from digest.summaries import article_text
    html = ('<html><body><div class="slide-transcript"><h3><a title="x" href="s0.jpg">攻撃者を &amp; 止める\n構成</a></h3></div>'
            '<div class="slide-transcript"><h3><a href="s1.jpg">入られる前提で <b>どこで</b> 気づくか</a></h3></div></body></html>')
    text = article_text("text/html", html.encode(), "https://speakerdeck.com/someone/deck")
    assert text == "スライド 1: 攻撃者を & 止める 構成\nスライド 2: 入られる前提で どこで 気づくか"


def test_a_short_japanese_post_counts_as_an_article_but_a_short_english_teaser_does_not():
    from digest.summaries import substantial
    assert substantial("テストの生成プロセスを育てる話です。" * 20)  # 360 characters, about a minute to read
    assert not substantial("Subscribe to keep reading this story. " * 10)  # 380 characters


def test_a_gzipped_response_is_decompressed(monkeypatch):
    import gzip
    import io
    from digest import summaries

    class Resp(io.BytesIO):
        headers = {"Content-Type": "text/html"}
        def __enter__(self): return self
        def __exit__(self, *a): pass

    monkeypatch.setattr(summaries.urllib.request, "urlopen", lambda req, timeout: Resp(gzip.compress(b"<p>hello</p>")))
    assert summaries.http_get("https://example.com/") == ("text/html", b"<p>hello</p>")
