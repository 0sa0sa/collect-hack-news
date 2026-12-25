"""Build the same two crates (proj + its path dependency helper) from three different
absolute directories and look at what ends up in the binary.

    python3 measure.py <expected rustc version> <out.json> [--trim-unsupported]

The toolchain is whatever `cargo`/`rustc` are first on PATH (env-1.100.sh / env-1.101.sh).
Variants: debug info off (the release default) or on, and trim-paths off or "object"
(passed with --config, so Cargo.toml stays the same for both toolchains). For every variant:

- one build in each of /tmp/u/alice/, /tmp/u/bob/ and /tmp/u/carol/src/work/ (fresh copies,
  fresh target dirs): sha256, size, how many strings in the binary contain "/tmp/u/", the
  panic location printed by `pathdemo panic`, DW_AT_comp_dir values when debug info is on;
- 1 warm-up + 10 clean builds in the alice directory: wall time, and whether all 10 binaries
  are byte-identical (control: a rebuild in the same place must not change the hash).

Sanity checks that fail loudly (exit 1): wrong rustc version, wrong checksum from the
binary, or a build without trim-paths that does not contain the build directory.
"""
import hashlib
import json
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIRS = {"alice": Path("/tmp/u/alice"), "bob": Path("/tmp/u/bob"), "carol": Path("/tmp/u/carol/src/work")}
CHECKSUM = "checksum = 3747734532092165925"
RUNS = 10


def sh(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def die(msg: str) -> None:
    print(f"SANITY CHECK FAILED: {msg}", flush=True)
    sys.exit(1)


def fresh(root: Path) -> Path:
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    for crate in ("proj", "helper"):
        shutil.copytree(HERE / crate, root / crate)
    return root / "proj"


def build(proj: Path, cfg: list[str]) -> tuple[subprocess.CompletedProcess, float]:
    shutil.rmtree(proj / "target", ignore_errors=True)
    t = time.monotonic()
    r = sh(["cargo", "build", "--release", "--offline", "--locked", "-q", *cfg], proj)
    return r, time.monotonic() - t


def inspect(proj: Path) -> dict:
    exe = proj / "target/release/pathdemo"
    data = exe.read_bytes()
    strings = sh(["strings", "-a", "-n", "6", str(exe)]).stdout.splitlines()
    abs_strings = [s for s in strings if "/tmp/u/" in s]
    run = sh([str(exe)])
    if run.stdout.strip() != CHECKSUM:
        die(f"pathdemo printed {run.stdout.strip()!r}, want {CHECKSUM!r}")
    panic = sh([str(exe), "panic"]).stderr
    loc = re.search(r"panicked at (\S+):", panic)
    dwarf = sh(["readelf", "--debug-dump=info", str(exe)]).stdout
    comp_dirs = sorted(set(re.findall(r"DW_AT_comp_dir\s*:.*?:\s*(\S+)\s*$", dwarf, re.M)))
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            "abs_path_strings": len(abs_strings), "abs_path_bytes": data.count(b"/tmp/u/"),
            "examples": sorted(set(abs_strings))[:6], "panic_at": loc.group(1) if loc else None,
            "comp_dirs": comp_dirs}


def main() -> None:
    want, out = sys.argv[1], Path(sys.argv[2])
    trim_unsupported = "--trim-unsupported" in sys.argv
    rustc = sh(["rustc", "--version"]).stdout.strip()
    cargo = sh(["cargo", "--version"]).stdout.strip()
    if not rustc.startswith(f"rustc {want} "):
        die(f"{rustc!r} is not rustc {want}")
    print(f"{rustc} / {cargo}")
    variants = []
    for debug in (False, True):
        for trim in (False, True):
            name = ("debug" if debug else "release") + ("+trim" if trim else "")
            cfg = (["--config", "profile.release.debug=true"] if debug else []) + \
                  (["--config", 'profile.release.trim-paths="object"'] if trim else [])
            v = {"name": name, "debug": debug, "trim": trim, "config": cfg}
            r, _ = build(fresh(DIRS["alice"]), cfg)
            if r.returncode:
                v.update(supported=False, exit=r.returncode,
                         error=next((l.strip() for l in r.stderr.splitlines() if "feature" in l), r.stderr.strip()[:200]))
                print(f"{name:14} build failed (exit {r.returncode}): {v['error']}")
                if not (trim and trim_unsupported):
                    die(f"{name} should build: {r.stderr.strip()[:400]}")
                variants.append(v)
                continue
            if trim and trim_unsupported:
                die(f"{name} built, but trim-paths was expected to be rejected")
            per_dir = {}
            for who, root in DIRS.items():
                proj = fresh(root)
                r, _ = build(proj, cfg)
                if r.returncode:
                    die(f"{name} in {root}: {r.stderr.strip()[:400]}")
                per_dir[who] = inspect(proj)
            if not trim and per_dir["alice"]["abs_path_strings"] == 0:
                die(f"{name}: no /tmp/u/ path in the binary without trim-paths; wrong workload?")
            proj = fresh(DIRS["alice"])
            times, hashes = [], set()
            for i in range(RUNS + 1):
                r, dt = build(proj, cfg)
                if r.returncode:
                    die(f"{name} rebuild {i}: {r.stderr.strip()[:400]}")
                if i:
                    times.append(dt)
                    hashes.add(hashlib.sha256((proj / "target/release/pathdemo").read_bytes()).hexdigest())
            same = len({d["sha256"] for d in per_dir.values()}) == 1
            v.update(supported=True, dirs=per_dir, identical_across_dirs=same,
                     same_dir_rebuilds_identical=len(hashes) == 1,
                     build_s={"median": round(statistics.median(times), 3), "min": round(min(times), 3),
                              "max": round(max(times), 3), "runs": RUNS})
            a = per_dir["alice"]
            print(f"{name:14} {a['bytes']:>8} B  /tmp/u/ strings {a['abs_path_strings']:>2}  "
                  f"3 dirs same sha256: {'yes' if same else 'NO '}  rebuild same: {'yes' if len(hashes) == 1 else 'NO'}  "
                  f"build {v['build_s']['median']:.2f} s ({v['build_s']['min']:.2f}-{v['build_s']['max']:.2f})")
            print(f"{'':14} panic at {a['panic_at']}")
            for d in a["comp_dirs"]:
                print(f"{'':14} comp_dir {d}")
            variants.append(v)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"rustc": rustc, "cargo": cargo, "variants": variants}, indent=1) + "\n")
    print(f"wrote {out.name}")


if __name__ == "__main__":
    main()
