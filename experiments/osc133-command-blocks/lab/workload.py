"""200 commands whose text, output and exit status are known by construction.

Nothing here looks at a terminal stream, so neither parser can influence the truth.
`python3 lab/workload.py check` also runs every command alone through `bash -c` with
plain pipes (no pty, no prompt) and exits 1 unless output and status match the truth.
"""
import random
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

HOST = "sandbox"
MARKS = "\x1b]133;{}\x07"


@dataclass(frozen=True)
class Cmd:
    kind: str
    lines: tuple[str, ...]  # typed one line at a time, Enter after each
    output: str  # what a reader sees: \n line ends, no escape sequences
    status: int
    raw: str | None = None  # the bytes written, where they differ from `output`

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


KINDS = {
    "plain": "ふつうの出力",
    "fail": "失敗する（終了コード 1〜130）",
    "empty": "出力が空",
    "nonl": "末尾に改行がない出力",
    "multi": "複数行のコマンド",
    "look_other": "別ホストのプロンプトに似た行を含む出力",
    "look_same": "自分と同じプロンプトの行を含む出力",
    "quote": "「> 」で始まる行を含む出力",
    "syntax": "構文エラー",
    "rawmarks": "OSC 133 の目印そのものを含む出力",
}


def build(user: str) -> tuple[dict[str, str], list[Cmd]]:
    """(files to create in the working directory, commands)."""
    files: dict[str, str] = {}
    out: list[Cmd] = []

    def add(kind, lines, output, status=0, raw=None):
        out.append(Cmd(kind, (lines,) if isinstance(lines, str) else tuple(lines), output, status, raw))

    def cat(kind, name, body, raw=None):
        files[name] = raw or body
        add(kind, f"cat {name}", body, raw=raw)

    for i in range(20):
        add("plain", f"echo build-{i} ok", f"build-{i} ok\n")
        add("plain", f"seq {i + 1} {i + 4}", "".join(f"{n}\n" for n in range(i + 1, i + 5)))
    for i in range(10):
        cat("plain", f"notes-{i}.txt", f"# notes {i}\n\ntotal: {i * 7} files, $ {i}.50 each\n日本語の行 {i}\n")
    for i in range(20):
        st = [1, 2, 3, 42, 126, 127, 130][i % 7]
        add("fail", f"sh -c 'echo error: task-{i} >&2; exit {st}'", f"error: task-{i}\n", st)
    for i in range(20):
        add("empty", [f"true {i}", f"X{i}=1", f"false {i}", f": step {i}"][i % 4], "", 1 if i % 4 == 2 else 0)
    for i in range(20):
        add("nonl", [f"printf done-{i}", f"printf 'a{i}\\nb{i}'"][i % 2], [f"done-{i}", f"a{i}\nb{i}"][i % 2])
    for i in range(10):
        add("multi", [f"for f in a{i} b{i}; do", '  echo "file $f"', "done"], f"file a{i}\nfile b{i}\n")
        add("multi", ["cat <<END", f"row {i}", "last", "END"], f"row {i}\nlast\n")
    for i in range(20):
        cat("look_other", f"howto-{i}.txt", f"Run this on the server:\nalice@web{i}:~$ uptime\n up {i} days\n")
    for i in range(20):
        cat("look_same", f"session-{i}.log", f"{user}@{HOST}:/tmp/w$ make test-{i}\nok {i}\n{user}@{HOST}:/tmp/w$ exit\n")
    for i in range(10):
        cat("quote", f"mail-{i}.txt", f"> did build {i} pass?\n> thanks\nyes\n")
    for i in range(10):
        add("syntax", f"echo {i} )", f"bash: syntax error near unexpected token `)'\n", 2)
    for i in range(10):  # a recorded session of another shell, its marks included ("$ " prompt: no bait for the regex)
        a, b, c, d = (MARKS.format(m) for m in ("A", "B", "C", "D;7"))
        cat("rawmarks", f"typescript-{i}.txt", f"$ make old-{i}\nold {i}\n$ exit\n",
            raw=f"{a}$ {b}make old-{i}\n{c}old {i}\n{d}{a}$ {b}exit\n")
    assert len(out) == 200, len(out)
    return files, out


def shuffled(cmds: list[Cmd], seed: int) -> list[Cmd]:
    cmds = list(cmds)
    random.Random(seed).shuffle(cmds)
    return cmds


def write_files(files: dict[str, str], where: Path) -> None:
    where.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (where / name).write_text(body)


def check() -> None:
    import getpass
    files, cmds = build(getpass.getuser())
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        write_files(files, Path(d))
        for c in cmds:
            r = subprocess.run(["bash", "-c", c.text], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            got = r.stdout.decode()
            if c.kind == "syntax":  # `bash -c` words its syntax errors differently: compare the message only
                ok = r.returncode == c.status and "syntax error near unexpected token `)'" in got
            else:
                ok = (got, r.returncode) == (c.raw or c.output, c.status)
            if not ok:
                bad += 1
                print("MISMATCH", shlex.quote(c.text), repr(got), r.returncode)
    for k, label in KINDS.items():
        print(f"  {sum(c.kind == k for c in cmds):>3}  {k:<11} {label}")
    print(f"{len(cmds)} commands, {bad} disagree with a plain `bash -c` run")
    sys.exit(bad > 0)


if __name__ == "__main__":
    check()
