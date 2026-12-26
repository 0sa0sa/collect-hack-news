# glibc cbrt is not monotonic: glibc 2.39 vs CORE-MATH

Source: https://nick-black.com/dankwiki/index.php/Glibc_cbrt_is_not_monotonic
(Lobsters https://lobste.rs/s/h30ad1/glibc_cbrt_is_not_monotonic, HN https://news.ycombinator.com/item?id=51058956)

## Question

The article shows one pair of adjacent doubles, d1 = 3812728.8723485488 and d2 =
3812728.8723485493, where glibc's `cbrt(d1) > cbrt(d2)`. It gives no glibc version,
no count, and no measurement of the correctly rounded CORE-MATH replacement that
glibc's release notes for 2.45 announce. Questions:

1. Does the pair reproduce on the glibc a current distribution ships (Ubuntu 24.04, glibc 2.39)?
2. Is it a rare corner or common? Count reversed adjacent pairs over a large scan.
3. How far from the true cube root is glibc's cbrt (MPFR at 200 bits as reference)?
   A Lobsters comment calls it "faithfully rounded" (error < 1 ulp): is it?
4. Does CORE-MATH's cbrt (correctly rounded, so monotonic by construction) cost speed?
5. Single precision: does glibc 2.39's cbrtf (pre-CORE-MATH; glibc 2.41 replaced it) keep order over all 2^31 non-negative floats?

## Setup

- Docker sandbox (`digest-sandbox`, Ubuntu 24.04 arm64, `--cap-drop=ALL`, 2 CPUs, 2 GB), `uv run digest term glibc-cbrt-monotonic`.
- Network only in `[fetch]` (fetch.sh); all steps run with `--network none`.
- Before: glibc 2.39-0ubuntu8.13 libm `cbrt` / `cbrtf` (dynamically linked, `U cbrt@GLIBC_2.17`).
- After: CORE-MATH `cbrt` / `cbrtf`, statically compiled into the harness as `cr_cbrt` / `cr_cbrtf`.
- Same harness `src/cbrtlab.c`, gcc 13.3.0 `-O2`, function called through a volatile pointer on both sides; same seeds and inputs.
- Reference: MPFR 4.2.1 (runtime already in the image; headers from Ubuntu's
  `libmpfr-dev 4.2.1-1build1.1` / `libgmp-dev 2:6.3.0+dfsg-2ubuntu6.1` arm64 .debs, SHA256 from the
  noble-updates Packages index, unpacked with `dpkg-deb -x`, nothing installed).

### Where CORE-MATH came from (deviation from plan)

The plan was INRIA's repository (gitlab.inria.fr/core-math/core-math) pinned to a commit.
On 2026-12-27 from 07:26 to 08:03 JST every request to gitlab.inria.fr (git, web, API)
returned a "Serveur occupé / Busy server" page (20 tries, 90 s apart). Software Heritage
refused automated access (403). So this run takes the same CORE-MATH files as imported
into glibc's own git (sourceware.org), pinned to glibc commit
`6855b7cdf22739896170a12e45f6d5c723ebe876`, SHA256-checked:

- `sysdeps/ieee754/dbl-64/s_cbrt.c`: "copied from the CORE-MATH project (file src/binary64/cbrt/cbrt.c, revision 2863c7f2)"
- `sysdeps/ieee754/flt-32/s_cbrtf.c`: "copied from ... src/binary32/cbrt/cbrtf.c, revision f7c7408d"

They include four glibc-internal headers; `shim/` provides minimal stand-ins
(`asuint64`, `asdouble`, masks, `get_rounding_mode` = `fegetround`). The files are
exactly what glibc master (and, per the release notes, 2.45) ships for cbrt. fetch.sh
also has the `SOURCE=inria CORE_MATH_COMMIT=<sha>` path for a rerun once INRIA answers.

## Method

- `sanity`: special values, exact cubes (reported, not required), every result within
  4 ulp of MPFR on 100,000 random inputs (fails loudly otherwise), the article's pair
  checked to be adjacent doubles. Expect `SANITY OK`.
- `trace`: f on the 41 doubles d1-20 .. d1+20, plus MPFR's value.
- `mono core`: 1,024 random runs of 2^20 consecutive doubles in [1, 8) (one full period:
  both implementations reduce x to [1, 8) by exponent / 3, and cbrt(8x) = 2 cbrt(x))
  plus one run centred on d1: 1,074,790,400 adjacent pairs. Counts pairs with
  f(next) < f(x). Workload check: pair count exact and > 10 % ties.
- `mono wide`: 1,025 runs of 65,536 from random exponents over all positive doubles (subnormals included).
- `ulp`: 4,000,000 uniform bit patterns in [1, 8) + 1,000,000 over all exponents;
  error = |f(x) - cbrt_200bit(x)| / ulp(correctly rounded result); "correctly rounded"
  = equal to MPFR's 53-bit round-to-nearest cbrt.
- `bench`: 4,096 inputs (mantissa in [1, 8), exponent -30..30), loop of 10M calls summed,
  warm-up then 21 runs; identity function through the same pointer as a control.
  `repeat.py`: 7 whole-process rounds alternating glibc / CORE-MATH (order flipped every round).
- `f32`: every float bit pattern 0x00000001 .. 0x7f7fffff (2,139,095,039 values):
  reversed adjacent pairs, and exact correct-rounding check with 128-bit integers
  (lo^3 < x < hi^3 with lo/hi the midpoints to the neighbouring floats). The
  checker self-tests on exact cubes; CORE-MATH's cbrtf passing all 2.1 billion
  is a second check of the checker.

## Results (sandbox/out/glibc-cbrt-monotonic/)

| measure | glibc 2.39 | CORE-MATH | file |
|---|---|---|---|
| article pair d1 < d2 | cbrt(d1) = 156.22312024659539 > cbrt(d2) = 156.22312024659536 | 156.22312024659536 <= 156.22312024659539 | run.json before-3 / after-3 |
| reversals in 41 doubles around d1 | 3 | 0 | {before,after}/results/trace.json |
| reversed pairs, [1, 8) | 152,292,410 / 1,074,790,400 (14.17 %) | 0 / 1,074,790,400 | */results/mono-core.json |
| reversed pairs, all exponents | 9,423,485 / 67,174,400 | 0 / 67,174,400 | */results/mono-wide.json |
| not correctly rounded, [1, 8) | 1,985,987 / 4,000,000 (49.6497 %) | 0 | */results/ulp.json |
| not correctly rounded, all exponents | 547,417 / 1,000,000 (54.7417 %) | 0 | */results/ulp.json |
| error > 1 ulp, [1, 8) | 707,609 / 4,000,000 | 0 | */results/ulp.json |
| max error | 3.2924 ulp (core), 3.2089 (wide) | 0.5000 | */results/ulp.json |
| mean error | 0.5901 ulp | 0.2501 ulp | */results/ulp.json |
| exact cubes returned exactly (27, -8, 1, 1000, 2^-1074, 0.125) | 3 of 6 (cbrt(27) = 3.0000000000000004) | 6 of 6 | run.json before-3 / after-3 |
| ns/call, 7 whole runs | median 4.214 (4.132-4.359) | median 3.806 (3.775-3.837) | after/results/repeat.json |
| ratio glibc / CORE-MATH per round | median 1.10x (1.08-1.15) | | after/results/repeat.json |
| identity control ns/call | 0.763 (before run) | 0.809 (after run) | */results/bench.json |
| cbrtf reversed pairs, all floats | 344,980 / 2,139,095,039 | 0 | */results/f32.json |
| cbrtf not correctly rounded | 226,746,081 (10.6001 %) | 0 | */results/f32.json |

## Caveats

- One machine (arm64 Linux in Docker, 2 CPUs), one compiler, -O2. Other
  agents' video rendering ran in parallel; the measurement lock keeps other
  measurements out, not other load. The single-process bench of the CORE-MATH side
  had one outlier run (11.581 ns, max of 21); the 7 alternating whole runs are the
  number to use. Earlier runs during development (not kept) ranged from CORE-MATH
  slightly slower to clearly faster; the reliable claim is "not slower, about 10 %
  faster in this run", not a precise speed-up.
- Throughput with independent inputs only; latency (dependent chain) not measured.
  glibc is called through the PLT of a shared library, CORE-MATH is in the same
  binary: part of the difference may be call overhead, not the algorithm.
- The mono scan samples 1.07 billion of the ~6.8 x 10^15 doubles in [1, 8), not all.
  The count is a rate estimate; zero for CORE-MATH follows from correct rounding,
  which the scan and the 5 M MPFR checks agree with but do not prove.
- Negative inputs not scanned (both implementations are odd functions by construction).
- Only round-to-nearest tested.
- glibc 2.41+ already ships CORE-MATH cbrtf; the cbrtf numbers describe 2.39 (Ubuntu 24.04 LTS), not current glibc.
- CORE-MATH came via glibc's git, not INRIA's (see above).
