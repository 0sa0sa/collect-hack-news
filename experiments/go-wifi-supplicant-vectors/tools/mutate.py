"""Negative control: flip one bit of one expected value per category. The Go harness
must then report exactly these mismatches (and fail)."""
import json
import sys

d = json.load(open(sys.argv[1]))


def flip(h: str) -> str:
    b = bytearray.fromhex(h)
    b[0] ^= 1
    return b.hex()


d["vectors"][0]["want"] = flip(d["vectors"][0]["want"])
for k in ("pmk", "prf", "kdf", "ptk", "cmac", "unwrap"):
    d["cases"][k][0]["want"] = flip(d["cases"][k][0]["want"])
d["cases"]["sae_hnp"][0]["side_a"]["pmk"] = flip(d["cases"]["sae_hnp"][0]["side_a"]["pmk"])
d["cases"]["sae_h2e"][0]["pt"] = flip(d["cases"]["sae_h2e"][0]["pt"])
json.dump(d, open(sys.argv[2], "w"))
print("flipped one bit in 9 expected values: published[0], pmk, prf, kdf, ptk, cmac, unwrap, sae pmk, sae pt")
