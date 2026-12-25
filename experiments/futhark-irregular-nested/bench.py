"""Sequential C vs multicore, same Futhark 1.0.1, same programs and inputs.

Runs `futhark bench` (10 measured runs per dataset after its warm-up run,
no convergence phase) for: c, multicore with 2 threads (the container's CPU
quota), and multicore with the runtime's default thread count. Writes each
raw JSON and a summary with median/min/max per program.
Usage: python3 bench.py <futhark> <progs_dir> <out_dir>
"""
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

futhark, progs, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
CONFIGS = [("c", "c", []), ("mc2", "multicore", ["--pass-option=--num-threads=2"]), ("mcdefault", "multicore", [])]
quota = Path("/sys/fs/cgroup/cpu.max").read_text().split()
cpus = int(quota[0]) / int(quota[1]) if quota[0] != "max" else None
summary = {"futhark": subprocess.run([futhark, "--version"], capture_output=True, text=True).stdout.splitlines()[0],
           "nproc": os.cpu_count(), "cpu_quota": cpus, "runs": 10, "configs": {}}
for name, backend, extra in CONFIGS:
    raw = out / f"bench-{name}.json"
    cmd = [futhark, "bench", f"--backend={backend}", "--runs=10", "--no-convergence-phase", f"--json={raw}", *extra,
           *sorted(str(p) for p in progs.glob("*.fut"))]
    print(f"$ futhark bench --backend={backend} {' '.join(extra)}", flush=True)
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    per = {}
    for key, v in json.loads(raw.read_text()).items():
        prog = Path(key.split(":")[0]).stem
        for ds, res in v["datasets"].items():
            if "small" in ds:
                continue
            us = [r for r in res["runtimes"]]
            per[prog] = {"dataset": ds, "runs_us": us, "median_ms": statistics.median(us) / 1000,
                         "min_ms": min(us) / 1000, "max_ms": max(us) / 1000,
                         "mean_ms": statistics.mean(us) / 1000, "stdev_ms": statistics.stdev(us) / 1000}
    summary["configs"][name] = per

c = summary["configs"]["c"]
print(f"nproc={summary['nproc']}  cgroup CPU quota={cpus}  ({summary['futhark']}, 10 runs, median [min-max] ms)")
print(f"{'program':9} {'c':>22} {'multicore 2 thr':>22} {'speedup':>8} {'mc default thr':>22}")
for prog in sorted(c):
    row = [summary["configs"][k][prog] for k in ("c", "mc2", "mcdefault")]
    cell = lambda r: f"{r['median_ms']:8.2f} [{r['min_ms']:.1f}-{r['max_ms']:.1f}]"
    sp = row[0]["median_ms"] / row[1]["median_ms"]
    summary["configs"]["mc2"][prog]["speedup_vs_c"] = sp
    summary["configs"]["mcdefault"][prog]["speedup_vs_c"] = row[0]["median_ms"] / row[2]["median_ms"]
    print(f"{prog:9} {cell(row[0]):>22} {cell(row[1]):>22} {sp:7.2f}x {cell(row[2]):>22}")
(out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
