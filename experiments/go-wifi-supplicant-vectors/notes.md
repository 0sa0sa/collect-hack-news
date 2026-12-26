# go-wifi-supplicant-vectors: notes

Source item: "My vibe-coded Go WiFi supplicant gets me online" (Lobsters, picked 2026-12-27;
https://lobste.rs/s/bbzmrx/my_vibe_coded_go_wifi_supplicant_gets_me). The article presents
vibe-supplicant, a WPA2/WPA3 supplicant written in Go with AI agents. Claims checked here:
"about 13k lines of Go code and another 14k lines of tests"; it "passes all the various test
vectors from the RFCs and from Google's Project Wycheproof"; "the SAE code runs in constant time".

## Security review (before any fetch)

- Target: https://github.com/gokrazy/vibe-supplicant, public source, pinned to commit
  79af2dcb4c50d0990f1bd3a991ea85271bbbf0bd (2026-12-21). Cloned inside the sandbox container
  (fetch phase only), never built or run on the host.
- Dependencies: the Go modules pinned by its go.sum (`go mod download && go mod verify`, 64 MB).
  Module download runs no code.
- Nothing touches a radio, netlink, D-Bus or any network: only pure functions (PBKDF2, PRF,
  KDF, PTK, AES-CMAC, AES key unwrap, SAE maths) and the repository's own unit tests, which use
  fakes for the kernel. No privileged container, no kernel module (mac80211_hwsim is not used),
  no third-party network. No account, key, GPU. Steps run with `--network none`, GOPROXY=off.
- The triage plan mentioned Debian's wpasupplicant/hostapd as a reference. Installing packages
  needs root in the sandbox image, so the reference is instead Python's hashlib/hmac (OpenSSL
  3.0.13 underneath), the openssl CLI (AES-CMAC, AES key wrap) and integer P-256 arithmetic in
  `ref/ref.py`, all already in the image. Nothing extra was downloaded.

## Question

Do the key derivation and handshake functions of vibe-supplicant produce the bytes the
standards define, when checked from outside the repository (vectors transcribed independently
plus an independent implementation on random inputs)? Does hunting and pecking take the same
time whichever counter hits first?

## Method

- before: the repository's evidence. Line count; `go vet ./...`; `go test -race ./...` three
  times (as `make test` does), counting test results from `-json`; statement coverage from one
  run with `-coverpkg=./...` (blocks deduplicated across test binaries); the vectors the tests
  carry (Wycheproof JSON, test functions whose doc comment cites RFC/IEEE/Wycheproof).
- after:
  1. `ref/vectors.json`: 18 published vectors transcribed by hand from IEEE 802.11-2020 J.4.2
     (PSK/PMK, 3), RFC 6070 (PBKDF2-HMAC-SHA1 c=4096, 2, prefix of the 32-byte PMK),
     IEEE 802.11-2020 J.3.2 (PRF-512, 3), RFC 4493 (AES-CMAC, 4), RFC 3394 4.1-4.6 (key wrap, 6).
     Sanity step: the reference must reproduce all 18 (it does), so a transcription error
     would show up before the supplicant is involved.
  2. `ref.py gen`, seed 20261227: 2,300 random cases with expected values from the reference:
     PMK 200, PRF 500, KDF-SHA256 500, PTK 500 (PSK and SAE AKM, TK 16/32), AES-CMAC 200,
     AES key unwrap 200 (+ the same 200 with one bit flipped, must be refused), SAE hunting and
     pecking 100 (PWE + a full exchange with fixed rand/mask: commit, KCK, PMK, PMKID, confirm,
     both sides), SAE hash-to-element 100 (PT and PWE; 30 % with a password identifier).
  3. `gotest/*/zz_ext_*_test.go` are copied into a copy of the repository (package-internal
     tests, so they call the unexported functions directly) and compare byte for byte.
  4. Negative control: one bit flipped in 9 expected values must give exactly 9 mismatches.
  5. PMK timing: `pmkFromPassphrase` vs `hashlib.pbkdf2_hmac` (OpenSSL), warm-up then 20 runs,
     3 whole runs.
  6. hunt() timing: 30 passwords whose first hit is counter 1, 30 whose first hit is >= 4
     (counters found by the reference, re-checked by the Go side). Interleaved, 21 reps each,
     3 whole runs. Positive control: `earlyExitHunt`, a copy that stops at the first hit.

## Results (sandbox/out/go-wifi-supplicant-vectors/)

| what | value | file |
|---|---|---|
| Go lines (89 files) | code 12,341, tests 13,583 | results/before/loc.json |
| repo tests, 3 runs with -race | 1,082 pass / 0 fail / 0 skip each (281 top-level) | results/before/repotests.json |
| statement coverage, all packages | 78.1 % | results/before/repotests.json |
| coverage crypto.go / cmac.go / keywrap.go | 100.0 / 96.3 / 95.0 % | results/before/repotests.json |
| coverage sae/pwe.go / sae.go / p256.go | 89.4 / 94.3 / 86.1 % | results/before/repotests.json |
| Wycheproof cases in repo | AES-CMAC 102, AES-wrap 42 | results/before/repovectors.json |
| published vectors (ours) | 18 / 18 match | results/after/supplicant.json |
| all checked values | 3,718 / 3,718 match (supplicant 2,318, SAE 1,400) | results/after/summary.json |
| negative control | 9 / 9 flipped values reported | run.json after-5 |
| PMK time, median of 3 run medians | Go 0.720 ms (0.688-0.763), OpenSSL 0.986 ms (0.955-1.477) | results/after/summary.json |
| hunt() late/early ratio per run | 0.992, 1.008, 0.996 | results/after/hunt-timing-run*.json |
| early-exit control late/early | 4.08, 4.10, 4.16 | results/after/hunt-timing-run*.json |
| hunt() median | about 776-791 µs per call in every group and run | results/after/hunt-timing-run*.json |

## Caveats

- No mismatch was found, so this shows agreement, not the absence of bugs elsewhere
  (state machine, EAPOL parsing, nl80211, roaming, EAP were not exercised by us).
- SAE vectors of Annex J.10 and RFC 9380 were not transcribed (too long to transcribe reliably);
  SAE is checked by the differential test against our own reference, plus the repo's J.10 test.
  Both implementations follow the same text of the standard; a shared misreading would not show.
- The timing check is coarse: wall clock medians at ~1 % resolution on a 2-CPU container. It can
  see a leak of one round (~20 µs, the control shows it), not cache or microarchitectural leaks.
- OpenSSL PBKDF2 timing includes the Python call; it is a sanity reference, not a benchmark.
- Line counts are at commit 79af2dc (later than the "first version" the article counts).
- One coverage-script bug was fixed between runs (duplicate blocks under -coverpkg); the
  numbers above come from the final run.
