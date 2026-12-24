"""Put Before and After side by side: bytes on disk, query medians and ratios, conversion
cost, and after how many queries the one-time conversion has paid for itself.
Writes <after>/compare.json; charts.py draws from it.
"""
import json
import sys
from pathlib import Path


def load(p: Path) -> dict:
    return json.loads(p.read_text())


def main(before_dir: str, after_dir: str) -> None:
    b, a = Path(before_dir), Path(after_dir)
    inv, tb, ta, conv = load(b / "inventory.json"), load(b / "timing.json"), load(a / "timing.json"), load(a / "convert.json")
    l22, l3 = conv["levels"]["22"], conv["levels"]["3"]
    queries = []
    for name in tb["queries"]:
        qb, qa = tb["queries"][name], ta["queries"][name]
        queries.append({"name": name, "before": {k: qb[k] for k in ("median_s", "min_s", "max_s")},
                        "after": {k: qa[k] for k in ("median_s", "min_s", "max_s")},
                        "ratio": qb["median_s"] / qa["median_s"], "saved_s": qb["median_s"] - qa["median_s"]})
    mean_saved = sum(q["saved_s"] for q in queries) / len(queries)
    res = {
        "size": {"gz_files": inv["files"], "gz_bytes": inv["gz_bytes"], "raw_bytes": inv["raw_bytes"],
                 "parquet22_bytes": l22["bytes"], "parquet3_bytes": l3["bytes"],
                 "parquet22_vs_gz": l22["bytes"] / inv["gz_bytes"], "parquet3_vs_gz": l3["bytes"] / inv["gz_bytes"],
                 "geometry_share22": next(c["bytes"] for c in l22["columns"] if c["name"] == "geometry")
                 / sum(c["bytes"] for c in l22["columns"])},
        "rows": inv["lines"], "queries": queries,
        "convert": {lvl: {k: conv["levels"][lvl][k] for k in ("median_s", "min_s", "max_s", "peak_rss_mb_median",
                                                              "peak_rss_mb_max", "row_groups", "largest_row_group")}
                    for lvl in ("22", "3")},
        "break_even_queries": {lvl: conv["levels"][lvl]["median_s"] / mean_saved for lvl in ("22", "3")},
    }
    s = res["size"]
    print(f"on disk: {s['gz_files']} gz files {s['gz_bytes'] / 1e6:.1f} MB -> 1 Parquet file "
          f"{s['parquet22_bytes'] / 1e6:.1f} MB at level 22 ({s['parquet22_vs_gz']:.2f}x), "
          f"{s['parquet3_bytes'] / 1e6:.1f} MB at level 3 ({s['parquet3_vs_gz']:.2f}x); geometry is {s['geometry_share22']:.1%}")
    for q in queries:
        print(f"{q['name']:16s} {q['before']['median_s'] * 1000:8.1f} ms -> {q['after']['median_s'] * 1000:7.1f} ms  "
              f"({q['ratio']:.0f}x)")
    for lvl in ("22", "3"):
        c = res["convert"][lvl]
        print(f"convert level {lvl:2s}: median {c['median_s']:.1f} s (min {c['min_s']:.1f}, max {c['max_s']:.1f}), "
              f"peak RSS {c['peak_rss_mb_median']:.0f} MB; pays off after {res['break_even_queries'][lvl]:.1f} queries")
    (a / "compare.json").write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", a / "compare.json")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
