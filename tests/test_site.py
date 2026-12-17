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


def test_archive_groups_posts_under_their_day(tmp_path):
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/posts/2026-12-14-video.md").write_text(POST, encoding="utf-8")
    (tmp_path / "content/posts/2026-12-15-plain.md").write_text(
        '+++\ntitle = "動画なし"\ndate = 2026-12-15\n+++\n本文', encoding="utf-8")
    Site(tmp_path, tmp_path / "_site", [], "/", "").build()
    html = (tmp_path / "_site/archive/index.html").read_text(encoding="utf-8")
    d15, d14 = html.index('id="d-2026-12-15"'), html.index('id="d-2026-12-14"')
    assert d15 < html.index("動画なし") < d14 < html.index('<img src="/media/explainer.jpg"')
    assert "解説動画" in html[d14:] and "解説動画" not in html[d15:d14]


def test_post_without_video_has_no_player(tmp_path):
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/posts/2026-12-14-plain.md").write_text(
        '+++\ntitle = "t"\ndate = 2026-12-14\n+++\n本文', encoding="utf-8")
    Site(tmp_path, tmp_path / "_site", [], "/", "").build()
    html = (tmp_path / "_site/posts/2026-12-14-plain/index.html").read_text(encoding="utf-8")
    assert "<video" not in html and 'class="explainer"' not in html


COMPARE_POST = """+++
title = "比較"
date = 2026-12-14
+++

<figure class="compare" data-variants="desktop,phone" data-labels="Go 1.21,Go 1.22">
  <div class="compare-before" data-variant="desktop"><img src="../../media/a.png" alt="a"></div>
  <div class="compare-after" data-variant="desktop"><pre><code>x := 1

y := 2</code></pre></div>
  <div class="compare-before" data-variant="phone"><img src="../../media/b.png" alt="b"></div>
  <div class="compare-after" data-variant="phone"><img src="../../media/c.png" alt="c"></div>
  <figcaption>図の説明</figcaption>
</figure>

<figure class="compare">
  <div class="compare-before"><video src="../../media/a.mp4"></video></div>
  <div class="compare-after"><video src="../../media/b.mp4"></video></div>
</figure>

本文。
"""


def build_compare(tmp_path: Path) -> str:
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/posts/2026-12-14-compare.md").write_text(COMPARE_POST, encoding="utf-8")
    (tmp_path / "content/posts/2026-12-14-plain.md").write_text('+++\ntitle = "t"\n+++\n本文', encoding="utf-8")
    Site(tmp_path, tmp_path / "_site", [], "/sub/", "").build()
    return (tmp_path / "_site/posts/2026-12-14-compare/index.html").read_text(encoding="utf-8")


def test_compare_panes_pass_through_raw_with_fallback_labels(tmp_path):
    html = build_compare(tmp_path)
    assert '<figure class="compare" data-variants="desktop,phone" data-labels="Go 1.21,Go 1.22">' in html
    for label in ("Go 1.21 · Desktop", "Go 1.22 · Desktop", "Go 1.21 · Phone", "Go 1.22 · Phone"):
        assert f'data-label="{label}"' in html
    assert 'data-label="Before"' in html and 'data-label="After"' in html
    assert "<pre><code>x := 1\n\ny := 2</code></pre>" in html  # raw HTML is not re-parsed as markdown
    assert '<img src="../../media/a.png"' in html and "<figcaption>図の説明</figcaption>" in html


def test_compare_script_builds_accessible_controls_once(tmp_path):
    html = build_compare(tmp_path)
    assert html.count("<script>") == 1 and html.index("<script>") > html.index("</footer>")
    script = html[html.index("<script>"):html.index("</script>")]
    for needle in ("type:'range'", "'aria-pressed'", "type:'button'", "[[L[0],100],['Split',50],[L[1],0]]",
                   "'label'", "aria-valuetext", "両方を再生", "is-live"):
        assert needle in script


def test_script_only_on_pages_with_compare(tmp_path):
    build_compare(tmp_path)
    out = tmp_path / "_site"
    for page in ("posts/2026-12-14-plain/index.html", "index.html", "archive/index.html"):
        assert "<script>" not in (out / page).read_text(encoding="utf-8")


def test_videos_come_from_the_release_when_configured(tmp_path):
    rel = "https://github.com/o/r/releases/download/media"
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/media").mkdir(parents=True)
    for name in ("explainer.mp4", "explainer.jpg"):
        (tmp_path / "content/media" / name).write_bytes(b"x")
    body = POST + '\n<video controls src="../../media/demo.mp4"></video>\n'
    (tmp_path / "content/posts/2026-12-14-video.md").write_text(body, encoding="utf-8")
    out = tmp_path / "_site"
    Site(tmp_path, out, [], "/r/", "https://o.github.io", rel).build()
    html = (out / "posts/2026-12-14-video/index.html").read_text(encoding="utf-8")
    assert f'src="{rel}/explainer.mp4"' in html
    assert f'src="{rel}/demo.mp4"' in html
    assert 'poster="/r/media/explainer.jpg"' in html
    assert not (out / "media/explainer.mp4").exists()
    assert (out / "media/explainer.jpg").exists()
