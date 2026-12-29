"""A small QR Model 2 encoder (byte mode, version 7 only) that exposes what ordinary
libraries hide: which module belongs to which region, codeword, block and bit.

Coordinates are (row, col) = (y, x); True = dark. Checked bit for bit against segno
(`bench.py sanity`) for all 4 error-correction levels x 8 masks.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

VERSION = 7
SIZE = 17 + 4 * VERSION  # 45
ALIGN = [6, 22, 38]
# (ec codewords per block, [data codewords of each block]) for version 7, ISO/IEC 18004 table 9.
BLOCKS = {
    "L": (20, [78, 78]),
    "M": (18, [31, 31, 31, 31]),
    "Q": (18, [14, 14, 15, 15, 15, 15]),
    "H": (26, [13, 13, 13, 13, 14]),
}
EC_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}
TOTAL_CODEWORDS = 196

# ---------------------------------------------------------------- GF(256), Reed-Solomon
EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def gmul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def rs_generator(n: int) -> list[int]:
    g = [1]
    for i in range(n):
        g = [a ^ gmul(b, EXP[i]) for a, b in zip(g + [0], [0] + g)]
    return g  # highest degree first, g[0] == 1


def rs_ec(data: list[int], n: int) -> list[int]:
    g = rs_generator(n)
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j in range(1, n + 1):
                rem[i + j] ^= gmul(g[j], c)
    return rem[len(data):]


def rs_syndromes(cw: list[int], n: int) -> list[int]:
    out = []
    for i in range(n):
        s = 0
        for c in cw:
            s = gmul(s, EXP[i]) ^ c
        out.append(s)
    return out


# ---------------------------------------------------------------- layout
REGIONS = ["finder", "separator", "timing", "alignment", "format-a", "format-b", "dark",
           "version-a", "version-b", "data"]


def bch(value: int, poly: int, deg: int) -> int:
    v = value << deg
    while v.bit_length() > deg:
        v ^= poly << (v.bit_length() - poly.bit_length())
    return (value << deg) | v


def format_bits(ec: str, mask: int) -> int:
    return bch((EC_BITS[ec] << 3) | mask, 0x537, 10) ^ 0x5412


def version_bits() -> int:
    return bch(VERSION, 0x1F25, 12)


def mask_fn(m: int, r: int, c: int) -> bool:
    return [
        (r + c) % 2 == 0,
        r % 2 == 0,
        c % 3 == 0,
        (r + c) % 3 == 0,
        (r // 2 + c // 3) % 2 == 0,
        (r * c) % 2 + (r * c) % 3 == 0,
        ((r * c) % 2 + (r * c) % 3) % 2 == 0,
        ((r + c) % 2 + (r * c) % 3) % 2 == 0,
    ][m]


@dataclass
class Layout:
    """Fixed function patterns of version 7 and the zigzag order of the 1,568 data modules."""
    region: np.ndarray = field(default_factory=lambda: np.full((SIZE, SIZE), "", dtype=object))
    func: np.ndarray = field(default_factory=lambda: np.zeros((SIZE, SIZE), dtype=bool))  # value of function modules
    order: list[tuple[int, int]] = field(default_factory=list)  # data module i holds interleaved bit i

    def __post_init__(self):
        R, F = self.region, self.func

        def put(r, c, v, name):
            R[r, c] = name
            F[r, c] = v

        for r0, c0 in [(0, 0), (0, SIZE - 7), (SIZE - 7, 0)]:
            for dr in range(-1, 8):
                for dc in range(-1, 8):
                    r, c = r0 + dr, c0 + dc
                    if 0 <= r < SIZE and 0 <= c < SIZE:
                        if 0 <= dr <= 6 and 0 <= dc <= 6:
                            ring = max(abs(dr - 3), abs(dc - 3))
                            put(r, c, ring != 2 and ring != 4, "finder")
                        else:
                            put(r, c, False, "separator")
        for i in range(8, SIZE - 8):
            put(6, i, i % 2 == 0, "timing")
            put(i, 6, i % 2 == 0, "timing")
        for ar in ALIGN:
            for ac in ALIGN:
                if R[ar, ac] in ("finder", "separator"):
                    continue
                for dr in range(-2, 3):
                    for dc in range(-2, 3):
                        put(ar + dr, ac + dc, max(abs(dr), abs(dc)) != 1, "alignment")
        # format info: copy A around the top-left finder, copy B split top-right / bottom-left
        for i in range(15):
            self._fmt_a(i)
            self._fmt_b(i)
        put(SIZE - 8, 8, True, "dark")
        for i in range(18):
            a, b = SIZE - 11 + i % 3, i // 3
            R[a, b] = "version-b"  # bottom-left 3x6 block (rows SIZE-11..SIZE-9)
            R[b, a] = "version-a"  # top-right 6x3 block
        # zigzag over everything that is not a function module
        right = SIZE - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(SIZE):
                for j in range(2):
                    c = right - j
                    upward = ((right + 1) & 2) == 0
                    r = SIZE - 1 - vert if upward else vert
                    if R[r, c] == "":
                        R[r, c] = "data"
                        self.order.append((r, c))
            right -= 2
        assert len(self.order) == TOTAL_CODEWORDS * 8, len(self.order)

    # format-info positions, bit i (0 = least significant), as in ISO/IEC 18004 figure 25
    @staticmethod
    def fmt_a_pos(i):
        if i < 6:
            return (i, 8)
        if i == 6:
            return (7, 8)
        if i == 7:
            return (8, 8)
        if i == 8:
            return (8, 7)
        return (8, 14 - i)

    @staticmethod
    def fmt_b_pos(i):
        if i < 8:
            return (8, SIZE - 1 - i)
        return (SIZE - 15 + i, 8)

    def _fmt_a(self, i):
        r, c = self.fmt_a_pos(i)
        self.region[r, c] = "format-a"

    def _fmt_b(self, i):
        r, c = self.fmt_b_pos(i)
        self.region[r, c] = "format-b"

    def function_matrix(self, ec: str, mask: int) -> np.ndarray:
        M = self.func.copy()
        f = format_bits(ec, mask)
        for i in range(15):
            b = bool((f >> i) & 1)
            M[self.fmt_a_pos(i)] = b
            M[self.fmt_b_pos(i)] = b
        v = version_bits()
        for i in range(18):
            b = bool((v >> i) & 1)
            a, bb = SIZE - 11 + i % 3, i // 3
            M[a, bb] = b
            M[bb, a] = b
        return M


LAYOUT = Layout()
MASKS = [np.array([[mask_fn(m, r, c) for c in range(SIZE)] for r in range(SIZE)]) for m in range(8)]


# ---------------------------------------------------------------- codewords
def data_codewords(payload: bytes, ec: str, segno_quirk: bool = False) -> tuple[list[int], int]:
    """Byte-mode segment + terminator + 0xEC/0x11 padding. Returns (codewords, bits used up to and
    including the terminator) -- every bit after that is ignored by a decoder that honours the terminator.
    segno_quirk: segno 1.6.6 adds 8 zero bits when the stream already ends on a byte boundary
    (`8 - (length % 8)`); only used to compare with segno bit for bit."""
    ecn, blocks = BLOCKS[ec]
    cap = sum(blocks) * 8
    bits = [0, 1, 0, 0] + [int(b) for b in f"{len(payload):08b}"]
    for byte in payload:
        bits += [int(b) for b in f"{byte:08b}"]
    term = min(4, cap - len(bits))
    if term < 0:
        raise ValueError("payload too long")
    bits += [0] * term
    used = len(bits)
    bits += [0] * (-len(bits) % 8)
    if segno_quirk and used % 8 == 0:
        bits += [0] * 8
    out = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    while len(out) < sum(blocks):
        out.append(pad[(len(out) - len(bits) // 8) % 2])
    return out, used


def split_blocks(data: list[int], ec: str) -> list[list[int]]:
    _, blocks = BLOCKS[ec]
    out, i = [], 0
    for n in blocks:
        out.append(data[i:i + n])
        i += n
    return out


def interleave(blocks: list[list[int]], ecs: list[list[int]]) -> list[int]:
    out = []
    for i in range(max(map(len, blocks))):
        out += [b[i] for b in blocks if i < len(b)]
    for i in range(len(ecs[0])):
        out += [e[i] for e in ecs]
    return out


def codeword_map(ec: str) -> list[tuple[int, int]]:
    """Interleaved codeword index -> (block, index inside the block's data+ec codeword)."""
    ecn, blocks = BLOCKS[ec]
    out = []
    for i in range(max(blocks)):
        out += [(b, i) for b, n in enumerate(blocks) if i < n]
    for i in range(ecn):
        out += [(b, blocks[b] + i) for b in range(len(blocks))]
    return out


def place(codewords: list[int], ec: str, mask: int) -> np.ndarray:
    M = LAYOUT.function_matrix(ec, mask)
    for i, (r, c) in enumerate(LAYOUT.order):
        bit = (codewords[i >> 3] >> (7 - (i & 7))) & 1
        M[r, c] = bool(bit) ^ MASKS[mask][r, c]
    return M


def encode(payload: bytes, ec: str, mask: int, segno_quirk: bool = False) -> np.ndarray:
    data, _ = data_codewords(payload, ec, segno_quirk)
    blocks = split_blocks(data, ec)
    ecs = [rs_ec(b, BLOCKS[ec][0]) for b in blocks]
    return place(interleave(blocks, ecs), ec, mask)


def read_codewords(M: np.ndarray, ec: str, mask: int) -> list[int]:
    out = [0] * TOTAL_CODEWORDS
    for i, (r, c) in enumerate(LAYOUT.order):
        if bool(M[r, c]) ^ MASKS[mask][r, c]:
            out[i >> 3] |= 1 << (7 - (i & 7))
    return out


def block_errors(M: np.ndarray, ref: np.ndarray, ec: str, mask: int) -> list[int]:
    """Codeword errors per RS block between a picture M and the clean code ref."""
    a, b = read_codewords(M, ec, mask), read_codewords(ref, ec, mask)
    cmap = codeword_map(ec)
    errs = [0] * len(BLOCKS[ec][1])
    for i in range(TOTAL_CODEWORDS):
        if a[i] != b[i]:
            errs[cmap[i][0]] += 1
    return errs


def module_info(ec: str, used_bits: int):
    """Per data module (zigzag order): (block, index in block, bit 0..7 msb-first, kind)
    kind: 'payload' (mode/count/bytes/terminator), 'pad' (after the terminator), 'ec'."""
    ecn, blocks = BLOCKS[ec]
    cmap = codeword_map(ec)
    # data-stream bit position of each block's data codeword j
    starts = np.cumsum([0] + blocks)
    out = []
    for i in range(TOTAL_CODEWORDS * 8):
        blk, j = cmap[i >> 3]
        bit = i & 7
        if j < blocks[blk]:
            stream_bit = (starts[blk] + j) * 8 + bit
            kind = "payload" if stream_bit < used_bits else "pad"
        else:
            kind = "ec"
        out.append((blk, j, bit, kind))
    return out


def render(M: np.ndarray, px: int = 5, quiet: int = 4) -> np.ndarray:
    """Grayscale uint8 image: dark modules 0, light 255, with a light quiet zone."""
    n = M.shape[0] + 2 * quiet
    img = np.full((n, n), 255, dtype=np.uint8)
    img[quiet:quiet + M.shape[0], quiet:quiet + M.shape[1]] = np.where(M, 0, 255)
    return np.kron(img, np.ones((px, px), dtype=np.uint8))
