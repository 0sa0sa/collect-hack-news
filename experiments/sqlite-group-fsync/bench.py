"""Interleaved timing of the commit strategies on the 500-way fan-out.

    python3 bench.py OUT.json --modes commit,batch --delay-us 2400 [--rounds 10] [--warmup 1]

Every run is a fresh process on a fresh database under /tmp (the container's overlayfs), with the
fsync shim preloaded: it counts fsync/fdatasync and, with --delay-us, sleeps after each one.
Each round runs every mode once for each join variant, in a rotated order; the warm-up round is
discarded. Reports median and min-max of whole-run wall time, and the fsync counts.
"""
import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GF = HERE / "bench/target/release/gf"
SHIM = "/tmp/slowfsync.so"
JOINS = ["sequential", "none"]


def one(mode: str, join: str, delay_us: int, work: Path) -> dict:
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    stats = work / "fsync-stats.json"
    env = dict(os.environ, LD_PRELOAD=SHIM, FSYNC_DELAY_US=str(delay_us), FSYNC_STATS=str(stats))
    p = subprocess.run([str(GF), "run", "--mode", mode, "--join", join, "--db", str(work / "db.sqlite")],
                       env=env, capture_output=True, text=True)
    if p.returncode:
        sys.exit(f"BENCH-FAIL {mode}/{join}: exit {p.returncode}\n{p.stderr}")
    r = json.loads(p.stdout)
    r["fsync"] = json.loads(stats.read_text())
    r["fsync_total"] = r["fsync"]["fsync"] + r["fsync"]["fdatasync"]
    return r


def summary(xs: list[float]) -> dict:
    return {"median": statistics.median(xs), "min": min(xs), "max": max(xs), "n": len(xs)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--modes", required=True)
    ap.add_argument("--delay-us", type=int, required=True)
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=1)
    a = ap.parse_args()
    modes = a.modes.split(",")
    conds = [(m, j) for j in JOINS for m in modes]
    runs = []
    t0 = time.monotonic()
    for rnd in range(a.warmup + a.rounds):
        k = rnd % len(conds)
        for mode, join in conds[k:] + conds[:k]:
            r = one(mode, join, a.delay_us, Path("/tmp/gf-bench"))
            r["round"] = rnd - a.warmup  # negative = warm-up
            runs.append(r)
    shutil.rmtree("/tmp/gf-bench", ignore_errors=True)

    out = {"delay_us": a.delay_us, "rounds": a.rounds, "warmup": a.warmup, "children": 500,
           "elapsed_s": round(time.monotonic() - t0, 1), "conditions": {}, "runs": runs}
    print(f"fsync delay {a.delay_us} us, {a.rounds} rounds (+{a.warmup} warm-up), 500 children, 100 workers")
    print(f"{'join':<11}{'mode':<8}{'wall ms (median, min-max)':>30}{'fan-out/s':>11}{'fsyncs':>8}{'WAL':>6}{'commits':>9}")
    for mode, join in conds:
        rs = [r for r in runs if r["mode"] == mode and r["join"] == join and r["round"] >= 0]
        c = {
            "wall_ms": summary([r["wall_s"] * 1e3 for r in rs]),
            "per_s": summary([r["per_s"] for r in rs]),
            "fsync_total": summary([r["fsync_total"] for r in rs]),
            "fsync_wal": summary([r["fsync"]["wal"] for r in rs]),
            "physical_commits": summary([r["physical_commits"] for r in rs]),
            "logical_txns": summary([r["logical_txns"] for r in rs]),
            "group_syncs": summary([r["group_syncs"] for r in rs]),
            "synchronous": sorted({r["synchronous"] for r in rs}),
        }
        out["conditions"][f"{join}/{mode}"] = c
        w = c["wall_ms"]
        print(f"{join:<11}{mode:<8}{w['median']:>12.1f} ({w['min']:8.1f} - {w['max']:8.1f}){c['per_s']['median']:>11.0f}"
              f"{c['fsync_total']['median']:>8.0f}{c['fsync_wal']['median']:>6.0f}{c['physical_commits']['median']:>9.0f}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {Path(a.out).name} in {out['elapsed_s']} s")


main()
