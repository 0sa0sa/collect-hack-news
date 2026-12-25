"""Machine-code size of the four kernel copies in opt/target/release/optdemo.

    python3 optsize.py <optdemo binary> <timing json from optdemo> <out.json>

Reads each k_* symbol's size with `nm -S`, disassembles it with objdump, counts
instructions and calls (`bl`), and notes copies that share one address (the linker or LLVM
merged identical functions). Adds the timings from optdemo and writes one JSON.
Fails loudly if a symbol is missing or the timing file has the wrong shape.
"""
import json
import re
import subprocess
import sys

NAMES = ("default", "speed", "size", "none")


def main() -> None:
    exe, timing_path, out = sys.argv[1:4]
    timing = json.load(open(timing_path))
    if [r["fn"] for r in timing["rows"]] != list(NAMES) or timing["elements"] != 1 << 20:
        print("SANITY CHECK FAILED: unexpected timing file", flush=True)
        sys.exit(1)
    syms = {}
    for line in subprocess.run(["nm", "-S", exe], capture_output=True, text=True).stdout.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[3].startswith("k_"):
            syms[parts[3][2:]] = (int(parts[0], 16), int(parts[1], 16))
    if set(syms) != set(NAMES):
        print(f"SANITY CHECK FAILED: symbols {sorted(syms)}", flush=True)
        sys.exit(1)
    rows = []
    for name, t in zip(NAMES, timing["rows"]):
        addr, size = syms[name]
        dis = subprocess.run(["objdump", "-d", "--no-show-raw-insn", f"--start-address={addr}",
                              f"--stop-address={addr + size}", exe], capture_output=True, text=True).stdout
        insns = re.findall(r"^\s+[0-9a-f]+:\s+(\S+)", dis, re.M)
        shared = sorted(n for n, (a, _) in syms.items() if a == addr and n != name)
        rows.append({"fn": name, "bytes": size, "instructions": len(insns),
                     "calls": sum(1 for i in insns if i == "bl"),
                     "vector_insns": len(re.findall(r"\bv\d+\.\d+[bhsd]\b", dis)) > 0,
                     "same_address_as": shared, "us": t["us"], "runs": t["runs"]})
        print(f"{name:>8}: {size:4d} B, {len(insns):3d} instructions, {rows[-1]['calls']} calls"
              f"{', NEON' if rows[-1]['vector_insns'] else ''}"
              f"{', same code as ' + '/'.join(shared) if shared else ''}; "
              f"{t['us']['median']:.1f} us per call (median of {t['runs']})")
    json.dump({"answer": timing["answer"], "elements": timing["elements"], "rows": rows},
              open(out, "w"), indent=1)


if __name__ == "__main__":
    main()
