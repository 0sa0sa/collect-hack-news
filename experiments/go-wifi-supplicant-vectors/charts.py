"""Result charts for the post, from sandbox/out/<slug>/results/after/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/go-wifi-supplicant-vectors-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
S1, S2 = "#257de0", "#f47230"  # categorical slots 1-2, fixed order
W, H = 1280, 720

LABEL = {
    "published": "公開テストベクタ（IEEE 802.11・RFC）",
    "pmk": "PMK（PBKDF2）", "prf": "PRF（HMAC-SHA1）", "kdf": "KDF（HMAC-SHA256）", "ptk": "PTK（4-way handshake の鍵）",
    "cmac": "AES-CMAC", "unwrap": "AES Key Unwrap", "unwrap_tampered_rejected": "1 ビット改ざんした鍵を拒否",
    "sae_hunting_and_pecking_pwe": "SAE: PWE（hunting and pecking）", "sae_hash_to_element_pt": "SAE: PT（hash to element）",
    "sae_hash_to_element_pwe": "SAE: PWE（hash to element）", "sae_commit": "SAE: コミット（scalar・element）",
    "sae_kck": "SAE: KCK", "sae_pmk": "SAE: PMK", "sae_pmkid": "SAE: PMKID", "sae_confirm": "SAE: 確認値",
    "sae_peer_confirm_verifies": "SAE: 相手の確認値を検証できる",
}


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def head(title: str, sub: str, h: int = H) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}">', f'<rect width="{W}" height="{h}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def matches(s: dict) -> str:
    cats = s["check"]["categories"]
    order = ["published", "pmk", "prf", "kdf", "ptk", "cmac", "unwrap", "unwrap_tampered_rejected",
             "sae_hunting_and_pecking_pwe", "sae_hash_to_element_pt", "sae_hash_to_element_pwe", "sae_commit",
             "sae_kck", "sae_pmk", "sae_pmkid", "sae_confirm", "sae_peer_confirm_verifies"]
    rows = [k for k in order if k in cats]
    h = 150 + 34 * len(rows) + 50
    out = head(f"独立実装との照合: {s['check']['match']:,} / {s['check']['total']:,} 件が一致",
               "バーの長さ = 照合した件数。濃い部分 = 一致、薄い部分 = 食い違い（今回はなし）", h)
    x0, x1, top = 470, 1130, 140
    mx = max(cats[k]["total"] for k in rows)
    for t in (0, 100, 200, 300, 400, 500):
        x = x0 + (x1 - x0) * t / mx
        out.append(f'<line x1="{x:.1f}" y1="{top - 10}" x2="{x:.1f}" y2="{top + 34 * len(rows)}" stroke="{GRID}"/>')
        out.append(text(x, top + 34 * len(rows) + 26, t, 16, INK2, "middle"))
    for i, k in enumerate(rows):
        y = top + 34 * i
        c = cats[k]
        wt = (x1 - x0) * c["total"] / mx
        wm = (x1 - x0) * c["match"] / mx
        out.append(text(x0 - 14, y + 19, LABEL.get(k, k), 17, INK, "end"))
        out.append(f'<rect x="{x0}" y="{y + 4}" width="{wt:.1f}" height="22" rx="4" fill="{S1}" fill-opacity="0.25"/>')
        out.append(f'<rect x="{x0}" y="{y + 4}" width="{wm:.1f}" height="22" rx="4" fill="{S1}"><title>{escape(LABEL.get(k, k))}: {c["match"]} / {c["total"]}</title></rect>')
        out.append(text(x0 + wt + 10, y + 21, f'{c["match"]} / {c["total"]}', 16, INK2))
    return "\n".join(out + ["</svg>"])


def pmk(s: dict) -> str:
    p = s["pmk_ms"]
    out = head("PMK を 1 回導出する時間（PBKDF2-SHA1、4096 回）",
               "点 = 1 巡（20 回）の中央値、線 = 3 巡 60 回の最小〜最大。短いほど速い")
    x0, x1, lo, hi = 330, 1180, 0.0, 1.6
    X = lambda v: x0 + (x1 - x0) * (v - lo) / (hi - lo)  # noqa: E731
    for t in (0, 0.4, 0.8, 1.2, 1.6):
        out.append(f'<line x1="{X(t):.1f}" y1="170" x2="{X(t):.1f}" y2="560" stroke="{GRID}"/>')
        out.append(text(X(t), 592, f"{t:.1f} ms", 17, INK2, "middle"))
    rows = [("vibe-supplicant（Go 標準の crypto/pbkdf2）", S1, p["go_median_per_run"], p["go_min"], p["go_max"], p["go_median_of_runs"]),
            ("OpenSSL 3.0.13（Python hashlib 経由）", S2, p["openssl_median_per_run"], p["openssl_min"], p["openssl_max"], p["openssl_median_of_runs"])]
    for i, (name, col, meds, mn, mx, m) in enumerate(rows):
        y = 280 + 180 * i
        out.append(text(50, y - 40, name, 21, weight=700))
        out.append(f'<line x1="{X(mn):.1f}" y1="{y}" x2="{X(mx):.1f}" y2="{y}" stroke="{col}" stroke-width="2"/>')
        for v in meds:
            out.append(f'<circle cx="{X(v):.1f}" cy="{y}" r="8" fill="{col}" stroke="{SURF}" stroke-width="2"><title>{v:.3f} ms</title></circle>')
        out.append(text(X(mn), y + 40, f"3 巡の中央値 {m:.3f} ms（最小 {mn:.3f}〜最大 {mx:.3f}）", 18, INK))
    out.append(text(50, 660, "OpenSSL 側は Python から呼ぶので、その呼び出しの手間も含む。2 CPU のコンテナ、arm64。", 17, INK2))
    return "\n".join(out + ["</svg>"])


def hunt(out_dir: Path) -> str:
    runs = [json.loads(p.read_text()) for p in sorted((out_dir / "results/after").glob("hunt-timing-run*.json"))]
    pts = [(pw["first"], pw["hunt_us"], pw["control_us"]) for r in runs for pw in r["passwords"]]
    out = head("SAE の PWE 探索: 何回目で当たっても同じ時間か",
               "点 = 1 パスワードの 21 回の中央値（3 巡分）。縦軸は対数。青 = vibe-supplicant の hunt()、橙 = わざと早く抜ける版（対照）")
    x0, x1, y0, y1 = 140, 900, 620, 150
    maxc = max(p[0] for p in pts)
    lo, hi = 10, 2000
    X = lambda c: x0 + (x1 - x0) * (c - 1) / max(1, maxc - 1)  # noqa: E731
    Y = lambda v: y0 - (y0 - y1) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))  # noqa: E731
    for t in (10, 30, 100, 300, 1000):
        out.append(f'<line x1="{x0}" y1="{Y(t):.1f}" x2="{x1}" y2="{Y(t):.1f}" stroke="{GRID}"/>')
        out.append(text(x0 - 12, Y(t) + 6, f"{t} µs", 16, INK2, "end"))
    for c in range(1, maxc + 1):
        out.append(text(X(c), y0 + 28, c, 16, INK2, "middle"))
    out.append(text((x0 + x1) / 2, y0 + 60, "最初に x 座標が見つかったカウンタ（1 = 1 回目で当たり）", 18, INK2, "middle"))
    import random
    rnd = random.Random(1)
    for c, hu, ct in pts:
        j = rnd.uniform(-10, 10)
        out.append(f'<circle cx="{X(c) + j:.1f}" cy="{Y(ct):.1f}" r="5" fill="{S2}" stroke="{SURF}" stroke-width="1.5"><title>対照 {ct:.1f} µs</title></circle>')
        out.append(f'<circle cx="{X(c) + j:.1f}" cy="{Y(hu):.1f}" r="5" fill="{S1}" stroke="{SURF}" stroke-width="1.5"><title>hunt() {hu:.1f} µs</title></circle>')
    s_hunt = [r["hunt_late_over_early"] for r in runs]
    s_ctl = [r["control_late_over_early"] for r in runs]
    out.append(text(930, Y(800) - 4, "hunt()（40 回必ず回す）", 18, INK, weight=700))
    out.append(text(930, Y(800) + 22, "遅い組÷早い組: " + " / ".join(f"{v:.2f}" for v in s_hunt), 16, INK2))
    out.append(text(930, Y(60) - 4, "早く抜ける版（対照）", 18, INK, weight=700))
    out.append(text(930, Y(60) + 22, "遅い組÷早い組: " + " / ".join(f"{v:.2f}" for v in s_ctl), 16, INK2))
    return "\n".join(out + ["</svg>"])


def charts(run, out_dir: Path) -> dict:
    s = json.loads((Path(out_dir) / "results/after/summary.json").read_text())
    return {"matches": matches(s), "pmk": pmk(s), "hunt": hunt(Path(out_dir))}
