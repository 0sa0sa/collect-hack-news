//! jmask: generate synthetic JSON, check the three in-string masks against each other, time them.
//!
//!   jmask example                       the article's ["6\"", 28] through every method
//!   jmask gen DIR                       10 inputs of 10 MB + DIR/made.json
//!   jmask verify DIR METHODS OUT.json   compare METHODS against the state machine
//!   jmask workdepth OUT.json            count Brent–Kung combines and rounds for several n
//!   jmask bench METHODS THREADS MB REPS OUT.json
//!
//! JSON is written by hand (no serde) so rayon is the only dependency.
use jmask::*;
use std::fmt::Write as _;
use std::time::Instant;
use std::{env, fs, process};

const INPUTS: &[(&str, f64, u8)] = &[
    // name, escape chance per string char, kinds (0 none, 1 no quote, 2 all incl. \")
    ("plain", 0.0, 0),
    ("noquote-1pct", 0.01, 1),
    ("noquote-10pct", 0.10, 1),
    ("all-2e-6", 2e-6, 2),
    ("all-1e-5", 1e-5, 2),
    ("all-1e-4", 1e-4, 2),
    ("all-1e-3", 1e-3, 2),
    ("all-1pct", 0.01, 2),
    ("all-5pct", 0.05, 2),
    ("all-20pct", 0.20, 2),
];
const INPUT_BYTES: usize = 10_000_000;

fn esc(k: u8) -> Esc {
    match k {
        0 => Esc::None,
        1 => Esc::NoQuote,
        _ => Esc::All,
    }
}

fn die(msg: &str) -> ! {
    eprintln!("FAIL: {msg}");
    process::exit(1)
}

fn stats(v: &mut [f64]) -> (f64, f64, f64) {
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    (v[v.len() / 2], v[0], v[v.len() - 1])
}

fn run_method(m: &str, bytes: &[u8], scratch: &mut [u8], mask: &mut [u8]) -> Option<Work> {
    match m {
        "fsm" => {
            fsm_mask(bytes, mask);
            None
        }
        "naive" => {
            naive_mask(bytes, mask);
            None
        }
        "bk" => Some(bk_mask(bytes, scratch, mask)),
        "blocked" => Some(blocked_mask(bytes, mask)),
        "copy" => {
            copy_control(bytes, mask);
            None
        }
        _ => die(&format!("unknown method {m}")),
    }
}

fn example() {
    let s = br#"["6\"", 28]"#;
    let want = [0u8, 0, 1, 1, 2, 1, 0, 0, 0, 0, 0];
    println!("input   {}", String::from_utf8_lossy(s));
    println!("bytes   {}", s.iter().map(|&b| format!("{:>2}", b as char)).collect::<String>());
    let mut bad = false;
    for m in ["fsm", "naive", "bk", "blocked"] {
        let mut mask = vec![9u8; s.len()];
        let mut t = vec![0u8; s.len()];
        run_method(m, s, &mut t, &mut mask);
        let line: String = mask.iter().map(|v| format!("{v:>2}")).collect();
        let ok = if m == "naive" {
            mask.iter().zip(want).all(|(&a, b)| a == (b != OUT) as u8)
        } else {
            mask == want
        };
        println!("{m:<7} {line}   {}", if ok { "matches the article" } else { "DIFFERS" });
        if m != "naive" && !ok {
            bad = true;
        }
    }
    println!("article {}", want.iter().map(|v| format!("{v:>2}")).collect::<String>());
    if bad {
        die("state machine or scan disagrees with the article's 0 0 1 1 2 1 0 0 0 0 0");
    }
    println!("PASS: fsm, bk, blocked = article; naive (0/1 parity) is wrong from the comma on");
}

fn generate(dir: &str) {
    fs::create_dir_all(dir).unwrap();
    let mut j = String::from("{");
    for (i, (name, p, k)) in INPUTS.iter().enumerate() {
        let (bytes, m) = gen_json(INPUT_BYTES, 1000 + i as u64, *p, esc(*k));
        fs::write(format!("{dir}/{name}.json"), &bytes).unwrap();
        println!("{name:<14} {:>10} bytes  strings {:>7}  escapes {:>8}  escaped quotes {:>7}", bytes.len(), m.strings, m.escapes, m.escaped_quotes);
        let _ = write!(j, "{}\"{name}\":{{\"bytes\":{},\"strings\":{},\"escapes\":{},\"escaped_quotes\":{},\"p\":{p}}}",
                       if i > 0 { "," } else { "" }, bytes.len(), m.strings, m.escapes, m.escaped_quotes);
    }
    j.push('}');
    fs::write(format!("{dir}/made.json"), j).unwrap();
}

/// Tiny reader for the flat {"name": number} file written by check.py.
fn read_counts(path: &str) -> Vec<(String, u64)> {
    let s = fs::read_to_string(path).unwrap_or_else(|_| die(&format!("missing {path} (run check.py first)")));
    s.trim().trim_start_matches('{').trim_end_matches('}').split(',').filter(|kv| !kv.trim().is_empty()).map(|kv| {
        let (k, v) = kv.split_once(':').unwrap();
        (k.trim().trim_matches('"').to_string(), v.trim().parse().unwrap())
    }).collect()
}

fn verify(dir: &str, methods: &str, out: &str) {
    let py = read_counts(&format!("{dir}/python.json"));
    let made = fs::read_to_string(format!("{dir}/made.json")).unwrap();
    let methods: Vec<&str> = methods.split(',').collect();
    let mut rows = Vec::new();
    let mut totals = vec![0u64; methods.len()];
    let mut all_bytes = 0u64;
    println!("{:<14} {:>9} {:>8} {:>8}  {}", "input", "strings", "esc.\"", "python", methods.iter().map(|m| format!("{m:>22}")).collect::<String>());
    for (name, p, k) in INPUTS {
        let bytes = fs::read(format!("{dir}/{name}.json")).unwrap();
        let mut reference = vec![9u8; bytes.len()];
        fsm_mask(&bytes, &mut reference);
        // sanity: opening quotes seen by the state machine = strings the generator wrote = strings Python parsed
        let opened = bytes.iter().zip(&reference).filter(|&(&b, &s)| b == b'"' && s == OUT).count() as u64;
        let py_count = py.iter().find(|(n, _)| n == name).map(|x| x.1).unwrap_or_else(|| die(&format!("{name} not in python.json")));
        let gen_count: u64 = made.split(&format!("\"{name}\":{{")).nth(1).and_then(|r| r.split("\"strings\":").nth(1))
            .and_then(|r| r.split(',').next()).and_then(|v| v.parse().ok()).unwrap_or_else(|| die("made.json unreadable"));
        let eq: u64 = made.split(&format!("\"{name}\":{{")).nth(1).and_then(|r| r.split("\"escaped_quotes\":").nth(1))
            .and_then(|r| r.split(',').next()).and_then(|v| v.parse().ok()).unwrap();
        if opened != py_count || opened != gen_count {
            die(&format!("{name}: state machine opened {opened} strings, generator wrote {gen_count}, Python parsed {py_count}"));
        }
        if *reference.last().unwrap() != OUT {
            die(&format!("{name}: document does not end outside a string"));
        }
        let mut cells = String::new();
        let mut j = format!("{{\"input\":\"{name}\",\"p\":{p},\"kinds\":{k},\"bytes\":{},\"strings\":{opened},\"escaped_quotes\":{eq},\"methods\":{{", bytes.len());
        for (mi, m) in methods.iter().enumerate() {
            let mut mask = vec![9u8; bytes.len()];
            let mut t = vec![0u8; if *m == "bk" { bytes.len() } else { 0 }];
            run_method(m, &bytes, &mut t, &mut mask);
            // naive yields 0/1, compare "in string"; scans yield the 3 states, compare exactly
            let wrong: Vec<usize> = if *m == "naive" {
                (0..bytes.len()).filter(|&i| mask[i] != (reference[i] != OUT) as u8).collect()
            } else {
                (0..bytes.len()).filter(|&i| mask[i] != reference[i]).collect()
            };
            let n = wrong.len() as u64;
            totals[mi] += n;
            let pct = 100.0 * n as f64 / bytes.len() as f64;
            let first = wrong.first().map(|&i| i as i64).unwrap_or(-1);
            let _ = write!(cells, "{:>22}", format!("{n} ({pct:.2}%)"));
            let _ = write!(j, "{}\"{m}\":{{\"wrong\":{n},\"pct\":{pct:.4},\"first_wrong\":{first}}}", if mi > 0 { "," } else { "" });
            if *m == "naive" && eq == 0 && n != 0 {
                die(&format!("{name}: no escaped quote, yet naive counting is wrong on {n} bytes (control failed)"));
            }
        }
        all_bytes += bytes.len() as u64;
        j.push_str("}}");
        rows.push(j);
        println!("{name:<14} {opened:>9} {eq:>8} {py_count:>8}  {cells}");
    }
    let mut scans_bad = false;
    for (mi, m) in methods.iter().enumerate() {
        println!("mismatched bytes ({m}): {} of {all_bytes}", totals[mi]);
        if *m != "naive" && totals[mi] != 0 {
            scans_bad = true;
        }
    }
    fs::write(out, format!("{{\"reference\":\"fsm\",\"inputs\":[{}]}}\n", rows.join(","))).unwrap();
    if scans_bad {
        die("a scan disagrees with the state machine");
    }
    println!("string counts: state machine = generator = Python on all {} inputs", INPUTS.len());
}

fn workdepth(out: &str) {
    let mut a: Vec<u64> = (1..=8).collect();
    let w = brent_kung(&mut a, |x, y| x + y);
    println!("sum 1..8 -> {a:?}: {} additions in {} rounds (article: 11 additions, 5 rounds)", w.ops, w.rounds);
    if w != (Work { ops: 11, rounds: 5 }) || a != [1, 3, 6, 10, 15, 21, 28, 36] {
        die("Brent–Kung on 1..8 does not match the article");
    }
    let mut rows = vec![format!("{{\"n\":8,\"what\":\"sum 1..8\",\"ops\":{},\"rounds\":{}}}", w.ops, w.rounds)];
    println!("{:>11} {:>11} {:>7} {:>7} {:>12}", "n", "combines", "/n", "rounds", "2*log2(n)-1");
    for &n in &[1usize << 10, 1000, 1 << 16, 1_000_000, 1 << 20, 1 << 24, 100_000_000] {
        let (bytes, _) = gen_json(n, 7, 0.01, Esc::All);
        let bytes = &bytes[..n];
        let mut t = vec![0u8; n];
        let mut mask = vec![0u8; n];
        let w = bk_mask(bytes, &mut t, &mut mask);
        let lg = (n as f64).log2();
        let bound = 2.0 * lg.floor() - 1.0;
        println!("{n:>11} {:>11} {:>7.3} {:>7} {bound:>12}", w.ops, w.ops as f64 / n as f64, w.rounds);
        if w.ops as f64 >= 2.0 * n as f64 || w.rounds as f64 > 2.0 * lg.ceil() {
            die(&format!("n={n}: {} combines / {} rounds is outside O(n) / O(log n)", w.ops, w.rounds));
        }
        rows.push(format!("{{\"n\":{n},\"what\":\"bytes\",\"ops\":{},\"rounds\":{},\"log2n\":{lg:.4}}}", w.ops, w.rounds));
    }
    fs::write(out, format!("{{\"rows\":[{}]}}\n", rows.join(","))).unwrap();
    println!("PASS: combines < 2n and rounds <= 2*ceil(log2 n) for every n");
}

fn cgroup_cpu() -> String {
    fs::read_to_string("/sys/fs/cgroup/cpu.max").map(|s| s.trim().to_string()).unwrap_or_else(|_| "unknown".into())
}

/// (nr_throttled, throttled_usec) from the cgroup: how often the CPU quota stopped us.
fn throttled() -> (u64, u64) {
    let s = fs::read_to_string("/sys/fs/cgroup/cpu.stat").unwrap_or_default();
    let get = |k: &str| s.lines().find_map(|l| l.strip_prefix(k).map(|v| v.trim().parse().unwrap_or(0))).unwrap_or(0);
    (get("nr_throttled "), get("throttled_usec "))
}

fn bench(methods: &str, threads: &str, mbs: &str, reps: usize, out: &str) {
    let threads: Vec<usize> = threads.split(',').map(|t| t.parse().unwrap()).collect();
    let methods: Vec<&str> = methods.split(',').collect();
    let cpus = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(0);
    println!("available_parallelism {cpus}, cgroup cpu.max \"{}\", {reps} runs per cell after 2 warm-ups", cgroup_cpu());
    println!("{:<8} {:>6} {:>7} {:>9} {:>17} {:>10}", "method", "MB", "threads", "GB/s", "min-max", "throttled");
    let mut rows = Vec::new();
    for mb in mbs.split(',').map(|m| m.parse::<usize>().unwrap()) {
        let (mut bytes, _) = gen_json(mb * 1_000_000, 42, 0.01, Esc::All);
        bytes.truncate(mb * 1_000_000);
        let n = bytes.len();
        let mut reference = vec![0u8; n];
        fsm_mask(&bytes, &mut reference);
        let mut mask = vec![0u8; n];
        let mut scratch = vec![0u8; n];
        for m in &methods {
            let ts: &[usize] = if *m == "fsm" { &[1] } else { &threads };
            for &t in ts {
                let pool = rayon::ThreadPoolBuilder::new().num_threads(t).build().unwrap();
                let th0 = throttled();
                let mut secs: Vec<f64> = pool.install(|| {
                    (0..reps + 2).map(|_| {
                        mask.fill(9);
                        let t0 = Instant::now();
                        run_method(m, &bytes, &mut scratch, &mut mask);
                        t0.elapsed().as_secs_f64()
                    }).skip(2).collect()
                });
                let th1 = throttled();
                let (thr_n, thr_ms) = (th1.0 - th0.0, (th1.1 - th0.1) as f64 / 1000.0);
                // sanity on the last run's output
                let ok = match *m {
                    "fsm" | "bk" | "blocked" => mask == reference,
                    "copy" => mask == bytes,
                    _ => true,
                };
                if !ok {
                    die(&format!("{m} with {t} threads on {mb} MB produced a wrong mask"));
                }
                let (med, lo, hi) = stats(&mut secs);
                let g = |s: f64| n as f64 / s / 1e9;
                println!("{m:<8} {mb:>6} {t:>7} {:>9.3} {:>17} {:>10}", g(med), format!("{:.3}-{:.3}", g(hi), g(lo)), format!("{thr_n}x {thr_ms:.0}ms"));
                rows.push(format!(
                    "{{\"method\":\"{m}\",\"mb\":{mb},\"bytes\":{n},\"threads\":{t},\"runs\":{reps},\"s\":{{\"median\":{med:.6},\"min\":{lo:.6},\"max\":{hi:.6}}},\"gbps\":{{\"median\":{:.4},\"min\":{:.4},\"max\":{:.4}}},\"checked\":{},\"throttled\":{{\"periods\":{thr_n},\"ms\":{thr_ms:.1}}}}}",
                    g(med), g(hi), g(lo), *m != "naive"));
            }
        }
    }
    fs::write(out, format!("{{\"available_parallelism\":{cpus},\"cgroup_cpu_max\":\"{}\",\"rows\":[{}]}}\n", cgroup_cpu(), rows.join(","))).unwrap();
}

fn main() {
    let a: Vec<String> = env::args().collect();
    match a.get(1).map(String::as_str) {
        Some("example") => example(),
        Some("generate") => generate(&a[2]),
        Some("verify") => verify(&a[2], &a[3], &a[4]),
        Some("workdepth") => workdepth(&a[2]),
        Some("bench") => bench(&a[2], &a[3], &a[4], a[5].parse().unwrap(), &a[6]),
        _ => die("usage: jmask example | gen DIR | verify DIR METHODS OUT | workdepth OUT | bench METHODS THREADS MB REPS OUT"),
    }
}
