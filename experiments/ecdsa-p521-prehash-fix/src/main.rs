//! p521lab: deterministic ECDSA/P-521 over raw prehashes with a throwaway key.
//! Built twice from this one file: before/ pins ecdsa 0.17.0 + p521 0.14.0,
//! after/ pins ecdsa 0.17.1 + p521 0.14.1 (RUSTSEC-2026-0675).
//!
//! The key is derived from a fixed public seed inside the sandbox and is never
//! printed. Nothing here derives a private key from signatures: `pairs` only
//! counts whether r and s repeat.
use p521::ecdsa::{
    Signature, SigningKey, VerifyingKey,
    signature::{
        Signer,
        hazmat::{PrehashSigner, PrehashVerifier},
    },
};
use std::{env, fs, process::exit, time::Instant};

/// SplitMix64: a tiny seeded generator so both sides see the same inputs.
struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    fn bytes(&mut self, n: usize) -> Vec<u8> {
        (0..n).map(|_| self.next() as u8).collect()
    }
}

const LENGTHS: [usize; 4] = [64, 66, 72, 128];
const PER_LENGTH: usize = 1000;

/// Throwaway test key: 66 bytes from a fixed seed, top byte masked to 1 bit (P-521 scalars are 521 bits).
fn throwaway_key() -> SigningKey {
    let mut rng = Rng(0x7e57_0000_0000_0521);
    loop {
        let mut b = rng.bytes(66);
        b[0] &= 0x01;
        if let Ok(k) = SigningKey::from_slice(&b) {
            return k;
        }
    }
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

fn unhex(s: &str) -> Vec<u8> {
    (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).expect("bad hex")).collect()
}

fn sign(k: &SigningKey, prehash: &[u8]) -> Signature {
    k.sign_prehash(prehash).expect("sign_prehash failed")
}

fn split(sig: &Signature) -> (Vec<u8>, Vec<u8>) {
    let (r, s) = sig.split_bytes();
    (r.to_vec(), s.to_vec())
}

fn pub_hex(k: &SigningKey) -> String {
    hex(k.verifying_key().to_sec1_point(false).as_bytes())
}

/// Fails loudly (exit 1) if the build does not behave like ECDSA at all.
fn sanity() {
    let mut ok = true;
    // RFC 6979 A.2.7 (P-521, SHA-512, message "sample"): a published test key and signature.
    let x = unhex(concat!(
        "00FAD06DAA62BA3B25D2FB40133DA757205DE67F5BB0018FEE8C86E1B68C7E75CA",
        "A896EB32F1F47C70855836A6D16FCC1466F6D8FBEC67DB89EC0C08B0E996B83538"
    ).to_lowercase().as_str());
    let want = concat!(
        "00c328fafcbd79dd77850370c46325d987cb525569fb63c5d3bc53950e6d4c5f17",
        "4e25a1ee9017b5d450606add152b534931d7d4e8455cc91f9b15bf05ec36e377fa",
        "00617cce7cf5064806c467f678d3b4080d6f1cc50af26ca209417308281b68af28",
        "2623eaa63e5b5c0723d8b8c37ff0777b1a20f8ccb1dccc43997f1ee0e44da4a67a"
    );
    let rfc = SigningKey::from_slice(&x).expect("RFC 6979 key");
    let got: Signature = rfc.sign(b"sample");
    let pass = hex(&got.to_bytes()) == want;
    ok &= pass;
    println!("RFC 6979 A.2.7 (SHA-512, \"sample\") signature matches: {}", if pass { "PASS" } else { "FAIL" });

    // Round trip on the throwaway key, and a corrupted prehash must be rejected.
    let k = throwaway_key();
    let vk: &VerifyingKey = k.verifying_key();
    let mut rng = Rng(1);
    let h = rng.bytes(64);
    let sig = sign(&k, &h);
    let rt = vk.verify_prehash(&h, &sig).is_ok();
    let mut bad = h.clone();
    bad[0] ^= 1;
    let rej = vk.verify_prehash(&bad, &sig).is_err();
    let again = sign(&k, &h) == sig;
    println!("sign then verify (64 B): {}", if rt { "PASS" } else { "FAIL" });
    println!("flipped bit rejected:     {}", if rej { "PASS" } else { "FAIL" });
    println!("deterministic (same in, same sig): {}", if again { "PASS" } else { "FAIL" });
    ok &= rt && rej && again;
    if ok {
        println!("SANITY OK");
    } else {
        println!("SANITY FAIL");
        exit(1);
    }
}

/// 1,000 random prehashes per length, signed with the throwaway key; written for Go to verify.
fn sign_all(dir: &str) {
    let k = throwaway_key();
    let vk = k.verifying_key();
    let mut rng = Rng(0xC0FFEE);
    let mut tsv = String::new();
    println!("{:>6} {:>8} {:>18}", "bytes", "signed", "verify (this lib)");
    for len in LENGTHS {
        let mut own = 0;
        for _ in 0..PER_LENGTH {
            let h = rng.bytes(len);
            let sig = sign(&k, &h);
            own += vk.verify_prehash(&h, &sig).is_ok() as usize;
            let (r, s) = split(&sig);
            tsv += &format!("{len}\t{}\t{}\t{}\n", hex(&h), hex(&r), hex(&s));
        }
        println!("{len:>6} {PER_LENGTH:>8} {own:>13}/{PER_LENGTH}");
    }
    fs::create_dir_all(dir).unwrap();
    fs::write(format!("{dir}/pub.hex"), pub_hex(&k) + "\n").unwrap();
    fs::write(format!("{dir}/sigs.tsv"), tsv).unwrap();
    println!("wrote {dir}/sigs.tsv ({} signatures) and {dir}/pub.hex", LENGTHS.len() * PER_LENGTH);
}

/// Verify signatures made by Go's crypto/ecdsa (its own throwaway key).
fn verify_foreign(path: &str, out: &str) {
    let text = fs::read_to_string(path).unwrap();
    let mut lines = text.lines();
    let pubhex = lines.next().unwrap().strip_prefix("pub\t").expect("first line: pub\\t<hex>");
    let vk = VerifyingKey::from_sec1_bytes(&unhex(pubhex)).expect("bad public key");
    let mut counts = std::collections::BTreeMap::<usize, (usize, usize)>::new();
    for line in lines {
        let f: Vec<&str> = line.split('\t').collect();
        let len: usize = f[0].parse().unwrap();
        let mut rs = unhex(f[2]);
        rs.extend(unhex(f[3]));
        let sig = Signature::from_slice(&rs).expect("bad signature encoding");
        let e = counts.entry(len).or_default();
        e.0 += vk.verify_prehash(&unhex(f[1]), &sig).is_ok() as usize;
        e.1 += 1;
    }
    println!("{:>6} {:>14}", "bytes", "accepted");
    let mut json = Vec::new();
    for (len, (ok, n)) in &counts {
        println!("{len:>6} {ok:>9}/{n}  ({:.1}%)", 100.0 * *ok as f64 / *n as f64);
        json.push(format!("{{\"len\":{len},\"accepted\":{ok},\"total\":{n}}}"));
    }
    fs::write(out, format!("{{\"verifier\":\"rust\",\"signer\":\"go\",\"by_length\":[{}]}}\n", json.join(","))).unwrap();
}

/// Count, per group of 1,000 pairs of different prehashes, whether the two signatures share r.
/// Only counts and 8-byte prefixes are printed: no key material is derived or written.
fn pairs(out: &str) {
    let k = throwaway_key();
    let mut rng = Rng(0xFA12);
    let mut groups = Vec::new();
    println!("{:<44} {:>10} {:>10} {:>8}", "1,000 pairs of different prehashes", "r same,", "r same,", "r");
    println!("{:<44} {:>10} {:>10} {:>8}", "", "s differs", "s same", "differs");
    for (name, label) in [
        ("low7", "66 B, differ only in last 7 bits (advisory)"),
        ("tail", "72 B, differ only after byte 66 (control)"),
        ("random", "66 B, independent random (control)"),
    ] {
        let (mut rs_diff, mut rs_same, mut r_diff) = (0, 0, 0);
        let mut example = String::new();
        for i in 0..1000 {
            let (a, b) = match name {
                "low7" => {
                    let a = rng.bytes(66);
                    let mut b = a.clone();
                    b[65] ^= 1 + (rng.next() % 127) as u8; // 1..=127: only the low 7 bits change
                    (a, b)
                }
                "tail" => {
                    let a = rng.bytes(72);
                    let mut b = a.clone();
                    let i = 66 + (rng.next() % 6) as usize;
                    b[i] ^= 1 + (rng.next() % 255) as u8;
                    (a, b)
                }
                _ => (rng.bytes(66), rng.bytes(66)),
            };
            assert_ne!(a, b);
            let (ra, sa) = split(&sign(&k, &a));
            let (rb, sb) = split(&sign(&k, &b));
            match (ra == rb, sa == sb) {
                (true, false) => rs_diff += 1,
                (true, true) => rs_same += 1,
                _ => r_diff += 1,
            }
            if i == 0 {
                example = format!(
                    "  e.g. r {}.. / {}..  s {}.. / {}..",
                    hex(&ra[..8]), hex(&rb[..8]), hex(&sa[..8]), hex(&sb[..8])
                );
            }
        }
        println!("{label:<44} {rs_diff:>10} {rs_same:>10} {r_diff:>8}");
        println!("{example}");
        groups.push(format!(
            "{{\"group\":\"{name}\",\"label\":\"{label}\",\"r_same_s_differs\":{rs_diff},\"r_same_s_same\":{rs_same},\"r_differs\":{r_diff}}}"
        ));
    }
    fs::write(out, format!("{{\"pairs_per_group\":1000,\"groups\":[{}]}}\n", groups.join(","))).unwrap();
}

/// Time one sign_prehash call: 10 warm-up calls, then 100 samples per length, interleaved.
fn bench(out: &str) {
    let k = throwaway_key();
    let mut rng = Rng(0xBE7C);
    let inputs: Vec<(usize, Vec<u8>)> = [64usize, 66].iter().map(|&n| (n, rng.bytes(n))).collect();
    for _ in 0..10 {
        for (_, h) in &inputs {
            std::hint::black_box(sign(&k, std::hint::black_box(h)));
        }
    }
    let mut samples = vec![Vec::new(); inputs.len()];
    for _ in 0..100 {
        for (i, (_, h)) in inputs.iter().enumerate() {
            let t = Instant::now();
            std::hint::black_box(sign(&k, std::hint::black_box(h)));
            samples[i].push(t.elapsed().as_secs_f64() * 1e6);
        }
    }
    println!("sign_prehash, microseconds per call, 100 samples after 10 warm-up");
    println!("{:>6} {:>10} {:>10} {:>10}", "bytes", "median", "min", "max");
    let mut json = Vec::new();
    for ((len, _), s) in inputs.iter().zip(samples.iter_mut()) {
        s.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let med = (s[49] + s[50]) / 2.0;
        println!("{len:>6} {med:>10.1} {:>10.1} {:>10.1}", s[0], s[99]);
        let all: Vec<String> = s.iter().map(|x| format!("{x:.2}")).collect();
        json.push(format!(
            "{{\"len\":{len},\"median_us\":{med:.2},\"min_us\":{:.2},\"max_us\":{:.2},\"samples_us\":[{}]}}",
            s[0], s[99], all.join(",")
        ));
    }
    fs::write(out, format!("{{\"by_length\":[{}]}}\n", json.join(","))).unwrap();
}

fn main() {
    let a: Vec<String> = env::args().collect();
    match a.get(1).map(String::as_str) {
        Some("sanity") => sanity(),
        Some("sign") => sign_all(&a[2]),
        Some("verify") => verify_foreign(&a[2], &a[3]),
        Some("pairs") => pairs(&a[2]),
        Some("bench") => bench(&a[2]),
        _ => {
            eprintln!("usage: p521lab sanity | sign <dir> | verify <go-sigs.tsv> <out.json> | pairs <out.json> | bench <out.json>");
            exit(2);
        }
    }
}
