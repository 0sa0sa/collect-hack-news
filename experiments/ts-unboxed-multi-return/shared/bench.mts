// One measurement process:
//   node --expose-gc shared/bench.mts <impl> <workload> <time|gc>
// Prints one JSON line with the measured timings (warm-up excluded).
// mode "time": wall ms only, nothing else running.
// mode "gc": also a GCProfiler per timing -> GC count, pause and an estimate
// of bytes allocated. The profiler costs time per GC, so its timings are not
// used for speed.
import { readFileSync } from "node:fs";
import { GCProfiler } from "node:v8";
import v8 from "node:v8";
import { unfoldBoxed, unfoldTuple } from "../before/unfold.mts";
import { unfoldUnboxed } from "../after/unfold.mts";

type Data = { start: number; stop: number; step: number };
const [impl, workload, mode] = process.argv.slice(2) as [string, string, string];
if (mode !== "time" && mode !== "gc") throw new Error("mode must be time or gc");
const WARMUP = 5;
const MEASURED = 10;

// The article's own 1,000 inputs (its published one-thousand-inputs.json, 10
// passes per timing, as in its run-benchmarks.mts), or one long unfold of n
// elements repeated so that a timing produces at least 2e6 elements.
const here = new URL("..", import.meta.url).pathname;
let inputs: Data[];
let passes: number;
if (workload === "article") {
  inputs = JSON.parse(readFileSync(here + "data/one-thousand-inputs.json", "utf-8"));
  passes = 10;
} else {
  const n = Number(workload);
  inputs = [{ start: 0, stop: n, step: 1 }];
  passes = Math.max(1, Math.round(2e6 / n));
}

// The consumers are the article's (runBoxed / runUnboxed), plus a tuple one.
function runBoxed(out: number[][]) {
  for (let i = 0; i < inputs.length; i++) {
    const input = inputs[i]!;
    out.push(unfoldBoxed(input.start, (seed: number) =>
      seed < input.stop ? { seed: seed + input.step, result: seed } : undefined));
  }
}
function runTuple(out: number[][]) {
  for (let i = 0; i < inputs.length; i++) {
    const input = inputs[i]!;
    out.push(unfoldTuple(input.start, (seed: number): [number, number] | undefined =>
      seed < input.stop ? [seed + input.step, seed] : undefined));
  }
}
function runUnboxed(out: number[][]) {
  for (let i = 0; i < inputs.length; i++) {
    const input = inputs[i]!;
    out.push(unfoldUnboxed<number, number>(input.start, (seed, step, end) =>
      seed < input.stop ? step(seed + input.step, seed) : end()));
  }
}
const run = { boxed: runBoxed, "boxed-control": runBoxed, tuple: runTuple, unboxed: runUnboxed }[impl];
if (!run) throw new Error(`unknown impl ${impl}`);

// FNV-1a over every produced value, to check all implementations agree.
function digest(arrays: number[][]): string {
  let h = 0x811c9dc5;
  for (const a of arrays) {
    h = Math.imul(h ^ a.length, 0x01000193);
    for (const x of a) h = Math.imul(h ^ (x | 0), 0x01000193);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

const gc = (globalThis as { gc?: () => void }).gc;
if (!gc) throw new Error("run with --expose-gc");

const timings: object[] = [];
let hash = "";
let elements = 0;
for (let t = 0; t < WARMUP + MEASURED; t++) {
  gc(); // start each timing from a collected heap, as the article does
  const out: number[][] = [];
  const prof = mode === "gc" ? new GCProfiler() : undefined;
  prof?.start();
  const used0 = v8.getHeapStatistics().used_heap_size;
  const t0 = performance.now();
  for (let p = 0; p < passes; p++) run(out);
  const ms = performance.now() - t0;
  const used1 = v8.getHeapStatistics().used_heap_size;
  const stats = prof?.stop()?.statistics ?? [];
  // allocated ~= heap growth + everything GC freed during the timing
  let freed = 0, pauseUs = 0, scavenges = 0;
  for (const s of stats) {
    freed += s.beforeGC.heapStatistics.usedHeapSize - s.afterGC.heapStatistics.usedHeapSize;
    pauseUs += s.cost;
    if (s.gcType === "Scavenge" || s.gcType === "MinorMarkSweep") scavenges++;
  }
  if (t === 0) {
    hash = digest(out);
    elements = out.reduce((n, a) => n + a.length, 0);
  }
  if (t >= WARMUP) {
    timings.push(mode === "time" ? { ms: +ms.toFixed(3) }
      : { ms: +ms.toFixed(3), gcs: stats.length, scavenges, gc_pause_ms: +(pauseUs / 1000).toFixed(3),
          alloc_bytes: used1 - used0 + freed });
  }
}
console.log(JSON.stringify({ impl, workload, mode, passes, elements, hash, node: process.version, timings }));
