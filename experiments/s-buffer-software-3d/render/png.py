"""A minimal PNG writer (standard library only: zlib + struct)."""
import struct
import zlib


def write_png(path, w, h, pixels):
    """pixels: flat list of 0xRRGGBB ints, row by row."""
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for c in pixels[y * w:(y + 1) * w]:
            raw += bytes(((c >> 16) & 255, (c >> 8) & 255, c & 255))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))
