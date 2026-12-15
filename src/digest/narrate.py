"""Read-aloud audio for every post and pick summary, spoken by Soniox TTS, with a
timed transcript so the page can highlight the sentence being read.

data/narration.json maps a page to its audio (committed; the mp3 is an asset of
the `media` release, like the videos):

    {"post/<slug>" | "pick/<summary id>":
        {"file": "narr-<kind>-<id>-<sha8>.mp3", "seconds": float, "voice": str, "speed": float, "sha": str,
         "cues": [[start s, end of speech s, sentence as the page shows it, [centiseconds from start, per character]], ...]}}

Each sentence is synthesized on its own and the audio is joined with fixed pauses,
so every cue time is exact (counted in samples), not estimated. `sha` hashes the
segments, voice and format, so a page is re-read only when one of them changes.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import SequenceMatcher
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from digest.origins import KIND_LABEL
from digest.sources import USER_AGENT

log = logging.getLogger(__name__)
MANIFEST = "data/narration.json"
MEDIA = "content/media"
TTS_URL = "wss://tts-rt.soniox.com/tts-websocket"
MODEL = "tts-rt-v2"
# Chosen 2026-12-14 by reading one post paragraph with six Japanese voices and transcribing it back
# (stt-async-v6): Kenji and Haruto had no content errors; Yuki and Sakura read ピース as "path".
VOICE = "Kenji"
SPEED = 0.9  # Soniox accepts 0.7-1.3; Kenji at 1.0 is ~430 characters a minute, brisk for listening
CREDIT = "Soniox TTS"
RATE = 24_000  # Hz, 16-bit mono PCM from the API
# A sentence synthesized alone has ~0.1 s of lead-in and no tail; read as one chunk, Kenji pauses
# 0.4-0.8 s between sentences (measured 2026-12-14). These pauses restore that rhythm.
PAUSE_SENTENCE = 0.45
PAUSE_BLOCK = 0.8
MAX_SENTENCE = 300  # characters; one request may return at most 2 minutes of audio
WORKERS = 3  # the REST API allows 3 concurrent requests
FORMAT = 3  # bump when the audio layout changes, so every page is re-read

SKIP = {"pre", "figure", "table", "video", "audio", "svg", "script", "style", "button", "nav"}
BLOCK = {"h1", "h2", "h3", "h4", "p", "li", "blockquote", "dt", "dd", "figcaption"}
SPOKEN = [(re.compile(r"https?://\S+"), ""), (re.compile(r"\s*→\s*"), " から "), (re.compile(r"(\d)\s*[×x]\s*(\d)"), r"\1かける\2"), (re.compile(r"(\d)\s*×"), r"\1倍"),
          (re.compile(r"[*_`#>|]"), ""), (re.compile(r"[ \t\u3000]+"), " ")]
SENTENCE = re.compile(r"[^。！？!?]+[。！？!?」』）)]*")


@dataclass(frozen=True)
class Segment:
    spoken: str       # what the voice reads
    raw: str | None   # the same sentence as the page shows it (whitespace collapsed); None when only spoken
    pause: float      # silence after it, in seconds


@dataclass(frozen=True)
class Speech:
    pcm: bytes          # 16-bit mono at RATE
    said: str           # the text as the engine read it (whitespace normalized, unpronounceable dropped)
    starts: list[float] # when each character of `said` begins, seconds from the start of `pcm`


class _Refused(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(f"{code} {message}")
        self.code = code


class _Blocks(HTMLParser):
    """The text of each prose block of rendered HTML; code, figures and tables are skipped."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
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
        text = " ".join("".join(self.cur).split())
        self.cur = []
        if text:
            self.blocks.append(text)


def speakable(text: str) -> str:
    for pat, rep in SPOKEN:
        text = pat.sub(rep, text)
    text = text.strip()
    if text and text[-1] not in "。！？!?":  # every block ends a sentence, so headings get a pause too
        text += "。"
    return text


def html_blocks(html: str) -> list[str]:
    p = _Blocks()
    p.feed(html)
    p.close()
    p.flush()
    return p.blocks


def sentences(block: str) -> list[str]:
    out = []
    for s in SENTENCE.findall(block) or [block]:
        while len(s) > MAX_SENTENCE:  # a run-on sentence: cut at a comma near the limit, else hard
            cut = max(s.rfind("、", 0, MAX_SENTENCE), s.rfind(",", 0, MAX_SENTENCE))
            cut = cut + 1 if cut > MAX_SENTENCE // 2 else MAX_SENTENCE
            out.append(s[:cut])
            s = s[cut:]
        out.append(s)
    return [s.strip() for s in out if s.strip()]


def html_segments(html: str) -> list[Segment]:
    segs: list[Segment] = []
    for block in html_blocks(html):
        said = [Segment(sp, s, PAUSE_SENTENCE) for s in sentences(block) if (sp := speakable(s)) and sp != "。"]
        if said:
            segs += said[:-1] + [Segment(said[-1].spoken, said[-1].raw, PAUSE_BLOCK)]
    return segs


def said_only(text: str) -> Segment:
    return Segment(speakable(text), None, PAUSE_BLOCK)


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


def tts(text: str, voice: str = VOICE, key: str | None = None, speed: float = SPEED) -> Speech:
    """One sentence over the WebSocket API, which also says when each character is spoken."""
    config = {"stream_id": "s", "model": MODEL, "language": "ja", "voice": voice, "audio_format": "pcm_s16le",
              "sample_rate": RATE, "speed": speed, "return_timestamps": True}
    for attempt in range(4):
        try:
            # Cloudflare in front of Soniox refuses Python's default agent (error 1010)
            with connect(TTS_URL, additional_headers={"Authorization": f"Bearer {key or api_key()}"},
                         user_agent_header=USER_AGENT, open_timeout=30) as ws:
                ws.send(json.dumps(config))
                ws.send(json.dumps({"stream_id": "s", "text": text, "text_end": True}))
                pcm, chars, starts = bytearray(), [], []
                while not (m := json.loads(ws.recv(timeout=120))).get("terminated"):
                    if "error_code" in m:
                        raise _Refused(m["error_code"], m.get("error_message", ""))
                    if m.get("audio"):
                        pcm += base64.b64decode(m["audio"])
                    if ts := m.get("timestamps"):
                        chars += ts["characters"]
                        starts += ts["character_start_times_seconds"]
            return Speech(bytes(pcm[: len(pcm) // 2 * 2]), "".join(chars), starts)
        except (_Refused, OSError, WebSocketException) as e:
            if attempt == 3 or (isinstance(e, _Refused) and e.code not in (408, 413, 429, 500, 502, 503)):  # 413: the engine ran past 2 min on a short sentence; a retry reads it right
                raise RuntimeError(f"Soniox TTS: {e}") from None
            time.sleep(2 ** attempt * 3)
    raise AssertionError("unreachable")


def char_times(raw: str, spoken: str, starts: list[float], end: float) -> list[float]:
    """When each character of `raw` (the page text) is reached, from the times of `spoken` (what was read).
    Read-differently runs (1280×800 → 1280かける800) span their spoken run; unread ones (a URL) take the next time."""
    at = starts + [end]
    out = [0.0] * len(raw)
    for op, i1, i2, j1, j2 in SequenceMatcher(None, raw, spoken, autojunk=False).get_opcodes():
        for n, i in enumerate(range(i1, i2)):
            out[i] = at[j1 + n] if op == "equal" else at[j1] + (at[j2] - at[j1]) * n / (i2 - i1)
    return out


def seconds(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return round(float(r.stdout.strip()), 2)


def synthesize(segs: list[Segment], out: Path, voice: str = VOICE, speed: float = SPEED) -> tuple[float, list]:
    """Read each segment, join with its pause, encode once; return (seconds, cues)."""
    key = api_key()
    with ThreadPoolExecutor(WORKERS) as ex:
        def say(seg: Segment) -> Speech:
            try:
                return tts(seg.spoken, voice, key, speed)
            except Exception as e:  # name the sentence, or a failure in a 150-sentence page cannot be found
                raise RuntimeError(f"{e} (sentence: {seg.spoken[:80]!r})") from e
        audio: list[Speech] = list(ex.map(say, segs))
    pcm, cues, samples = bytearray(), [], 0
    for seg, sp in zip(segs, audio):
        length = len(sp.pcm) // 2 / RATE
        if seg.raw:
            t = char_times(seg.raw, sp.said, sp.starts, length)
            cues.append([round(samples / RATE, 2), round(samples / RATE + length, 2), seg.raw, [round(x * 100) for x in t]])
        gap = int(seg.pause * RATE) * 2
        pcm += sp.pcm + bytes(gap)
        samples += (len(sp.pcm) + gap) // 2
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "all.pcm"
        raw.write_bytes(pcm)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", str(raw),
                        "-c:a", "libmp3lame", "-b:a", "64k", str(out)], check=True)
    return round(samples / RATE, 2), cues


def load_manifest(root: Path) -> dict[str, dict]:
    p = root / MANIFEST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def pages(root: Path) -> dict[str, list[Segment]]:
    """Every page that gets a reading, as segments in reading order. The HTML is rendered the way the
    site renders it, so each segment's `raw` is text the page really shows."""
    from digest.site import load_post, safe_md, safe_md_inline  # site imports this module for the manifest
    from digest.summaries import load_summaries

    out: dict[str, list[Segment]] = {}
    for path in sorted((root / "content/posts").glob("*.md")):
        p = load_post(path)
        out[f"post/{p.slug}"] = html_segments(f"<h1>{escape(p.title)}</h1>"
                                              + (f"<p>{escape(p.summary)}</p>" if p.summary else "") + p.html)
    for sm in load_summaries(root / "data").values():
        host = re.sub(r"^www\.", "", sm.url.split("/")[2]) if "//" in sm.url else ""
        intro = (f"{host} の記事と、その元になった{KIND_LABEL.get(sm.origin['kind'], '情報源')}を、このブログが読んで要約しました"
                 if sm.origin else f"{host} の記事を、このブログが読んで要約しました")
        out[f"pick/{sm.id}"] = (
            html_segments(f"<h1>{escape(sm.title)}</h1>") + [said_only(intro)] + html_segments(safe_md(sm.summary))
            + [said_only("要点です")] + html_segments("".join(f"<li>{safe_md_inline(x)}</li>" for x in sm.points))
            + html_segments(f"<p>{safe_md_inline(sm.why_you)}</p>")
            + (html_segments(safe_md(sm.discussion)) if sm.discussion else []))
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
    for key, segs in pages(root).items():
        if only and key not in only:
            continue
        sha = hashlib.sha1(json.dumps([FORMAT, voice, MODEL, speed, [list(vars(x).values()) for x in segs]],
                                      ensure_ascii=False).encode()).hexdigest()
        if not force and manifest.get(key, {}).get("sha") == sha:
            continue
        name = f"narr-{key.replace('/', '-')}-{sha[:8]}.mp3"
        try:
            secs, cues = synthesize(segs, media / name, voice, speed)
            if publish:
                upload(media / name)
        except Exception as e:  # one page failing must not lose the others
            log.error("%s: %s", key, e)
            failed += 1
            continue
        manifest[key] = {"file": name, "seconds": secs, "voice": voice, "speed": speed, "sha": sha, "cues": cues}
        log.info("%s: %s (%.0f s, %d sentences)", key, name, secs, len(segs))
        (root / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 1 if failed else 0
