"""Videos and read-aloud audio live as assets of one GitHub release (tag `media`), not in git.

`publish` uploads every local content/media/*.mp4 (replacing same-named assets)
and each narration mp3 the release lacks (their names carry a content hash).
`check` fails when a post references an mp4, or data/narration.json an mp3,
that the release does not have, so CI never deploys a page with a broken player.
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path

from digest.narrate import load_manifest

log = logging.getLogger(__name__)
TAG = "media"
REF = re.compile(r"""(?:video\s*=\s*"|media/)([\w.-]+\.mp4)""")


def referenced(root: Path) -> set[str]:
    videos = {m.group(1) for p in (root / "content/posts").glob("*.md") for m in REF.finditer(p.read_text(encoding="utf-8"))}
    return videos | {n["file"] for n in load_manifest(root).values()}


def gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True)


def release_assets() -> set[str] | None:
    r = gh("release", "view", TAG, "--json", "assets")
    if r.returncode:
        return None
    return {a["name"] for a in json.loads(r.stdout)["assets"]}


def publish(root: Path) -> int:
    have = release_assets()
    if have is None:
        r = gh("release", "create", TAG, "--title", "Post videos", "--notes", "Videos embedded in blog posts. Replaced in place by `digest media publish`.", "--latest=false")
        if r.returncode:
            log.error("could not create release %s: %s", TAG, r.stderr.strip())
            return 1
        have = set()
    audio = {n["file"] for n in load_manifest(root).values()} - have
    files = sorted((root / "content/media").glob("*.mp4")) + sorted(
        f for f in (root / "content/media").glob("*.mp3") if f.name in audio)
    if files:
        r = gh("release", "upload", TAG, "--clobber", *map(str, files))
        if r.returncode:
            log.error("upload failed: %s", r.stderr.strip())
            return 1
        log.info("uploaded %d files to release %s", len(files), TAG)
    return check(root)


IMAGE_REF = re.compile(r"media/([\w.-]+\.(?:svg|jpg|jpeg|png|webp|gif))\b")


def untracked_images(root: Path) -> list[str]:
    """Images posts reference that git does not hold. They exist in the working folder, so a local build shows
    them, but the CI checkout does not have them and the live page shows a broken image."""
    wanted = {m.group(1) for p in (root / "content/posts").glob("*.md") for m in IMAGE_REF.finditer(p.read_text(encoding="utf-8"))}
    tracked = subprocess.run(["git", "ls-files", "content/media"], cwd=root, capture_output=True, text=True, check=True).stdout
    return sorted(wanted - {Path(f).name for f in tracked.split()})


def check(root: Path) -> int:
    if missing := untracked_images(root):
        log.error("images referenced by posts but not committed under content/media: %s", ", ".join(missing))
        return 1
    have = release_assets()
    if have is None:
        log.error("release %s not found; run `digest media publish`", TAG)
        return 1
    missing = sorted(referenced(root) - have)
    if missing:
        log.error("media referenced by posts or narration but missing from release %s: %s", TAG, ", ".join(missing))
        return 1
    log.info("all %d referenced media files are in release %s", len(referenced(root)), TAG)
    return 0
