"""The synthetic scene, its BSP tree and the camera path. Pure Python, standard library only.

An N x N grid of rooms, 8 m square and 3 m high. Every inner wall has a doorway
in its middle (1.6 m wide, 2.2 m high), every room a square pillar. Each room
owns the inward faces of its four walls, so a wall between two rooms is two
coplanar faces looking opposite ways. y is up; the floor is y = 0.

The camera always walks the same path through rooms (0,0) and (1,0) and looks
between +x and +x+z, so a bigger N only adds rooms that sit behind walls.
"""
import math

ROOM, HEIGHT, DOOR_W, DOOR_H = 8.0, 3.0, 1.6, 2.2
TEXELS = 16.0  # texels per metre; textures are 64 x 64 and repeat every 4 m
EPS = 1e-7


class Poly:
    __slots__ = ("verts", "n", "d", "tex", "uax", "vax")

    def __init__(self, verts, n, tex, uax, vax):
        self.verts = verts  # convex, in world space
        self.n = n  # unit normal; the face is seen from where n.p > d
        self.d = n[0] * verts[0][0] + n[1] * verts[0][1] + n[2] * verts[0][2]
        self.tex = tex  # index into the shaded texture table
        self.uax = uax  # (ax, ay, az, offset): u = ax*x + ay*y + az*z + offset, in texels
        self.vax = vax


def _tint(i, j):
    return (i + 2 * j) % 4


def quad(a, b, c, d, n, kind, tint, light):
    """kind 'wall': u runs along the wall, v down from the ceiling. 'floor'/'ceil': u = x, v = z."""
    if kind == "wall":
        along = (abs(n[2]), 0.0, abs(n[0]))  # horizontal axis of the wall
        uax = (along[0] * TEXELS, 0.0, along[2] * TEXELS, 0.0)
        vax = (0.0, -TEXELS, 0.0, HEIGHT * TEXELS)
    else:
        uax = (TEXELS, 0.0, 0.0, 0.0)
        vax = (0.0, 0.0, TEXELS, 0.0)
    return Poly([a, b, c, d], n, (kind, tint, light), uax, vax)


def wall_x(x, z0, z1, facing, door, tint, light, kind="wall"):
    """A wall in the plane x = const between z0 and z1, with an optional doorway in the middle."""
    n = (facing, 0.0, 0.0)
    pieces = []
    if door:
        zm = (z0 + z1) / 2
        dl, dr = zm - DOOR_W / 2, zm + DOOR_W / 2
        spans = [(z0, dl, 0.0, HEIGHT), (dr, z1, 0.0, HEIGHT), (dl, dr, DOOR_H, HEIGHT)]
    else:
        spans = [(z0, z1, 0.0, HEIGHT)]
    for a, b, y0, y1 in spans:
        pieces.append(quad((x, y0, a), (x, y0, b), (x, y1, b), (x, y1, a), n, kind, tint, light))
    return pieces


def wall_z(z, x0, x1, facing, door, tint, light, kind="wall"):
    n = (0.0, 0.0, facing)
    pieces = []
    if door:
        xm = (x0 + x1) / 2
        dl, dr = xm - DOOR_W / 2, xm + DOOR_W / 2
        spans = [(x0, dl, 0.0, HEIGHT), (dr, x1, 0.0, HEIGHT), (dl, dr, DOOR_H, HEIGHT)]
    else:
        spans = [(x0, x1, 0.0, HEIGHT)]
    for a, b, y0, y1 in spans:
        pieces.append(quad((a, y0, z), (b, y0, z), (b, y1, z), (a, y1, z), n, kind, tint, light))
    return pieces


def build_scene(n_side):
    polys = []
    for i in range(n_side):
        for j in range(n_side):
            x0, x1, z0, z1 = i * ROOM, (i + 1) * ROOM, j * ROOM, (j + 1) * ROOM
            t = _tint(i, j)
            polys.append(quad((x0, 0.0, z0), (x1, 0.0, z0), (x1, 0.0, z1), (x0, 0.0, z1), (0.0, 1.0, 0.0), "floor", t, 0.62))
            polys.append(quad((x0, HEIGHT, z0), (x1, HEIGHT, z0), (x1, HEIGHT, z1), (x0, HEIGHT, z1), (0.0, -1.0, 0.0), "ceil", t, 0.48))
            polys += wall_x(x0, z0, z1, 1.0, i > 0, t, 0.86)
            polys += wall_x(x1, z0, z1, -1.0, i < n_side - 1, t, 0.80)
            polys += wall_z(z0, x0, x1, 1.0, j > 0, t, 0.70)
            polys += wall_z(z1, x0, x1, -1.0, j < n_side - 1, t, 0.66)
            # A 1 m square pillar, on alternating sides so it never blocks the doorway line.
            px, pz = (x0 + 5.5, z0 + 1.5) if (i + j) % 2 == 0 else (x0 + 1.5, z0 + 5.5)
            polys += wall_x(px, pz, pz + 1, -1.0, False, t, 0.92, "pillar")
            polys += wall_x(px + 1, pz, pz + 1, 1.0, False, t, 0.84, "pillar")
            polys += wall_z(pz, px, px + 1, -1.0, False, t, 0.76, "pillar")
            polys += wall_z(pz + 1, px, px + 1, 1.0, False, t, 0.72, "pillar")
    return polys


# ---- BSP tree ----

class Node:
    __slots__ = ("n", "d", "on", "front", "back", "box")


def _side(p, n, d):
    s = n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - d
    return 1 if s > EPS else -1 if s < -EPS else 0


def split(poly, n, d):
    """Return (front_part, back_part); either may be None."""
    vs = poly.verts
    sides = [_side(v, n, d) for v in vs]
    if all(s >= 0 for s in sides):
        return poly, None
    if all(s <= 0 for s in sides):
        return None, poly
    f, b = [], []
    for k in range(len(vs)):
        a, c = vs[k], vs[(k + 1) % len(vs)]
        sa, sc = sides[k], sides[(k + 1) % len(vs)]
        if sa >= 0:
            f.append(a)
        if sa <= 0:
            b.append(a)
        if sa * sc < 0:
            da = n[0] * a[0] + n[1] * a[1] + n[2] * a[2] - d
            dc = n[0] * c[0] + n[1] * c[1] + n[2] * c[2] - d
            t = da / (da - dc)
            m = (a[0] + (c[0] - a[0]) * t, a[1] + (c[1] - a[1]) * t, a[2] + (c[2] - a[2]) * t)
            f.append(m)
            b.append(m)
    mk = lambda vv: Poly(vv, poly.n, poly.tex, poly.uax, poly.vax)
    return mk(f), mk(b)


def _classify(poly, n, d):
    sides = [_side(v, n, d) for v in poly.verts]
    if all(s == 0 for s in sides):
        return 0
    if all(s >= 0 for s in sides):
        return 1
    if all(s <= 0 for s in sides):
        return -1
    return 2


def build_bsp(polys, stats=None):
    if stats is None:
        stats = {"nodes": 0, "splits": 0}
    if not polys:
        return None, stats
    # Score a sample of candidate planes: few splits first, then balance.
    step = max(1, len(polys) // 24)
    best = None
    for cand in polys[::step]:
        f = b = s = 0
        for p in polys:
            c = _classify(p, cand.n, cand.d)
            f += c == 1
            b += c == -1
            s += c == 2
        score = s * 8 + abs(f - b)
        if best is None or score < best[0]:
            best = (score, cand)
    n, d = best[1].n, best[1].d
    on, front, back = [], [], []
    for p in polys:
        c = _classify(p, n, d)
        if c == 0:
            on.append(p)
        elif c == 1:
            front.append(p)
        elif c == -1:
            back.append(p)
        else:
            fp, bp = split(p, n, d)
            front.append(fp)
            back.append(bp)
            stats["splits"] += 1
    node = Node()
    node.n, node.d, node.on = n, d, on
    node.front, _ = build_bsp(front, stats)
    node.back, _ = build_bsp(back, stats)
    pts = [v for p in on for v in p.verts]
    for child in (node.front, node.back):
        if child is not None:
            pts += [(child.box[0], child.box[1], child.box[2]), (child.box[3], child.box[4], child.box[5])]
    node.box = (min(p[0] for p in pts), min(p[1] for p in pts), min(p[2] for p in pts),
                max(p[0] for p in pts), max(p[1] for p in pts), max(p[2] for p in pts))
    stats["nodes"] += 1
    return node, stats


def count_polys(node):
    return 0 if node is None else len(node.on) + count_polys(node.front) + count_polys(node.back)


# ---- textures ----

def _base_textures():
    """64 x 64 procedural textures as lists of (r, g, b)."""
    tex = {}
    brick = []
    for v in range(64):
        for u in range(64):
            row = v // 8
            mortar = v % 8 == 0 or (u + (row % 2) * 8) % 16 == 0
            k = ((u * 7 + v * 13) % 11) / 10
            brick.append((150, 140, 128) if mortar else (int(150 + 30 * k), int(64 + 18 * k), int(48 + 10 * k)))
    tex["wall"] = brick
    tiles = []
    for v in range(64):
        for u in range(64):
            line = u % 16 == 0 or v % 16 == 0
            dark = ((u // 16) + (v // 16)) % 2
            tiles.append((60, 60, 64) if line else (196, 188, 170) if dark else (120, 132, 140))
    tex["floor"] = tiles
    ceil = []
    for v in range(64):
        for u in range(64):
            seam = u % 32 == 0
            g = 170 + ((u * 3 + v * 5) % 7) * 3
            ceil.append((90, 90, 96) if seam else (g, g, g - 8))
    tex["ceil"] = ceil
    stone = []
    for v in range(64):
        for u in range(64):
            k = ((u * u + v * 3) % 17) / 16
            edge = u < 2 or u > 61
            stone.append((40, 46, 58) if edge else (int(70 + 40 * k), int(96 + 40 * k), int(120 + 40 * k)))
    tex["pillar"] = stone
    return tex


TINTS = [(1.0, 1.0, 1.0), (0.85, 1.0, 0.9), (1.0, 0.9, 0.8), (0.85, 0.9, 1.05)]


def shaded_textures(polys):
    """{(kind, tint, light): [0xRRGGBB] * 4096}. Lighting is baked per face, so drawing a pixel is one lookup."""
    base = _base_textures()
    out = {}
    for p in polys:
        key = p.tex
        if key in out:
            continue
        kind, tint, light = key
        tr, tg, tb = TINTS[tint]
        out[key] = [(min(255, int(r * light * tr)) << 16) | (min(255, int(g * light * tg)) << 8) | min(255, int(b * light * tb))
                    for r, g, b in base[kind]]
    return out


# ---- camera ----

FRAMES = 100
EYE = 1.6


def camera(frame, frames=FRAMES):
    """Walk from x = 2 to x = 14 along z = 4 (through the doorway at x = 8), turning between +x and +x+z."""
    t = frame / (frames - 1)
    x = 2.0 + 12.0 * t
    yaw = math.pi / 2 - 0.45 - 0.45 * math.sin(2 * math.pi * 1.5 * t)
    return (x, EYE, 4.0), yaw


def prepare(n_side):
    """(bsp root, shaded textures, face count) for an n_side x n_side grid."""
    polys = build_scene(n_side)
    root, _ = build_bsp(polys)
    return root, shaded_textures(polys), len(polys)
