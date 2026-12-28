# moonotype-lua-font: notes

Source item: "Moonotype, a font that runs Lua" (https://moonotype.jross.dev/), Lobsters 2026-12-28
(https://lobste.rs/s/ggkpun/moonotype_font_runs_lua), also HN item 51058779 on 2026-12-27. Repository
https://github.com/Cherry/moonotype, release v1.7.0 (commit 46c1486d, published 2026-12-27). The README gives a fuel
table (HarfBuzz 15.0 vs Chromium main) and many stated limits; the page gives the same limits in short.

## Security review (before anything ran)

- Read the page and the README. The only things fetched are a static font (OFL 1.1, letters from JetBrains Mono), its
  licence, and sources/wheels of well-known projects. No account, no key, no third-party system touched.
- Font: GitHub release asset `moonotype.ttf` v1.7.0, 5,920,500 bytes, SHA-256 640049b2...8d09, and `moonotype.woff2`,
  455,820 bytes, e041144a...7675 (both equal to GitHub's own asset digests). Stored in `/work/cache/font/` on its own.
  It is read as data by HarfBuzz / Chromium; nothing in it is executed by the OS. Tables: COLR v0, CPAL (2 palettes),
  GDEF, GPOS (2 lookups, curs), GSUB (5,638 lookups, calt only), glyf; 56,848 glyphs; post format 3 (no glyph names).
- Lua 5.4.9: lua.org source tarball, SHA-256 as published on lua.org/ftp. Built with `make posix` offline.
- HarfBuzz 15.0.0: C++ sources from the uharfbuzz 0.57.0 sdist on PyPI (SHA-256 pinned); only `harfbuzz/src` is
  compiled with g++, no setup.py runs. uharfbuzz 0.57.0 and fontTools 4.69.1: official PyPI wheels, hash-pinned,
  installed offline with --require-hashes.
- Chromium 145.0.7632.0 is the one in the sandbox image (Playwright 1.58). The page and the font are inlined (data URL);
  nothing is fetched by the browser.
- `[fetch]` is the only phase with network. Every step runs with `--network none`.

## Question

1. Do the README's 7 one-line programs print what real Lua prints, when the font is shaped by HarfBuzz and by Chromium?
2. How much fuel (line length) does a program need as its work grows, in HarfBuzz 15.0.0 and in Chromium 145, and is
   fuel really HarfBuzz's operation budget (not its buffer length cap)?
3. Do the README's limits (10 digits, 24 array items, recursion depth, 20,224 steps) hold?

## Setup

- Reading output from HarfBuzz (lab/mt.py): the font has no glyph names, so output is read like a screen. Glyphs with
  y_offset < 0 are output; their row is -y_offset / 1320, their column the pen x / 600. Each is a COLR glyph whose single
  layer is a cmap letter; colour index 2 = printed output, 3 = error text. A shape that HarfBuzz gives up on
  (hb_buffer_allocation_successful = false; uharfbuzz raises MemoryError) is recorded as "failed": in HarfBuzz 15.0.0
  running past max_ops in recurse() sets successful = false.
- Shapers: uharfbuzz wheel; lab/hbshape.c built 3 ways from the same HarfBuzz 15.0.0 sources: stock limits,
  HB_BUFFER_MAX_OPS_FACTOR 4096 -> 1048576 (256x), HB_BUFFER_MAX_LEN_FACTOR 256 -> 65536 (256x).
- Chromium (lab/browser.py): <pre> with font-feature-settings "calt", "curs", 20 px (a cell is exactly 12 px).
  A browser gives no text back, so the strip under the program line is screenshotted and compared with the strip drawn
  by `io.write("<Lua's output>")`; that reference program is first checked with HarfBuzz 15 to read back as Lua's output.
- Fuel = shortest line (program + trailing spaces) that prints the right answer, by bisection; monotonicity checked at
  +1 and +7 (HarfBuzz) / +1 and +9 (Chromium). Longest line tried: 40,000 (HarfBuzz), 8,000 (Chromium).
- Time: HarfBuzz hb_shape() only, 10 reps after a warm-up, at the shortest working line. Chromium: a new <pre>
  appended and getBoundingClientRect(), 5 reps after a warm-up; each rep one more trailing space so no shaped line is
  reused. Control: the same text in Liberation Mono. Chromium's performance.now() is 0.1 ms granular here.
- Sweeps: `local s=0 for i=1,N do s=s+i end print(s)` (fast tier, 1 name) and the same with 7 more locals (machine).

## Results (sandbox/out/moonotype-lua-font/results/)

Before (before/lua.json): real Lua printed the expected output for 7/7; median 3.3-5.0 ms per `lua -e` run including
process start (not comparable with shaping time).

HarfBuzz 15.0.0 (after/match.json): 7/7 programs print exactly what Lua prints (squares after tab -> space, which the
README documents). All 7 fit in their own line length, as the README's "N or less" column says.

Fuel, shortest line in characters (after/fuel.json, after/browser.json):

| program | chars | HB15 wheel = stock | HB15 ops x256 | HB15 len x256 | Chromium 145 |
|---|---|---|---|---|---|
| 7 README programs | 30-147 | own length | own length | own length | own length, except fib: never right up to 8,000 |
| fast N=1000 | 44 | 141 | 44 | 141 | 70 |
| fast N=3000 | 44 | 479 | 44 | 479 | 238 |
| fast N=5000 | 44 | 819 | 44 | 819 | 408 |
| fast N=10000 | 45 | 1669 | 45 | 1669 | 836 |
| machine N=300 | 103 | 275 | 103 | 275 | 130 |
| machine N=1000 | 104 | 1033 | 104 | 1033 | 485 |
| machine N=3000 | 104 | 3439 | 104 | 3439 | 1608 |

Wheel and stock agree 20/20; with 256x operations 20/20 need no spaces; 256x glyph room changes 0. So fuel is the
operation budget. Chromium 145 needs about half the line HarfBuzz 15.0.0 needs (the README says Chromium main needs
more than 15.0; Playwright's 145 is not Chromium main). Fuel grows linearly with N.

Chromium 145 (after/browser.json): Lua's answer for 19/20 programs. fib (`local a, b = 0, 1 while a < 1000 do print(a)
a, b = b, a+b end`) draws "error: out of fuel" at every line length up to 8,000 (PNG after/png/wrong-fib.png). On a
fresh page, the first layout of fast N=1000/3000/5000/10000 drew a different answer from every later layout (PNGs
first-fast-*.png): 486138, 4487138, 12488138, 49990638 instead of 500500, 4501500, 12502500, 50005000, i.e. 14,362
short every time. Those numbers are read off the PNGs by eye; browser.json records only right/different. Reproduced in
3 fresh browser processes during exploration (identical screenshots), in the full dry run and in the recorded run.

Time, median (min-max), ms (after/fuel.json, after/browser.json):

| program | HB15 hb_shape | Chromium layout |
|---|---|---|
| fizzbuzz | 0.2136 (0.2116-0.2579) | 0.3 (0.3-0.3) |
| collatz | 0.3745 (0.3694-0.4163) | 0.7 (0.6-1.2) |
| fast N=1000 | 5.8361 (5.5223-6.2088) | 9.8 (9.5-11) |
| fast N=10000 | 60.5351 (58.6749-64.1471) | 102.5 (99.5-104.8) |
| machine N=3000 | 87.8551 (87.0138-91.7226) | 92.9 (92.5-97.2) |
| fib (Chromium out of fuel, line 1,000) | 0.1947 | 378.4 (375.4-383.2) |

Control (Liberation Mono, same text): at most 0.0288 ms in HarfBuzz, at most 0.2 ms in Chromium.
Glyph count = roughly the line length (the interpreter's state is deleted at the end); e.g. FizzBuzz 135 chars -> 127
glyphs, fast N=10000 at 1,669 chars -> 1,659.

Limits (after/limits.json, line 40,000): 16/17 cases as the README says. 10 digits ok, 11 -> number too big. Arrays:
fast tier 24 per array (2 x 24 = 48 ok), machine 24 shared (12 + 13 -> no room left for arrays). Not as README:
tail call in the machine (`return f(n-1)` with 6 extra names) overflows at depth 16 ("no limit to the depth when a
function ends by calling itself"). Bounds: fast 1+d(n-1) 107 (README about 100), fast d(n-1)+1 215, machine 15
(README 16 or less, 16 calls incl. d(0)), fast tail calls 4,678 then too many steps / stack overflow, loop iterations
before "too many steps": fast 10,000, machine 4,464 (README: 20,224 steps).

Whole-run variance: the dry runs (not under the measurement lock, so other experiments may have shared the CPUs) gave
HarfBuzz medians up to 34 % higher (fast N=5000: 40.6 ms vs 30.2) and Chromium up to 33 % higher (fast N=10000: 136.1
vs 102.5). Fuel, outputs and limits were identical in all runs.

## Caveats

- One machine (Apple silicon host, aarch64 container, 2 CPUs). HarfBuzz 15.0.0 and Chromium 145 only; no Chromium main,
  Firefox, Safari/CoreText. The HarfBuzz version inside Chromium 145 was not determined.
- The Chromium wrong first layout and the fib failure were not root-caused.
- At 16 px and 22 px (a cell not a whole number of pixels) Chromium draws output lines drifting right; 20 px is clean.
  The demo video uses 22 px and shows the drift.
- Lua's own timing includes process start and is only listed, not compared.
- Strings limits (30 strings, 50 joined), names limits and the 20,224-step count itself were not tested directly.
