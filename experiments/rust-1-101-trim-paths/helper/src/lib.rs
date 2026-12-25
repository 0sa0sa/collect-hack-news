/// FNV-1a over the little-endian bytes of 0..n: deterministic work for the sanity check.
pub fn checksum(n: u64) -> u64 {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for i in 0..n {
        for b in i.to_le_bytes() {
            h ^= b as u64;
            h = h.wrapping_mul(0x0000_0100_0000_01b3);
        }
    }
    h
}

pub fn checked_div(a: u32, b: u32) -> u32 {
    if b == 0 {
        panic!("helper: division by zero");
    }
    a / b
}

pub fn where_am_i() -> &'static str {
    file!()
}
