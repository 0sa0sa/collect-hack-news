"""Whole-process repeats of the bench, glibc and CORE-MATH alternating.

    python3 repeat.py <rounds> <out.json>

Each round runs `bin/lab-glibc bench` then `bin/lab-core-math bench` (21 runs of
10M calls each, warm-up first) as separate processes, so the spread between
rounds shows run-to-run variance of whole runs, not only within one process.
"""
import json
import statistics
import subprocess
import sys
from pathlib import Path

rounds, out = int(sys.argv[1]), Path(sys.argv[2])
tmp = Path("/tmp/repeat")
tmp.mkdir(exist_ok=True)
rows = {"glibc": [], "core-math": []}
for r in range(rounds):
    for impl in ("glibc", "core-math") if r % 2 == 0 else ("core-math", "glibc"):
        p = tmp / f"{impl}-{r}.json"
        subprocess.run([f"bin/lab-{impl}", "bench", str(p), "21", "10000000"], check=True, capture_output=True)
        d = json.loads(p.read_text())
        rows[impl].append({"round": r, "cbrt": d["cbrt"]["median"], "identity": d["identity"]["median"]})
summary = {}
for impl, rs in rows.items():
    med = [x["cbrt"] for x in rs]
    summary[impl] = {"round_medians": med, "median": statistics.median(med), "min": min(med), "max": max(med)}
    print(f"{impl:10s} median of {rounds} whole runs {summary[impl]['median']:.3f} ns/call "
          f"(min {min(med):.3f}, max {max(med):.3f})")
ratio = [g["cbrt"] / c["cbrt"] for g, c in zip(rows["glibc"], rows["core-math"])]
summary["ratio_glibc_over_core_math"] = {"per_round": ratio, "median": statistics.median(ratio),
                                         "min": min(ratio), "max": max(ratio)}
print(f"glibc / core-math per round: median {statistics.median(ratio):.2f}x (min {min(ratio):.2f}, max {max(ratio):.2f})")
out.write_text(json.dumps({"rounds": rounds, "calls_per_run": 10_000_000, "runs_per_round": 21,
                           "rows": rows, "summary": summary}, indent=1) + "\n")
