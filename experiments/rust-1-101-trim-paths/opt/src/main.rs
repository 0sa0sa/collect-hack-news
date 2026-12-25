//! The same function four times: no attribute, #[optimize(speed)], #[optimize(size)] and
//! #[optimize(none)]. Built with `cargo build --release` (opt-level 3). Prints a check line,
//! then times each copy (warm-up, then 15 interleaved rounds) and writes JSON to argv[1].
use std::hint::black_box;
use std::time::Instant;

macro_rules! kernel {
    ($xs:ident) => {{
        // Sum of squares plus a data-dependent branch: enough for vectorizing and
        // unrolling to matter.
        let mut acc: u64 = 0;
        for &x in $xs {
            let v = x as u64;
            acc = acc.wrapping_add(if x & 1 == 0 { v * v } else { v * 3 });
        }
        acc
    }};
}

#[no_mangle]
#[inline(never)]
pub fn k_default(xs: &[u32]) -> u64 { kernel!(xs) }

#[no_mangle]
#[inline(never)]
#[optimize(speed)]
pub fn k_speed(xs: &[u32]) -> u64 { kernel!(xs) }

#[no_mangle]
#[inline(never)]
#[optimize(size)]
pub fn k_size(xs: &[u32]) -> u64 { kernel!(xs) }

#[no_mangle]
#[inline(never)]
#[optimize(none)]
pub fn k_none(xs: &[u32]) -> u64 { kernel!(xs) }

fn main() {
    let out = std::env::args().nth(1).expect("usage: optdemo <out.json>");
    // xorshift32 with a fixed seed: the same 1 Mi inputs every run
    let mut s: u32 = 0x9e37_79b9;
    let xs: Vec<u32> = (0..1 << 20).map(|_| { s ^= s << 13; s ^= s >> 17; s ^= s << 5; s & 0xffff }).collect();
    let fns: [(&str, fn(&[u32]) -> u64); 4] =
        [("default", k_default), ("speed", k_speed), ("size", k_size), ("none", k_none)];
    let want = k_default(&xs);
    for (name, f) in fns {
        assert_eq!(f(black_box(&xs)), want, "{name} gives a different answer");
    }
    println!("all 4 copies agree: {want}");
    let mut ns: Vec<Vec<f64>> = vec![Vec::new(); 4];
    for (_, f) in fns { for _ in 0..3 { black_box(f(black_box(&xs))); } } // warm-up
    for _ in 0..15 {
        for (i, (_, f)) in fns.iter().enumerate() {
            let t = Instant::now();
            for _ in 0..8 { black_box(f(black_box(&xs))); }
            ns[i].push(t.elapsed().as_nanos() as f64 / 8.0);
        }
    }
    let mut rows = Vec::new();
    for (i, (name, _)) in fns.iter().enumerate() {
        let mut v = ns[i].clone();
        v.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let (med, lo, hi) = (v[v.len() / 2] / 1e3, v[0] / 1e3, v[v.len() - 1] / 1e3);
        println!("{name:>8}: median {med:9.1} us per call (min {lo:.1}, max {hi:.1}, 15 rounds)");
        rows.push(format!("{{\"fn\":\"{name}\",\"us\":{{\"median\":{med:.3},\"min\":{lo:.3},\"max\":{hi:.3}}},\"runs\":15}}"));
    }
    std::fs::write(&out, format!("{{\"answer\":{want},\"elements\":{},\"rows\":[{}]}}\n", xs.len(), rows.join(","))).unwrap();
}
