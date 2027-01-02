"""做一個有兩顆假颱風的小網站，給 tests/browser_check.js 用真的瀏覽器操作。不下載任何資料。

    python tests/browser_site.py OUT_DIR

平常 docs/ 裡不一定有活躍颱風，颱風頁就測不到，所以自己造：圖片是純色小圖，路徑是算出來的假路徑。
"""
from __future__ import annotations

import json
import os
import shutil
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_site as t  # noqa: E402

f, g, ROOT = t.f, t.g, t.ROOT
MODELS = ['WN3-C', 'GENC', 'AIFS', 'ECMWF']
INIT, PREV = '2026-10-22T18:00:00Z', '2026-10-22T12:00:00Z'


def build(out: str) -> None:
    shutil.rmtree(os.path.join(out, 'archive'), ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    shutil.copytree(os.path.join(ROOT, 'docs', 'archive'), os.path.join(out, 'archive'))
    n = 0

    def pic(name: str, size=(900, 640)) -> str:
        nonlocal n
        n += 1
        p = os.path.join(out, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        Image.new('RGB', size, (40 + n * 37 % 160, 60 + n * 53 % 160, 90 + n * 71 % 160)).save(p)
        return p

    def tracks(k: int, hours: int) -> dict:
        members = [[[round(20 + h * .09 + i * .05 * h / 24, 2), round(128 - h * .05 + (i - 5) * .12 * h / 24 + k * .3, 2),
                     max(20, 85 + (i - 5) * 2 - h // 3), h] for h in range(0, hours + 1, 6)] for i in range(12)]
        mean = [[round(sum(m[j][c] for m in members) / 12, 2) for c in range(3)] + [members[0][j][3]] for j in range(len(members[0]))]
        return {'members': members, 'mean': mean, 'det': members[3] if k > 1 else [], 'det_init': INIT if k > 1 else None,
                'det_name': ['', '', 'AIFS-single', 'ECMWF HRES'][k] or None}

    steer = {key: [(f'+{h} h', pic(f'{key}_{h:03d}h.png')) for h in range(0, 121, 24)] for key in ('WP_Steering', 'WP_T850')}
    storms = []
    for s, (tid, name, kt) in enumerate((('WP912026', 'Testa', 90), ('WP922026', 'Testo', 45))):
        for init, hours in ((INIT, 144), (PREV, 120)):
            fn = f'{tid}_Tracks.json' if init == INIT else f'{tid}_Tracks_2026102212.json'
            json.dump({'track_id': tid, 'init': init, 'inits': {m: init for m in MODELS}, 'runs': [INIT, PREV],
                       'models': {m: tracks(k, hours) for k, m in enumerate(MODELS)}}, open(os.path.join(out, fn), 'w'))
        for d, size in ((f'satellite_frames_{tid}_IR', (600, 450)), (f'satellite_frames_{tid}_Gray', (600, 450)),
                        (f'animation_frames_{tid}', (700, 500))):
            for i in range(18):
                pic(f'{d}/{i:03d}.webp', size)
        jt = {'name': name, 'latitude': '20.0N', 'longitude': '128.0E', 'max_winds_kt': kt, 'pressure_mb': None, 'update_time': '230000Z',
              'forecast_track': [[20 + h * .09, 128 - h * .05, kt - h // 4, h] for h in (12, 24, 48, 72, 96)]}
        for k, m in enumerate(MODELS):
            tr = [([p[1] for p in x], [p[0] for p in x], [p[3] for p in x]) for x in tracks(k, 144)['members']]
            storms.append({'track_id': tid, 'model': m, 'ens_name': {'AIFS': 'AIFS-ENS', 'ECMWF': 'ECMWF-ENS'}.get(m, m),
                           'current_info': {'jtwc': jt}, 'forecast_map_history': [],
                           'forecast_map_path': pic(f'{m}_{tid}_Forecast_Map.png'), 'forecast_map_120_path': pic(f'{m}_{tid}_Forecast_Map_120h.png'),
                           'strike_map_path': pic(f'{m}_{tid}_Strike_Probability.png'), 'plume_path': pic(f'{m}_{tid}_Intensity_Plume.png', (900, 700)),
                           'trend_path': pic(f'{m}_{tid}_Track_Trend.png'), 'frames_dir': os.path.join(out, f'animation_frames_{tid}'),
                           'city_strike': f.city_strike_stats(tr, INIT), 'tw_counties': f.county_window_stats(tr, INIT)})
        storms[-len(MODELS)].update({
            'comparison_map_path': pic(f'{tid}_Model_Comparison.png'), 'tracks_json': os.path.join(out, f'{tid}_Tracks.json'),
            'strike_1000_path': pic(f'WNC2-1000_{tid}_Strike_Probability.png'),
            'strike_1000_extra': [(x, pic(f'WNC2-1000_{tid}_x{i}.png')) for i, x in enumerate(('0–72 h', '72–120 h', '120 h+', '34 kt'))],
            'ohc_path': pic('WP_OHC.png'), 'steering_maps': steer['WP_Steering'], 't850_maps': steer['WP_T850'],
            'satellite_maps': [('Enhanced IR', os.path.join(out, f'satellite_frames_{tid}_IR')),
                               ('Grayscale IR', os.path.join(out, f'satellite_frames_{tid}_Gray'))]})
    card = f.compute_scorecard()
    some = next((v for k, v in card.items() if not k.startswith('_') and v), {})      # 借一顆真的颱風的校驗，校驗頁才有內容
    for s in storms:
        if 'tracks_json' in s:
            s['scorecard'], s['scorecard_all'] = some, card.get('_all', {})
    gen = [(m, pic(f'WP_Genesis_Potential_{i}.png')) for i, m in enumerate(('WN3-C', 'GENC', 'AIFS-ENS', 'GEFS'))]
    g.generate_forecast_html(storms, os.path.join(out, 'index.html'), genesis_map_paths=gen)


if __name__ == '__main__':
    build(os.path.abspath(sys.argv[1]))
