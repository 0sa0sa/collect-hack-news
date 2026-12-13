"""Pack both copies of the model folder 10 times with each tool; count distinct
infohashes and time each run. Writes results/check.json.

    python3 check.py <tool> [<tool> ...]

Timing: one untimed warm-up per tool, then wall time of each process run
(page cache warm, 2 CPUs in the sandbox). It is the time to hash 66 MiB on this
machine, not a language benchmark.
"""
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

RUNS = 10
COPIES = ["a", "b"]
DATA = Path("../data")
G, R, D, X = "\x1b[32m", "\x1b[31m", "\x1b[2m", "\x1b[0m"


def pack(tool: str, copy: str) -> tuple[str, str, float]:
    t = time.perf_counter()
    out = subprocess.run([tool, str(DATA / copy / "tiny-model")], capture_output=True, text=True, check=True).stdout
    dt = time.perf_counter() - t
    fields = dict(line.split() for line in out.splitlines()[1:])
    return fields["btih"], fields["btmh"], dt


results = {"runs": RUNS, "copies": COPIES, "tools": []}
for tool in sys.argv[1:]:
    pack(tool, "a")  # warm-up
    runs = [dict(zip(("btih", "btmh", "seconds"), pack(tool, c)), copy=c) for c in COPIES for _ in range(RUNS)]
    secs = [r["seconds"] for r in runs]
    results["tools"].append({"tool": Path(tool).name, "runs": runs, "distinct_btih": sorted({r["btih"] for r in runs}),
                             "median_s": statistics.median(secs), "min_s": min(secs), "max_s": max(secs)})

all_btih = sorted({r["btih"] for t in results["tools"] for r in t["runs"]})
results["distinct_btih_all_tools"] = len(all_btih)
Path("results").mkdir(exist_ok=True)
Path("results/check.json").write_text(json.dumps(results, indent=2) + "\n")

print(f"{'tool':<9} {'runs':>4}  {'distinct btih':>13}  btih{' ' * 38}median  (min-max) s")
for t in results["tools"]:
    print(f"{t['tool']:<9} {len(t['runs']):>4}  {len(t['distinct_btih']):>13}  {t['distinct_btih'][0]}  "
          f"{t['median_s']:.3f}  {D}({t['min_s']:.3f}-{t['max_s']:.3f}){X}")
n = len(all_btih)
color = G if n == 1 else R
print(f"{color}distinct infohashes across all tools: {n}{X}" + ("  -> one swarm" if n == 1 else "  -> the swarm splits"))
