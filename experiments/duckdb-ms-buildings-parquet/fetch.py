"""Fetch phase (network on, not measured): the 2026-11-12 manifest of Microsoft's
GlobalMLBuildingFootprints and every gzipped file it lists for the chosen regions.

Data lands in /work/cache/data/ (host .cache/term/duckdb-ms-buildings-parquet/), apart
from code. Files already on disk with the manifest's size are kept, so a rerun only
fills gaps. Refuses to download more than LIMIT bytes in total.
"""
import csv
import sys
import urllib.request
from pathlib import Path

RELEASE = "2026-11-12"
MANIFEST = f"https://bfppub.blob.core.windows.net/%24web/{RELEASE}/dataset-links.csv"
REGIONS = ["Estonia", "Latvia", "Lithuania"]
LIMIT = 1_000_000_000
HOST = "https://bfppub.z5.web.core.windows.net/"
DATA = Path("/work/cache/data")


def get(url: str, dest: Path) -> int:
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=120) as r, tmp.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.rename(dest)
    return dest.stat().st_size


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    man = DATA / "dataset-links.csv"
    if not man.exists():
        get(MANIFEST, man)
    rows = [r for r in csv.DictReader(man.open()) if r["Location"] in REGIONS]
    print(f"manifest {RELEASE}: {len(rows)} files for {', '.join(REGIONS)}")
    total = 0
    for r in rows:
        if not r["Url"].startswith(HOST):
            print("unexpected host:", r["Url"]); return 1
        d = DATA / r["Location"]
        d.mkdir(exist_ok=True)
        dest = d / f"{r['QuadKey']}.csv.gz"
        if not dest.exists():
            get(r["Url"], dest)
        total += dest.stat().st_size
        if total > LIMIT:
            print(f"over the {LIMIT} byte limit, stopping"); return 1
    print(f"on disk: {len(rows)} files, {total / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
