"""Bytes on disk that each engine needs to speak English, as installed here (arm64 Linux).

    python3 -I sizes.py OUT.json ENGINE [ENGINE ...]"""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import C, ESPEAK, ESPEAK_LIB, HERE, LABEL, PIPER_MODEL, write_json  # noqa: E402


def du(p: Path) -> int:
    p = Path(p)
    return p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())


def parts(engine: str) -> dict[str, int]:
    if engine == "kanti":
        strip = Path("/tmp/kanti-stripped")
        subprocess.run(["strip", "-o", str(strip), str(HERE / "bin/kanti")], check=True)
        return {"kanti (CLI, voice and dictionary compiled in, stripped)": du(strip)}
    if engine == "espeak":
        d = ESPEAK_LIB / "espeak-ng-data"
        en = ["phondata", "phonindex", "phontab", "intonations", "en_dict"]
        return {"espeak-ng (CLI)": du(ESPEAK / "bin/espeak-ng"),
                "libespeak-ng.so.1 + libsonic + libpcaudio": sum(du(f) for f in ESPEAK_LIB.glob("lib*.so.*.*")),
                "espeak-ng-data: English files only (" + ", ".join(en) + ", voices/)": sum(du(d / f) for f in en) + du(d / "voices")}
    if engine == "piper":
        py = C / "py"
        return {"voice model en_US-lessac-low.onnx (+ .json)": du(PIPER_MODEL) + du(str(PIPER_MODEL) + ".json"),
                "onnxruntime (Python package)": du(py / "onnxruntime"),
                "numpy (Python package)": du(py / "numpy") + du(py / "numpy.libs"),
                "piper_tts (Python package, with its own espeak-ng data)": du(py / "piper_tts")}
    raise ValueError(engine)


def main(out: str, *engines: str) -> None:
    res = {}
    for e in engines:
        p = parts(e)
        res[e] = {"label": LABEL[e], "parts": p, "total_bytes": sum(p.values())}
        print(f"{LABEL[e]:18s} {sum(p.values()):>12,d} bytes  ({sum(p.values()) / 1e6:.2f} MB)")
        for k, v in p.items():
            print(f"    {v:>12,d}  {k}")
    write_json(out, res)


if __name__ == "__main__":
    main(*sys.argv[1:])
