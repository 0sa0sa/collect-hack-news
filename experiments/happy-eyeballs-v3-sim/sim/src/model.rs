//! The simulated network: DNS answers and connection outcomes, all in virtual time.
//! Nothing here touches a socket.

use std::collections::HashSet;
use std::net::{Ipv4Addr, Ipv6Addr};

use happy_eyeballs::{DnsResult, EchConfig, HttpVersion, ServiceInfo};

pub const HOST: &str = "example.com";
pub const PORT: u16 = 443;
pub const V6: Ipv6Addr = Ipv6Addr::new(0x2001, 0xdb8, 0, 0, 0, 0, 0, 1);
pub const V4: Ipv4Addr = Ipv4Addr::new(192, 0, 2, 1);

/// How a DNS query is answered.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Ans {
    /// A record (for HTTPS: the record described by `Scenario::https_rec`).
    Pos,
    /// NODATA: the name exists but has no record of this type.
    Empty,
    /// SERVFAIL or similar (not used by the scenario table).
    #[allow(dead_code)]
    Fail,
    /// The answer never comes (lost packet, broken resolver path).
    Never,
}

#[derive(Clone, Copy, Debug)]
pub struct Dns {
    pub ms: f64,
    pub ans: Ans,
}

/// What a connection attempt over one transport meets.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Reach {
    Ok,
    /// Packets vanish: no answer, no error (the classic broken-IPv6 case).
    Blackhole,
    /// An error comes back after one round trip (TCP RST / ICMP unreachable).
    Refused,
}

#[derive(Clone, Copy, Debug)]
pub struct Path {
    pub rtt_ms: f64,
    pub tcp: Reach,
    pub udp: Reach,
}

/// Contents of a positive HTTPS (SVCB) answer.
#[derive(Clone, Copy, Debug)]
pub struct HttpsRec {
    /// alpn includes h3 (QUIC) besides h2 and http/1.1.
    pub h3: bool,
    /// carries an ECH config.
    pub ech: bool,
    /// carries ipv6hint / ipv4hint.
    pub hints: bool,
}

#[derive(Clone, Debug)]
pub struct Scenario {
    pub id: String,
    pub title: String,
    pub https: Dns,
    pub https_rec: HttpsRec,
    pub aaaa: Dns,
    pub a: Dns,
    pub v6: Path,
    pub v4: Path,
    /// The server rejects the first ECH config and hands out retry_configs.
    pub ech_retry: bool,
}

/// TCP + TLS 1.3 needs two round trips before the first request; QUIC needs one.
pub fn handshake_ms(path: &Path, quic: bool) -> f64 {
    if quic { path.rtt_ms } else { 2.0 * path.rtt_ms }
}

pub fn https_result(sc: &Scenario) -> DnsResult {
    match sc.https.ans {
        Ans::Pos => {
            let r = sc.https_rec;
            let mut alpn: HashSet<HttpVersion> = [HttpVersion::H2, HttpVersion::H1].into_iter().collect();
            if r.h3 {
                alpn.insert(HttpVersion::H3);
            }
            DnsResult::Https(Ok(vec![ServiceInfo {
                priority: 1,
                target_name: HOST.into(),
                alpn_http_versions: alpn,
                ech_config: r.ech.then(|| EchConfig::new(vec![0xfe, 0x0d, 1])),
                ipv4_hints: if r.hints { vec![V4] } else { vec![] },
                ipv6_hints: if r.hints { vec![V6] } else { vec![] },
                port: None,
            }]))
        }
        Ans::Empty => DnsResult::Https(Ok(vec![])),
        Ans::Fail | Ans::Never => DnsResult::Https(Err(())),
    }
}

pub fn aaaa_result(sc: &Scenario) -> DnsResult {
    match sc.aaaa.ans {
        Ans::Pos => DnsResult::Aaaa(Ok(vec![V6.into()])),
        Ans::Empty => DnsResult::Aaaa(Ok(vec![])),
        Ans::Fail | Ans::Never => DnsResult::Aaaa(Err(())),
    }
}

pub fn a_result(sc: &Scenario) -> DnsResult {
    match sc.a.ans {
        Ans::Pos => DnsResult::A(Ok(vec![V4])),
        Ans::Empty => DnsResult::A(Ok(vec![])),
        Ans::Fail | Ans::Never => DnsResult::A(Err(())),
    }
}

const FAST: f64 = 20.0;
const RTT: f64 = 25.0;

fn base(id: &str, title: &str) -> Scenario {
    let ok = Path { rtt_ms: RTT, tcp: Reach::Ok, udp: Reach::Ok };
    Scenario {
        id: id.into(),
        title: title.into(),
        https: Dns { ms: FAST, ans: Ans::Empty },
        https_rec: HttpsRec { h3: false, ech: false, hints: false },
        aaaa: Dns { ms: FAST, ans: Ans::Pos },
        a: Dns { ms: FAST, ans: Ans::Pos },
        v6: ok,
        v4: ok,
        ech_retry: false,
    }
}

/// The fixed scenario table. DNS answers take 20 ms and both paths have a 25 ms
/// round trip unless the scenario says otherwise.
pub fn scenarios() -> Vec<Scenario> {
    let mut v = Vec::new();
    v.push(base("healthy", "both families healthy, no HTTPS record"));

    let mut s = base("v6-blackhole", "IPv6 packets vanish (no error)");
    s.v6.tcp = Reach::Blackhole;
    s.v6.udp = Reach::Blackhole;
    v.push(s);

    let mut s = base("v6-refused", "IPv6 answers with an error after 1 RTT");
    s.v6.tcp = Reach::Refused;
    s.v6.udp = Reach::Refused;
    v.push(s);

    let mut s = base("slow-aaaa", "AAAA answer takes 300 ms");
    s.aaaa.ms = 300.0;
    v.push(s);

    let mut s = base("aaaa-lost", "AAAA answer never arrives");
    s.aaaa.ans = Ans::Never;
    v.push(s);

    let mut s = base("slow-https", "HTTPS answer takes 200 ms (no record)");
    s.https.ms = 200.0;
    v.push(s);

    let mut s = base("https-h3", "HTTPS record advertises h3");
    s.https.ans = Ans::Pos;
    s.https_rec.h3 = true;
    v.push(s);

    let mut s = base("h3-udp-blocked", "h3 advertised, but UDP is blocked");
    s.https.ans = Ans::Pos;
    s.https_rec.h3 = true;
    s.v6.udp = Reach::Blackhole;
    s.v4.udp = Reach::Blackhole;
    v.push(s);

    let mut s = base("hints-slow-aaaa", "HTTPS hints arrive, A/AAAA take 300 ms");
    s.https.ans = Ans::Pos;
    s.https_rec.hints = true;
    s.aaaa.ms = 300.0;
    s.a.ms = 300.0;
    v.push(s);

    let mut s = base("ech", "HTTPS record carries an ECH config");
    s.https.ans = Ans::Pos;
    s.https_rec.ech = true;
    v.push(s);

    let mut s = base("ech-retry", "server rejects the ECH config once");
    s.https.ans = Ans::Pos;
    s.https_rec.ech = true;
    s.ech_retry = true;
    v.push(s);

    v
}

/// SplitMix64: a tiny, seedable, dependency-free PRNG.
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Self {
        Self(seed)
    }
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    /// Uniform in (0, 1).
    pub fn unit(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64 + 0.5) / (1u64 << 53) as f64
    }
    pub fn chance(&mut self, p: f64) -> bool {
        self.unit() < p
    }
    /// Log-normal with the given median and log-space sigma (Box-Muller).
    pub fn lognormal(&mut self, median: f64, sigma: f64) -> f64 {
        let (u1, u2) = (self.unit(), self.unit());
        let z = (-2.0 * u1.ln()).sqrt() * (2.0 * std::f64::consts::PI * u2).cos();
        median * (sigma * z).exp()
    }
}

/// Parameters of the Monte Carlo mix. Medians and sigmas are fitted to the numbers
/// on the IETF 125 slides (DNS p75 ~43 ms; connection establishment p50 73 ms,
/// p99 1.7 s); the failure rates are our assumptions.
pub struct Mix {
    pub dns_median: f64,
    pub dns_sigma: f64,
    pub conn_median: f64,
    pub conn_sigma: f64,
    pub p_v6_broken: f64,
    pub p_udp_blocked: f64,
    pub p_h3_record: f64,
}

pub const MIX: Mix = Mix {
    dns_median: 25.0,
    dns_sigma: 0.8,
    conn_median: 73.0,
    conn_sigma: 1.353,
    p_v6_broken: 0.03,
    p_udp_blocked: 0.05,
    p_h3_record: 0.40,
};

/// One random trial. The TCP+TLS establishment time of each family is drawn once
/// (the same path is reused by every attempt of that family); QUIC takes half.
pub fn trial(rng: &mut Rng, m: &Mix, i: usize) -> Scenario {
    let mut s = base(&format!("mc-{i}"), "monte carlo");
    s.https.ms = rng.lognormal(m.dns_median, m.dns_sigma);
    s.aaaa.ms = rng.lognormal(m.dns_median, m.dns_sigma);
    s.a.ms = rng.lognormal(m.dns_median, m.dns_sigma);
    s.v6.rtt_ms = rng.lognormal(m.conn_median, m.conn_sigma) / 2.0;
    s.v4.rtt_ms = rng.lognormal(m.conn_median, m.conn_sigma) / 2.0;
    if rng.chance(m.p_v6_broken) {
        s.v6.tcp = Reach::Blackhole;
        s.v6.udp = Reach::Blackhole;
    }
    if rng.chance(m.p_udp_blocked) {
        s.v6.udp = Reach::Blackhole;
        s.v4.udp = Reach::Blackhole;
    }
    if rng.chance(m.p_h3_record) {
        s.https.ans = Ans::Pos;
        s.https_rec.h3 = true;
    }
    s
}
