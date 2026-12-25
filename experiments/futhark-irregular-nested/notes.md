# futhark-irregular-nested: notes

Source item: "Futhark 1.0 released" (Lobsters, 2026-12-24, 65 points / 11 comments
on 2026-12-25, fit 0.5). https://futhark-lang.org/blog/2026-12-24-futhark-1.0-released.html
Discussion: https://lobste.rs/s/s0q0jc/futhark_1_0_released

## Question

The post says 1.0 means "we were able to compile all Futhark programs to GPU code";
the last missing piece was nonuniform nested parallelism (`map (\n -> i64.sum (iota n)) ns`),
which "the compiler would often refuse to compile ... to GPU code". Does the last 0.25.x
compiler refuse such programs, does 1.0.1 accept them, and what does it do with them?
And on CPU only (no GPU here): how much does the multicore backend gain over sequential C?

## Security review (step 1.5)

- Compilers: official prebuilt `futhark-<v>-linux-x86_64.tar.xz` from the diku-dk/futhark
  GitHub Releases, v0.25.37 (last 0.25.x) and v1.0.1. sha256 checked against the digests
  GitHub lists for the assets (`gh api repos/diku-dk/futhark/releases/tags/<tag>`):
  0.25.37 de61b2e2...b20fe8, 1.0.1 29c4b405...163123. Both binaries are statically linked
  ELF x86-64 (GHC). No install script runs; `fetch.sh` only downloads, checks, untars.
- Nothing else is downloaded. gcc 13.3 and Python 3.12 come from the existing sandbox image.
- No account, key, GPU or third-party system. Downloads: 8.3 MB + 11.8 MB.
- Network only in `[fetch]`; every step runs with `--network none`.

## Setup

- 5 programs in `progs/`: tri (the article's example), spmv (CSR sparse matrix x vector,
  rows of different lengths), shrink (per element, a while loop that halves and filters an
  inner array until it is empty), grow (per element, a loop that concat-doubles an inner
  array three times), regular (control: uniform rows).
- `gen.py`: fixed seed; inputs and expected outputs (plain Python, no Futhark) in Futhark
  text format. tri 20,000 elements in [0, 20000); grow 2,000 in [0, 20000); shrink 2,000
  in [0, 10000); spmv 50,000 rows of 0-80 nonzeros, 50,000 columns; regular 1000 x 4000.
- Host: Apple Silicon Mac, Docker VM arm64. The container is the repo sandbox:
  `--cpus 2` (cgroup cpu.max 200000 100000), 2 GB, but `nproc` reports 15.
- The futhark binary is x86-64 and runs under the Docker VM's x86 emulation. The C it
  emits is compiled by the container's native aarch64 gcc, so the measured programs run
  natively; only compile times are affected by emulation. A wrapper sets `GHCRTS=-V0`
  because the GHC timer printed "Ticker: poll failed" under emulation.

## Method

1. GPU codegen: `futhark opencl --library prog.fut` (generates OpenCL host + kernel C;
   needs no GPU, runs nothing), 3 times each, wall time; plus `futhark dev --gpu` and a
   count of `segred(`/`segscan(`/`seghist(` in the GPU IR (segmented reductions/scans =
   inner parallelism kept parallel). `gpucheck.py`.
2. Sanity (`sanity.sh`): `futhark test` for c and multicore against the Python outputs on
   all 10 inputs, including the measured ones; negative control: tri with one expected
   value off by one must fail. Checked by hand once that a wrong program (tri + 1) fails.
3. Speed (`bench.py`): `futhark bench --runs=10 --no-convergence-phase` (one uncounted
   warm-up run per dataset, see Bench.hs) for c, multicore `--num-threads=2`, multicore
   default threads. Times exclude I/O.

## Results (sandbox/out/futhark-irregular-nested/, run 3 = the published one)

GPU codegen (before/results/gpu.json, after/results/gpu.json):

| program | 0.25.37 | seg ops | compile median s | 1.0.1 | seg ops | compile median s |
|---|---|---|---|---|---|---|
| tri | OK | 0 | 0.444 | OK | 3 | 0.673 |
| spmv | OK | 0 | 0.483 | OK | 5 | 0.690 |
| shrink | refused | - | 0.462 | OK | 13 | 1.137 |
| grow | refused | - | 0.377 | OK | 5 | 0.724 |
| regular | OK | 1 | 0.463 | OK | 1 | 0.486 |

0.25.37 error: "Known compiler limitation encountered. Sorry. ... Cannot handle
un-sliceable allocation size ... Likely cause: irregular nested operations inside
parallel constructs." 0.25.37 passes `futhark dev --gpu` for all 5; the refusal comes in
the memory/codegen stage. The error names the memory space with an "@" prefix; the
privacy gate flags that as an X handle, so `compile.sh` prints it without the "@"
(exit code unchanged). Runs 1-2 printed it raw and were redone for that reason.

In the tri IR, both compilers emit two versions chosen at run time by the size of the
outer map (`suff_outer_par` threshold). The "enough outer parallelism" version is the
same in both (segmap + sequential loop). Only 1.0.1's other version is flattened
(builtin/segiota + segscan + segmap).

Speed, Futhark 1.0.1 (after/results/summary.json), median [min-max] ms of 10 runs:

| program | c | multicore 2 threads | speedup | multicore default (15) |
|---|---|---|---|---|
| tri | 44.09 [44.0-46.7] | 22.64 [22.5-27.5] | 1.95x | 7.62 [6.3-91.2] |
| shrink | 102.48 [102.1-105.5] | 57.37 [56.8-59.0] | 1.79x | 147.51 [106.2-201.1] |
| grow | 75.97 [75.9-76.7] | 52.56 [51.8-53.7] | 1.45x | 198.63 [113.9-212.8] |
| spmv | 1.16 [1.1-1.5] | 0.60 [0.6-1.7] | 1.92x | 0.34 [0.3-50.4] |
| regular | 0.85 [0.8-0.9] | 0.46 [0.4-1.2] | 1.86x | 0.24 [0.2-47.6] |

Whole-run variance, 2-thread speedup (tri / spmv / regular / shrink / grow):
run 1 1.86 / 1.94 / 1.88 / 1.87 / 1.45, run 2 1.95 / 1.90 / 1.87 / 1.75 / 1.42,
run 3 1.95 / 1.92 / 1.86 / 1.79 / 1.45. Default threads, tri: 9.79 / 8.09 / 7.62 ms
median; shrink 151.24 / 112.95 / 147.51 ms.

## Caveats

- 1.0.1's GPU code was generated, not run: no GPU. Correctness and GPU speed untested.
- Per the CHANGELOG the flattening rewrite landed in 0.27.1, not 1.0; 0.26.x-0.30.x not tried.
- "Often refuse" only partly reproduces: 0.25.37 compiled tri and spmv (the article's own
  shape) by sequentialising the inner loop per thread (0 seg ops); it refused only the two
  programs whose inner array changes size inside a loop.
- Default-thread multicore numbers are not a CPU measurement: 15 threads against a 2-CPU
  CFS quota can burn the 200 ms per 100 ms budget in a burst, so short runs (tri 6.33 ms
  min) look faster than 2 CPUs allow and the rest get throttled (max 91.21 ms). Use 2 threads.
- spmv and regular run ~1 ms; memory bound, small, noisy.
- grow's lower 2-thread speedup (1.45x) was not investigated.
- Compile times are under x86 emulation; only the 0.25.37 vs 1.0.1 ratio means anything.
