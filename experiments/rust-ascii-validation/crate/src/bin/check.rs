//! Agreement with <[u8]>::is_ascii() on 1,000,000 random inputs.
//!
//!   check <fns> <out.json>
//!
//! Inputs (fixed seed): 40% pure ASCII, 30% ASCII with one byte >= 0x80,
//! 15% ASCII with a valid two-byte UTF-8 character ("é"), 15% fully random
//! bytes. Lengths 0..=256, and 0..=4096 for one input in ten, so the 64-byte
//! SIMD loop and its leftover bytes are both exercised.
use asciival::{by_name, Rng};

const N: usize = 1_000_000;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let names: Vec<&str> = args[1].split(',').collect();
    let mut r = Rng(0xc0ffee);
    let mut mismatch = vec![0u64; names.len()];
    let mut kinds = [0u64; 4];
    let mut ascii = 0u64;
    for _ in 0..N {
        let len = if r.below(10) == 0 { r.below(4097) } else { r.below(257) } as usize;
        let mut v: Vec<u8> = (0..len).map(|_| (r.next() >> 32) as u8 & 0x7f).collect();
        let kind = r.below(100);
        let k = match kind { 0..40 => 0, 40..70 => 1, 70..85 => 2, _ => 3 };
        kinds[k] += 1;
        match k {
            1 if len > 0 => { let p = r.below(len as u64) as usize; v[p] |= 0x80; }
            2 if len > 1 => { let p = r.below(len as u64 - 1) as usize; v[p] = 0xc3; v[p + 1] = 0xa9; }
            3 => { for b in v.iter_mut() { *b = (r.next() >> 40) as u8; } }
            _ => {}
        }
        let want = v.is_ascii();
        ascii += want as u64;
        for (i, n) in names.iter().enumerate() {
            let got = by_name(n)(&v);
            if got.is_some() != want || got.is_some_and(|s| s.as_bytes() != v.as_slice()) {
                mismatch[i] += 1;
            }
        }
    }
    println!("{N} inputs ({} ASCII, {} not); kinds: ascii={} one-high-byte={} utf8-e-acute={} random={}",
             ascii, N as u64 - ascii, kinds[0], kinds[1], kinds[2], kinds[3]);
    println!("{:<14} {:>12}", "function", "mismatches");
    let mut rows = Vec::new();
    for (i, n) in names.iter().enumerate() {
        println!("{:<14} {:>12}", n, mismatch[i]);
        rows.push(format!("  {{\"fn\": \"{n}\", \"mismatches\": {}}}", mismatch[i]));
    }
    let ascii_only: u64 = names.iter().zip(&mismatch).filter(|(n, _)| **n != "from_utf8").map(|(_, m)| m).sum();
    println!("mismatches of the ASCII validators (all but from_utf8): {ascii_only}");
    let doc = format!("{{\"inputs\": {N}, \"ascii\": {ascii}, \"rows\": [\n{}\n]}}\n", rows.join(",\n"));
    let out = &args[2];
    if let Some(dir) = std::path::Path::new(out).parent() { std::fs::create_dir_all(dir).unwrap(); }
    std::fs::write(out, doc).unwrap();
}
