import json
from pathlib import Path

from digest import media, narrate
from digest.site import Site
from test_site import POST


def test_speech_keeps_prose_and_skips_code_figures_and_tables():
    html = ('<h2>何を試したか</h2><p>PC（1280×800）で 1.8× 遅い。詳しくは https://example.com/a を参照。</p>'
            '<pre><code>go build ./...</code></pre><figure><img alt="図"><figcaption>図 1</figcaption></figure>'
            '<table><tr><td>1</td></tr></table><ul><li>一つ目</li><li>二つ目。</li></ul>')
    assert narrate.html_speech(html) == [
        "何を試したか。", "PC（1280かける800）で 1.8倍 遅い。詳しくは を参照。", "一つ目。", "二つ目。"]


def test_chunks_stay_under_the_limit_without_splitting_sentences():
    lines = ["あ" * 90 + "。", "い" * 90 + "。", "う" * 90 + "。"]
    assert narrate.chunks(lines, limit=200) == ["あ" * 90 + "。" + "い" * 90 + "。", "う" * 90 + "。"]


def test_a_run_on_sentence_is_cut_at_a_comma():
    out = narrate.chunks(["あ" * 150 + "、" + "い" * 100 + "。"], limit=200)
    assert out == ["あ" * 150 + "、", "い" * 100 + "。"]
    assert all(len(c) <= 200 for c in out)


def write_manifest(root: Path) -> None:
    (root / "data").mkdir(parents=True, exist_ok=True)
    entry = {"file": "narr-post-2026-12-14-video-abcd1234.mp3", "seconds": 312.4, "voice": "Kenji", "sha": "x"}
    (root / narrate.MANIFEST).write_text(json.dumps({"post/2026-12-14-video": entry}), encoding="utf-8")


def test_post_page_gets_a_player_served_from_the_release(tmp_path):
    rel = "https://github.com/o/r/releases/download/media"
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/media").mkdir(parents=True)
    (tmp_path / "content/media/narr-post-2026-12-14-video-abcd1234.mp3").write_bytes(b"x")
    (tmp_path / "content/posts/2026-12-14-video.md").write_text(POST, encoding="utf-8")
    write_manifest(tmp_path)
    out = tmp_path / "_site"
    Site(tmp_path, out, [], "/r/", "https://o.github.io", rel).build()
    html = (out / "posts/2026-12-14-video/index.html").read_text(encoding="utf-8")
    assert f'<audio controls preload="none" src="{rel}/narr-post-2026-12-14-video-abcd1234.mp3">' in html
    assert "約 5 分" in html and "Kenji" in html
    assert '<button type="button" data-rate="1.5" aria-pressed="false">1.5×</button>' in html
    assert not (out / "media/narr-post-2026-12-14-video-abcd1234.mp3").exists()


def test_page_without_a_reading_has_no_player(tmp_path):
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/posts/2026-12-14-video.md").write_text(POST, encoding="utf-8")
    out = tmp_path / "_site"
    Site(tmp_path, out, [], "/", "").build()
    assert "<audio" not in (out / "posts/2026-12-14-video/index.html").read_text(encoding="utf-8")


def test_media_check_requires_every_narration_file(tmp_path):
    write_manifest(tmp_path)
    (tmp_path / "content/posts").mkdir(parents=True)
    assert media.referenced(tmp_path) == {"narr-post-2026-12-14-video-abcd1234.mp3"}


def test_pick_summaries_are_read_aloud(tmp_path):
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "data/summaries").mkdir(parents=True)
    sm = {"id": "abc123def456", "url": "https://www.example.com/a", "title": "記事", "source": "hn",
          "discussion_url": "", "picked_on": "2026-12-14", "fetched_at": "2026-12-14T00:00:00Z", "status": "ok",
          "reading_minutes": 3, "summary": "一段落目。\n\n二段落目。", "points": ["要点1", "要点2"],
          "why_you": "理由。", "discussion": None, "diagram_svg": None, "diagram_caption": None,
          "model": "m", "prompt_version": "v"}
    (tmp_path / "data/summaries/abc123def456.json").write_text(json.dumps(sm, ensure_ascii=False), encoding="utf-8")
    assert narrate.pages(tmp_path)["pick/abc123def456"] == [
        "記事。", "example.com の記事を、このブログが読んで要約しました。", "一段落目。", "二段落目。",
        "要点です。", "要点1。", "要点2。", "理由。"]


def test_post_top_has_the_slide_and_every_diagram(tmp_path):
    (tmp_path / "content/posts").mkdir(parents=True)
    body = POST + ('\n<figure class="diagram"><img src="../../media/a.svg" alt="a"><figcaption>最初の図</figcaption></figure>\n'
                   '\n段落。\n\n<figure class="diagram"><img src="../../media/b.svg" alt="b"><figcaption>次の図</figcaption></figure>\n')
    (tmp_path / "content/posts/2026-12-14-video.md").write_text(body, encoding="utf-8")
    (tmp_path / "data/slides").mkdir(parents=True)
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"><rect width="1280" height="720" fill="#fff"/></svg>'
    (tmp_path / "data/slides/post-2026-12-14-video.svg").write_text(svg, encoding="utf-8")
    out = tmp_path / "_site"
    Site(tmp_path, out, [], "/", "").build()
    html = (out / "posts/2026-12-14-video/index.html").read_text(encoding="utf-8")
    assert (out / "slides/post-2026-12-14-video.svg").read_text(encoding="utf-8") == svg
    slide, strip, first = html.index('src="/slides/post-2026-12-14-video.svg"'), html.index('aria-label="図解の一覧"'), html.index("本文の最初の段落")
    assert slide < strip < first
    assert '<a href="#fig-1">' in html and '<a href="#fig-2">' in html and "<b>図2</b>次の図" in html
    assert '<figure class="diagram" id="fig-2">' in html


def test_slide_must_be_a_safe_16_9_svg():
    from digest.slides import slide_problem
    ok = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"><text>x</text></svg>'
    assert slide_problem(ok) is None
    assert "viewBox" in slide_problem(ok.replace("1280 720", "1200 675"))
    assert slide_problem(ok.replace("<text>", '<text onclick="x()">'))
    assert slide_problem(ok.replace("<text>x", '<image href="https://e.com/a.png"/><text>x'))


def test_slides_redraw_only_when_their_page_changes(tmp_path, monkeypatch):
    from digest import slides
    drawn = []
    monkeypatch.setattr(slides, "make", lambda title, body: drawn.append(title) or "<svg viewBox=\"0 0 1280 720\"></svg>\n")
    (tmp_path / "content/posts").mkdir(parents=True)
    post = tmp_path / "content/posts/2026-12-14-video.md"
    post.write_text(POST, encoding="utf-8")
    assert slides.run(tmp_path) == 0 and len(drawn) == 1
    assert slides.run(tmp_path) == 0 and len(drawn) == 1
    post.write_text(POST.replace("本文の最初の段落。", "書き直した段落。"), encoding="utf-8")
    assert slides.run(tmp_path) == 0 and len(drawn) == 2
