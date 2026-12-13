# before.html → after.html で適用したルール

出典は no-slop-ui v0.8.3（sandbox にインストールされた `.claude/skills/no-slop-ui/` の `SKILL.md`、`references/banned-patterns.md`、`references/colour-palettes.md`、`examples/review-checklist.md`）。
ルールを読んで手で適用したのは実験を書いたエージェント自身。Claude Code にスキルを読み込ませて生成させたものではない。

| before の状態 | 適用したルール（原文） | after での変更 |
|---|---|---|
| ブロック中のリリースが 5 番目のカード。状態と担当がカード内で離れている | SKILL.md: "A release manager comparing blockers needs aligned statuses and owners." | 1 行 1 リリースの表。Status 列のすぐ右に Release、その右に Owner |
| グラデーションのヒーロー | SKILL.md: "No hero sections inside internal dashboards" / banned-patterns: "Hero section inside an internal dashboard → One clear title." | 見出しは `Release queue` だけ |
| 「Active releases 8 / Release health 94%」などの KPI カードと飾りの折れ線 | SKILL.md: "No metric-card grid as the default dashboard layout", "No fake charts that exist to fill space" / checklist: "The UI does not invent decorative metrics, charts, badges, or activity just to fill space." | 削除。件数は表そのもので分かる |
| `RELEASE OPS` `PIPELINE` の小見出し + 見出し | SKILL.md: "No eyebrow labels" | 削除 |
| "Ship with clarity... seamless view." "Keeping momentum high across the pipeline." | SKILL.md: "No decorative copy" / checklist: "No vague SaaS filler such as clarity, command center, ... seamless" | 削除。説明文は各リリース固有の内容だけ |
| 見出し "Your release command center" "Everything in motion" | SKILL.md: "Prefer a heading that names the task or result." | `Release queue` |
| 状態ラベルが "Needs attention" "In progress" "On track" | checklist: "The screen would still make sense with real production data" / SKILL.md: "Identify the decision or action the screen needs to support" | データ上の状態名そのまま（Blocked / In review / In QA / Ready to ship / Scheduled / Draft）。ここはルールからの解釈 |
| `::before` の光る丸で状態表示 | SKILL.md: "No status dots via `::before` pseudo-elements" / banned-patterns: "Simple inline badge or icon" | 16px の SVG アイコン + 文字のバッジ |
| 角丸 24〜32px、大きなぼかし影、すりガラス | SKILL.md Fallbacks: "Cards: 8–12px radius max ... shadow max `0 2px 8px rgba(0,0,0,0.08)`" / "No floating glassmorphism panels" / "No dramatic box shadows (24px+ blur)" | 表の角丸 8px、影なし、1px 罫線 |
| 浮いた角丸サイドバー、`Live` バッジ | Fallbacks: "Sidebar: 240–260px fixed, solid background, 1px border-right." / "No nav badges unless they carry real data" | 248px 固定、単色背景、右 1px 罫線。バッジ削除 |
| ピル型グラデーションボタン | "No pill buttons everywhere" / "Buttons: solid fill or simple border, 6–10px radius max. No pills, no gradients." | ボタン自体を廃止し、行を選ぶと詳細が開く |
| hover で `translateY + scale`、バネのような easing | "Transitions: 100–200ms ease. Opacity or colour only. No bouncy, no transforms." | 背景色だけ 150ms で変える |
| `Segoe UI, Trebuchet MS, Arial` と Georgia の混在 | "No `Segoe UI`, `Trebuchet MS`, `Arial` font stacks" / "Typography: ... system font or single sans-serif. No mixed serif/sans." | Inter 1 書体（サンドボックスに fonts-inter を追加。後述） |
| 紫〜ピンクの独自配色 | Colour Priority: "If no palette exists, pick from `references/colour-palettes.md`." | Cloud Canvas（#fafafa / #ffffff / #2563eb / #dc2626 / #0f172a） |
| スマホで状態がカード先頭、担当が「View details」の下 | banned-patterns: "Mobile: everything stacked into one long scroll → Proper responsive breakpoints" / checklist: "Mobile and desktop views have explicit responsive constraints" | 640px 以下は 1 リリース 2 行（状態 + 名前 / 担当 + 期日）。列幅を 8.5rem に固定して名前の左端を揃えた |
| スマホの詳細は下からスライドするシート | banned-patterns: "Modal with slide-in / scale animation → Centered overlay, simple fade" | モーダルをやめ、行の下にその場で展開（`aria-expanded`） |
| 単一 HTML、外部依存なし | "Plain HTML dashboards: Keep a single-file dashboard self-contained / Use CSS custom properties for theming / No external CDN dependencies" | そのまま守った |

## 比べ方について守ったこと

- SKILL.md: "Compare the same task from the same starting state. Match records, order, filters, selection, scroll position, viewport and theme where relevant." → 両ページは同じ `RELEASES` 配列（scenario.py が文字列一致を確認）、どちらも再読み込み直後のスクロール 0 から、同じ viewport で計測。
- 同: "If a changed default is the point, disclose it" → after は「状態順、ブロック中が先頭」に並べ替えている。これは意図的な変更で、表の caption にも書いた。並べ替えの効果とレイアウトの効果を分けるため、`after.html?order=source`（元の順番、ブロック中は 5 番目）も同じ指標で計測した（"test both layouts from a neutral start too"）。
- 同: "Exercise the action the design promises." → scenario.py で両ページの詳細表示を実際にタップした。

## 検証で見つけて直したもの

- 初回の after はスマホで caption が 1 列に押し込まれて縦長になり、行ごとに名前の左端がずれていた（checklist: "Check the rendered rows with short and long labels"）。caption を block にし、列幅を固定して修正。
- コンテナの `system-ui` が太字のない WenQuanYi Zen Hei に解決され、見出しや状態が太字にならなかった。sandbox/Dockerfile に `fonts-inter` を追加し、after は `Inter, system-ui, sans-serif`。

## やっていないこと

- ダークテーマ（Colour Priority 1 の「両モードでコントラスト確認」）は未対応・未検証。
- キーボード操作とスクリーンリーダーでの確認はしていない（ボタンに `aria-expanded` / `aria-controls` を付けただけ）。
