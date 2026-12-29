"""Positive control for trace.py: does on purpose what the detector must not do.

Opens a socket and connects to loopback (refused: nothing listens), writes a file,
and starts a process. If strace does not count these, the counter is broken.
"""
import os
import socket
import subprocess

s = socket.socket()
try:
    s.connect(("127.0.0.1", 9))
except OSError:
    pass
s.close()
with open("/tmp/canary-written.txt", "w") as f:
    f.write("canary\n")
os.unlink("/tmp/canary-written.txt")
subprocess.run(["true"])
