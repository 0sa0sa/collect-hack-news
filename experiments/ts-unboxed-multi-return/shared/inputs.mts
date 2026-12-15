// How many elements the article's 1,000 inputs really produce with its
// consumer `seed < input.stop ? ... : end`.
import { readFileSync } from "node:fs";

type Data = { start: number; stop: number; step: number };
const data: Data[] = JSON.parse(readFileSync(new URL("../data/one-thousand-inputs.json", import.meta.url), "utf-8"));
let produced = 0, empty = 0, nominal = 0;
for (const d of data) {
  nominal += (d.stop - d.start) / d.step; // what the article's input-stats.mts averages
  let n = 0;
  for (let s = d.start; s < d.stop; s += d.step) n++;
  produced += n;
  if (n === 0) empty++;
}
console.log(`inputs: ${data.length}`);
console.log(`mean of (stop-start)/step: ${(nominal / data.length).toFixed(1)}`);
console.log(`inputs that end at once (start > stop, step < 0): ${empty}`);
console.log(`elements actually produced per pass: ${produced} (mean ${(produced / data.length).toFixed(1)})`);
