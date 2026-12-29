"""Listening clip for the post: content/media/kanti-tts-cpu-listen.mp4 (+ .jpg poster).

    uv run python experiments/kanti-tts-cpu/listen.py

Runs on the host after `digest term`: takes round 1's WAVs that the sandbox wrote
(sandbox/out/kanti-tts-cpu/lab/results/{before,after}/wav/<engine>/NNN.wav), draws one card per
clip (sentence, engine, waveform) with Playwright, and joins card + audio with ffmpeg. The audio
is only resampled to 48 kHz for AAC; level and timing are left as each engine made them."""
import array
import subprocess
import sys
import tempfile
import wave
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "sandbox/out/kanti-tts-cpu/lab/results"
MEDIA = ROOT / "content/media/kanti-tts-cpu-listen.mp4"
LINES = [51, 46, 49]           # Harvard 1.1, Kanti's clock-time line, Kanti's long weather line
ENGINES = [("espeak", "before", "espeak-ng 1.51", "#257de0", "規則合成（ニューラルではない）"),
           ("piper", "before", "Piper lessac-low", "#18a999", "ニューラル（VITS、ONNX、63 MB のモデル）"),
           ("kanti", "after", "Kanti Tiny", "#f47230", "ニューラル（C99、公称 254 KB）")]
LEAD, TAIL = 0.9, 0.7          # seconds of card before and after each clip


def wave_svg(path: Path, color: str, w=1120, h=200) -> tuple[str, float]:
    with wave.open(str(path)) as f:
        rate, n = f.getframerate(), f.getnframes()
        s = array.array("h", f.readframes(n))
    cols = 280
    step = max(1, len(s) // cols)
    peaks = [max(abs(v) for v in s[i:i + step]) / 32768 for i in range(0, step * cols, step)]
    bw = w / cols
    bars = "".join(f'<rect x="{i * bw:.1f}" y="{h / 2 - p * h / 2:.1f}" width="{bw * 0.7:.1f}" height="{max(p * h, 1):.1f}" fill="{color}"/>'
                   for i, p in enumerate(peaks))
    return f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">{bars}</svg>', n / rate


def card(k: int, text: str, name: str, color: str, kind: str, svg: str, dur: float) -> str:
    return f"""<html><body style="margin:0;width:1280px;height:720px;background:#fff;font-family:'Hiragino Sans','Noto Sans CJK JP',sans-serif;color:#191919">
<div style="padding:44px 80px 0">
<div style="font-size:24px;color:#666">聞き比べ {k}/{len(LINES)}・同じ文を 3 つのエンジンで（このサンドボックスで生成）</div>
<div style="font-size:40px;font-weight:700;margin-top:26px;line-height:1.3;height:110px">“{escape(text)}”</div>
<div style="margin-top:22px;display:flex;align-items:baseline;gap:22px">
<span style="font-size:46px;font-weight:800;color:{color}">{escape(name)}</span>
<span style="font-size:24px;color:#444">{escape(kind)}</span></div>
<div style="margin-top:26px">{svg}</div>
<div style="font-size:20px;color:#666;margin-top:20px">{dur:.2f} 秒・音量と速さは各エンジンの既定のまま（48 kHz に変換しただけ）</div>
</div></body></html>"""


def main() -> int:
    texts = (ROOT / "experiments/kanti-tts-cpu/lab/harvard.txt").read_text().splitlines()
    kanti = ROOT / ".cache/term/kanti-tts-cpu/kanti/test/sentences.txt"   # fetched at the pinned commit
    texts = kanti.read_text().splitlines() + texts
    assert len(texts) == 100, len(texts)
    tmp = Path(tempfile.mkdtemp(prefix="listen-"))
    parts = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1280, "height": 720})
        for k, i in enumerate(LINES, 1):
            for eng, side, name, color, kind in ENGINES:
                wav = OUT / side / "wav" / eng / f"{i:03d}.wav"
                svg, dur = wave_svg(wav, color)
                png = tmp / f"{k}-{eng}.png"
                page.set_content(card(k, texts[i - 1], name, color, kind, svg, dur))
                page.screenshot(path=str(png))
                mp4 = tmp / f"{k}-{eng}.mp4"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-framerate", "30", "-i", str(png), "-i", str(wav),
                                "-filter_complex", f"[1:a]aresample=48000,adelay={int(LEAD * 1000)}:all=1,apad=pad_dur={TAIL}[a]",
                                "-map", "0:v", "-map", "[a]", "-t", f"{LEAD + dur + TAIL:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                "-r", "30", "-c:a", "aac", "-b:a", "128k", "-ac", "1", str(mp4)], check=True)
                parts.append(mp4)
        b.close()
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264",
                    "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(MEDIA)], check=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{LEAD + 0.5:.2f}", "-i", str(parts[2]), "-frames:v", "1", "-q:v", "3",
                    str(MEDIA.with_suffix(".jpg"))], check=True)
    print(MEDIA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
