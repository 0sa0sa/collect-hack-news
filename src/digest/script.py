"""Narrated video scripts: the data shape, its validation, and generation.

A script lives at content/scripts/<slug>-<kind>.json, kind "explainer" or
"demo". Shape (see parse_script for the rules):

    {"title": str,
     "scenes": [{"id": str, "kind": "title"|"diagram"|"demo", "heading": str,
                 "svg": str,                          # diagram only
                 "clip": {"from": mark, "to": mark},  # demo only
                 "figure": {"caption": str, "after_heading": str} | null,
                 "lines": [str]}]}                    # narration = subtitles

LLM output is parsed here, at the boundary; everything downstream trusts
the Script it gets.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

KINDS = ("explainer", "demo")
SCENE_KINDS = ("title", "diagram", "demo")
MODEL = "claude-opus-5-5"
PROMPT = Path(__file__).parent / "prompts" / "video-script.v2.md"
MAX_LINE = 60  # hard limit; the prompt asks for ~45
MIN_DIAGRAMS = 6
ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
EXTERNAL = re.compile(r"<image\b|<script\b|<foreignObject\b|(?:href|src)\s*=\s*[\"'](?!#)|url\(\s*(?![\"']?#)|@import", re.I)


class ScriptError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class Scene:
    id: str
    kind: str
    heading: str
    lines: list[str]
    svg: str | None = None
    clip: dict | None = None  # {"from": mark id, "to": mark id}
    figure: dict | None = None  # {"caption": str, "after_heading": str}


@dataclass
class Script:
    title: str
    scenes: list[Scene] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n"


def _str(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def svg_problem(svg) -> str | None:
    """Why `svg` is not one self-contained <svg> element with a viewBox, or None."""
    if not (isinstance(svg, str) and svg.lstrip().startswith("<svg") and svg.rstrip().endswith("</svg>")):
        return "must be one <svg>...</svg> element"
    if "viewBox" not in svg:
        return "needs a viewBox"
    if m := EXTERNAL.search(svg):
        return f"must be self-contained (found {m.group()!r})"
    return None


def parse_script(obj, kind: str, marks: set[str] | None = None, headings: set[str] | None = None) -> Script:
    """Validate a decoded script. `marks` are timeline marker ids and
    `headings` the post's headings; each is checked only when given."""
    if kind not in KINDS:
        raise ScriptError([f"unknown script kind {kind!r}"])
    if not isinstance(obj, dict):
        raise ScriptError(["top level must be an object"])
    errs: list[str] = []
    if not _str(obj.get("title")):
        errs.append("title must be a non-empty string")
    raw = obj.get("scenes")
    if not isinstance(raw, list) or not raw:
        raise ScriptError(errs + ["scenes must be a non-empty list"])
    scenes, seen = [], set()
    for i, s in enumerate(raw):
        where = f"scenes[{i}]"
        if not isinstance(s, dict):
            errs.append(f"{where} must be an object")
            continue
        sid, sk = s.get("id"), s.get("kind")
        if not (isinstance(sid, str) and ID.match(sid)):
            errs.append(f"{where}.id must match {ID.pattern}")
        elif sid in seen:
            errs.append(f"{where}.id {sid!r} is repeated")
        seen.add(sid)
        where = f"scene {sid!r}" if isinstance(sid, str) else where
        if sk not in SCENE_KINDS:
            errs.append(f"{where}.kind must be one of {SCENE_KINDS}")
        if kind == "demo" and sk != "demo":
            errs.append(f"{where}: a demo script has only demo scenes")
        if not _str(s.get("heading")):
            errs.append(f"{where}.heading must be a non-empty string")
        lines = s.get("lines")
        if not isinstance(lines, list) or not lines or not all(_str(l) for l in lines):
            errs.append(f"{where}.lines must be a non-empty list of strings")
            lines = []
        for l in lines:
            if len(l) > MAX_LINE:
                errs.append(f"{where}: line longer than {MAX_LINE} chars: {l[:20]}...")
        svg, clip, fig = s.get("svg"), s.get("clip"), s.get("figure")
        if sk == "diagram":
            if problem := svg_problem(svg):
                errs.append(f"{where}.svg {problem}")
        elif svg is not None:
            errs.append(f"{where}: only diagram scenes have svg")
        if sk == "demo":
            if not (isinstance(clip, dict) and _str(clip.get("from")) and _str(clip.get("to"))):
                errs.append(f"{where}.clip must be {{from, to}} marker ids")
            elif marks is not None:
                for end in ("from", "to"):
                    if clip[end] not in marks:
                        errs.append(f"{where}.clip.{end} {clip[end]!r} is not a timeline marker")
            clip = {"from": clip["from"], "to": clip["to"]} if isinstance(clip, dict) else None
        elif clip is not None:
            errs.append(f"{where}: only demo scenes have clip")
        if fig is not None:
            if sk != "diagram":
                errs.append(f"{where}: only diagram scenes have figure")
            elif not (isinstance(fig, dict) and _str(fig.get("caption")) and _str(fig.get("after_heading"))):
                errs.append(f"{where}.figure must be null or {{caption, after_heading}}")
            else:
                if headings is not None and fig["after_heading"] not in headings:
                    errs.append(f"{where}.figure.after_heading {fig['after_heading']!r} is not a heading of the post")
                fig = {"caption": fig["caption"], "after_heading": fig["after_heading"]}
        scenes.append(Scene(id=sid, kind=sk, heading=s.get("heading"), lines=lines, svg=svg, clip=clip, figure=fig))
    if kind == "explainer":
        n = sum(s.kind == "diagram" for s in scenes)
        if n < MIN_DIAGRAMS:
            errs.append(f"an explainer needs at least {MIN_DIAGRAMS} diagram scenes, got {n}")
    if errs:
        raise ScriptError(errs)
    return Script(title=obj["title"], scenes=scenes)


def extract_json(text: str):
    """The first JSON object in model output, fences and chatter tolerated."""
    text = re.sub(r"^```(?:json)?\s*|\s*```\s*$", "", text.strip())
    start = text.find("{")
    if start < 0:
        raise ScriptError(["no JSON object in the output"])
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as e:
        raise ScriptError([f"invalid JSON: {e}"]) from e
    return obj


def post_headings(markdown: str) -> set[str]:
    return {m.group(1).strip() for m in re.finditer(r"^#{2,4}\s+(.+?)\s*$", markdown, re.M)}


def find_post(root: Path, slug: str) -> Path:
    hits = sorted((root / "content/posts").glob(f"*-{slug}.md"))
    if not hits:
        raise FileNotFoundError(f"no post content/posts/*-{slug}.md")
    return hits[-1]


def load_marks(root: Path, slug: str) -> list[dict]:
    path = root / "sandbox/out" / slug / "timeline.json"
    return json.loads(path.read_text()) if path.exists() else []


def run_summary(path: Path, max_output: int = 1500) -> str:
    """run.json without the timed casts, outputs trimmed: what a script writer needs."""
    run = json.loads(path.read_text())
    lines = []
    for side in run["sides"]:
        lines.append(f"## {side['name']}: {side['title']}")
        for st in side["steps"]:
            out = st["output"].strip()
            if len(out) > max_output:
                out = out[:max_output] + "\n..."
            lines.append(f"### {st['id']} {st['title']}\n$ {st['cmd']}\n{out}\n[exit {st['exit']}, {st['wall_s']:.2f} s]")
    return "\n\n".join(lines)


def build_prompt(root: Path, slug: str, kind: str) -> str:
    post = find_post(root, slug).read_text()
    parts = [PROMPT.read_text().replace("{{KIND}}", kind), f"# 記事 ({slug})\n\n{post}"]
    for label, path in [
        ("実験ノート notes.md", root / "experiments" / slug / "notes.md"),
        ("計測結果 metrics.json", root / "sandbox/out" / slug / "metrics.json"),
        ("ターミナルの実行記録 run.json の要約（手順ごとのコマンド・終了コード・実時間・出力）", root / "sandbox/out" / slug / "run.json"),
        ("録画のタイムライン timeline.json（clip の from/to にはこの id だけを使う）", root / "sandbox/out" / slug / "timeline.json"),
    ]:
        if path.exists():
            body = run_summary(path) if path.name == "run.json" else path.read_text()
            parts.append(f"# {label}\n\n{body}")
    return "\n\n".join(parts)


def ask_claude(prompt: str, timeout: int = 1200) -> str:
    out = subprocess.run(
        ["claude", "-p", "--model", MODEL, "--output-format", "json", "--tools", ""],
        input=prompt, capture_output=True, text=True, timeout=timeout, check=True,
    )
    reply = json.loads(out.stdout)
    if reply.get("is_error"):
        raise RuntimeError(f"claude -p failed: {reply.get('result')}")
    return reply["result"]


def generate(root: Path, slug: str, kind: str, ask=ask_claude) -> Path:
    """Ask the model for a script, validate, retry once with the problems
    listed, and write content/scripts/<slug>-<kind>.json."""
    marks = {m["id"] for m in load_marks(root, slug)} or None
    headings = post_headings(find_post(root, slug).read_text())
    prompt = build_prompt(root, slug, kind)
    text = ask(prompt)
    try:
        script = parse_script(extract_json(text), kind, marks, headings)
    except ScriptError as e:
        retry = (f"{prompt}\n\n# 前回の出力は次の理由で不正だった。直した JSON だけを出力すること\n\n"
                 + "\n".join(f"- {p}" for p in e.problems))
        script = parse_script(extract_json(ask(retry)), kind, marks, headings)
    out = root / "content/scripts" / f"{slug}-{kind}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(script.to_json())
    return out


def load_script(root: Path, slug: str, kind: str) -> Script:
    path = root / "content/scripts" / f"{slug}-{kind}.json"
    marks = {m["id"] for m in load_marks(root, slug)} or None
    return parse_script(json.loads(path.read_text()), kind, marks)
