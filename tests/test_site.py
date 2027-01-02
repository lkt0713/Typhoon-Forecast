"""建站冒煙測試：不下載任何資料，只確認網站產生器還能跑、產出的頁面沒有明顯壞掉。

    python tests/test_site.py            # 本機
    （CI：.github/workflows/ci.yml 在每個 PR 上跑）

兩個情境：
1. 沒有颱風：generate_forecast_html([]) 要能產出總覽／生成潛勢／說明頁。
2. 用 repo 裡 docs/ 現有的圖檔重建目前的網站（跟自動更新產出的一樣），檢查：
   - 每個 data-i18n 鍵在中英文字典都有，兩邊鍵集合相同
   - 頁面引用的本地圖片／檔案都存在（抓到路徑拼錯）
   - 沒有 None／nan 漏進屬性裡
   - 每顆颱風都有五個分頁與摘要，概況裡的區塊順序正確
   - 3D Beta 頁的檔案、導覽列位置與資料格式
"""
from __future__ import annotations

import ast
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import forecast as f  # noqa: E402
import generate_forecast_website as g  # noqa: E402

PANE_NOW = ['sat', 'ohc', 'shear', 'steer', 't850', 'jtwc', 'official', 'cities', 'tw']
PANE_STRIKE = ['radii', 'strike', 'strikex', 'mine']
PANE_TRACK = ['cmp', 'maps120', 'maps', 'anim', 'trend']


def _i18n_dicts() -> tuple[set, set]:
    s = open(os.path.join(ROOT, 'generate_forecast_website.py'), encoding='utf-8').read()
    a = s.index('const I18N = {'); b = s.index('\n};', a)
    blk = s[a:b]
    en_i, zh_i = blk.index('  en: {'), blk.index('  zh: {')
    key = re.compile(r"^\s+'([^']+)':", re.M)
    return set(key.findall(blk[en_i:zh_i])), set(key.findall(blk[zh_i:]))


def check_html(html: str, docs: str, storms: list[dict]) -> list[str]:
    """回傳問題清單（空＝通過）。"""
    problems = []
    en, zh = _i18n_dicts()
    if en != zh:
        problems.append(f'i18n 鍵不一致：只在 en {sorted(en - zh)[:5]}，只在 zh {sorted(zh - en)[:5]}')
    dynamic = ('catname.', 'city.', 'score.tab.')          # 由資料決定、在字典裡用前綴展開的鍵
    for k in sorted(set(re.findall(r'<[^>]*\sdata-i18n="([^"]+)"', html))):   # 只看標籤，不看腳本註解
        if k not in en and not k.startswith(dynamic):
            problems.append(f'data-i18n="{k}" 不在字典裡')
    for m in re.finditer(r'(?:src|href)="([^"#?:]+\.(?:png|webp|jpg|gif|json|html))(?:\?v=[0-9a-f]{8})?"', html):
        p = m.group(1)
        if not os.path.exists(os.path.join(docs, p)):
            problems.append(f'引用了不存在的檔案 {p}')
    for m in re.finditer(r'(?:src|data-src|value)="([^"#?:]+\.(?:png|webp|jpg|gif))"', html):   # 圖檔同名、內容會換：網址要帶內容雜湊
        if os.path.exists(os.path.join(docs, m.group(1))):
            problems.append(f'圖片網址沒有帶 ?v=（會看到舊圖）：{m.group(1)}')
    for m in re.finditer(r'class="lazy-frag" data-src="([^"]+)"', html):   # 點到分頁才載入的片段也要存在
        if not os.path.exists(os.path.join(docs, m.group(1))):
            problems.append(f'片段不存在 {m.group(1)}')
    for fn in ('site.css', 'site.js', 'sw.js', 'status.json', 'robots.txt', 'sitemap.xml', '404.html'):   # 拆出去的樣式／腳本與附屬檔
        if not os.path.exists(os.path.join(docs, fn)):
            problems.append(f'缺 {fn}')
    if 'site.css?v=' not in html or 'site.js?v=' not in html:
        problems.append('頁面沒有引用 site.css／site.js')
    for m in re.finditer(r'="(None|nan|undefined)"', html):
        problems.append(f'屬性值漏出 {m.group(0)} @{m.start()}')
    tids = sorted({s['track_id'] for s in storms})
    for tid in tids:
        if f'data-view="storm/{tid}"' not in html:
            problems.append(f'{tid} 沒有颱風頁'); continue
        v = html[html.index(f'data-view="storm/{tid}"'):]
        tabs = re.findall(rf'class="model-tab-btn storm-tab[^"]*" role="tab" aria-selected="(?:true|false)" data-track="{tid}-tabs" data-model="([^"]+)"', v)
        if tabs != ['now', 'track', 'strike', 'intensity', 'score'][:len(tabs)] or len(tabs) < 3:
            problems.append(f'{tid} 分頁不對：{tabs}')
        if 'class="storm-summary"' not in v:
            problems.append(f'{tid} 沒有白話摘要')
        if f'data-src="frag/{tid}_score.html"' not in v and 'score.pending' not in v:
            problems.append(f'{tid} 校驗分頁沒有片段佔位')
        for pid, want in (('now', PANE_NOW), ('track', PANE_TRACK), ('strike', PANE_STRIKE)):
            m = re.search(rf'class="model-panel tab-pane" data-track="{tid}-tabs" data-model="{pid}"', v)
            if not m:
                continue
            n = re.search(r'class="model-panel tab-pane"', v[m.end():])
            got = re.findall(rf'id="sec-{tid}-(\w+)"', v[m.end():m.end() + (n.start() if n else len(v))])
            if [x for x in want if x in got] != got:
                problems.append(f'{tid} {pid} 區塊順序 {got}，應為 {want} 的子序列')
    return problems


def check_dateline() -> list[str]:
    """路徑跨過換日線（經度 179 → -179）時，城市侵襲機率不能把沿途同緯度的城市算進去。"""
    import numpy as np
    problems = []
    # 兩條都在東京的緯度附近、從 170E 往東跨過換日線，離東京三千公里以上
    tracks = [(np.array([170.0, 176.0, 179.0, -178.0, -174.0]), np.array([35.2, 35.4, 35.6, 35.7, 35.9]), np.arange(5) * 6.0),
              (np.array([172.0, 178.5, -177.5]), np.array([37.3, 37.5, 37.7]), np.arange(3) * 6.0)]
    st = f.city_strike_stats(tracks, '2026-01-01T00:00Z')
    for city in ('tokyo', 'seoul', 'shanghai', 'taipei'):
        if (st.get(city) or {}).get('p'):
            problems.append(f'跨換日線的路徑被算成侵襲 {city}：{st[city]}')
    tw = f.county_window_stats(tracks, '2026-01-01T00:00Z')
    if any((v or {}).get('p') for k, v in tw.items() if not k.startswith('_')):
        problems.append('跨換日線的路徑被算成經過臺灣縣市')
    xs, _, _ = f._densify_track(tracks[0][0], tracks[0][1], tracks[0][2])
    if xs.max() - xs.min() > 30:
        problems.append(f'_densify_track 跨換日線後經度範圍 {xs.min():.0f}～{xs.max():.0f}')
    return problems


def rebuild_from_docs(src_docs: str, out_docs: str) -> list[dict]:
    """用 docs/ 裡現有的產物重建 storms（與自動更新的結果相同），不跑預報、不下載。"""
    live = open(os.path.join(src_docs, 'index.html'), encoding='utf-8').read()
    site = json.loads(re.search(r'<script id="site-data" type="application/json">(.*?)</script>', live, re.S).group(1))
    globe = {s['id']: s for s in site['globe']['storms']}
    D = out_docs
    storms = []
    for tid, gs in globe.items():
        obs_csv = os.path.join(ROOT, 'docs', 'verification', 'obs', f'{tid}.csv')
        obs = open(obs_csv).read().strip().splitlines()[-1].split(',')[0] if os.path.exists(obs_csv) else '2026-01-01T00:00Z'
        jt = {'name': gs['name'], 'latitude': f"{gs['lat']}N", 'longitude': f"{gs['lon']}E", 'max_winds_kt': gs['kt'],
              'pressure_mb': None, 'update_time': f"{obs[8:10]}{obs[11:13]}{obs[14:16]}Z",
              'forecast_track': [[la, lo % 360, kt, tau] for la, lo, kt, tau in gs['track'][1:]]}
        group = []
        for cfg in f.MODEL_CONFIGS:
            pre = cfg['local_prefix']
            pre = '' if pre == 'WNC2-r2' else pre + '_'
            P = lambda name: (os.path.join(D, f'{pre}{tid}_{name}') if os.path.exists(os.path.join(D, f'{pre}{tid}_{name}')) else None)
            if not P('Forecast_Map.png'):
                continue
            ens, det = f._ens_name(cfg), cfg.get('det_name')
            group.append({'track_id': tid, 'model': cfg['display'], 'ens_name': ens,
                          'forecast_map_path': P('Forecast_Map.png'), 'forecast_map_120_path': P('Forecast_Map_120h.png'), 'wind_radii_path': P('Wind_Radii.png'), 'forecast_map_history': [],
                          'strike_map_path': P('Strike_Probability.png'), 'plume_path': P('Intensity_Plume.png'),
                          'trend_path': P('Track_Trend.png'), 'det_trend_path': P('Det_Track_Trend.png'),
                          'det_name': det if P('Det_Track_Trend.png') else None,
                          'current_info': {'jtwc': jt}, 'frames_dir': os.path.join(D, f'animation_frames_{pre}{tid}')})
        if not group:
            continue
        head = group[0]
        L = lambda n: os.path.join(D, f'WNC2-1000_{tid}_{n}')
        head.update({
            'comparison_map_path': os.path.join(D, f'{tid}_Model_Comparison.png'),
            'strike_1000_path': L('Strike_Probability.png'), 'plume_1000_path': L('Intensity_Plume.png'),
            'strike_1000_extra': [(lbl, L(n)) for lbl, n in (('0–72 h', 'Strike_0_72h.png'), ('72–120 h', 'Strike_72_120h.png'),
                                                             ('120 h+', 'Strike_120_endh.png'), ('34 kt', 'Wind34_Probability.png'))],
            'ohc_path': os.path.join(D, 'WP_OHC.png'), 'shear_path': os.path.join(D, f'{tid}_Shear.png'), 'ohc_track_path': os.path.join(D, f'{tid}_OHC_Track.png'),
            'steering_maps': [(f"+{int(re.search(r'_(\d+)h', p).group(1))} h", p) for p in sorted(glob.glob(os.path.join(D, 'WP_Steering_*h.png')))],
            't850_maps': [(f"+{int(re.search(r'_(\d+)h', p).group(1))} h", p) for p in sorted(glob.glob(os.path.join(D, 'WP_T850_*h.png')))],
            'satellite_maps': [('Enhanced IR', os.path.join(D, f'satellite_frames_{tid}_IR')),
                               ('Grayscale IR', os.path.join(D, f'satellite_frames_{tid}_Gray'))],
            'tracks_json': os.path.join(D, f'{tid}_Tracks.json'),
        })
        off = os.path.join(D, f'{tid}_Official.png')
        jo = f._jtwc_official(head)
        if os.path.exists(off) and jo:
            head['official'] = {'path': off, 'forecasts': [jo]}
        storms += group
    card = f.compute_scorecard()
    for tid in {s['track_id'] for s in storms}:
        head = next(s for s in storms if s['track_id'] == tid)
        head['scorecard'], head['scorecard_all'] = card.get(tid, {}), card.get('_all', {})
    gen = [(os.path.basename(p)[len('WP_Genesis_Potential_'):-4] or 'WN2-C r2', p)
           for p in sorted(glob.glob(os.path.join(D, 'WP_Genesis_Potential*.png')))]
    g.generate_forecast_html(storms, os.path.join(D, 'index.html'), genesis_map_paths=gen)
    return storms


def check_new_year() -> list[str]:
    """跨年：颱風編號的年份、逐年分開的校驗、生成訊號的歸組。"""
    import json
    from datetime import datetime, timezone
    import pandas as pd
    import noaa_atcf as na
    problems = []
    jan = datetime(2027, 1, 1, 0, tzinfo=timezone.utc)
    for num, want in ((32, 'WP322026'), (1, 'WP012027')):        # 跨年的 32 號仍是 2026 的；1 號才是新的一年
        line = f'WP, {num}, 2027010100, 03, AIGF, 024, 150N, 1400E, 60, 980'
        got = set(na.parse_atcf(line, 0, jan)['track_id'])
        if got != {want}:
            problems.append(f'2027-01-01 的 {num} 號颱風被編成 {got}，應為 {want}')
    t0 = pd.Timestamp('2026-11-24T00:00Z')
    day = pd.Timedelta(days=1)
    sigs = [(t0, 5.5, 155.0, False), (t0 + day, 6.0, 152.0, False), (t0 + day, 6.0, 109.0, True)]    # 前兩個是同一個系統
    n = [len(x) for x in g._genesis_systems(sigs)]
    if sorted(n) != [1, 2]:
        problems.append(f'生成訊號歸組錯誤：{n}')
    with tempfile.TemporaryDirectory() as tmp:
        adir = os.path.join(tmp, 'archive'); os.makedirs(adir)
        def season(tid, km):
            cell = {str(h): [km, 9] for h in (24, 48, 72, 96, 120)}
            return {'all': {'homog': {'WN3-C': cell}, 'all': {'WN3-C': cell}},
                    'storms': [{'id': tid, 'name': tid, 'last': tid, 'h': {'72': {'WN3-C': [km, 9]}}}]}
        with open(os.path.join(adir, '_season.json'), 'w', encoding='utf-8') as fh:
            json.dump({'det': [], 'years': {'2026': season('WP312026', 111), '2027': season('WP012027', 222)}}, fh)
        g._load_archive(tmp)
        got = [y for y, _ in g._SEASON_YEARS]
        if got != ['2027', '2026']:
            problems.append(f'逐年颱風季 {got}，應為 2027、2026')
        for (y, fn), own, other in zip(g._SEASON_YEARS, ('222', '111'), ('111', '222')):
            h = open(os.path.join(adir, fn), encoding='utf-8').read()
            if f'>{own}<' not in h or f'>{other}<' in h:
                problems.append(f'{y} 年的校驗混到別年')
    return problems


def check_gefs_genesis_file() -> list[str]:
    """GEFS 生成追蹤的解析：NCEP 實際檔案的兩列（2026-12-29 00Z ap01），低層熱力風在第 23 欄。"""
    import noaa_atcf as n
    import ecmwf_bufr as e
    from datetime import datetime
    head = 'TG, 0037, 2026122900_F066_297N_1396W_FOF, 2026122900, 03, AP01, '
    text = (head + '066, 297N, 1396W,  43, 1006, XX,  34, NEQ, 0000, 0074, 0243, 0000, 1007,   52,  142,   -999,  -9999,  -9999, N,  109,  197\n'
            + head + '072, 301N, 1347W,  49,  992, XX,  34, NEQ, 0000, 0247, 0314, 0555, 1003,  373,   79,    441,  -1229,  -5274, N,   87,  194\n')
    problems = []
    if f.VTL_COL != e.VTL_COL:
        problems.append('forecast 與 ecmwf_bufr 的低層熱力風欄名不同')
    d = n.parse_atcf_gen(text, 1, datetime(2026, 12, 29))
    v = d[n.VTL_COL].tolist()
    if len(d) != 2 or v[0] == v[0] or v[1] != -122.9 or d['wind_kt'].tolist() != [43, 49]:
        problems.append(f'解析結果不對：{d.to_dict("records")}')
    with tempfile.TemporaryDirectory() as tmp:
        for name, tracks, ok in (('有路徑', d, True), ('沒有路徑', n.parse_atcf_gen('', 0, datetime(2026, 12, 29)), True),
                                 ('舊格式', d.drop(columns=n.VTL_COL), False)):
            p = os.path.join(tmp, 'g.csv')
            n._write_csv(n._to_paired(tracks, datetime(2026, 12, 29)), p, 'test')
            if n.has_genesis(p) != ok:
                problems.append(f'{name}的潛勢檔應{"視為已完成" if ok else "重抓"}')
        if n.has_genesis(os.path.join(tmp, 'none.csv')):
            problems.append('檔案不在卻說已經有了')
    return problems


def check_gefs_no_storms() -> list[str]:
    """全球沒有颱風時 tctrack 只有 XML 總表：要當成「沒有颱風」繼續抓生成追蹤，不是「尚未上架」。"""
    import noaa_atcf as n
    import pandas as pd
    from types import SimpleNamespace
    cycle, problems, keep = datetime(2027, 1, 1, 12, tzinfo=n.timezone.utc), [], (n._get, n._list_dir)
    xml = 'kwbc_20270101120000_GEFS_glob_prod_esttr_glo.xml'
    empty = ''.join(f'<data type="ensembleForecast" member="{i}" />' for i in range(31))
    storm = empty + '<data type="ensembleForecast" member="31"><disturbance></disturbance></data>'
    try:
        for name, names, text, want in (('總表是空的', {xml}, empty, n.FETCH_NO_STORMS), ('總表裡有颱風', {xml}, storm, n.FETCH_UNAVAILABLE),
                                        ('總表還沒寫完', {xml}, '', n.FETCH_UNAVAILABLE), ('什麼都還沒有', set(), '', n.FETCH_UNAVAILABLE)):
            with tempfile.TemporaryDirectory() as tmp:
                n._list_dir = lambda *a: names
                n._get = lambda url: SimpleNamespace(status_code=200, text=text, raise_for_status=lambda: None)
                got = n.fetch_ensemble('GFS', cycle, {'local_prefix': 'GFS', 'ensemble_dir': tmp, 'mean_dir': tmp + '/m'})
                done = [p for p in glob.glob(tmp + '/*_paired.csv') if pd.read_csv(p, comment='#').empty]
                if got != want or len(done) != (want == n.FETCH_NO_STORMS):
                    problems.append(f'{name}：{got}，寫出 {len(done)} 個空檔')
    finally:
        n._get, n._list_dir = keep
    return problems


def check_genesis_signal() -> list[str]:
    """生成訊號：哪些路徑算「新系統」、分母用系集成員數、封面換成有訊號的模式。"""
    import json
    import pandas as pd
    problems = []
    def tr(tid, s, pts, kt=40, t0=0):
        return [dict(track_id=tid, sample=s, lat=a, lon=o, lead_time_hours=t0 + 6 * i, wind=kt) for i, (a, o) in enumerate(pts)]
    wp = [(10, 140), (11, 139), (12, 138)]
    rows = (tr('7', 0, wp) + tr('8', 0, wp)                          # 同一個成員兩個系統，只算一次
            + tr('71W', 1, wp) + tr('WP962026(4)', 2, wp)            # ECMWF 自己生成的、擾動：算
            + tr('WP312026', 3, wp) + tr('28W', 4, wp)               # 已經有編號：不算
            + tr('9', 5, wp[:2]) + tr('9', 6, [(45, 150)] * 4) + tr('9', 7, [(10, -60)] * 4)   # 太短、中緯度、大西洋：不算
            + tr('10', 8, wp, kt=33) + tr('70B', 9, [(8, 100.4), (8, 99), (8, 97), (9, 95)], kt=33)      # 沒到 34 kt：不算
            + tr('70W', 3, [(10.5, 140.5), *wp], t0=6)               # 現行颱風的分身（同位置、晚 6 小時）：不算
            + tr('75W', 3, [(12, 138.5), (13, 137), (14, 136)], t0=42)       # 分身跟丟後又重編號：不算
            + tr('WP312026', 10, wp) + tr('72W', 10, [(12, 165), (12, 164), (13, 163), (13, 161)], t0=6)   # 有現行颱風，遠處另有新系統：算
            + tr('70B', 11, [(8, 101)] * 3, kt=20) + tr('70B', 11, [(9, 92)] * 3, kt=54, t0=18))             # 走進孟加拉灣才增強：不算
    got = f.genesis_signal(pd.DataFrame(rows), 50)
    if (got['hits'], got['n'], got['share']) != (4, 50, 8.0):
        problems.append(f'生成訊號 {got}，應為 4/50')
    # GEFS：冷心的低壓（溫帶氣旋）不算；剛生成接近 0 的、整條沒有值的要留；第一點缺值用下一點補
    nan = float('nan')
    for name, vtl, hit in (('暖心', [nan, 40, 90], 1), ('剛生成', [nan, -45, -30], 1), ('沒有值', [nan] * 3, 1),
                           ('冷心', [nan, -300, -400], 0), ('強度達標時冷心', [nan, 20, -300], 0)):
        d = pd.DataFrame(tr('TG0001', 0, wp, kt=40)).assign(**{f.VTL_COL: vtl})
        if name == '強度達標時冷心':
            d['wind'] = [20, 25, 45]
        if f.genesis_signal(d, 31)['hits'] != hit:
            problems.append(f'GEFS 生成訊號：{name}的路徑應{"" if hit else "不"}計入')
    if f.genesis_signal(pd.DataFrame(), 64) != {'hits': 0, 'n': 64, 'share': 0.0}:
        problems.append('空的潛勢檔應該是 0/64')
    entries = [('WN3-C', 'a.png'), ('GENC', 'b.png')]
    with tempfile.TemporaryDirectory() as tmp:
        for shares, lead, strong in (((0, 9.6), 'GENC', ['GENC']), ((12, 40), 'WN3-C', ['WN3-C', 'GENC']), ((0, 0), 'WN3-C', [])):
            with open(os.path.join(tmp, 'genesis.json'), 'w') as fh:
                json.dump({'models': {m: {'share': v} for (m, _), v in zip(entries, shares)}}, fh)
            s = g.GenesisSignals(tmp, entries)
            if (s.lead, s.strong) != (lead, strong):
                problems.append(f'生成訊號 {shares}：封面 {s.lead}、有訊號 {s.strong}，應為 {lead}、{strong}')
        os.remove(os.path.join(tmp, 'genesis.json'))
        if g.GenesisSignals(tmp, entries).known:
            problems.append('沒有 genesis.json 時不該有數字')
    return problems


def check_phone_charts(docs: str) -> list[str]:
    """手機會藏起 .sc-desk：每張折線圖都要有對應的 .sc-phone，否則手機上只剩圖例。"""
    problems = []
    for fn in [os.path.join(docs, 'index.html')] + glob.glob(os.path.join(docs, 'frag', '*.html')) + glob.glob(os.path.join(docs, 'archive', '*.html')):
        h = open(fn, encoding='utf-8').read()
        d, p = h.count('class="sc-desk"'), h.count('class="sc-phone"')
        if d != p:
            problems.append(f'{os.path.basename(fn)} 有 {d} 張桌機折線圖、{p} 張手機折線圖')
    return problems


def check_3d(html: str, docs: str) -> list[str]:
    """3D Beta 頁：排在歷史旁邊、檔案齊全、中英文字一致、風場壓縮前後一致。"""
    import numpy as np
    import view3d
    bad = []
    for name, links in (('頁首', re.search(r'<nav class="top-nav".*?</nav>', html, re.S)), ('手機底部', re.search(r'<nav class="bottom-nav".*?</nav>', html, re.S))):
        order = re.findall(r'data-route="([^"]+)"', links.group(0)) if links else []
        if 'archive' not in order or order[order.index('archive') + 1:][:1] != ['3d']:
            bad.append(f'{name}導覽列的 3D Beta 不在歷史旁邊：{order}')
    src = re.search(r'id="v3d"[^>]*data-src="([^"?]+)\?v=(\w+)"', html)
    if not src or not os.path.exists(os.path.join(docs, src.group(1))):
        return bad + ['找不到 3D 頁的程式']
    if '"three/addons/"' not in html:
        bad.append('缺 three.js 的 importmap')
    out = os.path.join(docs, '3d')
    for fn in os.listdir(g.WEB3D_DIR):
        if not os.path.exists(os.path.join(out, fn)):
            bad.append(f'docs/3d/ 少了 {fn}')
        if fn.endswith('.js'):
            code = open(os.path.join(out, fn), encoding='utf-8').read()
            for dep, ver in re.findall(r"from '\./([\w-]+\.js)(\?v=\w+)?'", code):
                if ver != f'?v={src.group(2)}' or not os.path.exists(os.path.join(out, dep)):
                    bad.append(f'{fn} 引用 {dep}{ver} 不對')
    if shutil.which('node'):
        js = ("import {TX} from './text.js'; const k = o => Object.keys(o).sort().join(); "
              "if (k(TX.zh) !== k(TX.en)) throw new Error('zh/en keys differ');")
        for args, code in ([['--input-type=module', '-e', js], None],
                           *[[['--input-type=module', '--check'], open(os.path.join(g.WEB3D_DIR, fn), encoding='utf-8').read()]
                             for fn in sorted(os.listdir(g.WEB3D_DIR)) if fn.endswith('.js')]):
            r = subprocess.run(['node', *args], input=code, capture_output=True, text=True, cwd=g.WEB3D_DIR)
            if r.returncode:
                bad.append(f'3D 程式檢查失敗：{r.stderr.strip()[-300:]}')
    # 系集路徑：10 個成員裡只有 1 個撐到最後，離散度要停在剩 3 個的時候，不能變成 0
    if shutil.which('node'):
        code = open(os.path.join(g.WEB3D_DIR, 'tracks.js'), encoding='utf-8').read()
        stub = ("const any = () => new Proxy(function () {}, {get: (o, k) => k === Symbol.toPrimitive ? () => 0 : any(), "
                "set: () => true, construct: any, apply: any}); const THREE = any();")      # 不需要真的畫圖
        js = code.replace("import * as THREE from 'three';", stub) + """
const ends = [48, 48, 48, 48, 48, 48, 48, 72, 72, 120];
const rows = ends.map((end, i) => ({e: 'ECMWF-ENS', t: Array.from({length: end / 6 + 1}, (_, k) => [k * 6, 15 + k * .2 + i * .1, 130 - k * .3, 50])}));
const c = new Proxy({}, {get: (o, k) => k === 'X' || k === 'Z' ? v => v : any()});
const v = await create(c, {rows, box: [100, 180, 0, 50], hours: 240, obs: [], name: 'T', init: '2026-10-29T00Z', inits: []});
const s = v.state().spread[0], got = s.map((x, i) => x == null ? -1 : i * 6).filter(x => x >= 0);
if (got.at(-1) !== 72 || s.slice(0, 13).some(x => !(x > 0))) throw new Error('spread ends at ' + got.at(-1) + ' h: ' + s.slice(0, 21));
"""
        r = subprocess.run(['node', '--input-type=module'], input=js, capture_output=True, text=True)
        if r.returncode:
            bad.append(f'系集離散度不對：{r.stderr.strip()[:400]}')
    # 範例檔拆開、重新壓縮後要完全相同
    blob = open(os.path.join(g.WEB3D_DIR, 'infa.bin'), 'rb').read()
    head, steps = view3d.unpack_wind(blob)
    _, again = view3d.unpack_wind(view3d.pack_wind(steps, datetime(2026, 10, 29)))
    if len(steps) != len(view3d.STEPS) or any(not np.allclose(a[k], b[k], atol=1e-3) for a, b in zip(steps, again) for k in view3d.KEYS):
        bad.append('風場壓縮前後不一致')
    return bad


def check_archive_trends(docs: str) -> list[str]:
    """歷史頁的預報趨勢：每顆颱風的模式分頁都照固定順序，存檔裡的模式一個不少。"""
    bad = []
    for path in sorted(glob.glob(os.path.join(docs, 'archive', 'WP*_trend.html'))):
        tid = os.path.basename(path).split('_')[0]
        frag = open(path, encoding='utf-8').read()
        tabs = re.findall(r'class="model-tab-btn[^>]*data-model="([^"]+)"', frag)
        panels = re.findall(r'class="model-panel"[^>]*data-model="([^"]+)"', frag)
        saved = [lbl for lbl, _ in json.load(open(os.path.join(docs, 'archive', f'{tid}.json'), encoding='utf-8')).get('trends', [])]
        if len(saved) > 1 and (tabs != [m for m in g.ARCHIVE_MODEL_ORDER if m in saved] or panels != tabs):
            bad.append(f'{tid} 的模式順序不對：{tabs}')
    return bad


def check_map_assets(docs: str) -> list[str]:
    """大地圖：程式、三種精細度的海岸線都要在 docs/map/，模組互相引用時帶同一個版本號，語法也要對。"""
    bad = []
    os.makedirs(docs, exist_ok=True)
    url = g._write_map_assets(docs)
    ver = url.split('?v=')[-1]
    for fn in ('bigmap.js', 'coast.js', 'coast-a.json', 'coast-b.json', 'coast-c.json'):
        if not os.path.exists(os.path.join(docs, 'map', fn)):
            bad.append(f'docs/map/ 缺 {fn}')
    js = open(os.path.join(docs, 'map', 'bigmap.js'), encoding='utf-8').read()
    if f"from './coast.js?v={ver}'" not in js:
        bad.append('bigmap.js 引用 coast.js 時沒有帶版本號')
    for fn in ('bigmap.js', 'coast.js') if shutil.which('node') else ():
        r = subprocess.run(['node', '--check', '--input-type=module'], capture_output=True, text=True,
                           input=open(os.path.join(docs, 'map', fn), encoding='utf-8').read())
        if r.returncode:
            bad.append(f'{fn} 語法錯誤：{r.stderr.strip()[:200]}')
    return bad


def check_design(html: str) -> list[str]:
    """版面規則：圓角、字重只用固定幾級（800 只給颱風名字與大標題），頁首按鈕不用 emoji，播放與暫停圖示不會同時出現，動畫換格不淡入。"""
    bad = []
    css = g._CSS
    for v in sorted({v.strip() for v in re.findall(r'border-radius: *([^;}]+)', css)}):
        if not re.fullmatch(r'(?:(?:var\(--(?:r-(?:xl|lg|md|sm|xs)|radius)\)|calc\(var\(--r-xl\) - \d+px\)|999px|50%|0|inherit)(?: !important)? ?)+', v):
            bad.append(f'圓角 {v} 不在共用的五級裡（用 --r-xl／lg／md／sm／xs）')
    odd = {w for w in re.findall(r'font-weight: *(\d+)', css)} - {'400', '500', '600', '700', '800'}
    if odd:
        bad.append(f'字重 {sorted(odd)} 不在 400／500／600／700／800 裡')
    head = re.search(r'<header id="site-header">.*?</header>', html, re.S).group(0)
    if re.search('[\U0001F300-\U0001FAFF\u2600-\u27BF]', head):
        bad.append('頁首還有 emoji 圖示')
    if css.rfind('.ic-play, .ic-pause { display') > css.find('.ic-pause, .player.playing .ic-play { display:none'):
        bad.append('播放鈕：顯示規則排在隱藏規則後面，播放與暫停圖示會同時出現')
    if any('transition' in b for sel, b in re.findall(r'([^{}]*)\{([^{}]*)\}', css) if re.search(r'\.(?:frame|is-front|was-front)\b(?!-)', re.sub(r':not\([^)]*\)', '', sel))):
        bad.append('動畫的圖片不能淡入（transition）：拉時間軸時會透出底色，一閃一閃')
    return bad


def check_js_names(site_js: str, tmp: str) -> list[str]:
    """腳本裡用到的名字都要有定義：刪掉一段程式時，別的地方還在用的常數或函式會在這裡被抓到。需要 node（npx eslint），沒有就略過。"""
    if not shutil.which('npx'):
        return []
    d = os.path.join(tmp, 'js'); os.makedirs(d, exist_ok=True)
    shutil.copy(site_js, d)
    for p in glob.glob(os.path.join(ROOT, 'webmap', '*.js')) + glob.glob(os.path.join(ROOT, 'web3d', '*.js')):
        shutil.copy(p, os.path.join(d, f'{os.path.basename(os.path.dirname(p))}_{os.path.basename(p)}'))
    names = ('Blob CustomEvent DOMMatrix DecompressionStream Event Image IntersectionObserver MutationObserver Node Option Path2D '
             'ResizeObserver Response TextDecoder URL atob cancelAnimationFrame clearTimeout console createImageBitmap devicePixelRatio '
             'document fetch getComputedStyle history innerHeight innerWidth localStorage location matchMedia navigator performance '
             'requestAnimationFrame scrollY sessionStorage setInterval setTimeout window').split()
    with open(os.path.join(d, 'eslint.config.mjs'), 'w', encoding='utf-8') as fh:
        fh.write("export default [{files: ['**/*.js'], languageOptions: {ecmaVersion: 2023, sourceType: 'module', globals: "
                 + json.dumps({n: 'readonly' for n in names}) + "}, rules: {'no-undef': 'error', 'no-dupe-keys': 'error', 'no-const-assign': 'error'}}];")
    try:
        r = subprocess.run(['npx', '--yes', 'eslint@9.39.5', '-f', 'json', '.'], cwd=d, capture_output=True, text=True, timeout=180)
        res = json.loads(r.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        print('[TEST] eslint 跑不起來（可能沒有網路），略過腳本名稱檢查')
        return []
    return [f"{os.path.basename(x['filePath'])}:{m['line']} {m['message']}" for x in res for m in x['messages']]


def check_fonts() -> list[str]:
    """圖裡用到的中文字，自帶的字型都要有，否則會畫成空心方塊。字型只收常用字，新增文字時由這裡把關。
    英數與符號也要是同一套字，不然圖上會混進 matplotlib 內建的 DejaVu Sans。"""
    from matplotlib import font_manager
    from matplotlib.ft2font import FT2Font
    src = open(os.path.join(ROOT, 'forecast.py'), encoding='utf-8').read()
    # 只看畫圖的程式碼裡的字串：註解、docstring 與 print 的內容不會畫進圖裡
    text = set()
    tree = ast.parse(src)
    skip = {id(sub) for n in ast.walk(tree) if (isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'print')
            or (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)) for sub in ast.walk(n)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip:
            text |= set(n.value)
    text = {c for c in text if ord(c) > 0x20}
    problems = []
    for weight, fn in (('normal', 'ChironGoRoundTC-Regular.ttf'), ('bold', 'ChironGoRoundTC-Bold.ttf')):
        used = os.path.basename(font_manager.findfont(font_manager.FontProperties(weight=weight)))
        if used != fn:
            problems.append(f'圖表的{weight}字用到 {used}，應該是 {fn}')
        have = set(FT2Font(os.path.join(ROOT, 'fonts', fn)).get_charmap())
        miss = sorted(c for c in text if ord(c) not in have)
        if miss:
            problems.append(f'{fn} 缺 {"".join(miss)}')
    return problems


def main() -> int:
    bad = [f'[字型] {p}' for p in check_fonts()]
    if g.CHANGELOG[0][0] != g.SITE_VERSION:                     # 改版號時記得補更新內容
        bad.append(f'更新內容最新一版 {g.CHANGELOG[0][0]} 與 SITE_VERSION {g.SITE_VERSION} 不一致')
    with tempfile.TemporaryDirectory() as tmp:
        # 1. 沒有颱風
        empty = os.path.join(tmp, 'empty'); os.makedirs(empty)
        g.generate_forecast_html([], os.path.join(empty, 'index.html'), genesis_map_paths=[])
        h = open(os.path.join(empty, 'index.html'), encoding='utf-8').read()
        for marker in ('data-view="overview"', 'data-view="about"', 'id="site-data"'):   # 沒有潛勢圖時不會有生成潛勢頁
            if marker not in h:
                bad.append(f'[空站] 缺 {marker}')
        bad += [f'[空站] {p}' for p in check_html(h, empty, [])]
        bad += [f'[換日線] {p}' for p in check_dateline()]
        bad += [f'[跨年] {p}' for p in check_new_year()]
        bad += [f'[生成訊號] {p}' for p in check_genesis_signal()]
        bad += [f'[GEFS 生成追蹤] {p}' for p in check_gefs_genesis_file()]
        bad += [f'[大地圖] {p}' for p in check_map_assets(os.path.join(tmp, 'map-test'))]
        bad += [f'[GEFS 沒有颱風] {p}' for p in check_gefs_no_storms()]

        # 2. 用 docs/ 重建目前的網站
        src = os.path.join(ROOT, 'docs')
        if os.path.exists(os.path.join(src, 'index.html')):
            out = os.path.join(tmp, 'docs')
            shutil.copytree(src, out, ignore=shutil.ignore_patterns('animation_frames_*', 'satellite_frames_*', 'verification'))
            # 動畫／衛星幀只要目錄存在、有一幀就夠（省時間）
            for d in glob.glob(os.path.join(src, '*_frames_*')):
                if os.path.isdir(d):
                    od = os.path.join(out, os.path.basename(d)); os.makedirs(od, exist_ok=True)
                    for fn in sorted(os.listdir(d))[:2]:
                        shutil.copy(os.path.join(d, fn), od)
            storms = rebuild_from_docs(src, out)
            h = open(os.path.join(out, 'index.html'), encoding='utf-8').read()
            bad += [f'[重建] {p}' for p in check_html(h, out, storms)]
            bad += [f'[手機圖] {p}' for p in check_phone_charts(out)]
            bad += [f'[3D] {p}' for p in check_3d(h, out)]
            bad += [f'[歷史趨勢] {p}' for p in check_archive_trends(out)]
            bad += [f'[版面] {p}' for p in check_design(h)]
            bad += [f'[腳本] {p}' for p in check_js_names(os.path.join(out, 'site.js'), tmp)]
            print(f'[TEST] 重建 {len({s["track_id"] for s in storms})} 顆颱風、{len(storms)} 個模式項目，頁面 {len(h) // 1024} KB')
    for p in bad:
        print('FAIL:', p)
    print('[TEST]', 'OK' if not bad else f'{len(bad)} 個問題')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
