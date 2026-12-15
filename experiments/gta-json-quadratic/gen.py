"""Write a synthetic shop catalog shaped like the one in the article:
one JSON object, an "items" array of N entries, ~10 MB at N = 63,000.

    python3 gen.py <N> <out.json>

Deterministic (fixed seed). Every key is unique, like in the article, so a
duplicate check never finds anything and only costs time.
"""
import json
import random
import sys

CATS = ["CATEGORY_WEAPON_MOD", "CATEGORY_CLOTHES", "CATEGORY_VEHICLE_MOD", "CATEGORY_TATTOO",
        "CATEGORY_PROPERTY", "CATEGORY_HAIR", "CATEGORY_MASK", "CATEGORY_INVENTORY"]
STORAGE = ["BITFIELD", "INT", "PACKED", "BOOL"]


def item(i: int, rng: random.Random) -> dict:
    cat = rng.choice(CATS)
    return {
        "key": f"{cat[9:13]}_{rng.choice('ABCDEFGH')}{rng.randrange(100):02d}_t{rng.randrange(9)}_v{i:05d}_n{rng.randrange(9)}",
        "price": rng.randrange(0, 2_500_000, 50),
        "statName": f"CHAR_KIT_FM_PURCHASE{rng.randrange(1, 60)}",
        "storageType": rng.choice(STORAGE),
        "bitShift": rng.randrange(64),
        "bitSize": rng.choice([1, 1, 1, 2, 4, 8]),
        "category": [cat] + ([rng.choice(CATS)] if rng.random() < 0.3 else []),
    }


def joaat(s: str) -> int:
    """Jenkins one-at-a-time, as in catalog.c."""
    h = 0
    for b in s.encode():
        h = (h + b) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def main() -> None:
    n, out = int(sys.argv[1]), sys.argv[2]
    rng = random.Random(20210228)
    items, hashes = [], set()
    while len(items) < n:  # redraw on a 32-bit hash collision, so no item is a duplicate
        it = item(len(items), rng)
        if joaat(it["key"]) not in hashes:
            hashes.add(joaat(it["key"]))
            items.append(it)
    doc = {"version": 1, "items": items}
    text = json.dumps(doc, separators=(",", ":"))
    with open(out, "w") as f:
        f.write(text)
    print(f"{out}: {n} items, {len(text):,} bytes ({len(text) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
