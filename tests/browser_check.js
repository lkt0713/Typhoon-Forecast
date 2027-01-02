// 用真的瀏覽器操作網站，確認以前回報過、修過的問題沒有跑回來。
//     python tests/browser_site.py /tmp/site && node tests/browser_check.js /tmp/site
// 需要 playwright（CI 用 playwright-core＋內建的 Chrome：CHROME_CHANNEL=chrome）。
// CHECK_ROUTE 可指定一個模組，攔下對外的請求改讀本機檔案（不能連外的環境用）。
const http = require('http'), fs = require('fs'), path = require('path');
const pw = (() => { try { return require('playwright'); } catch (e) { return require('playwright-core'); } })();
const root = path.resolve(process.argv[2] || '.');
const MIME = {html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', png: 'image/png', webp: 'image/webp', svg: 'image/svg+xml', jpg: 'image/jpeg'};
// 每個瀏覽器第一次抓某張圖故意慢 150 毫秒：換圖時有沒有露出底色才看得出來。第二次起立刻給（等於有快取）
const seen = new Set();
const server = http.createServer((q, a) => {
  const key = (q.headers.cookie || '') + q.url, first = !seen.has(key); seen.add(key);
  const p = decodeURIComponent(q.url.split('?')[0]), f = path.join(root, p.endsWith('/') ? p + 'index.html' : p), ext = f.split('.').pop(), img = /png|webp|jpg/.test(ext);
  fs.readFile(f, (e, d) => setTimeout(() => { a.writeHead(e ? 404 : 200, {'content-type': MIME[ext] || 'application/octet-stream', 'cache-control': img ? 'max-age=600' : 'no-cache'}); a.end(e ? '' : d); }, img && first ? 150 : 0));
});
const SIZES = [[1920, 950], [1440, 900], [820, 1180], [390, 844], [320, 640]], STORM = '#/storm/WP912026';

// 以下在網頁裡執行
const helpers = () => {
  window.W = ms => new Promise(r => setTimeout(r, ms));
  window.V = () => document.querySelector('.view.active');
  window.tab = async k => { V().querySelector(`.storm-tab[data-model="${k}"]`).click(); await W(350); };
  // 每張圖的左右邊都要對齊：右緣落在區塊的右緣，寬度全部一樣
  window.ragged = where => {
    const fig = [...V().querySelectorAll('.panel .zoomable, .cmp-stage')].filter(shown).map(f => { const i = [...f.querySelectorAll('img')].find(x => x.naturalWidth) || f, a = i.getBoundingClientRect(), p = f.closest('.panel').getBoundingClientRect(); return {l: Math.round(a.left), r: Math.round(a.right), gap: Math.round(p.right - a.right)}; });
    const off = fig.filter(x => Math.abs(x.gap) > 2 || Math.abs(x.l - fig[0].l) > 2);
    return off.length ? [`${where}：${fig.length} 張圖裡有 ${off.length} 張沒有左右對齊（${fig.map(x => x.l + '–' + x.r).join('、')}）`] : [];
  };
  window.shown = e => !!e.offsetParent && e.getBoundingClientRect().width > 0;
  // 做一件事的同時逐個畫面看：框裡有沒有一張完全不透明的圖。回傳露出底色的畫面數
  window.bare = async (box, act, ms) => {
    let on = true, n = 0;
    const look = () => {
      if (!on) return;
      const ok = [...box.querySelectorAll('.zoomable img')].filter(shown).some(i => { let o = 1; for (let k = i; k && k !== box; k = k.parentElement) o *= +getComputedStyle(k).opacity; return i.complete && i.naturalWidth && o > .99; });
      if (!ok) n++;
      requestAnimationFrame(look);
    };
    look(); await act(); await W(ms); on = false; return n;
  };
};

// 在網頁裡執行：這一頁有哪些區塊；跳到某個區塊後，網址、分頁、位置對不對
const secTools = () => {
  const name = e => (e.dataset.sec || e.id).split('-').pop();
  window.secs = () => [...V().querySelectorAll('[data-sec], [id^="sec-"]')].filter(e => getComputedStyle(e).display !== 'none' && (!location.hash.includes('/archive/WP') || e.closest('.arch-detail'))).map(name).filter((n, i, a) => n !== 'tmap' && a.indexOf(n) === i);
  window.landed = (hash, n) => {
    const el = [...V().querySelectorAll('[data-sec], [id^="sec-"]')].find(e => name(e) === n), box = el && (el.closest('.env-tile, .genesis-panel') || el);
    if (el && getComputedStyle(el).display === 'none') return '';      // 圖抓不到的區塊會自己收起來，跳過去才發現也一樣
    if (location.hash !== hash) return `打開 ${hash}，網址卻變成 ${location.hash}`;
    if (!box || !box.offsetParent) return `打開 ${hash}，區塊沒有顯示`;
    const bars = [...document.querySelectorAll('#site-header, .storm-bar')].map(e => e.getBoundingClientRect()).filter(r => r.height && r.top <= 70 && r.bottom > 0), low = Math.max(0, ...bars.map(r => r.bottom)), top = box.getBoundingClientRect().top;
    const end = scrollY + innerHeight > document.documentElement.scrollHeight - 4;
    return top < low - 2 || (top > low + 115 && !end) ? `打開 ${hash}，區塊上緣在 ${Math.round(top)}px（上方的列到 ${Math.round(low)}px）` : '';
  };
};

(async () => {
  await new Promise(r => server.listen(0, r));
  const url = `http://localhost:${server.address().port}/`, bad = [];
  const browser = await pw.chromium.launch(process.env.CHROME_CHANNEL ? {channel: process.env.CHROME_CHANNEL} : {});
  let visitor = 0;
  const open = async (w, h, lang, hash, opt = {}) => {
    const ctx = await browser.newContext({viewport: {width: w, height: h}, isMobile: w < 900, hasTouch: w < 900, reducedMotion: 'reduce', ...opt});
    if (process.env.CHECK_ROUTE) await require(path.resolve(process.env.CHECK_ROUTE)).route(ctx);
    await ctx.addCookies([{name: 'visitor', value: String(++visitor), url}]);
    await ctx.addInitScript(l => { localStorage.setItem('lang', l); }, lang); await ctx.addInitScript(helpers);
    const page = await ctx.newPage(), say = m => bad.push(`[${w}px ${lang}] ${m}`);
    page.on('pageerror', e => say('程式錯誤：' + e.message));
    await page.goto(url + hash); await page.waitForTimeout(1500);
    return {ctx, page, say};
  };

  // 1. 各種寬度：頁首不位移、分頁維持一排、不左右溢出、播放與暫停圖示只出現一個
  const layout = async (w, h, lang) => {
    const {ctx, page, say} = await open(w, h, lang, STORM);
    const r = await page.evaluate(async () => {
      const o = [], xs = () => [...document.querySelectorAll('header button, header a, header time')].filter(shown).map(e => Math.round(e.getBoundingClientRect().left)).join();
      const a = xs(); document.querySelector('#tz-btn').click(); await W(150); if (xs() !== a) o.push('切換 UTC／臺灣時間時頁首會移動');
      for (const k of ['now', 'track', 'strike', 'intensity', 'score']) {
        await tab(k); V().querySelectorAll('details:not(.note-fold)').forEach(d => { d.open = true; }); await W(250);
        if (document.documentElement.scrollWidth > innerWidth) o.push(`${k}：畫面左右溢出`);
        V().querySelectorAll('img').forEach(i => { i.loading = 'eager'; }); await W(300); o.push(...ragged(k));
        for (const s of V().querySelectorAll('.seg')) { const t = [...s.querySelectorAll('button')].filter(shown).map(b => Math.round(b.getBoundingClientRect().top / 6)); if (new Set(t).size > 1) o.push(`${k}：分頁列折成兩排（${s.innerText.slice(0, 20)}）`); }
        for (const b of V().querySelectorAll('.pc-main, .bm-play')) if (shown(b) && [...b.querySelectorAll('svg')].filter(x => x.getBoundingClientRect().width > 0).length !== 1) o.push(`${k}：播放與暫停圖示不是剛好一個`);
      }
      return o;
    });
    r.forEach(say); await ctx.close();
  };

  // 2. 換圖、拉動畫：不能一閃一閃
  const flashing = async (w, h) => {
    const {ctx, page, say} = await open(w, h, 'zh', STORM, {reducedMotion: 'no-preference'});      // 淡入動畫要開著，閃爍才看得到
    const r = await page.evaluate(async () => {
      const o = [], need = (name, n) => { if (n) o.push(`${name}：有 ${n} 個畫面露出底色（會一閃）`); };
      const swap = async (k, id, name) => {
        await tab(k); const box = V().querySelector(`[id$="-${id}"]`), d = box.closest('details'); if (d) d.open = true; box.scrollIntoView(); await W(700);
        for (const b of [...box.querySelectorAll('.model-tab-btn')].filter(shown).slice(1, 4)) need(name, await bare(box, () => b.click(), 420));
      };
      await swap('now', 'sat', '切換衛星雲圖樣式'); await swap('now', 'steer', '切換導引氣流時數'); await swap('strike', 'strikex', '切換侵襲時段');
      for (const [k, name] of [['track', '路徑圖換模式'], ['strike', '侵襲圖換模式'], ['intensity', '強度圖換模式']]) {
        await tab(k); const pane = [...V().querySelectorAll('.tab-pane')].find(p => p.dataset.model === k), box = pane.querySelector('.seg.mt-linked').closest('.panel'), s = V().querySelector('.model-select'); box.scrollIntoView(); await W(700);
        for (const m of ['GENC', 'ECMWF', 'WN3-C']) need(name, await bare(box, () => { s.value = m; s.dispatchEvent(new Event('change', {bubbles: true})); }, 420));
      }
      await tab('now'); const P = [...V().querySelectorAll('.player')].find(shown); P.scrollIntoView();
      for (let i = 0; i < 40 && !P.querySelector('.frame-stage.buffered'); i++) await W(250);
      const t = P.querySelector('.timeline');
      need('拉動畫的時間軸', await bare(P, async () => { for (let i = 0; i < 75; i++) { t.value = Math.round((1 - Math.abs(i % 30 - 15) / 15) * 17); t.dispatchEvent(new Event('input', {bubbles: true})); await W(40); } t.value = 5; t.dispatchEvent(new Event('input', {bubbles: true})); }, 300));
      if (!/005\.webp/.test(P.querySelector('.is-front').src)) o.push('拉動畫的時間軸：沒有停在放手的那一格');
      return o;
    });
    r.forEach(say); await ctx.close();
  };

  // 3. 大地圖、我的位置、校驗、自動更新
  const storm = async (w, h) => {
    const {ctx, page, say} = await open(w, h, 'zh', STORM);
    // 網站剛建好，頁面要過 12 分鐘才會去看有沒有更新：把瀏覽器的時鐘撥快一小時
    await page.addInitScript(() => { const now = Date.now.bind(Date); Date.now = () => now() + 36e5; }); await page.reload(); await page.waitForTimeout(1500);
    let bump = true; await page.route('**/status.json*', r => r.fulfill({json: {updated: bump ? '2099-01-01T00:00:00+08:00' : ''}}));
    (await page.evaluate(async () => {
      const o = [], q = s => V().querySelector(s), bm = [...V().querySelectorAll('.bm-models button')];
      if (bm.length !== 5) return ['大地圖沒有載入'];
      if (!/^\d+\/\d\d \d\dZ$/.test(q('.bm-when').textContent)) o.push('大地圖的時間不是 UTC：' + q('.bm-when').textContent);
      // 模式比較：選到的每個模式都要畫出成員
      bm[0].click(); await W(300); q('.bm-show [data-k=mean]').click(); await W(300);
      const c = q('.bm-tracks'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
      for (const b of [...V().querySelectorAll('.bm-models button')].slice(1)) {
        const k = b.style.getPropertyValue('--c').trim(), [R, G, B] = [1, 3, 5].map(i => parseInt(k.slice(i, i + 2), 16)); let n = 0;
        for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 120 && Math.abs(d[i] - R) + Math.abs(d[i + 1] - G) + Math.abs(d[i + 2] - B) < 30) n++;
        if (n < 8) o.push(`模式比較沒有畫出 ${b.textContent} 的成員`);
      }
      q('.bm-show [data-k=mean]').click(); q('.bm-models button').click(); await W(300);
      // 換起報時間：時間軸的長度要跟著換
      const len = () => +q('.bm-plume').getAttribute('aria-valuemax'), a = len(); V().querySelectorAll('.bm-runs button')[1].click(); await W(500); if (len() === a) o.push('換起報時間後，時間軸長度沒有更新'); V().querySelectorAll('.bm-runs button')[0].click(); await W(400);
      // 我的位置
      await tab('strike'); const m = q('[id$="-mine"]'); m.scrollIntoView(); await W(700); const s = m.querySelector('select'); s.selectedIndex = 2; s.dispatchEvent(new Event('change', {bubbles: true})); await W(500); if (m.querySelectorAll('tr').length < 4) o.push('「我的位置」算不出結果');
      // 校驗分頁裡的鈕不能把整頁切走
      await tab('score'); await W(600); const pane = [...V().querySelectorAll('.tab-pane')].find(p => p.dataset.model === 'score');
      for (const b of [...pane.querySelectorAll('button[role=tab]')].filter(shown)) { b.click(); await W(40); if (pane.style.display === 'none') { o.push(`按「${b.textContent.trim()}」跳到別的分頁`); await tab('score'); } }
      return o;
    })).forEach(say);
    // 拖曳時間（觸控用手指）
    const plume = await page.$('.view.active .bm-plume'); await plume.scrollIntoViewIfNeeded(); const B = await plume.boundingBox(), y = B.y + B.height / 2, now = () => plume.getAttribute('aria-valuenow'), t0 = +await now();
    if (w < 900) { const cdp = await ctx.newCDPSession(page), T = (type, x) => cdp.send('Input.dispatchTouchEvent', {type, touchPoints: x ? [{x, y}] : []}); await T('touchStart', B.x + 60); for (let i = 1; i <= 8; i++) await T('touchMove', B.x + 60 + i * (B.width - 100) / 8); await T('touchEnd'); }
    else { await page.mouse.move(B.x + 80, y); await page.mouse.down(); await page.mouse.move(B.x + B.width - 60, y, {steps: 8}); await page.mouse.up(); }
    await page.waitForTimeout(200); if (+await now() < t0 + 30) say('大地圖的時間拖不動');
    // 自動更新後接著看：模式、時間、分頁、展開的區塊都要留著
    const state = () => page.evaluate(() => [V().querySelector('.bm-models [aria-pressed=true]').textContent, V().querySelector('.bm-when').textContent, V().querySelector('.storm-tab.active').dataset.model, (V().querySelector('.env-tile') || {}).open].join(' ｜ '));
    await page.evaluate(async () => { await tab('now'); V().querySelector('.env-tile summary').click(); V().querySelectorAll('.bm-models button')[2].click(); await W(400); });
    const before = await state(); await Promise.all([page.waitForNavigation(), page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))]); bump = false; await page.waitForTimeout(1500);
    const after = await state(); if (after !== before) say(`自動更新後沒有接著看：${before} → ${after}`);
    await ctx.close();
  };

  // 4. 其他頁：兩顆颱風都在首頁、生成潛勢比較、歷史
  const others = async (w, h) => {
    const {ctx, page, say} = await open(w, h, 'zh', '');
    (await page.evaluate(async () => {
      const o = [], go = async r => { location.hash = r; await W(900); if (document.documentElement.scrollWidth > innerWidth) o.push(`${r} 左右溢出`); };
      for (const id of ['WP912026', 'WP922026']) if (![...V().querySelectorAll(`a[href="#/storm/${id}"]`)].some(shown)) o.push(`首頁沒有列出 ${id}`);
      await go('#/genesis'); o.push(...ragged('生成潛勢')); document.querySelector('#gen-compare-btn').click(); await W(500); o.push(...ragged('生成潛勢比較')); const i = document.querySelector('.cmp-top img'), s = document.querySelector('#cmp-a'), a = i.src; s.selectedIndex = 2; s.dispatchEvent(new Event('change')); await W(500); if (i.src === a || !i.naturalWidth) o.push('生成潛勢比較換不了圖');
      await go('#/archive'); for (const c of V().querySelectorAll('.arch-fig')) { const y = [...c.children].filter(shown).map(e => { const k = document.createElement('span'); k.style.cssText = 'display:inline-block;width:0;height:0'; e.appendChild(k); const v = k.getBoundingClientRect().bottom; k.remove(); return v; }); if (Math.max(...y) - Math.min(...y) > 1) o.push('歷史卡片的文字沒有對齊'); }
      await go('#/about'); return o;
    })).forEach(say); await ctx.close();
  };

  // 5. 每個區塊都有網址：打開就到那裡、捲動時網址跟著變、連結鈕複製得到、按上一頁回得來
  const links = async (w, h) => {
    const {ctx, page, say} = await open(w, h, 'zh', '#/about/notice', {permissions: ['clipboard-read', 'clipboard-write'], serviceWorkers: 'block'}), wait = ms => page.waitForTimeout(ms);
    await page.evaluate(secTools); const at = (x, n) => page.evaluate(([x, n]) => landed(x, n), [x, n]).then(m => m && say(m));
    await at('#/about/notice', 'notice');
    // 網路慢、內容晚到，也要停在網址指的那一區
    await page.route('**/archive/*_trend.html', r => setTimeout(() => r.continue(), 2000)); await ctx.addInitScript(secTools); await page.goto(url + '?slow#/archive/WP292026/trend'); await wait(3200); await at('#/archive/WP292026/trend', 'trend');
    if (await page.evaluate(() => [...V().querySelectorAll('.panel, .arch-trend, .arch-showdown')].some(e => e.querySelectorAll(':scope > .sec-t, :scope > .panel-header .sec-link').length > 1 || e.id === 'sec-season' && e.querySelectorAll('.sec-link').length > 1))) say('同一個區塊出現兩個連結鈕');
    for (const base of [STORM, '#/genesis', '#/archive/WP292026', '#/about']) {
      await page.evaluate(x => { location.hash = x; }, base); await wait(base.includes('/WP29') ? 1500 : 700);
      for (const n of await page.evaluate(() => secs())) { await page.evaluate(x => { location.hash = x; }, `${base}/${n}`); await wait(360); await at(`${base}/${n}`, n); }
    }
    (await page.evaluate(async base => {
      const o = [], is = (want, what) => { if (location.hash !== want) o.push(`${what}，網址是 ${location.hash}，應該是 ${want}`); };
      location.hash = base; await W(500); scrollTo(0, 0); await W(300); await tab('track'); is(base + '/track', '切到路徑分頁'); await tab('now'); is(base, '切回概況分頁');
      location.hash = '#/about'; await W(500); const n = history.length;
      document.querySelector('#changelog').scrollIntoView(); await W(300); is('#/about/changelog', '捲到更新內容'); scrollTo(0, 0); await W(300); is('#/about', '捲回最上面');
      if (history.length !== n) o.push('捲動時多了上一頁的紀錄');
      V().querySelector('[data-sec=alerts] .sec-link').click(); await W(200); const c = await navigator.clipboard.readText(); if (!c.endsWith('#/about/alerts') || !document.querySelector('.toast.on')) o.push(`連結鈕複製到「${c}」`);
      location.hash = '#/genesis'; await W(400); history.back(); await W(600); is('#/about/alerts', '按上一頁'); return o;
    }, STORM)).forEach(say);
    await ctx.close();
  };

  const jobs = [() => links(1440, 900), () => links(390, 844), ...SIZES.flatMap(([w, h]) => ['zh', 'en'].map(l => () => layout(w, h, l))), () => flashing(1440, 900), () => flashing(390, 844), () => storm(1440, 900), () => storm(390, 844), () => others(1440, 900), () => others(390, 844)];
  const next = async () => { for (let j; (j = jobs.shift());) await j().catch(e => bad.push('測試中斷：' + String(e.message).split('\n')[0])); };
  await Promise.all([next(), next(), next()]);
  await browser.close(); server.close();
  [...new Set(bad)].forEach(b => console.log('FAIL:', b)); console.log('[BROWSER]', bad.length ? `${bad.length} 個問題` : 'OK');
  process.exit(bad.length ? 1 : 0);
})();
