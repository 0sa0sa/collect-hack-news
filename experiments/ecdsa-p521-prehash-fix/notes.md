# ecdsa-p521-prehash-fix: notes

Source item: RUSTSEC-2026-0675 "ecdsa: P-521 prehash signing reuses the RFC 6979 nonce and
discloses the private key" (Lobsters, 2026-12-14, fit 0.228). Read before running: the
advisory, the report RustCrypto/signatures#1450 and the fix #1451 (merge 001f65dc).

## Question

ecdsa 0.17.0 converts a P-521 prehash of 66+ bytes to the signed integer z with the *low*
521 bits of its first 66 bytes, while its RFC 6979 nonce derivation (rfc6979 0.6.0
`bits2octets`) uses the *leftmost* 521 bits as the specs say. Do the two symptoms the
advisory names show up with a throwaway key, and does 0.17.1 remove them?

1. Signatures over 66+ byte prehashes do not interoperate with a conforming implementation.
2. Two different prehashes that agree on the leftmost 521 bits give the same r (same k)
   with different s.

## Safety line (decided before writing code)

- Only keys generated inside the sandbox: a throwaway P-521 key from a fixed public seed
  (SplitMix64) for Rust, and a fresh `crypto/rand` key in Go. The RFC 6979 A.2.7 test key
  is a published test vector.
- We count r/s equality and verification results. No code or formula that derives a
  private key from signatures was written or run. The program never prints a private key
  or a whole signature (examples show 8-byte prefixes of r and s only), and the signature
  files are not copied to sandbox/out (only JSON counts and the public key).
- The post explains the consequence in two sentences citing the advisory; no exploitation
  steps.
- Network only in `[fetch]` (`cargo fetch --locked`); every step runs `--network none`.
  No build scripts fetch anything; Go side is stdlib only.

## Setup

- before/: `ecdsa =0.17.0`, `p521 =0.14.0` (both yanked; selected with
  `cargo update --precise`). after/: `ecdsa =0.17.1`, `p521 =0.14.1`. The two Cargo.lock
  files differ only in those two packages (rfc6979 0.6.0, elliptic-curve 0.14.3,
  crypto-bigint 0.7.12 on both sides). Same `src/main.rs` for both.
- gocheck/: Go 1.27.5 `crypto/ecdsa` `Verify` / `Sign` (truncates long hashes to the
  leftmost bits, FIPS 186-5).
- Rust 1.100.1, linux/arm64 container on an Apple Silicon host, 2 CPUs, 2 GB.

## Method

- `p521lab sanity`: RFC 6979 A.2.7 (P-521, SHA-512, "sample") must match; sign/verify round
  trip; flipped-bit prehash rejected; determinism. Prints `SANITY FAIL` and exits 1 otherwise.
- `p521lab sign`: 1,000 seeded random prehashes each of 64/66/72/128 bytes, `sign_prehash`
  (RFC 6979). `gocheck verify` checks them. `gocheck sign` + `p521lab verify`: the reverse.
- `p521lab pairs`: 3 groups x 1,000 pairs: (low7) 66 B, last byte XOR 1..127; (tail) 72 B,
  one byte in 67..72 changed (control: ignored by both versions); (random) independent
  66 B (control). Count r same & s differs / identical / r differs.
- `compare.py` (after side): byte-identical signatures between versions per length, plus
  harness invariants (same inputs and key both sides, 64 B accepted both ways on both
  versions, controls as expected); `SANITY FAIL` + exit 1 otherwise.
- `p521lab bench`: 10 warm-up, then 100 interleaved samples of one `sign_prehash` at 64 B
  and 66 B. `repeat.py 10`: 10 more whole runs (fresh container each, both versions,
  alternating order), same lock.

## Results (run recorded for the post: sandbox/out/ecdsa-p521-prehash-fix/run.json)

| | 0.17.0 | 0.17.1 |
|---|---|---|
| Go accepts Rust sigs, 64 / 66 / 72 / 128 B | 1000 / 0 / 0 / 0 (of 1000) | 1000 / 1000 / 1000 / 1000 |
| Rust accepts Go sigs, 64 / 66 / 72 / 128 B | 1000 / 0 / 0 / 0 | 1000 / 1000 / 1000 / 1000 |
| Own sign -> own verify, all lengths | 1000/1000 each | 1000/1000 each |
| low7 pairs: r same & s differs / identical / r differs | 1000 / 0 / 0 | 0 / 1000 / 0 |
| tail pairs (control) | 0 / 1000 / 0 | 0 / 1000 / 0 |
| random pairs (control) | 0 / 0 / 1000 | 0 / 0 / 1000 |
| identical to 0.17.0, 64 / 66 / 72 / 128 B | - | 1000 / 0 / 0 / 0 |
| sign_prehash median us (min-max), 64 B | 402.5 (355.8-670.7) | 395.0 (343.5-712.8) |
| sign_prehash median us (min-max), 66 B | 401.4 (360.6-601.2) | 398.0 (343.5-592.8) |

Whole-run variance (`repeat.py 10`, repeats/summary.json): median of the 10 run medians
0.17.0 340.7 / 342.3 us (64 / 66 B), 0.17.1 344.5 / 343.8 us; run medians range 333.8-527.3
(run 1 slow for both versions). 0.17.1 / 0.17.0 at 66 B within a run: 0.980-1.127, 9 of 10
runs within +-2.2 %. No speed difference attributable to the fix.

## Caveats

- Key recovery is not demonstrated (on purpose); the consequence rests on the advisory.
- 65-byte prehashes, rc versions, randomized signing and `recover_from_prehash` not tested.
- Only one conforming implementation (Go). Timing on a VM with unpinned frequency.
