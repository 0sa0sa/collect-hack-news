# duckdb-ms-buildings-parquet

Source: https://tech.marksblogg.com/ms-buildings-2026-11.html (HN https://news.ycombinator.com/item?id=51019777, 2026-12-23).

## Question

The article converts Microsoft's GlobalMLBuildingFootprints (30,108 gzipped files of GeoJSON lines, named `.csv.gz`)
to ZSTD-level-22 Parquet with DuckDB and merges them. It reports no timings. On a small slice, how much smaller and
faster is one Parquet file than querying the downloaded files directly, what does the conversion cost, and after how
many queries does it pay off?

## Setup

- Data: the 2026-11-12 release, every file listed for Estonia, Latvia and Lithuania: 144 files, 350.1 MB gzipped,
  1,470.1 MB uncompressed, 3,915,065 buildings. File sizes 214 B to 15.1 MB, median 1.55 MB, 10 under 100 KB.
- DuckDB 2.0.1, official PyPI wheel pinned by version + sha256 (`requirements.txt`). It ships `json`, `parquet`, `icu`
  and a core GEOMETRY type with `ST_GeomFromGeoJSON` / `ST_AsWKB`; no extension is installed (no `INSTALL spatial`).
- Sandbox: `digest term` container, 2 CPUs, 2 GB, `--cap-drop=ALL`, `no-new-privileges`, `--network none` for every
  step. Network only in `[fetch]` (`pip download --require-hashes`, `fetch.py`). Data in `.cache/term/<slug>/data/`.
- Host: Apple Silicon Mac, Linux arm64 VM. Measurement lock held during the run; the host was not otherwise idle.

## Method

- Before: `read_csv` over the 144 gzipped files as one VARCHAR column, JSON fields extracted per query
  (`bench/common.py`).
- After: one `COPY ... TO ... (FORMAT PARQUET, CODEC ZSTD, COMPRESSION_LEVEL 22, ROW_GROUP_SIZE 15000)` with
  region, height, confidence (DOUBLE, -1 to NULL) and geometry (GEOMETRY from GeoJSON). Control: same at level 3.
- Queries: `count(*)`; counts with height / confidence; confidence binned with `floor(x*10)/10`; total WKB bytes of
  all shapes (the only one that reads geometry).
- Timing: one process per source, 1 warm-up + 10 runs per query; median, min, max. Conversion: 3 runs per level,
  alternating, each in a fresh process; wall time of the COPY and the child's max RSS.
- Sanity (`bench/check.py`, fails with MISMATCH): Python-gzip line count = DuckDB CSV count = Parquet count, per
  region counts, all 4 query answers identical, ZSTD on every column, no NULL geometry. 0 mismatches.

## Results (sandbox/out/duckdb-ms-buildings-parquet/bench/results/after/compare.json)

| | Before (gz files) | After (Parquet L22) | ratio |
|---|---|---|---|
| on disk | 144 files, 350.1 MB | 1 file, 252.2 MB | 0.72x (L3: 302.4 MB, 0.86x) |
| count(*) | 1299.2 ms (1267.8-1345.3) | 0.7 ms (0.6-1.3) | 1777x |
| height/confidence counts | 2082.7 ms (2052.9-2121.1) | 6.4 ms (5.9-7.1) | 323x |
| confidence bins | 1680.7 ms (1665.4-1781.6) | 9.1 ms (8.7-22.8) | 184x |
| WKB bytes (reads geometry) | 2549.1 ms (2535.2-2627.3) | 184.9 ms (175.2-195.0) | 14x |

Conversion: L22 median 24.0 s (23.9-24.8), peak RSS median 601 MB (max 615); L3 4.2 s (4.2-4.4), 546 MB (max 584).
Break-even (conversion / mean per-query saving over the 4 queries): 13.0 queries at L22, 2.3 at L3.
Parquet L22: 245 row groups, largest 17,043 rows; geometry is 99.2% of the bytes.

Run-to-run (trial-run.log, first full run, 3 queries): CSV 1239.3 / 1982.3 / 1630.3 ms, Parquet 0.6 / 5.5 / 8.2 ms,
L22 22.7 s, L3 4.1 s (one 9.09 s outlier). Same sizes and answers.

## Caveats

- No Hilbert sort (needs the spatial extension, a separate binary download); sorting may change size.
- Height/confidence stored as DOUBLE, not the article's FLOAT, so binning matches exactly between sides.
- DuckDB's `::INT` cast rounds (`(0.97*10)::INT` = 10), so the article's `(x*10)::INT/10` rounds to the nearest
  tenth; we bin with floor.
- Page cache warm for both sides; 2 CPUs only; one small region; count(*) on Parquet reads metadata only.
- ROW_GROUP_SIZE 15000 is approximate in DuckDB (largest group 17,043 rows).
