"""Side-effect half of the X crawler: a dedicated Chrome profile, gentle scrolling,
t.co resolution and title fetching. Everything personal stays in this process's memory;
only x_links.to_items output reaches data/x/.

Profile: private/x-profile/ (gitignored). Never the operator's everyday Chrome.
"""
from __future__ import annotations

import json
import logging
import random
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from digest.models import Item
from digest.scoring import load_topics
from digest.store import url_key
from digest.x_links import (Post, aggregate, clean_url, denied, extract_posts, is_internal,
                            load_denylist, merge_day, needs_resolve, parse_title, to_items)

log = logging.getLogger(__name__)
PROFILE = Path("private/x-profile")
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
FETCH_TIMEOUT = 10
SCROLLS = (8, 12)
WAIT = (1.5, 4.0)
LOGIN_HINT = "run `uv run digest x login`"


class CrawlStopped(Exception):
    """Login wall, rate limit or an empty timeline: stop the run, exit non-zero."""


def _launch(pw, root: Path, headless: bool, offscreen: bool = False):
    args = ["--window-position=-2400,-2400"] if offscreen else []
    return pw.chromium.launch_persistent_context(
        str(root / PROFILE), channel="chrome", headless=headless, args=args,
        viewport={"width": 1280, "height": 1000}, locale="en-US")


def _logged_in(ctx) -> bool:
    return any(c["name"] == "auth_token" and c["value"] for c in ctx.cookies("https://x.com"))


def login(root: Path, wait_s: int = 600) -> int:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        ctx = _launch(pw, root, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if not _logged_in(ctx):
            page.goto("https://x.com/login")
            log.info("log in to X in the opened window (waiting up to %d min)", wait_s // 60)
            deadline = time.time() + wait_s
            while not _logged_in(ctx):
                if time.time() > deadline:
                    ctx.close()
                    log.error("timed out waiting for login")
                    return 1
                time.sleep(3)
        log.info("logged in; profile saved under %s", PROFILE)
        time.sleep(3)  # let X finish writing session storage
        ctx.close()
    return 0


def _pause():
    time.sleep(random.uniform(*WAIT))


def _check_wall(page) -> None:
    if re.search(r"/(i/flow/)?login|/logout", page.url):
        raise CrawlStopped(f"X shows a login wall; {LOGIN_HINT}")
    body = page.inner_text("body")[:4000].lower()
    if "rate limit" in body or "try again later" in body:
        raise CrawlStopped("X rate limit; try again later")


def _scroll_collect(page) -> list[Post]:
    """Scroll the open timeline, collecting posts as X virtualizes them out of the DOM.
    Posts are keyed by their status link in memory only, so a post seen twice counts once."""
    seen: dict[str, Post] = {}
    js = """() => [...document.querySelectorAll('article[data-testid="tweet"]')].map(a => {
        const t = a.querySelector('a[href*="/status/"] time');
        return [t ? t.parentElement.getAttribute('href') : '', a.outerHTML]; })"""
    try:
        page.wait_for_selector('article[data-testid="tweet"]', timeout=20000)
    except Exception:
        _check_wall(page)
        return []
    for _ in range(random.randint(*SCROLLS)):
        for key, html in page.evaluate(js):
            for post in extract_posts(html):
                seen[key or html] = post
        page.mouse.wheel(0, random.randint(700, 1400))
        _pause()
    _check_wall(page)
    return list(seen.values())


def _crawl_pages(ctx) -> list[Post]:
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://x.com/home")
    _pause()
    _check_wall(page)
    if not _logged_in(ctx):
        raise CrawlStopped(f"not logged in; {LOGIN_HINT}")
    profile = page.get_attribute('a[data-testid="AppTabBar_Profile_Link"]', "href", timeout=20000)
    posts: list[Post] = []
    # Following timeline first (we are on /home already)
    try:
        page.get_by_role("tab", name=re.compile("Following|フォロー中")).click(timeout=10000)
        _pause()
        posts += _scroll_collect(page)
    except CrawlStopped:
        raise
    except Exception as e:
        log.warning("following timeline skipped: %s", type(e).__name__)
    for url in ("https://x.com/i/bookmarks", f"https://x.com{profile}/likes" if profile else None):
        if not url:
            continue
        page.goto(url)
        _pause()
        _check_wall(page)
        posts += _scroll_collect(page)
    return posts


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def resolve_tco(url: str) -> str | None:
    # t.co answers a browser User-Agent with a 200 HTML page instead of the redirect
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "tech-digest-bot/0.1"})
    try:
        urllib.request.build_opener(_NoRedirect).open(req, timeout=FETCH_TIMEOUT)
    except urllib.error.HTTPError as e:
        return e.headers.get("Location")
    except Exception:
        return None
    return None


def fetch_title(url: str) -> tuple[str, str]:
    """(final url, title); empty title on any failure, so the item is skipped."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA, "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
            if "html" not in resp.headers.get("Content-Type", ""):
                return url, ""
            raw = resp.read(512 * 1024)
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.geturl(), parse_title(raw.decode(charset, errors="replace"))
    except Exception:
        return url, ""


def _resolve_posts(posts: list[Post], denylist: list[str]) -> list[Post]:
    tco = {u for p in posts for u in p.links if needs_resolve(u)}
    with ThreadPoolExecutor(4) as ex:
        resolved = dict(zip(tco, ex.map(resolve_tco, tco)))
    out = []
    for p in posts:
        links = []
        for u in p.links:
            u = resolved.get(u) if needs_resolve(u) else u
            if u and not is_internal(u) and not denied(u, denylist):
                links.append(clean_url(u))
        if links:
            out.append(Post(tuple(links), p.likes, p.reposts))
    return out


def x_path(root: Path, day: str) -> Path:
    return root / "data" / "x" / f"{day}.json"


def load_x(path: Path) -> list[Item]:
    return [Item.from_dict(d) for d in json.loads(path.read_text(encoding="utf-8"))] if path.exists() else []


def write_x(path: Path, items: list[Item]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([i.to_dict() for i in items], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def crawl(root: Path, headful: bool = False) -> int:
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as pw:
            ctx = _launch(pw, root, headless=not headful, offscreen=headful)
            try:
                posts = _crawl_pages(ctx)
            finally:
                ctx.close()
            if not posts and not headful:
                log.info("headless saw no posts; retrying once headful off-screen")
                ctx = _launch(pw, root, headless=False, offscreen=True)
                try:
                    posts = _crawl_pages(ctx)
                finally:
                    ctx.close()
    except CrawlStopped as e:
        log.error("%s", e)
        return 2
    if not posts:
        log.error("no posts seen (rate limited or X changed its layout); %s if it persists", LOGIN_HINT)
        return 3
    return ingest(root, posts)


def ingest_snapshots(root: Path, paths: list[Path]) -> int:
    """Posts captured from the operator's own Chrome (ops/x-snapshot.js) -> data/x, then the snapshots are deleted.

    A snapshot holds only reduced article HTML: external/t.co anchors and the like/repost buttons.
    """
    posts: list[Post] = []
    for path in paths:
        raw = path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
        except ValueError:
            data = raw
        html = data.get("html", "") if isinstance(data, dict) else str(data)
        posts += extract_posts(html)
    if not posts:
        log.error("no posts with links in %d snapshot(s)", len(paths))
        return 3
    status = ingest(root, posts)
    if status == 0:
        for path in paths:
            path.unlink()
    return status


def ingest(root: Path, posts: list[Post]) -> int:
    denylist = load_denylist(root / "config/x_denylist.txt")
    topics = load_topics(root / "config/interests.toml")
    posts = _resolve_posts(posts, denylist)
    rows = aggregate(posts)
    log.info("posts with links: %d, distinct links: %d", len(posts), len(rows))
    with ThreadPoolExecutor(6) as ex:
        fetched = dict(zip(rows, ex.map(lambda k: fetch_title(rows[k][0]), rows)))
    final: dict[str, tuple[str, int, int]] = {}
    titles: dict[str, str] = {}
    for key, (url, likes, n) in rows.items():
        final_url, title = fetched[key]
        final_url = clean_url(final_url)
        k = url_key(final_url)
        _, l0, n0 = final.get(k, (final_url, 0, 0))
        final[k] = (final_url, l0 + likes, n0 + n)
        titles[k] = titles.get(k) or title
    items = to_items(final, titles, topics, denylist)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = x_path(root, day)
    merged = merge_day(load_x(path), items)
    write_x(path, merged)
    log.info("titled: %d, kept on topic: %d, wrote %s (%d items)",
             sum(1 for t in titles.values() if t), len(items), path.relative_to(root), len(merged))
    return 0
