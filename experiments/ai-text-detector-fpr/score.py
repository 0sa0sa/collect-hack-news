"""Score texts with the released Wizard Boxer detectors (v0.3.1).

    python3 score.py control bow|neural   # the authors' own data: do we get their published numbers?
    python3 score.py bow                  # every usable HC3 text, as published and with token spacing repaired
    python3 score.py neural K/N           # the matched set, part K of N (spacing repaired)

BoW goes through the authors' predict.score_bow. The neural model is mirrored here (predict.score_neural
reloads the weights on every call and uses as many threads as the host has CPUs) and checked against the original.
Writes id + probability to /work/cache/run/ and results/; no text leaves the cache.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path[:0] = ["/work/cache/py", "/work/cache/wb"]
os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="2")
CACHE = Path("/work/cache")
MODELS = CACHE / "models"
TOK = CACHE / "tok/answerdotai/ModernBERT-base"
THR = {m: [json.loads((MODELS / f"v0.3.1/v3_r1_{f}_meta.json").read_text())["thresholds"][k]
           for k in ("thr_0.5", "fpr_0.001", "fpr_0.0001")] for m, f in (("bow", "bow"), ("neural", "ft"))}
# Published counts at those three thresholds (results/eval_v3_r1_bow_full.json at the pinned commit).
PUBLISHED_BOW = {"golden": (105322, [341, 142, 17]), "heldout": (977, [940, 919, 837])}


def eval_rows():
    return [json.loads(x) for x in (CACHE / "eval/eval.jsonl").open()]


def norm(t):
    import predict
    return predict.normalize_text(t, mask_digits=True, collapse_whitespace=True)


def load_neural():
    """The authors' BinaryTextDetector: ModernBERT, mean pooling, one linear output."""
    import torch
    from safetensors import safe_open
    from transformers import AutoConfig, AutoModel, AutoTokenizer
    torch.set_num_threads(2)
    net = torch.nn.ModuleDict({"encoder": AutoModel.from_config(AutoConfig.from_pretrained(TOK)),
                               "head": torch.nn.Linear(768, 1)}).eval()
    own = net.state_dict()
    with safe_open(MODELS / "v0.3.1/v3_r1_ft.safetensors", "pt") as f, torch.no_grad():
        if set(f.keys()) != set(own):
            sys.exit("SCORE FAILED: checkpoint keys do not match the architecture")
        for k in f.keys():
            own[k].copy_(f.get_tensor(k))
    tok = AutoTokenizer.from_pretrained(TOK)

    def run(texts):
        e = tok(texts, padding=True, truncation=True, max_length=512, return_tensors="pt")
        with torch.inference_mode():
            x = net["encoder"](**e).last_hidden_state
            m = e["attention_mask"].unsqueeze(-1).type_as(x)
            return torch.sigmoid(net["head"]((x * m).sum(1) / m.sum(1).clamp(min=1e-6)).squeeze(-1)).tolist()
    return run


def batched(run, texts, show=True):
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    P = [0.0] * len(texts)
    for a in range(0, len(order), 8):
        idx = order[a:a + 8]
        for i, p in zip(idx, run([norm(texts[i]) for i in idx])):
            P[i] = p
        if show and a % 160 == 0:
            print(f"\r  {min(a + 8, len(texts)):4d}/{len(texts)}", end="", flush=True)
    if show:
        print(f"\r  {len(texts):4d}/{len(texts)}")
    return P


def save(name, rows, P):
    if len(P) != len(rows) or not all(0 <= p <= 1 for p in P):
        sys.exit("SCORE FAILED: wrong number of scores, or not probabilities")
    body = "".join(json.dumps({"id": r["id"], "p": round(p, 7)}) + "\n" for r, p in zip(rows, P))
    for d in (CACHE / "run", Path("results")):
        d.mkdir(exist_ok=True)
        (d / f"{name}.jsonl").write_text(body)


def control(model):
    import predict
    import pyarrow.parquet as pq
    read = lambda f: pq.read_table(CACHE / f"pool/{f}.parquet", columns=["text"])["text"].to_pylist()
    out = {}
    if model == "bow":
        step = int(os.environ.get("GOLDEN_STEP", 5))    # 1 = all 105,322 (takes 2 minutes; see notes.md)
        for name, files, step in (("heldout", ["heldout_fresh", "heldout_cont"], 1), ("golden", ["golden"], step)):
            texts = [t for f in files for t in read(f)]
            n, want = PUBLISHED_BOW[name]
            if len(texts) != n:
                sys.exit("CONTROL FAILED: not the published number of texts")
            texts = texts[::step]
            P = []
            for a in range(0, len(texts), 10000):       # one call with everything runs out of 2 GB
                P += predict.score_bow(texts[a:a + 10000], "v3", MODELS)[0]
            got = [sum(p >= t for p in P) for t in THR["bow"]]
            out[name] = {"n": len(texts), "flagged": got, "published_n": n, "published": want}
            print(f"{name:8s} n={len(texts):7,}  flagged {got}  published {want} of {n:,}", flush=True)
            # every text: the counts must match; a sample: within 4 standard errors of the published count
            slack = [2 if step == 1 else 4 * (w / step) ** .5 + 1 for w in want]
            if any(abs(g - w / step) > s for g, w, s in zip(got, want, slack)):
                sys.exit("CONTROL FAILED: the authors' numbers are not reproduced")
    else:
        texts = read("heldout_fresh")[::8]
        run = load_neural()
        P = batched(run, texts)
        os.chdir(CACHE / "tok")     # predict.py names the backbone answerdotai/ModernBERT-base; resolves to this folder
        ref, _ = predict.score_neural(texts[:16], "v3", MODELS, "cpu")
        os.chdir(WS)
        diff = max(abs(a - b) for a, b in zip(P, ref))
        got = [sum(p >= t for p in P) for t in THR["neural"]]
        out = {"heldout_sample": {"n": len(texts), "flagged": got}, "max_diff_vs_original": diff}
        print(f"original code vs this harness, 16 texts: largest difference {diff:.1e}")
        print(f"heldout AI sample n={len(texts)}  flagged {got}  (published rates 98.6% / 98.4% / 97.1%)")
        if diff > 1e-3 or got[0] / len(texts) < 0.94:
            sys.exit("CONTROL FAILED: the harness does not match the original")
    Path("results").mkdir(exist_ok=True)
    for d in (CACHE / "run", Path("results")):
        (d / f"control-{model}.json").write_text(json.dumps(out, indent=1))
    print("CONTROL OK")


def detok(t):
    """Undo HC3's token spacing ("do n't", "word ."), which is on human answers only. Applied to both classes."""
    t = re.sub(r"\s+(n't|'s|'ve|'ll|'re|'m|'d)\b", r"\1", t, flags=re.I)
    return re.sub(r"\(\s+", "(", re.sub(r"\s+([.,!?;:)])", r"\1", t))


def main():
    t0 = time.time()
    if sys.argv[1] == "control":
        (CACHE / "run").mkdir(exist_ok=True)
        return control(sys.argv[2])
    rows = eval_rows()
    if sys.argv[1] == "bow":
        import predict
        for name, f in (("bow-raw", str), ("bow", detok)):
            T = [f(r["text"]) for r in rows]
            save(name, rows, [p for a in range(0, len(T), 10000) for p in predict.score_bow(T[a:a + 10000], "v3", MODELS)[0]])
        n = 2 * len(rows)
    else:
        k, parts = map(int, sys.argv[2].split("/"))
        rows = [r for r in rows if r["paired"]][k - 1::parts]
        save(f"neural-{k}", rows, batched(load_neural(), [detok(r["text"]) for r in rows]))
        n = len(rows)
    print(f"scored {n:,} texts in {time.time() - t0:.0f} s")


WS = Path.cwd()
if __name__ == "__main__":
    main()
