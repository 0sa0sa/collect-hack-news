// Before: the callback boxes its two return values into one object
// (from the article "Multiple Return Values, Without Boxing", CC0).
export type UnfoldResult<Seed, Result> = { seed: Seed; result: Result };

export function unfoldBoxed<Seed, Result>(
  seed: Seed,
  fn: (seed: Seed) => UnfoldResult<Seed, Result> | undefined,
): Array<Result> {
  const results: Array<Result> = [];
  let currentSeed = seed;
  let isDone = false;
  while (!isDone) {
    const stepResult = fn(currentSeed); // a new { seed, result } every step
    if (stepResult) {
      results.push(stepResult.result);
      currentSeed = stepResult.seed;
    } else {
      isDone = true;
    }
  }
  return results;
}

// Extra variant: the same box written as a two-element array (a "tuple").
export function unfoldTuple<Seed, Result>(
  seed: Seed,
  fn: (seed: Seed) => [Seed, Result] | undefined,
): Array<Result> {
  const results: Array<Result> = [];
  let currentSeed = seed;
  let isDone = false;
  while (!isDone) {
    const stepResult = fn(currentSeed); // a new [seed, result] every step
    if (stepResult) {
      results.push(stepResult[1]);
      currentSeed = stepResult[0];
    } else {
      isDone = true;
    }
  }
  return results;
}
