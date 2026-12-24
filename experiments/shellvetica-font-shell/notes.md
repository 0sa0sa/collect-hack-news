# shellvetica-font-shell: notes

Source item: "Shellvetica" (https://eieio.games/shellvetica/, HN item 51025885), on the 2026-12-24 digest.
The page says Shellvetica is a Unix-like OS that runs in a font using TrueType shaping, good for basic data
processing (cut, grep, ...), and that sessions longer than ~20 lines may run out of memory because of
"limits imposed by your text editor". It gives no numbers.

## Security review (before anything ran)

- Read the page. The only download is a static font (OFL licence) and its licence text from the author's page.
  No account, no key, no third-party system touched, no install script.
- Font: `Shellvetica.ttf?v=7b4e6ae7`, 4,530,956 bytes, SHA-256 7b4e6ae7...608a (its first 8 hex digits are
  the page's own `?v=` cache tag). Stored in `/work/cache/font/` on its own. It is read as data by HarfBuzz;
  nothing in it is executed by the OS. Tables: COLR, CPAL, GDEF, GPOS, GSUB, glyf, ... (44,467 glyphs,
  11,369 GSUB lookups, all extension lookups).
- Python: uharfbuzz 0.57.0 and fontTools 4.69.1, official PyPI wheels pinned by SHA-256, installed offline.
- HarfBuzz sources: the uharfbuzz 0.57.0 sdist (SHA-256 pinned); only its bundled `harfbuzz/src` is
  compiled with g++, no setup.py runs.
- `[fetch]` is the only phase with network. Every step runs with `--network none`.

## Question

1. Does the font's shell print the same output as a real bash + GNU coreutils for the same commands on the
   same files?
2. How does shaping time and memory grow with the session length, and where does a session break?
3. Is the "out of memory" HarfBuzz's own safety budget (HB_BUFFER_MAX_OPS_FACTOR)?

## Setup

- Reading the screen (lab/sv.py): the typed text becomes `.on` glyphs; the output is drawn below it by GPOS
  offsets with glyphs named `S<colour>.<char>` (`Sw.x20` = white space); `prow` starts a prompt line, `row`
  an output line. Lines are rebuilt from x_offset / 150 (one cell). The font draws each output in a 2-row
  area; empty padding rows at the end are dropped.
- Files: data/*.csv are copied out of the font with `cat` + extra enters (paging), and checked against the
  font's own `wc -c` and `wc -l` (lab/dumpfs.py). All three matched.
- 10 commands (lab/workload.py), each printing at most 2 lines so one command = one typed line.
- Before: `bash -c` in the dumped directory, LC_ALL=C, bash 5.2.21, coreutils 9.4. After: uharfbuzz.
- Limit (lab/limit.py): n = 1, 2, ... commands; a session is correct only if no "Out of memory" text is
  drawn, n + 1 prompt lines exist, and every command prints what it prints alone. Shapers: the wheel,
  lab/hbshape.c on HarfBuzz 15.0.0 with stock limits, and the same with HB_BUFFER_MAX_OPS_FACTOR 4096 ->
  1048576 (256x).
- Bench (lab/bench.py): hb.shape() only, 20 shapes per point after a warm-up, rounds interleaved.
  Control: same text with FreeMono. Memory: fresh Python per sample, VmHWM after one shape minus VmRSS
  before loading the font (uharfbuzz already imported), 5 samples.

## Results (sandbox/out/shellvetica-font-shell/results/)

Output match (after/match.json): 27/30 = 90 %. 9 of 10 commands identical in all 3 runs. `wc -l
data/unsorted.csv`: bash `7 data/unsorted.csv`, font `7` (no file name).

First broken session (after/limit.json), identical for all three shapers:

| typed, repeated | first broken n | worked |
|---|---|---|
| true | 20 | 19 |
| echo hello world | 15 | 14 |
| echo a \| cat | 10 | 9 |
| the 10 commands | 8 | 7 |
| echo + 30 x | 7 | 6 |

Every break is the font drawing "shellvetica: fork: Cannot allocate memory / Out of memory: Killed process 1
(shellvetica) / Kernel panic". Raising HarfBuzz's operation budget 256x moved nothing, so it is the font's
own budget, and it depends on what is typed, not on a line count.

Shaping time, median (min-max) of 20, ms (after/bench.json):

| commands | 10 commands | true | FreeMono (10 commands) |
|---|---|---|---|
| 1 | 5.5052 (4.9334-5.5747) | 4.6802 (4.231-4.9392) | 0.0061 |
| 5 | 14.5784 (13.2826-15.6384) | 6.1833 (5.9289-7.2106) | 0.002 |
| 10 | 32.3101 (30.2491-33.4883) * | 8.6624 (7.9373-10.0197) | 0.0032 |
| 20 | 36.3359 (34.8821-37.8801) * | 15.9326 (15.3205-18.8216) * | 0.0053 |
| 40 | 43.5292 (42.0576-46.6919) * | 32.3771 (31.4651-35.62) * | 0.0099 |

`*` = the font drew Out of memory (output broken).

Memory rise (median of 5, MB): Shellvetica 0 commands 0.625, 1: 19.25, 40: 19.4688. FreeMono 1: 1.8203,
40: 1.8828. The ~19 MB come at the first shape and barely grow with session length.

Whole-run variance: `digest term` ran twice (the first run's memory step was replaced, see caveats). Match
and limit were identical. Time medians of the first run: 10 commands 1: 5.1703, 5: 13.6844, 10: 30.3812,
40: 41.6613; true 1: 4.3827, 10: 8.05, 40: 30.588 ms, i.e. 5-8 % below the second run.

## Caveats

- One machine (Apple silicon host, aarch64 container, 2 CPUs). HarfBuzz only: CoreText (Pages, Safari) and
  DirectWrite were not tested; the text editor's own memory was not measured.
- The first run measured peak RSS with ru_maxrss, which was 56.7 MB everywhere: Python's start-up peak hid
  everything. Replaced by the VmHWM-minus-VmRSS measure above before the second run.
- 10 commands, each at most 2 lines of output, on the font's own small files. Long output (paging), ed, file
  writes, redirection and `man` were not tested. The font's files are built in; nothing touches the disk.
- bash per-command time (0.551 ms median, process start included) and font shaping time are different
  things and are not compared as a speed result.
- The cause of the font's budget was not reverse-engineered; only HarfBuzz's ops budget was ruled out.
