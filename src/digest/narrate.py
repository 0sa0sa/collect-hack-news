"""Read-aloud audio for every post and pick summary, spoken by Soniox TTS.

data/narration.json maps a page to its audio (committed; the mp3 is an asset of
the `media` release, like the videos):

    {"post/<slug>" | "pick/<summary id>":
        {"file": "narr-<kind>-<id>-<sha8>.mp3", "seconds": float, "voice": str, "sha": str}}

`sha` hashes the spoken text and the voice, so a page is re-read only when its
words or the voice change, and a new reading gets a new file name.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

from digest.origins import KIND_LABEL
from digest.sources import USER_AGENT

log = logging.getLogger(__name__)
MANIFEST = "data/narration.json"
MEDIA = "content/media"
TTS_URL = "https://tts-rt.soniox.com/tts"
MODEL = "tts-rt-v2"
# Chosen 2026-12-14 by reading one post paragraph with six Japanese voices and transcribing it back
# (stt-async-v6): Kenji and Haruto had no content errors; Yuki and Sakura read ピース as "path".
VOICE = "Kenji"
SPEED = 0.9  # Soniox accepts 0.7-1.3; Kenji at 1.0 is ~430 characters a minute, brisk for listening
CREDIT = "Soniox TTS"
# one request may return at most 2 minutes of audio; ~350 Japanese characters is about 1 minute
CHUNK = 350
WORKERS = 3  # the REST API allows 3 concurrent requests

SKIP = {"pre", "figure", "table", "video", "audio", "svg", "script", "style", "button", "nav"}
BLOCK = {"h1", "h2", "h3", "h4", "p", "li", "blockquote", "dt", "dd", "figcaption"}
SPOKEN = [(re.compile(r"https?://\S+"), ""), (re.compile(r"\s*→\s*"), " から "), (re.compile(r"(\d)\s*[×x]\s*(\d)"), r"\1かける\2"), (re.compile(r"(\d)\s*×"), r"\1倍"),
          (re.compile(r"[*_`#>|]"), ""), (re.compile(r"[ \t　]+"), " ")]


class _Speech(HTMLParser):
    """Collects the prose of rendered HTML as one sentence-ended line per block; code, figures and tables are skipped."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.cur: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in BLOCK and not self.skip:
            self.flush()

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK and not self.skip:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.cur.append(data)

    def flush(self) -> None:
        line = speakable("".join(self.cur))
        self.cur = []
        if line:
            self.lines.append(line)


def speakable(text: str) -> str:
    for pat, rep in SPOKEN:
        text = pat.sub(rep, text)
    text = text.strip()
    if text and text[-1] not in "。！？!?":  # every block ends a sentence, so headings get a pause too
        text += "。"
    return text


def html_speech(html: str) -> list[str]:
    p = _Speech()
    p.feed(html)
    p.close()
    p.flush()
    return p.lines


def chunks(lines: list[str], limit: int = CHUNK) -> list[str]:
    """Pack sentences into requests of at most `limit` characters, never splitting a sentence that fits."""
    sentences = [s for line in lines for s in re.findall(r"[^。！？!?]+[。！？!?]*", line) or [line]]
    out: list[str] = []
    cur = ""
    for s in sentences:
        while len(s) > limit:  # a run-on sentence: cut at a comma near the limit, else hard
            cut = max(s.rfind("、", 0, limit), s.rfind(",", 0, limit))
            cut = cut + 1 if cut > limit // 2 else limit
            out, cur = (out + [cur] if cur else out), ""
            out.append(s[:cut])
            s = s[cut:]
        if len(cur) + len(s) > limit:
            out.append(cur)
            cur = ""
        cur += s
    return out + [cur] if cur else out


def api_key() -> str:
    key = os.environ.get("SONIOX_API_KEY", "")
    env = Path(__file__).resolve().parents[2] / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("SONIOX_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("'\"")
    if not key:
        raise RuntimeError("SONIOX_API_KEY is not set (environment or .env)")
    return key


def tts(text: str, voice: str = VOICE, key: str | None = None, speed: float = SPEED) -> bytes:
    body = json.dumps({"model": MODEL, "language": "ja", "voice": voice, "audio_format": "mp3",
                       "sample_rate": 44100, "bitrate": 128000, "speed": speed, "text": text}).encode()
    req = urllib.request.Request(TTS_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {key or api_key()}", "Content-Type": "application/json",
        "User-Agent": USER_AGENT})  # Cloudflare in front of Soniox answers Python's default agent with 403 (error 1010)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (408, 429, 500, 503) and attempt < 3:
                time.sleep(2 ** attempt * 3)
                continue
            raise RuntimeError(f"Soniox TTS {e.code}: {e.read()[:300].decode(errors='replace')}") from None
    raise AssertionError("unreachable")


def seconds(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return round(float(r.stdout.strip()), 1)


def synthesize(lines: list[str], out: Path, voice: str = VOICE, speed: float = SPEED) -> float:
    key = api_key()
    parts = chunks(lines)
    with ThreadPoolExecutor(WORKERS) as ex:
        audio = list(ex.map(lambda t: tts(t, voice, key, speed), parts))
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for i, a in enumerate(audio):
            f = Path(tmp) / f"{i:03}.mp3"
            f.write_bytes(a)
            files.append(f)
        listing = Path(tmp) / "list.txt"
        listing.write_text("".join(f"file '{f}'\n" for f in files))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100", str(out)], check=True)
    return seconds(out)


def load_manifest(root: Path) -> dict[str, dict]:
    p = root / MANIFEST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def pages(root: Path) -> dict[str, list[str]]:
    """Every page that gets a reading, as its spoken lines."""
    from digest.site import load_post  # site imports this module for the manifest
    from digest.summaries import load_summaries

    out: dict[str, list[str]] = {}
    for path in sorted((root / "content/posts").glob("*.md")):
        p = load_post(path)
        out[f"post/{p.slug}"] = [speakable(p.title)] + ([speakable(p.summary)] if p.summary else []) + html_speech(p.html)
    for sm in load_summaries(root / "data").values():
        host = re.sub(r"^www\.", "", sm.url.split("/")[2]) if "//" in sm.url else ""
        out[f"pick/{sm.id}"] = (
            [speakable(sm.title), speakable(
                f"{host} の記事と、その元になった{KIND_LABEL.get(sm.origin['kind'], '情報源')}を、このブログが読んで要約しました"
                if sm.origin else f"{host} の記事を、このブログが読んで要約しました")]
            + [speakable(l) for l in sm.summary.split("\n") if l.strip()]
            + ["要点です。"] + [speakable(p) for p in sm.points]
            + [speakable(sm.why_you)]
            + ([speakable(l) for l in sm.discussion.split("\n") if l.strip()] if sm.discussion else []))
    return out


def upload(path: Path) -> None:
    from digest import media  # media imports this module for the manifest
    r = media.gh("release", "upload", media.TAG, "--clobber", str(path))
    if r.returncode:
        raise RuntimeError(f"upload to release {media.TAG} failed: {r.stderr.strip()}")


def run(root: Path, only: list[str] | None = None, voice: str = VOICE, force: bool = False, publish: bool = True,
        speed: float = SPEED) -> int:
    """Read every page whose words changed; with publish, a page enters the manifest only once its mp3 is in the release."""
    manifest = load_manifest(root)
    media = root / MEDIA
    media.mkdir(parents=True, exist_ok=True)
    failed = 0
    for key, lines in pages(root).items():
        if only and key not in only:
            continue
        sha = hashlib.sha1(json.dumps([voice, MODEL, speed, lines], ensure_ascii=False).encode()).hexdigest()
        if not force and manifest.get(key, {}).get("sha") == sha:
            continue
        name = f"narr-{key.replace('/', '-')}-{sha[:8]}.mp3"
        try:
            secs = synthesize(lines, media / name, voice, speed)
            if publish:
                upload(media / name)
        except Exception as e:  # one page failing must not lose the others
            log.error("%s: %s", key, e)
            failed += 1
            continue
        manifest[key] = {"file": name, "seconds": secs, "voice": voice, "speed": speed, "sha": sha}
        log.info("%s: %s (%.0f s, %d chars)", key, name, secs, sum(map(len, lines)))
        (root / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 1 if failed else 0
