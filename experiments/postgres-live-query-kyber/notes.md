# postgres-live-query-kyber: notes

Source item: "Kyber" whitepaper (kybersql.com/whitepaper), on the 2026-12-16 digest. A C extension that keeps a
SELECT's result current: it records what the query read, decodes the WAL in a background worker, and pushes row edits.

## Security review (before building)

- Licence: MIT (repo LICENSE and extension/LICENSE). Use, modification and measurement are allowed.
- Pinned commit b5e547eb5d65d7a316b0186243ab057df28b52e0 (extension reports 0.2.0). Only `extension/` is compiled.
- Read: Makefile (plain PGXS, no download hooks), control file, `_PG_init` and its settings, the key-file code in
  track.c, every call that opens a file or signals a process. Searched all of `src/` (54,346 lines) for process
  launch, sockets, dynamic loading and URLs: none. It opens /proc/self/{cgroup,schedstat,status}, writes
  `kyber_track.key` in the data directory (only for tracked unlogged tables, unused here), and sends SIGTERM to
  its own workers. The 54k lines were NOT read line by line.
- It runs with the server's privileges, so the server is a throwaway: unprivileged container user, `--cap-drop=ALL`,
  `--network none`, `listen_addresses = ''`, Unix socket in a 0700 directory, synthetic rows, data deleted at the end.
- Other inputs: PostgreSQL 18.7 source tarball (SHA-256 pinned, compiled here), psycopg 3.3.10 wheels (hash pinned),
  bison / flex / m4 from Ubuntu's signed archive (build tools only). The project's Docker image, .deb and npm
  package are not used. No account, key or hosted service.

## Method

- Table: 100,000 rows, 100 lists of 1,000. Query: `select id, title, ver from items where list_id = 1 order by id`.
  Same seeded updates for every client; the table is rebuilt before each set.
- bytes: one update at a time, 1,000 x 5. A relay on a Unix socket counts server-to-client bytes. The poll side
  refetches exactly once per update, its best case. The relay is used only here.
- stream: a separate writer process, one commit every 5-15 ms (about 100/s): 1,000 updates to list 1, then 1,000 to
  other lists, x 5. Clients: poll 100 ms, poll 10 ms, Kyber. Latency is per update, from sending the UPDATE (and from
  its acknowledgement) until the client holds that version or a newer one of the row.
- Checks that exit 1: final rows != fresh SELECT, a lost update, a gap in Kyber's delivery counter, a digest that does
  not match docs/protocol.md, a delivery caused by an unrelated update, different final rows between the clients.
- pgbench: scale 10, 4 clients, 8 s x 5 per setup, order rotated; "plain-again" repeats the baseline as noise control.
- The client is our own ~50-line reader (after/live.py), not the project's driver.

## Results (sandbox/out/postgres-live-query-kyber/results/)

| measure | poll 100 ms | poll 10 ms | Kyber |
|---|---|---|---|
| KB received per matching update (median of 5 sets) | 85.67 (one refetch per update) | same query | 0.327 |
| UPDATE sent -> seen, median / p99 / max, 5,000 updates | 52.18 / 103.09 / 111.06 ms | 7.79 / 15.30 / 53.41 ms | 1.17 / 4.29 / 41.32 ms |
| commit acknowledged -> seen, median / p99 | 51.05 / 101.66 ms | 6.34 / 12.72 ms | 0.07 / 0.57 ms |
| full runs of the list query during 1,000 unrelated updates | 99-101 | 997-1,012 | 0 |

- Kyber, 1,000 matching updates: 0 reruns, 1,000 keyed probes, and 94-353 background self-checks (`delta_checks`),
  which ARE full runs of the query, done in idle time. 0 mismatches.
- 18 % of Kyber deliveries reached the reader before the writer had its own commit reply (negative ack latency).
- pgbench, fsync = off, median TPS: plain 15,513; plain-again 15,438; logical 15,329; kyber-idle 15,215;
  kyber-live 14,576 (-6.0 % vs plain, ranges do not overlap). WAL bytes per transaction, median: 1,525 / 1,552 /
  1,674 / 1,676 / 1,794.
- pgbench, fsync = on: plain 3,825; plain-again 3,591 (934-4,118); logical 4,113; kyber-idle 1,497; kyber-live 2,006
  (747-3,845). Not trusted: single runs of every kind fall to ~950. Follow-up (idle_check.sh, 12 shuffled rounds):
  plain 3,296 (948-4,054) vs kyber-idle 3,826 (919-4,101), so the gap did not repeat. In the follow-up the runs near
  950 TPS came right after a slow raw fsync (0.86-1.40 ms instead of ~0.4 ms), with and without Kyber.

## Caveats

- One subscriber, one simple query on the delta path, ~100 writes/s, no network delay, 2 CPUs shared by the server, the
  writer and the reader. Joins, aggregates, RLS, many subscribers, crashes and standbys were not tested.
- `reruns`, `probes` and `delta_checks` come from kyber.server(), i.e. Kyber counting itself. The independent evidence
  for unrelated updates is that the client received 0 deliveries.
- pgbench runs are 8 s, not the 60 s in the triage plan, to keep the run near 15 minutes.
- The poll and Kyber streams ran one after the other, not interleaved.
