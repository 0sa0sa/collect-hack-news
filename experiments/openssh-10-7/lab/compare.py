"""Before vs After side by side: python3 lab/compare.py <before-dir> <after-dir>.
Writes <after-dir>/summary.json (the numbers the post and charts use) and exits 1
if a result file is missing or contradicts the setup."""
import json
import sys
from pathlib import Path


def fail(msg: str) -> None:
    print(f"SANITY FAIL: {msg}")
    sys.exit(1)


def load(d: Path, name: str) -> dict:
    p = d / f"{name}.json"
    if not p.exists():
        fail(f"missing {p}")
    return json.loads(p.read_text())


def main() -> None:
    b, a = Path(sys.argv[1]), Path(sys.argv[2])
    out = {}
    db, da = load(b, "defaults"), load(a, "defaults")
    out["defaults"] = {"before": db["bare_keygen"], "after": da["bare_keygen"],
                       "nonpq_kex_first": [db["kex_nonpq_order"][0], da["kex_nonpq_order"][0]],
                       "hostkey_first": [db["hostkey_order_plain"][0], da["hostkey_order_plain"][0]]}
    print(f"bare ssh-keygen: {db['bare_keygen']['type']} -> {da['bare_keygen']['type']}")

    kb, ka = load(b, "keybench"), load(a, "keybench")
    if "mldsa87-p384" in kb["types"] or "mldsa87-p384" not in ka["types"]:
        fail("ssh-mldsa87-p384 should be in 10.7p1 only")
    out["keybench"] = {}
    print(f"{'type':16} {'keygen ms b/a':>15} {'sign ms b/a':>13} {'sign/op ms b/a':>15} {'verify ms b/a':>15} {'pub B':>6} {'sig B':>6}")
    for t in ka["types"]:
        x, y = kb["types"].get(t), ka["types"][t]
        row = {"after": {k: y[k] for k in ("pub_blob_bytes", "sig_bytes", "sign_per_op_ms")} |
               {k: y[k]["median"] for k in ("keygen_ms", "sign_ms", "verify_ms", "loadkey_ms")}}
        if x:
            row["before"] = {k: x[k] for k in ("pub_blob_bytes", "sig_bytes", "sign_per_op_ms")} | \
                            {k: x[k]["median"] for k in ("keygen_ms", "sign_ms", "verify_ms", "loadkey_ms")}
            # ECDSA signatures are two mpints, so their length varies by a byte or two from one signature to the next
            if x["pub_blob_bytes"] != y["pub_blob_bytes"] or abs(x["sig_bytes"] - y["sig_bytes"]) > 2:
                fail(f"{t}: key or signature size differs between versions")
        out["keybench"][t] = row
        f = lambda k: (f"{row['before'][k]:.2f}" if x else "-") + f"/{row['after'][k]:.2f}"
        print(f"{t:16} {f('keygen_ms'):>15} {f('sign_ms'):>13} {f('sign_per_op_ms'):>15} {f('verify_ms'):>15}"
              f" {y['pub_blob_bytes']:6d} {y['sig_bytes']:6d}")

    hb, ha = load(b, "handshake"), load(a, "handshake")
    pick = lambda h: {c["name"]: c for c in h["conditions"]}
    pb, pa = pick(hb), pick(ha)
    out["handshake"] = {}
    print("handshake + echo, median ms (before / after), negotiated host key")
    for name in pa:
        x, y = pb.get(name), pa[name]
        out["handshake"][name] = {"before": x and {"median": x["summary"]["median"], "min": x["summary"]["min"],
                                                   "max": x["summary"]["max"], "negotiated": x["negotiated"]},
                                  "after": {"median": y["summary"]["median"], "min": y["summary"]["min"],
                                            "max": y["summary"]["max"], "negotiated": y["negotiated"]}}
        print(f"  {name:16} {(str(x['summary']['median']) if x else '-'):>8} / {y['summary']['median']:<8}"
              f" {(x['negotiated']['hostkey'] if x else '-')} / {y['negotiated']['hostkey']}"
              f"  kex {(x['negotiated']['kex'] if x else '-')} / {y['negotiated']['kex']}")

    cr = load(a, "cross")
    out["cross"] = {p["name"]: {"median": p["summary"]["median"], "min": p["summary"]["min"], "max": p["summary"]["max"],
                                "negotiated": p["negotiated"]} for p in cr["pairs"]}
    aa = out["cross"]["10.6p2->10.6p2"]["median"] - pb["default"]["summary"]["median"]
    out["control_aa_handshake_ms"] = round(aa, 3)
    print(f"A/A control: 10.6p2->10.6p2 default, before step {pb['default']['summary']['median']} vs cross step "
          f"{out['cross']['10.6p2->10.6p2']['median']} ms (diff {aa:+.2f})")

    bb, ba = load(b, "bulk"), load(a, "bulk")
    out["bulk"] = {"before_step": bb["pairs"][0]["summary_mib_s"], **{p["name"]: p["summary_mib_s"] for p in ba["pairs"]}}
    print("bulk MiB/s median: " + ", ".join(f"{k} {v['median']:.0f}" for k, v in out["bulk"].items()))

    gb, ga = load(b, "glob"), load(a, "glob")
    out["glob"] = []
    for x, y in zip(gb["cases"], ga["cases"]):
        if x["dest"] != y["dest"]:
            fail("glob cases differ")
        out["glob"].append({"dest": x["dest"], "before": {k: x[k] for k in ("exit", "stdout", "stderr", "server_saw_connection")},
                            "after": {k: y[k] for k in ("exit", "stdout", "stderr", "server_saw_connection")}})
    if gb["cases"][0]["stdout"] != "glob-ok" or ga["cases"][0]["stdout"] != "glob-ok":
        fail("control 'ssh lab0' must work in both versions")
    out["controlpath_C"] = [gb["controlpath_C"], ga["controlpath_C"]]
    print("glob in command-line name, ran on server (before / after): " +
          ", ".join(f"{g['dest']} {g['before']['stdout'] == 'glob-ok'}/{g['after']['stdout'] == 'glob-ok'}" for g in out["glob"]))
    print(f"%C for the same host/port/user: {gb['controlpath_C'][:12]}... / {ga['controlpath_C'][:12]}..."
          f" ({'differ' if gb['controlpath_C'] != ga['controlpath_C'] else 'SAME'})")

    ks = load(a, "keyscan")
    out["keyscan_json_objects"] = [len(load(b, "keyscan")["objects"]), len(ks["objects"])]
    (a / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"summary written: {a / 'summary.json'}")


if __name__ == "__main__":
    main()
