# umber-finch-check: notes

Source item: "Check if Claude's trojan ran on your device"
(https://github.com/LayoutXML/Umber-Finch-check, HN discussion
https://news.ycombinator.com/item?id=51093851), on the 2026-12-29 digest. A Python
script that reads Claude Desktop's data folder and logs and says how far a module the
README calls "Umber Finch" got on this computer: no trace / started / activated / report
accepted by the server. Everything about the module itself below is the README's claim;
we did not check any of it.

## Security review (before anything ran)

- Read the whole detector (`umber_finch_check.py`, 220 lines, commit 392bc776) and its
  test file through the GitHub API before the first fetch into the sandbox. Imports:
  argparse datetime glob gzip json mmap os re sys zlib. Every `open` is a read (`r`, `rb`,
  `rt`, `mmap` with `ACCESS_READ`). No socket, subprocess, urllib, exec/eval, no writes,
  no deletes. It prints to stdout and returns an exit code (0 trace, 1 none, 2 can't say).
- Fetched: only that repository, pinned by commit, and the two .py files checked by
  sha256 in `lab/get.py` (fails with exit 3 on any difference). strace 6.8-0ubuntu2
  (arm64) from the official Ubuntu 24.04 archive, pinned by sha256, unpacked with
  `dpkg-deb -x` (no install script runs). Both in `[fetch]`; every step ran with
  `--network none`.
- Not fetched or run: Claude Desktop, app.asar, the module, any record from a real
  machine. All folders are synthetic (`lab/fixtures.py`): record values are `FAKE-…`
  strings and one fixed timestamp, app.asar is a few bytes of text.
- `lab/audit.py` repeats the static check on the fetched bytes inside the sandbox and
  stops the run if it finds a write mode or a network/process/exec name.

## Question

1. Does the detector give the README's four answers on folders built to match its table?
2. How does the verdict degrade when old log lines are gone (the README's own caveat:
   "Finding nothing isn't proof that nothing happened")?
3. Does it really only read files (no network, no writes, no new processes)?
4. How long does a run take?

## Setup

Sandbox image (Ubuntu 24.04, aarch64, Python 3.12.3), `--cap-drop=ALL`,
`no-new-privileges`, 2 GB, 2 CPUs, `--network none`. The detector runs as its own
process with `python3 -I`, `TZ=UTC`, an empty HOME, and explicit `--data-dir`,
`--log-dir`, `--app` pointing into a fresh temp folder.

Log lines follow the format in the detector's source comment
(`2026-12-25 10:00:00 [info] [umber-finch] worker forked`). We don't know the real app's
log format beyond that comment; the "line shapes" test says what the regex assumes, not
what the app writes.

## Method and results (sandbox/out/umber-finch-check/)

| What | Result | File |
|---|---|---|
| upstream tests | 15 tests, OK | run.json before-3 |
| 4 stages x 5 folders | 20/20 match (exit code + RESULT text) | results/before/matrix.json |
| controls (broken record, no data folder) | 2/2: UNCLEAR / COULD NOT CHECK, exit 2 | same |
| fake record values printed | 0 of 22 runs | same |
| 7 line shapes of the same event | 4 detected; ms, [bracketed time], ISO `T` missed (then: NO TRACE "probably did not run") | same |
| trim 0..100% (5% steps), 3 event days, logs only | 27/63 runs "probably did not run"; 2 of them with the event day inside the kept period (cut fell on the event day after the line) | results/after/trim.json |
| trim, records kept | 63/63 ACTIVATED | same |
| strace, 3 detector runs | network 0, write-opens 0, fs changes 0, execve 1 (python itself), writes only to the stdout pipe; 911 / 900 / 892 syscalls | results/after/trace.json |
| strace baseline `python3 -I -c pass` | 303 syscalls, all zero | same |
| strace positive control canary.py | network 2, write-open 1, fs change 1, execve 7 | same |
| time, small folder (238 B) | median 12.5 ms (11.6–13.3), n=10 | results/after/timing.json |
| time, 28-day log (33 KB) | 13.1 ms (12.1–15.3) | same |
| time, 20 MB log | 337.5 ms (332.3–379.7) | same |
| time, control python startup | 4.5 ms (4.3–5.1) | same |

Run-to-run (whole runs, 1 dry run + 4 `digest term` runs): 20 MB median 320.9–344.9 ms,
small folder median 12.4–14.4 ms. Verdicts were identical in every run.

Trim event days: 12-05 (19.39161.4), 12-13 (19.39161.7), 12-21 (20.3155.1); log versions
19.39161.4 (1–9), 19.39161.7 (10–14), 20.3155.1 (15–26), 20.3155.2 (27–28) following the
README's list of affected versions; two other helpers log "worker forked" every day.

## Caveats

- The synthetic folders are built from the detector's own source and the README's table;
  a 100% match shows the script is consistent with its documentation, not that the
  documentation matches what Claude Desktop writes. We could not check the real app.
- "probably did not run in that period": the period is what the kept logs cover (shown in
  the LOGS section); in 25 of the 27 runs the event was before that period, so the
  statement was literally true for the period. In 2 runs the trimmed log began on the
  event day itself after the line, so the reported period included the event day.
- Records-kept rows stay ACTIVATED: records win over logs. Deleting records is a
  separate way to lose evidence we did not vary beyond the matrix.
- The README's other caveat (the server doesn't always ask for the values in records 2
  and 3, so a missing file doesn't rule out a report) cannot be tested without the app.
- Only Linux in a container; macOS and Windows default paths not exercised (we always
  pass explicit paths). arm64 only.
