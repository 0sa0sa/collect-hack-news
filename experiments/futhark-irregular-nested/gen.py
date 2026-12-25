"""Write every input and its expected output (Futhark text format) into data/.

Fixed seed, so both runs and every reader get the same numbers. Expected
outputs come from plain Python, independent of Futhark, so `futhark test`
fails loudly if a backend computes something else or if the workload is wrong.
Usage: python3 gen.py <out_dir>
"""
import random
import sys
from pathlib import Path

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
rng = random.Random(20261225)


def arr(xs, t):
    if not xs:
        return f"empty([0]{t})"
    if t == "f64":
        return "[" + ", ".join(f"{x!r}f64" for x in xs) + "]"
    return "[" + ", ".join(f"{x}{t}" for x in xs) + "]"


def write(name, inputs, outputs):
    (out / f"{name}.in").write_text("\n".join(inputs) + "\n")
    (out / f"{name}.out").write_text("\n".join(outputs) + "\n")


def tri(ns):
    return [n * (n - 1) // 2 for n in ns]


def grow(ns):
    return [8 * n * (n - 1) for n in ns]


def shrink_sim(n):
    xs, rounds, kept = list(range(n)), 0, 0
    while xs:
        xs = [y for y in (x // 2 for x in xs) if y > 0]
        rounds, kept = rounds + 1, kept + len(xs)
    return rounds * 1000000 + kept


def shrink(n):
    # Same as shrink_sim in O(n) without lists: x > 0 survives bit_length(x) - 1 rounds.
    if n == 0:
        return 0
    rounds = max(1, (n - 1).bit_length())
    return rounds * 1000000 + sum(x.bit_length() - 1 for x in range(1, n))


def spmv(rows, m, maxlen, integral):
    offs, lens, cols, vals = [], [], [], []
    for _ in range(rows):
        k = rng.randint(0, maxlen)
        offs.append(len(cols))
        lens.append(k)
        for _ in range(k):
            cols.append(rng.randrange(m))
            vals.append(float(rng.randint(-9, 9)) if integral else round(rng.uniform(-1, 1), 6))
    x = [float(rng.randint(-9, 9)) if integral else round(rng.uniform(-1, 1), 6) for _ in range(m)]
    y = [sum(vals[o + j] * x[cols[o + j]] for j in range(k)) for o, k in zip(offs, lens)]
    return [arr(offs, "i64"), arr(lens, "i64"), arr(cols, "i64"), arr(vals, "f64"), arr(x, "f64")], [arr(y, "f64")]


small = [0, 1, 2, 3, 4, 5, 10, 100, 1000, 4097]
assert all(shrink(n) == shrink_sim(n) for n in range(3000)), "shrink formula"
write("tri-small", [arr(small, "i64")], [arr(tri(small), "i64")])
write("grow-small", [arr(small, "i64")], [arr(grow(small), "i64")])
write("shrink-small", [arr(small, "i64")], [arr([shrink(n) for n in small], "i64")])
write("spmv-small", *spmv(6, 5, 4, True))
rs = [[rng.randrange(10) for _ in range(3)] for _ in range(4)]
write("regular-small", ["[" + ", ".join(arr(r, "i64") for r in rs) + "]"], [arr([2 * sum(r) for r in rs], "i64")])

ns = [rng.randrange(20000) for _ in range(20000)]
write("tri", [arr(ns, "i64")], [arr(tri(ns), "i64")])
ns = [rng.randrange(20000) for _ in range(2000)]
write("grow", [arr(ns, "i64")], [arr(grow(ns), "i64")])
ns = [rng.randrange(10000) for _ in range(2000)]
write("shrink", [arr(ns, "i64")], [arr([shrink(n) for n in ns], "i64")])
write("spmv", *spmv(50000, 50000, 80, False))
rs = [[rng.randrange(1000) for _ in range(4000)] for _ in range(1000)]
write("regular", ["[" + ", ".join(arr(r, "i64") for r in rs) + "]"], [arr([2 * sum(r) for r in rs], "i64")])

for f in sorted(out.iterdir()):
    print(f"{f.name:20} {f.stat().st_size:>11,} bytes")
