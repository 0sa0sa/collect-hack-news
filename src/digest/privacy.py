"""Block publishing text that looks like personal information.

Runs before every build over the files that end up on the site.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

PATTERNS = {
    # TLD is letters, so pkg@1.2.3 passes. name@openssh.com is an SSH algorithm name (RFC 4251 section 6), not a mailbox.
    "email": re.compile(r"[\w.+-]+@(?!openssh\.com\b)[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b"),
    "x handle": re.compile(r"(?<![\w/])@[A-Za-z0-9_]{2,15}\b(?!/)"),  # @scope/pkg is an npm package, not a handle
    "home path": re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+"),
    "phone": re.compile(r"\b0\d{1,4}-\d{1,4}-\d{3,4}\b"),
    "token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,})"),
}
ALLOWED = {"noreply@anthropic.com"}
SCANNED = ("content/posts", "content/scripts", "config", "sandbox/out", "data/x", "data/summaries", "data/slides", "data/people")
TEXT = {".md", ".toml", ".txt", ".html", ".json", ".log", ".svg"}


def scan_text(text: str) -> list[tuple[int, str, str]]:
    """(line number, kind, match) for every string that looks like personal information."""
    return [(n, kind, m.group())
            for n, line in enumerate(text.splitlines(), 1)
            for kind, rx in PATTERNS.items()
            for m in rx.finditer(line) if m.group() not in ALLOWED]


def tracked_handles(root: Path) -> set[str]:
    """The engineers in config/people.toml; the operator agreed to publish their handles."""
    path = root / "config/people.toml"
    if not path.exists():
        return set()
    return {"@" + p["handle"] for p in tomllib.loads(path.read_text(encoding="utf-8")).get("person", [])}


def find_leaks(root: Path) -> list[str]:
    allowed = tracked_handles(root)
    leaks = []
    for base in SCANNED:
        for path in sorted((root / base).rglob("*")):
            if path.suffix not in TEXT or not path.is_file():
                continue
            for n, kind, hit in scan_text(path.read_text(encoding="utf-8", errors="replace")):
                if hit in allowed:
                    continue
                leaks.append(f"{path.relative_to(root)}:{n}: {kind}: {hit}")
    return leaks
