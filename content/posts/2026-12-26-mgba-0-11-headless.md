+++
title = "mGBA 0.11.0 の mgba-headless で、作者のテストスイートを Lua だけで最後まで回す: 0.10.5 と合格数・速さを比べた"
date = 2026-12-26
tags = ["mgba", "emulator", "gba", "lua", "testing", "cli", "hands-on"]
summary = "GBA エミュレーター mGBA の 0.11.0 に、画面なしでテストや自動化を回す mgba-headless が入った。作者が公開している GBA のテストスイートは、ボタンを押して進める対話式の ROM だ。0.10.5 付属の mgba-rom-test ではボタンを押せず、140 行の C を書いて回した。0.11.0 では mgba-headless に 54 行の Lua を渡すだけで同じことができ、結果は C と一致した。合格数は 6283/6998 から 6368/7002 に増え、個別のテストでは 86 件が FAIL から PASS になり、1 件が PASS から FAIL になった。速さの差は測定のばらつきの範囲だった。"
video = "mgba-0-11-headless-explainer.mp4"
poster = "mgba-0-11-headless-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:mgba-0-11-headless-fig-what-is-emulator.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-what-is-emulator.svg" alt="エミュレーターとは"><figcaption>エミュレーターは実機の動きをソフトで再現し、テスト ROM で正確さを測る</figcaption></figure>
<!-- /fig -->

<!-- fig:mgba-0-11-headless-fig-interactive-suite.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-interactive-suite.svg" alt="ボタンで進むテスト"><figcaption>テスト ROM は A・B・下のボタン操作を 13 回くり返して進める</figcaption></figure>
<!-- /fig -->

この記事は、エミュレーターもゲーム機のテスト ROM も触ったことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**GBA と mGBA。** GBA（ゲームボーイアドバンス）は 2001 年の任天堂の携帯ゲーム機で、CPU は ARM7TDMI（16.78 MHz）です。**エミュレーター** は、別の機械の CPU やメモリ、画面、タイマーなどの動きをソフトウェアで再現し、その機械用のプログラムをパソコンで動かすものです。mGBA は C で書かれたオープンソースの GBA エミュレーターで、作者が 2013 年から開発を続けています。

**ROM とテスト ROM。** GBA のカートリッジの中身（プログラムとデータ）を **ROM** と呼びます。普通はゲームですが、エミュレーターの正確さを調べるための **テスト ROM** もあります。実機と同じ結果になるかを決まった手順で確かめ、合格（PASS）か不合格（FAIL）かを数えるプログラムです。この記事で使うのは、mGBA の作者が公開している **GBA Test Suite**（github.com/mgba-emu/suite、MIT ライセンス）だけです。市販のゲームは一切使っていません。

**テストスイートの中身。** メモリの読み書き、命令の実行にかかる時間（サイクル数）、タイマー、DMA（CPU を通さずにメモリをまとめて転送する仕組み）、BIOS（本体に入っている小さなプログラム。割り算や逆正接などの関数を持つ）、シリアル通信（通信ケーブル用の回路）など、14 個の **スイート**（テストのまとまり）に約 7,000 個のテストが入っています。

**対話式であること。** このテスト ROM は人が操作する前提で作られています。起動するとスイートの一覧が出て、**A ボタン** で選んだスイートを実行し、結果（「合格数/総数」と、テストごとの PASS/FAIL）を画面に表示します。**B ボタン** で一覧に戻り、**下ボタン** で次のスイートに移ります。全部を見るには、これを 13 回繰り返す必要があります（14 個目の「video tests」は画面を目で見て比べる種類で、合格数を数えません）。

**ヘッドレス。** 画面（ウィンドウ）を開かずにプログラムを動かすことです。CI（変更のたびに自動でテストを回す仕組み）やサーバーでは画面がないので、エミュレーターでテスト ROM を自動で回すにはヘッドレスで動く道具が要ります。

**Lua とスクリプト。** Lua は小さなスクリプト言語で、プログラムに組み込んで利用者に処理を書かせる用途によく使われます。mGBA は 0.10 から Lua スクリプトを読み込めます。スクリプトからボタンを押したり、エミュレートしている GBA のメモリを読んだり、毎フレーム（GBA の画面 1 枚分、約 1/60 秒）ごとに処理を呼んでもらったりできます。

**ソースからビルドする。** mGBA も Lua も C で書かれた **コンパイル言語** のプログラムです。実行の前に、C コンパイラ（gcc）でソースコードを機械語の実行ファイルに変換（ビルド）します。テスト ROM も同じで、GBA の CPU 向けの C コンパイラ（devkitARM に入っている arm-none-eabi-gcc）でビルドして `suite.gba` という ROM ファイルを作ります。この記事では、どれも配布元のソースからサンドボックスの中でビルドしました。

**libmgba。** mGBA のエミュレーション本体はライブラリ（libmgba）として切り出されていて、自分で書いた C のプログラムから呼び出せます。0.11.0 より前は、テスト ROM をボタン操作込みで自動で回したければ、これを使って自分で C を書くのが確実な方法でした。

## 何を試したか

<!-- fig:mgba-0-11-headless-fig-build-and-script.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-build-and-script.svg" alt="ビルドとスクリプト"><figcaption>mGBA はビルドして作り、Lua スクリプトはそのまま mgba-headless に渡す</figcaption></figure>
<!-- /fig -->

mGBA の 0.11.0 が 2026 年 12 月 23 日に公開されました（[公式の発表](https://mgba.io/2026/12/23/mgba-0.11.0/)、[Lobsters の議論](https://lobste.rs/s/zofm3d/mgba_0_11_0)）。前の 0.10.0 から 4 年以上、変更は約 1,500 件です。発表の「開発者向け」の節に、**mgba-headless**（「テストや自動化などを回すための “ヘッドレス” フロントエンド」）が入っています。起動時に `--script` で Lua スクリプトを渡せます。

試したことは 3 つです。

1. **作者のテストスイートを、mgba-headless と Lua だけで最後まで回せるか。** 比較のために、0.11.0 より前（0.10 系の最終版 0.10.5）では同じことに何が必要だったかもやってみました。
2. **合格数は 0.10.5 と 0.11.0 でどう違うか。** スイートごとの合格数と、個別のテストのどれが変わったか。
3. **速さは変わるか。** 0.10.5 と 0.11.0、それに 0.11.0 の中での Lua と C の違い。



## なぜ選んだか

mgba-headless は発表の中では小さな項目ですが、「エミュレーターをテストの道具として使う」話なので、手元で数字を出して確かめられます。作者が公開している ROM なら出所とライセンスがはっきりしていて、市販ゲームを使わずに済みます。さらにこのテストスイートは、作者自身が mGBA の正確さを測るために作ったものなので、「4 年分の修正で合格数がどれだけ増えたか」も同じ物差しで測れます。

指標は、トリアージ（記事の選別）の段階の案から少し変えました。案にあった「メモリアクセスロガーの速度低下」は、ロガーが Qt 版（画面のある版）のメモリビューアの機能で mgba-headless からは使えないので外しました。代わりに、合格数を **個別のテストの PASS/FAIL の突き合わせ** まで細かくし、Lua と C の結果が一致するかを **検算** として入れました。

## 環境（サンドボックス）

- **隔離**: すべてこのブログの Docker サンドボックス（Ubuntu 24.04、一般ユーザー、権限をすべて外した状態、CPU 2 個・メモリ 2 GB の枠）の中で動かしました。ホストの上では何も実行していません。
- **ネットワーク**: ソースなどを取ってくる段階（`fetch.sh`）だけネットワークを使い、ビルドと計測の手順はすべて `--network none`（ネットワークなし）で動かしました。
- **mGBA**: 公式リポジトリのタグ 0.10.5（コミット 26b7884b）と 0.11.0（コミット d93e4449）。タグが指すコミットを照合してからビルドしました。CMake の設定は両方同じです（Release、LTO なし、Qt・SDL・OpenGL・ffmpeg・zlib・libpng・SQLite なし、GBA のコアだけ、静的ライブラリ）。違うのは付属の道具だけで、0.10.5 は mgba-rom-test、0.11.0 は mgba-headless です。
- **Lua**: 5.4.7（lua.org の配布ファイル、公開されている sha256 と照合）。両方の版に同じものを組み込みました。
- **CMake**: サンドボックスのイメージに入っていないので、PyPI の cmake 3.31.6 をハッシュ固定で入れました。
- **テスト ROM**: mgba-emu/suite のコミット e6942030（タグもリリースもないのでコミットで固定）。作者のビルド手順（docker-build.sh）が使う devkitARM でビルドしました。devkitPro のパッケージ配布サイトは自動のダウンロードを拒否した（Cloudflare の 403）ので、Docker Hub の公式イメージ `devkitpro/devkitarm:20260610` を、アーキテクチャごとのマニフェストのダイジェストで固定して取り、各レイヤーの sha256 を確かめたうえで `/opt/devkitpro` だけを取り出しました（Docker デーモンは使わず、取得の段階ではイメージの中身を何も実行していません）。2 回ビルドして同じ ROM（sha256 `1f17966c…4bf8`）になることを確かめ、毎回の実行で照合しています。
- **BIOS**: 実機の BIOS のファイルは使っていません（配布できないため）。両方の版とも mGBA の内蔵の代替 BIOS（HLE BIOS）で動いています。
- **安全面**: 取ってきたものはすべて版かコミットかハッシュで固定し、インストール時に外からコードを取ってくる手順（`curl | sh` など）はありません。テストの実行中に外へ通信するものもありません。アカウント、API キー、GPU は使っていません。ダウンロードは合計で約 600 MB（大半は devkitARM）です。

## ソースの Before / After: ボタンを押すプログラム

<!-- fig:mgba-0-11-headless-fig-before-stuck.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-before-stuck.svg" alt="前の版では押せない"><figcaption>0.10.5 の道具はボタンを押せず、テストは一覧で止まった</figcaption></figure>
<!-- /fig -->

<!-- fig:mgba-0-11-headless-fig-after-lua.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-after-lua.svg" alt="新しい版はルア54行"><figcaption>同じボタン操作が C 140 行から Lua 54 行に。結果は C の対照と一致</figcaption></figure>
<!-- /fig -->

まず 0.10.5 で回そうとしました。0.10.5 にもヘッドレスの道具 **mgba-rom-test** が付いていますが、オプションは「指定した SWI（ソフトウェア割り込み。ROM がエミュレーターに合図する命令）で終了する」と「指定したレジスタの値を終了コードにする」の 2 つだけです。ボタンを押す手段もスクリプトを読む手段もないので、テストスイートはスイートの一覧で止まったままでした。5 秒で打ち切ると終了コード 124（timeout コマンドが止めた印）で、始まったスイートは 0 個です。

そこで 0.10.5 では、libmgba を呼ぶ C のプログラム（`harness/suite-run.c`、140 行）を書きました。1 フレームずつ進めながら、A を押す → ROM がデバッグ出力に書く「END: 合格数/総数」の行を待つ → B → 下、を 13 回繰り返します。0.11.0 では、同じ手順を Lua で書いて（`driver.lua`、54 行）、`mgba-headless --script driver.lua suite.gba` と渡すだけです。Lua 版は、テスト ROM がメモリ上の文字の表（`textGrid`。画面に出す文字をいったん置く場所）に書いた「合格数/総数」を直接読みます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-c">/* harness/suite-run.c（抜粋）: 0.10.5 では libmgba を呼ぶ C を自分で書く */\nstatic void frames(int n) {
	while (n-- &gt; 0) {
		core-&gt;runFrame(core);
	}
}

static void press(int key) {
	core-&gt;setKeys(core, 1 &lt;&lt; key);
	frames(2);
	core-&gt;setKeys(core, 0);
	frames(4);
}
\n\t/* ...main() の中... */\n	frames(30); /* boot to the suite menu */
	int nSuites = 13, timeouts = 0; /* the 14th, video tests, is look-only (no run function, no END line) */
	for (int i = 0; i &lt; nSuites; ++i) {
		int want = ended + 1, waited = 0;
		press(GBA_KEY_A);
		while (ended &lt; want &amp;&amp; waited &lt; SUITE_TIMEOUT) {
			frames(1);
			++waited;
		}
		if (ended &lt; want) {
			fprintf(stderr, &quot;suite %d timed out\n&quot;, i);
			++timeouts;
			break;
		}
		frames(4);
		press(GBA_KEY_B);
		press(GBA_KEY_DOWN);
	}
	double wall = now() - t0;
	uint32_t nframes = core-&gt;frameCounter(core);</code></pre></div>
<div class="compare-after"><pre><code class="language-lua">-- driver.lua（抜粋）: 0.11.0 では mgba-headless --script driver.lua suite.gba\nlocal function row(r, col, len)                     -- one line of the 32x32 text grid
  return (emu:readRange(GRID + r * STRIDE + col, len):gsub(&quot;%z.*&quot;, &quot;&quot;))
end

local function wait(n) for _ = 1, n do coroutine.yield() end end
local function press(key)
  emu:addKey(key); wait(2); emu:clearKey(key); wait(4)
end

local results = {}
local function run()
  wait(30)                                          -- boot to the menu
  for _ = 1, NSUITES do
    press(C.GBA_KEY.A)
    local name, p, t
    for _ = 1, TIMEOUT do
      if row(4, 11, 10) == &quot;Testing...&quot; then name = row(1, 0, 31) end
      p, t = row(1, 21, 9):match(&quot;^%s*(%d+)/(%d+)&quot;)
      if p then break end
      wait(1)
    end
    if not p then error(&quot;suite timed out after &quot; .. TIMEOUT .. &quot; frames&quot;) end
    name = name or row(1, 0, 21):gsub(&quot;%s+$&quot;, &quot;&quot;)  -- suite finished within one frame
    results[#results + 1] = { name = name, passes = tonumber(p), total = tonumber(t) }
    wait(4); press(C.GBA_KEY.B); press(C.GBA_KEY.DOWN)
  end
end</code></pre></div>
<figcaption>同じボタン操作を、左は libmgba を直接呼ぶ C（全体 140 行、ビルドが要る）、右は mgba-headless に渡す Lua（全体 54 行、ビルド不要）で書いた。どちらも A → 結果を待つ → B → 下 を 13 回</figcaption>
</figure>

C の方は、0.10.5 と 0.11.0 のどちらにもそのままビルドできるように書きました（画素の型の名前が変わった 1 か所だけ `#if` で分けています）。これを 0.11.0 でも動かし、Lua 版の結果と比べる **対照** にしました。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/mgba-0-11-headless-term-before.mp4" poster="../../media/mgba-0-11-headless-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/mgba-0-11-headless-term-after.mp4" poster="../../media/mgba-0-11-headless-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（0.10.5: ROM のビルド、mgba-rom-test が一覧で止まる様子、C の駆動プログラム、検算、計測）、右が After（0.11.0: mgba-headless + Lua、C の対照、検算、変わったテストの集計、計測）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 59 秒）。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいか（ROM の sha256、mgba-rom-test が 0 個で止まる行、合格数の行、検算の SANITY-OK、計測の中央値）を重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/mgba-0-11-headless-demo.mp4" poster="../../media/mgba-0-11-headless-demo.jpg" width="100%"></video>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bash rom-test-try.sh
--- mgba-rom-test (0.10.5) options:
Additional options:
  -S SWI           Run until specified SWI call before exiting
  -R REGISTER      General purpose register to return as exit code

--- &#x27;--script&#x27; in help: 0
--- run the suite for 5 s:
exit 124 (124 = killed by timeout), 0 suites started
=&gt; no button input: the suite waits at its menu forever</code></pre></div>
<div class="compare-after"><pre><code>$ source env.sh &amp;&amp; SUITE_OUT=results/run-lua-0.11.0.json $C/build/0.11.0/obj/mgba-headless --script driver.lua $ROM &gt; /tmp/headless.log 2&gt;&amp;1; echo &quot;exit $?, $(wc -l &lt; /tmp/headless.log) log lines&quot;; tail -n 1 /tmp/headless.log
exit 0, 39010 log lines
Scripting: 13 suites, 6368/7002 passed, 1104 frames</code></pre></div>
<figcaption>左: 0.10.5 の mgba-rom-test にはスクリプトのオプションがなく、テストスイートは一覧で止まったまま（5 秒で打ち切り、始まったスイート 0 個）。右: 0.11.0 の mgba-headless に Lua を渡すと 13 個のスイートを 0.2 秒ほどで回し終えて自分で終了した（39,010 行のログは mgba-headless の既定のログ出力）</figcaption>
</figure>

## 結果の Before / After

<!-- fig:mgba-0-11-headless-fig-results.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-results.svg" alt="合格数の変化"><figcaption>合格数は 6283 から 6368 に。FAIL→PASS 86 件のスイート別内訳</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/mgba-0-11-headless-chart-passes.svg" alt="13 個のスイートの合格率を 0.10.5 と 0.11.0 で並べた横棒グラフ。合計は 6283/6998 から 6368/7002。メモリ、I/O、BIOS の算術関数、DMA が 100% になり、シリアル通信レジスタは 26/90 から 61/90 に増えた。命令タイミング、タイマー、64 ビット乗算は変わらない"><figcaption>スイートごとの合格率。合計は 0.10.5 が 6283/6998、0.11.0 が 6368/7002。メモリ・I/O・BIOS の算術関数・DMA が全部合格になり、シリアル通信レジスタは 26/90 → 61/90。命令タイミングやタイマーは変わらない</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ source env.sh &amp;&amp; $C/build/0.10.5/suite-run $ROM results/run-0.10.5.json results/log-0.10.5.txt
13 suites, 6283/6998 passed, 1102 frames in 0.19 s (5720 fps)

$ source env.sh &amp;&amp; python3 sanity.py $ROM results/run-0.10.5.json
ROM sha256 ok, 13/13 suites in order, 6283/6998 passed (suite-run (C, libmgba))
SANITY-OK</code></pre></div>
<div class="compare-after"><pre><code>$ source env.sh &amp;&amp; $C/build/0.11.0/suite-run $ROM results/run-c-0.11.0.json results/log-0.11.0.txt
13 suites, 6368/7002 passed, 1103 frames in 0.19 s (5876 fps)

$ source env.sh &amp;&amp; python3 sanity.py $ROM results/run-lua-0.11.0.json results/run-c-0.11.0.json
ROM sha256 ok, 13/13 suites in order, 6368/7002 passed (mgba-headless + driver.lua)
agrees suite by suite with suite-run (C, libmgba)
SANITY-OK

$ python3 difftests.py /tmp/ws-before/results/log-0.10.5.txt results/log-0.11.0.txt results/changed-tests.json
6998 -&gt; 7002 tests; FAIL-&gt;PASS 86, PASS-&gt;FAIL 1, added 4, removed 0
  Memory tests: fixed 6
  I/O read tests: fixed 2
  BIOS math tests: fixed 24
  DMA tests: fixed 16
  SIO register R/W tests: fixed 36, broke 1
  Misc. edge case tests: fixed 2
  SIO timing tests: added 4</code></pre></div>
<figcaption>左: 0.10.5 を C で回した結果と検算。右: 0.11.0 を同じ C で回した対照、Lua 版との一致の検算、0.10.5 から変わった個別のテストの集計</figcaption>
</figure>

<figure class="diagram"><img src="../../media/mgba-0-11-headless-chart-changed.svg" alt="0.10.5 から結果が変わった個別テストの件数。FAIL から PASS がシリアル通信レジスタ 36、BIOS の算術関数 24、DMA 16、メモリ 6、I/O 2、その他 2。PASS から FAIL はシリアル通信レジスタの 1 件。シリアル通信タイミングには新しいテストが 4 件現れ、どれも FAIL"><figcaption>個別のテストで見ると、FAIL→PASS が 86 件、PASS→FAIL が 1 件（シリアル通信レジスタの「G: SIODATA8」）。シリアル通信タイミングは 0.11.0 でテストが 4 件増え（Multi の 9.6k〜115.2k）、どれも FAIL</figcaption></figure>

変わったテストの中身は `changed-tests.json` と両方の版のログにあります。

- **シリアル通信レジスタ（36 件）**: ほとんどが JOY バス（GameCube とつなぐ通信モード）用のレジスタ `JOYCNT`・`JOY_RECV_L/H`・`JOY_TRANS_L/H` と、`SIODATA32`・`SIOMULTI0/1` を、通信モードごとに読み書きするテストです。発表には「GBA の通信（リンク）を作り直した」とあり、通信回路のレジスタの扱いが変わったことと合っています。逆に 1 件（`G: SIODATA8`）が PASS から FAIL になりました。
- **BIOS の算術関数（24 件）**: すべて **ArcTan**（逆正接）の、境界付近の入力（`0000BFFF`、`0000C000`、`FFFF4000` など）です。
- **DMA（16 件）とメモリ（6 件）**: どれも **DMA0 で SRAM**（カートリッジのセーブ用メモリ）から読むテストです（DMA は 0〜3 の 4 チャンネルがあり、0 番は普通カートリッジ側を読めない）。
- **その他の境界ケース（2 件）**: 「DMA count latching」の 2 件です。発表の修正一覧の「GBA DMA: Fix DMA count latching behavior」（DMA の転送数のラッチの挙動を直した）と名前が対応しています。
- **I/O レジスタ読み出し（2 件）**: `DMA1CNT_HI` と `DMA2CNT_HI` の読み出しです。

一覧の名前と対応が付くのは「DMA count latching」だけで、ほかのテストをどの修正が直したのかは、版の間のコミットを 1 つずつ試していないので分かりません。

## 速さ

<!-- fig:mgba-0-11-headless-fig-speed.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-speed.svg" alt="速さはほぼ同じ"><figcaption>通し 1 回の速さの中央値。版の差は回ごとのばらつきより小さい</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/mgba-0-11-headless-chart-speed.svg" alt="テストスイート 1 回通しの速さ。点が 1 回、縦線が中央値。0.10.5 + C の中央値 5,690、0.11.0 + C は 5,580、0.11.0 mgba-headless + Lua は 5,339 フレーム/秒。範囲は重なっている"><figcaption>テストスイートを 1 回通すときの速さ（エミュレートしたフレーム数 ÷ かかった時間）。各 15 回。中央値は 0.10.5 + C が 5,690、0.11.0 + C が 5,580、mgba-headless + Lua が 5,339 フレーム/秒で、15 回の範囲は重なる</figcaption></figure>

| | 0.10.5 + C | 0.11.0 + C | 0.11.0 mgba-headless + Lua |
|---|---|---|---|
| エミュレートしたフレーム数 | 1,102 | 1,103 | 1,104 |
| 1 回の時間の中央値 | 0.1937 秒 | 0.1977 秒 | 0.2068 秒 |
| フレーム/秒 中央値（最小〜最大、15 回） | 5,690（5,523〜5,800） | 5,580（5,431〜5,853） | 5,339（4,946〜5,495） |

GBA の実機は 1 秒に約 60 フレームなので、どれも実機の 90 倍ほどの速さでテストスイートを通しています（テストを実行していない間、CPU が割り込みを待つだけの区間をエミュレーターが飛ばす設定「idleOptimization = remove」は、mgba-headless の既定に合わせて C の方にも入れました）。

**0.10.5 と 0.11.0 の差は、測定のばらつきより小さい** と判断しました。この記事の数字（3 回目の実験）では 0.10.5 の方が少し速く、1 回目と 2 回目では 0.11.0 の方が少し速く、向きが一定しません（下の「回をまたいだばらつき」）。**Lua 版は C 版より、3 回とも 1.7〜4.3 % 遅く** 出ました。ただし Lua 版は mgba-headless の既定どおりログを全部（約 39,000 行）出していて、C 版は ROM のデバッグ出力だけを書いているので、この差が Lua のせいなのかログのせいなのかは分けていません。0.2 秒の作業での数 % なので、テストを回す道具としては気にならない差です。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:mgba-0-11-headless-fig-why-total-differs.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-why-total-differs.svg" alt="総数が違うわけ"><figcaption>総数の差 4 件は、通信タイミングの Multi が SKIPPED から FAIL になったため</figcaption></figure>
<!-- /fig -->

- **合格数の数え方**: C の駆動プログラムは、テスト ROM が mGBA のデバッグ出力（ROM が特定のアドレスに文字を書くと、エミュレーターのログに出る仕組み）に書く `BEGIN: スイート名` と `END: 合格数/総数` の行から数えました。Lua 版は、画面に出す前の文字の表から同じ数字を読みました。2 つの読み方が 0.11.0 でスイートごとに一致することを検算で確かめています（一致しなければ手順が失敗する。わざと 0.10.5 と 0.11.0 の結果を比べさせると失敗することも確かめた）。合格数は 3 回の実験全体を通して毎回同じで、計測の 15 回の中でも同じでした（違えば失敗する）。
- **総数が違う理由**: 総数は 6998 と 7002 で 4 件違います。シリアル通信タイミングのスイートの「Multi」（4 台までつなぐモード）の 4 件のせいです。テスト ROM は、転送が時間切れになったときに実機の期待値も時間切れなら「SKIPPED」として数に入れません。0.10.5 ではこの 4 件が時間切れで SKIPPED、0.11.0 では時間切れにならずに転送が終わり、計ったサイクル数が期待値より 2 少ない（例: `00007D5F` と期待値 `00007D61`）ので FAIL になりました。このスイートの合格は両方とも 0 件です。
- **個別のテストの突き合わせ**: 同じスイートの中で同じ名前のテストを、出てきた順番も含めて対応させました。名前の付け方が版で変わったテストはないことを、「消えたテスト 0 件」で確かめています。
- **速さの測り方**: 1 回の通しはおよそ 0.2 秒と短いので、プロセスの起動から終了までを外から測り、最初の 1 回は捨てて（ウォームアップ）、続く 15 回の中央値と最小〜最大を出しました。フレーム数は 1102〜1104 で、ボタンを押すタイミングの書き方の違いで 1〜2 フレームずれています。
- **回をまたいだばらつき**: 実験全体を 3 回動かしました（1 回目と 2 回目の間で変えたのは mgba-headless のログの保存先、2 回目と 3 回目の間は C のコンパイル警告を消す 1 行だけで、計測する処理は同じ）。フレーム/秒の中央値は、0.10.5 + C / 0.11.0 + C / Lua の順に、1 回目 5,679 / 5,841 / 5,741、2 回目 5,422 / 5,612 / 5,471、3 回目（この記事の数字）5,690 / 5,580 / 5,339 でした。回をまたぐと中央値が 5 % ほど動き、0.10.5 と 0.11.0 の差（−1.9〜+3.5 %）より大きいので、版の速さの差は言えません。Lua が C より遅い向き（−1.7 %、−2.5 %、−4.3 %）だけは 3 回とも同じでした。
- **示さないこと**: この合格数は「このビルドの ROM」「内蔵の代替 BIOS」での数字で、実機の BIOS を使ったときの数字ではありません。合格率は実機との一致の度合いで、ゲームが遊べるかどうかを直接表すものではありません。0.10.5 と 0.11.0 の間のどの変更がどのテストを直したかは調べていません。速さは CPU 2 個の枠の中での、この短い通しの数字で、ゲームを遊ぶときの速さではありません（C の方は画面の描画先を用意していて、mgba-headless は用意しない。mgba-headless はログをすべて標準出力に出す、など条件も完全には同じではありません）。
- **試していないこと**: Qt 版、メモリアクセスロガー、Lua の新しい API（画像、Canvas、入力、ストレージ）、ゲームボーイのコア、14 個目の video tests、実機の BIOS。

## まとめ

<!-- fig:mgba-0-11-headless-fig-summary.svg -->
<figure class="diagram"><img src="../../media/mgba-0-11-headless-fig-summary.svg" alt="まとめ"><figcaption>Lua だけで全自動で回せた。数字は代替 BIOS での正確さで、限界もある</figcaption></figure>
<!-- /fig -->

- mGBA 0.11.0 の **mgba-headless** に 54 行の Lua を渡すだけで、作者の対話式のテストスイートを、画面なし・人の操作なしで最後まで回せた。結果は C で書いた対照と、スイートごとに一致した。
- 0.10.5 付属の mgba-rom-test はボタンを押せないので、テストスイートは一覧で止まったままだった。同じことには、libmgba を呼ぶ 140 行の C が要った。
- 合格数は **6283/6998（0.10.5）→ 6368/7002（0.11.0）**。個別では FAIL→PASS が 86 件、PASS→FAIL が 1 件。メモリ・I/O・BIOS の算術関数・DMA が全部合格になり、命令タイミング・タイマー・64 ビット乗算は変わらなかった。
- 速さは、テストスイート 1 回通し（約 1,100 フレーム、0.2 秒）で 0.10.5 と 0.11.0 の差がばらつきより小さかった。mgba-headless + Lua は同じ 0.11.0 の C より 1.7〜4.3 % 遅かった（ログ出力の差を含む）。

## 再現方法

```sh
uv run digest term mgba-0-11-headless   # 取得（コミット・sha256 照合）→ ビルドと実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/mgba-0-11-headless/run.json                         # 手順ごとの出力・終了コード・時間
cat sandbox/out/mgba-0-11-headless/results/run-0.10.5.json          # 0.10.5 のスイートごとの合格数（C）
cat sandbox/out/mgba-0-11-headless/results/run-lua-0.11.0.json      # 0.11.0 の合格数（mgba-headless + Lua）
cat sandbox/out/mgba-0-11-headless/results/changed-tests.json       # 結果が変わった個別のテスト
cat sandbox/out/mgba-0-11-headless/results/bench-*.json             # 15 回ずつの所要時間
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
