"""Write two identical copies of a fake open-weight model folder.

    python3 mkmodel.py <dest>   ->  <dest>/a/tiny-model and <dest>/b/tiny-model

Contents are pseudo-random bytes from a fixed seed, so every run and both
copies hold the same bytes. Copy b is written in reverse order with different
modification times, which a deterministic packer must ignore.
"""
import os
import random
import sys
from pathlib import Path

MiB = 1 << 20
FILES = [  # (relative path, size in bytes)
    (".gitattributes", 1_519),
    ("config.json", 684),
    ("generation_config.json", 137),
    ("model-00001-of-00002.safetensors", 40 * MiB + 4_321),
    ("model-00002-of-00002.safetensors", 23 * MiB + 77),
    ("tokenizer.json", 2 * MiB + 9_001),
    ("tokenizer/special_tokens_map.json", 412),  # "tokenizer/" vs "tokenizer.json": '.' < '/'
]


def content(path: str, size: int) -> bytes:
    return random.Random(path).randbytes(size)


def write(root: Path, order, mtime: int) -> None:
    for i, (rel, size) in enumerate(order):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content(rel, size))
        os.utime(p, (mtime + i, mtime + i))


def main() -> None:
    dest = Path(sys.argv[1])
    write(dest / "a" / "tiny-model", FILES, 1_700_000_000)
    write(dest / "b" / "tiny-model", list(reversed(FILES)), 1_800_000_000)
    total = sum(s for _, s in FILES)
    print(f"{'bytes':>11}  path")
    for rel, size in FILES:
        print(f"{size:>11,}  {rel}")
    print(f"{total:>11,}  total ({total / MiB:.1f} MiB), copies: a/ and b/ (reverse write order, other mtimes)")


main()
