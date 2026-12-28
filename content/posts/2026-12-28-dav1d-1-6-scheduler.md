+++
title = "dav1d 1.6.0 の新しいスレッドスケジューラを 1〜8 スレッドで測る: 1.5.5 と交互に回して速度・切り替え回数・メモリを比べた"
date = 2026-12-28
tags = ["dav1d", "av1", "video", "c", "threads", "performance", "hands-on"]
summary = "AV1 デコーダー dav1d の 1.6.0 は、スレッドに仕事を配るスケジューラをほぼロックフリーに作り直した。記事の数字は 32〜64 スレッドの話だが、CPU 2 コア分の枠のサンドボックスで、1〜8 スレッドを 1.5.5 と交互に測った。自作の 1080p 動画で、1.6.0 は 1 スレッドで 3〜5 %、2 スレッドで 3〜7 %、枠より多い 4 スレッドで 8〜10 %、8 スレッドで 13〜16 % 速かった（3 回の実験の範囲）。8 スレッドではコンテキストスイッチが約 5 分の 1、ピークメモリは 8 ビットで 13〜14 %、10 ビットで 7〜8 % 減った。デコード結果は両方の版・全スレッド数で、エンコーダー自身の再構成画像と md5 まで一致した。"
video = "dav1d-1-6-scheduler-explainer.mp4"
poster = "dav1d-1-6-scheduler-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:dav1d-1-6-scheduler-fig-prereq-decoder.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-prereq-decoder.svg" alt="動画を縮めて戻す"><figcaption>エンコーダーで圧縮し、デコーダーで戻す。dav1d は C なので先にビルドする</figcaption></figure>
<!-- /fig -->

<!-- fig:dav1d-1-6-scheduler-fig-prereq-threads.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-prereq-threads.svg" alt="仕事を配るスケジューラ"><figcaption>タスクをスレッドに配るのがスケジューラ。一覧はロックかロックフリーで守る</figcaption></figure>
<!-- /fig -->

この記事は、動画の圧縮もスレッドも詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**AV1 とデコーダー。** 動画はそのままだと大きすぎるので、**エンコーダー**（符号化器）で圧縮して保存・配信し、見るときに **デコーダー**（復号器）で元の画像の並びに戻します。AV1 は、Google や Netflix などが集まった団体 AOMedia が作った、使用料のかからない動画の圧縮方式です。YouTube や Netflix の配信、ブラウザー、スマートフォンで広く使われています。

**dav1d。** VideoLAN（VLC の開発元）が中心になって作っている、C とアセンブリで書かれた AV1 のデコーダーです。FFmpeg、VLC、Chrome や Firefox などのブラウザー、多くのスマートフォンが中で使っています。ライブラリ（libdav1d）と、ファイルをデコードするだけのコマンド（`dav1d`）があり、この記事ではコマンドの方を使います。

**ソースからビルドする。** dav1d は **コンパイル言語** の C で書かれているので、実行の前に C コンパイラ（gcc）でソースコードを機械語の実行ファイルに変換（ビルド）します。ビルドの段取りは meson（設定）と ninja（実際のコンパイルの実行役）という道具が受け持ちます。

**8 ビットと 10 ビット。** 画素の明るさや色を何段階で表すかです。8 ビットは 256 段階、10 ビットは 1,024 段階で、HDR の動画は 10 ビットを使います。10 ビットは 1 画素を 2 バイトで扱うので、デコードの計算もメモリも多くなります。

**fps。** 1 秒あたりに処理できるフレーム（画像 1 枚）の数です。この記事では「1 秒に何枚デコードできたか」を指します。30 fps の動画を 300 fps でデコードできれば、再生の 10 倍の速さです。

**スレッドと、仕事の配り方（スケジューラ）。** 1 つのプログラムの中で同時に動ける処理の流れを **スレッド** と呼びます。dav1d は 1.0 から、1 枚のフレームのデコードを小さな **タスク**（仕事の単位）に分け、スレッドの集まり（スレッドプール）が準備のできたタスクを次々に取っていく作りです。どのタスクをどのスレッドにいつ渡すかを決める部分を **スケジューラ** と呼びます。

**ロックと、ロックフリー。** 複数のスレッドが同じタスクの一覧を書き換えると壊れるので、普通は **ロック**（ミューテックス。一度に 1 スレッドしか入れない扉）をかけて順番に触ります。ロックを待つ間、スレッドは何もできません。**ロックフリー** は、CPU の不可分な命令（比較して入れ替える compare-and-swap など）を使って、扉なしで安全に一覧を書き換える書き方です。

**コンテキストスイッチ。** OS が CPU の上で動かすスレッドを入れ替えることです。スレッドが自分から眠る（ロックや仕事を待つ）ときの **自発的** な切り替えと、持ち時間が切れて OS に降ろされる **非自発的** な切り替えがあります。入れ替えのたびに少し時間がかかり、CPU のキャッシュも冷えるので、無駄な切り替えが多いほど遅くなります。

**ピークメモリ（最大 RSS）。** RSS はプロセスが実際に物理メモリに置いている量で、その最大値を測ります。

**md5。** データから 128 ビットの要約値（ハッシュ）を計算する方法です。2 つの出力の md5 が同じなら、中身が 1 ビットも違わないと見てよい（偶然の一致はまず起きない）ので、「デコード結果が同じか」の確認に使います。

## 何を試したか

<!-- fig:dav1d-1-6-scheduler-fig-what-tried.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-what-tried.svg" alt="発表の数字と、この実験"><figcaption>発表の大きな伸びは 64 スレッドの話。ここでは 1〜8 スレッドを測る</figcaption></figure>
<!-- /fig -->

dav1d 1.6.0「Concorde」が公開されました（[開発者による発表](https://jbkempf.com/blog/2026/dav1d-1.6.0/)、[Hacker News の議論](https://news.ycombinator.com/item?id=51071146)）。前の版は 1 か月足らず前の 1.5.5 です。発表の中心は、スケジューラの作り直しです。

- 1.5.5 までは、スレッドがタスクを 1 つ取るたびに、別のスレッドを 1 本起こしていた。起こされたスレッドはたいてい仕事を見つけられずにまた眠り、スレッドどうしが同じロックを取り合う。発表では「4 スレッドなら害はないが、64 スレッドでは高くつく」。
- 1.6.0 では、仕事があるときだけスレッドを起こし、待っているタスクはロックフリーのスタックに置き、フレームごとのミューテックスをなくした。64 スレッドでコンテキストスイッチは 20 分の 1。
- 1080p の動画で、64 スレッドでは約 1,500 fps → 約 2,120 fps（約 40 % 速い）、32 スレッドで約 12 %、**4〜8 スレッドでは 2〜3 %** 速い。
- フレームをまたいで残すブロックの情報を詰めて保存し、フレーム並列のときのピークメモリが 1080p で 6〜17 % 減った。

試したことは 3 つです。

1. **少ないスレッド数でも速くなるか。** 自分で作った 1080p の AV1 動画（8 ビットと 10 ビット）を、1.5.5 と 1.6.0 の `dav1d` コマンドで、1・2・4・8 スレッドでデコードして fps を比べる。
2. **速さの理由として発表が挙げるものが、こちらでも見えるか。** 1 回のデコードで起きたコンテキストスイッチの回数と、ピークメモリ。
3. **出力は変わらないか。** 両方の版、全部のスレッド数で、デコードした画像の md5 を比べる。

発表の 32〜64 スレッドの数字は、このサンドボックスに CPU が 2 コア分しか割り当てられていないので試していません（後で詳しく書きます）。

## なぜ選んだか

<!-- fig:dav1d-1-6-scheduler-fig-fair-method.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-fair-method.svg" alt="公平に比べる工夫"><figcaption>交互に測り、同じもの同士の対照を置き、出力は再構成画像の md5 と照合</figcaption></figure>
<!-- /fig -->

dav1d は動画を見るたびにどこかで動いているくらい広く使われているので、「新しい版で速くなった」は多くの人に関係があります。発表の大きな数字（+40 %）は 64 スレッドの話で、ふつうのノートパソコンやスマートフォンとは条件が違います。では手元のような少ないスレッド数ではどうか、を自分で測れるのがこの題材の良いところです。しかも、両方の版を公式のリポジトリからソースでビルドでき、入力の動画も自分で作れるので、ネットワークを切った中で安全に試せます。

指標は、トリアージ（記事の選別）の段階の案を少し変えました。案では 1.5.5 と 1.6.0 を別々に測る予定でしたが、1 回目の実験で、同じ 1.5.5 でも測る時刻によって fps が最大 19 % 動くことが分かりました（同じマシンでほかの作業が動いているため）。そこで **2 つの版を 1 回ずつ交互に** デコードし、同じ時間帯の中で比べる方法に変えました。さらに、何も変えていないときにこの方法がどれだけの差を出すかを見るために、1.5.5 と **中身がまったく同じコピー** を同じように交互に測る **対照**（A/A テスト）を入れました。出力の確認も、2 つの版の md5 を比べるだけでなく、**エンコーダー自身が持っている再構成画像** の md5 と比べる形にしました。これなら両方の版が同じように間違っている場合も見つけられます。

## 環境（サンドボックス）

<!-- fig:dav1d-1-6-scheduler-fig-prereq-ctxsw-quota.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-prereq-ctxsw-quota.svg" alt="切り替えとCPUの枠"><figcaption>スレッドの入れ替えには小さな損がある。CPU 枠は 2 コア分で 4・8 は詰め込み</figcaption></figure>
<!-- /fig -->

- **隔離**: すべてこのブログの Docker サンドボックス（Ubuntu 24.04、一般ユーザー、権限をすべて外した状態、メモリ 2 GB）の中で動かしました。ホストの上では何も実行していません。マシンは Apple Silicon の Mac の上の Linux VM（aarch64、ARM の 64 ビット）です。
- **CPU の枠**: コンテナからは CPU が 15 個見えますが、`docker --cpus 2` で **CPU 時間が 2 コア分** に制限されています（どの CPU で動くかではなく、使える時間の上限）。このため **4 スレッドと 8 スレッドは、枠より多いスレッドを詰め込んだ状態** です。
- **ネットワーク**: ソースとビルド用の道具を取ってくる段階（`fetch.sh`）だけネットワークを使い、ビルド・動画の作成・検算・計測の手順はすべて `--network none`（ネットワークなし）で動かしました。
- **dav1d**: VideoLAN の公式リポジトリ（code.videolan.org/videolan/dav1d）のタグ 1.5.5（コミット 6c7bee68）と 1.6.0（コミット fea53428）。タグが指すコミットを照合してからビルドしました。meson の設定は両方同じです（release ビルド、静的ライブラリ、コマンドだけ、テストなし、gcc 13.3.0）。aarch64 なので、NEON（ARM の SIMD 命令）のアセンブリが使われます。
- **エンコーダー**: 動画を作るためだけに、AOMedia の公式リポジトリ（gitlab.com/AOMediaCodec/SVT-AV1）のタグ v4.3.0（コミット e3d63405）をソースからビルドしました。ffmpeg は使っていません。
- **ビルド用の道具**: イメージに meson・ninja・cmake が入っていないので、PyPI の meson 1.9.1、ninja 1.13.0、cmake 3.31.6 をハッシュ固定で入れました。
- **安全面**: 取ってきたものはすべてタグとコミットかハッシュで固定し、インストール時に外からコードを取ってくる手順（`curl | sh` など）はありません。入力の動画は自分のプログラムで作ったものだけで、外から取ってきた動画は使っていません。デコードの最中に外へ通信するものもありません。アカウント、API キー、GPU は使っていません。取ってきたソースと道具は、展開後のディスク上で合計 160 MB ほどです。

## 入力の動画を作る

<figure class="compare" data-labels="合成動画の作り方,1 回のデコードの測り方">
<div class="compare-before"><pre><code class="language-c">/* gen/synth.c（抜粋）: 輝度の 1 画素を決める部分 */
            for (int x = 0; x &lt; W; x++) {
                double v = 40 + 160 * fmod((x + y + 3.0 * t) / (W + H), 1.0);
                int bx = (x + t) &amp; 1023, by = (y + t / 2) &amp; 1023;               /* moves with the background */
                v += (double)(hash3(bx, by, 0) &amp; 15) - 7.5;                     /* static fine texture */
                if (y &gt;= 700 &amp;&amp; y &lt; 880)
                    v = 128 + 70 * sin(x * 0.045 + t * 0.35) * cos(y * 0.09 - t * 0.05);
                for (int d = 0; d &lt; 6; d++) {
                    double cx = disc[d][0] + 300 * sin(t * 0.02 * disc[d][3] + d);
                    double cy = disc[d][1] + 160 * cos(t * 0.03 * disc[d][3] + 2 * d);
                    double dx = x - cx, dy = y - cy;
                    if (dx * dx + dy * dy &lt; disc[d][2] * disc[d][2]) v = 60 + 30 * d + 20 * sin((dx + dy) * 0.05);
                }
                v += (double)(hash3(x, y, t + 1) % 5) - 2.0;                    /* per-frame noise */
                Y[(size_t)y * W + x] = clampd(v * s + (bd == 10 ? (double)(hash3(x, y, t + 7) &amp; 3) - 1.5 : 0), maxv);</code></pre></div>
<div class="compare-after"><pre><code class="language-python"># bench.py（抜粋）: 1 回のデコードを外から測る


def once(exe, t):
    t0 = time.perf_counter()
    p = subprocess.Popen([exe, &quot;-i&quot;, clip, &quot;--muxer&quot;, &quot;null&quot;, &quot;--threads&quot;, str(t)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = p.stderr.read().decode(errors=&quot;replace&quot;)
    _, status, ru = os.wait4(p.pid, 0)
    wall = time.perf_counter() - t0
    p.returncode = os.waitstatus_to_exitcode(status)
    done = re.findall(r&quot;Decoded (\d+)/(\d+) frames&quot;, err.replace(&quot;\r&quot;, &quot;\n&quot;))
    if p.returncode or not done or done[-1] != (str(frames), str(frames)):
        sys.exit(f&quot;BENCH FAIL: {exe} threads={t} exit {p.returncode}, progress {done[-1:]}&quot;)
    return {&quot;wall_s&quot;: round(wall, 4), &quot;fps&quot;: round(frames / wall, 2), &quot;vcsw&quot;: ru.ru_nvcsw, &quot;ivcsw&quot;: ru.ru_nivcsw,</code></pre></div>
<figcaption>左: 入力の動画は C のプログラム（gen/synth.c）で作った。斜めのグラデーション、動く 6 つの円、横に流れる波の帯、背景と一緒に動く細かい模様、毎フレーム変わる小さなノイズ。同じ引数なら毎回同じバイト列になる。右: 計測は dav1d を外から起動し、終了までの時間と、wait4() が返すコンテキストスイッチの回数・最大 RSS を記録する</figcaption>
</figure>

1920×1080、30 fps、240 フレーム（8 秒分）の動画を 8 ビットと 10 ビットで作り、SVT-AV1 で AV1 に圧縮しました（preset 8、CRF 32、キーフレームは 120 フレームごと）。ビットレートは 8 ビットが 4,763 kbit/s、10 ビットが 5,019 kbit/s で、配信の 1080p としてふつうの範囲です。圧縮するときにエンコーダー自身が持っている「デコーダーが復元するはずの画像」（再構成画像）も書き出させ、その md5 だけを残しました。

## ソースの Before / After: スレッドを起こす条件

<!-- fig:dav1d-1-6-scheduler-fig-wake-rule.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-wake-rule.svg" alt="スレッドを起こす条件"><figcaption>1.5.5 は毎回起こす。1.6.0 は仕事があり誰も起こされていないときだけ</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-c">/* dav1d 1.5.5  src/thread_task.c 678-691 行（BSD-2-Clause、VideoLAN and dav1d authors） */
/* タスクを 1 つ取り出したら、毎回ほかのスレッドを 1 本起こす */
    found:
        // remove t from list
        if (prev_t) prev_t-&gt;next = t-&gt;next;
        else f-&gt;task_thread.task_head = t-&gt;next;
        if (!t-&gt;next) f-&gt;task_thread.task_tail = prev_t;
        if (t-&gt;type &gt; DAV1D_TASK_TYPE_INIT_CDF &amp;&amp; !f-&gt;task_thread.task_head)
            ttd-&gt;cur++;
        t-&gt;next = NULL;
        // we don&#x27;t need to check cond_signaled here, since we found a task
        // after the last signal so we want to re-signal the next waiting thread
        // and again won&#x27;t need to signal after that
        atomic_store(&amp;ttd-&gt;cond_signaled, 1);
        pthread_cond_signal(&amp;ttd-&gt;cond);
        pthread_mutex_unlock(&amp;ttd-&gt;lock);</code></pre></div>
<div class="compare-after"><pre><code class="language-c">/* dav1d 1.6.0  src/thread_task.c 738-751 行と 546-554 行（同） */
/* 起こすのは「準備のできた仕事が残っていて、まだ誰も起こされていない」ときだけ */
    found:
        // remove t from list
        if (prev_t) prev_t-&gt;next = t-&gt;next;
        else f-&gt;task_thread.taskq = t-&gt;next;
        if (t-&gt;type &gt; DAV1D_TASK_TYPE_INIT_CDF &amp;&amp; !f-&gt;task_thread.taskq)
            ttd-&gt;cur++;
        t-&gt;next = NULL;
        // Only wake up another thread if there&#x27;s more work available and no
        // other thread is already in the process of being woken up (it will
        // in turn wake up the next one if needed). Waking up threads only for
        // them to go straight back to sleep is expensive and causes a lot of
        // lock contention. Since we always come back here after executing the
        // task, not waking anyone can&#x27;t cause tasks to get stuck in the queue.
        unlock_and_signal(c, ttd);

static void unlock_and_signal(const Dav1dContext *const c,
                              struct TaskThreadData *const ttd)
{
    const int signal = !atomic_load_explicit(&amp;ttd-&gt;cond_signaled, memory_order_relaxed) &amp;&amp;
                       has_ready_task(c, ttd);
    if (signal) atomic_store_explicit(&amp;ttd-&gt;cond_signaled, 1, memory_order_relaxed);
    pthread_mutex_unlock(&amp;ttd-&gt;lock);
    if (signal) pthread_cond_signal(&amp;ttd-&gt;cond);
}</code></pre></div>
<figcaption>左: 1.5.5 は、タスクを一覧から取り出すたびに pthread_cond_signal で次に待っているスレッドを起こす。右: 1.6.0 は unlock_and_signal で「準備のできたタスクがまだあり、ほかに起こされている途中のスレッドがいない」ときだけ起こす。コメントにあるとおり、起こしてもすぐ眠るだけのスレッドを作らないための変更</figcaption>
</figure>

発表にある変更のうち、いちばん分かりやすい 1 か所です。1.6.0 のコメントには「起こしてもすぐまた眠るだけのスレッドを起こすのは高くつき、ロックの取り合いを大量に生む」「タスクを実行したら必ずここに戻ってくるので、誰も起こさなくても一覧にタスクが取り残されることはない」と書かれています。待っているタスクを置く場所も、ロックの中で触る一覧から、compare-and-swap で積むロックフリーのスタック（`add_pending`）に変わっています。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/dav1d-1-6-scheduler-term-before.mp4" poster="../../media/dav1d-1-6-scheduler-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/dav1d-1-6-scheduler-term-after.mp4" poster="../../media/dav1d-1-6-scheduler-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（動画の作成、1.5.5 のビルド、検算、対照として 1.5.5 とそのコピーを交互に計測）、右が After（1.6.0 のビルド、両方の版の検算、1.6.0 と 1.5.5 を交互に計測、まとめの表）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 54 秒）。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいか（動画の作成、--help の有無、検算の SANITY-OK、対照の 1.5.5 と copy の行、交互の計測の 8 スレッドの行、まとめの表）を重ねています。計測の待ち時間は早送りしています。

<video controls preload="metadata" src="../../media/dav1d-1-6-scheduler-demo.mp4" poster="../../media/dav1d-1-6-scheduler-demo.jpg" width="100%"></video>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bash build-dav1d.sh 1.5.5
source: dav1d 1.5.5 @ 6c7bee685677fd997a431302be4fea8ea4017606
C compiler for the host machine: cc (gcc 13.3.0 &quot;cc (Ubuntu 13.3.0-6ubuntu2~24.04.2) 13.3.0&quot;)
Host machine cpu family: aarch64
Checking for function &quot;pthread_getaffinity_np&quot; with dependency threads: YES 
built: 1.5.5-0-g6c7bee6  (1036680 bytes)

$ source env.sh &amp;&amp; $D155 --help 2&gt;&amp;1 | head -n 2
/work/cache/d/build/1.5.5/tools/dav1d: unrecognized option &#x27;--help&#x27;
Usage: /work/cache/d/build/1.5.5/tools/dav1d [options]</code></pre></div>
<div class="compare-after"><pre><code>$ bash build-dav1d.sh 1.6.0
source: dav1d 1.6.0 @ fea5342874fecce9020b0580073962b1e4999b15
C compiler for the host machine: cc (gcc 13.3.0 &quot;cc (Ubuntu 13.3.0-6ubuntu2~24.04.2) 13.3.0&quot;)
Host machine cpu family: aarch64
Checking for function &quot;pthread_getaffinity_np&quot; with dependency threads: YES 
built: 1.6.0-0-gfea5342  (972240 bytes)

$ source env.sh &amp;&amp; $D160 --help 2&gt;&amp;1 | head -n 6
Usage: /work/cache/d/build/1.6.0/tools/dav1d [options]

Supported options:
 --input/-i $file:        input file
 --output/-o $file:       output file (%n, %w, or %h will be filled in for
                          per-frame files)</code></pre></div>
<figcaption>同じ設定でビルドした 2 つの版。発表にある小さな変更「8 年目にしてやっと --help が付いた」も確かめた。1.5.5 は --help を知らないオプションとして拒む（終了コードが 0 なのは、後ろの head の終了コードを見ているため）</figcaption>
</figure>

## 検算: デコード結果は変わらないか

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bash build-svt.sh &amp;&amp; bash make-clips.sh 240
source: SVT-AV1 v4.3.0 @ e3d63405f9ba8219913a7276c2c47d10e5d022fe
(cached build from an earlier run)
built: SVT-AV1 v4.3.0 (release)
synth-1080p-8bit.ivf: 240 frames, 4763 kbit/s, encode 36 s, encoder recon md5 82e6af7cf4bf
synth-1080p-10bit.ivf: 240 frames, 5019 kbit/s, encode 38 s, encoder recon md5 b55497e98a69

$ source env.sh &amp;&amp; python3 check.py 240 results/check-1.5.5.json 1.5.5=$D155
synth-1080p-8bit.ivf (C420jpeg) 1.5.5: 240/240 frames x threads [1, 2, 4, 8], md5 82e6af7cf4bf == encoder recon
synth-1080p-10bit.ivf (C420p10) 1.5.5: 240/240 frames x threads [1, 2, 4, 8], md5 b55497e98a69 == encoder recon
SANITY-OK</code></pre></div>
<div class="compare-after"><pre><code>$ source env.sh &amp;&amp; python3 check.py 240 results/check-both.json 1.5.5=$D155 1.6.0=$D160
synth-1080p-8bit.ivf (C420jpeg) 1.5.5: 240/240 frames x threads [1, 2, 4, 8], md5 82e6af7cf4bf == encoder recon
synth-1080p-8bit.ivf (C420jpeg) 1.6.0: 240/240 frames x threads [1, 2, 4, 8], md5 82e6af7cf4bf == encoder recon
synth-1080p-10bit.ivf (C420p10) 1.5.5: 240/240 frames x threads [1, 2, 4, 8], md5 b55497e98a69 == encoder recon
synth-1080p-10bit.ivf (C420p10) 1.6.0: 240/240 frames x threads [1, 2, 4, 8], md5 b55497e98a69 == encoder recon
SANITY-OK</code></pre></div>
<figcaption>左: 動画の作成と 1.5.5 の検算。右: 両方の版の検算。どの版・どのスレッド数でも 240/240 フレームをデコードし、出力の md5 がエンコーダーの再構成画像の md5 と一致した（8 ビット 82e6af7cf4bf…、10 ビット b55497e98a69…）</figcaption>
</figure>

検算の手順（`check.py`）は、次のどれかが外れると「SANITY FAIL」を出して止まります。

- 動画ファイルの頭（IVF ヘッダー）が AV1・1920×1080・240 フレームになっているか（違う動画を測っていないか）。
- デコードした最初のフレームの形式が、8 ビットなら `C420jpeg`、10 ビットなら `C420p10` か（ビット深度の取り違えがないか）。
- 1.5.5 と 1.6.0 のそれぞれで、1・2・4・8 スレッドのどれでも 240/240 フレームをデコードし、出力の md5 がエンコーダーの再構成画像の md5 と同じか。

3 回の実験すべてで、16 通り（2 版 × 2 本の動画 × 4 スレッド数）とも一致しました。スケジューラを作り直しても、出てくる画像は 1 ビットも変わっていません。

## 結果の Before / After: 速度

<!-- fig:dav1d-1-6-scheduler-fig-speed-result.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-speed-result.svg" alt="デコード速度"><figcaption>8 ビットの fps 中央値。1.6.0 は 8 スレッドで +14.3 % 速く、落ち込まない</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-chart-speed.svg" alt="デコード速度の棒グラフ。8 ビットでは 1.5.5 と 1.6.0 の中央値が 1 スレッドで 306 と 316、2 スレッドで 481 と 504、4 スレッドで 480 と 519、8 スレッドで 472 と 539 fps。10 ビットでは 240 と 251、373 と 396、389 と 424、372 と 425 fps"><figcaption>3 回目の実験の fps（中央値と最小〜最大、15 回ずつ交互）。1.6.0 の差は 8 ビットで +3.5 / +4.8 / +8.2 / +14.3 %、10 ビットで +4.5 / +6.1 / +9.0 / +14.3 %（1・2・4・8 スレッドの順）。1.5.5 は 8 スレッドで 4 スレッドより遅くなるが、1.6.0 は落ちない</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ source env.sh &amp;&amp; cp $D155 /tmp/dav1d-copy &amp;&amp; cmp $D155 /tmp/dav1d-copy &amp;&amp; python3 bench.py $CLIPS/synth-1080p-8bit.ivf 240 15 results/bench-aa-1.5.5-8bit.json 1.5.5=$D155 copy=/tmp/dav1d-copy
synth-1080p-8bit.ivf: 240 frames, 15 runs per point, median (min-max)
1.5.5 threads=1:  281.7 fps (238.5-292.1)  ctx-sw    241  peak RSS 33 MB
copy threads=1:  280.7 fps (242.5-291.7)  ctx-sw    238  peak RSS 33 MB
1.5.5 threads=2:  462.6 fps (406.1-480.8)  ctx-sw   2225  peak RSS 58 MB
copy threads=2:  466.6 fps (413.4-477.4)  ctx-sw   2258  peak RSS 58 MB
1.5.5 threads=4:  461.7 fps (447.9-474.4)  ctx-sw  13769  peak RSS 59 MB
copy threads=4:  460.5 fps (435.6-468.5)  ctx-sw  13624  peak RSS 59 MB
1.5.5 threads=8:  454.2 fps (414.1-473.5)  ctx-sw  22038  peak RSS 73 MB
copy threads=8:  450.3 fps (429.2-470.8)  ctx-sw  22070  peak RSS 73 MB
wrote bench-aa-1.5.5-8bit.json: 2 build(s) x 4 thread counts x 15 runs</code></pre></div>
<div class="compare-after"><pre><code>$ source env.sh &amp;&amp; python3 bench.py $CLIPS/synth-1080p-8bit.ivf 240 15 results/bench-pair-8bit.json 1.6.0=$D160 1.5.5=$D155
synth-1080p-8bit.ivf: 240 frames, 15 runs per point, median (min-max)
1.6.0 threads=1:  316.4 fps (294.6-320.2)  ctx-sw    242  peak RSS 33 MB
1.5.5 threads=1:  305.7 fps (285.0-309.3)  ctx-sw    244  peak RSS 33 MB
1.6.0 threads=2:  503.7 fps (442.6-513.5)  ctx-sw   1894  peak RSS 51 MB
1.5.5 threads=2:  480.6 fps (388.8-495.8)  ctx-sw   2231  peak RSS 58 MB
1.6.0 threads=4:  519.1 fps (498.0-541.4)  ctx-sw   6095  peak RSS 51 MB
1.5.5 threads=4:  480.0 fps (442.3-501.4)  ctx-sw  13920  peak RSS 59 MB
1.6.0 threads=8:  539.4 fps (509.9-553.4)  ctx-sw   4618  peak RSS 63 MB
1.5.5 threads=8:  471.8 fps (435.4-483.5)  ctx-sw  21128  peak RSS 73 MB
wrote bench-pair-8bit.json: 2 build(s) x 4 thread counts x 15 runs</code></pre></div>
<figcaption>8 ビットの動画。左: 対照として、1.5.5 と中身が同じコピー（cmp で同一を確認）を交互に測った。どのスレッド数でも差は 1 % 未満。右: 1.6.0 と 1.5.5 を交互に測った。2 スレッド以上で差が開き、8 スレッドでは 539.4 対 471.8 fps</figcaption>
</figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ source env.sh &amp;&amp; python3 bench.py $CLIPS/synth-1080p-10bit.ivf 240 15 results/bench-aa-1.5.5-10bit.json 1.5.5=$D155 copy=/tmp/dav1d-copy
synth-1080p-10bit.ivf: 240 frames, 15 runs per point, median (min-max)
1.5.5 threads=1:  237.3 fps (223.4-241.0)  ctx-sw    242  peak RSS 60 MB
copy threads=1:  236.5 fps (199.6-239.7)  ctx-sw    243  peak RSS 60 MB
1.5.5 threads=2:  368.3 fps (345.8-372.9)  ctx-sw   2649  peak RSS 102 MB
copy threads=2:  368.0 fps (352.0-372.7)  ctx-sw   2628  peak RSS 102 MB
1.5.5 threads=4:  377.8 fps (358.8-390.1)  ctx-sw  13583  peak RSS 102 MB
copy threads=4:  376.2 fps (364.1-385.0)  ctx-sw  13576  peak RSS 102 MB
1.5.5 threads=8:  354.6 fps (299.5-380.1)  ctx-sw  23201  peak RSS 127 MB
copy threads=8:  352.2 fps (300.6-375.7)  ctx-sw  23471  peak RSS 127 MB
wrote bench-aa-1.5.5-10bit.json: 2 build(s) x 4 thread counts x 15 runs</code></pre></div>
<div class="compare-after"><pre><code>$ source env.sh &amp;&amp; python3 bench.py $CLIPS/synth-1080p-10bit.ivf 240 15 results/bench-pair-10bit.json 1.6.0=$D160 1.5.5=$D155
synth-1080p-10bit.ivf: 240 frames, 15 runs per point, median (min-max)
1.6.0 threads=1:  251.1 fps (230.9-253.6)  ctx-sw    244  peak RSS 60 MB
1.5.5 threads=1:  240.2 fps (229.5-243.7)  ctx-sw    244  peak RSS 60 MB
1.6.0 threads=2:  396.1 fps (369.4-402.2)  ctx-sw   2228  peak RSS 95 MB
1.5.5 threads=2:  373.2 fps (355.0-378.5)  ctx-sw   2694  peak RSS 102 MB
1.6.0 threads=4:  424.3 fps (394.3-430.8)  ctx-sw   6100  peak RSS 95 MB
1.5.5 threads=4:  389.2 fps (352.1-405.7)  ctx-sw  13491  peak RSS 102 MB
1.6.0 threads=8:  425.1 fps (408.4-439.3)  ctx-sw   4595  peak RSS 117 MB
1.5.5 threads=8:  371.7 fps (346.4-386.0)  ctx-sw  23339  peak RSS 127 MB
wrote bench-pair-10bit.json: 2 build(s) x 4 thread counts x 15 runs</code></pre></div>
<figcaption>10 ビットの動画で同じ計測。左の対照は差が 1 % 未満、右は 8 スレッドで 425.1 対 371.7 fps</figcaption>
</figure>

<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-chart-runs.svg" alt="実験を 3 回通したときの、1.6.0 の 1.5.5 に対する速度差の点グラフ。8 ビットは 1 スレッドで +3.1〜+3.5 %、2 スレッドで +3.3〜+4.8 %、4 スレッドで +8.0〜+9.9 %、8 スレッドで +13.0〜+14.9 %。10 ビットは +3.6〜+4.7 %、+6.1〜+7.4 %、+8.8〜+9.3 %、+14.3〜+15.6 %。対照（1.5.5 とそのコピー）は −2.0〜+0.9 %"><figcaption>実験全体を 3 回通した結果（オレンジの点が 1 回分）。灰色は対照（1.5.5 とそのコピー、2 回目と 3 回目だけ）で、0 % の周り ±2 % に収まる。1.6.0 の差はどのスレッド数でも対照の幅より大きく、回をまたいでも順番が崩れない</figcaption></figure>

| スレッド数 | 8 ビット: 1.5.5 → 1.6.0（fps） | 差（3 回の範囲） | 10 ビット: 1.5.5 → 1.6.0（fps） | 差（3 回の範囲） |
|---|---|---|---|---|
| 1 | 305.7 → 316.4 | +3.5 %（+3.1〜+3.5） | 240.2 → 251.1 | +4.5 %（+3.6〜+4.7） |
| 2 | 480.6 → 503.7 | +4.8 %（+3.3〜+4.8） | 373.2 → 396.1 | +6.1 %（+6.1〜+7.4） |
| 4（枠より多い） | 480.0 → 519.1 | +8.2 %（+8.0〜+9.9） | 389.2 → 424.3 | +9.0 %（+8.8〜+9.3） |
| 8（枠より多い） | 471.8 → 539.4 | +14.3 %（+13.0〜+14.9） | 371.7 → 425.1 | +14.3 %（+14.3〜+15.6） |

fps は 3 回目の実験の中央値、差の括弧は 3 回の実験それぞれの中央値どうしの差の最小〜最大です。対照（1.5.5 とそのコピー）の差は −2.0〜+0.9 % でした。

読み方の注意が 2 つあります。

- **4 スレッドと 8 スレッドの差は、「コアが増えたときの伸び」ではありません。** CPU 時間は 2 コア分しかないので、4 本や 8 本のスレッドは CPU を待つ時間が長くなります。1.5.5 はその待っているスレッドを毎回起こしては眠らせるので、スレッドを増やすほど遅くなります（8 ビットで 4 スレッド 480.0 → 8 スレッド 471.8 fps）。1.6.0 は増やしても落ちません（519.1 → 539.4 fps）。ここで見えているのは「必要以上のスレッドを渡したときにどれだけ損をするか」の差です。発表の「4〜8 スレッドで 2〜3 %」は 4〜8 個の本物のコアでの数字なので、条件が違います。
- **1 スレッドの +3〜5 % は、スケジューラのおかげではありません。** 1 スレッドでは起こす相手がいないからです。1.6.0 にはほかにも C の変更や、ARM64 向けの変更（使われていないフレームで CDEF やループフィルタを丸ごと飛ばす、など）が入っているので、そのどれかが効いていると考えられますが、どれなのかは切り分けていません。

## 結果の Before / After: コンテキストスイッチとメモリ

<!-- fig:dav1d-1-6-scheduler-fig-ctxsw-memory.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-ctxsw-memory.svg" alt="切り替え回数とメモリ"><figcaption>8 スレッドの切り替えは約 5 分の 1。ピークメモリも 2 スレッド以上で減った</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-chart-csw.svg" alt="1 回のデコードで起きたコンテキストスイッチの回数の棒グラフ。8 ビットでは 1.5.5 と 1.6.0 が 1 スレッドで 244 と 242、2 スレッドで 2,231 と 1,894、4 スレッドで 13,920 と 6,095、8 スレッドで 21,128 と 4,618 回。10 ビットもほぼ同じ形で、8 スレッドで 23,339 と 4,595 回"><figcaption>1 回のデコード（240 フレーム）で起きたコンテキストスイッチ。1.5.5 はスレッドを増やすほど急に増える（8 ビットで 2 スレッド 2,231 回 → 8 スレッド 21,128 回）。1.6.0 は 8 スレッドでも 4,618 回で、1.5.5 の約 5 分の 1</figcaption></figure>

<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-chart-rss.svg" alt="ピークメモリの棒グラフ。8 ビットでは 1.5.5 と 1.6.0 が 1 スレッドで 33 と 33、2 スレッドで 58 と 51、4 スレッドで 59 と 51、8 スレッドで 73 と 63 MB。10 ビットでは 60 と 60、102 と 95、102 と 95、127 と 117 MB"><figcaption>ピークメモリ（プロセス全体の最大 RSS）。2 スレッド以上で、8 ビットは 12.7〜14.1 %、10 ビットは 7.0〜8.0 % 減った。1 スレッドでは変わらない</figcaption></figure>

<figure class="compare" data-labels="まとめの表,—">
<div class="compare-before"><pre><code>$ python3 summarize.py results /tmp/ws-before/results results/summary.json
clip   thr  1.5.5 fps  1.6.0 fps   speed   ctx-sw 1.5.5→1.6.0      RSS MB    A/A
8bit     1      305.7      316.4   +3.5%       244 → 242        33→33    -0.3%
8bit     2      480.6      503.7   +4.8%      2231 → 1894       58→51    +0.9%
8bit     4      480.0      519.1   +8.2%     13920 → 6095       59→51    -0.3%
8bit     8      471.8      539.4  +14.3%     21128 → 4618       73→63    -0.9%
10bit    1      240.2      251.1   +4.5%       244 → 244        60→60    -0.3%
10bit    2      373.2      396.1   +6.1%      2694 → 2228      102→95    -0.1%
10bit    4      389.2      424.3   +9.0%     13491 → 6100      102→95    -0.4%
10bit    8      371.7      425.1  +14.3%     23339 → 4595      127→117   -0.7%
SUMMARY written: summary.json (speed = 1.6.0 vs 1.5.5 median fps; A/A = copy of 1.5.5 vs 1.5.5)</code></pre></div>
<div class="compare-after"><pre><code>speed  = 1.6.0 の中央値 fps ÷ 1.5.5 の中央値 fps − 1
ctx-sw = 1 回のデコードのコンテキストスイッチ（自発的 + 非自発的）の中央値
RSS MB = 最大 RSS の中央値
A/A    = 1.5.5 のコピー ÷ 1.5.5 − 1（Before 側の対照。何も変えていないので 0 に近いはず）</code></pre></div>
<figcaption>3 回目の実験のまとめ（summarize.py の出力）と、列の意味</figcaption>
</figure>

- **コンテキストスイッチ**: 8 スレッドで 1.5.5 の 4.6〜5.1 分の 1、4 スレッドで 2.2〜2.3 分の 1、2 スレッドで 1.15〜1.23 分の 1 でした（3 回の範囲）。スレッドが多いほど差が開くのは、発表の「64 スレッドで 20 分の 1」と同じ向きです。
- **メモリ**: 1080p で 8 ビットは約 13〜14 %、10 ビットは約 7〜8 % 減りました。発表の「フレーム並列のときに 1080p で 6〜17 %」の範囲に入っています。1 スレッドでは減らないのも、詰めて保存するようにしたブロックの情報が、フレームを並列にデコードするときに使う入れ物だから、という説明と合っています。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:dav1d-1-6-scheduler-fig-limits.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-limits.svg" alt="示すこと・示さないこと"><figcaption>4・8 スレッドの差は詰め込み時の損の差。大きなスレッド数は未確認</figcaption></figure>
<!-- /fig -->

- **測り方**: `dav1d -i 動画 --muxer null --threads N` を外から起動し、終了までの時間から fps（240 ÷ 秒）を出しました。`--muxer null` は画像をどこにも書き出さない指定なので、デコードだけの時間です（プロセスの起動を含みます）。コンテキストスイッチと最大 RSS は、子プロセスの終了を待つ `wait4()` が返す資源の使用量（rusage）から取りました。
- **回数とばらつき**: スレッド数ごとに、まず 1 回ずつ捨てて（ウォームアップ）、続く 15 回を記録しました。15 回の中では最小と最大が中央値から最大 20 % ほど離れる回があります（グラフの細い線）。中央値どうしの差は、3 回の実験で 1〜2 ポイントしか動きませんでした。
- **交互に測った理由**: 同じ 1.5.5 でも、Before 側と After 側では 2 スレッドの中央値が 462.6 と 480.6 fps で、4 % 違いました（3 回目の実験）。同じマシンでほかの作業（動画の書き出しなど）が動いていて、時間帯で速さが変わるからです。1 回目の実験では、別々に測った 1.5.5 どうしが最大 19 % ずれました。このため版の比較は、同じ時間帯に 1 回ずつ交互に測った組だけで行い、Before 側と After 側をまたいだ比較はしていません。
- **対照**: 1.5.5 と、それを `cp` したコピー（`cmp` でバイト単位の一致を確認）を同じ方法で交互に測ると、差は −2.0〜+0.9 % でした（2 回目と 3 回目）。1.6.0 の差は 1 スレッドの +3.1 % がいちばん小さく、この幅より外にあります。ただし 1 スレッドの差は対照の幅に近いので、「確実に速い」と言えるのは 2 スレッド以上（+3.3 % 以上）と考えるのが安全です。
- **示すこと**: このマシン（aarch64、2 コア分の枠）とこの 2 本の動画では、1.6.0 は 1.5.5 より速く、スレッドを枠より多く渡したときほど差が大きく、コンテキストスイッチとピークメモリが減り、出力は変わらない。
- **示さないこと**: 発表の 32〜64 スレッドの数字（約 +12 %、約 +40 %）は試していません。4・8 スレッドの数字は、本物の 4・8 コアでの速さではありません。動画は自作の 1 種類（8 ビットと 10 ビットで 1 本ずつ、同じエンコーダー設定）だけで、実写の映像、フィルムグレイン（粒子の合成。発表では x86 と ARM64 で大きく速くなった部分）、4K や 8K、タイル分割の多い動画は試していません。x86 のマシン（AVX2 など）も試していません。1 スレッドの速さの理由も切り分けていません。
- **試していないこと**: ライブラリとして組み込んだときの遅延、再生ソフトの中での体感、スマートフォンのような小さなコア（発表で 10 ビットが 11〜31 % 速くなったという Cortex-A53/A55）。

## まとめ

<!-- fig:dav1d-1-6-scheduler-fig-summary.svg -->
<figure class="diagram"><img src="../../media/dav1d-1-6-scheduler-fig-summary.svg" alt="まとめ"><figcaption>速く、切り替えが減り、出力は同じ。ただし 2 コア枠と自作動画での結果</figcaption></figure>
<!-- /fig -->

- dav1d 1.6.0 は、スレッドを起こすのを「準備のできた仕事があって、まだ誰も起こされていないとき」だけにした。CPU 2 コア分の枠で 1〜8 スレッドを 1.5.5 と交互に測ると、**2 スレッドで +3〜7 %、4 スレッドで +8〜10 %、8 スレッドで +13〜16 %** 速かった（8 ビットと 10 ビット、3 回の実験の範囲）。
- 1.5.5 はスレッドを増やすと遅くなる（8 スレッドで 4 スレッドより落ちる）が、1.6.0 は落ちなかった。8 スレッドのコンテキストスイッチは **約 5 分の 1**。
- ピークメモリは 2 スレッド以上で **8 ビット 13〜14 %、10 ビット 7〜8 %** 減った。発表の 1080p の 6〜17 % の範囲。
- 1 スレッドでも +3〜5 % 速かったが、これはスケジューラ以外の変更によるもので、どれかは分けていない。
- デコード結果は、両方の版・全スレッド数で、エンコーダーの再構成画像と **md5 まで一致** した。
- 4・8 スレッドの差は「スレッドを枠より多く渡したときの損の差」で、本物のコアが増えたときの伸びではない。発表の 32〜64 スレッドの数字はこの環境では確かめられない。

## 再現方法

```sh
uv run digest term dav1d-1-6-scheduler   # 取得（タグのコミット・wheel のハッシュ照合）→ ビルド・動画作成・検算・計測（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/dav1d-1-6-scheduler/run.json                          # 手順ごとの出力・終了コード・時間
cat sandbox/out/dav1d-1-6-scheduler/results/summary.json              # 速度比・コンテキストスイッチ・RSS・対照のまとめ
cat sandbox/out/dav1d-1-6-scheduler/results/bench-pair-8bit.json      # 1.6.0 と 1.5.5 を交互に測った 15 回ずつの生データ（10bit も同様）
cat sandbox/out/dav1d-1-6-scheduler/results/bench-aa-1.5.5-8bit.json  # 対照（1.5.5 とそのコピー）
cat sandbox/out/dav1d-1-6-scheduler/results/check-both.json           # 検算の md5
ls  sandbox/out/dav1d-1-6-scheduler/history/                          # 3 回の実験それぞれの結果
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
