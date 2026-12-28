# dav1d 1.5.5 vs 1.6.0 "Concorde": the new scheduler at 1-8 threads

Article: https://jbkempf.com/blog/2026/dav1d-1.6.0/ (HN: https://news.ycombinator.com/item?id=51071146)

## Question

dav1d 1.6.0 rewrote the frame/tile task scheduler to be mostly lock-free and to wake a
thread only when there is work. The article reports 64 threads: ~1,500 -> ~2,120 fps
(+40 %), 32 threads +12 %, 4-8 threads +2-3 %, context switches at 64 threads /20,
and peak memory with frame threading -6 to -17 % at 1080p. What does this look like on
the small thread counts a sandbox with a 2-CPU quota can test, and is the output
unchanged?

## Setup

- Docker sandbox (digest-sandbox image, Ubuntu 24.04, aarch64 Linux VM on an Apple
  Silicon Mac, 15 vCPUs visible, `--cpus 2` CFS quota, 2 GB memory, all caps dropped).
- Fetch (network on, `fetch.sh`): dav1d from code.videolan.org at tags 1.5.5
  (6c7bee685677fd997a431302be4fea8ea4017606) and 1.6.0
  (fea5342874fecce9020b0580073962b1e4999b15), SVT-AV1 from gitlab.com/AOMediaCodec at
  v4.3.0 (e3d63405f9ba8219913a7276c2c47d10e5d022fe); commits checked after clone.
  meson 1.9.1, ninja 1.13.0, cmake 3.31.6 as hash-pinned PyPI wheels (`tools/requirements.txt`).
- Everything else with `--network none`: SVT-AV1 build (cached in /work/cache), dav1d
  builds (identical meson options: release, static, CLI only; gcc 13.3.0), clip
  generation, checks, benchmarks.
- Clips: `gen/synth.c` writes a deterministic 1920x1080 30 fps Y4M (gradient, moving
  discs, scrolling sine band, static fine texture, per-frame noise), 240 frames, 8-bit
  and 10-bit. SvtAv1EncApp preset 8, CRF 32, keyint 120, `--lp 2`. 8-bit 4,763 kbit/s,
  10-bit 5,019 kbit/s. The encoder's reconstruction md5 is kept as an independent reference.

## Method

- `check.py` (fails loudly): IVF header is AV01 1920x1080 240 frames; decoded Y4M header
  has the right bit depth (C420jpeg / C420p10); for each version and threads 1/2/4/8,
  dav1d reports 240/240 frames and `--muxer md5` equals the encoder's recon md5.
- `bench.py`: `dav1d -i clip --muxer null --threads N`, N = 1, 2, 4, 8. One warm-up per
  build, then 15 rounds; in each round every build decodes once, order alternating
  (A B, B A, ...). Wall time from outside the process (fps = 240 / wall); context
  switches (voluntary + involuntary) and peak RSS from `wait4()` rusage.
- Before side: A/A control, 1.5.5 vs a byte-identical copy (`cmp`-checked), same method.
- After side: 1.6.0 vs 1.5.5 interleaved. `summarize.py` writes summary.json.
- Whole experiment run 3 times (`history/run-1..3`); run 1 used an earlier control
  (1.5.5 alone, not interleaved) that turned out to drift by up to 19 % between sides,
  so the control was changed to the A/A copy for runs 2 and 3. The measured 1.6.0 vs
  1.5.5 pairs are the same method in all three runs.

## Results (run 3 = the post's numbers; range over runs 1-3 in brackets)

| clip | threads | 1.5.5 fps | 1.6.0 fps | speed | ctx-sw 1.5.5 -> 1.6.0 | peak RSS MB | A/A |
|---|---|---|---|---|---|---|---|
| 8-bit | 1 | 305.7 | 316.4 | +3.5 % [3.1-3.5] | 244 -> 242 | 33 -> 33 | -0.3 % |
| 8-bit | 2 | 480.6 | 503.7 | +4.8 % [3.3-4.8] | 2,231 -> 1,894 | 58 -> 51 | +0.9 % |
| 8-bit | 4 | 480.0 | 519.1 | +8.2 % [8.0-9.9] | 13,920 -> 6,095 | 59 -> 51 | -0.3 % |
| 8-bit | 8 | 471.8 | 539.4 | +14.3 % [13.0-14.9] | 21,128 -> 4,618 | 73 -> 63 | -0.9 % |
| 10-bit | 1 | 240.2 | 251.1 | +4.5 % [3.6-4.7] | 244 -> 244 | 60 -> 60 | -0.3 % |
| 10-bit | 2 | 373.2 | 396.1 | +6.1 % [6.1-7.4] | 2,694 -> 2,228 | 102 -> 95 | -0.1 % |
| 10-bit | 4 | 389.2 | 424.3 | +9.0 % [8.8-9.3] | 13,491 -> 6,100 | 102 -> 95 | -0.4 % |
| 10-bit | 8 | 371.7 | 425.1 | +14.3 % [14.3-15.6] | 23,339 -> 4,595 | 127 -> 117 | -0.7 % |

A/A control over runs 2-3: -2.0 % to +0.9 %. Output md5 identical for both versions,
all thread counts, and equal to the encoder's reconstruction (8-bit 82e6af7cf4bf...,
10-bit b55497e98a69...), in all three runs.

## Caveats

- 2-CPU quota: 4 and 8 threads are oversubscribed (more threads than CPU time). The gains
  there measure how much each scheduler loses when threads wait for CPU, not scaling on
  real cores. The container sees 15 CPUs; the quota is time-based (CFS), not a cpuset.
- The article's 32-64 thread numbers are out of reach and were not tested.
- Absolute fps drifts between sides of the same run (other jobs on the host, outside the
  measurement lock): 1.5.5 at 2 threads was 462.6 fps in the before side and 480.6 fps in
  the after side of run 3. Only interleaved ratios are compared.
- The 1-thread gain (+3-5 %) is not the scheduler (one thread, no wake-ups); 1.6.0 has
  other C and arm64 changes (e.g. skipping CDEF/loop filter when unused). Not isolated.
- Peak RSS is the whole process; the article's 6-17 % is the developers' frame-threading
  measurement. RSS at 1 thread does not change, consistent with the per-block buffer
  being a frame-threading structure.
- One synthetic clip per bit depth, one encoder setting, one machine (aarch64, NEON).
  No real content, no film grain, no 4K/8K, no x86.
- A later `digest term` run clears sandbox/out/dav1d-1-6-scheduler/, including history/;
  the runs chart then disappears until history is restored.
