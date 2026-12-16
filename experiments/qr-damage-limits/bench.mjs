// QR damage limits: one CLI for every step in steps.toml.
//   node bench.mjs versions
//   node bench.mjs make   <png-dir> <code...>        draw the codes, check version / ECC
//   node bench.mjs sanity <code...>                  fails loudly if the workload is wrong
//   node bench.mjs torture <out.json> <seeds> <code...>
//   node bench.mjs timing <out.json> <reps> <code...>
//   node bench.mjs samples <out.json> <code...>      thumbnails for the post
//   node bench.mjs compare <before.json> <after.json>
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { PNG } from "pngjs";
import { CODES, SIZE, make, render, rng } from "./lib/codes.mjs";
import { EFFECTS, LEVELS, apply } from "./lib/damage.mjs";
import { DECODERS, decodeBoth, jsqr, zxing, rgba, toBytes } from "./lib/decode.mjs";

const require = createRequire(import.meta.url);
const [cmd, ...args] = process.argv.slice(2);
const die = (msg) => { console.error(`SANITY FAIL: ${msg}`); process.exit(1); };
const median = (xs) => { const a = [...xs].sort((p, q) => p - q); const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; };
const writeJSON = (p, obj) => { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, JSON.stringify(obj, null, 1) + "\n"); };

// Per seed: where the code sits on the pixel grid (a fraction of a module) and the
// effect's small placement jitter. The same jitter is used at all 16 levels of an effect,
// so within a seed only the strength changes from level to level.
function offset(code, seed) { const r = rng(seed); return [r() * code.modulePx, r() * code.modulePx]; }
function damaged(code, base, effectIdx, level, seed) {
  return apply(EFFECTS[effectIdx][0], base, level, rng(1000 + seed * 31 + effectIdx), code);
}

const expected = { "long-L": "L", "long-L-alt": "L", "short-H": "H", "long-H": "H", "short-L": "L" };

function savePng(file, gray, scale = 1) {
  const w = Math.round(SIZE / scale);
  const png = new PNG({ width: w, height: w });
  for (let y = 0; y < w; y++) for (let x = 0; x < w; x++) { // box downscale
    let s = 0, c = 0;
    for (let yy = Math.floor(y * scale); yy < Math.floor((y + 1) * scale); yy++)
      for (let xx = Math.floor(x * scale); xx < Math.floor((x + 1) * scale); xx++) { s += gray[yy * SIZE + xx]; c++; }
    const v = Math.round(s / c), i = 4 * (y * w + x);
    png.data[i] = png.data[i + 1] = png.data[i + 2] = v; png.data[i + 3] = 255;
  }
  const buf = PNG.sync.write(png, { colorType: 0 }); // grayscale: the images have no colour
  if (file) { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, buf); }
  return buf;
}

function strip(cells) { // 16 levels, each = passes out of the seeds
  return cells.map(([p, n]) => (p === n ? "#" : p * 2 >= n ? "+" : p > 0 ? "-" : ".")).join("");
}

const commands = {
  versions() {
    console.log(`node ${process.version}`);
    for (const p of ["qrcode", "jsqr", "@zxing/library", "pngjs"])
      console.log(`${p} ${require(`${p}/package.json`).version}`);
  },

  make(dir, ...names) {
    console.log("code         ECC  ver  modules  px/module  chars");
    for (const name of names) {
      const c = make(name);
      if (c.ecc !== expected[name]) die(`${name}: ECC ${c.ecc}, expected ${expected[name]}`);
      console.log(`${name.padEnd(12)} ${c.ecc}    ${String(c.version).padStart(2)}   ${String(c.n).padStart(4)}     ${c.modulePx.toFixed(2).padStart(5)}      ${c.text.length}`);
      savePng(path.join(dir, `${name}.png`), render(c, ...offset(c, 0)));
    }
    console.log(`canvas: ${SIZE} x ${SIZE} px for every code (same print size)`);
  },

  sanity(...names) {
    if (EFFECTS.length * LEVELS !== 112) die(`conditions = ${EFFECTS.length * LEVELS}, expected 112`);
    console.log(`conditions: ${EFFECTS.length} effects x ${LEVELS} levels = ${EFFECTS.length * LEVELS}`);
    // 1. the undamaged code must read exactly, with both decoders, at every grid offset
    for (const name of names) {
      const c = make(name);
      for (let seed = 0; seed < 20; seed++) {
        const got = decodeBoth(render(c, ...offset(c, seed)));
        for (const d of DECODERS) if (got[d] !== c.text) die(`${name} seed ${seed}: ${d} read ${JSON.stringify(got[d])} on the undamaged code`);
      }
      console.log(`undamaged ${name}: 20/20 seeds exact with jsqr and zxing`);
    }
    // 2. a blank print must not read
    const blank = decodeBoth(new Float32Array(SIZE * SIZE).fill(255));
    if (blank.jsqr !== null || blank.zxing !== null) die(`blank image decoded: ${JSON.stringify(blank)}`);
    console.log("blank image: no read (as it should)");
    // 3. the exact-match check must notice a different payload
    const other = make("long-L-alt"), mine = make("long-L");
    const got = decodeBoth(render(other));
    if (got.jsqr === mine.text || got.zxing === mine.text || got.jsqr !== other.text) die("exact-match check cannot tell payloads apart");
    console.log("wrong payload: detected as a mismatch (as it should)");
    // 4. the damage must actually change pixels and get stronger with the level
    const c = make(names[0]); const base = render(c);
    for (let e = 0; e < EFFECTS.length; e++) {
      const diff = (lv) => { const d = damaged(c, base, e, lv, 0); let s = 0; for (let i = 0; i < d.length; i++) s += Math.abs(d[i] - base[i]); return s / d.length; };
      const lo = diff(1), hi = diff(16);
      if (!(hi > lo && lo > 0)) die(`${EFFECTS[e][0]}: mean pixel change level 1 = ${lo.toFixed(2)}, level 16 = ${hi.toFixed(2)}`);
    }
    console.log("every effect changes pixels, more at level 16 than at level 1");
    console.log("sanity: OK");
  },

  torture(out, seedsArg, ...names) {
    const seeds = Number(seedsArg);
    const t0 = performance.now();
    const doc = { seeds, levels: LEVELS, effects: EFFECTS.map((e) => ({ id: e[0], ja: e[1] })), codes: {} };
    let images = 0;
    for (const name of names) {
      const c = make(name);
      const res = { jsqr: [], zxing: [] }; // [effect][level-1][seed] = 1 pass, 0 no read, -1 misread
      for (let e = 0; e < EFFECTS.length; e++) {
        for (const d of DECODERS) res[d].push(Array.from({ length: LEVELS }, () => []));
        for (let seed = 0; seed < seeds; seed++) {
          const base = render(c, ...offset(c, seed));
          for (let lv = 1; lv <= LEVELS; lv++) {
            const got = decodeBoth(damaged(c, base, e, lv, seed));
            images++;
            for (const d of DECODERS) res[d][e][lv - 1].push(got[d] === c.text ? 1 : got[d] === null ? 0 : -1);
          }
        }
      }
      // summary per decoder (and "either decoder")
      const summary = {};
      for (const d of [...DECODERS, "either"]) {
        const cell = (e, l, s) => (d === "either" ? (res.jsqr[e][l][s] === 1 || res.zxing[e][l][s] === 1 ? 1 : 0) : res[d][e][l][s]);
        let pass = 0, misread = 0, total = 0, recover = 0;
        const perEffect = {};
        for (let e = 0; e < EFFECTS.length; e++) {
          const firstFail = [];
          let ePass = 0;
          for (let s = 0; s < seeds; s++) {
            let ff = LEVELS + 1; // 17 = never failed
            for (let l = 0; l < LEVELS; l++) {
              const v = cell(e, l, s); total++;
              if (v === 1) { pass++; ePass++; if (ff <= LEVELS) recover++; }
              else { if (v === -1) misread++; if (ff > LEVELS) ff = l + 1; }
            }
            firstFail.push(ff);
          }
          perEffect[EFFECTS[e][0]] = { pass_rate: ePass / (seeds * LEVELS), first_fail_median: median(firstFail), first_fail: firstFail };
        }
        summary[d] = { pass, total, pass_rate: pass / total, misread, recoveries: recover, effects: perEffect };
      }
      doc.codes[name] = { ecc: c.ecc, version: c.version, n: c.n, module_px: c.modulePx, chars: c.text.length, role: c.role, summary, cells: res };
      // terminal view: one strip per effect, 16 levels left to right
      console.log(`\n${name}  (v${c.version}, ${c.n}x${c.n}, ${c.modulePx.toFixed(1)} px/module)   # 20/20  + >=10  - 1-9  . 0`);
      for (let e = 0; e < EFFECTS.length; e++) {
        const row = DECODERS.map((d) => strip(res[d][e].map((col) => [col.filter((v) => v === 1).length, col.length])));
        console.log(`  ${EFFECTS[e][0].padEnd(12)} jsQR ${row[0]}   ZXing ${row[1]}`);
      }
      for (const d of DECODERS) {
        const s = summary[d];
        console.log(`  ${d.padEnd(6)} pass ${(100 * s.pass_rate).toFixed(1)}% (${s.pass}/${s.total})  misread ${s.misread}  re-read after first fail ${s.recoveries}`);
      }
    }
    const expectImages = names.length * EFFECTS.length * LEVELS * seeds;
    if (images !== expectImages) die(`decoded ${images} images, expected ${expectImages}`);
    doc.images = images;
    doc.wall_s = (performance.now() - t0) / 1000;
    writeJSON(out, doc);
    console.log(`\nimages decoded: ${images} (= ${names.length} codes x 112 conditions x ${seeds} seeds), x2 decoders`);
  },

  timing(out, repsArg, ...names) {
    const reps = Number(repsArg);
    const doc = { reps, codes: {} };
    console.log(`decode time per image, median of ${reps} runs after 5 warm-up runs (ms)`);
    console.log("code          image          jsQR    ZXing");
    for (const name of names) {
      const c = make(name);
      const base = render(c);
      const imgs = [["undamaged", base], ...EFFECTS.map((e, i) => [`${e[0]}@8`, damaged(c, base, i, 8, 0)])];
      doc.codes[name] = {};
      for (const [label, gray] of imgs) {
        const g = toBytes(gray), px = rgba(g);
        const row = {};
        for (const [d, fn, arg] of [["jsqr", jsqr, px], ["zxing", zxing, g]]) {
          for (let i = 0; i < 5; i++) fn(arg);
          const ts = [];
          for (let i = 0; i < reps; i++) { const t = performance.now(); fn(arg); ts.push(performance.now() - t); }
          row[d] = { median_ms: median(ts), min_ms: Math.min(...ts), max_ms: Math.max(...ts), read: fn(arg) === c.text };
        }
        doc.codes[name][label] = row;
        if (label === "undamaged" || label === "blur@8")
          console.log(`${name.padEnd(13)} ${label.padEnd(12)} ${row.jsqr.median_ms.toFixed(2).padStart(7)}  ${row.zxing.median_ms.toFixed(2).padStart(7)}`);
      }
      for (const d of DECODERS) doc.codes[name][`median_all_${d}`] = median(imgs.map(([l]) => doc.codes[name][l][d].median_ms));
    }
    writeJSON(out, doc);
    console.log(`(all ${EFFECTS.length + 1} images per code are in ${path.basename(out)})`);
  },

  samples(out, ...names) {
    const doc = { levels: [0, 4, 8, 12, 16], effects: EFFECTS.map((e) => ({ id: e[0], ja: e[1] })), codes: {} };
    for (const name of names) {
      const c = make(name); const base = render(c, ...offset(c, 0));
      doc.codes[name] = EFFECTS.map((e, i) => doc.levels.map((lv) => {
        const g = lv === 0 ? base : damaged(c, base, i, lv, 0);
        const got = decodeBoth(g);
        return { png: savePng(null, g, 3).toString("base64"), jsqr: got.jsqr === c.text, zxing: got.zxing === c.text };
      }));
    }
    writeJSON(out, doc);
    console.log(`thumbnails: ${names.length} codes x ${EFFECTS.length} effects x ${doc.levels.length} levels (seed 0)`);
  },

  compare(beforePath, afterPath) {
    const b = JSON.parse(fs.readFileSync(beforePath)), a = JSON.parse(fs.readFileSync(afterPath));
    const all = { ...b.codes, ...a.codes };
    console.log("code         role                              jsQR    ZXing  either  misread");
    for (const [name, c] of Object.entries(all)) {
      const s = c.summary;
      console.log(`${name.padEnd(12)} ${c.role.padEnd(26)} ${(100 * s.jsqr.pass_rate).toFixed(1).padStart(6)}% ${(100 * s.zxing.pass_rate).toFixed(1).padStart(6)}% ${(100 * s.either.pass_rate).toFixed(1).padStart(6)}%  ${s.jsqr.misread + s.zxing.misread}`);
    }
    console.log("\nfirst failing level (median of seeds; 17 = never failed), Before -> After");
    const B = all["long-L"].summary, A = all["short-H"].summary;
    for (const e of b.effects) {
      console.log(`  ${e.id.padEnd(12)} jsQR ${String(B.jsqr.effects[e.id].first_fail_median).padStart(4)} -> ${String(A.jsqr.effects[e.id].first_fail_median).padStart(4)}   ZXing ${String(B.zxing.effects[e.id].first_fail_median).padStart(4)} -> ${String(A.zxing.effects[e.id].first_fail_median).padStart(4)}`);
    }
    const ctl = all["long-L-alt"].summary;
    const gap = Math.max(...["jsqr", "zxing"].map((d) => Math.abs(ctl[d].pass_rate - B[d].pass_rate)));
    console.log(`\ncontrol (same length, other URL) vs Before: largest gap ${(100 * gap).toFixed(1)} points`);
  },
};

if (!commands[cmd]) { console.error(`unknown command ${cmd}`); process.exit(2); }
commands[cmd](...args);
