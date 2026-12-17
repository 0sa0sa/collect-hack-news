#!/usr/bin/env bash
# The only script with network (steps.toml [fetch]). Everything lands in /work/cache
# (host .cache/term/apfmt-vs-rustfmt/) and is checked against a pinned commit or SHA-256.
# Nothing is compiled here: apfmt is built in a step, with --network none.
set -euo pipefail
C=/work/cache; S=$C/src; mkdir -p "$S"

pin() {  # url commit dir
  if [ ! -d "$3/.git" ]; then
    git init -q "$3"; git -C "$3" fetch -q --depth 1 "$1" "$2"; git -C "$3" checkout -q FETCH_HEAD
  fi
  test "$(git -C "$3" rev-parse HEAD)" = "$2" || { echo "unexpected commit in $3" >&2; exit 1; }
  echo "$(basename "$3") $2"
}
pin https://github.com/spirali/apfmt      fc86b3873af954ca354fea5aa42726f1f32f6066 "$S/apfmt"    # main, 2026-12-16 (0.2.0 + fixes)
pin https://github.com/BurntSushi/ripgrep 669cb4c755db20b26c3af3d923c042ae224c7496 "$S/ripgrep"  # tag 16.0.0
pin https://github.com/serde-rs/serde     0233d417233589e5429d6235cacdb93d738d543a "$S/serde"    # tag v1.0.230
pin https://github.com/tokio-rs/tokio     6eb667dfcfb290b906e40949bb2eccf27a6212fc "$S/tokio"    # tag tokio-1.54.2

# rustfmt is not in the image's minimal toolchain: the official component of the same Rust 1.100.1.
R=rustfmt-1.100.1-aarch64-unknown-linux-gnu
if [ ! -x "$C/rustfmt/bin/rustfmt" ]; then
  curl -fsSL -o "/tmp/$R.tar.xz" "https://static.rust-lang.org/dist/2026-11-27/$R.tar.xz"
  echo "c6a64e6b7fd254fb1aa30c64dc41df583f55a3366f42831b1a2d3103701eeea4  /tmp/$R.tar.xz" | sha256sum -c -
  tar -C /tmp -xJf "/tmp/$R.tar.xz"
  mkdir -p "$C/rustfmt" && cp -r "/tmp/$R/rustfmt-preview/bin" "$C/rustfmt/"
fi
cargo fetch --locked --manifest-path "$S/apfmt/Cargo.toml"

# Dependencies of the crates themselves, for the `cargo check` of the formatted code. serde and tokio do not
# commit a Cargo.lock: ours are in locks/ (written once by `cargo generate-lockfile`, then --locked).
for c in ripgrep serde tokio; do
  [ -f "locks/$c.lock" ] && cp "locks/$c.lock" "$S/$c/Cargo.lock"
  cargo fetch --locked --target aarch64-unknown-linux-gnu --manifest-path "$S/$c/Cargo.toml"
done
