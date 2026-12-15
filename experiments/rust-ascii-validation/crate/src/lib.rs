//! ASCII validation, five ways. Each returns Some(&str) when every byte is ASCII.
//! The first four follow "UTF-8 vs. ASCII validation in Rust" (gendx.dev,
//! 2026-12-14); the explicit SIMD one uses stable NEON intrinsics instead of
//! the nightly-only std::simd, because the sandbox is aarch64.

/// Before (1): the standard UTF-8 validator. Accepts all valid UTF-8, not only ASCII.
#[inline(never)]
pub fn from_utf8(bytes: &[u8]) -> Option<&str> {
    str::from_utf8(bytes).ok()
}

/// Before (2): one byte at a time, stop at the first non-ASCII byte.
#[inline(never)]
pub fn from_ascii_bytes_naive(bytes: &[u8]) -> Option<&str> {
    if bytes.iter().all(|b| b.is_ascii()) {
        Some(unsafe { str::from_utf8_unchecked(bytes) })
    } else {
        None
    }
}

/// After (1): OR every byte together, look at the top bit once at the end.
#[inline(never)]
pub fn from_ascii_bytes_branchless(bytes: &[u8]) -> Option<&str> {
    if bytes.iter().fold(0, |a, b| a | b) & 0x80 == 0 {
        Some(unsafe { str::from_utf8_unchecked(bytes) })
    } else {
        None
    }
}

/// After (2): the same OR-fold written with NEON registers, 4 x 16 bytes per
/// iteration (the article's std::simd version folds 64 bytes per iteration too).
#[cfg(target_arch = "aarch64")]
#[inline(never)]
#[allow(unused_unsafe)]
pub fn from_ascii_bytes_neon(bytes: &[u8]) -> Option<&str> {
    use core::arch::aarch64::*;
    let (chunks, rest) = bytes.as_chunks::<64>();
    unsafe {
        let (mut a, mut b, mut c, mut d) = (vdupq_n_u8(0), vdupq_n_u8(0), vdupq_n_u8(0), vdupq_n_u8(0));
        for chunk in chunks {
            let p = chunk.as_ptr();
            a = vorrq_u8(a, vld1q_u8(p));
            b = vorrq_u8(b, vld1q_u8(p.add(16)));
            c = vorrq_u8(c, vld1q_u8(p.add(32)));
            d = vorrq_u8(d, vld1q_u8(p.add(48)));
        }
        let all = vorrq_u8(vorrq_u8(a, b), vorrq_u8(c, d));
        if vmaxvq_u8(all) & 0x80 != 0 {
            return None;
        }
    }
    if rest.iter().fold(0, |a, b| a | b) & 0x80 != 0 {
        return None;
    }
    Some(unsafe { str::from_utf8_unchecked(bytes) })
}

/// Off aarch64 there is no NEON; fall back so the crate still builds.
#[cfg(not(target_arch = "aarch64"))]
#[inline(never)]
pub fn from_ascii_bytes_neon(bytes: &[u8]) -> Option<&str> {
    from_ascii_bytes_branchless(bytes)
}

/// Reference: what stable Rust already offers, <[u8]>::is_ascii() + unchecked.
#[inline(never)]
pub fn from_ascii_bytes_std(bytes: &[u8]) -> Option<&str> {
    if bytes.is_ascii() {
        Some(unsafe { str::from_utf8_unchecked(bytes) })
    } else {
        None
    }
}

pub type Validator = for<'a> fn(&'a [u8]) -> Option<&'a str>;

pub const ALL: &[(&str, Validator)] = &[
    ("from_utf8", from_utf8),
    ("naive", from_ascii_bytes_naive),
    ("branchless", from_ascii_bytes_branchless),
    ("neon", from_ascii_bytes_neon),
    ("std_is_ascii", from_ascii_bytes_std),
];

pub fn by_name(name: &str) -> Validator {
    ALL.iter().find(|(n, _)| *n == name).unwrap_or_else(|| panic!("unknown function {name}")).1
}

/// xorshift64*: fixed seed, so every run sees the same bytes.
pub struct Rng(pub u64);
impl Rng {
    pub fn next(&mut self) -> u64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }
    pub fn below(&mut self, n: u64) -> u64 {
        self.next() % n
    }
}

/// Random bytes with the top bit cleared, like the article's make_ascii_bytes().
pub fn ascii_bytes(len: usize, seed: u64) -> Vec<u8> {
    let mut r = Rng(seed);
    (0..len).map(|_| (r.next() >> 32) as u8 & 0x7f).collect()
}
