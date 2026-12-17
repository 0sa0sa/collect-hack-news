"""Cross-check both sides and write summary.json. Exits 1 if any set ended in different rows."""
import json
import sys
from pathlib import Path
from statistics import median

from common import save

b, a, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
L = lambda p: json.loads(p.read_text())
pb, kb = L(b / "bytes.json"), L(a / "bytes.json")
p100, p10, ks = L(b / "stream-100.json"), L(b / "stream-10.json"), L(a / "stream.json")
for i in range(5):
    finals = {d["sets"][i]["hash_final"] for d in (p100, p10, ks)} | {d["sets"][i]["hash_related"] for d in (p100, p10, ks)}
    byts = {d["sets"][i]["hash"] for d in (pb, kb)}
    if len(finals) != 1 or byts != finals:
        sys.exit(f"set {i + 1}: final rows differ between the clients: {finals} {byts}")
print("final rows identical in all 5 sets: poll 100 ms = poll 10 ms = kyber")
s = {"bytes": {"poll": pb["kb_per_update"], "kyber": kb["kb_per_update"],
               "ratio": pb["kb_per_update"]["median"] / kb["kb_per_update"]["median"]}}
for name, d in (("poll100", p100), ("poll10", p10), ("kyber", ks)):
    s[name] = {"send": d["pooled_send"], "ack": d["pooled_ack"],
               "per_set_median": [x["send"]["median"] for x in d["sets"]], "per_set_p99": [x["send"]["p99"] for x in d["sets"]],
               "write_median": [x["write_ms"]["median"] for x in d["sets"]],
               "reads_related": [x["reads_related"] for x in d["sets"]], "reads_unrelated": [x["reads_unrelated"] for x in d["sets"]],
               "bodies_unrelated": [x["bodies_unrelated"] for x in d["sets"]], "bodies_related": [x["bodies_related"] for x in d["sets"]]}
    print(f"{name:8} send->seen median {s[name]['send']['median']:6.2f}  p99 {s[name]['send']['p99']:6.2f} ms"
          f"   ack->seen median {s[name]['ack']['median']:6.2f}  p99 {s[name]['ack']['p99']:6.2f} ms")
s["kyber"]["server_related"] = [x["server_related"] for x in ks["sets"]]
s["kyber"]["server_unrelated"] = [x["server_unrelated"] for x in ks["sets"]]
print(f"bytes    poll {s['bytes']['poll']['median']:.2f} KB, kyber {s['bytes']['kyber']['median']:.3f} KB per update  ({s['bytes']['ratio']:.0f}x)")
print("1,000 unrelated updates: full runs  poll100", s["poll100"]["reads_unrelated"], " poll10", s["poll10"]["reads_unrelated"],
      " kyber", [x["reruns"] for x in s["kyber"]["server_unrelated"]])
print("kyber, 1,000 matching updates: full runs", [x["reruns"] for x in s["kyber"]["server_related"]],
      " keyed probes", [x["probes"] for x in s["kyber"]["server_related"]],
      " background self-checks", [x["delta_checks"] for x in s["kyber"]["server_related"]])
save(out, s)
print("summary written")
