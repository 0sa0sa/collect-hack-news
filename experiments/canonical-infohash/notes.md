# canonical-infohash: notes

Source item: "Deterministic BitTorrent Infohashes for Open-Weight Models" (HN, 2026-12-13,
fit 2.337, 2nd that day). Link: the PACKING_SPEC.md of the pirateface CLI repository
(Canonical Packing Standard v1, conformance target `seed/hybrid.py` @ `e1c7dcc`).

## Question

The spec says two compliant tools can pack the same folder into different infohashes
(piece size, file order, pad file names, layout), which splits the swarm. Does fixing
those choices make two independent implementations (Go, Rust) agree, and does an
implementation written only from the spec text reproduce the spec's offline test vector?

## Setup

- Fake model folder from `mkmodel.py`: 7 files, 68,173,591 bytes (65.0 MiB), seeded
  pseudo-random contents. Copy a and copy b have the same bytes; b is written in reverse
  order with other mtimes. Includes `tokenizer.json` and `tokenizer/special_tokens_map.json`
  so whole-string and per-component sorting disagree ('.' 0x2E < '/' 0x2F).
- before/go: v1-only torrent, files sorted by joined path string, piece length aiming at
  ~1500 pieces (64 KiB here), no padding. A plausible "classic" creator.
- before/rust: hybrid v1+v2 that follows the spec except pad names use the bare BEP 47 /
  libtorrent convention `.pad/<len>` instead of `.pad/<n>-<len>`. Diff to after: 2 lines.
- after/go, after/rust: Canonical Packing Standard v1 (indexed pad names).
- Rust deps: sha1 0.10.7, sha2 0.10.9 (Cargo.lock); Go: stdlib only.
- Go 1.27.5, Rust 1.100.1, linux/arm64 container on an Apple Silicon host, 2 CPUs, 2 GB,
  `--network none` for every step (crates fetched in a separate phase).

## Method

- `check.py`: per tool, 1 untimed warm-up, then 10 runs on copy a and 10 on copy b; record
  btih/btmh and wall time of each process (page cache warm). Count distinct btih.
- `golden.sh`: each tool's `--golden` mode packs the spec's offline vector
  (a/b = "x" * 16385, a.txt = "hello", root "golden") and compares with
  btih d43217e5af66216a8e48ce8c10d05fd9d2aa1909 / btmh d32a8c1e...df98.

## Results (run recorded for the post)

| | before | after |
|---|---|---|
| distinct btih, Go 20 runs | 1 | 1 |
| distinct btih, Rust 20 runs | 1 | 1 |
| distinct btih, both tools | 2 | 1 |
| golden vector | Go FAIL, Rust FAIL | Go PASS, Rust PASS |
| Go pack time, median (min-max) | 0.049 s (0.038-0.064) | 0.090 s (0.082-0.112) |
| Rust pack time, median (min-max) | 0.198 s (0.194-0.214) | 0.199 s (0.195-0.207) |

Each tool was already deterministic on its own in before (copies a and b, 20 runs: 1 hash);
the split is between tools. Rust before and after differ only by pad names, and that alone
changed the infohash (info 6809 B vs 6823 B).

## Caveats

- Times are whole-process wall times on 65 MiB in a container; absolute values moved about
  2x between three full runs of the experiment (Go before 0.102 / 0.052 / 0.049 s median),
  while Go after/before stayed at 1.8-2.0x. The Go after cost is the added SHA-256 v2 hashing
  and padding. Rust is slower than Go here in every run; not investigated (crate defaults vs
  Go's assembly are a guess, not a finding). Not a language benchmark.
- Only the offline vector was checked. The live test vectors in the spec need downloading
  real model repos (21 MB and 992 GB) and were not run.
- The pirateface CLI itself was not installed or run; both packers were written from the
  spec text for this experiment.
