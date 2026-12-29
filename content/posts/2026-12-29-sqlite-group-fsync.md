+++
title = "SQLite の fsync を「外に見せる直前」だけ待つ: Obelisk 0.43 の group fsync を再実装して 500 並列ファンアウトで測った"
date = 2026-12-29
tags = ["sqlite", "rust", "fsync", "durability", "database", "performance", "hands-on"]
summary = "ワークフローエンジン Obelisk 0.43 は、SQLite を synchronous=NORMAL にして、状態を外に見せる直前だけ WAL の fsync を待ち、その 1 回を待っている全員で共有する（group fsync）。v0.43.0 のソースを読んで書き込みの経路を Rust で作り直し（Obelisk 本体は動かしていない）、500 並列のファンアウトで比べた。親が応答を 1 件ずつ記録する条件では、FULL のまとめ書きより約 19〜21 倍（fsync そのまま）、約 29〜31 倍（fsync を 2.4 ms 遅くした条件）速く、fsync は 1 回の実行で 526 回から 28 回に減った。順番待ちの書き込みがない条件では 1.1〜1.3 倍だけ。kill -9 ではどの方式も外に見せた記録を失わず、WAL を最後の fsync まで切り詰める電源断のモデルでは、待たない NORMAL だけが全部失った。"
video = "sqlite-group-fsync-explainer.mp4"
poster = "sqlite-group-fsync-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:sqlite-group-fsync-fig-prereq-fsync.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-prereq-fsync.svg" alt="書いたデータの行き先"><figcaption>write はまずメモリへ。fsync でディスクに届くまで待つ</figcaption></figure>
<!-- /fig -->

<!-- fig:sqlite-group-fsync-fig-prereq-wal.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-prereq-wal.svg" alt="WAL とフルとノーマル"><figcaption>WAL のとき、FULL と NORMAL は fsync するタイミングが違う</figcaption></figure>
<!-- /fig -->

この記事は、データベースやファイルの書き込みの仕組みに詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**SQLite。** 1 つのファイルにデータベースを丸ごと保存する、小さな組み込み型のデータベースです。サーバーを別に立てず、プログラムにライブラリとして組み込んで使います。スマートフォンのアプリやブラウザーの中でも広く使われています。

**トランザクションとコミット。** 「この行を書き換え、あの行を足す」といった一連の変更をひとまとめにしたものがトランザクションです。**コミット** で確定すると、全部が反映されるか、何も反映されないかのどちらかになります（途中までは残らない）。

**ページキャッシュと fsync。** プログラムがファイルに `write` しても、データはまず OS のメモリ上の **ページキャッシュ** に置かれるだけで、ディスクに届くのは後です。ここでプログラムが落ちても（プロセスのクラッシュ）、OS が生きていればデータは後でディスクに書かれます。しかし **OS ごと落ちる・電源が切れる** と、ディスクに届いていない分は消えます。**fsync**（と、ファイルの中身だけを対象にする **fdatasync**）は「このファイルの書きかけをディスクに届けるまで戻らない」という OS の呼び出しです。確実ですが遅く、1 回で数ミリ秒かかることもあります。

**WAL。** SQLite の書き込み方式の 1 つ（Write-Ahead Log）です。変更をまず別ファイル `データベース名-wal` の末尾に追記し、後でまとめて本体に反映（**チェックポイント**）します。追記なので速く、読む側と書く側が互いを待たずに済みます。

**synchronous=FULL と NORMAL。** SQLite が fsync をいつ呼ぶかの設定です。WAL のとき、**FULL** はコミットのたびに WAL を fsync してから戻ります（電源が切れても、コミットが返ったものは残る）。**NORMAL** はコミットでは fsync せず、チェックポイントのときだけ同期します。速い代わりに、電源断や OS のクラッシュでは **最後のいくつかのコミットが巻き戻ることがあります**（データベースが壊れることはありません）。

**ワークフローエンジンと Obelisk。** ワークフローエンジンは「この処理を順に、あるいは並列に実行し、途中で落ちても続きから再開する」ための仕組みです。途中経過を全部データベースに記録しておき、落ちたら記録を最初から再生（**リプレイ**）して続きを再開します。**Obelisk** は Rust で書かれたワークフローエンジンで、ワークフローを WebAssembly の部品として動かし、状態を SQLite（または PostgreSQL）に保存します。

**ファンアウトとアクティビティ。** ワークフローの中で、外の世界に作用する 1 つ 1 つの処理（API を呼ぶ、メールを送る）を **アクティビティ** と呼びます。1 つのワークフローが子のアクティビティを 500 個同時に投げて、全部の結果を待つのが「500 並列の **ファンアウト**」です。

**コンパイル言語の Rust。** この実験のベンチマークは Rust で書きました。Rust はコンパイル言語なので、実行の前に `cargo build` で機械語の実行ファイルを作ります。SQLite は rusqlite というライブラリ経由で使い、SQLite の C のソースも一緒にコンパイルされます（bundled）。

**LD_PRELOAD。** Linux で、プログラムが使うライブラリ関数を、起動時に別の共有ライブラリの同名の関数で差し替える仕組みです。この実験では、libc の `fsync` / `fdatasync` を差し替えて、呼ばれた回数を数え、1 回ごとにわざと 2.4 ms 待たせる小さな C のライブラリ（**シム**）を作りました。

## 何を試したか

<!-- fig:sqlite-group-fsync-fig-prereq-workflow.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-prereq-workflow.svg" alt="ワークフローとファンアウト"><figcaption>親が子 500 個を同時に投げ、途中経過は全部 SQLite に記録</figcaption></figure>
<!-- /fig -->

[SQLite with synchronous=NORMAL, without losing data](https://obeli.sk/blog/group-fsync/)（Obelisk の開発ブログ、[Lobsters の議論](https://lobste.rs/s/lr4qz1/sqlite_with_synchronous_normal_without)）は、Obelisk 0.43 で入った **group fsync** の解説です。記事の主張は次のとおりです。

- Obelisk 0.42 までは `synchronous = FULL` で、コミットのたびに WAL の fsync を待っていた。ワークフローは細かいコミットを大量に重ねるので、CPU ではなくディスクの待ち時間が速さを決めていた。
- 2025 年からは、たくさんの論理的なトランザクションを 1 つの物理トランザクションに詰める **まとめ書き（batching）** をしていたが、FULL のままなので、まとめた 1 回ごとにディスクを待っていた。
- 0.43 の既定は `synchronous = NORMAL` で、コミットはディスクを待たない。その代わり、状態を **外の世界に見せる直前**（アクティビティを実行する前、API の応答の前、外からの状態の問い合わせの前）だけ、そのコミットを含む WAL の fsync が済むのを待つ。1 回の fsync はそれまでの全部のコミットを保証するので、待っている全員が 1 回を **共有** できる。
- ワークフローは決まった手順どおりに動く（決定的）ので、外に見せていないコミットが電源断で消えても、リプレイで同じ内容が作り直される。外に見せた状態だけはディスクに載っていないといけない。
- 作者のノートパソコン（fsync 1 回が約 2.4 ms）で、500 個のアクティビティのファンアウトが、まとめ書きの上からさらに **4 倍以上** 速くなった。fsync が約 0.1 ms と速い Fly.io の VM では約 1.3〜1.4 倍だった。

試したことは 3 つです。

1. **3 つのコミット方式の速さと fsync の回数。** 「1 書き込み 1 fsync（FULL）」「まとめ書き（FULL）」「group fsync（NORMAL）」を切り替え、同じ 500 並列のファンアウトにかかる時間と、fsync の呼ばれた回数を比べる。対照として、NORMAL で **だれも待たない** 方式（記事が「ずる」と呼ぶ、速いが失う設定）も測る。
2. **改善の幅は fsync の重さで変わるか。** fsync をそのまま使う条件と、1 回ごとに 2.4 ms を足した条件で同じ比較をする。
3. **外に見せた書き込みは本当に残るか。** 実行の途中で `kill -9` し、外に見せた記録（ack）がデータベースに残っているかを調べる。電源断は、WAL を「最後の fsync の時点」まで切り詰めるモデルで調べる。

**大事な断り: 測ったのは Obelisk そのものではありません。** Obelisk の公式リポジトリのタグ v0.43.0 を取ってきましたが、ビルドはしていません。理由は「環境」の節に書きました。代わりに、v0.43.0 のソース（`crates/db-sqlite/src/sqlite_dao.rs` の書き込み役のスレッドと、`durability.rs` の group fsync）を読み、その書き込みの経路だけを Rust で小さく作り直したもの（約 500 行）を測りました。SQLite のライブラリは Obelisk と同じ rusqlite 0.41.1 です。

## なぜ選んだか

「SQLite をサーバーで使うなら FULL」は定番の助言で、NORMAL にすると速いが危ない、と言われます。この記事は「どの書き込みを、いつまでにディスクへ載せればよいか」を考え直すと、NORMAL の速さと FULL の安全をほぼ両立できる、という話で、データベースを使うプログラム全般に応用が利きます。fsync の待ち方は小さなプログラムで再現でき、ネットワークもアカウントも要らないので、サンドボックスの中で安全に、しかも「データが残るか」まで確かめられます。

指標はトリアージ（記事の選別）の段階の案から変えた点があります。

- **fsync の回数** は案では strace で数える予定でしたが、サンドボックスのイメージに strace がなく、入れる権限もないので、libc の `fsync` / `fdatasync` を差し替える LD_PRELOAD のシムで数えました。シムは同じ場所で遅延も足すので、「数える」と「遅くする」が同じ呼び出しの上で行われます。
- **親ワークフローが応答を 1 件ずつ記録するかどうか** を条件に加えました。最初の試しで、子の書き込みが全部並列だと、まとめ書きだけで group fsync とほぼ同じ速さになると分かったからです。ワークフローの履歴のように **前の書き込みが終わらないと次を出せない** 書き込みの列があるときにだけ、group fsync の差が大きく出るはずです。これを確かめるために、親が応答を 1 件ずつ記録する条件（主条件）と、記録しない条件の両方を測りました。
- 案の「1 秒あたりのコミット数」の代わりに、記事と同じ「500 ÷ 最初から最後までの時間」（1 秒あたりに終わる子の数）を使いました。
- 耐久性の確認（`kill -9` と電源断のモデル）を加えました。

## 環境（サンドボックス）

- **隔離**: すべてこのブログの Docker サンドボックス（Ubuntu 24.04、一般ユーザー、権限をすべて外した状態、CPU 2 コア分、メモリ 2 GB）の中で動かしました。ホストの上では何も実行していません。マシンは Apple Silicon の Mac の上の Linux VM（OrbStack、aarch64）です。
- **ネットワーク**: 取得の段階（`fetch.sh`）だけネットワークを使い、Rust のライブラリ（crates.io から、Cargo.lock で版を固定）と、Obelisk の公式リポジトリ（github.com/obeli-sk/obelisk）のタグ v0.43.0 を取りました。タグが指すコミット `af854168` と一致するかを照合しています。ビルド・検算・計測・クラッシュ試験は全部 `--network none`（ネットワークなし）です。
- **Obelisk をビルドしなかった理由**: 記事のベンチマークのワークフロー（benchmark-fibo の `fiboa-concurrent`）は WebAssembly の部品で、作るには Rust の `wasm32-wasip2` ターゲットが要ります。サンドボックスの Rust（最小構成、読み取り専用）にはこれがなく、足すには rustup で部品を取ってくる必要があります。さらに Obelisk v0.43.0 の Cargo.lock には 782 個のパッケージ（wasmtime 51 を含む）があり、2 コア・2 GB のコンテナでは計測の時間枠（約 15 分）に収まりません。
- **道具**: Rust 1.100.1、rusqlite 0.41.1 / libsqlite3-sys 0.39.1（SQLite 3.54.1 を同梱してビルド）、gcc 13.3.0、Python 3.12.3。
- **データベースの置き場所**: コンテナの `/tmp`。overlayfs で、その下は VM の仮想ディスク上の btrfs（nodatacow）です。トリアージの案では ext4 のボリュームを使う予定でしたが、計測の実行役はボリュームを付けず、サンドボックスには ext4 のイメージをマウントする権限もないので、ext4 では測れていません。fsync 1 回の重さは別に測り（検算の手順）、シムで重さを変えて比べています。
- **安全面**: 外へ通信するものはなく、使うのはローカルの SQLite のファイルだけです。取ってきたものは版とコミットで固定し、`curl | sh` のような手順はありません。アカウント、API キー、GPU は使っていません。取ってきたものは、展開後のディスク上で Rust のライブラリが 42 MB（SQLite の C のソースを含む）、Obelisk のソース（浅い clone）が 21 MB です。

## ソースの Before / After: いつディスクを待つか

<!-- fig:sqlite-group-fsync-fig-group-fsync-idea.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-group-fsync-idea.svg" alt="外に見せる直前だけ待つ"><figcaption>FULL はまとめ書きごとに待つ。group は 1 回の fsync を共有する</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">// bench/src/main.rs 244-264 行: 書き込み役のスレッド（commit / batch / group 共通）
fn run_writer(mut conn: Connection, mode: Mode, rx: mpsc::Receiver&lt;Ltx&gt;, dur: Option&lt;Arc&lt;Durability&gt;&gt;, stats: Arc&lt;WriterStats&gt;) {
    while let Ok(first) = rx.recv() {
        let mut list = vec![first];
        if mode.batches() {
            while let Ok(more) = rx.try_recv() {
                list.push(more);
            }
        }
        let tx = conn.transaction_with_behavior(TransactionBehavior::Immediate).unwrap();
        let values: Vec&lt;i64&gt; = list.iter().map(|l| apply(&amp;tx, &amp;l.op).unwrap()).collect();
        tx.commit().unwrap(); // with FULL this returns after the WAL fsync
        stats.physical.fetch_add(1, Ordering::Relaxed);
        stats.logical.fetch_add(list.len() as u64, Ordering::Relaxed);
        stats.max_batch.fetch_max(list.len() as u64, Ordering::Relaxed);
        // Numbered before any caller is notified.
        let seq = dur.as_ref().map_or(0, |d| d.committed());
        for (l, v) in list.into_iter().zip(values) {
            let _ = l.reply.send((seq, v));
        }
    }
}</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">// bench/src/main.rs 94-152 行: group fsync（Obelisk v0.43.0 durability.rs の移植）

    /// Waits until commit `seq` is covered by a WAL fsync.
    fn wait_seq(&amp;self, seq: u64) {
        let mut st = self.st.lock().unwrap();
        if st.synced &gt;= seq {
            return;
        }
        if st.wanted &lt; seq {
            st.wanted = seq;
            self.cv.notify_all();
        }
        while st.synced &lt; seq {
            st = self.cv.wait(st).unwrap();
        }
    }

    /// Flushes everything written to the WAL so far (any descriptor flushes the file).
    fn fsync_wal(&amp;self) {
        match OpenOptions::new().read(true).write(true).open(&amp;self.wal) {
            Ok(f) =&gt; f.sync_data().expect(&quot;fsync of the WAL failed&quot;),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound =&gt; {}
            Err(e) =&gt; panic!(&quot;cannot open the WAL: {e}&quot;),
        }
    }

    /// One sync at a time; waiters that arrive during a sync are released by the next one.
    /// Commits nobody waited for are synced after IDLE_SYNC_DELAY.
    fn run_syncer(&amp;self) {
        loop {
            let target = {
                let mut st = self.st.lock().unwrap();
                let mut idle_since: Option&lt;Instant&gt; = None;
                loop {
                    if st.stop {
                        return;
                    }
                    if st.wanted &gt; st.synced {
                        break st.committed;
                    }
                    if st.committed &gt; st.synced {
                        let since = *idle_since.get_or_insert_with(Instant::now);
                        let left = IDLE_SYNC_DELAY.saturating_sub(since.elapsed());
                        if left.is_zero() {
                            break st.committed;
                        }
                        st = self.cv.wait_timeout(st, left).unwrap().0;
                    } else {
                        idle_since = None;
                        st = self.cv.wait(st).unwrap();
                    }
                }
            };
            // The fsync starts after `target` was read, so it covers commits 1..=target.
            self.fsync_wal();
            let mut st = self.st.lock().unwrap();
            st.synced = st.synced.max(target);
            st.syncs += 1;
            self.cv.notify_all();
        }</code></pre></div>
<figcaption>左: 書き込み役は、たまった論理トランザクションをまとめて 1 回コミットする。FULL ではこの commit() が WAL の fsync まで待つ。右: group fsync。外に見せる側は wait_seq で「自分のコミット番号まで fsync 済み」になるのを待ち、fsync の役は 1 回の fsync でその時点までの全コミットを保証する</figcaption>
</figure>

左は書き込み役のスレッドです（Obelisk の `sqlite_dao.rs` と同じ形）。呼び出し側は論理的なトランザクションをチャンネルに送り、書き込み役は 1 つ目を受け取ったら、たまっている残りも `try_recv` で全部取り出して（commit 方式ではしない）、1 つの `BEGIN IMMEDIATE` 〜 `COMMIT` にまとめます。FULL では `commit()` が WAL の fsync を終えてから戻るので、まとめた全員がそこでディスクを待ちます。

右は group fsync です（Obelisk の `durability.rs` を、tokio の非同期からスレッドと条件変数に置き換えたもの）。NORMAL の `commit()` はディスクを待たずに戻り、書き込み役はコミットに通し番号を振るだけです。外に見せる直前の呼び出し側だけが `wait_seq(番号)` で待ちます。fsync をする役は 1 つだけで、「いま欲しい人がいる」ときに **その時点の最新の番号** を読んでから WAL を fsync し、終わったらその番号まで全員を起こします。fsync の最中に来た人は、次の 1 回でまとめて起こされます。だれも待っていないコミットは 1 秒後に同期します。

## ワークロード: 500 並列のファンアウト

<!-- fig:sqlite-group-fsync-fig-workload.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-workload.svg" alt="1回の実行の流れ"><figcaption>1 回の実行の 5 段階。青が外に見せる点、赤が順番待ちの列</figcaption></figure>
<!-- /fig -->

1 回の実行は、新しいデータベースを作るところから始まります。

1. クライアントがワークフロー（親）を作る。作ったことをクライアントに返すので、ここは **外に見せる点**。ここから時計を動かす。
2. 親が 500 個の子（アクティビティ `fibo(1)`）を 1 つのトランザクションで登録する。
3. 100 本の作業スレッドが子を 1 つずつ取り、「実行中」にする書き込みをしてから、**実行する前に** そのコミットがディスクに載るのを待つ（外に見せる点）。`fibo(1)` を計算し、結果と、親あての応答を書く。
4. 親は応答が届くたびに、それを自分の履歴に 1 件ずつ記録する（主条件。記録しない条件も測る）。
5. 全部届いたら親を「完了」にし、クライアントが完了を問い合わせる（外に見せる点）。ここで時計を止める。

論理的なトランザクションは 1 回の実行で 1,503 個（記録しない条件では 1,003 個）です。100 本という作業スレッドの数、子を 1 つずつ「実行中」にすること、親の記録を 1 件ずつ順に行うことは、この実験で決めた **モデルの仮定** で、Obelisk の実際の動きと同じだとは確かめていません。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/sqlite-group-fsync-term-before.mp4" poster="../../media/sqlite-group-fsync-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/sqlite-group-fsync-term-after.mp4" poster="../../media/sqlite-group-fsync-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（Obelisk のソースの確認、ビルド、検算、commit と batch の計測、kill -9 の試験）、右が After（ビルド、group・nowait・batch の計測、kill -9 の試験、まとめの表）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する。計測の待ち時間は早送り</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 51 秒）。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいか（Obelisk のソースの該当行、検算の SANITY-OK、sequential の行の所要時間と fsync の回数、kill -9 の表の power-loss model の列、まとめの倍率）を重ねています。計測の待ち時間は早送りしています。

<video controls preload="metadata" src="../../media/sqlite-group-fsync-demo.mp4" poster="../../media/sqlite-group-fsync-demo.jpg" width="100%"></video>

## 検算: ワークロードとシムは正しく動いているか

<!-- fig:sqlite-group-fsync-fig-four-modes.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-four-modes.svg" alt="4つの方式と数え方"><figcaption>比べた 4 方式。fsync は差し替えたライブラリで数えて遅くした</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Obelisk のソース,検算">
<div class="compare-before"><pre><code>$ source env.sh &amp;&amp; grep -n -E &#x27;\[&quot;synchronous&quot;, &quot;FULL&quot;\]|IDLE_SYNC_DELAY: Duration|&quot;lock_inner&quot;|fn fsync_wal|file.sync_data&#x27; $OBELISK/crates/db-sqlite/src/*.rs
/work/cache/obelisk-0.43.0/crates/db-sqlite/src/durability.rs:34:const IDLE_SYNC_DELAY: Duration = Duration::from_secs(1);
/work/cache/obelisk-0.43.0/crates/db-sqlite/src/durability.rs:216:    pub(crate) async fn fsync_wal(&amp;self) -&gt; std::io::Result&lt;()&gt; {
/work/cache/obelisk-0.43.0/crates/db-sqlite/src/durability.rs:225:                Ok(file) =&gt; file.sync_data(),
/work/cache/obelisk-0.43.0/crates/db-sqlite/src/sqlite_dao.rs:104:    [&quot;synchronous&quot;, &quot;FULL&quot;],
/work/cache/obelisk-0.43.0/crates/db-sqlite/src/sqlite_dao.rs:5003:            &quot;lock_inner&quot;,</code></pre></div>
<div class="compare-after"><pre><code>$ python3 check.py results/check.json
/tmp filesystem: overlayfs
fdatasync of a 4 KiB append, delay    0 us: median 1.020 ms (min 0.443, p90 2.600)
fdatasync of a 4 KiB append, delay 2400 us: median 5.802 ms (min 2.888, p90 6.529)
commit  synchronous=2 parent_result=500 logical=1503 physical=1503 WAL fsyncs=1524 other=13
batch   synchronous=2 parent_result=500 logical=1503 physical=509 WAL fsyncs=520 other=8
group   synchronous=1 parent_result=500 logical=1503 physical=540 WAL fsyncs=22 other=8
nowait  synchronous=1 parent_result=500 logical=1503 physical=533 WAL fsyncs=7 other=8
SANITY-OK</code></pre></div>
<figcaption>左: 取ってきた Obelisk v0.43.0 のソースで、まねした箇所を確かめた（既定の synchronous = FULL、1 秒のアイドル同期、WAL を別の記述子で sync_data する関数、「実行中」にする書き込みが TxSync::Later であること）。右: 計測の前の検算。4 方式とも 500 子が完了し、synchronous と fsync の回数が想定どおりなら SANITY-OK</figcaption>
</figure>

計測の前に、4 つの方式を 1 回ずつ動かして確かめました。どの方式でも 500 個の子が全部完了して結果が 1、親の結果が 500 になり、論理的なトランザクションは 1,503 個。SQLite から読み戻した `synchronous` は FULL の方式で 2、NORMAL の方式で 1。commit 方式は物理コミットが 1,503 回で（まとめていない）、WAL の fsync が 1,524 回（1 コミット 1 回以上）。group 方式の WAL の fsync は 22 回でした。どれかが外れると `SANITY-FAIL` で止まるようにしてあります。

シムの遅延も確かめました。4 KiB を追記して `fdatasync` する時間の中央値は、そのままで **1.02 ms**、2.4 ms を足すと **5.80 ms** でした。足したのは 2.4 ms なのに 4.8 ms ほど増えているのは、シムの「2.4 ms 眠る」がこの VM では正確でないからです。2 回目の実験で 2.4 ms の sleep を 200 回測ると、実際には中央値 3.09 ms、10 回に 1 回は 6.04 ms 以上かかっていました（`history/run-2/sleep-accuracy.txt`）。fsync そのものの時間も揺れます（2 回目の実験では、そのままで 1.25 ms、+2.4 ms で 4.19 ms）。 以下、「+2.4 ms」の条件は「fsync 1 回が約 5.8 ms の遅いディスク」と読んでください。

## 結果の Before / After: 速さ

<!-- fig:sqlite-group-fsync-fig-speed.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-speed.svg" alt="速さの比較"><figcaption>親が 1 件ずつ記録する条件の所要時間（fsync +2.4 ms、対数）</figcaption></figure>
<!-- /fig -->

<!-- fig:sqlite-group-fsync-fig-why-chain.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-why-chain.svg" alt="差を生むのは順番待ち"><figcaption>親の記録の列があると数十倍、ないと 1.1〜1.3 倍</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/sqlite-group-fsync-chart-wall.svg" alt="500 並列ファンアウトの所要時間、4 方式、fsync 遅延なしとあり"><figcaption>主条件（親が応答を 1 件ずつ記録）。group は batch より、遅延なしで約 21 倍、+2.4 ms で約 31 倍速い。横軸は対数</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 bench.py results/bench-before-d2400.json --modes commit,batch --delay-us 2400
fsync delay 2400 us, 10 rounds (+1 warm-up), 500 children, 100 workers
join       mode         wall ms (median, min-max)  fan-out/s  fsyncs   WAL  commits
sequential commit        9129.8 (  8414.0 -   9250.6)         55    1537  1524     1503
sequential batch         3032.8 (  2342.9 -   3181.4)        165     526   518      506
none       commit        5903.7 (  5338.9 -   6180.9)         85    1031  1020     1003
none       batch          107.0 (    72.4 -    125.9)       4677      30    24       17
wrote bench-before-d2400.json in 200.9 s</code></pre></div>
<div class="compare-after"><pre><code>$ python3 bench.py results/bench-after-d2400.json --modes group,nowait,batch --delay-us 2400
fsync delay 2400 us, 10 rounds (+1 warm-up), 500 children, 100 workers
join       mode         wall ms (median, min-max)  fan-out/s  fsyncs   WAL  commits
sequential group          103.3 (    93.2 -    112.8)       4840      28    20      552
sequential nowait          72.9 (    60.8 -     81.7)       6860      15     7      525
sequential batch         3153.2 (  3075.9 -   3189.0)        159     526   518      507
none       group           81.4 (    67.8 -     88.0)       6142      21    15       74
none       nowait          14.4 (     6.6 -     16.7)      34738       9     3       31
none       batch          108.1 (    90.0 -    118.1)       4627      30    24       17
wrote bench-after-d2400.json in 43.2 s</code></pre></div>
<figcaption>fsync ごとに 2.4 ms を足した条件の計測の出力。左が Before 側（commit と batch）、右が After 側（group、対照の nowait、再測定の batch）。行の sequential が主条件、none が親の記録なし。fsyncs は 1 回の実行での fsync + fdatasync、WAL はそのうち WAL ファイルの分、commits は物理コミットの回数（いずれも中央値）</figcaption>
</figure>

主条件（親が応答を 1 件ずつ記録する）の中央値（10 回ずつ、方式を交互に実行）です。

| fsync | commit（FULL、1 書き込み 1 fsync） | batch（FULL、まとめ書き） | group（NORMAL + group fsync） | nowait（NORMAL、待たない） |
|---|---|---|---|---|
| そのまま | 2,715.7 ms（2,610.3〜2,930.8） | 951.8 ms（870.6〜1,040.9） | **45.7 ms**（34.1〜63.4） | 29.4 ms（24.6〜41.4） |
| +2.4 ms | 9,129.8 ms（8,414.0〜9,250.6） | 3,153.2 ms（3,075.9〜3,189.0） | **103.3 ms**（93.2〜112.8） | 72.9 ms（60.8〜81.7） |

1 秒あたりに終わる子の数（記事の指標）にすると、+2.4 ms の条件で batch は 159、group は 4,840 です。batch ÷ group は、fsync そのままで **20.8 倍**、+2.4 ms で **30.5 倍** でした。group は、だれも待たない nowait と比べても 1.4〜1.6 倍遅いだけです（2 回目の実験では 1.6〜1.7 倍）。

batch がこれほど遅いのは、親の記録が「前が終わらないと次を出せない」列だからです。FULL では親の記録 1 件ごとに、それを含むまとめ書きの fsync を待つので、500 件の記録に 500 回分の fsync の時間がそのまま積み上がります（batch の物理コミットは 507 回、fsync は 526 回）。group では親の記録はディスクを待たないので、この列が CPU の速さで進みます。

<figure class="diagram"><img src="../../media/sqlite-group-fsync-chart-wall-nojoin.svg" alt="親が応答を記録しない条件の所要時間"><figcaption>順番待ちの書き込みがない条件。batch でもまとめ書きが効き、group との差は 1.1〜1.3 倍しかない</figcaption></figure>

親が応答を記録しない条件では、話がまったく違います。子の書き込みは 100 本の作業スレッドから同時に来るので、FULL でも 1 回のまとめ書きに最大 100 個ほど入り、物理コミットは 16〜17 回で済みます。batch ÷ group は fsync そのままで **1.14 倍**（32.3 ms と 28.3 ms）、+2.4 ms で **1.33 倍**（108.1 ms と 81.4 ms）でした。

<figure class="diagram"><img src="../../media/sqlite-group-fsync-chart-ratio.svg" alt="batch に対して group が何倍速いか、4 条件"><figcaption>倍率は、fsync が重いほど大きく、順番待ちの書き込みがあるときに桁違いに大きい</figcaption></figure>

つまり、**改善の幅は fsync の重さで変わる**（どちらの条件でも +2.4 ms の方が倍率が大きい）が、それ以上に **「ディスクを待つ書き込みが順番に並んでいるか」で決まる**、というのがこの実験の答えです。記事の「4 倍以上」は、この 2 つの条件のあいだにあります。本物の Obelisk のワークフローが、この実験の 2 つの極端のどちらにどれだけ近いかは、Obelisk を動かしていないので分かりません。

## 結果の Before / After: fsync の回数

<!-- fig:sqlite-group-fsync-fig-fsync-count.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-fsync-count.svg" alt="fsync の回数"><figcaption>group はコミット数が batch とほぼ同じでも、fsync は 28 回</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/sqlite-group-fsync-chart-fsyncs.svg" alt="1 回の実行での fsync と物理コミットの回数"><figcaption>group は物理コミットの数が batch とほぼ同じ（約 550 回）でも、fsync は 28 回。fsync をコミットから切り離したのが効いている</figcaption></figure>

主条件・+2.4 ms での 1 回の実行あたりの fsync / fdatasync の回数（中央値）は、commit が 1,537 回、batch が 526 回、group が 28 回、nowait が 15 回でした。group の 28 回のうち 13 回が group fsync の役が呼んだもので、残りは起動と終了のときの同期と、SQLite が自動のチェックポイント（WAL を本体へ反映する処理）のときに行う同期です。物理コミットの回数は、batch が 507 回、group が 552 回と、ほぼ同じです。違いは、コミットのたびに fsync するかどうかだけです。

## 結果の Before / After: kill -9 しても、外に見せたものは残るか

<!-- fig:sqlite-group-fsync-fig-crash-result.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-crash-result.svg" alt="強制終了と電源断"><figcaption>kill -9 ではどれも失わず、電源断モデルでは nowait だけ全部失う</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/sqlite-group-fsync-chart-crash.svg" alt="kill -9 後に、外に見せた記録がデータベースに残っているか"><figcaption>プロセスを強制終了しても、どの方式も何も失わない。電源断のモデルでは、待たない nowait だけが外に見せた記録を全部失った</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 crash.py results/crash-before.json --modes commit,batch --trials 5 --seed 29
SIGKILL at 20-80% of the run, fsync delay 2400 us, 5 trials per mode
mode     trial  acks   process crash: lost   power-loss model: lost   events kept (proc/power)
commit       0   402                     0                        0          1309 / 1308     
commit       1   301                     0                        0          1098 / 1097     
commit       2   501                     0                        0          1531 / 1531     
commit       3   301                     0                        0          1073 / 1072     
commit       4   416                     0                        0          1325 / 1324     
batch        0   501                     0                        0          1695 / 1694     
batch        1   501                     0                        0          1720 / 1719     
batch        2   501                     0                        0          1887 / 1887     
batch        3   501                     0                        0          1635 / 1634     
batch        4   501                     0                        0          1728 / 1727     
TOTAL commit: 1921 acks; lost after process crash 0, after modeled power loss 0; integrity_check ok: True
TOTAL batch: 2505 acks; lost after process crash 0, after modeled power loss 0; integrity_check ok: True
wrote crash-before.json</code></pre></div>
<div class="compare-after"><pre><code>$ python3 crash.py results/crash-after.json --modes group,nowait --trials 5 --seed 29
SIGKILL at 20-80% of the run, fsync delay 2400 us, 5 trials per mode
mode     trial  acks   process crash: lost   power-loss model: lost   events kept (proc/power)
group        0   424                     0                        0          1648 / 1479     
group        1   383                     0                        0          1614 / 1376     
group        2   501                     0                        0          2003 / 1613     
group        3   301                     0                        0          1398 / 1137     
group        4   430                     0                        0          1744 / 1537     
nowait       0   501                     0                      501          1838 / 0        
nowait       1   501                     0                      501          1784 / 0        
nowait       2   502                     0                      502          2003 / 0        
nowait       3   501                     0                      501          1617 / 0        
nowait       4   501                     0                      501          1842 / 0        
TOTAL group: 2039 acks; lost after process crash 0, after modeled power loss 0; integrity_check ok: True
TOTAL nowait: 2506 acks; lost after process crash 0, after modeled power loss 2506; integrity_check ok: True
wrote crash-after.json</code></pre></div>
<figcaption>kill -9 の試験の出力。acks は外に見せた記録の数、process crash は死んだプロセスが残したままのファイル、power-loss model は WAL を最後の fsync まで切り詰めたもの。events kept はデータベースに残ったイベントの数（そのまま / 切り詰め後）</figcaption>
</figure>

各方式 5 回ずつ、fsync +2.4 ms・主条件で、実行の途中（20〜80 % のランダムな時点）に `SIGKILL` を送りました。外に見せた点を通るたびに、プログラムはデータベースとは別のファイルに 1 行（ack）を書きます。これが「外の世界がもう見たもの」の記録です。その後、残ったファイルを 2 通りに開き直して、ack の状態がデータベースにあるかを数えました。

- **プロセスの強制終了（実測）**: 死んだプロセスが残したままのファイル。commit 1,921 件、batch 2,505 件、group 2,039 件、nowait 2,506 件の ack のうち、失われたものは **どの方式も 0 件** でした。プロセスが死んでも、書いた内容は OS のページキャッシュに残るからで、NORMAL でも FULL でも同じです。
- **電源断のモデル**: シムは、WAL の fsync が終わるたびに「その fsync を始めた時点の WAL の長さ」を記録しています。WAL を最後のその長さまで切り詰めてから開き直すと、「fsync が済んだ分だけ残った」状態になります（この試験では自動のチェックポイントを止め、WAL が伸びるだけになるようにしています）。結果は、commit・batch・group は **失われた ack が 0 件**、nowait は **2,506 件すべてを失いました**（データベースは壊れず、`integrity_check` は全部 ok）。
- group では、電源断のモデルで、外に見せていないイベントが 5 回の合計で 1,265 件巻き戻りました（親の記録や子の結果など）。記事のとおり「消えてよいのは、外に見せていないコミットだけ」で、それはワークフローのリプレイで作り直される前提です。この実験のプログラムはリプレイまではしていません。

## 計測の方法と、数字が示すこと・示さないこと

- **測り方**: 1 回の実行ごとに新しいプロセスと新しいデータベースを使い、最初の「外に見せる点」から最後の「外に見せる点」までの時間を測りました（記事の「最初のイベントから最後のイベントまで」に相当）。プロセスの起動とスキーマの作成は含みません。
- **回数とばらつき**: 1 周をウォームアップとして捨て、続く 10 周を記録しました。1 周の中で方式と条件を 1 回ずつ、毎周順番をずらして交互に実行しています。表のかっこ内は最小〜最大です。
- **対照**: batch は Before 側と After 側の両方で測りました。中央値は 952.7 と 951.8 ms（そのまま）、3,032.8 と 3,153.2 ms（+2.4 ms）で、差は 0〜4 % でした。group との比は、同じ After 側で交互に測った batch で計算しています。もう 1 つの対照の nowait（待たない）は、group が待つことの代償の上限を示します。
- **実験の繰り返し**: 計測の手順全体を、録画した 1 回目とは別にもう 1 回通しました（`history/run-2/`、kill -9 の乱数の種だけ変更）。batch ÷ group は、主条件で 19.4 倍（そのまま）と 29.5 倍（+2.4 ms）、親の記録なしで 1.09 倍と 1.25 倍でした（1 回目は 20.8・30.5・1.14・1.33 倍）。kill -9 の結果も同じで、失われた ack は nowait の電源断のモデルの 2,421 件だけでした。
- **示すこと**: SQLite の WAL で、書き込みを 1 本のスレッドがまとめる作りのとき、「外に見せる直前だけ、共有の fsync を待つ」と、fsync の回数が数十分の 1 になり、ディスクを待つ書き込みが順番に並ぶワークロードでは何十倍も速くなる。並ばないワークロードでは、まとめ書きだけで差はほとんど縮まる。`kill -9` では、どの方式も外に見せたものを失わない。電源断を「最後の fsync までが残る」とみなすと、group は外に見せたものを失わず、待たない NORMAL は失う。
- **示さないこと**: Obelisk そのものの速さ（記事の「4 倍以上」を再現したわけではない）。WebAssembly の実行、Obelisk の実際のスケジューリング、子の登録や「実行中」にする処理のまとめ方は、この実験のモデルとは違う可能性があります。本物の電源断も試していません。ディスクが「書いた」と言いながら自分のキャッシュに持っているだけ、という嘘や、書き込みの順序の入れ替わりは、コンテナの中からは確かめられません。電源断のモデルは「fsync が済んだ分は残り、済んでいない分は全部消える」という、いちばん単純な仮定です。
- **環境の限り**: ext4 ではなく overlayfs + btrfs の上で、VM の仮想ディスクです。fsync そのままの 1 回（約 1 ms）は、本物の SSD や記事のノートパソコンとは違います。同じマシンでほかの実験のビルドなどが同時に動いていることがあり、計測は機械全体のロックで他の計測とは重ならないようにしていますが、ビルドとは重なり得ます。

## まとめ

<!-- fig:sqlite-group-fsync-fig-summary.svg -->
<figure class="diagram"><img src="../../media/sqlite-group-fsync-fig-summary.svg" alt="学びと限界"><figcaption>分かったことと、この実験では確かめていないこと</figcaption></figure>
<!-- /fig -->

- Obelisk 0.43 の group fsync を、v0.43.0 のソースを読んで Rust で小さく作り直し、500 並列のファンアウトで 4 つのコミット方式を比べた（Obelisk 本体は動かしていない）。
- 親が応答を 1 件ずつ記録する条件で、group fsync はまとめ書き（FULL）より **約 19〜21 倍（fsync そのまま）、約 29〜31 倍（fsync を 2.4 ms 遅くした条件）** 速く（2 回の実験の範囲）、だれも待たない NORMAL と比べても 1.4〜1.7 倍遅いだけだった（2 回の実験の範囲）。fsync は 1 回の実行で 526 回から 28 回に減った。
- 順番待ちの書き込みがない条件では、差は **1.1〜1.3 倍** しかなかった（1.09〜1.33 倍）。改善は fsync の重さで大きくなるが、それ以上に「ディスクを待つ書き込みが順番に並ぶか」で決まる。
- `kill -9` では、どの方式も外に見せたものを 1 件も失わなかった。WAL を最後の fsync まで切り詰める電源断のモデルでは、group は外に見せたものを失わず、待たない NORMAL は全部失った。本物の電源断とディスクのキャッシュは確かめていない。

## 再現方法

```sh
uv run digest term sqlite-group-fsync   # 取得（crates と Obelisk v0.43.0、コミット照合）→ ビルド・検算・計測・kill -9 試験（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/sqlite-group-fsync/run.json                       # 手順ごとの出力・終了コード・時間
cat sandbox/out/sqlite-group-fsync/results/summary.json           # 速度比・fsync 回数・対照・クラッシュ試験のまとめ
cat sandbox/out/sqlite-group-fsync/results/bench-after-d2400.json # group・nowait・batch を交互に測った生データ（d0 と before 側も同様）
cat sandbox/out/sqlite-group-fsync/results/crash-after.json       # kill -9 の各回の ack 数と、失われた数
cat sandbox/out/sqlite-group-fsync/results/check.json             # 検算と fdatasync の重さ
ls  sandbox/out/sqlite-group-fsync/history/                       # 2 回目の実験の結果
```

実験のコードは `experiments/sqlite-group-fsync/` にあります（`bench/src/main.rs` がワークロードと 4 つの方式、`shim/slowfsync.c` が fsync のシム、`crash.py` がクラッシュ試験）。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
