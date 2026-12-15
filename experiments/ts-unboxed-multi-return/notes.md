# ts-unboxed-multi-return: notes

Source item: "Multiple Return Values, Without Boxing" (jnkr.tech, HN 2026-12-14, fit 0.256).
The author's benchmark code and inputs: github.com/josephjunker/examples, `multiple-returns/`
@ `fc2098b5e94254dd3342f6b56ce35b33d615dc0a` (CC0). We copied `one-thousand-inputs.json`
into `data/` and re-typed the two unfold implementations and the two consumers.

## Security review

- Article and repo read before anything ran: a few dozen lines of TypeScript, no network
  access, no install scripts, no system access, CC0.
- Fetch phase only: `npm ci --ignore-scripts` of typescript 5.9.3, @types/node 24.10.1
  (+ undici-types 7.16.0), pinned by `package-lock.json`, used only for `tsc --noEmit`.
  Execution uses Node.js 24's built-in type stripping. Every step runs `--network none`.

## Question

The article says the boxed unfold is 1.29x slower than the unboxed one (Node 26.15.0) and
guesses (untested) that GC is the reason. Does it hold on Node 24 / arm64, is the gap
allocation + GC, and how does it change with input size?

## Setup

- before/unfold.mts: `unfoldBoxed` (callback returns `{ seed, result } | undefined`),
  `unfoldTuple` (returns `[seed, result] | undefined`).
- after/unfold.mts: `unfoldUnboxed` (callback calls `step(seed, result)` or `end()`).
- shared/bench.mts: one process = one (impl, workload, mode). 5 warm-up timings, 10
  measured. `gc()` before every timing (as the article). The produced arrays are kept until
  the timing ends (as the article keeps `results`).
- Workloads: `article` = the article's 1,000 inputs x 10 passes per timing; `1000`,
  `100000`, `10000000` = one unfold over 0..n step 1, repeated so a timing makes >= 2e6
  elements (2000, 20, 1 calls).
- Modes: `time` (nothing but performance.now()) and `gc` (v8.GCProfiler per timing: GC
  count, summed `cost` as pause, allocation estimate = used_heap growth + sum of
  (usedHeapSize before - after) over GCs). Separate processes because the profiler costs
  time per GC, and boxed has more GCs.
- shared/driver.mts: 10 rounds; in each round every workload x impl x mode once, in fresh
  processes, impl order rotated per round. Before side: boxed, tuple. After side: unboxed,
  boxed-control (the same boxed code, the control).
- shared/compare.mts: ratios of median-of-process-medians; output hash (FNV-1a of every
  value and array length) compared across all impls per workload.
- Node v24.24.0 (V8 13.6.233.17), linux/arm64 container on an Apple Silicon host, 2 CPUs,
  2 GB.

## Findings about the article's inputs

`shared/inputs.mts`: 514 of the 1,000 inputs have start > stop and step < 0; the consumer
`seed < input.stop ? step(...) : end()` ends at once for them, so they produce nothing.
Elements produced per pass: 1,127,543 (mean 1,127.5), not the mean 2,428.8 that the
article's `input-stats.mts` computes from (stop - start) / step. Same for both
implementations, so the comparison is still fair; only the per-call size differs.

## Results

Three whole runs of `digest term` (run 3 is the recorded one in sandbox/out). Time ratios are
of median-of-process-medians (10 processes, 10 measured timings each).

| workload | same run boxed-control/unboxed (r1/r2/r3) | cross run boxed/unboxed | control/boxed |
|---|---|---|---|
| article | 1.46 / 1.47 / 1.47 | 1.62 / 1.47 / 1.24 | 0.90 / 1.00 / 1.18 |
| 1000 | 1.41 / 1.41 / 1.40 | 1.64 / 1.40 / 1.15 | 0.86 / 1.01 / 1.21 |
| 100000 | 1.43 / 1.34 / 1.30 | 1.53 / 1.35 / 1.16 | 0.94 / 0.99 / 1.12 |
| 10000000 | 1.40 / 1.42 / 1.29 | 1.52 / 1.43 / 1.15 | 0.92 / 0.99 / 1.12 |

Run 3 (recorded), ms per timing, median (min-max over 10 processes):

| workload | boxed (Before) | tuple (Before) | unboxed (After) | boxed-control (After) |
|---|---|---|---|---|
| article | 74.70 (71.53-83.28) | 95.92 (89.64-123.87) | 60.35 (48.89-73.43) | 88.45 (73.76-112.72) |
| 1000 | 12.85 (12.26-15.92) | 15.33 (13.54-19.79) | 11.14 (8.26-12.69) | 15.58 (12.81-18.91) |
| 100000 | 15.14 (14.57-20.75) | 18.06 (16.87-21.16) | 13.04 (9.75-18.57) | 16.90 (13.19-24.33) |
| 10000000 | 89.24 (84.61-105.99) | 100.82 (92.31-117.54) | 77.28 (61.36-90.09) | 99.83 (88.35-121.97) |

Allocation (B/element) and GCs per timing, identical in all 3 runs (up to 0.1 B):
article 68.9-69.0 / 93.0 / 29.6 B, 26 / 36 / 13 GCs (boxed / tuple / unboxed);
1000: 69.0 / 92.8 / 29.2, 4 / 6 / 2; 100000: 67.6 / 91.5 / 27.8, 2 / 4 / 1;
10000000: 75.7 / 99.7 / 35.7, 15 / 22-23 / 4. GC events other than scavenges (run 3, per
timing over 100 timings): 10000000 boxed 4, boxed-control 4, tuple ~4.5, unboxed ~1;
article tuple 2; none elsewhere. Output hashes: 1 distinct per workload over all impls, 0 mismatches.

GC time (GCProfiler `cost`, gc-mode processes), boxed-control minus unboxed, article
workload: 6.52 / 7.22 / 7.46 ms per timing, against a time difference of 22.75 / 24.47 /
28.09 ms (time-mode processes). 10000000: 13.90 / 14.41 / 15.84 ms vs 24.40 / 25.96 / 22.54.

## Caveats

- Cross-side ratios are unreliable here: the same boxed code measured on the two sides moved
  0.86x-1.21x between runs (other agents were rendering/building on the same host; the
  measurement lock only serializes measurements). The post uses the same-run ratio.
- Absolute times moved a lot between runs (unboxed article median 49.02 / 52.45 / 60.35 ms).
- The box size (~40 B) matches a JSObject with 2 in-object fields, 8-byte words, no pointer
  compression, by arithmetic; V8's actual layout was not inspected.
- GC time explains only about 1/4-1/3 of the article-workload gap (more for 1e7); the rest was
  not measured (allocation work itself is a guess). Profiled and timed runs are different
  processes, so the subtraction is indicative only.
- Not tested: Node 26 (the article's), Bun/Deno, x86, inlining/escape analysis details, reusing
  one mutable box, misuse of continuations (calling step twice).
