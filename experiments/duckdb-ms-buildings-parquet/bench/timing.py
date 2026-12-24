"""Time the four queries on one source: one warm-up, then RUNS timed runs each, in one process.

The gzipped files and the Parquet file both sit in the OS page cache after the warm-up,
so this compares parsing and reading work, not disk speed.
"""
import argparse
import json
import statistics
from pathlib import Path

import common

RUNS = 10


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", choices=common.SOURCES, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    con = common.connect()
    res = {"source": a.src, "runs": RUNS, "threads": con.execute("SELECT current_setting('threads')").fetchall()[0][0],
           "queries": {}}
    for name, q in common.QUERIES.items():
        sql = q.format(src=common.SOURCES[a.src])
        rows, _ = common.run(con, sql)                       # warm-up, also the answer we keep
        times = [common.run(con, sql)[1] for _ in range(RUNS)]
        res["queries"][name] = {"sql": q, "rows": [list(r) for r in rows], "times_s": times,
                                "median_s": statistics.median(times), "min_s": min(times), "max_s": max(times)}
        print(f"{name:16s} median {statistics.median(times) * 1000:9.1f} ms  "
              f"(min {min(times) * 1000:.1f}, max {max(times) * 1000:.1f}, {RUNS} runs)  -> {rows[:2]}{' …' if len(rows) > 2 else ''}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
