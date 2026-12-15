// Runs shared/bench.mts in fresh processes, interleaving implementations so
// that drift of the machine hits all of them alike, and writes
// <outdir>/bench.json. Usage: node shared/driver.mts <outdir> <procs> <impl>...
import { spawnSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";

const [outDir, procsArg, ...impls] = process.argv.slice(2) as [string, string, ...string[]];
const PROCS = Number(procsArg);
const WORKLOADS = ["article", "1000", "100000", "10000000"];
const bench = new URL("bench.mts", import.meta.url).pathname;

type Row = { impl: string; workload: string; mode: string; proc: number; elements: number; hash: string;
             timings: { ms: number; gcs?: number; scavenges?: number; gc_pause_ms?: number; alloc_bytes?: number }[] };
const rows: Row[] = [];
const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m]! : (s[m - 1]! + s[m]!) / 2;
};

const t0 = Date.now();
for (let p = 1; p <= PROCS; p++) {
  for (const workload of WORKLOADS) {
    // rotate the order every round so no implementation always goes first
    const order = impls.map((_, i) => impls[(i + p) % impls.length]!);
    for (const impl of order) {
      for (const mode of ["time", "gc"]) {
        const r = spawnSync(process.execPath, ["--expose-gc", bench, impl, workload, mode], { encoding: "utf-8" });
        if (r.status !== 0) throw new Error(`${impl} ${workload} ${mode}: ${r.stderr}`);
        rows.push({ ...JSON.parse(r.stdout), proc: p });
      }
    }
  }
  process.stdout.write(`round ${p}/${PROCS} done (${((Date.now() - t0) / 1000).toFixed(0)} s)\n`);
}

mkdirSync(outDir, { recursive: true });
writeFileSync(`${outDir}/bench.json`, JSON.stringify({ node: process.version, procs: PROCS, impls, workloads: WORKLOADS,
  warmup_timings: 5, measured_timings: 10, rows }, null, 1) + "\n");

// Summary: median over processes of each process's median timing.
console.log("\nworkload   impl            ms/timing median (min-max over processes)  GCs  B/element  hash");
for (const workload of WORKLOADS) {
  for (const impl of impls) {
    const mine = rows.filter((r) => r.impl === impl && r.workload === workload);
    const ms = mine.filter((r) => r.mode === "time").map((r) => median(r.timings.map((t) => t.ms)));
    const gc = mine.filter((r) => r.mode === "gc");
    const gcs = median(gc.map((r) => median(r.timings.map((t) => t.gcs!))));
    const bpe = median(gc.map((r) => median(r.timings.map((t) => t.alloc_bytes! / r.elements))));
    const hashes = [...new Set(mine.map((r) => r.hash))].join(",");
    console.log(`${workload.padEnd(10)} ${impl.padEnd(15)} ${median(ms).toFixed(2).padStart(8)} (${Math.min(...ms).toFixed(2)}-${Math.max(...ms).toFixed(2)})`.padEnd(70)
      + `${String(gcs).padStart(4)} ${bpe.toFixed(1).padStart(9)}  ${hashes}`);
  }
}
