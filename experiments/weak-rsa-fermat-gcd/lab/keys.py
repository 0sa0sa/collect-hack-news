"""Synthetic 2048-bit RSA keys, generated deterministically from text seeds.

Every key is rebuilt from its own seed string (random.Random(seed) -> 1024-bit
odd number with the top two bits set -> gmpy2.next_prime), so any single key
can be regenerated on its own and nothing secret has to be stored. Only public
moduli are ever written to disk (work/keys.json, inside the sandbox).

Groups:
  close   p random, q = next_prime(p + 2^k): primes too close together
  shared  pairs (p*q1, p*q2) that share the prime p
  normal  p, q independent (the control group)
  bulk    more normal keys, used only to grow the batch-GCD set
"""
import random

import gmpy2

E = 65537
CLOSE_K = [500, 508, 512, 514, 515, 516, 517, 518, 520, 522, 524, 526]  # q - p ~ 2^k
CLOSE_PER_K = 20
SHARED_PAIRS = 50
NORMAL = 1000


def prime(seed: str) -> gmpy2.mpz:
    """A 1024-bit prime p with gcd(e, p-1) = 1, so (n, e) is a valid RSA key."""
    rng = random.Random(seed)
    while True:
        x = gmpy2.mpz(rng.getrandbits(1024)) | (3 << 1022) | 1
        p = gmpy2.next_prime(x)
        if p.bit_length() == 1024 and gmpy2.gcd(E, p - 1) == 1:
            return p


def close_q(p: gmpy2.mpz, k: int) -> gmpy2.mpz:
    q = gmpy2.next_prime(p + (gmpy2.mpz(1) << k))
    while gmpy2.gcd(E, q - 1) != 1:
        q = gmpy2.next_prime(q)
    return q


def close_key(k: int, i: int):
    p = prime(f"close:{k}:{i}")
    return p, close_q(p, k)


def shared_pair(j: int):
    p = prime(f"shared:{j}:p")
    return (p, prime(f"shared:{j}:q1")), (p, prime(f"shared:{j}:q2"))


def normal_key(i: int, group: str = "normal"):
    return prime(f"{group}:{i}:p"), prime(f"{group}:{i}:q")


def main_set():
    """(meta, p, q) for every key of the three groups, in a fixed order."""
    for k in CLOSE_K:
        for i in range(CLOSE_PER_K):
            p, q = close_key(k, i)
            yield {"group": "close", "k": k, "i": i}, p, q
    for j in range(SHARED_PAIRS):
        for m, (p, q) in enumerate(shared_pair(j)):
            yield {"group": "shared", "pair": j, "m": m}, p, q
    for i in range(NORMAL):
        p, q = normal_key(i)
        yield {"group": "normal", "i": i}, p, q


def regenerate(meta: dict):
    """The (p, q) of one key from its metadata, for checks that need ground truth."""
    g = meta["group"]
    if g == "close":
        return close_key(meta["k"], meta["i"])
    if g == "shared":
        return shared_pair(meta["pair"])[meta["m"]]
    return normal_key(meta["i"], g)
