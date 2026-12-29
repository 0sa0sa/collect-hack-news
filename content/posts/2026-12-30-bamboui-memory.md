+++
title = "BamboUI の「アニメ中 40 MiB 未満」を GPU なしで測った: egui と同じ画面を lavapipe で比べる"
date = 2026-12-30
tags = ["cpp", "rust", "gui", "webgpu", "vulkan", "memory", "hands-on"]
summary = "C++20 の UI フレームワーク BamboUI は、ダッシュボード画面をアニメーションさせてもメモリ 40 MiB 未満だとうたう。GPU のないサンドボックスで BamboUI と Dawn をソースからビルドし、同じ画面を egui で書いたものと、ソフトウェア Vulkan（lavapipe）の上で 10 回ずつ動かして比べた。RSS は BamboUI が 171.05 MiB、egui が 124.55 MiB で、40 MiB は再現しなかった。一方 CPU は BamboUI が 37.75%、egui が 137.75% で、BamboUI が約 3.6 倍軽かった。"
video = "bamboui-memory-explainer.mp4"
poster = "bamboui-memory-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:bamboui-memory-fig-premise-frameworks.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-premise-frameworks.svg" alt="画面を関数で書く2つ"><figcaption>BamboUI と egui の作りの違い</figcaption></figure>
<!-- /fig -->

<!-- fig:bamboui-memory-fig-premise-gpu.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-premise-gpu.svg" alt="GPUなしで描く仕組み"><figcaption>GPUなしでの描画の道筋（lavapipe と Xvfb）</figcaption></figure>
<!-- /fig -->

この記事は、デスクトップアプリの UI フレームワークや GPU 描画を触ったことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**UI フレームワーク。** ボタンや文字、カードといった画面の部品を並べ、ウィンドウに描き、クリックやアニメーションを扱うための土台です。今回比べる 2 つはどちらも「画面を関数で書く」タイプです。**BamboUI** は C++20 で書かれ、関数が画面部品の木（Element の入れ子）を返します。**egui** は Rust のライブラリで、毎フレーム関数を呼んで「いまの画面」をその場で組み立てる「イミディエイトモード」と呼ばれる方式です。

**C++ と Rust はコンパイルする言語。** どちらも、先にコンパイラがソースコードを機械語の実行ファイルに変換してから動かします。C++ は CMake と Ninja というビルド道具でコンパイラ（今回は GCC と Clang）を呼び、Rust は `cargo build` が同じ役目をします。BamboUI は本体が `libbamboo.so` という共有ライブラリ（複数のプログラムが実行時に読み込む部品）になり、サンプルアプリはそれを読み込みます。egui は全部が 1 つの実行ファイルに入ります。

**GPU 描画と WebGPU・Dawn・Vulkan。** 最近の UI フレームワークは、画面のピクセルを GPU（画像処理用のチップ）に描かせます。GPU に命令する方法（API）は OS や機種ごとに違い、Linux では **Vulkan** が代表です。**WebGPU** はそれらの違いを包む共通の API で、Google の **Dawn** はその C++ 実装です。BamboUI は Dawn を通して Vulkan で描きます。egui（の標準の描画部品 eframe）は Rust の WebGPU 実装 **wgpu** を通して、同じく Vulkan で描けます。

**lavapipe（ソフトウェア Vulkan）と Xvfb。** 今回のサンドボックスには GPU も画面もありません。そこで、Mesa というオープンソースのグラフィックスドライバ集に入っている **lavapipe** を使いました。Vulkan の命令を受け取り、ピクセルを GPU ではなく CPU で計算するドライバです。中で LLVM（コンパイラの部品）を使い、描画用のプログラム（シェーダー）を CPU 向けの機械語に変換します。画面は **Xvfb** で用意しました。X Window System（Linux の画面表示の仕組み）のサーバーを、実際のディスプレイなしでメモリの中だけに作るものです。

**Vulkan ローダーと ICD。** Vulkan を使うアプリは、まず「ローダー」（`libvulkan.so`）を読み込み、ローダーがマシンに入っているドライバ（ICD と呼ぶ）を探して読み込みます。何も指定しないと、入っている ICD を全部読み込むことがあります。後で出てくるとおり、BamboUI の「40 MiB」はこの点と深く関係します。

**RSS と PSS。** **RSS**（Resident Set Size）は、そのプロセスが今まさに実メモリ上に持っているページの合計です。共有ライブラリのように他のプロセスと共有しているページも丸ごと数えます。**PSS**（Proportional Set Size）は、共有ページを共有しているプロセスの数で割って数えた値です。どちらも Linux の `/proc/<pid>/` から読めます。

**フレームとフレーム間隔。** アニメーションは、少しずつ違う絵（フレーム）を次々に出して作ります。1 秒に 60 枚なら 1 枚あたり 16.7 ミリ秒（ms）です。間隔がときどき大きく空くと、画面が引っかかって見えます。

## 何を試したか

<!-- fig:bamboui-memory-fig-site-claim.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-site-claim.svg" alt="サイトの主張と条件"><figcaption>サイトが示す RSS と、その測定条件</figcaption></figure>
<!-- /fig -->

2026-12-30 の Hacker News に載った [BamboUI: C++20 UI Framework](https://bamboui.art/)（[HN のスレッド](https://news.ycombinator.com/item?id=51109699)）は、C++20 で書かれたデスクトップ向けの UI フレームワークです。Apache-2.0 のオープンソースで、公式サイトから [GitHub のリポジトリ](https://github.com/Scrakk-Team/bamboui) にリンクされています。サイトはベンチマークの見出しとして「BamboUI keeps animated memory under 40 MiB」（アニメーション中のメモリは 40 MiB 未満）と書き、同じダッシュボード画面で BamboUI が RSS 39.6 MiB、egui が 139.0 MiB だったとしています。

リポジトリの比較文書を読むと、この数字は Intel の内蔵 GPU（HD Graphics 2500）を積んだデスクトップで測ったもので、BamboUI が「画面をつないでいる GPU のドライバだけを Vulkan ローダーに読ませる」変更を入れた後の値です。変更前の BamboUI は 132.5 MiB でした。文書自身が、差の大きな原因は「使わないドライバ（lavapipe の LLVM が約 45 MiB、NVIDIA のドライバが約 35 MiB）を読み込まないこと」だと説明しています。

そこで、次の問いを立てました。

- GPU のないマシン（CI のサーバーやコンテナ）では、どちらのアプリも lavapipe を読み込むしかない。そのとき BamboUI のアニメーション中のメモリはどうなるか。40 MiB 未満は保たれるか。
- 同じ条件で、egui と比べてメモリ・CPU・フレーム間隔はどう違うか。

比べた画面は BamboUI のリポジトリにある `examples/random_bench`（手を入れずにそのまま）です。乱数の種 `0x5EED1234` から作った 25 枚のカード（5×5）と、下の 32 本の棒グラフ、右上のフレーム番号が、60 Hz で動き続けます。egui 版は、サイトの比較に使われた egui 側のプログラムが公開されていないので、同じ種・同じ配置・同じ色で書き直しました（`experiments/bamboui-memory/egui_bench/`）。

| | Before: egui | After: BamboUI |
|---|---|---|
| 言語 | Rust | C++20 |
| 版 | eframe / egui 0.38.1（crates.io、Cargo.lock で固定） | コミット `e884c61`（2026-12-29） |
| 描画 | wgpu → Vulkan（Vulkan 以外は使わない設定） | Dawn（`5d74041`、ソースからビルド）→ Vulkan |
| 画面 | この実験のための移植（約 150 行） | リポジトリの `examples/random_bench` そのまま |

## なぜ選んだか

この日の候補の中で、数字の主張がはっきりしていて、手元で検証できる形をしていたからです。「40 MiB」は見出しに使われていますが、その数字が成り立つ条件（実 GPU があり、ドライバを絞り込めること）は比較文書を読まないと分かりません。GPU のない環境で同じ画面を動かせば、その条件が外れたときに何が残るかを直接見られます。HN のスレッドでも「GPU 描画は環境やグラフィックカードの違いで動かなくなりやすい」という指摘があり、ソフトウェア描画の上で動くかどうか自体も確かめる価値がありました。

指標はトリアージの案（RSS・フレーム時間・CPU・最初のフレームまでの時間）を引き継ぎ、次の 2 点を足しました。

- **RSS の内訳。** `/proc/<pid>/smaps` を対応するファイルごとに足し、lavapipe と LLVM のコード、lavapipe が「GPU のメモリ」として使う領域、アプリ本体のコード、それ以外に分けました。サイトの主張と違う数字が出たとき、どこが違うのかを示せるようにするためです。
- **対照。** BamboUI のドライバ絞り込みを環境変数 `BAMBOO_VULKAN_ICD=0` で切ったもの。GPU のないこの環境では絞り込みが働く余地がないので、変わらないはずです。

## 環境（サンドボックス）

- Docker のサンドボックス（このリポジトリの `sandbox/` のイメージ。Ubuntu 24.04、arm64）。CPU 2 個分・メモリ 2 GB に制限し、権限をすべて落とし（`--cap-drop=ALL`、`no-new-privileges`）、計測はネットワークを切って（`--network none`）実行しました。
- 画面: Xvfb 21.1.12（1280×800、24 bit）。描画: Mesa 25.2.8 の lavapipe（`mesa-vulkan-drivers 25.2.8-0ubuntu0.24.04.5`、署名つきの Ubuntu パッケージから取り出し、`VK_DRIVER_FILES` でこれだけを指定）、LLVM 20.1.2、Vulkan ローダー 1.3.275。
- ネットワークを使ったのは、ビルド用イメージへの Ubuntu パッケージの導入と、ソースの取得（コミットを指定した浅い git clone と、Cargo.lock に従った `cargo fetch`）だけです。ビルドはすべて `--network none` で、同じ 2 CPU / 2 GB の制限の下で行いました。
- BamboUI の CMake は、設定時に Dawn のビルド済みバイナリ（x86_64 用だけが配られている）や GLFW・FreeType・HarfBuzz・tree-sitter のソースをダウンロードしようとします。今回はそれらを先にコミット固定で取得しておき、ダウンロードを止める設定（`FETCHCONTENT_FULLY_DISCONNECTED=ON`）でビルドしました。Dawn は BamboUI が指定するリリースのコミット `5d740418` をソースからビルドしました（Vulkan と X11 だけ、約 11 分）。
- リポジトリに入っていたビルド済みのバイナリ（`third_party/glfw/lib/libglfw.so*`、`assets/fonts/bamboo_font_blob.o`）は使わないよう、ビルド前に消しました。Google Fonts を取りに行く機能は OpenSSL があるときだけ組み込まれるもので、今回は組み込まれていません。
- 取得したソースは git のチェックアウトで約 1.5 GB（Dawn の依存物の取得スクリプトが、今回使わない DirectX のシェーダーコンパイラなども取ってくるため）、Rust のクレートが 552 MB でした。

## コードの Before / After

<!-- fig:bamboui-memory-fig-code-diff.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-code-diff.svg" alt="更新のしかたの違い"><figcaption>フレームごとに更新される部分の違い</figcaption></figure>
<!-- /fig -->

どちらも「60 分の 1 秒ごとにフレーム番号を 1 つ進めて、画面を更新する」部分です。egui は再描画を予約し、次の呼び出しで画面全体を組み立て直します。BamboUI は、フレーム番号の `Signal`（値が変わったことを知らせる入れ物）を更新するだけで、それに結びつけた部品（フレーム番号の文字と 32 本の棒）だけが更新されます。コメントによれば、描き直すのも変わった範囲だけです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">if self.animate {
    self.frame += 1;
    ctx.request_repaint_after(Duration::from_secs_f64(1.0 / 60.0));
}</code></pre></div>
<div class="compare-after"><pre><code class="language-cpp">void arm_tick(Ui&amp; ui) {
    BenchState&amp; s = state();
    if (!s.animate || s.armed) return;
    s.armed = true;
    ui.schedule_after(1.0f / 60.0f, [&amp;ui]() {
        BenchState&amp; st = state();
        st.armed = false;
        st.frame += 1;
        if (st.legacy_rebuild) {
            ui.request_repaint();
        } else {
            // One shared Signal drives every live binding of this scene; the
            // host updates only the bound nodes and repaints their damage.
            st.tick.set(st.frame);
            arm_tick(ui);
        }
    });
}</code></pre></div>
<figcaption>Before: egui 版（この実験で書いたもの）の更新部分。After: BamboUI の examples/random_bench/view.cpp（Apache-2.0）の更新部分</figcaption>
</figure>

## ターミナルの Before / After

計測はターミナルから実行し、その様子を録画しました。各アプリを 1 回の慣らし運転のあと 10 回起動し、毎回 20 秒ずつ測っています。表の 1 行が 1 回の起動です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video muted playsinline controls src="../../media/bamboui-memory-term-before.mp4"></video></div>
<div class="compare-after"><video muted playsinline controls src="../../media/bamboui-memory-term-after.mp4"></video></div>
<figcaption>Before: egui 版を 10 回計測。After: BamboUI 版を 10 回、対照を 3 回、参考の作り直しモードを 3 回計測し、最後に並べる</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分 20 秒）。同じ録画に、いまどのコマンドを打ち、表のどの列を見ればよいかを重ねています（egui の CPU が 7 回目から上がるところ、BamboUI の RSS が 170 MiB 台に並ぶところ、最後の比較表など）。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/bamboui-memory-demo.mp4" poster="../../media/bamboui-memory-demo.jpg" width="100%"></video>

## 結果の Before / After

<!-- fig:bamboui-memory-fig-memory-result.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-memory-result.svg" alt="メモリの内訳"><figcaption>RSS の内訳と 40 MiB の線（10 回の中央値）</figcaption></figure>
<!-- /fig -->

<!-- fig:bamboui-memory-fig-cpu-result.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-cpu-result.svg" alt="CPUは逆の結果"><figcaption>lavapipe 上の CPU 使用率（中央値）</figcaption></figure>
<!-- /fig -->

まず、両方とも lavapipe の上で同じ画面を描けたことを、計測中の画面の取り込みで確かめました（文字のフォントは違います。BamboUI は Inter を内蔵し、egui は標準のフォントです）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><img src="../../media/bamboui-memory-screen-egui.png" alt="egui 版のダッシュボード画面"></div>
<div class="compare-after"><img src="../../media/bamboui-memory-screen-bamboui.png" alt="BamboUI 版のダッシュボード画面"></div>
<figcaption>計測 1 回目の終わりに X サーバーから取り込んだウィンドウ。Before: egui、After: BamboUI</figcaption>
</figure>

10 回の中央値と、かっこ内に最小〜最大を示します（`sandbox/out/bamboui-memory/results/compare.json`）。

| 指標 | Before: egui | After: BamboUI |
|---|---:|---:|
| RSS の最大値（MiB） | 124.55（123.5〜126） | 171.05（170.3〜171.9） |
| PSS（MiB） | 102.3（100.7〜103.2） | 149.45（148.8〜150.3） |
| 　うち lavapipe + LLVM のコード（MiB） | 63（63〜63） | 63.4（63.4〜63.4） |
| 　うち lavapipe の「GPU メモリ」memfd（MiB） | 12.8（12.8〜12.8） | 39.2（39.2〜39.2） |
| 　うちアプリ本体のコード（MiB） | 8.8（8.8〜8.8） | 14.2（14.2〜14.2） |
| 匿名メモリ RssAnon（MiB） | 40.45（39.3〜41.8） | 53.4（52.7〜54.3） |
| CPU 使用率（%、1 コア = 100） | 137.75（135.7〜195.4） | 37.75（36.7〜38.6） |
| 表示されたフレーム（枚/秒） | 53.35（48.9〜53.7） | 55.45（55.2〜55.6） |
| フレーム間隔の中央値（ms） | 18.43（18.33〜19.13） | 17.73（17.65〜17.83） |
| フレーム間隔の 99 パーセンタイル（ms） | 23.77（23.05〜54.34） | 24.38（24.11〜24.75） |
| 最初の描画関数まで（ms、アプリが出す値） | 36.6（23.8〜56） | 21.75（18.2〜29.7） |
| ウィンドウ表示まで（ms、外から測定） | 56.5（43.5〜80.9） | 91.45（85.2〜140.7） |
| スレッド数 | 35（35〜35） | 35（35〜35） |

<figure class="diagram"><img src="../../media/bamboui-memory-chart-memory.svg" alt="アニメーション中の RSS の内訳"><figcaption>RSS の内訳（10 回の中央値）。灰色の 2 本が lavapipe（ソフトウェア Vulkan）の分</figcaption></figure>

**メモリは、40 MiB 未満にならなかった。** BamboUI のアニメーション中の RSS は 171.05 MiB（10 回で 170.3〜171.9 MiB）で、サイトの 39.6 MiB の 4 倍以上でした。egui の 124.55 MiB よりも大きい値です。内訳を見ると、どちらにも lavapipe と LLVM のコードが約 63 MiB 入っています。これはサイトの文書が「BamboUI は読み込まずに済ませた」と書いている分そのものです。GPU のないこの環境ではほかに描く手段がないので、避けられません。

残りで目立つのは、lavapipe が「GPU のメモリ」として確保する領域（`/memfd:allocation`）です。BamboUI は 39.2 MiB、egui は 12.8 MiB でした。実際の GPU なら、テクスチャ（文字の画像などを置く場所）や描画用のバッファの多くはビデオメモリに置かれ、プロセスの RSS には（全部は）入りません。lavapipe ではそれが CPU 側のメモリにあるので、RSS に数えられます。BamboUI がどの用途にこれだけ確保しているのかは、今回は調べ切れていません。lavapipe のコードと memfd の分を引いても BamboUI には 68.5 MiB 残り、40 MiB を超えます。

**対照は動かなかった。** ドライバの絞り込みを切った BamboUI（`BAMBOO_VULKAN_ICD=0`、3 回）の RSS は 171.2 MiB で、通常の 171.05 MiB との差は +0.1% でした。この環境では lavapipe しか入っておらず、さらに BamboUI は利用者が `VK_DRIVER_FILES` を指定するとそれに従うので、絞り込みが働く余地がありません。サイトの数字の大きな部分は、この絞り込みが「使わないドライバ」を外せる環境でこそ効くものだ、ということです。

<figure class="diagram"><img src="../../media/bamboui-memory-chart-cpu.svg" alt="CPU 使用率とフレーム間隔"><figcaption>CPU 使用率・フレーム間隔・最初の描画までの時間（棒 = 10 回の中央値、線 = 最小〜最大）</figcaption></figure>

**CPU は、BamboUI が約 3.6 倍軽かった。** 同じ 60 Hz のアニメーションで、egui は CPU を 137.75%（1 コア = 100%）使い、BamboUI は 37.75% でした。サイトの比較（実 GPU）では、逆に egui のほうが約 2 倍軽い（14% 対 26%）と書かれていたので、向きが反対です。lavapipe ではピクセルの塗りそのものを CPU が行うので、「毎フレームどれだけの範囲を描き直すか」がそのまま CPU に出ます。egui は毎フレーム画面全体を組み立てて描くのに対し、BamboUI は上のコードのとおり、結びつけた部品だけを更新して変わった範囲を描き直すと説明しています。参考に、BamboUI を「毎 tick 木を作り直す」古い方式（`BENCH_LEGACY_REBUILD=1`、3 回）で動かすと、CPU は 64% でした。結びつけた部品だけを更新する通常の方式（37.75%）より約 1.7 倍重くなりましたが、それでも egui の半分以下です。残りの差は、描き直す範囲の広さや描画のしかたの違いによると考えられますが、今回はそこまで切り分けていません。

**フレームはどちらもほぼ同じ。** 画面に出たフレームは egui が毎秒 53.35 枚、BamboUI が 55.45 枚で、間隔の中央値は 18.43 ms と 17.73 ms でした。どちらも 60 Hz（16.7 ms）にわずかに届いていません。99 パーセンタイルの中央値は egui 23.77 ms、BamboUI 24.38 ms でほぼ同じですが、egui は回によるばらつきが大きく（23.05〜54.34 ms）、悪かった回では CPU も上がっていました（後述）。

**起動。** アプリが自分で出す「最初の描画関数に入るまで」の時間は、BamboUI 21.75 ms、egui 36.6 ms でした。一方、外から測った「ウィンドウが表示されるまで」は BamboUI 91.45 ms、egui 56.5 ms で、こちらは egui のほうが短くなりました。2 つの指標は測っている区間が違います。前者は各アプリが自分の画面組み立て関数に入った時刻、後者はウィンドウが X サーバーの上で表示状態になった時刻で、GPU（ここでは lavapipe）の準備がどちらに入るかはフレームワークの作りによって違います。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:bamboui-memory-fig-how-measured.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-how-measured.svg" alt="計測の手順"><figcaption>1回の計測の流れと測ったもの</figcaption></figure>
<!-- /fig -->

<!-- fig:bamboui-memory-fig-limits.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-limits.svg" alt="示さないこと"><figcaption>今回の数字が示すことと示さないこと</figcaption></figure>
<!-- /fig -->

**方法。** 1 つのアプリにつき、慣らし運転 1 回のあと 10 回、毎回新しいプロセスとして起動しました。ウィンドウが表示されてから 3 秒待ち、その後 20 秒間アニメーションを動かしたまま測りました。

- RSS の最大値: 0.25 秒ごとに `/proc/<pid>/status` の VmRSS を読み、最大値を取った
- PSS と内訳: 測定の終わりに `/proc/<pid>/smaps_rollup` と `/proc/<pid>/smaps` を読んだ
- CPU: 測定区間の `/proc/<pid>/stat` の utime + stime の増分（1 コア = 100%）
- フレーム: X サーバーの DAMAGE 拡張（ウィンドウの中身が変わると通知が来る）を使う小さな C のプログラム（`bench/frame_meter.c`）で、通知の時刻を記録した。アプリには手を入れず、外から同じ方法で測れる
- 表示までの時間: 同じプログラムで 1 ms ごとに X のウィンドウの一覧を見て、タイトルが一致するウィンドウが表示状態になった時刻

計測のスクリプトは、間違った測り方をしたら止まるようにしてあります。ウィンドウが見つからない、アプリが最初の描画の印を出さない、lavapipe の `libvulkan_lvp.so` が読み込まれていない（＝Vulkan 以外の経路で描いている）、フレームが毎秒 20〜75 枚の範囲にない、途中でアプリが落ちた、取り込んだ画面がほぼ単色、のどれかで失敗します。

**示すこと。** GPU のない Linux（Xvfb + lavapipe、2 CPU 分）で、このダッシュボード画面をアニメーションさせたときの、2 つのアプリの外から見たメモリ・CPU・フレーム間隔です。10 回の RSS のばらつきは、BamboUI で 170.3〜171.9 MiB、egui で 123.5〜126 MiB と小さく、メモリの大小関係ははっきりしています。

**示さないこと。**

- サイトの 39.6 MiB が実 GPU の上で正しいかどうかは確かめていません（GPU がないため）。今回分かったのは、その数字が「使わないドライバを読み込まない」ことを前提にしていて、ソフトウェア描画の環境には当てはまらないということです。
- egui 版はこの実験のために書いた移植で、サイトの比較に使われたプログラムそのものではありません。配置と色はそろえましたが、フォントや文字の太さの扱いは違います。
- CPU の比較は lavapipe の上の話です。ピクセルの塗りまで CPU がするので、「描き直す範囲の広さ」の差が大きく出ます。実 GPU では塗りは GPU がするので、差の出方は変わります（サイトの比較では逆に egui が軽い）。
- egui の 7〜10 回目は CPU が 163.3〜195.4%（2 CPU 分の上限に近い）に上がり、フレームも毎秒 49 枚前後に落ちて、フレーム間隔の 99 パーセンタイルも 39〜54 ms に悪化しました。1〜6 回目は 135.7〜138% で安定しています。同じ手順の最初の通し実行（数字は上書きしたので残っていません）でも、後半の回で同じように上がりました。BamboUI では起きていません。同じホストで動いていたほかのエージェントのビルド（計測の排他ロックの対象外）の影響か、egui や lavapipe の側の何かなのかは、切り分けられていません。中央値（137.75%）は前半の安定した回とほぼ同じです。
- コンテナの CPU 制限は「2 CPU 分の時間」で、コア数そのものは 15 個見えています。そのため lavapipe はどちらのアプリでも描画用のスレッドを 15 本ほど作ります（スレッド数はどちらも 35）。
- フレームの数え方は「画面の中身が変わった表示」だけを数えます。前と同じ絵を出した表示は数えません。
- 1 回の測定は 20 秒です（トリアージの案の 60 秒より短い。録画を含めた実行を 15 分以内に収めるため）。アイドル時（アニメーションなし）は測っていません。

## まとめ

<!-- fig:bamboui-memory-fig-summary.svg -->
<figure class="diagram"><img src="../../media/bamboui-memory-fig-summary.svg" alt="まとめ"><figcaption>環境によってメモリと CPU の順位が入れ替わる</figcaption></figure>
<!-- /fig -->

- BamboUI と Dawn は、GPU のない arm64 のサンドボックスでもソースからビルドでき、ソフトウェア Vulkan（lavapipe）の上で問題なく動きました。Dawn のビルドは 2 CPU 分で約 11 分でした。
- その環境では、BamboUI のアニメーション中の RSS は 171.05 MiB で、「40 MiB 未満」は成り立ちませんでした。egui（124.55 MiB）より大きい値です。どちらにも lavapipe と LLVM の約 63 MiB が乗り、BamboUI はさらに lavapipe の「GPU メモリ」を egui の約 3 倍使っていました。サイトの数字は、実 GPU があり、使わないドライバを読み込まずに済む環境での値として読むのがよさそうです。
- 一方 CPU は BamboUI が 37.75%、egui が 137.75% で、約 3.6 倍の差がありました。変わった部分だけを更新・描画する BamboUI の作りが、ピクセルの塗りまで CPU が受け持つソフトウェア描画では強く効く、という結果です。
- 「どのフレームワークが軽いか」は、測る環境（GPU の有無、入っているドライバ）で順位まで入れ替わります。ベンチマークの数字を見るときは、測った環境とセットで読む必要があります。

## 再現方法

リポジトリのルートで実行します（Docker が必要。arm64 の Linux イメージで試しました）。

```sh
# 1. ソースとクレートの取得（ネットワークあり、コミット固定）と、ネットワークなしでのビルド
bash experiments/bamboui-memory/prepare.sh
# 2. 計測と録画（ネットワークなし）
uv run digest term bamboui-memory
# 結果: sandbox/out/bamboui-memory/results/{egui,bamboui,bamboui-icd0,bamboui-rebuild,compare}.json
```

実験の一式は `experiments/bamboui-memory/` にあります（`build/` がビルド用のイメージとスクリプト、`egui_bench/` が egui 版、`bench/` が計測用のスクリプト）。

VOICEVOX:ずんだもん
