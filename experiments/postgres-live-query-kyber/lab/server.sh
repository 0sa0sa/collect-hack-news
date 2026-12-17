#!/usr/bin/env bash
# Throwaway PostgreSQL 18.7 on a Unix socket only (no TCP), data in /tmp.
#   server.sh up plain|logical|kyber   |   server.sh restart plain|logical|kyber   |   server.sh down
set -euo pipefail
B=/tmp/pg/bin D=/tmp/lab/data S=/tmp/lab/sock
conf() {
  cat > $D/mode.conf <<C
listen_addresses = ''
unix_socket_directories = '$S'
shared_buffers = 256MB
max_wal_size = 4GB
checkpoint_timeout = 30min
fsync = ${FSYNC:-on}
wal_level = $([ "$1" = plain ] && echo replica || echo logical)
shared_preload_libraries = '$([ "$1" = kyber ] && echo kyber || true)'
C
}
start() { $B/pg_ctl -D $D -l /tmp/lab/server.log -w start > /dev/null < /dev/null || { tail /tmp/lab/server.log; exit 1; }; }
case $1 in
up)
  [ -d /tmp/pg ] || cp -r /work/cache/pg /tmp/pg
  if [ -d $D ]; then $B/pg_ctl -D $D -m fast -w stop > /dev/null || true; fi
  rm -rf /tmp/lab; mkdir -p $S; chmod 700 /tmp/lab $S
  $B/initdb -D $D -U lab --auth=peer --locale=C --encoding=UTF8 > /dev/null
  echo "local all lab trust" > $D/pg_hba.conf   # the socket directory is 0700
  echo "include 'mode.conf'" >> $D/postgresql.conf
  conf "$2"; start
  $B/psql -h $S -U lab -d postgres -Atc "select version()" -c "select name || ' = ' || setting from pg_settings where name in ('wal_level','shared_preload_libraries','listen_addresses','fsync','synchronous_commit') order by 1" ;;
restart)
  $B/pg_ctl -D $D -m fast -w stop > /dev/null; conf "$2"; start ;;
down)
  $B/pg_ctl -D $D -m fast -w stop > /dev/null
  grep -cE 'PANIC|terminated by signal|delta_mismatch' /tmp/lab/server.log | sed 's/^/crash lines in server log: /' || true
  rm -rf /tmp/lab; echo "server stopped, data gone" ;;
esac
