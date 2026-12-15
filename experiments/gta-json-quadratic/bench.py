"""Time one catalog binary on one catalog file, several times, and append the
result to results/<name>.json.

    python3 bench.py <name> <binary> <catalog.json> <runs> [--warmup]

Wall time is the whole process (start, read 10 MB, parse, dedupe, exit),
measured here with perf_counter around subprocess.run. The program's own
counters (compares, sscanf calls, bytes handed to sscanf) are the same on
every run; the script checks that, and that the item checksum never changes.
--warmup runs the binary once untimed first (used for the fast variants; for
the slow ones the file is only read once untimed, to warm the page cache).
"""
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

D, B, X = "\x1b[2m", "\x1b[1m", "\x1b[0m"


def once(binary: str, data: str) -> tuple[float, dict]:
    t = time.perf_counter()
    out = subprocess.run([binary, data], capture_output=True, text=True, check=True).stdout
    return time.perf_counter() - t, json.loads(out)


def main() -> None:
    name, binary, data, runs = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    Path(data).read_bytes()  # page cache
    if "--warmup" in sys.argv:
        once(binary, data)
    rows, first = [], None
    for i in range(runs):
        wall, info = once(binary, data)
        counters = {k: info[k] for k in ("items", "checksum", "compares", "sscanf_calls", "bytes_measured")}
        if first is None:
            first = counters
        elif counters != first:
            sys.exit(f"counters changed between runs: {first} vs {counters}")
        rows.append({"wall_s": round(wall, 6), "load_s": info["load_s"]})
        print(f"{D}{name} run {i + 1:>2}/{runs}{X}  {wall:9.3f} s", flush=True)
    walls = [r["wall_s"] for r in rows]
    res = {"name": name, "binary": Path(binary).name, "data": Path(data).name, "bytes": info["bytes"],
           "parse": info["parse"], "dedup": info["dedup"], **first, "runs": rows,
           "median_s": statistics.median(walls), "min_s": min(walls), "max_s": max(walls)}
    out = Path("results") / f"{name.replace('@', '_')}.json"  # no "@" in file names: the privacy gate reads x@1.json as an email
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, indent=2) + "\n")
    print(f"{B}{name}: median {res['median_s']:.3f} s (min {res['min_s']:.3f} - max {res['max_s']:.3f}), "
          f"{first['items']} items, {first['compares']:,} compares, "
          f"{first['bytes_measured'] / 1e9:,.2f} GB handed to sscanf{X}")


if __name__ == "__main__":
    main()
