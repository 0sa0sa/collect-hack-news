"""Where does a frame's time go? Wrap the renderer's parts in timers and render the 100-frame path.

    python3 breakdown.py --size 8 --runs 3 --out results/after/profile.json

Parts: fill (the per-pixel kernel), sbuffer (sb_insert + sb_covered),
setup (transform, near clip, projection, scanline edges, gradients),
cull (the BSP node box tests), other (tree walk, loops; total minus the rest).
The timers add their own cost, so the instrumented total is reported next to
an uninstrumented run of the same frames; read the shares, not the times.
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import raster
import scene

PARTS = {"fill": ["fill"], "sbuffer": ["sb_insert", "sb_covered"], "setup": ["setup"], "cull": ["box_rect"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=8)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--methods", default="before,after")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    root, tex, faces = scene.prepare(a.size)
    cams = [raster.Cam(*scene.camera(f)) for f in range(scene.FRAMES)]
    orig = {fn: getattr(raster, fn) for fns in PARTS.values() for fn in fns}
    acc = {}

    def timed(part, fn):
        def wrapper(*args, **kw):
            t0 = time.perf_counter()
            try:
                return fn(*args, **kw)
            finally:
                acc[part] += time.perf_counter() - t0
        return wrapper

    result = {"rooms": a.size * a.size, "faces": faces, "frames": scene.FRAMES, "methods": {}}
    for m in a.methods.split(","):
        render = raster.RENDERERS[m]
        for cam in cams:
            render(root, cam, tex, {})
        plain = []
        for _ in range(a.runs):
            t0 = time.perf_counter()
            for cam in cams:
                render(root, cam, tex, {})
            plain.append(time.perf_counter() - t0)
        for part, fns in PARTS.items():
            for fn in fns:
                setattr(raster, fn, timed(part, orig[fn]))
        runs = []
        for _ in range(a.runs):
            for part in PARTS:
                acc[part] = 0.0
            t0 = time.perf_counter()
            for cam in cams:
                render(root, cam, tex, {})
            total = time.perf_counter() - t0
            shares = {part: 100 * acc[part] / total for part in PARTS}
            shares["other"] = 100 - sum(shares.values())
            runs.append({"total_s": round(total, 4), "share_percent": {k: round(v, 2) for k, v in shares.items()}})
        for fn, f in orig.items():
            setattr(raster, fn, f)
        med = {k: statistics.median(r["share_percent"][k] for r in runs) for k in runs[0]["share_percent"]}
        rng = {k: [min(r["share_percent"][k] for r in runs), max(r["share_percent"][k] for r in runs)] for k in med}
        result["methods"][m] = {"runs": runs, "share_median": med, "share_range": rng,
                                "instrumented_median_s": statistics.median(r["total_s"] for r in runs),
                                "plain_median_s": statistics.median(plain)}
        print(f"{m:7s} rooms {a.size * a.size}: " + "  ".join(f"{k} {v:5.1f}%" for k, v in med.items())
              + f"   (timers on {statistics.median(r['total_s'] for r in runs):.2f} s, off {statistics.median(plain):.2f} s per 100 frames)",
              flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(result, indent=1) + "\n")
    print(f"wrote {a.out}")


main()
