"""JXL art vs. the usual lossless formats, on the same pixels.

    python3 -I bench.py versions          # tool versions (built by fetch.sh into /work/cache/tools)
    python3 -I bench.py source            # trees -> jxl_from_tree -> djxl -> source pixels (PPM); + noise (control)
    python3 -I bench.py encode OUT.json   # Before: the source pixels as PNG (oxipng), lossless WebP, lossless JXL (cjxl)
    python3 -I bench.py tree OUT.json     # After: the tree itself as a JXL file, built 3 times
    python3 -I bench.py verify SIDE OUT.json   # decode every file back, compare pixel hashes; exit 1 on any mismatch
    python3 -I bench.py decode SIDE OUT.json   # decode time, 1 warm-up + 30 runs per file, 1024 px
    python3 -I bench.py summary OUT.json  # one table from both sides

Everything stays under /work/cache/run (rewritten by `source`). Standard library only.
"""
import hashlib
import json
import random
import shutil
import statistics
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

BIN = Path("/work/cache/tools/bin")
RUN = Path("/work/cache/run")
TREES = Path(__file__).resolve().parent / "trees"
SIZES = (256, 1024, 4096)
MAIN = 1024
REPS = 30
NOISE = "noise"
FLOOR = "1x1"  # start-up floor of each decoder, not an image of the comparison
FORMATS = ("png", "webp", "jxl")  # Before
LABEL = {"png": "PNG (oxipng)", "webp": "WebP lossless", "jxl": "JXL cjxl -d 0", "tree": "JXL from tree"}


def tool(name: str) -> str:
    return str(BIN / name)


def sh(*args: str, quiet: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(list(args), capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"FAILED ({r.returncode}): {' '.join(args)}\n{r.stdout}{r.stderr}")
    return r


def trees() -> list[str]:
    return sorted(p.stem for p in TREES.glob("*.tree"))


def images() -> list[str]:
    return trees() + [NOISE]


def tree_text(name: str, size: int) -> str:
    """The tree file with its Width/Height lines set to `size`."""
    out = []
    for line in (TREES / f"{name}.tree").read_text().splitlines():
        key = line.split()[0] if line.split() else ""
        out.append(f"{key} {size}" if key in ("Width", "Height") else line)
    return "\n".join(out) + "\n"


def ppm_read(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    fields, pos = [], 0
    while len(fields) < 4:  # P6 w h maxval, whitespace separated, no comments from our tools
        while data[pos:pos + 1].isspace():
            pos += 1
        end = pos
        while not data[end:end + 1].isspace():
            end += 1
        fields.append(data[pos:end])
        pos = end
    if fields[0] != b"P6" or fields[3] != b"255":
        sys.exit(f"{path}: not an 8-bit binary PPM ({fields})")
    w, h = int(fields[1]), int(fields[2])
    px = data[pos + 1:]
    if len(px) != w * h * 3:
        sys.exit(f"{path}: {len(px)} pixel bytes, expected {w * h * 3}")
    return w, h, px


def ppm_write(path: Path, w: int, h: int, px: bytes) -> None:
    path.write_bytes(b"P6\n%d %d\n255\n" % (w, h) + px)


def png_write(path: Path, w: int, h: int, px: bytes) -> None:
    """Plain RGB PNG (filter 0, zlib level 1): only an input for oxipng, never measured."""
    stride = w * 3
    raw = b"".join(b"\x00" + px[y * stride:(y + 1) * stride] for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


def pixel_hash(ppm: Path) -> str:
    w, h, px = ppm_read(ppm)
    return hashlib.sha256(b"%dx%d:" % (w, h) + px).hexdigest()


def name_of(img: str, size: int, ext: str) -> Path:
    return RUN / f"{img}-{size}.{ext}"


def write_json(path: str, obj) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def human(n: int) -> str:
    return f"{n / 1e6:.2f} MB" if n >= 1e6 else f"{n / 1e3:.1f} kB" if n >= 1e4 else f"{n} B"


# ---------------------------------------------------------------- commands

def versions() -> None:
    for cmd in (["cjxl", "--version"], ["djxl", "--version"], ["cwebp", "-version"], ["oxipng", "--version"],
                ["jxl-oxide", "--version"]):
        r = subprocess.run([tool(cmd[0]), *cmd[1:]], capture_output=True, text=True)
        print(f"{cmd[0]:10} {(r.stdout or r.stderr).strip().splitlines()[0]}")
    print(f"{'trees':10} {', '.join(trees())}  (+ {NOISE} as the control)")


def source() -> None:
    shutil.rmtree(RUN, ignore_errors=True)
    RUN.mkdir(parents=True)
    rng = random.Random(20261215)
    meta = {}
    print(f"{'image':10} {'size':>5}  {'pixels sha256':16}  {'raw RGB':>9}")
    for img in images():
        for size in SIZES:
            ppm = name_of(img, size, "ppm")
            if img == NOISE:
                ppm_write(ppm, size, size, rng.randbytes(size * size * 3))
            else:
                src = name_of(img, size, "src.tree")
                src.write_text(tree_text(img, size))
                art = name_of(img, size, "art.jxl")
                sh(tool("jxl_from_tree"), str(src), str(art))
                sh(tool("djxl"), str(art), str(ppm), "--quiet")
            w, h, px = ppm_read(ppm)
            png_write(name_of(img, size, "src.png"), w, h, px)
            meta[f"{img}-{size}"] = {"image": img, "size": size, "hash": pixel_hash(ppm), "raw": len(px)}
            if size == MAIN or img == NOISE:
                print(f"{img:10} {size:>5}  {meta[f'{img}-{size}']['hash'][:16]}  {human(len(px)):>9}")
    (RUN / "source.json").write_text(json.dumps(meta, indent=1))
    print(f"{len(meta)} source images in {RUN}")


def encode(out: str) -> None:
    meta = json.loads((RUN / "source.json").read_text())
    rows = []
    for key, m in meta.items():
        img, size = m["image"], m["size"]
        ppm, png = name_of(img, size, "ppm"), name_of(img, size, "src.png")
        cmds = {
            "png": [tool("oxipng"), "-o", "4", "--strip", "all", "-q", "--out", str(name_of(img, size, "png")), str(png)],
            "webp": [tool("cwebp"), "-lossless", "-z", "9", "-quiet", str(ppm), "-o", str(name_of(img, size, "webp"))],
            "jxl": [tool("cjxl"), str(ppm), str(name_of(img, size, "jxl")), "-d", "0", "-e", "7", "--quiet"],
        }
        for fmt, cmd in cmds.items():
            t0 = time.perf_counter()
            sh(*cmd)
            sec = time.perf_counter() - t0
            nbytes = name_of(img, size, fmt).stat().st_size
            rows.append({"image": img, "size": size, "format": fmt, "bytes": nbytes, "raw": m["raw"],
                         "bpp": nbytes * 8 / (size * size), "encode_s": round(sec, 3)})
    settings = {"png": "oxipng -o 4 --strip all", "webp": "cwebp -lossless -z 9", "jxl": "cjxl -d 0 -e 7"}
    write_json(out, {"settings": settings, "rows": rows})
    write_json(str(RUN / "before-sizes.json"), {"settings": settings, "rows": rows})
    print_sizes(rows, FORMATS)


def print_sizes(rows: list[dict], fmts: tuple[str, ...]) -> None:
    print(f"bytes at {MAIN}x{MAIN} (raw RGB = {human(MAIN * MAIN * 3)})")
    print(f"{'image':10}" + "".join(f"{LABEL[f]:>16}" for f in fmts))
    for img in images():
        cells = []
        for f in fmts:
            r = next((r for r in rows if r["image"] == img and r["size"] == MAIN and r["format"] == f), None)
            cells.append(f"{r['bytes']:>16,}" if r else f"{'-':>16}")
        print(f"{img:10}" + "".join(cells))


def tree(out: str) -> None:
    rows, runs = [], 3
    print(f"{'image':10} {'size':>5} {'bytes':>7} {'bpp':>10}  identical in {runs} runs")
    for img in trees():
        for size in SIZES:
            src = name_of(img, size, "src.tree")
            digests = set()
            for i in range(runs):
                path = name_of(img, size, f"run{i}.jxl")
                sh(tool("jxl_from_tree"), str(src), str(path))
                digests.add(hashlib.sha256(path.read_bytes()).hexdigest())
            if len(digests) != 1:
                sys.exit(f"{img}-{size}: jxl_from_tree gave {len(digests)} different files in {runs} runs")
            shutil.copy(name_of(img, size, "run0.jxl"), name_of(img, size, "tree.jxl"))
            nbytes = name_of(img, size, "tree.jxl").stat().st_size
            rows.append({"image": img, "size": size, "format": "tree", "bytes": nbytes, "raw": size * size * 3,
                         "bpp": nbytes * 8 / (size * size), "identical_runs": runs,
                         "tree_bytes": len((TREES / f"{img}.tree").read_bytes())})
            print(f"{img:10} {size:>5} {nbytes:>7} {nbytes * 8 / (size * size):>10.6f}  yes")
    write_json(out, {"rows": rows})


def decoders(side: str) -> dict:
    """format -> (file extension, list of (decoder name, argv builder writing a PPM))."""
    if side == "before":
        return {
            "png": ("png", [("libpng", lambda f, o: [tool("pngdec"), f, o])]),
            "webp": ("webp", [("dwebp", lambda f, o: [tool("dwebp"), f, "-ppm", "-quiet", "-o", o])]),
            "jxl": ("jxl", [("djxl", lambda f, o: [tool("djxl"), f, o, "--quiet"])]),
        }
    return {
        "tree": ("tree.jxl", [("djxl", lambda f, o: [tool("djxl"), f, o, "--quiet"]),
                              ("jxl-oxide", None)]),
    }


def verify(side: str, out: str) -> None:
    meta = json.loads((RUN / "source.json").read_text())
    # check the checker: one changed byte in a source must change its pixel hash
    probe = RUN / "probe.ppm"
    w, h, px = ppm_read(name_of(NOISE, SIZES[0], "ppm"))
    ppm_write(probe, w, h, px[:-1] + bytes([px[-1] ^ 1]))
    if pixel_hash(probe) == meta[f"{NOISE}-{SIZES[0]}"]["hash"]:
        sys.exit("self-test failed: a 1-bit change did not change the pixel hash")
    probe.unlink()
    print("self-test: flipping 1 bit of 1 pixel changes the hash: yes")
    rows, bad = [], 0
    for key, m in meta.items():
        for fmt, (ext, decs) in decoders(side).items():
            f = name_of(m["image"], m["size"], ext)
            if not f.exists():
                continue  # the noise image has no tree
            for dec, argv in decs:
                ppm = RUN / f"check-{key}-{fmt}-{dec}.ppm"
                if argv is None:  # jxl-oxide writes PNG; read it back with libpng
                    png = ppm.with_suffix(".png")
                    sh(tool("jxl-oxide"), str(f), "-o", str(png), "-q")
                    sh(tool("pngdec"), str(png), str(ppm))
                else:
                    sh(*argv(str(f), str(ppm)))
                got = pixel_hash(ppm)
                ok = got == m["hash"]
                bad += not ok
                rows.append({"image": m["image"], "size": m["size"], "format": fmt, "decoder": dec, "match": ok})
                if not ok:
                    print(f"MISMATCH {key} {fmt} via {dec}: {got[:16]} != {m['hash'][:16]}")
                ppm.unlink()
    write_json(out, {"checked": len(rows), "mismatches": bad, "rows": rows})
    pairs = sorted({(r["format"], r["decoder"]) for r in rows})
    for fmt, dec in pairs:
        n = sum(1 for r in rows if (r["format"], r["decoder"]) == (fmt, dec))
        print(f"{LABEL[fmt]:16} via {dec:10} {n:3} files")
    print(f"pixel hash mismatches against the source: {bad} of {len(rows)}")
    if bad:
        sys.exit(1)


def timeit(argv: list[str]) -> list[float]:
    subprocess.run(argv, check=True, capture_output=True)  # warm-up
    ms = []
    for _ in range(REPS):
        t0 = time.perf_counter()
        subprocess.run(argv, check=True, capture_output=True)
        ms.append((time.perf_counter() - t0) * 1000)
    return ms


def floor_files(side: str) -> None:
    """A 1x1 black image in each format: its decode time is the start-up floor of each command."""
    ppm = name_of(FLOOR, 1, "ppm")
    ppm_write(ppm, 1, 1, b"\0\0\0")
    if side == "before":
        png_write(name_of(FLOOR, 1, "png"), 1, 1, b"\0\0\0")
        sh(tool("cwebp"), "-lossless", "-quiet", str(ppm), "-o", str(name_of(FLOOR, 1, "webp")))
    else:
        src = name_of(FLOOR, 1, "src.tree")
        src.write_text("Width 1\nHeight 1\n- Set 0\n")
        sh(tool("jxl_from_tree"), str(src), str(name_of(FLOOR, 1, "tree.jxl")))
    sh(tool("cjxl"), str(ppm), str(name_of(FLOOR, 1, "jxl")), "-d", "0", "--quiet")


def decode(side: str, out: str) -> None:
    """Whole-process wall time of each command-line decoder, decode only (no output file), 1 thread."""
    cmd = {
        "png": lambda f: [tool("pngdec"), f],
        "webp": lambda f: [tool("dwebp"), f, "-quiet"],
        "jxl": lambda f: [tool("djxl"), f, "--disable_output", "--num_threads=0", "--quiet"],
        "tree": lambda f: [tool("djxl"), f, "--disable_output", "--num_threads=0", "--quiet"],
    }
    ext = {"png": "png", "webp": "webp", "jxl": "jxl", "tree": "tree.jxl"}
    # the After side also times cjxl's JXL again: the same file in both runs is the control
    fmts = FORMATS if side == "before" else ("tree", "jxl")
    rows = []
    floor_files(side)
    print(f"decode time in ms at {MAIN}x{MAIN}, median (min-max) of {REPS} runs, 1 thread, process start included")
    print(f"{'image':10}" + "".join(f"{LABEL[f]:>22}" for f in fmts))
    for img in images() + [FLOOR]:
        cells = []
        for fmt in fmts:
            f = name_of(img, 1 if img == FLOOR else MAIN, ext[fmt])
            if not f.exists():
                cells.append(f"{'-':>22}")
                continue
            ms = timeit(cmd[fmt](str(f)))
            med = statistics.median(ms)
            rows.append({"image": img, "size": 1 if img == FLOOR else MAIN, "format": fmt, "ms": {"median": med, "min": min(ms), "max": max(ms)},
                         "runs": ms})
            cells.append(f"{med:>9.1f} ({min(ms):5.1f}-{max(ms):5.1f})")
        print(f"{img:10}" + "".join(cells))
    write_json(out, {"reps": REPS, "rows": rows})


def summary(out: str) -> None:
    before = json.loads((RUN / "before-sizes.json").read_text())
    after = json.loads(Path("after/results/tree.json").read_text())
    rows = before["rows"] + after["rows"]
    fmts = ("tree",) + FORMATS
    print_sizes(rows, fmts)
    print()
    print("bytes as the image grows: tree / smallest of the 3 usual formats (how many times smaller)")
    print(f"{'image':10}" + "".join(f"{s:>28}" for s in SIZES))
    ratios = []
    for img in trees():
        cells = []
        for size in SIZES:
            t = next(r for r in rows if r["image"] == img and r["size"] == size and r["format"] == "tree")
            best = min((r for r in rows if r["image"] == img and r["size"] == size and r["format"] in FORMATS),
                       key=lambda r: r["bytes"])
            ratios.append({"image": img, "size": size, "tree_bytes": t["bytes"], "tree_bpp": t["bpp"],
                           "best_format": best["format"], "best_bytes": best["bytes"], "best_bpp": best["bpp"],
                           "ratio": best["bytes"] / t["bytes"]})
            cells.append(f"{t['bytes']} / {best['bytes']:,} {best['format']} (x{best['bytes'] / t['bytes']:,.0f})".rjust(28))
        print(f"{img:10}" + "".join(cells))
    noise = [r for r in rows if r["image"] == NOISE]
    print()
    print(f"control ({NOISE}): bytes / raw RGB at each size")
    for size in SIZES:
        cells = "  ".join(f"{LABEL[r['format']]} {r['bytes'] / r['raw']:.4f}" for r in noise if r["size"] == size)
        print(f"  {size:>5}: {cells}")
    write_json(out, {"ratios": ratios, "rows": rows})


def main() -> None:
    cmd, args = sys.argv[1], sys.argv[2:]
    {"versions": versions, "source": source, "encode": encode, "tree": tree, "verify": verify,
     "decode": decode, "summary": summary}[cmd](*args)


if __name__ == "__main__":
    main()
