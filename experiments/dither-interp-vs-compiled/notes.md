# dither-interp-vs-compiled

## Question

Dither (https://dither-lang.netlify.app/, source https://github.com/LingDong-/dither-lang) says
"use interpreted mode for fast iteration, and compile your code when you're done for fast execution".
How large is that gap for CPU-only creative-coding work, and how close does compiled Dither get to the
same program written by hand in C and in JavaScript? Do all of them compute exactly the same result?

## Setup

- Dither at commit bc41eb0a2948fa5b6790639b65f07f9a50130883 (2026-11-01), cloned in `[fetch]` (the only
  networked phase). Everything else runs with `--network none` in the digest sandbox
  (Ubuntu 24.04 aarch64, gcc 13.3.0, Node v24.24.0; 2 CPUs, 2 GB).
- Security review before fetching: the repo is a compiler (Node, `src/parser.js`, `to_c.js`, `to_js.js`)
  plus a VM in C (`src/interp.c`, `run.c`). `build.sh` runs `third_party/pull.sh`, which curls pinned
  stb/miniaudio/mingw headers; we never run it (io and list need none of them). We did not use the
  release binaries, `pkg`, `npm install`, the editor, or `make cmdline` (it calls sudo). The VM's
  `--tcp` REPL mode opens a socket; we never pass it. No telemetry or downloads on the measured path.
- Build (tools/build_dither.sh): `make config.env build/config.h`, `make std_one src=io|list`,
  `gcc -O3 src/run.c -lm -o build/vm`, all with `-fsigned-char` (see Findings 1).
- Drivers: `node editor/cmdline/index.js -t vm|c|js -o out file.dh` (the CLI behind the release binary,
  run straight from source). Generated C is compiled like the CLI does on Linux (tools/dc.sh) plus
  `-fsigned-char -ffp-contract=off`.

## Programs (progs/)

| program | work | Dither / C / JS |
|---|---|---|
| mandel | 400x300 Mandelbrot, f64, max 400 iterations, checksum of every pixel's count | mandel.dh / .c / .js |
| particles | 160 bodies, 2D gravity (force ~ 1/r, softened), 150 steps, walls; checksum of positions x 1e6 | particles.dh / .c / .js |
| life | Game of Life, 128x128 torus, 100 generations, integer only | life.dh / .c / .js |
| empty | prints one line: start-up control | empty.dh / .c / .js |

Only + - * / and comparisons on f64 (no sin/sqrt/pow, which may differ between libm and V8), literals
exactly representable, same operation order in every version. Expected result lines are fixed in
progs/expected.txt; bench.py exits 1 if any run prints anything else.

## Method

- compile.py: each backend builds each program 3 times; median of the whole command (Node start-up
  included) and output size.
- bench.py: 1 warm-up + 10 timed runs per program and implementation, implementations interleaved
  within a side; wall time of the whole process (start-up included).
- Before side = Dither VM. After side = Dither->C, Dither->JS, hand C, hand JS, and hand C without
  `-ffp-contract=off` (control: does FMA contraction change the checksums?).
- `digest term` holds the machine-wide measurement lock, so other experiments did not run at the same time.

## Results (sandbox/out/dither-interp-vs-compiled/results/after/summary.json)

Median ms (min-max) of 10 runs:

| | Dither VM | Dither->JS | Dither->C | hand JS | hand C |
|---|---|---|---|---|---|
| empty | 0.5 | 12.1 | 0.7 | 11.6 | 0.8 |
| mandel | 5982.9 (5961.6-6238.9) | 2616.1 (2460.8-2695.9) | 27.2 (26.3-28.4) | 41.5 (38.7-44.9) | 27.5 (25.9-29.0) |
| particles | 4143.3 (4102.4-4243.6) | 991.7 (946.9-1031.0) | 4.2 (4.1-4.4) | 30.8 (26.6-38.3) | 3.2 (3.0-3.4) |
| life | 2829.2 (2760.0-2879.1) | 707.2 (677.9-742.6) | 4.8 (4.6-6.0) | 24.3 (23.6-27.3) | 4.3 (4.0-4.9) |

VM / Dither->C: mandel 220.1x, particles 974.9x, life 595.6x.
VM / Dither->JS: 2.29x, 4.18x, 4.0x. Dither->C / hand C: 0.99, 1.31, 1.11. Dither->JS / hand JS: 63.0, 32.2, 29.2.

Build (median of 3, mandel / life): Dither->IR 35 / 52 ms; Dither->JS 35 / 60 ms; Dither->C->gcc 218 / 286 ms
(of which gcc 180 / 227 ms; generated C 991 / 1161 lines); hand C gcc 20 / 26 ms.

All 6 implementations printed identical lines for all 4 programs in all 11 runs each (including the
`-ffp-contract` control).

## Findings

1. On arm64 Linux the VM built as the Makefile does segfaults on any program (exit 139): `char c;
   while ((c=fgetc(fd))!=EOF)` in src/interp.c (3 places) never sees EOF because `char` is unsigned on
   aarch64. `-fsigned-char` fixes it. Not checked on x86_64 or macOS (where `char` is signed).
2. `list.make` exists in the VM (std/list/dynamic.c) and JS (static.js) but not in std/list/static.c,
   so the C backend fails to link (`undefined reference to list__make`). life.dh builds its lists with
   push instead.
3. Generated JS: every function is `async` and called with `await`, control flow is a `while/switch`
   goto emulation, numeric casts allocate typed arrays (`new $typed_cons.f64([4])[0]`). Plausible causes
   of the 29-63x gap to hand JS; not profiled.

## Caveats

- One machine (Apple silicon host, Docker aarch64 VM, 2 CPUs). x86_64 not tested.
- Whole-process wall time: for C (3-5 ms on particles/life) start-up (~0.7 ms, see empty) is a visible share.
- Node numbers include V8 start-up (~12 ms) and JIT warm-up inside each run.
- Small programs written by us, not the author's sketches; graphics (drw, GPU shaders) not tested; the
  browser build (`-t html`) not run.
- "Time to first frame" from the triage plan was replaced by the empty-program start-up control:
  no window/GPU in the sandbox.
