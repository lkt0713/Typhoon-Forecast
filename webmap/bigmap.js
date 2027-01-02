// 颱風頁最上面的大地圖：系集路徑＋強度圖（強度圖就是時間軸）。資料是 WP…_Tracks.json（最新）與 WP…_Tracks_YYYYMMDDHH.json（前幾期）
import {px, py, need, onCoast, paintLand, levelOf, ready} from './coast.js';
const CAT = [['TD', 0, '#8A97A6'], ['TS', 35, '#2E86C8'], ['Cat 1', 64, '#1FA97E'], ['Cat 2', 83, '#E0AC2B'], ['Cat 3', 96, '#EE7A22'], ['Cat 4', 113, '#DC3A4E'], ['Cat 5', 137, '#A548C8']];
const INK = ['#9AA6B4', '#4FA3E3', '#2CC595', '#E0AC2B', '#F58A38', '#F2596B', '#C27BE0'];      // 同一組強度色，字用的亮一點
const MC = {'WN3-C': '#9C7BFF', 'WN2-C r2': '#4C86FF', 'WN2-C r1': '#22C7DE', 'GENC': '#8BC53F', 'AIFS': '#F06CE0', 'ECMWF': '#FF5148', 'AIGFS': '#1FBF8A', 'GFS': '#FFB020'};
const MORE = ['#0EA5E9', '#F97316', '#94A3B8', '#CA8A04'], ENS = {AIFS: 'AIFS-ENS', ECMWF: 'ECMWF-ENS', AIGFS: 'AIGEFS', GFS: 'GEFS'};
const CITY = [['tp', 25.04, 121.56, '臺北', 'Taipei'], ['ty', 35.68, 139.69, '東京', 'Tokyo'], ['nh', 26.21, 127.68, '那霸', 'Naha'], ['gu', 13.44, 144.79, '關島', 'Guam'], ['sh', 31.23, 121.47, '上海', 'Shanghai'],
  ['cc', 27.09, 142.19, '父島', 'Chichijima'], ['sp', 15.19, 145.75, '塞班', 'Saipan'], ['mn', 14.60, 120.98, '馬尼拉', 'Manila'], ['hk', 22.30, 114.17, '香港', 'Hong Kong'], ['fk', 33.59, 130.40, '福岡', 'Fukuoka'],
  ['is', 24.34, 124.16, '石垣', 'Ishigaki'], ['iw', 24.78, 141.32, '硫磺島', 'Iwo Jima'], ['se', 37.57, 126.98, '首爾', 'Seoul'], ['ks', 22.62, 120.30, '高雄', 'Kaohsiung'], ['hl', 23.98, 121.60, '花蓮', 'Hualien'],
  ['tc', 24.15, 120.67, '臺中', 'Taichung'], ['hc', 22.00, 120.74, '恆春', 'Hengchun'], ['am', 28.38, 129.49, '奄美', 'Amami'], ['xm', 24.48, 118.09, '廈門', 'Xiamen'],
  ['dn', 16.05, 108.20, '峴港', 'Da Nang'], ['hn', 20.02, 110.35, '海口', 'Haikou'], ['sk', 43.06, 141.35, '札幌', 'Sapporo'], ['os', 34.69, 135.50, '大阪', 'Osaka'], ['ya', 9.51, 138.13, '雅浦', 'Yap'], ['pl', 7.50, 134.62, '帛琉', 'Palau']];
const T = {
  zh: {all: '模式比較', models: '選擇模式', runs: '選擇起報時間', show: '地圖顯示', members: '成員', mean: '平均', det: '決定報', latest: '最新', play: '播放', pause: '暫停', zin: '放大', zout: '縮小', fit: '回到整條路徑',
    say: (a, n, m, lo, hi) => `還有 ${a}/${n} 個成員，風速中位數 ${m} kt，八成在 ${lo}–${hi}`, sayAll: (k, a, n, lo, hi) => `${k} 個模式還有 ${a}/${n} 個成員，風速中位數 ${lo === hi ? lo : lo + '–' + hi} kt`, sayNone: '這個時間已經沒有成員的資料',
    hint: '點地圖上任何地方，看有多少成員會經過。', clear: '清除', here: (a, b) => `${a}°N ${b}`,
    pct: (k, n) => `${n} 個成員裡有 <b>${k} 個</b>的中心會通過 1°（約 111 公里）以內。`, arr: (m, a, b, w) => `抵達時間的中位數是 <b>${m}</b>，中間一半落在 ${a} 到 ${b}；那時風速約 <b>${w} kt</b>。`, arr1: (m, w) => `抵達時間約 <b>${m}</b>，那時風速約 <b>${w} kt</b>。`,
    brief: (a, b) => `多在 ${a} 到 ${b} 抵達`, brief1: m => `約 ${m} 抵達`, of: (k, n, w) => k ? `${k}/${n} 個成員通過，那時約 ${w} kt` : `${n} 個成員都沒有通過 1° 以內`,
    zero: n => `${n} 個成員的中心都沒有通過 1°（約 111 公里）以內。`, allm: s => `${s}：通過 1° 以內的成員`, allp: '中心通過 1°（約 111 公里）以內的成員比例', slider: '預報時間', valuetext: (h, t, s) => `${h} 小時後，${t}。${s}`, map: '互動路徑地圖，方向鍵可移動',
    credit: '時間都是 UTC。海岸線：GSHHG', fail: '預報資料讀不到，請重新整理。', arrive: '抵達', na: '這一期還沒有這個模式'},
  en: {all: 'Compare models', models: 'Choose a model', runs: 'Choose a run', show: 'Show on map', members: 'Members', mean: 'Mean', det: 'Deterministic', latest: 'latest', play: 'Play', pause: 'Pause', zin: 'Zoom in', zout: 'Zoom out', fit: 'Show the whole track',
    say: (a, n, m, lo, hi) => `${a}/${n} members left, median wind ${m} kt, 80% in ${lo}–${hi}`, sayAll: (k, a, n, lo, hi) => `${a}/${n} members left in ${k} model${k > 1 ? 's' : ''}, median winds ${lo === hi ? lo : lo + '–' + hi} kt`, sayNone: 'No member reaches this time',
    hint: 'Tap anywhere on the map to see how many members pass it.', clear: 'Clear', here: (a, b) => `${a}°N ${b}`,
    pct: (k, n) => `<b>${k} of ${n}</b> members bring the center within 1° (about 111 km).`, arr: (m, a, b, w) => `Median arrival is <b>${m}</b>. The middle half arrive from ${a} to ${b}, with winds near <b>${w} kt</b>.`, arr1: (m, w) => `Arrival is near <b>${m}</b>, with winds near <b>${w} kt</b>.`,
    brief: (a, b) => `Mostly ${a} to ${b}`, brief1: m => `Near ${m}`, of: (k, n, w) => k ? `${k}/${n} members pass, near ${w} kt` : `None of ${n} members pass within 1°`,
    zero: n => `None of the ${n} members bring the center within 1° (about 111 km).`, allm: s => `${s}: members within 1°`, allp: 'Share of members whose center passes within 1° (about 111 km)', slider: 'Forecast time', valuetext: (h, t, s) => `${h} hours ahead, ${t}. ${s}`, map: 'Interactive track map, arrow keys pan',
    credit: 'All times are UTC. Coastline: GSHHG', fail: 'The forecast data did not load. Reload the page.', arrive: 'Arrival', na: 'This model has no forecast in this run'}
};
const PI = Math.PI, H1 = 36e5, FONT = '"Chiron GoRound TC","PingFang TC","Microsoft JhengHei",sans-serif';
const catI = k => { let i = 0; for (let j = 1; j < 7; j++) if (k >= CAT[j][1]) i = j; return i; }, colOf = k => CAT[catI(k)][2];
const q = (a, p) => { if (!a.length) return NaN; const s = [...a].sort((x, y) => x - y), i = (s.length - 1) * p, f = Math.floor(i); return s[f] + (s[Math.min(f + 1, s.length - 1)] - s[f]) * (i - f); };
const z2 = n => String(n).padStart(2, '0'), esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
// 時間一律用 UTC，和圖片、表格裡的時間一致；頁首的時區鈕只管「更新於」那個時間（#51）
const runLabel = ms => { const d = new Date(ms); return `${d.getUTCMonth() + 1}/${z2(d.getUTCDate())} ${z2(d.getUTCHours())}Z`; };
const east = lon => lon < 0 ? lon + 360 : lon, lonTxt = lon => lon > 180 ? `${(360 - lon).toFixed(1)}°W` : `${lon.toFixed(1)}°E`;
/** 某成員在 t 小時的 [lat, lon, kt]；超出資料長度回傳 null */
function posAt(m, t) {
  const a = m.p; if (t < a[0][3] || t > a[a.length - 1][3]) return null;
  let i = 0; while (i < a.length - 2 && a[i + 1][3] < t) i++;
  const p = a[i], n = a[i + 1], f = (t - p[3]) / (n[3] - p[3] || 1);
  return [p[0] + (n[0] - p[0]) * f, p[1] + (n[1] - p[1]) * f, p[2] + (n[2] - p[2]) * f];
}
/** 中心第一次進入 1° 範圍的時間與風速（和網站侵襲機率同一個定義：經緯度平面上 1°） */
function firstHit(a, lat, lon) {
  for (let i = 0; i < a.length - 1; i++) {
    const p = a[i], n = a[i + 1], x = p[1] - lon, y = p[0] - lat, dx = n[1] - p[1], dy = n[0] - p[0];
    if (x * x + y * y <= 1) return [p[3], p[2]];
    const A = dx * dx + dy * dy, B = x * dx + y * dy, C = x * x + y * y - 1, D = B * B - A * C;
    if (A > 0 && D >= 0) { const f = (-B - Math.sqrt(D)) / A; if (f >= 0 && f <= 1) return [p[3] + (n[3] - p[3]) * f, p[2] + (n[2] - p[2]) * f]; }
  }
  const e = a[a.length - 1]; return Math.hypot(e[0] - lat, e[1] - lon) <= 1 ? [e[3], e[2]] : null;
}
const line = raw => { const p = (raw || []).filter(x => x[2] != null).map(x => [x[0], east(x[1]), x[2], x[3]]); return p.length > 1 ? {p, w: p.map(x => [px(x[1]), py(x[0])])} : null; };
/** 各模式不一定同一期：單看一個模式時用它自己的起報時間，比較時全部換算到最新那一期的時間軸 */
function prep(d) {
  const at = n => Date.parse((d.inits || {})[n] || d.init); d.names = Object.keys(d.models).filter(n => (d.models[n].members || []).length);
  d.ref = Math.max(...d.names.map(at));
  for (const n of d.names) {
    const M = d.models[n]; M.t0 = at(n); M.n = M.members.length; M.own = M.members.map((r, i) => { const m = line(r); if (m) m.i = i + 1; return m; }).filter(Boolean);
    const last = m => m.p[m.p.length - 1][3], av = line((M.mean || []).filter(x => x[2] != null && M.own.filter(m => last(m) >= x[3]).length >= M.own.length / 2));
    const shift = (m, h) => m && {i: m.i, p: h ? m.p.map(x => [x[0], x[1], x[2], x[3] + h]) : m.p, w: m.w}, off = (M.t0 - d.ref) / H1, D = line(M.det), dt = Date.parse(M.det_init || d.init);
    M.one = {list: M.own, avg: av, det: shift(D, (dt - M.t0) / H1), t0: M.t0};
    M.cmp = off ? {list: M.own.map(m => shift(m, off)), avg: shift(av, off), det: shift(D, (dt - d.ref) / H1), t0: d.ref} : {...M.one, det: shift(D, (dt - d.ref) / H1)};
  }
  return d;
}

export async function init(box, L, opt = {}) {
  const $ = s => box.querySelector('.bm-' + s), el = {}; for (const k of ['box', 'map', 'base', 'tracks', 'zoom', 'models', 'place', 'play', 'when', 'say', 'show', 'plume', 'pc', 'runs', 'credit', 'head', 'now']) el[k] = $(k);
  const root = document.documentElement, still = matchMedia('(prefers-reduced-motion:reduce)').matches, zh = () => root.lang.startsWith('zh'), L10 = () => T[zh() ? 'zh' : 'en'], cname = c => c[zh() ? 3 : 4], phone = () => innerWidth <= 760;
  const obs = JSON.parse(box.dataset.obs || '[]').filter(o => o[1] != null && o[2] != null).map(o => [Date.parse(o[0]), o[1], east(o[2]), o[3]]);
  const st = {cmp: false, picks: new Set(), model: null, run: null, t: 72, members: true, mean: true, det: false, place: null, play: false, reveal: 1};
  let latest, data, sel = [], maxT = 120, map, W = 0, H = 0, dpr = 1, full = [], baseKey = '', cityShown = [], zones = [], ideas = [];
  const KEEP = 'bigmap:' + box.dataset.src; let kept = null; try { kept = JSON.parse(sessionStorage.getItem(KEEP)); sessionStorage.removeItem(KEEP); } catch (e) {}
  const cache = new Map(), nm = n => ENS[n] || n, col = n => MC[n] || MORE[Math.max(0, latest.names.filter(x => !MC[x]).indexOf(n)) % MORE.length];
  const get = async iso => { const u = iso ? box.dataset.src.replace(/\.json/, `_${iso.slice(0, 13).replace(/[-T]/g, '')}.json`) : box.dataset.src; if (!cache.has(u)) cache.set(u, prep(await (await fetch(u)).json())); return cache.get(u); };
  const cmp = () => st.cmp, names = () => cmp() ? data.names.filter(n => st.picks.has(n)) : [st.model], R = n => data.models[n][cmp() ? 'cmp' : 'one'];
  const T0 = () => cmp() ? data.ref : data.models[st.model].t0, at = h => runLabel(T0() + Math.round(h) * H1), restT = () => maxT >= 200 ? 72 : 24;

  function pick() {
    const P = st.place;
    for (const n of names()) { const r = R(n); r.hits = []; for (const m of r.list) { m.c = col(n); m.hit = P ? firstHit(m.p, P.lat, P.lon) : null; if (m.hit) r.hits.push(m); } }
    sel = names().flatMap(n => R(n).list);
    maxT = Math.min(384, Math.max(24, ...data.names.flatMap(n => data.models[n].own.map(m => m.p[m.p.length - 1][3])))); st.t = Math.min(st.t, maxT); paths(); plumeStatic();
  }
  /** 依強度（或模式）分組的整條路徑，座標是 zoom 0 的墨卡托 */
  function paths() {
    const P = st.place, by = new Map(), add = (k, a, b) => { let o = by.get(k); if (!o) by.set(k, o = new Path2D()); o.moveTo(a[0], a[1]); o.lineTo(b[0], b[1]); };
    for (const m of sel) for (let i = 0; i < m.w.length - 1; i++) add(P && !m.hit ? 'x' : cmp() ? m.c : colOf((m.p[i][2] + m.p[i + 1][2]) / 2), m.w[i], m.w[i + 1]);
    full = [...by].sort((a, b) => (b[0] === 'x') - (a[0] === 'x'));
  }
  /** 沒選地點時建議三個：成員通過最多的；都沒有就挑離平均路徑最近的 */
  function suggest() {
    const ms = data.names.flatMap(n => data.models[n].own), av = data.names.map(n => data.models[n].one.avg).filter(Boolean).flatMap(a => a.p);
    ideas = CITY.map(c => [c, ms.filter(m => firstHit(m.p, c[1], c[2])).length, Math.min(...av.map(p => Math.hypot(p[0] - c[1], p[1] - c[2])))]).sort((a, b) => b[1] - a[1] || a[2] - b[2]).slice(0, 3).map(x => x[0]);
  }
  function sizeMap() { const b = el.box.getBoundingClientRect(); W = b.width; H = b.height; dpr = Math.min(devicePixelRatio || 1, 2); baseKey = ''; for (const c of [el.tracks, el.base]) { c.width = W * dpr; c.height = H * dpr; } }
  const zone = () => { const o = el.box.getBoundingClientRect(); zones = [box.querySelector('.bm-storms'), el.now, el.models, el.place].filter(Boolean).map(e => { const r = e.getBoundingClientRect(); return [r.left - o.left - 4, r.top - o.top - 2, r.right - o.left + 4, r.bottom - o.top + 2]; }); };
  const view = () => { const z = map.getZoom(), o = map.getPixelBounds().min; return {s: 2 ** z, x: o.x, y: o.y, z}; };
  function drawBase(v) {
    const k = levelOf(v.z); need(k); if (k === 'c') need('b');
    const key = [k, ready(k), ready('b'), v.x, v.y, v.z, W, H].join(); if (key === baseKey) return; baseKey = key; paintLand(el.base.getContext('2d'), v, W, H, dpr);
  }
  function drawMap() {
    if (!data || !W) return;
    const g = el.tracks.getContext('2d'), v = view(), D = dpr, one = 1 / v.s, P = st.place, t = st.t, ghost = st.reveal;
    const world = () => g.setTransform(v.s * D, 0, 0, v.s * D, -v.x * D, -v.y * D), screen = () => g.setTransform(D, 0, 0, D, 0, 0), pt = p => [px(p[1]) * v.s - v.x, py(p[0]) * v.s - v.y];
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, g.canvas.width, g.canvas.height); g.lineJoin = g.lineCap = 'round'; g.globalAlpha = 1; drawBase(v); world();
    g.strokeStyle = '#fff'; g.lineWidth = 1.4 * one; g.beginPath(); obs.filter(o => o[0] <= T0()).forEach((o, i) => g[i ? 'lineTo' : 'moveTo'](px(o[2]), py(o[1]))); g.stroke();
    const few = names().length <= 2;
    if (st.members) {                     // 整條預報淡、到目前時間為止的部分濃
      g.lineWidth = (cmp() ? .8 : 1.15) * one;
      for (const [c, p] of full) { g.strokeStyle = c === 'x' ? '#666' : cmp() && !P && !few ? '#9a9a9a' : c; g.globalAlpha = (c === 'x' ? .26 : cmp() ? (P || few ? .38 : .2) : .6) * ghost; g.stroke(p); }
      const by = new Map();
      for (const m of sel) { if (P && !m.hit) continue;
        for (let i = 0; i < m.w.length - 1; i++) { const a = m.p[i], b = m.p[i + 1]; if (a[3] >= t) break;
          const key = cmp() ? m.c : colOf((a[2] + b[2]) / 2); let o = by.get(key); if (!o) by.set(key, o = new Path2D());
          const f = Math.min(1, (t - a[3]) / (b[3] - a[3])), A = m.w[i], B = m.w[i + 1]; o.moveTo(A[0], A[1]); o.lineTo(A[0] + (B[0] - A[0]) * f, A[1] + (B[1] - A[1]) * f); } }
      g.lineWidth = (cmp() ? .9 : 1.5) * one; g.globalAlpha = cmp() ? (few ? .75 : .5) : 1; for (const [c, p] of by) { g.strokeStyle = c; g.stroke(p); }
    }
    g.globalAlpha = 1;
    const trace = (a, end) => { g.beginPath(); a.w.forEach((w, i) => { if (a.p[i][3] <= end) g[i ? 'lineTo' : 'moveTo'](w[0], w[1]); }); const e = posAt(a, end); if (e) g.lineTo(px(e[1]), py(e[0])); };
    const stroke = (a, c, w, c2, w2) => { trace(a, maxT); g.globalAlpha = ghost; g.strokeStyle = '#000'; g.lineWidth = (w2 + 2.9) * one; g.stroke(); g.strokeStyle = c2; g.lineWidth = w2 * one; g.stroke(); g.globalAlpha = 1; trace(a, t); g.strokeStyle = '#000'; g.lineWidth = (w + 2.8) * one; g.stroke(); g.strokeStyle = c; g.lineWidth = w * one; g.stroke(); };
    if (st.det) for (const n of names()) { const d = R(n).det; if (!d) continue; world(); g.setLineDash([7 * one, 6 * one]); stroke(d, cmp() ? col(n) : '#FFC043', 2.2, cmp() ? col(n) : '#B98A2C', 1.4); g.setLineDash([]); }
    if (st.mean) for (const n of names()) { const a = R(n).avg; if (!a) continue; world(); stroke(a, cmp() ? col(n) : '#fff', cmp() ? 3 : 2.6, cmp() ? col(n) : '#bdbdbd', cmp() ? 2 : 1.6); }
    screen();
    if (st.members) for (const m of sel) { const p = posAt(m, t); if (!p) continue; const [x, y] = pt(p); if (x < -9 || y < -9 || x > W + 9 || y > H + 9) continue;
      const off = P && !m.hit; g.globalAlpha = off ? .5 : 1; g.beginPath(); g.arc(x, y, off ? 1.8 : cmp() ? 2.1 : 2.8, 0, 7); g.fillStyle = off ? '#777' : cmp() ? m.c : colOf(p[2]); g.fill(); if (!off && !cmp()) { g.strokeStyle = '#000'; g.lineWidth = .8; g.stroke(); } }
    g.globalAlpha = 1;
    const busy = [...zones], free = r => !busy.some(b => r[0] < b[2] && r[2] > b[0] && r[1] < b[3] && r[3] > b[1]), DF = `600 12px ${FONT}`, CF = `500 12px ${FONT}`; g.font = DF; g.textBaseline = 'middle'; g.textAlign = 'left';
    const text = (s, x, y, c) => { g.lineWidth = 3.5; g.strokeStyle = '#000'; g.strokeText(s, x, y); g.fillStyle = c; g.fillText(s, x, y); };
    if (P) { const [x, y] = pt([P.lat, P.lon]), c = CITY.find(k => k[0] === P.id), r = 256 / 360 * v.s + 2; g.font = CF; const w = c ? g.measureText(cname(c)).width + 9 : 0; g.font = DF; busy.push([x - r - (x - w - r < 2 ? 0 : w), y - 9, x + r + (x - w - r < 2 ? w : 0), y + 9]); }
    // 平均路徑每 24 小時一個點，只看一個模式時標日期
    const t0 = T0(), first = (Math.ceil(t0 / 864e5) * 864e5 - t0) / H1;
    if (st.mean) for (const n of names()) { const a = R(n).avg; if (!a) continue;
      for (const h of cmp() ? [...Array(17)].map((_, i) => i * 24) : [0, ...[...Array(17)].map((_, i) => first + i * 24).filter(h => h > 0)]) { if (h > maxT || (h > t && ghost < 1)) break; const p = posAt(a, h); if (!p) continue; const [x, y] = pt(p);
        g.beginPath(); g.arc(x, y, cmp() ? 2.6 : 4.2, 0, 7); g.fillStyle = cmp() ? col(n) : '#fff'; g.fill(); g.strokeStyle = '#000'; g.lineWidth = 1.6; g.stroke();
        if (!cmp() && h) { const d = new Date(t0 + h * H1), s = `${d.getUTCMonth() + 1}/${d.getUTCDate()}`, w = g.measureText(s).width, r = [x + 8, y + 5, x + 12 + w, y + 21]; if (free(r)) { busy.push(r); text(s, x + 9, y + 13, '#fff'); } } } }
    if (st.mean) for (const n of names()) { const a = R(n).avg, p = a && posAt(a, t); if (!p) continue; const [x, y] = pt(p); g.beginPath();
      if (cmp()) { g.arc(x, y, 6, 0, 7); g.fillStyle = col(n); g.fill(); g.strokeStyle = '#000'; g.lineWidth = 2; g.stroke(); } else { g.arc(x, y, 8, 0, 7); g.strokeStyle = '#000'; g.lineWidth = 5; g.stroke(); g.strokeStyle = '#fff'; g.lineWidth = 2.4; g.stroke(); } }
    g.font = CF; cityShown = [];
    for (const c of CITY) { const [x, y] = pt([c[1], c[2]]); if (x < 4 || y < 4 || x > W - 4 || y > H - 4) continue; const s = cname(c), w = g.measureText(s).width, on = P && P.id === c[0], ox = on ? 256 / 360 * v.s + 7 : 7, flip = x - w - ox < 2, r = flip ? [x - 4, y - 8, x + w + ox + 2, y + 8] : [x - w - ox - 2, y - 8, x + 4, y + 8];
      if (!on && !free(r)) continue; busy.push(r); cityShown.push([c, x, y]); g.fillStyle = '#000'; g.fillRect(x - 3.5, y - 3.5, 7, 7); g.fillStyle = on ? '#fff' : '#d6d6d6'; g.fillRect(x - 2, y - 2, 4, 4); g.textAlign = flip ? 'left' : 'right'; text(s, flip ? x + ox : x - ox, y, on ? '#fff' : '#d0d0d0'); }
    if (P) { g.beginPath(); for (let i = 0; i <= 60; i++) { const a = i / 30 * PI, [x, y] = pt([P.lat + Math.sin(a), P.lon + Math.cos(a)]); g[i ? 'lineTo' : 'moveTo'](x, y); } g.strokeStyle = '#000'; g.lineWidth = 4; g.stroke(); g.strokeStyle = '#fff'; g.lineWidth = 1.6; g.stroke();
      const [x, y] = pt([P.lat, P.lon]); g.beginPath(); g.moveTo(x - 5, y); g.lineTo(x + 5, y); g.moveTo(x, y - 5); g.lineTo(x, y + 5); g.stroke(); }
  }

  /** 滑鼠附近的是哪個成員（或平均、決定報）、什麼時間、風速多少；先看目前時間的圓點，再看路徑上的點 */
  function nearest(mx, my) {
    const v = view(), P = st.place; let best = null, bd = 100;
    const hit = (x, y, k, o) => { const d = ((x - mx) ** 2 + (y - my) ** 2) * k; if (d < bd) { bd = d; best = {...o, x, y}; } };
    const scan = (m, o, k) => {
      const p = posAt(m, st.t); if (p) hit(px(p[1]) * v.s - v.x, py(p[0]) * v.s - v.y, k * .4, {...o, t: st.t, kt: p[2]});
      m.w.forEach((w, i) => hit(w[0] * v.s - v.x, w[1] * v.s - v.y, k, {...o, t: m.p[i][3], kt: m.p[i][2]}));
    };
    for (const n of names()) { const r = R(n);
      if (st.members) for (const m of r.list) if (!P || m.hit) scan(m, {n, who: '#' + m.i}, 1);
      if (st.mean && r.avg) scan(r.avg, {n, who: L10().mean}, .5);
      if (st.det && r.det) scan(r.det, {n, who: data.models[n].det_name || L10().det}, .5); }
    return best;
  }
  const tip = document.createElement('div'); tip.className = 'bm-tip'; tip.hidden = true; el.box.appendChild(tip);
  function showTip(mx, my) {
    const b = data && nearest(mx, my); tip.hidden = !b; if (!b) return;
    tip.textContent = `${cmp() ? nm(b.n) + ' ' : ''}${b.who}　+${Math.round(b.t)} h　${at(b.t)}　${Math.round(b.kt)} kt`;
    const w = tip.offsetWidth, h = tip.offsetHeight; tip.style.transform = `translate(${Math.round(Math.max(4, Math.min(W - w - 4, b.x - w / 2)))}px,${Math.round(b.y - h - 12 < 4 ? b.y + 14 : b.y - h - 12)}px)`;
  }

  /* ── 強度圖＝時間軸 ── */
  let PW = 0, PH = 0, layer = null; const top0 = 22, left0 = () => phone() ? 38 : 46, lanes = () => st.place ? (cmp() ? names().length * 5 + 6 : 16) : 0;
  const X = t => left0() + (PW - left0() - 14) * t / maxT, Y = k => { const b = PH - 20 - lanes(); return b - (b - top0) * Math.max(0, Math.min(k, 180) - 10) / 170; };
  function plumeStatic() {
    const b = el.plume.getBoundingClientRect(); PW = b.width; PH = b.height; if (!PW || !data) return;
    const mk = () => { const c = document.createElement('canvas'); c.width = PW * dpr; c.height = PH * dpr; const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.lineJoin = 'round'; return [c, g]; };
    const [grid, g] = mk(), [ink, h] = mk(), base = Y(0), P = st.place; g.textBaseline = 'middle'; let ly = 1e9;
    CAT.forEach(([c, k], i) => { const hi = i < 6 ? CAT[i + 1][1] : 175, y = Y((Math.max(k, 10) + hi) / 2); if (k) { g.strokeStyle = '#262626'; g.beginPath(); g.moveTo(left0(), Y(k) + .5); g.lineTo(PW - 14, Y(k) + .5); g.stroke(); }
      if (ly - y >= 11.5) { g.font = `600 ${phone() ? 11 : 12}px ${FONT}`; g.fillStyle = cmp() ? '#9a9a9a' : INK[i]; g.textAlign = 'left'; g.fillText(c, 0, y); ly = y; } });
    g.strokeStyle = '#555'; g.beginPath(); g.moveTo(left0(), base + .5); g.lineTo(PW - 14, base + .5); g.stroke();
    g.font = `500 12px ${FONT}`; g.textAlign = 'center'; let lx = -99; const t0 = T0(), first = (Math.ceil(t0 / 864e5) * 864e5 - t0) / H1;
    for (let t = first; t <= maxT; t += 24) { const d = new Date(t0 + t * H1), x = X(t); g.strokeStyle = '#262626'; g.beginPath(); g.moveTo(x, top0); g.lineTo(x, PH - 17); g.stroke(); if (x - lx > 38 && x < PW - 16) { g.fillStyle = '#b4b4b4'; g.fillText(`${d.getUTCMonth() + 1}/${d.getUTCDate()}`, x, PH - 7); lx = x; } }
    h.beginPath(); h.rect(left0(), 0, PW, PH); h.clip();
    const by = new Map();
    for (const m of sel) for (let i = 0; i < m.p.length - 1; i++) { const a = m.p[i], b = m.p[i + 1], key = P && !m.hit ? 'x' : cmp() ? m.c : colOf((a[2] + b[2]) / 2); let o = by.get(key); if (!o) by.set(key, o = new Path2D()); o.moveTo(X(a[3]), Y(a[2])); o.lineTo(X(b[3]), Y(b[2])); }
    h.lineWidth = 1; for (const [c, p] of [...by].sort((a, b) => (b[0] === 'x') - (a[0] === 'x'))) { h.strokeStyle = c === 'x' ? '#777' : c; h.globalAlpha = c === 'x' ? .22 : cmp() ? (P || names().length <= 2 ? .5 : .2) : .8; h.stroke(p); }
    h.globalAlpha = 1; const curve = (a, c, w) => { h.beginPath(); a.p.forEach((p, i) => h[i ? 'lineTo' : 'moveTo'](X(p[3]), Y(p[2]))); h.strokeStyle = '#000'; h.lineWidth = w + 2.5; h.stroke(); h.strokeStyle = c; h.lineWidth = w; h.stroke(); };
    for (const n of names()) { const r = R(n); if (cmp() && P) continue; if (st.det && r.det) { h.setLineDash([6, 5]); curve(r.det, cmp() ? col(n) : '#FFC043', 1.8); h.setLineDash([]); } if (r.avg) curve(r.avg, cmp() ? col(n) : '#fff', 2); }
    if (P) { let y = base + 4; for (const n of names()) { const hh = cmp() ? 4 : 11; g.strokeStyle = cmp() ? col(n) : '#fff'; g.globalAlpha = .85; g.lineWidth = 1.2; g.beginPath(); for (const m of R(n).hits) { const x = X(m.hit[0]); if (x < left0()) continue; g.moveTo(x, y); g.lineTo(x, y + hh); } g.stroke(); y += 5; }
      g.globalAlpha = 1; g.fillStyle = '#b4b4b4'; g.textAlign = 'left'; g.font = `500 ${phone() ? 11 : 12}px ${FONT}`; g.fillText(L10().arrive, 0, base + lanes() / 2 + 1); }
    layer = {grid, ink};
  }
  function drawPlume() {
    const c = el.pc; if (c.width !== Math.round(PW * dpr) || c.height !== Math.round(PH * dpr)) { c.width = PW * dpr; c.height = PH * dpr; } if (!layer) return;
    const g = c.getContext('2d'), x = X(st.t), cut = x * dpr; g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, c.width, c.height); g.drawImage(layer.grid, 0, 0);
    for (const [a, w, o] of [[0, cut, 1], [cut, c.width, .58 * st.reveal]]) { g.save(); g.beginPath(); g.rect(a, 0, w, c.height); g.clip(); g.globalAlpha = o; g.drawImage(layer.ink, 0, 0); g.restore(); }
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.strokeStyle = '#fff'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(x, 10); g.lineTo(x, PH - 18); g.stroke();
    const s = `+${Math.round(st.t)} h`; g.font = `700 13px ${FONT}`; const w = g.measureText(s).width + 14, bx = Math.max(left0() - 10, Math.min(PW - w, x - w / 2)); g.fillStyle = '#fff'; g.fillRect(bx, 0, w, 19); g.fillStyle = '#000'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(s, bx + w / 2, 10);
  }

  /* ── 文字與按鈕 ── */
  function readout() {
    const t = Math.round(st.t), Tt = L10(), by = names().map(n => R(n).list.map(m => posAt(m, t)).filter(Boolean).map(p => p[2])).filter(k => k.length), total = names().reduce((a, n) => a + data.models[n].n, 0); let s = Tt.sayNone;
    if (by.length && cmp()) { const k = by.map(x => Math.round(q(x, .5))); s = Tt.sayAll(by.length, by.reduce((a, x) => a + x.length, 0), total, Math.min(...k), Math.max(...k)); }
    else if (by.length) s = Tt.say(by[0].length, total, ...[.5, .1, .9].map(p => Math.round(q(by[0], p))));
    el.when.textContent = at(t); el.say.textContent = s; const r = el.plume; r.setAttribute('aria-valuemax', Math.round(maxT)); r.setAttribute('aria-valuenow', t); r.setAttribute('aria-valuetext', Tt.valuetext(t, at(t), s));
  }
  function placeBox() {
    const Tt = L10(), P = st.place, b = el.place;
    if (!P) { b.innerHTML = `<div class="hint"><p>${Tt.hint}</p><div class="try">${ideas.map(c => `<button type="button" data-c="${c[0]}">${cname(c)}</button>`).join('')}</div></div>`; return; }
    const c = CITY.find(c => c[0] === P.id), label = esc(c ? cname(c) : Tt.here(P.lat.toFixed(1), lonTxt(P.lon))), clear = `<button type="button" data-clear>${Tt.clear}</button>`, hd = `<div class="hd"><h3>${label}</h3>${clear}</div>`, rate = n => Math.round(100 * R(n).hits.length / data.models[n].n);
    if (cmp() && phone()) { b.innerHTML = `<div class="hd"><h3>${Tt.allm(label)}</h3>${clear}</div><dl>` + names().map(n => `<div class="cell" style="--c:${col(n)}"><dt>${nm(n)}</dt><dd>${rate(n)}%</dd></div>`).join('') + '</dl>'; return; }
    if (cmp()) { b.innerHTML = hd + `<p>${Tt.allp}</p><dl>` + names().map(n => `<dt>${nm(n)}</dt><dd style="--c:${col(n)}"><i style="width:${rate(n)}%"></i></dd><dd>${rate(n)}%</dd>`).join('') + '</dl>'; return; }
    const N = data.models[st.model].n, hits = R(st.model).hits, k = hits.length, a = hits.map(m => m.hit[0]), w = Math.round(q(hits.map(m => m.hit[1]), .5)), Q = p => at(q(a, p));
    if (phone()) { b.innerHTML = `<div class="mini"><div class="pct">${rate(st.model)}%</div><div><h3>${label}</h3><p>${Tt.of(k, N, w)}</p>${k > 3 ? `<p>${Tt.brief(Q(.25), Q(.75))}</p>` : k ? `<p>${Tt.brief1(Q(.5))}</p>` : ''}</div>${clear}</div>`; return; }
    b.innerHTML = hd + `<div class="pct">${rate(st.model)}%</div><p>${k ? Tt.pct(k, N) : Tt.zero(N)}</p>${k > 3 ? `<p>${Tt.arr(Q(.5), Q(.25), Q(.75), w)}</p>` : k ? `<p>${Tt.arr1(Q(.5), w)}</p>` : ''}`;
  }
  const press = (e, on) => e.setAttribute('aria-pressed', on), svg = d => `<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="${d}"/></svg>`;
  const playBtn = () => { el.play.innerHTML = svg(st.play ? 'M3 2h4v12H3zM9 2h4v12H9z' : 'M3 1.5v13L14 8z'); el.play.setAttribute('aria-label', L10()[st.play ? 'pause' : 'play']); };
  function chrome() {
    const Tt = L10(); box.classList.toggle('cmp', cmp()); el.map.setAttribute('aria-label', Tt.map); el.plume.setAttribute('aria-label', Tt.slider); for (const k of ['models', 'runs', 'show']) el[k].setAttribute('aria-label', Tt[k]);
    const btn = (n, on, txt) => `<button type="button" data-m="${esc(n)}" aria-pressed="${on}" style="--c:${n ? col(n) : ''}"${!n || data.names.includes(n) ? '' : ` disabled title="${Tt.na}"`}>${n ? '<i></i>' : '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="flex:none;vertical-align:-2px;margin-inline-end:6px"><path d="M12 3v18M7 8l-4 4 4 4M17 8l4 4-4 4"/></svg>'}${esc(txt)}</button>`;
    el.models.innerHTML = (latest.names.length > 1 ? btn('', cmp(), Tt.all) : '') + latest.names.map(n => btn(n, cmp() ? st.picks.has(n) : n === st.model, nm(n))).join('');
    const own = cmp() ? latest.ref : latest.models[st.model]?.t0, same = latest.names.every(n => latest.models[n].t0 === latest.ref), runs = (latest.runs || []).filter(r => !((same || !cmp()) && Date.parse(r) === own));
    el.runs.innerHTML = `<button type="button" data-r="" aria-pressed="${!st.run}">${(same || !cmp()) && own ? runLabel(own) + ' ' : ''}${Tt.latest}</button>` + runs.map(r => `<button type="button" data-r="${r}" aria-pressed="${r === st.run}">${runLabel(Date.parse(r))}</button>`).join('');
    const ks = ['members', 'mean', ...(data.names.some(n => (cmp() ? st.picks.has(n) : n === st.model) && R(n).det) ? ['det'] : [])];
    el.show.innerHTML = ks.map(k => `<button type="button" data-k="${k}" aria-pressed="${st[k]}">${Tt[k]}</button>`).join(''); el.credit.textContent = Tt.credit;
    [Tt.zin, Tt.zout, Tt.fit].forEach((l, i) => el.zoom.children[i].setAttribute('aria-label', l)); playBtn(); placeBox();
  }
  let queued = false; const paint = () => { if (queued) return; queued = true; requestAnimationFrame(() => { queued = false; if (!W || !data) return; zone(); drawMap(); drawPlume(); readout(); }); };

  /* ── 操作 ── */
  function fit() {
    const ms = cmp() ? names().map(n => R(n).avg).filter(Boolean) : R(st.model).list, pts = ms.flatMap(m => m.p).concat(obs.slice(-1).map(o => [o[1], o[2]])), lat = pts.map(p => p[0]), lon = pts.map(p => p[1]);
    const b = L.latLngBounds([q(lat, .004) - 1, q(lon, .004) - 1], [q(lat, .99) + 1, q(lon, .985) + 1]);
    map.fitBounds(b, phone() ? {paddingTopLeft: [46, 20], paddingBottomRight: [14, 78], animate: false} : {paddingTopLeft: [170, H > 420 ? 150 : 90], paddingBottomRight: [W < 1200 ? 180 : 60, 40], animate: false, maxZoom: 6.5});
  }
  const setT = t => { st.t = Math.max(0, Math.min(maxT, t)); paint(); }, stop = () => { if (st.play) { st.play = false; playBtn(); } };
  let token = 0;
  async function change(o, refit, intro) {
    const my = ++token; Object.assign(st, o); stop(); let d; try { d = await get(st.run); } catch (e) { el.say.textContent = L10().fail; return; } if (my !== token) return; data = d;
    if (!data.names.includes(st.model)) st.model = data.names[0]; if (cmp() && !names().length) st.picks = new Set(data.names);
    pick(); chrome(); if (refit) fit(); if (st.sw) { st.sw = false; if (!intro) st.t = restT(); } if (intro) { if (!still) return sweep(my); st.t = restT(); } st.reveal = 1; paint();
  }
  /** 第一次打開：路徑從起報時間長出來，停在 +72（快結束的颱風 +24）小時 */
  function sweep(my) {
    const t0 = performance.now(), end = maxT, rest = restT(); st.hand = false; st.sw = true;
    const f = now => { if (my !== token) return; if (st.hand) { st.reveal = 1; st.hand = st.sw = false; return paint(); }
      const k = (now - t0) / 1900; if (k < 1) { st.reveal = 0; st.t = end * (1 - (1 - k) ** 2); } else { const j = Math.min(1, (k - 1) / .4), e = 1 - (1 - j) ** 3; st.reveal = e; st.t = end + (rest - end) * e; }
      zone(); drawMap(); drawPlume(); readout(); if (k < 1.4) requestAnimationFrame(f); else { st.t = rest; st.reveal = 1; st.sw = false; paint(); } };
    requestAnimationFrame(f);
  }
  function setPlace(P) {
    st.place = P; pick(); placeBox();
    if (P && phone()) { const o = map.getPixelBounds().min, s = 2 ** map.getZoom(), y = py(P.lat) * s - o.y, x = px(P.lon) * s - o.x, lim = H - el.place.offsetHeight - 34, dx = x < 50 ? x - 50 : x > W - 50 ? x - W + 50 : 0; if (y > lim || dx) map.panBy([dx, Math.max(0, y - lim)], {animate: false}); }
    paint();
  }
  function bind() {
    const row = (e, s, go) => e.onclick = ev => { const b = ev.target.closest(s); if (!b || b.disabled) return; const l = e.scrollLeft, i = [...e.children].indexOf(b); go(b).then(() => { e.scrollLeft = l; const n = e.children[i]; n && n.focus({preventScroll: true}); }); };
    row(el.models, '[data-m]', b => { const n = b.dataset.m;
      if (!n) return change({cmp: !cmp(), picks: new Set(data.names)});
      if (cmp()) { const p = new Set(st.picks); if (p.has(n)) { if (names().length > 1) p.delete(n); } else p.add(n); return change({picks: p}); }
      opt.onPick && opt.onPick(nm(n)); return change({model: n}); });
    row(el.runs, '[data-r]', b => change({run: b.dataset.r || null}));
    el.show.onclick = e => { const b = e.target.closest('[data-k]'); if (!b) return; st[b.dataset.k] = !st[b.dataset.k]; press(b, st[b.dataset.k]); if (b.dataset.k === 'det') plumeStatic(); paint(); };
    el.place.onclick = e => { const c = e.target.closest('[data-c]'); if (c) { const k = CITY.find(x => x[0] === c.dataset.c); setPlace({id: k[0], lat: k[1], lon: k[2]}); const x = el.place.querySelector('[data-clear]'); x && x.focus({preventScroll: true}); } else if (e.target.closest('[data-clear]')) setPlace(null); };
    ['M8 2v12M2 8h12', 'M2 8h12', 'M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4'].forEach((d, i) => { el.zoom.children[i].innerHTML = svg(d); });
    el.zoom.onclick = e => { const b = e.target.closest('[data-z]'); if (!b) return; +b.dataset.z ? map.setZoom(map.getZoom() + b.dataset.z * .75, {animate: false}) : fit(); };
    // 強度圖：左右拖曳改時間；手機上下滑還是捲頁面
    const pl = el.plume, go = e => { const r = pl.getBoundingClientRect(); setT((e.clientX - r.left - left0()) / (PW - left0() - 14) * maxT); };
    pl.onpointerdown = e => { st.hand = true; stop(); pl.setPointerCapture(e.pointerId); go(e); pl.onpointermove = go; }; pl.onpointerup = pl.onpointercancel = () => { pl.onpointermove = null; };
    pl.onkeydown = e => { const d = {ArrowRight: 6, ArrowUp: 6, ArrowLeft: -6, ArrowDown: -6, PageUp: 24, PageDown: -24}[e.key]; if (d || e.key === 'Home' || e.key === 'End') { e.preventDefault(); e.stopPropagation(); st.hand = true; stop(); setT(d ? st.t + d : e.key === 'Home' ? 0 : maxT); } };
    el.play.onclick = () => { st.hand = true; st.play = !st.play; playBtn(); if (!st.play) return; if (st.t >= maxT - .5) st.t = 0; let p = performance.now(); const f = now => { if (!st.play) return; if (!box.offsetParent) return stop(); st.t += (now - p) / 1000 * maxT / 9; p = now; if (st.t >= maxT) { st.t = maxT; stop(); } drawMap(); drawPlume(); readout(); if (st.play) requestAnimationFrame(f); }; requestAnimationFrame(f); };
    map.on('move zoom', () => drawMap()).on('click', e => { const p = e.containerPoint; let best = null, bd = 22; for (const [c, x, y] of cityShown) { const d = Math.hypot(x - p.x, y - p.y); if (d < bd) { bd = d; best = c; } } setPlace(best ? {id: best[0], lat: best[1], lon: best[2]} : {lat: e.latlng.lat, lon: e.latlng.lng}); });
    // 滑鼠移到路徑上：顯示是哪個成員、時間與風速（手指點的是地點，不顯示）
    let tq = 0; el.map.addEventListener('pointermove', e => { if (e.pointerType !== 'mouse') return; cancelAnimationFrame(tq); if (e.buttons) { tip.hidden = true; return; } const r = el.box.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; tq = requestAnimationFrame(() => showTip(x, y)); });
    el.map.addEventListener('pointerleave', () => { cancelAnimationFrame(tq); tip.hidden = true; }); map.on('zoom', () => { tip.hidden = true; });
    // 網頁自動更新前記下目前的樣子，更新後接著看，不用從頭再來
    document.addEventListener('pagerefresh', () => { const c = map.getCenter(); try { sessionStorage.setItem(KEEP, JSON.stringify({cmp: st.cmp, picks: [...st.picks], model: st.model, run: st.run, when: T0() + st.t * H1, members: st.members, mean: st.mean, det: st.det, place: st.place, c: [c.lat, c.lng], z: map.getZoom()})); } catch (e) {} });
    // 滑鼠滾輪直接縮放地圖（觸控板雙指縮放也一樣）
    el.map.addEventListener('wheel', e => { e.preventDefault(); map.setZoomAround(map.mouseEventToContainerPoint(e), map.getZoom() - Math.max(-60, Math.min(60, e.deltaY)) / 110, {animate: false}); }, {passive: false});
    let rt; new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(() => { if (!box.offsetParent) return; const w = W; placeBox(); sizeMap(); map.invalidateSize({animate: false, pan: false}); if (Math.abs(w - W) > 40) fit(); plumeStatic(); paint(); }, 60); }).observe(box);
    new MutationObserver(() => { chrome(); plumeStatic(); paint(); }).observe(root, {attributes: true, attributeFilter: ['lang']});
    // 網頁字型是分段下載的：畫布上的中文等那一段到了再重畫一次
    document.fonts.addEventListener('loadingdone', () => { if (data) { plumeStatic(); paint(); } });
    onCoast(() => { baseKey = ''; paint(); });
    // 頁面下方的模式選單換了模式，地圖跟著換
    opt.view && opt.view.addEventListener('modelpick', e => { const n = latest.names.find(x => opt.group(x) === opt.group(e.detail)); if (n && !cmp() && n !== st.model && data.names.includes(n)) change({model: n}); });
  }
  try {
    const fonts = Promise.all([`800 40px ${FONT}`, `500 12px ${FONT}`].map(f => document.fonts.load(f))).catch(() => {});
    [latest] = await Promise.all([get(null), need('a'), Promise.race([fonts, new Promise(r => setTimeout(r, 1500))])]); data = latest; if (!data.names.length) throw Error('no members');
    st.model = (opt.model && data.names.find(n => opt.group(n) === opt.group(opt.model))) || data.names[0]; suggest(); chrome(); sizeMap();
    map = L.map(el.map, {zoomControl: false, attributionControl: false, zoomAnimation: false, fadeAnimation: false, zoomSnap: 0, zoomDelta: .75, scrollWheelZoom: false, minZoom: 2.5, maxZoom: 8.5, maxBounds: [[-30, 75], [70, 228]], maxBoundsViscosity: .8, doubleClickZoom: false}).setView([22, 140], 4);
    bind();
    if (!kept) return await change({}, true, true);
    const has = n => data.names.includes(n), run = (latest.runs || []).includes(kept.run) ? kept.run : null;
    map.setView(kept.c, kept.z, {animate: false}); await change({cmp: kept.cmp, picks: new Set(kept.picks.filter(has)), model: has(kept.model) ? kept.model : st.model, run, members: kept.members, mean: kept.mean, det: kept.det, place: kept.place}, false);
    setT((kept.when - T0()) / H1);
  } catch (e) { console.warn('[bigmap]', e); el.say.textContent = L10().fail; }
}
