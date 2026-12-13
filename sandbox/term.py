"""Run an experiment's steps.toml in a pty and record what the terminal showed.

    python /opt/sandbox/term.py fetch   # [fetch] commands, network allowed
    python /opt/sandbox/term.py run     # every side's steps, run with --network none

The experiment is mounted read-only at /work/exp; each side gets a fresh copy
of it at /tmp/ws-<side> and a fresh Go build cache (copied from the image's
prebuilt std). /work/cache (host .cache/term/<slug>/) keeps fetched Cargo and
Go modules between the two phases. Output: /work/out/run.json, whose shape is
digest.term.Run (see src/digest/term.py), plus each side's artifacts under
/work/out/<side>/.
"""
import codecs
import fcntl
import glob
import json
import os
import platform
import pty
import re
import select
import shutil
import struct
import subprocess
import sys
import termios
import time
import tomllib
from pathlib import Path

EXP, OUT, CACHE = Path("/work/exp"), Path("/work/out"), Path("/work/cache")
COLS, ROWS = 96, 30
TIMEOUT = 600
LANG = {".go": "go", ".rs": "rust", ".py": "python", ".sh": "bash", ".toml": "toml", ".json": "json", ".js": "javascript"}


def env(side_gocache: str | None = None, offline: bool = True) -> dict:
    e = {k: os.environ[k] for k in ("PATH", "RUSTUP_HOME", "GOTOOLCHAIN", "GOFLAGS") if k in os.environ}
    e.update(HOME="/tmp/home", TERM="xterm-256color", COLORTERM="truecolor", LANG="C.UTF-8",
             COLUMNS=str(COLS), LINES=str(ROWS), CARGO_HOME=str(CACHE / "cargo"),
             GOPATH=str(CACHE / "go"), GOMODCACHE=str(CACHE / "go/pkg/mod"),
             CARGO_TERM_COLOR="always", CLICOLOR_FORCE="1")
    if side_gocache:
        e["GOCACHE"] = side_gocache
    if offline:
        e.update(CARGO_NET_OFFLINE="true", GOPROXY="off")
    return e


def run_pty(cmd: str, cwd: Path, environ: dict) -> tuple[list[dict], int, float]:
    """Run `bash -c cmd` on a pty; return output chunks {t, stream, data},
    the exit code and the wall time. stdout and stderr share the pty, so
    their interleaving and colors are what a terminal would show."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    t0 = time.monotonic()
    proc = subprocess.Popen(["bash", "-c", cmd], cwd=cwd, env=environ, stdin=slave, stdout=slave, stderr=slave,
                            start_new_session=True, close_fds=True)
    os.close(slave)
    dec = codecs.getincrementaldecoder("utf-8")("replace")
    chunks = []
    while True:
        if time.monotonic() - t0 > TIMEOUT:
            proc.kill()
        ready, _, _ = select.select([master], [], [], 0.05)
        if ready:
            try:
                data = os.read(master, 65536)
            except OSError:  # EIO: every writer closed
                data = b""
            if not data:
                break
            text = dec.decode(data)
            if text:
                chunks.append({"t": round(time.monotonic() - t0, 3), "stream": "o", "data": text})
        elif proc.poll() is not None:
            break  # exited and nothing left to read (a background child may still hold the pty)
    os.close(master)
    code = proc.wait()
    return chunks, code, round(time.monotonic() - t0, 3)


ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][A-Z0-9]")


def plain(chunks: list[dict]) -> str:
    """Terminal output without escapes; a carriage return rewrites the line."""
    text = ANSI.sub("", "".join(c["data"] for c in chunks)).replace("\r\n", "\n")
    return "\n".join(line.rsplit("\r", 1)[-1] for line in text.split("\n"))


def show_file(ws: Path, spec: str) -> dict:
    """`path` or `path#L10-L40` (1-based, inclusive)."""
    path, _, rng = spec.partition("#")
    lines = (ws / path).read_text().splitlines()
    start, end = 1, len(lines)
    if m := re.fullmatch(r"L(\d+)(?:-L(\d+))?", rng):
        start = int(m.group(1))
        end = int(m.group(2) or start)
    return {"path": path, "lang": LANG.get(Path(path).suffix, ""), "start": start, "end": end,
            "text": "\n".join(lines[start - 1:end]) + "\n"}


def versions() -> dict:
    def first(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, env=env()).stdout.strip().splitlines()[0]
        except (OSError, IndexError):
            return ""
    return {"go": first(["go", "version"]), "rustc": first(["rustc", "--version"]),
            "cargo": first(["cargo", "--version"]), "python": platform.python_version(), "arch": platform.machine()}


def fetch(spec: dict) -> int:
    ws = Path("/tmp/ws-fetch")
    shutil.copytree(EXP, ws)
    for cmd in spec.get("fetch", {}).get("cmd", []):
        print(f"$ {cmd}", flush=True)
        code = subprocess.run(["bash", "-c", cmd], cwd=ws, env=env(offline=False)).returncode
        if code:
            return code
    return 0


def run(spec: dict) -> int:
    sides, failed = [], 0
    for side in spec["side"]:
        name = side["name"]
        ws = Path(f"/tmp/ws-{name}")
        shutil.copytree(EXP, ws)
        gocache = f"/tmp/gocache-{name}"
        if Path("/opt/gocache").exists():
            shutil.copytree("/opt/gocache", gocache)
        steps = []
        for i, step in enumerate(side["step"], 1):
            cwd = ws / step.get("dir", side.get("dir", "."))
            print(f"[{name} {i}] $ {step['cmd']}", flush=True)
            chunks, code, wall = run_pty(step["cmd"], cwd, env(gocache))
            out = plain(chunks)
            want = step.get("exit", 0)
            ok = code == want and (step.get("expect") is None or step["expect"] in out)
            failed += not ok
            print(out.rstrip() + f"\n[exit {code}, {wall:.2f} s{'' if ok else ', NOT AS EXPECTED'}]", flush=True)
            steps.append({"id": f"{name}-{i}", "title": step["title"], "cmd": step["cmd"],
                          "cwd": str(cwd.relative_to(ws)), "exit": code, "expected_exit": want,
                          "expect": step.get("expect"), "ok": ok, "wall_s": wall, "cast": chunks, "output": out})
        files = [show_file(ws, s) for s in side.get("show", [])]
        artifacts = []
        for pattern in side.get("artifacts", []):
            for src in sorted(glob.glob(str(ws / pattern))):
                rel = Path(src).relative_to(ws)
                (OUT / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, OUT / rel)
                artifacts.append(str(rel))
        sides.append({"name": name, "title": side.get("title", name), "dir": side.get("dir", "."),
                      "steps": steps, "files": files, "artifacts": artifacts})
    doc = {"title": spec.get("title", ""), "versions": versions(), "cols": COLS, "rows": ROWS, "sides": sides}
    (OUT / "run.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    return 1 if failed else 0


def main() -> int:
    spec = tomllib.loads((EXP / "steps.toml").read_text())
    return fetch(spec) if sys.argv[1] == "fetch" else run(spec)


sys.exit(main())
