// 版面與樣式：放在 shadow DOM 裡，和網站其他頁面的樣式互不影響
export const SHELL = `
<style>
:host{--ground:#06101f;--air:#0f2c4a;--ink:#eef5fc;--soft:#a9bfd4;--line:rgba(169,191,212,.22);--panel:rgba(9,24,43,.93);--sky:#62b6ff;display:block;color-scheme:dark}
*{box-sizing:border-box;min-width:0}
.app{position:relative;min-height:max(calc(100svh - var(--header-h,64px) - 32px),660px);border-radius:28px;overflow:hidden;background:linear-gradient(var(--ground),#0a1d35 55%,var(--air));color:var(--ink);font-size:16px;line-height:1.55;letter-spacing:normal;text-align:start}
button,input{font:inherit;color:inherit;letter-spacing:inherit}
button{cursor:pointer}
:focus-visible{outline:2px solid var(--sky);outline-offset:2px}
canvas:focus-visible{outline-offset:-4px;border-radius:26px}
.stage{position:absolute;inset:0;overflow:hidden}
canvas{position:absolute;inset:0;width:100%;height:100%;cursor:grab}
canvas:active{cursor:grabbing}
.stage::after{content:"";position:absolute;inset:auto 0 0;height:230px;background:linear-gradient(transparent,rgba(10,30,54,.94) 62%);pointer-events:none}
.tag{position:absolute;left:0;top:0;white-space:nowrap;pointer-events:none;font-size:13px;font-weight:600;line-height:1.3;text-shadow:0 0 6px #04101f,0 0 2px #04101f;will-change:transform}
.tag.place{color:#d2e2f1;font-weight:500}
.top{position:absolute;left:28px;top:24px;max-width:430px;pointer-events:none}
.top::before{content:"";position:absolute;inset:-60px -90px -40px -60px;background:radial-gradient(closest-side,rgba(6,16,31,.82) 45%,transparent);z-index:-1}
.top .seg{pointer-events:auto;margin-top:16px}
.top h2{margin:0;display:flex;align-items:center;flex-wrap:wrap;gap:4px 12px;font-size:36px;line-height:1.1;font-weight:700;letter-spacing:-.01em;text-shadow:0 0 18px var(--ground)}
.beta{font-size:13px;line-height:1;font-weight:600;letter-spacing:0;padding:5px 9px;border-radius:8px;background:var(--sky);color:#04101f;text-shadow:none}
.top p{margin:10px 0 0;color:#c3d5e6;max-width:36ch;text-shadow:0 0 6px var(--ground),0 0 14px var(--ground)}
.seg{display:inline-flex;border-radius:12px;background:var(--panel);border:1px solid var(--line);padding:3px}
.seg button{min-height:44px;padding:0 14px;border:0;border-radius:9px;background:none;color:var(--soft);font-weight:500;font-size:15px}
.seg button[aria-pressed=true]{background:#dcebf9;color:#0a1d35;font-weight:600}
.seg button:disabled{opacity:.45;cursor:not-allowed}
.side{position:absolute;right:24px;top:24px;width:330px;max-height:calc(100% - 48px);overflow-y:auto;background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:18px 20px 16px}
.side .seg{display:flex;flex-wrap:wrap;margin-bottom:12px}.side .seg button{flex:1 1 auto;padding:0 8px;font-size:14px}
.note{margin:0 0 12px;font-size:14px;line-height:1.5;color:#c3d5e6}
.side h3{margin:0;font-size:18px;line-height:1.3;font-weight:600}
.where{margin:2px 0 12px;color:var(--soft);font-size:14px}
.layer{display:grid;grid-template-columns:22px 1fr auto;gap:10px;align-items:center;width:100%;min-height:48px;border:0;border-top:1px solid var(--line);background:none;text-align:start;padding:4px 0}
.layer i{width:22px;height:22px;border-radius:7px;border:2px solid var(--c);background:var(--c)}
.layer[aria-pressed=false] i{background:none}
.layer[aria-pressed=false]{color:var(--soft)}
.layer b{font-weight:600;font-size:15px}.layer span{display:block;font-size:13px;color:var(--soft);line-height:1.35}
.layer output{font-variant-numeric:tabular-nums;font-size:14px;text-align:end;white-space:nowrap}
.shear{display:grid;grid-template-columns:112px 1fr;gap:14px;align-items:center;border-top:1px solid var(--line);padding-top:12px}
.shear svg{width:112px;height:112px;display:block}
.shear strong{display:block;font-size:30px;line-height:1.1;font-weight:700;font-variant-numeric:tabular-nums}
.shear span{font-size:14px;color:var(--soft)}
.read{margin:12px 0 0;font-size:14px;line-height:1.55}
.chart{border-top:1px solid var(--line);padding-top:12px}.chart h4{margin:0 0 6px;font-size:14px;font-weight:500;color:var(--soft)}
.chart svg{display:block;width:100%;height:auto}.chart text{font-size:13px;fill:var(--soft);font-variant-numeric:tabular-nums}
.nums{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:0 0 14px;border-top:1px solid var(--line);padding-top:12px}.nums dt{font-size:14px;color:var(--soft)}.nums dd{margin:0;font-size:26px;line-height:1.2;font-weight:700;font-variant-numeric:tabular-nums}
.ramp{display:flex;align-items:center;gap:10px;margin-top:10px;font-size:13px;color:var(--soft)}.ramp i{flex:1;height:10px;border-radius:5px;background:linear-gradient(90deg,#0c2745,#45668a 8%,#9eb8cf 44%,#f2f7ff 78%,#f2f7ff 86%,#ffa857 97%)}
[hidden]{display:none!important}
.back{margin-top:10px;min-height:44px;padding:0 14px;border-radius:11px;border:1px solid var(--line);background:none;font-size:14px;font-weight:500}
.dock{position:absolute;left:28px;right:378px;bottom:22px}
.when{display:flex;align-items:baseline;flex-wrap:wrap;gap:2px 14px;font-variant-numeric:tabular-nums}
.when b{font-size:22px;font-weight:600}.when span{color:var(--soft);font-size:14px}
.bar{display:flex;align-items:center;gap:14px;margin-top:4px}
.play{flex:none;width:48px;height:48px;border-radius:50%;border:0;background:var(--sky);color:#04101f;display:grid;place-items:center}
.play svg{width:20px;height:20px;fill:currentColor}
input[type=range]{flex:1;height:44px;margin:0;background:none;-webkit-appearance:none;appearance:none}
input[type=range]::-webkit-slider-runnable-track{height:6px;border-radius:3px;background:linear-gradient(90deg,var(--sky) var(--p,0%),rgba(169,191,212,.3) var(--p,0%))}
input[type=range]::-moz-range-track{height:6px;border-radius:3px;background:rgba(169,191,212,.3)}
input[type=range]::-moz-range-progress{height:6px;border-radius:3px;background:var(--sky)}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:22px;height:22px;margin-top:-8px;border-radius:50%;background:#fff;border:0}
input[type=range]::-moz-range-thumb{width:22px;height:22px;border-radius:50%;background:#fff;border:0}
.foot{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;margin-top:8px}
.foot p{margin:0;font-size:13px;color:var(--soft);flex:1 1 260px;line-height:1.45}
.msg{position:absolute;inset:0;display:grid;place-items:center;text-align:center;padding:24px;color:var(--soft);pointer-events:none}
@media(max-width:900px){
 .app{display:flex;flex-direction:column;min-height:0;border-radius:24px;overflow:clip}
 .stage::after,.top::before{display:none}
 .stage{position:relative;inset:auto;height:58svh;min-height:360px;order:1}
 .top{position:relative;left:auto;top:auto;max-width:none;padding:18px 16px 0;order:0}
 .top h2{font-size:28px}.top p{margin-top:6px;font-size:15px;max-width:none}.top .seg{display:flex;margin-top:12px}.top .seg button{flex:1 1 auto;padding:0 8px}
 .dock{position:relative;left:auto;right:auto;bottom:auto;padding:0 16px;order:2}
 .side{position:relative;right:auto;top:auto;width:auto;max-height:none;margin:16px;order:3}
}
</style>
<div class="app">
  <div class="stage" id="stage"><canvas id="cv" tabindex="0" role="img"></canvas><div class="msg" id="msg" role="status"></div></div>
  <div class="top">
    <h2><span id="h"></span><span class="beta">Beta</span></h2>
    <p id="lede"></p>
    <div class="seg" id="modes" role="group"><button type="button" data-mode="wind" data-t="m.wind"></button><button type="button" data-mode="tracks" data-t="m.tracks"></button><button type="button" data-mode="clouds" data-t="m.clouds"></button></div>
  </div>
  <div class="dock">
    <div class="when"><b id="lead"></b><span id="valid"></span></div>
    <div class="bar"><button class="play" id="play" type="button"></button><input id="time" type="range" min="0" max="120" step="1" value="0"></div>
    <div class="foot"><div class="seg" id="views" role="group"><button type="button" data-view="oblique" aria-pressed="true" data-t="v.oblique"></button><button type="button" data-view="side" aria-pressed="false" data-t="v.side"></button><button type="button" data-view="top" aria-pressed="false" data-t="v.top"></button></div><p id="src"></p></div>
  </div>
  <div class="side">
    <div class="seg" id="picks" role="group"></div><p class="note" id="note" hidden></p>
    <h3 id="ptitle"></h3><p class="where" id="pwhere"></p>
    <div id="p-wind"><div id="layers"></div>
    <div class="shear"><svg id="hodo" viewBox="-56 -56 112 112" aria-hidden="true"></svg><div><span data-t="shear"></span><strong id="skt"></strong><span id="sband"></span></div></div>
    <p class="read" id="read"></p></div>
    <div id="extra"></div>
    <button class="back" id="back" type="button" hidden></button>
  </div>
</div>`;
