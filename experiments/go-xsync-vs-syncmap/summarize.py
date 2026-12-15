"""Parse `go test -bench` output into per-condition median and min-max.

    python3 summarize.py results/before/bench.txt   # writes results/before/bench.json, prints a table
"""
import json
import re
import statistics
import sys
from pathlib import Path

LINE = re.compile(r"^BenchmarkMap/keys=(\w+)/size=(\d+)/reads=(\d+)/impl=(\w+)(?:-(\d+))?\s+(\d+)\s+([\d.]+) ns/op"
                  r"(?:\s+([\d.]+) heapB/op)?(?:\s+([\d.]+) mallocs/op)?")


def parse(path: Path) -> list[dict]:
    runs: dict[tuple, dict] = {}
    for line in path.read_text().splitlines():
        m = LINE.match(line)
        if not m:
            continue
        keys, size, reads, impl, cpu, _n, ns, bop, aop = m.groups()
        key = (keys, int(size), int(reads), impl, int(cpu or 1))
        r = runs.setdefault(key, {"ns": [], "bytes": [], "allocs": []})
        r["ns"].append(float(ns))
        if bop is not None:
            r["bytes"].append(float(bop))
            r["allocs"].append(float(aop))
    rows = []
    for (keys, size, reads, impl, cpu), r in runs.items():
        rows.append({"keys": keys, "size": size, "reads": reads, "impl": impl, "cpu": cpu, "n": len(r["ns"]),
                     "ns": r["ns"], "median": statistics.median(r["ns"]), "min": min(r["ns"]), "max": max(r["ns"]),
                     "bytes_op": statistics.median(r["bytes"]) if r["bytes"] else None,
                     "allocs_op": statistics.median(r["allocs"]) if r["allocs"] else None})
    return rows


def main() -> None:
    path = Path(sys.argv[1])
    rows = parse(path)
    path.with_suffix(".json").write_text(json.dumps(rows, indent=1) + "\n")
    impls = list(dict.fromkeys(r["impl"] for r in rows))
    cpus = sorted({r["cpu"] for r in rows})
    by = {(r["keys"], r["size"], r["reads"], r["impl"], r["cpu"]): r for r in rows}
    cols = [(i, c) for i in impls for c in cpus]
    print(f"median ns/op of {rows[0]['n']} runs each  (cpu = goroutines = GOMAXPROCS, container has 2 CPUs)")
    print(f"{'keys':6} {'size':>6} {'read%':>5} " + " ".join(f"{i[:7]}/{c}cpu".rjust(13) for i, c in cols))
    for keys, size, reads in dict.fromkeys((r["keys"], r["size"], r["reads"]) for r in rows):
        cells = " ".join(f"{by[(keys, size, reads, i, c)]['median']:13.2f}" for i, c in cols)
        print(f"{keys:6} {size:6} {reads:5} {cells}")


if __name__ == "__main__":
    main()
