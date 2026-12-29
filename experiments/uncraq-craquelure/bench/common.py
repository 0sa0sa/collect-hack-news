"""Shared pieces: paths, the Uncraq tiling (a line-by-line port of the page's inference.js),
the image metrics, and small I/O helpers. Every image here is RGB uint8, H x W x 3."""
import hashlib
import json
import statistics
from pathlib import Path

import cv2
import numpy as np

CACHE = Path("/work/cache")
OUT = Path("/work/out")
DATA = OUT / "dataset"          # written by the before side (prepare.py), read by both sides
MODEL = CACHE / "model/float.onnx"
PINNED = {"model/float.onnx": "7d3610e052ed56b292dcf170dab09fcd91f39616981d7cdd6e8644c50bb903cd",
          "model/weights.bin": "45d1944b6224386eaa5b9c64b061fe7eed28d2f05dcd3e9707be18c2895fabaf"}

# inference.js: const size=384, overlap=128, stride=size-overlap; tiles start at -64 and are reflect-padded,
# blended with a sin^2 ramp over the overlap, 0..1 floats in, 255*x clamped to bytes out.
SIZE, OVERLAP = 384, 128
STRIDE = SIZE - OVERLAP
_i = np.arange(SIZE, dtype=np.float64)
AXIS = (np.sin(np.pi / 2 * np.minimum(1, np.minimum(_i / (OVERLAP - 1), (SIZE - 1 - _i) / (OVERLAP - 1)))) ** 2)
WEIGHT = (AXIS[:, None] * AXIS[None, :]).astype(np.float32)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def reflect(x: np.ndarray, n: int) -> np.ndarray:
    if n == 1:
        return np.zeros_like(x)
    period = 2 * (n - 1)
    x = np.abs(x) % period
    return np.minimum(x, period - x)


def tiles(h: int, w: int) -> int:
    return len(range(-64, h - 64, STRIDE)) * len(range(-64, w - 64, STRIDE))


def session(threads: int):
    import onnxruntime as ort
    for rel, want in PINNED.items():
        if sha256(CACHE / rel) != want:
            raise SystemExit(f"FAIL: {rel} does not match the pinned sha256")
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    return ort.InferenceSession(str(MODEL), so, providers=["CPUExecutionProvider"])


def uncraq(sess, rgb: np.ndarray) -> np.ndarray:
    h, w, _ = rgb.shape
    acc = np.zeros((h, w, 3), np.float32)
    wsum = np.zeros((h, w), np.float32)
    for y in range(-64, h - 64, STRIDE):
        rows = reflect(np.arange(y, y + SIZE), h)
        for x in range(-64, w - 64, STRIDE):
            cols = reflect(np.arange(x, x + SIZE), w)
            tile = rgb[rows][:, cols].astype(np.float32) / 255
            out = sess.run(None, {"image": np.ascontiguousarray(tile.transpose(2, 0, 1)[None])})[0][0]
            if not np.isfinite(out).all():
                raise SystemExit("FAIL: the model returned a non-finite pixel")
            i0, i1, j0, j1 = max(0, -y), min(SIZE, h - y), max(0, -x), min(SIZE, w - x)
            wt = WEIGHT[i0:i1, j0:j1]
            acc[y + i0:y + i1, x + j0:x + j1] += out[:, i0:i1, j0:j1].transpose(1, 2, 0) * wt[..., None]
            wsum[y + i0:y + i1, x + j0:x + j1] += wt
    return np.clip(np.rint(255 * acc / wsum[..., None]), 0, 255).astype(np.uint8)


def read(path: Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"FAIL: cannot read {path}")
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def write(path: Path, rgb: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))


def metrics(gt: np.ndarray, x: np.ndarray, mask: np.ndarray) -> dict:
    """PSNR / SSIM against the crack-free original over the whole image, plus mean absolute error
    (0-255 levels) inside the crack mask and outside it (mask grown by 2 px so crack edges do not count)."""
    from skimage.metrics import peak_signal_noise_ratio, structural_similarity
    grown = cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    diff = np.abs(gt.astype(np.int16) - x.astype(np.int16)).mean(axis=2)
    return {"psnr": float(peak_signal_noise_ratio(gt, x, data_range=255)),
            "ssim": float(structural_similarity(gt, x, channel_axis=2, data_range=255)),
            "mae_crack": float(diff[mask].mean()) if mask.any() else 0.0,
            "mae_clean": float(diff[~grown].mean())}


def summary(rows: list[dict], key: str) -> dict:
    v = [r[key] for r in rows]
    return {"mean": statistics.fmean(v), "median": statistics.median(v), "min": min(v), "max": max(v), "n": len(v)}


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {path}")


def index() -> list[dict]:
    items = json.loads((DATA / "index.json").read_text())["items"]
    if len(items) != 20:
        raise SystemExit(f"FAIL: expected 20 test images, found {len(items)}")
    for it in items:
        for kind in ("clean", "cracked", "mask"):
            if sha256(DATA / kind / f"{it['name']}.png") != it["sha256"][kind]:
                raise SystemExit(f"FAIL: {kind}/{it['name']}.png changed since prepare.py")
    return items
