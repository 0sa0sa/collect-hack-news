# gta-json-quadratic: notes

Source item: "I cut GTA Online loading times by 70% (2021)" (HN, 2026-12-15 digest,
307 points, fit 0.461, no interest topic matched). Article:
https://nee.lv/2021/02/28/How-I-cut-GTA-Online-loading-times-by-70/
Discussion: https://news.ycombinator.com/item?id=50893962

## Security review (before anything ran)

- The article itself injects a DLL into the game, hooks functions with MinHook, dumps
  process memory and disassembles the binary. None of that is reproduced here: no game,
  no binary of anyone else, no injection, no hooking, no disassembly.
- What is reproduced is only the two algorithmic patterns the article names, in a C
  program written for this experiment (`src/catalog.c`) on a synthetic catalog
  generated with a fixed seed (`gen.py`). Nothing acts on systems we do not own.
- No downloads at all: gcc 13.3.0, glibc 2.39 and python3 are already in the sandbox
  image (Ubuntu 24.04 `build-essential`). No `[fetch]` phase; every step ran with
  `--network none`, `--cap-drop=ALL`, no-new-privileges, 2 CPUs, 2 GB.
- The triage plan named hyperfine; not used (timing is done by `bench.py` with
  Python's perf_counter), so nothing had to be installed.

## Question

The article finds two causes of a ~6 min load: (1) a JSON parser that calls sscanf on
the whole remaining 10 MB text for every token, and glibc's/MSVC's sscanf measures the
string length first, so each call walks to the end; (2) a duplicate check that compares
every new item with all earlier ones (63k items -> ~2 billion comparisons). Fixing (1)
gave 6m -> 2m50s, (2) 6m -> 4m30s, both 6m -> 1m50s on the author's machine.
Do the same two patterns, rebuilt in C on Linux/glibc, show the same quadratic growth,
how much does each fix save, and how do the two compare on today's hardware?

## Setup

- `gen.py N`: `{"version":1,"items":[...]}` with N items shaped like the article's
  catalog (key, price, statName, storageType, bitShift, bitSize, category[]). Seed
  20210228. Keys redrawn on a 32-bit joaat collision so no item is a duplicate (the first
  draft had 2 collisions at 63k). N = 63,000 -> 10,688,159 bytes.
- `src/catalog.c`, one source, two switches:
  - PARSE=0 sscanf(p, ...) on the rest of the text; PARSE=1 sscanf on a 512-byte
    NUL-terminated copy (same parser, same sscanf calls). Whitespace and punctuation
    are read by hand; sscanf reads every string, number and literal.
  - DEDUP=0 linear scan of all earlier hashes; DEDUP=1 open-addressing hash table;
    DEDUP=2 (control) linear scan newest-first.
  - counters: compares, sscanf calls, bytes handed to sscanf (sum of the string
    lengths sscanf was given = what a strlen inside it would walk).
- Binaries (`build.sh`, gcc -O2): catalog-before (0,0), catalog-dedupfix (0,1),
  catalog-parsefix (1,0), catalog-control (1,2), catalog-after (1,1).

## Method

- `bench.py`: wall time of the whole process (perf_counter around subprocess.run),
  10 runs per condition. File read once untimed first (page cache). Fast variants also
  get one untimed warm-up run of the binary; the 85 s variants do not (a cold binary
  start is microseconds against 85 s). Counters and item checksum must be identical
  on every run or the script fails.
- The 63k before/dedupfix conditions are split into two steps of 5 runs (the sandbox
  kills a step after 600 s) and pooled by `summary.py`.
- Growth: medians at 10k/20k/40k/63k items, least-squares slope of log(time) vs log(items).

## Results (run recorded for the post, sandbox/out/gta-json-quadratic/results/)

63,000 items, 10,688,159 bytes, wall time of the process, 10 runs each:

| variant | median s | min-max s | compares | bytes handed to sscanf |
|---|---|---|---|---|
| before | 78.142 | 77.721-104.748 | 1,984,468,500 | 4,814,023,666,807 |
| dedupfix | 77.460 | 77.239-77.846 | 10,078 | 4,814,023,666,807 |
| parsefix | 0.612 | 0.598-0.622 | 1,984,468,500 | 461,214,147 |
| control | 0.702 | 0.670-0.716 | 1,984,468,500 | 461,214,147 |
| after | 0.070 | 0.069-0.072 | 10,078 | 461,214,147 |

sscanf calls: 900,830 in every variant. Item count 63000 and checksum af47b8321018e929
identical in before and after. 1,984,468,500 = 63000 * 62999 / 2.

Growth (median s; before / after): 10k 1.729 / 0.011, 20k 7.203 / 0.022,
40k 30.356 / 0.044, 63k 78.142 / 0.070. Slope of log(time) vs log(items):
before 2.07, after 0.99.

- before/after = ~1115x. Parse fix removes ~77.5 s; dedupe fix removes 0.68 s
  (before -> dedupfix) or 0.54 s (parsefix -> after). On this machine nearly all the
  cost is the sscanf length scan (~62 GB/s over 4.8 TB). The article's 2021 PC
  (FX-8350) saved ~1.5 min from the dedupe fix alone, so the split between the two
  causes depends heavily on the machine.
- Control (newest-first scan) did the same number of compares as parsefix but took
  0.702 vs 0.612 s (+15%): code generation of the reverse loop, presumably; not
  inspected. Far below the 9x from the hash table.
- Before at 63k had two outliers (91.381, 104.748 s; the other 8 within
  77.721-78.226). Other agents' builds/video renders ran on the host at the same time
  (the measurement lock only serializes measurements); median used.

## Caveats

- Both sides copy `results/*.json` into the same `sandbox/out/<slug>/results/`, so the
  after side's `summary.json` overwrote the before side's. The before summary is still
  in run.json (step before-9 output); `charts.py` pools the per-condition files itself.
- "glibc's sscanf measures the whole string" is inferred from the numbers (same call
  count, time proportional to the bytes handed in), not traced inside libc.
- Not GTA Online: only the two named patterns, rebuilt on synthetic data. Windows CRT
  (the article's environment) not tested. The 512-byte window fix only works because
  every value in this catalog is shorter than 512 bytes (longer ones exit with an error).
- arm64 Linux container on an Apple Silicon Mac, 2 CPUs. Absolute times are machine-specific.
- Result files were first written as `results/<variant>@<items>.json`. The site's
  privacy gate reads `after@63000.json` as an e-mail address, so after the run the
  files in `sandbox/out/gta-json-quadratic/results/` were renamed `@` -> `_` and the
  13 artifact paths in run.json updated to match (paths only; no measured value
  touched). `bench.py` now writes the `_` names directly, so a rerun produces them.
