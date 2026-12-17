"""Types commands into an interactive bash on a pty and keeps the raw byte stream.

After each command the driver waits until readline is ready again: it has sent its own
"bracketed paste on" sequence (ESC[?2004h, stock bash 5.2 does this with or without our
marks), the tty has left canonical mode, and the stream has been quiet for QUIET seconds.
The stream length at that moment is where the next command starts. Neither parser is involved.
"""
import fcntl
import os
import pty
import select
import struct
import subprocess
import termios
import time
from pathlib import Path

READY = b"\x1b[?2004h"
QUIET = 0.012
LIMIT = 20.0


class Session:
    def __init__(self, rcfile: Path, cwd: Path, cols: int = 160):
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, cols, 0, 0))
        env = {"PATH": os.environ["PATH"], "HOME": "/tmp/home", "TERM": "xterm-256color", "LANG": "C.UTF-8",
               "HISTFILE": "/dev/null"}

        def ctty():
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        self.proc = subprocess.Popen(["bash", "--noprofile", "--rcfile", str(rcfile), "-i"], cwd=cwd, env=env,
                                     stdin=slave, stdout=slave, stderr=slave, preexec_fn=ctty)
        os.close(slave)
        self.stream = bytearray()
        self.wait_ready(0)

    def read(self, timeout: float) -> bool:
        if not select.select([self.master], [], [], timeout)[0]:
            return False
        try:
            data = os.read(self.master, 65536)
        except OSError:
            return False
        self.stream += data
        return bool(data)

    def wait_ready(self, since: int) -> None:
        end = time.monotonic() + LIMIT
        while time.monotonic() < end:
            if self.read(QUIET):
                continue
            if READY in self.stream[since:] and not termios.tcgetattr(self.master)[3] & termios.ICANON:
                return
        raise SystemExit(f"SANITY FAIL: no prompt within {LIMIT} s; tail {bytes(self.stream[-200:])!r}")

    def type(self, lines) -> int:
        """Types one command (Enter after each line); returns its start offset."""
        start = len(self.stream)
        for line in lines:
            at = len(self.stream)
            os.write(self.master, line.encode() + b"\r")
            self.wait_ready(at)
        return start

    def close(self) -> None:
        os.write(self.master, b"\x04")
        self.proc.wait(timeout=10)
        os.close(self.master)


def record(rcfile: Path, cwd: Path, cmds) -> tuple[bytes, list[int]]:
    s = Session(rcfile, cwd)
    starts = [s.type(c.lines) for c in cmds]
    stream = bytes(s.stream)
    s.close()
    return stream, starts
