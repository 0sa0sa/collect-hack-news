// Run in the operator's own logged-in Chrome tab (via the chrome-live MCP evaluate_script) on
// https://x.com/i/bookmarks, the likes tab of https://x.com/i/history, or https://x.com/home (Following).
// Scrolls gently and returns reduced article HTML: only external/t.co anchors and the like/repost buttons.
// Post text, names and handles never leave the page. Save the result to private/x-snap/<page>-<time>.json,
// then `uv run digest x ingest` filters it into data/x/.
async () => {
  if (location.pathname === '/home') {
    const tab = [...document.querySelectorAll('[role=tab]')].find(t => /Following|フォロー中/.test(t.innerText));
    if (tab && tab.getAttribute('aria-selected') !== 'true') { tab.click(); await new Promise(r => setTimeout(r, 3000)); }
    window.scrollTo(0, 0);
  }
  const keep = new Map();
  const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
  const grab = () => document.querySelectorAll('article').forEach(a => {
    const links = [...a.querySelectorAll('a[href^="http"]')]
      .filter(x => !/^https?:\/\/(x|twitter)\.com\//.test(x.href) || /^https?:\/\/t\.co\//.test(x.href))
      .map(x => `<a href="${esc(x.href)}">${esc(/^https?:\/\/t\.co\//.test(x.href) ? (x.innerText || '') : '')}</a>`);
    if (!links.length) return;
    // promoted posts are ads, not something the operator chose
    if ([...a.querySelectorAll('span,div')].some(e => !e.childElementCount && /^(Ad|Promoted|プロモーション|広告)$/.test(e.textContent.trim()))) return;
    // X no longer sets data-testid on the action buttons; find them by their aria-label ("61 Likes. Like")
    const btn = (id, re) => { const b = [...a.querySelectorAll('button[aria-label]')].find(e => re.test(e.getAttribute('aria-label')));
      return b ? `<button data-testid="${id}" aria-label="${esc(b.getAttribute('aria-label'))}"></button>` : ''; };
    const html = `<article data-testid="tweet">${links.join('')}${btn('like', /likes?\.|いいね/i)}${btn('retweet', /reposts?\.|リポスト/i)}</article>`;
    keep.set(links.join(''), html);
  });
  for (let i = 0; i < 10; i++) {
    grab();
    window.scrollBy(0, 1800 + Math.random() * 800);
    await new Promise(r => setTimeout(r, 1500 + Math.random() * 2500));
  }
  grab();
  return { page: location.pathname, posts: keep.size, html: [...keep.values()].join('\n') };
}
