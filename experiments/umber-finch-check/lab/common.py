"""Run the detector as a separate process, the way a user would."""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

DETECTOR = Path("upstream/umber_finch_check.py")
# An empty HOME so the detector's default paths point at nothing, even if an argument were missing.
ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TZ": "UTC", "LANG": "C.UTF-8",
       "HOME": "/tmp/fake-home-empty", "PYTHONDONTWRITEBYTECODE": "1"}


def detect(args: list[str], prefix: list[str] | None = None) -> dict:
    os.makedirs(ENV["HOME"], exist_ok=True)
    cmd = (prefix or []) + [sys.executable, "-I", str(DETECTOR), *args]
    t0 = time.perf_counter()
    r = subprocess.run(cmd, capture_output=True, text=True, env=ENV)
    ms = (time.perf_counter() - t0) * 1000
    result = r.stdout.split("RESULT\n", 1)[-1].strip() if "RESULT\n" in r.stdout else ""
    return {"exit": r.returncode, "result": " ".join(result.split()), "stdout": r.stdout,
            "stderr": r.stderr, "ms": round(ms, 2)}


def stats(xs: list[float]) -> dict:
    return {"n": len(xs), "median": round(statistics.median(xs), 2), "min": round(min(xs), 2),
            "max": round(max(xs), 2)}


def write(path: str, doc: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


def fail(msg: str) -> None:
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(3)
