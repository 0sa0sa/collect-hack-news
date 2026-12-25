"""Triage the day's items for hands-on posts: which can run safely in the sandbox, and how to measure them.

data/handson/<day>.json, one file per day, written only by `digest handson`:

    {"day": "YYYY-MM-DD", "model": str, "prompt_version": str,
     "items": [{"id": summary id, "url": str, "title": str,
                "verdict": "run"|"skip", "reason": str, "safety": str,
                # only when verdict == "run":
                "slug": str, "kind": "cli"|"library"|"web-ui"|"spec"|"algorithm",
                "experiment": str, "metrics": [str], "fetch": [str], "effort": "small"|"medium"|"large"}]}

The model reads the blog's own summaries, not the pages, so the verdict is a first pass: the hands-on-post
skill reviews the source itself before anything runs. Model output is parsed here, at the boundary.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from digest.script import MODEL, ScriptError, ask_claude, extract_json
from digest.scoring import load_topics
from digest.store import day_path, list_days, published, url_key
from digest.summaries import load_summaries

log = logging.getLogger(__name__)
PROMPT_VERSION = "handson-triage.v2"
PROMPT = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"
KINDS = ("cli", "library", "web-ui", "spec", "algorithm")
EFFORTS = ("small", "medium", "large")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_SUMMARY = 1_500


def handson_path(data_dir: Path, day: str) -> Path:
    return data_dir / "handson" / f"{day}.json"


def build_prompt(entries: list[dict]) -> str:
    lines = []
    for e in entries:
        lines.append(f"## id: {e['id']}\n- タイトル: {e['title']}\n- URL: {e['url']}\n- 要約: {e['summary']}\n- 要点: "
                     + " / ".join(e["points"]))
    return PROMPT.read_text(encoding="utf-8").replace("{items}", "\n\n".join(lines))


def parse(obj, entries: list[dict]) -> list[dict]:
    """Model output -> one checked verdict per input entry, in input order."""
    by_id = {e["id"]: e for e in entries}
    problems, out = [], {}
    for raw in (obj.get("items") if isinstance(obj, dict) else None) or []:
        i = raw.get("id")
        if i not in by_id:
            problems.append(f"unknown id {i!r}")
            continue
        v = {"id": i, "url": by_id[i]["url"], "title": by_id[i]["title"], "verdict": raw.get("verdict"),
             "reason": str(raw.get("reason") or "").strip(), "safety": str(raw.get("safety") or "").strip()}
        if v["verdict"] not in ("run", "skip"):
            problems.append(f"{i}: verdict must be run or skip")
        if not v["reason"] or not v["safety"]:
            problems.append(f"{i}: reason and safety are required")
        if v["verdict"] == "run":
            v.update(slug=raw.get("slug"), kind=raw.get("kind"), experiment=str(raw.get("experiment") or "").strip(),
                     metrics=[str(m).strip() for m in raw.get("metrics") or [] if str(m).strip()],
                     fetch=[str(f).strip() for f in raw.get("fetch") or [] if str(f).strip()], effort=raw.get("effort"))
            if not (isinstance(v["slug"], str) and SLUG.match(v["slug"]) and len(v["slug"]) <= 40):
                problems.append(f"{i}: slug must be lowercase words joined by hyphens")
            if v["kind"] not in KINDS:
                problems.append(f"{i}: kind must be one of {KINDS}")
            if v["effort"] not in EFFORTS:
                problems.append(f"{i}: effort must be one of {EFFORTS}")
            if not v["experiment"] or not 2 <= len(v["metrics"]) <= 4:
                problems.append(f"{i}: an experiment and 2-4 metrics are required")
        out[i] = v
    problems += [f"{i}: missing" for i in by_id if i not in out]
    slugs = [v["slug"] for v in out.values() if v["verdict"] == "run"]
    problems += [f"slug {s!r} is used twice" for s in set(slugs) if slugs.count(s) > 1]
    if problems:
        raise ScriptError(problems)
    return [out[e["id"]] for e in entries]


def triage(root: Path, day: str | None = None, ask=ask_claude, force: bool = False) -> Path | None:
    data = root / "data"
    day = day or next(iter(list_days(data)), None)
    if day is None or not day_path(data, day).exists():
        log.error("no data/daily file for %s", day)
        return None
    out = handson_path(data, day)
    summaries = load_summaries(data)
    entries = []
    for scored in published(data, load_topics(root / "config/interests.toml")).get(day, []):
        s = summaries.get(url_key(scored.item.url))
        if s and s.status == "ok":
            entries.append({"id": s.id, "url": s.url, "title": s.title, "summary": s.summary[:MAX_SUMMARY],
                            "points": s.points})
    done = {}
    if out.exists() and not force:
        done = {v["id"]: v for v in json.loads(out.read_text(encoding="utf-8"))["items"]}
    todo = [e for e in entries if e["id"] not in done]
    if not todo:
        log.info("handson %s: all %d items already triaged", day, len(entries))
        return out
    prompt = build_prompt(todo)
    try:
        verdicts = parse(extract_json(ask(prompt)), todo)
    except ScriptError as e:
        retry = f"{prompt}\n\n# 前回の出力は次の理由で不正だった。直した JSON だけを出力すること\n\n" + "\n".join(f"- {p}" for p in e.problems)
        verdicts = parse(extract_json(ask(retry)), todo)
    taken = {v.get("slug") for v in done.values()}
    for v in verdicts:
        if v["verdict"] == "run" and v["slug"] in taken:
            v["slug"] = f"{v['slug']}-{v['id'][:4]}"
        done[v["id"]] = v
    items = [done[e["id"]] for e in entries if e["id"] in done]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"day": day, "model": MODEL, "prompt_version": PROMPT_VERSION, "items": items},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    runs = [v for v in items if v["verdict"] == "run"]
    log.info("handson %s: %d items, %d runnable: %s", day, len(items), len(runs), ", ".join(v["slug"] for v in runs))
    return out
