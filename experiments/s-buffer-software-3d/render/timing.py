"""Time one renderer over the 100-frame camera path: 1 warm-up pass, then --runs timed passes per room count.

    python3 timing.py --method before --sizes 2,4,6,8 --runs 10 --out results/before/timing.json

Only the render call is inside the timer. After the timed passes every frame is
rendered once more and hashed, so compare.py can check that the timed renderers
drew the same pictures.
"""
import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

import raster
import scene


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", required=True, choices=sorted(raster.RENDERERS))
    ap.add_argument("--sizes", default="2,4,6,8")
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--label", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    render = raster.RENDERERS[a.method]
    cams = [raster.Cam(*scene.camera(f)) for f in range(scene.FRAMES)]
    result = {"method": a.method, "label": a.label or a.method, "frames": scene.FRAMES, "width": raster.W,
              "height": raster.H, "sizes": {}}
    for n in map(int, a.sizes.split(",")):
        root, tex, faces = scene.prepare(n)
        st = {}
        for cam in cams:  # warm-up pass, not recorded
            render(root, cam, tex, st)
        runs = []
        for r in range(a.runs):
            frame_ms = []
            for cam in cams:
                t0 = time.perf_counter()
                render(root, cam, tex, st)
                frame_ms.append((time.perf_counter() - t0) * 1000)
            runs.append({"total_ms": round(sum(frame_ms), 3), "mean_frame_ms": round(sum(frame_ms) / len(frame_ms), 4),
                         "median_frame_ms": round(statistics.median(frame_ms), 4)})
        h = hashlib.sha256()
        for cam in cams:
            h.update(repr(render(root, cam, tex, st)).encode())
        means = [r["mean_frame_ms"] for r in runs]
        result["sizes"][str(n)] = {"rooms": n * n, "faces": faces, "runs": runs, "frames_sha256": h.hexdigest(),
                                   "median_ms": statistics.median(means), "min_ms": min(means), "max_ms": max(means)}
        print(f"{a.label or a.method:12s} rooms {n * n:3d}  ms/frame median {statistics.median(means):7.2f}  "
              f"min {min(means):7.2f}  max {max(means):7.2f}  ({a.runs} runs x {scene.FRAMES} frames)  frames {h.hexdigest()[:12]}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(result, indent=1) + "\n")
    print(f"wrote {a.out}")


main()
