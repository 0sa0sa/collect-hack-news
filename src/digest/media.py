"""Videos live as assets of one GitHub release (tag `media`), not in git.

`publish` uploads every local content/media/*.mp4 (replacing same-named assets).
`check` fails when a post references an mp4 the release does not have, so CI
never deploys a page with a broken player.
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)
TAG = "media"
REF = re.compile(r"""(?:video\s*=\s*"|media/)([\w.-]+\.mp4)""")


def referenced(root: Path) -> set[str]:
    return {m.group(1) for p in (root / "content/posts").glob("*.md") for m in REF.finditer(p.read_text(encoding="utf-8"))}


def gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def release_assets() -> set[str] | None:
    r = gh("release", "view", TAG, "--json", "assets")
    if r.returncode:
        return None
    return {a["name"] for a in json.loads(r.stdout)["assets"]}


def publish(root: Path) -> int:
    files = sorted((root / "content/media").glob("*.mp4"))
    if release_assets() is None:
        r = gh("release", "create", TAG, "--title", "Post videos", "--notes", "Videos embedded in blog posts. Replaced in place by `digest media publish`.", "--latest=false")
        if r.returncode:
            log.error("could not create release %s: %s", TAG, r.stderr.strip())
            return 1
    if files:
        r = gh("release", "upload", TAG, "--clobber", *map(str, files))
        if r.returncode:
            log.error("upload failed: %s", r.stderr.strip())
            return 1
        log.info("uploaded %d videos to release %s", len(files), TAG)
    return check(root)


def check(root: Path) -> int:
    have = release_assets()
    if have is None:
        log.error("release %s not found; run `digest media publish`", TAG)
        return 1
    missing = sorted(referenced(root) - have)
    if missing:
        log.error("videos referenced by posts but missing from release %s: %s", TAG, ", ".join(missing))
        return 1
    log.info("all %d referenced videos are in release %s", len(referenced(root)), TAG)
    return 0
