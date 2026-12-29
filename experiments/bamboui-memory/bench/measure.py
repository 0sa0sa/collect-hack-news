"""Launch one app repeatedly on Xvfb + lavapipe and measure it from outside.

    python3 bench/measure.py --name egui --title "egui Random" --runs 10 \
        --out results/egui.json -- /work/cache/build/egui/release/egui_random_bench

Per run (a fresh process each time; run 0 is a warm-up and is not counted):
  - startup: spawn -> window viewable (frame_meter, X11) and the app's own
    FIRST_RENDER_US line
  - after SETTLE s, for SAMPLE s with the 60 Hz animation on:
      CPU   (utime+stime from /proc/<pid>/stat, % of one core)
      RSS   (VmRSS polled every 0.25 s; the max is reported)
      frames presented (XDamage events on the window, frame_meter)
  - at the end: /proc/<pid>/status, smaps_rollup (PSS), and RSS per mapped
    file from smaps, grouped (lavapipe+LLVM / app code / other)
Sanity checks fail the step loudly (exit 1): window found, FIRST_RENDER_US
printed, lavapipe's libvulkan_lvp.so mapped (the Vulkan path, not a GL
fallback), frame rate plausible, process alive, screenshot not blank.
"""
import argparse
import json
import os
import signal
import statistics
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

SETTLE, SAMPLE = 3.0, 20.0
METER = "/work/cache/bin/frame_meter"
ICD = "/work/cache/lvp/lvp_icd.json"
TICK = os.sysconf("SC_CLK_TCK")
# memfd:allocation = lavapipe's "device memory" (buffers, textures, swapchain
# images that a real GPU would mostly keep in VRAM) living in host RAM.
GROUPS = {"lavapipe_llvm": ("libLLVM", "libvulkan_lvp"), "device_memfd": ("/memfd:allocation",),
          "app": ("libbamboo.so", "egui_random_bench", "bamboo_random_bench")}


def fail(msg: str) -> None:
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(1)


def status(pid: int) -> dict:
    out = {}
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        k, _, v = line.partition(":")
        if k in ("VmRSS", "VmHWM", "RssAnon", "RssFile", "RssShmem", "VmSize", "Threads"):
            out[k] = int(v.split()[0])
    return out


def cpu_ticks(pid: int) -> int:
    f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(f[11]) + int(f[12])  # utime, stime


def rollup(pid: int) -> dict:
    out = {}
    for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines()[1:]:
        k, _, v = line.partition(":")
        if k in ("Rss", "Pss", "Pss_Anon", "Pss_File", "Private_Dirty"):
            out[k] = int(v.split()[0])
    return out


def rss_by_file(pid: int) -> dict:
    """Rss (kB) per mapped path; anonymous mappings under '[anon]'."""
    per, cur = {}, None
    for line in Path(f"/proc/{pid}/smaps").read_text().splitlines():
        parts = line.split()
        if parts and "-" in parts[0] and len(parts) >= 5 and ":" in parts[3]:
            cur = parts[5] if len(parts) > 5 else "[anon]"
        elif parts and parts[0] == "Rss:":
            per[cur] = per.get(cur, 0) + int(parts[1])
    return per


def grouped(per: dict) -> dict:
    g = {k: 0 for k in GROUPS} | {"other_files": 0, "anon_heap_stack": 0}
    for path, kb in per.items():
        for name, keys in GROUPS.items():
            if any(k in path for k in keys):
                g[name] += kb
                break
        else:
            g["anon_heap_stack" if path.startswith("[") or path == "[anon]" else "other_files"] += kb
    return g


def ppm_to_png(ppm: Path, png: Path) -> int:
    """Convert the meter's PPM to PNG (stdlib only); return the number of distinct colors."""
    data = ppm.read_bytes()
    head = data.split(b"\n", 3)
    w, h = map(int, head[1].split())
    px = head[3]
    raw = b"".join(b"\x00" + px[y * w * 3:(y + 1) * w * 3] for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    return len({px[i:i + 3] for i in range(0, len(px), 3 * 7)})


def one_run(cmd, title, env, workdir: Path, i: int, shot: Path | None) -> dict:
    meter_json = workdir / f"meter-{i}.json"
    meter = subprocess.Popen([METER, title, str(SETTLE), str(SAMPLE), str(meter_json)] + ([str(shot)] if shot else []),
                             stdout=subprocess.PIPE, text=True, env=env)
    log = open(workdir / f"app-{i}.log", "w")
    t_spawn = time.monotonic()
    app = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    line = meter.stdout.readline()
    if not line.startswith("VISIBLE"):
        app.kill()
        fail(f"run {i}: window *{title}* never became viewable")
    visible_t = float(line.split()[1])
    # Sample window: [visible + SETTLE, visible + SETTLE + SAMPLE]
    t0, t1 = visible_t + SETTLE, visible_t + SETTLE + SAMPLE
    time.sleep(max(0.0, t0 - time.monotonic()))
    c0, w0 = cpu_ticks(app.pid), time.monotonic()
    rss_max = 0
    while time.monotonic() < t1:
        if app.poll() is not None:
            fail(f"run {i}: the app exited during the sample (code {app.returncode})")
        rss_max = max(rss_max, status(app.pid)["VmRSS"])
        time.sleep(0.25)
    c1, w1 = cpu_ticks(app.pid), time.monotonic()
    st, ru, per = status(app.pid), rollup(app.pid), rss_by_file(app.pid)
    meter.wait(timeout=30)
    os.killpg(app.pid, signal.SIGTERM)
    try:
        app.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(app.pid, signal.SIGKILL)
        app.wait()
    log.close()
    if meter.returncode:
        fail(f"run {i}: frame_meter failed ({meter.returncode})")
    first = [l for l in (workdir / f"app-{i}.log").read_text().splitlines() if l.startswith("FIRST_RENDER_US")]
    if not first:
        fail(f"run {i}: the app printed no FIRST_RENDER_US line")
    if not any("libvulkan_lvp" in p for p in per):
        fail(f"run {i}: libvulkan_lvp.so is not mapped: not rendering through Vulkan/lavapipe")
    ev = json.loads(meter_json.read_text())["events"]
    iv = [(b - a) * 1000 for a, b in zip(ev, ev[1:])]
    fps = len(ev) / SAMPLE
    if not 20 <= fps <= 75:
        fail(f"run {i}: {fps:.1f} frames/s presented; expected a 60 Hz animation")
    q = statistics.quantiles(iv, n=100)
    return {
        "run": i,
        "visible_ms": round((visible_t - t_spawn) * 1000, 1),
        "first_render_ms": round(int(first[0].split()[1]) / 1000, 1),
        "cpu_pct": round((c1 - c0) / TICK / (w1 - w0) * 100, 1),
        "rss_max_mib": round(rss_max / 1024, 1),
        "vmhwm_mib": round(st["VmHWM"] / 1024, 1),
        "pss_mib": round(ru["Pss"] / 1024, 1),
        "rss_anon_mib": round(st["RssAnon"] / 1024, 1),
        "rss_file_mib": round(st["RssFile"] / 1024, 1),
        "rss_shmem_mib": round(st["RssShmem"] / 1024, 1),
        "threads": st["Threads"],
        "fps": round(fps, 1),
        "frame_ms_median": round(statistics.median(iv), 2),
        "frame_ms_p99": round(q[98], 2),
        "rss_groups_mib": {k: round(v / 1024, 1) for k, v in grouped(per).items()},
    }


def summary(runs: list[dict]) -> dict:
    keys = [k for k, v in runs[0].items() if isinstance(v, (int, float)) and k != "run"]
    out = {k: {"median": round(statistics.median(r[k] for r in runs), 2), "min": min(r[k] for r in runs),
               "max": max(r[k] for r in runs)} for k in keys}
    for g in runs[0]["rss_groups_mib"]:
        out[f"rss_{g}_mib"] = {"median": round(statistics.median(r["rss_groups_mib"][g] for r in runs), 2),
                               "min": min(r["rss_groups_mib"][g] for r in runs), "max": max(r["rss_groups_mib"][g] for r in runs)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--out", required=True)
    ap.add_argument("--env", action="append", default=[])
    ap.add_argument("cmd", nargs="+")
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(f"/tmp/measure-{a.name}")
    work.mkdir(parents=True, exist_ok=True)
    disp = ":99"
    xvfb = subprocess.Popen(["Xvfb", disp, "-screen", "0", "1280x800x24", "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    env.update(DISPLAY=disp, VK_DRIVER_FILES=ICD, BENCH_ANIM="1")
    for kv in a.env:
        k, _, v = kv.partition("=")
        env[k] = v
    print(f"{a.name}: {a.runs} runs + 1 warm-up, settle {SETTLE:.0f} s, sample {SAMPLE:.0f} s, 60 Hz animation, lavapipe", flush=True)
    print(f"{'run':>4} {'visible':>8} {'1st rnd':>8} {'CPU%':>6} {'RSSmax':>7} {'PSS':>6} {'LLVM+lvp':>8} {'fps':>5} {'p50ms':>6} {'p99ms':>6}", flush=True)
    runs = []
    try:
        for i in range(a.runs + 1):
            shot = out.parent / f"{a.name}-screen.ppm" if i == 1 else None
            r = one_run(a.cmd, a.title, env, work, i, shot)
            tag = "warm" if i == 0 else f"{i:>4}"
            print(f"{tag:>4} {r['visible_ms']:>6.0f}ms {r['first_render_ms']:>6.0f}ms {r['cpu_pct']:>6.1f} "
                  f"{r['rss_max_mib']:>5.1f}Mi {r['pss_mib']:>4.1f}Mi {r['rss_groups_mib']['lavapipe_llvm']:>6.1f}Mi "
                  f"{r['fps']:>5.1f} {r['frame_ms_median']:>6.2f} {r['frame_ms_p99']:>6.2f}", flush=True)
            if i:
                runs.append(r)
    finally:
        xvfb.terminate()
    ppm = out.parent / f"{a.name}-screen.ppm"
    colors = ppm_to_png(ppm, ppm.with_suffix(".png"))
    ppm.unlink()
    if colors < 50:
        fail(f"screenshot has only {colors} distinct colors: the scene was not drawn")
    s = summary(runs)
    out.write_text(json.dumps({"name": a.name, "cmd": a.cmd, "env": a.env, "settle_s": SETTLE, "sample_s": SAMPLE,
                               "screenshot_colors": colors, "summary": s, "runs": runs}, indent=1) + "\n")
    m = lambda k: s[k]["median"]
    print(f"median of {len(runs)}: RSS max {m('rss_max_mib')} MiB (range {s['rss_max_mib']['min']}-{s['rss_max_mib']['max']}), "
          f"PSS {m('pss_mib')} MiB, CPU {m('cpu_pct')}%, {m('fps')} fps, frame p50 {m('frame_ms_median')} ms / p99 {m('frame_ms_p99')} ms, "
          f"first render {m('first_render_ms')} ms", flush=True)
    print("SANITY OK", flush=True)


main()
