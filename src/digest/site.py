"""Static site generator: data/daily/*.json + content/posts/*.md -> _site/."""
from __future__ import annotations

import json
import os
import re
import shutil
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import markdown

from digest import narrate, slides
from digest.people import GROUPS, JST, Report, load_people, load_reports
from digest.origins import KIND_LABEL
from digest.models import ScoredItem, Topic
from digest.store import MAX_PER_DAY, published, url_key
from digest.summaries import Summary, load_summaries

SITE_TITLE = "Tech Digest"
AVATARS = Path(__file__).parent / "avatars"  # each tracked X account's own icon, <handle lowercased>.<ext>
PICKS_N = 10
TOP_N = 15
SOURCE_LABEL = {"hn": "Hacker News", "lobsters": "Lobsters", "x": "X"}
SOURCE_SHORT = {"hn": "HN", "lobsters": "Lobsters", "x": "X"}


def sources_ja(scored) -> str:
    present = {s.item.source for s in scored}
    return " と ".join(SOURCE_LABEL[k] for k in SOURCE_LABEL if k in present) or "収集元"
VOICE_CREDIT = "VOICEVOX:ずんだもん"  # required by the voice license wherever the voice is used
WEEKDAYS = "月火水木金土日"
FONT_CSS = "https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@500;700&display=swap"
CSS = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")
MODEL_NAME = {"claude-opus-5-5": "Claude Opus 5.5"}
EXCERPT_LEN = 140
LISTEN_RATES = (0.8, 1, 1.5, 2, 2.5, 3)
# speed buttons and follow-along highlighting for the read-aloud player; choices are remembered across pages
LISTEN_JS = (Path(__file__).parent / "listen.js").read_text(encoding="utf-8")
# summaries are model output: no raw HTML, no links or images; everything else is plain Markdown
UNSAFE_MD = ("html", "link", "image_link", "reference", "image_reference", "short_reference",
             "short_image_ref", "autolink", "automail")


def safe_md(text: str) -> str:
    md = markdown.Markdown()
    md.preprocessors.deregister("html_block")
    for name in UNSAFE_MD:
        md.inlinePatterns.deregister(name)
    return md.convert(text)


def safe_md_inline(text: str) -> str:
    return re.sub(r"^<p>|</p>$", "", safe_md(text))


def excerpt(text: str, n: int = EXCERPT_LEN) -> str:
    plain = re.sub(r"[*_`#>]+", "", re.sub(r"\s+", " ", text)).strip()
    return plain if len(plain) <= n else plain[:n].rstrip() + "…"


SENTENCE = re.compile(r"[^。]+?(?:。[」』）)]*|$)")


def sentences(text: str) -> list[str]:
    """Japanese prose -> its sentences, each keeping its 。 (and a closing bracket right after it)."""
    return [m.group(0).strip() for m in SENTENCE.finditer(text.strip()) if m.group(0).strip()]


def ja_date(d: str, year: bool = True) -> str:
    """'2026-12-13' -> '2026年12月13日（日）'."""
    try:
        dt = date.fromisoformat(d)
    except ValueError:
        return d
    head = f"{dt.year}年" if year else ""
    return f"{head}{dt.month}月{dt.day}日（{WEEKDAYS[dt.weekday()]}）"


def norm_base(base: str) -> str:
    base = "/" + base.strip("/")
    return base if base == "/" else base + "/"


@dataclass(frozen=True)
class Post:
    slug: str
    title: str
    date: str
    tags: list[str]
    summary: str
    html: str
    video: str = ""
    poster: str = ""


def load_post(path: Path) -> Post:
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("+++", 2)
    meta = tomllib.loads(front)
    return Post(
        slug=path.stem,
        title=meta["title"],
        date=str(meta.get("date", path.stem[:10]))[:10],
        tags=list(meta.get("tags", [])),
        summary=meta.get("summary", ""),
        html=label_compares(wrap_tables(markdown.markdown(body, extensions=["fenced_code", "tables", "md_in_html"]))),
        video=meta.get("video", ""),
        poster=meta.get("poster", ""),
    )


def wrap_tables(html: str) -> str:
    """Let wide tables scroll sideways on phones instead of stretching the page."""
    html = re.sub(r"<table>", '<div class="table-scroll"><table>', html)
    return html.replace("</table>", "</table></div>")


COMPARE_FIG = re.compile(r'<figure class="compare(?:\s[^"]*)?"([^>]*)>(.*?)</figure>', re.S)
COMPARE_PANE = re.compile(r'<div class="compare-(before|after)"([^>]*)>')


def compare_labels(attrs: str) -> list[str]:
    m = re.search(r'data-labels="([^"]*)"', attrs)
    given = [s.strip() for s in m.group(1).split(",")] if m else []
    return [(given[i] if i < len(given) and given[i] else d) for i, d in enumerate(("Before", "After"))]


def label_compares(html: str) -> str:
    """Stamp each pane of a figure.compare with its visible name, so the no-JS fallback can label it."""
    def figure(fm: re.Match) -> str:
        names = compare_labels(fm.group(1))

        def pane(pm: re.Match) -> str:
            side, attrs = pm.group(1), pm.group(2)
            label = names[side == "after"]
            v = re.search(r'data-variant="([^"]*)"', attrs)
            if v and v.group(1):
                label += " · " + v.group(1)[:1].upper() + v.group(1)[1:]
            return f'<div class="compare-{side}"{attrs} data-label="{label}">'

        return fm.group(0)[:fm.start(2) - fm.start(0)] + COMPARE_PANE.sub(pane, fm.group(2)) + "</figure>"

    return COMPARE_FIG.sub(figure, html)


# Turns each figure.compare into a stacked stage: Before underneath, After clipped from the left at --pos.
# Text (code, terminal output) has nothing to compare across a cut line, so its Split shows both panes side by side.
COMPARE_JS = r"""(()=>{
const E=(t,c,a)=>{const e=document.createElement(t);if(c)e.className=c;for(const k in a||{})e.setAttribute(k,a[k]);return e};
const cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
document.querySelectorAll('figure.compare').forEach((fig,n)=>{
  const panes=[...fig.querySelectorAll(':scope>.compare-before,:scope>.compare-after')];
  if(!panes.length)return;
  const given=(fig.dataset.labels||'').split(',').map(s=>s.trim());
  const L=[given[0]||'Before',given[1]||'After'];
  const variants=(fig.dataset.variants||'').split(',').map(s=>s.trim()).filter(Boolean);
  const stage=E('div','compare-stage'),id='compare-'+(n+1)+'-pos';
  const layers=L.map((name,i)=>{const l=E('div','compare-layer compare-layer-'+(i?'after':'before')),t=E('span','compare-tag');t.textContent=name;l.append(t);return l});
  panes.forEach(p=>layers[+p.classList.contains('compare-after')].prepend(p));
  const range=E('input','compare-range',{type:'range',min:0,max:100,step:1,value:50,id});
  const label=E('label','visually-hidden',{for:id});label.textContent=L[0]+' と '+L[1]+' の境界（右へ動かすと '+L[0]+' が広がる）';
  const handle=E('div','compare-handle',{'aria-hidden':'true'});
  stage.append(...layers,label,range,handle);
  const seg=(name,items,pick)=>{const g=E('div','compare-seg',{role:'group','aria-label':name});
    return [g,items.map(([text,val])=>{const b=E('button','',{type:'button','aria-pressed':'false'});b.textContent=text;b.onclick=()=>pick(val);g.append(b);return [b,val]})]};
  const press=(bs,v)=>bs.forEach(([b,x])=>b.setAttribute('aria-pressed',String(x===v)));
  const bar=E('div','compare-bar');
  const setPos=v=>{v=Math.max(0,Math.min(100,Math.round(v)));range.value=v;stage.style.setProperty('--pos',v+'%');
    range.setAttribute('aria-valuetext',L[0]+' '+v+'%、'+L[1]+' '+(100-v)+'%');stage.classList.toggle('is-sbs',!media&&v>0&&v<100);press(posBtns,v)};
  let vBtns=[];
  if(variants.length>1){const [g,bs]=seg('表示サイズ',variants.map(v=>[cap(v),v]),v=>setVariant(v));vBtns=bs;bar.append(g)}
  const [pg,posBtns]=seg('比較の表示',[[L[0],100],['Split',50],[L[1],0]],setPos);bar.append(pg);
  range.addEventListener('input',()=>setPos(+range.value));
  const media=stage.querySelector('pre,code,textarea')===null;
  stage.classList.toggle('is-text',!media);
  const x2pos=x=>{const r=stage.getBoundingClientRect();return (x-r.left)/r.width*100};
  stage.addEventListener('pointerdown',e=>{
    if(e.button||!(media||handle.contains(e.target)))return;
    e.preventDefault();stage.setPointerCapture(e.pointerId);stage.classList.add('is-dragging');setPos(x2pos(e.clientX));range.focus({preventScroll:true});
    const move=e=>setPos(x2pos(e.clientX)),end=()=>{stage.classList.remove('is-dragging');stage.removeEventListener('pointermove',move)};
    stage.addEventListener('pointermove',move);stage.addEventListener('pointerup',end,{once:true});stage.addEventListener('pointercancel',end,{once:true});
  });
  const pres=[...stage.querySelectorAll('pre')];
  const codeW=()=>{stage.style.removeProperty('--code-w');stage.style.setProperty('--code-w',Math.max(0,...pres.map(p=>p.firstElementChild?p.firstElementChild.offsetWidth:0))+'px')};
  pres.forEach(p=>p.addEventListener('scroll',()=>pres.forEach(o=>{if(o!==p)o.scrollLeft=p.scrollLeft}),{passive:true}));
  const ctl=E('div','compare-media'),play=E('button','',{type:'button'}),seek=E('input','',{type:'range',min:0,max:1000,step:1,value:0,'aria-label':'再生位置'});
  ctl.append(play,seek);ctl.hidden=true;
  let pair=[],off=null;
  const shown=layer=>[...layer.querySelectorAll(':scope>div:not([hidden]) video')];
  const sync=()=>{
    if(off)off.abort();pair.forEach(v=>v.pause());
    const b=shown(layers[0]),a=shown(layers[1]);
    pair=b.length===1&&a.length===1?[b[0],a[0]]:[];ctl.hidden=!pair.length;if(!pair.length)return;
    off=new AbortController();const o={signal:off.signal},[vb,va]=pair;
    pair.forEach(v=>{v.controls=false;v.muted=true;v.playsInline=true});
    const label=()=>{const p=va.paused;play.textContent=p?'▶ 再生':'❚❚ 一時停止';play.setAttribute('aria-label',p?'両方を再生':'両方を一時停止')};
    play.onclick=()=>{if(va.paused){vb.currentTime=va.currentTime;pair.forEach(v=>v.play())}else pair.forEach(v=>v.pause())};
    seek.oninput=()=>{const t=seek.value/1000*(va.duration||0);pair.forEach(v=>{v.currentTime=Math.min(t,v.duration||t)})};
    va.addEventListener('timeupdate',()=>{if(va.duration)seek.value=Math.round(va.currentTime/va.duration*1000);
      if(!va.paused&&Math.abs(vb.currentTime-va.currentTime)>.15&&va.currentTime<(vb.duration||0))vb.currentTime=va.currentTime},o);
    ['play','pause','ended'].forEach(t=>va.addEventListener(t,label,o));
    va.addEventListener('pause',()=>vb.pause(),o);label();
  };
  const fit=()=>{const imgs=[...stage.querySelectorAll(':scope>div>div:not([hidden]) img')];
    const raster=!stage.querySelector(':scope>div>div:not([hidden]) :is(pre,svg,video)')&&imgs.length&&imgs.every(i=>!/\.svg(\?|$)/i.test(i.src));
    const w=raster?Math.max(...imgs.map(i=>+i.getAttribute('width')||i.naturalWidth)):0;stage.style.maxWidth=w?w+2+'px':''};
  stage.querySelectorAll('img').forEach(i=>i.addEventListener('load',fit));
  const setVariant=v=>{panes.forEach(p=>{p.hidden=!!(v&&p.dataset.variant&&p.dataset.variant!==v)});press(vBtns,v);fit();codeW();sync()};
  fig.prepend(bar,stage);stage.after(ctl);fig.classList.add('is-live');
  setPos(50);setVariant(variants.length>1?variants[0]:'');
});
})();"""


VIDEO_REF = re.compile(r'(?:\.\./)*media/([\w.-]+\.mp4)')


class Site:
    def __init__(self, root: Path, out: Path, topics: list[Topic], base: str, site_url: str, video_base: str = ""):
        self.root, self.out, self.topics = root, out, topics
        self.base = norm_base(base)
        self.site_url = site_url.rstrip("/")
        self.video_base = video_base.rstrip("/")
        self.summaries: dict[str, Summary] = {}
        self.narration = narrate.load_manifest(root)

    def u(self, path: str = "") -> str:
        return self.base + path.lstrip("/")

    def abs_u(self, path: str = "") -> str:
        return self.site_url + self.u(path) if self.site_url else self.u(path)

    def page(self, title: str, body: str, kind: str = "") -> str:
        full = SITE_TITLE if title == SITE_TITLE else f"{title} | {SITE_TITLE}"
        return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(full)}</title>
<link rel="icon" href="{self.u('favicon.svg')}" type="image/svg+xml">
<link rel="apple-touch-icon" href="{self.u('apple-touch-icon.png')}">
<link rel="alternate" type="application/atom+xml" title="{SITE_TITLE}" href="{self.u('feed.xml')}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONT_CSS}">
<style>{CSS}</style></head>
<body class="{kind}"><header class="site"><div class="wrap">
<a class="brand" href="{self.u()}">{SITE_TITLE}</a>
<nav><a href="{self.u('people/')}">AI の動向</a><a href="{self.u('archive/')}">アーカイブ</a><a href="{self.u('feed.xml')}">フィード</a></nav>
</div></header>
<main class="wrap">{body}</main>
<footer class="site"><div class="wrap">Hacker News・Lobsters の公開データと、X で見かけた技術記事のリンクから自動で集めています。解説動画の音声は {VOICE_CREDIT}。</div></footer>
{self.compare_script(body)}</body></html>
"""

    @staticmethod
    def compare_script(body: str) -> str:
        return f"<script>{COMPARE_JS}</script>\n" if COMPARE_FIG.search(body) else ""

    def write(self, rel: str, content: str) -> None:
        path = self.out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def item_html(self, rank: int, s: ScoredItem, top_fit: float) -> str:
        i = s.item
        host = urlsplit(i.url).netloc.removeprefix("www.")
        tags = "".join(f"<li>{escape(t)}</li>" for t in s.topics)
        sm = self.summaries.get(url_key(i.url))
        href = self.u(f"picks/{sm.id}/") if sm else i.url
        return (
            f'<li class="item"><span class="rank">{rank}</span>'
            f'<div class="item-body"><a class="title" href="{escape(href)}">{escape(i.title)}</a>'
            + (f'<p class="excerpt"><span class="excerpt-tag">要約</span>{escape(excerpt(sm.summary))}</p>' if sm else "")
            + f'<div class="meta"><span class="src src-{escape(i.source)}" title="{SOURCE_LABEL.get(i.source, i.source)}">'
            f"{SOURCE_SHORT.get(i.source, escape(i.source))}</span>"
            + (f'<a class="host" href="{escape(i.url)}">{escape(host)} ↗</a>' if sm else f'<span class="host">{escape(host)}</span>')
            + (f"<span>{i.points} いいね・{i.comments} 件の投稿</span></div>" if i.source == "x" else
               f"<span>{i.points} ポイント</span>"
               f'<a href="{escape(i.discussion_url)}">議論 {i.comments} 件</a></div>')
            + (f'<ul class="topics">{tags}</ul>' if tags else "")
            + f"</div>{self.fit_html(s, top_fit)}</li>"
        )

    @staticmethod
    def fit_html(s: ScoredItem, top_fit: float) -> str:
        width = 0 if top_fit <= 0 else max(0.0, min(1.0, s.fit / top_fit)) * 100
        return (f'<div class="fit" title="fit（興味との一致度）"><span class="fit-n">{s.fit:.2f}</span>'
                f'<span class="fit-bar"><span style="width:{width:.0f}%"></span></span></div>')

    def pick_page(self, sm: Summary, scored: ScoredItem | None, top_fit: float) -> str:
        host = urlsplit(sm.url).netloc.removeprefix("www.")
        src = escape(sm.source)
        meta = [f'<span class="src src-{src}">{SOURCE_LABEL.get(sm.source, src)}</span>',
                f'<time datetime="{sm.picked_on}">{ja_date(sm.picked_on)}のピック</time>']
        if sm.reading_minutes:
            meta.append(f"<span>元記事は約 {sm.reading_minutes} 分</span>")
        fit = ""
        if scored:
            tags = "".join(f"<li>{escape(t)}</li>" for t in scored.topics)
            fit = (f'<div class="pick-fit">{self.fit_html(scored, top_fit)}'
                   + (f'<ul class="topics">{tags}</ul>' if tags else "") + "</div>")
        o = sm.origin
        origin_box = (
            f'<div class="pick-origin"><span class="pick-origin-label">大元の情報源</span>'
            f'<a href="{escape(o["url"])}">{escape(o["title"])} ↗</a>'
            f'<span class="muted">{KIND_LABEL.get(o["kind"], "")}・{escape(o["publisher"])}'
            + ((f'・約 {o["minutes"]} 分' if o["kind"] == "video" else f'・約 {o["minutes"]} 分で読める') if o.get("minutes") else "")
            + "</span><p>この要約は、元記事だけでなく大元の"
            + ("動画の字幕" if o["kind"] == "video" else KIND_LABEL.get(o["kind"], "情報源"))
            + "も読んで書いています"
            + ("（字幕は自動生成のため、固有名詞などに聞き取りの誤りが残ることがあります）" if o.get("captions") == "auto" else "")
            + "。</p></div>") if o else ""
        source_box = (
            f'<div class="pick-source"><a class="pick-read" href="{escape(sm.url)}">元記事を読む ↗</a>'
            f'<span class="muted">{escape(host)}</span>'
            + (f'<a href="{escape(sm.discussion_url)}">{SOURCE_LABEL.get(sm.source, src)} の議論</a>'
               if sm.discussion_url and sm.discussion_url != sm.url else "")
            + "</div>" + origin_box)
        notice = ('<p class="notice"><strong>本文は取得できませんでした。</strong>'
                  "有料記事・アクセス制限・取得エラーなどで記事を読めなかったため、"
                  "下の要約は議論のコメントだけから書いています。記事の中身は元記事で確かめてください。</p>"
                  if sm.status == "unavailable" else "")
        points = "".join(f"<li>{safe_md_inline(p)}</li>" for p in sm.points)
        sections = [("要約", safe_md(sm.summary)), ("要点", f"<ul>{points}</ul>"),
                    ("あなたにとって", f"<p>{safe_md_inline(sm.why_you)}</p>")]
        diagram = ""
        if sm.diagram_svg:
            cap = escape(sm.diagram_caption or "")
            diagram = (f'<figure class="diagram pick-diagram"><img src="diagram.svg" alt="{cap}">'
                       f"<figcaption>{cap}</figcaption></figure>")
        if sm.discussion:
            sections.append(("議論の傾向", safe_md(sm.discussion)))
        sections.append(("出典", f'<p><a href="{escape(sm.url)}">{escape(sm.title)}</a>（{escape(host)}）</p>'))
        body = "".join(f"<h2>{h}</h2>{html}" for h, html in sections)
        model = MODEL_NAME.get(sm.model, sm.model)
        return (
            f'<article class="post pick"><header class="post-head">'
            f'<div class="pick-meta">{"".join(meta)}</div>'
            f"<h1>{escape(sm.title)}</h1>{fit}{source_box}{self.listen_html(f'pick/{sm.id}')}</header>"
            f"{self.slide_html(f'pick/{sm.id}', sm.title)}{diagram}{notice}"
            f'<div class="post-body">{body}</div>'
            f'<p class="pick-credit">要約: {escape(model)}（自動生成）。元記事と議論を読んで自動で書いた要約です。'
            "誤りが含まれることがあるので、正確な内容は"
            + ("大元の情報源と元記事" if o else "元記事") + "で確かめてください。</p></article>"
        )

    def items_html(self, scored: list[ScoredItem], top_fit: float | None = None, cls: str = "") -> str:
        top = top_fit if top_fit is not None else max((s.fit for s in scored), default=0)
        return f'<ol class="items {cls}">' + "".join(
            self.item_html(n, s, top) for n, s in enumerate(scored, 1)) + "</ol>"

    def media_u(self, name: str) -> str:
        if self.video_base and name.endswith((".mp4", ".mp3")):
            return f"{self.video_base}/{name}"
        return self.u("media/" + name)

    def slide_html(self, key: str, title: str) -> str:
        src = slides.path(self.root, key)
        if not src.exists():
            return ""
        name = src.name
        self.write(f"slides/{name}", src.read_text(encoding="utf-8"))
        url = escape(self.u(f"slides/{name}"))
        return (f'<figure class="slide"><a href="{url}" aria-label="スライドを全画面で開く">'
                f'<img src="{url}" alt="{escape(title)} の概要スライド" width="1280" height="720"></a>'
                "<figcaption>この記事を 1 枚にまとめたスライド</figcaption></figure>")

    @staticmethod
    def figure_strip(html: str) -> tuple[str, str]:
        """Give each diagram in the body an id and list them all at the top of the post."""
        items = []

        def tag(m: re.Match) -> str:
            n = len(items) + 1
            img = re.search(r'<img\b[^>]*\bsrc="([^"]+)"', m.group(0))
            cap = re.search(r"<figcaption>(.*?)</figcaption>", m.group(0), re.S)
            if img:
                text = re.sub(r"<[^>]+>", "", cap.group(1)) if cap else ""
                items.append(f'<li><a href="#fig-{n}"><img src="{img.group(1)}" alt="" loading="lazy" decoding="async">'
                             f'<span><b>図{n}</b>{text}</span></a></li>')
            else:
                items.append("")
            return m.group(0).replace('<figure class="diagram"', f'<figure class="diagram" id="fig-{n}"', 1)

        body = re.sub(r'<figure class="diagram".*?</figure>', tag, html, flags=re.S)
        items = [i for i in items if i]
        if not items:
            return "", body
        return (f'<nav class="figstrip" aria-label="図解の一覧"><h2>図解</h2><ol>{"".join(items)}</ol></nav>', body)

    def listen_html(self, key: str) -> str:
        n = self.narration.get(key)
        if not n:
            return ""
        rates = "".join(f'<button type="button" data-rate="{r}" aria-pressed="{str(r == 1).lower()}">{r}×</button>'
                        for r in LISTEN_RATES)
        cues = ""
        if n.get("cues"):
            cues = ('<script type="application/json" class="listen-cues">'
                    + json.dumps(n["cues"], ensure_ascii=False).replace("</", "<\\/") + "</script>")
        return ('<figure class="listen"><figcaption><span class="listen-label">耳で聞く</span>'
                f'<span class="muted"><span data-secs="{n["seconds"]}">約 {max(1, round(n["seconds"] / 60))} 分</span>'
                f'・読み上げ: {escape(narrate.CREDIT)}（{escape(n["voice"])}）</span></figcaption>'
                f'<audio controls preload="none" src="{escape(self.media_u(n["file"]))}"></audio>'
                f'<div class="listen-controls"><div class="listen-speed" role="group" aria-label="再生速度">{rates}</div>'
                + ('<button type="button" class="listen-follow" data-follow aria-pressed="true">文字を追う</button>' if cues else "")
                + "</div>"
                + ('<p class="listen-keys muted">キー操作: <kbd>←</kbd> 前の文 <kbd>→</kbd> 次の文 '
                   "<kbd>K</kbd> 再生・停止 <kbd>&lt;</kbd> <kbd>&gt;</kbd> 速度</p>" if cues else "")
                + f"{cues}<script>{LISTEN_JS}</script></figure>")

    def videos(self, html: str) -> str:
        """Point mp4 references at the release that hosts them; posts write them as ../../media/x.mp4."""
        if not self.video_base:
            return html
        return VIDEO_REF.sub(lambda m: f"{self.video_base}/{m.group(1)}", html)

    def card_html(self, p: Post) -> str:
        if p.poster:
            thumb = f'<img src="{escape(self.media_u(p.poster))}" alt="" loading="lazy" decoding="async">'
        else:
            dt = date.fromisoformat(p.date) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.date) else None
            thumb = (f'<span class="thumb-date">{dt.month}<small>月</small>{dt.day}<small>日</small></span>'
                     if dt else "")
        badge = '<span class="badge">解説動画</span>' if p.video else ""
        return (
            f'<li class="card"><a href="{self.u(f"posts/{p.slug}/")}">'
            f'<div class="thumb{"" if p.poster else " thumb-empty"}">{thumb}{badge}</div>'
            f'<div class="card-text"><h3>{escape(p.title)}</h3>'
            f'<time datetime="{p.date}">{ja_date(p.date)}</time>'
            + (f'<p>{escape(p.summary)}</p>' if p.summary else "")
            + "</div></a></li>"
        )

    def posts_html(self, posts: list[Post]) -> str:
        if not posts:
            return '<p class="muted">まだ記事はありません。</p>'
        return '<ul class="cards">' + "".join(self.card_html(p) for p in posts) + "</ul>"

    def post_page(self, p: Post) -> str:
        strip, body = self.figure_strip(p.html)
        tags = "".join(f"<li>{escape(t)}</li>" for t in p.tags)
        video = ""
        if p.video:
            poster = f' poster="{escape(self.media_u(p.poster))}"' if p.poster else ""
            video = (
                f'<figure class="explainer"><video controls preload="metadata" playsinline{poster} '
                f'src="{escape(self.media_u(p.video))}"></video>'
                f"<figcaption>解説動画。音声: {VOICE_CREDIT}</figcaption></figure>"
            )
        return (
            f'<article class="post"><header class="post-head">'
            f'<time datetime="{p.date}">{ja_date(p.date)}</time>'
            f"<h1>{escape(p.title)}</h1>"
            + (f'<p class="lede">{escape(p.summary)}</p>' if p.summary else "")
            + (f'<ul class="topics">{tags}</ul>' if tags else "")
            + self.listen_html(f"post/{p.slug}")
            + f"</header>{self.slide_html(f'post/{p.slug}', p.title)}{strip}{video}"
            f"<div class=\"post-body\">{self.videos(body)}</div></article>"
        )

    def avatar(self, handle: str, name: str, cls: str = "avatar") -> str:
        """The account's own X icon (src/digest/avatars/), or its initial on a tinted disc when we have none."""
        f = next(AVATARS.glob(f"{handle.lower()}.*"), None)
        if f:
            return f'<img class="{cls}" src="{self.u("avatars/" + f.name)}" alt="" width="48" height="48" loading="lazy" decoding="async">'
        return f'<span class="{cls} avatar-initial" aria-hidden="true">{escape(name[:1].upper())}</span>'

    def people_page(self, r: Report) -> str:
        def jst(ts: str) -> str:
            t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(JST)
            return f"{t.month}月{t.day}日 {t.hour}:{t.minute:02d}"
        tracked = len(r.people) + len(r.quiet)
        names = {p.handle: p for p in self.people}
        group_of = lambda h: names[h].group if h in names else "engineer"

        def person(p) -> str:
            lines = sentences(p.summary)
            summary = (f'<ul class="person-summary">{"".join(f"<li>{safe_md_inline(x)}</li>" for x in lines)}</ul>'
                       if len(lines) > 1 else safe_md(p.summary))
            return (f'<section class="person" aria-labelledby="p-{escape(p.handle)}">'
                    f'<header class="person-head">{self.avatar(p.handle, p.name)}'
                    f'<div><h3 id="p-{escape(p.handle)}">{escape(p.name)}</h3>'
                    f'<p class="person-meta"><a href="https://x.com/{escape(p.handle)}">@{escape(p.handle)}</a>'
                    f'<span class="muted">{escape(p.about)}</span></p></div>'
                    f'<span class="person-count" title="この期間の技術の投稿">{p.posts}<small>件</small></span></header>'
                    f'{summary}<ul class="person-posts">'
                    + "".join(f'<li><span>{safe_md_inline(h.note)}</span><a class="post-link" href="{escape(h.url)}">投稿 ↗</a></li>'
                              for h in p.highlights)
                    + "</ul></section>")

        people, nav = "", ""
        for group, label in GROUPS.items():
            active = [p for p in r.people if p.group == group]
            quiet = [h for h in r.quiet if group_of(h) == group]
            if not active and not quiet:
                continue
            nav += (f'<li><a href="#g-{group}"><span class="group-dot group-{group}"></span>{label}'
                    f'<span class="muted">{len(active)}/{len(active) + len(quiet)}</span></a></li>')
            chips = "".join(
                f'<li title="{escape(names[h].about if h in names else "")}">'
                f'{self.avatar(h, names[h].name if h in names else h, "avatar avatar-sm")}'
                f'{escape(names[h].name if h in names else h)}</li>' for h in quiet)
            people += (f'<h2 class="people-group group-{group}" id="g-{group}">{label}</h2>' + "".join(person(p) for p in active)
                       + (f'<details class="person-quiet"><summary>この期間に技術の投稿がなかった {len(quiet)} アカウント</summary>'
                          f'<ul class="quiet-list">{chips}</ul></details>' if quiet else ""))
        model = MODEL_NAME.get(r.model, r.model)
        points = "".join(f"<li>{escape(x)}</li>" for x in sentences(r.overview))
        stats = (f'<dl class="stats"><div><dt>追っているアカウント</dt><dd>{tracked}</dd></div>'
                 f'<div><dt>技術の話を書いた</dt><dd>{len(r.people)}</dd></div>'
                 f'<div><dt>技術の投稿</dt><dd>{sum(p.posts for p in r.people)}<small>件</small></dd></div></dl>')
        return (
            f'<article class="post people"><header class="post-head">'
            f'<time datetime="{r.day}">{ja_date(r.day)}</time><h1>AI 企業とエンジニアの動向</h1>'
            f'{stats}<section class="overview" aria-label="今日の要点"><h2>今日の要点</h2><ul>{points}</ul></section>'
            f'<nav class="group-nav" aria-label="グループ"><ul>{nav}</ul></nav>'
            f'<p class="muted period">{jst(r.since)}〜{jst(r.until)}（日本時間）の X の投稿から。</p></header>'
            f'<div class="post-body">{people}</div>'
            f'<p class="pick-credit">要約: {escape(model)}（自動生成）。各アカウント自身の公開投稿だけを読み、リポストと他のアカウントの投稿は含めていません。'
            "アイコンは各アカウントの X のプロフィール画像です。"
            "誤りが含まれることがあるので、正確な内容は元の投稿で確かめてください。</p></article>")

    def avatar_stack(self, r: Report, n: int = 8) -> str:
        shown = r.people[:n]
        more = len(r.people) - len(shown)
        return ('<span class="avatar-stack">' + "".join(self.avatar(p.handle, p.name, "avatar avatar-xs") for p in shown)
                + (f'<span class="avatar-more">+{more}</span>' if more > 0 else "") + "</span>")

    def build(self) -> None:
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        for icon in ("favicon.svg", "apple-touch-icon.png"):
            shutil.copy(Path(__file__).parent / icon, self.out / icon)
        shutil.copytree(AVATARS, self.out / "avatars")
        data_dir = self.root / "data"
        ranked = published(data_dir, self.topics)
        days = list(ranked)
        self.summaries = load_summaries(data_dir)
        self.people = load_people(self.root)
        reports = load_reports(data_dir)
        posts = sorted(
            (load_post(p) for p in (self.root / "content/posts").glob("*.md")),
            key=lambda p: (p.date, p.slug),
            reverse=True,
        )

        for d, scored in ranked.items():
            self.write(f"daily/{d}/index.html", self.page(
                f"{d} のダイジェスト",
                f'<header class="page-head"><h1>{ja_date(d)}のダイジェスト</h1>'
                f'<p class="muted">{len(scored)} 件。前の日までに載せていないものを、興味との一致度（fit）が高い順に並べています（1 日最大 {MAX_PER_DAY} 件）。</p></header>'
                + self.items_html(scored), "daily"))

        for p in posts:
            self.write(f"posts/{p.slug}/index.html", self.page(p.title, self.post_page(p), "post-page"))

        for d, r in reports.items():
            self.write(f"people/{d}/index.html", self.page(f"{d} の AI 企業とエンジニアの動向", self.people_page(r), "post-page"))
        self.write("people/index.html", self.page("AI 企業とエンジニアの動向", (
            '<header class="page-head"><h1>AI 企業とエンジニアの動向</h1>'
            f'<p class="muted">LLM 企業・AI ツールの公式アカウント、形式手法・検証の専門家、エンジニア合わせて {len(self.people)} アカウントが X に書いた技術の話を、毎朝まとめています。</p></header>'
            + ('<ul class="days">' + "".join(
                f'<li><a href="{self.u(f"people/{d}/")}">{ja_date(d)}</a>{self.avatar_stack(r)}<span class="muted">{len(r.people)} アカウント</span></li>'
                for d, r in reports.items()) + "</ul>" if reports else '<p class="muted">まだレポートはありません。</p>')),
            "archive-page"))

        for key, sm in self.summaries.items():
            day = ranked.get(sm.picked_on, [])
            scored = next((s for s in day if url_key(s.item.url) == key), None)
            self.write(f"picks/{sm.id}/index.html", self.page(
                sm.title, self.pick_page(sm, scored, max((s.fit for s in day), default=0)), "pick-page"))
            if sm.diagram_svg:
                self.write(f"picks/{sm.id}/diagram.svg", sm.diagram_svg)

        if days:
            latest = days[0]
            scored = ranked[latest]
            top_fit = max((s.fit for s in scored), default=0)
            by_points = sorted(scored, key=lambda s: -s.item.points)[:TOP_N]
            main = (
                f'<header class="page-head"><h1>{ja_date(latest)}</h1>'
                f'<p class="muted">{sources_ja(scored)} の {len(scored)} 件から、'
                "興味との一致度（fit）で選びました。</p></header>"
                '<section aria-labelledby="picks"><h2 id="picks">あなた向けピック</h2>'
                + self.items_html(scored[:PICKS_N], top_fit)
                + f'<p class="more"><a href="{self.u(f"daily/{latest}/")}">この日の {len(scored)} 件をすべて見る</a></p>'
                "</section>"
            )
            popular = ('<section aria-labelledby="popular"><h2 id="popular">ポイントが多い記事</h2>'
                       + self.items_html(by_points, top_fit, "compact") + "</section>")
        else:
            main = '<header class="page-head"><h1>まだデータがありません</h1><p class="muted">digest collect を実行すると、ここに最新のピックが並びます。</p></header>'
            popular = ""
        aside = '<section aria-labelledby="notes"><h2 id="notes">手を動かした記事</h2>' + self.posts_html(posts) + "</section>"
        if reports:
            d, r = next(iter(reports.items()))
            aside = (f'<section aria-labelledby="people" class="side-people"><h2 id="people">AI 企業とエンジニアの動向</h2>'
                     f'<a class="side-avatars" href="{self.u(f"people/{d}/")}">{self.avatar_stack(r, 10)}</a>'
                     f'<ul class="side-points">{"".join(f"<li>{escape(x)}</li>" for x in sentences(r.overview)[:3])}</ul>'
                     f'<p class="more"><a href="{self.u(f"people/{d}/")}">{ja_date(d, False)}のレポートを読む</a></p></section>') + aside
        body = f'<div class="home"><div class="home-main">{main}</div><aside class="home-side">{aside}{popular}</aside></div>'
        self.write("index.html", self.page(SITE_TITLE, body, "home-page"))

        by_day: dict[str, list[Post]] = {}
        for p in posts:
            by_day.setdefault(p.date, []).append(p)
        archive = '<header class="page-head"><h1>アーカイブ</h1></header><div class="archive">' + "".join(
            f'<section class="day" aria-labelledby="d-{d}"><h2 id="d-{d}">{ja_date(d)}</h2>'
            + (f'<p class="day-digest"><a href="{self.u(f"daily/{d}/")}">この日のダイジェスト {len(ranked[d])} 件</a></p>'
               if d in ranked else "")
            + (f'<p class="day-digest"><a href="{self.u(f"people/{d}/")}">AI 企業とエンジニアの動向 {len(reports[d].people)} アカウント</a></p>'
               if d in reports else "")
            + (self.posts_html(by_day[d]) if d in by_day else "")
            + "</section>"
            for d in sorted(set(ranked) | set(by_day) | set(reports), reverse=True)) + "</div>"
        self.write("archive/index.html", self.page("アーカイブ", archive, "archive-page"))

        self.write("feed.xml", self.feed(days[:30], ranked, posts[:30], list(reports.values())[:30]))

        media = self.root / "content/media"
        if media.is_dir():
            shutil.copytree(media, self.out / "media", ignore=shutil.ignore_patterns("*.mp4", "*.mp3") if self.video_base else None)
        (self.out / ".nojekyll").touch()

    def feed(self, days: list[str], ranked: dict, posts: list[Post], reports: list[Report] = ()) -> str:
        entries = []
        for d in days:
            top = "".join(
                f'<li><a href="{escape(s.item.url)}">{escape(s.item.title)}</a></li>'
                for s in ranked[d][:PICKS_N])
            entries.append((f"{d}T23:59:59Z", f"{d} のダイジェスト", f"daily/{d}/", f"<ol>{top}</ol>"))
        for p in posts:
            entries.append((f"{p.date}T00:00:00Z", p.title, f"posts/{p.slug}/", self.videos(p.html)))
        for r in reports:
            entries.append((r.until[:19] + "Z", f"{r.day} の AI 企業とエンジニアの動向", f"people/{r.day}/", f"<p>{escape(r.overview)}</p>"))
        for sm in sorted(self.summaries.values(), key=lambda s: s.fetched_at, reverse=True)[:30]:
            note = "<p>本文は取得できませんでした。議論のコメントだけから要約しています。</p>" if sm.status == "unavailable" else ""
            entries.append((sm.fetched_at, f"要約: {sm.title}", f"picks/{sm.id}/",
                            f'{note}{safe_md(sm.summary)}<p><a href="{escape(sm.url)}">元記事を読む</a></p>'))
        entries.sort(reverse=True)
        updated = entries[0][0] if entries else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        xml = "".join(
            f"<entry><title>{escape(t)}</title><link href=\"{self.abs_u(path)}\"/>"
            f"<id>{self.abs_u(path)}</id><updated>{ts}</updated>"
            f'<content type="html">{escape(content)}</content></entry>'
            for ts, t, path, content in entries)
        return (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{SITE_TITLE}</title>'
            f'<link href="{self.abs_u()}"/><link rel="self" href="{self.abs_u("feed.xml")}"/>'
            f"<id>{self.abs_u()}</id><updated>{updated}</updated>{xml}</feed>\n"
        )


def build_site(root: Path, out: Path, topics: list[Topic]) -> None:
    Site(root, out, topics, os.environ.get("BASE_URL", "/"), os.environ.get("SITE_URL", ""),
         os.environ.get("VIDEO_BASE_URL", "")).build()
