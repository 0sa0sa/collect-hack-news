"""Two software renderers over the same BSP tree, the same rasterizer and the same pixel kernel.

before: painter's algorithm. Walk the BSP tree back to front and draw every
        visible face whole, so nearer faces paint over farther ones.
after:  walk the BSP tree front to back. Each row of the screen keeps an
        S-buffer (a sorted list of the spans already drawn); a new span is
        clipped against it and only the uncovered gaps are drawn. A BSP node
        whose screen rectangle is already covered is skipped with its subtree.
sbuf:   ablation, the S-buffer without the node test.

The frame buffer is a flat list of 0xRRGGBB ints. Every pixel's colour is
computed from its own (x, y) only, never accumulated along a span, so the
same face gives the same pixel whichever piece of a span draws it.
"""
from bisect import bisect_left, bisect_right
from math import ceil

W, H = 320, 180
F = (W / 2) / 1.0  # 90 degree horizontal field of view
CX, CY = W / 2, H / 2
NEAR = 0.05
BG = 0xFF00FF  # magenta: no texture uses it, so an uncovered pixel is easy to count


class Cam:
    __slots__ = ("p", "r", "u", "f")

    def __init__(self, pos, yaw):
        from math import cos, sin
        self.p = pos
        self.f = (sin(yaw), 0.0, cos(yaw))
        self.r = (cos(yaw), 0.0, -sin(yaw))
        self.u = (0.0, 1.0, 0.0)

    def to_cam(self, v):
        dx, dy, dz = v[0] - self.p[0], v[1] - self.p[1], v[2] - self.p[2]
        r, f = self.r, self.f
        return (dx * r[0] + dz * r[2], dy, dx * f[0] + dz * f[2])


def clip_near(pts):
    out = []
    n = len(pts)
    for k in range(n):
        a, b = pts[k], pts[(k + 1) % n]
        ina, inb = a[2] >= NEAR, b[2] >= NEAR
        if ina:
            out.append(a)
        if ina != inb:
            t = (NEAR - a[2]) / (b[2] - a[2])
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, NEAR))
    return out


def spans_of(pts):
    """Scanline coverage of a convex screen polygon: [(y, x0, x1)], pixel centres, half-open, clamped."""
    ys = [p[1] for p in pts]
    y0 = max(0, ceil(min(ys) - 0.5))
    y1 = min(H, ceil(max(ys) - 0.5))
    if y0 >= y1:
        return []
    n = y1 - y0
    xl = [1e30] * n
    xr = [-1e30] * n
    m = len(pts)
    for k in range(m):
        a, b = pts[k], pts[(k + 1) % m]
        if a[1] == b[1]:
            continue
        if (a[1], a[0]) > (b[1], b[0]):  # one canonical direction per edge, so shared edges match exactly
            a, b = b, a
        ey0 = max(y0, ceil(a[1] - 0.5))
        ey1 = min(y1, ceil(b[1] - 0.5))
        slope = (b[0] - a[0]) / (b[1] - a[1])
        for y in range(ey0, ey1):
            x = a[0] + (y + 0.5 - a[1]) * slope
            i = y - y0
            if x < xl[i]:
                xl[i] = x
            if x > xr[i]:
                xr[i] = x
    out = []
    for i in range(n):
        if xl[i] < xr[i]:
            x0 = max(0, ceil(xl[i] - 0.5))
            x1 = min(W, ceil(xr[i] - 0.5))
            if x0 < x1:
                out.append((y0 + i, x0, x1))
    return out


def setup(poly, cam):
    """Visible face -> (spans, gradients) or None. 1/z, u/z and v/z are linear in screen x and y."""
    n, c = poly.n, cam.p
    dc = poly.d - (n[0] * c[0] + n[1] * c[1] + n[2] * c[2])
    if dc >= -1e-9:
        return None  # back face, or seen edge-on
    pts = clip_near([cam.to_cam(v) for v in poly.verts])
    if len(pts) < 3:
        return None
    scr = [(CX + p[0] * F / p[2], CY - p[1] * F / p[2]) for p in pts]
    sp = spans_of(scr)
    if not sp:
        return None
    r, u, f = cam.r, cam.u, cam.f
    # Plane in camera space: nc . P = dc. For pixel (sx, sy) the ray is D = ((sx-CX)/F, -(sy-CY)/F, 1), 1/z = nc.D / dc.
    ncx = n[0] * r[0] + n[1] * r[1] + n[2] * r[2]
    ncy = n[0] * u[0] + n[1] * u[1] + n[2] * u[2]
    ncz = n[0] * f[0] + n[1] * f[1] + n[2] * f[2]
    grads = []
    for ax in (None, poly.uax, poly.vax):
        if ax is None:  # 1/z
            kx, ky, kz = ncx / dc, ncy / dc, ncz / dc
        else:  # q/z = (q at camera) * (1/z) + (axis in camera space) . D
            qc = ax[0] * c[0] + ax[1] * c[1] + ax[2] * c[2] + ax[3]
            ax_r = ax[0] * r[0] + ax[1] * r[1] + ax[2] * r[2]
            ax_u = ax[0] * u[0] + ax[1] * u[1] + ax[2] * u[2]
            ax_f = ax[0] * f[0] + ax[1] * f[1] + ax[2] * f[2]
            kx, ky, kz = qc * ncx / dc + ax_r, qc * ncy / dc + ax_u, qc * ncz / dc + ax_f
        # value at pixel (x, y) = kx*(x+0.5-CX)/F - ky*(y+0.5-CY)/F + kz = A + B*x + C*y
        B = kx / F
        C = -ky / F
        A = kz + kx * (0.5 - CX) / F - ky * (0.5 - CY) / F
        grads.append((A, B, C))
    return sp, grads


def fill(fb, y, x0, x1, g, tex):
    """The pixel kernel: perspective-correct texture lookup for pixels x0..x1-1 of row y."""
    (az, bz, cz), (au, bu, cu), (av, bv, cv) = g
    rz, ru, rv = az + cz * y, au + cu * y, av + cv * y
    o = y * W
    fb[o + x0:o + x1] = [tex[(int((ru + bu * x) * (z := 1.0 / (rz + bz * x))) & 63) | ((int((rv + bv * x) * z) & 63) << 6)]
                         for x in range(x0, x1)]


# ---- box tests (frustum and screen rectangle of a BSP node) ----

def box_rect(box, cam):
    """None if the box is outside the view frustum; 'near' if it crosses the near plane;
    else the pixel rectangle (x0, x1, y0, y1) that holds every pixel centre it can cover."""
    xs, ys, zs = (box[0], box[3]), (box[1], box[4]), (box[2], box[5])
    pts = [cam.to_cam((x, y, z)) for x in xs for y in ys for z in zs]
    # Outside one side plane of the frustum (90 degree horizontal, H/W vertical) -> invisible.
    if all(p[0] > p[2] for p in pts) or all(-p[0] > p[2] for p in pts):
        return None
    k = CY / F
    if all(p[1] > p[2] * k for p in pts) or all(-p[1] > p[2] * k for p in pts):
        return None
    if all(p[2] < NEAR for p in pts):
        return None
    if any(p[2] < NEAR for p in pts):
        return "near"
    sx = [CX + p[0] * F / p[2] for p in pts]
    sy = [CY - p[1] * F / p[2] for p in pts]
    x0, x1 = max(0, int(min(sx)) - 1), min(W, int(max(sx)) + 2)
    y0, y1 = max(0, int(min(sy)) - 1), min(H, int(max(sy)) + 2)
    return x0, x1, y0, y1


def _in_front(node, cam):
    n, p = node.n, cam.p
    return n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - node.d > 0


# ---- before: painter's algorithm ----

def render_before(root, cam, textures, stats):
    fb = [BG] * (W * H)
    written = 0

    def walk(node):
        nonlocal written
        if node is None or box_rect(node.box, cam) is None:
            return
        front = _in_front(node, cam)
        walk(node.back if front else node.front)
        for poly in node.on:
            s = setup(poly, cam)
            if s is None:
                continue
            sp, g = s
            tex = textures[poly.tex]
            for y, x0, x1 in sp:
                fill(fb, y, x0, x1, g, tex)
                written += x1 - x0
        walk(node.front if front else node.back)

    walk(root)
    stats["written"] = written
    return fb


# ---- after: front to back with an S-buffer ----

def sb_insert(row, a, b):
    """Clip span [a, b) against the covered spans of one row (a flat sorted list
    [s0, e0, s1, e1, ...] of disjoint, non-touching spans), merge it in, and
    return the uncovered gaps that must be drawn."""
    gaps = []
    k = bisect_right(row, a)
    pos = a
    if k & 1:  # a lies inside a covered span
        pos = row[k]
        k += 1
    nrow = len(row)
    while pos < b:
        if k < nrow and row[k] < b:
            if row[k] > pos:
                gaps.append((pos, row[k]))
            pos = row[k + 1]
            k += 2
        else:
            gaps.append((pos, b))
            pos = b
    if gaps:
        i = bisect_left(row, a)
        if i & 1:
            i -= 1
            s = row[i]
        else:
            s = a
        j = bisect_right(row, b)
        if j & 1:
            e = row[j]
            j += 1
        else:
            e = b
        row[i:j] = [s, e]
    return gaps


def sb_covered(rows, x0, x1, y0, y1):
    """True if every row y0..y1-1 is already covered from x0 to x1."""
    for y in range(y0, y1):
        row = rows[y]
        k = bisect_right(row, x0)
        if not (k & 1 and row[k] >= x1):
            return False
    return True


def render_after(root, cam, textures, stats, node_test=True):
    fb = [BG] * (W * H)
    rows = [[] for _ in range(H)]
    full = [0]  # rows that are completely covered
    written = 0
    skipped = 0

    def walk(node):
        nonlocal written, skipped
        if node is None or full[0] == H:
            return
        rect = box_rect(node.box, cam)
        if rect is None:
            return
        if node_test and rect != "near" and sb_covered(rows, *rect):
            skipped += 1
            return
        front = _in_front(node, cam)
        walk(node.front if front else node.back)
        for poly in reversed(node.on):
            s = setup(poly, cam)
            if s is None:
                continue
            sp, g = s
            tex = textures[poly.tex]
            for y, x0, x1 in sp:
                row = rows[y]
                if len(row) == 2 and row[0] == 0 and row[1] == W:
                    continue
                for a, b in sb_insert(row, x0, x1):
                    fill(fb, y, a, b, g, tex)
                    written += b - a
                if len(row) == 2 and row[0] == 0 and row[1] == W:
                    full[0] += 1
        walk(node.back if front else node.front)

    walk(root)
    stats["written"] = written
    stats["skipped_nodes"] = skipped
    return fb


RENDERERS = {
    "before": render_before,
    "after": render_after,
    "sbuf": lambda root, cam, tex, stats: render_after(root, cam, tex, stats, node_test=False),
}
