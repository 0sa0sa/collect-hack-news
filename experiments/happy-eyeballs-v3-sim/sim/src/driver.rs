//! Discrete-event driver: feeds a Machine with DNS answers and connection results
//! from a Scenario, advancing a virtual clock. No sockets, no sleeping.

use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap, HashSet};
use std::sync::OnceLock;
use std::time::{Duration, Instant};

use happy_eyeballs::{
    ConnectionAttemptHttpVersions, ConnectionResult, DnsRecordType, DnsResult, EchConfig, HappyEyeballs, Id,
    Input, NetworkConfig, Output,
};

use crate::machines::{Machine, Seq, V2};
use crate::model::{self, Ans, Reach, Scenario};

/// Give up on a connection after this much virtual time.
pub const HORIZON_MS: f64 = 60_000.0;
/// Sequential baseline: connect() timeout and resolver timeout (our assumptions).
pub const SEQ_CONNECT_TIMEOUT: Duration = Duration::from_secs(10);
pub const SEQ_DNS_TIMEOUT: Duration = Duration::from_secs(5);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Algo {
    /// One address at a time, no racing.
    Seq,
    /// RFC 8305, written here.
    V2,
    /// Mozilla's HEv3 crate, default NetworkConfig.
    V3,
    /// Same crate with HTTP/3 turned off (isolates the QUIC effect).
    V3NoH3,
    /// Control: the crate, but the HTTPS query is answered "no record" together with
    /// the first address answer. Should behave exactly like V2.
    V3Ctl,
}

impl Algo {
    pub fn name(self) -> &'static str {
        match self {
            Self::Seq => "seq",
            Self::V2 => "v2",
            Self::V3 => "v3",
            Self::V3NoH3 => "v3-noh3",
            Self::V3Ctl => "v3-ctl",
        }
    }
    pub fn parse(s: &str) -> Option<Self> {
        [Self::Seq, Self::V2, Self::V3, Self::V3NoH3, Self::V3Ctl].into_iter().find(|a| a.name() == s)
    }
    pub fn machine(self) -> Box<dyn Machine> {
        match self {
            Self::Seq => Box::new(Seq::new(SEQ_CONNECT_TIMEOUT, SEQ_DNS_TIMEOUT)),
            Self::V2 => Box::new(V2::new()),
            Self::V3 | Self::V3Ctl => Box::new(HappyEyeballs::new(model::HOST, model::PORT).expect("valid host")),
            Self::V3NoH3 => {
                let mut cfg = NetworkConfig::default();
                cfg.http_versions.h3 = false;
                Box::new(HappyEyeballs::new_with_network_config(model::HOST, model::PORT, cfg).expect("valid host"))
            }
        }
    }
    /// The scenario as this algorithm sees it (only the control changes it).
    pub fn view(self, sc: &Scenario) -> Scenario {
        let mut s = sc.clone();
        if self == Self::V3Ctl {
            let first = [sc.aaaa, sc.a].iter().filter(|d| d.ans != Ans::Never).map(|d| d.ms).fold(f64::INFINITY, f64::min);
            s.https = model::Dns { ms: if first.is_finite() { first } else { sc.https.ms }, ans: Ans::Empty };
        }
        s
    }
}

#[derive(Clone, Debug, Default)]
pub struct Outcome {
    pub ok: bool,
    pub t_ms: f64,
    pub attempts: u32,
    pub dns_queries: u32,
    /// e.g. "v6/tcp", "v4/h3", "v6/tcp+ech"
    pub winner: String,
    pub calls: u64,
    pub trace: Vec<String>,
}

enum Ev {
    Dns(Id, DnsResult),
    Conn(Id, ConnectionResult),
    Wake,
}

fn base() -> Instant {
    static BASE: OnceLock<Instant> = OnceLock::new();
    *BASE.get_or_init(Instant::now)
}

fn us(ms: f64) -> u64 {
    (ms * 1000.0).round() as u64
}

fn label(endpoint: &happy_eyeballs::Endpoint) -> String {
    let fam = match endpoint.address() {
        Some(a) if a.is_ipv6() => "v6",
        Some(_) => "v4",
        None => "name",
    };
    let proto = if endpoint.http_version == ConnectionAttemptHttpVersions::H3 { "h3" } else { "tcp" };
    let ech = if endpoint.ech_config.is_some() { "+ech" } else { "" };
    format!("{fam}/{proto}{ech}")
}

pub fn run(algo: Algo, scenario: &Scenario, trace: bool) -> Outcome {
    let sc = algo.view(scenario);
    let mut m = algo.machine();
    run_machine(m.as_mut(), &sc, trace)
}

pub fn run_machine(m: &mut dyn Machine, sc: &Scenario, trace: bool) -> Outcome {
    let t0 = base();
    let mut out = Outcome::default();
    let mut now_us: u64 = 0;
    let mut seq: u64 = 0;
    let mut heap: BinaryHeap<Reverse<(u64, u64)>> = BinaryHeap::new();
    let mut events: HashMap<u64, Ev> = HashMap::new();
    let mut cancelled: HashSet<Id> = HashSet::new();
    let mut labels: HashMap<Id, String> = HashMap::new();
    let mut last_success: Option<Id> = None;
    let log = |t: u64, s: String, out: &mut Outcome| {
        if trace {
            out.trace.push(format!("{:>8.1} ms  {s}", t as f64 / 1000.0));
        }
    };
    let mut push = |heap: &mut BinaryHeap<Reverse<(u64, u64)>>, events: &mut HashMap<u64, Ev>, at: u64, ev: Ev| {
        seq += 1;
        heap.push(Reverse((at, seq)));
        events.insert(seq, ev);
    };

    loop {
        let now = t0 + Duration::from_micros(now_us);
        // Drain outputs until the machine is idle or asks for a timer.
        loop {
            out.calls += 1;
            let Some(o) = m.output(now) else { break };
            match o {
                Output::SendDnsQuery { id, record_type, hostname, .. } => {
                    out.dns_queries += 1;
                    let (dns, res, name) = match record_type {
                        DnsRecordType::Https => (sc.https, model::https_result(sc), "HTTPS"),
                        DnsRecordType::Aaaa => (sc.aaaa, model::aaaa_result(sc), "AAAA"),
                        DnsRecordType::A => (sc.a, model::a_result(sc), "A"),
                    };
                    log(now_us, format!("send DNS {name} {}", String::from(hostname)), &mut out);
                    if dns.ans != Ans::Never {
                        push(&mut heap, &mut events, now_us + us(dns.ms), Ev::Dns(id, res));
                    }
                }
                Output::AttemptConnection { id, endpoint, is_ech_retry } => {
                    out.attempts += 1;
                    let l = label(&endpoint);
                    log(now_us, format!("attempt #{} {l}{}", out.attempts, if is_ech_retry { " (ECH retry)" } else { "" }), &mut out);
                    labels.insert(id, l);
                    let quic = endpoint.http_version == ConnectionAttemptHttpVersions::H3;
                    let path = match endpoint.address() {
                        Some(a) if a.is_ipv6() => sc.v6,
                        _ => sc.v4,
                    };
                    let reach = if quic { path.udp } else { path.tcp };
                    match reach {
                        Reach::Ok => {
                            let res = if sc.ech_retry && endpoint.ech_config.is_some() && !is_ech_retry {
                                ConnectionResult::EchRetry(EchConfig::new(vec![0xfe, 0x0d, 2]))
                            } else {
                                ConnectionResult::Success
                            };
                            push(&mut heap, &mut events, now_us + us(model::handshake_ms(&path, quic)), Ev::Conn(id, res));
                        }
                        Reach::Refused => {
                            push(&mut heap, &mut events, now_us + us(path.rtt_ms), Ev::Conn(id, ConnectionResult::Failure("refused".into())));
                        }
                        Reach::Blackhole => {}
                    }
                }
                Output::CancelConnection { id } => {
                    log(now_us, format!("cancel {}", labels.get(&id).cloned().unwrap_or_default()), &mut out);
                    cancelled.insert(id);
                }
                Output::Timer { duration } => {
                    push(&mut heap, &mut events, now_us + duration.as_micros() as u64, Ev::Wake);
                    break;
                }
                Output::Succeeded => {
                    out.ok = true;
                    out.t_ms = now_us as f64 / 1000.0;
                    out.winner = last_success.and_then(|id| labels.get(&id).cloned()).unwrap_or_default();
                    log(now_us, format!("SUCCEEDED via {}", out.winner), &mut out);
                    return out;
                }
                Output::Failed(reason) => {
                    out.t_ms = now_us as f64 / 1000.0;
                    log(now_us, format!("FAILED {reason:?}"), &mut out);
                    return out;
                }
            }
        }
        // Next event.
        let Some(Reverse((at, key))) = heap.pop() else {
            out.t_ms = HORIZON_MS;
            log(now_us, "stuck: nothing left to wait for".into(), &mut out);
            return out;
        };
        if at as f64 / 1000.0 > HORIZON_MS {
            out.t_ms = HORIZON_MS;
            return out;
        }
        now_us = at;
        let now = t0 + Duration::from_micros(now_us);
        match events.remove(&key).expect("event") {
            Ev::Dns(id, res) => {
                log(now_us, format!("DNS answer {}", short(&res)), &mut out);
                m.input(Input::DnsResult { id, result: res, stale: false }, now);
            }
            Ev::Conn(id, res) => {
                if cancelled.contains(&id) {
                    continue;
                }
                let l = labels.get(&id).cloned().unwrap_or_default();
                log(now_us, format!("{l}: {}", match &res {
                    ConnectionResult::Success => "connected".to_string(),
                    ConnectionResult::Failure(e) => format!("failed ({e})"),
                    ConnectionResult::EchRetry(_) => "ECH rejected, retry_configs received".to_string(),
                }), &mut out);
                if res == ConnectionResult::Success {
                    last_success = Some(id);
                }
                m.input(Input::ConnectionResult { id, result: res }, now);
            }
            Ev::Wake => {}
        }
    }
}

fn short(r: &DnsResult) -> String {
    match r {
        DnsResult::Https(Ok(v)) if v.is_empty() => "HTTPS (no record)".into(),
        DnsResult::Https(Ok(v)) => {
            let i = &v[0];
            let mut alpn: Vec<_> = i.alpn_http_versions.iter().map(|h| format!("{h:?}").to_lowercase()).collect();
            alpn.sort();
            format!(
                "HTTPS alpn={}{}{}",
                alpn.join(","),
                if i.ech_config.is_some() { " ech" } else { "" },
                if i.ipv6_hints.is_empty() { "" } else { " hints" }
            )
        }
        DnsResult::Https(Err(())) => "HTTPS (error)".into(),
        DnsResult::Aaaa(Ok(v)) => format!("AAAA {}", v.iter().map(|a| a.ip.to_string()).collect::<Vec<_>>().join(",")),
        DnsResult::Aaaa(Err(())) => "AAAA (error)".into(),
        DnsResult::A(Ok(v)) => format!("A {}", v.iter().map(|a| a.to_string()).collect::<Vec<_>>().join(",")),
        DnsResult::A(Err(())) => "A (error)".into(),
    }
}
