import json

import pytest

from digest.embed import embed_figures, set_front_matter
from digest.script import ScriptError, extract_json, generate, parse_script

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"><rect width="1280" height="720" fill="#fff"/></svg>'


def diagram(i, figure=None):
    return {"id": f"d{i}", "kind": "diagram", "heading": "図", "svg": SVG, "figure": figure, "lines": ["説明するのだ"]}


def explainer(**extra):
    scenes = [{"id": "intro", "kind": "title", "heading": "はじめに", "lines": ["試すのだ"]}]
    scenes += [diagram(i) for i in range(6)]
    scenes += [{"id": "rec", "kind": "demo", "heading": "録画", "clip": {"from": "a", "to": "b"}, "lines": ["見るのだ"]}]
    return {"title": "T", "scenes": scenes, **extra}


def problems(obj, kind="explainer", **kw):
    with pytest.raises(ScriptError) as e:
        parse_script(obj, kind, **kw)
    return " | ".join(e.value.problems)


def test_valid_explainer_parses():
    s = parse_script(explainer(), "explainer", marks={"a", "b"})
    assert [x.kind for x in s.scenes].count("diagram") == 6
    assert s.scenes[-1].clip == {"from": "a", "to": "b"}


def test_rejects_too_few_diagrams_and_unknown_marker():
    obj = explainer()
    del obj["scenes"][1]
    msg = problems(obj, marks={"a"})
    assert "at least 6 diagram" in msg and "'b' is not a timeline marker" in msg


def test_rejects_external_svg_and_long_lines():
    obj = explainer()
    obj["scenes"][1]["svg"] = SVG.replace("</svg>", '<image href="https://x.test/a.png"/></svg>')
    obj["scenes"][2]["lines"] = ["あ" * 61]
    msg = problems(obj)
    assert "self-contained" in msg and "longer than" in msg


def test_internal_url_refs_are_fine():
    obj = explainer()
    obj["scenes"][1]["svg"] = SVG.replace("</svg>", '<rect fill="url(#g)"/><use href="#g"/></svg>')
    parse_script(obj, "explainer")


def test_figure_heading_must_exist_and_demo_scripts_are_demo_only():
    obj = explainer()
    obj["scenes"][1]["figure"] = {"caption": "c", "after_heading": "無い見出し"}
    assert "not a heading of the post" in problems(obj, headings={"計測結果"})
    assert "only demo scenes" in problems(explainer(), kind="demo")


def test_extract_json_tolerates_fences_and_chatter():
    assert extract_json('Here:\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ScriptError):
        extract_json("no json here")


def test_generate_retries_once_with_problems(tmp_path):
    (tmp_path / "content/posts").mkdir(parents=True)
    (tmp_path / "content/posts/2026-01-01-x.md").write_text("+++\ntitle = 't'\n+++\n## 計測結果\n")
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return "oops" if len(prompts) == 1 else json.dumps(explainer())

    out = generate(tmp_path, "x", "explainer", ask=ask)
    assert len(prompts) == 2 and "不正" in prompts[1]
    assert json.loads(out.read_text())["title"] == "T"


POST = "+++\ntitle = \"t\"\n+++\n\n## 何を試したか\n\n本文。\n\n## 計測結果\n\n表。\n"


def test_embed_is_idempotent_and_replaces():
    figs = [("a", "図A", "説明A", "何を試したか"), ("b", "図B", "説明B", "何を試したか"), ("c", "図C", "説明C", "計測結果")]
    once = embed_figures(POST, "x", figs)
    assert embed_figures(once, "x", figs) == once
    assert once.count('<figure class="diagram">') == 3
    assert "## 何を試したか\n\n<!-- fig:x-fig-a.svg -->" in once
    assert "<!-- /fig -->\n\n本文。" in once
    fewer = embed_figures(once, "x", figs[:1])
    assert fewer.count("<figure") == 1 and embed_figures(once, "x", []) == POST


def test_set_front_matter_adds_then_replaces():
    once = set_front_matter(POST, "video", "x-explainer.mp4")
    assert 'video = "x-explainer.mp4"\n+++' in once
    assert set_front_matter(once, "video", "x-explainer.mp4") == once
