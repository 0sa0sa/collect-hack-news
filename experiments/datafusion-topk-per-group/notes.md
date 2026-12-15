# DataFusion Top-K per group: flag off vs on

## Question

The DataFusion blog post "Optimizing Top-K Per Group Queries in Apache DataFusion" (2026-12-11) says a new
operator, `PartitionedTopKExec`, answers `ROW_NUMBER() ... WHERE rn <= K` 3.08x-5.32x faster than the sort-based
plan on 10 M rows (100 to 100,000 groups, K = 2, M4 Max), with the gain shrinking as the number of groups grows.
It is on by default in DataFusion 57 and can be turned on in 55 and 56 with
`datafusion.optimizer.enable_window_topn = true` (off by default there "because it may be slower for some queries").

On a 2-CPU / 2 GB container, with the release you can install today, what does turning the flag on do to time,
peak memory and the answer, and where does it stop paying off?

## Security review (before anything ran)

- Source read: the blog post itself (no code to run from it; the SQL is ours).
- Acts only on a synthetic Parquet file generated inside the container. No external system, no credentials.
- Artifact: the official `datafusion` wheel 55.0.0 from PyPI (Apache DataFusion Python bindings, built on
  DataFusion core 55), plus its dependencies pyarrow 26.0.1, cloudpickle 3.1.3, typing-extensions 4.16.0.
  All pinned by version and sha256 in `requirements.txt` (aarch64 and x86_64 hashes) and installed with
  `--require-hashes --no-index`. Wheels are unpacked, not executed, at install time (no setup.py/postinstall).
- Download: about 92 MB (datafusion 40.7 MB, pyarrow 51.8 MB), only in `[fetch]`; every step runs `--network none`.
- Why a wheel and not a source build: building DataFusion (a large Rust workspace) in a 2-CPU / 2 GB container is
  slow and likely to run out of memory at link time. DataFusion 57 (the default-on release) is not published yet
  (crates.io has 56.0.0, PyPI has 55.0.0 on 2026-12-15), so we test the flag in 55, as the post invites readers to.

## Setup

- `bench/gen.py`: 5,000,000 rows (the article: 10 M; halved so the sort-based plan and Python fit in 2 GB with
  headroom), written by DataFusion's own `COPY ... generate_series`. Columns: `id` (unique), `v` (pseudo-random
  value to rank by), `g100 ... g1000000` (pseudo-random group ids). Row count, distinct ids and distinct groups are
  checked; the step fails loudly otherwise.
- Query: `ROW_NUMBER() OVER (PARTITION BY g ORDER BY v DESC, id)`, `WHERE rn <= K`. `id` breaks ties so the answer
  is unique.
- Before: `enable_window_topn = false`. After: `= true`. Same wheel, same data, same container, `target_partitions = 2`
  (DataFusion reads the 2-CPU cgroup limit).
- `explain.py` checks the plan (Before: `SortExec` and no `PartitionedTopKExec`; After: the reverse) and exits 1 if not.
- `check.py` runs 10 conditions both ways (5 group counts at K = 2, K = 1/10/100 at 10,000 groups, RANK and
  DENSE_RANK) and counts rows that appear in only one result (FULL OUTER JOIN on all columns); also compares the row
  count with an independent `sum(min(group size, K))`. Exits 1 on any difference.
- `timing.py`: one process per side, per condition 1 warm-up + 10 timed runs of `ctx.sql(q).collect()`
  (planning + execution; the Parquet file is in the page cache after the warm-up). Also records how many times the
  container hit its 2 GB limit (cgroup `memory.events` "max") during the 10 runs.
- `rss.py`: peak RSS (`wait4` ru_maxrss) of a fresh process running one query, 5 times per condition; `baseline`
  runs no query.
- Control: a `GROUP BY` the flag cannot affect, timed on both sides (compare.py fails outside 0.75-1.33x).
- `compare.py` also checks the result fingerprints (md5 of the full sorted result) are equal across sides.

## Results

See the post (`content/posts/2026-12-15-datafusion-topk-per-group.md`) and
`sandbox/out/datafusion-topk-per-group/bench/results/after/compare.json`.

## Caveats

- DataFusion 55's implementation, not 57's: the article's numbers come from the 57 development line (PR #27197,
  with later memory work). Our result says nothing about 57.
- 2 CPUs, 2 GB, arm64 Linux VM on a Mac; other work may run on the host (the measurement lock only keeps sandbox
  measurements from overlapping).
- Not the article's benchmark (H2O window queries); our data and SQL are our own, on 5 M rows.
- 1 M groups with the flag on reaches the 2 GB limit, so that time includes memory reclaim/swap.
