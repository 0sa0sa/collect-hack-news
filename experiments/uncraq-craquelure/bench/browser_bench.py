"""The page's own path in a browser: headless Chromium (Playwright) runs the page's inference.js unchanged
(checked by sha256) with ONNX Runtime Web 1.31.1 on WebAssembly, 1 thread, served from 127.0.0.1 inside the
sandbox (--network none). Same 512 x 512 crop as timing.py; 1 warm-up + 10 runs, each a fresh worker as on the
page. The first run's pixels are compared with the Python port (common.uncraq) on the same crop: if they differ
by more than a few levels the port, and so every number in uncraq_eval.py, would be suspect, and the step fails."""
import base64
import functools
import http.server
import os
import shutil
import statistics
import sys
import threading
from pathlib import Path

import numpy as np

from common import CACHE, DATA, dump, index, read, session, sha256, uncraq

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/ms-playwright")  # the step environment drops it
from playwright.sync_api import sync_playwright  # noqa: E402

RUNS = int(os.environ.get("RUNS", 10))
WEB = Path("/tmp/uncraq-web")
INFERENCE_JS = "bd2937a1cb142cff2cefeb1b5fcdfad6e38e2f9302840e3560ca2b9ec40b567c"


def stage(img: Path) -> None:
    shutil.rmtree(WEB, ignore_errors=True)
    shutil.copytree(Path(__file__).resolve().parent.parent / "web", WEB)
    if sha256(CACHE / "web/inference.js") != INFERENCE_JS:
        raise SystemExit("FAIL: inference.js is not the page's")
    shutil.copy(CACHE / "web/inference.js", WEB / "inference.js")
    shutil.copytree(CACHE / "web/runtime", WEB / "runtime")
    (WEB / "model").mkdir()
    for f in ("float.onnx", "weights.bin"):
        os.symlink(CACHE / "model" / f, WEB / "model" / f)
    shutil.copy(img, WEB / "input.png")


class Quiet(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm"}

    def log_message(self, *a):
        pass


def main() -> int:
    n = index()[0]["name"]
    src = DATA / "cracked" / f"{n}.png"
    stage(src)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(WEB)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    runs, first = [], None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on("console", lambda m: m.type == "error" and print("console:", m.text))
        page.goto(url + "index.html")
        page.wait_for_function("window.harnessReady === true")
        for i in range(RUNS + 1):
            r = page.evaluate("([u, px]) => window.runOnce(u, px)", [url + "input.png", i == 0])
            if r["backend"] != "WebAssembly":
                raise SystemExit(f"FAIL: ran on {r['backend']}, not WebAssembly")
            if i == 0:
                first = r
            else:
                runs.append(r)
            print(f"  run {i}{' (warm-up)' if i == 0 else ''}: tiles {r['seconds']:.2f} s, with model load "
                  f"{r['wall']:.2f} s")
        version = browser.version
        browser.close()
    httpd.shutdown()
    rgba = np.frombuffer(base64.b64decode(first["pixels"]), np.uint8).reshape(first["height"], first["width"], 4)
    ours = uncraq(session(1), read(src))
    diff = np.abs(rgba[..., :3].astype(np.int16) - ours)
    print(f"browser vs Python port, same crop: max {int(diff.max())} levels, mean {diff.mean():.4f}, "
          f"{100 * float((diff > 1).mean()):.3f} % of values differ by more than 1")
    if diff.max() > 8 or diff.mean() > 0.5:
        raise SystemExit("FAIL: the browser and the Python port disagree")
    sec = [r["seconds"] for r in runs]
    wall = [r["wall"] for r in runs]
    print(f"Chromium {version} WebAssembly 1 スレッド: 1 枚 {statistics.median(sec):.2f} 秒（中央値、"
          f"{min(sec):.2f}-{max(sec):.2f}、{RUNS} 回）、モデル読み込み込み {statistics.median(wall):.2f} 秒")
    dump(DATA.parent / sys.argv[1] / "browser.json",
         {"image": n, "chromium": version, "backend": "WebAssembly", "num_threads": 1, "ort_web": "1.31.1",
          "seconds": {"runs": sec, "median": statistics.median(sec), "min": min(sec), "max": max(sec)},
          "wall_with_load": {"runs": wall, "median": statistics.median(wall), "min": min(wall), "max": max(wall)},
          "warmup": {"seconds": first["seconds"], "wall": first["wall"]},
          "vs_python": {"max": int(diff.max()), "mean": float(diff.mean()), "pct_gt1": 100 * float((diff > 1).mean())}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
