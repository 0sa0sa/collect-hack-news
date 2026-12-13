from pathlib import Path

from digest.site import VOICE_CREDIT, Site

POST = """+++
title = "動画つきの記事"
date = 2026-12-14
summary = "要約"
video = "explainer.mp4"
poster = "explainer.jpg"
+++

本文の最初の段落。

| a | b |
|---|---|
| 1 | 2 |
"""


def build(tmp_path: Path, base: str = "/") -> Path:
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/posts/2026-12-14-video.md").write_text(POST, encoding="utf-8")
    out = tmp_path / "_site"
    Site(tmp_path, out, [], base, "").build()
    return out


def test_post_video_renders_before_body_with_credit(tmp_path):
    html = (build(tmp_path, "/collect-hack-news/") / "posts/2026-12-14-video/index.html").read_text(encoding="utf-8")
    video = html.index("<video")
    assert video < html.index('<div class="post-body">') < html.index("本文の最初の段落")
    tag = html[video:html.index(">", video)]
    for attr in ("controls", 'preload="metadata"', "playsinline",
                 'src="/collect-hack-news/media/explainer.mp4"', 'poster="/collect-hack-news/media/explainer.jpg"'):
        assert attr in tag
    assert VOICE_CREDIT == "VOICEVOX:ずんだもん"
    assert VOICE_CREDIT in html[video:html.index('<div class="post-body">')]
    assert '<div class="table-scroll"><table>' in html


def test_poster_is_card_thumbnail(tmp_path):
    out = build(tmp_path)
    for page in ("index.html", "archive/index.html"):
        assert '<img src="/media/explainer.jpg"' in (out / page).read_text(encoding="utf-8")


def test_post_without_video_has_no_player(tmp_path):
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/posts/2026-12-14-plain.md").write_text(
        '+++\ntitle = "t"\ndate = 2026-12-14\n+++\n本文', encoding="utf-8")
    Site(tmp_path, tmp_path / "_site", [], "/", "").build()
    html = (tmp_path / "_site/posts/2026-12-14-plain/index.html").read_text(encoding="utf-8")
    assert "<video" not in html and 'class="explainer"' not in html
