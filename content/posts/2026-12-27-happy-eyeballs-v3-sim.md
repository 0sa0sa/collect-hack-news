+++
title = "Happy Eyeballs v3 を仮想の時計で動かす: Firefox の新しい接続アルゴリズムは、いつ速くていつ遅いか"
date = 2026-12-27
tags = ["networking", "ipv6", "http3", "rust", "firefox", "hands-on"]
summary = "Mozilla が公開した Happy Eyeballs v3 の Rust ライブラリ（入出力と時間を外から与える状態機械）を、模擬の DNS と接続で仮想の時計の上で動かし、自作の v2（RFC 8305）と「1 つずつ試す」やり方と比べた。11 の場面では、HTTPS レコードが h3 を広告していると 70→45 ms、IP のヒントがあり A/AAAA が遅いと 350→70 ms と速くなった。一方で、HTTPS の答えが遅いと 70→120 ms、h3 を広告しているのに UDP が塞がれていると 70→570 ms と遅くなった。資料の数字に合わせた 1 万回の試行では中央値 112.3→107.5 ms、p99 614.1→703.6 ms、p99.9 1416.2→1156.6 ms。HTTPS の答えを無意味にした対照は v2 と全場面で一致した。ネットワークには一度も触れていない。"
video = "happy-eyeballs-v3-sim-explainer.mp4"
poster = "happy-eyeballs-v3-sim-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:happy-eyeballs-v3-sim-fig-dns-records.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-dns-records.svg" alt="DNS と 3 つのレコード"><figcaption>DNS の A・AAAA・HTTPS レコードが教えること</figcaption></figure>
<!-- /fig -->

<!-- fig:happy-eyeballs-v3-sim-fig-happy-eyeballs.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-happy-eyeballs.svg" alt="時間差で試す仕組み"><figcaption>IPv6 が黒穴でも、250 ms 後に IPv4 で接続する</figcaption></figure>
<!-- /fig -->

この記事は、ネットワークの細かい話に慣れていない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**IPv4 と IPv6。** インターネット上の住所（IP アドレス）には 2 つの形式があります。古くからの IPv4（`192.0.2.1` のような 4 つの数）と、新しい IPv6（`2001:db8::1` のような長い形）です。いまは多くのサイトと回線が両方を持っていて（デュアルスタック）、ブラウザはどちらを使ってもつながります。この 2 つを「アドレスファミリー」と呼びます。

**DNS と、A・AAAA・HTTPS レコード。** `example.com` のような名前から IP アドレスを調べる仕組みが DNS です。IPv4 のアドレスは A レコード、IPv6 のアドレスは AAAA レコードで、別々に問い合わせます。HTTPS レコード（SVCB とも、RFC 9460）は比較的新しい種類で、「このサイトは HTTP/3 にも対応している」「暗号化に使う ECH の設定はこれ」「アドレスはおおむねここ（ヒント）」といった情報を、接続する前に教えてくれます。

**接続にかかる往復。** 接続先とパケットが 1 往復する時間を RTT（ラウンドトリップタイム）と呼びます。ふつうの HTTPS は TCP の上で TLS 1.3 を使い、通信を始めるまでに 2 往復かかります。HTTP/3 は UDP の上の QUIC という仕組みを使い、1 往復で始められます。ただし、会社や学校のネットワークでは UDP が塞がれていることがあり、そのときは QUIC は返事がないまま待たされます。

**黒穴（ブラックホール）。** パケットが途中で黙って捨てられ、エラーも返ってこない状態です。「IPv6 の設定が壊れている」家庭や会社の回線でよく起きます。エラーが返れば次を試せますが、黒穴では待つしかありません。OS の接続のタイムアウトは何秒から何十秒もあります。

**Happy Eyeballs。** 1 つの接続先に、IPv6 と IPv4 で少しずつ時間をずらして接続を試し、先につながったほうを使う手法です。v1（RFC 6555）、v2（RFC 8305）があり、v2 では「A が先に返っても AAAA を 50 ms だけ待つ（Resolution Delay）」「1 つ目の接続から 250 ms たっても終わらなければ次を始める（Connection Attempt Delay）」と決めています。いま IETF（インターネットの標準を決める団体）で議論中の v3 は、これに HTTPS レコード、QUIC、ECH を組み込みます。

**ECH（Encrypted Client Hello）。** TLS の最初のメッセージに入っている「どのサイトにつなぎたいか」を暗号化する仕組みです（RFC 9849）。設定は HTTPS レコードで配られます。サーバーがその設定を受け付けないときは、新しい設定（retry_configs）を返し、クライアントはもう一度接続し直します。

**状態機械と sans-IO。** 今回のライブラリは、自分では通信もタイマーもしません。「DNS の AAAA を問い合わせて」「この住所に接続して」「250 ms 後にまた呼んで」と指示（出力）を返すだけで、答え（入力）と現在時刻は呼び出し側が渡します。このような作りを sans-IO（I/O なし）と呼びます。時刻を外から渡せるので、本物の時計の代わりに「仮想の時計」を進めれば、何秒もかかる場面でも一瞬で、毎回同じ結果で再現できます。

**Rust。** Rust はコンパイルする言語です。実行する前に `cargo build` でソースコードを機械語のバイナリに変換します。ライブラリ（クレート）は Cargo が取ってきて、`Cargo.lock` に版とチェックサムを記録します。

**パーセンタイル。** 1 万回測ったとき、速い順に並べて 50% の位置が p50（中央値）、99% の位置が p99 です。p99 は「100 回に 1 回の遅い場合」、p99.9 は「1000 回に 1 回」を表します。

## 何を試したか

<!-- fig:happy-eyeballs-v3-sim-fig-sans-io.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-sans-io.svg" alt="状態機械と仮想の時計"><figcaption>ライブラリは指示を返し、答えと時刻は外から渡す</figcaption></figure>
<!-- /fig -->

<!-- fig:happy-eyeballs-v3-sim-fig-three-algos.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-three-algos.svg" alt="比べた 3 つのやり方"><figcaption>比べた 3 つのやり方と対照 v3-ctl</figcaption></figure>
<!-- /fig -->

IETF 125 で Mozilla が発表した資料 [Happy Eyeballs v3 in Firefox](https://datatracker.ietf.org/meeting/125/materials/slides-125-happy-hev3-in-firefox-00)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=51058181)）は、Firefox Nightly に入った v3 の実装の報告です。資料は、Firefox のテレメトリで接続確立にかかる時間が中央値 73 ms、p99 1.7 秒、p99.9 11 秒と遅い側に長く伸びていること、待ち時間を p99 付近をもとに調整する予定であること、そしてアルゴリズム本体を Firefox から独立した Rust ライブラリ [mozilla/happy-eyeballs](https://github.com/mozilla/happy-eyeballs)（「決定的で、副作用がなく、I/O と時間を抽象化している」）として公開したことを伝えています。

そこで、このライブラリを本物のネットワークの代わりに模擬の DNS と接続で動かす小さなシミュレータ `hesim` を Rust で書き、次の 3 つのやり方を同じ場面で比べました。

- **逐次（Before の 1 つ目）**: Happy Eyeballs を使わない昔ながらのやり方。A と AAAA の両方の答えがそろうのを待ち、IPv6 から 1 つずつ接続を試す。接続のタイムアウトは 10 秒、DNS のタイムアウトは 5 秒と仮定。
- **v2（Before の 2 つ目）**: RFC 8305 を自分で実装したもの。HTTPS レコードは使わない。
- **v3（After）**: Mozilla のライブラリ（タグ v2.0.0）を既定の設定のまま。比較用に、HTTP/3 を切った「v3・HTTP/3 なし」と、HTTPS の答えを「レコードなし」にして最初のアドレスの答えと同時に返す対照「v3-ctl」も走らせた。v3-ctl は v2 と全く同じ結果になるはずで、ならなければ自作の v2 か、シミュレータの作りがおかしい。

測ったのは、(1) 11 の決まった場面での「最初の接続までの仮想時間」、(2) 1 接続あたりの接続試行の数と、どのファミリー・どのプロトコルで勝ったか、(3) 資料の数字に合わせて遅延をばらつかせた 1 万回の試行での p50・p99・p99.9、(4) 接続試行の間隔（既定 250 ms）を変えたときの速さと試行数の関係、(5) 状態機械を 1 回呼ぶのにかかる実時間、です。

## なぜ選んだか

Hacker News で 158 ポイント、94 コメントを集めた発表です。コメント欄では「Happy Eyeballs が何なのか説明がない」という声と、「壊れた IPv6 を隠してしまう」「モバイル回線で通信量が増えないか」という疑問が出ていました。v3 がいつ速くていつ遅いか、余計な接続試行がどれだけ増えるかは、数字で答えられる問いです。

ライブラリが「時間と I/O を外から与える状態機械」として作られているので、本物のネットワークを一切使わずに、IPv6 の黒穴や UDP の遮断を自由に作れます。危険な通信も第三者のサーバーもいらないのが、選んだもう 1 つの理由です。

評価指標は、手順書（triage）の案から少し変えました。案にあった criterion（ベンチマーク用のライブラリ）は依存を増やすので使わず、自分で書いた繰り返し計測にしました。代わりに、資料が「待ち時間を調整する予定」と書いていることから、接続試行の間隔を変える実験と、v2 と一致すべき対照（v3-ctl）を足しました。

## 環境（サンドボックス）

すべて `uv run digest term happy-eyeballs-v3-sim` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、arm64、Rust 1.100.1）。ライブラリは Rust 1.95 以上を求めます。
- ライブラリ: 公式リポジトリ github.com/mozilla/happy-eyeballs のタグ v2.0.0（コミット `e1cafefc315469ffca8d4302523eb6f012147aa9`）を git の依存として固定しました。crates.io の `happy-eyeballs` という名前は別の作者の無関係なクレートなので使っていません。依存する 38 個の crates.io のクレートは、上流の `Cargo.lock` の版をそのまま使い、Cargo が `Cargo.lock` のチェックサムと照合しています。
- ネットワーク: 開けたのは、依存を取ってくる `[fetch]` の段階（`cargo fetch --locked`）だけです。ビルド・検算・計測の手順はすべて `--network none` で動かしました。そもそもシミュレータはソケットを 1 つも開きません。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。Apple Silicon の Mac の Docker Desktop の仮想マシンの中です。
- 安全性の確認: 取得の前に資料を読み、ビルドの前にライブラリのソース（約 2,200 行）を読んで、`build.rs` がなく、ネットワークやファイルに触れるコードも `unsafe` もないことを確かめました。
- 使ったアドレスは文書用に予約された `2001:db8::1` と `192.0.2.1`、名前は `example.com` です。

## 模擬ネットワークの決めごと

<!-- fig:happy-eyeballs-v3-sim-fig-sim-model.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-sim-model.svg" alt="模擬ネットワーク"><figcaption>模擬ネットワークでの TCP+TLS と QUIC の時間</figcaption></figure>
<!-- /fig -->

- 場面の表では、DNS の答えは 20 ms、RTT は IPv6・IPv4 とも 25 ms。TCP+TLS は 2 往復（50 ms）、QUIC は 1 往復（25 ms）、エラーは 1 往復（25 ms）で返る。
- 各ファミリーのアドレスは 1 つずつ。HTTPS レコードの宛先名は `example.com` 自身。
- 1 万回の試行では、DNS の遅延を中央値 25 ms の対数正規分布（p75 が約 43 ms で、資料の DNS の p75 のグラフに近い）、TCP+TLS の時間を中央値 73 ms・p99 1.7 秒の対数正規分布（資料の表に合わせた）からファミリーごとに 1 回引きました。IPv6 が黒穴になる割合 3%、UDP が塞がれる割合 5%、HTTPS レコードが h3 を広告する割合 40% は、こちらで決めた仮定です。乱数のシードは 1 に固定し、どのやり方にも同じ 1 万回を与えました。

## コードの Before / After

Before は自作の v2 の中心部分（いつ接続を始めるか、どの順に試すか）です。After はシミュレータの側で、ライブラリの出力（DNS を問い合わせて、接続して、タイマーを掛けて…）を受け取り、模擬ネットワークの答えを未来の時刻の出来事として積んでいく部分です。v2 と逐次も、ライブラリと同じ入力・出力の型で書いたので、同じこのループで動きます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">// sim/src/machines.rs（163〜203 行）
    /// RFC 8305 Section 3: start once AAAA has answered positively, or once A has
    /// answered positively and either AAAA has answered too or 50 ms have passed.
    fn moved_on(&amp;self, now: Instant) -&gt; bool {
        let have_v6 = self.c.aaaa.as_ref().is_some_and(|v| !v.is_empty());
        let have_v4 = self.c.a.as_ref().is_some_and(|v| !v.is_empty());
        if have_v6 {
            return true;
        }
        have_v4 &amp;&amp; (self.c.aaaa.is_some() || self.c.a_at.is_some_and(|t| now &gt;= t + RESOLUTION_DELAY))
    }

    /// RFC 8305 Section 4: interleave the families, IPv6 first.
    fn candidates(&amp;self) -&gt; Vec&lt;SocketAddr&gt; {
        let v6: Vec&lt;_&gt; = self.c.aaaa.iter().flatten().copied().map(v6addr).collect();
        let v4: Vec&lt;_&gt; = self.c.a.iter().flatten().copied().map(v4addr).collect();
        let mut out = Vec::new();
        for i in 0..v6.len().max(v4.len()) {
            out.extend(v6.get(i));
            out.extend(v4.get(i));
        }
        out
    }
}

impl Machine for V2 {
    fn input(&amp;mut self, input: Input, now: Instant) {
        self.c.on_input(input, now);
    }

    fn output(&amp;mut self, now: Instant) -&gt; Option&lt;Output&gt; {
        if let Some(o) = self.c.finish() {
            return o;
        }
        if self.moved_on(now) &amp;&amp; !self.c.in_progress().any(|a| now.duration_since(a.started) &lt; CONNECTION_ATTEMPT_DELAY) {
            if let Some(addr) = self.candidates().into_iter().find(|a| !self.c.attempted(a)) {
                return Some(self.c.start(addr, now));
            }
        }
        if let Some(o) = self.c.send_queries() {
            return Some(o);
        }</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">// sim/src/driver.rs（139〜192 行）
    loop {
        let now = t0 + Duration::from_micros(now_us);
        // Drain outputs until the machine is idle or asks for a timer.
        loop {
            out.calls += 1;
            let Some(o) = m.output(now) else { break };
            match o {
                Output::SendDnsQuery { id, record_type, hostname, .. } =&gt; {
                    out.dns_queries += 1;
                    let (dns, res, name) = match record_type {
                        DnsRecordType::Https =&gt; (sc.https, model::https_result(sc), &quot;HTTPS&quot;),
                        DnsRecordType::Aaaa =&gt; (sc.aaaa, model::aaaa_result(sc), &quot;AAAA&quot;),
                        DnsRecordType::A =&gt; (sc.a, model::a_result(sc), &quot;A&quot;),
                    };
                    log(now_us, format!(&quot;send DNS {name} {}&quot;, String::from(hostname)), &amp;mut out);
                    if dns.ans != Ans::Never {
                        push(&amp;mut heap, &amp;mut events, now_us + us(dns.ms), Ev::Dns(id, res));
                    }
                }
                Output::AttemptConnection { id, endpoint, is_ech_retry } =&gt; {
                    out.attempts += 1;
                    let l = label(&amp;endpoint);
                    log(now_us, format!(&quot;attempt #{} {l}{}&quot;, out.attempts, if is_ech_retry { &quot; (ECH retry)&quot; } else { &quot;&quot; }), &amp;mut out);
                    labels.insert(id, l);
                    let quic = endpoint.http_version == ConnectionAttemptHttpVersions::H3;
                    let path = match endpoint.address() {
                        Some(a) if a.is_ipv6() =&gt; sc.v6,
                        _ =&gt; sc.v4,
                    };
                    let reach = if quic { path.udp } else { path.tcp };
                    match reach {
                        Reach::Ok =&gt; {
                            let res = if sc.ech_retry &amp;&amp; endpoint.ech_config.is_some() &amp;&amp; !is_ech_retry {
                                ConnectionResult::EchRetry(EchConfig::new(vec![0xfe, 0x0d, 2]))
                            } else {
                                ConnectionResult::Success
                            };
                            push(&amp;mut heap, &amp;mut events, now_us + us(model::handshake_ms(&amp;path, quic)), Ev::Conn(id, res));
                        }
                        Reach::Refused =&gt; {
                            push(&amp;mut heap, &amp;mut events, now_us + us(path.rtt_ms), Ev::Conn(id, ConnectionResult::Failure(&quot;refused&quot;.into())));
                        }
                        Reach::Blackhole =&gt; {}
                    }
                }
                Output::CancelConnection { id } =&gt; {
                    log(now_us, format!(&quot;cancel {}&quot;, labels.get(&amp;id).cloned().unwrap_or_default()), &amp;mut out);
                    cancelled.insert(id);
                }
                Output::Timer { duration } =&gt; {
                    push(&amp;mut heap, &amp;mut events, now_us + duration.as_micros() as u64, Ev::Wake);
                    break;
                }
                Output::Succeeded =&gt; {</code></pre></div>
<figcaption>Before: 自作の v2（sim/src/machines.rs、163〜203 行）。After: ライブラリを駆動するループ（sim/src/driver.rs、139〜192 行）。時刻は本物の時計ではなく、仮想のマイクロ秒を足した Instant を渡している</figcaption>
</figure>

## ターミナルの Before / After

手順の全体を録画したものです。Before が逐次と v2、After が v3 です。どちらも最初に依存の固定を確かめ、オフラインでビルドし、手計算した値との一致を確かめてから測っています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video muted playsinline controls src="../../media/happy-eyeballs-v3-sim-term-before.mp4" poster="../../media/happy-eyeballs-v3-sim-term-before.jpg"></video></div>
<div class="compare-after"><video muted playsinline controls src="../../media/happy-eyeballs-v3-sim-term-after.mp4" poster="../../media/happy-eyeballs-v3-sim-term-after.jpg"></video></div>
<figcaption>Before: 逐次と v2 の 7 手順。After: v3 の 9 手順（場面の記録 2 つと、間隔を変える実験が増えている）</figcaption>
</figure>

### 検算: 手計算と、対照

`hesim check` は、結果が手で計算した値と 1 つでも違えば失敗で止まります。たとえば IPv6 が黒穴のときの v2 は「DNS 20 ms ＋ 待ち 250 ms ＋ IPv4 の TCP+TLS 50 ms ＝ 320 ms」になるはずです。After 側では、ライブラリの最初の 3 つの出力が資料のテストコードと同じ「HTTPS、AAAA、A の問い合わせ」であること、対照の v3-ctl が 11 の場面すべてで v2 と同じ結果になること、同じ計算を 2 回して結果が 1 ビットも変わらないことも確かめています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/hesim check seq,v2
ok   seq healthy: 70.0 ms via v6/tcp
ok   seq v6-blackhole (10 s connect timeout): 10070.0 ms via v4/tcp
ok   seq aaaa-lost (5 s resolver timeout): 5050.0 ms via v4/tcp
ok   v2 healthy: 70.0 ms via v6/tcp
ok   v2 v6-blackhole (+250 ms): 320.0 ms via v4/tcp
ok   v2 v6-refused (fail after 1 RTT): 95.0 ms via v4/tcp
ok   v2 slow-aaaa (+50 ms resolution delay): 120.0 ms via v4/tcp
ok   deterministic (2 identical passes): true
all checks passed</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/hesim check v3,v3-noh3,v3-ctl
ok   v3 first outputs: Https,Aaaa,A
ok   v3 healthy: 70.0 ms via v6/tcp
ok   v3 v6-blackhole: 320.0 ms via v4/tcp
ok   v3 https-h3 (QUIC = 1 RTT): 45.0 ms via v6/h3
ok   v3-noh3 https-h3 uses TCP: 70.0 ms via v6/tcp
ok   v3-ctl == v2 on healthy:      70 1 v6/tcp     
ok   v3-ctl == v2 on v6-blackhole:     320 2 v4/tcp     
ok   v3-ctl == v2 on v6-refused:      95 2 v4/tcp     
ok   v3-ctl == v2 on slow-aaaa:     120 1 v4/tcp     
ok   v3-ctl == v2 on aaaa-lost:     120 1 v4/tcp     
ok   v3-ctl == v2 on slow-https:      70 1 v6/tcp     
ok   v3-ctl == v2 on https-h3:      70 1 v6/tcp     
ok   v3-ctl == v2 on h3-udp-blocked:      70 1 v6/tcp     
ok   v3-ctl == v2 on hints-slow-aaaa:     350 1 v6/tcp     
ok   v3-ctl == v2 on ech:      70 1 v6/tcp     
ok   v3-ctl == v2 on ech-retry:      70 1 v6/tcp     
ok   deterministic (2 identical passes): true
all checks passed</code></pre></div>
<figcaption>どちらも all checks passed。v3-ctl（HTTPS の答えを「レコードなし」にした v3）は全場面で v2 と一致した</figcaption>
</figure>

### IPv6 が黒穴のとき

時刻つきの出来事の記録です。v2 も v3 も、20 ms に IPv6 で接続を始め、返事がないまま 250 ms たった 270 ms に IPv4 を始め、320 ms に IPv4 でつながっています。違うのは v3 が最初に HTTPS レコードも問い合わせていることだけです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/hesim trace v6-blackhole v2
== v2 / v6-blackhole: IPv6 packets vanish (no error)
     0.0 ms  send DNS AAAA example.com
     0.0 ms  send DNS A example.com
    20.0 ms  DNS answer AAAA 2001:db8::1
    20.0 ms  attempt #1 v6/tcp
    20.0 ms  DNS answer A 192.0.2.1
   270.0 ms  attempt #2 v4/tcp
   320.0 ms  v4/tcp: connected
   320.0 ms  cancel v6/tcp
   320.0 ms  SUCCEEDED via v4/tcp</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/hesim trace v6-blackhole v3
== v3 / v6-blackhole: IPv6 packets vanish (no error)
     0.0 ms  send DNS HTTPS example.com
     0.0 ms  send DNS AAAA example.com
     0.0 ms  send DNS A example.com
    20.0 ms  DNS answer HTTPS (no record)
    20.0 ms  DNS answer AAAA 2001:db8::1
    20.0 ms  attempt #1 v6/tcp
    20.0 ms  DNS answer A 192.0.2.1
   270.0 ms  attempt #2 v4/tcp
   320.0 ms  v4/tcp: connected
   320.0 ms  cancel v6/tcp
   320.0 ms  SUCCEEDED via v4/tcp</code></pre></div>
<figcaption>IPv6 が黒穴の場面。v2 と v3 はどちらも 320 ms で IPv4 につながる（逐次は 10 秒のタイムアウトを待って 10,070 ms）</figcaption>
</figure>

v3 が遅くなる場面の記録も載せます。HTTPS レコードが h3 を広告しているのに UDP が塞がれていると、v3 は IPv6 の QUIC、250 ms 後に IPv4 の QUIC を試し、さらに 250 ms 後の 520 ms にやっと IPv6 の TCP を始めます。

<figure class="diagram"><pre><code>$ target/release/hesim trace h3-udp-blocked v3
== v3 / h3-udp-blocked: h3 advertised, but UDP is blocked
     0.0 ms  send DNS HTTPS example.com
     0.0 ms  send DNS AAAA example.com
     0.0 ms  send DNS A example.com
    20.0 ms  DNS answer HTTPS alpn=h1,h2,h3
    20.0 ms  DNS answer AAAA 2001:db8::1
    20.0 ms  attempt #1 v6/h3
    20.0 ms  DNS answer A 192.0.2.1
   270.0 ms  attempt #2 v4/h3
   520.0 ms  attempt #3 v6/tcp
   570.0 ms  v6/tcp: connected
   570.0 ms  cancel v6/h3
   570.0 ms  cancel v4/h3
   570.0 ms  SUCCEEDED via v6/tcp</code></pre><figcaption>h3 を広告しているのに UDP が塞がれている場面の v3。試行は 3 回、つながるのは 570 ms（v2 は 70 ms）</figcaption></figure>

ずんだもんの解説付きで手順を通して見る版です。録画に、いまどの手順を実行していて、出力のどの行を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/happy-eyeballs-v3-sim-demo.mp4" poster="../../media/happy-eyeballs-v3-sim-demo.jpg" width="100%"></video>

## 結果の Before / After

### 11 の場面

<!-- fig:happy-eyeballs-v3-sim-fig-scenario-diff.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-scenario-diff.svg" alt="11 の場面の結果"><figcaption>v3 と v2 で時間が違った 5 つの場面</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/hesim scenarios seq,v2 ../results/before/scenarios.json
scenario        | seq ms n winner      | v2 ms n winner       
healthy         |      70 1 v6/tcp      |      70 1 v6/tcp      
v6-blackhole    |   10070 2 v4/tcp      |     320 2 v4/tcp      
v6-refused      |      95 2 v4/tcp      |      95 2 v4/tcp      
slow-aaaa       |     350 1 v6/tcp      |     120 1 v4/tcp      
aaaa-lost       |    5050 1 v4/tcp      |     120 1 v4/tcp      
slow-https      |      70 1 v6/tcp      |      70 1 v6/tcp      
https-h3        |      70 1 v6/tcp      |      70 1 v6/tcp      
h3-udp-blocked  |      70 1 v6/tcp      |      70 1 v6/tcp      
hints-slow-aaaa |     350 1 v6/tcp      |     350 1 v6/tcp      
ech             |      70 1 v6/tcp      |      70 1 v6/tcp      
ech-retry       |      70 1 v6/tcp      |      70 1 v6/tcp      
wrote ../results/before/scenarios.json</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/hesim scenarios v3,v3-ctl ../results/after/scenarios.json
scenario        | v3 ms n winner       | v3-ctl ms n winner   
healthy         |      70 1 v6/tcp      |      70 1 v6/tcp      
v6-blackhole    |     320 2 v4/tcp      |     320 2 v4/tcp      
v6-refused      |      95 2 v4/tcp      |      95 2 v4/tcp      
slow-aaaa       |     120 1 v4/tcp      |     120 1 v4/tcp      
aaaa-lost       |     120 1 v4/tcp      |     120 1 v4/tcp      
slow-https      |     120 1 v6/tcp      |      70 1 v6/tcp      
https-h3        |      45 1 v6/h3       |      70 1 v6/tcp      
h3-udp-blocked  |     570 3 v6/tcp      |      70 1 v6/tcp      
hints-slow-aaaa |      70 1 v6/tcp      |     350 1 v6/tcp      
ech             |      70 1 v6/tcp+ech  |      70 1 v6/tcp      
ech-retry       |     120 2 v6/tcp+ech  |      70 1 v6/tcp      
wrote ../results/after/scenarios.json</code></pre></div>
<figcaption>各列は「最初の接続までの仮想 ms・試行の数・勝った経路」。Before が逐次と v2、After が v3 と対照の v3-ctl</figcaption>
</figure>

<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-chart-scenarios.svg" alt="11 の場面ごとに、逐次・v2・v3 の最初の接続までの時間を対数の横軸に並べた点の図。v3 は https-h3 で 25 ms、hints-slow-aaaa で 280 ms 速く、slow-https と ech-retry で 50 ms、h3-udp-blocked で 500 ms 遅い。逐次は v6-blackhole で 10,070 ms、aaaa-lost で 5,050 ms"><figcaption>場面ごとの最初の接続までの仮想時間。右端の数字は v3 と v2 の差</figcaption></figure>

- **IPv6 や DNS の不調には、v2 と v3 は同じように強い。** IPv6 の黒穴で 320 ms、AAAA が遅い・届かないで 120 ms。逐次は黒穴で 10,070 ms、AAAA が届かないと 5,050 ms で、Happy Eyeballs がある理由そのものです。
- **v3 が速くなるのは HTTPS レコードが役に立つとき。** h3 の広告で QUIC が 1 往復で済み 70 → 45 ms。HTTPS レコードに IP のヒントがあり A/AAAA の答えが 300 ms かかる場面では、ヒントのアドレスにすぐ接続して 350 → 70 ms。
- **v3 が遅くなるのは HTTPS レコードを待つとき、信じすぎるとき。** HTTPS の答えが 200 ms かかると、v3 は最初の答えから Resolution Delay の 50 ms を待つので 70 → 120 ms。h3 を広告しているのに UDP が塞がれていると、QUIC を 2 回試してから TCP に移るので 70 → 570 ms。
- **ECH は時間を変えずに付く。** ECH 設定があると v3 は同じ 70 ms で ECH 付きの接続になります（v2 は ECH を使えない）。サーバーが設定を一度断ると、やり直しの分で 120 ms・2 回の試行になります。

### 1 万回の試行

<!-- fig:happy-eyeballs-v3-sim-fig-monte-carlo.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-monte-carlo.svg" alt="1 万回の試行"><figcaption>1 万回の試行での中央値・p99・p99.9</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/hesim mc seq,v2 10000 1 ../results/before/mc.json
10000 trials, seed 1: h3 record 4012, IPv6 broken 303, UDP blocked 433
algo         p50     p90     p99    p99.9      max  tries   v6%   h3%  fail
seq        132.3   549.6 10177.6  10903.6  12315.7  1.030  97.0   0.0     0
v2         112.3   339.5   614.1   1416.2   2481.6  1.202  78.9   0.0     0
wrote ../results/before/mc.json</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/hesim mc v3,v3-noh3,v3-ctl 10000 1 ../results/after/mc.json
10000 trials, seed 1: h3 record 4012, IPv6 broken 303, UDP blocked 433
algo         p50     p90     p99    p99.9      max  tries   v6%   h3%  fail
v3         107.5   339.9   703.6   1156.6   2481.6  1.202  79.8  34.5     0
v3-noh3    121.4   348.2   619.8   1431.3   2481.6  1.200  77.5   0.0     0
v3-ctl     112.3   339.5   614.1   1416.2   2481.6  1.202  78.9   0.0     0
wrote ../results/after/mc.json</code></pre></div>
<figcaption>同じ 1 万回の試行（シード 1）。tries は 1 接続あたりの平均の試行数、v6% と h3% は勝った経路の割合。v3-ctl は v2 と全列一致</figcaption>
</figure>

<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-chart-cdf.svg" alt="1 万回の試行で t ミリ秒までに接続が済んだ割合の累積グラフ。逐次は p99 が 10,177.6 ms と長く伸びる。v2 は p50 112.3・p99 614.1・p99.9 1,416.2 ms、v3 は 107.5・703.6・1,156.6 ms、v3・HTTP/3 なしは 121.4・619.8・1,431.3 ms"><figcaption>何割の接続が t までに済んだか（横軸は対数）。右の数字は p50 / p99 / p99.9</figcaption></figure>

- 中央値は v2 112.3 ms → v3 107.5 ms。h3 の広告がある 40% の試行の一部（全体の 34.5%）で QUIC が勝ち、1 往復の分だけ速くなっています。
- ところが HTTP/3 を切った v3 は中央値 121.4 ms で、v2 より遅くなります。HTTPS レコードの答えを待つ分です。v3 の中央値の改善は、HTTPS レコードを待つ損と QUIC の得の差し引きでした。
- p99 は 614.1 → 703.6 ms と悪くなりました。UDP が塞がれた 5% の試行で、h3 を広告されたものが 500 ms 余計にかかるためです。逆に p99.9 は 1416.2 → 1156.6 ms と良くなりました（最も遅い側で、QUIC の 1 往復が効く）。
- 1 接続あたりの試行数は v2 も v3 も 1.202 回で、平均では増えていません。逐次は 1.030 回ですが、p99 が 10,177.6 ms になります。

### 接続試行の間隔を変えると

<!-- fig:happy-eyeballs-v3-sim-fig-delay-sweep.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-delay-sweep.svg" alt="間隔を変えると"><figcaption>接続試行の間隔と p99・試行数の関係</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-chart-sweep.svg" alt="v3 の接続試行の間隔を 50 から 500 ms まで変えたときの p99・p90 と試行回数。50 ms で p99 452.9 ms・1.65 回、既定の 250 ms で 703.6 ms・1.20 回、500 ms で 1125.9 ms・1.12 回"><figcaption>同じ 1 万回の試行で、v3 の connection_attempt_delay だけを変えた結果</figcaption></figure>

<pre><code>$ target/release/hesim sweep 10000 1 ../results/after/sweep.json
v3, 10000 trials (seed 1), Connection Attempt Delay swept; other settings default
  CAD ms     p50     p90     p99    p99.9   tries
      50    97.0   201.6   452.9   1031.4   1.649
     100   107.5   239.6   489.7   1031.4   1.423
     150   107.5   271.3   539.7   1056.6   1.314
     200   107.5   303.5   625.2   1106.6   1.248
     250   107.5   339.9   703.6   1156.6   1.202
     300   107.5   376.3   776.6   1222.6   1.174
     400   107.5   450.3   958.9   1471.6   1.136
     500   107.5   521.2  1125.9   1706.9   1.116
wrote ../results/after/sweep.json</code></pre>

ライブラリはこの間隔を `NetworkConfig` で変えられます。短くするほど遅い側（p90・p99）は速くなり、50 ms では p99 が 452.9 ms まで下がりますが、1 接続あたりの試行は 1.649 回に増えます。既定の 250 ms は 1.202 回、500 ms は 1.116 回です。中央値はほとんど動きません（100 ms 以上で 107.5 ms）。HN で出た「通信量が増えないか」という疑問に対しては、間隔次第で増える、というのがこのモデルでの答えです。

### 状態機械 1 回の呼び出しの時間

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/hesim bench v2 ../results/before/bench.json
algo     scenario          calls  median ns        min        max
v2       healthy               7      124.8      122.9      136.0
v2       v6-blackhole         11      104.9      100.5      107.2
v2       https-h3              7      121.9      119.0      127.0
(each call includes the simulator&#x27;s own bookkeeping, not only the state machine)
wrote ../results/before/bench.json</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/hesim bench v3 ../results/after/bench.json
algo     scenario          calls  median ns        min        max
v3       healthy              10      176.0      168.7      182.7
v3       v6-blackhole         15      170.2      163.2      181.1
v3       https-h3              9      243.6      237.7      253.5
(each call includes the simulator&#x27;s own bookkeeping, not only the state machine)
wrote ../results/after/bench.json</code></pre></div>
<figcaption>2 万接続を 11 回（空回し 1 回のあと）。値はシミュレータ自身の処理を含む 1 回の呼び出しあたりの実時間の中央値と最小・最大</figcaption>
</figure>

v3 は 1 接続あたり 9〜15 回呼ばれ、1 回あたり 170.2〜243.6 ns（中央値）でした。1 接続で数 µs です。自作の v2 は 104.9〜124.8 ns ですが、こちらは機能がずっと少ないので速さ比べには意味がありません。どちらにしても、ネットワークの往復（数十 ms）に比べれば無視できる大きさです。

## 計測の方法と、数字が示すこと・示さないこと

- **方法**: `hesim` は、出来事（DNS の答え、接続の結果、タイマー）を時刻順の待ち行列に入れ、いちばん早いものを取り出して状態機械に渡し、出力が尽きるかタイマーを求められるまで `process_output` を呼ぶ、を繰り返します。時刻は起動時の `Instant` に仮想のマイクロ秒を足したもので、実際には待ちません。60 秒の仮想時間でつながらなければ失敗と数えます（今回は 0 件）。
- **途中で止まる確認**: 手計算との不一致、ライブラリの最初の出力が HTTPS・AAAA・A でない、v3-ctl と v2 の食い違い、2 回の計算の不一致のどれかで、手順は失敗として止まります。
- **揺れ**: 場面の表と 1 万回の試行は仮想時間なので、同じ入力なら毎回同じ値です（2 回計算して一致を確かめた）。揺れがあるのは呼び出しの実時間だけで、11 回の最小〜最大は上の表のとおりです。
- **示すこと**: Mozilla の v3 ライブラリは、IPv6 と DNS の不調に対しては v2 と同じ振る舞いをし（対照で一致）、違いは HTTPS レコードから来る。h3 の広告とヒントは接続を速くし、HTTPS の答えを待つことと、UDP が塞がれた回線での QUIC の試行は遅くする。接続試行の間隔は、遅い側の速さと試行の数を交換する。
- **示さないこと**: これはモデルで、Firefox やどこかのネットワークの実測ではありません。1 万回の試行の分布は資料の 2 つの数字に合わせただけで、故障の割合はこちらの仮定です。資料の p99.9 の 11 秒も再現していません（対数正規では約 4.8 秒になる）。ブラウザが「この回線では QUIC が通らなかった」と覚えておく仕組み、RTT の実測に基づく間隔、プロキシ、古い DNS キャッシュの利用（Optimistic DNS）、1 ファミリーに複数のアドレスがある場合は試していません。v2 と逐次は自作で、v3-ctl との一致は「HTTPS レコードを除いた v3 と同じ」ことを示すだけで、世の中のすべての v2 実装と同じという意味ではありません。HN の発表者とみられるコメントにあった「描画開始までの時間が短くなった」という A/B 実験の結果は、この実験では確かめていません。

## まとめ

<!-- fig:happy-eyeballs-v3-sim-fig-summary.svg -->
<figure class="diagram"><img src="../../media/happy-eyeballs-v3-sim-fig-summary.svg" alt="まとめ"><figcaption>この実験で分かったことと、示さないこと</figcaption></figure>
<!-- /fig -->

- Mozilla の Happy Eyeballs v3 ライブラリは、本当に時間と I/O を外から渡すだけで動き、ネットワークなしで何万回でも決定的に試せた。
- IPv6 の黒穴や AAAA の遅れには、v2 と v3 は同じ速さで逃げる（320 ms、120 ms。逐次は 10,070 ms、5,050 ms）。
- v3 の違いは HTTPS レコードから来る。h3 の広告で 70 → 45 ms、ヒントで 350 → 70 ms と速くなる一方、HTTPS の答えが遅いと 70 → 120 ms、UDP が塞がれていると 70 → 570 ms と遅くなる。
- 資料の数字に合わせた 1 万回では、中央値と p99.9 は良くなり（112.3 → 107.5 ms、1416.2 → 1156.6 ms）、p99 は悪くなった（614.1 → 703.6 ms）。どちらに転ぶかは UDP の遮断や HTTPS レコードの普及の度合いで変わる。
- 資料が「調整する予定」と書いた待ち時間は、実際に効く。接続試行の間隔を 250 → 100 ms にすると p99 は 703.6 → 489.7 ms になり、試行は 1.202 → 1.423 回に増える。

## 再現方法

```sh
uv run digest term happy-eyeballs-v3-sim                            # 依存の取得（ここだけネットワーク）→ ビルドと計測（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/happy-eyeballs-v3-sim/run.json                      # 手順ごとの出力・終了コード・時間
cat sandbox/out/happy-eyeballs-v3-sim/results/before/scenarios.json # 逐次と v2 の 11 場面
cat sandbox/out/happy-eyeballs-v3-sim/results/after/scenarios.json  # v3 と対照
cat sandbox/out/happy-eyeballs-v3-sim/results/after/mc.json         # 1 万回の試行（p50/p90/p99/p99.9、累積分布）
cat sandbox/out/happy-eyeballs-v3-sim/results/after/sweep.json      # 接続試行の間隔を変えた結果
```

実験のコードは `experiments/happy-eyeballs-v3-sim/`（`sim/` がシミュレータ、`notes.md` が記録）にあります。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
