# detest-go-race-exploration: notes

Source item: "k1LoW/detest: In-Process Deterministic Simulation Testing for Go Applications,
based on Stateless Model Checking (SMC)" (GitHub repository, shared on X on 2026-12-14,
picked for the 2026-12-15 hands-on triage). The README claims detest explores every
interleaving of operations that cross its boundaries (database/sql, http.RoundTripper,
an injected mutex, its queue) within bounds, inside a testing/synctest bubble, prints the
violating schedule as DETEST_REPLAY=..., and replays it exactly. Its own example is two
buyers reserving the last item (oversell at Read Committed).

## Security review (before any fetch)

- A testing library run against our own ~100 lines of Go; touches no external system.
  The in-memory PostgreSQL is a simulation inside the test process.
- Source read at tag v0.14.0 (ba2524a, 2026-12-02; latest tag at the time, HEAD was 43
  commits later). The root package imports net/http only for its in-process
  RoundTripper; no os/exec, no dialing. testcontainers is in detest's go.mod but only its
  own tests import it; our build does not.
- db/postgres parses SQL with libpg_query compiled to WebAssembly
  (github.com/wasilibs/go-pgquery v0.0.0-20260915022521-81f99195012b embeds a 2.4 MB
  wasm module, run by the pure-Go wazero runtime with no host access). It is a prebuilt
  artifact, but it is part of the pinned module zip (go.sum hash, `go mod verify`),
  not something fetched at install or run time, and it runs inside the wasm sandbox in
  a --network none container. Accepted and stated in the post.
- Download: ~32 MB of module zips (cache/download), 90 modules in the graph; no account,
  key, GPU or device. Network only in `[fetch]` (`go mod download && go mod verify`); all
  steps run with --network none, GOPROXY=off.
- The README recommends driving detest through an AI-agent skill (`gh skill install`);
  we did not install or run the skill, only the Go API it writes tests with.

## Question

For a check-then-act race (two buyers, one item), how often does the usual concurrent
test (two goroutines released together, `go test -race`, repeated) catch it, compared
with detest's exploration; how long does each take; can the failure be reproduced; and
does detest stay quiet on the fixed version?

## Setup

- `shop/stock.go`: an in-memory stock behind a `sync.Locker`. `ReserveRacy` reads under
  the lock, unlocks, then writes n-1 under the lock again (every access locked, so -race
  has nothing to report); `ReserveLocked` holds the lock from check to write.
- `shop/sqlstock.go`: the README's database version: `ReserveSQL` (SELECT, then UPDATE n-1
  in one transaction) and `ReserveSQLForUpdate` (SELECT ... FOR UPDATE).
- Before (`plain_test.go`, built with -race): per trial a fresh stock of 1, two goroutines
  released by closing one channel, each reserves once; oversold = both succeeded.
  Sanity per trial: 1 or 2 successes and 0 left, else t.Fatalf.
- After (`detest_test.go`, tag `detest`): the same Stock code with `s.Mutex("stock")`
  injected; two `s.Manual` buyers; AtQuiescence: >1 reservation is the violation
  (0 reservations or stock != 0 is reported as "harness broken" and measure.py exits).
  `detestsql_test.go` (tag `detestsql`): the SQL version on `postgres.New()`.
  Separate binaries so the mutex binary does not link db/postgres (whose wasm parser
  warm-up runs at the start of every Explore when linked).
- `TestSequential` (both sides): one caller after another gets exactly one item.
- Go 1.27.5 linux/arm64, 2 CPUs, 2 GB, detest v0.14.0, default options (DepthFirst,
  EagerStart on).

## Method (`measure.py`, every launch a fresh process)

- Before: 10 launches x 1,000 trials and 10 x 100,000 trials, buggy and fixed (control);
  100 launches x 1 trial of the buggy version ("rerun the same test").
- After: 20 launches each of mutex-racy, mutex-locked, sql-racy, sql-forupdate; then the
  first printed DETEST_REPLAY run 100 times per racy scenario (reproduced = the
  violation text is printed and the exit code is non-zero).
- Times are measured inside the test around the trial loop / around detest.Explore
  (process start not included). Median and min-max.

## Results

From sandbox/out/detest-go-race-exploration/shop/results/after/summary.json (run recorded
for the post, under the measurement lock):

| condition | detected | time per launch, ms (median, min-max) |
|---|---|---|
| before racy, 1,000 trials x 10 | 2 oversold / 10,000 trials; 2/10 launches | 6.59 (5.66-7.80) |
| before racy, 100,000 trials x 10 | 224 / 1,000,000 (0.0224%); 10/10 launches; 21 per launch (17-36) | 733.92 (694.16-760.83) |
| before racy, first oversell in a 100k launch | trial 2077.5 (740-17207) | 13.57 (4.72-103.67) |
| before locked (control), 1,000 x 10 and 100,000 x 10 | 0 / 1,010,000 | 5.68 / 671.21 |
| before rerun racy, 1 trial x 100 launches | 0 / 100 | |
| before DATA RACE reports (40 launches) | 0 | |
| after mutex racy x 20 | 20/20, always run 2, DETEST_REPLAY=0,1,0 | 0.16 (0.13-0.51) |
| after mutex locked x 20 | 0/20, 2 runs, complete=true | 0.09 (0.06-0.20) |
| after sql racy x 20 | 20/20, always run 3, DETEST_REPLAY=0,0,0,1,1,0 | 630.29 (609.79-696.21) |
| after sql forupdate x 20 | 0/20, 24 runs, complete=true | 588.00 (567.31-664.29) |
| after replay x 100 | mutex 100/100, sql 100/100 | |

- A dev run before the recorded one (not under the measurement lock, discarded) gave
  racy-1000 0/10 launches and racy-100000 247 / 1,000,000; detest results identical.
- SQL times are dominated by the pg_query wasm warm-up that `detest.Explore` runs when
  db/postgres is linked: in the dev build that linked both tests into one binary, the
  mutex exploration also took ~0.7 s (692-698 ms); split into its own binary it takes
  well under 1 ms. The warm-up alone was not timed.

## Caveats

- The race is tiny and in-memory; real code with I/O between check and write has a wider
  window, so a stress test would catch it more often. The Before numbers are for this
  code on this machine, not a general detection rate.
- The race detector is not meant for this kind of bug (no unsynchronised memory access);
  the point is only that -race being green says nothing about it.
- No real PostgreSQL was run; the SQL version has no Before. The FOR UPDATE fix being
  correct is detest's simulation of Read Committed, not a check against a server.
- detest only sees races through its boundaries; shared Go memory outside its mutexes is
  not explored (the README says so).
- 2 processes x 1 operation each is the smallest scenario; state-space growth with more
  buyers/steps was not measured.
