#!/usr/bin/env bash
# Fetch phase (the only one with network): OpenSSH 10.6p2 portable source, checked
# two ways (pinned SHA-256 and the release key's signature), then built from source
# into /work/cache/openssh. No OpenSSL/zlib headers in the image, so it is built
# --without-openssl --without-zlib (Ed25519 keys, internal ciphers and KEX).
set -euo pipefail
V=10.6p2
SUM=9ae44872090cf2f06b3cf9ff147e7f16f309671340763ed2f99248398ae29d5b
KEYSUM=c4a6f4692c9b8e75ec096add049fe0314b3ceff9410321f1e85907cf7a864269  # gitleaks:allow (SHA-256 of the public RELEASE_KEY.asc, not a secret)
FPR=7168B983815A5EEF59A4ADFD2A3F414E736060BA
PREFIX=/work/cache/openssh
if [ -x "$PREFIX/sbin/sshd" ] && "$PREFIX/bin/ssh" -V 2>&1 | grep -q "OpenSSH_${V}"; then
  echo "already built: $("$PREFIX/bin/ssh" -V 2>&1)"; exit 0
fi
dl=/tmp/dl; rm -rf "$dl"; mkdir -p "$dl"; cd "$dl"
base=https://cdn.openbsd.org/pub/OpenBSD/OpenSSH
curl -fsSO "$base/portable/openssh-$V.tar.gz"
curl -fsSO "$base/portable/openssh-$V.tar.gz.asc"
curl -fsSO "$base/RELEASE_KEY.asc"
echo "$SUM  openssh-$V.tar.gz" | sha256sum -c -
echo "$KEYSUM  RELEASE_KEY.asc" | sha256sum -c -
gpg --dearmor < RELEASE_KEY.asc > release.gpg
gpgv --keyring ./release.gpg --status-fd 1 "openssh-$V.tar.gz.asc" "openssh-$V.tar.gz" 2>/dev/null | grep -q "VALIDSIG $FPR"
echo "signature OK (release key $FPR)"
tar xzf "openssh-$V.tar.gz"; cd "openssh-$V"
./configure -q --prefix="$PREFIX" --sysconfdir="$PREFIX/etc" --without-openssl --without-zlib \
  --with-privsep-path=/tmp/empty --disable-strip >/dev/null
make -s -j2 >/dev/null 2>&1 || make -j2
rm -rf "$PREFIX"; make -s install-nokeys >/dev/null
"$PREFIX/bin/ssh" -V
