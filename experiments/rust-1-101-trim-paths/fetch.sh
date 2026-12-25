#!/usr/bin/env bash
# The only script with network (steps.toml [fetch]). Downloads the official Rust 1.101.0
# rustc / cargo / rust-std tarballs for aarch64 Linux from static.rust-lang.org, checks each
# against the SHA-256 pinned below (copied from channel-rust-1.101.0.toml, whose own sha256 is
# b750ac42a1da37e4f7cb272b27926dccfd7832a5c502ec5706a4bb9c6e1f441f), and installs them into
# /work/cache/rust-1.101.0 with the tarballs' own install.sh. Nothing is compiled here.
# Rust 1.100.1 (Before) is the toolchain already in the sandbox image. No crates.io dependency.
set -euo pipefail
C=/work/cache; P=$C/rust-1.101.0; D=https://static.rust-lang.org/dist/2026-12-24
if [ -x "$P/bin/rustc" ] && "$P/bin/rustc" --version | grep -q '^rustc 1.101.0 '; then
  echo "rust 1.101.0 already in cache"; exit 0
fi
get() {  # name sha256
  curl -fsSL -o "/tmp/$1.tar.xz" "$D/$1.tar.xz"
  echo "$2  /tmp/$1.tar.xz" | sha256sum -c -
  tar -C /tmp -xJf "/tmp/$1.tar.xz"
}
get rustc-1.101.0-aarch64-unknown-linux-gnu    accc191a7172350b5e14938f3469e56eabd61be07633546dbd7d8191d226a16a
get cargo-1.101.0-aarch64-unknown-linux-gnu    4fcfeadf7d1bf075a53fc34f2aa9bbecb8e31eb67b94703238b7c74ce6583dd8
get rust-std-1.101.0-aarch64-unknown-linux-gnu dab6c2ead08407a4c2ab2b28939811caa30d52d5119ef514f38cbef621748926
rm -rf "$P"
for c in rustc cargo rust-std; do
  bash "/tmp/$c-1.101.0-aarch64-unknown-linux-gnu/install.sh" --prefix="$P" --disable-ldconfig >/dev/null
done
"$P/bin/rustc" --version; "$P/bin/cargo" --version
