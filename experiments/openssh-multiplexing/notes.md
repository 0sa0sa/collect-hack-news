# openssh-multiplexing: notes

Source item: "I Already Had OpenSSH" (IT Notes, 2026-12-14), on the 2026-12-16 digest.
The article lists OpenSSH features that replace extra tools: forwarding to localhost-only
panels, ProxyJump, connection reuse (ControlMaster / ControlPersist, `ssh -O conninfo`),
keys limited with `restrict,from=,command=`, SFTP-only accounts, short-lived certificates,
`ssh-keygen -Y` signing, `ssh -G` / `sshd -T`. It gives no performance numbers.

## Security review (before any fetch)

- Read the article itself: defensive configuration of one's own servers. No exploit, no
  scanning, no third-party system. Mentions of regreSSHion etc. are history only.
- Our lab: sshd and every client run inside the sandbox container on 127.0.0.1. Keys
  (host key and three client keys) are made by ssh-keygen in /tmp/lab at `lab.py up`
  and deleted at `lab.py down`; nothing under /tmp/lab is copied to /work/out.
  `AllowUsers` is the container's own unprivileged user; password and
  keyboard-interactive auth are off.
- Dependency: OpenSSH 10.6p2 portable, source tarball from cdn.openbsd.org (2.3 MB),
  pinned by SHA-256 (9ae44872…d5b) and verified with gpgv against the OpenSSH release
  key (RELEASE_KEY.asc, itself pinned by SHA-256, signing-key fingerprint
  7168B983815A5EEF59A4ADFD2A3F414E736060BA). Built from source with the image's
  compiler; no install-time downloads, no prebuilt binaries. The image has no OpenSSL
  or zlib headers and the sandbox user cannot apt-get, so it is built
  `--without-openssl --without-zlib` (Ed25519 keys; internal ciphers and KEX; the
  default KEX is still mlkem768x25519-sha256, see `-O conninfo`).
- hyperfine (in the triage fetch list) is not used: lab.py times each call with
  `time.perf_counter()` and checks every output, so no extra binary is needed.
- Network only in `[fetch]` (download, verify, build). Every step runs with
  `--network none`. No account, key, GPU; downloads ~2.4 MB.

## Question

How much does connection reuse (ControlMaster auto + ControlPersist) save per command
and per file copied, at zero and at a modest network round trip? And does a key limited
with `restrict,from=,command=` really refuse everything but its one job?

## Setup

- `lab/lab.py up`: sshd 10.6p2 as the unprivileged container user on 127.0.0.1:2222
  (`LogLevel VERBOSE` so each accepted TCP connection is one log line;
  `PerSourcePenalties no`, see below); a Python delay proxy on :2299 that holds each
  chunk 10 ms per direction (RTT 20 ms; latency only, no bandwidth cap or loss, and the
  TCP handshake itself is not delayed); an echo service on :7007 for the forwarding tests.
- `before/ssh_config`: `ControlMaster no`, `ControlPath none`.
  `after/ssh_config`: `ControlMaster auto`, `ControlPath /tmp/lab/cm-%C`, `ControlPersist 60s`.
  Both include the same generated `common.conf` (hosts lab0 = direct, lab20 = via proxy).
- Metric 1: `ssh <host> "echo ok-<i>"`, 10 warm-up + 200 timed, per config and RTT.
  Each output must be exactly `ok-<i>`. Server-side TCP connection count must be 210
  (before) or exactly 1 (after; the first warm-up call opens the master).
- Metric 2: 100 files x 4096 random bytes (seeded), one `scp` per file. RTT 0: 1 warm-up
  + 10 timed batches; RTT 20: 3 timed batches, no warm-up (time budget). Every batch is
  checked by SHA-256 of all 100 files on arrival; before must open 100 connections per
  batch, after at most 1 in total.
- Metric 3: 10 operations (backup via the forced command, arbitrary command, pty shell,
  -L, -R, -D SOCKS, -W stdio forward = what ProxyJump uses, -A agent forwarding, scp
  upload, sftp download), 3 tries each, for three keys: plain; `restrict,from="127.0.0.1",
  command="/tmp/lab/receive-docs"`; same but `from="192.0.2.10"` (should refuse all).
  "Done" is checked on the far side: file content, `pong` from the echo service, `/dev/pts/`
  from `tty`, an agent socket seen by the remote command (the forced command logs whether
  `SSH_AUTH_SOCK` reached it). The key test uses its own config with no default identity
  and no multiplexing, so every try authenticates with the key under test.
- Control: the before config measured again (200 at RTT 0) at the end of the after side.

## Problems met while building it

- First try of the wrongfrom key passed everything: `-i` adds to the config's
  IdentityFile, so after the refused key ssh fell back to the plain key. Fixed with a
  key-test config that has no default IdentityFile.
- Same run, later tries showed `Connection reset`: OpenSSH's PerSourcePenalties
  (9.8+) started refusing 127.0.0.1 after repeated auth failures. Turned off in the lab
  so the from= check measures from=, not the penalty.
- The first full `digest term` run had one failed step: `ssh -O check` / `-O conninfo`
  run straight from the step printed `\r\r\n` line ends under the pty, and the runner's
  escape stripping turned every line into an empty one, so `expect` missed. Moved into
  `lab.py mux` (prints through Python) and re-ran everything. The numbers below are the
  second run; the first run is kept below as a whole-run repeat.
- scp / sftp with the restricted key hang (the forced command swallows the SFTP stream
  and never answers); those tries time out after 8 s and count as refused.

## Results

From sandbox/out/openssh-multiplexing/results/after/summary.json (run 2; run 1 in brackets).
Step wall time: before side 297.3 s, after side 173.3 s.

| measure | Before | After | Before / After |
|---|---|---|---|
| ssh echo, RTT 0 ms, median (p95), 200 runs | 66.9 ms (73.8) [67.2 (72.0)] | 2.3 ms (6.2) [2.9 (6.3)] | 28.8x [22.8x] |
| ssh echo, RTT 20 ms, median (p95), 200 runs | 256.7 ms (269.6) [256.5 (269.8)] | 54.2 ms (58.8) [53.3 (58.0)] | 4.7x [4.8x] |
| TCP connections accepted for 210 commands | 210 | 1 | |
| 100 x scp, RTT 0 ms, median (min-max), 10 batches | 7.54 s (6.66-7.80) [6.87 (6.64-7.96)] | 0.29 s (0.26-0.32) [0.28 (0.27-0.31)] | 25.5x [24.4x] |
| 100 x scp, RTT 20 ms, median (min-max), 3 batches | 46.62 s (46.15-46.67) [46.68 (46.20-46.69)] | 25.21 s (25.07-25.23) [25.20 (25.14-25.23)] | 1.8x [1.9x] |
| operations denied of 10 (3 tries each) | plain key 0 | restricted 9 (only backup works); wrongfrom 10 | |

- Saved per command: 64.6 ms at RTT 0, 202.5 ms at RTT 20 (medians, run 2).
  At RTT 20 the before command costs ~(256.7 - 66.9) / 20 = 9.5 extra round trips, the
  muxed one ~(54.2 - 2.3) / 20 = 2.6.
- scp per file at RTT 20: 466.2 ms before, 252.2 ms after. Reuse removes the login,
  but each scp still runs its own SFTP session (channel, subsystem, init, open, write,
  close...), about 12 round trips per file here. Reuse helps far less for scp than for
  a one-line command once the network has latency.
- Control (before config again at the end of the after side, RTT 0): 77.6 ms median
  [81.5], +15.9 % [+21.3 %] vs the before side. Slower in both runs; cause not
  investigated (host also ran other agents' video/build work; the lock only serialises
  sandbox measurements). The 20-30x gap dwarfs it.
- Restricted key: backup works; command -> forced command runs instead and gets no
  input; pty refused ("PTY allocation request failed"); -L listener opens locally but the
  server refuses the channel (no pong); -R "remote port forwarding failed"; -D no pong;
  -W "stdio forwarding failed"; -A: forced command saw no agent socket; scp / sftp: no
  SFTP answer within 8 s. wrongfrom key: "Permission denied (publickey)" for all.

## Caveats

- RTT is simulated by a userspace proxy (fixed 10 ms each way, no jitter, no bandwidth
  limit, TCP handshake not delayed). Real links add jitter and a real handshake RTT.
- Both ends share one 2-CPU container, so client and server crypto compete for CPU.
- Built without OpenSSL: Ed25519 only; KEX mlkem768x25519-sha256, cipher
  chacha20-poly1305 (from `-O conninfo`). Builds with OpenSSL could differ slightly.
- Not tested: ProxyJump through a real second host, certificates, SFTP-only Match
  blocks, `ssh -G`/`sshd -T`, `ssh -w` VPN, and the article's ML-DSA hybrid keys.
- Multiplexing caveat not measured: every session shares one TCP connection (one
  slow bulk transfer can delay the others), and if the master dies all sessions go.
