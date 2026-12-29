"""Paths, engines and helpers shared by the lab scripts (run with python3 -I, inside the sandbox)."""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

C = Path("/work/cache")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(C / "py"), str(C / "norm")]   # pinned wheels; whisper's text normalizer

KANTI = C / "kanti"
ESPEAK = C / "espeak/usr"
ESPEAK_LIB = ESPEAK / "lib/aarch64-linux-gnu"
PIPER_MODEL = C / "models/piper/en_US-lessac-low.onnx"
WORKLOAD = HERE / "results/workload.txt"
# 50 sentences from Kanti's own test (test/sentences.txt at the pinned commit) + Harvard lists 1-5.
WORKLOAD_SHA = "df19d3bed9a8f76406527c725830e4060701061cf656eb55abc868f347ead8e6"
RATE = {"kanti": 24000, "espeak": 22050, "piper": 16000}
LABEL = {"kanti": "Kanti Tiny", "espeak": "espeak-ng 1.51", "piper": "Piper lessac-low"}


def bench_cmd(engine: str, outdir: str, warm: int = 5) -> tuple[list[str], dict]:
    env = {"PATH": os.environ["PATH"], "HOME": "/tmp/home", "LANG": "C.UTF-8"}
    if engine == "kanti":
        return [str(HERE / "bin/bench_kanti"), str(WORKLOAD), outdir, str(warm)], env
    if engine == "espeak":
        return [str(HERE / "bin/bench_espeak"), str(WORKLOAD), outdir, str(warm)], env | {"ESPEAK_DATA_PARENT": str(ESPEAK_LIB)}
    if engine == "piper":
        return [sys.executable, "-I", str(HERE / "bench_piper.py"), str(WORKLOAD), outdir, str(warm), str(PIPER_MODEL)], env
    raise ValueError(engine)


def lines() -> list[str]:
    return WORKLOAD.read_text().splitlines()


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_wav(path: Path) -> tuple[int, bytes]:
    """(sample rate, 16-bit PCM bytes) of a plain 44-byte-header mono WAV."""
    b = Path(path).read_bytes()
    if b[:4] != b"RIFF" or b[8:16] != b"WAVEfmt ":
        raise ValueError(f"{path}: not a WAV")
    ch, rate, bits = struct.unpack("<HIxxxxxxH", b[22:36])
    if ch != 1 or bits != 16 or b[36:40] != b"data":
        raise ValueError(f"{path}: want mono 16-bit with data at byte 36")
    n = struct.unpack("<I", b[40:44])[0]
    return rate, b[44:44 + n]


def write_json(path, obj) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {path}")
