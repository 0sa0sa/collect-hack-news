"""Count the detector's system calls with strace (run with --network none).

Three detector runs on three different synthetic folders, a baseline
(`python3 -I -c pass`, the interpreter starting and stopping) and a positive control
(canary.py, which connects, writes and spawns on purpose).
"""
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from common import DETECTOR, ENV, fail, write
from fixtures import CASES, build
from trim import history

STRACE = "/work/cache/strace/usr/bin/strace"
NET = {"socket", "socketpair", "connect", "bind", "listen", "accept", "accept4", "sendto", "sendmsg", "sendmmsg",
       "recvfrom", "recvmsg"}
FS = {"unlink", "unlinkat", "rename", "renameat", "renameat2", "mkdir", "mkdirat", "rmdir", "chmod", "fchmod",
      "fchmodat", "truncate", "ftruncate", "symlink", "symlinkat", "link", "linkat", "utimensat", "fchown",
      "fchownat"}
WRITE_FLAGS = re.compile(r"O_WRONLY|O_RDWR|O_CREAT|O_TRUNC|O_APPEND")
CALL = re.compile(r"^(?:\d+\s+)?(\w+)\((.*)")


def trace(cmd: list[str], root: str | None) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".strace") as log:
        r = subprocess.run([STRACE, "-f", "-qq", "-y", "-s", "64", "-o", log.name, *cmd],
                           capture_output=True, text=True, env=ENV)
        lines = Path(log.name).read_text(errors="replace").splitlines()
    calls, net, fs, wopen, writes, execs, read_paths = Counter(), 0, 0, 0, Counter(), 0, set()
    for ln in lines:
        m = CALL.match(ln)
        if not m:
            continue
        name, rest = m.groups()
        calls[name] += 1
        net += name in NET
        fs += name in FS
        execs += name in ("execve", "execveat")
        if name in ("open", "openat", "openat2", "creat"):
            if name == "creat" or WRITE_FLAGS.search(rest):
                wopen += 1
            elif root and root in rest and "= -1" not in rest:
                read_paths.add(re.search(r'"([^"]+)"', rest).group(1).replace(root, "<fixture>"))
        if name in ("write", "pwrite64", "writev", "pwritev", "pwritev2"):
            target = re.match(r"\d+<([^>]*)>", rest)
            kind = target.group(1) if target else "?"
            writes["stdout/stderr pipe" if kind.startswith("pipe:") else kind] += 1
    return {"cmd": " ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd)), "exit": r.returncode,
            "syscalls": sum(calls.values()), "network": net, "fs_change": fs, "open_for_write": wopen,
            "write_targets": dict(writes), "execve": execs, "fixture_files_read": sorted(read_paths)}


def main(out: str) -> None:
    py = [sys.executable, "-I"]
    runs = []
    folders = [("ran: records 1+2+3, app with module", dict(CASES[19][2], records=CASES[16][2]["records"])),
               ("activated: line in a gzipped log", CASES[13][2]),
               ("28-day log, trimmed 0%", {"logs": {"main.log": "".join(history(1)[0])}})]
    for label, case in folders:
        with tempfile.TemporaryDirectory() as tmp:
            args = build(Path(tmp), case)
            r = trace(py + [str(DETECTOR), *args], tmp)
        r["label"] = label
        runs.append(r)
    base = trace(py + ["-c", "pass"], None)
    canary = trace(py + ["lab/canary.py"], None)
    print(f"{'':34}{'calls':>6}{'net':>5}{'w-open':>7}{'fs-chg':>7}{'exec':>5}  writes to")
    for r in runs + [dict(base, label="baseline: python3 -I -c pass"), dict(canary, label="control: canary.py")]:
        w = ", ".join(f"{k} x{v}" for k, v in r["write_targets"].items()) or "-"
        print(f"{r['label'][:33]:34}{r['syscalls']:>6}{r['network']:>5}{r['open_for_write']:>7}"
              f"{r['fs_change']:>7}{r['execve']:>5}  {w[:28]}")
    for r in runs:
        print(f"  read in fixture: {', '.join(r['fixture_files_read'])[:84]}")
    write(out, {"strace": "6.8 (Ubuntu 24.04 package)", "runs": runs, "baseline": base, "control": canary})
    if not (canary["network"] and canary["open_for_write"] and canary["fs_change"] and canary["execve"] >= 2):
        fail(f"strace missed the canary's own calls: {canary}")
    if any(r["exit"] not in (0, 1) for r in runs) or any(not r["fixture_files_read"] for r in runs):
        fail("a traced detector run failed or read nothing: wrong workload")
    bad = [r for r in runs if r["network"] or r["open_for_write"] or r["fs_change"] or r["execve"] != 1
           or set(r["write_targets"]) - {"stdout/stderr pipe"}]
    print("detector: no network, no file writes, no new processes" if not bad else f"detector did more: {bad}")


if __name__ == "__main__":
    main(sys.argv[1])
