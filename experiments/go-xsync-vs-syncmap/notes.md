# go-xsync-vs-syncmap: notes

Source item: "Is xsync.Map Still Worth It After Go's sync.Map Rewrite?" (Lobsters,
2026-12-13, fit 0.316 on the 2026-12-15 digest, 85th of 98), by the author of xsync.
Claims (Ryzen 9 7900, 12C/24T, Go 1.27.5, 6 runs, benchstat): xsync.Map faster than the
Go 1.24+ sync.Map on populated maps (1,000 entries, 42 cases geomean: strings 1.57x,
ints 1.89x); fewer bytes allocated at 75% reads (2-3 vs ~10 B/op strings); 2.2-3.2x less
memory from 1,000 entries up; sync.Map much smaller when empty/tiny (48 B vs ~3.0 KB).

## Security review (before any fetch)

- Local CPU benchmark of in-process data structures; touches no external system.
- Dependencies: github.com/puzpuzpuz/xsync/v4 v4.5.2 (public source, ~0.2 MB) and
  golang.org/x/perf v0.0.0-20261209194708-331cfee220ce (benchstat, ~3.1 MB with deps),
  pinned in go.mod + go.sum (`tool` directive for benchstat). Go module download runs no
  code; `go mod verify` checks the hashes. No account, key, GPU or large download.
- Network only in the `[fetch]` phase (`go mod download && go mod verify`); every step
  runs with `--network none`, GOPROXY=off.

## Question

On a different machine (2-CPU container, arm64) and with an independently written
benchmark, does xsync.Map still beat the new sync.Map, by about how much, and do the
memory claims (small maps favour sync.Map, large maps favour xsync.Map) hold?

## Setup

- `bench/`: one Go test package. `BenchmarkMap/keys=K/size=N/reads=R/impl=I`, where
  K in {int, string}, N in {16, 1000, 100000}, R in {100, 99, 75} (% Load; the rest
  Store/Delete chosen by a separate random draw, 50/50), I in {rwmutex, syncmap, xsync}.
  Map filled with all N keys before the timer; uniform random keys per goroutine
  (xorshift64*). impl is the innermost level so compared maps run back to back.
  Int keys are i*7919 (above Go's free 0-255 boxing); string keys "key-%08d".
- Exact allocation metrics `mallocs/op` and `heapB/op` from runtime.MemStats around the
  timed loop (-benchmem rounds down to integers).
- `TestSameContents`: 2 goroutines x 100,000 ops on disjoint halves; all three maps must
  end with the contents of a plain map replaying the same ops.
- `cmd/memfoot`: live heap growth after 2x runtime.GC() divided by copies
  (2000 copies for 0/16 entries, 100 for 1,000, 4 for 100,000); keys made before the
  baseline, so key bytes are not counted; `any` boxes made by sync.Map are. 10 reps.
- Go 1.27.5, linux/arm64 container on an Apple Silicon host, 2 CPUs, 2 GB.

## Method

- before side: rwmutex + syncmap; after side: syncmap + xsync. `-test.cpu 1,2
  -test.count 10 -test.benchtime 50ms`. Medians and min-max over the 10 runs.
- Primary comparison: syncmap vs xsync inside the after run (adjacent in time).
- Control: syncmap in the before run vs syncmap in the after run (same code); its ratio
  is run-to-run drift.
- `go tool benchstat -col /impl` on the after run for p-values (Mann-Whitney U, n=10).
- `compare.py` writes results/after/compare.json (ratios, geomeans, scaling, memory).

## Results (run recorded for the post, sandbox/out/go-xsync-vs-syncmap)

sync.Map / xsync.Map time ratio, both from the after run (geomean of 9 conditions each,
min-max per condition); control = syncmap(before run) / syncmap(after run):

| keys / goroutines | speedup | (min-max) | control | (min-max) |
|---|---|---|---|---|
| int / 1 | 3.59 | 1.71-21.89 | 0.93 | 0.53-1.36 |
| int / 2 | 3.08 | 1.71-6.96 | 0.96 | 0.78-1.17 |
| string / 1 | 2.43 | 1.39-5.61 | 1.11 | 0.97-1.34 |
| string / 2 | 2.29 | 1.31-4.34 | 1.10 | 0.99-1.31 |
| all 36 | 2.80 | | 1.02 | |

- benchstat (after run, n=10 each): p=0.000 in all 36 rows; geomean 35.81n vs 12.80n (-64.26%).
- 1,000 entries only (6 conditions each): int 2.12x (1.71-3.08), string 1.66x (1.31-2.07).
  Article: 1.89x / 1.57x. 100,000 entries: int 7.13x, string 4.29x.
- Control within 0.78-1.08 at 16 and 1,000 entries; 0.53-1.36 at 100,000.
  int/100000/reads=100/1 goroutine sync.Map: 160.95 ns (before) vs 304.25 ns (after).
- Throughput gain 1 -> 2 goroutines (geomean of 6): xsync 2.05 / 1.85 / 1.36 at
  100 / 99 / 75% reads; sync.Map 2.52 / 1.91 / 1.46; RWMutex+map 0.26 / 0.98 / 0.83.
- 75% reads, 2 goroutines: mallocs/op sync.Map 0.376-0.384, xsync 0.125, RWMutex 0;
  heap B/op sync.Map 8.4-9.4 (int) / 9.2-10.4 (string), xsync 2.0 / 3.0.
- Live heap per map (after run medians): empty 48 vs 3008 B; string 16: 2113 vs 3392;
  string 1,000: 129591 vs 57963 (2.24); string 100,000: 13392296 vs 4687256 (2.86);
  int 1,000: 121693 vs 49963 (2.44); int 100,000: 12587310 vs 3887040 (3.24).
  RWMutex+map smallest except empty (80 B). min-max within 1% of the median everywhere.

## First run (discarded) and what it still tells

The first full run had a workload bug: Store vs Delete was chosen by the parity of the
same draw that decided read vs write, so at 99% reads the only write value (99) was odd
and every write was a Delete (the map drained; 99% looked faster than 100%). Fixed by a
separate draw (`r.next()&1`). 100%-read conditions and memfoot were unaffected, so they
serve as a cross-run check (raw output: run1-discarded.log). Run 1 vs run 2 (after side, medians):

- int/100000/100%/1 goroutine: sync.Map 122.35 vs 304.25 ns (before side 125.00 vs
  160.95); xsync 14.43 vs 13.90 ns; ratio 8.48 vs 21.89.
- string/1000/100%/2 goroutines: sync.Map 9.70 vs 9.18, xsync 4.41 vs 4.43 (2.20x vs 2.07x).
- memory: string 1,000 sync.Map 129478 vs 129591 B, xsync 57948 vs 57963 B.

## Caveats

- 2 CPUs only: the article's scaling claims (sync.Map plateau around 8 cores, xsync to 24)
  are not tested. sync.Map gains > 2x from 1 to 2 goroutines at 100,000 entries because the
  1-goroutine case is slow and unstable; cause not investigated.
- RWMutex+map at 100% reads drops to 0.26x with 2 goroutines (shared reader counter in
  RLock is the likely cause; not profiled).
- Own benchmark, not the article's (SYNC_MAP_COMPARISON.md in the xsync repo was not run).
  Not tested: Range, Compute/LoadOrCompute, skewed keys, short-lived maps, presizing.
- The measurement lock only serializes sandbox runs; other work on the host (video
  rendering) may have been running.
- Side check (sidecheck/allocs_test.go.txt: copy into bench/ as *_test.go, then
  `go test -run TestAllocs -v .`; single goroutine, testing.AllocsPerRun, 1,000 int keys, not part of
  steps.toml): Store on an existing key allocates 2 (sync.Map) / 1 (xsync); Delete and
  Load allocate 0. The ~3 per Store implied by the concurrent run for sync.Map is not
  explained.
