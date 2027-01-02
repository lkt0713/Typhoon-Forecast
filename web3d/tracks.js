// 系集路徑：高度＝預報時間，路徑一邊走一邊往上爬
import * as THREE from 'three';

const Y = h => Math.max(h, 0) / 80, KM = 111.2;          // 10 天畫成 3 個單位高；起報前的實際路徑貼在地面
const COLOR = { 'ECMWF-ENS': '#ff7388', 'AIFS-ENS': '#bd93f5' };

const vs = `
attribute vec4 a; attribute vec4 b; uniform float hour,width,flatten,rise,dpr; uniform vec2 res; varying float vE; varying float vH;
void main(){
  float k=1.-flatten; vec4 A=projectionMatrix*modelViewMatrix*vec4(a.x,a.y*k*rise+.012,a.z,1.), B=projectionMatrix*modelViewMatrix*vec4(b.x,b.y*k*rise+.012,b.z,1.);
  if(A.w<.1||B.w<.1){gl_Position=vec4(2.,2.,2.,1.);return;}
  vec2 pa=A.xy/A.w*res,pb=B.xy/B.w*res,d=pb-pa; float len=length(d); d=len>1e-4?d/len:vec2(1.,0.);
  vec4 P=mix(A,B,position.x); P.xy+=(vec2(-d.y,d.x)*position.y*width*dpr+d*(position.x*2.-1.)*width*dpr*.4)/res*P.w; vE=position.y; vH=mix(a.w,b.w,position.x); gl_Position=P;
}`;
const fs = `
uniform vec3 col; uniform float hour,alpha,later; varying float vE; varying float vH;
void main(){ float e=1.-smoothstep(.55,1.,abs(vE)), past=1.-smoothstep(hour-.5,hour+.5,vH), near=exp(-abs(vH-hour)/9.)*past; gl_FragColor=vec4(mix(col,vec3(1.),near*.35),e*alpha*mix(later,1.,past)); if(gl_FragColor.a<.004)discard; }`;

export async function create(c, head) {
  const { X, Z } = c, { rows, box: [west, east, south, north], hours: HOURS } = head, TOP = Y(HOURS), box4 = [X(west), X(east), Z(north), Z(south)];
  const group = new THREE.Group(), hourU = { value: 0 }, on = {}, REAL = { id: 'JTWC', color: '#ffffff' }; group.userData.own = true;
  const ENS = Object.keys(COLOR).filter(id => rows.some(r => r.e === id)).map(id => ({ id, color: COLOR[id] }));
  const at = (tr, h) => {                              // 內插出某一刻的位置；路徑已結束就回傳 null
    if (!tr.length || h > tr.at(-1)[0] || h < tr[0][0]) return null;
    let i = tr.findIndex(p => p[0] >= h); if (i <= 0) return [tr[0][1], tr[0][2]];
    const p = tr[i - 1], q = tr[i], w = (h - p[0]) / (q[0] - p[0]); return [p[1] + (q[1] - p[1]) * w, p[2] + (q[2] - p[2]) * w];
  };
  const inside = (la, lo) => lo >= west && lo <= east && la >= south && la <= north;
  const gap = (p, q) => Math.hypot((p[0] - q[0]) * KM, (p[1] - q[1]) * KM * Math.cos((p[0] + q[0]) / 2 * Math.PI / 180));
  for (const r of rows) for (const p of r.t) if (p[2] < 0) p[2] += 360;       // 跨過 180 度的路徑

  function ribbon(paths, color, width, alpha, later, order) {
    const v = []; for (const tr of paths) for (let i = 1; i < tr.length; i++) { const p = tr[i - 1], q = tr[i]; if (inside(p[1], p[2]) && inside(q[1], q[2])) v.push(X(p[2]), Y(p[0]), Z(p[1]), p[0], X(q[2]), Y(q[0]), Z(q[1]), q[0]); }
    const buf = new THREE.InstancedInterleavedBuffer(new Float32Array(v), 8, 1), g = new THREE.InstancedBufferGeometry(), out = new THREE.Group();
    g.setAttribute('position', new THREE.Float32BufferAttribute([0, -1, 0, 1, -1, 0, 0, 1, 0, 1, 1, 0], 3)); g.setIndex([0, 1, 2, 2, 1, 3]);
    g.setAttribute('a', new THREE.InterleavedBufferAttribute(buf, 4, 0)); g.setAttribute('b', new THREE.InterleavedBufferAttribute(buf, 4, 4)); g.instanceCount = v.length / 8;
    for (const flat of [1, 0]) {                       // 先畫地面上的影子，再畫往上爬的路徑
      const m = new THREE.Mesh(g, new THREE.ShaderMaterial({ vertexShader: vs, fragmentShader: fs, transparent: true, depthWrite: false, side: THREE.DoubleSide,
        uniforms: { hour: hourU, width: { value: (flat ? width * .6 : width) * (c.narrow && width > 2 ? .75 : 1) }, flatten: { value: flat }, rise: c.uRise, dpr: c.uDpr, res: { value: c.res }, col: { value: new THREE.Color(color).convertLinearToSRGB() }, alpha: { value: flat ? alpha * .3 : alpha }, later: { value: later } } }));
      m.frustumCulled = false; m.renderOrder = flat ? 1 : order; out.add(m);
    }
    return out;
  }
  const ball = new THREE.SphereGeometry(1, 14, 10), M = new THREE.Matrix4();
  for (const e of ENS) {
    e.tr = rows.filter(r => r.e === e.id).map(r => r.t); on[e.id] = true;
    e.stat = []; e.mean = [];
    for (let h = 0; h <= HOURS; h += 6) {
      const p = e.tr.map(tr => at(tr, h)).filter(Boolean), n = p.length, m = [0, 1].map(k => p.reduce((s, q) => s + q[k], 0) / n), d = p.map(q => gap(q, m)), r = at(head.obs, h);
      if (n < Math.max(3, e.tr.length * .2)) { e.stat.push({ h, n, spread: null, close: null, err: null }); continue; }   // 剩太少成員時算出來的離散度沒有意義（剩一個就是 0）
      e.stat.push({ h, n, spread: d.reduce((s, x) => s + x, 0) / n, close: d.filter(x => x <= 300).length / n, err: r && gap(r, m), m });
      if (n >= e.tr.length / 2) e.mean.push([h, ...m]);        // 剩下不到一半的成員就不畫平均
    }
    e.g = new THREE.Group(); e.g.add(ribbon(e.tr, e.color, .85, .55, .25, 4), ribbon([e.mean], '#000000', 4.6, .8, .2, 5), ribbon([e.mean], e.color, 2.9, 1, .3, 6));
    e.dots = new THREE.InstancedMesh(ball, new THREE.MeshBasicMaterial({ color: e.color }), e.tr.length); e.dots.frustumCulled = false; e.dots.renderOrder = 6;
    e.g.add(e.dots); group.add(e.g);
  }
  on.JTWC = true; REAL.g = new THREE.Group(); REAL.g.add(ribbon([head.obs], '#000000', 4.4, .8, .2, 7), ribbon([head.obs], REAL.color, 2.7, 1, .4, 8)); const real = new THREE.Mesh(ball, new THREE.MeshBasicMaterial({ color: '#fff' })); real.renderOrder = 9; REAL.g.add(real); group.add(REAL.g);
  // 目前時間的平面，和四個角的時間柱
  const plane = new THREE.Group(), pm = new THREE.Mesh(new THREE.PlaneGeometry(box4[1] - box4[0], box4[3] - box4[2]).rotateX(-Math.PI / 2).translate((box4[0] + box4[1]) / 2, 0, (box4[2] + box4[3]) / 2), new THREE.MeshBasicMaterial({ color: '#ffffff', transparent: true, opacity: .07, depthWrite: false, side: THREE.DoubleSide }));
  const corner = [[0, 2], [1, 2], [1, 3], [0, 3]].map(([a, b]) => new THREE.Vector3(box4[a], 0, box4[b]));
  plane.add(pm, new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(corner), new THREE.LineBasicMaterial({ color: '#ffffff', transparent: true, opacity: .75 }))); group.add(plane);
  const posts = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(corner.flatMap(p => [p, p.clone().setY(TOP)])), new THREE.LineBasicMaterial({ color: '#b4b4b4', transparent: true, opacity: .25 })); group.add(posts);

  const mine = f => () => c.active() && f(), days = [2, 4, 6, 8, 10].filter(d => d * 24 <= HOURS);
  for (const d of days) { const g = c.tag('level', () => c.leftCorner(Y(d * 24) * c.uRise.value, box4), mine(() => c.polar() > .35)); g.up = true; g.e.style.color = '#b4b4b4'; g.say = () => c.t('day')(d); }
  let here = null; const rt = c.tag('storm', () => [X(here[1]), Y(hourU.value) * c.uRise.value + .06, Z(here[0])], mine(() => here && on.JTWC)); rt.mid = true; rt.first = true; rt.say = () => c.t('real');

  const box = c.panel;
  box.innerHTML = [...ENS, REAL].map(e => `<button type="button" class="layer" data-e="${e.id}" aria-pressed="true" style="--c:${e.color}"><i></i><div><b data-n></b><span data-s></span></div><output></output></button>`).join('') + '<div class="chart"><h4></h4><svg viewBox="0 0 290 132" role="img"></svg></div><p class="read"></p>';
  box.addEventListener('click', ev => { const b = ev.target.closest('.layer'); if (!b) return; const k = b.dataset.e; on[k] = !on[k]; b.setAttribute('aria-pressed', on[k]); [...ENS, REAL].forEach(e => { e.g.visible = on[e.id]; }); panel(); });
  const stat = (e, h) => { const i = Math.min(Math.floor(h / 6), e.stat.length - 2), w = h / 6 - i, a = e.stat[i], b = e.stat[i + 1], mix = k => (w ? a[k] == null || b[k] == null ? null : a[k] * (1 - w) + b[k] * w : a[k]); return { n: w > .5 ? b.n : a.n, spread: mix('spread'), err: mix('err'), close: mix('close') }; };
  const sx = h => 40 + h / HOURS * 238, sy = v => 108 - Math.min(v, 1500) / 1500 * 98, km = v => Math.round(v / 10) * 10;
  const end = head.obs.length ? new Date(Date.parse(head.init.replace('Z', ':00Z')) + head.obs.at(-1)[0] * 36e5) : null;
  function panel() {
    const h = hourU.value, t = c.t, svg = box.querySelector('svg');
    c.head(t('t.title'), t('t.where')(Math.round(h)));
    for (const e of ENS) { const b = box.querySelector(`[data-e="${e.id}"]`), s = stat(e, h); b.querySelector('[data-n]').textContent = e.id; const first = e.stat.find(x => x.n)?.h; b.querySelector('[data-s]').textContent = h < first ? t('t.later')(first) : t('t.members')(s.n, s.err == null ? null : km(s.err)); b.querySelector('output').textContent = s.spread == null ? '' : `${km(s.spread).toLocaleString('en-US')} km`; }
    const b = box.querySelector('[data-e="JTWC"]'), o = head.obs, i = o.findLastIndex(p => p[0] <= h); b.querySelector('[data-n]').textContent = t('real'); const past = !end || h > o.at(-1)[0]; b.querySelector('[data-s]').textContent = end && past ? t('t.over')(`${end.getUTCMonth() + 1}/${end.getUTCDate()}`) : 'JTWC'; b.querySelector('output').textContent = past || o[i]?.[3] == null ? '' : `${o[i][3]} kt`;
    box.querySelector('h4').textContent = t('t.chart'); svg.setAttribute('aria-label', t('t.chart'));
    svg.innerHTML = [0, 500, 1000, 1500].map(v => `<path d="M40 ${sy(v)}H278" stroke="rgba(169,191,212,.2)"/><text x="34" y="${sy(v) + 4}" text-anchor="end">${v}</text>`).join('') + [0, ...days].map(d => `<text x="${sx(d * 24)}" y="126" text-anchor="middle">${d}</text>`).join('') +
      ENS.filter(e => on[e.id]).map(e => `<path d="M${e.stat.filter(s => s.spread != null).map(s => `${sx(s.h).toFixed(1)} ${sy(s.spread).toFixed(1)}`).join('L')}" fill="none" stroke="${e.color}" stroke-width="2.5" stroke-linejoin="round"/>${stat(e, h).spread != null ? `<circle cx="${sx(h)}" cy="${sy(stat(e, h).spread)}" r="4" fill="${e.color}"/>` : ''}`).join('') + `<path d="M${sx(h)} 8V108" stroke="#62b6ff" stroke-width="1.5"/>`;
    const s = stat(ENS[0], h); box.querySelector('.read').textContent = s.spread == null ? '' : t('t.read')(s.spread < 100 ? 0 : s.spread < 300 ? 1 : 2, Math.round(s.close * 100), km(s.spread), ENS[0].id);
  }
  function update(h) {
    hourU.value = h; plane.position.y = Y(h) * c.uRise.value; posts.scale.y = c.uRise.value || .001; here = at(head.obs, h);
    for (const e of ENS) { e.tr.forEach((tr, i) => { const p = at(tr, h), ok = p && inside(...p), r = ok ? .034 : 0; M.makeScale(r, r, r); if (ok) M.setPosition(X(p[1]), Y(h) * c.uRise.value + .012, Z(p[0])); e.dots.setMatrixAt(i, M); }); e.dots.instanceMatrix.needsUpdate = true; }
    real.visible = !!here; if (here) { real.position.set(X(here[1]), Y(h) * c.uRise.value + .012, Z(here[0])); real.scale.setScalar(.062); }
  }
  return { group, update, panel, box: box4, max: HOURS, rate: 17, name: head.name, init: head.init, inits: head.inits, state: () => ({ members: ENS.map(e => [e.id, e.tr.length]), spread: ENS.map(e => e.stat.map(s => s.spread)) }) };
}
