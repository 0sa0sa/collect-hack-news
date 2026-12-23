"""CLI: `digest collect`, `digest build`, `digest summarize`, `digest term`, `digest video script|render|embed`, `digest x login|crawl`."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

from digest import embed, media, narrate, script, slides, term, video
from digest.privacy import find_leaks
from digest.scoring import load_topics, rank
from digest.site import build_site
from digest.sources import fetch_all
from digest.store import today, day_path, list_days, load_day, merge, published, write_day

log = logging.getLogger("digest")


def collect(root: Path) -> int:
    day = today()
    path = day_path(root / "data", day)
    fresh = fetch_all()
    if not fresh:
        log.error("no items fetched from any source")
        return 1
    items = merge(load_day(path), fresh)
    write_day(path, day, rank(items, load_topics(root / "config/interests.toml")))
    log.info("wrote %s (%d items)", path.relative_to(root), len(items))
    return 0


def summarize(root: Path, day: str | None, top: int) -> int:
    from digest import summaries
    data = root / "data"
    day = day or next(iter(list_days(data)), None)
    if day is None or not day_path(data, day).exists():
        log.error("no data/daily file for %s", day)
        return 1
    picks = published(data, load_topics(root / "config/interests.toml")).get(day, [])[:top or None]
    failed = summaries.summarize(data, day, picks)
    log.info("%s: %d picks, %d failed", day, len(picks), failed)
    return 1 if picks and failed == len(picks) else 0


def build(root: Path, out: Path) -> int:
    leaks = find_leaks(root)
    if leaks:
        log.error("possible personal information, refusing to build:\n%s", "\n".join(leaks))
        return 1
    build_site(root, out, load_topics(root / "config/interests.toml"))
    log.info("built %s", out)
    return 0


def video_cmd(root: Path, step: str, slug: str, kind: str) -> int:
    kinds = ["explainer", "demo"] if kind == "all" else [kind]
    if step == "embed":
        log.info("updated %s", embed.embed(root, slug).relative_to(root))
        return 0
    for k in kinds:
        if step == "script":
            log.info("wrote %s", script.generate(root, slug, k).relative_to(root))
        else:
            video.render(root, slug, k)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="digest")
    p.add_argument("--root", type=Path, default=Path.cwd(), help="project root")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("collect", help="fetch sources and write data/daily/YYYY-MM-DD.json")
    b = sub.add_parser("build", help="render _site/")
    b.add_argument("--out", type=Path, default=None)
    sm = sub.add_parser("summarize", help="claude -p reads the day's top picks -> data/summaries/<id>.json")
    sm.add_argument("--date", default=None, help="YYYY-MM-DD (default: latest data/daily file)")
    sm.add_argument("--top", type=int, default=0, help="only the N top-ranked items (default: every item of the day)")
    h = sub.add_parser("handson", help="claude -p triages the day's items for hands-on posts -> data/handson/<day>.json")
    h.add_argument("--date", default=None, help="YYYY-MM-DD (default: latest data/daily file)")
    h.add_argument("--force", action="store_true", help="judge every item again")
    t = sub.add_parser("term", help="run experiments/<slug>/steps.toml in the sandbox and record a terminal replay")
    t.add_argument("slug")
    t.add_argument("--no-run", action="store_true", help="reuse sandbox/out/<slug>/run.json; only re-record and re-cut")
    v = sub.add_parser("video", help="narrated videos for a hands-on post")
    v.add_argument("step", choices=["script", "render", "embed"],
                   help="script: claude -p writes content/scripts/<slug>-<kind>.json; "
                        "render: content/media/<slug>-<kind>.mp4; embed: figures + front matter into the post")
    v.add_argument("slug")
    v.add_argument("--kind", choices=["explainer", "demo", "all"], default="all")
    sl = sub.add_parser("slides", help="one-page overview slide (SVG) for each post and pick summary, by claude -p")
    sl.add_argument("pages", nargs="*", help="only these keys, e.g. post/<slug> pick/<id>")
    sl.add_argument("--force", action="store_true", help="redraw even if the slide exists")
    n = sub.add_parser("narrate", help="read-aloud mp3 for each post and pick summary (Soniox TTS, key in SONIOX_API_KEY or .env)")
    n.add_argument("pages", nargs="*", help="only these keys, e.g. post/<slug> pick/<id>")
    n.add_argument("--voice", default=narrate.VOICE)
    n.add_argument("--speed", type=float, default=narrate.SPEED, help="speaking rate baked into the audio, 0.7-1.3 (listeners can still change playback speed)")
    n.add_argument("--force", action="store_true", help="re-read even if the words did not change")
    n.add_argument("--no-publish", action="store_true", help="keep the mp3 local; do not upload it to the media release")
    m = sub.add_parser("media", help="videos are GitHub release assets (tag media), not git files")
    m.add_argument("step", choices=["publish", "check"], help="publish: upload content/media/*.mp4; check: every mp4 a post uses is in the release")
    x = sub.add_parser("x", help="crawl X with a dedicated Chrome profile (private/x-profile/) into data/x/")
    x.add_argument("step", choices=["login", "crawl", "ingest"],
                   help="login: open the profile at x.com/login and wait; crawl: following, bookmarks, likes -> data/x/YYYY-MM-DD.json")
    x.add_argument("--headful", action="store_true", help="crawl in an off-screen window instead of headless")
    x.add_argument("snapshots", nargs="*", type=Path, help="ingest: snapshot files from ops/x-snapshot.js (default private/x-snap/*.json)")
    pe = sub.add_parser("people", help="daily report on the engineers in config/people.toml, from their X posts")
    pe.add_argument("step", choices=["js", "report"],
                    help="js: print ops/x-people.js filled in, for chrome-live evaluate_script; "
                         "report: private/x-people/*.json -> data/people/<day>.json")
    pe.add_argument("handles", nargs="*", help="js: only these handles (default: everyone, in config order)")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    root = args.root.resolve()
    if args.cmd == "collect":
        return collect(root)
    if args.cmd == "summarize":
        return summarize(root, args.date, args.top)
    if args.cmd == "handson":
        from digest import handson
        return 0 if handson.triage(root, args.date, force=args.force) else 1
    if args.cmd == "term":
        return term.term(root, args.slug, rerun=not args.no_run)
    if args.cmd == "slides":
        return slides.run(root, args.pages or None, args.force)
    if args.cmd == "narrate":
        return narrate.run(root, args.pages or None, args.voice, args.force, not args.no_publish, args.speed)
    if args.cmd == "media":
        return media.publish(root) if args.step == "publish" else media.check(root)
    if args.cmd == "x":
        from digest import x_crawl
        if args.step == "ingest":
            snaps = args.snapshots or sorted((root / "private/x-snap").glob("*.json"))
            if not snaps:
                logging.getLogger("digest").info("no X snapshots to ingest")
                return 0
            return x_crawl.ingest_snapshots(root, snaps)
        return x_crawl.login(root) if args.step == "login" else x_crawl.crawl(root, headful=args.headful)
    if args.cmd == "people":
        from digest import people
        if args.step == "report":
            return people.write_report(root)
        print(people.capture_js(root, args.handles or [x.handle for x in people.load_people(root)],
                                people.default_since(root)))
        return 0
    if args.cmd == "video":
        return video_cmd(root, args.step, args.slug, args.kind)
    return build(root, args.out or root / "_site")
