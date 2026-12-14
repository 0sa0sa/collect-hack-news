(() => {
  const box = document.currentScript.closest('.listen');
  const audio = box.querySelector('audio');
  const rates = box.querySelectorAll('[data-rate]');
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
  setRate([...rates].some(b => +b.dataset.rate === saved) ? saved : 1);

  // Follow along: light up the sentence being read. Cues are [start seconds, sentence as the page shows it].
  const data = box.querySelector('.listen-cues');
  if (!follow || !data || !window.CSS || !CSS.highlights) { if (follow) follow.hidden = true; return; }
  // the player sits in the header, so this runs before the body is parsed: wait for it
  const ready = () => {
    const cues = JSON.parse(data.textContent);
    const article = box.closest('article');
    const SKIP = 'figure,nav,pre,table,script,style,button,.listen,.pick-meta,.pick-fit,.pick-source,.pick-origin,.pick-credit,.topics';

    // The article's visible prose as one whitespace-collapsed string, with a map back to text nodes.
    let flat = '';
    const at = [];
    const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT, {
      acceptNode: n => n.parentElement.closest(SKIP) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
    for (let n; (n = walker.nextNode());) {
      const t = n.data;
      for (let i = 0; i < t.length; i++) {
        const space = /\s/.test(t[i]);
        if (space && (flat === '' || flat.endsWith(' '))) continue;
        flat += space ? ' ' : t[i];
        at.push([n, i]);
      }
    }
    const ranges = [];
    let from = 0;
    for (const [start, text] of cues) {
      const i = flat.indexOf(text, from);
      if (i < 0) continue;  // not on the page as written: stay silent rather than light the wrong words
      const r = document.createRange();
      const [a, ai] = at[i], [b, bi] = at[i + text.length - 1];
      r.setStart(a, ai); r.setEnd(b, bi + 1);
      ranges.push({ start, r });
      from = i + text.length;
    }
    if (!ranges.length) { follow.hidden = true; return; }

    const hl = new Highlight();
    CSS.highlights.set('listen-now', hl);
    let on = load('listen-follow') !== '0';
    let cur = -1;
    let userScrolled = 0;
    ['wheel', 'touchmove', 'keydown'].forEach(e => addEventListener(e, () => { userScrolled = Date.now(); }, { passive: true }));

    const show = k => {
      if (k === cur) return;
      cur = k;
      hl.clear();
      if (!on || k < 0) return;
      const r = ranges[k].r;
      hl.add(r);
      const rect = r.getBoundingClientRect();
      const out = rect.top < 72 || rect.bottom > innerHeight - 72;
      if (out && !audio.paused && Date.now() - userScrolled > 4000) {
        scrollBy({ top: rect.top - innerHeight * 0.35, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      }
    };
    const which = t => {  // last cue that has started
      let lo = 0, hi = ranges.length - 1, k = -1;
      while (lo <= hi) { const m = (lo + hi) >> 1; if (ranges[m].start <= t) { k = m; lo = m + 1; } else hi = m - 1; }
      return k;
    };
    let raf = 0;
    const tick = () => { show(which(audio.currentTime)); raf = audio.paused ? 0 : requestAnimationFrame(tick); };
    audio.addEventListener('play', () => { if (!raf) raf = requestAnimationFrame(tick); });
    audio.addEventListener('seeked', tick);
    audio.addEventListener('ended', () => show(-1));

    const setFollow = v => {
      on = v;
      follow.setAttribute('aria-pressed', String(v));
      save('listen-follow', v ? '1' : '0');
      const k = cur; cur = -2; show(audio.currentTime > 0 ? k : -1);
    };
    follow.addEventListener('click', () => setFollow(!on));
    setFollow(on);

    // While listening, tapping a sentence jumps the reading there.
    article.addEventListener('click', e => {
      if (!on || audio.paused || e.target.closest('a,button,audio,' + SKIP)) return;
      const p = document.caretPositionFromPoint ? document.caretPositionFromPoint(e.clientX, e.clientY)
        : document.caretRangeFromPoint && document.caretRangeFromPoint(e.clientX, e.clientY);
      if (!p) return;
      const node = p.offsetNode || p.startContainer, off = p.offset ?? p.startOffset;
      const hit = ranges.findIndex(({ r }) => r.isPointInRange(node, off));
      if (hit >= 0) { audio.currentTime = ranges[hit].start; tick(); }
    });
  };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', ready) : ready();
})();
