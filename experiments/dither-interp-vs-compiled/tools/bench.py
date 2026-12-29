"""Run each program under each implementation: 1 warm-up + RUNS timed runs, interleaved.
Every run's last output line must equal progs/expected.txt, or this exits 1 (wrong workload / wrong output).

usage: python3 bench.py <out.json> <runs> NAME=COMMAND_TEMPLATE ...   ({p} = program name)
Wall time is measured around the whole process (start-up included); `empty` is the start-up control.
"""
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

EXP = Path(__file__).resolve().parent.parent
EXPECTED = {line.split()[0]: line for line in (EXP / "progs/expected.txt").read_text().splitlines() if line}
PROGS = list(EXPECTED)  # empty, mandel, particles, life


def once(cmd: str) -> tuple[float, str]:
    t = time.perf_counter()
    r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True)
    dt = time.perf_counter() - t
    lines = (r.stdout or "").strip().splitlines()
    return dt, (lines[-1] if lines else f"<no output, exit {r.returncode}: {r.stderr.strip()[-200:]}>")


def main() -> None:
    out, runs = Path(sys.argv[1]), int(sys.argv[2])
    impls = dict(a.split("=", 1) for a in sys.argv[3:])
    res = {"runs": runs, "warmup": 1, "impls": {n: {"cmd": c, "programs": {}} for n, c in impls.items()}}
    bad = 0
    for p in PROGS:
        times = {n: [] for n in impls}
        for rep in range(runs + 1):
            for n, c in impls.items():
                dt, line = once(c.format(p=p))
                if line != EXPECTED[p]:
                    print(f"MISMATCH {n} {p}: got {line!r}, want {EXPECTED[p]!r}")
                    bad += 1
                if rep:  # rep 0 is the warm-up
                    times[n].append(dt)
        for n, ts in times.items():
            med = statistics.median(ts)
            res["impls"][n]["programs"][p] = {"runs_s": [round(t, 5) for t in ts], "median_s": round(med, 5),
                                              "min_s": round(min(ts), 5), "max_s": round(max(ts), 5), "output": EXPECTED[p]}
            print(f"{n:10s} {p:9s} median {med*1000:9.1f} ms  (min {min(ts)*1000:8.1f}, max {max(ts)*1000:8.1f}, n={len(ts)})")
    res["mismatches"] = bad
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1) + "\n")
    if bad:
        print(f"FAIL: {bad} runs printed something other than progs/expected.txt")
        sys.exit(1)
    print(f"ALL OUTPUTS MATCH progs/expected.txt ({len(impls)} impl x {len(PROGS)} programs x {runs + 1} runs)")


main()
