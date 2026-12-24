"""Sanity check: Before and After must give the same answers, and both must match an
independent count. Exits 1 and prints MISMATCH on any difference.

  - rows: Python gzip line count (inventory.json) = DuckDB over the gzipped files = Parquet
  - per-region rows: inventory = Parquet's region column
  - the four queries: identical result rows from both sources
  - the Parquet file: ZSTD on every column, no NULL geometry
"""
import json
import sys
from pathlib import Path

import common


def main(inventory: str) -> int:
    inv = json.loads(Path(inventory).read_text())
    con = common.connect()
    bad = 0

    def same(label, a, b):
        nonlocal bad
        ok = a == b
        bad += not ok
        print(f"{'ok      ' if ok else 'MISMATCH'} {label}: {a}" + ("" if ok else f" vs {b}"))

    for name, q in common.QUERIES.items():
        csv_rows, _ = common.run(con, q.format(src=common.CSV))
        pq_rows, _ = common.run(con, q.format(src=common.PQ))
        same(f"{name} (gz CSV = Parquet)", csv_rows if len(csv_rows) < 3 else f"{len(csv_rows)} rows, sum {sum(r[-1] for r in csv_rows):,}",
             pq_rows if len(pq_rows) < 3 else f"{len(pq_rows)} rows, sum {sum(r[-1] for r in pq_rows):,}")
        if csv_rows != pq_rows:
            bad += 1
            print("MISMATCH full rows:", csv_rows, pq_rows)
    n = con.execute(f"SELECT count(*) FROM {common.PQ}").fetchall()[0][0]
    same("rows (Python gzip lines = Parquet)", inv["lines"], n)
    regions = dict(con.execute(f"SELECT region, count(*) FROM {common.PQ} GROUP BY ALL ORDER BY 1").fetchall())
    same("rows per region (Python gzip = Parquet)", inv["per_region_lines"], regions)
    codecs = sorted({r[0] for r in con.execute(f"SELECT compression FROM parquet_metadata('{common.PARQUET}')").fetchall()})
    same("Parquet codecs", ["ZSTD"], codecs)
    nulls = con.execute(f"SELECT count(*) FROM {common.PQ} WHERE geometry IS NULL").fetchall()[0][0]
    same("NULL geometries in Parquet", 0, nulls)
    print(f"{bad} mismatches")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
