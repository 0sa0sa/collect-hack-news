"""Weak-RSA lab: synthetic keys only. Subcommands (see steps.toml):

  gen     KEYS OUT            three groups -> KEYS (public moduli + labels), OUT (counts, timing)
  sanity                      ground-truth checks; prints SANITY OK or exits 1
  badkeys KEYS OUT            badkeys 0.0.24 default checks (minus blocklist) on every key
  fermat  KEYS OUT            Fermat rounds and time vs. the prime gap, plus a normal-key control
  batch   KEYS OUT            batch GCD over the three groups, then badkeys again with the found primes
  bulk    KEYS BULK           KEYS + extra normal keys, shuffled, for the scaling run
  scale   BULK OUT            batch GCD vs. pairwise GCD time at several set sizes

No private key (p, q, d) is ever written to disk or printed.
"""
import json
import random
import statistics
import sys
import time
from pathlib import Path

import gmpy2

import keys as K

BADKEYS_CHECKS = None  # filled in by _badkeys()


def log2(x) -> float:
    x = gmpy2.mpz(x)
    if x <= 0:
        return float("-inf")
    return float(gmpy2.log2(gmpy2.mpfr(x)))


def write(path: str, obj) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {path}")


def load_keys(path: str):
    d = json.loads(Path(path).read_text())
    return [(k["meta"], gmpy2.mpz(k["n"], 16)) for k in d["keys"]]


def summary(xs: list[float]) -> dict:
    return {"median": statistics.median(xs), "min": min(xs), "max": max(xs), "runs": len(xs)}


# ---- the two attacks ----

def fermat(n, cap=None):
    """Fermat factoring exactly as badkeys counts it: a starts at isqrt(n), one round = a += 1.
    Returns (rounds, p, q) or (rounds, None, None) when cap rounds pass without a square."""
    a = gmpy2.isqrt(n)
    b2 = a * a - n
    c = 0
    while b2 < 0 or not gmpy2.is_square(b2):
        b2 += 2 * a + 1
        a += 1
        c += 1
        if cap is not None and c > cap:
            return c, None, None
    b = gmpy2.isqrt(b2)
    return c, a + b, a - b


def fermat_rounds_predicted(p, q):
    """Rounds = (p+q)/2 - isqrt(pq), which is about (q-p)^2 / (8 sqrt(n)): 4x per extra bit of gap."""
    gmpy2.get_context().precision = 2200
    d = gmpy2.mpfr(q - p)
    return d * d / (8 * gmpy2.sqrt(gmpy2.mpfr(p * q)))


def batch_gcd(ns):
    """Bernstein's batch GCD: product tree, then remainder tree of P mod n_i^2.
    Returns gcd(n_i, P / n_i) for each i (1 = shares no prime with any other key)."""
    tree = [list(ns)]
    while len(tree[-1]) > 1:
        lv = tree[-1]
        tree.append([lv[i] * lv[i + 1] if i + 1 < len(lv) else lv[i] for i in range(0, len(lv), 2)])
    rems = tree[-1]
    for lv in reversed(tree[:-1]):
        rems = [rems[i // 2] % (lv[i] * lv[i]) for i in range(len(lv))]
    return [gmpy2.gcd(n, r // n) for n, r in zip(ns, rems)]


def pairwise_gcd(ns):
    out = [gmpy2.mpz(1)] * len(ns)
    for i in range(len(ns)):
        for j in range(i + 1, len(ns)):
            g = gmpy2.gcd(ns[i], ns[j])
            if g != 1:
                out[i] = g
                out[j] = g
    return out


# ---- badkeys ----

def _badkeys():
    import badkeys
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    global BADKEYS_CHECKS
    # Every default check except "blocklist", which needs a separate download (--update-bl).
    BADKEYS_CHECKS = [c for c in badkeys.defaultchecks if c != "blocklist"]

    def check(n) -> list[str]:
        pem = rsa.RSAPublicNumbers(K.E, int(n)).public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        r = badkeys.checkpubkey(pem.decode(), checks=BADKEYS_CHECKS)
        return sorted(r["results"])
    return badkeys, check


def tally(entries, results) -> dict:
    """Detected count per group (and per k for close keys), and which checks fired."""
    out = {}
    for (meta, _), found in zip(entries, results):
        g = out.setdefault(meta["group"], {"total": 0, "detected": 0, "by_check": {}})
        g["total"] += 1
        g["detected"] += bool(found)
        for c in found:
            g["by_check"][c] = g["by_check"].get(c, 0) + 1
    byk = {}
    for (meta, _), found in zip(entries, results):
        if meta["group"] == "close":
            b = byk.setdefault(meta["k"], {"k": meta["k"], "total": 0, "detected": 0})
            b["total"] += 1
            b["detected"] += bool(found)
    return {"groups": out, "close_by_k": [byk[k] for k in sorted(byk)]}


def print_tally(t: dict) -> None:
    names = {"close": "素数が近い", "shared": "素数を共有", "normal": "正常（対照）"}
    print(f"{'群':<10}{'鍵の数':>8}{'検出':>8}{'検出率':>9}   検出したチェック")
    for g in ("close", "shared", "normal"):
        r = t["groups"][g]
        print(f"{names[g]:<10}{r['total']:>8}{r['detected']:>8}{100 * r['detected'] / r['total']:>8.1f}%   {r['by_check'] or '-'}")
    print("素数の差 2^k ごと（素数が近い群、各 20 鍵）:")
    print("  " + " ".join(f"{b['k']:>4}" for b in t["close_by_k"]))
    print("  " + " ".join(f"{b['detected']:>4}" for b in t["close_by_k"]))


# ---- subcommands ----

def cmd_gen(keys_path, out_path):
    t0 = time.perf_counter()
    entries, gaps = [], {}
    for meta, p, q in K.main_set():
        n = p * q
        assert n.bit_length() == 2048, meta
        if meta["group"] == "close":
            gaps.setdefault(meta["k"], []).append(log2(q - p))
        entries.append({"meta": meta, "n": format(n, "x")})
    dt = time.perf_counter() - t0
    Path(keys_path).parent.mkdir(parents=True, exist_ok=True)
    Path(keys_path).write_text(json.dumps({"keys": entries}))
    counts = {}
    for e in entries:
        counts[e["meta"]["group"]] = counts.get(e["meta"]["group"], 0) + 1
    print(f"{len(entries)} keys (2048-bit, e = {K.E}) in {dt:.1f} s: {counts}")
    print("log2(q - p) for the close group, per k: " +
          ", ".join(f"{k}: {min(v):.3f}-{max(v):.3f}" for k, v in gaps.items()))
    write(out_path, {"counts": counts, "seconds": dt, "close_gap_log2": {str(k): [min(v), max(v)] for k, v in gaps.items()},
                     "close_k": K.CLOSE_K, "close_per_k": K.CLOSE_PER_K, "shared_pairs": K.SHARED_PAIRS, "normal": K.NORMAL})


def fail(msg):
    print(f"SANITY FAIL: {msg}")
    sys.exit(1)


def cmd_sanity():
    # 1. generator: deterministic, right sizes, right structure
    if K.close_key(512, 3) != K.close_key(512, 3):
        fail("generator is not deterministic")
    for k in K.CLOSE_K:
        p, q = K.close_key(k, 0)
        n = p * q
        if not (n.bit_length() == 2048 and gmpy2.is_prime(p, 50) and gmpy2.is_prime(q, 50)):
            fail(f"close key k={k} is not a 2048-bit product of two primes")
        if not (k <= log2(q - p) < k + 0.01):
            fail(f"close key k={k}: log2(q-p) = {log2(q - p)}")
        rounds, fp, fq = fermat(n)
        if fp * fq != n or {fp, fq} != {p, q}:
            fail(f"Fermat did not recover the factors for k={k}")
        pred = fermat_rounds_predicted(p, q)
        if abs(rounds - pred) > 1:
            fail(f"Fermat rounds {rounds} != predicted {pred:.1f} for k={k}")
    (p1, q1), (p2, q2) = K.shared_pair(0)
    if p1 != p2 or q1 == q2:
        fail("shared pair does not share exactly one prime")
    p, q = K.normal_key(0)
    if log2(abs(p - q)) < 1000:
        fail("normal key has close primes")
    print("generator: deterministic, 2048-bit n, q - p ~ 2^k, Fermat recovers p and q: ok")
    # 2. batch GCD agrees with pairwise GCD on a set with known answers
    ns, truth = [], []
    for j in range(3):
        for p, q in K.shared_pair(j):
            ns.append(p * q)
            truth.append(p)
    for i in range(20):
        p, q = K.normal_key(i)
        ns.append(p * q)
        truth.append(1)
    rng = random.Random("sanity-shuffle")
    order = list(range(len(ns)))
    rng.shuffle(order)
    ns, truth = [ns[i] for i in order], [truth[i] for i in order]
    bg, pw = batch_gcd(ns), pairwise_gcd(ns)
    if bg != pw or [int(g) for g in bg] != [int(t) for t in truth]:
        fail("batch GCD / pairwise GCD do not find exactly the planted shared primes")
    print("batch GCD = pairwise GCD = planted shared primes (6 of 26 keys): ok")
    # 3. badkeys is the version we pinned and sees what it should
    badkeys, check = _badkeys()
    if badkeys.__version__ != "0.0.24":
        fail(f"badkeys {badkeys.__version__}")
    p, q = K.close_key(500, 0)
    if "fermat" not in check(p * q):
        fail("badkeys does not flag a key with q - p ~ 2^500")
    p, q = K.normal_key(0)
    if check(p * q):
        fail("badkeys flags a normal key")
    p, q = K.normal_key(1)
    if "smallfactors" not in check(p * 65537):  # a 1041-bit "key" with a tiny factor
        fail("badkeys does not flag a modulus with a small factor")
    print(f"badkeys {badkeys.__version__}: checks {BADKEYS_CHECKS}; flags a 2^500 gap and a small factor, passes a normal key: ok")
    print("SANITY OK")


def cmd_badkeys(keys_path, out_path):
    badkeys, check = _badkeys()
    entries = load_keys(keys_path)
    t0 = time.perf_counter()
    results = [check(n) for _, n in entries]
    dt = time.perf_counter() - t0
    t = tally(entries, results)
    # The fermat check must agree with our own Fermat count (badkeys stops after 100 rounds).
    mismatch = 0
    for (meta, n), found in zip(entries, results):
        if meta["group"] == "close":
            rounds, fp, _ = fermat(n, cap=100)
            mismatch += (fp is not None) != ("fermat" in found)
    print_tally(t)
    print(f"{len(entries)} keys in {dt:.1f} s ({1000 * dt / len(entries):.2f} ms/key); "
          f"own Fermat (<=100 rounds) disagrees with badkeys on {mismatch} close keys")
    if mismatch:
        fail("badkeys' fermat check and our Fermat count disagree")
    write(out_path, {"badkeys": badkeys.__version__, "checks": BADKEYS_CHECKS, "seconds": dt,
                     "fermat_mismatch": mismatch, **t})


def cmd_fermat(keys_path, out_path, per_k=5):
    entries = load_keys(keys_path)
    by_k = {}
    for meta, n in entries:
        if meta["group"] == "close" and meta["i"] < per_k:
            by_k.setdefault(meta["k"], []).append((meta, n))
    levels = []
    print(f"{'k':>4} {'rounds (5 keys)':>34} {'predicted':>12} {'median time':>12}")
    for k in sorted(by_k):
        runs = 3 if k >= 526 else 10
        ks = []
        for meta, n in by_k[k]:
            p, q = K.regenerate(meta)
            fermat(n)  # warm-up
            times, rounds = [], None
            for _ in range(runs):
                t0 = time.perf_counter()
                r, fp, fq = fermat(n)
                times.append(time.perf_counter() - t0)
                if fp * fq != n:
                    fail(f"Fermat returned wrong factors for k={k}")
                rounds = r
            ks.append({"i": meta["i"], "rounds": rounds, "predicted": float(fermat_rounds_predicted(p, q)),
                       "gap_log2": log2(q - p), "seconds": summary(times)})
        med = statistics.median(x["seconds"]["median"] for x in ks)
        levels.append({"k": k, "runs_per_key": runs, "keys": ks,
                       "rounds_median": statistics.median(x["rounds"] for x in ks), "seconds_median": med})
        print(f"{k:>4} {str([x['rounds'] for x in ks]):>34} {statistics.median(x['predicted'] for x in ks):>12.1f} {med * 1000:>10.3f}ms")
    # Control: normal keys. Fermat gives up after a million rounds; the estimate says why.
    cap = 1_000_000
    ctrl = []
    for meta, n in entries:
        if meta["group"] == "normal" and meta["i"] < 5:
            p, q = K.regenerate(meta)
            t0 = time.perf_counter()
            r, fp, _ = fermat(n, cap=cap)
            dt = time.perf_counter() - t0
            if fp is not None:
                fail("Fermat factored a normal key")
            ctrl.append({"i": meta["i"], "found": False, "rounds_tried": cap, "seconds": dt,
                         "gap_log2": log2(abs(p - q)), "predicted_log2": float(gmpy2.log2(fermat_rounds_predicted(p, q)))})
    print(f"normal keys (control): not found in {cap:,} rounds; {statistics.median(c['seconds'] for c in ctrl):.2f} s each; "
          f"estimated rounds needed ~2^{min(c['predicted_log2'] for c in ctrl):.0f} or more")
    write(out_path, {"levels": levels, "control": ctrl, "badkeys_round_limit": 100})


def cmd_batch(keys_path, out_path):
    entries = load_keys(keys_path)
    ns = [n for _, n in entries]
    batch_gcd(ns[:50])  # warm-up
    t0 = time.perf_counter()
    gs = batch_gcd(ns)
    dt = time.perf_counter() - t0
    hit = {}
    for (meta, n), g in zip(entries, gs):
        h = hit.setdefault(meta["group"], {"total": 0, "found": 0, "factored": 0})
        h["total"] += 1
        if g != 1:
            h["found"] += 1
            h["factored"] += int(g != n and n % g == 0 and gmpy2.is_prime(g))
    names = {"close": "素数が近い", "shared": "素数を共有", "normal": "正常（対照）"}
    print(f"batch GCD over {len(ns)} keys: {dt:.2f} s")
    for g in ("close", "shared", "normal"):
        h = hit[g]
        print(f"  {names[g]:<10} {h['found']:>4} / {h['total']:<5} 鍵で共有素数を発見（うち分解できた {h['factored']}）")
    if hit["shared"]["found"] != hit["shared"]["total"] or hit["close"]["found"] or hit["normal"]["found"]:
        fail("batch GCD found something other than exactly the shared-prime group")
    # The article: badkeys finds shared primes only if it knows them. Give it the ones we just found.
    badkeys, check = _badkeys()
    import importlib
    sp = importlib.import_module("badkeys.rsakeys.sharedprimes")  # the module, not the function of that name
    before = [check(n) for _, n in entries]
    primes = sorted({int(g) for g in gs if g != 1})
    sp.sharedprimes(ns[0])  # loads the bundled table of known primes into sp._moduli[2048]
    prod = gmpy2.mpz(1)
    for p in primes:
        prod *= p
    sp._moduli[2048] = sp._moduli[2048] * prod
    after = [check(n) for _, n in entries]
    tb, ta = tally(entries, before), tally(entries, after)
    print(f"badkeys with its bundled prime table vs. the table plus the {len(primes)} primes batch GCD found:")
    for g in ("close", "shared", "normal"):
        print(f"  {names[g]:<10} {tb['groups'][g]['detected']:>4} -> {ta['groups'][g]['detected']:>4} / {ta['groups'][g]['total']}   {ta['groups'][g]['by_check']}")
    write(out_path, {"keys": len(ns), "seconds": dt, "found": hit, "primes_found": len(primes),
                     "badkeys_before": tb, "badkeys_with_found_primes": ta})


def cmd_bulk(keys_path, bulk_path, total=10_000):
    entries = json.loads(Path(keys_path).read_text())["keys"]
    t0 = time.perf_counter()
    i = 0
    while len(entries) < total:
        p, q = K.normal_key(i, "bulk")
        entries.append({"meta": {"group": "bulk", "i": i}, "n": format(p * q, "x")})
        i += 1
    random.Random("bulk-shuffle").shuffle(entries)
    Path(bulk_path).write_text(json.dumps({"keys": entries}))
    print(f"{len(entries)} public moduli ({i} new normal keys in {time.perf_counter() - t0:.1f} s), shuffled")


def subset(entries, size):
    """size keys: size // 200 shared-prime pairs (at least one), i.e. about 1% of the keys, plus close/normal/bulk keys; shuffled."""
    shared = {}
    for meta, n in entries:
        if meta["group"] == "shared":
            shared.setdefault(meta["pair"], []).append((meta, n))
    pairs = max(1, size // 200)
    if pairs > len(shared):
        fail(f"not enough shared pairs for {size} keys")
    sub = [e for j in sorted(shared)[:pairs] for e in shared[j]]
    sub += [e for e in entries if e[0]["group"] != "shared"][:size - len(sub)]
    random.Random(f"subset:{size}").shuffle(sub)
    return sub, 2 * pairs


def cmd_scale(bulk_path, out_path):
    entries = load_keys(bulk_path)
    plan = {"batch": [(100, 10), (1000, 10), (10_000, 5)], "pairwise": [(100, 10), (1000, 3), (3000, 1)]}
    rows = []
    batch_gcd([n for _, n in entries[:200]])  # warm-up
    for method, sizes in plan.items():
        fn = batch_gcd if method == "batch" else pairwise_gcd
        for size, runs in sizes:
            sub, expect = subset(entries, size)
            ns = [n for _, n in sub]
            if len(ns) != size or len(set(ns)) != size:
                fail(f"subset of {size} keys has {len(set(ns))} distinct moduli")
            times = []
            for _ in range(runs):
                t0 = time.perf_counter()
                gs = fn(ns)
                times.append(time.perf_counter() - t0)
                found = sum(g != 1 for g in gs)
                if found != expect or any(g != 1 and meta["group"] != "shared" for (meta, _), g in zip(sub, gs)):
                    fail(f"{method} at {size} keys found {found}, expected exactly the {expect} shared-prime keys")
            s = summary(times)
            rows.append({"method": method, "keys": size, "found": found, "expected": expect, "seconds": s,
                         "gcd_pairs": size * (size - 1) // 2 if method == "pairwise" else None})
            print(f"{method:<9} {size:>6} keys: median {s['median']:.3f} s (min {s['min']:.3f}, max {s['max']:.3f}, "
                  f"{runs} runs)  found {found} / expected {expect}")
    write(out_path, {"rows": rows})


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    {"gen": cmd_gen, "sanity": cmd_sanity, "badkeys": cmd_badkeys, "fermat": cmd_fermat, "batch": cmd_batch,
     "bulk": cmd_bulk, "scale": cmd_scale}[cmd](*args)
