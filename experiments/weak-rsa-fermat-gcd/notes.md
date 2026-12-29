# weak-rsa-fermat-gcd

## Question

The article (blog.hboeck.de, 2026-12-28) reports passport-issuing certificates whose 2048-bit RSA
keys fall to Fermat factoring (primes too close) or share a prime with another key (found with a
batch GCD), and says badkeys always detects Fermat keys but finds shared primes only if it knows
the primes. With keys we generate ourselves: how far apart may the primes be before badkeys'
Fermat check stops seeing them, how does Fermat's cost grow with the gap, does badkeys catch
shared primes on its own, and what does a batch GCD over the set cost as the set grows?

## Safety review (before any fetch)

- Only synthetic keys generated inside the sandbox from fixed text seeds (`lab/keys.py`). No real
  certificate, ICAO master list or published key is fetched, read or factored.
- No private key (p, q, d) is written to disk or printed. Steps pass only public moduli between
  each other (`work/keys.json`, `work/bulk.json`, inside the container's temporary workspace,
  not copied out). Result files hold counts and timings only. Nothing key-like is committed: the
  repository has the generator and the seeds.
- badkeys 0.0.24 and its dependencies from PyPI, pinned by version and sha256 (`requirements.txt`,
  hashes cross-checked against PyPI's JSON API; badkeys' wheel hash matches the published one).
  Wheels only (`--only-binary=:all:`), no install-time code download. Fetched in `[fetch]` only;
  every step runs with `--network none`.
- badkeys' `blocklist` check is left out: it needs a separate download (`--update-bl`). Its other
  default checks run offline; `sharedprimes` uses the table of known primes shipped in the wheel.

## Setup

- Sandbox image (Ubuntu 24.04, Python 3.12.3, aarch64), 2 CPUs, 2 GB, `--cap-drop=ALL`.
- badkeys 0.0.24, gmpy2 2.3.2, cryptography 51.0.1, pyopenssl 26.5.1.
- Keys: 2048-bit n = p*q, e = 65537, each prime = next_prime of a 1024-bit seeded random number
  with the top two bits set.
  - close: q = next_prime(p + 2^k), k in {500, 508, 512, 514, 515, 516, 517, 518, 520, 522, 524, 526}, 20 keys each (240)
  - shared: 50 pairs (p*q1, p*q2) (100 keys)
  - normal: 1,000 keys (control)
  - bulk: 8,660 more normal keys, only for the scaling run (10,000 moduli in all)

## Method

- before: badkeys `checkpubkey` (PEM built from n, e) with every default check but `blocklist`,
  on all 1,340 keys. Our own Fermat (same start and round count as badkeys' check) on 5 keys per
  k: 1 warm-up + 10 timed runs per key (3 for k = 526); 5 normal keys with a 1,000,000-round cap.
- after: batch GCD (product tree + remainder tree, gmpy2) over the 1,340 keys; then the 50 primes
  it found are multiplied into badkeys' loaded `sharedprimes` table (`_moduli[2048]`, an internal)
  and badkeys runs again. Scaling: batch GCD at 100/1,000/10,000 keys (10/10/5 runs) and pairwise
  GCD at 100/1,000/3,000 (10/3/1 runs), each set with about 1% shared-prime keys (100 keys: 1 pair).
- Sanity step (fails with `SANITY FAIL`, exit 1): generator determinism and sizes, q - p in
  [2^k, 2^k * 1.007), Fermat recovers the right p, q, rounds match the estimate (q-p)^2/(8 sqrt n)
  within 1, batch GCD = pairwise GCD = planted primes on a small set, badkeys version, badkeys
  flags a 2^500-gap key and a small-factor modulus and passes a normal key. Every measuring step
  also fails loudly if a method finds anything other than the planted keys, and the badkeys step
  fails if its fermat verdict disagrees with our own <= 100-round Fermat on any close key.
- Two whole runs of `digest term` under the measurement lock (run 1 is in
  `sandbox/out/weak-rsa-fermat-gcd/repeats/run1/`; it had no shared pair in the 100-key subset,
  a bug fixed before run 2). Numbers below are from run 2 (`sandbox/out/weak-rsa-fermat-gcd/`).

## Results (run 2)

badkeys 0.0.24, per group (`lab/results/before/badkeys.json`):

| group | keys | detected | check |
|---|---|---|---|
| close primes | 240 | 120 (50.0%) | fermat |
| shared prime | 100 | 0 | - |
| normal | 1,000 | 0 | - |

Per k (20 keys each): 2^500 to 2^516 all 20/20, 2^517 and above 0/20. Fermat rounds (median of
5 keys): 2^516 = 36, 2^517 = 141; badkeys stops after 100.

Fermat (`lab/results/before/fermat.json`), median rounds / median time per full factoring:

| k | rounds | time |
|---|---|---|
| 500, 508, 512 | 1 | 0.9 us |
| 514 | 3 | 1.1 us |
| 515 | 10 | 1.8 us |
| 516 | 36 | 4.7 us |
| 517 | 141 | 15.1 us |
| 518 | 586 | 61.0 us |
| 520 | 9,182 | 0.976 ms |
| 522 | 159,398 | 16.8 ms |
| 524 | 2,370,275 | 259.8 ms |
| 526 | 38,138,579 | 4.22 s |

Normal keys (gap 2^1019.1 to 2^1021.6): not found in 1,000,000 rounds (0.118-0.122 s each);
estimate 2^1011.3 rounds or more.

Batch GCD over the 1,340 keys (`lab/results/after/batch.json`): 0.166 s; found exactly the 100
shared-prime keys, 0 close, 0 normal. badkeys after adding the 50 found primes: shared 0 -> 100/100,
close 120 -> 120, normal 0 -> 0.

Scaling (`lab/results/after/scale.json`), median (min-max):

| keys | batch GCD | pairwise GCD |
|---|---|---|
| 100 | 5.3 ms (5.2-5.4, 10 runs) | 37.9 ms (36.8-39.5, 10 runs) |
| 1,000 | 122.9 ms (116.6-126.6, 10 runs) | 3.922 s (3.893-3.968, 3 runs) |
| 3,000 | - | 35.44 s (1 run) |
| 10,000 | 2.154 s (2.142-2.286, 5 runs) | - |

Run 1 vs run 2: Fermat 2^524 266.9 vs 259.8 ms, 2^526 4.352 vs 4.219 s; batch 10,000 2.196 vs
2.154 s; pairwise 1,000 3.896 vs 3.922 s, 3,000 35.62 vs 35.44 s. All counts identical.

## Caveats

- Gaps are exactly 2^k (+ a small next_prime step), so per-level detection is all or nothing; a
  real broken generator would spread gaps. The threshold is a property of badkeys' 100-round cap:
  rounds ~ (q-p)^2 / (8 sqrt n), so the cut sits between 2^516 and 2^517 for 2048-bit keys.
- Python loop + gmpy2, 2 CPUs; a C implementation (the article used fastgcd for the GCD) would
  be faster in absolute terms. Pairwise GCD was not run at 10,000 keys; batch GCD not at 3,000.
- Injecting primes into badkeys' internal table imitates what a badkeys release with new primes
  does; it is not a supported API.
- Not tested: badkeys' blocklist check, ROCA, other key sizes, real certificates (deliberately).
