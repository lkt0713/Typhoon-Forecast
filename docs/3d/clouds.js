// 雲頂：把衛星反演的雲頂高度變成立體起伏
import * as THREE from 'three';

const SIZE = 6.4, STRETCH = 11;                // 14 度見方畫成 6.4 單位；高度放大 11 倍
const KM_WIDE = 14 * 111.2, UP = SIZE / KM_WIDE * STRETCH, TOPKM = 18;

const shared = `
uniform sampler2D map; uniform vec2 fa,fb,grid; uniform float n,mixk,kmPer;
float one(vec2 f,vec2 uv){ vec2 p=clamp(uv,.5/n,1.-.5/n); return texture2D(map,(f+p)/grid).r; }
float km(vec2 uv){ return mix(one(fa,uv),one(fb,uv),mixk)*kmPer; }
float soft(vec2 uv){ float d=1./n; return km(uv)*.4+(km(uv+vec2(d,0.))+km(uv-vec2(d,0.))+km(uv+vec2(0.,d))+km(uv-vec2(0.,d)))*.15; }`;
const vs = shared + `
uniform float up,rise; varying vec2 vUv; varying float vH;
void main(){ vUv=vec2(uv.x,1.-uv.y); vH=soft(vUv); gl_Position=projectionMatrix*modelViewMatrix*vec4(position.x,vH*up*rise,position.z,1.); }`;
const fs = shared + `
uniform float up,size,row; uniform vec2 pick; varying vec2 vUv; varying float vH;
vec3 ramp(float h){ vec3 c=mix(vec3(.27,.40,.53),vec3(.62,.72,.81),smoothstep(1.5,8.,h)); c=mix(c,vec3(.95,.97,1.),smoothstep(8.,14.,h)); return mix(c,vec3(1.,.66,.34),smoothstep(15.4,17.4,h)); }
void main(){
  float d=1.6/n, w=2.*d*size, ex=up*.62;                             // 打光用的坡度稍微壓低，顆粒才不會太吵
  float L=km(vUv-vec2(d,0.)), R=km(vUv+vec2(d,0.)), T=km(vUv-vec2(0.,d)), B=km(vUv+vec2(0.,d));   // 四個鄰點同時拿來打光和判斷側面
  vec3 N=normalize(vec3((L-R)*ex, w, (T-B)*ex));
  float sun=max(dot(N,normalize(vec3(-.62,.62,-.38))),0.), sky=.5+.5*N.y;
  vec3 cloud=ramp(vH)*(vec3(.30,.40,.55)*sky+vec3(1.,.94,.84)*.82*sun); vec3 sea=vec3(.045,.15,.27)+.03*sky;
  vec3 c=mix(sea,cloud,smoothstep(.25,2.2,vH));
  c=mix(c,vec3(.38,.71,1.),(1.-smoothstep(.0012,.0028,abs(vUv.y-row)))*.9);  // 剖面線
  float r=distance(vUv,vec2(.5))*2., a=1.-smoothstep(.9,1.,r), hi=max(max(L,R),max(T,B)), lo=min(min(L,R),min(T,B));
  float side=smoothstep(3.,8.,hi-lo)*smoothstep(.16,.26,r); c=mix(c,mix(sea,vec3(.33,.47,.62),smoothstep(0.,15.,vH)),side*.85);
  if(a<.01)discard; gl_FragColor=vec4(c,a);
}`;

// 雲的側面衛星看不到，所以外圍的側面淡成霧色；颱風眼的眼牆保留
export async function create(c, meta) {
  const { n, cols, rows, metres, frames } = meta, w = n * cols, h0 = n * rows;
  const cv = document.createElement('canvas'); cv.width = w; cv.height = h0; const g2 = cv.getContext('2d', { willReadFrequently: true });
  const paint = async (f, x, y) => { const b = await createImageBitmap(await (await c.get(f, c.v)).blob(), { colorSpaceConversion: 'none' }); g2.drawImage(b, x, y); b.close(); };
  if (meta.atlas) await paint(meta.atlas, 0, 0);       // 範例是一整張拼圖；即時的一個時次一個檔
  else await Promise.all(frames.map((f, i) => paint(`${meta.dir}/${f[4]}.webp`, i % cols * n, (i / cols | 0) * n)));
  const px = new Uint8Array(w * h0); for (let j = 0; j < rows; j++) { const d = g2.getImageData(0, j * n, w, n).data; for (let i = 0; i < w * n; i++) px[j * n * w + i] = d[i * 4]; }
  const tex = new THREE.DataTexture(px, w, h0, THREE.RedFormat, THREE.UnsignedByteType); tex.minFilter = tex.magFilter = THREE.LinearFilter; tex.unpackAlignment = 1; tex.needsUpdate = true;
  const v2 = (x, y) => ({ value: new THREE.Vector2(x, y) }), U = { map: { value: tex }, fa: v2(0, 0), fb: v2(0, 0), grid: v2(cols, rows), n: { value: n }, mixk: { value: 0 }, kmPer: { value: 255 * metres / 1000 }, up: { value: UP }, rise: c.uRise, size: { value: SIZE }, row: { value: .5 }, pick: v2(.5, .5) };
  const group = new THREE.Group(); group.userData.own = true; const seg = c.narrow ? 220 : n - 1;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(SIZE, SIZE, seg, seg).rotateX(-Math.PI / 2), new THREE.ShaderMaterial({ vertexShader: vs, fragmentShader: fs, uniforms: U, transparent: true, side: THREE.DoubleSide })); mesh.frustumCulled = false; group.add(mesh);
  const stick = new THREE.Mesh(new THREE.CylinderGeometry(.007, .007, 1, 6).translate(0, .5, 0), new THREE.MeshBasicMaterial({ color: '#ffffff' })); group.add(stick);

  let I = 0, J = 0, K = 0, pick = null, said = null;                       // pick：點選的位置（0～1），null＝颱風中心
  const cell = (f, i, j) => px[((f / cols | 0) * n + j) * w + (f % cols) * n + i] * metres / 1000;
  const height = (u, v) => { const i = Math.min(Math.max(u * n | 0, 0), n - 1), j = Math.min(Math.max(v * n | 0, 0), n - 1); return cell(I, i, j) * (1 - K) + cell(J, i, j) * K; };
  const sharp = () => (K > .5 ? J : I);                                  // 面板的數字只用真正的觀測，不用過渡畫面
  const mine = f => () => c.active() && f(), P = () => pick || [.5, .5], stickTop = () => (TOPKM + 1.5) * UP * c.uRise.value;
  const tg = c.tag('storm', () => [(P()[0] - .5) * SIZE, stickTop(), (P()[1] - .5) * SIZE], mine(() => true)); tg.mid = true; tg.first = true; tg.say = () => (pick ? c.t('here') : meta.name);

  const box = c.panel;
  box.innerHTML = '<dl class="nums"><div><dt></dt><dd></dd></div><div><dt></dt><dd></dd></div></dl><div class="chart"><h4></h4><svg viewBox="0 0 290 132" role="img"></svg></div><div class="ramp" aria-hidden="true"><span>0</span><i></i><span>18 km</span></div><p class="read"></p>';
  const patch = (f, u, v, r) => { const a = [], i0 = Math.round(u * n - .5), j0 = Math.round(v * n - .5); for (let j = -r; j <= r; j++) for (let i = -r; i <= r; i++) { const x = i0 + i, y = j0 + j; if (x >= 0 && y >= 0 && x < n && y < n) a.push(cell(f, x, y)); } return a.sort((x, y) => x - y); };
  function panel() {
    const t = c.t, f = sharp(), F = frames[f], [u, v] = P(), q = patch(f, u, v, 2), mid = q[q.length >> 1];
    let top = 0; const wall = [], core = []; for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const r = Math.hypot(i - n / 2 + .5, j - n / 2 + .5) * .05 * 111; const z = cell(f, i, j); if (r <= 300 && z > top) top = z; if (r >= 60 && r <= 120) wall.push(z); if (r <= 60) core.push(z); }
    // 颱風眼常離定位點 20～30 公里，所以看 60 公里內最低的雲頂（第 5 百分位），不只看正中央
    wall.sort((x, y) => x - y); core.sort((x, y) => x - y); const ring = wall[wall.length >> 1], eye = core[core.length / 20 | 0];
    c.head(t('c.title'), t('c.where')(F[1].toFixed(1), F[2].toFixed(1), F[3]));
    const [a, b] = box.querySelectorAll('.nums > div'), say = z => (z < .3 ? t('c.none') : `${z.toFixed(1)} km`);
    a.children[0].textContent = pick ? t('c.point') : t('c.centre'); a.children[1].textContent = say(mid); b.children[0].textContent = t('c.top'); b.children[1].textContent = say(top);
    const j = Math.min(Math.max(v * n | 0, 0), n - 1), sx = i => 30 + i / (n - 1) * 256, sy = z => 108 - z / TOPKM * 98; let d = ''; for (let i = 0; i < n; i++) d += `${i ? 'L' : 'M'}${sx(i).toFixed(1)} ${sy(cell(f, i, j)).toFixed(1)}`;
    box.querySelector('h4').textContent = t('c.chart'); const svg = box.querySelector('svg'); svg.setAttribute('aria-label', t('c.chart'));
    svg.innerHTML = [0, 6, 12, 18].map(z => `<path d="M30 ${sy(z)}H286" stroke="rgba(169,191,212,.2)"/><text x="25" y="${sy(z) + 4}" text-anchor="end">${z}</text>`).join('') + `<path d="${d}L286 108L30 108Z" fill="rgba(98,182,255,.28)"/><path d="${d}" fill="none" stroke="#62b6ff" stroke-width="1.6"/><text x="30" y="126">${t('west')}</text><text x="286" y="126" text-anchor="end">${t('east')}</text><path d="M${sx(u * (n - 1))} 8V108" stroke="#fff" stroke-dasharray="3 3"/>`;
    box.querySelector('.read').textContent = ring > 13 && eye < ring - 7 ? t('c.eye')((ring - eye).toFixed(0)) : ring > 10 && eye > ring - 2.5 ? t('c.covered') : t('c.ragged');
    c.back(!!pick, t('back')); said = { frame: f, mid, top, eye, ring };
  }
  function update(h) {
    const s = (a, b, x) => { const y = Math.min(Math.max((x - a) / (b - a), 0), 1); return y * y * (3 - 2 * y); };
    I = Math.max(frames.findLastIndex(f => f[0] <= h), 0); I = Math.min(I, frames.length - 2); J = I + 1; K = s(.3, .7, (h - frames[I][0]) / (frames[J][0] - frames[I][0])); U.fa.value.set(I % cols, I / cols | 0); U.fb.value.set(J % cols, J / cols | 0); U.mixk.value = K;
    const [u, v] = P(); U.row.value = v; stick.position.set((u - .5) * SIZE, 0, (v - .5) * SIZE); stick.scale.y = stickTop() || .001;
  }
  function tap(ray) {                                    // 沿著視線往前走，碰到雲面就停
    const o = ray.origin, d = ray.direction, y0 = TOPKM * UP; let s = Math.max((y0 - o.y) / d.y, 0); if (d.y >= 0) return;
    for (const end = -o.y / d.y; s <= end + .02; s += .015) { const x = o.x + d.x * s, y = o.y + d.y * s, z = o.z + d.z * s, u = x / SIZE + .5, v = z / SIZE + .5; if (Math.hypot(u - .5, v - .5) > .47) continue; if (y <= height(u, v) * UP + .01) { pick = [u, v]; return; } }
  }
  const max = frames.at(-1)[0];
  return { group, update, panel, tap, reset: () => { pick = null; }, max, start: meta.atlas ? 0 : max, rate: 6.5, name: meta.name, init: meta.init, observed: true, state: () => said };
}
