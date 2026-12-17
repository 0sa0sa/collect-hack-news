"""Build the evaluation set from HC3, and set aside every text that was in the detector's own data.

Writes /work/cache/eval/eval.jsonl (with text, stays in the cache) and results/overlap.json (counts).
Prints counts only, never text. Order of eval.jsonl is fixed by the seed.
"""
import hashlib
import json
import random
import re
import sys
import time
import unicodedata
import resource
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, "/work/cache/py")
import pyarrow.parquet as pq

C = Path("/work/cache")
# HC3's copyright table gives a usable licence for these two sources only (ELI5: BSD, as HC3 lists it; Wikipedia: CC BY-SA).
# finance and medicine are listed as "Unknown" and open_qa as a custom licence, so they are not used at all.
SOURCES = {"reddit_eli5", "wiki_csai"}
MIN_W, MAX_W = 50, 380      # trained on 50+ words; up to 380 words predict.py uses a single window
BINS = [(50, 99), (100, 149), (150, 199), (200, 249), (250, 380)]
# Matched cells (source x length bin). Human texts per cell; AI texts are a third of that in every cell, so both
# classes have the same mix of source and length.
CELLS = {"reddit_eli5": [240] * 5, "wiki_csai": [60] * 5}     # 300 human + 100 AI per length bin
WANT = {"human": 1500, "ai": 500}
K, STRIDE = 8, 8            # 8-word runs; the candidate side is sampled every 8 words
SPLITS = {"train": ["train", "mined1", "mined2", "mined3"], "dev": ["dev"], "mining": ["mining"], "golden": ["golden"]}


def words(t):
    """Letters and digits only, so HC3's split tokens ("do n't", " .") compare equal to the original."""
    t = re.sub(r"URL_\d+", " ", unicodedata.normalize("NFKC", t))
    return re.findall(r"[a-z0-9]+", re.sub(r"['’`]", "", re.sub(r"\s+(n['’]t|['’](?:s|ve|ll|re|m|d))\b", r"\1", t.lower())))


def h(ws):
    return hash(" ".join(ws))   # run with PYTHONHASHSEED=0: ties and order must not depend on it


rng = random.Random(20261217)
cands, seen_text = [], set()
raw = Counter()
for line in (C / "hc3/all.jsonl").open():
    r = json.loads(line)
    if r["source"] not in SOURCES:
        continue
    for label, key in (("human", "human_answers"), ("ai", "chatgpt_answers")):
        for j, t in enumerate(r[key]):
            raw[label, r["source"]] += 1
            n = len(t.split())
            w = words(t)
            sig = hashlib.sha256(" ".join(w).encode()).hexdigest()[:16]
            if not (MIN_W <= n <= MAX_W) or sig in seen_text:
                continue
            seen_text.add(sig)
            cands.append({"id": sig, "label": label, "source": r["source"], "n_words": n, "text": t, "_w": w})

t0 = time.time()
human = [c for c in cands if c["label"] == "human"]
exact = {h(c["_w"]): i for i, c in enumerate(human)}
index = defaultdict(list)   # shingle -> candidate numbers
for i, c in enumerate(human):
    c["_s"] = range(0, len(c["_w"]) - K + 1, STRIDE)
    for k in c["_s"]:       # every 8th offset of the candidate, every offset of the pool
        index[h(c["_w"][k:k + K])].append(i)
hits, full, n_pool = {s: defaultdict(set) for s in SPLITS}, {s: set() for s in SPLITS}, Counter()
for split, files in SPLITS.items():
    for f in files:
        for b in pq.ParquetFile(C / f"pool/{f}.parquet").iter_batches(batch_size=2000, columns=["text"]):
            for t in b.column(0).to_pylist():
                n_pool[split] += 1
                w = words(t)
                if (i := exact.get(h(w))) is not None:
                    full[split].add(i)
                for k in range(len(w) - K + 1):
                    for i in index.get(g := h(w[k:k + K]), ()):
                        hits[split][i].add(g)
    print(f"  scanned {split:7s} {n_pool[split]:7,} documents  ({time.time() - t0:.0f} s)", flush=True)

for i, c in enumerate(human):
    near = {s: len(hits[s][i]) / max(1, len(c["_s"])) for s in SPLITS if i in hits[s]}
    same = [s for s in SPLITS if i in full[s]]
    c["overlap"] = ("trained" if "train" in same else "pool" if same else
                    "partial" if near else "none")      # partial: shares any sampled 8-word run
table = {src: dict(Counter(c["overlap"] for c in human if c["source"] == src)) for src in sorted({c["source"] for c in human})}
print(f"HC3 human answers, {MIN_W}-{MAX_W} words: {len(human):,}")
print(f"{'source':12s} {'trained':>8s} {'other split':>12s} {'partial':>8s} {'none':>7s}")
for src, t in table.items():
    print(f"{src:12s} {t.get('trained', 0):8,} {t.get('pool', 0):12,} {t.get('partial', 0):8,} {t.get('none', 0):7,}")

rng.shuffle(cands)
pick = {"human": defaultdict(list), "ai": defaultdict(list)}
for c in cands:
    if c["label"] == "ai" or c["overlap"] == "none":
        b = next(i for i, (a, z) in enumerate(BINS) if a <= c["n_words"] <= z)
        pick[c["label"]][c["source"], b].append(c)
for label in pick:
    for src, quota in CELLS.items():
        for b, q in enumerate(quota):
            q = q if label == "human" else q // 3
            got = pick[label][src, b][:q]
            if len(got) < q:
                sys.exit(f"PREPARE FAILED: {label}/{src}/bin{b} has {len(got)} of {q}")
            for c in got:
                c["paired"] = True
out = C / "eval"
out.mkdir(exist_ok=True)
with (out / "eval.jsonl").open("w") as f:
    for c in cands:
        f.write(json.dumps({k: c[k] for k in ("id", "label", "source", "n_words", "text")}
                           | {"overlap": c.get("overlap", "ai"), "paired": c.get("paired", False)}) + "\n")
n_pair = Counter(c["label"] for c in cands if c.get("paired"))
digest = hashlib.sha256("".join(c["id"] for c in cands if c.get("paired")).encode()).hexdigest()[:16]
Path("results").mkdir(exist_ok=True)
for old in (C / "run").glob("*"):
    old.unlink()
Path("results/overlap.json").write_text(json.dumps(
    {"pool_docs": n_pool, "human": table, "raw": {f"{a}/{b}": v for (a, b), v in sorted(raw.items())},
     "candidates": Counter(c["label"] for c in cands), "paired": n_pair, "paired_digest": digest, "cells": CELLS,
     "bins": BINS, "peak_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024}, indent=1))
if n_pair != WANT:
    sys.exit(f"PREPARE FAILED: {n_pair}")
spaced = {lab: [sum(bool(re.search(r"\w [.,?!](\s|$)", c["text"])) for c in cands if c["label"] == lab and c["source"] == src)
                / sum(c["label"] == lab and c["source"] == src for c in cands) for src in table] for lab in ("human", "ai")}
for lab, v in spaced.items():
    print(f"{lab:5s} texts with a space before punctuation:", ", ".join(f"{s} {100 * x:.0f}%" for s, x in zip(table, v)))
d = json.loads(Path("results/overlap.json").read_text())
Path("results/overlap.json").write_text(json.dumps(d | {"spaced": spaced, "spaced_sources": list(table)}, indent=1))
print(f"matched set: {n_pair['human']:,} human + {n_pair['ai']:,} AI, same mix of source and length, digest {digest}")
print("PREPARE OK")
