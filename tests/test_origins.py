import json

import pytest

from digest.origins import Origin, find, find_youtube, json3_text
from digest.summaries import Source, SummaryError, parse_output, summarize, summary_path
from test_summaries import ARTICLE, ITEM, output, problems, site_with_summary, ScoredItem

VID = "btXfJGRJ9Tk"
WATCH = f"https://www.youtube.com/watch?v={VID}"
ORIGIN = Origin("video", WATCH, "対談の動画", "Tech Channel", 55, "auto")
CAPTIONS = "字幕の本文。並行でエージェントを回しても成果は変わらないという話。" * 30


def test_an_embedded_video_alone_is_only_a_candidate():
    from digest.origins import page_links
    page = (f'<p>本文</p><iframe src="https://www.youtube.com/embed/{VID}?rel=0"></iframe>'
            '<p>Nature, 2026. DOI: <a href="https://doi.org/10.1038/s41586-026-11383-w">10.1038/...</a></p>')
    assert find_youtube("https://blog.example.com/post", page) is None
    assert page_links(page) == [("（ページ内の論文リンク）", "https://doi.org/10.1038/s41586-026-11383-w"),
                                ("（埋め込み動画）", WATCH)]


def test_with_several_videos_only_the_one_named_in_the_page_url_counts():
    page = f'<a href="https://youtu.be/{VID}">a</a><a href="https://www.youtube.com/watch?v=aaaaaaaaaaa">b</a>'
    assert find_youtube(f"https://media.example.jp/learn/2026-08-18-{VID.lower()}", page) == WATCH
    assert find_youtube("https://media.example.jp/learn/other", page) is None


def test_a_video_page_is_its_own_origin_and_pages_without_videos_have_none():
    assert find(f"https://youtu.be/{VID}", "") == ("video", WATCH)
    assert find("https://blog.example.com/post", "<p>no video here</p>") is None


def test_json3_captions_become_plain_text():
    obj = {"events": [{"segs": [{"utf8": "こんにちは"}, {"utf8": "\n"}]}, {"tStartMs": 1}, {"segs": [{"utf8": "世界"}]}]}
    assert json3_text(obj) == "こんにちは 世界"


def test_the_model_must_say_whether_the_article_retells_the_origin():
    with pytest.raises(SummaryError, match="origin_is_basis must be true or false"):
        parse_output(output(), ARTICLE, True, CAPTIONS)
    assert parse_output(output(origin_is_basis=True), ARTICLE, True, CAPTIONS)["origin_is_basis"] is True
    assert "origin_is_basis must be null" in problems(output(origin_is_basis=False))


def test_copying_the_captions_counts_as_a_long_quote():
    with pytest.raises(SummaryError, match="verbatim"):
        parse_output(output(origin_is_basis=True, why_you=CAPTIONS[:80]), ARTICLE, True, CAPTIONS)


def run(tmp_path, basis, article=ARTICLE):
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return json.dumps(output(origin_is_basis=basis))

    fetch = lambda item: Source(article, "- comment", 2 if article else None, ORIGIN, CAPTIONS)
    assert summarize(tmp_path, "2026-12-14", [ScoredItem(ITEM, 1.5, [])], ask=ask, fetch=fetch) == 0
    return prompts[0], json.loads(summary_path(tmp_path, ITEM.url).read_text())


def test_a_retelling_is_summarized_from_its_origin(tmp_path):
    prompt, saved = run(tmp_path, True, article=None)
    assert "# 大元の情報源" in prompt and "字幕は自動生成" in prompt and CAPTIONS[:30] in prompt
    assert saved["origin"]["url"] == WATCH and saved["status"] == "ok"


def test_a_video_that_is_only_mentioned_is_not_recorded(tmp_path):
    _, saved = run(tmp_path, False)
    assert saved["origin"] is None


def test_pick_page_links_the_origin(tmp_path):
    out, sid = site_with_summary(tmp_path, origin={"kind": "video", "url": WATCH, "title": "対談の動画",
                                                   "publisher": "Tech Channel", "minutes": 55, "captions": "auto"})
    page = (out / f"picks/{sid}/index.html").read_text()
    assert f'<a href="{WATCH}">対談の動画 ↗</a>' in page and "動画・Tech Channel・約 55 分" in page
    assert "動画の字幕" in page and "聞き取りの誤り" in page
    assert "大元の情報源" not in (site_with_summary(tmp_path / "b")[0] / f"picks/{sid}/index.html").read_text()


def test_an_arxiv_page_or_pdf_is_its_own_origin():
    from digest.origins import find
    assert find("https://arxiv.org/pdf/2612.01234v2", "") == ("paper", "https://arxiv.org/abs/2612.01234")
    assert find("https://arxiv.org/abs/2612.01234", "") == ("paper", "https://arxiv.org/abs/2612.01234")


def test_body_links_keep_external_links_once_and_drop_share_buttons():
    from digest.origins import body_links
    md = ("[the paper](https://arxiv.org/abs/2612.01234) and [again](https://arxiv.org/abs/2612.01234#s2) "
          "[our other post](https://news.example.com/other) [Share](https://twitter.com/intent/tweet?u=x) "
          "[release notes](https://vendor.example.org/blog/release)")
    assert body_links("https://news.example.com/story", md) == [
        ("the paper", "https://arxiv.org/abs/2612.01234"), ("release notes", "https://vendor.example.org/blog/release")]


def test_the_models_choice_is_checked_against_the_links_it_saw():
    from digest.origins import parse_choice
    links = [("paper", "https://arxiv.org/pdf/2612.01234v1"), ("post", "https://vendor.example.org/blog/release")]
    assert parse_choice({"index": 1, "kind": "paper"}, links) == ("paper", "https://arxiv.org/abs/2612.01234")
    assert parse_choice({"index": 2, "kind": "announcement"}, links) == ("announcement", links[1][1])
    assert parse_choice({"index": None, "kind": None, "reason": "original work"}, links) is None
    for bad in ({"index": 3, "kind": "paper"}, {"index": 1, "kind": "tweet"}, {"index": "1", "kind": "paper"}):
        with pytest.raises(ValueError):
            parse_choice(bad, links)


def test_choose_shows_the_body_links_and_returns_the_pick():
    from digest.origins import choose
    html = ('<html><body><article><h1>Vendor ships X</h1><p>' + "Vendor announced X today with many details. " * 30
            + '<a href="https://vendor.example.org/blog/x-launch">announcement</a></p></article></body></html>')
    seen = []
    ask = lambda prompt: seen.append(prompt) or json.dumps({"index": 1, "kind": "announcement", "reason": "reports it"})
    assert choose("Vendor ships X", "https://news.example.com/x", "text", html, ask) == (
        "announcement", "https://vendor.example.org/blog/x-launch")
    assert "1. announcement — https://vendor.example.org/blog/x-launch" in seen[0]


def test_pick_page_names_a_paper_origin(tmp_path):
    out, sid = site_with_summary(tmp_path, origin={"kind": "paper", "url": "https://arxiv.org/abs/2612.01234",
                                                   "title": "A Paper", "publisher": "arXiv", "minutes": 30, "captions": None})
    page = (out / f"picks/{sid}/index.html").read_text()
    assert "論文・arXiv・約 30 分で読める" in page and "大元の論文も読んで" in page and "聞き取り" not in page
