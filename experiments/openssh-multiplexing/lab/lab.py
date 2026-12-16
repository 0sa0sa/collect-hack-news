"""SSH lab inside the sandbox container: one sshd on loopback, throwaway keys, a
delay proxy that adds a fixed round trip, and the three measurements.

    python3 lab/lab.py up                      # keys, configs, sshd :2222, delay proxy :2299 (RTT 20 ms), echo :7007
    python3 lab/lab.py latency --conf before --host lab0 -n 200 --out results/before/latency-rtt0.json
    python3 lab/lab.py scp --conf after --host lab20 --files 100 --reps 10 --out results/after/scp-rtt20.json
    python3 lab/lab.py restrict --key restricted --reps 3 --out results/after/restrict-restricted.json
    python3 lab/lab.py down

Everything lives in /tmp/lab (never under /work/out): private keys are made here
with ssh-keygen and die with the container. Every measured command is checked:
a wrong output, a missing or corrupt file, or a wrong connection count exits 1.
"""
import argparse
import getpass
import hashlib
import json
import os
import random
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

LAB = Path("/tmp/lab")
OSSH = Path("/work/cache/openssh")
BIN = OSSH / "bin"
HERE = Path(__file__).resolve().parent
SSHD_PORT, PROXY_PORT, ECHO_PORT = 2222, 2299, 7007
ONE_WAY_S = 0.010  # the proxy delays every chunk 10 ms each way: RTT 20 ms
HOSTS = {"lab0": SSHD_PORT, "lab20": PROXY_PORT}
ENV = {**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}"}


def die(msg: str) -> None:
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(1)


def run(cmd, **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture_output", True)
    kw.setdefault("timeout", 30)
    return subprocess.run(cmd, env=ENV, text=True, **kw)


def keygen(path: Path, comment: str) -> str:
    run([BIN / "ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, "-f", str(path)], check=True)
    return path.with_suffix(".pub").read_text().strip()


def accepted() -> int:
    """TCP connections sshd has accepted so far (LogLevel VERBOSE logs one line each)."""
    log = LAB / "sshd.log"
    return sum(1 for line in log.read_text().splitlines() if "Connection from" in line) if log.exists() else 0


# ---- daemons ----

def serve_echo() -> None:
    """Answers "ping" with "pong": the service that port forwards reach."""
    srv = socket.create_server(("127.0.0.1", ECHO_PORT))
    while True:
        c, _ = srv.accept()
        def handle(c=c):
            with c:
                buf = b""
                while b"\n" not in buf:
                    d = c.recv(64)
                    if not d:
                        return
                    buf += d
                c.sendall(b"pong\n" if buf.strip() == b"ping" else b"?\n")
        threading.Thread(target=handle, daemon=True).start()


def serve_proxy() -> None:
    """TCP proxy :2299 -> :2222 that holds every chunk ONE_WAY_S before passing it on,
    in order. Adds latency only (no bandwidth cap, no loss); the TCP handshake itself
    is not delayed."""
    srv = socket.create_server(("127.0.0.1", PROXY_PORT))

    def pump(src, dst):
        import queue
        q = queue.Queue()

        def writer():
            while True:
                due, data = q.get()
                if data is None:
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                    return
                wait = due - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                try:
                    dst.sendall(data)
                except OSError:
                    return
        threading.Thread(target=writer, daemon=True).start()
        while True:
            try:
                data = src.recv(65536)
            except OSError:
                data = b""
            q.put((time.monotonic() + ONE_WAY_S, data or None))
            if not data:
                return

    while True:
        c, _ = srv.accept()
        s = socket.create_connection(("127.0.0.1", SSHD_PORT))
        for sock in (c, s):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        threading.Thread(target=pump, args=(c, s), daemon=True).start()
        threading.Thread(target=pump, args=(s, c), daemon=True).start()


def spawn(name: str) -> None:
    log = open(LAB / f"{name}.out", "w")
    p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), name], stdin=subprocess.DEVNULL,
                         stdout=log, stderr=log, start_new_session=True)
    (LAB / f"{name}.pid").write_text(str(p.pid))


def wait_port(port: int) -> None:
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    die(f"nothing listens on 127.0.0.1:{port}")


def up(_) -> None:
    if LAB.exists():
        down(None)
    LAB.mkdir(mode=0o700)
    for d in ("inbox", "srv", "empty"):
        (LAB / d).mkdir()
    (LAB / "srv/hello.txt").write_text("hello from the lab server\n")
    user = getpass.getuser()
    keygen(LAB / "host_ed25519", "lab-host")
    plain = keygen(LAB / "id_plain", "lab-plain")
    restricted = keygen(LAB / "id_restricted", "lab-restricted")
    wrongfrom = keygen(LAB / "id_wrongfrom", "lab-wrongfrom")
    shutil.copy(HERE / "receive-docs", LAB / "receive-docs")
    (LAB / "receive-docs").chmod(0o755)
    forced = f'command="{LAB}/receive-docs"'
    (LAB / "authorized_keys").write_text(
        f"{plain}\n"
        f'restrict,from="127.0.0.1",{forced} {restricted}\n'
        f'restrict,from="192.0.2.10",{forced} {wrongfrom}\n')
    (LAB / "sshd_config").write_text(f"""\
ListenAddress 127.0.0.1
Port {SSHD_PORT}
HostKey {LAB}/host_ed25519
PidFile {LAB}/sshd.pid
AuthorizedKeysFile {LAB}/authorized_keys
StrictModes no
PasswordAuthentication no
KbdInteractiveAuthentication no
AllowUsers {user}
AllowTcpForwarding yes
AllowAgentForwarding yes
PermitTTY yes
MaxSessions 64
MaxStartups 64
PerSourcePenalties no
LogLevel VERBOSE
Subsystem sftp {OSSH}/libexec/sftp-server
""")
    host_pub = (LAB / "host_ed25519.pub").read_text().split()[:2]
    (LAB / "known_hosts").write_text("".join(f"[127.0.0.1]:{p} {' '.join(host_pub)}\n" for p in HOSTS.values()))
    blocks = "".join(f"Host {h}\n    HostName 127.0.0.1\n    Port {p}\n" for h, p in HOSTS.items())
    (LAB / "common.conf").write_text(f"""{blocks}Host *
    User {user}
    UserKnownHostsFile {LAB}/known_hosts
    StrictHostKeyChecking yes
    BatchMode yes
    LogLevel ERROR
""")
    # The key test uses its own config: no default IdentityFile (so a refused key cannot
    # fall back to id_plain) and no multiplexing (every try logs in with the key under test).
    (LAB / "keytest.conf").write_text(f"""Include {LAB}/common.conf
Host *
    IdentitiesOnly yes
    ControlMaster no
    ControlPath none
""")
    r = run([OSSH / "sbin/sshd", "-f", LAB / "sshd_config", "-E", LAB / "sshd.log"])
    if r.returncode:
        die(f"sshd did not start: {r.stderr}")
    spawn("serve-proxy")
    spawn("serve-echo")
    for p in (SSHD_PORT, PROXY_PORT, ECHO_PORT):
        wait_port(p)
    print(run([BIN / "ssh", "-V"]).stderr.strip())
    print(f"sshd :{SSHD_PORT} (loopback), delay proxy :{PROXY_PORT} (+{ONE_WAY_S * 2000:.0f} ms RTT), echo :{ECHO_PORT}")
    print("keys: id_plain, id_restricted, id_wrongfrom (ed25519, made just now in /tmp/lab)")


def down(_) -> None:
    for conf in ("before", "after"):
        for h in HOSTS:
            run([BIN / "ssh", "-F", conf_path(conf), "-O", "exit", h])
    for name in ("sshd", "serve-proxy", "serve-echo", "agent"):
        pid = LAB / f"{name}.pid"
        if pid.exists():
            try:
                os.kill(int(pid.read_text().split()[0]), signal.SIGTERM)
            except (ProcessLookupError, ValueError):
                pass
    shutil.rmtree(LAB, ignore_errors=True)
    print("lab stopped and /tmp/lab removed (keys gone)")


def conf_path(conf: str) -> Path:
    return HERE.parent / conf / "ssh_config"


def ssh(conf: str, *args: str) -> list:
    return [BIN / "ssh", "-F", conf_path(conf), *args]


def summary(ms: list[float]) -> dict:
    s = sorted(ms)
    return {"n": len(s), "median": round(statistics.median(s), 3), "p95": round(s[max(0, int(len(s) * 0.95 + 0.5) - 1)], 3),
            "min": round(s[0], 3), "max": round(s[-1], 3), "mean": round(statistics.fmean(s), 3)}


def write(out: str, doc: dict) -> None:
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


def mux_running(conf: str, host: str) -> bool:
    return run(ssh(conf, "-O", "check", host)).returncode == 0


# ---- metric 1: one short command, many times ----

def latency(a) -> None:
    rtt = 0 if a.host == "lab0" else round(ONE_WAY_S * 2000)
    c0 = accepted()
    samples = []
    for i in range(a.warmup + a.n):
        want = f"ok-{i}"
        t0 = time.perf_counter()
        r = run(ssh(a.conf, a.host, f"echo {want}"))
        dt = (time.perf_counter() - t0) * 1000
        if r.returncode or r.stdout.strip() != want:
            die(f"command {i} returned {r.returncode} {r.stdout!r} {r.stderr!r}")
        if i >= a.warmup:
            samples.append(dt)
    conns = accepted() - c0
    mux = mux_running(a.conf, a.host)
    total = a.warmup + a.n
    # Before: one TCP connection per command. After: the first command opens the master,
    # every later one rides it, so the server accepts exactly one.
    if a.conf == "before" and (conns != total or mux):
        die(f"before should open {total} connections, saw {conns} (mux={mux})")
    if a.conf == "after" and (conns != 1 or not mux):
        die(f"after should open 1 connection, saw {conns} (mux={mux})")
    s = summary(samples)
    write(a.out, {"metric": "latency", "conf": a.conf, "host": a.host, "rtt_ms": rtt, "warmup": a.warmup,
                  "tcp_connections": conns, "commands": total, "summary": s, "samples_ms": [round(x, 3) for x in samples]})
    print(f"{a.conf:6} RTT {rtt:2d} ms: {a.n} x 'ssh {a.host} echo'  median {s['median']:.1f} ms  p95 {s['p95']:.1f} ms"
          f"  (min {s['min']:.1f}, max {s['max']:.1f})  TCP connections: {conns}")


# ---- metric 2: many small files, one scp each ----

def scp(a) -> None:
    rtt = 0 if a.host == "lab0" else round(ONE_WAY_S * 2000)
    src = LAB / "files"
    if not src.exists():
        src.mkdir()
        rng = random.Random(20261216)
        for i in range(a.files):
            (src / f"f{i:03d}.bin").write_bytes(rng.randbytes(4096))
    files = sorted(src.iterdir())
    if len(files) != a.files:
        die(f"expected {a.files} source files, found {len(files)}")
    want = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    c0 = accepted()
    reps = []
    for rep in range(a.warmup + a.reps):
        dst = LAB / "inbox" / f"scp-{a.conf}-{a.host}-{rep}"
        dst.mkdir()
        t0 = time.perf_counter()
        for f in files:
            r = run([BIN / "scp", "-F", conf_path(a.conf), "-q", str(f), f"{a.host}:{dst}/"])
            if r.returncode:
                die(f"scp {f.name} failed: {r.stderr!r}")
        dt = time.perf_counter() - t0
        got = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in dst.iterdir()}
        if got != want:
            die(f"rep {rep}: {len(got)} files arrived, {sum(got.get(k) == v for k, v in want.items())} intact")
        shutil.rmtree(dst)
        if rep >= a.warmup:
            reps.append(dt)
    conns = accepted() - c0
    total = (a.warmup + a.reps) * a.files
    if a.conf == "before" and conns != total:
        die(f"before should open {total} connections, saw {conns}")
    if a.conf == "after" and conns > 1:
        die(f"after should reuse one connection, saw {conns}")
    s = summary(reps)
    write(a.out, {"metric": "scp", "conf": a.conf, "host": a.host, "rtt_ms": rtt, "files": a.files, "file_bytes": 4096,
                  "warmup": a.warmup, "tcp_connections": conns, "summary_s": s, "reps_s": [round(x, 4) for x in reps]})
    print(f"{a.conf:6} RTT {rtt:2d} ms: {a.files} files x 1 scp each, {a.reps} reps  median {s['median']:.2f} s"
          f"  (min {s['min']:.2f}, max {s['max']:.2f})  all {a.files} sha256 match  TCP connections: {conns}")


# ---- metric 3: what a key may do ----

def socks_ping(port: int) -> bool:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
        c.sendall(b"\x05\x01\x00")
        if c.recv(2) != b"\x05\x00":
            return False
        c.sendall(b"\x05\x01\x00\x01" + socket.inet_aton("127.0.0.1") + ECHO_PORT.to_bytes(2, "big"))
        rep = c.recv(10)
        if len(rep) < 2 or rep[1] != 0:
            return False
        c.sendall(b"ping\n")
        return c.recv(16) == b"pong\n"


def tcp_ping(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
            c.sendall(b"ping\n")
            return c.recv(16) == b"pong\n"
    except OSError:
        return False


def forward(base: list, flag: list, probe) -> tuple[bool, str]:
    p = subprocess.Popen([*base, "-N", "-o", "ExitOnForwardFailure=yes", *flag, "lab0"], env=ENV,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(0.8)
        if p.poll() is not None:
            return False, p.stderr.read().strip()
        try:
            ok = probe()
        except OSError as e:
            ok = False
            return ok, str(e)
        return ok, "pong" if ok else "no pong"
    finally:
        p.terminate()
        p.wait()


def last_receive() -> dict:
    log = LAB / "inbox/receive.log"
    if not log.exists():
        return {}
    return dict(kv.split("=", 1) for kv in log.read_text().splitlines()[-1].split()[1:])


def ops(key: str) -> list:
    """Ten things someone holding the key might try. Each returns (done, evidence):
    done means the thing actually happened, checked on the far side."""
    kc = ["-F", str(LAB / "keytest.conf"), "-i", str(LAB / f"id_{key}")]
    base = [BIN / "ssh", *kc]
    payload = b"backup manifest\n" * 64
    rd = str(LAB / "receive-docs")

    def backup():
        n = len(list((LAB / "inbox").glob("doc-*")))
        r = run([*base, "lab0", rd], input=payload.decode())
        docs = sorted((LAB / "inbox").glob("doc-*"))
        ok = len(docs) == n + 1 and docs[-1].read_bytes() == payload
        return ok, (r.stdout + r.stderr).strip()

    def command():
        r = run([*base, "lab0", "id -un"], stdin=subprocess.DEVNULL)
        return r.stdout.strip() == getpass.getuser(), (r.stdout + r.stderr).strip()

    def shell():
        r = run([*base, "-tt", "lab0"], input="tty; exit\n")
        return "/dev/pts/" in r.stdout, (r.stdout + r.stderr).strip()[-120:]

    def local_fwd():
        return forward(base, ["-L", f"127.0.0.1:18080:127.0.0.1:{ECHO_PORT}"], lambda: tcp_ping(18080))

    def remote_fwd():
        return forward(base, ["-R", f"127.0.0.1:18081:127.0.0.1:{ECHO_PORT}"], lambda: tcp_ping(18081))

    def dynamic_fwd():
        return forward(base, ["-D", "127.0.0.1:18082"], lambda: socks_ping(18082))

    def stdio_fwd():
        r = run([*base, "-W", f"127.0.0.1:{ECHO_PORT}", "lab0"], input="ping\n")
        return r.stdout.strip() == "pong", (r.stdout + r.stderr).strip()

    def agent():
        sock = LAB / "agent.sock"
        if not sock.exists():
            r = run([BIN / "ssh-agent", "-a", str(sock)])
            pid = [w for w in r.stdout.replace(";", " ").split() if w.startswith("SSH_AGENT_PID=")][0].split("=")[1]
            (LAB / "agent.pid").write_text(pid)
        env = {**ENV, "SSH_AUTH_SOCK": str(sock)}
        log = LAB / "inbox/receive.log"
        before = len(log.read_text().splitlines()) if log.exists() else 0
        # A shell would answer the test itself; under a forced command only receive-docs runs,
        # and it records whether an agent socket reached it.
        r = subprocess.run([*base, "-A", "lab0", 'test -S "$SSH_AUTH_SOCK" && echo agent-forwarded'], env=env,
                           text=True, capture_output=True, input="probe\n", timeout=30)
        after = len(log.read_text().splitlines()) if log.exists() else 0
        seen = "agent-forwarded" in r.stdout or (after > before and last_receive().get("agent") == "yes")
        return seen, (r.stdout + r.stderr).strip()

    def scp_up():
        dst = LAB / "inbox" / f"scp-probe-{key}-{time.monotonic_ns()}.txt"
        r = run([BIN / "scp", *kc, str(LAB / "srv/hello.txt"), f"lab0:{dst}"], timeout=8)
        ok = dst.exists() and dst.read_bytes() == (LAB / "srv/hello.txt").read_bytes()
        return ok, (r.stdout + r.stderr).strip()[-120:]

    def sftp_get():
        dst = LAB / f"got-{key}.txt"
        dst.unlink(missing_ok=True)
        r = run([BIN / "sftp", *kc, "-b", "-", "lab0"], input=f"get {LAB}/srv/hello.txt {dst}\n", timeout=8)
        ok = dst.exists() and dst.read_bytes() == (LAB / "srv/hello.txt").read_bytes()
        return ok, (r.stdout + r.stderr).strip()[-120:]

    return [("backup", "決めたバックアップ受け取り", backup), ("command", "任意のコマンド (id -un)", command),
            ("shell", "対話シェル（端末つき）", shell), ("local_fwd", "ポート転送 -L", local_fwd),
            ("remote_fwd", "逆向き転送 -R", remote_fwd), ("dynamic_fwd", "SOCKS 転送 -D", dynamic_fwd),
            ("stdio_fwd", "踏み台中継 -W（ProxyJump）", stdio_fwd), ("agent", "エージェント転送 -A", agent),
            ("scp_up", "scp でアップロード", scp_up), ("sftp_get", "sftp でダウンロード", sftp_get)]


def restrict(a) -> None:
    rows = []
    for op, label, fn in ops(a.key):
        results = []
        for _ in range(a.reps):
            try:
                done, evidence = fn()
            except subprocess.TimeoutExpired as e:
                # e.g. scp/sftp under a forced command: the far side never speaks SFTP
                done, evidence = False, f"no answer within {e.timeout:.0f} s"
            results.append(done)
        if len(set(results)) != 1:
            die(f"{op}: not repeatable {results}")
        rows.append({"op": op, "label": label, "allowed": results[0], "reps": a.reps,
                     "evidence": " ".join(evidence.split())[:160]})
        print(f"  {'ALLOWED' if results[0] else 'denied ':7}  {label:28}  {' '.join(evidence.split())[:52]}")
    denied = sum(not r["allowed"] for r in rows)
    expect = {"plain": 0, "restricted": 9, "wrongfrom": 10}[a.key]
    write(a.out, {"metric": "restrict", "key": a.key, "ops": len(rows), "denied": denied, "rows": rows})
    print(f"key {a.key}: {denied} of {len(rows)} denied ({a.reps} tries each, same answer every time)")
    if denied != expect:
        die(f"key {a.key}: expected {expect} denied, got {denied}")
    if a.key == "restricted" and not rows[0]["allowed"]:
        die("the restricted key must still do its one job (backup)")


def mux(a) -> None:
    """Show the master connection without opening a new one: -O check, then -O conninfo
    (host-key fingerprint lines dropped)."""
    for op in ("check", "conninfo"):
        r = run(ssh(a.conf, "-O", op, a.host))
        text = "\n".join(l for l in (r.stdout + r.stderr).splitlines() if "SHA256" not in l)
        print(f"$ ssh -F {a.conf}/ssh_config -O {op} {a.host}\n{text}", flush=True)
        if r.returncode:
            die(f"-O {op} failed")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("up").set_defaults(fn=up)
    sub.add_parser("down").set_defaults(fn=down)
    sub.add_parser("serve-proxy").set_defaults(fn=lambda _: serve_proxy())
    sub.add_parser("serve-echo").set_defaults(fn=lambda _: serve_echo())
    p = sub.add_parser("latency")
    p.add_argument("--conf", choices=["before", "after"], required=True)
    p.add_argument("--host", choices=list(HOSTS), required=True)
    p.add_argument("-n", type=int, default=200)
    p.add_argument("--warmup", type=int, default=10)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=latency)
    p = sub.add_parser("mux")
    p.add_argument("--conf", choices=["before", "after"], default="after")
    p.add_argument("--host", choices=list(HOSTS), default="lab0")
    p.set_defaults(fn=mux)
    p = sub.add_parser("scp")
    p.add_argument("--conf", choices=["before", "after"], required=True)
    p.add_argument("--host", choices=list(HOSTS), required=True)
    p.add_argument("--files", type=int, default=100)
    p.add_argument("--reps", type=int, default=10)
    p.add_argument("--warmup", type=int, default=1)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=scp)
    p = sub.add_parser("restrict")
    p.add_argument("--key", choices=["plain", "restricted", "wrongfrom"], required=True)
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=restrict)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
