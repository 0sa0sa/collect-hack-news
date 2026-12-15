// What unfold does, on one tiny input: start 0, stop 10, step 3.
import { unfoldBoxed } from "../before/unfold.mts";
import { unfoldUnboxed } from "../after/unfold.mts";

const input = { start: 0, stop: 10, step: 3 };
const boxed = unfoldBoxed(input.start, (seed: number) =>
  seed < input.stop ? { seed: seed + input.step, result: seed } : undefined);
const unboxed = unfoldUnboxed<number, number>(input.start, (seed, step, end) =>
  seed < input.stop ? step(seed + input.step, seed) : end());
console.log("boxed  :", JSON.stringify(boxed));
console.log("unboxed:", JSON.stringify(unboxed));
