"""Print the hot loop of each validator from rustc's assembly output.

    python3 asm.py <file.s> <fn>...        # longest loop of each function
    python3 asm.py --diff <a.s> <b.s>      # do two builds differ in the validators?

The hot loop is taken to be the longest block that starts at a label and ends
with a branch back to that same label.
"""
import re
import sys

NOISE = re.compile(r"^\s*(\.(cfi|p2align|loc|file|type|size|ident)\b|//|$)")


def functions(path: str) -> dict[str, list[str]]:
    funcs, name = {}, None
    for line in open(path):
        line = line.rstrip()
        m = re.match(r"^(_?[_A-Za-z0-9$.]+):$", line)
        if m and not line.startswith("."):
            hit = re.search(r"(from_utf8|from_ascii_bytes_[a-z]+)", m.group(1))
            name = hit.group(1) if hit else None
            if name:
                funcs[name] = []
            continue
        if name and ".cfi_endproc" in line:
            name = None
        elif name and not NOISE.match(line):
            funcs[name].append(line)
    return funcs


def hot_loop(body: list[str]) -> list[str]:
    best: list[str] = []
    for i, line in enumerate(body):
        m = re.match(r"^(\.LBB\w+):$", line)
        if not m:
            continue
        for j in range(i + 1, len(body)):
            if body[j].endswith(":"):
                break
            if re.search(rf"\s{re.escape(m.group(1))}$", body[j]):
                if j - i + 1 > len(best):
                    best = body[i:j + 1]
                break
    return best


def main() -> int:
    if sys.argv[1] == "--diff":
        a, b = functions(sys.argv[2]), functions(sys.argv[3])
        same = [n for n in a if a[n] == b.get(n)]
        print(f"identical machine code: {len(same)} of {len(a)} validators ({', '.join(sorted(same))})")
        return 0
    funcs = functions(sys.argv[1])
    for name in sys.argv[2:]:
        loop = hot_loop(funcs[name])
        print(f"--- {name}: hot loop, {len(loop) - 1} instructions")
        print("\n".join(loop))
    return 0


sys.exit(main())
