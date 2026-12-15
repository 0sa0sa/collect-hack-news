// After: no box. The callback gets two continuations, step and end, and
// calls one of them; they write straight into unfold's local state
// (from the article "Multiple Return Values, Without Boxing", CC0).
export function unfoldUnboxed<Seed, Result>(
  seed: Seed,
  fn: <T>(
    seed: Seed,
    step: (seed: Seed, result: Result) => T,
    end: () => T,
  ) => T,
): Array<Result> {
  const results: Array<Result> = [];
  let currentSeed = seed;
  let isDone = false;
  function step(seed: Seed, result: Result) {
    results.push(result);
    currentSeed = seed;
  }
  function end() {
    isDone = true;
  }
  while (!isDone) {
    fn(currentSeed, step, end); // nothing is returned, nothing is boxed
  }
  return results;
}
