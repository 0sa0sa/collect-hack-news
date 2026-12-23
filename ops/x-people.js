// Run in the operator's own logged-in Chrome tab on x.com (chrome-live evaluate_script, with filePath under
// private/x-people/). `uv run digest people js` prints this function with __HANDLES__ and __SINCE__ filled in.
// Visits each tracked profile in the same tab and keeps only that person's own posts newer than SINCE:
// reposts and other people's posts are skipped, so no third party's handle leaves the page.
async () => {
  const HANDLES = __HANDLES__;
  const SINCE = __SINCE__;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const out = { taken_at: new Date().toISOString(), since: SINCE, people: {} };
  for (const h of HANDLES) {
    history.pushState({}, '', '/' + h);
    dispatchEvent(new PopStateEvent('popstate', { state: {} }));
    let status = 'timeout';
    for (let i = 0; i < 30; i++) {
      await sleep(400);
      if (document.querySelector('[data-testid="emptyState"]')) { status = 'missing'; break; }
      const n = document.querySelector('[data-testid="UserName"]');
      if (n && n.innerText.toLowerCase().includes('@' + h.toLowerCase()) && document.querySelector('article')) { status = 'ok'; break; }
    }
    const posts = new Map();
    if (status === 'ok') {
      window.scrollTo(0, 0);
      for (let s = 0; s < 8; s++) {
        let oldest = null;
        document.querySelectorAll('article').forEach(a => {
          const ctx = (a.querySelector('[data-testid="socialContext"]') || {}).innerText || '';
          if (/repost|リポスト/i.test(ctx)) return;
          const pinned = /pinned|固定/i.test(ctx);
          const t = a.querySelector('time');
          const link = t && t.closest('a[href*="/status/"]');
          if (!t || !link) return;
          const m = link.href.match(/^https:\/\/(?:x|twitter)\.com\/([^/]+)\/status\/(\d+)/);
          if (!m || m[1].toLowerCase() !== h.toLowerCase()) return;
          if (!pinned && (!oldest || t.dateTime < oldest)) oldest = t.dateTime;
          if (t.dateTime < SINCE) return;
          const texts = [...a.querySelectorAll('[data-testid="tweetText"]')].map(e => e.innerText.trim());
          const links = [...a.querySelectorAll('a[href^="http"]')]
            .filter(x => !/^https?:\/\/(x|twitter)\.com\//.test(x.href))
            .map(x => ({ url: x.href, text: (x.innerText || '').trim().slice(0, 120) }));
          const like = [...a.querySelectorAll('button[aria-label]')].map(b => b.getAttribute('aria-label'))
            .find(l => /likes?\.|いいね/i.test(l)) || '';
          posts.set(m[2], {
            url: `https://x.com/${h}/status/${m[2]}`, time: t.dateTime, text: texts[0] || '',
            quote: texts[1] || '', links, likes: parseInt((like.match(/[\d,]+/) || ['0'])[0].replace(/,/g, ''), 10),
          });
        });
        if (oldest && oldest < SINCE) break;
        window.scrollBy(0, 1600 + Math.random() * 600);
        await sleep(1500 + Math.random() * 1500);
      }
    }
    out.people[h] = { status, posts: [...posts.values()] };
    await sleep(1000 + Math.random() * 1500);
  }
  return out;
}
