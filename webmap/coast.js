// 海岸線（GSHHG 高解析）：a 遠景、b 區域、c 近看三種精細度，各自切成方格，只畫看得到的格子
const PI = Math.PI;
export const px = lon => 256 * (lon + 180) / 360;
export const py = lat => 256 * (.5 - Math.log(Math.tan(PI / 4 + lat * PI / 360)) / (2 * PI));
const LV = {a: {}, b: {}, c: {}}, waiting = new Set();
const INNER = c => c.x >= 90 && c.x < 180 && c.y >= -10 && c.y < 60;      // c 級只做了這個範圍，外面用 b 級補
export const onCoast = fn => { waiting.add(fn); return () => waiting.delete(fn); };
export function need(k) {
  const o = LV[k];
  return o.p || (o.p = fetch(new URL(`coast-${k}.json${new URL(import.meta.url).search}`, import.meta.url))
    .then(r => { if (!r.ok) throw Error(r.status); return r.json(); })
    .then(d => { o.cells = d.c.map(([x, y, F, E]) => ({x, y, F, E, b: [px(x), py(Math.min(80, y + d.s)), px(x + d.s), py(y)]})); o.q = d.q; waiting.forEach(f => f()); })
    .catch(() => { o.p = null; }));
}
export const levelOf = z => z >= 7 ? 'c' : z >= 5 ? 'b' : 'a';
export const ready = k => !!LV[k].cells;
function paths(o, c) {
  const mk = (L, close) => { const p = new Path2D(); for (const a of L) { let x = a[0], y = a[1]; p.moveTo(px(x / o.q), py(y / o.q)); for (let i = 2; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; p.lineTo(px(x / o.q), py(y / o.q)); } if (close) p.closePath(); } return p; };
  c.f = mk(c.F, true); c.e = mk(c.E, false); c.F = c.E = null;
}
const dots = new Map();
function dotTile(D) {                       // 陸地的細點：4 px 一格
  if (!dots.has(D)) { const t = document.createElement('canvas'), n = Math.round(4 * D); t.width = t.height = n; const g = t.getContext('2d'); g.fillStyle = '#585858'; g.beginPath(); g.arc(n / 2, n / 2, .64 * D, 0, 7); g.fill(); dots.set(D, t); }
  return dots.get(D);
}
/** 把陸地畫到 g 上。v：{s 比例, x, y 左上角（世界像素）, z}；W、H 是 CSS 像素，D 是裝置像素比 */
export function paintLand(g, v, W, H, D) {
  const want = levelOf(v.z), t = dotTile(D), n = t.width, u = 1 / (v.s * D), use = [];
  const inner = want === 'c' && ready('c'), back = want === 'a' ? 'a' : ready('b') ? 'b' : 'a';
  if (inner) use.push([LV.c, () => true]);
  if (ready(back)) use.push([LV[back], c => !inner || (back === 'b' && !INNER(c))]);
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, g.canvas.width, g.canvas.height);
  g.setTransform(v.s * D, 0, 0, v.s * D, -v.x * D, -v.y * D);
  const bx = [v.x / v.s, v.y / v.s, (v.x + W) / v.s, (v.y + H) / v.s], pat = g.createPattern(t, 'repeat'), see = [];
  pat.setTransform(new DOMMatrix([u, 0, 0, u, (v.x * D - (v.x * D) % n) * u, (v.y * D - (v.y * D) % n) * u]));
  for (const [o, ok] of use) for (const c of o.cells) if (ok(c) && c.b[0] < bx[2] && c.b[2] > bx[0] && c.b[1] < bx[3] && c.b[3] > bx[1]) { if (!c.f) paths(o, c); see.push(c); }
  g.lineJoin = g.lineCap = 'round';
  for (const f of ['#121212', pat]) { g.fillStyle = f; for (const c of see) g.fill(c.f); }
  g.strokeStyle = '#929292'; g.lineWidth = (v.z >= 6 ? 1.1 : .9) / v.s; for (const c of see) g.stroke(c.e);
}
/** 給一般 Leaflet 地圖（歷史頁）用的底圖圖層 */
export function coastGrid(L) {
  const Grid = L.GridLayer.extend({createTile(co, done) {
    const c = document.createElement('canvas'), D = Math.min(devicePixelRatio || 1, 2), k = levelOf(co.z);
    c.width = c.height = 256 * D;
    Promise.all([need(k), k === 'c' ? need('b') : null]).then(() => { const s = 2 ** co.z; paintLand(c.getContext('2d'), {s, x: co.x * 256, y: co.y * 256, z: co.z}, 256, 256, D); done(null, c); });
    return c;
  }});
  return new Grid({attribution: 'GSHHG', maxZoom: 9, noWrap: false});
}
