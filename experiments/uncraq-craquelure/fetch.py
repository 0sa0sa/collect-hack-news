"""Fetch phase (network on, not measured). Everything listed in sources.json, nothing else:
the Uncraq model (float.onnx + weights.bin) and the page's inference.js from the author's site,
ONNX Runtime Web 1.31.1 from the npm registry, six public-domain paintings from Wikimedia Commons.

Every file is checked against its pinned size and sha256 (paintings also against Commons' sha1)
and lands in /work/cache/ (host .cache/term/uncraq-craquelure/). A wrong checksum stops the run.
`--learn` prints sha256 for entries still pinned as null (used once, on 2026-12-30).
"""
import base64
import hashlib
import json
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

CACHE = Path("/work/cache")
LIMIT = 200_000_000
UA = {"User-Agent": "digest-handson-sandbox/1.0 (python urllib)"}


def get(url: str, dest: Path, size: int) -> bytes:
    if dest.exists() and dest.stat().st_size == size:
        return dest.read_bytes()
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(6):  # Wikimedia answers 429 to bursts: wait as told and retry
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                data = r.read(size + 1)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 5:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 15 * (attempt + 1)
            print(f"429 from {url.split('/')[2]}, waiting {wait} s")
            time.sleep(wait)
    time.sleep(3)
    if len(data) != size:
        raise SystemExit(f"FAIL size {url}: {len(data)} != {size}")
    dest.write_bytes(data)
    return data


def check(name: str, data: bytes, sha256: str | None, learn: bool) -> None:
    got = hashlib.sha256(data).hexdigest()
    if sha256 is None:
        if not learn:
            raise SystemExit(f"FAIL {name}: no pinned sha256")
        print(f"LEARN {name} sha256={got}")
    elif got != sha256:
        raise SystemExit(f"FAIL sha256 {name}: {got} != {sha256}")


def main() -> int:
    learn = "--learn" in sys.argv
    src = json.loads(Path("sources.json").read_text())
    total = sum(f["bytes"] for f in src["model"]["files"]) + sum(p["bytes"] for p in src["paintings"])
    if total > LIMIT:
        raise SystemExit(f"FAIL {total} bytes is over the {LIMIT} byte limit")
    for f in src["model"]["files"]:
        check(f["path"], get(f["url"], CACHE / f["path"], f["bytes"]), f["sha256"], learn)
    o = src["ort_web"]
    tgz = CACHE / o["path"]
    if not tgz.exists():
        tgz.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(o["url"], headers=UA), timeout=180) as r:
            tgz.write_bytes(r.read(LIMIT))
    data = tgz.read_bytes()
    integ = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if integ != o["integrity"]:
        raise SystemExit(f"FAIL npm integrity: {integ}")
    check(o["path"], data, o["sha256"], learn)
    with tarfile.open(tgz) as t:  # only the three named members, read as bytes (no extractall)
        for member, sha in o["extract"].items():
            blob = t.extractfile(member).read()
            check(member, blob, sha, learn)
            out = CACHE / "web/runtime" / Path(member).name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(blob)
    for p in src["paintings"]:
        data = get(p["url"], CACHE / "paintings" / f"{p['key']}.jpg", p["bytes"])
        if hashlib.sha1(data).hexdigest() != p["sha1"]:
            raise SystemExit(f"FAIL sha1 {p['key']} (Commons metadata)")
        check(p["key"], data, p["sha256"], learn)
    print(f"fetched and verified: {len(src['model']['files'])} model/page files, ORT Web 1.31.1, "
          f"{len(src['paintings'])} paintings ({total / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
