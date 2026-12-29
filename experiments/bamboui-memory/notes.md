# bamboui-memory

## Question

bamboui.art says "BamboUI keeps animated memory under 40 MiB" (39.6 MiB RSS
for a 25-card dashboard scene, against 139.0 MiB for the same scene in egui,
measured on an Intel HD 2500 with the Vulkan loader restricted to the Intel
driver). Does that hold on a machine without a GPU, where both apps have to
draw through software Vulkan (Mesa lavapipe), and how do memory, CPU and frame
pacing compare with egui there?

## Setup

- Upstream: https://github.com/Scrakk-Team/bamboui (Apache-2.0, linked from
  bamboui.art), commit e884c61662c8fdb6d9f8746970a2a2143275a2c2 (2026-12-29).
- Scene: upstream `examples/random_bench` (unchanged), and an egui port of the
  same scene written for this experiment (`egui_bench/`, eframe 0.38.1 with
  wgpu, Vulkan backend forced as upstream did). The upstream egui crate is not
  published (it lives in a local folder of the author), so the port is ours:
  same seed, 25 cards, 32 bars, 1080x760, 60 Hz tick. Fonts differ (BamboUI
  embeds Inter; egui uses its default font).
- Dawn: built from source at 5d740418dea3c204d82fc369305bd5f8c76f1d49 (the
  commit of the v20261104.212356 release BamboUI's CMake pins). The prebuilt
  Dawn BamboUI downloads by default is x86_64-only; this machine is aarch64.
  Vulkan backend only, X11 only, static monolithic library + `tint` tool.
- Other sources, all shallow git clones verified against the commit:
  GLFW 3.4 7b6aead9, FreeType VER-2-13-2 920c5502, HarfBuzz 8.5.0 30485ee8,
  tree-sitter v0.25.10 da6fe9be, tree-sitter-cpp v0.23.4 f41e1a04. Dawn's own
  third-party deps via Dawn's `tools/fetch_dawn_dependencies.py` (commits in
  Dawn's DEPS).
- Runtime: the repo sandbox image (Ubuntu 24.04, Xvfb 21.1.12, Vulkan loader
  1.3.275, LLVM 20.1.2) + Mesa lavapipe 25.2.8-0ubuntu0.24.04.5
  (`libvulkan_lvp.so` copied from the signed Ubuntu package into the cache,
  selected with VK_DRIVER_FILES). `--network none`, 2 CPUs (CFS quota), 2 GB,
  cap-drop ALL, no-new-privileges.
- Builder image `build/Dockerfile`: the sandbox image + Ubuntu packages
  (cmake, ninja, clang-18, X11/ICU/FreeType/GL headers, mesa-vulkan-drivers).

## Security review

- Official repo confirmed from the site's GitHub link; org-owned, Apache-2.0.
- Prebuilt binaries committed upstream (`third_party/glfw/lib/libglfw.so*`,
  `assets/fonts/bamboo_font_blob.o`, `tools/__pycache__`) are deleted before
  the build; GLFW is built from source. The CMake build would download Dawn,
  GLFW, FreeType, HarfBuzz and tree-sitter at configure time: all of them are
  fetched beforehand at pinned commits and the build runs with
  `--network none` and `FETCHCONTENT_FULLY_DISCONNECTED=ON`.
- `src/text/font_fetcher.cpp` (Google Fonts) is only compiled in with OpenSSL;
  OpenSSL dev headers are not installed, and the runs are offline anyway.
- The repo also contains `node_modules/`, `up` scripts and an `.scrakk/`
  folder; none of them is run.
- Downloads: 1.5 GB of git checkouts on disk (Dawn's deps include DXC,
  protobuf etc. that its fetcher always pulls) + 552 MB of crates
  (Cargo.lock), a little over the ~2 GB guideline on disk; the transfer was
  smaller (shallow, compressed).

## Method

`bench/measure.py`, per app: 1 warm-up + 10 counted runs, each a fresh
process; settle 3 s after the window becomes viewable, then a 20 s sample
with the animation on. Outside measurements only:

- window viewable: `bench/frame_meter.c` polls the X tree every 1 ms
- FIRST_RENDER_US: printed by each app on entering its build/ui function
- CPU: utime+stime over the sample (% of one core)
- RSS max: VmRSS polled every 0.25 s; PSS from smaps_rollup at the end
- RSS by mapping at the end, grouped: lavapipe+LLVM code, lavapipe device
  memory (`/memfd:allocation`), app code, other files, anonymous
- frames: XDamage notifications on the window during the sample
  (DamageReportNonEmpty, re-armed per event) = presents that changed pixels

Control: BamboUI with `BAMBOO_VULKAN_ICD=0` (its ICD restriction off), 3 runs.
BamboUI honours a user-set VK_DRIVER_FILES and there is no DRM card in the
sandbox, so the restriction cannot act here; the control should not move.

Sanity checks fail the step: window found, FIRST_RENDER_US printed,
libvulkan_lvp.so mapped, 20-75 frames/s, process alive, screenshot has >50
colors, 10 counted runs per app.

## Results

Medians of 10 runs (min-max), from `sandbox/out/bamboui-memory/results/`
(`egui.json`, `bamboui.json`, `compare.json`; control `bamboui-icd0.json`,
reference `bamboui-rebuild.json`, 3 runs each).

| metric | egui 0.38.1 | BamboUI e884c61 |
|---|---:|---:|
| RSS max (MiB) | 124.55 (123.5-126) | 171.05 (170.3-171.9) |
| PSS (MiB) | 102.3 (100.7-103.2) | 149.45 (148.8-150.3) |
| of RSS: lavapipe + LLVM code | 63 | 63.4 |
| of RSS: lavapipe memfd | 12.8 | 39.2 |
| of RSS: app code | 8.8 | 14.2 |
| CPU (% of one core) | 137.75 (135.7-195.4) | 37.75 (36.7-38.6) |
| frames/s presented | 53.35 (48.9-53.7) | 55.45 (55.2-55.6) |
| frame interval p50 / p99 (ms) | 18.43 / 23.77 | 17.73 / 24.38 |
| FIRST_RENDER (ms) | 36.6 (23.8-56) | 21.75 (18.2-29.7) |
| window viewable (ms) | 56.5 (43.5-80.9) | 91.45 (85.2-140.7) |

- The site's "under 40 MiB" does not hold on lavapipe: BamboUI's max over 10
  runs is 171.9 MiB; minus lavapipe+LLVM code and memfd it is still 68.5 MiB.
- Control (BAMBOO_VULKAN_ICD=0): RSS 171.2 MiB, +0.1 %: no effect, as expected.
- Reference BENCH_LEGACY_REBUILD=1 (rebuild the tree every tick): CPU 64.0 %
  (63.6-64.3), RSS 175.8 MiB: per-tick rebuild explains part of the CPU gap
  to egui, not all of it.
- egui runs 7-10 jumped to 163.3-195.4 % CPU and ~49 fps (runs 1-6:
  135.7-138.0 %). The first full run (overwritten) showed the same late-run
  rise. Not seen with BamboUI; cause not isolated (shared host builds by other
  agents are outside the measurement lock; or something in egui/lavapipe).

## Caveats

- lavapipe is software rendering: its code (LLVM ~58 MiB) and its "VRAM"
  (memfd) are in the process RSS. On a real GPU the picture is different;
  this does not test the site's hardware number.
- nproc is 15 inside the container (CPU quota, not cpuset), so lavapipe
  starts ~15 rasterizer threads in both apps.
- The egui app is our port, not the upstream author's crate. Fonts differ.
- Frame counting sees only presents that change pixels; a present of an
  identical frame is not counted.
- 20 s samples (not 60 s) to keep the recorded run under 15 minutes.
