"""Asked after seeing the results; reads the recorded scores, scores nothing.

    python3 posthoc.py <cache dir> <results dir>      # writes <results dir>/posthoc.json

How many ChatGPT texts would each model find if its threshold were chosen on these very 1,500 human texts to
allow 1% false positives? Chosen and measured on the same texts, so it is an optimistic number.
And where do the BERT scores lie: counts per score range, and medians.
"""
import json
import sys
from pathlib import Path

cache, res = Path(sys.argv[1]), Path(sys.argv[2])
R = {}
for line in (cache / "eval/eval.jsonl").open():
    r = json.loads(line)
    r.pop("text")
    R[r["id"]] = r
read = lambda *names: {r["id"]: r["p"] for n in names for r in map(json.loads, (res / f"{n}.jsonl").open())}
bow, neural = read("bow"), read("neural-1", "neural-2")
out = {"at_1pct_fpr": {}}
for name, S in (("bow", bow), ("neural", neural)):
    h = sorted((S[i] for i, r in R.items() if r["paired"] and r["label"] == "human"), reverse=True)
    ai = [S[i] for i, r in R.items() if r["paired"] and r["label"] == "ai"]
    thr = h[15]         # 15 of 1,500 human texts score above it
    out["at_1pct_fpr"][name] = {"threshold": thr, "fp": sum(p > thr for p in h), "found": sum(p > thr for p in ai), "n_ai": len(ai)}
edges = [0, .001, .01, .1, .5, 1.0001]
for lab in ("human", "ai"):
    P = sorted(neural[i] for i, r in R.items() if r["paired"] and r["label"] == lab)
    out[f"neural_scores_{lab}"] = {"n": len(P), "median": (P[len(P) // 2 - 1] + P[len(P) // 2]) / 2,
                                   "ranges": {f"{a}-{min(z, 1)}": sum(a <= p < z for p in P) for a, z in zip(edges, edges[1:])}}
(res / "posthoc.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out))
