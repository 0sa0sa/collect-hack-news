#!/usr/bin/env bash
# Prepare everything `digest term bamboui-memory` measures, from the repo root:
#   bash experiments/bamboui-memory/prepare.sh
# Network is on only for the builder image (signed Ubuntu packages), the
# commit-pinned git fetch and `cargo fetch` (Cargo.lock). Every build runs
# with --network none under the same limits as the sandbox (2 CPUs, 2 GB).
set -euo pipefail
ROOT=$(pwd)
EXP=$ROOT/experiments/bamboui-memory
C=$ROOT/.cache/term/bamboui-memory
mkdir -p "$C"/{logs,bin,lvp,cargo}
chmod -R a+rwX "$C"
ISO=(--rm --cap-drop=ALL --security-opt no-new-privileges --memory 2g --cpus 2 --pids-limit 512
     --env HOME=/tmp/home --hostname sandbox -v "$EXP:/work/exp:ro" -v "$C:/work/cache")

docker build -q -t digest-sandbox "$ROOT/sandbox" >/dev/null
docker build -q -t bamboui-memory-build "$EXP/build" >/dev/null

# 1. fetch (network on): git sources at pinned commits, crates per Cargo.lock
docker run "${ISO[@]}" --entrypoint bash bamboui-memory-build /work/exp/build/fetch.sh
docker run "${ISO[@]}" --env CARGO_HOME=/work/cache/cargo --entrypoint bash digest-sandbox \
  -c 'cd /work/exp/egui_bench && cargo fetch --locked'

# 2. build (network off)
docker run "${ISO[@]}" --network none --entrypoint bash bamboui-memory-build /work/exp/build/build-dawn.sh
docker run "${ISO[@]}" --network none --entrypoint bash bamboui-memory-build /work/exp/build/build-bamboui.sh
docker run "${ISO[@]}" --network none --env CARGO_HOME=/work/cache/cargo --env CARGO_NET_OFFLINE=true \
  --env CARGO_TARGET_DIR=/work/cache/build/egui --entrypoint bash digest-sandbox \
  -c 'cd /work/exp/egui_bench && cargo build --release --locked -j 2'
docker run "${ISO[@]}" --network none --entrypoint bash bamboui-memory-build -c '
  gcc -O2 -Wall -o /work/cache/bin/frame_meter /work/exp/bench/frame_meter.c -lX11 -lXdamage
  cp /usr/lib/aarch64-linux-gnu/libvulkan_lvp.so /work/cache/lvp/
  sed "s|\"libvulkan_lvp.so\"|\"/work/cache/lvp/libvulkan_lvp.so\"|" /usr/share/vulkan/icd.d/lvp_icd.json > /work/cache/lvp/lvp_icd.json
  { for d in /work/cache/src/*/; do echo "$(basename "$d") $(git -C "$d" rev-parse HEAD)"; done
    dpkg-query -W -f="\${Package} \${Version}\n" mesa-vulkan-drivers libllvm20 clang-18 g++ cmake; } > /work/cache/build/bamboui/PINS
  cat /work/cache/build/bamboui/PINS'
