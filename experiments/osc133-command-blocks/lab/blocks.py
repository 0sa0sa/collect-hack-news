"""python3 lab/blocks.py raw|demo|score ...

raw   types 2 commands and prints the bytes the terminal receives, escapes made visible.
demo  types 6 commands and prints the blocks a parser finds.
score types the 200 shuffled commands, 10 sessions with seeds 1-10, and scores the parser.
"""
import argparse
import getpass
import json
import sys
import tempfile
from pathlib import Path

import parsers
import session
import workload

ROOT = Path(__file__).resolve().parent.parent
ME = getpass.getuser()
PARSERS = {
    "regex": lambda s: parsers.by_regex(s, parsers.GENERIC),
    "regex-tuned": lambda s: parsers.by_regex(s, parsers.tuned(ME, workload.HOST)),
    "marks": parsers.by_marks,
    "marks-strict": lambda s: parsers.by_marks(s, strict=True),
}


def score(blocks, starts, cmds) -> list[dict]:
    """A block belongs to the command during whose turn it starts. `boundary`: exactly one
    block started in that turn and its command text and output are both exact."""
    turns = [[] for _ in cmds]
    i = 0
    for b in sorted(blocks, key=lambda b: b.start):
        while i + 1 < len(starts) and b.start >= starts[i + 1]:
            i += 1
        turns[i].append(b)
    rows = []
    for c, got in zip(cmds, turns):
        first = got[0] if got else None
        rows.append({"kind": c.kind, "blocks": len(got),
                     "boundary": len(got) == 1 and first.command == c.text and first.output == c.output,
                     "output": bool(first) and first.output == c.output,
                     "status": bool(first) and first.status == c.status})
    return rows


def rates(rows) -> dict:
    return {m: 100 * sum(r[m] for r in rows) / len(rows) for m in ("boundary", "output", "status")}


def cmd_raw(a) -> None:
    pick = [workload.Cmd("plain", ("echo hi",), "hi\n", 0), workload.Cmd("empty", ("false",), "", 1)]
    stream, _ = session.record(ROOT / a.shell / "bashrc", Path("/tmp"), pick)
    text = stream.decode().replace("\x1b", "ESC").replace("\x07", "BEL").replace("\r", "CR").replace("\n", "LF\n")
    print(text.replace("ESC]133", "\n  ESC]133").replace("BEL", "BEL\n  ").replace("\n  \n", "\n"))


def cmd_demo(a) -> None:
    files, cmds = workload.build(ME)
    pick = [next(c for c in cmds if c.kind == k) for k in ("plain", "fail", "nonl", "empty", "look_same", "multi")]
    with tempfile.TemporaryDirectory() as d:
        workload.write_files(files, Path(d))
        stream, _ = session.record(ROOT / a.shell / "bashrc", Path(d), pick)
    blocks = PARSERS[a.parser](stream)
    print(f"{len(pick)} commands typed, {a.parser} found {len(blocks)} blocks")
    for n, b in enumerate(blocks, 1):
        print(f"[{n}] status={'?' if b.status is None else b.status}  command={b.command!r}\n      output={b.output!r}")


def cmd_score(a) -> None:
    files, base = workload.build(ME)
    runs, streams = [], Path(a.streams)
    streams.mkdir(parents=True, exist_ok=True)
    for seed in range(1, a.sessions + 1):
        cmds = workload.shuffled(base, seed)
        raw, idx = streams / f"{a.shell}-{seed}.bin", streams / f"{a.shell}-{seed}.json"
        if not raw.exists():
            with tempfile.TemporaryDirectory() as d:
                workload.write_files(files, Path(d))
                stream, starts = session.record(ROOT / a.shell / "bashrc", Path(d), cmds)
            raw.write_bytes(stream)
            idx.write_text(json.dumps(starts))
        stream, starts = raw.read_bytes(), json.loads(idx.read_text())
        if len(starts) != len(cmds) or starts != sorted(set(starts)):
            sys.exit("SANITY FAIL: command offsets are not strictly increasing")
        blocks = PARSERS[a.parser](stream)
        rows = score(blocks, starts, cmds)
        runs.append({"seed": seed, "blocks": len(blocks), "all": rates(rows),
                     "kinds": {k: rates([r for r in rows if r["kind"] == k]) for k in workload.KINDS}})
    out = {"shell": a.shell, "parser": a.parser, "commands": len(base), "sessions": len(runs), "runs": runs}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")

    def span(get):
        v = sorted(get(r) for r in runs)
        mid = (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2
        return f"{mid:5.1f}" + ("" if v[0] == v[-1] else f" ({v[0]:.1f}-{v[-1]:.1f})")

    print(f"shell={a.shell} parser={a.parser}: {len(base)} commands x {len(runs)} orders, median % (min-max if it moved)")
    print(f"  {'kind':<12}{'boundary':<20}{'output':<20}{'status':<20}")
    for k in workload.KINDS:
        print(f"  {k:<12}" + "".join(f"{span(lambda r: r['kinds'][k][m]):<20}" for m in ("boundary", "output", "status")))
    print(f"  {'ALL':<12}" + "".join(f"{span(lambda r: r['all'][m]):<20}" for m in ("boundary", "output", "status")))
    print(f"  blocks found per session: {span(lambda r: r['blocks']).strip()} (truth: {len(base)})")


p = argparse.ArgumentParser()
sub = p.add_subparsers(required=True)
for name, fn in (("raw", cmd_raw), ("demo", cmd_demo), ("score", cmd_score)):
    q = sub.add_parser(name)
    q.set_defaults(fn=fn)
    q.add_argument("--shell", choices=["before", "after"], required=True)
    if name != "raw":
        q.add_argument("--parser", choices=list(PARSERS), required=True)
    if name == "score":
        q.add_argument("--sessions", type=int, default=10)
        q.add_argument("--streams", default="/tmp/streams")
        q.add_argument("--out", required=True)
args = p.parse_args()
args.fn(args)
