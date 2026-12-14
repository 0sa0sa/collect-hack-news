"""Primary sources. Many picks retell something else (a write-up of a YouTube talk,
news about a paper, a report on a company's announcement); the summary should be
read from that origin, not only from the retelling.

Finding an origin takes two steps:
- `find`: URL shapes that settle it alone (the page is itself a video or a paper,
  or the page's URL names the one video it carries). Pure.
- `choose`: otherwise the links in the article body go to the model, which names
  the one the article mainly reports on, or none. Most links are references.
FETCHERS turn an origin into (Origin, text) by kind; the summary model then says
again whether the article really retells it (origin_is_basis).
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from html import unescape
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from digest.sources import TIMEOUT, USER_AGENT

log = logging.getLogger(__name__)
MAX_TEXT = 40_000
KIND_LABEL = {"video": "動画", "paper": "論文", "announcement": "公式発表", "report": "調査報告"}
MAX_LINKS = 40
SELECT_PROMPT = Path(__file__).parent / "prompts" / "origin-select.v1.md"


@dataclass(frozen=True)
class Origin:
    kind: str             # a key of KIND_LABEL
    url: str
    title: str
    publisher: str        # channel or site name
    minutes: int | None   # to watch (video) or to read (text)
    captions: str | None  # video only: "manual" or "auto" (speech recognition, has errors)


# --- video (YouTube) ----------------------------------------------------------

YT = re.compile(r"(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:[^\"'<>\s]*?&(?:amp;)?)?v=|embed/|shorts/|live/)|youtu\.be/)([\w-]{11})")


def find_youtube(page_url: str, html: str) -> str | None:
    """The page is a video, or the page's own URL names a video it carries (a write-up of that video).
    A page that merely embeds a video is left to `choose`: official posts often embed a promo."""
    if m := YT.search(page_url):
        return f"https://www.youtube.com/watch?v={m.group(1)}"
    named = [i for i in dict.fromkeys(m.group(1) for m in YT.finditer(html)) if i.lower() in page_url.lower()]
    return f"https://www.youtube.com/watch?v={named[0]}" if named else None


def json3_text(obj: dict) -> str:
    """YouTube json3 captions to one line of plain text."""
    text = "".join(seg.get("utf8", "") for ev in obj.get("events", []) for seg in ev.get("segs", []) or [])
    return " ".join(text.split())


def _track(tracks: dict, lang: str) -> str | None:
    for key in (f"{lang}-orig", lang, *sorted(k for k in tracks if k.split("-")[0] == lang)):
        for fmt in tracks.get(key) or []:
            if fmt.get("ext") == "json3" and fmt.get("url"):
                return fmt["url"]
    return None


def fetch_youtube(url: str) -> tuple[Origin, str]:
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    lang = (info.get("language") or "ja").split("-")[0]
    # one caption request only: asking for several languages gets HTTP 429 from YouTube
    manual = _track(info.get("subtitles") or {}, lang)
    track = manual or _track(info.get("automatic_captions") or {}, lang)
    if not track:
        raise ValueError(f"no {lang} captions")
    req = urllib.request.Request(track, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        text = json3_text(json.loads(r.read()))
    if len(text) < 300:
        raise ValueError("captions too short to summarize")
    head = f"タイトル: {info.get('title', '')}\n概要欄: {(info.get('description') or '')[:1500]}\n\n字幕:\n"
    duration = info.get("duration")
    return Origin("video", f"https://www.youtube.com/watch?v={info['id']}", info.get("title") or "",
                  info.get("channel") or info.get("uploader") or "", round(duration / 60) if duration else None,
                  "manual" if manual else "auto"), (head + text)[:MAX_TEXT]


# --- paper (arXiv, or any paper page or PDF) ---------------------------------

ARXIV = re.compile(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})(?:v\d+)?", re.I)


def find_arxiv(page_url: str) -> str | None:
    m = ARXIV.search(page_url)
    return f"https://arxiv.org/abs/{m.group(1)}" if m else None


def fetch_paper(url: str) -> tuple[Origin, str]:
    from digest.summaries import PDF_PAGES, article_text, http_get, reading_minutes

    if m := ARXIV.search(url):
        aid = m.group(1)
        feed = http_get(f"https://export.arxiv.org/api/query?id_list={aid}")[1].decode("utf-8", "replace")
        entry = feed.split("<entry>", 1)[-1]
        title = " ".join(re.sub(r"<[^>]+>", "", (re.search(r"<title>(.*?)</title>", entry, re.S) or [None, ""])[1]).split())
        abstract = " ".join((re.search(r"<summary>(.*?)</summary>", entry, re.S) or [None, ""])[1].split())
        body = article_text(*http_get(f"https://arxiv.org/pdf/{aid}"), url)
        text = f"タイトル: {title}\n要旨: {abstract}\n\n本文（先頭 {PDF_PAGES} ページ）:\n{body}"
        return Origin("paper", f"https://arxiv.org/abs/{aid}", title, "arXiv", reading_minutes(body), None), text[:MAX_TEXT]
    return _page("paper", url)


# --- announcement (an official post, release notes, press release) -------------

def _page(kind: str, url: str) -> tuple[Origin, str]:
    from digest.summaries import MIN_ARTICLE, article_text, http_get, reading_minutes

    ctype, body = http_get(url)
    text = article_text(ctype, body, url)
    if len(text) < MIN_ARTICLE:
        raise ValueError("too little text")
    html = body.decode("utf-8", "replace") if "html" in ctype else ""
    title = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html) or re.search(r"<title[^>]*>(.*?)</title>", html, re.S)
    site = re.search(r'<meta[^>]+property="og:site_name"[^>]+content="([^"]+)"', html)
    host = urlsplit(url).netloc.removeprefix("www.")
    return (Origin(kind, url, " ".join(unescape(title.group(1)).split()) if title else host,
                   unescape(site.group(1)) if site else host, reading_minutes(text), None), text[:MAX_TEXT])


def fetch_announcement(url: str) -> tuple[Origin, str]:
    return _page("announcement", url)


def fetch_video(url: str) -> tuple[Origin, str]:
    if not YT.search(url):
        raise ValueError("only YouTube videos can be read (captions)")
    return fetch_youtube(url)


def fetch_report(url: str) -> tuple[Origin, str]:
    return _page("report", url)


FETCHERS = {"video": fetch_video, "paper": fetch_paper, "announcement": fetch_announcement, "report": fetch_report}


def find(page_url: str, html: str) -> tuple[str, str] | None:
    """Origins that the URLs alone settle."""
    if url := find_arxiv(page_url):
        return "paper", url
    if url := find_youtube(page_url, html):
        return "video", url
    return None


def fetch(kind: str, url: str) -> tuple[Origin, str]:
    return FETCHERS[kind](url)


# --- the model picks among the article's links ---------------------------------

SHARE = re.compile(r"(twitter|x|facebook|linkedin|reddit|hatena|line|pinterest)\.(com|me|ne\.jp)/(intent|share|sharer|home\?status)|"
                   r"/(share|sharer|intent)[/?]|^mailto:", re.I)


def body_links(page_url: str, markdown: str) -> list[tuple[str, str]]:
    """(anchor text, url) of the external links in the article body, first appearance order."""
    host = urlsplit(page_url).netloc.removeprefix("www.")
    seen, out = set(), []
    for text, url in re.findall(r"\[([^\]]*)\]\((https?://[^)\s]+)\)", markdown):
        url = url.split("#", 1)[0]
        if url in seen or urlsplit(url).netloc.removeprefix("www.") == host or SHARE.search(url):
            continue
        seen.add(url)
        out.append((" ".join(text.split())[:80], url))
    return out[:MAX_LINKS]


# papers are often cited outside the text body ("Nature, 2026. DOI: ..."), and videos are embedded, not linked
PAPER_LINK = re.compile(r'https?://(?:doi\.org/10\.|(?:www\.)?arxiv\.org/(?:abs|pdf)/|(?:www\.)?(?:bio|med)rxiv\.org/content/'
                        r'|(?:www\.)?nature\.com/articles/|(?:www\.)?science\.org/doi/|openreview\.net/(?:forum|pdf)'
                        r'|aclanthology\.org/|dl\.acm\.org/doi/|ieeexplore\.ieee\.org/document/|(?:www\.)?pnas\.org/doi/'
                        r'|journals\.plos\.org/|(?:www\.)?cell\.com/)[^"\'<>\s]+', re.I)


def page_links(html: str) -> list[tuple[str, str]]:
    """Paper links anywhere in the page, and embedded videos."""
    papers = [("（ページ内の論文リンク）", unescape(u)) for u in dict.fromkeys(PAPER_LINK.findall(html))]
    videos = [("（埋め込み動画）", f"https://www.youtube.com/watch?v={i}") for i in dict.fromkeys(m.group(1) for m in YT.finditer(html))]
    return papers + videos


def parse_choice(obj, links: list[tuple[str, str]]) -> tuple[str, str] | None:
    """The model's {"index": int|null, "kind": ...} -> (kind, url), validated against the list it was shown."""
    if not isinstance(obj, dict) or obj.get("index") is None:
        return None
    i, kind = obj.get("index"), obj.get("kind")
    if not (isinstance(i, int) and 1 <= i <= len(links) and kind in FETCHERS):
        raise ValueError(f"bad choice {obj!r}")
    url = links[i - 1][1]
    if kind == "paper" and (aid := find_arxiv(url)):
        url = aid
    return kind, url


def choose(title: str, page_url: str, text: str, html: str, ask=None) -> tuple[str, str] | None:
    """Ask the model which body link, if any, is the primary source the article reports on."""
    import trafilatura
    from digest.script import ask_claude, extract_json

    md = trafilatura.extract(html, url=page_url, output_format="markdown", include_links=True) or ""
    links = body_links(page_url, md)
    have = {u for _, u in links}
    links += [(t, u) for t, u in page_links(html) if u not in have][: MAX_LINKS - len(links)]
    if not links:
        return None
    listing = "\n".join(f"{n}. {t or '（リンク文字なし）'} — {u}" for n, (t, u) in enumerate(links, 1))
    prompt = (SELECT_PROMPT.read_text(encoding="utf-8").replace("{title}", title).replace("{url}", page_url)
              .replace("{text}", text[:8000]).replace("{links}", listing))
    choice = parse_choice(extract_json((ask or ask_claude)(prompt)), links)
    if choice:
        log.info("origin chosen for %s: %s %s", page_url, *choice)
    return choice
