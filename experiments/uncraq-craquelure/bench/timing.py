"""Seconds per 512 x 512 image (4 tiles of 384 x 384) for Uncraq on onnxruntime's CPU provider, with 1 thread
(what the page asks of ONNX Runtime Web: numThreads=1) and 2 threads (the whole sandbox). Model load is not
counted, as in the page's own `seconds`. 1 warm-up + 10 runs per setting, one fresh session per setting."""
import statistics
import sys
import time

import onnxruntime as ort

from common import DATA, dump, index, read, session, tiles, uncraq

RUNS = 10


def main() -> int:
    n = index()[0]["name"]
    img = read(DATA / "cracked" / f"{n}.png")
    res = {"image": n, "size": list(img.shape[:2]), "tiles": tiles(*img.shape[:2]), "onnxruntime": ort.__version__}
    for threads in (1, 2):
        sess = session(threads)
        uncraq(sess, img)
        runs = []
        for _ in range(RUNS):
            t = time.perf_counter()
            uncraq(sess, img)
            runs.append(time.perf_counter() - t)
        res[f"threads_{threads}"] = {"runs": runs, "median": statistics.median(runs), "min": min(runs),
                                     "max": max(runs)}
        print(f"onnxruntime CPU {threads} スレッド: 1 枚 {statistics.median(runs):.2f} 秒（中央値、"
              f"{min(runs):.2f}-{max(runs):.2f}、{RUNS} 回）")
    dump(DATA.parent / sys.argv[1] / "timing.json", res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
