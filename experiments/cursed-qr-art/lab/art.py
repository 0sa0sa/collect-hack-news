"""Ways to put a picture into a version-7 QR code, all with the same payload and picture.

  logo   Before: an ordinary code (mask chosen by segno's penalty rules), picture pasted over
         the data modules inside a centred disk; error correction has to undo every wrong module.
  pad    the "injectNull" idea: the payload ends with a terminator, so every data bit after it
         is ignored by the reader. Those bits are set to the picture (after the mask); the error-
         correction codewords are recomputed, so nothing is "wrong" -- but only pad modules obey.
  qart   Reed-Solomon is linear over GF(2): each EC bit is an XOR of data bits. Solve for the free
         bits so that *any* module (data or EC), centre first, shows the picture. Still zero errors.
  qart+ecK  then overwrite, in each block, the K codewords that disagree most with the picture.
         K up to t = ec/2 should still decode; t+1 must not (control).
"""
from __future__ import annotations

import numpy as np

import qr

CENTER = (qr.SIZE - 1) / 2
RR, CC = np.mgrid[0:qr.SIZE, 0:qr.SIZE]
DIST = np.hypot(RR - CENTER, CC - CENTER)
DATA = np.array([[qr.LAYOUT.region[r, c] == "data" for c in range(qr.SIZE)] for r in range(qr.SIZE)])


def picture() -> np.ndarray:
    """A 45x45 smiley (True = dark): ring, two eyes, a smile. Drawn from circles, no external image."""
    d = DIST
    ring = (d >= 15.5) & (d <= 18.5)
    eyes = (np.hypot(RR - 16, CC - 16.5) <= 2.6) | (np.hypot(RR - 16, CC - 27.5) <= 2.6)
    ang = np.degrees(np.arctan2(RR - CENTER, CC - CENTER))
    mouth = (d >= 7.5) & (d <= 10.0) & (ang >= 25) & (ang <= 155)
    return ring | eyes | mouth


PIC = picture()
PRIORITY = sorted(qr.LAYOUT.order, key=lambda rc: (DIST[rc], rc))  # data modules, centre first


def match(M: np.ndarray) -> float:
    """Share of the 1,568 data modules that show the picture."""
    return float(((M == PIC) & DATA).sum() / DATA.sum())


def clean_radius(M: np.ndarray) -> float:
    """Largest centred disk in which every data module shows the picture (in modules)."""
    bad = DIST[DATA & (M != PIC)]
    return float(bad.min()) if bad.size else float(DIST.max())


# ------------------------------------------------------------- Before: paste a logo
def logo(base: np.ndarray, radius: float) -> np.ndarray:
    M = base.copy()
    sel = DATA & (DIST <= radius)
    M[sel] = PIC[sel]
    return M


RADII = [x / 2 for x in range(0, 66)]  # 0 .. 32.5 modules, past the corners of the data area


# ------------------------------------------------------------- After: free bits
_G: dict[tuple[str, int], np.ndarray] = {}


def gen_bits(ec: str, n: int) -> np.ndarray:
    """(n*8, (n+ecn)*8) 0/1 matrix: codeword bits of the block produced by each single data bit."""
    key = (ec, n)
    if key not in _G:
        ecn = qr.BLOCKS[ec][0]
        G = np.zeros((n * 8, (n + ecn) * 8), dtype=np.uint8)
        for k in range(n * 8):
            data = [0] * n
            data[k >> 3] = 1 << (7 - (k & 7))
            cw = data + qr.rs_ec(data, ecn)
            G[k] = np.unpackbits(np.array(cw, dtype=np.uint8))
        _G[key] = G
    return _G[key]


def build(payload: bytes, ec: str, mask: int, mode: str):
    """mode 'pad' or 'qart'. Returns (matrix, controlled module count, free bit count)."""
    ecn, blocks = qr.BLOCKS[ec]
    data, used = qr.data_codewords(payload, ec)
    # zero every bit after the terminator: those are the free variables
    bits = np.unpackbits(np.array(data, dtype=np.uint8))
    bits[used:] = 0
    data = list(np.packbits(bits))
    starts = np.cumsum([0] + blocks)
    info = qr.module_info(ec, used)
    pos = {rc: i for i, rc in enumerate(qr.LAYOUT.order)}
    MK = qr.MASKS[mask]
    per_block = []
    for b, n in enumerate(blocks):
        bd = [int(x) for x in data[starts[b]:starts[b + 1]]]
        const = np.unpackbits(np.array(bd + qr.rs_ec(bd, ecn), dtype=np.uint8))
        free = [k for k in range(n * 8) if (starts[b] * 8 + k) >= used]
        G = gen_bits(ec, n)[free]  # (len(free), (n+ecn)*8)
        if mode == "pad":  # only a free data bit's own module may be steered (no solving through EC)
            G = G.copy()
            G[:, n * 8:] = 0
        cols = np.packbits(G.T, axis=1, bitorder="little")  # one row per codeword bit, vars as bits
        rows = [int.from_bytes(cols[p].tobytes(), "little") for p in range(cols.shape[0])]
        per_block.append(dict(n=n, const=const, free=free, rows=rows, basis={}, full=len(free)))
    controlled = 0
    for rc in PRIORITY:
        i = pos[rc]
        blk, j, bit, _ = info[i]
        B = per_block[blk]
        if len(B["basis"]) == B["full"]:
            continue
        p = j * 8 + bit
        v = B["rows"][p]
        val = int(PIC[rc]) ^ int(MK[rc]) ^ int(B["const"][p])
        while v:
            h = v.bit_length() - 1
            if h in B["basis"]:
                bv, bval = B["basis"][h]
                v ^= bv
                val ^= bval
            else:
                B["basis"][h] = (v, val)
                controlled += 1
                break
    cws = []
    for b, B in enumerate(per_block):
        x = 0
        for h in sorted(B["basis"]):
            v, val = B["basis"][h]
            rest = v & ~(1 << h)
            if bin(rest & x).count("1") % 2 != val:
                x |= 1 << h
        bd = list(data[starts[b]:starts[b + 1]])
        bb = np.unpackbits(np.array(bd, dtype=np.uint8))
        for idx, k in enumerate(B["free"]):
            bb[k] = (x >> idx) & 1
        cws.append([int(y) for y in np.packbits(bb)])
    ecs = [qr.rs_ec(c, ecn) for c in cws]
    M = qr.place(qr.interleave(cws, ecs), ec, mask)
    return M, controlled, sum(len(B["free"]) for B in per_block)


def spend_ec(M: np.ndarray, ec: str, mask: int, k: int) -> np.ndarray:
    """Overwrite, in each block, the k codewords with the most data modules disagreeing with the picture."""
    ecn, blocks = qr.BLOCKS[ec]
    cmap = qr.codeword_map(ec)
    bad = np.zeros(qr.TOTAL_CODEWORDS, dtype=int)
    mods: list[list[tuple[int, int]]] = [[] for _ in range(qr.TOTAL_CODEWORDS)]
    for i, rc in enumerate(qr.LAYOUT.order):
        mods[i >> 3].append(rc)
        if M[rc] != PIC[rc]:
            bad[i >> 3] += 1
    out = M.copy()
    for b in range(len(blocks)):
        idx = [i for i in range(qr.TOTAL_CODEWORDS) if cmap[i][0] == b]
        # most wrong modules first; ties: closer to the centre first
        idx.sort(key=lambda i: (-bad[i], min(DIST[rc] for rc in mods[i])))
        for i in idx[:k]:
            if bad[i] == 0:
                break
            for rc in mods[i]:
                out[rc] = PIC[rc]
    return out


FACE = DATA & (DIST <= 19)


def match_face(M: np.ndarray) -> float:
    """Share of the data modules inside the smiley's disk (radius 19) that show the picture."""
    return float(((M == PIC) & FACE).sum() / FACE.sum())
