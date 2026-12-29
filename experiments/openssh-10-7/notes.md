# openssh-10-7: notes

Source item: "OpenSSH 10.7" release notes (https://www.openssh.org/releasenotes.html,
released 2026-12-28), on the 2026-12-29 digest. Triage plan: build 10.6 and 10.7 from source,
check the bare `ssh-keygen` key type, compare keygen/sign time for Ed25519, ECDSA P-384 and the
new ML-DSA-87 + P-384 composite, time a loopback handshake and record negotiated algorithms,
and check `*` in a command-line hostname.

## Security review (before any fetch)

- Read the release notes themselves. They list many security fixes; this experiment does not
  reproduce any of them. It only tests items the notes list as changed behaviour or new
  features: default key type, `ssh-mldsa87-p384`, default algorithm preference order, glob
  metacharacters in command-line host/user names, `%C`, `ssh-keyscan -O json`, sshbuf growth.
- Everything runs inside the sandbox container on 127.0.0.1. Every key (host and user) is made
  by the version's own `ssh-keygen` under /tmp/lab and removed at `lab.py down`; nothing under
  /tmp/lab is copied to /work/out. The bare `ssh-keygen` step writes to the container user's
  `~/.ssh` (refuses if it already exists) and deletes it right after reading the type.
  sshd runs as the unprivileged container user, `AllowUsers` that user, password and
  keyboard-interactive auth off.
- Dependencies, all fetched only in `[fetch]` (fetch.sh), pinned by SHA-256 and PGP-verified:
  - openssh-10.6p2.tar.gz `9ae44872…9d5b` and openssh-10.7p1.tar.gz `16f91007…2460` from
    cdn.openbsd.org; both hashes equal the base64 SHA256 values in the release notes; signature
    checked with gpgv against RELEASE_KEY.asc (itself pinned by SHA-256), key fingerprint
    7168B983815A5EEF59A4ADFD2A3F414E736060BA.
  - openssl-3.5.10.tar.gz `809c7302…ca03` (LTS, 2026-12-01) from the openssl/openssl GitHub
    release; equals the published .sha256; signature checked against pubkeys.asc from
    openssl-library.org/source/ (pinned by SHA-256), requiring VALIDSIG with primary key
    B146647E45A7B33947AB226B2A2C87D161692D40, the fingerprint that page names as the current
    signing certificate (signing subkey C46ED3F2CBEFDA1FDAADA44264ED7B1DCCE71CB2).
- Why OpenSSL: the image has no OpenSSL headers and the sandbox user cannot apt-get; ECDSA and
  the P-384 half of ssh-mldsa87-p384 need libcrypto. Built static (`no-shared no-apps no-module`),
  libcrypto only. Both OpenSSH builds link the same libcrypto. ML-KEM/ML-DSA come from the
  libcrux copy bundled in the OpenSSH tarballs.
- Downloads: ~2.4 + 2.6 + 53 MB. No account, key, GPU. Network only in `[fetch]`; every step
  runs with `--network none`.
- Deviation from the triage plan: 10.6p2 instead of 10.6p1 (10.6p2 is the last 10.6 portable
  release and only adds portable fixes, e.g. the musl/no-PAM password bypass).

## Observed oddity

The official openssh-10.7p1.tar.gz (hash and signature match the release notes) has
`SSH_PORTABLE "p2"` in version.h, so the build reports `OpenSSH_10.7p2` in `ssh -V`. The banner on
the wire is `SSH-2.0-OpenSSH_10.7`. fetch.sh keys its build cache on the source hash, not `ssh -V`.

## Method

`lab/lab.py`, steps in `steps.toml`, one container, both sides in sequence (`--cpus 2`).

1. `defaults`: bare `ssh-keygen -N ''` (Enter at the file prompt) -> type, file name, bits;
   `ssh -F /dev/null -G` -> default host key / KEX order.
2. `keybench`: per type, 2 warm-up + 20 rounds round-robin over types: keygen, `-y` (load key,
   control), `-Y sign` one 1 KiB file, `-Y verify`; each is one process, wall time. Then 1 warm-up
   + 10 pairs of calls signing 1 file vs 400 files; cost of one signature =
   (median 400 - median 1) / 399. A tampered message must fail verification. Sizes: public key
   blob, raw signature blob from the SSHSIG file.
3. `handshake`: `ssh 127.0.0.1 echo ok-i`, 3 warm-up + 50 per condition, round-robin:
   default; host key and user key both pinned to each type; `KexAlgorithms=-mlkem*,sntrup*`.
   Negotiated KEX / host key / user key read from one `-v` run per condition and checked.
   sshd's connection count must match.
4. `cross`: default settings, every client/server pair 10.6p2/10.7p1, plus a second 10.7p1 sshd
   with only 10.6p2's three host key types (does the extra ML-DSA-87 host key cost time?).
   10.6p2 -> 10.6p2 here is the A/A control against step 3 of Before.
5. `glob`: config `Host lab*` -> 127.0.0.1; `ssh lab0` (control), `ssh 'lab*'`, `'lab?'`,
   `'lab[0]'`, `-l 'pw*' lab0`; did the command run on the server (sshd log)? Also `ssh -G 'lab*'`
   and `%C` for the same host/port/user.
6. `keyscan`: `ssh-keyscan -O json`.
7. `bulk`: `ssh … 'head -c 256M /dev/zero' | wc -c`, 1 warm-up + 10, byte count checked.

## Results (sandbox/out/openssh-10-7/results/, run 2 of 2026-12-29; run 1 in brackets)

Run 1 was redone because its result files contained the libssh.org alias of curve25519-sha256
(name@domain), which the site's privacy gate reads as a mail address; lab.py now leaves that one
alias out of stored/printed algorithm lists (`no_alias`). Nothing else changed between runs.

| | 10.6p2 | 10.7p1 |
|---|---|---|
| bare ssh-keygen | ssh-ed25519, id_ed25519 | ecdsa-sha2-nistp384, id_ecdsa |
| first default host key alg | ssh-ed25519 | ssh-mldsa44-ed25519 |
| first non-PQ KEX | curve25519-sha256 | ecdh-sha2-nistp384 |
| 1 signature ms, Ed25519 | 0.042 [0.041] | 0.040 [0.042] |
| 1 signature ms, ECDSA P-384 | 0.431 [0.441] | 0.427 [0.439] |
| 1 signature ms, ML-DSA-44+Ed25519 | 0.449 [0.463] | 0.245 [0.248] |
| 1 signature ms, ML-DSA-87+P-384 | - | 0.831 [0.854] |
| sizes pub/sig bytes | Ed25519 51/64, P-384 136/105, ML-DSA-44+Ed25519 1371/2484 | + ML-DSA-87+P-384 2717/4731 [4732] |
| handshake default, median ms | 94.95 [74.25] | 92.94 [77.58] |
| A/A control (10.6p2 default, before step -> cross step) | 94.95 -> 93.53 [74.25 -> 79.12] | |
| glob names that ran on the server | 3 of 4 | 0 of 4 |
| ssh-keyscan -O json | "Unsupported -O option" | 4 JSON objects |
| 256 MiB bulk MiB/s, after step interleaved | 466 [430] | 490 [450] |
| same, 10.6p2 in before step | 485 [486] | |

Handshake: run 2 is ~20 ms slower overall than run 1 (busier host) and the sign of the version
difference flipped (run 1: 10.7 slower by 1.4-3.3 ms; run 2: faster by 2.0-7.3 ms). The 3-host-key
control sshd was 4-5 ms faster in run 1 and 1.6-2.2 ms slower in run 2. No version or host-key
effect is claimed. Bulk: 10.7 was ~5% faster in the interleaved comparison in both runs, but
ranges overlap and the same 10.6p2 pair moved 4-12% between steps; not claimed.

## Caveats

- Process-level times (keygen, sign, verify) are dominated by process start (1.5-7 ms) and
  jump between runs; only the per-signature slope isolates the crypto.
- ML-DSA signing is variable-time (rejection sampling); the slope averages 400 signatures.
- The ML-DSA-44 signing speed-up (0.45 -> 0.25 ms, both runs and both dry runs) is measured but not attributed; the notes
  say libcrux was updated to v0.0.8, which is a candidate, not verified.
- 2 CPUs shared by client and server; other agents' work may run on the host (measurement
  lock only serializes sandbox measurements).
- Not tested: security fixes, FIDO (no device), compression deprecation, ProxyJump
  metacharacters, agent changes, sftp-server procfs, asynchronous DNS.
