"""The two readers, called the way an application usually calls them (library defaults).

read(name, img, payload) -> 1 exact payload, 0 nothing found, -1 a different payload (misread).
"""
from __future__ import annotations

import ctypes
import importlib.metadata as md

import numpy as np
import pyzbar.zbar_library as _zl
import zxingcpp

# libzbar is unpacked from the Ubuntu package into the cache (fetch.sh), not installed system-wide:
# load it by path instead of pyzbar's find_library('zbar').
ZBAR = "/work/cache/zbar/root/usr/lib/aarch64-linux-gnu/libzbar.so.0"
_lib = ctypes.cdll.LoadLibrary(ZBAR)
_zl.load = lambda: (_lib, [])
from pyzbar import pyzbar  # noqa: E402

NAMES = ["zbar", "zxing"]


def zbar_version() -> str:
    lib = _lib
    major, minor, patch = ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint()
    lib.zbar_version(ctypes.byref(major), ctypes.byref(minor), ctypes.byref(patch))
    return f"{major.value}.{minor.value}.{patch.value}"


def versions() -> dict[str, str]:
    return {"zbar (libzbar0t64 0.23.93-4build3)": zbar_version(), "pyzbar": md.version("pyzbar"),
            "zxing-cpp": md.version("zxing-cpp"), "segno": md.version("segno"), "numpy": np.__version__}


def raw(name: str, img: np.ndarray) -> list[bytes]:
    if name == "zbar":
        h, w = img.shape
        return [s.data for s in pyzbar.decode((img.tobytes(), w, h), symbols=[pyzbar.ZBarSymbol.QRCODE])]
    return [b.bytes for b in zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.QRCode)]


def read(name: str, img: np.ndarray, payload: bytes) -> int:
    got = raw(name, img)
    if not got:
        return 0
    return 1 if payload in got else -1
