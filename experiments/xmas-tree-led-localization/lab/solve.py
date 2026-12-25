"""Two ways from 2D detections to 3D positions, plus the shared scoring.

club():    the club's published pipeline (Jelkulator @ JELKULATOR_COMMIT): notebook
           cell 13 feeds position_calculator.Smreka, imported unchanged from the
           pinned clone; cell 17 fills lights that were never decoded.
pinhole(): rays from the real camera centre through each pixel (pinhole model),
           least-squares intersection in closed form, optional outlier rejection.
"""
from __future__ import annotations

import math
import sys
import time

import numpy as np

from scene import ANGLES, HEIGHT, N_LEDS, W, Camera

sys.path.append("/work/cache/jelkulator")


def club(doc: dict, use: list[int], angles: list[float] = ANGLES) -> tuple[np.ndarray, np.ndarray, dict]:
    """Notebook cell 13, with center_x set to the true image column of the trunk
    (the notebook hand-tuned it per view) and the club's own scale rule."""
    from position_calculator import Smreka  # the club's file, unchanged

    data = []
    for k in use:
        v = doc["views"][k]
        for lid, (x, z) in v["det"].items():
            data.append((int(lid), x, z, k))
    center_x = [W / 2] * len(ANGLES)
    lowest_z = max(data, key=lambda d: d[2])[2]
    height_on_image = abs(min(data, key=lambda d: d[2])[2] - lowest_z)
    width, height = 100, 200
    scale = height / height_on_image
    smreka = Smreka(0, 200, 0, height=height, width=width)
    for lucka, x, z, pogled in data:
        x -= center_x[pogled]
        z = lowest_z - z
        smreka.rotate_to(math.radians(angles[pogled]))
        smreka.add_line(x * scale, z * scale, lucka)
    smreka.calculate_lucke()
    est = np.full((N_LEDS, 3), np.nan)
    nviews = np.zeros(N_LEDS, int)
    failed = 0
    for lucka, res in smreka.lucke.items():
        est[lucka] = res.x
        nviews[lucka] = len(smreka.lines[lucka])
        failed += not res.success
    filled = fill_club(est)
    return filled, nviews, {"scale": scale, "solver_failed": failed}


def fill_club(est: np.ndarray) -> np.ndarray:
    """Notebook cell 17 as written: a missing light becomes a weighted mean of the
    nearest decoded IDs below and above it, weights = |i - ai| and |bi - i|
    normalised (so the farther neighbour gets the larger weight). The search
    below starts at i and stops before 0, like range(i, 0, -1). Edges, which the
    notebook does not handle, copy the one neighbour there is."""
    out = est.copy()
    have = ~np.isnan(est[:, 0])
    for i in np.flatnonzero(~have):
        ai = next((a for a in range(i, 0, -1) if have[a]), None)
        bi = next((b for b in range(i, N_LEDS) if have[b]), None)
        if ai is None or bi is None:
            out[i] = est[ai if ai is not None else bi]
            continue
        aw, bw = abs(i - ai), abs(bi - i)
        aw, bw = aw / (aw + bw), bw / (aw + bw)
        out[i] = aw * est[ai] + bw * est[bi]
    return out


def fill_linear(est: np.ndarray) -> np.ndarray:
    """Linear interpolation along the string (nearer neighbour weighs more)."""
    out = est.copy()
    have = np.flatnonzero(~np.isnan(est[:, 0]))
    miss = np.flatnonzero(np.isnan(est[:, 0]))
    for d in range(3):
        out[miss, d] = np.interp(miss, have, est[have, d])
    return out


def intersect(c: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Point minimising the sum of squared distances to lines c_i + t d_i (unit d_i)."""
    a = np.zeros((3, 3))
    b = np.zeros(3)
    for ci, di in zip(c, d):
        m = np.eye(3) - np.outer(di, di)
        a += m
        b += m @ ci
    return np.linalg.solve(a, b)


def line_dist(p, c, d):
    v = p - c
    return np.linalg.norm(v - np.einsum("ij,ij->i", v, d)[:, None] * d, axis=1)


def pinhole(doc: dict, use: list[int], cam: Camera, *, min_views: int = 1, reject_cm: float | None = None,
            fill: str = "club", angles: list[float] = ANGLES) -> tuple[np.ndarray, np.ndarray, dict]:
    """min_views=1 keeps the club's rule (one ray: nearest point to the trunk);
    min_views=2 leaves single-view lights to interpolation.
    reject_cm: with >= 3 rays, drop the worst ray while its distance exceeds this."""
    rays: dict[int, list] = {}
    for k in use:
        v = doc["views"][k]
        if not v["det"]:
            continue
        ids = np.array([int(i) for i in v["det"]])
        uv = np.array(list(v["det"].values()), float)
        d = cam.ray(uv, angles[k])
        c = cam.center(angles[k])
        for i, di in zip(ids, d):
            rays.setdefault(int(i), []).append((c, di))
    est = np.full((N_LEDS, 3), np.nan)
    nviews = np.zeros(N_LEDS, int)
    dropped = 0
    for i, rs in rays.items():
        c = np.array([r[0] for r in rs])
        d = np.array([r[1] for r in rs])
        nviews[i] = len(rs)
        if len(rs) < min_views:
            continue
        if len(rs) == 1:  # the club's least_squares from (0,0,0) lands on the ray's point nearest the origin
            t = -(c[0] @ d[0])
            est[i] = c[0] + t * d[0]
            continue
        p = intersect(c, d)
        while reject_cm is not None and len(c) >= 3:
            dist = line_dist(p, c, d)
            worst = int(np.argmax(dist))
            if dist[worst] <= reject_cm:
                break
            c, d = np.delete(c, worst, 0), np.delete(d, worst, 0)
            dropped += 1
            p = intersect(c, d)
        est[i] = p
    filled = fill_club(est) if fill == "club" else fill_linear(est)
    return filled, nviews, {"rays_dropped": dropped}


def align(est: np.ndarray, truth: np.ndarray, use: np.ndarray) -> tuple[np.ndarray, dict]:
    """Best similarity transform (rotation, uniform scale, shift; no mirror) from est to
    truth, Umeyama, fitted on the lights seen in >= 2 views (`use`) and then applied to
    all; fitted twice, the second time on the 80 % of those closest after the first fit,
    so a few wild points do not drag the fit. The same rule for both methods."""
    def fit(a, b):
        ma, mb = a.mean(0), b.mean(0)
        a0, b0 = a - ma, b - mb
        u, s, vt = np.linalg.svd(b0.T @ a0 / len(a))
        sign = np.ones(3)
        if np.linalg.det(u @ vt) < 0:
            sign[-1] = -1
        r = u @ np.diag(sign) @ vt
        scale = (s * sign).sum() / (a0 ** 2).sum(1).mean()
        return r, scale, mb - scale * r @ ma

    a, b = est[use], truth[use]
    r, s, t = fit(a, b)
    e = np.linalg.norm(a @ r.T * s + t - b, axis=1)
    keep = e <= np.percentile(e, 80)
    r, s, t = fit(a[keep], b[keep])
    return est @ r.T * s + t, {"scale": float(s), "rot_deg": float(np.degrees(np.arccos(np.clip((np.trace(r) - 1) / 2, -1, 1))))}


def score(est: np.ndarray, truth: np.ndarray, nviews: np.ndarray) -> dict:
    use = nviews >= 2 if (nviews >= 2).sum() >= 20 else np.ones(len(est), bool)
    aligned, fit = align(est, truth, use)
    err = np.linalg.norm(aligned - truth, axis=1) / HEIGHT * 100  # % of tree height
    raw = np.linalg.norm(est - truth, axis=1) / HEIGHT * 100
    def summ(x):
        return {"n": int(len(x)), "median": float(np.median(x)) if len(x) else None,
                "p95": float(np.percentile(x, 95)) if len(x) else None, "max": float(x.max()) if len(x) else None}
    return {"all": summ(err), "views_ge2": summ(err[nviews >= 2]), "views_1": summ(err[nviews == 1]),
            "views_0": summ(err[nviews == 0]), "raw_all": summ(raw), "fit": fit,
            "nviews_hist": np.bincount(nviews, minlength=9).tolist(), "err": err.round(4).tolist()}


def timed(fn, *a, **kw):
    t0 = time.perf_counter()
    r = fn(*a, **kw)
    return r, time.perf_counter() - t0
