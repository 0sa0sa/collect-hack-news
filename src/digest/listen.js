(() => {
  const box = document.currentScript.closest('.listen');
  const audio = box.querySelector('audio');
  const rates = [...box.querySelectorAll('[data-rate]')];
  const mins = box.querySelector('[data-secs]');
  const follow = box.querySelector('[data-follow]');
  const secs = +mins.dataset.secs;
  const load = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const save = (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} };

  const setRate = r => {
    audio.defaultPlaybackRate = audio.playbackRate = r;
    rates.forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.rate === r)));
    mins.textContent = '約 ' + Math.max(1, Math.round(secs / r / 60)) + ' 分';
    save('listen-rate', r);
  };
  rates.forEach(b => b.addEventListener('click', () => setRate(+b.dataset.rate)));
  audio.addEventListener('loadedmetadata', () => { audio.playbackRate = audio.defaultPlaybackRate; });
  const saved = +load('listen-rate') || 1;
  setRate(rates.some(b => +b.dataset.rate === saved) ? saved : 1);

  // Follow along: a soft mark on the sentence being read and an underline under the word being said.
  // Cues are [start s, end s, sentence as the page shows it, [centiseconds from start, per character]].
  const data = box.querySelector('.listen-cues');
  if (!follow || !data || !window.CSS || !CSS.highlights) { if (follow) follow.hidden = true; return; }

  const ready = () => {  // the player sits in the header, so wait for the body to be parsed
    const cues = JSON.parse(data.textContent);
    const article = box.closest('article');
    const SKIP = 'figure,nav,pre,table,script,style,button,.listen,.pick-meta,.pick-fit,.pick-source,.pick-origin,.pick-credit,.topics';

    // The article's visible prose as one whitespace-collapsed string, with a map back to text nodes.
    let flat = '';
    const at = [];
    const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT, {
      acceptNode: n => n.parentElement.closest(SKIP) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
    for (let n; (n = walker.nextNode());) {
      for (let i = 0; i < n.data.length; i++) {
        const space = /\s/.test(n.data[i]);
        if (space && (flat === '' || flat.endsWith(' '))) continue;
        flat += space ? ' ' : n.data[i];
        at.push([n, i]);
      }
    }
    const range = (i, j) => {  // flat[i, j) as a DOM Range
      const r = document.createRange();
      r.setStart(...at[i]);
      const [b, bi] = at[j - 1];
      r.setEnd(b, bi + 1);
      return r;
    };

    const words = new Intl.Segmenter('ja', { granularity: 'word' });
    const sentences = [];
    let from = 0;
    for (const [start, end, text, cs] of cues) {
      const i = flat.indexOf(text, from);
      if (i < 0) continue;  // not on the page as written: stay silent rather than light the wrong words
      from = i + text.length;
      sentences.push({ start, end, i, text, cs, r: null, w: null });
    }
    if (!sentences.length) { follow.hidden = true; return; }
    const sentenceRange = s => s.r || (s.r = range(s.i, s.i + s.text.length));
    const wordsOf = s => s.w || (s.w = [...words.segment(s.text)].filter(w => w.isWordLike)
      .map(w => ({ t: s.start + s.cs[w.index] / 100, a: s.i + w.index, b: s.i + w.index + w.segment.length })));

    const lineHl = new Highlight(), wordHl = new Highlight();
    CSS.highlights.set('listen-line', lineHl);
    CSS.highlights.set('listen-word', wordHl);
    let on = load('listen-follow') !== '0';
    let cur = -1, curWord = null, userScrolled = 0;
    ['wheel', 'touchmove'].forEach(e => addEventListener(e, () => { userScrolled = Date.now(); }, { passive: true }));

    const last = (xs, t, key) => {  // index of the last item whose key is <= t
      let lo = 0, hi = xs.length - 1, k = -1;
      while (lo <= hi) { const m = (lo + hi) >> 1; if (key(xs[m]) <= t) { k = m; lo = m + 1; } else hi = m - 1; }
      return k;
    };
    const keepInView = r => {
      const rect = r.getBoundingClientRect();
      if ((rect.top < 72 || rect.bottom > innerHeight - 72) && Date.now() - userScrolled > 4000) {
        scrollBy({ top: rect.top - innerHeight * 0.35, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      }
    };
    const paint = () => {
      const t = audio.currentTime;
      const k = on && (t > 0 || !audio.paused) ? last(sentences, t, s => s.start) : -1;
      if (k !== cur) {
        cur = k;
        lineHl.clear();
        if (k >= 0) { lineHl.add(sentenceRange(sentences[k])); if (!audio.paused) keepInView(sentences[k].r); }
      }
      const s = sentences[k];
      const w = s && t <= s.end ? wordsOf(s)[last(wordsOf(s), t, x => x.t)] : null;
      if (w !== curWord) {
        curWord = w;
        wordHl.clear();
        if (w) wordHl.add(range(w.a, w.b));
      }
    };
    let raf = 0;
    const loop = () => { paint(); raf = audio.paused ? 0 : requestAnimationFrame(loop); };
    audio.addEventListener('play', () => { if (!raf) raf = requestAnimationFrame(loop); });
    ['seeked', 'pause', 'ended'].forEach(e => audio.addEventListener(e, paint));

    const setFollow = v => {
      on = v;
      follow.setAttribute('aria-pressed', String(v));
      save('listen-follow', v ? '1' : '0');
      cur = -2; curWord = undefined; paint();
    };
    follow.addEventListener('click', () => setFollow(!on));
    setFollow(on);

    const jump = k => {
      k = Math.max(0, Math.min(sentences.length - 1, k));
      audio.currentTime = sentences[k].start;
      userScrolled = 0;
      keepInView(sentenceRange(sentences[k]));
      paint();
    };
    // While listening, tapping a sentence reads from there.
    article.addEventListener('click', e => {
      if (!on || audio.paused || e.target.closest('a,button,audio,' + SKIP)) return;
      const p = document.caretPositionFromPoint ? document.caretPositionFromPoint(e.clientX, e.clientY)
        : document.caretRangeFromPoint && document.caretRangeFromPoint(e.clientX, e.clientY);
      if (!p) return;
      const node = p.offsetNode || p.startContainer, off = p.offset ?? p.startOffset;
      const k = sentences.findIndex(s => sentenceRange(s).isPointInRange(node, off));
      if (k >= 0) jump(k);
    });

    // Keys: ← this sentence again, or the one before if it just began; → next sentence;
    // K or Space play / pause (Space only once listening started); < > slower / faster.
    document.addEventListener('keydown', e => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.target.closest?.('input,textarea,select,[contenteditable]')) return;
      const started = audio.currentTime > 0 || !audio.paused;
      const k = last(sentences, audio.currentTime, s => s.start);
      const rateAt = d => rates[Math.max(0, Math.min(rates.length - 1, rates.findIndex(b => +b.dataset.rate === audio.playbackRate) + d))];
      if (e.key === 'ArrowLeft' && started) {
        jump(k >= 0 && audio.currentTime - sentences[k].start > 1.2 * audio.playbackRate ? k : k - 1);
      } else if (e.key === 'ArrowRight' && started) {
        jump(k + 1);
      } else if (e.key === 'k' || e.key === 'K' || (e.key === ' ' && started)) {
        audio.paused ? audio.play() : audio.pause();
      } else if (e.key === '<' || e.key === '>') {
        rateAt(e.key === '>' ? 1 : -1)?.click();
      } else {
        return;
      }
      e.preventDefault();
    });
  };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', ready) : ready();
})();
