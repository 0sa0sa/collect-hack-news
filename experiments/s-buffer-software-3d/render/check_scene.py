"""Build the scene for each room count, check the polygon count against the floor plan, print a fingerprint.

    python3 check_scene.py 2 4 6 8
Exits 1 (and prints SCENE WRONG) if a count or the BSP tree is off.
"""
import hashlib
import sys

import scene


def expected_polys(n):
    # per room: floor + ceiling + 4 pillar faces; each wall is 1 piece, or 3 around a doorway
    inner = 2 * n * (n - 1)  # walls between two rooms, each seen from both rooms
    outer = 4 * n
    return n * n * 6 + inner * 2 * 3 + outer


def main():
    bad = False
    for n in map(int, sys.argv[1:]):
        polys = scene.build_scene(n)
        root, st = scene.build_bsp(polys)
        h = hashlib.sha256(repr([[tuple(round(c, 6) for c in v) for v in p.verts] for p in polys]).encode()).hexdigest()[:12]
        ok = len(polys) == expected_polys(n) and scene.count_polys(root) == len(polys) + st["splits"]
        bad |= not ok
        print(f"rooms {n}x{n}={n * n:3d}  faces {len(polys):5d} (plan {expected_polys(n):5d})  "
              f"bsp nodes {st['nodes']:4d} splits {st['splits']}  fingerprint {h}  {'ok' if ok else 'WRONG'}")
    if bad:
        print("SCENE WRONG")
        sys.exit(1)
    print("scene ok")


main()
