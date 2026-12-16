"""Build, check and measure the programs in app/ (run from app/, offline).

    python3 ../measure.py build     SIDE PROG...  # 3 modes x 2 link flags, sizes.json
    python3 ../measure.py check     SIDE PROG...  # outputs, request bodies, tags; exits 1 on any mismatch
    python3 ../measure.py symbols   SIDE PROG...  # go tool nm: SDK symbols, bytes, service methods
    python3 ../measure.py buildtime SIDE PROG     # cache-less go build, 1 warm-up + REPS, peak RSS
    python3 ../measure.py startup   SIDE PROG...  # start-to-exit wall time, mock running
    python3 ../measure.py compare                 # before + after -> results/after/compare.json

SIDE is before|after; results go to ../results/<SIDE>/, binaries to ../bin/.
Every binary talks only to cmd/mock on 127.0.0.1 (the container has no network).
"""
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

BIN = Path("../bin").resolve()
MODES = {"plain": "", "tmpl": "tmpl", "tmplclient": "tmpl,tmplclient"}
LINKS = {"default": [], "stripped": ["-ldflags=-s -w"]}
SDK = {"anthropic": "github.com/anthropics/anthropic-sdk-go", "openai": "github.com/openai/openai-go/v4"}
EXPECT = {
    "sdk-anthropic": ["<p>anthropic: pong from mock A</p>"],
    "sdk-openai": ["<p>openai: pong from mock O</p>"],
    "sdk-both": ["<p>anthropic: pong from mock A</p>", "<p>openai: pong from mock O</p>"],
    "direct": ["<p>anthropic: pong from mock A</p>", "<p>openai: pong from mock O</p>"],
}
PORT = 18080
BUILD_REPS = 5
START_REPS, START_WARM = 50, 3
SERVICE = re.compile(r"^(?:github\.com/anthropics/anthropic-sdk-go|github\.com/openai/openai-go/v4)(?:/[\w./-]+)?"
                     r"\.\(\*\w+Service\)\.[A-Z]\w*$")


def out_dir(side: str) -> Path:
    d = Path(f"../results/{side}").resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def binary(prog: str, mode: str, link: str = "default") -> Path:
    return BIN / f"{prog}-{mode}{'-sw' if link == 'stripped' else ''}"


def go_build(prog: str, mode: str, link: str, dst: Path, env=None) -> None:
    cmd = ["go", "build", "-o", str(dst)]
    if MODES[mode]:
        cmd.append(f"-tags={MODES[mode]}")
    cmd += LINKS[link] + [f"./cmd/{prog}"]
    subprocess.run(cmd, check=True, env=env)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fail(msg: str) -> None:
    print(f"CHECK FAILED: {msg}", flush=True)
    sys.exit(1)


def mb(n: float) -> str:
    return f"{n / 1e6:6.2f} MB"


def build(side: str, progs: list[str]) -> None:
    BIN.mkdir(exist_ok=True)
    go_build("mock", "plain", "default", BIN / "mock")
    sizes = {}
    for prog in progs:
        sizes[prog] = {}
        for mode in MODES:
            sizes[prog][mode] = {}
            for link in LINKS:
                dst = binary(prog, mode, link)
                go_build(prog, mode, link, dst)
                sizes[prog][mode][link] = {"bytes": dst.stat().st_size, "sha256": sha(dst)}
            s = sizes[prog][mode]
            print(f"{prog:14s} {mode:10s} default {mb(s['default']['bytes'])}   -s -w {mb(s['stripped']['bytes'])}",
                  flush=True)
    (out_dir(side) / "sizes.json").write_text(json.dumps(sizes, indent=1) + "\n")


class Mock:
    def __init__(self, log: Path | None = None):
        args = [str(BIN / "mock"), "-addr", f"127.0.0.1:{PORT}"] + (["-log", str(log)] if log else [])
        self.p = subprocess.Popen(args)
        for _ in range(100):
            try:
                import urllib.request
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=0.5).read()
                return
            except OSError:
                time.sleep(0.05)
        fail("mock server did not start")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.p.terminate()
        self.p.wait()


def check(side: str, progs: list[str]) -> None:
    log = out_dir(side) / "requests.jsonl"
    log.unlink(missing_ok=True)
    seen = []
    with Mock(log):
        for prog in progs:
            for mode in MODES:
                for link in LINKS:
                    b = binary(prog, mode, link)
                    r = subprocess.run([str(b)], capture_output=True, text=True, timeout=30)
                    got = r.stdout.splitlines()
                    if r.returncode or got != EXPECT[prog]:
                        fail(f"{b.name}: exit {r.returncode}, stdout {got!r}, stderr {r.stderr[-300:]!r}")
                    seen.append(b.name)
                # The build mode must be what the name says: html/template linked in only with tags.
                info = subprocess.run(["go", "version", "-m", str(binary(prog, mode))], capture_output=True,
                                      text=True, check=True).stdout
                tags = re.search(r"-tags=(\S+)", info)
                if (tags.group(1) if tags else "") != MODES[mode]:
                    fail(f"{prog}-{mode}: build info tags {tags and tags.group(1)!r}")
                nm = subprocess.run(["go", "tool", "nm", str(binary(prog, mode))], capture_output=True, text=True,
                                    check=True).stdout
                has_tmpl = "html/template.(*Template).Execute" in nm
                if has_tmpl != (mode != "plain"):
                    fail(f"{prog}-{mode}: html/template linked in = {has_tmpl}")
    reqs = [json.loads(line) for line in log.read_text().splitlines()]
    want = sum(len(EXPECT[p]) for p in progs) * len(MODES) * len(LINKS)
    if len(reqs) != want:
        fail(f"mock saw {len(reqs)} requests, expected {want}")
    bodies = {}
    for r in reqs:
        bodies.setdefault(r["path"], set()).add(json.dumps(r["body"], sort_keys=True))
    for path, bs in sorted(bodies.items()):
        if len(bs) != 1:
            fail(f"{path}: {len(bs)} different request bodies: {sorted(bs)}")
        print(f"{path:22s} body {next(iter(bs))}")
    other = Path("/work/out/results/before/requests.jsonl")
    if side == "after":
        if not other.exists():
            fail("no Before request log to compare with")
        for line in other.read_text().splitlines():
            r = json.loads(line)
            if json.dumps(r["body"], sort_keys=True) not in bodies.get(r["path"], set()):
                fail(f"{r['path']}: net/http body differs from the SDK body {r['body']}")
        print("request bodies identical to the SDK programs (Before)")
    (out_dir(side) / "check.json").write_text(json.dumps({"binaries": seen, "requests": len(reqs),
                                                          "bodies": {k: sorted(v) for k, v in bodies.items()}},
                                                         indent=1) + "\n")
    print(f"CHECK OK: {len(seen)} binaries printed the expected reply, {len(reqs)} requests")


def symbols(side: str, progs: list[str]) -> None:
    res = {}
    for prog in progs:
        res[prog] = {}
        for mode in MODES:
            lines = subprocess.run(["go", "tool", "nm", "-size", str(binary(prog, mode))], capture_output=True,
                                   text=True, check=True).stdout.splitlines()
            row = {"symbols": 0, "bytes": 0, "service_methods": 0}
            for name in SDK:
                row[name] = {"symbols": 0, "bytes": 0}
            for line in lines:
                parts = line.split(None, 3)
                if len(parts) < 4:
                    continue
                size, sym = int(parts[1]), parts[3]
                row["symbols"] += 1
                row["bytes"] += size
                for name, path in SDK.items():
                    if path in sym:
                        row[name]["symbols"] += 1
                        row[name]["bytes"] += size
                row["service_methods"] += bool(SERVICE.match(sym))
            res[prog][mode] = row
            sdk = "  ".join(f"{n} {row[n]['symbols']:6d} sym {mb(row[n]['bytes'])}" for n in SDK)
            print(f"{prog:14s} {mode:10s} {sdk}  service methods {row['service_methods']:4d}", flush=True)
    (out_dir(side) / "symbols.json").write_text(json.dumps(res, indent=1) + "\n")


def buildtime(side: str, prog: str) -> None:
    """go build with an empty cache except the prebuilt standard library (the image's /opt/gocache):
    every module package is compiled again, as on a fresh CI runner. Also records the peak RSS of the
    largest process in the build (ru_maxrss from wait4 covers the go command and every compiler and
    linker it waited for)."""
    want = json.loads((out_dir(side) / "sizes.json").read_text())[prog]["plain"]["default"]["sha256"]
    runs, peaks = [], []
    for i in range(BUILD_REPS + 1):
        cache = Path(f"/tmp/gocache-bt-{i}")
        shutil.rmtree(cache, ignore_errors=True)
        shutil.copytree("/opt/gocache", cache)
        env = {**os.environ, "GOCACHE": str(cache)}
        dst = BIN / f"bt-{prog}-{i}"  # a fresh path: an up-to-date existing output would let go build skip the link
        dst.unlink(missing_ok=True)
        t0 = time.perf_counter()
        p = subprocess.Popen(["go", "build", "-o", str(dst), f"./cmd/{prog}"], env=env)
        _, status, ru = os.wait4(p.pid, 0)
        s = time.perf_counter() - t0
        p.returncode = os.waitstatus_to_exitcode(status)
        if p.returncode:
            fail(f"go build of {prog} exited {p.returncode} (rep {i})")
        same = sha(dst) == want
        if not same:
            fail(f"rebuild {i} of {prog} is not byte-identical to the first build")
        shutil.rmtree(cache)
        dst.unlink()
        peak = ru.ru_maxrss / 1024  # KiB -> MiB
        print(f"{prog} {'warm-up' if i == 0 else f'run {i}'}: {s:6.2f} s  peak RSS {peak:7.1f} MiB  identical={same}",
              flush=True)
        if i:
            runs.append(round(s, 3))
            peaks.append(round(peak, 1))
    res = {"prog": prog, "runs_s": runs, "median_s": statistics.median(runs), "min_s": min(runs),
           "max_s": max(runs), "peak_rss_mib": peaks, "median_peak_rss_mib": statistics.median(peaks),
           "min_peak_rss_mib": min(peaks), "max_peak_rss_mib": max(peaks), "identical_rebuilds": BUILD_REPS + 1}
    print(f"{prog}: median {res['median_s']:.2f} s (min {res['min_s']:.2f}, max {res['max_s']:.2f}); "
          f"peak RSS median {res['median_peak_rss_mib']:.0f} MiB")
    (out_dir(side) / f"buildtime-{prog}.json").write_text(json.dumps(res, indent=1) + "\n")


def startup(side: str, progs: list[str]) -> None:
    """Start-to-exit wall time of each default-linked binary, one request per program
    to the local mock. Round-robin over binaries so drift hits every one alike."""
    bins = [(prog, mode) for prog in progs for mode in MODES]
    data = {f"{p}-{m}": [] for p, m in bins}
    with Mock():
        for rep in range(START_WARM + START_REPS):
            for prog, mode in bins:
                t0 = time.perf_counter()
                r = subprocess.run([str(binary(prog, mode))], capture_output=True, text=True)
                ms = (time.perf_counter() - t0) * 1000
                if r.returncode or r.stdout.splitlines() != EXPECT[prog]:
                    fail(f"{prog}-{mode}: exit {r.returncode}, stdout {r.stdout!r}")
                if rep >= START_WARM:
                    data[f"{prog}-{mode}"].append(round(ms, 3))
    res = {}
    for k, v in data.items():
        res[k] = {"n": len(v), "median_ms": round(statistics.median(v), 3), "min_ms": min(v), "max_ms": max(v),
                  "ms": v}
        r = res[k]
        print(f"{k:26s} median {r['median_ms']:6.2f} ms ({r['min_ms']:.2f}-{r['max_ms']:.2f}) n={r['n']}", flush=True)
    (out_dir(side) / "startup.json").write_text(json.dumps(res, indent=1) + "\n")


def compare() -> None:
    before = Path("/work/out/results/before")
    after = out_dir("after")
    load = lambda d, n: json.loads((d / n).read_text())  # noqa: E731
    sizes = {**load(before, "sizes.json"), **load(after, "sizes.json")}
    syms = {**load(before, "symbols.json"), **load(after, "symbols.json")}
    start = {**load(before, "startup.json"), **load(after, "startup.json")}
    bt = {p: load(before, f"buildtime-{p}.json") for p in ("sdk-anthropic", "sdk-openai")}
    bt["direct"] = load(after, "buildtime-direct.json")
    rows = {}
    for prog in ["direct", "sdk-anthropic", "sdk-openai", "sdk-both"]:
        for mode in MODES:
            d = sizes[prog][mode]
            base = sizes["direct"][mode]
            rows[f"{prog}-{mode}"] = {
                "bytes": d["default"]["bytes"], "stripped_bytes": d["stripped"]["bytes"],
                "over_direct_bytes": d["default"]["bytes"] - base["default"]["bytes"],
                "over_direct_stripped_bytes": d["stripped"]["bytes"] - base["stripped"]["bytes"],
                "sdk_symbol_bytes": sum(syms[prog][mode][n]["bytes"] for n in SDK),
                "sdk_symbols": sum(syms[prog][mode][n]["symbols"] for n in SDK),
                "service_methods": syms[prog][mode]["service_methods"],
                "startup_median_ms": start[f"{prog}-{mode}"]["median_ms"],
            }
    out = {"rows": rows, "buildtime": {k: {x: v[x] for x in ("median_s", "min_s", "max_s", "runs_s", "median_peak_rss_mib",
                                                             "min_peak_rss_mib", "max_peak_rss_mib")}
                                        for k, v in bt.items()}}
    (after / "compare.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"{'binary':26s} {'size':>10s} {'-s -w':>10s} {'vs direct':>10s} {'SDK syms':>9s} {'svc':>5s} {'start':>8s}")
    for k, r in rows.items():
        print(f"{k:26s} {mb(r['bytes'])} {mb(r['stripped_bytes'])} {r['over_direct_bytes'] / 1e6:+8.2f}MB "
              f"{r['sdk_symbols']:9d} {r['service_methods']:5d} {r['startup_median_ms']:6.2f}ms")
    for k, v in out["buildtime"].items():
        print(f"cache-less build {k}: median {v['median_s']:.2f} s ({v['min_s']:.2f}-{v['max_s']:.2f}), "
              f"peak RSS {v['median_peak_rss_mib']:.0f} MiB ({v['min_peak_rss_mib']:.0f}-{v['max_peak_rss_mib']:.0f})")
    # The control: html/template alone, without any SDK, must stay small next to the SDK growth.
    ctrl = rows["direct-tmplclient"]["bytes"] - rows["direct-plain"]["bytes"]
    sdk = rows["sdk-both-tmplclient"]["over_direct_bytes"]
    print(f"control: html/template + client in direct adds {ctrl / 1e6:.2f} MB; the SDKs add {sdk / 1e6:.2f} MB")


def main() -> None:
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "compare":
        compare()
    elif cmd == "buildtime":
        buildtime(args[0], args[1])
    else:
        {"build": build, "check": check, "symbols": symbols, "startup": startup}[cmd](args[0], args[1:])


if __name__ == "__main__":
    main()
