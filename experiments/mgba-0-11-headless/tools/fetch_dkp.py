"""Pull devkitARM (the toolchain the suite's own docker-build.sh uses) out of
the official devkitpro/devkitarm image on Docker Hub, without a Docker daemon.

The image is pinned by its per-architecture manifest digest (tag 20260610).
Every blob is content-addressed: we hash each download and refuse a mismatch.
Only files under opt/devkitpro/ are extracted; nothing from the image is run here.

    python3 -I fetch_dkp.py <dest>
"""
import hashlib
import io
import json
import platform
import sys
import tarfile
import urllib.request
from pathlib import Path

REPO = "devkitpro/devkitarm"
MANIFEST = {  # devkitpro/devkitarm:20260610
    "aarch64": "sha256:d532dbc32d4ed7412ecf2df2a9710070d0f11a01cc7334e28d102871746533cf",
    "x86_64": "sha256:15b79ce75822c289538d8153da5fa7aafe5e6adc32ad8a575a197beca0f0761b",
}
LAYERS = 2  # the last two layers: devkitpro-pacman base, then gba-dev and friends


def get(url: str, token: str, accept: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    if accept:
        req.add_header("Accept", accept)
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.read()


def check(data: bytes, digest: str) -> None:
    got = "sha256:" + hashlib.sha256(data).hexdigest()
    if got != digest:
        sys.exit(f"digest mismatch: want {digest}, got {got}")


def main(dest: Path) -> None:
    if (dest / "devkitARM/bin/arm-none-eabi-gcc").exists():
        print("devkitARM already extracted:", dest)
        return
    tok = json.loads(urllib.request.urlopen(
        f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{REPO}:pull").read())["token"]
    digest = MANIFEST[platform.machine()]
    raw = get(f"https://registry-1.docker.io/v2/{REPO}/manifests/{digest}", tok,
              "application/vnd.oci.image.manifest.v1+json")
    check(raw, digest)
    manifest = json.loads(raw)
    dest.mkdir(parents=True, exist_ok=True)
    for layer in manifest["layers"][-LAYERS:]:
        print(f"layer {layer['digest'][:19]}… {layer['size'] / 1e6:.0f} MB", flush=True)
        blob = get(f"https://registry-1.docker.io/v2/{REPO}/blobs/{layer['digest']}", tok)
        check(blob, layer["digest"])
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
            keep = []
            for m in tf.getmembers():
                if not m.name.startswith("opt/devkitpro/") or "/.wh." in m.name:
                    continue
                if not (m.isfile() or m.isdir() or m.issym() or m.islnk()):
                    continue
                m.name = m.name[len("opt/devkitpro/"):]
                if m.islnk():
                    m.linkname = m.linkname.removeprefix("opt/devkitpro/")
                keep.append(m)
            for m in keep:
                try:
                    tf.extract(m, dest, filter="data")
                except tarfile.FilterError as e:  # pacman links into the image's /usr: not needed
                    print("  skipped", m.name, "-", type(e).__name__)
    print("devkitARM extracted:", dest)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
