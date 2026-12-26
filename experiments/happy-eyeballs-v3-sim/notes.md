# happy-eyeballs-v3-sim: notes

Source item: "Happy Eyeballs v3 in Firefox", IETF 125 slides (Mozilla),
https://datatracker.ietf.org/meeting/125/materials/slides-125-happy-hev3-in-firefox-00.
Handson triage: `data/handson/2026-12-27.json`.

## Security review

- Read the slides (PDF) before any fetch. They describe a Rust library,
  github.com/mozilla/happy-eyeballs: "deterministic, no side-effects, abstract over I/O
  and time", MIT/Apache-2.0, no Firefox dependency.
- Read the library source at tag v2.0.0 (commit e1cafefc315469ffca8d4302523eb6f012147aa9,
  tag checked with the GitHub API) before building: ~2,200 lines in `src/lib.rs`, no
  `build.rs`, no network or file access; dependencies `thiserror`,
  `tracing`, `url` (+ their crates.io dependencies; no `unsafe` in the crate). Not on crates.io under its own name
  (the crates.io crate `happy-eyeballs` is an unrelated project), so it is a git dependency
  pinned by `rev`. The 38 crates.io packages are verified by Cargo against the
  `checksum` lines of `sim/Cargo.lock`; the lockfile was seeded from upstream's own
  Cargo.lock so the versions are the ones upstream tests with.
- The lockfile was resolved and `cargo fetch` run inside the sandbox container (network
  on only there). Every step of `steps.toml` runs with `--network none`. No socket is ever
  opened: DNS and connections are simulated events.
- Toolchain: the existing sandbox image (Rust 1.100.1; the crate needs >= 1.95).

## Question

Happy Eyeballs v3 (draft-ietf-happy-happyeyeballs-v3) adds HTTPS (SVCB) records, QUIC
(HTTP/3) and ECH to the IPv6/IPv4 racing of RFC 8305 (v2). What does that change in time
to first connection, in which scenarios does it help, and where does it cost?

## Setup

- `sim/src/model.rs`: scenario table (DNS answer delay and kind per record type, per-family
  RTT, TCP/UDP reachability: ok / blackhole / refused, HTTPS record contents: h3, ECH,
  hints, ECH rejection). TCP+TLS 1.3 = 2 RTT, QUIC = 1 RTT, refused = error after 1 RTT.
- `sim/src/machines.rs`: two baselines behind the crate's own `Input`/`Output` types.
  `Seq` = getaddrinfo-style (wait for both A and AAAA, one address at a time, IPv6 first,
  10 s connect timeout, 5 s resolver timeout: our assumptions). `V2` = RFC 8305 without
  HTTPS records (50 ms Resolution Delay, 250 ms Connection Attempt Delay, families
  interleaved).
- `sim/src/driver.rs`: discrete-event loop with a virtual clock (`Instant` base + virtual
  microseconds). The crate is driven exactly as its README says: call `process_output`
  until `None` or `Timer`, feed results with `process_input`.
- Algorithms: `seq`, `v2`, `v3` (crate defaults), `v3-noh3` (crate, `http_versions.h3 =
  false`), `v3-ctl` (control: crate, but the HTTPS query answers "no record" at the same
  moment as the first address answer; must equal `v2`).

## Method

1. `hesim check`: hand-computed expected values for seq/v2/v3 (e.g. v2 IPv6 blackhole =
   20 + 250 + 50 = 320 ms), the crate's first three outputs (HTTPS, AAAA, A queries, as on
   the slide), `v3-ctl == v2` on all 11 scenarios, and two identical passes (determinism).
   Any mismatch exits 1 and fails the step.
2. `hesim scenarios`: 11 fixed scenarios.
3. `hesim mc`: 10,000 random trials, seed 1, the same trials for every algorithm. DNS delay
   log-normal (median 25 ms, sigma 0.8 -> p75 ~43 ms, the slide's DNS p75 chart); per-family
   TCP+TLS time log-normal (median 73 ms, sigma 1.353 -> p99 1.7 s, the slide's connection
   establishment table), drawn once per family per trial; IPv6 broken 3 %, UDP blocked 5 %,
   HTTPS record with h3 40 % (assumptions).
4. `hesim sweep`: same trials, v3 with `connection_attempt_delay` 50..500 ms.
5. `hesim bench`: wall time per state-machine call including simulator bookkeeping,
   20,000 connections per rep, 1 warm-up + 11 reps, median and min-max.

## Results (sandbox/out/happy-eyeballs-v3-sim/results/)

Scenarios (virtual ms; `before/scenarios.json`, `after/scenarios.json`):

| scenario | seq | v2 | v3 | v3-ctl |
|---|---|---|---|---|
| healthy | 70 | 70 | 70 | 70 |
| v6-blackhole | 10070 | 320 | 320 | 320 |
| v6-refused | 95 | 95 | 95 | 95 |
| slow-aaaa | 350 | 120 | 120 | 120 |
| aaaa-lost | 5050 | 120 | 120 | 120 |
| slow-https | 70 | 70 | 120 | 70 |
| https-h3 | 70 | 70 | 45 (v6/h3) | 70 |
| h3-udp-blocked | 70 | 70 | 570 (3 attempts) | 70 |
| hints-slow-aaaa | 350 | 350 | 70 | 350 |
| ech | 70 | 70 | 70 (+ECH) | 70 |
| ech-retry | 70 | 70 | 120 (2 attempts, +ECH) | 70 |

Monte Carlo, 10,000 trials (`before/mc.json`, `after/mc.json`):

| algo | p50 | p90 | p99 | p99.9 | mean attempts | h3 wins |
|---|---|---|---|---|---|---|
| seq | 132.3 | 549.6 | 10177.6 | 10903.6 | 1.030 | 0 % |
| v2 | 112.3 | 339.5 | 614.1 | 1416.2 | 1.202 | 0 % |
| v3 | 107.5 | 339.9 | 703.6 | 1156.6 | 1.202 | 34.5 % |
| v3-noh3 | 121.4 | 348.2 | 619.8 | 1431.3 | 1.200 | 0 % |
| v3-ctl | 112.3 | 339.5 | 614.1 | 1416.2 | 1.202 | 0 % |

Sweep (`after/sweep.json`): CAD 50 ms -> p99 452.9, 1.649 attempts; 250 ms (default) ->
p99 703.6, 1.202; 500 ms -> p99 1125.9, 1.116. p50 107.5 from 100 ms up (97.0 at 50 ms).

Bench (`before/bench.json`, `after/bench.json`): v3 176.0 ns/call healthy (10 calls per
connection), 243.6 ns/call https-h3 (9 calls); v2 (ours) 124.8 ns/call healthy (7 calls).

## Caveats

- A model, not a measurement of Firefox or of any network. Timings are virtual; only the
  bench is wall time, and it includes our simulator's heap/hash-map bookkeeping.
- The latency mix is fitted to two numbers on the slides and the failure rates are made up;
  the MC shows mechanisms, not Firefox's real distribution. Per-family latencies are
  independent draws, which is why v4 wins ~20 % of v2 trials even with IPv6 healthy.
- No memory across connections (Firefox can remember that QUIC failed), no RTT-based
  delays, no proxy, no stale DNS (Optimistic DNS), one address per family.
- The v2 and seq baselines are ours; `v3-ctl == v2` everywhere shows our v2 behaves like the
  crate with HTTPS records taken out, not that it matches every RFC 8305 implementation.
