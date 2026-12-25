"""Fail loudly on a wrong workload or a wrong result.

    python3 sanity.py ROM RESULT.json [OTHER.json]

Checks: the ROM is the pinned build of the suite (sha256); the run went
through all 13 runnable suites in menu order with no timeout; each count is
sane. With OTHER.json, both runs must agree suite by suite (mgba-headless +
Lua against the C driver on the same mGBA build).
"""
import hashlib
import json
import sys

ROM_SHA256 = "1f17966c2d35538a5b813bdd050bf7ccdb713c8fbfc542c56135cd1c517f4bf8"  # suite e694203, devkitARM 20260610
SUITES = ["Memory tests", "I/O read tests", "Timing tests", "Timer count-up tests", "Timer IRQ tests",
          "Shifter tests", "Carry tests", "Multiply long tests", "BIOS math tests", "DMA tests",
          "SIO register R/W tests", "SIO timing tests", "Misc. edge case tests"]


def fail(msg):
    print("SANITY FAIL:", msg)
    sys.exit(1)


rom, path = sys.argv[1], sys.argv[2]
got = hashlib.sha256(open(rom, "rb").read()).hexdigest()
if got != ROM_SHA256:
    fail(f"ROM sha256 {got} is not the pinned suite build {ROM_SHA256}")
d = json.load(open(path))
names = [s["name"] for s in d["suites"]]
if names != SUITES:
    fail(f"suites ran {names}, expected {SUITES}")
if d.get("timeouts", 0):
    fail("a suite timed out")
for s in d["suites"]:
    if not (0 <= s["passes"] <= s["total"] and s["total"] > 0):
        fail(f"bad counts {s}")
if not (6900 <= d["total"] <= 7100):
    fail(f"total {d['total']} tests is outside the expected 6900-7100")
if sum(s["passes"] for s in d["suites"]) != d["passes"]:
    fail("passes do not add up")
print(f"ROM sha256 ok, 13/13 suites in order, {d['passes']}/{d['total']} passed ({d['tool']})")
if len(sys.argv) > 3:
    o = json.load(open(sys.argv[3]))
    a = [(s["name"], s["passes"], s["total"]) for s in d["suites"]]
    b = [(s["name"], s["passes"], s["total"]) for s in o["suites"]]
    if a != b:
        fail(f"{d['tool']} and {o['tool']} disagree: {[(x, y) for x, y in zip(a, b) if x != y]}")
    print(f"agrees suite by suite with {o['tool']}")
print("SANITY-OK")
