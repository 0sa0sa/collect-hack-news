"""Terminal experiments: steps.toml in, a recorded terminal replay out.

experiments/<slug>/steps.toml (parsed by parse_steps):

    title = "..."                       # optional
    [fetch]                             # optional; the only phase with network
    cmd = ["cd after/rust && cargo fetch"]
    [[side]]
    name = "before"                     # "before" | "after"
    title = "..."                       # optional banner text
    dir = "before"                      # optional cwd, relative to the experiment
    show = ["before/go/main.go#L40-L60"]  # optional code to quote in the post
    artifacts = ["before/results/*.json"] # optional files copied to the output
      [[side.step]]
      title = "Go をビルド"
      cmd = "go build -o bin/pack-go ./go"
      expect = "PASS"                   # optional substring of the output
      exit = 0                          # optional expected exit code
      dir = "."                         # optional, overrides side.dir

`uv run digest term <slug>` runs it in the sandbox (sandbox/term.py writes
sandbox/out/<slug>/run.json, shape `Run` below), turns each step's cast into a
playback schedule (`schedule`), records the replay page with the Playwright
recorder, and writes:

    sandbox/out/<slug>/recording.mp4 + timeline.json   # marks <side>, <side>-<n>, <side>-sum
    content/media/<slug>-term-<side>.mp4 + .jpg        # one clip per side
    content/media/<slug>-chart-<name>.svg               # from experiments/<slug>/charts.py, if any
"""
from __future__ import annotations

import fcntl
import importlib.util
import json
import logging
import shutil
import subprocess
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("digest")

SIDES = ("before", "after")
IMAGE = "digest-sandbox"
ISOLATION = ["--cap-drop=ALL", "--security-opt", "no-new-privileges", "--memory", "2g", "--cpus", "2",
             "--pids-limit", "512", "--env", "HOME=/tmp/home", "--hostname", "sandbox"]


class StepsError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class Step:
    title: str
    cmd: str
    expect: str | None = None
    exit: int = 0
    dir: str | None = None


@dataclass
class Side:
    name: str
    steps: list[Step]
    title: str = ""
    dir: str = "."
    show: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)


@dataclass
class Steps:
    sides: list[Side]
    title: str = ""
    fetch: list[str] = field(default_factory=list)


def _str(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def _strs(v) -> bool:
    return isinstance(v, list) and all(_str(x) for x in v)


def parse_steps(text: str) -> Steps:
    try:
        obj = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise StepsError([f"invalid TOML: {e}"]) from e
    errs: list[str] = []
    fetch = obj.get("fetch", {}).get("cmd", [])
    if not _strs(fetch):
        errs.append("fetch.cmd must be a list of strings")
    raw = obj.get("side")
    if not isinstance(raw, list) or not raw:
        raise StepsError(errs + ["need at least one [[side]]"])
    sides, seen = [], set()
    for i, s in enumerate(raw):
        name = s.get("name")
        where = f"side {name!r}" if _str(name) else f"side[{i}]"
        if name not in SIDES:
            errs.append(f"{where}.name must be one of {SIDES}")
        elif name in seen:
            errs.append(f"{where} is repeated")
        seen.add(name)
        for key in ("show", "artifacts"):
            if not _strs(s.get(key, [])):
                errs.append(f"{where}.{key} must be a list of strings")
        rsteps = s.get("step")
        if not isinstance(rsteps, list) or not rsteps:
            errs.append(f"{where} needs at least one [[side.step]]")
            rsteps = []
        steps = []
        for j, st in enumerate(rsteps, 1):
            w = f"{where} step {j}"
            if not _str(st.get("cmd")):
                errs.append(f"{w}.cmd must be a non-empty string")
            if not _str(st.get("title")):
                errs.append(f"{w}.title must be a non-empty string")
            if "expect" in st and not _str(st["expect"]):
                errs.append(f"{w}.expect must be a non-empty string")
            if not isinstance(st.get("exit", 0), int) or isinstance(st.get("exit", 0), bool):
                errs.append(f"{w}.exit must be an integer")
            unknown = set(st) - {"cmd", "title", "expect", "exit", "dir"}
            if unknown:
                errs.append(f"{w}: unknown keys {sorted(unknown)}")
            steps.append(Step(title=st.get("title"), cmd=st.get("cmd"), expect=st.get("expect"),
                              exit=st.get("exit", 0), dir=st.get("dir")))
        sides.append(Side(name=name, steps=steps, title=s.get("title", ""), dir=s.get("dir", "."),
                          show=s.get("show", []), artifacts=s.get("artifacts", [])))
    if errs:
        raise StepsError(errs)
    return Steps(sides=sides, title=obj.get("title", ""), fetch=fetch)


# ---- runner output (sandbox/out/<slug>/run.json) ----

@dataclass
class Chunk:
    t: float  # seconds since the step's process started
    stream: str  # "o": the pty (stdout and stderr interleaved)
    data: str  # raw text, ANSI escapes kept


@dataclass
class StepRun:
    id: str  # "<side>-<n>", also the timeline mark
    title: str
    cmd: str  # what is typed at the prompt
    cwd: str
    exit: int
    expected_exit: int
    expect: str | None
    ok: bool
    wall_s: float
    cast: list[Chunk]
    output: str  # escapes stripped


@dataclass
class ShownFile:
    path: str
    lang: str
    start: int
    end: int
    text: str


@dataclass
class SideRun:
    name: str
    title: str
    dir: str
    steps: list[StepRun]
    files: list[ShownFile]
    artifacts: list[str]  # relative to sandbox/out/<slug>/


@dataclass
class Run:
    title: str
    versions: dict
    cols: int
    rows: int
    sides: list[SideRun]

    def side(self, name: str) -> SideRun:
        return next(s for s in self.sides if s.name == name)


def load_run(path: Path) -> Run:
    d = json.loads(path.read_text())
    sides = [SideRun(name=s["name"], title=s["title"], dir=s["dir"], artifacts=s["artifacts"],
                     files=[ShownFile(**f) for f in s["files"]],
                     steps=[StepRun(**{**st, "cast": [Chunk(**c) for c in st["cast"]]}) for st in s["steps"]])
             for s in d["sides"]]
    return Run(title=d["title"], versions=d["versions"], cols=d["cols"], rows=d["rows"], sides=sides)


# ---- cast -> playback schedule ----

TYPE = 0.035  # seconds per typed character
THINK = 0.5  # prompt shown before typing starts
CAP = 0.7  # output gaps up to this play at real speed
LONG = 1.6  # a longer gap plays in this long, with a "waiting" indicator
INTRO = 2.4  # side banner
HOLD = 1.8  # after a step's exit line, before the next mark (clips stop MARK_LEAD before it)
SUMMARY = 4.0


def squeeze(gap: float) -> tuple[float, bool]:
    """Playback length of a real gap between outputs, and whether it shows
    the waiting indicator."""
    if gap <= CAP:
        return gap, False
    return LONG, True


def schedule(run: Run) -> list[dict]:
    """Events for the replay page, each {"at": playback seconds, "do": kind, ...}.
    Kinds: side, mark, step, prompt, type, enter, out, wait, exit, summary, done.
    Marks are emitted before the first visible change of what they label."""
    ev: list[dict] = []
    t = 0.0

    def add(do: str, **kw) -> None:
        ev.append({"at": round(t, 3), "do": do, **kw})

    for side in run.sides:
        add("mark", id=side.name, label=f"{side.name}: {side.title}")
        add("side", side=side.name, title=side.title)
        t += INTRO
        for n, st in enumerate(side.steps, 1):
            add("mark", id=st.id, label=st.title)
            add("step", side=side.name, n=n, of=len(side.steps), title=st.title)
            add("prompt", cwd=st.cwd)
            t += THINK
            for ch in st.cmd:
                add("type", ch=ch)
                t += TYPE
            add("enter")
            t += 0.15
            real = 0.0
            for c in st.cast:
                play, waited = squeeze(c.t - real)
                if waited:
                    add("wait", real_from=round(real, 3), real_to=c.t, dur=play)
                t += play
                add("out", data=c.data)
                real = c.t
            play, waited = squeeze(st.wall_s - real)
            if waited:
                add("wait", real_from=round(real, 3), real_to=st.wall_s, dur=play)
            t += play
            add("exit", code=st.exit, expected=st.expected_exit, ok=st.ok, wall=st.wall_s)
            t += HOLD
        add("mark", id=f"{side.name}-sum", label=f"{side.name}: summary")
        add("summary", side=side.name, title=side.title,
            rows=[{"title": s.title, "exit": s.exit, "ok": s.ok, "wall": s.wall_s} for s in side.steps])
        t += SUMMARY
    add("done")
    return ev


def marks_of(events: list[dict]) -> list[str]:
    return [e["id"] for e in events if e["do"] == "mark"]


# ---- replay page ----

REPLAY = Path(__file__).parent / "replay.html"


def replay_html(run: Run, events: list[dict], heading: str) -> str:
    data = json.dumps({"events": events, "cols": run.cols, "heading": heading}, ensure_ascii=False)
    return REPLAY.read_text().replace("/*DATA*/null", data.replace("</", "<\\/"))


SCENARIO = '''"""Plays replay.html; the page calls __mark at each schedule mark."""
SIZE = {"width": 1280, "height": 800}


async def run(page, demo):
    await page.expose_function("__mark", lambda id, label: demo.mark(id, label))
    await page.goto("file:///work/exp/replay.html")
    await page.wait_for_function("window.__done === true", timeout=0, polling=100)
    await demo.wait(0.3)
'''


# ---- orchestration ----

def docker(*args: str) -> None:
    subprocess.run(["docker", "run", "--rm", *ISOLATION, *args], check=True)


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


@contextmanager
def measuring(root: Path):
    """One experiment measures at a time: concurrent runs would share the CPUs and skew each other's timings.
    sandbox/run.sh takes the same lock (lockf). The kernel drops it if the process dies."""
    lock = root / ".cache/sandbox-measure.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("w") as f:
        log.info("waiting for the sandbox measurement lock")
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def run_steps(root: Path, slug: str, steps: Steps) -> Path:
    exp = root / "experiments" / slug
    out = root / "sandbox/out" / slug
    cache = root / ".cache/term" / slug
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    cache.mkdir(parents=True, exist_ok=True)
    out.chmod(0o777)
    cache.chmod(0o777)
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(root / "sandbox")], check=True, stdout=subprocess.DEVNULL)
    mounts = ["-v", f"{exp}:/work/exp:ro", "-v", f"{out}:/work/out", "-v", f"{cache}:/work/cache"]
    if steps.fetch:
        log.info("fetch (network on): %s", "; ".join(steps.fetch))
        docker(*mounts, "--entrypoint", "python", IMAGE, "/opt/sandbox/term.py", "fetch")
    log.info("running steps with --network none")
    with measuring(root):
        r = subprocess.run(["docker", "run", "--rm", *ISOLATION, "--network", "none", *mounts,
                            "--entrypoint", "python", IMAGE, "/opt/sandbox/term.py", "run"])
    if r.returncode:
        log.warning("a step did not end as expected (see run.json ok=false); recording anyway")
    return out / "run.json"


def record(root: Path, slug: str, run: Run, heading: str) -> Path:
    out = root / "sandbox/out" / slug
    stage = root / ".cache/term" / slug / "replay"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    events = schedule(run)
    (stage / "replay.html").write_text(replay_html(run, events, heading))
    (stage / "scenario.py").write_text(SCENARIO)
    docker("--network", "none", "-v", f"{stage}:/work/exp:ro", "-v", f"{out}:/work/out", "--entrypoint", "python",
           IMAGE, "/opt/sandbox/record.py")
    rec = out / "recording.mp4"
    ffmpeg("-i", str(out / "recording.webm"), "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(rec))
    return rec


def cut_sides(root: Path, slug: str, run: Run) -> list[Path]:
    out = root / "sandbox/out" / slug
    marks = {m["id"]: m["t"] for m in json.loads((out / "timeline.json").read_text())}
    media = root / "content/media"
    media.mkdir(parents=True, exist_ok=True)
    names = [s.name for s in run.sides]
    made = []
    for i, name in enumerate(names):
        start = marks[name]
        end = marks[names[i + 1]] if i + 1 < len(names) else marks["end"]
        dst = media / f"{slug}-term-{name}.mp4"
        ffmpeg("-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(out / "recording.mp4"), "-an",
               "-c:v", "libx264", "-preset", "medium", "-crf", "24", "-pix_fmt", "yuv420p", "-r", "30",
               "-movflags", "+faststart", str(dst))
        # Poster: the side's summary card.
        ffmpeg("-ss", f"{marks[f'{name}-sum'] + 1.0:.3f}", "-i", str(out / "recording.mp4"), "-frames:v", "1",
               "-q:v", "3", str(dst.with_suffix(".jpg")))
        made.append(dst)
    return made


def write_charts(root: Path, slug: str, run: Run) -> list[Path]:
    """experiments/<slug>/charts.py: `def charts(run, out_dir) -> dict[name, svg]`."""
    path = root / "experiments" / slug / "charts.py"
    if not path.exists():
        return []
    spec = importlib.util.spec_from_file_location(f"charts_{slug.replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    media = root / "content/media"
    made = []
    for name, svg in mod.charts(run, root / "sandbox/out" / slug).items():
        dst = media / f"{slug}-chart-{name}.svg"
        dst.write_text(svg)
        made.append(dst)
    return made


def term(root: Path, slug: str, rerun: bool = True) -> int:
    steps = parse_steps((root / "experiments" / slug / "steps.toml").read_text())
    run_json = root / "sandbox/out" / slug / "run.json"
    if rerun or not run_json.exists():
        run_steps(root, slug, steps)
    run = load_run(run_json)
    record(root, slug, run, steps.title or slug)
    for p in cut_sides(root, slug, run) + write_charts(root, slug, run):
        log.info("wrote %s", p.relative_to(root))
    bad = [s.id for side in run.sides for s in side.steps if not s.ok]
    if bad:
        log.warning("steps not as expected: %s", ", ".join(bad))
    return 0
