//! Throughput of each validator, measured by hand (no criterion, no network).
//!
//!   bench sweep <fns> <out.json>   input sizes 16 B .. 16 MiB, all ASCII
//!   bench early <fns> <out.json>   64 KiB input with one non-ASCII byte at a given position
//!
//! One "run" = call the function in a loop for >= 10 ms and divide. Each
//! (function, input) pair gets a calibration loop (also the warm-up) and then
//! RUNS runs; functions are interleaved inside each round so slow drift of the
//! machine hits all of them alike. Reported: median, min and max of the runs.
use asciival::{ascii_bytes, by_name, Validator};
use std::hint::black_box;
use std::time::{Duration, Instant};

const RUNS: usize = 21;
const TARGET: Duration = Duration::from_millis(10);
const SIZES: &[usize] = &[16, 32, 64, 128, 256, 1 << 10, 4 << 10, 16 << 10, 64 << 10, 256 << 10, 1 << 20, 4 << 20, 16 << 20];
const EARLY_LEN: usize = 64 << 10;
// position of the bad byte as a fraction of the input; None = all ASCII
const EARLY_AT: &[Option<f64>] = &[Some(0.0), Some(0.001), Some(0.01), Some(0.02), Some(0.05), Some(0.1), Some(0.25), Some(0.5), Some(1.0), None];

fn time(f: Validator, input: &[u8], iters: u64) -> Duration {
    let t = Instant::now();
    for _ in 0..iters {
        black_box(f(black_box(input)));
    }
    t.elapsed()
}

fn calibrate(f: Validator, input: &[u8]) -> u64 {
    let mut iters = 1;
    while time(f, input, iters) < TARGET {
        iters *= 2;
    }
    iters
}

struct Stat { med: f64, min: f64, max: f64 }

fn stat(mut v: Vec<f64>) -> Stat {
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    Stat { med: v[v.len() / 2], min: v[0], max: v[v.len() - 1] }
}

/// ns per call for every function on one input, RUNS runs each.
fn measure(fns: &[(String, Validator)], input: &[u8]) -> Vec<Vec<f64>> {
    let iters: Vec<u64> = fns.iter().map(|(_, f)| calibrate(*f, input)).collect();
    let mut ns = vec![Vec::with_capacity(RUNS); fns.len()];
    for _ in 0..RUNS {
        for (i, (_, f)) in fns.iter().enumerate() {
            ns[i].push(time(*f, input, iters[i]).as_nanos() as f64 / iters[i] as f64);
        }
    }
    ns
}

fn human(n: usize) -> String {
    if n >= 1 << 20 { format!("{}M", n >> 20) } else if n >= 1 << 10 { format!("{}K", n >> 10) } else { format!("{n}") }
}

fn json_stat(s: &Stat) -> String {
    format!("{{\"median\": {:.4}, \"min\": {:.4}, \"max\": {:.4}}}", s.med, s.min, s.max)
}

fn sweep(fns: &[(String, Validator)]) -> String {
    let mut rows = Vec::new();
    print!("{:>6}", "bytes");
    for (n, _) in fns { print!(" {:>17}", n); }
    println!("   GiB/s median (min-max)");
    for &len in SIZES {
        let input = ascii_bytes(len, 0x5eed ^ len as u64);
        let ns = measure(fns, &input);
        print!("{:>6}", human(len));
        for (i, (name, _)) in fns.iter().enumerate() {
            let gib: Vec<f64> = ns[i].iter().map(|t| len as f64 / t * 1e9 / (1u64 << 30) as f64).collect();
            let g = stat(gib);
            let t = stat(ns[i].clone());
            print!(" {:>5.1} ({:>4.1}-{:>4.1})", g.med, g.min, g.max);
            rows.push(format!("  {{\"fn\": \"{name}\", \"bytes\": {len}, \"runs\": {RUNS}, \"gib_s\": {}, \"ns\": {}}}", json_stat(&g), json_stat(&t)));
        }
        println!();
    }
    rows.join(",\n")
}

fn early(fns: &[(String, Validator)]) -> String {
    let mut rows = Vec::new();
    println!("64 KiB input, one non-ASCII byte at the given position; microseconds per call, median (min-max)");
    print!("{:>7}", "bad at");
    for (n, _) in fns { print!(" {:>18}", n); }
    println!();
    for &at in EARLY_AT {
        let mut input = ascii_bytes(EARLY_LEN, 0xbad);
        let pos = at.map(|f| ((EARLY_LEN as f64 * f) as usize).min(EARLY_LEN - 1));
        if let Some(p) = pos { input[p] = 0xff; }
        let ns = measure(fns, &input);
        let label = match at { Some(f) if f >= 1.0 => "end".to_string(), Some(f) => format!("{}%", f * 100.0), None => "none".to_string() };
        print!("{:>7}", label);
        for (i, (name, f)) in fns.iter().enumerate() {
            assert_eq!(f(&input).is_some(), pos.is_none(), "{name} gave a wrong answer");
            let t = stat(ns[i].clone());
            print!(" {:>6.2} ({:>4.2}-{:>5.2})", t.med / 1e3, t.min / 1e3, t.max / 1e3);
            let p = pos.map_or("null".to_string(), |p| p.to_string());
            rows.push(format!("  {{\"fn\": \"{name}\", \"bytes\": {EARLY_LEN}, \"bad_at\": {p}, \"label\": \"{label}\", \"runs\": {RUNS}, \"ns\": {}}}", json_stat(&t)));
        }
        println!();
    }
    rows.join(",\n")
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let (mode, names, out) = (&args[1], &args[2], &args[3]);
    let fns: Vec<(String, Validator)> = names.split(',').map(|n| (n.to_string(), by_name(n))).collect();
    let rows = match mode.as_str() { "sweep" => sweep(&fns), "early" => early(&fns), m => panic!("unknown mode {m}") };
    let arch = std::env::consts::ARCH;
    let doc = format!("{{\"mode\": \"{mode}\", \"arch\": \"{arch}\", \"runs\": {RUNS}, \"target_ms\": {}, \"rows\": [\n{rows}\n]}}\n", TARGET.as_millis());
    if let Some(dir) = std::path::Path::new(out).parent() { std::fs::create_dir_all(dir).unwrap(); }
    std::fs::write(out, doc).unwrap();
}
