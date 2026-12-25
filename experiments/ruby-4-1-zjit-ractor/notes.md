# Ruby 4.0.10 vs 4.1.0: Ractor JSON, boot time, ZJIT vs YJIT

Source: "What's New in Ruby 4.1" (nithinbekal.com/posts/ruby-4-1/) and the official
release notes (ruby-lang.org/en/news/2026/12/25/ruby-4-1-0-released/).

## Question

1. Release notes: per-Ractor GC makes Ractors scale. Their benchmark (main generates
   20000 x N JSON docs, N workers parse; Ractor `send(move: true)` vs fork + pipe; json 3.3.2;
   16 CPUs) went 4.0 = 8.27 s -> 4.1 = 0.96 s at N=16, 0.68 -> 0.53 at N=2, 1.20 -> 0.53 at N=4.
   Does the gap show up here, with 2 CPUs?
2. Article: lazy loading of error_highlight / syntax_suggest / did_you_mean cuts boot
   (114 ms -> 30 ms on an M1 Pro, for "a Ruby script"). How much for `ruby -e 0`?
3. Release notes: ZJIT faster than YJIT on 30 of 49 rubybench benchmarks (excluding micro),
   ~3% slower on the 16 headline benchmarks. And on 4.0, where ZJIT was experimental?

## Setup

- Docker sandbox (`digest-sandbox`, Ubuntu 24.04, aarch64), `--cpus 2 --memory 2g --cap-drop=ALL`,
  every measured step `--network none`. Measurement lock held (no other experiment measuring).
- Ruby 4.0.10 and 4.1.0 built from the ruby-lang.org tarballs (sha256 from the release
  announcements, checked in fetch.sh), `--enable-yjit --enable-zjit`, rustc 1.100.1 from the image.
  No openssl/zlib/libyaml/libffi headers in the image, so those extensions are not built (not used).
- json 3.3.2 from rubygems.org (sha256 from the rubygems API), C extension built against each Ruby,
  put first on the load path by `before/ruby` / `after/ruby`. Same json for both versions.
- ruby-bench at commit ad736c2140ac3baa10b7fab4ed18f760f27a47d9 (codeload tarball, sha256 pinned).
  6 benchmarks that need no gems: optcarrot, rubykon, ruby-json, binarytrees, nbody, fannkuchredux
  (all in the "Other" category of benchmarks.yml, not headline).

## Method

- `bench/ractor_json.rb`: mode ractor|fork, N = 1, 2, 4, 20000 docs per worker (~450 bytes each).
  `inline` = main generates each doc right before handing it over (timed region includes generation,
  the literal reading of the release notes); `pre` = docs generated before the clock (hand-off + parse).
  Checksum of every parsed doc is verified; wrong count or checksum aborts. Fresh process per run,
  1 warm-up + 10 runs, median/min/max.
- Boot: `ruby -e 0`, `ruby --disable-gems -e 0` (control: RubyGems and the error gems not loaded),
  `ruby -e 'putz 1'` (NameError, must print "Did you mean?"). 3 warm-ups + 20 runs, wall time
  from Python `perf_counter` around `subprocess.run`. Binary called directly (no wrapper).
- JIT: ruby-bench's own harness, `WARMUP_ITRS=5 MIN_BENCH_ITRS=10 MIN_BENCH_TIME=0`, interpreter /
  `--yjit` / `--zjit`, one process each; median of the 10 timed iterations. RUBY_DESCRIPTION in the
  result JSON must show the right JIT, else the step fails.

## Results (run 2 = sandbox/out/ruby-4-1-zjit-ractor/*/results/*.json; run 1 = earlier whole run)

Ractor / fork, median seconds, 4.0.10 -> 4.1.0 (speed-up):

| | run 2 | run 1 |
|---|---|---|
| inline ractor N=1 | 0.095 -> 0.098 (0.98x) | 0.095 -> 0.074 (1.28x) |
| inline ractor N=2 | 0.235 -> 0.174 (1.35x) | 0.246 -> 0.145 (1.69x) |
| inline ractor N=4 | 0.802 -> 0.390 (2.05x) | 0.836 -> 0.282 (2.96x) |
| inline fork N=4 | 0.494 -> 0.487 (1.01x) | 0.478 -> 0.470 (1.02x) |
| pre ractor N=4 | 0.314 -> 0.176 (1.78x) | 0.341 -> 0.171 (1.99x) |
| pre fork N=4 | 0.201 -> 0.171 (1.18x) | 0.207 -> 0.166 (1.25x) |

Boot, median ms, 4.0.10 -> 4.1.0:

| | run 2 | run 1 |
|---|---|---|
| ruby -e 0 | 26.6 -> 19.4 (1.37x) | 24.3 -> 14.2 (1.71x) |
| ruby --disable-gems -e 0 | 3.5 -> 4.8 | 3.3 -> 2.9 |
| NameError + did_you_mean | 44.5 -> 24.9 (1.79x) | 39.5 -> 20.6 (1.92x) |

ZJIT time / YJIT time (median of 10 iterations), run 2 (run 1):

| bench | 4.0.10 | 4.1.0 |
|---|---|---|
| optcarrot | 4.22 (3.23) | 0.90 (0.90) |
| rubykon | 1.66 (1.53) | 0.84 (0.79) |
| ruby-json | 1.14 (1.12) | 1.09 (0.96) |
| binarytrees | 2.02 (1.97) | 0.62 (0.66) |
| nbody | 2.32 (2.50) | 1.04 (1.05) |
| fannkuchredux | 1.00 (1.00) | 1.01 (1.01) |

Max RSS, 4.1 YJIT vs ZJIT: within 1.4 MiB on every benchmark (e.g. optcarrot 53.1 vs 53.5 MiB).

## Caveats

- 2 CPUs (Docker CPU quota; `nproc` still reports 15). N=4 is oversubscribed; we cannot reproduce
  the N=8/16 points where the release notes show the biggest gap.
- The release notes publish no benchmark code; ours is rebuilt from the prose. Doc shape and size are ours.
- Absolute times move between whole runs by up to ~40% (the host was also rendering videos for
  other posts; the measurement lock only serialises measurements). Ratios within a run are steadier;
  cross-version comparisons of interpreter/YJIT speed are NOT stable here and are not claimed.
- One process per JIT condition; ZJIT warm-up (minutes on large apps per railsatscale) not studied.
- fannkuchredux shows ~no JIT effect in any mode: most of its time is in C methods; treat as a tie.
- 6 gem-free benchmarks are not the 49-benchmark rubybench suite; no headline (Rails etc.) benchmark ran.
- Boot: did not reproduce the article's script; `ruby -e 0` plus a NameError are our stand-ins.
