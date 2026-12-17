# apfmt-vs-rustfmt: notes

Source item: "apfmt: A Pretty Expressive Rust formatter" (2026-12-11; Lobsters, 40 points, 10 comments,
fit 0.472, rank 91 of 146 in data/daily/2026-12-16.json). Triage: `data/handson/2026-12-16.json`.

## Security review

- Read the article, then apfmt's sources at commit fc86b38 before building: no `build.rs`, no proc macro, no
  network code, the only subprocess is `cargo metadata`, the only write is the formatted file.
- Dependencies are locked by its Cargo.lock. Ten locked crates have a `build.rs` (libc, borsh, serde, serde_core,
  serde_json, proc-macro2, quote, crossbeam-utils, zmij, memoffset); a search for subprocesses and network found
  only version probes (rustc, freebsd-version, emcc). Proc macros: clap_derive, serde_derive.
- rustfmt is the official component of Rust 1.100.1 (SHA-256 from the release channel manifest).
- Downloads about 230 MB, only in `[fetch]`. apfmt is compiled and everything is measured with `--network none`.
- `cargo check` of ripgrep, serde and tokio runs their dependencies' build scripts, also without network. serde and
  tokio have no Cargo.lock of their own; `locks/` holds ours.

## Method

- One config for both tools: `max_width = 100`, `style_edition = "2024"` (rustfmt would otherwise use the 2021
  style for serde and tokio). The projects' own rustfmt.toml files are not used.
- Per-file runs through stdin for everything but the timing: `cargo fmt` and `cargo apfmt` both reach only 414 of
  tokio's 811 files (modules declared inside macro calls).
- Two inputs: `orig` (as published) and `flat` (every whitespace run one space; line breaks kept only next to
  comments, blank lines kept). `prep` asserts that flattening keeps all tokens and comments.
- `cases.rs`: 50 comment positions, 5 in each of 10 groups, written before either tool was run on them. Two were
  edited before the first run because they had no unspaced comma, the marker that shows whether code was formatted.
- `check`: own Python lexer (`rslex.py`). Allowed differences are put into one form (trailing commas, last `;` of a
  block, braces of a single-expression closure or match arm, order of use/mod runs), then token trees must be equal.
  These rules were written while looking at what the two tools change. Control: one random token deleted per file
  must be noticed.
- `time`: cargo commands on already formatted trees, 2 warm-up + 20 rounds, random order in each round.

## Results (sandbox/out/apfmt-vs-rustfmt/results/)

| | rustfmt | apfmt |
|---|---|---|
| 50 cases: formatted with all comments / left as written / comment lost | 20 / 17 / 13 | 50 / 0 / 0 |
| comments kept in the 50 cases | 75/97 | 97/97 |
| comments lost in 1,124 files (74,788 comments) | 0 | 0 |
| lines, orig | 289,702 | 289,546 |
| lines over 100 columns, orig | 817 | 818 |
| lines, flat | 277,392 | 278,948 |
| lines over 100 columns, flat | 1,924 | 1,885 |
| files changed by a second run | 0 | 0 |
| warnings (orig) | 0 | 52 |
| same code (orig and flat) | 1,124/1,124 | 1,124/1,124 |

Identical output from both tools on orig: 832 of 1,124 files.

Time, median ms (ratio to cargo fmt), 2 CPUs:

| | cargo fmt | cargo apfmt | cargo apfmt -j 1 |
|---|---|---|---|
| ripgrep | 155.5 | 259.2 (1.67) | 473.1 (3.04) |
| serde | 102.9 | 82.7 (0.80) | 157.5 (1.53) |
| tokio | 215.2 | 338.3 (1.57) | 609.9 (2.83) |

Two more timing runs (`repeat.sh`, sandbox/out/.../repeats/): apfmt/rustfmt ripgrep 1.65 and 1.61, serde 0.83 and
0.79, tokio 1.65 and 1.59. The same command measured twice differs by at most 1.6%.

## Caveats

- The article's speed claim is for 16 cores. Only 2 CPUs were available here, so it is not refuted, only not reproduced.
- The published crates are already close to rustfmt's layout, so "no comment lost" there is weak evidence for rustfmt.
- The 50 cases say nothing about how often such comments occur.
- `check` ignores the last `;` of a block (apfmt adds 153 net, rustfmt 31); `cargo check` covers that, for Linux
  arm64 code only.
- The `wide_code` field in format.json (long lines with no string or comment) is mostly macro bodies; not used in the post.
