import json

import pytest

from digest.term import (CAP, HOLD, LONG, Chunk, Run, SideRun, StepRun, StepsError, load_run, marks_of, parse_steps,
                         replay_html, schedule, squeeze)

STEPS = """
title = "demo"
[fetch]
cmd = ["cargo fetch"]

[[side]]
name = "before"
dir = "before"
show = ["before/main.go#L1-L3"]
  [[side.step]]
  title = "build"
  cmd = "go build ."
  [[side.step]]
  title = "test"
  cmd = "go test ./..."
  exit = 1

[[side]]
name = "after"
  [[side.step]]
  title = "test"
  cmd = "go test ./..."
  expect = "PASS"
"""


def test_parse_steps_reads_sides_in_order():
    s = parse_steps(STEPS)
    assert s.title == "demo" and s.fetch == ["cargo fetch"]
    assert [side.name for side in s.sides] == ["before", "after"]
    before, after = s.sides
    assert before.dir == "before" and before.show == ["before/main.go#L1-L3"]
    assert [st.cmd for st in before.steps] == ["go build .", "go test ./..."]
    assert before.steps[1].exit == 1 and before.steps[0].exit == 0
    assert after.dir == "." and after.steps[0].expect == "PASS"


@pytest.mark.parametrize("text, problem", [
    ('[[side]]\nname = "middle"\n[[side.step]]\ntitle = "t"\ncmd = "c"\n', "name must be one of"),
    ('[[side]]\nname = "before"\n', "needs at least one [[side.step]]"),
    ('[[side]]\nname = "before"\n[[side.step]]\ntitle = "t"\n', "cmd must be a non-empty string"),
    ('[[side]]\nname = "before"\n[[side.step]]\ntitle = "t"\ncmd = "c"\nexit = "1"\n', "exit must be an integer"),
    ('[[side]]\nname = "before"\n[[side.step]]\ntitle = "t"\ncmd = "c"\nexpected = "x"\n', "unknown keys"),
    ('[[side]]\nname = "before"\n[[side.step]]\ntitle = "t"\ncmd = "c"\n[[side]]\nname = "before"\n'
     '[[side.step]]\ntitle = "t"\ncmd = "c"\n', "repeated"),
    ("title = \n", "invalid TOML"),
    ("title = 'x'\n", "need at least one [[side]]"),
])
def test_parse_steps_rejects(text, problem):
    with pytest.raises(StepsError) as e:
        parse_steps(text)
    assert any(problem in p for p in e.value.problems), e.value.problems


def step(id, cast, wall, cmd="ls"):
    return StepRun(id=id, title=id, cmd=cmd, cwd=".", exit=0, expected_exit=0, expect=None, ok=True, wall_s=wall,
                   cast=[Chunk(t, "o", d) for t, d in cast], output="")


def run_of(*sides):
    return Run(title="", versions={}, cols=96, rows=30,
               sides=[SideRun(name=n, title=n, dir=".", steps=st, files=[], artifacts=[]) for n, st in sides])


def test_squeeze_keeps_short_gaps_and_caps_long_ones():
    assert squeeze(0.2) == (0.2, False)
    assert squeeze(CAP) == (CAP, False)
    assert squeeze(30.0) == (LONG, True)


def test_schedule_marks_every_side_and_step_in_order():
    run = run_of(("before", [step("before-1", [(0.1, "a\r\n")], 0.2), step("before-2", [], 0.1)]),
                 ("after", [step("after-1", [(0.1, "b\r\n")], 0.2)]))
    ev = schedule(run)
    assert marks_of(ev) == ["before", "before-1", "before-2", "before-sum", "after", "after-1", "after-sum"]
    times = [e["at"] for e in ev]
    assert times == sorted(times)
    assert ev[-1]["do"] == "done"


def test_schedule_compresses_a_long_compile_and_shows_the_wait():
    run = run_of(("before", [step("before-1", [(0.1, "Compiling\r\n"), (42.0, "Finished\r\n")], 42.1, cmd="cargo build"),
                             step("before-2", [], 0.1)]))
    ev = schedule(run)
    waits = [e for e in ev if e["do"] == "wait"]
    assert len(waits) == 1 and waits[0]["real_from"] == 0.1 and waits[0]["real_to"] == 42.0
    at = {e["id"]: e["at"] for e in ev if e["do"] == "mark"}
    # the 42 s step plays in seconds, not 42
    assert at["before-2"] - at["before-1"] < 10
    # each step's exit line is held on screen before the next mark
    exit_at = next(e["at"] for e in ev if e["do"] == "exit")
    assert at["before-2"] - exit_at == pytest.approx(HOLD, abs=1e-3)
    # typed characters reproduce the command
    assert "".join(e["ch"] for e in ev if e["do"] == "type") == "cargo buildls"


def test_output_keeps_ansi_and_order():
    run = run_of(("after", [step("after-1", [(0.0, "\x1b[32mPASS\x1b[0m\r\n"), (0.3, "done\r\n")], 0.4)]))
    outs = [e["data"] for e in schedule(run) if e["do"] == "out"]
    assert outs == ["\x1b[32mPASS\x1b[0m\r\n", "done\r\n"]


def test_load_run_round_trips_runner_json(tmp_path):
    doc = {"title": "t", "versions": {"go": "go1"}, "cols": 96, "rows": 30, "sides": [{
        "name": "before", "title": "b", "dir": "before", "artifacts": ["before/results/x.json"],
        "files": [{"path": "a.go", "lang": "go", "start": 1, "end": 2, "text": "x\n"}],
        "steps": [{"id": "before-1", "title": "s", "cmd": "ls", "cwd": "before", "exit": 1, "expected_exit": 1,
                   "expect": None, "ok": True, "wall_s": 0.5, "cast": [{"t": 0.1, "stream": "o", "data": "hi"}],
                   "output": "hi"}]}]}
    p = tmp_path / "run.json"
    p.write_text(json.dumps(doc))
    run = load_run(p)
    st = run.side("before").steps[0]
    assert st.cast[0].data == "hi" and st.exit == 1 and st.ok
    assert run.side("before").files[0].lang == "go"


def test_replay_html_embeds_events_without_closing_the_script():
    run = run_of(("before", [step("before-1", [(0.0, "</script><b>")], 0.1)]))
    page = replay_html(run, schedule(run), "見出し")
    assert "/*DATA*/null" not in page
    assert "</script><b>" not in page and "<\\/script><b>" in page
