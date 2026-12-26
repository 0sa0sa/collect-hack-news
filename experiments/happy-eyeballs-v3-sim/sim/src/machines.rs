//! Three connection strategies behind one interface: Mozilla's Happy Eyeballs v3
//! state machine, and two baselines written here with the same Input/Output types.
//!
//! - `Seq`: no Happy Eyeballs. Wait for both A and AAAA (as getaddrinfo does), then
//!   try addresses one at a time, IPv6 first, each until it fails or times out.
//! - `V2`: RFC 8305 (Happy Eyeballs v2) without HTTPS records: AAAA and A in parallel,
//!   50 ms Resolution Delay when A arrives first, a new attempt every 250 ms
//!   (Connection Attempt Delay) or as soon as the previous one fails, families
//!   interleaved IPv6, IPv4, IPv6, ...

use std::net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr};
use std::time::{Duration, Instant};

use happy_eyeballs::{
    ConnectionAttemptHttpVersions, ConnectionResult, DnsRecordType, DnsResult, Endpoint, EndpointTarget,
    FailureReason, HappyEyeballs, Id, Input, Output,
};

use crate::model::{HOST, PORT};

pub trait Machine {
    fn input(&mut self, input: Input, now: Instant);
    fn output(&mut self, now: Instant) -> Option<Output>;
}

impl Machine for HappyEyeballs {
    fn input(&mut self, input: Input, now: Instant) {
        self.process_input(input, now);
    }
    fn output(&mut self, now: Instant) -> Option<Output> {
        self.process_output(now)
    }
}

pub const RESOLUTION_DELAY: Duration = Duration::from_millis(50);
pub const CONNECTION_ATTEMPT_DELAY: Duration = Duration::from_millis(250);

#[derive(Clone, Copy, PartialEq, Debug)]
enum St {
    InProgress,
    Succeeded,
    Failed,
    Cancelled,
}

struct Attempt {
    id: Id,
    addr: SocketAddr,
    started: Instant,
    st: St,
}

fn endpoint(addr: SocketAddr) -> Endpoint {
    Endpoint {
        target: EndpointTarget::Address(addr),
        http_version: ConnectionAttemptHttpVersions::H2OrH1,
        ech_config: None,
    }
}

/// State shared by both baselines: the two address queries and the attempts.
struct Common {
    next_id: u64,
    q_aaaa: Option<Id>,
    q_a: Option<Id>,
    aaaa: Option<Vec<Ipv6Addr>>, // Some once answered (empty on NODATA/failure)
    a: Option<Vec<Ipv4Addr>>,
    a_at: Option<Instant>,
    attempts: Vec<Attempt>,
    reported: bool,
}

impl Common {
    fn new() -> Self {
        Self { next_id: 0, q_aaaa: None, q_a: None, aaaa: None, a: None, a_at: None, attempts: vec![], reported: false }
    }
    fn id(&mut self) -> Id {
        let id = Id::from(self.next_id);
        self.next_id += 1;
        id
    }
    fn send_queries(&mut self) -> Option<Output> {
        if self.q_aaaa.is_none() {
            let id = self.id();
            self.q_aaaa = Some(id);
            return Some(Output::SendDnsQuery { id, hostname: HOST.into(), record_type: DnsRecordType::Aaaa, allow_stale: false });
        }
        if self.q_a.is_none() {
            let id = self.id();
            self.q_a = Some(id);
            return Some(Output::SendDnsQuery { id, hostname: HOST.into(), record_type: DnsRecordType::A, allow_stale: false });
        }
        None
    }
    fn on_input(&mut self, input: Input, now: Instant) {
        match input {
            Input::DnsResult { id, result, .. } => match result {
                DnsResult::Aaaa(r) if Some(id) == self.q_aaaa && self.aaaa.is_none() => {
                    self.aaaa = Some(r.map(|v| v.into_iter().map(|s| s.ip).collect()).unwrap_or_default());
                }
                DnsResult::A(r) if Some(id) == self.q_a && self.a.is_none() => {
                    self.a = Some(r.unwrap_or_default());
                    self.a_at = Some(now);
                }
                _ => {}
            },
            Input::ConnectionResult { id, result } => {
                if let Some(at) = self.attempts.iter_mut().find(|a| a.id == id && a.st == St::InProgress) {
                    at.st = match result {
                        ConnectionResult::Success => St::Succeeded,
                        _ => St::Failed,
                    };
                }
            }
        }
    }
    /// After a success: cancel the others one by one, then report Succeeded.
    fn finish(&mut self) -> Option<Option<Output>> {
        if !self.attempts.iter().any(|a| a.st == St::Succeeded) {
            return None;
        }
        if let Some(at) = self.attempts.iter_mut().find(|a| a.st == St::InProgress) {
            at.st = St::Cancelled;
            return Some(Some(Output::CancelConnection { id: at.id }));
        }
        if self.reported {
            return Some(None);
        }
        self.reported = true;
        Some(Some(Output::Succeeded))
    }
    fn start(&mut self, addr: SocketAddr, now: Instant) -> Output {
        let id = self.id();
        self.attempts.push(Attempt { id, addr, started: now, st: St::InProgress });
        Output::AttemptConnection { id, endpoint: endpoint(addr), is_ech_retry: false }
    }
    fn attempted(&self, addr: &SocketAddr) -> bool {
        self.attempts.iter().any(|a| a.addr == *addr)
    }
    fn in_progress(&self) -> impl Iterator<Item = &Attempt> {
        self.attempts.iter().filter(|a| a.st == St::InProgress)
    }
}

fn v6addr(ip: Ipv6Addr) -> SocketAddr {
    SocketAddr::new(IpAddr::V6(ip), PORT)
}
fn v4addr(ip: Ipv4Addr) -> SocketAddr {
    SocketAddr::new(IpAddr::V4(ip), PORT)
}

// ---------------------------------------------------------------- RFC 8305

pub struct V2 {
    c: Common,
}

impl V2 {
    pub fn new() -> Self {
        Self { c: Common::new() }
    }

    /// RFC 8305 Section 3: start once AAAA has answered positively, or once A has
    /// answered positively and either AAAA has answered too or 50 ms have passed.
    fn moved_on(&self, now: Instant) -> bool {
        let have_v6 = self.c.aaaa.as_ref().is_some_and(|v| !v.is_empty());
        let have_v4 = self.c.a.as_ref().is_some_and(|v| !v.is_empty());
        if have_v6 {
            return true;
        }
        have_v4 && (self.c.aaaa.is_some() || self.c.a_at.is_some_and(|t| now >= t + RESOLUTION_DELAY))
    }

    /// RFC 8305 Section 4: interleave the families, IPv6 first.
    fn candidates(&self) -> Vec<SocketAddr> {
        let v6: Vec<_> = self.c.aaaa.iter().flatten().copied().map(v6addr).collect();
        let v4: Vec<_> = self.c.a.iter().flatten().copied().map(v4addr).collect();
        let mut out = Vec::new();
        for i in 0..v6.len().max(v4.len()) {
            out.extend(v6.get(i));
            out.extend(v4.get(i));
        }
        out
    }
}

impl Machine for V2 {
    fn input(&mut self, input: Input, now: Instant) {
        self.c.on_input(input, now);
    }

    fn output(&mut self, now: Instant) -> Option<Output> {
        if let Some(o) = self.c.finish() {
            return o;
        }
        if self.moved_on(now) && !self.c.in_progress().any(|a| now.duration_since(a.started) < CONNECTION_ATTEMPT_DELAY) {
            if let Some(addr) = self.candidates().into_iter().find(|a| !self.c.attempted(a)) {
                return Some(self.c.start(addr, now));
            }
        }
        if let Some(o) = self.c.send_queries() {
            return Some(o);
        }
        // Timers: the next attempt, else the end of the resolution delay.
        if let Some(rem) = self
            .c
            .in_progress()
            .map(|a| a.started)
            .max()
            .and_then(|s| CONNECTION_ATTEMPT_DELAY.checked_sub(now.duration_since(s)))
            .filter(|d| !d.is_zero())
        {
            return Some(Output::Timer { duration: rem });
        }
        if !self.moved_on(now) {
            if let Some(rem) = self.c.a_at.and_then(|t| RESOLUTION_DELAY.checked_sub(now.duration_since(t))).filter(|d| !d.is_zero()) {
                return Some(Output::Timer { duration: rem });
            }
        }
        let dns_done = self.c.aaaa.is_some() && self.c.a.is_some();
        if dns_done && self.c.in_progress().next().is_none() && self.candidates().iter().all(|a| self.c.attempted(a)) {
            return Some(Output::Failed(if self.c.attempts.is_empty() { FailureReason::DnsResolution } else { FailureReason::Connection }));
        }
        None
    }
}

// ---------------------------------------------------------------- sequential

pub struct Seq {
    c: Common,
    connect_timeout: Duration,
    dns_timeout: Duration,
    t0: Option<Instant>,
}

impl Seq {
    pub fn new(connect_timeout: Duration, dns_timeout: Duration) -> Self {
        Self { c: Common::new(), connect_timeout, dns_timeout, t0: None }
    }
}

impl Machine for Seq {
    fn input(&mut self, input: Input, now: Instant) {
        self.c.on_input(input, now);
    }

    fn output(&mut self, now: Instant) -> Option<Output> {
        let t0 = *self.t0.get_or_insert(now);
        if let Some(o) = self.c.finish() {
            return o;
        }
        if let Some(o) = self.c.send_queries() {
            return Some(o);
        }
        // getaddrinfo returns when both answers are in, or when the resolver gives up.
        if (self.c.aaaa.is_none() || self.c.a.is_none()) && now >= t0 + self.dns_timeout {
            self.c.aaaa.get_or_insert_with(Vec::new);
            self.c.a.get_or_insert_with(Vec::new);
        }
        if self.c.aaaa.is_none() || self.c.a.is_none() {
            return Some(Output::Timer { duration: (t0 + self.dns_timeout).duration_since(now) });
        }
        // A connect() that has neither succeeded nor failed is abandoned at the timeout.
        if let Some(at) = self.c.attempts.iter_mut().find(|a| a.st == St::InProgress && now >= a.started + self.connect_timeout) {
            at.st = St::Cancelled;
            return Some(Output::CancelConnection { id: at.id });
        }
        if let Some(at) = self.c.in_progress().next() {
            return Some(Output::Timer { duration: (at.started + self.connect_timeout).duration_since(now) });
        }
        let list: Vec<SocketAddr> = self
            .c
            .aaaa
            .iter()
            .flatten()
            .copied()
            .map(v6addr)
            .chain(self.c.a.iter().flatten().copied().map(v4addr))
            .collect();
        if let Some(addr) = list.into_iter().find(|a| !self.c.attempted(a)) {
            return Some(self.c.start(addr, now));
        }
        Some(Output::Failed(if self.c.attempts.is_empty() { FailureReason::DnsResolution } else { FailureReason::Connection }))
    }
}
