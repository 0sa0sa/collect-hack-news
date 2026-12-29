//! A minimal model of Obelisk's SQLite write path, used to compare three commit strategies on the
//! same 500-way fan-out workflow (benchmark-fibo's `fiboa-concurrent`: one workflow submits 500
//! `fibo(1)` activities and waits for all of them).
//!
//! Modes (one writer thread owns the connection, as in Obelisk's `sqlite_dao.rs`):
//!   commit  synchronous=FULL, one physical transaction per logical transaction (fsync per write)
//!   batch   synchronous=FULL, the writer drains every queued logical transaction into one
//!           physical transaction (Obelisk's batching, `fsync = "commit"`)
//!   group   synchronous=NORMAL + batching + group fsync (Obelisk 0.43 `fsync = "group"`): commits
//!           do not wait for the disk; a reveal waits until one WAL fsync covers its commit
//!   nowait  synchronous=NORMAL + batching, reveals never wait ("cheat mode"; control only)
//!
//!   gf run --mode M --db PATH [--children 500] [--workers 100] [--join sequential|none]
//!          [--ack FILE] [--no-checkpoint]
//!   gf verify --db PATH --ack FILE       acknowledged reveals present in the database?
//!   gf probe --file PATH [--n 200]       latency of one 4 KiB append + fdatasync
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use std::collections::HashMap;
use std::fs::OpenOptions;
use std::io::Write as _;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, mpsc};
use std::time::{Duration, Instant};

#[derive(Clone, Copy, PartialEq, Debug)]
enum Mode {
    Commit,
    Batch,
    Group,
    NoWait,
}

impl Mode {
    fn parse(s: &str) -> Mode {
        match s {
            "commit" => Mode::Commit,
            "batch" => Mode::Batch,
            "group" => Mode::Group,
            "nowait" => Mode::NoWait,
            _ => panic!("unknown mode {s:?}"),
        }
    }
    fn name(self) -> &'static str {
        match self {
            Mode::Commit => "commit",
            Mode::Batch => "batch",
            Mode::Group => "group",
            Mode::NoWait => "nowait",
        }
    }
    fn synchronous(self) -> &'static str {
        match self {
            Mode::Commit | Mode::Batch => "FULL",
            Mode::Group | Mode::NoWait => "NORMAL",
        }
    }
    fn batches(self) -> bool {
        self != Mode::Commit
    }
}

// ---------------------------------------------------------------------------------------------
// Group fsync: a port of Obelisk v0.43.0 crates/db-sqlite/src/durability.rs to threads.
// The writer numbers each physical commit; a reveal waits until `synced >= seq`; one syncer
// fsyncs the WAL, and every commit made before the fsync started is covered by it.
// ---------------------------------------------------------------------------------------------

const IDLE_SYNC_DELAY: Duration = Duration::from_secs(1);

#[derive(Default)]
struct DurState {
    committed: u64,
    wanted: u64,
    synced: u64,
    syncs: u64,
    stop: bool,
}

struct Durability {
    wal: PathBuf,
    st: Mutex<DurState>,
    cv: Condvar,
}

impl Durability {
    /// Writer thread, after a physical transaction committed: its commit number.
    fn committed(&self) -> u64 {
        let mut st = self.st.lock().unwrap();
        st.committed += 1;
        self.cv.notify_all();
        st.committed
    }

    /// Waits until commit `seq` is covered by a WAL fsync.
    fn wait_seq(&self, seq: u64) {
        let mut st = self.st.lock().unwrap();
        if st.synced >= seq {
            return;
        }
        if st.wanted < seq {
            st.wanted = seq;
            self.cv.notify_all();
        }
        while st.synced < seq {
            st = self.cv.wait(st).unwrap();
        }
    }

    /// Flushes everything written to the WAL so far (any descriptor flushes the file).
    fn fsync_wal(&self) {
        match OpenOptions::new().read(true).write(true).open(&self.wal) {
            Ok(f) => f.sync_data().expect("fsync of the WAL failed"),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
            Err(e) => panic!("cannot open the WAL: {e}"),
        }
    }

    /// One sync at a time; waiters that arrive during a sync are released by the next one.
    /// Commits nobody waited for are synced after IDLE_SYNC_DELAY.
    fn run_syncer(&self) {
        loop {
            let target = {
                let mut st = self.st.lock().unwrap();
                let mut idle_since: Option<Instant> = None;
                loop {
                    if st.stop {
                        return;
                    }
                    if st.wanted > st.synced {
                        break st.committed;
                    }
                    if st.committed > st.synced {
                        let since = *idle_since.get_or_insert_with(Instant::now);
                        let left = IDLE_SYNC_DELAY.saturating_sub(since.elapsed());
                        if left.is_zero() {
                            break st.committed;
                        }
                        st = self.cv.wait_timeout(st, left).unwrap().0;
                    } else {
                        idle_since = None;
                        st = self.cv.wait(st).unwrap();
                    }
                }
            };
            // The fsync starts after `target` was read, so it covers commits 1..=target.
            self.fsync_wal();
            let mut st = self.st.lock().unwrap();
            st.synced = st.synced.max(target);
            st.syncs += 1;
            self.cv.notify_all();
        }
    }
}

// ---------------------------------------------------------------------------------------------
// The writer thread and the logical transactions of the workflow.
// ---------------------------------------------------------------------------------------------

const PARENT: i64 = 0;

enum Op {
    CreateParent,
    CreateChildren(i64),
    Lock(i64),
    Finish(i64, i64),
    JoinNext(i64),
    FinishParent,
}

struct Ltx {
    op: Op,
    reply: mpsc::SyncSender<(u64, i64)>, // (commit number, value)
}

#[derive(Default)]
struct WriterStats {
    physical: AtomicU64,
    logical: AtomicU64,
    max_batch: AtomicU64,
}

fn event(tx: &rusqlite::Transaction, execution: i64, kind: &str) -> rusqlite::Result<()> {
    // Roughly the size of a serialized Obelisk execution event.
    let payload = format!(
        r#"{{"execution_id":"E_{execution:026}","kind":"{kind}","ffqn":"benchmark:fibo/fibo.fibo","params":[1],"component_digest":"sha256:{:064x}","created_at":"2026-12-29T00:00:00Z"}}"#,
        execution
    );
    tx.prepare_cached("INSERT INTO t_event (execution_id, kind, payload) VALUES (?1, ?2, ?3)")?
        .execute(params![execution, kind, payload])?;
    Ok(())
}

fn apply(tx: &rusqlite::Transaction, op: &Op) -> rusqlite::Result<i64> {
    match *op {
        Op::CreateParent => {
            tx.execute("INSERT INTO t_execution (id, parent, state) VALUES (?1, NULL, 'pending')", [PARENT])?;
            event(tx, PARENT, "created")?;
            Ok(0)
        }
        Op::CreateChildren(n) => {
            for id in 1..=n {
                tx.prepare_cached("INSERT INTO t_execution (id, parent, state) VALUES (?1, ?2, 'pending')")?
                    .execute(params![id, PARENT])?;
                event(tx, id, "created")?;
            }
            event(tx, PARENT, "join_set_submitted")?;
            Ok(n)
        }
        Op::Lock(id) => {
            let n = tx
                .prepare_cached("UPDATE t_execution SET state = 'locked', version = version + 1 WHERE id = ?1 AND state = 'pending'")?
                .execute([id])?;
            assert_eq!(n, 1, "lock of {id} changed {n} rows");
            event(tx, id, "locked")?;
            Ok(0)
        }
        Op::Finish(id, value) => {
            let n = tx
                .prepare_cached("UPDATE t_execution SET state = 'finished', result = ?2, version = version + 1 WHERE id = ?1 AND state = 'locked'")?
                .execute(params![id, value])?;
            assert_eq!(n, 1, "finish of {id} changed {n} rows");
            event(tx, id, "finished")?;
            // append_batch_respond_to_parent: the child's result lands in the parent's log.
            tx.prepare_cached("INSERT INTO t_response (parent, child, value) VALUES (?1, ?2, ?3)")?
                .execute(params![PARENT, id, value])?;
            Ok(0)
        }
        Op::JoinNext(child) => {
            // The workflow consumed one response: a new event in its own (replayable) history.
            event(tx, PARENT, "join_next")?;
            tx.prepare_cached("UPDATE t_execution SET version = version + 1 WHERE id = ?1")?.execute([PARENT])?;
            Ok(child)
        }
        Op::FinishParent => {
            let sum: i64 = tx.query_row("SELECT coalesce(sum(value), 0) FROM t_response WHERE parent = ?1", [PARENT], |r| r.get(0))?;
            tx.execute("UPDATE t_execution SET state = 'finished', result = ?2 WHERE id = ?1", params![PARENT, sum])?;
            event(tx, PARENT, "finished")?;
            Ok(sum)
        }
    }
}

fn run_writer(mut conn: Connection, mode: Mode, rx: mpsc::Receiver<Ltx>, dur: Option<Arc<Durability>>, stats: Arc<WriterStats>) {
    while let Ok(first) = rx.recv() {
        let mut list = vec![first];
        if mode.batches() {
            while let Ok(more) = rx.try_recv() {
                list.push(more);
            }
        }
        let tx = conn.transaction_with_behavior(TransactionBehavior::Immediate).unwrap();
        let values: Vec<i64> = list.iter().map(|l| apply(&tx, &l.op).unwrap()).collect();
        tx.commit().unwrap(); // with FULL this returns after the WAL fsync
        stats.physical.fetch_add(1, Ordering::Relaxed);
        stats.logical.fetch_add(list.len() as u64, Ordering::Relaxed);
        stats.max_batch.fetch_max(list.len() as u64, Ordering::Relaxed);
        // Numbered before any caller is notified.
        let seq = dur.as_ref().map_or(0, |d| d.committed());
        for (l, v) in list.into_iter().zip(values) {
            let _ = l.reply.send((seq, v));
        }
    }
}

#[derive(Clone)]
struct Db {
    tx: mpsc::Sender<Ltx>,
    dur: Option<Arc<Durability>>,
}

impl Db {
    /// Sends a logical transaction and waits for its physical commit.
    fn write(&self, op: Op) -> (u64, i64) {
        let (reply, rx) = mpsc::sync_channel(1);
        self.tx.send(Ltx { op, reply }).unwrap();
        rx.recv().unwrap()
    }
    /// A reveal point: before the outside world sees this commit, it must be on disk.
    fn reveal(&self, seq: u64) {
        if let Some(d) = &self.dur {
            d.wait_seq(seq);
        }
    }
}

fn open(path: &Path, mode: Mode, checkpoint: bool) -> Connection {
    let conn = Connection::open(path).unwrap();
    let jm: String = conn.pragma_update_and_check(None, "journal_mode", "wal", |r| r.get(0)).unwrap();
    assert_eq!(jm, "wal");
    // Obelisk's defaults (sqlite_dao.rs PRAGMA), synchronous per mode.
    for (k, v) in [
        ("synchronous", mode.synchronous()),
        ("foreign_keys", "true"),
        ("busy_timeout", "1000"),
        ("cache_size", "10000"),
        ("temp_store", "MEMORY"),
        ("mmap_size", "134217728"),
        ("journal_size_limit", "67108864"),
    ] {
        conn.pragma_update(None, k, v).unwrap();
    }
    if !checkpoint {
        // Crash runs only: the WAL only grows, so "the WAL as of the last fsync" is a prefix of it.
        conn.pragma_update(None, "wal_autocheckpoint", 0).unwrap();
    }
    conn
}

fn schema(conn: &Connection) {
    conn.execute_batch(
        "CREATE TABLE t_execution (id INTEGER PRIMARY KEY, parent INTEGER, state TEXT NOT NULL,
                                   result INTEGER, version INTEGER NOT NULL DEFAULT 0);
         CREATE TABLE t_event (id INTEGER PRIMARY KEY AUTOINCREMENT, execution_id INTEGER NOT NULL,
                               kind TEXT NOT NULL, payload TEXT NOT NULL);
         CREATE INDEX idx_event_execution ON t_event (execution_id);
         CREATE TABLE t_response (id INTEGER PRIMARY KEY AUTOINCREMENT, parent INTEGER NOT NULL,
                                  child INTEGER NOT NULL UNIQUE, value INTEGER NOT NULL);",
    )
    .unwrap();
}

fn fibo(n: u64) -> u64 {
    if n <= 1 { n } else { fibo(n - 1) + fibo(n - 2) }
}

struct Acks(Option<Mutex<std::fs::File>>);
impl Acks {
    /// The outside world's record: written only after the reveal returned.
    fn ack(&self, line: &str) {
        if let Some(f) = &self.0 {
            f.lock().unwrap().write_all(format!("{line}\n").as_bytes()).unwrap();
        }
    }
}

fn wal_of(db: &Path) -> PathBuf {
    let mut s = db.as_os_str().to_owned();
    s.push("-wal");
    PathBuf::from(s)
}

fn cmd_run(args: &HashMap<String, String>) {
    let mode = Mode::parse(&args["mode"]);
    let db = PathBuf::from(&args["db"]);
    let children: i64 = args.get("children").map_or(500, |s| s.parse().unwrap());
    let workers: usize = args.get("workers").map_or(100, |s| s.parse().unwrap());
    let checkpoint = !args.contains_key("no-checkpoint");
    // sequential: the workflow records each response (await-next) before asking for the next one,
    // a chain of dependent writes; none: it only records the final result.
    let join_sequential = match args.get("join").map_or("sequential", String::as_str) {
        "sequential" => true,
        "none" => false,
        other => panic!("unknown --join {other:?}"),
    };
    let acks = Arc::new(Acks(args.get("ack").map(|p| {
        Mutex::new(OpenOptions::new().create(true).append(true).open(p).unwrap())
    })));

    let conn = open(&db, mode, checkpoint);
    schema(&conn);
    let sync_now: i64 = conn.pragma_query_value(None, "synchronous", |r| r.get(0)).unwrap();
    let durability = Arc::new(Durability { wal: wal_of(&db), st: Mutex::default(), cv: Condvar::new() });
    // Startup sync (Obelisk fsyncs the WAL once on startup): the schema is on disk in every mode.
    durability.fsync_wal();

    let stats = Arc::new(WriterStats::default());
    let (tx, rx) = mpsc::channel();
    let dur = (mode == Mode::Group).then(|| durability.clone());
    let writer = {
        let (dur, stats) = (dur.clone(), stats.clone());
        std::thread::spawn(move || run_writer(conn, mode, rx, dur, stats))
    };
    let syncer = dur.clone().map(|d| std::thread::spawn(move || d.run_syncer()));
    let db_handle = Db { tx, dur };

    // Client: create the workflow (TxSync::Wait: the API response is a reveal).
    let (seq, _) = db_handle.write(Op::CreateParent);
    db_handle.reveal(seq);
    acks.ack("parent created");
    let t0 = Instant::now();

    // Workflow: submit 500 child activities in one logical transaction (TxSync::Later).
    db_handle.write(Op::CreateChildren(children));
    let (work_tx, work_rx) = mpsc::channel::<i64>();
    for id in 1..=children {
        work_tx.send(id).unwrap();
    }
    drop(work_tx);
    let work_rx = Arc::new(Mutex::new(work_rx));
    let (done_tx, done_rx) = mpsc::channel::<i64>();
    let pool: Vec<_> = (0..workers)
        .map(|_| {
            let (db, work_rx, done_tx, acks) = (db_handle.clone(), work_rx.clone(), done_tx.clone(), acks.clone());
            std::thread::spawn(move || loop {
                let Ok(id) = work_rx.lock().unwrap().recv() else { return };
                let (seq, _) = db.write(Op::Lock(id)); // TxSync::Later
                db.reveal(seq); // before an activity runs
                acks.ack(&format!("child {id}"));
                let v = fibo(1) as i64;
                db.write(Op::Finish(id, v)); // TxSync::Later
                done_tx.send(id).unwrap();
            })
        })
        .collect();
    drop(done_tx);
    let mut joined = 0;
    for _ in 0..children {
        let id = done_rx.recv().unwrap();
        if join_sequential {
            joined += 1;
            let (_, got) = db_handle.write(Op::JoinNext(id)); // TxSync::Later, but FULL waits here
            assert_eq!(got, id);
        }
    }
    // Workflow wakes up with all responses and finishes; the client's status query is a reveal.
    let (seq, sum) = db_handle.write(Op::FinishParent);
    db_handle.reveal(seq);
    let wall = t0.elapsed().as_secs_f64();
    acks.ack(&format!("parent finished {sum}"));

    for w in pool {
        w.join().unwrap();
    }
    drop(db_handle);
    writer.join().unwrap();
    if let Some(s) = syncer {
        durability.st.lock().unwrap().stop = true;
        durability.cv.notify_all();
        s.join().unwrap();
    }
    durability.fsync_wal(); // shutdown sync, every mode
    let group_syncs = durability.st.lock().unwrap().syncs;

    // Self-check: a wrong workload must fail loudly.
    let check = Connection::open(&db).unwrap();
    let (finished, total): (i64, i64) = check
        .query_row("SELECT count(*) FILTER (WHERE state = 'finished' AND result = 1), count(*) FROM t_execution WHERE parent = 0", [], |r| Ok((r.get(0)?, r.get(1)?)))
        .unwrap();
    let parent: i64 = check.query_row("SELECT result FROM t_execution WHERE id = 0 AND state = 'finished'", [], |r| r.get(0)).unwrap();
    assert!(finished == children && total == children && parent == children && sum == children,
        "WORKLOAD-FAIL finished={finished} total={total} parent={parent} sum={sum}");

    println!(
        r#"{{"mode":"{}","synchronous":{},"children":{},"workers":{},"wall_s":{:.6},"per_s":{:.1},"physical_commits":{},"logical_txns":{},"max_batch":{},"group_syncs":{},"parent_result":{},"join":"{}","joined":{}}}"#,
        mode.name(), sync_now, children, workers, wall, children as f64 / wall,
        stats.physical.load(Ordering::Relaxed), stats.logical.load(Ordering::Relaxed),
        stats.max_batch.load(Ordering::Relaxed), group_syncs, parent,
        if join_sequential { "sequential" } else { "none" }, joined
    );
}

fn cmd_verify(args: &HashMap<String, String>) {
    let db = PathBuf::from(&args["db"]);
    let acked: Vec<String> = std::fs::read_to_string(&args["ack"]).unwrap().lines().map(String::from).collect();
    let conn = Connection::open_with_flags(&db, OpenFlags::SQLITE_OPEN_READ_WRITE).unwrap();
    let tables: i64 = conn.query_row("SELECT count(*) FROM sqlite_master WHERE name = 't_execution'", [], |r| r.get(0)).unwrap();
    let state = |id: i64| -> Option<String> {
        if tables == 0 {
            return None;
        }
        conn.query_row("SELECT state FROM t_execution WHERE id = ?1", [id], |r| r.get(0)).ok()
    };
    let (mut n, mut lost) = (0, Vec::new());
    for line in &acked {
        let ok = if let Some(id) = line.strip_prefix("child ") {
            let id: i64 = id.parse().unwrap();
            matches!(state(id).as_deref(), Some("locked") | Some("finished"))
        } else if line == "parent created" {
            state(PARENT).is_some()
        } else if line.starts_with("parent finished") {
            state(PARENT).as_deref() == Some("finished")
        } else {
            panic!("bad ack line {line:?}")
        };
        n += 1;
        if !ok {
            lost.push(line.clone());
        }
    }
    let rows: i64 = if tables == 0 { 0 } else { conn.query_row("SELECT count(*) FROM t_execution", [], |r| r.get(0)).unwrap() };
    let events: i64 = if tables == 0 { 0 } else { conn.query_row("SELECT count(*) FROM t_event", [], |r| r.get(0)).unwrap() };
    let integrity: String = conn.query_row("PRAGMA integrity_check", [], |r| r.get(0)).unwrap();
    println!(
        r#"{{"acked":{},"lost":{},"executions_in_db":{},"events_in_db":{},"integrity":"{}","first_lost":{:?}}}"#,
        n, lost.len(), rows, events, integrity, lost.first().cloned().unwrap_or_default()
    );
}

fn cmd_probe(args: &HashMap<String, String>) {
    let n: usize = args.get("n").map_or(200, |s| s.parse().unwrap());
    let mut f = OpenOptions::new().create(true).truncate(true).write(true).open(&args["file"]).unwrap();
    let block = vec![7u8; 4096];
    let mut lat = Vec::with_capacity(n);
    for _ in 0..n {
        f.write_all(&block).unwrap();
        let t = Instant::now();
        f.sync_data().unwrap();
        lat.push(t.elapsed().as_secs_f64() * 1e3);
    }
    lat.sort_by(|a, b| a.partial_cmp(b).unwrap());
    println!(
        r#"{{"n":{},"fdatasync_ms_median":{:.4},"fdatasync_ms_min":{:.4},"fdatasync_ms_p90":{:.4},"fdatasync_ms_max":{:.4}}}"#,
        n, lat[n / 2], lat[0], lat[n * 9 / 10], lat[n - 1]
    );
}

fn main() {
    let argv: Vec<String> = std::env::args().skip(1).collect();
    let mut args = HashMap::new();
    let mut i = 1;
    while i < argv.len() {
        let k = argv[i].trim_start_matches("--").to_string();
        if i + 1 < argv.len() && !argv[i + 1].starts_with("--") {
            args.insert(k, argv[i + 1].clone());
            i += 2;
        } else {
            args.insert(k, String::new());
            i += 1;
        }
    }
    match argv.first().map(String::as_str) {
        Some("run") => cmd_run(&args),
        Some("verify") => cmd_verify(&args),
        Some("probe") => cmd_probe(&args),
        _ => panic!("usage: gf run|verify|probe ..."),
    }
}
