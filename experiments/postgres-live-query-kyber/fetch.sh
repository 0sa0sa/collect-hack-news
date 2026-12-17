#!/usr/bin/env bash
# Network phase: pinned sources only. PostgreSQL is compiled here once and kept in the cache;
# Kyber is only downloaded here and compiled in a step, with the network off.
set -euo pipefail
C=/work/cache
PG=18.7
PG_SHA=441dfae4280cae3e0425e5f876f80559fb0731c140f1aae22b3e5a54d0411bfd
KYBER=b5e547eb5d65d7a316b0186243ab057df28b52e0

if [ ! -x $C/pg/bin/postgres ]; then
  # bison, flex and m4 from Ubuntu's signed archive, unpacked without root
  A=/tmp/apt; mkdir -p $A/lists/partial $A/cache/archives/partial $A/debs $A/root
  O="-o Dir::State::lists=$A/lists -o Dir::Cache=$A/cache -o Debug::NoLocking=1"
  apt-get $O -qq update
  (cd $A/debs && apt-get $O -qq download bison flex m4)
  for d in $A/debs/*.deb; do dpkg-deb -f "$d" Package Version; dpkg -x "$d" $A/root; done
  export PATH=$A/root/usr/bin:$PATH M4=$A/root/usr/bin/m4 BISON_PKGDATADIR=$A/root/usr/share/bison
  mkdir -p /tmp/pgsrc && cd /tmp/pgsrc
  curl -fsSLO https://ftp.postgresql.org/pub/source/v$PG/postgresql-$PG.tar.bz2
  echo "$PG_SHA  postgresql-$PG.tar.bz2" | sha256sum -c -
  tar xjf postgresql-$PG.tar.bz2 && cd postgresql-$PG
  ./configure --prefix=$C/pg --without-icu --without-readline --without-zlib CFLAGS=-O2 > /tmp/configure.log || { tail -20 /tmp/configure.log; exit 1; }
  make -s -j2 > /tmp/make.log 2>&1 || { tail -30 /tmp/make.log; exit 1; }
  make -s install > /tmp/install.log 2>&1
fi
$C/pg/bin/postgres --version

if [ ! -d $C/kyber ]; then
  git init -q $C/kyber.tmp
  git -C $C/kyber.tmp fetch -q --depth 1 https://github.com/reylosql/kyber.git $KYBER
  git -C $C/kyber.tmp checkout -q FETCH_HEAD
  mv $C/kyber.tmp $C/kyber
fi
test "$(git -C $C/kyber rev-parse HEAD)" = $KYBER && echo "kyber $KYBER"

if [ ! -d $C/py ]; then
  cat > /tmp/req.txt <<R
psycopg==3.3.10 --hash=sha256:a0c6910e905c0bf28ece8a5c6374ecacdb21c32938dc376090add4b59b433440
psycopg-binary==3.3.10 --hash=sha256:96aee779e2a9b0579cbe9d32ecdabfccc7bcd3c169619fab49d182636ade5dca --hash=sha256:65e34b4ed6435022128c8a070ef8ae3476590ba7be4b6a4c418189791a90a8f8
typing_extensions==4.15.0
R
  grep -v typing /tmp/req.txt > /tmp/req-hashed.txt
  pip install -q --no-cache-dir --only-binary :all: --require-hashes --no-deps --target $C/py -r /tmp/req-hashed.txt
  pip install -q --no-cache-dir --only-binary :all: --no-deps --target $C/py typing_extensions==4.15.0
fi
ls $C/py | grep dist-info
