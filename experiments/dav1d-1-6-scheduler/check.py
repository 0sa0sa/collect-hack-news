"""Sanity check: fails loudly on a wrong workload or a wrong decode.

    python3 check.py FRAMES OUT.json label=/path/to/dav1d [label=...]

For each clip: the IVF header must say AV01, 1920x1080, FRAMES frames; the decoded
Y4M header must carry the expected bit depth. For every decoder and every thread
count (1, 2, 4, 8): dav1d must report FRAMES/FRAMES frames, and the md5 of the decoded
pictures must equal the md5 of the encoder's own reconstruction. So both versions
are checked against each other and against an independent reference.
"""
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

CLIPS = Path("/work/cache/d/clips")
THREADS = [1, 2, 4, 8]


def fail(msg):
    print(f"SANITY FAIL: {msg}")
    sys.exit(1)


frames = int(sys.argv[1])
out = sys.argv[2]
bins = dict(a.split("=", 1) for a in sys.argv[3:])
report = {"frames": frames, "clips": {}}
for bd in (8, 10):
    clip = CLIPS / f"synth-1080p-{bd}bit.ivf"
    hdr = clip.read_bytes()[:32]
    sig, _, _, fourcc, w, h, _, _, n, _ = struct.unpack("<4sHH4sHHIIII", hdr)
    if sig != b"DKIF" or fourcc != b"AV01" or (w, h) != (1920, 1080) or n != frames:
        fail(f"{clip.name}: header {sig} {fourcc} {w}x{h} {n} frames, want DKIF AV01 1920x1080 {frames}")
    recon = (clip.parent / (clip.name + ".recon.md5")).read_text().strip()
    rows = {}
    for label, exe in bins.items():
        subprocess.run([exe, "-q", "-i", str(clip), "--muxer", "yuv4mpeg2", "-o", "/tmp/first.y4m", "--limit", "1"], check=True)
        with open("/tmp/first.y4m", "rb") as f:
            y4m = f.readline().decode().strip()
        want = "C420p10" if bd == 10 else "C420jpeg"
        if want not in y4m or "W1920 H1080" not in y4m:
            fail(f"{label} {clip.name}: y4m header {y4m!r}, want {want} 1920x1080")
        for t in THREADS:
            r = subprocess.run([exe, "-i", str(clip), "--muxer", "md5", "-o", "/tmp/check.md5", "--threads", str(t)],
                               capture_output=True, text=True)
            done = re.findall(r"Decoded (\d+)/(\d+) frames", r.stderr.replace("\r", "\n"))
            if r.returncode or not done or done[-1] != (str(frames), str(frames)):
                fail(f"{label} {clip.name} threads={t}: exit {r.returncode}, progress {done[-1:] }")
            md5 = Path("/tmp/check.md5").read_text().strip()
            if md5 != recon:
                fail(f"{label} {clip.name} threads={t}: md5 {md5} != encoder recon {recon}")
            rows[f"{label} threads={t}"] = md5
        print(f"{clip.name} ({want}) {label}: "
              f"{frames}/{frames} frames x threads {THREADS}, md5 {md5[:12]} == encoder recon")
    report["clips"][clip.name] = {"bitdepth": bd, "recon_md5": recon, "decoded_md5": rows}
json.dump(report, open(out, "w"), indent=2)
print("SANITY-OK")
