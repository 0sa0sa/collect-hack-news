// The two decoders the QR Torture Lab names, fed the same gray pixels.
import jsQR from "jsqr";
import zx from "@zxing/library";
import { SIZE } from "./codes.mjs";

const { RGBLuminanceSource, BinaryBitmap, HybridBinarizer, QRCodeReader } = zx;
const reader = new QRCodeReader();

export function toBytes(gray) {
  const g = new Uint8ClampedArray(SIZE * SIZE);
  for (let i = 0; i < g.length; i++) g[i] = Math.round(gray[i]);
  return g;
}

export function rgba(g) {
  const out = new Uint8ClampedArray(g.length * 4);
  for (let i = 0; i < g.length; i++) { out[4 * i] = out[4 * i + 1] = out[4 * i + 2] = g[i]; out[4 * i + 3] = 255; }
  return out;
}

// Each returns the decoded text or null. Pixel conversion is done by the caller, so the
// timing below measures only the decoder.
export function jsqr(rgbaPixels) {
  const r = jsQR(rgbaPixels, SIZE, SIZE, { inversionAttempts: "dontInvert" });
  return r ? r.data : null;
}

export function zxing(grayBytes) {
  try {
    const src = new RGBLuminanceSource(grayBytes, SIZE, SIZE);
    const r = reader.decode(new BinaryBitmap(new HybridBinarizer(src)));
    return r.getText();
  } catch {
    return null;
  } finally {
    reader.reset();
  }
}

export const DECODERS = ["jsqr", "zxing"];

export function decodeBoth(gray) {
  const g = toBytes(gray);
  return { jsqr: jsqr(rgba(g)), zxing: zxing(g) };
}
