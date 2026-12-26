//! hesim: drive Happy Eyeballs state machines with simulated DNS and connections.
//!
//!   hesim check    <algos>                     sanity checks; exits 1 on any surprise
//!   hesim trace    <scenario> <algo>           event log of one run
//!   hesim scenarios <algos> <out.json>         the fixed scenario table
//!   hesim mc       <algos> <n> <seed> <out.json>   Monte Carlo over a latency mix
//!   hesim sweep    <n> <seed> <out.json>       v3 with other Connection Attempt Delays
//!   hesim bench    <algos> <out.json>          wall time per state-machine call

mod driver;
mod machines;
mod model;

use std::fmt::Write as _;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::process::ExitCode;
use std::time::Instant;

use driver::{Algo, Outcome, run};
use model::{MIX, Rng, scenarios, trial};

fn algos(s: &str) -> Vec<Algo> {
    s.split(',').map(|a| Algo::parse(a).unwrap_or_else(|| panic!("unknown algo {a}"))).collect()
}

fn q(s: &str) -> String {
    format!("\"{}\"", s.replace('\\', "\\\\").replace('"', "\\\""))
}

fn write(path: &str, json: &str) {
    if let Some(dir) = std::path::Path::new(path).parent() {
        std::fs::create_dir_all(dir).expect("mkdir");
    }
    std::fs::write(path, json).expect("write json");
    println!("wrote {path}");
}

fn outcome_json(o: &Outcome) -> String {
    format!(
        "{{\"ok\": {}, \"t_ms\": {:.1}, \"attempts\": {}, \"dns_queries\": {}, \"winner\": {}}}",
        o.ok, o.t_ms, o.attempts, o.dns_queries, q(&o.winner)
    )
}

fn cell(o: &Outcome) -> String {
    if o.ok { format!("{:>7.0} {} {:<11}", o.t_ms, o.attempts, o.winner) } else { format!("{:>7} {} {:<11}", "none", o.attempts, "-") }
}

// ------------------------------------------------------------------ check

fn check(list: &[Algo]) -> ExitCode {
    let mut bad = 0;
    let mut expect = |what: &str, got: String, want: &str| {
        let ok = got == want;
        bad += usize::from(!ok);
        println!("{} {what}: {got}{}", if ok { "ok  " } else { "FAIL" }, if ok { String::new() } else { format!(" (want {want})") });
    };
    let sc = scenarios();
    let by = |id: &str| sc.iter().find(|s| s.id == id).expect("scenario").clone();
    let t = |a: Algo, id: &str| {
        let o = run(a, &by(id), false);
        format!("{:.1} ms via {}", o.t_ms, if o.ok { o.winner } else { "none".into() })
    };
    for &a in list {
        match a {
            // Hand-computed: DNS 20 ms, TCP+TLS = 2 x 25 ms, attempt delay 250 ms.
            Algo::Seq => {
                expect("seq healthy", t(a, "healthy"), "70.0 ms via v6/tcp");
                expect("seq v6-blackhole (10 s connect timeout)", t(a, "v6-blackhole"), "10070.0 ms via v4/tcp");
                expect("seq aaaa-lost (5 s resolver timeout)", t(a, "aaaa-lost"), "5050.0 ms via v4/tcp");
            }
            Algo::V2 => {
                expect("v2 healthy", t(a, "healthy"), "70.0 ms via v6/tcp");
                expect("v2 v6-blackhole (+250 ms)", t(a, "v6-blackhole"), "320.0 ms via v4/tcp");
                expect("v2 v6-refused (fail after 1 RTT)", t(a, "v6-refused"), "95.0 ms via v4/tcp");
                expect("v2 slow-aaaa (+50 ms resolution delay)", t(a, "slow-aaaa"), "120.0 ms via v4/tcp");
            }
            Algo::V3 => {
                // The first three outputs, as on the IETF 125 slide: HTTPS, AAAA, A.
                let mut he = happy_eyeballs::HappyEyeballs::new(model::HOST, model::PORT).expect("host");
                let now = Instant::now();
                let kinds: Vec<String> = (0..3)
                    .map(|_| match he.process_output(now) {
                        Some(happy_eyeballs::Output::SendDnsQuery { record_type, .. }) => format!("{record_type:?}"),
                        other => format!("{other:?}"),
                    })
                    .collect();
                expect("v3 first outputs", kinds.join(","), "Https,Aaaa,A");
                expect("v3 healthy", t(a, "healthy"), "70.0 ms via v6/tcp");
                expect("v3 v6-blackhole", t(a, "v6-blackhole"), "320.0 ms via v4/tcp");
                expect("v3 https-h3 (QUIC = 1 RTT)", t(a, "https-h3"), "45.0 ms via v6/h3");
            }
            Algo::V3Ctl => {
                // Control: with the HTTPS answer made uninformative, v3 must equal v2 everywhere.
                for s in &sc {
                    let (c, v) = (run(Algo::V3Ctl, s, false), run(Algo::V2, s, false));
                    expect(&format!("v3-ctl == v2 on {}", s.id), cell(&c), &cell(&v));
                }
            }
            Algo::V3NoH3 => {
                expect("v3-noh3 https-h3 uses TCP", t(a, "https-h3"), "70.0 ms via v6/tcp");
            }
        }
    }
    // Determinism: the same inputs give byte-identical results twice.
    let digest = || {
        let mut h = DefaultHasher::new();
        for s in &sc {
            for &a in list {
                let o = run(a, s, true);
                o.trace.hash(&mut h);
            }
        }
        let mut rng = Rng::new(7);
        for i in 0..2000 {
            let s = trial(&mut rng, &MIX, i);
            for &a in list {
                let o = run(a, &s, false);
                (o.t_ms.to_bits(), o.attempts, o.winner).hash(&mut h);
            }
        }
        h.finish()
    };
    let (d1, d2) = (digest(), digest());
    expect("deterministic (2 identical passes)", (d1 == d2).to_string(), "true");
    if bad == 0 {
        println!("all checks passed");
        ExitCode::SUCCESS
    } else {
        println!("{bad} CHECK(S) FAILED");
        ExitCode::FAILURE
    }
}

// ------------------------------------------------------------------ scenarios

fn table(list: &[Algo], out: &str) {
    let sc = scenarios();
    print!("{:<16}", "scenario");
    for a in list {
        print!("| {:<21}", format!("{} ms n winner", a.name()));
    }
    println!();
    let mut json = String::from("{\"unit\": \"virtual ms\", \"algos\": [");
    json += &list.iter().map(|a| q(a.name())).collect::<Vec<_>>().join(", ");
    json += "], \"rows\": [\n";
    for (i, s) in sc.iter().enumerate() {
        print!("{:<16}", s.id);
        let mut parts = Vec::new();
        for &a in list {
            let o = run(a, s, false);
            print!("| {} ", cell(&o));
            parts.push(format!("{}: {}", q(a.name()), outcome_json(&o)));
        }
        println!();
        let _ = write!(json, "  {{\"id\": {}, \"title\": {}, \"results\": {{{}}}}}", q(&s.id), q(&s.title), parts.join(", "));
        json += if i + 1 < sc.len() { ",\n" } else { "\n" };
    }
    json += "]}\n";
    write(out, &json);
}

// ------------------------------------------------------------------ monte carlo

fn pct(sorted: &[f64], p: f64) -> f64 {
    let i = ((p / 100.0) * (sorted.len() - 1) as f64).round() as usize;
    sorted[i]
}

fn mc(list: &[Algo], n: usize, seed: u64, out: &str) {
    let mut rng = Rng::new(seed);
    let trials: Vec<_> = (0..n).map(|i| trial(&mut rng, &MIX, i)).collect();
    let h3 = trials.iter().filter(|t| t.https.ans == model::Ans::Pos).count();
    let v6b = trials.iter().filter(|t| t.v6.tcp == model::Reach::Blackhole).count();
    let udp = trials.iter().filter(|t| t.v4.udp == model::Reach::Blackhole).count();
    println!("{n} trials, seed {seed}: h3 record {h3}, IPv6 broken {v6b}, UDP blocked {udp}");
    println!("{:<8} {:>7} {:>7} {:>7} {:>8} {:>8} {:>6} {:>5} {:>5} {:>5}", "algo", "p50", "p90", "p99", "p99.9", "max", "tries", "v6%", "h3%", "fail");
    let mut json = format!(
        "{{\"n\": {n}, \"seed\": {seed}, \"unit\": \"virtual ms\", \"mix\": {{\"dns_median_ms\": {}, \"dns_sigma\": {}, \"conn_median_ms\": {}, \"conn_sigma\": {}, \"p_v6_broken\": {}, \"p_udp_blocked\": {}, \"p_h3_record\": {}}}, \"counts\": {{\"h3_record\": {h3}, \"v6_broken\": {v6b}, \"udp_blocked\": {udp}}}, \"algos\": {{\n",
        MIX.dns_median, MIX.dns_sigma, MIX.conn_median, MIX.conn_sigma, MIX.p_v6_broken, MIX.p_udp_blocked, MIX.p_h3_record
    );
    for (k, &a) in list.iter().enumerate() {
        let outs: Vec<Outcome> = trials.iter().map(|t| run(a, t, false)).collect();
        let mut ts: Vec<f64> = outs.iter().map(|o| if o.ok { o.t_ms } else { driver::HORIZON_MS }).collect();
        ts.sort_by(f64::total_cmp);
        let fail = outs.iter().filter(|o| !o.ok).count();
        let tries = outs.iter().map(|o| f64::from(o.attempts)).sum::<f64>() / n as f64;
        let won = outs.iter().filter(|o| o.ok).count().max(1) as f64;
        let v6 = 100.0 * outs.iter().filter(|o| o.winner.starts_with("v6")).count() as f64 / won;
        let h3w = 100.0 * outs.iter().filter(|o| o.winner.contains("h3")).count() as f64 / won;
        let ps = [50.0, 90.0, 99.0, 99.9];
        let v: Vec<f64> = ps.iter().map(|&p| pct(&ts, p)).collect();
        println!(
            "{:<8} {:>7.1} {:>7.1} {:>7.1} {:>8.1} {:>8.1} {:>6.3} {:>5.1} {:>5.1} {:>5}",
            a.name(), v[0], v[1], v[2], v[3], ts[n - 1], tries, v6, h3w, fail
        );
        // 1000 quantiles for a CDF plot.
        let cdf: Vec<String> = (0..=1000).map(|i| format!("{:.1}", pct(&ts, i as f64 / 10.0))).collect();
        let _ = write!(
            json,
            "  {}: {{\"p50\": {:.1}, \"p90\": {:.1}, \"p99\": {:.1}, \"p99_9\": {:.1}, \"max\": {:.1}, \"mean_attempts\": {:.3}, \"v6_win_pct\": {:.1}, \"h3_win_pct\": {:.1}, \"failures\": {fail}, \"cdf_permille\": [{}]}}",
            q(a.name()), v[0], v[1], v[2], v[3], ts[n - 1], tries, v6, h3w, cdf.join(",")
        );
        json += if k + 1 < list.len() { ",\n" } else { "\n" };
    }
    json += "}}\n";
    write(out, &json);
}

// ------------------------------------------------------------------ sweep

/// The slides say Mozilla will likely tune the delays from Firefox's p99. Rerun the
/// same Monte Carlo trials with v3's `connection_attempt_delay` set to other values.
fn sweep(n: usize, seed: u64, out: &str) {
    let mut rng = Rng::new(seed);
    let trials: Vec<_> = (0..n).map(|i| trial(&mut rng, &MIX, i)).collect();
    println!("v3, {n} trials (seed {seed}), Connection Attempt Delay swept; other settings default");
    println!("{:>8} {:>7} {:>7} {:>7} {:>8} {:>7}", "CAD ms", "p50", "p90", "p99", "p99.9", "tries");
    let mut rows = Vec::new();
    for cad in [50u64, 100, 150, 200, 250, 300, 400, 500] {
        let mut ts = Vec::with_capacity(n);
        let mut tries = 0u64;
        for t in &trials {
            let mut cfg = happy_eyeballs::NetworkConfig::default();
            cfg.connection_attempt_delay = std::time::Duration::from_millis(cad);
            let mut he = happy_eyeballs::HappyEyeballs::new_with_network_config(model::HOST, model::PORT, cfg).expect("host");
            let o = driver::run_machine(&mut he, t, false);
            ts.push(if o.ok { o.t_ms } else { driver::HORIZON_MS });
            tries += u64::from(o.attempts);
        }
        ts.sort_by(f64::total_cmp);
        let v: Vec<f64> = [50.0, 90.0, 99.0, 99.9].iter().map(|&p| pct(&ts, p)).collect();
        let mean = tries as f64 / n as f64;
        println!("{cad:>8} {:>7.1} {:>7.1} {:>7.1} {:>8.1} {mean:>7.3}", v[0], v[1], v[2], v[3]);
        rows.push(format!(
            "  {{\"cad_ms\": {cad}, \"p50\": {:.1}, \"p90\": {:.1}, \"p99\": {:.1}, \"p99_9\": {:.1}, \"mean_attempts\": {mean:.3}}}",
            v[0], v[1], v[2], v[3]
        ));
    }
    write(out, &format!("{{\"n\": {n}, \"seed\": {seed}, \"unit\": \"virtual ms\", \"rows\": [\n{}\n]}}\n", rows.join(",\n")));
}

// ------------------------------------------------------------------ bench

fn bench(list: &[Algo], out: &str) {
    const ITERS: usize = 20_000;
    const REPS: usize = 11; // after one warm-up rep
    let sc = scenarios();
    let mut json = String::from("{\"iters_per_rep\": 20000, \"reps\": 11, \"unit\": \"ns per state-machine call (wall)\", \"rows\": [\n");
    let mut rows = Vec::new();
    println!("{:<8} {:<16} {:>6} {:>10} {:>10} {:>10}", "algo", "scenario", "calls", "median ns", "min", "max");
    for &a in list {
        for id in ["healthy", "v6-blackhole", "https-h3"] {
            let s = sc.iter().find(|s| s.id == id).expect("scenario");
            let mut per_call = Vec::new();
            let mut calls = 0;
            for rep in 0..=REPS {
                let t = Instant::now();
                let mut c = 0u64;
                for _ in 0..ITERS {
                    c += std::hint::black_box(run(a, std::hint::black_box(s), false)).calls;
                }
                let ns = t.elapsed().as_nanos() as f64;
                if rep > 0 {
                    per_call.push(ns / c as f64);
                }
                calls = c / ITERS as u64;
            }
            per_call.sort_by(f64::total_cmp);
            let med = per_call[REPS / 2];
            println!("{:<8} {:<16} {:>6} {:>10.1} {:>10.1} {:>10.1}", a.name(), id, calls, med, per_call[0], per_call[REPS - 1]);
            rows.push(format!(
                "  {{\"algo\": {}, \"scenario\": {}, \"calls_per_connection\": {calls}, \"median_ns\": {med:.1}, \"min_ns\": {:.1}, \"max_ns\": {:.1}}}",
                q(a.name()), q(id), per_call[0], per_call[REPS - 1]
            ));
        }
    }
    json += &rows.join(",\n");
    json += "\n]}\n";
    println!("(each call includes the simulator's own bookkeeping, not only the state machine)");
    write(out, &json);
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    let arg = |i: usize| args.get(i).map(String::as_str).unwrap_or_else(|| panic!("missing argument {i}"));
    match arg(1) {
        "check" => return check(&algos(arg(2))),
        "trace" => {
            let s = scenarios().into_iter().find(|s| s.id == arg(2)).expect("scenario");
            for &a in &algos(arg(3)) {
                println!("== {} / {}: {}", a.name(), s.id, s.title);
                for line in run(a, &s, true).trace {
                    println!("{line}");
                }
            }
        }
        "scenarios" => table(&algos(arg(2)), arg(3)),
        "mc" => mc(&algos(arg(2)), arg(3).parse().expect("n"), arg(4).parse().expect("seed"), arg(5)),
        "sweep" => sweep(arg(2).parse().expect("n"), arg(3).parse().expect("seed"), arg(4)),
        "bench" => bench(&algos(arg(2)), arg(3)),
        other => panic!("unknown command {other}"),
    }
    ExitCode::SUCCESS
}
