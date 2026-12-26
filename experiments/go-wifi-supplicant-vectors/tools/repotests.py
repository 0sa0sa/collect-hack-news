"""Run the repository's own tests (go test -race, as `make test` does) several times
and count test results; coverage from one -coverprofile run.

    python3 repotests.py <repo> <results dir> <runs>
"""
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

repo, res, runs = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), int(sys.argv[3])
res.mkdir(parents=True, exist_ok=True)
summary = {"runs": []}
for i in range(1, runs + 1):
    cmd = ["go", "test", "-count=1", "-race", "-json", "./..."]
    if i == 1:
        cmd[3:3] = ["-coverpkg=./...", f"-coverprofile={res / 'cover.out'}"]
    p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True)
    c, pkgs, failed = collections.Counter(), collections.Counter(), []
    top = collections.Counter()
    for line in p.stdout.splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("Test") and e["Action"] in ("pass", "fail", "skip"):
            c[e["Action"]] += 1
            if "/" not in e["Test"]:
                top[e["Action"]] += 1
            if e["Action"] == "fail":
                failed.append(f'{e["Package"]} {e["Test"]}')
        elif not e.get("Test") and e["Action"] in ("pass", "fail", "skip"):
            pkgs[e["Action"]] += 1
    run = {"run": i, "exit": p.returncode, "results": dict(c), "top_level": dict(top), "packages": dict(pkgs), "failed": failed}
    summary["runs"].append(run)
    print(f"run {i}: exit={p.returncode}  tests+subtests pass={c['pass']} fail={c['fail']} skip={c['skip']}"
          f"  (top-level {top['pass']}/{sum(top.values())})  packages ok={pkgs['pass']}")
    if c["pass"] + c["fail"] < 500:
        sys.exit("SANITY FAILED: fewer than 500 test results; the suite did not run")
cov = subprocess.run(["go", "tool", "cover", f"-func={res / 'cover.out'}"], cwd=repo, capture_output=True, text=True).stdout
total = re.search(r"total:\s+\(statements\)\s+([\d.]+)%", cov)
summary["coverage_total_pct"] = float(total.group(1))
# Statement coverage of the files that do the cryptography, from the profile itself.
# With -coverpkg each test binary lists every block, so a block appears once per package:
# it counts as covered if any binary ran it.
blocks = {}
for line in (res / "cover.out").read_text().splitlines()[1:]:
    loc, stmts, count = line.rsplit(" ", 2)
    old = blocks.get(loc, (int(stmts), 0))
    blocks[loc] = (int(stmts), max(old[1], int(count)))
per = collections.defaultdict(lambda: [0, 0])
for loc, (stmts, count) in blocks.items():
    f = loc.split(":")[0].split("vibe-supplicant/")[-1]
    per[f][0] += stmts
    per[f][1] += stmts if count > 0 else 0
files = ["internal/supplicant/crypto.go", "internal/supplicant/cmac.go", "internal/supplicant/keywrap.go",
         "internal/sae/pwe.go", "internal/sae/sae.go", "internal/sae/p256.go", "internal/supplicant/handshake.go",
         "internal/supplicant/nl80211.go"]
summary["coverage_files_pct"] = {f: round(100 * per[f][1] / per[f][0], 1) for f in files if per[f][0]}
print(f"statement coverage, all packages: {summary['coverage_total_pct']}%")
for f, v in summary["coverage_files_pct"].items():
    print(f"  {f:38} {v:5.1f}%")
(res / "repotests.json").write_text(json.dumps(summary, indent=1))
