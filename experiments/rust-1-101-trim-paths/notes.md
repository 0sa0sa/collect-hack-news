# rust-1-101-trim-paths: notes

Source item: "Announcing Rust 1.101.0" (blog.rust-lang.org, 2026-12-24; Lobsters
https://lobste.rs/s/ccll5t/announcing_rust_1_101_0, HN https://news.ycombinator.com/item?id=51037898).
Handson triage: `data/handson/2026-12-26.json`.

## Security review

- Read the announcement itself before anything ran. The experiment builds our own two tiny
  crates (no crates.io dependency) and inspects the binaries. Nothing touches a system we do
  not own; no account, key, GPU.
- Toolchains: Before = Rust 1.100.1 already in the sandbox image (rustup minimal). After = the
  official Rust 1.101.0 `rustc`, `cargo` and `rust-std` tarballs for aarch64-unknown-linux-gnu
  from static.rust-lang.org/dist/2026-12-24/, each checked against the SHA-256 in
  `channel-rust-1.101.0.toml` (pinned in `fetch.sh`; the manifest's own sha256 is
  b750ac42…441f). About 100 MB in total. Installed with the tarballs' own `install.sh` into
  the cache volume, inside the container. No rustup self-update, no `curl | sh`.
- Network only in `[fetch]` (`fetch.sh`). Every step runs with `--network none`.

## Question

Rust 1.101 stabilizes Cargo's `trim-paths` profile option ("removes absolute paths such as
user names or home directories from build outputs; supports privacy and reproducible
builds"). Concretely: (1) how many absolute build-directory paths does a release binary
carry today, with and without debug info; (2) does `trim-paths = "object"` remove all of
them; (3) do builds of the same source from different directories become byte-identical;
(4) what changes for the user (panic messages, DWARF comp_dir); (5) does it cost build time.
Side question: the newly stable `#[optimize(speed|size|none)]` on one function.

## Setup

- `proj/` (package `pathdemo`, its own `[workspace]`) depends on `helper/` via
  `path = "../helper"`: a path dependency outside the workspace, the same category as a
  vendored or registry crate. `helper::checked_div` panics on 0; `where` prints `file!()` of
  both crates; the default mode prints an FNV-1a checksum (sanity check).
- Three build directories that differ only in the "user": `/tmp/u/alice/`, `/tmp/u/bob/`,
  `/tmp/u/carol/src/work/` (fresh copies, fresh target dirs).
- Variants: `cargo build --release` (debug info off, the default) and with
  `--config profile.release.debug=true`; each without and with
  `--config 'profile.release.trim-paths="object"'`. Passed with `--config` so Cargo.toml is
  the same file for both toolchains (a trim-paths key in Cargo.toml would break 1.100).
- Container: digest-sandbox image, linux/arm64 on an Apple Silicon Mac (Docker Desktop VM),
  `--cpus 2`, `--memory 2g`, `--cap-drop=ALL`, `--network none`.

## Method (`measure.py`)

Per variant: one build per directory → sha256, size, number of `strings -a -n 6` lines
containing `/tmp/u/`, raw occurrences of the bytes `/tmp/u/`, panic location, DW_AT_comp_dir
values. Then 1 warm-up + 10 clean builds (target dir removed) in the alice directory: wall
time and whether all 10 binaries are identical (control: same directory must give the same
hash, otherwise differences across directories would mean nothing). Sanity checks exit 1 on
a wrong rustc version, a wrong checksum, or a no-trim build without any `/tmp/u/` path.

`#[optimize]`: `opt/` has the same kernel (sum of squares with a data-dependent branch, 1 Mi
u32) four times — no attribute, speed, size, none — `#[inline(never)]`, `#[no_mangle]`.
`nm -S` sizes, objdump instruction / `bl` counts, then 3 warm-up calls each and 15
interleaved rounds of 8 calls; median, min, max µs per call. All four answers asserted equal.

## Results (recorded run, `sandbox/out/rust-1-101-trim-paths/{before,after}/results/`)

| toolchain | variant | bytes (alice) | strings with /tmp/u/ | 3 dirs same sha256 | 10 rebuilds same | build s median (min-max) |
|---|---|---|---|---|---|---|
| 1.100.1 | release | 470376 | 2 | no | yes | 0.087 (0.084-0.093) |
| 1.100.1 | release + trim | build fails: "feature `trim-paths` is required" (exit 101) | | | | |
| 1.100.1 | debug | 4609712 | 6 | no | yes | 0.104 (0.099-0.111) |
| 1.101.0 | release | 469904 | 2 | no | yes | 0.091 (0.087-0.102) |
| 1.101.0 | release + trim | 469904 | 0 | yes (348c9663b744285e…) | yes | 0.089 (0.086-0.091) |
| 1.101.0 | debug | 4750168 | 6 | no | yes | 0.114 (0.110-0.119) |
| 1.101.0 | debug + trim | 4750160 | 0 | yes (f89af036d860369b…) | yes | 0.115 (0.111-0.126) |

- Panic location: `/tmp/u/alice/helper/src/lib.rs:15:9` → `/cargo/deps/helper-0.1.0/src/lib.rs:15:9`.
  `file!()` in the workspace crate was `src/main.rs` (relative) in every variant: Cargo
  already passes workspace members by relative path; the leak is in non-workspace crates.
- DWARF comp_dir without trim: `/tmp/u/alice/proj`, `/tmp/u/alice/helper`, `/rustc/<hash>`;
  with trim: `.`, `/cargo/deps/helper-0.1.0`, `/rustc/<hash>`.
- The 6 strings in debug builds: the panic path (twice; once glued to the message), helper's
  dir, proj's dir, and a codegen-unit name `<helper path>/@/helper.<hash>-cgu.0`.
- The trimmed binaries' sha256 were the same in all three whole runs (prototype, run 2, recorded run).
- Build time: no difference beyond run-to-run noise; the crates are tiny (~0.1 s builds), so
  this says nothing about large projects.

`#[optimize]` (1.101.0, opt-level 3; recorded run):

| fn | bytes | instructions | calls | µs/call median (min-max), 15 rounds |
|---|---|---|---|---|
| default | 580 | 145 (NEON) | 0 | 198.724 (190.443-236.203) |
| speed | 580 (same address as default) | 145 | 0 | 203.537 (193.031-343.771) |
| size | 48 | 12 | 0 | 380.016 (350.224-453.459) |
| none | 136 | 34 | 2 (into_iter, Iterator::next) | 4059.019 (3949.118-4339.957) |

On 1.100.1 the same crate fails with 3 × E0658 ("the `optimize` attribute is an experimental feature").
default and speed compiled to identical code and were merged into one symbol: their timing
difference (198.7 vs 203.5 µs) is pure noise and serves as a control.

## Caveats / not tested

- No crates.io dependency (would need a vendored registry); the RFC says registry crates are
  remapped like our out-of-workspace path dependency, but we did not check it.
- No debugger / profiler / crash reporter / coverage tool was tried on trimmed binaries (none
  in the image); the announcement asks for reports of breakage there.
- Only `trim-paths = "object"`, only Linux (ELF, unpacked debuginfo), only one tiny crate.
- `build.profile`: not measured (the triage plan's dev vs debug build time). In 1.101 the dev
  profile has not changed yet, so there is nothing to compare.
- `#[optimize]` is a hint; one kernel at one opt-level is not a general statement.
