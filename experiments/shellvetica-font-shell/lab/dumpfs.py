"""Copy Shellvetica's data files out of the font, so the real shell can read the same bytes.

    python3 lab/dumpfs.py <dest dir>

`cat <file>` shows a long file a page at a time; each extra " \\" (enter) shows the next page. Lines are
read off the screen, then checked against the font's own `wc -c` and `wc -l`. A mismatch exits 1.
"""
import hashlib
import sys
from pathlib import Path

from sv import Shell

FILES = ["data/finances.csv", "data/to-dedup.csv", "data/unsorted.csv"]
PAGES = 8  # enters after `cat`: more than any of these files needs


def main() -> int:
    dest = Path(sys.argv[1])
    sh = Shell()
    listing = sh.run(["ls data"])[0].output(0)
    print("font: ls data ->", " | ".join(listing))
    bad = 0
    for f in FILES:
        if Path(f).name not in " ".join(listing).split():
            print(f"MISSING in the font's listing: {f}")
            bad += 1
            continue
        # `cat f` then empty enters to page through; every non-empty output line is file content.
        scr, _ = sh.run([f"cat {f}"] + [""] * PAGES)
        lines = [ln for b in scr.blocks[:-1] for ln in b[1:] if ln != ""]
        data = "".join(ln + "\n" for ln in lines)
        wc_c = sh.run([f"wc -c {f}"])[0].output(0)
        wc_l = sh.run([f"wc -l {f}"])[0].output(0)
        ok = wc_c == [str(len(data.encode()))] and wc_l == [str(len(lines))]
        bad += not ok
        out = dest / f
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(data)
        print(f"{f}: {len(lines)} lines, {len(data.encode())} bytes, sha256 {hashlib.sha256(data.encode()).hexdigest()[:12]}"
              f" | font wc -l {wc_l} wc -c {wc_c} -> {'ok' if ok else 'MISMATCH'}")
    print("dump checked against the font's wc" if not bad else f"{bad} file(s) do not match")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
