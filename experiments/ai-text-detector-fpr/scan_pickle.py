"""List what a joblib model file would import and call, without loading it.

A joblib file is a pickle with raw numpy buffers spliced in: the bytes of each
array follow the BUILD opcode of its NumpyArrayWrapper. pickletools stops there,
so this keeps a symbolic stack (names and literals only), works out each
buffer's length from shape and dtype, and jumps over it. Nothing is imported
from the file and nothing in it is called.

    python3 scan_pickle.py model.joblib      # exit 1 if anything is outside ALLOW
"""
import io
import lzma
import math
import pickletools
import sys
from collections import Counter

ALLOW = {
    "sklearn.pipeline.Pipeline", "sklearn.pipeline.FeatureUnion",
    "sklearn.feature_extraction.text.TfidfVectorizer", "sklearn.feature_extraction.text.TfidfTransformer",
    "sklearn.linear_model._logistic.LogisticRegression",
    "joblib.numpy_pickle.NumpyArrayWrapper",
    "numpy.ndarray", "numpy.dtype", "numpy.float64", "numpy.float32",
}
SIZE = {"f4": 4, "f8": 8, "i4": 4, "i8": 8}
PUSH = {"NONE": None, "NEWTRUE": True, "NEWFALSE": False}
MARK = object()


class Ref:
    """A symbolic object: a named global, or something built from one."""
    def __init__(self, kind, name, args=None):
        self.kind, self.name, self.args, self.state = kind, name, args, None


def scan(path):
    raw = open(path, "rb").read()
    buf = io.BytesIO(lzma.decompress(raw) if raw[:6] == b"\xfd7zXZ\x00" else raw)
    stack, memo = [], []
    imports, calls, arrays = Counter(), Counter(), []

    def to_mark():
        i = len(stack) - 1
        while stack[i] is not MARK:
            i -= 1
        items = stack[i + 1:]
        del stack[i:]
        return items

    while True:
        stopped = False
        for op, arg, _ in pickletools.genops(buf):
            n = op.name
            if n in ("PROTO", "FRAME"):
                pass
            elif n == "STOP":
                stopped = True
            elif n in PUSH:
                stack.append(PUSH[n])
            elif n in ("SHORT_BINUNICODE", "BINUNICODE", "BININT", "BININT1", "BININT2", "BINFLOAT", "LONG1",
                       "SHORT_BINBYTES", "BINBYTES"):
                stack.append(arg)
            elif n == "MEMOIZE":
                memo.append(stack[-1])
            elif n in ("BINGET", "LONG_BINGET"):
                stack.append(memo[arg])
            elif n == "MARK":
                stack.append(MARK)
            elif n in ("EMPTY_TUPLE", "EMPTY_LIST", "EMPTY_DICT"):
                stack.append({"EMPTY_TUPLE": (), "EMPTY_LIST": [], "EMPTY_DICT": {}}[n])
            elif n in ("TUPLE1", "TUPLE2", "TUPLE3"):
                k = int(n[-1])
                stack[-k:] = [tuple(stack[-k:])]
            elif n == "TUPLE":
                stack.append(tuple(to_mark()))
            elif n == "APPEND":
                v = stack.pop()
                stack[-1].append(v)
            elif n == "APPENDS":
                v = to_mark()
                stack[-1].extend(v)
            elif n == "SETITEM":
                v, k = stack.pop(), stack.pop()
                stack[-1][k] = v
            elif n == "SETITEMS":
                kv = to_mark()
                stack[-1].update(zip(kv[::2], kv[1::2]))
            elif n == "STACK_GLOBAL":
                attr, mod = stack.pop(), stack.pop()
                imports[f"{mod}.{attr}"] += 1
                stack.append(Ref("global", f"{mod}.{attr}"))
            elif n in ("NEWOBJ", "REDUCE"):
                args, fn = stack.pop(), stack.pop()
                calls[f"{n} {fn.name}"] += 1
                stack.append(Ref("object", fn.name, args))
            elif n == "BUILD":
                state = stack.pop()
                obj = stack[-1]
                obj.state = state
                if obj.name == "joblib.numpy_pickle.NumpyArrayWrapper":
                    arrays.append(skip_array(buf, state))
                    break  # genops must restart after the raw bytes
            else:
                raise SystemExit(f"SCAN FAILED: opcode {n} is not handled, do not load this file")
        if stopped:
            break
    if buf.read(1):
        raise SystemExit("SCAN FAILED: bytes left after STOP")
    return imports, calls, arrays


def skip_array(buf, state):
    """joblib writes: 1 byte padding length, the padding, then the buffer."""
    code = state["dtype"].args[0]
    if code not in SIZE:
        raise SystemExit(f"SCAN FAILED: array dtype {code!r} (object arrays hold a nested pickle)")
    if state.get("numpy_array_alignment_bytes") is not None:
        buf.seek(buf.read(1)[0], 1)
    nbytes = math.prod(state["shape"]) * SIZE[code]
    buf.seek(nbytes, 1)
    return code, state["shape"], nbytes


if __name__ == "__main__":
    imports, calls, arrays = scan(sys.argv[1])
    for name, c in sorted(imports.items()):
        print(f"{'ok ' if name in ALLOW else 'BAD'} import {name} x{c}")
    for name, c in sorted(calls.items()):
        print(f"    {name} x{c}")
    print(f"arrays: {len(arrays)}, {sum(a[2] for a in arrays) / 1e6:.1f} MB of raw numbers skipped")
    bad = sorted(set(imports) - ALLOW)
    print(f"SCAN FAILED: {bad}" if bad else "SCAN OK: only scikit-learn, numpy and joblib names")
    sys.exit(bool(bad))
