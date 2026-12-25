# mgba-0-11-headless: mGBA 0.10.5 vs 0.11.0 on the mGBA author's GBA test suite

## Question

mGBA 0.11.0 (2026-12-23, https://mgba.io/2026/12/23/mgba-0.11.0/) adds `mgba-headless`, a window-less
frontend "for running tests, automation, etc." that can load Lua scripts. Questions:

1. Can the author's own interactive test suite (github.com/mgba-emu/suite) be run end to end with
   `mgba-headless --script` and nothing else, and what did that take before 0.11.0?
2. How many of the suite's tests pass on 0.10.5 (last 0.10.x) vs 0.11.0, and which ones changed?
3. Is there a speed difference (0.10.5 vs 0.11.0, and the Lua driver vs a C driver)?

The triage plan also proposed the memory access logger overhead; dropped: the logger is a Qt
memory-view feature, not reachable from mgba-headless, and the post is about headless testing.

## Setup

- Everything in the digest sandbox (Docker, pwuser, cap-drop ALL, 2 CPUs, 2 GB). Network only in
  `[fetch]` (fetch.sh); every step runs with `--network none`.
- mGBA 0.10.5 (26b7884b) and 0.11.0 (d93e4449): shallow clones of the official tags, commit checked.
  Built from source with identical CMake flags (Release, no LTO, no Qt/SDL/GL/ffmpeg/zlib/png/sqlite,
  GBA core only, static libmgba, Lua 5.4.7 from the lua.org tarball, sha256 checked).
  CMake 3.31.6 from the hash-pinned PyPI wheel (the image has no cmake).
- Test suite: mgba-emu/suite @ e6942030 (MIT, no tags or releases exist). Built in the sandbox with
  devkitARM, the toolchain its own docker-build.sh uses. pkg.devkitpro.org refuses automated clients
  (Cloudflare 403), so fetch_dkp.py pulls the official `devkitpro/devkitarm:20260610` image from
  Docker Hub by per-arch manifest digest, verifies every layer's sha256 and extracts only
  `opt/devkitpro/` (no Docker daemon, nothing from the image run during fetch).
  The ROM build is reproducible: sha256 1f17966c…4bf8, checked by sanity.py on every run.
- No BIOS file: both versions use mGBA's built-in HLE BIOS.

## Method

- before (0.10.5): its headless tool `mgba-rom-test` only has `-S`/`-R` (exit on a SWI, return a
  register). It has no input, so the suite stays at its menu (timeout 5 s, exit 124, 0 suites
  started). The suite was therefore driven by `harness/suite-run.c` (~140 lines of C against libmgba):
  press A on each of the 13 runnable suites, wait for the ROM's `END: p/t` debug line, press B, Down.
- after (0.11.0): `mgba-headless --script driver.lua` with the same button sequence; Lua reads the
  `passes/total` text the suite draws into its `textGrid` buffer in RAM (address from suite.elf).
  Control: the same C driver built against 0.11.0. sanity.py requires Lua and C results to be equal
  suite by suite (it fails on any mismatch; feeding it 0.10.5 vs 0.11.0 fails as expected).
- The 14th suite (video tests) has no run function (look-only), so it is not counted.
- difftests.py matches the per-test `PASS:`/`FAIL:` debug lines of 0.10.5 and 0.11.0.
- Speed: bench.py, 1 warm-up + 15 timed whole-suite runs per tool, wall time from outside
  (process start to exit), fps = emulated frames / wall. Frames and results must be identical
  across the 15 runs or the step fails.

## Results (sandbox/out/mgba-0-11-headless/results/)

| | 0.10.5 (C driver) | 0.11.0 (C driver) | 0.11.0 (mgba-headless + Lua) |
|---|---|---|---|
| passed / total | 6283 / 6998 | 6368 / 7002 | 6368 / 7002 |
| frames | 1102 | 1103 | 1104 |
| fps median (min–max), run 3 (post) | 5690 (5523–5800) | 5580 (5431–5853) | 5339 (4946–5495) |
| fps median, run 2 | 5422 (4991–5658) | 5612 (5383–5811) | 5471 (5360–5610) |
| fps median, run 1 | 5679 (5488–5790) | 5841 (5424–6125) | 5741 (5177–5855) |

Per test (changed-tests.json): 86 FAIL→PASS, 1 PASS→FAIL (SIO register R/W: `G: SIODATA8`),
4 new tests (SIO timing, Multi/9.6k–115.2k, all FAIL), 0 removed.
FAIL→PASS by suite: SIO register R/W 36, BIOS math 24 (ArcTan), DMA 16 (SRAM), Memory 6 (SRAM load DMA0),
I/O read 2 (DMA1CNT_HI, DMA2CNT_HI), Misc edge 2.
Unchanged: Timing 1768/2020, Timer count-up 639/936, Timer IRQ 70/90, Multiply long 52/72, Shifter, Carry.

## Caveats

- Pass counts are for this ROM build (devkitARM 16.1.0 from the 20260610 image) with HLE BIOS;
  the official BIOS was not used (not redistributable).
- The whole suite runs in ~0.2 s, so process start-up is inside the timing. Between two whole runs
  the medians moved ~5 %; 0.11.0 vs 0.10.5 was +2.9 %, +3.5 %, −1.9 % over the 3 runs (direction not stable):
  no speed difference shown. Lua was slower than C in all 3 runs (−1.7 %, −2.5 %, −4.3 %).
  Run 1→2 changed only where the headless log goes; run 2→3 only a C warning fix.
- headless was run with its default logging (everything to stdout, redirected); the C driver logs only
  the ROM's debug lines. That is part of the Lua/C difference, not separated.
- Not tested: Qt frontend, the memory access logger, Game Boy core, real hardware comparison.
