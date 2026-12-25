"""Fetch phase (network on, not measured): the five registries' official transfer logs.

Each regional internet registry publishes its cumulative transfer log as one JSON file
(NRO transfer-log format). We download each once into /work/cache/data/ (host
.cache/term/rir-ip-transfer-history/) and record URL, download time (UTC), size and SHA-256
in /work/cache/data/manifest.json. No API, no whois/RDAP, nothing else. A file already on
disk is kept, so a rerun measures the same bytes. Refuses anything over LIMIT bytes.
"""
import hashlib
import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

URLS = {  # the same list as ipstory's src/ipstory/sources.py TRANSFER_URLS
    "arin": "https://ftp.arin.net/pub/stats/arin/transfers/transfers_latest.json",
    "ripencc": "https://ftp.ripe.net/pub/stats/ripencc/transfers/transfers_latest.json",
    "apnic": "https://ftp.apnic.net/stats/apnic/transfers/transfers_latest.json",
    "lacnic": "https://ftp.lacnic.net/pub/stats/lacnic/transfers/transfers_latest.json",
    "afrinic": "https://ftp.afrinic.net/stats/afrinic/transfers/transfers_latest.json",
}
LIMIT = 400_000_000  # per file; the five together were about 130 MB in December 2026
DATA = Path("/work/cache/data")


def get(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": "transfer-log-reader/1"})
    n = 0
    with urllib.request.urlopen(req, timeout=180) as r, tmp.open("wb") as f:
        while chunk := r.read(1 << 20):
            n += len(chunk)
            if n > LIMIT:
                raise SystemExit(f"{url}: over {LIMIT} bytes, stopping")
            f.write(chunk)
    tmp.rename(dest)


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    man_path = DATA / "manifest.json"
    manifest = json.loads(man_path.read_text()) if man_path.exists() else {}
    for rir, url in URLS.items():
        dest = DATA / f"{rir}.json"
        if not dest.exists():
            get(url, dest)
            manifest[rir] = {"url": url, "fetched_utc": datetime.now(UTC).isoformat(timespec="seconds")}
        body = dest.read_bytes()
        doc = json.loads(body.decode("utf-8-sig"))
        manifest[rir].update(bytes=len(body), sha256=hashlib.sha256(body).hexdigest(),
                             production_date=(doc.get("version") or {}).get("production_date"),
                             records=len(doc["transfers"]))
        m = manifest[rir]
        print(f"{rir:8} {m['records']:>7} records {m['bytes'] / 1e6:6.1f} MB sha256 {m['sha256'][:16]}... {m['fetched_utc']}")
    man_path.write_text(json.dumps(manifest, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
