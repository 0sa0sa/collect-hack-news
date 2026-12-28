# json-string-mask-scan: notes

Source item: "JSON Huang: an algorithm for parsing JSON on GPUs" (chunkofcoal.com/posts/gpu-json/;
HN https://news.ycombinator.com/item?id=51075712). Handson triage: `data/handson/2026-12-28.json`.

## Security review

- Read the article before anything ran. It explains one step of a GPU JSON parser: marking
  which bytes are inside a string by scanning per-byte transition functions with Brent–Kung.
  No system we do not own is touched; no account, key or GPU needed.
- The author's library (`pleasant`, https://github.com/friendlymatthew/pleasant) compiles
  iterator chains to GPU compute shaders. It needs a GPU, so it was **not** fetched. All three
  methods are written by us from the article's description (`crate/src/lib.rs`).
- Only dependency: `rayon =1.12.0` from crates.io (pulls rayon-core 1.13.0, crossbeam-deque
  0.8.8, crossbeam-epoch 0.9.21, crossbeam-utils 0.8.23, either 1.19.0), pinned in
  `crate/Cargo.lock` with checksums. Fetched only in `[fetch]` (`cargo fetch --locked`); every
  step and `repeat.py` run with `--network none` and `--offline --locked`.
- Input is synthetic JSON made by our own generator (xorshift64*, fixed seeds). Nothing on
  the measured path touches the network.

## Question

The article says the state machine can be run in parallel: map every byte to a transition
table (OUT/IN/ESC -> state), compose them with an associative operation, and a Brent–Kung
scan does it in O(n) work and O(log n) depth; plain quote counting breaks on `\"`.
On a CPU (no GPU) with rayon: (1) does the scan agree with the byte-by-byte state machine
on every byte, (2) how wrong is quote counting on realistic inputs, (3) does the counted
work/depth match O(n)/O(log n) (and the article's "1..8 takes 11 additions in 5 rounds"),
(4) how fast is each per thread count?

## Setup

- `crate/src/lib.rs`
  - `fsm_mask`: byte-by-byte state machine, table `NEXT[state*256+byte]` (reference).
  - `naive_mask`: parity of '"' so far; parallel by 256 KiB blocks (count, prefix XOR, fill).
  - `bk_mask`: bytes -> tables (27 possible functions, packed in one byte; 27x27 compose
    LUT), in-place inclusive Brent–Kung over all n tables, each level one rayon round
    (`par_chunks_mut(2s)`), then state before byte i = (t0∘…∘t(i-1))(OUT).
  - `blocked_mask`: per 256 KiB block run the machine from all 3 start states (= the block's
    composed table), Brent–Kung over the block tables, re-run each block from its start.
  - `copy_control`: parallel memcpy, as the memory-bandwidth ceiling.
- Output convention as in the article: state *before* each byte; "in string" = state != OUT.
- `jmask generate`: 10 inputs of 10 MB: `plain` (no escapes), `noquote-1pct`/`noquote-10pct`
  (escapes without a quote: `\\ \n \t \/ é`), `all-*` (those plus `\"`, chance per string
  char 2e-6 … 0.2).
- Sandbox: `digest-sandbox` image, Rust 1.100.1, aarch64 (Docker Desktop VM on Apple Silicon),
  `--cpus 2` (cgroup `cpu.max = 200000 100000`), `--memory 2g`, cap-drop ALL.

## Sanity checks (fail loudly)

- `jmask example`: the article's `["6\"", 28]` must give `0 0 1 1 2 1 0 0 0 0 0` for fsm, bk
  and blocked (naive gives `0 0 1 1 1 0 1 1 1 1 1`).
- `check.py`: Python's `json` must parse each input, and its string count must equal the
  generator's; `jmask verify` then requires the state machine's count of opening quotes to equal
  both, the document to end outside a string, naive to be exact on inputs with no `\"`
  (control), and both scans to match the state machine on every byte.
- `jmask bench` compares every timed output (fsm, bk, blocked, copy) with the reference.
- `cargo test`: 4 unit tests (article example, scans on odd sizes 1..300001, block table =
  fold, Brent–Kung sum 1..8 = 11 ops / 5 rounds).

## Results (sandbox/out/json-string-mask-scan/)

Correctness (`after/results/verify.json`, 10 x 10 MB, 100,001,039 bytes):

| input | escaped quotes | naive wrong | bk wrong | blocked wrong |
|---|---:|---:|---:|---:|
| plain | 0 | 0 (0.00%) | 0 | 0 |
| noquote-1pct | 0 | 0 (0.00%) | 0 | 0 |
| noquote-10pct | 0 | 0 (0.00%) | 0 | 0 |
| all-2e-6 | 3 | 6,565,773 (65.66%) | 0 | 0 |
| all-1e-5 | 7 | 5,408,361 (54.08%) | 0 | 0 |
| all-1e-4 | 88 | 5,408,268 (54.08%) | 0 | 0 |
| all-1e-3 | 876 | 5,331,351 (53.31%) | 0 | 0 |
| all-1pct | 9,136 | 5,012,193 (50.12%) | 0 | 0 |
| all-5pct | 44,328 | 4,993,807 (49.94%) | 0 | 0 |
| all-20pct | 157,006 | 5,021,040 (50.21%) | 0 | 0 |

Work/depth (`after/results/workdepth.json`): 1..8 -> 11 additions, 5 rounds (= article).
n=1,000: 1,984 combines, 18 rounds; 2^20: 2,097,130 / 39; 2^24: 33,554,406 / 47;
1e8: 199,999,961 (2.000 n) / 51 rounds (= 2·floor(log2 n) − 1).

Speed, GB/s (1e9 B/s), median of 11 runs after 2 warm-ups (min–max in speed.json).
fsm and naive from `before/results/speed.json`, the rest from `after/results/speed.json`:

| method | MB | 1 thread | 2 threads | 4 threads |
|---|---:|---:|---:|---:|
| fsm (sequential) | 100 | 0.662 (after side: 0.659) | – | – |
| naive | 100 | 2.203 | 4.213 | 7.250 |
| bk | 100 | 0.465 | 0.855 | 0.895 |
| blocked | 100 | 0.334 | 0.640 | 0.754 |
| copy (control) | 100 | 51.089 | 72.551 | 100.870 |
| fsm | 10 | 0.658 (after: 0.666) | – | – |
| bk | 10 | 0.457 | 0.838 | 1.441 |
| blocked | 10 | 0.325 | 0.650 | 1.226 |
| naive | 10 | 2.374 | 3.827 | 6.403 |
| fsm | 1 | 0.660 (after: 0.697) | – | – |
| bk | 1 | 0.500 | 0.660 | 0.741 |
| blocked | 1 | 0.327 | 0.620 | 1.054 |

Throttling (cgroup cpu.stat during the 13 runs of a cell): bk 100 MB 4 threads 16 periods /
2,236 ms; blocked 100 MB 4 threads 20 / 3,342 ms; naive 100 MB 4 threads 4 / 471 ms; all
1- and 2-thread cells 0–4 periods / ≤26 ms.

Whole-run variance (`repeats/1`, `repeats/2`, `repeat.py 2`, same image and lock):
fsm 100 MB 0.599–0.662; bk 100 MB 2 threads 0.742–0.855; blocked 100 MB 2 threads
0.585–0.640; naive 100 MB 2 threads 4.100–4.213. Ratio bk(2 threads)/fsm at 100 MB per whole
run: 1.30, 1.24, 1.32.

## Reading

- Quote counting is wrong on about half of all bytes as soon as one `\"` appears (3 escaped
  quotes in 10 MB: 65.66%); with escapes that contain no quote it is exact (control).
- Both scans are byte-for-byte equal to the state machine on all 100 MB of inputs.
- The scan's cost is real: 2.000 n compositions plus a map pass and a read-out pass. On
  1 thread bk is 0.71x the state machine measured in the same run (0.465 vs 0.659) and
  blocked 0.51x (two passes). With the 2 CPUs the sandbox gets, bk reaches 1.30x and blocked
  0.97x at 100 MB.
- Not bandwidth-bound: copy moves 51–101 GB/s, 60–150x more than any mask method. The
  state machine is limited by one dependent table lookup per byte (~1.5 ns/byte); the
  scans by table lookups and the number of passes.
- 4 threads: cpu.max is a quota (200 ms CPU per 100 ms period), not a core count. A 10 MB
  run (≈7–12 ms on 4 threads) fits inside one period and really gets 4 host cores (bk 1.441,
  2.16x fsm); a 100 MB run exceeds the quota and is throttled (bk 0.895, about the 2-thread
  number). So "4 threads" numbers are bursts, not sustained 4-core throughput.

## Not tested

- No GPU, so the article's actual target is not measured; no comparison with simdjson.
- Sustained scaling beyond 2 CPUs (the shared sandbox fixes `--cpus 2`).
- x86: everything ran on aarch64 under Docker Desktop; CPU model and frequency are not visible.
- Real-world JSON (our generator's string/escape mix is synthetic); the later tokenizing
  steps of the GPU parser.
