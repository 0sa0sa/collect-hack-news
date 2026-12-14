"""One-page overview slide (16:9 SVG) at the top of every post and pick summary.

data/slides/<post|pick>-<id>.svg, written by `digest slides` with claude -p.
data/slides/index.json records a hash of what each slide was drawn from, so a
rerun redraws exactly the slides whose page text (or the prompt) changed.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from digest.privacy import scan_text
from digest.script import ask_claude, svg_problem

log = logging.getLogger(__name__)
PROMPT_VERSION = "overview-slide.v1"
PROMPT = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"
DIR = "data/slides"
MAX_SVG = 80_000
MAX_BODY = 14_000
WORKERS = 4
FIGURE = re.compile(r"<figure\b.*?</figure>|<video\b.*?</video>|<!--.*?-->", re.S)


def path(root: Path, key: str) -> Path:
    return root / DIR / f"{key.replace('/', '-')}.svg"


def sources(root: Path) -> dict[str, tuple[str, str]]:
    """page key -> (title, text the slide is drawn from)."""
    from digest.narrate import speakable
    from digest.origins import KIND_LABEL
    from digest.site import load_post
    from digest.summaries import load_summaries

    out: dict[str, tuple[str, str]] = {}
    for p in sorted((root / "content/posts").glob("*.md")):
        post = load_post(p)
        body = FIGURE.sub("", p.read_text(encoding="utf-8").split("+++", 2)[2])
        out[f"post/{post.slug}"] = (post.title, f"{post.summary}\n\n{body}".strip())
    for sm in load_summaries(root / "data").values():
        host = sm.url.split("/")[2].removeprefix("www.") if "//" in sm.url else ""
        intro = (f"{host} の記事と、その元になった{KIND_LABEL.get(sm.origin['kind'], '情報源')}を、このブログが読んで要約しました"
                 if sm.origin else f"{host} の記事を、このブログが読んで要約しました")
        lines = ([intro] + [l for l in sm.summary.split("\n") if l.strip()] + ["要点です"] + sm.points + [sm.why_you]
                 + ([l for l in sm.discussion.split("\n") if l.strip()] if sm.discussion else []))
        out[f"pick/{sm.id}"] = (speakable(sm.title).rstrip("。"), "\n".join(map(speakable, lines)))
    return out


def slide_problem(svg: str) -> str | None:
    if p := svg_problem(svg):
        return p
    if 'viewBox="0 0 1280 720"' not in svg:
        return 'viewBox must be "0 0 1280 720"'
    if len(svg) > MAX_SVG:
        return f"too large ({len(svg)} bytes)"
    if re.search(r"\son[a-z]+\s*=", svg, re.I):
        return "event attributes are not allowed"
    if leaks := scan_text(svg):
        return f"personal information pattern: {leaks[0][1]}"
    return None


def make(title: str, body: str, ask=ask_claude) -> str:
    prompt = PROMPT.read_text(encoding="utf-8").replace("{title}", title).replace("{body}", body[:MAX_BODY])
    for attempt in range(2):
        reply = ask(prompt).strip()
        reply = re.sub(r"^```\w*\n|\n```$", "", reply).strip()
        if not (problem := slide_problem(reply)):
            return reply + "\n"
        log.warning("%s: slide rejected (%s)%s", title[:40], problem, "; retrying" if attempt == 0 else "")
        prompt += f"\n\n# 前回の出力の問題\n{problem}。規則どおりに直した SVG だけを出力してください。"
    raise RuntimeError(f"no valid slide: {problem}")


def drawn_from(title: str, body: str) -> str:
    return hashlib.sha1(json.dumps([PROMPT_VERSION, title, body], ensure_ascii=False).encode()).hexdigest()[:16]


def run(root: Path, only: list[str] | None = None, force: bool = False) -> int:
    index_path = root / DIR / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    todo = {k: v for k, v in sources(root).items()
            if (not only or k in only) and (force or not path(root, k).exists() or index.get(k) != drawn_from(*v))}
    (root / DIR).mkdir(parents=True, exist_ok=True)

    def one(item):
        key, (title, body) = item
        try:
            path(root, key).write_text(make(title, body), encoding="utf-8")
            index[key] = drawn_from(title, body)
            log.info("%s: slide written", key)
            return True
        except Exception as e:  # one page failing must not lose the others
            log.error("%s: %s", key, e)
            return False

    with ThreadPoolExecutor(WORKERS) as ex:
        ok = list(ex.map(one, todo.items()))
    index_path.write_text(json.dumps(index, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0 if all(ok) else 1
