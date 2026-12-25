"""Synthetic tree, camera, binary-blink frames and the club's blob decoder.

Units: cm in the tree frame (z up, trunk on x = y = 0, z in [0, HEIGHT]),
pixels in the image (u to the right, v down).

View k turns the tree by ANGLES[k] in front of a fixed phone camera, the way
the club filmed it. In the camera frame p_cam = Rz(angle) @ p_tree, the camera
sits at (0, -DIST, CAM_Z) and looks along +y; that is the same convention as
Jelkulator's position_calculator.Smreka.rotate_to / add_line, so the club's
solver gets data in the frame it expects.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

N_LEDS = 1000
HEIGHT = 200.0         # cm, tree height
BASE_R = 70.0          # cm, radius of the cone at z = 0
ANGLES = [k * 45 for k in range(8)]
BITS = 10              # 2**10 = 1024 >= 1000 IDs; the club used 9 bits for 500 lights in 2024
W, H = 540, 960        # portrait phone frame at half resolution
F = 1000.0             # px; half of the club's calibrated fx ~ 1975 px (Jelkulator notebook, cell 4)
DIST = 300.0           # cm, camera to trunk
CAM_Z = 100.0          # cm, camera height
THRESH = 230           # the club's threshold on the gray frame (notebook, cell 5)

NOISE = {  # pixel noise sigma (gray levels), per-frame LED flicker (relative sigma)
    "low": (3.0, 0.05),
    "mid": (8.0, 0.15),
    "high": (15.0, 0.30),
}


@dataclass(frozen=True)
class Camera:
    dist: float = DIST
    cam_z: float = CAM_Z
    f: float = F

    def to_cam(self, p: np.ndarray, angle_deg: float) -> np.ndarray:
        a = np.radians(angle_deg)
        rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
        return p @ rz.T

    def project(self, p: np.ndarray, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
        """Pinhole projection; returns (uv in px, depth in cm)."""
        q = self.to_cam(p, angle_deg)
        depth = q[:, 1] + self.dist
        u = W / 2 + self.f * q[:, 0] / depth
        v = H / 2 - self.f * (q[:, 2] - self.cam_z) / depth
        return np.stack([u, v], 1), depth

    def center(self, angle_deg: float) -> np.ndarray:
        """Camera centre in the tree frame."""
        a = np.radians(angle_deg)
        rz_inv = np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]])
        return rz_inv @ np.array([0.0, -self.dist, self.cam_z])

    def ray(self, uv: np.ndarray, angle_deg: float) -> np.ndarray:
        """Unit ray directions in the tree frame through pixels uv."""
        d = np.stack([(uv[:, 0] - W / 2) / self.f, np.ones(len(uv)), -(uv[:, 1] - H / 2) / self.f], 1)
        a = np.radians(angle_deg)
        rz_inv = np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]])
        d = d @ rz_inv.T
        return d / np.linalg.norm(d, axis=1, keepdims=True)


def tree(seed: int) -> np.ndarray:
    """1000 LEDs on one string wound bottom to top around a cone, so ID order is string order."""
    rng = np.random.default_rng([seed, 1])
    t = np.sort(rng.uniform(0, 1, N_LEDS))
    z = HEIGHT * (1 - np.sqrt(1 - t * 0.97))          # denser at the wide bottom, like an evenly spaced string
    turns = 14
    phi = 2 * np.pi * turns * t + rng.normal(0, 0.25, N_LEDS)
    r = BASE_R * (1 - z / HEIGHT) * rng.uniform(0.55, 1.0, N_LEDS)   # lights sit inside the branches
    z = np.clip(z + rng.normal(0, 2.0, N_LEDS), 0, HEIGHT)
    return np.stack([r * np.cos(phi), r * np.sin(phi), z], 1)


def visible(p: np.ndarray, cam: Camera, angle: float, rng) -> np.ndarray:
    """Foliage hides most lights on the far side of the trunk; a few show through gaps; a few are hidden anyway."""
    c = cam.center(angle)[:2]
    c = c / np.linalg.norm(c)
    rad = p[:, :2] / np.maximum(np.linalg.norm(p[:, :2], axis=1, keepdims=True), 1e-9)
    facing = rad @ c
    return ((facing > -0.25) | (rng.uniform(size=len(p)) < 0.10)) & (rng.uniform(size=len(p)) > 0.03)


def codes() -> np.ndarray:
    """Frame k < BITS shows bit k of the ID (MSB first, like the notebook's cell 8); frame BITS + k its complement."""
    ids = np.arange(N_LEDS)
    bits = (ids[:, None] >> np.arange(BITS - 1, -1, -1)[None, :]) & 1
    return np.concatenate([bits, 1 - bits], 1).astype(bool)   # (N, 2*BITS)


def render_view(p: np.ndarray, cam: Camera, angle: float, noise: str, rng) -> tuple[np.ndarray, dict]:
    """Return the 2*BITS gray frames (uint8) of one view and the ground truth for it."""
    sigma, flick = NOISE[noise]
    uv, depth = cam.project(p, angle)
    vis = visible(p, cam, angle, rng)
    inside = (uv[:, 0] >= 2) & (uv[:, 0] < W - 3) & (uv[:, 1] >= 2) & (uv[:, 1] < H - 3)
    shown = vis & inside
    amp = 330.0 * (cam.dist / depth) ** 2 * rng.uniform(0.7, 1.3, len(p))
    code = codes()
    r = 3
    oy, ox = np.mgrid[-r:r + 1, -r:r + 1]
    idx = np.flatnonzero(shown)
    iu = np.floor(uv[idx, 0]).astype(int)
    iv = np.floor(uv[idx, 1]).astype(int)
    du = uv[idx, 0] - iu
    dv = uv[idx, 1] - iv
    # Gaussian spot (sigma 1.3 px) sampled at pixel centres, one 7x7 patch per light
    patch = np.exp(-(((ox[None] + 0.5 - du[:, None, None]) ** 2 + (oy[None] + 0.5 - dv[:, None, None]) ** 2) / (2 * 1.3 ** 2)))
    rows = (iv[:, None, None] + oy[None]).ravel()
    cols = (iu[:, None, None] + ox[None]).ravel()
    keep = (rows >= 0) & (rows < H) & (cols >= 0) & (cols < W)
    flat = rows * W + cols
    frames = np.empty((2 * BITS, H, W), np.uint8)
    for k in range(2 * BITS):
        on = code[idx, k]
        a = amp[idx] * on * np.clip(rng.normal(1, flick, len(idx)), 0, None)
        img = np.full(H * W, 15.0)
        vals = (patch * a[:, None, None]).ravel()
        np.add.at(img, flat[keep], vals[keep])
        img += rng.normal(0, sigma, H * W)
        frames[k] = np.clip(img, 0, 255).reshape(H, W).astype(np.uint8)
    return frames, {"uv": uv, "shown": shown}


def decode(frames: np.ndarray) -> dict[int, tuple[int, int]]:
    """The club's decoder (notebook cells 5 and 9), vectorised.

    Cell 9 ANDs, for each ID, the 'on' masks of the frames whose bit is 1 and
    the 'off' masks of the others; a pixel survives iff its on/off pattern over
    all frames equals that ID's code. Then: dilate twice (3x3), label, keep the
    largest component if it has more than 10 px, centroid by moments, int().
    Here the per-pixel pattern is computed once and grouped by ID, which gives
    the same masks without 1000 passes over the image.
    """
    on = frames >= THRESH
    b, c = on[:BITS], on[BITS:]
    valid = np.all(b ^ c, axis=0)
    val = np.zeros(frames.shape[1:], np.int32)
    for k in range(BITS):
        val = (val << 1) | b[k]
    labels = np.where(valid, val + 1, 0)
    out = {}
    struct3 = np.ones((3, 3), bool)
    for i, sl in enumerate(ndimage.find_objects(labels, max_label=2 ** BITS)):
        if sl is None or i >= N_LEDS:
            continue
        y0, y1 = max(sl[0].start - 3, 0), min(sl[0].stop + 3, H)
        x0, x1 = max(sl[1].start - 3, 0), min(sl[1].stop + 3, W)
        m = labels[y0:y1, x0:x1] == i + 1
        m = ndimage.binary_dilation(m, struct3, iterations=2)
        lab, n = ndimage.label(m)
        if n == 0:
            continue
        sizes = np.bincount(lab.ravel())[1:]
        j = int(np.argmax(sizes))
        if sizes[j] <= 10:
            continue
        ys, xs = np.nonzero(lab == j + 1)
        out[i] = (int(xs.mean()) + x0, int(ys.mean()) + y0)
    return out


def capture(seed: int, noise: str, cam: Camera = Camera(), keep_frames: bool = False) -> dict:
    """Render and decode all 8 views of one tree. Detections are what both solvers get."""
    p = tree(seed)
    rng = np.random.default_rng([seed, 2, list(NOISE).index(noise), int(cam.dist)])
    views, frames0 = [], None
    for angle in ANGLES:
        frames, truth = render_view(p, cam, angle, noise, rng)
        det = decode(frames)
        if keep_frames and angle == 0:
            frames0 = (frames, truth)
        views.append({"angle": angle, "det": {str(k): v for k, v in sorted(det.items())},
                      "shown": np.flatnonzero(truth["shown"]).tolist(),
                      "uv_true": truth["uv"].round(3).tolist()})
    doc = {"seed": seed, "noise": noise, "camera": {"dist": cam.dist, "cam_z": cam.cam_z, "f": cam.f},
           "truth": p.round(4).tolist(), "views": views}
    return (doc, frames0) if keep_frames else doc


def digest(doc: dict) -> str:
    """Hash of the detections only (what the solvers see)."""
    det = [[v["angle"], v["det"]] for v in doc["views"]]
    return hashlib.sha256(json.dumps(det, sort_keys=True).encode()).hexdigest()[:16]
