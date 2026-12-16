// The QR codes under test and how they are drawn onto the 384 x 384 "print".
// Payloads point at example.com (reserved for documentation); nothing is ever fetched.
import QRCode from "qrcode";

export const SIZE = 384; // the same canvas ("print size") for every code
export const QUIET = 4; // quiet zone in modules, as the QR standard asks

const LONG = "https://example.com/menu/winter-2026/table-card?utm_source=print&utm_medium=table&utm_campaign=winter&lang=ja#specials";
const LONG_ALT = "https://example.com/shop/summer-2027/flyer-card?utm_source=paper&utm_medium=flyer&utm_campaign=summer&lang=en#discount";
const SHORT = "https://example.com/m";

// name -> { text, ecc, role }
export const CODES = {
  "long-L": { text: LONG, ecc: "L", role: "Before: 長い URL + 誤り訂正 L" },
  "long-L-alt": { text: LONG_ALT, ecc: "L", role: "対照: 同じ長さの別の URL + L" },
  "short-H": { text: SHORT, ecc: "H", role: "After: 短い URL + 誤り訂正 H" },
  "long-H": { text: LONG, ecc: "H", role: "分解: 長い URL + H" },
  "short-L": { text: SHORT, ecc: "L", role: "分解: 短い URL + L" },
};

export function make(name) {
  const c = CODES[name];
  if (!c) throw new Error(`unknown code ${name}`);
  const q = QRCode.create(c.text, { errorCorrectionLevel: c.ecc });
  const n = q.modules.size;
  return {
    name, text: c.text, ecc: c.ecc, role: c.role, version: q.version, n,
    modules: q.modules.data, // Uint8Array n*n, 1 = dark
    modulePx: SIZE / (n + 2 * QUIET),
  };
}

// Nearest-neighbour drawing; (ox, oy) shifts the code by a fraction of a module (per seed),
// so the module edges fall on different pixels. Returns gray levels 0..255 (Float32Array).
export function render(code, ox = 0, oy = 0) {
  const { n, modules, modulePx } = code;
  const img = new Float32Array(SIZE * SIZE).fill(255);
  for (let y = 0; y < SIZE; y++) {
    const my = Math.floor((y + 0.5 - oy) / modulePx) - QUIET;
    if (my < 0 || my >= n) continue;
    for (let x = 0; x < SIZE; x++) {
      const mx = Math.floor((x + 0.5 - ox) / modulePx) - QUIET;
      if (mx >= 0 && mx < n && modules[my * n + mx]) img[y * SIZE + x] = 0;
    }
  }
  return img;
}

// Small deterministic PRNG (mulberry32) so every seed is repeatable.
export function rng(seed) {
  let a = (seed * 0x9e3779b9 + 0x6d2b79f5) >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
