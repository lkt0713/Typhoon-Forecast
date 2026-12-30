// 「3D Beta」頁：三層風、系集路徑、雲頂共用的舞臺、鏡頭、時間軸與面板。
// 網站點開這一頁才載入；mount() 把整個畫面放進指定的元素，離開頁面時由網站呼叫 pause()。
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import * as Tracks from './tracks.js?v=9bdd6ee7';
import * as Clouds from './clouds.js?v=9bdd6ee7';
import { TX } from './text.js?v=9bdd6ee7';
import { SHELL } from './shell.js?v=9bdd6ee7';

const KT = 1.94384, KM_UP = 0.18;                     // 每公里高度畫成 0.18 單位；水平 1 單位＝10 度
const LEVELS = [
  { id: '200', km: 12.2, color: '#b9a8ff', full: 130 },
  { id: '500', km: 5.8, color: '#5fe0be', full: 80 },
  { id: '850', km: 1.5, color: '#ffb35c', full: 50 },   // full＝畫成最亮的風速（kt）
];
const MODES = ['wind', 'tracks', 'clouds'], EXAMPLE = 'infa';
const X = lon => (lon - 137.5) * 0.09, Z = lat => (26 - lat) * 0.1;
const LON = x => x / 0.09 + 137.5, LAT = z => 26 - z * 10;
const W = X(180) - X(95), D = Z(0) - Z(52);
const still = matchMedia('(prefers-reduced-motion:reduce)').matches, small = matchMedia('(max-width:900px)');
const narrow = small.matches;
const LINES = narrow ? 620 : 1150, PTS = 34, HOURS = 30;    // 每層幾條流線、每條幾點、涵蓋幾小時

// 範例檔跟著程式版本走；即時資料另外帶自己的版本
const at = (f, v) => new URL(f + (v ? '?v=' + v : new URL(import.meta.url).search), import.meta.url);
async function get(f, v) { const r = await fetch(at(f, v)); if (!r.ok) throw new Error(`${f} ${r.status}`); return r; }

// 風場檔：gzip（一行 JSON 檔頭＋int8），每一列存「跟左邊那格的差」（見 view3d.py）
async function loadWind(f, v) {
  let raw = new Uint8Array(await (await get(f, v)).arrayBuffer());
  if (raw[0] === 31 && raw[1] === 139) raw = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
  const cut = raw.indexOf(10), head = JSON.parse(new TextDecoder().decode(raw.subarray(0, cut))), { nx, ny, keys } = head, n = nx * ny;
  const d = new Int8Array(raw.buffer, cut + 1);
  for (let i = 0; i < d.length; i++) if (i % nx) d[i] += d[i - 1];
  head.steps = Array.from({ length: head.steps }, (_, s) => Object.fromEntries(keys.map((k, j) => [k, d.subarray((s * keys.length + j) * n, (s * keys.length + j + 1) * n)])));
  return head;
}

// 流線：每段是一片面向鏡頭的細長方形，亮點沿著線跑；param 以時間計，所以風越強亮點跑得越快
const vs = `
attribute vec4 a; attribute vec4 b; uniform float y,time,anim,full,rise; uniform vec2 res; uniform float dpr;
varying float vA; varying float vS; varying float vE; varying float vH;
float hash(float n){return fract(sin(n*91.345)*47453.5453);}
void main(){
  float id=floor(a.w), t0=fract(a.w), t1=fract(b.w); vS=clamp(a.z/full,0.,1.);
  vec4 A=projectionMatrix*modelViewMatrix*vec4(a.x,y*rise,a.y,1.), B=projectionMatrix*modelViewMatrix*vec4(b.x,y*rise,b.y,1.);
  if(floor(b.w)!=id||a.z<0.||A.w<.1||B.w<.1){gl_Position=vec4(2.,2.,2.,1.);return;}
  float t=mix(t0,t1,position.x), L=.42;
  float h=fract(time*.11+hash(id))*(1.+L), d=h-t;
  float comet=d>0.&&d<L?pow(1.-d/L,1.7):0.;
  float ends=smoothstep(0.,.1,t)*smoothstep(1.,.85,t);
  vA=mix(.42*ends,comet*ends,anim); vH=d>0.?smoothstep(.09,0.,d)*anim:0.;
  vec2 pa=A.xy/A.w*res, pb=B.xy/B.w*res, dir=pb-pa; float len=length(dir); dir=len>1e-4?dir/len:vec2(1.,0.);
  float w=(.75+1.7*vS)*dpr*(.55+.45*vA+.5*vH);
  vec4 P=mix(A,B,position.x); vec2 off=vec2(-dir.y,dir.x)*position.y*w;
  P.xy+=off/res*P.w; vE=position.y; gl_Position=P;
}`;
const fs = `
uniform vec3 col; uniform float show; varying float vA; varying float vS; varying float vE; varying float vH;
void main(){ float e=1.-smoothstep(.45,1.,abs(vE)); vec3 c=mix(col*(.72+.28*vS),vec3(1.),vH*.55*(.4+.6*vS)); gl_FragColor=vec4(c,vA*e*(.42+.5*vS)*show); if(gl_FragColor.a<.004)discard; }`;
function halton(i, b) { let f = 1, r = 0; while (i > 0) { f /= b; r += f * (i % b); i = Math.floor(i / b); } return r; }

export async function mount(host, opt = {}) {
  const root = host.attachShadow({ mode: 'open' }); root.innerHTML = SHELL;
  const $ = id => root.getElementById(id), cv = $('cv'), stage = $('stage'), headEl = root.querySelector('.top');
  let lang = opt.lang === 'en' ? 'en' : 'zh';
  const t = k => TX[lang][k];
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ canvas: cv, antialias: true, alpha: true, powerPreference: 'high-performance' }); }
  catch (e) { $('msg').textContent = t('nogl'); throw e; }

  // ── 資料 ──
  const live = await get('index.json', Date.now()).then(r => r.json()).catch(() => ({ failed: true, wind: null, storms: [] }));    // 沒有即時資料就只有範例
  const digits = s => s.replace(/\D/g, '');
  const winds = {}, F = {};
  let cur = null, hour = 0, probe = { lat: 23.7, lon: 121 }, follow = true, on = { 200: true, 500: true, 850: true };
  // 這個畫面有哪些颱風可以選。有現行颱風就只列現行颱風（可能是空的：還沒有這項資料），沒有颱風才放 In-Fa 範例
  const current = m => m !== 'wind' ? live.storms.filter(s => s[m]) : !live.wind ? [] : live.wind.storms.length ? live.wind.storms : [{ id: 'now', name: t('now') }];
  const busy = !!opt.active || live.storms.length > 0;      // opt.active：網站上有現行颱風（即時資料載入失敗時也知道）
  const none = () => !MODES.some(m => choices(m).length);
  const choices = m => busy ? current(m) : [...current(m), { id: EXAMPLE, name: t('example') }];
  async function windOf(id) {
    const key = id === EXAMPLE ? EXAMPLE : 'now';
    const data = await (winds[key] ||= (key === EXAMPLE ? loadWind('infa.bin') : loadWind(live.wind.file, digits(live.wind.init))).catch(e => { delete winds[key]; throw e; }));
    const s = (key === EXAMPLE ? data : live.wind).storms.find(x => x.id === id);
    return { ...data, name: s?.name, c: s?.c, obs: s?.obs || [] };
  }
  // 目前時間的風場：相鄰兩個時次線性內插，存成 m/s
  function blend() {
    const st = cur.steps, i = Math.min(Math.floor(hour / 6), st.length - 2), w = hour / 6 - i, a = st[i], b = st[i + 1];
    for (const l of LEVELS) for (const c of ['u', 'v']) {
      const k = c + l.id, q = cur.scale[l.id], A = a[k], B = b[k], o = F[k] ||= new Float32Array(A.length);
      for (let n = 0; n < o.length; n++) o[n] = (A[n] * (1 - w) + B[n] * w) * q;
    }
    const o = F.g500 ||= new Float32Array(a.g500.length);
    for (let n = 0; n < o.length; n++) o[n] = a.g500[n] * (1 - w) + b.g500[n] * w;
  }
  function sample(k, lon, lat) {
    const { nx, ny, lon0, lat0 } = cur, x = Math.min(Math.max(lon - lon0, 0), nx - 1.001), y = Math.min(Math.max(lat - lat0, 0), ny - 1.001);
    const i = x | 0, j = y | 0, u = x - i, v = y - j, f = F[k], n = j * nx + i;
    return (f[n] * (1 - u) + f[n + 1] * u) * (1 - v) + (f[n + nx] * (1 - u) + f[n + nx + 1] * u) * v;
  }
  function stormAt(h) {                                // 預報路徑在那一刻的位置；路徑還沒開始或已經結束就是 null
    const c = cur?.c; if (!c || h > c.at(-1)[0] || h < c[0][0]) return null;
    const i = Math.max(c.findIndex(p => p[0] >= h), 1), a = c[i - 1], b = c[i], w = (h - a[0]) / (b[0] - a[0]);
    return { lat: a[1] * (1 - w) + b[1] * w, lon: a[2] * (1 - w) + b[2] * w };
  }
  // 周圍 200～800 公里的平均風（與網站的風切圖同一個算法，扣掉颱風自己的旋轉）
  function ringWind(p) {
    const { nx, ny, lon0, lat0 } = cur, out = {}, cosp = Math.cos(p.lat * Math.PI / 180);
    const pick = []; let W = 0;
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      const dy = (lat0 + j - p.lat) * 111.2, dx = (lon0 + i - p.lon) * 111.2 * cosp, r = Math.hypot(dx, dy);
      if (r >= 200 && r <= 800) { const w = Math.cos((lat0 + j) * Math.PI / 180); pick.push([j * nx + i, w]); W += w; }
    }
    for (const l of LEVELS) {
      let u = 0, v = 0; for (const [n, w] of pick) { u += F['u' + l.id][n] * w; v += F['v' + l.id][n] * w; }
      u = u / W * KT; v = v / W * KT; out[l.id] = { u, v, kt: Math.hypot(u, v), to: (Math.atan2(u, v) * 180 / Math.PI + 360) % 360 };
    }
    const du = out[200].u - out[850].u, dv = out[200].v - out[850].v;
    out.shear = { u: du, v: dv, kt: Math.hypot(du, dv) };
    return out;
  }

  // ── 場景 ──
  let dpr = Math.min(devicePixelRatio || 1, narrow ? 2 : 1.75);
  renderer.setPixelRatio(dpr); renderer.localClippingEnabled = true;
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100), ctl = new OrbitControls(camera, cv);
  Object.assign(ctl, { enableDamping: true, dampingFactor: .08, minDistance: 3, maxDistance: 22, maxPolarAngle: Math.PI * .497, enablePan: !narrow });
  if (matchMedia('(pointer:coarse)').matches) cv.style.touchAction = 'pan-y';     // 觸控：左右滑轉畫面，上下滑還是捲動網頁
  ctl.target.set(0, .7, 0);
  const world = new THREE.Group(), wind = new THREE.Group(); scene.add(world); world.add(wind);
  let mode = null, view = null, shown = null, mapMesh = null; const made = {};     // view＝目前的系集路徑或雲頂；三層風時是 null
  function crop() {                                    // 系集路徑只留路徑附近那一塊地圖
    const b = view?.box, P = (x, z, d) => new THREE.Plane(new THREE.Vector3(x, 0, z), d);
    mapMesh.material.clippingPlanes = b ? [P(1, 0, -b[0]), P(-1, 0, b[1]), P(0, 1, -b[2]), P(0, -1, b[3])] : []; mapMesh.material.needsUpdate = true;
  }
  function drawMap(land) {
    const c = document.createElement('canvas'); c.width = 2048; c.height = Math.round(2048 * D / W);
    const g = c.getContext('2d'), px = lon => (lon - 95) / 85 * c.width, py = lat => (52 - lat) / 52 * c.height;
    const sea = g.createRadialGradient(c.width * .5, c.height * .55, 0, c.width * .5, c.height * .55, c.width * .62);
    sea.addColorStop(0, '#10375c'); sea.addColorStop(1, '#0a2039'); g.fillStyle = sea; g.fillRect(0, 0, c.width, c.height);
    g.strokeStyle = 'rgba(169,191,212,.16)'; g.lineWidth = 1.5; g.beginPath();
    for (let o = 100; o < 180; o += 10) { g.moveTo(px(o), 0); g.lineTo(px(o), c.height); }
    for (let a = 10; a < 52; a += 10) { g.moveTo(0, py(a)); g.lineTo(c.width, py(a)); }
    g.stroke();
    const ring = r => { for (let i = 0; i < r.length; i += 2) g[i ? 'lineTo' : 'moveTo'](px(r[i]), py(r[i + 1])); g.closePath(); };
    g.fillStyle = '#2b4a5f'; g.strokeStyle = '#7fa3bd'; g.lineWidth = 2; g.lineJoin = 'round';
    for (const p of land) { g.beginPath(); ring(p.ring); (p.holes || []).forEach(ring); g.fill('evenodd'); g.stroke(); }
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    const m = new THREE.Mesh(new THREE.PlaneGeometry(W, D), new THREE.MeshBasicMaterial({ map: tex })); m.rotation.x = -Math.PI / 2; m.visible = mode !== 'clouds'; mapMesh = m; crop(); world.add(m);
  }

  const res = new THREE.Vector2(1, 1), uTime = { value: 0 }, uRise = { value: still ? 1 : 0 }, uDpr = { value: dpr };
  for (const [li, l] of LEVELS.entries()) {
    const data = new Float32Array((LINES * PTS + 1) * 4), buf = new THREE.InstancedInterleavedBuffer(data, 4, 1); buf.setUsage(THREE.DynamicDrawUsage);
    const g = new THREE.InstancedBufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute([0, -1, 0, 1, -1, 0, 0, 1, 0, 1, 1, 0], 3)); g.setIndex([0, 1, 2, 2, 1, 3]);
    // 第二個端點就是下一筆資料：同一份緩衝區再以位移 4 個數讀一次
    const shifted = new THREE.InstancedInterleavedBuffer(data.subarray(4), 4, 1); shifted.setUsage(THREE.DynamicDrawUsage);
    g.setAttribute('a', new THREE.InterleavedBufferAttribute(buf, 4, 0)); g.setAttribute('b', new THREE.InterleavedBufferAttribute(shifted, 4, 0));
    g.instanceCount = LINES * PTS - 1;
    l.y = l.km * KM_UP; l.data = data; l.bufs = [buf, shifted]; l.geo = g; l.show = { value: 1 };
    l.mesh = new THREE.Mesh(g, new THREE.ShaderMaterial({ vertexShader: vs, fragmentShader: fs, transparent: true, depthWrite: false, side: THREE.DoubleSide,
      uniforms: { y: { value: l.y }, time: uTime, anim: { value: still ? 0 : 1 }, full: { value: l.full }, rise: uRise, res: { value: res }, dpr: uDpr, col: { value: new THREE.Color(l.color).convertLinearToSRGB() }, show: l.show } }));
    l.mesh.frustumCulled = false; l.mesh.renderOrder = 3 - li; wind.add(l.mesh);
    l.seeds = Array.from({ length: LINES }, (_, i) => [95 + 85 * halton(i + 7 + li * 4001, 2), 1 + 50 * halton(i + 7 + li * 4001, 3)]);
    // 這一層的薄片與外框，看得出高度
    const sheet = new THREE.Group(), pm = new THREE.Mesh(new THREE.PlaneGeometry(W, D), new THREE.MeshBasicMaterial({ color: l.color, transparent: true, opacity: .035, depthWrite: false, side: THREE.DoubleSide }));
    pm.rotation.x = -Math.PI / 2; sheet.add(pm);
    const e = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => new THREE.Vector3(a * W / 2, 0, b * D / 2))), new THREE.LineBasicMaterial({ color: l.color, transparent: true, opacity: .4 }));
    sheet.add(e); l.sheet = sheet; wind.add(sheet);
  }
  function trace() {
    const dt = HOURS * 3600 / (PTS - 1), half = PTS >> 1, R = 6.371e6, deg = 180 / Math.PI;
    for (const l of LEVELS) {
      if (!on[l.id]) continue;
      const ku = 'u' + l.id, kv = 'v' + l.id, d = l.data;
      const move = (p, s) => {                          // 中點法走一步；s 是正負秒數
        const u = sample(ku, p[0], p[1]), v = sample(kv, p[0], p[1]);
        const mo = p[0] + u * s / 2 / (R * Math.cos(p[1] / deg)) * deg, ma = p[1] + v * s / 2 / R * deg;
        const u2 = sample(ku, mo, ma), v2 = sample(kv, mo, ma);
        return [p[0] + u2 * s / (R * Math.cos(ma / deg)) * deg, p[1] + v2 * s / R * deg];
      };
      for (let n = 0; n < LINES; n++) for (const dir of [1, -1]) {
        let p = l.seeds[n], out = false;
        for (let k = dir > 0 ? half : half - 1, first = true; dir > 0 ? k < PTS : k >= 0; k += dir) {
          if (!(dir > 0 && first) && !out) p = move(p, dt * dir);
          first = false; out ||= p[0] < 95 || p[0] > 180 || p[1] < 0 || p[1] > 52;
          const o = (n * PTS + k) * 4;
          d[o] = X(p[0]); d[o + 1] = Z(p[1]); d[o + 2] = out ? -1 : Math.hypot(sample(ku, p[0], p[1]), sample(kv, p[0], p[1])) * KT; d[o + 3] = n + k / PTS;
        }
      }
      d[LINES * PTS * 4 + 3] = -1; l.bufs.forEach(b => { b.needsUpdate = true; });
    }
  }
  // 5880 線：太平洋高壓的邊緣，畫在 500 hPa 那一層
  const high = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: '#ffffff', transparent: true, opacity: .85 })); high.frustumCulled = false; wind.add(high);
  let highTag = null;
  function contour() {
    const { nx, ny, lon0, lat0 } = cur, f = F.g500, P = [], s0 = stormAt(hour), want = s0 ? s0.lon - 24 : 160; let best = null;
    for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      const q = [f[j * nx + i], f[j * nx + i + 1], f[(j + 1) * nx + i + 1], f[(j + 1) * nx + i]], c = [[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]], hit = [];
      for (let e = 0; e < 4; e++) { const a = q[e], b = q[(e + 1) % 4]; if (a > 0 !== b > 0) { const w = a / (a - b), m = c[e], n = c[(e + 1) % 4]; hit.push([m[0] + (n[0] - m[0]) * w, m[1] + (n[1] - m[1]) * w]); } }
      for (let k = 0; k + 1 < hit.length; k += 2) for (const h of [hit[k], hit[k + 1]]) P.push(X(lon0 + h[0]), 0, Z(lat0 + h[1]));
      if (hit.length > 1) { const lo = lon0 + hit[0][0], la = lat0 + hit[0][1], s = Math.abs(lo - want) + (la < 18 ? 60 : 0); if (!best || s < best.s) best = { s, lon: lo, lat: la }; }
    }
    high.geometry.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); highTag = best;
  }
  // 颱風：地面路徑、實際路徑、貫穿三層的柱子
  const storm = new THREE.Group(); wind.add(storm); let column = null, spinner;
  function buildStorm() {
    storm.traverse(o => { o.geometry?.dispose(); o.material?.dispose?.(); }); storm.clear(); column = null;
    if (!cur.c) return;
    const at = (la, lo, y = .012) => new THREE.Vector3(X(lo), y, Z(la));
    storm.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(cur.c.map(p => at(p[1], p[2]))), 160, .014, 6), new THREE.MeshBasicMaterial({ color: '#ffffff' })));
    if (cur.obs.length > 1) { const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(cur.obs.map(o => at(o[1], o[2], .018))), new THREE.LineDashedMaterial({ color: '#ffd9a8', dashSize: .06, gapSize: .045 })); l.computeLineDistances(); storm.add(l); }
    column = new THREE.Group(); const top = LEVELS[0].y;
    column.add(new THREE.Mesh(new THREE.CylinderGeometry(.012, .012, top, 8, 1, true).translate(0, top / 2, 0), new THREE.MeshBasicMaterial({ color: '#ffffff', transparent: true, opacity: .8 })));
    spinner = new THREE.Mesh(new THREE.RingGeometry(.1, .13, 48).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: '#ffffff', side: THREE.DoubleSide })); spinner.position.y = .02; column.add(spinner);
    storm.add(column);
  }
  // 探針：三層平均風的箭頭
  const pin = new THREE.Group(); wind.add(pin);
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(.006, .006, 1, 6).translate(0, .5, 0), new THREE.MeshBasicMaterial({ color: '#dcebf9', transparent: true, opacity: .7 })); pin.add(pole);
  for (const l of LEVELS) {
    l.arrow = new THREE.Group(); const m = new THREE.MeshBasicMaterial({ color: l.color });
    l.shaft = new THREE.Mesh(new THREE.CylinderGeometry(.024, .024, 1, 10).rotateX(Math.PI / 2).translate(0, 0, .5), m); l.tip = new THREE.Mesh(new THREE.ConeGeometry(.075, .17, 16).rotateX(Math.PI / 2), m);
    l.arrow.add(l.shaft, l.tip); l.arrow.renderOrder = 8; pin.add(l.arrow);
  }

  // ── 標籤 ──
  const tags = [];
  function tag(cls, pos, vis = () => true) { const e = document.createElement('div'); e.className = 'tag ' + cls; stage.append(e); const o = { e, pos, vis }; tags.push(o); return o; }
  for (const l of LEVELS) { l.tag = tag('level', () => leftCorner(l.y * uRise.value), () => mode === 'wind' && on[l.id] && ctl.getPolarAngle() > .35); l.tag.e.style.color = l.color; l.tag.up = l.tag.slide = true; }
  const places = { tw: [23.7, 121], jp: [36.4, 138.4], ph: [12.5, 122.5], guam: [13.4, 144.8] };
  const onMap = p => !view?.box || (X(p[1]) > view.box[0] && X(p[1]) < view.box[1] && Z(p[0]) > view.box[2] && Z(p[0]) < view.box[3]);
  for (const k in places) { const p = tag('place', () => [X(places[k][1]), 0, Z(places[k][0])], () => mode !== 'clouds' && onMap(places[k])); p.key = 'p.' + k; }
  const stormTag = tag('storm', () => { const s = stormAt(hour); return [X(s.lon), LEVELS[0].y * uRise.value + .1, Z(s.lat)]; }, () => mode === 'wind' && !!stormAt(hour)); stormTag.mid = stormTag.first = true;
  const hTag = tag('high', () => [X(highTag.lon), LEVELS[1].y * uRise.value, Z(highTag.lat)], () => mode === 'wind' && on[500] && !!highTag); hTag.up = true;
  const v3 = new THREE.Vector3();
  function leftCorner(y, [x0, x1, z0, z1] = [-W / 2, W / 2, -D / 2, D / 2]) {
    let best = null; for (const a of [x0, x1]) for (const b of [z0, z1]) { const x = v3.set(a, y, b).project(camera).x; if (!best || x < best.x) best = { x, p: [a, y, b] }; }
    return best.p;
  }
  function placeTags() {
    const w = stage.clientWidth, h = stage.clientHeight, o = stage.getBoundingClientRect();
    // 標題、說明、分頁先佔位，標籤不要壓在上面
    const head = [...headEl.children].map(e => { const b = e.getBoundingClientRect(); return [b.left - o.left - 4, b.top - o.top - 2, b.right - o.left + 4, b.bottom - o.top + 4]; }), taken = [...head];
    for (const g of tags.sort((a, b) => !!b.first - !!a.first)) {
      let ok = (!!cur || !!view) && g.vis(); if (ok) { v3.set(...g.pos()).project(camera); ok = v3.z < 1; }
      g.e.style.visibility = ok ? '' : 'hidden'; if (!ok) continue;
      const bw = g.e.offsetWidth, bh = g.e.offsetHeight; let x = (v3.x + 1) / 2 * w + (g.mid ? -bw / 2 : 6), y = (1 - v3.y) / 2 * h - (g.up || g.mid ? bh + 3 : bh / 2);
      if (g.up) x = Math.min(Math.max(x, 8), w - bw - 8);
      if (g.slide) for (const q of taken) if (x < q[2] && x + bw > q[0] && y < q[3] && y + bh > q[1]) y = q[3];   // 氣壓層名稱往下讓開，不隱藏
      const hit = taken.some(q => x < q[2] && x + bw > q[0] && y < q[3] && y + bh > q[1]); g.e.style.visibility = hit ? 'hidden' : ''; if (hit) continue;   // 互相蓋到就先讓重要的
      taken.push([x, y, x + bw, y + bh]); g.e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
    }
  }

  // ── 面板 ──
  $('layers').innerHTML = LEVELS.map(l => `<button type="button" class="layer" data-l="${l.id}" aria-pressed="true" style="--c:${l.color}"><i></i><div><b>${l.id} hPa</b><span id="n${l.id}"></span></div><output id="o${l.id}"></output></button>`).join('');
  const dirName = to => t('dirs')[Math.round(to / 45) % 8];
  let reading = null;
  function panel() {
    if (view) return;
    const s = stormAt(hour), end = cur.c?.at(-1), p = follow ? s || (end ? { lat: end[1], lon: end[2] } : probe) : probe, storming = follow && !!s, r = ringWind(p);
    pin.position.set(X(p.lon), 0, Z(p.lat)); pole.visible = !storming; if (column) column.visible = !!s;
    for (const l of LEVELS) {
      const w = r[l.id], len = Math.min(.18 + w.kt * .016, 2.2); $('o' + l.id).textContent = `${Math.round(w.kt)} kt ${t('to')(dirName(w.to))}`;
      l.arrow.visible = on[l.id]; l.arrow.rotation.y = Math.PI - w.to * Math.PI / 180; l.shaft.scale.z = len; l.tip.position.z = len + .06;
    }
    $('ptitle').textContent = storming ? t('storm') : t('point');
    $('pwhere').textContent = `${p.lat.toFixed(1)}°N ${p.lon.toFixed(1)}°E${t('comma')}${t('ring')}`;
    const k = r.shear.kt, b = k < 10 ? 0 : k < 20 ? 1 : 2;
    $('skt').textContent = `${Math.round(k)} kt`; $('sband').textContent = t('band')[b]; $('read').textContent = t('w.read')(b, dirName(r[500].to), r[500].kt, storming);
    $('back').hidden = follow || !cur.c; $('back').textContent = t('back');
    const top = Math.max(20, ...LEVELS.map(l => r[l.id].kt)), q = 46 / top, V = w => [w.u * q, -w.v * q].map(n => n.toFixed(1)), A = V(r[850]), B = V(r[200]);
    $('hodo').innerHTML = `<circle r="46" fill="none" stroke="rgba(169,191,212,.28)"/><path d="M-46 0H46M0-46V46" stroke="rgba(169,191,212,.18)"/><path d="M${A}L${B}" stroke="#fff" stroke-width="2" stroke-dasharray="4 3"/>` + LEVELS.map(l => { const e = V(r[l.id]); return `<path d="M0 0L${e}" stroke="${l.color}" stroke-width="3" stroke-linecap="round"/><circle cx="${e[0]}" cy="${e[1]}" r="4" fill="${l.color}"/>`; }).join('');
    reading = { shear: k, p };
  }
  const maxHour = () => (view ? view.max : (cur.steps.length - 1) * 6);
  const pad = n => String(n).padStart(2, '0'), stamp = x => `${x.getUTCMonth() + 1}/${x.getUTCDate()} ${pad(x.getUTCHours())}:00`, run = i => `${+i.slice(5, 7)}/${+i.slice(8, 10)} ${i.slice(11, 13)}Z`;
  function clock() {
    const h = Math.round(hour), max = maxHour(), d = new Date(Date.parse((view || cur).init.replace('Z', ':00Z')) + h * 36e5), tw = t('tw')(stamp(new Date(+d + 8 * 36e5)));
    $('lead').textContent = view?.observed ? `${stamp(d)} UTC` : h ? t('plus')(h) : t('start');
    $('valid').textContent = view?.observed ? tw : `${stamp(d)} UTC${t('comma')}${tw}`;
    $('time').max = max; $('time').value = h; $('time').style.setProperty('--p', hour / max * 100 + '%'); $('time').setAttribute('aria-valuetext', $('lead').textContent + ' ' + $('valid').textContent);
  }
  function refresh() {
    if (view) { view.update(hour); view.panel(); clock(); return; }
    blend(); trace(); contour(); panel(); clock(); high.visible = on[500];
    const s = stormAt(hour); if (s && column) column.position.set(X(s.lon), 0, Z(s.lat));
  }
  function words() {
    root.querySelectorAll('[data-t]').forEach(e => { e.textContent = t(e.dataset.t); });
    const m = mode || 'wind', name = view ? view.name : cur?.name;
    $('h').textContent = t('title.' + m); $('lede').textContent = t('lede.' + m)(name);
    for (const [id, k] of [['modes', 'modes'], ['views', 'views'], ['picks', 'storms'], ['time', 'time']]) $(id).setAttribute('aria-label', t(k));
    cv.setAttribute('aria-label', t('cv')); setPlay(playing);
    for (const l of LEVELS) { $('n' + l.id).textContent = t('l' + l.id); l.tag.e.textContent = l.id + ' hPa'; }
    tags.forEach(g => { if (g.key) g.e.textContent = t(g.key); else if (g.say) g.e.textContent = g.say(); }); hTag.e.textContent = t('p.high'); stormTag.e.textContent = cur?.name || '';
    if (!mode) { if (none()) $('msg').textContent = t('empty'); return; }
    const list = choices(mode), wait = MODES.filter(m => !choices(m).length), say = [];
    $('modes').querySelectorAll('button').forEach(b => { b.disabled = wait.includes(b.dataset.mode); });
    if (shown === EXAMPLE && list.length < 2) say.push(t(live.failed ? 'notyet' : 'none'));
    if (busy && list.length === 1 && list[0].id !== 'now') say.push(t('only')(list[0].name));      // 只有一顆就不用選，直接寫名字
    if (wait.length) say.push(t('wait')(wait.map(m => t('m.' + m)).join(t('and'))));
    $('picks').hidden = list.length < 2; $('note').hidden = !say.length; $('note').textContent = say.join(t('gap'));
    $('picks').replaceChildren(...list.map(c => { const b = document.createElement('button'); b.type = 'button'; b.dataset.id = c.id; b.textContent = c.name; b.setAttribute('aria-pressed', c.id === shown); return b; }));
    if (view) {
      const by = Object.entries(view.inits || {}), same = new Set(by.map(x => x[1])).size < 2;
      $('src').textContent = t('src.' + mode)(same ? run(view.init) : by.map(x => `${x[0]} ${run(x[1])}`).join(t('and'))); refresh();
    } else { $('src').textContent = t('src.wind')(run(cur.init), !!cur.c); panel(); clock(); }
  }

  // ── 操作 ──
  let playing = false, ticket = 0, wanted = null;      // wanted＝使用者自己選的颱風，換畫面時盡量沿用
  function setPlay(v) { playing = v; $('play').innerHTML = v ? '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 3h4v14H4zM12 3h4v14h-4z"/></svg>' : '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 2.5v15l12-7.5z"/></svg>'; $('play').setAttribute('aria-label', t(v ? 'pause' : 'play')); }
  const press = (box, k, v) => box.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset[k] === v));
  async function open(m, id = wanted) {
    if (none()) { pause(); root.querySelectorAll('.side,.dock,#modes,#lede,#cv').forEach(e => { e.hidden = true; }); words(); return; }      // 有颱風但即時資料都沒有：只留一句說明，不放範例
    if (!choices(m).length) m = MODES.find(x => choices(x).length);      // 現行颱風還沒有這項資料：改開有資料的畫面
    const my = ++ticket, list = choices(m); if (!list.some(c => c.id === id)) id = list[0].id;
    setPlay(false); $('msg').textContent = t('load'); press($('modes'), 'mode', m); press($('picks'), 'id', id);
    let next = null, data = null;
    try {
      if (m === 'wind') data = await windOf(id);
      else {
        const key = m + ':' + id, s = live.storms.find(x => x.id === id), file = s ? s[m] : `infa_${m}.json`;
        next = await (made[key] ||= (async () => {
          const box = document.createElement('div'); $('extra').append(box);
          const c = { X, Z, W, D, uRise, uDpr, res, narrow, tag, leftCorner, t, get, v: s?.[m + '_v'], panel: box, polar: () => ctl.getPolarAngle(), active: () => !!view && view.panelBox === box, head: (a, b) => { $('ptitle').textContent = a; $('pwhere').textContent = b; }, back: (v, label) => { $('back').hidden = !v; $('back').textContent = label; } };
          const v = await (m === 'tracks' ? Tracks : Clouds).create(c, await (await get(file, c.v)).json()); v.panelBox = box; world.add(v.group); return v;
        })().catch(e => { delete made[key]; throw e; }));
      }
    } catch (e) { if (my === ticket) $('msg').textContent = t('bad'); throw e; }
    if (my !== ticket) return;                         // 載入途中又換了別的
    const moved = m !== mode || !!next?.box, keep = shown === EXAMPLE && id === EXAMPLE;     // In-Fa 的三個畫面同一個時間起點，換畫面時停在同一刻
    mode = m; view = next; shown = id; $('msg').textContent = '';
    if (data) { cur = data; follow = !!cur.c; buildStorm(); }
    wind.visible = m === 'wind'; if (mapMesh) { mapMesh.visible = m !== 'clouds'; crop(); }
    for (const v of world.children) if (v.userData.own) v.visible = v === view?.group;
    for (const e of $('extra').children) e.hidden = e !== view?.panelBox;
    $('p-wind').hidden = !!view; $('back').hidden = true; hour = keep ? Math.min(hour, maxHour()) : view?.start || 0;
    if (moved) { ctl.target.set(...(view?.box ? [(view.box[0] + view.box[1]) / 2, 1.25, (view.box[2] + view.box[3]) / 2] : [0, m === 'clouds' ? .2 : .7, 0])); if (!still) { uRise.value = 0; born = 0; } }
    size(); refresh(); words(); if (moved) go('oblique', 1100); opt.onMode?.(m);
  }
  const click = (id, f) => $(id).addEventListener('click', e => { const b = e.target.closest('button'); if (b) f(b); });
  const quiet = p => p.catch(e => console.warn('[3D]', e));
  click('modes', b => { if (b.dataset.mode !== mode) quiet(open(b.dataset.mode)); });
  click('picks', b => { wanted = b.dataset.id; if (wanted !== shown) quiet(open(mode, wanted)); });
  click('play', () => { if (!mode) return; if (!playing && hour >= maxHour()) { hour = 0; refresh(); } setPlay(!playing); });
  click('layers', b => { const k = b.dataset.l; on[k] = !on[k]; b.setAttribute('aria-pressed', on[k]); refresh(); });
  click('back', () => { if (view) { view.reset(); refresh(); words(); } else { follow = true; panel(); } });
  click('views', b => go(b.dataset.view));
  $('time').addEventListener('input', e => { if (!mode) return; setPlay(false); hour = +e.target.value; refresh(); });
  const VIEWS = { oblique: [-.5, 1.06], side: [0, 1.44], top: [0, .02] };   // [方位角, 仰角]
  let fly = null;
  function dist(polar, az) {                           // 讓整張圖剛好放進空出來的畫面
    const w = stage.clientWidth || 800, h = stage.clientHeight || 600, wide = !small.matches, free = wide ? Math.max((w - 390) / h, .7) : w / h, tan = Math.tan(camera.fov * Math.PI / 360);
    const [gw, gd] = view?.box ? [view.box[1] - view.box[0], view.box[3] - view.box[2]] : mode === 'clouds' ? [6.2, 5] : [W, D], across = mode === 'clouds' ? (wide ? 7.3 : 6.8) : gw * Math.abs(Math.cos(az)) + gd * Math.abs(Math.sin(az)), deep = polar < .3 ? gd * .62 / tan : mode === 'tracks' ? 8.3 : 0;
    return Math.max(across * .5 / (tan * free) * (wide ? 1.02 : .86), deep, 7) + (wide ? 1.6 : .4);
  }
  function go(name, ms = 900) {
    const [az, po] = name === 'oblique' && view ? { tracks: [-.55, 1.2], clouds: [-.5, .98] }[mode] : VIEWS[name], to = new THREE.Spherical(dist(po, az), po, az), from = new THREE.Spherical().setFromVector3(camera.position.clone().sub(ctl.target));
    press($('views'), 'view', name); if (still || !ms) { camera.position.setFromSpherical(to).add(ctl.target); fly = null; } else fly = { from, to, t0: performance.now(), ms };
  }
  ctl.addEventListener('start', () => { fly = null; });
  let down = null; const ray = new THREE.Raycaster(), ground = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  cv.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY, performance.now()]; });
  cv.addEventListener('pointercancel', () => { down = null; });
  cv.addEventListener('pointermove', e => { if (e.buttons && down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) press($('views'), 'view', ''); });   // 真的轉動了才取消視角按鈕
  cv.addEventListener('pointerup', e => {
    if (!down || !mode || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6 || performance.now() - down[2] > 500) return;
    const b = cv.getBoundingClientRect(); ray.setFromCamera(new THREE.Vector2((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2), camera);
    if (view) { if (view.tap) { view.tap(ray.ray); refresh(); words(); } return; }
    const p = ray.ray.intersectPlane(ground, new THREE.Vector3()); if (!p || Math.abs(p.x) > W / 2 || Math.abs(p.z) > D / 2) return;
    probe = { lon: Math.min(Math.max(LON(p.x), 103), 172), lat: Math.min(Math.max(LAT(p.z), 8), 44) }; follow = false; panel();
  });
  cv.addEventListener('keydown', e => {                // 鍵盤也能轉
    const s = new THREE.Spherical().setFromVector3(camera.position.clone().sub(ctl.target)), k = { ArrowLeft: [-.12, 0], ArrowRight: [.12, 0], ArrowUp: [0, -.1], ArrowDown: [0, .1] }[e.key]; if (!k) return;
    e.preventDefault(); fly = null; s.theta += k[0]; s.phi = Math.min(Math.max(s.phi + k[1], .02), 1.55); camera.position.setFromSpherical(s).add(ctl.target);
  });

  // ── 畫面 ──
  function size() {
    const w = stage.clientWidth, h = stage.clientHeight; if (!w || !h) return;               // 頁面藏起來時量不到
    renderer.setSize(w, h, false); camera.aspect = w / h;
    if (!small.matches) camera.setViewOffset(w, h, 177, 2, w, h); else camera.clearViewOffset();        // 桌面版讓開右邊的面板
    camera.updateProjectionMatrix(); res.set(w * dpr / 2, h * dpr / 2);
  }
  let last = 0, slow = 0, frames = 0, since = 0, born = 0, raf = 0;
  function draw(now) {
    const dt = Math.min((now - last) / 1000, .1); last = now;
    if (!still) uTime.value += dt;
    if (mode && uRise.value < 1) { born ||= now; const k = Math.min((now - born) / 2000, 1); uRise.value = 1 - (1 - k) ** 3; }
    if (fly) { const k = Math.min((now - fly.t0) / fly.ms, 1), e = k < .5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2, m = THREE.MathUtils.lerp; camera.position.setFromSpherical(new THREE.Spherical(m(fly.from.radius, fly.to.radius, e), m(fly.from.phi, fly.to.phi, e), m(fly.from.theta, fly.to.theta, e))).add(ctl.target); if (k === 1) fly = null; }
    if (playing) { const max = maxHour(); hour = Math.min(hour + dt * (view?.rate || 7), max); since += dt; if (since > (view ? .12 : .07) || hour >= max) { since = 0; refresh(); } if (hour >= max) setPlay(false); }
    if (view) view.update(hour);
    const rise = uRise.value; for (const l of LEVELS) { l.sheet.position.y = l.y * rise; l.sheet.visible = l.mesh.visible = on[l.id]; l.arrow.position.y = l.y * rise; }
    high.position.y = LEVELS[1].y * rise; pole.scale.y = LEVELS[0].y * rise || .001; if (column) { column.scale.y = rise || .001; if (!still) spinner.scale.setScalar(1 + .25 * (.5 + .5 * Math.sin(now / 420))); }
    ctl.update(); camera.updateMatrixWorld(); renderer.render(scene, camera); placeTags();
  }
  function loop(now) {
    raf = requestAnimationFrame(loop); if (document.hidden) { last = now; return; }
    const ms = now - last; draw(now);
    if (++frames > 60 && dpr > 1 && !playing) { slow = slow * .95 + ms * .05; if (slow > 34 && frames > 150) { dpr = Math.max(1, dpr - .5); uDpr.value = dpr; renderer.setPixelRatio(dpr); size(); frames = slow = 0; } }   // 跑不動就降解析度
  }
  const resume = () => { if (!raf && !cv.hidden) {      // 畫布藏起來時不能再畫，換頁會卡住
    size(); last = performance.now(); frames = slow = 0; raf = requestAnimationFrame(loop); } };
  const pause = () => { cancelAnimationFrame(raf); raf = 0; setPlay(false); };
  words(); size(); camera.position.setFromSpherical(new THREE.Spherical(dist(0, 0), still ? VIEWS.oblique[1] : .05, still ? VIEWS.oblique[0] : 0)).add(ctl.target);
  get('map.json').then(r => r.json()).then(drawMap).catch(e => console.warn('[3D] map', e));
  new ResizeObserver(() => { if (raf) { size(); draw(performance.now()); } }).observe(stage);
  resume(); quiet(open(MODES.includes(opt.mode) ? opt.mode : 'wind'));
  return {
    pause, resume, lang(l) { if (l !== lang) { lang = l; words(); } }, open(m) { if (MODES.includes(m) && m !== mode) quiet(open(m)); },
    state: () => ({ mode, shown, hour, max: mode ? maxHour() : 0, running: !!raf, name: view ? view.name : cur?.name, ...(view ? view.state?.() : reading) }),
  };
}
