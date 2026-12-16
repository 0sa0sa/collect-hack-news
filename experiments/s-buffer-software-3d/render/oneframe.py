"""Draw one frame with one renderer and say how much it wrote.

    python3 oneframe.py --method before --size 8 --frame 50
"""
import argparse
import time

import raster
import scene

ap = argparse.ArgumentParser()
ap.add_argument("--method", required=True, choices=sorted(raster.RENDERERS))
ap.add_argument("--size", type=int, default=8)
ap.add_argument("--frame", type=int, default=50)
a = ap.parse_args()
root, tex, faces = scene.prepare(a.size)
cam = raster.Cam(*scene.camera(a.frame))
st = {}
t0 = time.perf_counter()
fb = raster.RENDERERS[a.method](root, cam, tex, st)
ms = (time.perf_counter() - t0) * 1000
screen = raster.W * raster.H
print(f"{a.method}: rooms {a.size * a.size}, {faces} faces, frame {a.frame}, {raster.W}x{raster.H}")
print(f"  pixels written {st['written']} / screen {screen} = overdraw {st['written'] / screen:.2f}")
if "skipped_nodes" in st:
    print(f"  BSP nodes skipped as hidden: {st['skipped_nodes']}")
print(f"  uncovered pixels {fb.count(raster.BG)}, one cold frame {ms:.1f} ms")
