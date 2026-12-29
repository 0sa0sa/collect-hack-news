"""Piper (en_US lessac low), in process: load the voice once, then synthesize each line.
Same output format as bench.h: "<line> <samples> <ns>" per line, then "maxrss_kb <n>".
The ONNX session is told to use one thread (intra and inter op), like the two C engines."""
import json
import resource
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, "/work/cache/py")  # the pinned wheels (run with python3 -I)
import onnxruntime  # noqa: E402
from piper_tts.config import PiperConfig  # noqa: E402
from piper_tts.voice import PiperVoice  # noqa: E402


def main(sentences, outdir, warm, model):
    so = onnxruntime.SessionOptions()
    so.intra_op_num_threads = 1
    so.inter_op_num_threads = 1
    cfg = PiperConfig.from_dict(json.loads(Path(model + ".json").read_text()))
    voice = PiperVoice(config=cfg, session=onnxruntime.InferenceSession(model, sess_options=so, providers=["CPUExecutionProvider"]))
    lines = Path(sentences).read_text().splitlines()
    for line in lines[:int(warm)]:
        b"".join(c.audio_int16_bytes for c in voice.synthesize(line))
    for i, line in enumerate(lines, 1):
        t0 = time.perf_counter_ns()
        pcm = b"".join(c.audio_int16_bytes for c in voice.synthesize(line))
        dt = time.perf_counter_ns() - t0
        if not pcm:
            sys.exit(f"line {i} failed")
        with wave.open(f"{outdir}/{i:03d}.wav", "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(cfg.sample_rate); w.writeframes(pcm)
        print(i, len(pcm) // 2, dt, flush=True)
    print("maxrss_kb", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main(*sys.argv[1:5])
