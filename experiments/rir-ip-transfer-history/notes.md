# rir-ip-transfer-history

Source: "What the hell happened to SkyMall's IP addresses?" (https://quin.fyi/posts/skymall.html),
tool: ipstory (https://github.com/trypsynth/ipstory, MIT, Python standard library only).

## Question

The article reads the five regional internet registries' published transfer logs and reports
specific transfers (SkyMall's /21 to Oak Point Partners and on to SpaceX 48 days later, Enron's /24
resold after 51 days, 124 transfers to Oak Point, 393,216 addresses reaching Amazon through the
Toys "R" Us and Sears/Kmart bankruptcies). Do those numbers reproduce from the official files?
And what does the tool add over the obvious approach of loading the files into one SQLite table?

## Security review (step 1.5)

- Read the article and ipstory's `sources.py`, `fetch.py`, `ingest.py`, `cli.py` (pinned commit
  430ac0d0319e3f56528dd29a9e34bab5da840d98). Network use in ipstory is limited to `update`,
  `import-history` (registry files) and `--live` / `whois` (RDAP). We use none of them: the files
  are fetched by our own `fetch.py` and passed to `ingest.import_snapshot` from disk.
- No dependencies, nothing downloaded at install time; run from source with `sys.path`.
- Data: five public JSON files (no account, ~72 MB total). No scanning, no whois/RDAP, no API.
- Privacy: registry records carry organization names and country codes only (no contact fields).
  Some names hold an at sign (12 in ARIN, 26 in RIPE NCC, 6 in APNIC): `clean_name` strips anything
  that looks like a mail address. Some names are private individuals (sole traders), so no step prints
  arbitrary names: output shows only the companies the article names, plus counts. ipstory's own
  text output lists every name matched "by words", which can include individuals, so we only use its
  `--json` output and print our own lines.

## Setup

- Fetch (network on, `[fetch]`): `fetch.py` -> `.cache/term/rir-ip-transfer-history/data/*.json`,
  URL / time / size / SHA-256 in `data-manifest.json` (committed copy). ipstory source at the pinned
  commit via `git fetch --depth 1`.
- Every measured step: `--network none`, 2 CPUs, 2 GB, Python 3.12.3, SQLite 3.45.1 (arm64).
- Before (`bench/naive.py`): one SQLite table, one row per published transferred range, LIKE on names.
- After (`bench/ipst.py`): ipstory `import_snapshot` x5 + `rebuild`; questions through its CLI
  (`transfers --match words --json`, `transfers --within`), called in-process.
- Both sides use the same claim checks (`bench/common.py`) and the same Oak Point hold computation.

| file | records | bytes | sha256 (prefix) | fetched (UTC) |
|---|---|---|---|---|
| ARIN | 47,205 | 31,785,563 | 1990cf899d1d | 2026-12-25T02:18:58 |
| RIPE NCC | 79,623 | 34,910,036 | 51db5f9a7cda | 2026-12-25T02:19:03 |
| APNIC | 8,291 | 3,345,629 | b0d1383bb43a | 2026-12-25T02:19:06 |
| LACNIC | 2,000 | 1,760,184 | 506d463f3fc6 | 2026-12-25T02:19:09 |
| AFRINIC | 130 | 69,144 | 7e2b02856bbf | 2026-12-25T02:19:13 |

## Method

- Sanity step per side: SHA-256 and record count of each file must equal the manifest; ipstory
  commit must equal `IPSTORY_COMMIT`; exits 3 otherwise.
- Control: transfers touching TEST-NET-1 (192.0.2.0/24, never allocated) must be 0; the claims step
  also stops if 204.48.8.0/21 has no record at all.
- Load: 1 warm-up + 10 runs, each a fresh process building a fresh database.
- Queries: 4 questions, 1 warm-up + 10 runs each in one process.
- `compare.py` exits 4 if the two sides give different answers to any claim.

## Results (sandbox/out/rir-ip-transfer-history/bench/results/)

| | Before (flat table) | After (ipstory) |
|---|---|---|
| article claims matched | 15/15 | 15/15 (identical answers) |
| load, median (min-max) | 1.23 s (1.21-1.33) | 9.12 s (8.86-9.83), 7.4x |
| database size | 22 MB | 191 MB |
| rows / transfers | 145,085 | 138,439 (6,645 reported by both registries joined) |
| IPv4 addresses summed | 1,659,532,640 | 1,553,912,160 (Before +6.8%) |
| inter-registry rows | 13,612 | 7,044 |
| query: SkyMall /21 history | 41.34 ms | 2.31 ms |
| query: all transfers to Oak Point | 11.45 ms | 11.85 ms |
| query: Wayne -> Amazon | 9.23 ms | 13.52 ms |
| query: Enron -> Oak Point | 11.75 ms | 12.64 ms |

Oak Point holding time (same on both sides): 117 IPv4 blocks received; every one was later
transferred on at least in part; days until the first onward transfer: median 84, quartiles
43.0-132.5, min 15, max 315; 45 within 60 days. SkyMall (48) and Enron (51) are on the quick side.

## Caveats

- All article claims are inside ARIN, so the reconciliation ipstory does (joining both registries'
  reports of an inter-registry transfer) does not touch them. The difference only shows in totals.
- The 6,646-row difference is not fully decomposed: ipstory also drops 69 byte-identical duplicate
  records (145,085 published ranges vs 145,016 claims) and reshapes some records during rebuild.
- "Held N days" is until the first onward transfer that overlaps the block; a partial resale counts.
- ipstory query times include its name matching and JSON formatting; the flat-table range query is
  slow only because its index cannot bound `end`.
- One machine (arm64 VM on a Mac), not perfectly idle; a machine-wide lock keeps other measurements out.
- Registries edit old records; this is one snapshot (2026-12-24/25 production dates).
