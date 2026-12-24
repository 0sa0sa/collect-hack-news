"""Convert the gzipped files to one ZSTD Parquet file, each run in a fresh process.

Level 22 with 15,000-row groups is the article's setting; level 3 is a control for what
the top level costs. Runs alternate 22, 3, 22, 3, ...; wall time is measured in the child,
peak memory is the child's own max RSS (getrusage RUSAGE_SELF at its end, KB on Linux). The last level-22 file stays
at common.PARQUET for the After queries.
"""
import argparse
import json
import os
import resource
import statistics
import subprocess
import sys
from pathlib import Path

import common

RUNS = 3
LEVELS = (22, 3)


def child(level: int, out: str) -> None:
    con = common.connect()
    _, secs = common.run(con, common.convert_sql(out, level))
    print(json.dumps({"wall_s": secs, "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}))


def describe(path: str) -> dict:
    con = common.connect()
    cols = con.execute(f"SELECT path_in_schema, any_value(compression), sum(total_compressed_size) "
                       f"FROM parquet_metadata('{path}') GROUP BY ALL ORDER BY 3 DESC").fetchall()
    groups, biggest = con.execute(f"SELECT count(*), max(row_group_num_rows) FROM parquet_metadata('{path}') "
                                  "WHERE column_id = 0").fetchall()[0]
    rows = con.execute(f"SELECT count(*) FROM read_parquet('{path}')").fetchall()[0][0]
    return {"bytes": os.path.getsize(path), "rows": rows, "row_groups": groups, "largest_row_group": biggest,
            "columns": [{"name": n, "codec": c, "bytes": b} for n, c, b in cols]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--child", type=int)
    ap.add_argument("--path")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.child is not None:
        return child(a.child, a.path)
    paths = {22: common.PARQUET, 3: "/tmp/baltics-zstd3.parquet"}
    runs = {lvl: [] for lvl in LEVELS}
    for i in range(RUNS):
        for lvl in LEVELS:
            Path(paths[lvl]).unlink(missing_ok=True)
            p = subprocess.run([sys.executable, __file__, "--child", str(lvl), "--path", paths[lvl]],
                               capture_output=True, text=True, check=True)
            r = json.loads(p.stdout.strip().splitlines()[-1])
            runs[lvl].append(r)
            wall = r["wall_s"]
            print(f"run {i + 1} level {lvl:2d}: {wall:6.2f} s, peak {r['peak_rss_mb']:.0f} MB, "
                  f"{os.path.getsize(paths[lvl]) / 1e6:.1f} MB written")
    res = {"runs": RUNS, "levels": {}}
    for lvl in LEVELS:
        w = [r["wall_s"] for r in runs[lvl]]
        m = [r["peak_rss_mb"] for r in runs[lvl]]
        res["levels"][str(lvl)] = {"runs": runs[lvl], "median_s": statistics.median(w), "min_s": min(w),
                                   "max_s": max(w), "peak_rss_mb_median": statistics.median(m),
                                   "peak_rss_mb_max": max(m), **describe(paths[lvl])}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
