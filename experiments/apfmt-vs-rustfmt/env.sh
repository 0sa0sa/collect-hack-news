# Sourced by every step: the pinned rustfmt, apfmt (once built) and the toolchain's own cargo (no rustup proxy).
TC=$(echo /opt/rustup/toolchains/1.100.1-*)
export PATH=/tmp/apfmt/release:/work/cache/rustfmt/bin:$TC/bin:$PATH LD_LIBRARY_PATH=$TC/lib
