"""Primary sources. Many picks retell something else (an article written up from a
YouTube talk, for example); the summary should be read from that origin, not only
from the retelling.

FINDERS are pure: (page url, page html) -> origin url or None, one per kind.
FETCHERS turn an origin url into (Origin, text). Add a kind by adding to both.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from dataclasses import dataclass

from digest.sources import TIMEOUT, USER_AGENT

log = logging.getLogger(__name__)
MAX_TEXT = 40_000
KIND_LABEL = {"video": "動画"}


@dataclass(frozen=True)
class Origin:
    kind: str             # a key of KIND_LABEL
    url: str
    title: str
    publisher: str        # channel or site name
    minutes: int | None
    captions: str | None  # video only: "manual" or "auto" (speech recognition, has errors)


# --- video (YouTube) ----------------------------------------------------------

YT = re.compile(r"(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:[^\"'<>\s]*?&(?:amp;)?)?v=|embed/|shorts/|live/)|youtu\.be/)([\w-]{11})")


def find_youtube(page_url: str, html: str) -> str | None:
    """The page is a video, or it carries exactly one video, or the video id is in the page's own URL."""
    if m := YT.search(page_url):
        return f"https://www.youtube.com/watch?v={m.group(1)}"
    ids = list(dict.fromkeys(m.group(1) for m in YT.finditer(html)))
    named = [i for i in ids if i.lower() in page_url.lower()]
    pick = named[0] if named else ids[0] if len(ids) == 1 else None
    return f"https://www.youtube.com/watch?v={pick}" if pick else None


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


FINDERS = {"video": find_youtube}
FETCHERS = {"video": fetch_youtube}


def find(page_url: str, html: str) -> tuple[str, str] | None:
    for kind, finder in FINDERS.items():
        if url := finder(page_url, html):
            return kind, url
    return None


def fetch(kind: str, url: str) -> tuple[Origin, str]:
    return FETCHERS[kind](url)
