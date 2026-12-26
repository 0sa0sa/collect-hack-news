"""Reference side of the experiment, written without looking at vibe-supplicant's code paths:
Python's hashlib/hmac (OpenSSL underneath), the openssl CLI for AES-CMAC and AES Key Wrap,
and plain integer arithmetic for P-256 (SAE). Nothing here imports the supplicant.

    python3 ref.py selfcheck vectors.json            # the reference must pass every published vector
    python3 ref.py gen vectors.json cases.json SEED  # random inputs + expected outputs for the Go side
    python3 ref.py pmktime N out.json                # PBKDF2 (OpenSSL) timing, N runs after a warm-up
"""
import hashlib
import hmac
import json
import os
import random
import string
import subprocess
import sys
import tempfile
import time

# ---------- WPA2: PMK, PRF, KDF, PTK (IEEE 802.11-2020 J.4.1, 12.7.1.2, 12.7.1.6.2, 12.7.1.3)


def pmk(passphrase: bytes, ssid: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha1", passphrase, ssid, 4096, 32)


def prf(key: bytes, label: bytes, data: bytes, n: int) -> bytes:
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(key, label + b"\x00" + data + bytes([i]), hashlib.sha1).digest()
        i += 1
    return out[:n]


def kdf_sha256(key: bytes, label: bytes, data: bytes, n: int) -> bytes:
    out, i = b"", 1
    while len(out) < n:
        out += hmac.new(key, i.to_bytes(2, "little") + label + data + (8 * n).to_bytes(2, "little"), hashlib.sha256).digest()
        i += 1
    return out[:n]


def ptk(kdf, pmk_: bytes, aa: bytes, spa: bytes, anonce: bytes, snonce: bytes, tk_len: int) -> bytes:
    data = min(aa, spa) + max(aa, spa) + min(anonce, snonce) + max(anonce, snonce)
    return kdf(pmk_, b"Pairwise key expansion", data, 16 + 16 + tk_len)

# ---------- AES-CMAC (RFC 4493) and AES Key Wrap (RFC 3394) through the openssl CLI


def _openssl(args: list[str], data: bytes, tail: tuple[str, ...] = ()) -> tuple[int, bytes]:
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "in"), os.path.join(d, "out")
        open(src, "wb").write(data)
        r = subprocess.run(["openssl", *args, "-in", src, "-out", dst, *tail], capture_output=True)
        return r.returncode, (open(dst, "rb").read() if os.path.exists(dst) else b"")


def cmac(key: bytes, msg: bytes) -> bytes:
    code, out = _openssl(["mac", "-cipher", f"AES-{8 * len(key)}-CBC", "-macopt", f"hexkey:{key.hex()}", "-binary"], msg, ("CMAC",))
    assert code == 0 and len(out) == 16, (code, out)
    return out


def wrap(kek: bytes, data: bytes) -> bytes:
    code, out = _openssl(["enc", f"-id-aes{8 * len(kek)}-wrap", "-K", kek.hex(), "-iv", "A6A6A6A6A6A6A6A6"], data)
    assert code == 0 and len(out) == len(data) + 8, (code, out)
    return out


def unwrap(kek: bytes, data: bytes) -> bytes | None:
    code, out = _openssl(["enc", "-d", f"-id-aes{8 * len(kek)}-wrap", "-K", kek.hex(), "-iv", "A6A6A6A6A6A6A6A6"], data)
    return out if code == 0 and len(out) == len(data) - 8 else None

# ---------- SAE on P-256 with Python integers (IEEE 802.11-2020 12.4; RFC 9380 6.6.2)


P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
Q = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
A = P - 3
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
Z = P - 10
INF = None


def b32(n: int) -> bytes:
    return n.to_bytes(32, "big")


def is_qr(v: int) -> bool:
    return v % P == 0 or pow(v, (P - 1) // 2, P) == 1


def sqrt(v: int) -> int:  # p = 3 mod 4
    r = pow(v, (P + 1) // 4, P)
    assert r * r % P == v % P
    return r


def y2(x: int) -> int:
    return (x * x * x + A * x + B) % P


def add(p1, p2):
    if p1 is INF:
        return p2
    if p2 is INF:
        return p1
    (x1, y1), (x2, y2_) = p1, p2
    if x1 == x2 and (y1 + y2_) % P == 0:
        return INF
    if p1 == p2:
        lam = (3 * x1 * x1 + A) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2_ - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return (x3, (lam * (x1 - x3) - y1) % P)


def mul(k: int, pt):
    r = INF
    for bit in bin(k % Q)[2:]:
        r = add(r, r)
        if bit == "1":
            r = add(r, pt)
    return r


def neg(pt):
    return (pt[0], (-pt[1]) % P)


def with_parity(x: int, odd: int):
    y = sqrt(y2(x))
    return (x, y if y & 1 == odd else P - y)


def h(salt: bytes, *ikm: bytes) -> bytes:
    return hmac.new(salt, b"".join(ikm), hashlib.sha256).digest()


def max_min(a: bytes, b: bytes) -> bytes:
    return max(a, b) + min(a, b)


def hunt_and_peck(password: bytes, a: bytes, b: bytes, k: int = 40):
    """Returns PWE and the counter of the first hit."""
    found = None
    for counter in range(1, k + 1):
        seed = h(max_min(a, b), password, bytes([counter]))
        value = kdf_sha256(seed, b"SAE Hunting and Pecking", b32(P), 32)
        x = int.from_bytes(value, "big")
        if found is None and x < P and is_qr(y2(x)):
            found = (x, seed[-1] & 1, counter)
    assert found, "no hit in 40 counters"
    x, odd, first = found
    return with_parity(x, odd), first


def hkdf_expand(prk: bytes, info: bytes, n: int) -> bytes:
    out, t, i = b"", b"", 1
    while len(out) < n:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        out += t
        i += 1
    return out[:n]


def sswu(u: int):
    zu2 = Z * u * u % P
    m = (zu2 * zu2 + zu2) % P
    if m == 0:
        x1 = B * pow(Z * A, -1, P) % P
    else:
        x1 = (-B) * pow(A, -1, P) * (1 + pow(m, -1, P)) % P
    x2 = zu2 * x1 % P
    x = x1 if is_qr(y2(x1)) else x2
    return with_parity(x, u & 1)


def password_point(ssid: bytes, password: bytes, identifier: bytes = b""):
    seed = h(ssid, password, identifier)
    pt = INF
    for info in (b"SAE Hash to Element u1 P1", b"SAE Hash to Element u2 P2"):
        u = int.from_bytes(hkdf_expand(seed, info, 48), "big") % P
        pt = add(pt, sswu(u))
    return pt


def pwe_from_pt(pt, a: bytes, b: bytes):
    val = int.from_bytes(h(bytes(32), max_min(a, b)), "big")
    return mul(val % (Q - 1) + 1, pt)


def enc(pt) -> bytes:
    return b32(pt[0]) + b32(pt[1])


def sae_side(pwe, private: int, mask: int, peer_scalar: int, peer_element):
    scalar = (private + mask) % Q
    element = neg(mul(mask, pwe))
    k = mul(private, add(mul(peer_scalar, pwe), peer_element))
    keyseed = h(bytes(32), b32(k[0]))
    context = b32((scalar + peer_scalar) % Q)
    keys = kdf_sha256(keyseed, b"SAE KCK and PMK", context, 64)
    kck = keys[:32]
    return {"commit": (b32(scalar) + enc(element)).hex(), "kck": kck.hex(), "pmk": keys[32:].hex(),
            "pmkid": context[:16].hex(), "scalar": scalar, "element": element}


def sae_exchange(pwe, ra: int, ma: int, rb: int, mb: int) -> dict:
    sa, sb = (ra + ma) % Q, (rb + mb) % Q
    ea, eb = neg(mul(ma, pwe)), neg(mul(mb, pwe))
    a = sae_side(pwe, ra, ma, sb, eb)
    b = sae_side(pwe, rb, mb, sa, ea)
    assert a["pmk"] == b["pmk"], "reference: the two sides disagree"
    ca = bytes.fromhex(a["commit"]) ; cb = bytes.fromhex(b["commit"])
    a["confirm"] = hmac.new(bytes.fromhex(a["kck"]), (1).to_bytes(2, "little") + ca + cb, hashlib.sha256).hexdigest()
    b["confirm"] = hmac.new(bytes.fromhex(b["kck"]), (1).to_bytes(2, "little") + cb + ca, hashlib.sha256).hexdigest()
    for s in (a, b):
        del s["scalar"], s["element"]
    return {"side_a": a, "side_b": b}

# ---------- published vectors


def check_vector(v: dict) -> bool:
    x = lambda k: bytes.fromhex(v[k])  # noqa: E731
    kind = v["kind"]
    if kind == "pmk":
        return pmk(x("passphrase"), x("ssid"))[: len(x("want"))] == x("want")
    if kind == "prf":
        return prf(x("key"), x("label"), x("data"), v["n"]) == x("want")
    if kind == "cmac":
        return cmac(x("key"), x("msg")) == x("want")
    if kind == "unwrap":
        return unwrap(x("kek"), x("wrapped")) == x("want") and wrap(x("kek"), x("want")) == x("wrapped")
    raise ValueError(kind)


def selfcheck(path: str) -> int:
    vs = json.load(open(path))["vectors"]
    ok = 0
    for v in vs:
        good = check_vector(v)
        ok += good
        print(f"{'PASS' if good else 'FAIL'}  {v['kind']:6}  {v['source']}")
    print(f"reference (Python hashlib + OpenSSL {subprocess.run(['openssl', 'version'], capture_output=True, text=True).stdout.split()[1]}): {ok}/{len(vs)} published vectors")
    if ok != len(vs) or len(vs) < 15:
        print("SANITY FAILED: the reference does not reproduce the transcribed vectors", file=sys.stderr)
        return 1
    return 0

# ---------- random cases


def gen(vectors_path: str, out_path: str, seed: int) -> int:
    rnd = random.Random(seed)
    rb = lambda n: bytes(rnd.getrandbits(8) for _ in range(n))  # noqa: E731
    mac = lambda: rb(6)  # noqa: E731
    printable = string.ascii_letters + string.digits + string.punctuation + " "
    cases: dict[str, list] = {k: [] for k in ("pmk", "prf", "kdf", "ptk", "cmac", "unwrap", "sae_hnp", "sae_h2e")}
    for _ in range(200):
        pw = "".join(rnd.choice(printable) for _ in range(rnd.randint(8, 63))).encode()
        ssid = rb(rnd.randint(1, 32))
        cases["pmk"].append({"passphrase": pw.hex(), "ssid": ssid.hex(), "want": pmk(pw, ssid).hex()})
    for kind, fn, sizes in (("prf", prf, (16, 32, 48, 64, 80)), ("kdf", kdf_sha256, (16, 32, 48, 64, 80, 96))):
        for _ in range(500):
            key, label, data, n = rb(rnd.randint(16, 64)), "".join(rnd.choice(string.ascii_letters + " ") for _ in range(rnd.randint(1, 30))).encode(), rb(rnd.randint(0, 100)), rnd.choice(sizes)
            cases[kind].append({"key": key.hex(), "label": label.hex(), "data": data.hex(), "n": n, "want": fn(key, label, data, n).hex()})
    for _ in range(500):
        akm = rnd.choice(["PSK", "SAE"])
        p, aa, spa, an, sn, tk = rb(32), mac(), mac(), rb(32), rb(32), rnd.choice((16, 32))
        want = ptk(prf if akm == "PSK" else kdf_sha256, p, aa, spa, an, sn, tk)
        cases["ptk"].append({"akm": akm, "pmk": p.hex(), "aa": aa.hex(), "spa": spa.hex(), "anonce": an.hex(),
                             "snonce": sn.hex(), "tk_len": tk, "want": want.hex()})
    for _ in range(200):
        key, msg = rb(16), rb(rnd.randint(0, 100))
        cases["cmac"].append({"key": key.hex(), "msg": msg.hex(), "want": cmac(key, msg).hex()})
    for _ in range(200):
        kek, data = rb(rnd.choice((16, 32))), rb(8 * rnd.randint(2, 6))
        w = wrap(kek, data)
        bad = bytearray(w)
        bit = rnd.randrange(8 * len(bad))
        bad[bit // 8] ^= 1 << (bit % 8)
        assert unwrap(kek, bytes(bad)) is None, "reference accepted a tampered wrap"
        cases["unwrap"].append({"kek": kek.hex(), "wrapped": w.hex(), "want": data.hex(), "tampered": bytes(bad).hex()})
    for _ in range(100):
        pw, a, b = "".join(rnd.choice(printable) for _ in range(rnd.randint(1, 63))).encode(), mac(), mac()
        pwe, first = hunt_and_peck(pw, a, b)
        r = [rnd.randrange(2, Q) for _ in range(4)]
        cases["sae_hnp"].append({"password": pw.hex(), "a": a.hex(), "b": b.hex(), "pwe": enc(pwe).hex(), "first": first,
                                 "rand_a": b32(r[0]).hex(), "mask_a": b32(r[1]).hex(), "rand_b": b32(r[2]).hex(), "mask_b": b32(r[3]).hex(),
                                 **sae_exchange(pwe, *r)})
    for _ in range(100):
        ssid, pw, ident = rb(rnd.randint(1, 32)), "".join(rnd.choice(printable) for _ in range(rnd.randint(1, 63))).encode(), b""
        if rnd.random() < 0.3:
            ident = "".join(rnd.choice(string.ascii_lowercase) for _ in range(rnd.randint(1, 16))).encode()
        a, b = mac(), mac()
        pt = password_point(ssid, pw, ident)
        cases["sae_h2e"].append({"ssid": ssid.hex(), "password": pw.hex(), "identifier": ident.hex(), "a": a.hex(), "b": b.hex(),
                                 "pt": enc(pt).hex(), "pwe": enc(pwe_from_pt(pt, a, b)).hex()})
    # Passwords whose first hit is at counter 1 and at a late counter, for the timing check.
    timing = {"early": [], "late": []}
    while len(timing["early"]) < 30 or len(timing["late"]) < 30:
        pw, a, b = rb(12).hex().encode(), mac(), mac()
        _, first = hunt_and_peck(pw, a, b)
        group = "early" if first == 1 else "late" if first >= 4 else None
        if group and len(timing[group]) < 30:
            timing[group].append({"password": pw.hex(), "a": a.hex(), "b": b.hex(), "first": first})
    vectors = json.load(open(vectors_path))["vectors"]
    json.dump({"seed": seed, "vectors": vectors, "cases": cases, "timing": timing}, open(out_path, "w"))
    total = sum(len(v) for v in cases.values())
    print(" ".join(f"{k}={len(v)}" for k, v in cases.items()))
    print(f"timing passwords: early(first hit at counter 1)={len(timing['early'])} late(counter>=4)={len(timing['late'])}")
    print(f"wrote {out_path}: {len(vectors)} published vectors + {total} random cases")
    return 0


def pmktime(n: int, out_path: str) -> int:
    pw, ssid = b"ThisIsAPassword", b"ThisIsASSID"
    pmk(pw, ssid)  # warm-up
    ms = []
    for _ in range(n):
        t = time.perf_counter_ns()
        pmk(pw, ssid)
        ms.append((time.perf_counter_ns() - t) / 1e6)
    s = sorted(ms)
    med = (s[n // 2] + s[(n - 1) // 2]) / 2
    json.dump({"impl": "openssl-pbkdf2", "runs_ms": ms, "median_ms": med, "min_ms": s[0], "max_ms": s[-1]}, open(out_path, "w"))
    print(f"OpenSSL PBKDF2 (hashlib) PMK: median {med:.3f} ms  min {s[0]:.3f}  max {s[-1]:.3f}  (n={n})")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "selfcheck":
        sys.exit(selfcheck(sys.argv[2]))
    if cmd == "gen":
        sys.exit(gen(sys.argv[2], sys.argv[3], int(sys.argv[4])))
    if cmd == "pmktime":
        sys.exit(pmktime(int(sys.argv[2]), sys.argv[3]))
    sys.exit(f"unknown command {cmd}")
