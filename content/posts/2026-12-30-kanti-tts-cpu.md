+++
title = "Kanti Tiny: 254 KB の CPU 専用ニューラル TTS を、espeak-ng と Piper と同じ 100 文・同じ 1 コアで比べた"
date = 2026-12-30
tags = ["tts", "speech", "c", "embedded", "whisper", "reproducibility", "hands-on"]
summary = "Kanti Tiny は、声の重み・エンジン・辞書をまとめて 254 KB に収めた、C99 だけで書かれた英語のニューラル TTS。公式リポジトリをコミットで固定してソースからビルドし、規則合成の espeak-ng 1.51、ニューラルの Piper（lessac low）と、同じ 100 文・同じコンテナ・1 コアで比べた。1 秒の音声を作る時間は Kanti 21.0 ms、Piper 58.2 ms（約 2.8 倍）、espeak-ng 0.53 ms。1 文を読むコマンドのピーク RSS は 2,192 KB、228,576 KB、6,996 KB。Whisper base.en の単語誤り率は 1.8%、3.3%、18.9% で、Kanti と関係のない Harvard 文でも Kanti が最も低かった。Kanti は 10 回とも 100 文すべてで同じ WAV を出し、公式テストも 50/50 で一致したが、積和の融合を許すビルドでは 0/50 になった。Piper は同じ文でも毎回出力が変わった。"
video = "kanti-tts-cpu-explainer.mp4"
poster = "kanti-tts-cpu-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:kanti-tts-cpu-fig-premise-tts.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-premise-tts.svg" alt="読み上げの仕組み"><figcaption>テキスト読み上げは、綴りを音素に直してから波形を作る</figcaption></figure>
<!-- /fig -->

<!-- fig:kanti-tts-cpu-fig-premise-methods.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-premise-methods.svg" alt="規則合成とニューラル"><figcaption>規則合成の espeak-ng と、ニューラルの Piper・Kanti</figcaption></figure>
<!-- /fig -->

この記事は、音声合成や C のビルドに詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**TTS（テキスト読み上げ）。** 文字の文章を音声に変える仕組みです。スマートスピーカーの返事、駅の案内、カーナビ、スクリーンリーダーなどで使われます。英語の文を読むには、まず綴りを発音記号の並び（**音素**）に直し（この段階を **G2P**、grapheme-to-phoneme と呼びます）、次に音素の並びから音の波形を作ります。

**規則合成とニューラル TTS。** 昔からある方式は、人が書いた規則と音の部品から波形を組み立てます。この記事の **espeak-ng** はその代表で、声道の共鳴（フォルマント）を規則で作る **フォルマント合成** です。とても速く小さい代わりに、ロボットのような声になります。今の主流は **ニューラル TTS** で、人の声を録音したデータからニューラルネットワーク（学習で作る計算モデル）を学習させ、それに波形を作らせます。自然な声になりますが、計算とメモリを多く使い、ふつうは数十 MB から数 GB のモデルファイルと、それを動かす実行環境が要ります。**Piper** は小型のニューラル TTS としてよく使われるソフトで、VITS という方式の声を ONNX という形式で配り、onnxruntime という推論エンジンで動かします。

**Kanti Tiny。** 今回の主役です。声の重み（学習で決まった数値）、波形を作るエンジン、英語の辞書と発音規則を、全部 C99（1999 年の C 言語の規格）のソースに収め、合わせて 254 KB（259,878 バイト、ESP32-S3 向けにビルドしたとき）だと言っています。動的なメモリ確保（malloc）をせず、モデルファイルを読み込むこともなく、OS の機能も使いません。ESP32 のようなマイコン（家電やおもちゃに入る小さなコンピュータ）で喋らせるのが狙いです。

**C はコンパイル言語。** C のプログラムは、実行の前にコンパイラ（ここでは gcc）でソースを機械語のバイナリに変えます。Kanti は `make kanti` で `kanti` という実行ファイルを作り、声の重みもそのバイナリに数値として埋め込まれます。

**実時間係数（RTF）。** 音声を作るのにかかった時間を、できた音声の長さで割った値です。RTF 0.02 なら、1 秒の音声を 0.02 秒（20 ms）で作れる、つまり話す速さの 50 倍で作れるという意味です。1 より小さければ、話すのに合成が追いつきます。

**ピーク RSS。** プロセスが実際に使った物理メモリ（RSS、resident set size）の最大値です。Linux では `wait4` というシステムコールで、終わった子プロセスの最大値（`ru_maxrss`）を読めます。

**単語誤り率（WER）と Whisper。** 音声認識の結果が正解の文からどれだけずれたかを、単語の置換・脱落・挿入の数 ÷ 正解の単語数で表した値です。今回は人が聞く代わりに、OpenAI の音声認識モデル **Whisper**（いちばん小さい tiny.en と、その上の base.en）に合成音声を書き起こさせ、元の文との WER を「機械にとっての聞き取りやすさ」として使いました。人の耳での自然さとは別物です。

**ビット単位で同じ出力と SHA-256。** 同じ文から毎回まったく同じサンプル列が出ることを「決定的」と言います。それを確かめるために、WAV ファイルごとに **SHA-256**（ファイルの中身から作る 64 桁の指紋。1 ビットでも違えば別の値になる）を比べました。

**浮動小数点と積和の融合。** ニューラルネットワークの計算は小数（浮動小数点数）の掛け算と足し算の繰り返しです。arm64 などの CPU には「a × b + c」を 1 命令で、途中で丸めずに計算する **FMA（積和融合）** 命令があり、コンパイラが勝手にこれを使うと、結果の最後の桁がわずかに変わります。gcc の `-ffp-contract=off` はこの融合を禁じ、`fast` は許します。Kanti の Makefile は `off` を指定しています。

**Docker のサンドボックス。** 実験はすべて Docker のコンテナの中で動かしました。計測の段階は `--network none`（ネットワークなし）で、CPU は 2 個・メモリは 2 GB に制限し、さらに各エンジンの合成プロセスを `taskset -c 0` で 1 つのコアに固定しました。

## 何を試したか

<!-- fig:kanti-tts-cpu-fig-what-tried.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-what-tried.svg" alt="何を比べたか"><figcaption>同じ 100 文を 3 つのエンジンに読ませ、5 つを測った</figcaption></figure>
<!-- /fig -->

[Kanti TTS](https://kantiai.com/)（[公式リポジトリ](https://github.com/kantiai/kanti-tts)、[Hacker News の議論](https://news.ycombinator.com/item?id=51104266)）は、2026 年 12 月 29 日に Show HN に出た英語の TTS です。サイトと README の主張は次のとおりです。

- 254 KB（259,878 バイト）で英語を話す。中身は声の重み 189,893 バイト、エンジンのコード、辞書と規則など。ライセンスはコードも重みも Apache-2.0。
- 作業用メモリは約 0.5 MB（501,932 バイト）。デスクトップのプロセスのピークは 1,589,536 バイト。
- `make test` は 50 文を読み、すべてのサンプルを参照値と比べる。ブラウザー版、ESP32-S3 のエミュレータ、ESP32-P4 と ESP32-C3 の実機で、デスクトップ版とサンプル単位で同じ出力になった。
- マイコンでの速さ: ESP32-C3 の実機で 1 秒の音声に約 6 秒、ESP32-P4 の実機で 0.5 秒。デスクトップの速さは書かれていません。

HN の議論では「80 年代の SAM や picotts、espeak のような従来の方式で足りるのでは」「既存のモデルと比べて何が新しいのか」という声が出ていました。そこで、同じ 100 文を、同じコンテナ・同じ 1 コアで、次の 3 つに読ませて比べました。

- **Before（いつもの軽量 TTS）**: espeak-ng 1.51（規則合成）と、Piper 1.9.3 の en_US lessac「low」の声（ニューラル、モデル 63 MB）。
- **After**: Kanti Tiny（公式リポジトリのコミット `e451882c6bf0efe8b6c698e9820cdea91f7a0465`）。

測ったのは 5 つです。

1. **速さ**: 1 秒の音声を作るのにかかる時間（RTF）。100 文 × 10 回。
2. **メモリ**: 1 文を読み上げるコマンドのピーク RSS。
3. **聞き取りやすさ**: Whisper tiny.en と base.en で書き起こしたときの WER。
4. **再現性**: 10 回の合成で WAV がビット単位で同じか。Kanti の公式テストがこの環境でも通るか、通らなくなる条件はあるか。
5. **大きさ**: 英語を話すのに要るファイルのバイト数。

100 文は、Kanti のリポジトリに入っている 50 のテスト文（`test/sentences.txt`）と、音声の聞き取り試験で昔から使われる **Harvard 文**（IEEE が 1969 年に定めた文のリストの 1〜5 番、50 文）を合わせたものです。Kanti のテスト文は作者が選んだ文で、学習データにも「機器が話すような文」が入っていると README にあるので、Kanti に有利かもしれません。Harvard 文はその偏りを確かめる対照です。

## なぜ選んだか

<!-- fig:kanti-tts-cpu-fig-premise-metrics.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-premise-metrics.svg" alt="3 つの物差し"><figcaption>比べた物差し：速さ（RTF）、最大メモリ、単語誤り率</figcaption></figure>
<!-- /fig -->

「254 KB のニューラル TTS」は、数字だけ聞くと疑いたくなる主張です。しかもマイコンの話が中心で、デスクトップでの速さや、ほかの TTS と比べた音の良し悪しは、サイトに書かれていません。一方でソースは C99 だけで、ビルドに必要なのは C コンパイラと make だけ、ネットワークもモデルのダウンロードも要らないので、サンドボックスの中で正面から比べられます。

指標は、議論の疑問にそのまま答えるものを選びました。「espeak で足りるのでは」には速さと聞き取りやすさ、「小さいニューラル TTS なら Piper がある」にはメモリと大きさ、そして Kanti が強く打ち出している「どこでも同じサンプル」には、ビット単位の一致と、それを壊す条件（積和の融合）を試すことで答えます。聞き取りやすさは人の耳で測れないので、Whisper を 2 種類使い、片方だけの癖でないことを確かめました。

## 環境（サンドボックス）

<!-- fig:kanti-tts-cpu-fig-sandbox.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-sandbox.svg" alt="取得と計測を分ける"><figcaption>取得だけネットワークあり、計測はネットワークなしで 1 コア</figcaption></figure>
<!-- /fig -->

- ホスト: Apple M5 Pro、OrbStack の Docker（arm64 の Linux VM）。イメージは Ubuntu 24.04、gcc 13.3.0、Python 3.12.3。
- コンテナ: `--cpus 2 --memory 2g --cap-drop=ALL --security-opt no-new-privileges --pids-limit 512`。計測の段階はすべて `--network none`。合成のプロセスは `taskset -c 0` で 1 コアに固定し、Piper の onnxruntime にもスレッド 1 本を指定。
- ネットワークを使ったのは取得の段階（`fetch.sh`）だけで、取ったものはすべてコミットか SHA-256 で固定しました。
  - Kanti: GitHub の公式リポジトリを `git clone` し、コミット `e451882c6bf0efe8b6c698e9820cdea91f7a0465` を取り出して、同梱の `SHA256SUMS`（77 ファイル）も照合。ライセンスは Apache-2.0。
  - espeak-ng: Ubuntu 24.04 の公式パッケージ（1.51+dfsg-12build1）の .deb を SHA-256 で確かめ、root なしで展開。
  - Python のパッケージ（piper-tts 1.9.3、onnxruntime 1.32.0、faster-whisper 1.2.1 など）はビルド済みの wheel だけを、ハッシュ付きの `requirements.txt` で入れました（インストール時にコードを実行する setup.py は使っていません）。
  - Piper の声（rhasspy/piper-voices の en_US-lessac-low）と Whisper の重み（tiny.en と base.en を CTranslate2 形式にしたもの）は、Hugging Face の固定リビジョンから SHA-256 付きで取得。
  - WER の正規化には openai-whisper のソース一式（MIT）から `whisper/normalizers/` だけを取り出して使いました。
- 取得したものは合わせて 676 MB。アカウント、API キー、GPU は使っていません。計測中に外へ通信するものはありません（ネットワークがないので、できません）。
- 「同じ文から同じ指紋か」の確認のほか、合成のたびに「100 本そろい、無音でなく、文が長いほど音も長いか」を調べる確認の段階を入れ、わざと 1 本を無音にした写しではっきり失敗することも確かめました（`SANITY FAIL: espeak line 7: silent (RMS 0)`）。

## コード: 計り方をそろえる

3 つとも「声を 1 回読み込み、5 文でウォームアップしてから、100 文を 1 文ずつメモリ上で合成して時間を測る。WAV の書き出しは時間に入れない」という同じ形のハーネスで測りました。Kanti と espeak-ng は C のライブラリなので同じ C の枠（`bench.h`）から呼び、Piper は Python の API から呼びます。

<figure class="compare" data-variants="ニューラル同士,規則合成と比べる" data-labels="Before,After">
<div class="compare-before" data-variant="ニューラル同士"><pre><code class="language-python">def main(sentences, outdir, warm, model):
    so = onnxruntime.SessionOptions()
    so.intra_op_num_threads = 1
    so.inter_op_num_threads = 1
    cfg = PiperConfig.from_dict(json.loads(Path(model + ".json").read_text()))
    voice = PiperVoice(config=cfg, session=onnxruntime.InferenceSession(model, sess_options=so, providers=["CPUExecutionProvider"]))
    lines = Path(sentences).read_text().splitlines()
    for line in lines[:int(warm)]:
        b"".join(c.audio_int16_bytes for c in voice.synthesize(line))
    for i, line in enumerate(lines, 1):
        t0 = time.perf_counter_ns()
        pcm = b"".join(c.audio_int16_bytes for c in voice.synthesize(line))
        dt = time.perf_counter_ns() - t0
        if not pcm:
            sys.exit(f"line {i} failed")
        with wave.open(f"{outdir}/{i:03d}.wav", "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(cfg.sample_rate); w.writeframes(pcm)</code></pre></div>
<div class="compare-after" data-variant="ニューラル同士"><pre><code class="language-c">/* Kanti Tiny, in process: kt_init() once, then kt_say() per line with the seed kanti.c uses. */
#include "bench.h"
#include "kt.h"

#define SEED 0x5EED1234u  /* same as kanti.c in the Kanti repo */

static void sink(const int16_t *s, int n, void *user) { (void)user; keep(s, n); }
static int synth(const char *text) { return kt_say(text, SEED, sink, NULL) &lt;= 0; }

int main(int argc, char **argv) {
    kt_init();
    return run_lines(argc, argv, 24000, synth);
}</code></pre></div>
<div class="compare-before" data-variant="規則合成と比べる"><pre><code class="language-c">/* espeak-ng 1.51, in process: libespeak-ng with synchronous output, voice en-us, default rate. */
#include "bench.h"
#include &lt;espeak-ng/speak_lib.h&gt;

static int cb(short *wav, int n, espeak_EVENT *ev) { (void)ev; if (wav &amp;&amp; n &gt; 0) keep(wav, n); return 0; }
static int synth(const char *text) {
    return espeak_Synth(text, strlen(text) + 1, 0, POS_CHARACTER, 0, espeakCHARS_UTF8, NULL, NULL) != EE_OK;
}

int main(int argc, char **argv) {
    const char *data = getenv("ESPEAK_DATA_PARENT");  /* folder that holds espeak-ng-data */
    int rate = espeak_Initialize(AUDIO_OUTPUT_SYNCHRONOUS, 0, data, 0);
    if (rate &lt;= 0 || espeak_SetVoiceByName("en-us") != EE_OK) { fprintf(stderr, "espeak-ng init failed\n"); return 1; }
    espeak_SetSynthCallback(cb);
    return run_lines(argc, argv, rate, synth);
}</code></pre></div>
<div class="compare-after" data-variant="規則合成と比べる"><pre><code class="language-c">/* Kanti Tiny, in process: kt_init() once, then kt_say() per line with the seed kanti.c uses. */
#include "bench.h"
#include "kt.h"

#define SEED 0x5EED1234u  /* same as kanti.c in the Kanti repo */

static void sink(const int16_t *s, int n, void *user) { (void)user; keep(s, n); }
static int synth(const char *text) { return kt_say(text, SEED, sink, NULL) &lt;= 0; }

int main(int argc, char **argv) {
    kt_init();
    return run_lines(argc, argv, 24000, synth);
}</code></pre></div>
<figcaption>Before: Piper は onnxruntime のセッションをスレッド 1 本で作り、espeak-ng は同期出力のライブラリ呼び出し。After: Kanti は kt_init() の後、kanti.c と同じ種（seed）で kt_say() を呼ぶだけ。時間を測る枠（bench.h）は C の 2 つで共通</figcaption>
</figure>

## ターミナルの記録

左が Before（espeak-ng と Piper）、右が After（Kanti）の、計測の段階をそのまま録画したものです。Before では最後のほうで Whisper の書き起こし、After では公式テストと `-ffp-contract` の対照ビルドが流れます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video muted playsinline controls src="../../media/kanti-tts-cpu-term-before.mp4"></video></div>
<div class="compare-after"><video muted playsinline controls src="../../media/kanti-tts-cpu-term-after.mp4"></video></div>
<figcaption>Before: espeak-ng と Piper を 10 回ずつ、メモリ、Whisper、大きさ。After: コミットとライセンスの確認、公式テスト、積和融合の対照、同じ計測</figcaption>
</figure>

同じ録画を、ずんだもんの解説付きで通して見る版です（約 4 分 11 秒）。取ってきたものの版とハッシュ、10 回の合成の各回の秒数とまとめの行、わざと無音にした写しでの SANITY FAIL、ピーク RSS、Whisper の単語誤り率、公式テストの 50/50 と `-ffp-contract=fast` での 0/50、最後の交互の対照の比を、出力のどの行を見ればよいかと一緒に説明しています。計測の待ち時間は早送りしています。

<video controls preload="metadata" src="../../media/kanti-tts-cpu-demo.mp4" poster="../../media/kanti-tts-cpu-demo.jpg" width="100%"></video>

## 結果

### 聞き比べ

まず音です。下の動画は、このサンドボックスで合成した WAV（10 回のうち 1 回目）を、そのまま 48 kHz に変換してつないだものです（サイトのサンプルは使っていません）。Harvard 文の 1 番、時刻の入った Kanti のテスト文、長い天気予報の文の 3 つを、espeak-ng → Piper → Kanti の順に流します。音量と話す速さは、各エンジンの既定のままです。

<figure class="diagram"><video playsinline controls preload="metadata" poster="../../media/kanti-tts-cpu-listen.jpg" src="../../media/kanti-tts-cpu-listen.mp4"></video><figcaption>同じ 3 文を 3 つのエンジンで（50.6 秒、音あり）。カードの波形はその WAV のもの</figcaption></figure>

### 速さ

<!-- fig:kanti-tts-cpu-fig-speed.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-speed.svg" alt="速さの結果"><figcaption>1 秒の音声を作る時間。Kanti は Piper の約 2.8 倍速い</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/kanti-tts-cpu-chart-rtf.svg" alt="1 秒の音声を作る時間の比較"><figcaption>1 コアで 1 秒の音声を作る時間。Kanti 21.0 ms、Piper 58.2 ms、espeak-ng 0.53 ms（10 回の中央値、線は最小〜最大）</figcaption></figure>

1 コアで 1 秒の音声を作るのにかかった時間は、Kanti が **21.0 ms**（10 回の中央値。最小 20.6、最大 22.2 ms）、Piper が **58.2 ms**（56.4〜65.6 ms）、espeak-ng が **0.53 ms**（0.48〜0.58 ms）でした。Kanti は Piper より約 2.8 倍速く、話す速さの約 48 倍で作れます。ただし規則合成の espeak-ng は、Kanti よりさらに約 40 倍速い。ニューラルの声を作る以上、計算量の差は埋まりません。

最後に Kanti と Piper を交互に 3 回ずつ測り直した対照では、Piper ÷ Kanti の比は 2.77、2.75、2.68 で、本計測の 2.77 と同じでした。なお、同じホストでほかのビルドが走っていた最初の全体実行（`run1-earlier.log`）では、Kanti の中央値は 27.8 ms（21.5〜29.6 ms）とばらつきました。絶対値は機械の混み具合で 3 割ほど動きうる、ということです。

コマンドを 1 文ごとに起動したときの所要時間（読み込みを含む、15 回の中央値）は、Kanti 0.072 秒、espeak-ng 0.012 秒、Piper 1.60 秒でした。Piper はインタプリタの起動と 63 MB のモデルの読み込みに時間を使います。

### メモリ

<!-- fig:kanti-tts-cpu-fig-memory-size.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-memory-size.svg" alt="メモリと大きさ"><figcaption>ピーク RSS とファイルの大きさ。Kanti が最も小さい</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/kanti-tts-cpu-chart-memory.svg" alt="ピーク RSS の比較"><figcaption>1 文を読み上げるコマンドのピーク RSS。灰色は何もしないプロセスの床</figcaption></figure>

1 文を読み上げるコマンドのピーク RSS は、Kanti **2,192 KB**、espeak-ng **6,996 KB**、Piper **228,576 KB**（3 回の中央値）でした。何もしない `/bin/true` でも 884 KB、何もしない Python でも 8,752 KB かかるので、Kanti の 2,192 KB はその床のすぐ上です。サイトのデスクトップでの値 1,589,536 バイト（1,552 KB）より少し大きいのは、環境（libc、arm64 のバイナリ）の差の範囲だと考えます。

測り方で一度つまずきました。最初は Python から子プロセスを起動して `ru_maxrss` を読んだところ、Kanti も espeak-ng も何もしない Python も、そろって約 16 MB になりました。Linux は、fork した子が exec する前に親から引き継いでいたメモリも最大値に数えるためです。小さな C の親プロセス（`peakrss.c`）から起動し直して、上の数字になりました。

### 聞き取りやすさ

<!-- fig:kanti-tts-cpu-fig-wer.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-wer.svg" alt="聞き取りやすさ"><figcaption>Whisper base.en の WER。Kanti 1.8% が最も低い</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/kanti-tts-cpu-chart-wer.svg" alt="Whisper による単語誤り率の比較"><figcaption>Whisper tiny.en と base.en の単語誤り率。濃い棒が Kanti のテスト文、薄い棒が Harvard 文</figcaption></figure>

Whisper base.en で書き起こした WER は、Kanti **1.8%**、Piper **3.3%**、espeak-ng **18.9%** でした。tiny.en では 2.9%、3.6%、27.0% で、順番は同じです。Kanti 自身のテスト文より Harvard 文のほうが Kanti の誤りは増えます（base.en で 1.5% → 2.0%、tiny.en で 2.0% → 3.8%）が、Harvard 文でも 3 つの中で最も低い値でした。1 単語も間違えなかった文は、base.en で Kanti 90 文、Piper 81 文、espeak-ng 32 文です。

間違い方も見ておきます（base.en）。Kanti の 10 文の誤りは「gnawed → not」「Wipe → White」「parked → park」「rod → Arad」のような 1 語の取り違えがほとんどで、「Kanti → Candy」は espeak-ng でも同じでした（Piper は「CANTI」で、正しく聞き取られました）。「3:15 → 3.15」のように書式の違いだけで 4 語と数えられた文もあり、これは Kanti と Piper の両方に入っています。espeak-ng は「partner → character」「check → take」のように、短い語がまるごと別の語に聞こえる誤りが多く出ました。

対照として、同じ書き起こしを 1 文ずらした正解と比べると、WER はどのエンジンも 104〜106% になりました。ファイルと文の対応が正しいことの確認です。

### 再現性

<!-- fig:kanti-tts-cpu-fig-determinism.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-determinism.svg" alt="再現性と積和融合"><figcaption>10 回の一致と公式テスト。積和の融合を許すと 0/50</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/kanti-tts-cpu-chart-determinism.svg" alt="出力の一致の比較"><figcaption>10 回の合成で同じ WAV だった文の数と、Kanti の公式テストの一致数（ビルドの設定 2 通り）</figcaption></figure>

Kanti と espeak-ng は、100 文 × 10 回のすべてで、WAV の SHA-256 が 10 回とも一致しました。Piper は 1 文も一致しませんでした。Piper の声の ONNX には乱数を作る `RandomNormalLike` が 10 か所あり、既定で `noise_scale` 0.667 と `noise_w` 0.8 のゆらぎを入れるためです（1 回ごとに声が少しずつ違うのは、自然さのための仕様です）。そのため Piper の WER は 1 回の抽選の結果で、最初の全体実行では tiny.en で 4.0%、今回は 3.6% でした。Kanti と espeak-ng は 2 回とも同じ WER です。

Kanti の公式テスト `make test` は、この arm64 Linux と gcc 13.3 でも「50 of 50 sentences match, sample for sample」を出しました。作者の環境で作った参照値と、サンプル単位で同じです。ところが、Makefile の `-ffp-contract=off` を `fast` に変えて積和の融合だけを許したビルドでは、**50 文中 0 文** しか一致しませんでした。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">$ python3 -I sanity.py /tmp/broken espeak
espeak-ng 1.51     100 WAVs, 214.0 s in all, 1.23-5.12 s each, r(characters, seconds) = 0.94
SANITY FAIL: espeak line 7: silent (RMS 0)</code></pre></div>
<div class="compare-after"><pre><code class="language-text">$ make -s -C /tmp/kanti test
50 of 50 sentences match, sample for sample
Version number matches the spoken form
$ bash fpcheck.sh
-ffp-contract=off: 50 of 50 sentences match test/expected.txt sample for sample
-ffp-contract=fast: 0 of 50 sentences match test/expected.txt sample for sample</code></pre></div>
<figcaption>Before: 確認の段階は、わざと無音にした 1 本をはっきり失敗として報告する。After: Kanti の公式テストは、積和の融合を許すだけで 0/50 になる</figcaption>
</figure>

「どこでも同じサンプル」は、コードだけでなく、浮動小数点の計算の順序と丸めをコンパイラに変えさせないビルド設定に支えられている、ということです。自分のファームウェアに組み込むときにフラグを変えると、参照値とは合わなくなります（音が悪くなるとは限りませんが、テストで「同じ」とは言えなくなります）。

### 大きさ

<figure class="diagram"><img src="../../media/kanti-tts-cpu-chart-size.svg" alt="ファイルの大きさの比較"><figcaption>英語を話すのに要るファイルの大きさ（横軸は対数）</figcaption></figure>

英語を話すのに要るファイルは、Kanti が **329,720 バイト**（arm64 Linux の CLI 1 本を strip したもの。声・辞書・規則を含む）、espeak-ng が 1,615,602 バイト（CLI、共有ライブラリ、英語のデータ）、Piper が 248,155,260 バイト（声のモデル 63 MB、onnxruntime、numpy、piper_tts のパッケージ。Python 本体は数えていません）でした。Kanti の公称 254 KB は ESP32-S3 向けのビルドの値で、arm64 の Linux では約 322 KiB でした。

### まとめの表

| | espeak-ng 1.51 | Piper lessac-low | Kanti Tiny |
|---|---:|---:|---:|
| 1 秒の音声を作る時間（1 コア、10 回の中央値） | 0.53 ms | 58.2 ms | 21.0 ms |
| 10 回とも同じ WAV だった文 | 100 / 100 | 0 / 100 | 100 / 100 |
| 1 文のコマンドのピーク RSS | 6,996 KB | 228,576 KB | 2,192 KB |
| WER（Whisper base.en、100 文） | 18.9% | 3.3% | 1.8% |
| WER（Whisper tiny.en、100 文） | 27.0% | 3.6% | 2.9% |
| 英語を話すのに要るファイル | 1,615,602 バイト | 248,155,260 バイト | 329,720 バイト |

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:kanti-tts-cpu-fig-limits.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-limits.svg" alt="示すこと・示さないこと"><figcaption>この計測が示すことと、示さないこと</figcaption></figure>
<!-- /fig -->

**方法。** 速さは、エンジンごと・回ごとに新しいプロセスを起動し、声の読み込みと 5 文のウォームアップの後、100 文を 1 文ずつメモリ上で合成した時間です（WAV の書き出しは含めません）。RTF は 1 回分の合計時間 ÷ 合計の音声の長さで、10 回の中央値と最小〜最大を示しました。Before 側は espeak-ng と Piper を交互に、After 側は Kanti を続けて測り、最後に Kanti と Piper を交互に測る対照を足しました。メモリは各エンジンの CLI（`kanti`、`espeak-ng -w`、`python -m piper_tts`）を 5 文 × 3 回起動し、小さな C の親が `wait4` で読んだ `ru_maxrss` の、5 文中の最大の中央値です。WER は 1 回目の WAV を faster-whisper（int8、ビーム幅 5、温度 0、英語）で書き起こし、正解と書き起こしの両方を openai-whisper の英語の正規化にかけてから数えました。

**示すこと。** 同じ arm64 の 1 コアで、Kanti は Piper の約 2.8 倍速く、メモリは約 100 分の 1、ファイルは約 750 分の 1 で、Whisper にとっては Piper の lessac low より聞き取りやすい音を出しました。規則合成の espeak-ng と比べると、速さでは約 40 倍遅い代わりに、WER は base.en で約 10 分の 1 です。そして Kanti の出力は、このホストでも作者の参照値とサンプル単位で一致し、10 回の合成でも 1 ビットも変わりませんでした。

**示さないこと。** WER は Whisper にとっての聞き取りやすさで、自然さや好みではありません。Piper は「low」品質の 1 つの声だけで、medium や high の声、ほかの話者は試していません。速さは 1 コア・1 スレッドの値で、Piper が複数のスレッドを使えば差は縮むはずです。マイコンでの速さ、Kanti Small（重みは未公開）、長い文章、最初の音が出るまでの待ち時間（Kanti は 192 サンプルずつ流せます）も測っていません。Kanti のテスト文は作者が選んだ文で、学習データにも近い文があるかもしれないので、Harvard 文を別に示しました。WER の採点には「3:15」と「3.15」のような書式の違いも誤りとして入っています（3 つとも同じ規則で数えています）。速さの絶対値は機械の混み具合で動き、最初の全体実行では Kanti が 27.8 ms でした。

## まとめ

<!-- fig:kanti-tts-cpu-fig-summary.svg -->
<figure class="diagram"><img src="../../media/kanti-tts-cpu-fig-summary.svg" alt="まとめ"><figcaption>学び 3 つと、ビルド設定に依存するという限界</figcaption></figure>
<!-- /fig -->

- Kanti Tiny は、公式リポジトリのコミットを固定し、C コンパイラと make だけでビルドでき、ネットワークもモデルのダウンロードも要りませんでした。主張どおり、Apache-2.0 で、ソースから動きます。
- 1 コアで 1 秒の音声を 21.0 ms で作り、Piper（58.2 ms）の約 2.8 倍速く、ピーク RSS は 2,192 KB と Piper（228,576 KB）の約 100 分の 1 でした。速さだけなら規則合成の espeak-ng（0.53 ms）にはかないません。
- Whisper の WER は base.en で 1.8%。Piper（3.3%）や espeak-ng（18.9%）より低く、Kanti と関係のない Harvard 文でも最も低い値でした。
- 「どこでも同じサンプル」は本当で、この環境でも公式テストが 50/50 で通り、10 回とも同じ WAV でした。ただしそれは `-ffp-contract=off` のビルドに支えられていて、積和の融合を許すと 0/50 になります。

## 再現方法

```sh
uv run digest term kanti-tts-cpu          # 取得（ネットワークあり）→ 計測（--network none）→ 録画・グラフ
uv run python experiments/kanti-tts-cpu/listen.py   # 聞き比べの動画（ホストで、サンドボックスが書いた WAV から）
```

実験の中身は `experiments/kanti-tts-cpu/`（`steps.toml`、`fetch.sh`、`lab/`）、結果は `sandbox/out/kanti-tts-cpu/lab/results/`（`after/summary.json` に表の数字）です。Kanti だけを手元で試すなら、公式の手順どおり `git clone https://github.com/kantiai/kanti-tts && cd kanti-tts && make kanti && ./kanti "Your coffee is ready." kanti.wav && make test` です。

VOICEVOX:ずんだもん
