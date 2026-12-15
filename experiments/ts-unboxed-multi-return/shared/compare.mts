// Before vs After from the two sides' results/bench.json.
// Usage: node shared/compare.mts <before bench.json> <after bench.json>
// The fair ratio is the same-run one: the After side measures unboxed and the
// boxed control interleaved in one time window. The cross-run ratio (Before's
// boxed vs After's unboxed) also carries whatever the machine did in between;
// control ÷ boxed shows how much that was.
import { readFileSync, writeFileSync } from "node:fs";

const [beforePath, afterPath] = process.argv.slice(2) as [string, string];
const before = JSON.parse(readFileSync(beforePath, "utf-8"));
const after = JSON.parse(readFileSync(afterPath, "utf-8"));
const rows = [...before.rows, ...after.rows];
const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m]! : (s[m - 1]! + s[m]!) / 2;
};
const procMs = (impl: string, w: string) => rows.filter((r: any) => r.impl === impl && r.workload === w && r.mode === "time")
  .map((r: any) => median(r.timings.map((t: any) => t.ms)));

let mismatches = 0;
const out: any = { workloads: {} };
console.log("ratios of median ms (higher = slower than unboxed)");
console.log("workload   same run: boxed/unboxed | Before run: boxed/unboxed  tuple/unboxed | control/boxed");
for (const w of before.workloads as string[]) {
  const hashes = new Set(rows.filter((r: any) => r.workload === w).map((r: any) => r.hash));
  mismatches += hashes.size - 1;
  const m = Object.fromEntries(["boxed", "tuple", "unboxed", "boxed-control"].map((i) => [i, median(procMs(i, w))]));
  const ratio = { same_run_boxed_over_unboxed: m["boxed-control"] / m.unboxed, cross_run_boxed_over_unboxed: m.boxed / m.unboxed,
                  cross_run_tuple_over_unboxed: m.tuple / m.unboxed, control_over_boxed: m["boxed-control"] / m.boxed };
  out.workloads[w] = { median_ms: m, ...ratio, distinct_hashes: hashes.size };
  console.log(`${w.padEnd(10)} ${ratio.same_run_boxed_over_unboxed.toFixed(2).padStart(21)}x | ${ratio.cross_run_boxed_over_unboxed.toFixed(2).padStart(24)}x ${ratio.cross_run_tuple_over_unboxed.toFixed(2).padStart(13)}x | ${ratio.control_over_boxed.toFixed(2).padStart(12)}x`);
}
out.output_mismatches = mismatches;
console.log(`output mismatches across all implementations and workloads: ${mismatches}`);
writeFileSync(afterPath.replace(/bench\.json$/, "compare.json"), JSON.stringify(out, null, 1) + "\n");
