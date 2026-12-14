"""Pick summaries: the blog reads each top pick and writes its own Japanese summary.

A summary lives at data/summaries/<id>.json, id = summary_id(url):

    {"id": str, "url": str, "title": str, "source": "hn"|"lobsters"|"x",
     "discussion_url": str, "picked_on": "YYYY-MM-DD", "fetched_at": ISO time,
     "status": "ok"|"unavailable",      # unavailable: the article text could not be fetched
     "reading_minutes": int | null,     # of the fetched article text
     "summary": str,                    # Japanese markdown, own words
     "points": [str],                   # 3-5
     "why_you": str,
     "discussion": str | null,          # themes of the HN/Lobsters comments, no usernames
     "diagram_svg": str | null, "diagram_caption": str | null,
     "model": str, "prompt_version": str}

Fetched pages and model output are parsed here, at the boundary; the site
trusts the Summary it loads.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

from digest import origins
from digest.models import ScoredItem
from digest.origins import KIND_LABEL, Origin
from digest.privacy import scan_text
from digest.script import MODEL, ScriptError, ask_claude, extract_json, svg_problem
from digest.sources import TIMEOUT, USER_AGENT
from digest.store import url_key

log = logging.getLogger(__name__)
PROMPT_VERSION = "pick-summary.v3"
PROMPT = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"
STATUSES = ("ok", "unavailable")
MAX_ARTICLE = 40_000
MAX_DISCUSSION = 12_000
MAX_COMMENT = 1_500
WORKERS = 3  # claude -p runs at once
MIN_ARTICLE = 600  # less than this after extraction is a paywall, a login wall or an error page (see substantial)
PDF_PAGES = 15
SUMMARY_LEN = (250, 1100)  # the prompt asks for 400-700
MAX_QUOTE = 40
VERBATIM = 50  # a run of this many characters copied from the source is a long quote


class SummaryError(ScriptError):
    pass


@dataclass(frozen=True)
class Summary:
    id: str
    url: str
    title: str
    source: str
    discussion_url: str
    picked_on: str
    fetched_at: str
    status: str
    reading_minutes: int | None
    summary: str
    points: list[str]
    why_you: str
    discussion: str | None
    diagram_svg: str | None
    diagram_caption: str | None
    model: str
    prompt_version: str
    origin: dict | None = None  # asdict(Origin) when the article retells it and the summary was read from it

    @classmethod
    def from_dict(cls, d: dict) -> Summary:
        return cls(**{k: d.get(k) for k in cls.__dataclass_fields__})

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=1) + "\n"


def summary_id(url: str) -> str:
    return hashlib.sha1(url_key(url).encode()).hexdigest()[:12]


def summary_path(data_dir: Path, url: str) -> Path:
    return data_dir / "summaries" / f"{summary_id(url)}.json"


def load_summaries(data_dir: Path) -> dict[str, Summary]:
    """url_key -> Summary for every stored summary."""
    out = {}
    for path in sorted((data_dir / "summaries").glob("*.json")):
        s = Summary.from_dict(json.loads(path.read_text(encoding="utf-8")))
        out[url_key(s.url)] = s
    return out


# --- model output -----------------------------------------------------------

def _str(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def parse_output(obj, article: str | None, has_discussion: bool, origin_text: str | None = None) -> dict:
    """Validate the model's JSON. `article` and `origin_text` are the texts it was given
    (None when absent); copied runs from either count as long quotes."""
    if not isinstance(obj, dict):
        raise SummaryError(["top level must be an object"])
    errs: list[str] = []
    summary, points, why = obj.get("summary"), obj.get("points"), obj.get("why_you")
    discussion, svg, caption = obj.get("discussion"), obj.get("diagram_svg"), obj.get("diagram_caption")
    basis = obj.get("origin_is_basis")
    if not _str(summary):
        errs.append("summary must be a non-empty string")
    elif not SUMMARY_LEN[0] <= len(summary) <= SUMMARY_LEN[1]:
        errs.append(f"summary is {len(summary)} chars; write 400-700")
    if not (isinstance(points, list) and 3 <= len(points) <= 5 and all(_str(p) for p in points)):
        errs.append("points must be a list of 3-5 non-empty strings")
        points = []
    if not _str(why):
        errs.append("why_you must be a non-empty string")
    if has_discussion and not _str(discussion):
        errs.append("discussion must summarize the comments that were given")
    if not has_discussion and discussion is not None:
        errs.append("discussion must be null: no comments were given")
    if origin_text is not None and not isinstance(basis, bool):
        errs.append("origin_is_basis must be true or false: a primary source was given")
    if origin_text is None and basis is not None:
        errs.append("origin_is_basis must be null: no primary source was given")
    if svg is None:
        if article is not None or basis:
            errs.append("diagram_svg is required when the article text was given")
        if caption is not None:
            errs.append("diagram_caption must be null when diagram_svg is null")
    else:
        if problem := svg_problem(svg):
            errs.append(f"diagram_svg {problem}")
        elif re.search(r"\son[a-z]+\s*=", svg, re.I):
            errs.append("diagram_svg must not have event attributes (on...=)")
        if not _str(caption):
            errs.append("diagram_caption must be a non-empty string when there is a diagram")
    prose = "\n".join(x for x in [summary, *points, why, discussion, caption] if isinstance(x, str))
    for q in re.findall(r"「([^」]*)」|“([^”]*)”|\"([^\"]*)\"", prose):
        q = next(filter(None, q), "")
        if len(q) > MAX_QUOTE:
            errs.append(f"quote longer than {MAX_QUOTE} chars: {q[:20]}...")
    if article or origin_text:
        src, mine = _squash(f"{article or ''}\n{origin_text or ''}"), _squash(prose)
        for i in range(0, max(0, len(mine) - VERBATIM) + 1, 10):
            chunk = mine[i:i + VERBATIM]
            if len(chunk) == VERBATIM and chunk in src:
                errs.append(f"copied {VERBATIM}+ chars verbatim from the article: {chunk[:20]}...")
                break
    for _, kind, hit in scan_text(prose + "\n" + (svg or "")):
        errs.append(f"looks like personal information ({kind}): {hit}")
    if errs:
        raise SummaryError(errs)
    return {"summary": summary.strip(), "points": [p.strip() for p in points], "why_you": why.strip(),
            "discussion": discussion.strip() if isinstance(discussion, str) else None,
            "diagram_svg": svg, "diagram_caption": caption.strip() if isinstance(caption, str) else None,
            "origin_is_basis": basis is True}


# --- fetching ---------------------------------------------------------------

@dataclass(frozen=True)
class Source:
    article: str | None   # main text, None when it could not be fetched
    discussion: str        # top-level comments, author names stripped; "" when none
    reading_minutes: int | None
    origin: Origin | None = None    # the primary source the article points at, if one was found and read
    origin_text: str | None = None


def http_get(url: str, retries: int = 1) -> tuple[str, bytes]:
    """(content type, body). Generic UA, timeout, one retry on network errors and 5xx."""
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/pdf,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                body = resp.read(20_000_000)
                # some servers gzip whatever the request asked for
                return resp.headers.get("Content-Type", ""), gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == retries:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries:
                raise
        time.sleep(2)
    raise AssertionError("unreachable")


def html_text(html: str) -> str:
    """Comment HTML (HN/Lobsters) to plain text."""
    text = re.sub(r"<p>|<br\s*/?>", "\n", html)
    return unescape(re.sub(r"<[^>]+>", "", text)).strip()


def article_text(ctype: str, body: bytes, url: str) -> str:
    if "pdf" in ctype or body[:5] == b"%PDF-":
        from pypdf import PdfReader
        pages = PdfReader(io.BytesIO(body)).pages[:PDF_PAGES]
        return "\n".join((p.extract_text() or "") for p in pages).strip()
    if urlsplit(url).netloc.endswith("speakerdeck.com"):  # slides are images; the deck page carries their text
        slides = re.findall(r'<div class="slide-transcript">.*?<a\b[^>]*>(.*?)</a>', body.decode("utf-8", errors="replace"), re.S)
        if slides:
            return "\n".join(f"スライド {n}: {" ".join(unescape(re.sub(r"<[^>]+>", " ", t)).split())}" for n, t in enumerate(slides, 1))
    import trafilatura
    return (trafilatura.extract(body.decode("utf-8", errors="replace"), url=url,
                                include_comments=False, include_tables=True) or "").strip()


def substantial(text: str) -> bool:
    """Enough text to be the article itself. A CJK character carries about two ASCII characters' worth,
    so a short Japanese post is not mistaken for a paywall teaser."""
    return sum(1 if c.isascii() else 2 for c in text) >= MIN_ARTICLE


def reading_minutes(text: str) -> int:
    ascii_share = sum(c.isascii() for c in text) / max(1, len(text))
    minutes = len(text.split()) / 230 if ascii_share > 0.8 else len(text) / 500
    return max(1, round(minutes))


def comments_text(bodies: list[str]) -> str:
    out, total = [], 0
    for b in bodies:
        b = b.strip()
        if not b or b in ("[deleted]", "[flagged]"):
            continue
        b = b[:MAX_COMMENT]
        if total + len(b) > MAX_DISCUSSION:
            break
        out.append(f"- {b}")
        total += len(b)
    return "\n".join(out)


def fetch_discussion(item) -> tuple[str, str]:
    """(top-level comment texts, story text). Only comment bodies are kept, never authors."""
    if item.source == "hn":
        story = json.loads(http_get(f"https://hn.algolia.com/api/v1/items/{item.id}")[1])
        kids = [html_text(c.get("text") or "") for c in story.get("children", []) if c.get("type") == "comment"]
        return comments_text(kids), html_text(story.get("text") or "")
    if item.source == "lobsters":
        story = json.loads(http_get(f"https://lobste.rs/s/{item.id}.json")[1])
        top = [c for c in story.get("comments", []) if c.get("depth", c.get("indent_level", 1) - 1) == 0]
        kids = [c.get("comment_plain") or html_text(c.get("comment") or "") for c in top]
        return comments_text(kids), html_text(story.get("description") or "")
    return "", ""


def fetch_source(item) -> Source:
    try:
        discussion, story_text = fetch_discussion(item)
    except Exception as e:
        log.warning("discussion for %s: %s", item.url, e)
        discussion, story_text = "", ""
    html = ""
    if item.source != "x" and item.url == item.discussion_url:  # Ask HN etc.: the story text is the article
        text = story_text
    else:
        # a GitHub blob page wraps a PDF in a viewer; the raw URL serves the file
        url = re.sub(r"^(https://github\.com/[^/]+/[^/]+)/blob/(.+\.pdf)$", r"\1/raw/\2", item.url)
        try:
            ctype, body = http_get(url)
            text = article_text(ctype, body, url)
            if "html" in ctype:
                html = body.decode("utf-8", errors="replace")
        except Exception as e:
            log.warning("article %s: %s", item.url, e)
            text = ""
    origin = origin_text = None
    found = origins.find(item.url, html)
    if not found and html and substantial(text):
        try:
            found = origins.choose(item.title, item.url, text, html)
        except Exception as e:
            log.warning("choosing a primary source for %s: %s", item.url, e)
    if found:
        try:
            origin, origin_text = origins.fetch(*found)
            log.info("primary source for %s: %s", item.url, origin.url)
        except Exception as e:  # no origin is not a failure; the article alone still gets summarized
            log.warning("primary source %s: %s", found[1], e)
    # a video or paper page itself: its captions or PDF are the source, not the page text
    if not substantial(text) or (origin and origins.find(item.url, "")):
        return Source(None, discussion, None, origin, origin_text)
    return Source(text[:MAX_ARTICLE], discussion, reading_minutes(text), origin, origin_text)


# --- generation -------------------------------------------------------------

def build_prompt(s: ScoredItem, src: Source) -> str:
    i = s.item
    meta = (f"- タイトル: {i.title}\n- URL: {i.url}\n- 出典: {i.source}\n"
            f"- 一致したトピック: {'、'.join(s.topics) or '（なし）'}")
    article = src.article or "本文は取得できませんでした（有料記事・ログインが必要・取得エラーなど）。"
    discussion = src.discussion or "（コメントは渡されていない）"
    if o := src.origin:
        captions = {"auto": "・字幕は自動生成（誤認識を含む）", "manual": "・字幕は投稿者が付けたもの"}.get(o.captions or "", "")
        origin = (f"{KIND_LABEL[o.kind]}「{o.title}」（{o.publisher}{captions}）\n{o.url}\n\n{src.origin_text}")
    else:
        origin = "（見つからなかった。origin_is_basis は null）"
    return (f"{PROMPT.read_text(encoding='utf-8')}\n\n# 記事のメタ情報\n\n{meta}\n\n"
            f"# 本文\n\n{article}\n\n# 大元の情報源\n\n{origin}\n\n"
            f"# 議論のコメント（トップレベルのみ、投稿者名は除去済み）\n\n{discussion}")


def summarize_item(s: ScoredItem, day: str, src: Source, ask=ask_claude) -> Summary:
    """Ask the model, validate, retry once with the problems listed."""
    prompt = build_prompt(s, src)
    has_discussion = bool(src.discussion)

    def attempt(p: str) -> dict:
        return parse_output(extract_json(ask(p)), src.article, has_discussion, src.origin_text)

    try:
        out = attempt(prompt)
    except ScriptError as e:
        out = attempt(f"{prompt}\n\n# 前回の出力は次の理由で不正だった。直した JSON だけを出力すること\n\n"
                      + "\n".join(f"- {p}" for p in e.problems))
    i = s.item
    origin = asdict(src.origin) if out.pop("origin_is_basis") and src.origin else None
    return Summary(
        id=summary_id(i.url), url=i.url, title=i.title, source=i.source, discussion_url=i.discussion_url,
        picked_on=day, fetched_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        status="ok" if src.article or origin else "unavailable", reading_minutes=src.reading_minutes,
        model=MODEL, prompt_version=PROMPT_VERSION, origin=origin, **out)


def is_current(path: Path) -> bool:
    if not path.exists():
        return False
    return json.loads(path.read_text(encoding="utf-8")).get("prompt_version") == PROMPT_VERSION


def summarize(data_dir: Path, day: str, picks: list[ScoredItem], ask=ask_claude, fetch=fetch_source) -> int:
    """Write a summary for each pick that has none or an old prompt version.
    WORKERS items at a time, each to its own file; a failing item is logged and skipped. Returns the number of failures."""
    def one(s: ScoredItem) -> bool:
        path = summary_path(data_dir, s.item.url)
        if is_current(path):
            log.info("have %s (%s)", path.name, s.item.title)
            return True
        try:
            src = fetch(s.item)
            if src.article is None and src.origin is None and not src.discussion:
                raise SummaryError(["neither the article nor any comments could be fetched"])
            summary = summarize_item(s, day, src, ask)
            if leaks := scan_text(summary.to_json()):  # the build's privacy gate would refuse it
                raise SummaryError([f"looks like personal information ({k}): {h}" for _, k, h in leaks])
        except Exception as e:
            log.warning("skipped %s: %s", s.item.url, e)
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(summary.to_json(), encoding="utf-8")
        log.info("wrote %s [%s] %s", path.name, summary.status, s.item.title)
        return True

    with ThreadPoolExecutor(WORKERS) as ex:
        return sum(not ok for ok in ex.map(one, picks))
