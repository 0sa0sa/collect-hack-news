//! Which bytes of a JSON document are inside a string?  Three ways.
//!
//! The answer for byte i is the state *before* byte i (as in the article):
//! OUT (0) outside a string, IN (1) inside, ESC (2) right after a backslash
//! inside a string.  "In string" means state != OUT.
//!
//! 1. `fsm_mask`      byte-by-byte state machine (the sequential reference)
//! 2. `naive_mask`    parity of the quotes seen so far (wrong on \")
//! 3. `bk_mask`       every byte becomes a transition table (OUT,IN,ESC -> state);
//!                    an inclusive Brent–Kung scan composes them (rayon, per level)
//!    `blocked_mask`  CPU-shaped variant: compose per 256 KiB block, Brent–Kung over
//!                    the block summaries, then re-run each block from its start state
use rayon::prelude::*;

pub const OUT: u8 = 0;
pub const IN: u8 = 1;
pub const ESC: u8 = 2;

/// A transition table f: {OUT, IN, ESC} -> state, packed as f(OUT) + 3 f(IN) + 9 f(ESC).
pub type T = u8;

pub const fn enc(from_out: u8, from_in: u8, from_esc: u8) -> T {
    from_out + 3 * from_in + 9 * from_esc
}
pub const ID: T = enc(OUT, IN, ESC);
pub const QUOTE: T = enc(IN, OUT, IN);
pub const BSLASH: T = enc(OUT, ESC, IN);
pub const OTHER: T = enc(OUT, IN, IN);

#[inline(always)]
pub const fn apply(t: T, s: u8) -> u8 {
    match s {
        0 => t % 3,
        1 => (t / 3) % 3,
        _ => t / 9,
    }
}

const fn build_compose() -> [[T; 27]; 27] {
    let mut c = [[0u8; 27]; 27];
    let mut f = 0;
    while f < 27 {
        let mut g = 0;
        while g < 27 {
            // "f, then g": s -> g(f(s))
            let f = f as u8;
            let g8 = g as u8;
            c[f as usize][g] = enc(apply(g8, apply(f, OUT)), apply(g8, apply(f, IN)), apply(g8, apply(f, ESC)));
            g += 1;
        }
        f += 1;
    }
    c
}
pub static COMPOSE: [[T; 27]; 27] = build_compose();

#[inline(always)]
pub fn compose(f: T, g: T) -> T {
    COMPOSE[f as usize][g as usize]
}

const fn build_class() -> [T; 256] {
    let mut c = [OTHER; 256];
    c[b'"' as usize] = QUOTE;
    c[b'\\' as usize] = BSLASH;
    c
}
pub static CLASS: [T; 256] = build_class();

const fn build_next() -> [u8; 768] {
    let mut n = [0u8; 768];
    let mut s = 0;
    while s < 3 {
        let mut b = 0;
        while b < 256 {
            n[s * 256 + b] = apply(CLASS[b], s as u8);
            b += 1;
        }
        s += 1;
    }
    n
}
static NEXT: [u8; 768] = build_next();

// ---- 1. byte-by-byte state machine ----

/// Runs the state machine from `start`, writes the state before each byte, returns the end state.
#[inline]
pub fn fsm_run(bytes: &[u8], start: u8, mask: &mut [u8]) -> u8 {
    let mut s = start;
    for (m, &b) in mask.iter_mut().zip(bytes) {
        *m = s;
        s = NEXT[s as usize * 256 + b as usize];
    }
    s
}

pub fn fsm_mask(bytes: &[u8], mask: &mut [u8]) {
    fsm_run(bytes, OUT, mask);
}

// ---- 2. naive quote counting (prefix sum of quotes, parallel by blocks) ----

pub const BLOCK: usize = 256 * 1024;

/// mask[i] = 1 if an odd number of '"' precede byte i, else 0.
pub fn naive_mask(bytes: &[u8], mask: &mut [u8]) {
    let parity: Vec<u8> = bytes.par_chunks(BLOCK).map(|c| (c.iter().filter(|&&b| b == b'"').count() & 1) as u8).collect();
    let mut start = Vec::with_capacity(parity.len());
    let mut acc = 0u8;
    for p in &parity {
        start.push(acc);
        acc ^= p;
    }
    mask.par_chunks_mut(BLOCK).zip(bytes.par_chunks(BLOCK)).zip(start).for_each(|((m, c), mut p)| {
        for (m, &b) in m.iter_mut().zip(c) {
            *m = p;
            p ^= (b == b'"') as u8;
        }
    });
}

// ---- 3. Brent–Kung inclusive scan ----

/// What one scan did: `ops` combine calls in `rounds` parallel rounds (levels with work).
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Work {
    pub ops: u64,
    pub rounds: u32,
}

/// In-place inclusive Brent–Kung scan: a[i] = a[0] ∘ a[1] ∘ … ∘ a[i] for an associative `op`.
/// Up-sweep: for s = 1, 2, 4, …: a[i] = op(a[i-s], a[i]) for i = 2s-1, 4s-1, …
/// Down-sweep: for s = …, 2, 1: a[i] = op(a[i-s], a[i]) for i = 3s-1, 5s-1, …
/// Each level is one parallel round (rayon over chunks of 2s); every full chunk does
/// exactly one `op`, so `ops` counts the combines that actually run.
pub fn brent_kung<X: Copy + Send + Sync, F: Fn(X, X) -> X + Sync>(a: &mut [X], op: F) -> Work {
    let n = a.len();
    let mut w = Work::default();
    let mut s = 1usize;
    let mut top = 0usize;
    while 2 * s <= n {
        let full = n / (2 * s);
        a.par_chunks_mut(2 * s).with_min_len(chunk_min(s)).for_each(|c| {
            if c.len() == 2 * s {
                c[2 * s - 1] = op(c[s - 1], c[2 * s - 1]);
            }
        });
        w.ops += full as u64;
        w.rounds += 1;
        top = s;
        s *= 2;
    }
    let mut s = top;
    while s >= 1 {
        if 3 * s <= n {
            let full = (n - s) / (2 * s);
            a[s..].par_chunks_mut(2 * s).with_min_len(chunk_min(s)).for_each(|c| {
                if c.len() == 2 * s {
                    c[2 * s - 1] = op(c[s - 1], c[2 * s - 1]);
                }
            });
            w.ops += full as u64;
            w.rounds += 1;
        }
        s /= 2;
    }
    w
}

/// Keep each rayon task at >= ~32 KiB of array so splitting does not dominate tiny strides.
fn chunk_min(s: usize) -> usize {
    (32 * 1024 / (2 * s)).max(1)
}

/// Literal GPU-style pipeline: map bytes to tables, Brent–Kung over all n tables, read from OUT.
/// `tables` is scratch of length n.
pub fn bk_mask(bytes: &[u8], tables: &mut [T], mask: &mut [u8]) -> Work {
    tables.par_iter_mut().zip(bytes.par_iter()).with_min_len(64 * 1024).for_each(|(t, &b)| *t = CLASS[b as usize]);
    let w = brent_kung(tables, compose);
    // exclusive result: the state before byte i is (t[0] ∘ … ∘ t[i-1])(OUT)
    mask[0] = OUT;
    mask[1..].par_iter_mut().zip(tables[..tables.len() - 1].par_iter()).with_min_len(64 * 1024)
        .for_each(|(m, &t)| *m = apply(t, OUT));
    w
}

/// Blocked variant: one table per 256 KiB block (composed sequentially inside the block),
/// Brent–Kung over the block tables, then each block re-runs the state machine from its start.
pub fn blocked_mask(bytes: &[u8], mask: &mut [u8]) -> Work {
    let mut tables: Vec<T> = bytes.par_chunks(BLOCK).map(block_table).collect();
    let mut start = vec![OUT; tables.len()];
    let w = brent_kung(&mut tables, compose);
    for i in 1..start.len() {
        start[i] = apply(tables[i - 1], OUT);
    }
    mask.par_chunks_mut(BLOCK).zip(bytes.par_chunks(BLOCK)).zip(start).for_each(|((m, c), s)| {
        fsm_run(c, s, m);
    });
    w
}

/// The composed table of a block: run the state machine from all three start states at once
/// (three independent chains, so the CPU overlaps their table lookups).
pub fn block_table(c: &[u8]) -> T {
    let (mut o, mut i, mut e) = (OUT as usize, IN as usize, ESC as usize);
    for &b in c {
        let b = b as usize;
        o = NEXT[o * 256 + b] as usize;
        i = NEXT[i * 256 + b] as usize;
        e = NEXT[e * 256 + b] as usize;
    }
    enc(o as u8, i as u8, e as u8)
}

/// Bandwidth control: copy the input into `dst` in parallel (one read + one write per byte).
pub fn copy_control(bytes: &[u8], dst: &mut [u8]) {
    dst.par_chunks_mut(BLOCK).zip(bytes.par_chunks(BLOCK)).for_each(|(d, s)| d.copy_from_slice(s));
}

// ---- synthetic JSON ----

pub struct Rng(pub u64);
impl Rng {
    pub fn next(&mut self) -> u64 {
        // xorshift64*
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }
    pub fn below(&mut self, n: u64) -> u64 {
        self.next() % n
    }
    pub fn chance(&mut self, p: f64) -> bool {
        ((self.next() >> 11) as f64 / (1u64 << 53) as f64) < p
    }
}

/// Kinds of escape a string may contain.
#[derive(Clone, Copy)]
pub enum Esc {
    None,
    /// \\ \n \t \/ é: escapes with no quote in them
    NoQuote,
    /// all of the above plus \"
    All,
}

/// What `gen_json` put in: counts the checker compares against.
#[derive(Default, Debug)]
pub struct Made {
    pub strings: u64,
    pub escaped_quotes: u64,
    pub escapes: u64,
}

const PLAIN: &[u8] = b"abcdefghijklmnopqrstuvwxyz ABCDEFGHIJ0123456789 ,:{}[]-_.";

fn put_string(out: &mut Vec<u8>, r: &mut Rng, len: usize, p: f64, esc: Esc, m: &mut Made) {
    out.push(b'"');
    m.strings += 1;
    for _ in 0..len {
        let escape = match esc {
            Esc::None => false,
            _ => r.chance(p),
        };
        if escape {
            m.escapes += 1;
            let k = match esc {
                Esc::All => r.below(6),
                _ => 1 + r.below(5),
            };
            match k {
                0 => {
                    out.extend_from_slice(b"\\\"");
                    m.escaped_quotes += 1;
                }
                1 => out.extend_from_slice(b"\\\\"),
                2 => out.extend_from_slice(b"\\n"),
                3 => out.extend_from_slice(b"\\t"),
                4 => out.extend_from_slice(b"\\/"),
                _ => out.extend_from_slice(b"\\u00e9"),
            }
        } else {
            out.push(PLAIN[r.below(PLAIN.len() as u64) as usize]);
        }
    }
    out.push(b'"');
}

/// A JSON array of records, about `target` bytes, deterministic for a seed.
/// `p` is the chance that a string character is an escape sequence.
pub fn gen_json(target: usize, seed: u64, p: f64, esc: Esc) -> (Vec<u8>, Made) {
    let mut r = Rng(seed | 1);
    let mut m = Made::default();
    let mut out = Vec::with_capacity(target + 4096);
    out.push(b'[');
    let mut id = 0u64;
    while out.len() < target {
        if id > 0 {
            out.extend_from_slice(b",\n");
        }
        out.extend_from_slice(b"{\"id\":");
        out.extend_from_slice(id.to_string().as_bytes());
        out.extend_from_slice(b",\"name\":");
        let n = 4 + r.below(20) as usize;
        put_string(&mut out, &mut r, n, p, esc, &mut m);
        out.extend_from_slice(b",\"tags\":[");
        for t in 0..r.below(4) {
            if t > 0 {
                out.push(b',');
            }
            let n = 1 + r.below(10) as usize;
            put_string(&mut out, &mut r, n, p, esc, &mut m);
        }
        out.extend_from_slice(b"],\"score\":");
        out.extend_from_slice(format!("{}.{}", r.below(1000), r.below(100)).as_bytes());
        out.extend_from_slice(b",\"note\":");
        let n = 10 + r.below(120) as usize;
        put_string(&mut out, &mut r, n, p, esc, &mut m);
        out.extend_from_slice(b",\"ok\":true}");
        id += 1;
        // keys: "id","name","tags","score","note","ok" are strings too
        m.strings += 6;
    }
    out.push(b']');
    (out, m)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn block_table_is_the_fold() {
        let (j, _) = gen_json(100_000, 3, 0.05, Esc::All);
        for c in j.chunks(777) {
            assert_eq!(block_table(c), c.iter().fold(ID, |acc, &b| compose(acc, CLASS[b as usize])));
        }
    }

    #[test]
    fn article_example() {
        let s = br#"["6\"", 28]"#;
        let mut m = vec![9; s.len()];
        fsm_mask(s, &mut m);
        assert_eq!(m, [0, 0, 1, 1, 2, 1, 0, 0, 0, 0, 0]);
    }

    #[test]
    fn scans_agree_on_odd_sizes() {
        for n in [1usize, 2, 3, 5, 7, 8, 9, 12, 100, 1000, 4097, 300_001] {
            let (j, _) = gen_json(n, n as u64, 0.05, Esc::All);
            let mut a = vec![9; j.len()];
            let mut b = vec![9; j.len()];
            let mut c = vec![9; j.len()];
            let mut t = vec![0; j.len()];
            fsm_mask(&j, &mut a);
            bk_mask(&j, &mut t, &mut b);
            blocked_mask(&j, &mut c);
            assert_eq!(a, b, "bk n={n}");
            assert_eq!(a, c, "blocked n={n}");
        }
    }

    #[test]
    fn bk_sum_1_to_8() {
        let mut a: Vec<u64> = (1..=8).collect();
        let w = brent_kung(&mut a, |x, y| x + y);
        assert_eq!(a, [1, 3, 6, 10, 15, 21, 28, 36]);
        assert_eq!(w, Work { ops: 11, rounds: 5 });
    }
}
