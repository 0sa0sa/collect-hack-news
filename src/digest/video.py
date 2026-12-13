"""Render a Script to a narrated MP4: VOICEVOX speech, subtitle frames, ffmpeg.

Per line: one wav (cached by hash) and one 1280x720 frame (scene visual +
subtitle bar + heading + credit), screenshotted by the sandbox image with no
network. Demo scenes cut the sandbox recording between two timeline marks and
overlay transparent subtitle frames; the clip freezes on its last frame when
the narration runs longer. Output: content/media/<slug>-<kind>.mp4 + .jpg.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import shutil
import subprocess
import urllib.parse
import urllib.request
import wave
from pathlib import Path

from digest.script import Scene, Script, load_marks, load_script

log = logging.getLogger("digest")

VOICEVOX = "http://127.0.0.1:50021"
SPEAKER = 3  # ずんだもん ノーマル
SPEED = 1.1
CREDIT = "VOICEVOX:ずんだもん"
PAD = 0.35  # silence after each line, seconds
W, H, BAR = 1280, 720, 130
VIEW_H = H - BAR
REC_W = round(VIEW_H * 1280 / 800) // 2 * 2  # recording is 1280x800
IMAGE = "digest-sandbox"
ENCODE = ["-c:v", "libx264", "-preset", "medium", "-crf", "26", "-pix_fmt", "yuv420p", "-r", "30",
          "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "1"]

CSS = f"""
* {{ box-sizing: border-box; margin: 0; }}
html, body {{ width: {W}px; height: {H}px; overflow: hidden; font-family: "Noto Sans CJK JP", sans-serif; }}
body {{ background: #e2e8f0; }}
body.overlay {{ background: transparent; }}
.view {{ position: absolute; inset: 0 0 {BAR}px 0; display: flex; align-items: center; justify-content: center; }}
.view svg {{ width: 100%; height: 100%; }}
.title {{ text-align: center; color: #0f172a; padding: 0 80px; }}
.title small {{ display: block; font-size: 28px; color: #2563eb; font-weight: 700; margin-bottom: 24px; }}
.title h1 {{ font-size: 52px; line-height: 1.35; font-weight: 800; }}
.bar {{ position: absolute; left: 0; right: 0; bottom: 0; height: {BAR}px; background: rgba(15,23,42,.94);
        color: #fff; padding: 10px 40px 0; }}
.meta {{ display: flex; justify-content: space-between; font-size: 18px; color: #94a3b8; height: 26px; }}
.sub {{ height: 92px; display: flex; align-items: center; justify-content: center; text-align: center;
        font-size: 33px; line-height: 1.32; font-weight: 700; letter-spacing: .02em; }}
"""


def tts(text: str, cache: Path) -> Path:
    key = hashlib.sha256(f"{SPEAKER}|{SPEED}|{text}".encode()).hexdigest()[:24]
    out = cache / f"{key}.wav"
    if out.exists():
        return out
    q = urllib.parse.urlencode({"text": text, "speaker": SPEAKER})
    with urllib.request.urlopen(urllib.request.Request(f"{VOICEVOX}/audio_query?{q}", method="POST"), timeout=60) as r:
        query = json.load(r)
    query["speedScale"] = SPEED
    req = urllib.request.Request(f"{VOICEVOX}/synthesis?speaker={SPEAKER}", data=json.dumps(query).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    cache.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.rename(out)
    return out


def join_wavs(wavs: list[Path], out: Path, pad: float = PAD) -> list[float]:
    """Concatenate wavs, each followed by `pad` s of silence. Returns the
    duration of each line including its pad."""
    durs = []
    with wave.open(str(out), "wb") as dst:
        for i, p in enumerate(wavs):
            with wave.open(str(p), "rb") as src:
                if i == 0:
                    dst.setparams(src.getparams())
                rate, width, ch = src.getframerate(), src.getsampwidth(), src.getnchannels()
                frames = src.readframes(src.getnframes())
            silence = b"\0" * (int(rate * pad) * width * ch)
            dst.writeframes(frames + silence)
            durs.append((len(frames) + len(silence)) / (rate * width * ch))
    return durs


def frame_html(scene: Scene, line: str, title: str, overlay: bool) -> str:
    if overlay:
        view = ""
    elif scene.kind == "diagram":
        view = f'<div class="view">{scene.svg}</div>'
    else:
        view = f'<div class="view"><div class="title"><small>{html.escape(scene.heading)}</small><h1>{html.escape(title)}</h1></div></div>'
    return (f'<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><style>{CSS}</style></head>'
            f'<body class="{"overlay" if overlay else ""}">{view}<div class="bar"><div class="meta">'
            f'<span>{html.escape(scene.heading)}</span><span>{CREDIT}</span></div>'
            f'<div class="sub">{html.escape(line)}</div></div></body></html>')


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


# Screencast frames show a new page 0.08-0.18 s before its mark (measured on
# three navigations), so a clip stops this long before the next mark to keep
# the next state out of its last, frozen frame.
MARK_LEAD = 0.3


def probe_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def screenshot_frames(root: Path, frames: Path) -> None:
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(root / "sandbox")], check=True, stdout=subprocess.DEVNULL)
    frames.chmod(0o777)
    subprocess.run(["docker", "run", "--rm", "--network", "none", "--cap-drop=ALL", "--security-opt", "no-new-privileges",
                    "--env", "HOME=/tmp/home", "-v", f"{frames}:/work/frames", "--entrypoint", "python", IMAGE,
                    "/opt/sandbox/frames.py"], check=True)


def still_scene(frames: list[Path], durs: list[float], audio: Path, out: Path) -> None:
    lst = out.with_suffix(".txt")
    body = "".join(f"file '{f}'\nduration {d:.3f}\n" for f, d in zip(frames, durs)) + f"file '{frames[-1]}'\n"
    lst.write_text(body)
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio), "-vf", f"fps=30,scale={W}:{H}",
           *ENCODE, "-t", f"{sum(durs):.3f}", str(out))


def demo_scene(rec: Path, start: float, end: float, overlays: list[Path], durs: list[float], audio: Path, out: Path) -> float:
    clip = max(end - start, 0.1)
    total = max(clip, sum(durs))
    inputs = ["-ss", f"{start:.3f}", "-t", f"{clip:.3f}", "-i", str(rec), "-i", str(audio)]
    for o in overlays:
        inputs += ["-i", str(o)]
    x = (W - REC_W) // 2
    chain = [f"[0:v]fps=30,scale={REC_W}:{VIEW_H},pad={W}:{H}:{x}:0:color=0x0f172a,"
             f"tpad=stop_mode=clone:stop_duration={total - clip + 0.2:.3f}[v0]"]
    t = 0.0
    for i, d in enumerate(durs):
        chain.append(f"[v{i}][{i + 2}:v]overlay=0:0:enable='between(t,{t:.3f},{t + d:.3f})'[v{i + 1}]")
        t += d
    ffmpeg(*inputs, "-filter_complex", ";".join(chain), "-map", f"[v{len(durs)}]", "-map", "1:a",
           "-af", "apad", *ENCODE, "-t", f"{total:.3f}", str(out))
    return total


def render(root: Path, slug: str, kind: str) -> Path:
    script: Script = load_script(root, slug, kind)
    marks = {m["id"]: m["t"] for m in load_marks(root, slug)}
    rec = root / "sandbox/out" / slug / "recording.mp4"
    if any(s.kind == "demo" for s in script.scenes) and not rec.exists():
        raise FileNotFoundError(f"{rec.relative_to(root)} missing: run sandbox/run.sh experiments/{slug}")
    work = root / ".cache/video" / f"{slug}-{kind}"
    shutil.rmtree(work, ignore_errors=True)
    frames = work / "frames"
    frames.mkdir(parents=True)
    voice = root / ".cache/voicevox"

    plan = []  # (scene, wavs, frame paths)
    for si, scene in enumerate(script.scenes):
        overlay = scene.kind == "demo"
        paths = []
        for li, line in enumerate(scene.lines):
            name = f"{si:02d}-{li:02d}" + (".overlay" if overlay else "")
            (frames / f"{name}.html").write_text(frame_html(scene, line, script.title, overlay))
            paths.append(frames / f"{name}.png")
        wavs = [tts(line, voice) for line in scene.lines]
        plan.append((scene, wavs, paths))
    log.info("%s: %d lines voiced, rendering frames", kind, sum(len(p[1]) for p in plan))
    screenshot_frames(root, frames)

    parts, starts, t = [], [], 0.0
    for si, (scene, wavs, paths) in enumerate(plan):
        audio = work / f"{si:02d}.wav"
        durs = join_wavs(wavs, audio)
        out = work / f"{si:02d}.mp4"
        if scene.kind == "demo":
            start, end = marks[scene.clip["from"]], marks[scene.clip["to"]] - MARK_LEAD
            demo_scene(rec, start, end, paths, durs, audio, out)
        else:
            still_scene(paths, durs, audio, out)
        starts.append((scene, t))
        t += probe_duration(out)
        parts.append(out)

    media = root / "content/media"
    media.mkdir(parents=True, exist_ok=True)
    final = media / f"{slug}-{kind}.mp4"
    lst = work / "parts.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), *ENCODE, "-movflags", "+faststart", str(final))
    # Poster: just inside the first diagram scene (explainer) or the second scene (demo).
    pick = next((s for s in starts if s[0].kind == "diagram"), starts[min(1, len(starts) - 1)])
    ffmpeg("-ss", f"{pick[1] + 1.0:.3f}", "-i", str(final), "-frames:v", "1", "-q:v", "3", str(final.with_suffix(".jpg")))
    log.info("wrote %s (%.1f s, %.1f MB)", final.relative_to(root), probe_duration(final), final.stat().st_size / 1e6)
    return final
