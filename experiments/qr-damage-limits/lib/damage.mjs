// Seven kinds of simulated print damage, each at 16 strengths s = level/16 (6.25% .. 100%),
// following the list on the QR Torture Lab page. The parameter values are ours: the page
// does not publish them. Each function takes gray levels (Float32Array SIZE*SIZE), s, and
// a seeded random source, and returns a new array. Pixels outside the image are white.
import { SIZE } from "./codes.mjs";

const W = SIZE, H = SIZE;
const clamp = (v) => (v < 0 ? 0 : v > 255 ? 255 : v);
const jitter = (r, amp) => (r() * 2 - 1) * amp;

function sample(img, x, y) { // bilinear, white outside
  const x0 = Math.floor(x), y0 = Math.floor(y);
  const fx = x - x0, fy = y - y0;
  const at = (xx, yy) => (xx < 0 || yy < 0 || xx >= W || yy >= H ? 255 : img[yy * W + xx]);
  return (at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy;
}

// 1. Horizontal perspective: the right edge recedes, shrinking to (1 - 0.7 s) of its height.
function perspective(img, s, r) {
  const k = Math.min(0.95, 0.7 * s + jitter(r, 0.01));
  // Projective map of the source square (u, v), v centred: X = u (1 + a) / (1 + a u),
  // Y = v / (1 + a u). At u = 1 the height is 1 / (1 + a) = 1 - k. Sampled through its inverse.
  const a = k / (1 - k);
  const out = new Float32Array(W * H);
  for (let x = 0; x < W; x++) {
    const X = x / W;
    const us = X / (1 + a - a * X); // inverse of X(u)
    const sc = 1 / (1 + a * us); // vertical scale at that source column
    const sx = us * W;
    for (let y = 0; y < H; y++) {
      const sy = (y - H / 2) / sc + H / 2;
      out[y * W + x] = sample(img, sx, sy);
    }
  }
  return out;
}

// 2. Shaded crease: a vertical fold with a dark line and a shadow falling to one side.
function crease(img, s, r) {
  const x0 = W / 2 + jitter(r, 12);
  const width = 2 + 28 * s; // the dark fold line, in pixels (1/e half-width)
  const out = new Float32Array(W * H);
  for (let x = 0; x < W; x++) {
    const dx = x - x0;
    let m = 1 - 0.97 * s * Math.exp(-((dx / width) ** 2));
    if (dx > 0) m *= 1 - 0.8 * s * Math.exp(-dx / 110); // shadow on the right-hand side
    for (let y = 0; y < H; y++) out[y * W + x] = img[y * W + x] * m;
  }
  return out;
}

// 3. White diagonal scratch through the middle, up to 14% of the width wide. The angle (20 deg)
// keeps it off the three finder squares: a scratch across a finder square stops detection
// before error correction ever runs, whatever the ECC level.
function scratch(img, s, r) {
  const ang = (20 + jitter(r, 4)) * Math.PI / 180;
  const cx = W / 2 + jitter(r, 10), cy = H / 2 + jitter(r, 10);
  const half = (0.14 * W * s) / 2;
  const nx = -Math.sin(ang), ny = Math.cos(ang);
  const out = Float32Array.from(img);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (Math.abs((x - cx) * nx + (y - cy) * ny) <= half) out[y * W + x] = 255;
  }
  return out;
}

// 4. Central square mask (like a logo pad): white square, side up to 60% of the code.
function mask(img, s, r, code) {
  const span = code.n * code.modulePx; // the code itself, without the quiet zone
  const side = 0.6 * span * s;
  const cx = W / 2 + jitter(r, 4), cy = H / 2 + jitter(r, 4);
  const out = Float32Array.from(img);
  for (let y = Math.max(0, Math.floor(cy - side / 2)); y < Math.min(H, Math.ceil(cy + side / 2)); y++)
    for (let x = Math.max(0, Math.floor(cx - side / 2)); x < Math.min(W, Math.ceil(cx + side / 2)); x++)
      out[y * W + x] = 255;
  return out;
}

// 5. Reflected glare: a bright spot that washes dark modules toward white.
function glare(img, s, r) {
  const cx = 0.42 * W + jitter(r, 15), cy = 0.42 * H + jitter(r, 15);
  const sigma = 0.2 * W;
  const g = Math.min(1, 1.15 * s);
  const out = new Float32Array(W * H);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const d2 = (x - cx) ** 2 + (y - cy) ** 2;
    const k = Math.min(1, g * 1.3 * Math.exp(-d2 / (2 * sigma * sigma)));
    const p = img[y * W + x];
    out[y * W + x] = p + (255 - p) * k;
  }
  return out;
}

// 6. Reduced light with repeatable noise: darker overall, plus Gaussian noise from the seed.
function dimNoise(img, s, r) {
  const gain = 1 - 0.8 * s, sd = 75 * s;
  const out = new Float32Array(W * H);
  for (let i = 0; i < W * H; i += 2) { // Box-Muller, two normals per draw
    const u1 = Math.max(r(), 1e-12), u2 = r();
    const m = Math.sqrt(-2 * Math.log(u1));
    out[i] = clamp(img[i] * gain + sd * m * Math.cos(2 * Math.PI * u2));
    if (i + 1 < W * H) out[i + 1] = clamp(img[i + 1] * gain + sd * m * Math.sin(2 * Math.PI * u2));
  }
  return out;
}

// 7. Two-pass box blur, radius 0.5 .. 8 px (level / 2). A fractional radius r weights the
// two outermost taps by r - floor(r), so all 16 levels differ.
function boxPass(src, rad, horiz) {
  const out = new Float32Array(W * H);
  const k = Math.floor(rad), f = rad - k, len = 2 * k + 1 + 2 * f;
  for (let line = 0; line < H; line++) {
    const at = (i) => { // white beyond the edges
      if (i < 0 || i >= W) return 255;
      return horiz ? src[line * W + i] : src[i * W + line];
    };
    let sum = 0;
    for (let i = -k; i <= k; i++) sum += at(i);
    for (let i = 0; i < W; i++) {
      const v = (sum + f * (at(i - k - 1) + at(i + k + 1))) / len;
      if (horiz) out[line * W + i] = v; else out[i * W + line] = v;
      sum += at(i + k + 1) - at(i - k);
    }
  }
  return out;
}
function blur(img, s) {
  const rad = s * 8;
  let a = img;
  for (let pass = 0; pass < 2; pass++) a = boxPass(boxPass(a, rad, true), rad, false);
  return a;
}

export const EFFECTS = [
  ["perspective", "横方向の遠近（台形ゆがみ）", perspective],
  ["crease", "影のついた折り目", crease],
  ["scratch", "白い斜めの擦り傷", scratch],
  ["mask", "中央の白い四角", mask],
  ["glare", "反射光", glare],
  ["dim-noise", "暗さ＋ノイズ", dimNoise],
  ["blur", "2 パスのボックスぼかし", blur],
];
export const LEVELS = 16;

export function apply(effect, img, level, r, code) {
  const e = EFFECTS.find((x) => x[0] === effect);
  if (!e) throw new Error(`unknown effect ${effect}`);
  return e[2](img, level / LEVELS, r, code);
}
