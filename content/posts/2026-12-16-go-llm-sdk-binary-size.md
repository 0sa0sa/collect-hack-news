+++
title = "LLM の公式 Go SDK でバイナリはどこまで太るか: net/http 直書きと 24 通りのビルドで比べた"
date = 2026-12-16
tags = ["go", "llm", "binary-size", "hands-on"]
summary = "Anthropic と OpenAI の公式 Go SDK でそれぞれ 1 回だけ API を呼ぶプログラムと、同じリクエストを net/http で直接送るプログラムを、html/template の有無で 3 通り、リンクの指定で 2 通りにビルドして大きさを測った（API は呼ばず、コンテナ内の模擬サーバーに送った）。net/http 版 9.25 MB に対し、両 SDK 版は 40.86 MB。html/template を使い、さらにクライアントをテンプレートのデータに入れると 79.72 MB になり、SDK の増分は 67.74 MB、残ったサービスメソッドは 2 個から 924 個に増えた。記事の「75 MB」に近い膨らみは、テンプレートを使うだけでは起きず、クライアントがリフレクションから見える形になったときに出た。"
video = "go-llm-sdk-binary-size-explainer.mp4"
poster = "go-llm-sdk-binary-size-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:go-llm-sdk-binary-size-fig-go-one-file.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-go-one-file.svg" alt="Go は 1 つに詰める"><figcaption>Go は使った部品をまとめて 1 つのバイナリにする</figcaption></figure>
<!-- /fig -->

<!-- fig:go-llm-sdk-binary-size-fig-linker-drops.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-linker-drops.svg" alt="使わない部品は捨てる"><figcaption>リンカーは main からたどれない部品を捨てる</figcaption></figure>
<!-- /fig -->

この記事は、Go を書いたことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Go はコンパイル言語。** Go は、実行する前に `go build` がソースコードを機械語のバイナリ（実行ファイル）に変換します。使った外部の部品（モジュール）も標準ライブラリも、全部 1 つのファイルに詰め込みます（静的リンク）。そのため、配る・コンテナに入れるのは楽ですが、部品が大きいとバイナリもそのまま大きくなります。外部モジュールは `go.mod` に版を書き、`go.sum` にハッシュを記録して固定します。

**SDK。** ここでは、API を呼ぶための公式ライブラリのことです。Anthropic は `github.com/anthropics/anthropic-sdk-go`、OpenAI は `github.com/openai/openai-go/v4` を出しています。中身は API の仕様から自動生成された Go のコードで、API のすべての機能（メッセージ、ファイル、バッチ、音声など）に型とメソッドが用意されています。

**リンカーとデッドコード除去。** コンパイルの最後に、部品をつないで 1 つのバイナリにする道具がリンカーです。Go のリンカーは、`main` からたどって呼ばれる可能性のない関数やメソッドを捨てます（デッドコード除去）。だから、大きな SDK を取り込んでも、使う 1 つのメソッドとその周りだけが残るはずです。

**リフレクションと MethodByName。** リフレクションは、実行中に値の型やメソッドを調べる仕組みです（`reflect` パッケージ）。`reflect.Value.MethodByName(name)` は、名前の文字列でメソッドを探して呼べます。名前が実行時まで決まらないと、リンカーは「どのメソッドが呼ばれるか」を事前に知ることができません。そこで Go のリンカーは、こうした呼び出しがプログラムのどこかにあると、**インターフェース（`any` など）に入りうる型の公開メソッドを全部残す**という安全側の動きに切り替えます。

**html/template。** Go の標準ライブラリの HTML テンプレートです。`{{.Name}}` のような書き方で、データの構造体のフィールドやメソッドを名前で取り出します。この取り出しに、まさに `MethodByName` を使っています。つまり、自分でリフレクションを書かなくても、html/template を使うだけで上の切り替えが起きます。

**-ldflags='-s -w'。** リンカーへの指定で、`-s` はシンボル表、`-w` はデバッグ情報（DWARF）を外します。バイナリは小さくなりますが、残るコードは同じです。**go tool nm** はバイナリのシンボル（関数や型の名前と大きさ）を一覧にする道具です。

## 何を試したか

<!-- fig:go-llm-sdk-binary-size-fig-experiment-grid.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-experiment-grid.svg" alt="24 通りのビルド"><figcaption>4 本のプログラムを 3 通りの表示と 2 通りのリンク指定でビルド</figcaption></figure>
<!-- /fig -->

2026-12-15 に Hacker News に投稿された [The Anthropic and OpenAI SDKs blew up my Go binary size by 75 MB](https://jo3-l.dev/posts/chonky-sdk/)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=50906767)）は、LLM の API を呼ぶ小さな Go のプログラムが 100 MB を超え、そのうち約 75 MB が 2 つの公式 SDK だった、という記事です。主張は次のとおりです。

- SDK の分は Anthropic が 25 MB、OpenAI が 51 MB。呼んでいるのは 1 つずつなのに、約 500 のサービスメソッドが残っていた。
- 原因は、名前が実行時に決まる `MethodByName` があるとリンカーのデッドコード除去が止まること。きっかけは html/template だった。
- html/template を外すと、Anthropic 分は 8 MB、OpenAI 分は 25 MB に減った（直後の文では 12 MB と 29 MB と書かれていて、数字に揺れがあります）。
- SDK が `init` 関数で型を登録しているため、使わない型も残る。筆者は最終的に SDK をやめ、HTTP を直接呼ぶことにした。

記事には Go の版、SDK の版、ビルドの指定が書かれていません。そこで、今日の最新版の SDK で同じことが起きるかを、自分で組んだプログラムで確かめました。

- **Before**: 公式 SDK で 1 回ずつ呼ぶ。Anthropic だけ（`sdk-anthropic`、Messages）、OpenAI だけ（`sdk-openai`、Chat Completions）、両方（`sdk-both`）の 3 本。
- **After**: 同じ 2 つのリクエストを `net/http` と `encoding/json` だけで送る `direct`。
- どのプログラムも、返事を 1 行の HTML にして表示します。その表示のしかたを、ビルドタグ（`-tags`。ビルド時にどのファイルを含めるかを選ぶ印）で 3 通りに変えました。`main.go` は同じです。
  - **テンプレートなし**（`plain`）: `fmt` と `html.EscapeString` で組み立てる。
  - **html/template を使う**（`tmpl`）: 同じ行を html/template で出す。テンプレートに渡すのは名前と返事の文字列だけ。
  - **html/template + クライアントをデータに渡す**（`tmplclient`）: テンプレートに渡す構造体に、API クライアントも `any` のフィールドとして入れる（表示はしない）。Web アプリが、使う部品をまとめた構造体をそのままテンプレートに渡すような形です。`direct` では標準の `http.DefaultClient` を入れました。
- リンクの指定は、既定と `-ldflags='-s -w'` の 2 通り。4 本 × 3 通り × 2 通り = 24 個のバイナリを作りました。
- **API は一度も呼んでいません。** すべてのプログラムは、コンテナの中で動かした模擬サーバー（`cmd/mock`、標準ライブラリだけで 60 行ほど）の `127.0.0.1:18080` に送り、決まった返事を受け取ります。キーはダミーの文字列です。

指標は 4 つです。(1) バイナリの大きさ（バイト。既定と `-s -w`、再ビルドしてもバイト単位で同じことを確認）、(2) `go tool nm` で数えた SDK 由来のシンボルの数と、SDK の「サービスメソッド」（`(*MessageService).New` のような形）の数、(3) ビルドキャッシュなしでのビルド時間（両 SDK 版と `direct`、各 5 回の中央値）、(4) 起動して模擬サーバーに送り、終わるまでの時間（各 50 回の中央値）。

## なぜ選んだか

この日の収集データでの fit スコアは 1.896 で、106 件中 17 位でした（Hacker News で 137 points、85 コメント、興味トピック「AI エージェント・LLM 開発」）。手を動かす記事に選んだ理由は 3 つです。

- 公式 SDK を取ってきてビルドするだけで再現でき、外部のサービスには触れずに済む。応答が要るところは手元の模擬サーバーで代わりができる。
- 主張が「何 MB」という数字で、そのまま測れる。記事の中で数字が揺れている（8 MB か 12 MB か）ので、条件を分けて測る価値がある。
- LLM を使うプログラムを Go で書くとき、「公式 SDK を入れるか、HTTP を直接呼ぶか」を決める材料になる。

triage の段階の案は「html/template の有無」の 2 通りでしたが、試しにビルドしてみると、テンプレートを使うだけでは記事ほど大きくなりませんでした。そこで、クライアントがテンプレートのデータに入る 3 つ目の形を足しました（下の「結果」）。

## 環境（サンドボックス）

すべて `uv run digest term go-llm-sdk-binary-size` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）に入っている Go 1.27.5（go.dev の配布物をチェックサム確認して展開したもの）。CPU は arm64（Apple Silicon の Mac の上の Linux VM）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- 部品: `github.com/anthropics/anthropic-sdk-go` v1.84.0 と `github.com/openai/openai-go/v4` v4.9.0（どちらも 2026-12-16 時点の最新のタグ）。間接的な依存 18 個（tidwall の JSON ライブラリ、OpenTelemetry、jsonschema など）も含めて `go.mod` と `go.sum` で版とハッシュを固定しました。
- ネットワーク: `go mod download && go mod verify`（モジュールの取得とハッシュの照合。取得したモジュールはキャッシュで約 43 MB）の段階だけ開け、ビルド・確認・計測の手順はすべて `--network none` で動かしました。Go のモジュールは取得時にコードを実行しません。
- 安全面の確認: 記事はビルドの大きさの話で、外部のシステムには触れません。SDK はソースが公開されていて、ソースからビルドしています。Anthropic のクライアントは `option.WithoutEnvironmentDefaults()` で環境変数や設定ファイルから認証情報を探さないようにし、OpenAI のクライアントは平文の HTTP でループバックに送るために `option.WithUnsafeAllowHTTP()` を付けました（OpenAI の SDK は、キーを付けた HTTP の送信を、これを付けない限り拒みます）。アカウントも API キーも使っていません。
- 計測中は、同じマシンで動く他の計測とは排他ロックで重ならないようにしています。ただし、ホストではほかの作業（動画の書き出しなど）が動いていることがあり、完全に静かな機械ではありません。

## コードの Before / After

<!-- fig:go-llm-sdk-binary-size-fig-client-in-data.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-client-in-data.svg" alt="違いは渡すデータ"><figcaption>3 つ目の形だけ、クライアントを any のフィールドで渡す</figcaption></figure>
<!-- /fig -->

Before の `sdk-both` と After の `direct` の `main` 関数です。どちらも同じ 2 つのリクエスト（Anthropic の Messages、OpenAI の Chat Completions）を 1 回ずつ送り、返事を 1 行ずつ表示します。SDK 版は型付きのパラメーター（`MessageNewParams` など）を組み立てて `Messages.New` を呼ぶだけで、HTTP や JSON は SDK の中に隠れています。直接版は、送る JSON を `map` と小さな構造体で書き、`http.NewRequest` で送り、返ってきた JSON から必要な 1 フィールドだけを取り出します（`post` 関数は 25 行ほど）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-go">func main() {
	ctx := context.Background()
	ac := anthropic.NewClient(
		aoption.WithoutEnvironmentDefaults(),
		aoption.WithAPIKey(call.Key),
		aoption.WithBaseURL(call.BaseURL()),
		aoption.WithMaxRetries(0),
	)
	msg, err := ac.Messages.New(ctx, anthropic.MessageNewParams{
		Model:     anthropic.Model(call.Model),
		MaxTokens: call.MaxTokens,
		Messages:  []anthropic.MessageParam{anthropic.NewUserMessage(anthropic.NewTextBlock(call.Prompt))},
	})
	if err != nil {
		panic(err)
	}
	fmt.Println(showA(&quot;anthropic&quot;, msg.Content[0].Text, &amp;ac))

	oc := openai.NewClient(
		ooption.WithAPIKey(call.Key),
		ooption.WithBaseURL(call.BaseURL()+&quot;/v1&quot;),
		ooption.WithMaxRetries(0),
		ooption.WithUnsafeAllowHTTP(), // the mock is plain HTTP on 127.0.0.1
	)
	resp, err := oc.Chat.Completions.New(ctx, openai.ChatCompletionNewParams{
		Model:    call.Model,
		Messages: []openai.ChatCompletionMessageParamUnion{openai.UserMessage(call.Prompt)},
	})
	if err != nil {
		panic(err)
	}
	fmt.Println(showO(&quot;openai&quot;, resp.Choices[0].Message.Content, &amp;oc))
}</code></pre></div>
<div class="compare-after"><pre><code class="language-go">func main() {
	var msg struct {
		Content []textBlock `json:&quot;content&quot;`
	}
	post(&quot;/v1/messages&quot;,
		map[string]string{&quot;x-api-key&quot;: call.Key, &quot;anthropic-version&quot;: &quot;2023-06-01&quot;},
		map[string]any{
			&quot;model&quot;:      call.Model,
			&quot;max_tokens&quot;: call.MaxTokens,
			&quot;messages&quot;:   []anthropicMessage{{Role: &quot;user&quot;, Content: []textBlock{{Type: &quot;text&quot;, Text: call.Prompt}}}},
		}, &amp;msg)
	fmt.Println(show(&quot;anthropic&quot;, msg.Content[0].Text, http.DefaultClient))

	var resp struct {
		Choices []struct {
			Message openaiMessage `json:&quot;message&quot;`
		} `json:&quot;choices&quot;`
	}
	post(&quot;/v1/chat/completions&quot;,
		map[string]string{&quot;authorization&quot;: &quot;Bearer &quot; + call.Key},
		map[string]any{
			&quot;model&quot;:    call.Model,
			&quot;messages&quot;: []openaiMessage{{Role: &quot;user&quot;, Content: call.Prompt}},
		}, &amp;resp)
	fmt.Println(show(&quot;openai&quot;, resp.Choices[0].Message.Content, http.DefaultClient))
}</code></pre></div>
<figcaption>Before は公式 SDK 2 つ（app/cmd/sdk-both/main.go 16〜48 行）、After は net/http と encoding/json だけ（app/cmd/direct/main.go 54〜79 行）</figcaption>
</figure>

返事の表示（`site.Render`）は、ビルドタグで中身が入れ替わります。既定では `fmt.Sprintf` で組み立て、`-tags tmpl` では同じ行を html/template で出します。テンプレートの `{{.Name}}` を評価するとき、標準ライブラリの `text/template` は `ptr.MethodByName(fieldName)` を呼びます（Go 1.27.5 の `src/text/template/exec.go` 704 行）。名前は実行時に決まるので、リンカーはここで「メソッドを全部残す」側に切り替わります。

<figure class="compare" data-labels="テンプレートなし,html/template">
<div class="compare-before"><pre><code class="language-go">//go:build !tmpl

// Package site renders the one-line status page each program prints.
// Default build: plain string formatting, no reflection.
package site

import (
	&quot;fmt&quot;
	&quot;html&quot;
)

func Render(name, reply string) string {
	return fmt.Sprintf(&quot;&lt;p&gt;%s: %s&lt;/p&gt;&quot;, html.EscapeString(name), html.EscapeString(reply))
}</code></pre></div>
<div class="compare-after"><pre><code class="language-go">//go:build tmpl

// Package site, -tags tmpl build: the same page through html/template.
// html/template evaluates {{.Name}} with reflect (Value.MethodByName with a
// name known only at run time), which is what the article blames.
package site

import (
	&quot;html/template&quot;
	&quot;strings&quot;
)

var page = template.Must(template.New(&quot;p&quot;).Parse(&quot;&lt;p&gt;{{.Name}}: {{.Reply}}&lt;/p&gt;&quot;))

type data struct{ Name, Reply string }

func Render(name, reply string) string {
	var b strings.Builder
	if err := page.Execute(&amp;b, data{name, reply}); err != nil {
		panic(err)
	}
	return b.String()
}</code></pre></div>
<figcaption>app/site/plain.go（既定）と app/site/tmpl.go（-tags tmpl）。出力は同じ「&lt;p&gt;anthropic: pong from mock A&lt;/p&gt;」</figcaption>
</figure>

3 つ目の形（`-tags tmpl,tmplclient`）では、各プログラムの `show` 関数が `site.RenderWithClient` を呼び、クライアントへのポインタを `Client any` というフィールドに入れてテンプレートに渡します。テンプレートは `{{.Client}}` を使わないので、出力は同じです。違うのは、クライアントの型が `any`（インターフェース）に入ることだけです。

<figure class="compare" data-labels="クライアントを渡さない,クライアントを渡す">
<div class="compare-before"><pre><code class="language-go">//go:build !tmplclient

package main

import (
	&quot;github.com/anthropics/anthropic-sdk-go&quot;

	&quot;app/site&quot;
)

// Default and -tags tmpl: the client is not handed to the page.
func show(name, reply string, _ *anthropic.Client) string { return site.Render(name, reply) }</code></pre></div>
<div class="compare-after"><pre><code class="language-go">//go:build tmplclient

package main

import (
	&quot;github.com/anthropics/anthropic-sdk-go&quot;

	&quot;app/site&quot;
)

// -tags tmpl,tmplclient: the client goes into the template data as `any`.
func show(name, reply string, c *anthropic.Client) string {
	return site.RenderWithClient(name, reply, c)
}</code></pre></div>
<figcaption>app/cmd/sdk-anthropic/show.go と show_client.go。main.go は 3 通りとも同じ</figcaption>
</figure>

計る前に、24 個のバイナリすべてについて次を確かめ、1 つでも違えばその場で止まるようにしました（`measure.py check`）。

- 表示が期待どおり（例: `<p>anthropic: pong from mock A</p>`）で、終了コードが 0。
- バイナリに記録されたビルドタグが、名前のとおり（`go version -m`）。html/template が、テンプレートを使う版にだけ入っている（`go tool nm` で `html/template.(*Template).Execute` を探す）。
- 模擬サーバーが受け取ったリクエストの数が、期待どおり（Before 24 回、After 12 回）。
- 同じ宛先に送られた JSON の中身が、すべてのプログラムで同じ。After の確認では、net/http 版が送った中身が SDK 版と同じことも照合しました。Anthropic へは `{"max_tokens": 64, "messages": [{"content": [{"text": "hello", "type": "text"}], "role": "user"}], "model": "test-model"}`、OpenAI へは `{"messages": [{"content": "hello", "role": "user"}], "model": "test-model"}` でした。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before は 7 手順（版の確認 → 18 個のビルド（実時間 75.11 秒）→ 返事と送信内容の確認 → シンボルを数える → Anthropic 版のビルド時間 → OpenAI 版のビルド時間 → 起動時間）、After は 7 手順（SDK を使っていないことの確認 → 6 個のビルド → 確認 → シンボル → ビルド時間 → 起動時間 → Before と並べたまとめ）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/go-llm-sdk-binary-size-term-before.mp4" poster="../../media/go-llm-sdk-binary-size-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/go-llm-sdk-binary-size-term-after.mp4" poster="../../media/go-llm-sdk-binary-size-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（公式 SDK）、右が After（net/http 直接）</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 58 秒）。同じ録画を手順ごとに区切って、版の確認、18 個のビルドの表（どの行を見ればよいか）、返事と送信内容の確認、サービスメソッドの数、ビルドの時間とメモリ、起動時間、最後の比較の表までを順に説明しています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/go-llm-sdk-binary-size-demo.mp4" poster="../../media/go-llm-sdk-binary-size-demo.jpg" width="100%"></video>

## 結果の Before / After

### バイナリの大きさ

<!-- fig:go-llm-sdk-binary-size-fig-size-result.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-size-result.svg" alt="大きさの比較"><figcaption>SDK 版が大きく伸びるのは、クライアントを渡したとき</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 ../measure.py build before sdk-anthropic sdk-openai sdk-both
sdk-anthropic  plain      default  16.49 MB   -s -w  11.08 MB
sdk-anthropic  tmpl       default  23.28 MB   -s -w  15.60 MB
sdk-anthropic  tmplclient default  36.14 MB   -s -w  24.51 MB
sdk-openai     plain      default  30.50 MB   -s -w  20.05 MB
sdk-openai     tmpl       default  35.45 MB   -s -w  23.33 MB
sdk-openai     tmplclient default  55.27 MB   -s -w  37.36 MB
sdk-both       plain      default  40.86 MB   -s -w  26.80 MB
sdk-both       tmpl       default  47.73 MB   -s -w  31.33 MB
sdk-both       tmplclient default  79.72 MB   -s -w  53.81 MB
[exit 0 · 75.11 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 ../measure.py build after direct
direct         plain      default   9.25 MB   -s -w   6.29 MB
direct         tmpl       default  11.98 MB   -s -w   8.19 MB
direct         tmplclient default  11.98 MB   -s -w   8.19 MB
[exit 0 · 1.63 s]</code></pre></div>
<figcaption>3 通りのビルド × 2 通りのリンク指定。MB は 100 万バイト</figcaption>
</figure>

<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-chart-size.svg" alt="4 本のプログラムと 3 通りのビルドのバイナリの大きさ。net/http 直接は 9.2〜12.0 MB、両方の SDK は 40.9・47.7・79.7 MB"><figcaption>バイナリの大きさ（go build の既定）。クライアントをテンプレートのデータに渡したときだけ、SDK 版が大きく伸びる</figcaption></figure>

SDK による増分（同じビルドの仕方の net/http 版との差、既定のリンク）を記事の数字と並べました。

| | テンプレートなし | html/template | + クライアント | 記事 |
|---|---|---|---|---|
| Anthropic | +7.24 MB | +11.31 MB | +24.16 MB | 25 MB |
| OpenAI | +21.25 MB | +23.47 MB | +43.29 MB | 51 MB |
| 両方 | +31.61 MB | +35.75 MB | +67.74 MB | 75 MB |
| 全体（両方） | 40.86 MB | 47.73 MB | 79.72 MB | 100 MB 超 |

（記事の html/template を外した後の数字は、Anthropic 8 MB（または 12 MB）、OpenAI 25 MB（または 29 MB）です。）

- **テンプレートを使うだけでは、記事ほど大きくならなかった。** html/template を使っても、テンプレートに渡すのが文字列だけなら、両 SDK 版は 40.86 MB → 47.73 MB（+6.87 MB）でした。このうち 2.73 MB は html/template 自身の大きさで、SDK なしの `direct` も 9.25 MB → 11.98 MB と同じだけ増えています（対照）。
- **クライアントをテンプレートのデータに入れると、SDK の増分がほぼ倍になった。** 両 SDK 版は 79.72 MB、net/http 版との差は 67.74 MB です。記事の「75 MB」、Anthropic 25 MB に近い数字（24.16 MB）が出たのはこの形だけでした。OpenAI は 43.29 MB で、記事の 51 MB より小さめです（SDK の版が違うためかもしれませんが、記事の版がわからないので確かめられません）。
- 記事の「外すと 8 MB」は、テンプレートなしの +7.24 MB に近く、「12 MB」はテンプレートを使うがクライアントは渡さない +11.31 MB に近い数字です。記事の中の 2 つの数字が、どちらの形を指しているのかはわかりません。
- **対照**: SDK のない `direct` でも同じようにクライアント（`http.DefaultClient`）をテンプレートに渡しましたが、増えたのは 2,095 バイトだけでした（11,975,893 → 11,977,988 バイト、`-s -w` では同じ 8,192,263 バイト）。膨らむのは、リフレクションが働くことと、メソッドを大量に持つ型がインターフェースに入ることの、両方がそろったときです。
- `-ldflags='-s -w'` でも傾向は同じでした。両 SDK 版は 26.80 / 31.33 / 53.81 MB、net/http 版は 6.29 / 8.19 / 8.19 MB で、SDK の増分は 20.51 / 23.13 / 45.61 MB です。シンボル表とデバッグ情報を外しても、残ったコードそのものは減りません。
- 24 個とも、2 回目以降のビルド（ビルド時間の計測で作り直したもの）とバイト単位で同じでした（sha256 で照合）。大きさの数字は 1 回の値ですが、揺れはありません。

### 残ったメソッドとシンボル

<!-- fig:go-llm-sdk-binary-size-fig-methods-area.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-methods-area.svg" alt="2 個が 924 個に"><figcaption>クライアントを渡すと、使わないメソッドまで残る</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 ../measure.py symbols before sdk-anthropic sdk-openai sdk-both
sdk-anthropic  plain      anthropic   7355 sym   1.41 MB  openai      0 sym   0.00 MB  service methods    1
sdk-anthropic  tmpl       anthropic  14841 sym   2.07 MB  openai      0 sym   0.00 MB  service methods    1
sdk-anthropic  tmplclient anthropic  31203 sym   5.06 MB  openai      0 sym   0.00 MB  service methods  429
sdk-openai     plain      anthropic      0 sym   0.00 MB  openai  33180 sym   4.59 MB  service methods    1
sdk-openai     tmpl       anthropic      0 sym   0.00 MB  openai  37051 sym   4.99 MB  service methods    1
sdk-openai     tmplclient anthropic      0 sym   0.00 MB  openai  61889 sym   9.16 MB  service methods  495
sdk-both       plain      anthropic  14979 sym   2.08 MB  openai  33227 sym   4.59 MB  service methods    2
sdk-both       tmpl       anthropic  17490 sym   2.45 MB  openai  37051 sym   4.99 MB  service methods    2
sdk-both       tmplclient anthropic  32661 sym   5.31 MB  openai  61889 sym   9.16 MB  service methods  924
[exit 0 · 1.18 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 ../measure.py symbols after direct
direct         plain      anthropic      0 sym   0.00 MB  openai      0 sym   0.00 MB  service methods    0
direct         tmpl       anthropic      0 sym   0.00 MB  openai      0 sym   0.00 MB  service methods    0
direct         tmplclient anthropic      0 sym   0.00 MB  openai      0 sym   0.00 MB  service methods    0
[exit 0 · 0.20 s]</code></pre></div>
<figcaption>go tool nm で数えた SDK 由来のシンボル（数と、nm が示す大きさの合計）と、SDK のサービスメソッドの数</figcaption>
</figure>

<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-chart-service-methods.svg" alt="SDK のサービスメソッドの数。テンプレートなしとテンプレートのみでは 1 または 2 個、クライアントを渡すと Anthropic 429、OpenAI 495、両方 924"><figcaption>リンクされたサービスメソッドの数。呼んでいるのは各 SDK で 1 個</figcaption></figure>

- サービスメソッド（`(*MessageService).New` のような、API の操作 1 つに対応するメソッド）は、テンプレートなしでもテンプレートを使うだけでも、呼んでいる 1 個（両方なら 2 個）しか残りませんでした。リンカーのデッドコード除去は、ここまではきちんと効いています。
- クライアントをテンプレートに渡すと、Anthropic で 429 個、OpenAI で 495 個、両方で 924 個が残りました。記事の「約 500 のメソッド」と同じ桁です。クライアントの構造体は、`Messages`・`Beta`・`Files` などのサービスをフィールドとして持っています。クライアントがインターフェースに入ると、リフレクションでそのフィールドの型までたどれるので、各サービスの公開メソッドが全部残り、そこから参照されるパラメーターや応答の型も残ります。
- SDK 由来のシンボル（名前に SDK のモジュールのパスを含むもの）は、両方の SDK で 48,206 → 54,541 → 94,550 個でした。テンプレートを使うだけでも 6,335 個増えていて、これがクライアントを渡さない場合の +4 MB ほど（Anthropic で 7.24 → 11.31 MB）にあたると考えられます。SDK の中でインターフェースに入るパラメーターや応答の型の公開メソッドが残ったためと思われますが、1 つずつは確かめていません。
- nm が示すシンボルの大きさを足すと、両方の SDK でテンプレートなしは 6.67 MB、クライアントを渡すと 14.47 MB でした。大きさの差（31.61 MB、67.74 MB）より小さいのは、関数の位置情報の表（pclntab）など、名前の付いたシンボルに数えられない部分があるためです。「SDK が何 MB か」を nm の合計で出すと、実際より小さく見えます。
- Anthropic だけの版（テンプレートなし）では Anthropic 由来のシンボルが 7,355 個なのに、両方の版では 14,979 個でした。OpenAI の SDK と一緒にリンクすると Anthropic 側のシンボルも増える理由は、調べていません。

### ビルドの時間とメモリ

<!-- fig:go-llm-sdk-binary-size-fig-build-cost.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-build-cost.svg" alt="ビルドの時間とメモリ"><figcaption>SDK 版はコンパイルに時間もメモリも使う</figcaption></figure>
<!-- /fig -->

ビルドキャッシュを空にして（標準ライブラリだけはコンパイル済みのものを使う）、`go build` を 1 回の準備運転のあと 5 回、ずつ計りました。CI で毎回まっさらな環境からビルドするときに近い条件です。

| | 中央値 | 最小〜最大 | ビルド中の最大のプロセスのメモリ（2 GB の箱、5 回の中央値） |
|---|---|---|---|
| Anthropic SDK 版 | 16.44 秒 | 15.68〜21.12 秒 | 2,039.5 MiB |
| OpenAI SDK 版 | 24.78 秒 | 24.58〜25.58 秒 | 2,041.8 MiB |
| net/http 版 | 0.24 秒 | 0.23〜0.30 秒 | 148.2 MiB |

- SDK 版は、SDK のパッケージのコンパイルに十数秒〜二十数秒かかりました。net/http 版は標準ライブラリしか使わないので、コンパイルとリンクで 0.24 秒です。2 回目以降のビルドではキャッシュが効くので、この差は「まっさらな環境」で効いてきます。
- メモリは、コンテナの上限（2 GB = 2,048 MiB）のすぐ下に張り付いていました（2,036.9〜2,044.3 MiB）。**上限に押さえられた値で、本当に必要な量ではありません。** そこで、同じイメージ・同じモジュールで、上限だけを 6 GB にして各 3 回ビルドし直しました（`uncapped.sh`、これもネットワークなし）。最大のプロセスのメモリの中央値は、Anthropic SDK 版 2,368.8 MiB、OpenAI SDK 版 2,488.6 MiB、両方の版 2,440.3 MiB、net/http 版 149.7 MiB でした。これは同時に動いたプロセスの合計ではなく、いちばん大きかった 1 つのプロセスの値です（SDK 版では SDK のパッケージをコンパイルするプロセスと考えられますが、どのプロセスかは記録していません）。記事が引用している「Anthropic の SDK のビルドには 2 GB 要る」という話と合う大きさです。
- **2 GB の箱では、両方の SDK 版のビルドが失敗することがありました。** 2 回目の実行では、両 SDK 版をキャッシュなしで 6 回ビルドする計測の 5 回目で、`github.com/anthropics/anthropic-sdk-go: .../compile: signal: killed` で止まりました（メモリ不足でコンパイラーが止められた。CPU が 2 個なので、Anthropic と OpenAI のパッケージを同時にコンパイルする）。そこで、ビルド時間は SDK ごとに分けて計りました（記録は `run2-oom.log`）。

### 起動から終了までの時間

<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-chart-startup.svg" alt="起動から終了までの時間の中央値。net/http 直接は 1.50〜1.66 ms、両方の SDK は 3.07〜3.62 ms"><figcaption>起動して模擬サーバーへ送り、終わるまで（各 50 回の中央値）。両方の SDK 版と net/http 版はどちらも 2 回送る</figcaption></figure>

12 個のバイナリを順番に 1 回ずつ動かすのを 3 周の準備運転のあと 50 周くり返し、起動から終了までの時間を計りました。同じ 2 回のリクエストを送る両 SDK 版と net/http 版では、両 SDK 版が 3.24 ミリ秒（テンプレートなし、最小〜最大 2.14〜4.43）、3.07 ミリ秒（html/template）、3.62 ミリ秒（クライアントを渡す、2.65〜5.54）、net/http 版は 1.50 ミリ秒（0.95〜3.05）、1.55 ミリ秒、1.66 ミリ秒でした。

- 差は 1 回あたり 2 ミリ秒ほどで、コマンドラインの道具を 1 回動かすくらいなら気にならない大きさです。最小〜最大の幅は中央値と同じくらいあり、テンプレートなしと html/template（3.24 と 3.07）は順番が逆になっていて、この 2 つの差は揺れの中です。
- 大きさが 4.4 倍（9.25 MB と 40.86 MB）でも、時間は 2.2 倍ほどでした。何に時間を使っているか（SDK の初期化、`init` 関数、ページの読み込み）は分けていません。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:go-llm-sdk-binary-size-fig-limits.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-limits.svg" alt="言えること・言えないこと"><figcaption>今回の計測で言えることと、確かめていないこと</figcaption></figure>
<!-- /fig -->

- 方法: 大きさは `go build` の出力ファイルのバイト数（MB は 100 万バイト）。24 個とも 1 回ずつですが、作り直しても sha256 まで同じなので揺れはありません。シンボルは `go tool nm -size` の出力を数えました。ビルド時間はキャッシュを空にして 1 回の準備運転と 5 回、起動時間は 3 周の準備運転と 50 周で、中央値と最小〜最大を出しています。
- 対照: SDK のない `direct` を、SDK 版と同じ 3 通りでビルドしました。html/template そのものは 2.73 MB、クライアント（`http.DefaultClient`）を渡しても 2,095 バイトしか増えません。SDK 版の増分は、この対照との差です。
- 失敗した実行: 1 回目は、ビルド時間の計測で毎回同じ出力ファイル名を使ったため、2 回目以降の `go build` が「出力は最新」と判断してリンクを飛ばし（net/http 版が 0.06 秒）、また起動時のメモリの計測が、子プロセスを作った Python 自身のメモリ（どれも約 22 MB）を拾っていました。どちらも直し、起動時のメモリは指標から外しました。2 回目は上に書いたメモリ不足です。大きさ・シンボル・確認の結果は 3 回とも同じでした（`run1-discarded.log`、`run2-oom.log`）。
- 示すこと: 2026-12-16 時点の最新の公式 SDK（anthropic-sdk-go v1.84.0、openai-go v4.9.0）でも、1 回呼ぶだけで、net/http 版より Anthropic で 7.24 MB、OpenAI で 21.25 MB、両方で 31.61 MB 大きくなる。html/template でリフレクションが働き、**しかもクライアントがインターフェースに入る**と、サービスメソッドが 2 個から 924 個に増え、増分は 67.74 MB になる。記事の 75 MB・約 500 メソッドに近い膨らみは、この形で再現できた。テンプレートを使うだけでは +6.87 MB にとどまった。
- 示さないこと: 記事の筆者のプログラムがどの形だったかはわかりません（記事にはコードがありません）。「クライアントをテンプレートに渡す」は、膨らみ方が記事に近くなる 1 つの形として作ったもので、ほかの経路（クライアントを `any` で持ち回るロガーやデバッグ出力、依存ライブラリのリフレクションなど）でも同じことが起きうるかは試していません。記事が挙げる 2 つ目の原因（SDK の `init` 関数での型の登録）の寄与は、分けて測っていません。ストリーミングやツール呼び出しなど、SDK が便利な使い方での比較もしていません。SDK の版が違えば数字は変わります（議論では、OpenAI の SDK の担当者が記事の後にバイナリを 20% 削ったと書いていますが、確かめていません）。
- 環境: arm64 の Linux（Go 1.27.5）の結果です。amd64 では命令の長さが違うので、MB の値は少し変わるはずです。ビルド時間とメモリは、CPU 2 個・2 GB の箱（メモリは 6 GB でも追加で測定）の値で、ホストでほかの作業が動いていることもあります。6 GB での再ビルドは、OpenAI 版が 2 GB の箱より遅く（中央値 32.48 秒対 24.78 秒）、時間の比較には使っていません。

## まとめ

<!-- fig:go-llm-sdk-binary-size-fig-summary.svg -->
<figure class="diagram"><img src="../../media/go-llm-sdk-binary-size-fig-summary.svg" alt="まとめ"><figcaption>SDK の増分と、バイナリを小さく保つ手がかり</figcaption></figure>
<!-- /fig -->

- Anthropic と OpenAI の公式 Go SDK で 1 回ずつ API を呼ぶプログラムは、同じリクエストを net/http で送るプログラム（9.25 MB）より 31.61 MB 大きい 40.86 MB になった。SDK だけで見ると Anthropic が +7.24 MB、OpenAI が +21.25 MB。
- html/template を使うだけでは +6.87 MB（うち 2.73 MB は html/template 自身）。クライアントをテンプレートのデータに入れると、リフレクションでサービスのメソッドがたどれるようになり、残るサービスメソッドが 2 個から 924 個に、バイナリが 79.72 MB（SDK の増分 67.74 MB）になった。記事の「75 MB」「約 500 メソッド」に近い数字は、この形で出た。
- SDK 版はキャッシュなしのビルドに 16〜25 秒、いちばん大きいプロセス 1 つで 2.3〜2.4 GiB のメモリを使い、2 GB の箱では両方の SDK を同時にコンパイルして止まることがあった。net/http 版は 0.24 秒・150 MiB 弱。起動から終了までは 1 回あたり 2 ミリ秒ほどの差だった。
- 呼ぶ API が少ないなら、HTTP を直接書けばバイナリもビルドも軽くなる。SDK を使い続けるなら、クライアントを `any` やテンプレートのデータに入れない（リフレクションに見せない）ことが、サイズを抑える手がかりになる。

## 再現方法

```sh
uv run digest term go-llm-sdk-binary-size   # 取得（ネットワークあり）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/go-llm-sdk-binary-size/run.json                          # 手順ごとの出力・終了コード・時間
cat sandbox/out/go-llm-sdk-binary-size/results/after/compare.json        # 24 個の大きさ・シンボル・起動時間とビルド時間
cat sandbox/out/go-llm-sdk-binary-size/results/before/sizes.json         # SDK 版の大きさと sha256
bash experiments/go-llm-sdk-binary-size/uncapped.sh                     # 追加: メモリ上限 6 GB でのビルドのメモリ（digest term の後に）
cat sandbox/out/go-llm-sdk-binary-size/extra/peak-rss-uncapped.json
```

プログラムは `experiments/go-llm-sdk-binary-size/app/`（`go.mod` と `go.sum` で SDK の版を固定）、ビルドと計測は `experiments/go-llm-sdk-binary-size/measure.py` にあります。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
