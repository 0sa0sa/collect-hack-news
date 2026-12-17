"""What the marks cost: type `true` 1,000 times, then exit, and time the whole session.

python3 lab/bench.py --reps 30 --out after/results/bench.json
Conditions: plain (before/bashrc), marks (after/bashrc), plain-again (control, same file as
plain). Their order rotates every round; one warm-up round is thrown away.
"""
import argparse
import json
import os
import select
import statistics as st
import sys
import time
from pathlib import Path

from session import READY, Session

ROOT = Path(__file__).resolve().parent.parent
CONDITIONS = {"plain": "before", "marks": "after", "plain-again": "before"}


def once(shell: str, n: int) -> tuple[float, int]:
    """Returns (milliseconds per command, bytes per command)."""
    s = Session(ROOT / shell / "bashrc", Path("/tmp"))
    skip = len(s.stream)
    todo = b"true\r" * n + b"exit\r"
    t0 = time.perf_counter()
    while True:
        # at most 100 commands ahead of the prompt, so the tty's 4 KB input queue never fills
        done = s.stream.count(READY, skip)
        allow = min(len(todo), (done + 100) * 5)
        sent = getattr(s, "sent", 0)
        if sent < allow:
            s.sent = sent + os.write(s.master, todo[sent:allow])
        select.select([s.master], [], [], 1)
        if not s.read(0):
            break
    ms = (time.perf_counter() - t0) * 1000
    s.proc.wait(timeout=10)
    os.close(s.master)
    prompts, dones = s.stream.count(READY, skip), s.stream.count(b"\x1b]133;D;0", skip)
    if prompts != n or dones != (n if shell == "after" else 0):
        sys.exit(f"SANITY FAIL: {shell}: {prompts} prompts, {dones} D marks, wanted {n}")
    return ms / n, (len(s.stream) - skip) // n


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--reps", type=int, default=30)
    p.add_argument("-n", type=int, default=1000)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    names = list(CONDITIONS)
    ms, size = {k: [] for k in names}, {}
    for rep in range(-1, a.reps):
        k = rep % 3
        for name in names[k:] + names[:k]:
            t, size[name] = once(CONDITIONS[name], a.n)
            if rep >= 0:
                ms[name].append(round(t, 5))
    out = {"n": a.n, "reps": a.reps, "conditions": {}}
    print(f"`true` x {a.n}, {a.reps} sessions each: ms per command")
    for name in names:
        q1, med, q3 = st.quantiles(ms[name], n=4, method="inclusive")
        out["conditions"][name] = {"median": med, "q1": q1, "q3": q3, "min": min(ms[name]), "max": max(ms[name]),
                                   "bytes_per_command": size[name], "samples_ms": ms[name]}
        print(f"  {name:<12} median {med:.4f}  IQR {q1:.4f}-{q3:.4f}  min-max {min(ms[name]):.4f}-{max(ms[name]):.4f}"
              f"  {size[name]} bytes/command")
    base = out["conditions"]["plain"]["median"]
    for name in names[1:]:
        d = out["conditions"][name]["median"] - base
        out["conditions"][name]["added_ms"] = round(d, 5)
        print(f"  {name} - plain: {d * 1000:+.1f} microseconds per command")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")


main()
