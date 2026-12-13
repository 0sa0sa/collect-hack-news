//! pack-rs (after): packs a model folder into a torrent `info` dictionary
//! following the Canonical Packing Standard v1 and prints both infohashes.
//!
//!     pack-rs <folder>    hybrid (v1+v2) info, btih and btmh
//!     pack-rs --golden    the standard's offline test vector
use sha1::Sha1;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::Read;
use std::path::{Path, PathBuf};

const BLOCK: usize = 16384;

/// A bencode value. BTreeMap<Vec<u8>, _> keeps keys sorted by raw bytes.
enum B {
    Int(i64),
    Bytes(Vec<u8>),
    List(Vec<B>),
    Dict(BTreeMap<Vec<u8>, B>),
}

fn encode(v: &B, out: &mut Vec<u8>) {
    match v {
        B::Int(i) => out.extend(format!("i{i}e").bytes()),
        B::Bytes(b) => {
            out.extend(format!("{}:", b.len()).bytes());
            out.extend(b);
        }
        B::List(l) => {
            out.push(b'l');
            l.iter().for_each(|e| encode(e, out));
            out.push(b'e');
        }
        B::Dict(d) => {
            out.push(b'd');
            for (k, v) in d {
                encode(&B::Bytes(k.clone()), out);
                encode(v, out);
            }
            out.push(b'e');
        }
    }
}

fn dict(pairs: Vec<(&str, B)>) -> B {
    B::Dict(pairs.into_iter().map(|(k, v)| (k.as_bytes().to_vec(), v)).collect())
}

fn s(x: &str) -> B {
    B::Bytes(x.as_bytes().to_vec())
}

enum Src {
    Disk(PathBuf),
    Mem(Vec<u8>),
}

struct Entry {
    parts: Vec<String>,
    size: u64,
    src: Src,
}

fn walk(root: &Path, dir: &Path, out: &mut Vec<Entry>) -> std::io::Result<()> {
    for e in fs::read_dir(dir)? {
        let p = e?.path();
        let meta = fs::metadata(&p)?; // follows symlinks
        let rel: Vec<String> = p.strip_prefix(root).unwrap().iter().map(|c| c.to_string_lossy().into_owned()).collect();
        if meta.is_dir() {
            if rel != [".pad"] {
                walk(root, &p, out)?;
            }
        } else {
            out.push(Entry { parts: rel, size: meta.len(), src: Src::Disk(p) });
        }
    }
    Ok(())
}

/// Sorted by raw UTF-8 bytes one path component at a time (a/b before a.txt).
fn collect(root: &Path) -> std::io::Result<Vec<Entry>> {
    let mut files = Vec::new();
    walk(root, root, &mut files)?;
    files.sort_by(|a, b| {
        let ka: Vec<&[u8]> = a.parts.iter().map(|p| p.as_bytes()).collect();
        let kb: Vec<&[u8]> = b.parts.iter().map(|p| p.as_bytes()).collect();
        ka.cmp(&kb)
    });
    Ok(files)
}

fn piece_length(total: u64) -> u64 {
    let mut exp = 18;
    while exp < 26 && total as f64 / (1u64 << exp) as f64 > 2000.0 {
        exp += 1;
    }
    while total as f64 / (1u64 << exp) as f64 > 57000.0 && exp < 28 {
        exp += 1;
    }
    1 << exp
}

fn merkle(nodes: &[[u8; 32]], pad: [u8; 32]) -> [u8; 32] {
    let n = nodes.len().next_power_of_two();
    let mut layer: Vec<[u8; 32]> = nodes.to_vec();
    layer.resize(n, pad);
    while layer.len() > 1 {
        layer = layer.chunks(2).map(|p| Sha256::new().chain_update(p[0]).chain_update(p[1]).finalize().into()).collect();
    }
    layer[0]
}

/// v1 hashes one stream (files + zero padding) in plen chunks.
struct V1 {
    plen: usize,
    buf: Vec<u8>,
    pieces: Vec<u8>,
}

impl V1 {
    fn write(&mut self, data: &[u8]) {
        self.buf.extend_from_slice(data);
        while self.buf.len() >= self.plen {
            self.pieces.extend(Sha1::digest(&self.buf[..self.plen]));
            self.buf.drain(..self.plen);
        }
    }
    fn flush(&mut self) {
        if !self.buf.is_empty() {
            self.pieces.extend(Sha1::digest(&self.buf));
            self.buf.clear();
        }
    }
}

fn read_all(src: &Src, mut each: impl FnMut(&[u8])) -> std::io::Result<()> {
    match src {
        Src::Mem(d) => d.chunks(BLOCK).for_each(each),
        Src::Disk(p) => {
            let mut f = File::open(p)?;
            let mut buf = vec![0u8; BLOCK];
            loop {
                let mut n = 0;
                while n < BLOCK {
                    let k = f.read(&mut buf[n..])?;
                    if k == 0 {
                        break;
                    }
                    n += k;
                }
                if n == 0 {
                    break;
                }
                each(&buf[..n]);
                if n < BLOCK {
                    break;
                }
            }
        }
    }
    Ok(())
}

fn insert(tree: &mut BTreeMap<Vec<u8>, B>, parts: &[String], leaf: B) {
    let key = parts[0].as_bytes().to_vec();
    if parts.len() == 1 {
        let mut node = BTreeMap::new();
        node.insert(Vec::new(), leaf);
        tree.insert(key, B::Dict(node));
        return;
    }
    let child = tree.entry(key).or_insert_with(|| B::Dict(BTreeMap::new()));
    if let B::Dict(d) = child {
        insert(d, &parts[1..], leaf);
    }
}

fn build(name: &str, files: &[Entry]) -> std::io::Result<(B, u64, usize)> {
    let total: u64 = files.iter().map(|f| f.size).sum();
    let plen = piece_length(total);
    let per_piece = plen as usize / BLOCK;
    let zero = [0u8; 32];
    let piece_pad = merkle(&vec![zero; per_piece], zero);
    let mut h = V1 { plen: plen as usize, buf: Vec::new(), pieces: Vec::new() };
    let mut list = Vec::new();
    let mut tree = BTreeMap::new();
    let mut pads = 0;
    for (idx, f) in files.iter().enumerate() {
        let mut leaves: Vec<[u8; 32]> = Vec::new();
        read_all(&f.src, |b| {
            h.write(b);
            leaves.push(Sha256::digest(b).into());
        })?;
        let mut leaf = vec![("length", B::Int(f.size as i64))];
        if f.size > 0 && f.size <= plen {
            leaf.push(("pieces root", B::Bytes(merkle(&leaves, zero).to_vec())));
        } else if f.size > plen {
            let roots: Vec<[u8; 32]> = leaves
                .chunks(per_piece)
                .map(|c| {
                    let mut c = c.to_vec();
                    c.resize(per_piece, zero);
                    merkle(&c, zero)
                })
                .collect();
            leaf.push(("pieces root", B::Bytes(merkle(&roots, piece_pad).to_vec())));
        }
        insert(&mut tree, &f.parts, dict(leaf));
        list.push(dict(vec![("length", B::Int(f.size as i64)), ("path", B::List(f.parts.iter().map(|p| s(p)).collect()))]));
        if files.len() > 1 {
            let pad = (plen - f.size % plen) % plen;
            if pad > 0 {
                h.write(&vec![0u8; pad as usize]);
                let pad_name = format!("{}-{}", idx + 1, pad);
                list.push(dict(vec![("attr", s("p")), ("length", B::Int(pad as i64)), ("path", B::List(vec![s(".pad"), s(&pad_name)]))]));
                pads += 1;
            }
        }
    }
    h.flush();
    let info = dict(vec![
        ("file tree", B::Dict(tree)),
        ("files", B::List(list)),
        ("meta version", B::Int(2)),
        ("name", s(name)),
        ("piece length", B::Int(plen as i64)),
        ("pieces", B::Bytes(h.pieces)),
    ]);
    Ok((info, plen, pads))
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 2 {
        eprintln!("usage: pack-rs <folder> | --golden");
        std::process::exit(2);
    }
    let (name, files) = if args[1] == "--golden" {
        let a = Entry { parts: vec!["a".into(), "b".into()], size: 16385, src: Src::Mem(vec![b'x'; 16385]) };
        let b = Entry { parts: vec!["a.txt".into()], size: 5, src: Src::Mem(b"hello".to_vec()) };
        ("golden".to_string(), vec![a, b])
    } else {
        let root = fs::canonicalize(&args[1]).expect("folder");
        let name = root.file_name().unwrap().to_string_lossy().into_owned();
        (name, collect(&root).expect("walk"))
    };
    if files.is_empty() {
        eprintln!("pack-rs: no files");
        std::process::exit(1);
    }
    let (info, plen, pads) = build(&name, &files).expect("read");
    let mut enc = Vec::new();
    encode(&info, &mut enc);
    println!("pack-rs  layout=hybrid files={} pads={} piece={}KiB info={}B", files.len(), pads, plen / 1024, enc.len());
    println!("  btih {}\n  btmh {}", hex(&Sha1::digest(&enc)), hex(&Sha256::digest(&enc)));
}
