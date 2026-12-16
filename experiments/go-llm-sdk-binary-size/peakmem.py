"""Supplementary: peak RSS of a cache-less `go build` without the 2 GB cap.

In the `digest term` run (2 GB container) the compiler's peak sat at the cap
(2037-2044 MiB), so the real need is hidden. uncapped.sh runs this in the same
image with --memory 6g, still --network none. Run from app/.

    python3 ../peakmem.py OUT.json PROG...    # 3 cache-less builds per program
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPS = 3


def main() -> None:
    out, progs = Path(sys.argv[1]), sys.argv[2:]
    res = {}
    for prog in progs:
        rows = []
        for i in range(REPS):
            cache = Path(f"/tmp/gocache-pm-{i}")
            shutil.rmtree(cache, ignore_errors=True)
            shutil.copytree("/opt/gocache", cache)
            dst = Path(f"/tmp/pm-{prog}-{i}")
            t0 = time.perf_counter()
            p = subprocess.Popen(["go", "build", "-o", str(dst), f"./cmd/{prog}"], env={**os.environ, "GOCACHE": str(cache)})
            _, status, ru = os.wait4(p.pid, 0)
            s = time.perf_counter() - t0
            p.returncode = os.waitstatus_to_exitcode(status)
            if p.returncode:
                print(f"CHECK FAILED: go build {prog} exited {p.returncode}")
                sys.exit(1)
            rows.append({"s": round(s, 2), "peak_rss_mib": round(ru.ru_maxrss / 1024, 1), "bytes": dst.stat().st_size})
            print(f"{prog} run {i + 1}: {s:6.2f} s  peak RSS {ru.ru_maxrss / 1024:7.1f} MiB  {dst.stat().st_size} bytes",
                  flush=True)
            shutil.rmtree(cache)
            dst.unlink()
        peaks = [r["peak_rss_mib"] for r in rows]
        res[prog] = {"runs": rows, "median_peak_rss_mib": statistics.median(peaks), "min_peak_rss_mib": min(peaks),
                     "max_peak_rss_mib": max(peaks), "median_s": statistics.median(r["s"] for r in rows)}
    out.write_text(json.dumps({"memory_limit": "6g", "cpus": 2, "reps": REPS, "results": res}, indent=1) + "\n")


if __name__ == "__main__":
    main()
