"""What Before has on disk: file count, bytes, the small-file spread, and an independent row count.

The row count comes from Python's gzip module (one feature per line), not DuckDB, so
check.py can hold both readers to it. Fails loudly if the workload is not the expected one.
"""
import gzip
import json
import statistics
import sys
from pathlib import Path

from common import DATA

EXPECT_FILES = 144
EXPECT_REGIONS = {"Estonia", "Latvia", "Lithuania"}


def main(out: str) -> int:
    files = sorted(Path(DATA).glob("*/*.csv.gz"))
    regions = {p.parent.name for p in files}
    if len(files) != EXPECT_FILES or regions != EXPECT_REGIONS:
        print(f"WRONG WORKLOAD: {len(files)} files, regions {sorted(regions)}")
        return 1
    sizes = [p.stat().st_size for p in files]
    lines = raw = 0
    per_region = {r: 0 for r in sorted(regions)}
    for p in files:
        with gzip.open(p, "rb") as f:
            for line in f:
                lines += 1
                raw += len(line)
                per_region[p.parent.name] += 1
    res = {"files": len(files), "gz_bytes": sum(sizes), "raw_bytes": raw, "lines": lines,
           "per_region_lines": per_region, "smallest_bytes": min(sizes), "largest_bytes": max(sizes),
           "median_bytes": statistics.median(sizes), "under_100kb": sum(s < 100_000 for s in sizes)}
    print(f"{res['files']} files in {len(regions)} regions, {res['gz_bytes'] / 1e6:.1f} MB gzipped "
          f"({raw / 1e6:.1f} MB uncompressed)")
    print(f"file sizes: smallest {min(sizes) / 1e3:.1f} KB, median {res['median_bytes'] / 1e6:.2f} MB, "
          f"largest {max(sizes) / 1e6:.1f} MB; {res['under_100kb']} files under 100 KB")
    print("lines counted with Python gzip:", f"{lines:,}", per_region)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
