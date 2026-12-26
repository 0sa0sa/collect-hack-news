"""Git-over-HTTP lab inside the sandbox container: one synthetic repository, one
Python HTTP server on loopback that serves it two ways, a delay proxy, and the
measurements.

    python3 lab/lab.py up         # repo (1000 commits), server :8080, delay proxy :8099 (RTT 20 ms)
    python3 lab/lab.py clone --mode smart --variant packed --rtt 0 --reps 10 --out results/before/x.json
    python3 lab/lab.py nofiles    # dumb clone of a repo without info/refs must fail
    python3 lab/lab.py incr --mode dumb --policy repack-all --reps 10 --out results/after/y.json
    python3 lab/lab.py publish --out results/after/publish.json
    python3 lab/lab.py down

The same server process answers both protocols, so the server code is held fixed:
  dumb  http://127.0.0.1:8080/<repo>.git        plain static files (SimpleHTTPRequestHandler)
  smart http://127.0.0.1:8080/smart/<repo>.git  CGI to `git http-backend` (what forges run)
Every request is logged as one JSON line (path, status, bytes in/out, connection id),
so requests and bytes per clone come from the server's own log.

Everything lives in /tmp/lab. Every clone/fetch is checked (HEAD hash, commit count,
fsck on the first and last rep, and that the protocol on the wire is the one asked
for); any mismatch prints SANITY FAIL and exits 1.
"""
import argparse
import asyncio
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
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

LAB = Path("/tmp/lab")
WWW = LAB / "www"
LOG = LAB / "access.jsonl"
HTTP_PORT, PROXY_PORT = 8080, 8099
ONE_WAY_S = 0.010  # proxy holds every chunk 10 ms each way: RTT 20 ms
COMMITS, EXTRA = 1000, 5
DIRS, FILES_PER_DIR = 12, 20
GIT_ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/tmp/home", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_TERMINAL_PROMPT": "0", "LANG": "C.UTF-8"}


def die(msg: str) -> None:
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(1)


def git(*args, cwd=None, check=True, input=None) -> str:
    p = subprocess.run(["git", *args], cwd=cwd, env=GIT_ENV, capture_output=True, input=input, timeout=600)
    if check and p.returncode:
        die(f"git {' '.join(map(str, args))}: {p.stderr.decode(errors='replace').strip()}")
    return p.stdout.decode(errors="replace").strip()


def summary(xs: list[float], nd=4) -> dict:
    s = sorted(xs)
    return {"n": len(s), "median": round(statistics.median(s), nd), "min": round(s[0], nd), "max": round(s[-1], nd)}


# ---- synthetic repository ----

WORDS = ("let mut value index buffer count parse render config error result return match"
         " option some none node tree commit object hash path file read write open close").split()


def gen_line(rng: random.Random) -> str:
    n = rng.randint(3, 9)
    return "    " + " ".join(rng.choice(WORDS) for _ in range(n)) + ";"


def fast_import_stream(rng: random.Random, files: dict, start: int, count: int, parent: str | None) -> bytes:
    """`count` commits; each edits 1-3 files (replace or insert 1-5 lines). Fixed author
    and dates, so the hashes are the same on every run."""
    out = []
    for i in range(start, start + count):
        if i == 0:
            touched = list(files)
            for p in touched:
                files[p] = [f"// {p}"] + [gen_line(rng) for _ in range(rng.randint(60, 140))]
        else:
            touched = rng.sample(list(files), rng.randint(1, 3))
            for p in touched:
                lines = files[p]
                for _ in range(rng.randint(1, 5)):
                    k = rng.randrange(1, len(lines) + 1)
                    if rng.random() < 0.5 and k < len(lines):
                        lines[k] = gen_line(rng)
                    else:
                        lines.insert(k, gen_line(rng))
        msg = f"change {i}: edit {', '.join(touched)}\n".encode()
        ts = 1735689600 + i * 3600
        out.append(b"commit refs/heads/main\n")
        out.append(f"committer lab <> {ts} +0000\n".encode())
        out.append(b"data %d\n%s" % (len(msg), msg))
        if i == start and parent:
            out.append(f"from {parent}\n".encode())
        for p in touched:
            data = ("\n".join(files[p]) + "\n").encode()
            out.append(f"M 100644 inline {p}\n".encode())
            out.append(b"data %d\n%s\n" % (len(data), data))
        out.append(b"\n")
    return b"".join(out)


def build_repos() -> dict:
    rng = random.Random(20261227)
    files = {f"src/mod{d:02d}/file{f:02d}.rs": [] for d in range(DIRS) for f in range(FILES_PER_DIR)}
    packed = WWW / "repo-packed.git"
    git("init", "-q", "--bare", "-b", "main", str(packed))
    git("fast-import", "--quiet", cwd=packed, input=fast_import_stream(rng, files, 0, COMMITS, None))
    # fast-import only deltas a file against its previous version; -f recomputes deltas the way
    # `git gc --aggressive` or a fresh pack-objects would (without it the pack is ~3.5x larger)
    git("repack", "-q", "-a", "-d", "-f", cwd=packed)
    git("gc", "-q", "--prune=now", cwd=packed)  # one pack, packed refs
    git("update-server-info", cwd=packed)
    head = git("rev-parse", "main", cwd=packed)
    # loose: same objects, every one a separate file (what a bare repo that only ever received small pushes looks like)
    loose = WWW / "repo-loose.git"
    shutil.copytree(packed, loose)
    for pack in (loose / "objects/pack").glob("*.pack"):
        data = pack.read_bytes()
        for f in (loose / "objects/pack").iterdir():
            f.unlink()
        git("unpack-objects", "-q", cwd=loose, input=data)
    git("update-server-info", cwd=loose)
    # no-info: packed, but without the two files dumb HTTP needs
    noinfo = WWW / "repo-noinfo.git"
    shutil.copytree(packed, noinfo)
    (noinfo / "info/refs").unlink()
    (noinfo / "objects/info/packs").unlink()
    # the update: 5 more commits on top, in a separate repo that `incr` pushes from
    scratch = LAB / "update.git"
    shutil.copytree(packed, scratch)
    git("fast-import", "--quiet", cwd=scratch, input=fast_import_stream(rng, files, COMMITS, EXTRA, head))
    new_head = git("rev-parse", "main", cwd=scratch)
    # client baseline for incremental fetches: a full local copy of the 1000-commit history
    git("clone", "-q", "--no-local", str(packed), str(LAB / "client-base"))
    return {"head": head, "tree": git("rev-parse", "main^{tree}", cwd=packed), "new_head": new_head}


def count_objects(repo: Path) -> dict:
    kv = dict(line.split(": ", 1) for line in git("count-objects", "-v", cwd=repo).splitlines())
    files = [p for p in repo.rglob("*") if p.is_file()]
    return {"loose_objects": int(kv["count"]), "packs": int(kv["packs"]),
            "packed_objects": int(kv["in-pack"]), "files": len(files), "bytes": sum(p.stat().st_size for p in files)}


# ---- server ----

class Counting:
    def __init__(self, f):
        self.f, self.n = f, 0

    def read(self, *a):
        d = self.f.read(*a)
        self.n += len(d)
        return d

    def readline(self, *a):
        d = self.f.readline(*a)
        self.n += len(d)
        return d

    def write(self, d):
        self.n += len(d)
        return self.f.write(d)

    def __getattr__(self, k):
        return getattr(self.f, k)


LOG_LOCK = threading.Lock()
CONN_ID = [0]


def log(rec: dict) -> None:
    with LOG_LOCK, LOG.open("a") as f:
        f.write(json.dumps(rec) + "\n")


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive, like Caddy or nginx

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WWW), **kw)

    def setup(self):
        super().setup()
        # Go's net/http (Caddy) sets TCP_NODELAY on every connection; without it Nagle's
        # algorithm holds the body behind the header write and each small response waits.
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.rfile, self.wfile = Counting(self.rfile), Counting(self.wfile)
        with LOG_LOCK:
            CONN_ID[0] += 1
            self.conn = CONN_ID[0]

    def log_message(self, *a):
        pass

    def send_response(self, code, message=None):
        self.status = code
        super().send_response(code, message)

    def handle_one_request(self):
        i0, o0, self.status = self.rfile.n, self.wfile.n, None
        super().handle_one_request()
        if self.status is not None:
            t = time.perf_counter() - getattr(self, "t0", time.perf_counter())
            log({"conn": self.conn, "method": self.command, "path": self.path, "status": self.status,
                 "in": self.rfile.n - i0, "out": self.wfile.n - o0, "server_ms": round(t * 1000, 3)})

    def parse_request(self):
        self.t0 = time.perf_counter()  # request line read; until the response is written = server time
        return super().parse_request()

    def do_GET(self):
        if self.path.startswith("/smart/"):
            return self.cgi()
        return super().do_GET()

    def do_POST(self):
        if self.path.startswith("/smart/"):
            return self.cgi()
        self.send_error(405)

    def body(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            parts = []
            while True:
                n = int(self.rfile.readline().strip().split(b";")[0], 16)
                if n == 0:
                    self.rfile.readline()
                    return b"".join(parts)
                parts.append(self.rfile.read(n))
                self.rfile.readline()
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def cgi(self):
        u = urlsplit(self.path)
        body = self.body()
        env = {**GIT_ENV, "GIT_PROJECT_ROOT": str(WWW), "GIT_HTTP_EXPORT_ALL": "1",
               "PATH_INFO": unquote(u.path[len("/smart"):]), "QUERY_STRING": u.query,
               "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers.get("Content-Type", ""),
               "CONTENT_LENGTH": str(len(body)), "REMOTE_ADDR": "127.0.0.1", "SERVER_PROTOCOL": "HTTP/1.1"}
        for k, v in self.headers.items():
            env["HTTP_" + k.upper().replace("-", "_")] = v
        p = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True)
        sep = b"\r\n\r\n" if b"\r\n\r\n" in p.stdout else b"\n\n"
        head, _, out = p.stdout.partition(sep)
        status, headers = 200, []
        for line in head.decode("latin-1").splitlines():
            k, _, v = line.partition(":")
            if k.lower() == "status":
                status = int(v.split()[0])
            elif k:
                headers.append((k, v.strip()))
        self.send_response(status)
        for k, v in headers:
            if k.lower() != "content-length":
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


async def proxy_conn(cr, cw):
    sr, sw = await asyncio.open_connection("127.0.0.1", HTTP_PORT)
    loop = asyncio.get_running_loop()

    async def pipe(r, w):
        q = asyncio.Queue()

        async def rd():
            while True:
                d = await r.read(65536)
                await q.put((loop.time() + ONE_WAY_S, d))
                if not d:
                    return

        async def wr():
            while True:
                t, d = await q.get()
                if t > loop.time():
                    await asyncio.sleep(t - loop.time())
                if not d:
                    try:
                        w.write_eof()
                    except OSError:
                        pass
                    return
                w.write(d)
                await w.drain()
        await asyncio.gather(rd(), wr())

    try:
        await asyncio.gather(pipe(cr, sw), pipe(sr, cw))
    except (ConnectionError, OSError):
        pass
    finally:
        cw.close()
        sw.close()


def serve() -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def main():
        p = await asyncio.start_server(proxy_conn, "127.0.0.1", PROXY_PORT)
        async with p:
            await p.serve_forever()
    asyncio.run(main())


# ---- commands ----

def wait_port(port: int) -> None:
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    die(f"nothing listening on :{port}")


def cmd_up(a) -> None:
    cmd_down(a, quiet=True)
    if LAB.exists():
        shutil.rmtree(LAB)
    WWW.mkdir(parents=True)
    Path("/tmp/home").mkdir(exist_ok=True)
    t = time.perf_counter()
    meta = build_repos()
    meta["build_s"] = round(time.perf_counter() - t, 2)
    (LAB / "meta.json").write_text(json.dumps(meta))
    with open(LAB / "server.out", "w") as out:
        p = subprocess.Popen([sys.executable, __file__, "serve"], stdin=subprocess.DEVNULL, stdout=out,
                             stderr=out, start_new_session=True)
    (LAB / "server.pid").write_text(str(p.pid))
    wait_port(HTTP_PORT)
    wait_port(PROXY_PORT)
    print(git("--version"))
    print(f"synthetic repo: {COMMITS} commits, {DIRS * FILES_PER_DIR} files, HEAD {meta['head'][:12]} (built in {meta['build_s']} s)")
    for name in ("repo-packed.git", "repo-loose.git", "repo-noinfo.git"):
        c = count_objects(WWW / name)
        print(f"  {name:16} loose objects {c['loose_objects']:5}  packs {c['packs']}  files {c['files']:5}  {c['bytes'] / 1e6:6.2f} MB")
    print(f"server :{HTTP_PORT} (dumb = static files, /smart/ = git http-backend), delay proxy :{PROXY_PORT} (RTT 20 ms)")


def cmd_down(a, quiet=False) -> None:
    pid = LAB / "server.pid"
    if pid.exists():
        try:
            os.killpg(int(pid.read_text()), signal.SIGTERM)
        except ProcessLookupError:
            pass
        pid.unlink()
        if not quiet:
            print("server stopped")
    if not quiet:
        shutil.rmtree(LAB, ignore_errors=True)
        print("lab removed")


def url(mode: str, repo: str, rtt: int) -> str:
    port = PROXY_PORT if rtt else HTTP_PORT
    return f"http://127.0.0.1:{port}/{'smart/' if mode == 'smart' else ''}{repo}.git"


def log_since(offset: int) -> tuple[list[dict], int]:
    time.sleep(0.1)  # let the server finish its last log line
    with LOG.open() as f:
        f.seek(offset)
        data = f.read()
        return [json.loads(l) for l in data.splitlines() if l], f.tell()


def log_end() -> int:
    return LOG.stat().st_size if LOG.exists() else 0


def kind(path: str) -> str:
    p = urlsplit(path).path
    if p.startswith("/smart/"):
        return "upload-pack" if p.endswith("/git-upload-pack") else "smart info/refs"
    if p.endswith("/info/refs"):
        return "info/refs"
    if p.endswith("/HEAD"):
        return "HEAD"
    if "alternates" in p:
        return "alternates"
    if p.endswith("objects/info/packs"):
        return "objects/info/packs"
    if p.endswith(".idx"):
        return "pack .idx"
    if p.endswith(".pack"):
        return "pack .pack"
    if "/objects/" in p and len(p.rsplit("/", 1)[-1]) == 38:
        return "loose object"
    return "other"


def tally(recs: list[dict]) -> dict:
    by = {}
    for r in recs:
        k = kind(r["path"])
        by.setdefault(k, {"requests": 0, "bytes_out": 0, "404": 0})
        by[k]["requests"] += 1
        by[k]["bytes_out"] += r["out"]
        by[k]["404"] += r["status"] == 404
    return {"requests": len(recs), "bytes_out": sum(r["out"] for r in recs), "bytes_in": sum(r["in"] for r in recs),
            "connections": len({r["conn"] for r in recs}), "status_404": sum(r["status"] == 404 for r in recs),
            "server_s": round(sum(r.get("server_ms", 0) for r in recs) / 1000, 4), "by_kind": by}


def check_protocol(mode: str, t: dict) -> None:
    kinds = t["by_kind"]
    if mode == "smart" and ("upload-pack" not in kinds or set(kinds) - {"upload-pack", "smart info/refs"}):
        die(f"smart clone did not go through git-upload-pack: {kinds}")
    if mode == "dumb" and ("upload-pack" in kinds or "smart info/refs" in kinds):
        die(f"dumb clone reached git-upload-pack: {kinds}")


def verify(dest: Path, head: str, commits: int, fsck: bool) -> None:
    got = git("rev-parse", "HEAD", cwd=dest)
    if got != head:
        die(f"{dest}: HEAD {got[:12]} != expected {head[:12]}")
    n = int(git("rev-list", "--count", "HEAD", cwd=dest))
    if n != commits:
        die(f"{dest}: {n} commits, expected {commits}")
    if fsck:
        git("fsck", "--no-progress", "--no-dangling", cwd=dest)
        if git("status", "--porcelain", cwd=dest):
            die(f"{dest}: worktree differs from HEAD")


def cmd_clone(a) -> None:
    meta = json.loads((LAB / "meta.json").read_text())
    u = url(a.mode, f"repo-{a.variant}", a.rtt)
    samples, rows = [], []
    for i in range(a.warmup + a.reps):
        dest = LAB / "clone"
        shutil.rmtree(dest, ignore_errors=True)
        off = log_end()
        t = time.perf_counter()
        p = subprocess.run(["git", "clone", "-q", u, str(dest)], env=GIT_ENV, capture_output=True, timeout=600)
        wall = time.perf_counter() - t
        if p.returncode:
            die(f"clone {u} failed: {p.stderr.decode(errors='replace').strip()}")
        recs, _ = log_since(off)
        tl = tally(recs)
        check_protocol(a.mode, tl)
        verify(dest, meta["head"], COMMITS, fsck=(i == 0 or i == a.warmup + a.reps - 1))
        if i >= a.warmup:
            samples.append(wall)
            rows.append({"wall_s": round(wall, 4), **{k: tl[k] for k in ("requests", "bytes_out", "bytes_in", "connections", "status_404", "server_s")}})
            last = tl
    res = {"mode": a.mode, "variant": a.variant, "rtt_ms": a.rtt, "url": u, "warmup": a.warmup, "reps": rows,
           "wall_s": summary(samples), "requests": summary([r["requests"] for r in rows], 0),
           "bytes_out": summary([r["bytes_out"] for r in rows], 0), "last_by_kind": last["by_kind"]}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    s, rq, b = res["wall_s"], res["requests"], res["bytes_out"]
    print(f"{a.mode:5} {a.variant:6} RTT {a.rtt:2d} ms: {a.reps} clones (+{a.warmup} warm-up)  median {s['median']:.3f} s"
          f" (min {s['min']:.3f}, max {s['max']:.3f})")
    print(f"  requests {rq['median']:.0f} (min {rq['min']:.0f}, max {rq['max']:.0f})  bytes to client {b['median'] / 1e6:.2f} MB"
          f"  connections {rows[-1]['connections']}  404s {rows[-1]['status_404']}  server busy {rows[-1]['server_s']:.2f} s")
    print("  " + ", ".join(f"{k} x{v['requests']}" for k, v in sorted(last["by_kind"].items())))
    print(f"all {a.warmup + a.reps} clones verified (HEAD {meta['head'][:12]}, {COMMITS} commits, fsck ok)")


def cmd_nofiles(a) -> None:
    for name in ("repo-noinfo", "repo-packed"):
        print(f"$ ls {name}.git/info {name}.git/objects/info")
        print("  " + " ".join(sorted(p.name for p in (WWW / f"{name}.git/info").iterdir())) + " | "
              + " ".join(sorted(p.name for p in (WWW / f"{name}.git/objects/info").iterdir())))
    dest = LAB / "clone-noinfo"
    shutil.rmtree(dest, ignore_errors=True)
    off = log_end()
    p = subprocess.run(["git", "clone", "-q", url("dumb", "repo-noinfo", 0), str(dest)], env=GIT_ENV,
                       capture_output=True, timeout=120)
    recs, _ = log_since(off)
    err = p.stderr.decode(errors="replace").strip()
    print(f"dumb clone without info/refs: exit {p.returncode}: {err.splitlines()[-1] if err else ''}")
    for r in recs:
        print(f"  {r['method']} {r['path']} -> {r['status']}")
    if p.returncode == 0:
        die("clone without info/refs succeeded; the workload is not what we think")
    print("clone failed as expected")
    print("$ head -3 repo-packed.git/info/refs; cat repo-packed.git/objects/info/packs")
    print((WWW / "repo-packed.git/info/refs").read_text().strip()[:200])
    print((WWW / "repo-packed.git/objects/info/packs").read_text().strip())


POLICIES = {
    "push": [],                                   # objects arrive (loose), nothing else runs
    "update-server-info": [["update-server-info"]],  # what hooks/post-update.sample does
    "repack-incr": [["repack", "-q", "-d"]],      # pack only the new loose objects (also updates server info)
    "repack-all": [["repack", "-q", "-a", "-d"]],  # rewrite everything into one pack (also updates server info)
}


def cmd_incr(a) -> None:
    meta = json.loads((LAB / "meta.json").read_text())
    srv = WWW / "repo-incr.git"
    samples, rows = [], []
    expect_head, expect_n = (meta["head"], COMMITS) if a.policy == "push" and a.mode == "dumb" else (meta["new_head"], COMMITS + EXTRA)
    for i in range(a.warmup + a.reps):
        shutil.rmtree(srv, ignore_errors=True)
        shutil.copytree(WWW / "repo-packed.git", srv)
        git("push", "-q", str(srv), "main:main", cwd=LAB / "update.git")  # receive-pack: <100 objects stay loose
        pushed_loose = count_objects(srv)["loose_objects"]
        if pushed_loose == 0:
            die("push left no loose objects; the workload is not a small push")
        for cmd in POLICIES[a.policy]:
            git(*cmd, cwd=srv)
        dest = LAB / "client"
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(LAB / "client-base", dest)
        git("remote", "set-url", "origin", url(a.mode, "repo-incr", a.rtt), cwd=dest)
        off = log_end()
        t = time.perf_counter()
        p = subprocess.run(["git", "fetch", "-q", "origin"], cwd=dest, env=GIT_ENV, capture_output=True, timeout=600)
        wall = time.perf_counter() - t
        if p.returncode:
            die(f"fetch failed: {p.stderr.decode(errors='replace').strip()}")
        git("merge", "-q", "--ff-only", "origin/main", cwd=dest)
        recs, _ = log_since(off)
        tl = tally(recs)
        check_protocol(a.mode, tl)
        verify(dest, expect_head, expect_n, fsck=(i == 0 or i == a.warmup + a.reps - 1))
        if i >= a.warmup:
            samples.append(wall)
            rows.append({"wall_s": round(wall, 4), **{k: tl[k] for k in ("requests", "bytes_out", "bytes_in", "connections", "status_404", "server_s")}})
            last = tl
    srv_stats = count_objects(srv)
    res = {"mode": a.mode, "policy": a.policy, "rtt_ms": a.rtt, "new_commits": EXTRA, "warmup": a.warmup, "reps": rows,
           "wall_s": summary(samples), "requests": summary([r["requests"] for r in rows], 0),
           "bytes_out": summary([r["bytes_out"] for r in rows], 0), "last_by_kind": last["by_kind"],
           "client_head_is_new": expect_head == meta["new_head"], "loose_objects_after_push": pushed_loose,
           "server_after_policy": srv_stats}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    s, rq, b = res["wall_s"], res["requests"], res["bytes_out"]
    print(f"{a.mode:5} after push of {EXTRA} commits, server runs [{a.policy}]: {a.reps} fetches  median {s['median']:.3f} s"
          f"  requests {rq['median']:.0f}  bytes to client {b['median'] / 1e3:.1f} kB")
    print("  " + ", ".join(f"{k} x{v['requests']}" for k, v in sorted(last["by_kind"].items())))
    state = "NEW head" if res["client_head_is_new"] else "OLD head (server info not updated: fetch sees nothing new)"
    print(f"all {a.warmup + a.reps} fetches verified: client at {state}, {expect_n} commits")


def cmd_shallow(a) -> None:
    """`git clone --depth 1`: needs a server that can cut history, i.e. smart HTTP."""
    meta = json.loads((LAB / "meta.json").read_text())
    res = {}
    for mode in ("dumb", "smart"):
        dest = LAB / f"shallow-{mode}"
        shutil.rmtree(dest, ignore_errors=True)
        off = log_end()
        p = subprocess.run(["git", "clone", "-q", "--depth", "1", url(mode, "repo-packed", 0), str(dest)],
                           env=GIT_ENV, capture_output=True, timeout=120)
        recs, _ = log_since(off)
        tl = tally(recs)
        err = p.stderr.decode(errors="replace").strip()
        res[mode] = {"exit": p.returncode, "error": err.splitlines()[-1] if err else "", "requests": tl["requests"],
                     "bytes_out": tl["bytes_out"]}
        if p.returncode == 0:
            verify(dest, meta["head"], 1, fsck=True)
            res[mode]["commits"] = 1
        print(f"{mode:5} clone --depth 1: exit {p.returncode}  requests {tl['requests']}  bytes to client"
              f" {tl['bytes_out'] / 1e3:.1f} kB  {res[mode]['error']}")
    if res["dumb"]["exit"] == 0 or res["smart"]["exit"] != 0:
        die("expected dumb --depth 1 to fail and smart --depth 1 to work")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print("shallow: dumb refuses, smart sends 1 commit")


def cmd_publish(a) -> None:
    res = {name: count_objects(WWW / f"repo-{name}.git") for name in ("packed", "loose")}
    for name, c in res.items():
        print(f"static files to upload, {name:6}: {c['files']:5} files, {c['bytes'] / 1e6:.2f} MB"
              f" ({c['loose_objects']} loose objects, {c['packs']} pack)")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print("publish sizes written")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("up")
    sub.add_parser("down")
    sub.add_parser("serve")
    sub.add_parser("nofiles")
    c = sub.add_parser("clone")
    c.add_argument("--mode", choices=["dumb", "smart"], required=True)
    c.add_argument("--variant", choices=["packed", "loose"], default="packed")
    c.add_argument("--rtt", type=int, choices=[0, 20], default=0)
    c.add_argument("--reps", type=int, default=10)
    c.add_argument("--warmup", type=int, default=1)
    c.add_argument("--out", required=True)
    i = sub.add_parser("incr")
    i.add_argument("--mode", choices=["dumb", "smart"], required=True)
    i.add_argument("--policy", choices=list(POLICIES), default="push")
    i.add_argument("--rtt", type=int, choices=[0, 20], default=0)
    i.add_argument("--reps", type=int, default=10)
    i.add_argument("--warmup", type=int, default=1)
    i.add_argument("--out", required=True)
    sh = sub.add_parser("shallow")
    sh.add_argument("--out", required=True)
    p = sub.add_parser("publish")
    p.add_argument("--out", required=True)
    a = ap.parse_args()
    {"up": cmd_up, "down": cmd_down, "serve": lambda a: serve(), "nofiles": cmd_nofiles, "clone": cmd_clone,
     "incr": cmd_incr, "publish": cmd_publish, "shallow": cmd_shallow}[a.cmd](a)


if __name__ == "__main__":
    main()
