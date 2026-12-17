#!/usr/bin/env bash
# Compile the pinned Kyber commit against PostgreSQL 18.7 (PGXS) and install it into the throwaway copy.
set -euo pipefail
[ -d /tmp/pg ] || cp -r /work/cache/pg /tmp/pg
rm -rf /tmp/kyber && cp -r /work/cache/kyber/extension /tmp/kyber
# The install tree moved from the cache to /tmp/pg, so point PGXS at the copy
sed -i 's#/work/cache/pg#/tmp/pg#g' /tmp/pg/lib/postgresql/pgxs/src/Makefile.global
git -c safe.directory=/work/cache/kyber -C /work/cache/kyber log -1 --format='kyber %H'
cd /tmp/kyber
make -j2 PG_CONFIG=/tmp/pg/bin/pg_config with_llvm=no > /tmp/kyber-make.log 2>&1 || { tail -20 /tmp/kyber-make.log; exit 1; }
make install PG_CONFIG=/tmp/pg/bin/pg_config with_llvm=no > /dev/null
ls -l /tmp/pg/lib/postgresql/kyber.so | awk '{print "kyber.so " $5 " bytes"}'
