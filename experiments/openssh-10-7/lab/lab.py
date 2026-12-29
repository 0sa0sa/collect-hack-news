"""OpenSSH 10.6p2 vs 10.7p1 inside the sandbox container: what the 10.7 release notes
say changed, measured with both builds (same OpenSSL 3.5.10 libcrypto, same machine).

    python3 lab/lab.py defaults  --ver after --out results/after/defaults.json   # bare ssh-keygen, ssh -G defaults
    python3 lab/lab.py keybench  --ver after -n 20 --out results/after/keybench.json
    python3 lab/lab.py up        --ver before,after                              # sshd per version on loopback
    python3 lab/lab.py handshake --ver after -n 50 --out results/after/handshake.json
    python3 lab/lab.py cross     --out results/after/cross.json                  # 10.6 <-> 10.7, default algorithms
    python3 lab/lab.py bulk      --ver after --out results/after/bulk.json
    python3 lab/lab.py glob      --ver after --out results/after/glob.json       # '*' in a command-line hostname
    python3 lab/lab.py keyscan   --ver after --out results/after/keyscan.json    # ssh-keyscan -O json (new in 10.7)
    python3 lab/lab.py down

Every key (host and user) is made here by the version's own ssh-keygen under /tmp/lab
and dies with the container; nothing under /tmp/lab is copied to /work/out. Every
measured call is checked (exit code, output, negotiated algorithm, byte count); a wrong
result prints "SANITY FAIL" and exits 1.
"""
import argparse
import base64
import getpass
import json
import os
import re
import shutil
import signal
import socket
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

LAB = Path("/tmp/lab")
CACHE = Path("/work/cache")
VERS = {"before": "10.6p2", "after": "10.7p1", "after3": "10.7p1"}
# after3: a second 10.7p1 sshd with only the three host key types 10.6p2 has (control for
# "is 10.7's sshd slower, or is it the extra ssh-mldsa87-p384 host key it loads?")
PORTS = {"before": 2206, "after": 2207, "after3": 2208}
# name -> (ssh-keygen -t args, signature / host key algorithm name)
TYPES = {
    "ed25519": (["-t", "ed25519"], "ssh-ed25519"),
    "ecdsa384": (["-t", "ecdsa", "-b", "384"], "ecdsa-sha2-nistp384"),
    "mldsa44-ed25519": (["-t", "mldsa44-ed25519"], "ssh-mldsa44-ed25519"),
    "mldsa87-p384": (["-t", "mldsa87-p384"], "ssh-mldsa87-p384"),
}
SHORT = {"ed25519": "ED25519", "ecdsa384": "ECDSA", "mldsa44-ed25519": "MLDSA44-ED25519", "mldsa87-p384": "MLDSA87-P384"}
USER = getpass.getuser()


def die(msg: str) -> None:
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(1)


def bin_(ver: str, name: str) -> str:
    sub = "sbin" if name == "sshd" else "bin"
    return str(CACHE / f"openssh-{VERS[ver]}" / sub / name)


def run(cmd, **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture_output", True)
    kw.setdefault("timeout", 60)
    return subprocess.run([str(c) for c in cmd], text=True, **kw)


def supported(ver: str) -> list[str]:
    keys = run([bin_(ver, "ssh"), "-Q", "key"]).stdout.split()
    return [t for t, (_, alg) in TYPES.items() if alg in keys]


ALIAS = "@libssh.org"  # curve25519-sha256 has a second, vendor-suffixed name with this suffix


def no_alias(x):
    """Drop the libssh.org alias of curve25519-sha256 from algorithm lists: the site's privacy gate
    reads name@domain as a mail address. Only that alias is dropped; it names the same KEX."""
    if isinstance(x, list):
        return [no_alias(v) for v in x if not (isinstance(v, str) and v.endswith(ALIAS))]
    if isinstance(x, dict):
        return {k: no_alias(v) for k, v in x.items()}
    return x


def summary(xs: list[float]) -> dict:
    s = sorted(xs)
    return {"n": len(s), "median": round(statistics.median(s), 3), "min": round(s[0], 3), "max": round(s[-1], 3),
            "p95": round(s[max(0, int(len(s) * 0.95 + 0.5) - 1)], 3), "mean": round(statistics.fmean(s), 3)}


def write(out: str, doc: dict) -> None:
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


def keygen(ver: str, t: str, path: Path, comment: str) -> None:
    for p in (path, path.with_suffix(".pub")):
        p.unlink(missing_ok=True)
    r = run([bin_(ver, "ssh-keygen"), "-q", *TYPES[t][0], "-N", "", "-C", comment, "-f", path])
    if r.returncode:
        die(f"{VERS[ver]} ssh-keygen {t} failed: {r.stderr.strip()}")


def blob(pub: Path) -> bytes:
    return base64.b64decode(pub.read_text().split()[1])


def sstr(b: bytes, i: int) -> tuple[bytes, int]:
    n = struct.unpack(">I", b[i:i + 4])[0]
    return b[i + 4:i + 4 + n], i + 4 + n


def sshsig(path: Path) -> tuple[str, int]:
    """(signature algorithm, signature blob bytes) from an armored SSHSIG file."""
    lines = path.read_text().strip().splitlines()
    if lines[0] != "-----BEGIN SSH SIGNATURE-----":
        die(f"{path} is not an SSH signature")
    b = base64.b64decode("".join(lines[1:-1]))
    if b[:6] != b"SSHSIG":
        die(f"{path}: bad magic")
    i = 10
    for _ in range(4):  # publickey, namespace, reserved, hash_algorithm
        _, i = sstr(b, i)
    sig, _ = sstr(b, i)
    alg, j = sstr(sig, 0)
    raw, _ = sstr(sig, j)
    return alg.decode(), len(raw)


# ---- 1. what a bare ssh-keygen makes, and the client's default preference order ----

def defaults(a) -> None:
    ver = a.ver
    home = Path(os.path.expanduser("~" + USER))
    sshdir = home / ".ssh"
    if sshdir.exists():
        die(f"{sshdir} already exists; refusing to touch it")
    # Bare ssh-keygen: only the empty passphrase is given (-N ''), the file-name prompt
    # is answered with Enter, so type and file name are whatever this version defaults to.
    r = run([bin_(ver, "ssh-keygen"), "-N", ""], input="\n")
    made = sorted(p.name for p in sshdir.iterdir()) if sshdir.exists() else []
    pubs = [p for p in sshdir.glob("*.pub")] if sshdir.exists() else []
    if r.returncode or len(pubs) != 1:
        die(f"bare ssh-keygen: exit {r.returncode}, files {made}, {r.stderr.strip()}")
    pub = pubs[0]
    ktype = pub.read_text().split()[0]
    fp = run([bin_(ver, "ssh-keygen"), "-l", "-f", pub]).stdout.split()
    first = [line for line in (r.stdout + r.stderr).splitlines() if line.startswith("Generating")]
    shutil.rmtree(sshdir)  # made just now by this step (checked above), inside the throwaway container
    g = run([bin_(ver, "ssh"), "-F", "/dev/null", "-G", "example.invalid"]).stdout
    opts = {k: no_alias(v.split(",")) for k, v in (line.split(" ", 1) for line in g.splitlines() if " " in line)
            if k in ("kexalgorithms", "hostkeyalgorithms", "pubkeyacceptedalgorithms", "ciphers")}
    plain = lambda xs: [x for x in xs if "-cert" not in x and not x.startswith(("sk-", "webauthn-"))]
    nonpq = [x for x in opts["kexalgorithms"] if not x.startswith(("mlkem", "sntrup"))]
    doc = {"version": run([bin_(ver, "ssh"), "-V"]).stderr.strip(), "bare_keygen": {
        "prompt_line": first[0] if first else "", "files": made, "type": ktype, "bits": int(fp[0])},
        "hostkey_order_plain": plain(opts["hostkeyalgorithms"]), "pubkey_order_plain": plain(opts["pubkeyacceptedalgorithms"]),
        "kex_order": opts["kexalgorithms"], "kex_nonpq_order": nonpq, "ciphers": opts["ciphers"]}
    write(a.out, doc)
    print(doc["version"])
    print(f"$ ssh-keygen -N ''   (Enter at the file prompt)\n  {doc['bare_keygen']['prompt_line']}")
    print(f"  made {', '.join(made)}  ->  {ktype}, {fp[0]} bits")
    print(f"default host key order (no certs/FIDO): {' > '.join(doc['hostkey_order_plain'][:5])}")
    print(f"default KEX order: {' > '.join(opts['kexalgorithms'][:3])} ...")
    print(f"first non-PQ KEX:  {' > '.join(nonpq[:3])}")
    print("  (lists leave out the libssh.org alias of curve25519-sha256)")


# ---- 2. key generation, signing, verifying, sizes ----

def keybench(a) -> None:
    ver, n = a.ver, a.n
    kg = bin_(ver, "ssh-keygen")
    d = LAB / f"bench-{ver}"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    types = supported(ver)
    missing = [t for t in TYPES if t not in types]
    msg = d / "msg.txt"
    msg.write_bytes(bytes(range(256)) * 4)  # 1 KiB, fixed
    batch = [d / f"batch{i:03d}.txt" for i in range(a.batch)]
    for p in batch:
        p.write_bytes(msg.read_bytes())
    res = {t: {"keygen_ms": [], "loadkey_ms": [], "sign_ms": [], "verify_ms": [], "sign1_q_ms": [], "signN_q_ms": []}
           for t in types}
    sizes = {}
    for t in types:  # one long-lived key per type for sign/verify
        keygen(ver, t, d / f"id_{t}", "bench")
        (d / f"allowed_{t}").write_text(f"bench {(d / f'id_{t}.pub').read_text()}")
    # round-robin over types so slow drift hits every type alike; first 2 rounds are warm-up
    for i in range(n + 2):
        for t in types:
            key = d / f"id_{t}"
            t0 = time.perf_counter()
            keygen(ver, t, d / f"gen_{t}", f"gen{i}")
            t1 = time.perf_counter()
            if blob(d / f"gen_{t}.pub")[4:4 + len(TYPES[t][1])].decode() != TYPES[t][1]:
                die(f"generated key is not {TYPES[t][1]}")
            r = run([kg, "-y", "-f", key])  # control: process start + load the private key, no signature
            t2 = time.perf_counter()
            if r.returncode or r.stdout.split()[:2] != (d / f"id_{t}.pub").read_text().split()[:2]:
                die(f"ssh-keygen -y failed for {t}")
            sig = Path(f"{msg}.sig")
            sig.unlink(missing_ok=True)
            t3 = time.perf_counter()
            r = run([kg, "-Y", "sign", "-f", key, "-n", "file", msg])
            t4 = time.perf_counter()
            if r.returncode or not sig.exists():
                die(f"-Y sign {t}: {r.stderr.strip()}")
            alg, nsig = sshsig(sig)
            if alg != TYPES[t][1]:
                die(f"signature algorithm {alg}, wanted {TYPES[t][1]}")
            t5 = time.perf_counter()
            r = subprocess.run([kg, "-Y", "verify", "-f", str(d / f"allowed_{t}"), "-I", "bench", "-n", "file", "-s", str(sig)],
                               input=msg.read_bytes(), capture_output=True, timeout=60)
            t6 = time.perf_counter()
            said = (r.stdout + r.stderr).decode()
            if r.returncode or 'Good "file" signature for bench' not in said:
                die(f"-Y verify {t}: {said.strip()}")
            if i >= 2:
                res[t]["keygen_ms"].append((t1 - t0) * 1000)
                res[t]["loadkey_ms"].append((t2 - t1) * 1000)
                res[t]["sign_ms"].append((t4 - t3) * 1000)
                res[t]["verify_ms"].append((t6 - t5) * 1000)
            sizes[t] = {"pub_blob_bytes": len(blob(key.with_suffix(".pub"))), "sig_bytes": nsig,
                        "pub_line_chars": len((d / f"id_{t}.pub").read_text().strip())}
    # signing in one process: 1 file vs N files per call, interleaved. Process start and key
    # load are paid once per call, so (median N - median 1) / (N - 1) is the cost of one signature.
    for i in range(a.batch_reps + 1):
        for t in types:
            for files, key in ((batch[:1], "sign1_q_ms"), (batch, "signN_q_ms")):
                for p in files:
                    Path(f"{p}.sig").unlink(missing_ok=True)
                t0 = time.perf_counter()
                r = run([kg, "-q", "-Y", "sign", "-f", d / f"id_{t}", "-n", "file", *files], timeout=300)
                dt = (time.perf_counter() - t0) * 1000
                ok = sum(1 for p in files if Path(f"{p}.sig").exists())
                if r.returncode or ok != len(files):
                    die(f"batch sign {t}: {ok}/{len(files)} signatures, {r.stderr.strip()[:200]}")
                if i >= 1:
                    res[t][key].append(dt)
    # tamper control: a changed message must NOT verify
    for t in types:
        sig = Path(f"{msg}.sig")
        sig.unlink(missing_ok=True)
        run([kg, "-Y", "sign", "-f", d / f"id_{t}", "-n", "file", msg])
        bad = msg.read_bytes()[:-1] + b"X"
        r = subprocess.run([kg, "-Y", "verify", "-f", str(d / f"allowed_{t}"), "-I", "bench", "-n", "file", "-s", str(sig)],
                           input=bad, capture_output=True)
        if r.returncode == 0:
            die(f"tampered message verified with {t}")
    unsupported = {}
    for t in missing:
        r = run([kg, "-q", *TYPES[t][0], "-N", "", "-f", d / f"x_{t}"])
        if r.returncode == 0:
            die(f"{t} is not in ssh -Q key but ssh-keygen made one")
        unsupported[t] = r.stderr.strip().splitlines()[0] if r.stderr.strip() else f"exit {r.returncode}"
    out = {"version": run([bin_(ver, "ssh"), "-V"]).stderr.strip(), "n": n, "warmup_rounds": 2,
           "batch_files": a.batch, "batch_reps": a.batch_reps, "message_bytes": 1024, "unsupported": unsupported, "types": {}}
    print(out["version"], f"- {n} rounds after 2 warm-up, all {len(types)} types round-robin; tampered message rejected by every type")
    print(f"  {'type':16} {'keygen':>7} {'load':>7} {'sign':>7} {'verify':>7} {'1 sig*':>8} {'pub B':>6} {'sig B':>6}   (ms, median)")
    for t in types:
        r = res[t]
        s = {k: summary(v) for k, v in r.items()}
        per_op = (s["signN_q_ms"]["median"] - s["sign1_q_ms"]["median"]) / (a.batch - 1)
        out["types"][t] = {"alg": TYPES[t][1], **sizes[t], **{k: s[k] for k in s}, "sign_per_op_ms": round(per_op, 4),
                           "samples": {k: [round(x, 3) for x in v] for k, v in r.items()}}
        print(f"  {t:16} {s['keygen_ms']['median']:7.2f} {s['loadkey_ms']['median']:7.2f} {s['sign_ms']['median']:7.2f}"
              f" {s['verify_ms']['median']:7.2f} {per_op:8.3f} {sizes[t]['pub_blob_bytes']:6d} {sizes[t]['sig_bytes']:6d}")
    print(f"  keygen/load/sign/verify = one ssh-keygen process each (load = -y, reads the key, signs nothing)")
    print(f"  * 1 sig = (median of signing {a.batch} files in one call - median of 1 file in one call) / {a.batch - 1},"
          f" {a.batch_reps} calls each")
    for t, why in unsupported.items():
        print(f"  {t}: not available in this version ({why})")
    shutil.rmtree(d)
    write(a.out, out)


# ---- 3. sshd per version on loopback ----

def lab_dir(ver: str) -> Path:
    return LAB / ver


def host_types(ver: str) -> list[str]:
    return supported("before") if ver == "after3" else supported(ver)


def up(a) -> None:
    vers = a.ver.split(",")
    if "after" in vers:
        vers.append("after3")
    if LAB.exists():
        down(None)
    LAB.mkdir(mode=0o700)
    Path("/tmp/empty").mkdir(exist_ok=True)
    auth, known = [], []
    for ver in vers:
        d = lab_dir(ver)
        d.mkdir()
        for t in host_types(ver):
            keygen(ver, t, d / f"host_{t}", f"host-{ver}")
            known.append(f"[127.0.0.1]:{PORTS[ver]} " + " ".join((d / f"host_{t}.pub").read_text().split()[:2]) + "\n")
            if ver == "after3":
                continue
            keygen(ver, t, d / f"id_{t}", f"user-{ver}")
            auth.append((d / f"id_{t}.pub").read_text())
    (LAB / "authorized_keys").write_text("".join(auth))
    (LAB / "known_hosts").write_text("".join(known))
    for ver in vers:
        d = lab_dir(ver)
        hostkeys = "".join(f"HostKey {d}/host_{t}\n" for t in host_types(ver))
        (d / "sshd_config").write_text(f"""\
ListenAddress 127.0.0.1
Port {PORTS[ver]}
{hostkeys}PidFile {d}/sshd.pid
AuthorizedKeysFile {LAB}/authorized_keys
StrictModes no
PasswordAuthentication no
KbdInteractiveAuthentication no
AllowUsers {USER}
MaxStartups 100
PerSourcePenalties no
LogLevel VERBOSE
""")
        r = run([bin_(ver, "sshd"), "-f", d / "sshd_config", "-E", d / "sshd.log"])
        if r.returncode:
            die(f"sshd {VERS[ver]} did not start: {r.stderr}")
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", PORTS[ver]), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            die(f"nothing listens on 127.0.0.1:{PORTS[ver]}")
        banner = socket.create_connection(("127.0.0.1", PORTS[ver]), timeout=2).recv(64).decode().strip()
        print(f"sshd {VERS[ver]} on 127.0.0.1:{PORTS[ver]}  banner {banner!r}  host keys: {', '.join(host_types(ver))}")
    (LAB / "ssh_config").write_text(f"""Host *
    User {USER}
    UserKnownHostsFile {LAB}/known_hosts
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
    BatchMode yes
    IdentitiesOnly yes
    ControlMaster no
    ControlPath none
""")
    print(f"keys made just now under {LAB} by each version's own ssh-keygen (host + user, one per type)")


def down(_) -> None:
    for ver in VERS:
        pid = lab_dir(ver) / "sshd.pid"
        if pid.exists():
            try:
                os.kill(int(pid.read_text().split()[0]), signal.SIGTERM)
            except (ProcessLookupError, ValueError):
                pass
    shutil.rmtree(LAB, ignore_errors=True)
    print("sshd stopped and /tmp/lab removed (keys gone)")


def accepted(ver: str) -> int:
    log = lab_dir(ver) / "sshd.log"
    return sum(1 for line in log.read_text().splitlines() if "Connection from" in line) if log.exists() else 0


def ssh_cmd(client: str, server: str, key: str, extra: list[str], verbose=False) -> list:
    return [bin_(client, "ssh"), "-F", LAB / "ssh_config", *(["-v"] if verbose else []), "-i", lab_dir(client) / f"id_{key}",
            *extra, "-p", PORTS[server], "127.0.0.1"]


NEG = {"kex": r"kex: algorithm: (\S+)", "hostkey": r"kex: host key algorithm: (\S+)",
       "cipher": r"kex: server->client cipher: (\S+)", "userkey": r"Server accepts key: \S+ (\S+)"}


def negotiate(cmd: list) -> dict:
    r = run([*cmd, "echo", "neg-ok"])
    if r.returncode or r.stdout.strip() != "neg-ok":
        die(f"{' '.join(map(str, cmd))}: exit {r.returncode} {r.stderr.strip()[-300:]}")
    got = {}
    for k, pat in NEG.items():
        m = re.search(pat, r.stderr)
        got[k] = m.group(1) if m else None
    return got


def conditions(ver: str) -> list[dict]:
    default_key = json.loads(Path(f"results/{ver}/defaults.json").read_text())["bare_keygen"]["type"]
    dk = next(t for t, (_, alg) in TYPES.items() if alg == default_key)
    out = [{"name": "default", "key": dk, "extra": [], "want": {"userkey": SHORT[dk]}}]
    for t in supported(ver):
        alg = TYPES[t][1]
        out.append({"name": t, "key": t, "extra": ["-o", f"HostKeyAlgorithms={alg}", "-o", f"PubkeyAcceptedAlgorithms={alg}"],
                    "want": {"hostkey": alg, "userkey": SHORT[t]}})
    out.append({"name": "nonpq-kex", "key": dk, "extra": ["-o", "KexAlgorithms=-mlkem*,sntrup*"], "want": {}})
    return out


def time_conditions(conds: list[dict], n: int, warmup: int) -> None:
    for c in conds:
        c["samples_ms"] = []
    for i in range(warmup + n):
        for c in conds:  # round-robin: drift hits every condition alike
            want = f"ok-{i}"
            t0 = time.perf_counter()
            r = run([*c["cmd"], "echo", want])
            dt = (time.perf_counter() - t0) * 1000
            if r.returncode or r.stdout.strip() != want:
                die(f"{c['name']} run {i}: exit {r.returncode} {r.stdout!r} {r.stderr.strip()[-200:]}")
            if i >= warmup:
                c["samples_ms"].append(dt)


def handshake(a) -> None:
    ver = a.ver
    conds = conditions(ver)
    c0 = accepted(ver)
    for c in conds:
        c["cmd"] = ssh_cmd(ver, ver, c["key"], c["extra"])
        c["negotiated"] = negotiate(ssh_cmd(ver, ver, c["key"], c["extra"], verbose=True))
        for k, v in c["want"].items():
            if c["negotiated"][k] != v:
                die(f"{c['name']}: negotiated {k} {c['negotiated'][k]}, wanted {v}")
        if c["name"] == "nonpq-kex" and c["negotiated"]["kex"].startswith(("mlkem", "sntrup")):
            die("nonpq-kex still negotiated a PQ KEX")
    time_conditions(conds, a.n, a.warmup)
    conns = accepted(ver) - c0
    want = len(conds) * (1 + a.warmup + a.n)
    if conns != want:
        die(f"sshd {VERS[ver]} saw {conns} connections, expected {want}")
    out = {"version": run([bin_(ver, "ssh"), "-V"]).stderr.strip(), "n": a.n, "warmup": a.warmup,
           "tcp_connections": conns, "conditions": []}
    print(f"{out['version']} client -> sshd {VERS[ver]}, 'ssh 127.0.0.1 echo ok-i', {a.n} runs each after {a.warmup} warm-up,"
          f" round-robin; sshd accepted {conns} connections")
    print(f"  {'condition':16} {'KEX':24} {'host key':20} {'user key':20} {'median':>7} {'min':>6} {'max':>6}")
    for c in conds:
        s = summary(c["samples_ms"])
        ng = c["negotiated"]
        out["conditions"].append({"name": c["name"], "key": c["key"], "extra": c["extra"], "negotiated": ng, "summary": s,
                                  "samples_ms": [round(x, 3) for x in c["samples_ms"]]})
        print(f"  {c['name']:16} {ng['kex']:24} {ng['hostkey']:20} {ng['userkey']:20} {s['median']:7.2f} {s['min']:6.2f} {s['max']:6.2f}")
    write(a.out, out)


def cross(a) -> None:
    """Default algorithms, every client/server pair; plus an A/A control: 10.6 <-> 10.6 again."""
    pairs = [("before", "before"), ("before", "after"), ("before", "after3"),
             ("after", "before"), ("after", "after"), ("after", "after3")]
    conds = []
    for cl, sv in pairs:
        dt = json.loads(Path(f"/work/out/results/{cl}/defaults.json" if cl == "before" else f"results/{cl}/defaults.json")
                        .read_text())["bare_keygen"]["type"]
        key = next(t for t, (_, alg) in TYPES.items() if alg == dt)
        c = {"name": f"{VERS[cl]}->{VERS[sv]}" + ("(3 host keys)" if sv == "after3" else ""), "client": cl, "server": sv, "key": key,
             "cmd": ssh_cmd(cl, sv, key, []), "negotiated": negotiate(ssh_cmd(cl, sv, key, [], verbose=True))}
        conds.append(c)
    time_conditions(conds, a.n, a.warmup)
    out = {"n": a.n, "warmup": a.warmup, "pairs": []}
    print(f"default settings, client's own default key type; {a.n} runs each after {a.warmup} warm-up, round-robin")
    print(f"  {'client -> server':31} {'KEX':24} {'host key':20} {'user key':20} {'median':>7} {'min':>6} {'max':>6}")
    for c in conds:
        s = summary(c["samples_ms"])
        ng = c["negotiated"]
        out["pairs"].append({k: c[k] for k in ("name", "client", "server", "key", "negotiated")} |
                            {"summary": s, "samples_ms": [round(x, 3) for x in c["samples_ms"]]})
        print(f"  {c['name']:31} {ng['kex']:24} {ng['hostkey']:20} {ng['userkey']:20} {s['median']:7.2f} {s['min']:6.2f} {s['max']:6.2f}")
    write(a.out, out)


# ---- 4. bulk transfer (10.7 notes: sshbuf growth change "to improve performance") ----

def bulk(a) -> None:
    pairs = [(v, v) for v in a.ver.split(",")]
    nbytes = a.mib * 1024 * 1024
    out = {"mib": a.mib, "reps": a.reps, "warmup": 1, "pairs": []}
    res = {p: [] for p in pairs}
    neg = {}
    for cl, sv in pairs:
        neg[(cl, sv)] = negotiate(ssh_cmd(cl, sv, "ed25519", [], verbose=True))
    for i in range(1 + a.reps):
        for cl, sv in pairs:
            cmd = " ".join(f"'{c}'" for c in ssh_cmd(cl, sv, "ed25519", [])) + f" 'head -c {nbytes} /dev/zero' | wc -c"
            t0 = time.perf_counter()
            r = run(["bash", "-c", cmd], timeout=120)
            dt = time.perf_counter() - t0
            if r.returncode or r.stdout.strip() != str(nbytes):
                die(f"bulk {cl}->{sv}: got {r.stdout.strip()!r} bytes, wanted {nbytes} ({r.stderr.strip()[-200:]})")
            if i >= 1:
                res[(cl, sv)].append(a.mib / dt)
    print(f"ssh 127.0.0.1 'head -c {a.mib} MiB /dev/zero' | wc -c, {a.reps} reps after 1 warm-up, every byte counted")
    for (cl, sv), xs in res.items():
        s = summary(xs)
        out["pairs"].append({"client": cl, "server": sv, "name": f"{VERS[cl]}->{VERS[sv]}", "cipher": neg[(cl, sv)]["cipher"],
                             "summary_mib_s": s, "samples_mib_s": [round(x, 1) for x in xs]})
        print(f"  {VERS[cl]}->{VERS[sv]}  cipher {neg[(cl, sv)]['cipher']}  median {s['median']:.0f} MiB/s"
              f"  (min {s['min']:.0f}, max {s['max']:.0f})")
    write(a.out, out)


# ---- 5. glob metacharacters in a command-line hostname / username ----

def glob(a) -> None:
    ver = a.ver
    conf = LAB / f"glob-{ver}.conf"
    conf.write_text(f"""Host lab*
    HostName 127.0.0.1
    Port {PORTS[ver]}
    IdentityFile {lab_dir(ver)}/id_ed25519
Include {LAB}/ssh_config
""")
    # The username case uses -l, not user@host: no '@' anywhere in results (privacy gate)
    cases = [(["lab0"], "control: plain name, matches 'Host lab*' in the config"),
             (["lab*"], "'*' in the hostname"), (["lab?"], "'?' in the hostname"), (["lab[0]"], "'[ ]' in the hostname"),
             (["-l", f"{USER[:2]}*", "lab0"], "'*' in the username (-l)")]
    out = {"version": run([bin_(ver, "ssh"), "-V"]).stderr.strip(), "config": conf.read_text(), "cases": []}
    print(out["version"] + "   config:  Host lab*  ->  HostName 127.0.0.1, Port " + str(PORTS[ver]))
    for args, what in cases:
        dest = " ".join(f"'{x}'" if x != "-l" else x for x in args)
        c0 = accepted(ver)
        r = run([bin_(ver, "ssh"), "-F", conf, *args, "echo", "glob-ok"])
        conns = accepted(ver) - c0
        err = r.stderr.strip().splitlines()
        last = err[-1] if err else ""
        # "user@host: Permission denied (...)": keep only the message after "user@host: "
        last = re.sub(r"^\S*@\S*: ", "", last)
        case = {"dest": dest, "what": what, "exit": r.returncode, "stdout": r.stdout.strip(),
                "stderr": last, "server_saw_connection": conns > 0}
        if args == ["lab0"] and (r.returncode or r.stdout.strip() != "glob-ok"):
            die(f"control 'ssh lab0' failed: {r.stderr.strip()}")
        out["cases"].append(case)
        verdict = "ran on server" if case["stdout"] == "glob-ok" else ("reached sshd, refused" if conns else "refused locally")
        print(f"  $ ssh {dest:13} echo glob-ok  -> exit {r.returncode}, {verdict:22} {case['stderr'][:60]}")
    ran = sum(c["stdout"] == "glob-ok" for c in out["cases"][1:])
    print(f"  names with * ? [ ] that ran on the server: {ran} of {len(out['cases']) - 1}")
    g = run([bin_(ver, "ssh"), "-F", conf, "-G", "lab*"])
    out["G_glob"] = {"exit": g.returncode, "hostname": next((l.split()[1] for l in g.stdout.splitlines() if l.startswith("hostname ")), None),
                     "stderr": " ".join(l for l in g.stderr.strip().splitlines() if "Pseudo-terminal" not in l)}
    print(f"  $ ssh -G 'lab*'  -> exit {g.returncode}, hostname {out['G_glob']['hostname']} {out['G_glob']['stderr'][:50]}")
    cp = run([bin_(ver, "ssh"), "-F", conf, "-G", "-o", f"ControlPath={LAB}/cm-%C", "lab0"]).stdout
    out["controlpath_C"] = next(l.split()[1] for l in cp.splitlines() if l.startswith("controlpath ")).rsplit("cm-", 1)[1]
    print(f"  %C for lab0 (same host, port, user): {out['controlpath_C']}")
    write(a.out, out)


# ---- 6. ssh-keyscan -O json (new in 10.7) ----

def keyscan(a) -> None:
    ver = a.ver
    r = run([bin_(ver, "ssh-keyscan"), "-O", "json", "-p", PORTS[ver], "127.0.0.1"])
    lines = [l for l in r.stdout.splitlines() if l.strip().startswith("{")]
    out = {"version": run([bin_(ver, "ssh"), "-V"]).stderr.strip(), "exit": r.returncode,
           "stderr": r.stderr.strip()[-300:], "objects": []}
    for l in lines:
        try:
            out["objects"].append(no_alias(json.loads(l)))
        except json.JSONDecodeError:
            die(f"ssh-keyscan -O json printed a line that is not JSON: {l[:120]}")
    print(f"$ ssh-keyscan -O json -p {PORTS[ver]} 127.0.0.1   ({out['version'].split(',')[0]})")
    if not lines:
        print(f"  exit {r.returncode}: {out['stderr'].splitlines()[0] if out['stderr'] else '(no output)'}")
        print("  -> no JSON from this version")
    else:
        for o in out["objects"]:
            keys = list(o)
            neg = o.get("negotiated") or o.get("kex", {}).get("negotiated") or {}
            print(f"  JSON object, keys: {', '.join(keys)}")
            print("  " + json.dumps(neg if neg else {k: o[k] for k in keys[:3]}, ensure_ascii=False)[:300])
        print(f"  -> {len(lines)} JSON objects")
    write(a.out, out)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("defaults", defaults), ("keybench", keybench), ("handshake", handshake), ("bulk", bulk),
                     ("glob", glob), ("keyscan", keyscan), ("cross", cross), ("up", up)):
        p = sub.add_parser(name)
        p.add_argument("--ver", default="after")
        p.add_argument("--out")
        p.add_argument("-n", type=int, default=50)
        p.add_argument("--warmup", type=int, default=3)
        p.add_argument("--batch", type=int, default=400)
        p.add_argument("--batch-reps", type=int, default=10)
        p.add_argument("--mib", type=int, default=256)
        p.add_argument("--reps", type=int, default=10)
        p.set_defaults(fn=fn)
    sub.add_parser("down").set_defaults(fn=down)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
