# rust-ascii-validation: notes

Source item: "UTF-8 vs. ASCII validation in Rust" (gendx.dev, 2026-12-14; Lobsters
https://lobste.rs/s/bbdwwj/utf_8_vs_ascii_validation_rust, 9 points, 0 comments on
2026-12-15, fit 0.293). Handson triage: `data/handson/2026-12-15.json`.

## Security review

- Read the article itself before anything ran. It is a micro-benchmark of string
  validation functions on synthetic random bytes. No system we do not own is touched, no
  account, key, GPU or large download.
- The author's Codeberg code was not fetched. The five functions were written from the
  snippets quoted in the article (naive, branchless) plus our own NEON version; the
  harness is ours. The crate has no dependencies (Cargo.lock lists only itself), so there
  is no `[fetch]` phase and no step ever has network.
- Toolchain: the existing sandbox image (Rust 1.100.1 via rustup, Ubuntu 24.04, arm64).
  Nothing added.

## Question

The article (Intel i7-8550U, x86-64, fixed 1.8 GHz) says: a branchless OR-fold beats
`str::from_utf8()` at every input length (36 vs 19 GiB/s in L1), AVX2 pushes it further,
explicit SIMD reaches 70 GiB/s, and the early-exit loss of branchless only matters when
the bad byte is in the first few percent. Does the same ordering hold on a different
CPU architecture (arm64 / NEON), and what does stable Rust already give?

## Setup

- `crate/src/lib.rs`: `from_utf8` (std), `naive` (`iter().all(is_ascii)`), `branchless`
  (`fold(|a, b| a | b) & 0x80`), `neon` (4 x `vorrq_u8` over 64-byte chunks, `vmaxvq_u8`
  at the end; stable `core::arch::aarch64` because `std::simd` is nightly only), and
  `std_is_ascii` (`<[u8]>::is_ascii()` + `from_utf8_unchecked`).
- Input: random bytes with the top bit cleared (the article's `make_ascii_bytes`),
  xorshift64* with a fixed seed.
- Container: linux/arm64 on an Apple Silicon Mac (Docker Desktop VM), `--cpus 2`,
  `--memory 2g`, `--cap-drop=ALL`, `--network none`. `nproc` shows 15 (the quota limits
  CPU time, not the visible cores). The benchmark is single-threaded. CPU frequency is
  not fixed and the host CPU model is not visible inside the VM.

## AVX2 → NEON

The x86 lever "-C target-cpu=haswell enables AVX2 (32-byte registers)" has no arm64
counterpart here: NEON (16-byte registers) is part of the aarch64 baseline, and
`-C target-cpu=native` inside the VM only adds aes, crc, lse, sha2, sha3 (no SVE). Step
after-4 rebuilds with `-C target-cpu=native` and finds identical machine code for all 5
functions, so no separate "native" benchmark was run. Step after-3 shows the default
build already auto-vectorizes `branchless` into 2 x 16-byte `orr` per iteration (32 B),
and the explicit NEON version into 4 x 16-byte `orr` (64 B).

## Method

- `bench sweep`: 13 sizes, 16 B .. 16 MiB. For each (function, size): calibrate an
  iteration count so one run lasts >= 10 ms (this is also the warm-up), then 21 runs;
  functions interleaved within each round. `black_box` on input and result. Report median,
  min, max of the 21 runs (GiB/s and ns per call).
- `bench early`: 64 KiB input with one 0xFF byte at 0%, 0.1%, 1%, 2%, 5%, 10%, 25%, 50%,
  last byte, or none. Same 21-run scheme, microseconds per call. The answer is asserted.
- `check`: 1,000,000 random inputs (40% ASCII, 30% one high byte, 15% with "é", 15%
  random bytes; lengths 0..256, 1 in 10 up to 4096) compared with `<[u8]>::is_ascii()`.
- Control: `from_utf8` is measured in both the Before and the After run. It is the same
  machine code, so its difference shows how much a number moves between runs.
- Whole-run repeats: `repeat.py 2` runs the full sweep and early benchmarks two more
  times under the same lock and flags (results in sandbox/out/.../repeats/).

## Results (main run, `digest term`, sandbox/out/rust-ascii-validation/)

GiB/s, median (min-max) of 21 runs:

| size | from_utf8 (Before) | naive | from_utf8 (After) | branchless | neon | std_is_ascii |
|---|---|---|---|---|---|---|
| 16 B | 4.9 (4.4-5.5) | 4.8 (4.5-5.0) | 4.9 (4.2-6.2) | 8.4 (7.9-9.0) | 7.5 (6.8-8.6) | 10.5 (9.5-11.5) |
| 64 B | 14.6 (13.0-15.2) | 5.6 (5.3-6.4) | 15.4 (14.2-17.0) | 29.5 (26.2-33.0) | 43.3 (39.1-49.3) | 33.2 (27.9-41.8) |
| 1 KiB | 38.7 (37.2-42.0) | 5.8 (5.4-6.1) | 39.6 (36.8-44.1) | 78.5 (72.7-84.0) | 128.4 (110.6-140.6) | 121.5 (110.9-134.9) |
| 4 KiB | 38.2 (35.6-40.7) | 6.0 (5.5-6.5) | 37.4 (35.4-41.5) | 70.8 (66.9-79.0) | 115.3 (100.8-127.0) | 126.7 (113.0-136.1) |
| 64 KiB | 48.0 (42.3-51.0) | 6.3 (5.7-6.9) | 43.0 (37.5-46.3) | 52.1 (47.3-61.7) | 100.1 (86.9-108.0) | 118.2 (108.2-126.0) |
| 1 MiB | 43.5 (38.6-48.2) | 5.9 (3.3-6.8) | 38.6 (34.0-44.4) | 49.7 (46.2-60.3) | 79.1 (64.5-87.9) | 80.8 (69.5-85.2) |
| 16 MiB | 39.7 (35.5-47.1) | 5.9 (5.7-6.3) | 37.2 (31.7-43.0) | 41.4 (37.3-50.6) | 48.1 (40.5-63.6) | 51.8 (44.0-61.6) |

- Control: from_utf8 Before vs After medians differ by -12% .. +5% across the 13 sizes.
- branchless / from_utf8 (After run, medians): 1.11x (16 MiB) .. 2.00x (32 B); above 1 at
  all 13 sizes, but the min-max ranges overlap at 256 KiB and 16 MiB.
- 64 KiB early exit (After run, µs median): naive 0.00 at 0% .. 0.90 at 10% .. 2.20 at
  25% .. 8.86 none; from_utf8 0.14 at 10%, 0.62 at 50%, 1.18 none; branchless 1.04-1.19
  flat; neon 0.54-0.62 flat. branchless beats naive from 25% on (crossover between 10%
  and 25%); it beats from_utf8 only when the byte is last or absent (1.05 vs 1.19 last).
  neon beats from_utf8 from 50% on.
- check: 0 mismatches for naive, branchless, neon, std_is_ascii; from_utf8 accepts
  148,953 inputs that are valid UTF-8 but not ASCII (by design).

## Whole-run repeats (repeat.py 2, sandbox/out/rust-ascii-validation/repeats/)

- Both repeats were faster than the main run for every function: +1.5% .. +26.5% (median
  +10%) and +6.3% .. +28.6% (median +13%) over the 65 (function, size) medians.
- branchless / from_utf8: 1.11-1.91x and 1.10-1.98x, above 1 at all 13 sizes both times.
- Peaks: neon 139.6 / 145.0 GiB/s (1 KiB); std_is_ascii 142.4 (64 KiB) / 151.6 (16 KiB);
  branchless 84.3 / 88.1 (1 KiB).
- Early exit crossovers identical in all three runs (branchless beats from_utf8 only at
  last byte / none; neon from 50%).
- The repeats also ran std_is_ascii in the early-exit test: 0.04 / 0.05 µs at 10%,
  0.43 / 0.44 µs with no bad byte, fastest at every position (it checks for an exit once
  per 64-byte NEON block).

## Caveats

- One machine, inside a VM, unfixed frequency, unknown P/E core. Absolute GiB/s are not
  comparable with the article's 1.8 GHz numbers.
- Data is hot in cache in every run (same buffer again and again), as in the article.
- x86 / AVX2 was not tested (no x86 machine); rayon/paralight multithreading and
  std::simd (nightly) were not tested.
- The ns per call for short inputs include the indirect call through a function pointer.
