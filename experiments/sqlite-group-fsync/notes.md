# sqlite-group-fsync: notes

Source item: "SQLite with synchronous=NORMAL, without losing data" (Obelisk blog, group fsync in
Obelisk 0.43), triage 2026-12-29. Link: https://obeli.sk/blog/group-fsync/

## What was measured: a reimplementation, not Obelisk

The plan was to run Obelisk 0.43 itself. Not done, for two reasons found before any build:

- The benchmark workflow (benchmark-fibo `fiboa-concurrent`) is a WASM component; building it needs
  the `wasm32-wasip2` Rust target, which the sandbox toolchain (rustup minimal profile, read-only)
  does not have. Adding it means fetching a rustup component, and there is no `curl | sh` allowed.
- Obelisk v0.43.0's Cargo.lock has 782 packages including wasmtime 51; building that in a 2-CPU,
  2 GB container is far past the ~15 minute budget (and risks OOM at link time).

So `bench/` is a minimal Rust model of Obelisk's SQLite write path, written from the v0.43.0
source (tag commit af8541686fbafb749ded1b434e4ee7b3da8d101a, fetched and checked in `fetch.sh`):

- one writer thread owns the connection; callers send logical transactions over a channel
  (`sqlite_dao.rs`: `blocking_recv` the first, `try_recv` the rest, one `BEGIN IMMEDIATE`, commit);
- the same PRAGMAs as `sqlite_dao.rs` (`journal_mode=wal`, `cache_size=10000`, `mmap_size=128MB`, ...);
- `durability.rs` ported from tokio to threads: commit numbers, `wait_seq`, one syncer that reads the
  target and then fsyncs the WAL through a separate descriptor (`sync_data`), 1 s idle sync,
  startup and shutdown syncs. The per-execution map (`unsynced`) is replaced by waiting on the
  commit number that the reveal's own write returned, which is the same value for this workload.
- rusqlite 0.41.1 / libsqlite3-sys 0.39.1 (bundled SQLite 3.54.1): the versions in Obelisk's lock.

Modes: `commit` (FULL, no batching: one physical commit per logical one), `batch` (FULL + the
writer's batching, Obelisk `fsync = "commit"`), `group` (NORMAL + batching + group fsync,
Obelisk 0.43 default), `nowait` (NORMAL + batching, nobody waits: the "cheat mode" control).

Workload (one run): the client creates the workflow (a reveal), the workflow submits 500 children
in one logical transaction, 100 worker threads each lock a child (then a reveal: "before an
activity runs"), compute fibo(1), write the result and a response row for the parent. With
`--join sequential` (main condition) the parent records each response as its own event, one at a
time, as a workflow's await-next would; `--join none` drops that chain (sensitivity check). The
parent then finishes; the client's status query is the last reveal. Wall time = from the first
reveal (workflow created) to the last (finished result visible), like the article's
first-to-last event. 1,503 logical transactions with the join chain, 1,003 without.

What is a modeling choice and not checked against Obelisk: the 100 worker threads, one lock per
child (Obelisk locks pending executions in batches), the children submitted in one transaction,
and the sequential join events. These decide how much batching can merge in FULL mode, which is
exactly what the `--join` sensitivity check shows.

## Setup

- Docker sandbox (OrbStack on an Apple Silicon Mac, linux/arm64 VM), 2 CPUs, 2 GB, all
  capabilities dropped, every step `--network none`. Rust 1.100.1, gcc 13.3.0, Python 3.12.
- The database lives in the container's /tmp: overlayfs whose upper layer is on btrfs
  (nodatacow) on the VM's virtual disk. Not the ext4 volume the plan asked for: the term runner
  mounts no volume and the sandbox cannot mount an ext4 image (no CAP_SYS_ADMIN). The fsync cost
  that matters is measured directly (probe in check.json) and then varied with the shim.
- fsync cost: `shim/slowfsync.c`, an LD_PRELOAD library over libc `fsync`/`fdatasync` (SQLite's
  unix VFS and Rust's `sync_data` both call those). It counts calls (WAL vs other files), and with
  `FSYNC_DELAY_US=2400` sleeps 2.4 ms after each real sync. Both delay conditions load the shim.
  No strace in the image (and no root to install it), so counts come from the shim.

## Method

- `check.py` (SANITY): probe fdatasync latency with/without delay; each mode once: 500 children
  finished with result 1, parent result 500, PRAGMA synchronous read back (FULL 2 / NORMAL 1),
  1,503 logical transactions, commit mode >= one WAL fsync per transaction and no batching, group
  at least 10x fewer WAL fsyncs. Any failure prints SANITY-FAIL and stops the side.
- `bench.py`: fresh process and database per run; 1 warm-up round discarded, then 10 rounds; each
  round runs every (mode, join) once in a rotated order. Median and min-max of wall time.
- Control: `batch` is measured on both sides; the after side's interleaved `batch` is the one
  compared with `group`, the before side's shows drift between the two halves of the run.
- `crash.py`: 5 trials per mode with delay 2.4 ms, `--join sequential`, `--no-checkpoint`
  (autocheckpoint off so the WAL only grows), SIGKILL at a seeded random 20-80% of a calibrated
  run. Acks = lines written to a separate file right after each reveal. Two recoveries per
  snapshot: as left by the dead process (process crash, real), and with the WAL cut to its size
  when the last completed WAL fsync started (power-loss model). `gf verify` counts acked states
  missing, runs `PRAGMA integrity_check`.

## Results

Run 1 = the recorded `digest term` run (sandbox/out/sqlite-group-fsync/results/). Median wall
time of 10 interleaved runs (min-max), 500 children, 100 workers. commit from the before side,
group/nowait/batch from the after side (batch/group ratio within the after side).

fdatasync of a 4 KiB append (check.json): 1.02 ms median as is; 5.80 ms with the 2.4 ms delay.

| join / fsync | commit | batch | group | nowait | batch/group |
|---|---|---|---|---|---|
| sequential / as is | 2715.7 (2610.3-2930.8) | 951.8 (870.6-1040.9) | 45.7 (34.1-63.4) | 29.4 (24.6-41.4) | 20.8x |
| sequential / +2.4 ms | 9129.8 (8414.0-9250.6) | 3153.2 (3075.9-3189.0) | 103.3 (93.2-112.8) | 72.9 (60.8-81.7) | 30.5x |
| none / as is | 1933.1 (1815.0-2145.7) | 32.3 (19.8-48.5) | 28.3 (16.7-32.9) | 6.9 (6.2-10.1) | 1.14x |
| none / +2.4 ms | 5903.7 (5338.9-6180.9) | 108.1 (90.0-118.1) | 81.4 (67.8-88.0) | 14.4 (6.6-16.7) | 1.33x |

fsync+fdatasync per run (median, sequential, +2.4 ms): commit 1537, batch 526, group 28 (13 by
the group syncer), nowait 15. Physical commits: 1503 / 507 / 552 / 525.

Control: batch before vs after side medians 952.7 vs 951.8 ms, 33.5 vs 32.3, 3032.8 vs 3153.2,
107.0 vs 108.1 (0-4 %).

Crash (5 trials per mode, SIGKILL at 20-80 %): acks lost after the process crash: 0 for all four
modes (commit 1921, batch 2505, group 2039, nowait 2506 acks). Power-loss model: commit/batch/group
0 lost; nowait lost all 2506. integrity_check ok everywhere. group rolled back 1265 unrevealed
events in total under the model (commit and batch 4 each: the commit in flight).

Run 2 (history/run-2/, same steps outside the recording, crash seed 30): batch/group 19.4x,
29.5x (sequential), 1.09x, 1.25x (none); fdatasync 1.25 ms / 4.19 ms; control batch 0.98-1.03x;
crash: lost only under the power-loss model for nowait (2421 of 2421 acks).

## Caveats

- Not Obelisk (see top). The size of the win depends on the model's dependent-write chain; the
  article's ">4x" falls between the two join variants, and which one Obelisk resembles is not tested.
- The delay overshoots: a 2.4 ms sleep took 3.09 ms median, 6.04 ms p90 in this VM
  (history/run-2/sleep-accuracy.txt), so "+2.4 ms" means fsync ~4-6 ms in total.
- overlayfs on btrfs on a VM disk, not ext4; the plain fsync (~1 ms) says little about real SSDs.
- Power loss is a model (synced prefix survives, the rest is gone). Disk caches that lie about
  flushes, reordering, torn writes inside the synced prefix: not testable in a container.
- The program does not replay workflows, so "unrevealed commits are recreated by replay" is the
  article's argument, not checked here.
- Other agents' builds may run on the same machine during the measurement (the machine-wide lock
  only serializes measurements); interleaving keeps the comparisons within a round.
