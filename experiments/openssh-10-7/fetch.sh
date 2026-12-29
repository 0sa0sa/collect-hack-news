#!/usr/bin/env bash
# Fetch phase (the only one with network). Two OpenSSH portable releases and one OpenSSL,
# each pinned by SHA-256 and checked against its publisher's PGP signature, then built
# from source into /work/cache. The image has no OpenSSL headers and the sandbox user
# cannot apt-get, so OpenSSL 3.5.10 (LTS) is built here too, static, libcrypto only;
# both OpenSSH builds link the very same libcrypto (ECDSA P-384 and the P-384 half of
# ssh-mldsa87-p384 need it). ML-KEM / ML-DSA come from OpenSSH's bundled libcrux.
set -euo pipefail
C=/work/cache
dl=/tmp/dl; rm -rf "$dl"; mkdir -p "$dl"; cd "$dl"

# ---- OpenSSL 3.5.10 ----
SSLV=3.5.10
SSLSUM=809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03
SSLKEYSUM=56e106cd1c44bdb117aec24795f6dfbecaa9bfa0a2901b85331f0059aad16d53  # gitleaks:allow (SHA-256 of the public pubkeys.asc, not a secret)
SSLFPR=B146647E45A7B33947AB226B2A2C87D161692D40  # primary key named on openssl-library.org/source/
if [ -f "$C/openssl/lib/libcrypto.a" ] && grep -q "\"$SSLV\"" "$C/openssl/include/openssl/opensslv.h"; then
  echo "already built: OpenSSL $SSLV"
else
  u=https://github.com/openssl/openssl/releases/download/openssl-$SSLV
  curl -fsSLO "$u/openssl-$SSLV.tar.gz"
  curl -fsSLO "$u/openssl-$SSLV.tar.gz.asc"
  curl -fsSL -o openssl-pubkeys.asc https://openssl-library.org/source/pubkeys.asc
  echo "$SSLSUM  openssl-$SSLV.tar.gz" | sha256sum -c -
  echo "$SSLKEYSUM  openssl-pubkeys.asc" | sha256sum -c -
  gpg --dearmor < openssl-pubkeys.asc > openssl.gpg
  gpgv --keyring ./openssl.gpg --status-fd 1 "openssl-$SSLV.tar.gz.asc" "openssl-$SSLV.tar.gz" 2>/dev/null \
    | grep -E "VALIDSIG [0-9A-F]+ .* $SSLFPR\$" >/dev/null
  echo "OpenSSL signature OK (primary key $SSLFPR)"
  tar xzf "openssl-$SSLV.tar.gz"
  (cd "openssl-$SSLV"
   ./Configure --prefix="$C/openssl" --libdir=lib no-shared no-tests no-docs no-apps no-module >/dev/null
   make -s -j2 build_libs >/dev/null 2>&1 || make -j2 build_libs
   rm -rf "$C/openssl"; make -s install_dev >/dev/null)
  echo "built OpenSSL $SSLV (static libcrypto)"
fi

# ---- OpenSSH portable 10.6p2 (before) and 10.7p1 (after) ----
KEYSUM=c4a6f4692c9b8e75ec096add049fe0314b3ceff9410321f1e85907cf7a864269  # gitleaks:allow (SHA-256 of the public RELEASE_KEY.asc, not a secret)
FPR=7168B983815A5EEF59A4ADFD2A3F414E736060BA
base=https://cdn.openbsd.org/pub/OpenBSD/OpenSSH
curl -fsSO "$base/RELEASE_KEY.asc"
echo "$KEYSUM  RELEASE_KEY.asc" | sha256sum -c -
gpg --dearmor < RELEASE_KEY.asc > release.gpg
build() {  # $1 version, $2 sha256 (hex of the base64 value in the release notes)
  local V=$1 SUM=$2 P="$C/openssh-$1"
  # Marker, not `ssh -V`: the official 10.7p1 tarball's version.h says SSH_PORTABLE "p2",
  # so that build calls itself OpenSSH_10.7p2.
  if [ -x "$P/sbin/sshd" ] && [ "$(cat "$P/.source-sha256" 2>/dev/null)" = "$SUM" ]; then
    echo "already built from openssh-$V.tar.gz ($SUM): $("$P/bin/ssh" -V 2>&1)"; return
  fi
  curl -fsSO "$base/portable/openssh-$V.tar.gz"
  curl -fsSO "$base/portable/openssh-$V.tar.gz.asc"
  echo "$SUM  openssh-$V.tar.gz" | sha256sum -c -
  gpgv --keyring ./release.gpg --status-fd 1 "openssh-$V.tar.gz.asc" "openssh-$V.tar.gz" 2>/dev/null | grep -q "VALIDSIG $FPR"
  echo "OpenSSH $V signature OK (release key $FPR)"
  tar xzf "openssh-$V.tar.gz"
  (cd "openssh-$V"
   ./configure -q --prefix="$P" --sysconfdir="$P/etc" --with-ssl-dir="$C/openssl" --without-zlib \
     --with-privsep-path=/tmp/empty --disable-strip >/dev/null
   make -s -j2 >/dev/null 2>&1 || make -j2
   rm -rf "$P"; make -s install-nokeys >/dev/null)
  echo "$SUM" > "$P/.source-sha256"
  "$P/bin/ssh" -V
}
build 10.6p2 9ae44872090cf2f06b3cf9ff147e7f16f309671340763ed2f99248398ae29d5b
build 10.7p1 16f91007ae0b9730bafaa2d5f2ecf085e03e815d2c4283c325b4bfbb20d12460
