"""Rates with exact 95% intervals.  python3 report.py bow | compare

Clopper-Pearson, not a bootstrap: with 0 errors every resample also has 0 errors, so a bootstrap interval is 0-0.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import score
from scipy.stats import beta, rankdata

RUN = score.CACHE / "run"
BINS = [(50, 99), (100, 149), (150, 199), (200, 249), (250, 380)]
NAMES = ["0.5", "0.1% setting", "0.01% setting"]


def ci(k, n):
    return (0.0 if k == 0 else 100 * beta.ppf(.025, k, n - k + 1)), (100.0 if k == n else 100 * beta.ppf(.975, k + 1, n - k))


def cell(model, P):
    n = len(P)
    ks = [sum(p >= t for p in P) for t in score.THR[model]]
    return {"n": n, "flagged": ks, "pct": [100 * k / n for k in ks], "ci": [ci(k, n) for k in ks]}


def load(name):
    return {r["id"]: r["p"] for f in sorted(RUN.glob(f"{name}.jsonl")) for r in map(json.loads, f.open())}


def auc(h, a):
    r = rankdata(h + a)
    return float((r[len(h):].sum() - len(a) * (len(a) + 1) / 2) / (len(h) * len(a)))


def show(title, c):
    print(title)
    for name, k, p, (lo, hi) in zip(NAMES, c["flagged"], c["pct"], c["ci"]):
        print(f"  {name:14s} {k:6,} / {c['n']:,}  = {p:6.3f}%   95% CI {lo:.3f}-{hi:.3f}%")


R = {r["id"]: r for r in score.eval_rows()}
raw, bow = load("bow-raw"), load("bow")      # bow, neural: token spacing repaired
H = [i for i, r in R.items() if r["label"] == "human"]
clean = [i for i in H if R[i]["overlap"] == "none"]
out = {"thresholds": score.THR, "bow": {
    "human_raw": cell("bow", [raw[i] for i in clean]),
    "human": cell("bow", [bow[i] for i in clean]),
    "human_raw_by_source": {s: cell("bow", [raw[i] for i in clean if R[i]["source"] == s]) for s in sorted({R[i]["source"] for i in clean})},
    "human_by_overlap": {o: cell("bow", [bow[i] for i in H if R[i]["overlap"] == o]) for o in ("trained", "pool", "partial", "none")},
    "human_by_source": {s: cell("bow", [bow[i] for i in clean if R[i]["source"] == s]) for s in sorted({R[i]["source"] for i in clean})},
    "human_by_length": {f"{a}-{z}": cell("bow", [bow[i] for i in clean if a <= R[i]["n_words"] <= z]) for a, z in BINS},
    "ai_raw": cell("bow", [raw[i] for i in R if R[i]["label"] == "ai"]),
    "ai": cell("bow", [bow[i] for i in R if R[i]["label"] == "ai"])}}
if sys.argv[1] == "bow":
    show("FALSE POSITIVES, HC3 human texts as published", out["bow"]["human_raw"])
    show("FALSE POSITIVES, the same texts with token spacing repaired", out["bow"]["human"])
    show("DETECTED, early ChatGPT answers, spacing repaired the same way", out["bow"]["ai"])
    for title, key in (("as published", "human_raw_by_source"), ("repaired", "human_by_source")):
        print(f"false positives at 0.5, {title}:", ", ".join(f"{s} {c['flagged'][0]}/{c['n']:,}" for s, c in out["bow"][key].items()))
    print("repaired, by words:", ", ".join(f"{b} {c['flagged'][0]}/{c['n']:,}" for b, c in out["bow"]["human_by_length"].items()))
    print("at 0.5 by overlap, repaired:", ", ".join(f"{o} {c['flagged'][0]}/{c['n']:,}" for o, c in out["bow"]["human_by_overlap"].items()))
    Path("results/summary.json").write_text(json.dumps(out, indent=1))
    print("REPORT OK")
    sys.exit()
neural = load("neural-*")
M = [i for i, r in R.items() if r["paired"]]
if set(neural) != set(M) or Counter(R[i]["label"] for i in M) != {"human": 1500, "ai": 500}:
    sys.exit("REPORT FAILED: the two models were not scored on the same matched set")
for m, P in (("bow", bow), ("neural", neural)):
    mh, ma = [i for i in M if R[i]["label"] == "human"], [i for i in M if R[i]["label"] == "ai"]
    d = out.setdefault(m, {})
    d["matched_human"], d["matched_ai"] = cell(m, [P[i] for i in mh]), cell(m, [P[i] for i in ma])
    d["matched_auc"] = auc([P[i] for i in mh], [P[i] for i in ma])
    for key, f in (("source", lambda i: R[i]["source"]), ("length", lambda i: str(min(b for b in (99, 149, 199, 249, 380) if R[i]["n_words"] <= b)))):
        for lab, ids in (("human", mh), ("ai", ma)):
            d[f"matched_{lab}_by_{key}"] = {g: cell(m, [P[i] for i in ids if f(i) == g]) for g in sorted({f(i) for i in ids}, key=lambda x: (len(x), x))}
out["both_ai_flagged"] = sum(bow[i] >= .5 and neural[i] >= .5 for i in M if R[i]["label"] == "ai")
Path("results").mkdir(exist_ok=True)
for f in list(RUN.glob("bench-*.json")) + list(RUN.glob("control-*.json")):
    out[f.stem] = json.loads(f.read_text())
Path("results/summary.json").write_text(json.dumps(out, indent=1))
for lab, title in (("human", "FALSE POSITIVES  same 1,500 human texts"), ("ai", "DETECTED  same 500 early ChatGPT texts")):
    print(title)
    for j, name in enumerate(NAMES):
        print(f"  {name:14s}" + "".join(f" {m}: {d['pct'][j]:5.2f}% ({d['ci'][j][0]:.2f}-{d['ci'][j][1]:.2f})  " for m, d in
                                          (("BoW", out["bow"]["matched_" + lab]), ("BERT", out["neural"]["matched_" + lab]))))
print(f"AUC  BoW {out['bow']['matched_auc']:.4f}   BERT {out['neural']['matched_auc']:.4f}")
print("COMPARE OK")
