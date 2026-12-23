"""「3D Beta」頁的資料：三層風場、系集成員路徑、雲頂高度，寫進 docs/3d/。

程式與範例資料（2026 年 10 月的 In-Fa）放在 web3d/，由網站產生器複製到 docs/3d/；這裡只產生會更新的部分：

- wind.bin：最新一期 AIFS-single 的 850／500／200 hPa 風與 500 hPa 高度，0–120 h 每 6 小時，1° 網格。
  一期只做一次；抓不到就留著上一期（頁面上會寫起報時間）。
- {tid}_tracks.json：ECMWF-ENS 與 AIFS-ENS 的成員路徑（現行颱風才有）。
- clouds/{tid}/*.webp：以颱風為中心的雲頂高度，每 3 小時一張、留最近 48 小時。一張一個檔，
  每次只多抓新的時次，git 才不會每輪都多存整組圖。
- index.json：上面這些檔案的清單與颱風位置，頁面打開時先讀它。

資料來源：ECMWF Open Data（CC BY 4.0）；NOAA Open Data 的 Himawari-9 雲頂高度（AHI-L2-FLDK-Clouds）。
"""
from __future__ import annotations

import gzip
import io
import json
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import numpy as np

UTC = timezone.utc
ISO = '%Y-%m-%dT%H:%MZ'

# ── 三層風場 ────────────────────────────────────────────────────────────────
STEPS = list(range(0, 121, 6))
LON, LAT = np.arange(95, 181), np.arange(0, 53)
SCALE = {'850': .8, '500': 1.1, '200': 1.4}          # 每一階幾 m/s（存成 int8）
KEYS = [c + lv for lv in SCALE for c in 'uv'] + ['g500']
GH_ZERO, GH_STEP = 5880.0, 4.0                       # g500＝(高度 − 5880) / 4；頁面只用它的零線
WANT = {(p, lv) for p in ('u', 'v') for lv in (850, 500, 200)} | {('gh', 500)}
# 先用 Google 的鏡像（可以同時開很多連線），不行再用 ECMWF 自己的伺服器
SOURCES = ('https://storage.googleapis.com/ecmwf-open-data', 'https://data.ecmwf.int/forecasts')
WIND_FILE = 'wind.bin'


def _url(base: str, cycle: datetime, step: int) -> str:
    return f'{base}/{cycle:%Y%m%d}/{cycle:%H}z/aifs-single/0p25/oper/{cycle:%Y%m%d%H}0000-{step}h-oper-fc'


def _fetch_step(ses, base: str, cycle: datetime, step: int) -> bytes:
    """一個時距需要的 7 個欄位（GRIB2 接在一起）；照索引檔用 Range 只抓那幾段。"""
    url = _url(base, cycle, step)
    for k in range(3):
        try:
            r = ses.get(url + '.index', timeout=30)
            r.raise_for_status()
            rows = [json.loads(x) for x in r.text.splitlines() if x.strip()]
            rows = [x for x in rows if x.get('levtype') == 'pl' and (x['param'], int(x['levelist'])) in WANT]
            if len(rows) != len(WANT):
                raise ValueError(f'+{step} h 只有 {len(rows)} 個欄位')
            out = b''
            for x in rows:
                a, n = x['_offset'], x['_length']
                r = ses.get(url + '.grib2', headers={'Range': f'bytes={a}-{a + n - 1}'}, timeout=60)
                if r.status_code != 206 or len(r.content) != n:
                    raise ValueError(f'+{step} h 分段下載失敗（{r.status_code}）')
                out += r.content
            return out
        except Exception:
            if k == 2:
                raise
            time.sleep(2 ** k)
    raise RuntimeError('unreachable')


def decode_step(raw: bytes) -> dict:
    """GRIB2 → {'u850': 2D（緯度遞增 × 經度遞增，1°）, …, 'g500': 2D（gpm）}。"""
    import eccodes  # type: ignore
    out, f = {}, io.BytesIO(raw)
    while True:
        head = f.read(16)
        if len(head) < 16:
            break
        size = int.from_bytes(head[8:16], 'big')
        h = eccodes.codes_new_from_message(head + f.read(size - 16))
        try:
            name, lev = eccodes.codes_get(h, 'shortName'), int(eccodes.codes_get(h, 'level'))
            ni, nj = eccodes.codes_get(h, 'Ni'), eccodes.codes_get(h, 'Nj')
            lat0 = eccodes.codes_get(h, 'latitudeOfFirstGridPointInDegrees')
            lon0 = eccodes.codes_get(h, 'longitudeOfFirstGridPointInDegrees')
            d = eccodes.codes_get(h, 'iDirectionIncrementInDegrees')
            sign = 1 if eccodes.codes_get(h, 'jScansPositively') else -1
            vals = eccodes.codes_get_values(h).reshape(nj, ni)
        finally:
            eccodes.codes_release(h)
        j = np.round((LAT - lat0) * sign / d).astype(int)
        i = np.round(((LON - lon0) % 360) / d).astype(int)
        out[('g' if name == 'gh' else name) + str(lev)] = vals[np.ix_(j, i)]
    return out


def pack_wind(steps: list[dict], init: datetime, extra: dict | None = None) -> bytes:
    """各時距的欄位 → gzip（一行 JSON 檔頭＋int8 資料）。

    每一列存「跟左邊那格的差」（mod 256），相鄰格點的風差不多，壓縮後約是原本的一半。"""
    head = {'init': init.strftime(ISO), 'lon0': int(LON[0]), 'lat0': int(LAT[0]), 'nx': len(LON), 'ny': len(LAT),
            'steps': len(steps), 'keys': KEYS, 'scale': SCALE, **(extra or {})}
    body = []
    for f in steps:
        for k in KEYS:
            a = (f[k] - GH_ZERO) / GH_STEP if k == 'g500' else f[k] / SCALE[k[1:]]
            q = np.clip(np.round(a), -127, 127).astype(np.int16)
            body.append((np.diff(q, axis=1, prepend=0) & 255).astype(np.uint8).tobytes())
    line = json.dumps(head, ensure_ascii=False, separators=(',', ':')).encode()
    return gzip.compress(line + b'\n' + b''.join(body), 9, mtime=0)


def unpack_wind(blob: bytes) -> tuple[dict, list[dict]]:
    """pack_wind 的反向（測試用；頁面上由 web3d/view.js 做同樣的事）。"""
    raw = gzip.decompress(blob)
    cut = raw.index(b'\n')
    head = json.loads(raw[:cut])
    a = np.frombuffer(raw[cut + 1:], np.uint8).reshape(head['steps'], len(head['keys']), head['ny'], head['nx'])
    a = np.cumsum(a, axis=3, dtype=np.int64).astype(np.uint8).astype(np.int8)
    return head, [{k: a[s, n] * (GH_STEP if k == 'g500' else head['scale'][k[1:]]) + (GH_ZERO if k == 'g500' else 0)
                   for n, k in enumerate(head['keys'])} for s in range(head['steps'])]


def fetch_wind(cycle: datetime) -> bytes:
    """下載並打包某一期（約 70 MB，8 條連線）。"""
    import requests
    err = None
    for base in SOURCES:
        ses = requests.Session()
        ses.mount('https://', requests.adapters.HTTPAdapter(pool_maxsize=8))
        try:
            with ThreadPoolExecutor(8) as ex:
                raws = list(ex.map(lambda s: _fetch_step(ses, base, cycle, s), STEPS))
            return pack_wind([decode_step(r) for r in raws], cycle)
        except Exception as e:
            err = e
            print(f"[3D] {base.split('/')[2]} 抓 {cycle:%m/%d %H}Z 風場失敗: {e}")
    raise RuntimeError(err)


def latest_cycle(have: datetime | None = None, now: datetime | None = None) -> datetime | None:
    """已經上架到 +120 h 的最新一期；沒有比 have 更新的就回傳 have。"""
    import requests
    now = now or datetime.now(UTC)
    c = (now - timedelta(hours=6)).replace(minute=0, second=0, microsecond=0)
    c = c.replace(hour=c.hour // 6 * 6)
    for _ in range(4):
        if have and c <= have:
            return have
        for base in SOURCES:
            try:
                if requests.head(_url(base, c, STEPS[-1]) + '.index', timeout=20).status_code == 200:
                    return c
            except requests.RequestException:
                pass
        c -= timedelta(hours=6)
    return have


# ── 系集成員路徑 ────────────────────────────────────────────────────────────
ENSEMBLES = ('ECMWF-ENS', 'AIFS-ENS')
MAX_H = 240


def _utc(t) -> datetime:
    import pandas as pd
    t = pd.Timestamp(t)
    return (t.tz_convert('UTC') if t.tzinfo else t.tz_localize('UTC')).to_pydatetime()


def _hours(a: datetime, b: datetime) -> int:
    return round((a - b).total_seconds() / 3600)


def _box(points: list) -> list:
    """路徑的地圖範圍 [西, 東, 南, 北]：留 4 度邊，至少 34×26 度，不超出底圖。"""
    la, lo = np.array([p[0] for p in points]), np.array([p[1] for p in points])
    out = []
    for lo_, hi_, size, a, b in ((lo.min() - 4, lo.max() + 4, 34, 95, 180), (la.min() - 4, la.max() + 4, 26, 0, 52)):
        pad = max(0, size - (hi_ - lo_)) / 2
        lo_, hi_ = lo_ - pad, hi_ + pad
        shift = max(a - lo_, 0) - max(hi_ - b, 0)
        out += [round(float(max(lo_ + shift, a))), round(float(min(hi_ + shift, b)))]
    return out


def tracks_payload(name: str, group: list, obs: list) -> dict | None:
    """一顆颱風的成員路徑。group＝這顆颱風各模式的 storm dict，obs＝[[UTC 時間, lat, lon, kt], …]。

    兩個系集的起報時間可能差 6 小時，所以時數一律從較早的那一期起算（同樣的高度＝同樣的時刻）。"""
    ens = {s.get('ens_name'): s for s in group if s.get('ens_name') in ENSEMBLES and (s.get('track_points') or {}).get('members')}
    if not ens:
        return None
    inits = {e: _utc(s['init_time']) for e, s in ens.items()}
    t0 = min(inits.values())
    rows = []
    for e in ENSEMBLES:
        if e not in ens:
            continue
        shift = _hours(inits[e], t0)
        for m, pts in enumerate(ens[e]['track_points']['members']):
            t = [[p[3] + shift, round(p[0], 1), round(p[1] % 360, 1)] for p in pts if 0 <= p[3] + shift <= MAX_H]
            if len(t) >= 3:
                rows.append({'e': e, 'm': m, 't': t})
    if not rows:
        return None
    past = [[_hours(t, t0), la, lo % 360, kt] for t, la, lo, kt in obs if _hours(t, t0) >= -72]
    last = max(p[0] for r in rows for p in r['t'])
    return {'init': t0.strftime(ISO), 'inits': {e: t.strftime(ISO) for e, t in inits.items()}, 'name': name,
            'hours': int(np.ceil(last / 24) * 24), 'obs': past,
            'box': _box([p[1:] for r in rows for p in r['t']] + [p[1:3] for p in past]), 'rows': rows}


# ── 雲頂高度 ────────────────────────────────────────────────────────────────
CLOUD_URL = 'https://noaa-himawari9.s3.amazonaws.com/'
CLOUD_N, CLOUD_DEG, CLOUD_M = 280, .05, 75           # 280×280 格、每格 0.05 度、每一階 75 公尺
CLOUD_EVERY, CLOUD_KEEP = 3, 17                       # 每 3 小時一張，留 48 小時
CLOUD_PER_RUN = 8                                     # 一輪最多抓幾張（一張約 6 秒）；新颱風分幾輪補齊
CLOUD_LAG = timedelta(minutes=25)


class _Remote(io.RawIOBase):
    """用 Range 讀遠端檔案的一部分（整個檔 700 多 MB，只需要其中約 5 MB）；每次至少抓 256 KB 並快取。"""
    BLOCK = 1 << 18

    def __init__(self, url: str):
        import requests
        self.ses, self.url, self.pos, self.got = requests.Session(), url, 0, {}
        r = self.ses.head(url, timeout=30)
        r.raise_for_status()
        self.size = int(r.headers['Content-Length'])

    def _get(self, a: int, b: int) -> bytes:
        for k in range(3):
            try:
                r = self.ses.get(self.url, headers={'Range': f'bytes={a}-{b - 1}'}, timeout=40)
                if r.status_code == 206 and len(r.content) == b - a:
                    return r.content
                raise OSError(f'分段下載失敗（{r.status_code}）')
            except Exception:
                if k == 2:
                    raise
                time.sleep(1 + k)
        raise RuntimeError('unreachable')

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def readinto(self, buf):
        n, B = min(len(buf), self.size - self.pos), self.BLOCK
        if n <= 0:
            return 0
        a, b = self.pos // B, (self.pos + n - 1) // B
        miss = [k for k in range(a, b + 1) if k not in self.got]
        if miss:
            data = self._get(miss[0] * B, min((miss[-1] + 1) * B, self.size))
            for k in range(miss[0], miss[-1] + 1):
                self.got[k] = data[(k - miss[0]) * B:(k - miss[0] + 1) * B]
        data = b''.join(self.got[k] for k in range(a, b + 1))
        o = self.pos - a * B
        buf[:n] = data[o:o + n]
        self.pos += n
        return n


def cloud_key(t: datetime) -> str | None:
    """某個時次的雲頂高度檔；那個時次沒有就用前後 10 分鐘的。"""
    import requests
    for back in (0, 10, -10):
        q = t - timedelta(minutes=back)
        r = requests.get(CLOUD_URL, params={'list-type': 2, 'prefix': f'AHI-L2-FLDK-Clouds/{q:%Y/%m/%d/%H%M}/AHI-CHGT'}, timeout=20)
        k = re.findall('<Key>([^<]+)', r.text)
        if k:
            return k[0]
    return None


def cloud_frame(key: str, lat: float, lon: float) -> np.ndarray:
    """以 (lat, lon) 為中心 14°×14° 的雲頂高度，uint8（每階 75 公尺，0＝沒有雲，第一列在北邊）。"""
    import h5py  # type: ignore
    from scipy.ndimage import gaussian_filter, map_coordinates, median_filter
    import satellite as sat
    g = (np.arange(CLOUD_N) - CLOUD_N / 2 + .5) * CLOUD_DEG
    lo, la = np.meshgrid(lon + g, lat - g)
    row, col = (np.asarray(a, float) for a in sat._lonlat_to_linecol(la, lo, *sat.DEFAULT_PROJ))
    r0, r1, c0, c1 = int(row.min()) - 4, int(row.max()) + 5, int(col.min()) - 4, int(col.max()) + 5
    with h5py.File(_Remote(CLOUD_URL + key), 'r') as f:
        a = np.asarray(f['CldTopHght'][max(r0, 0):r1, max(c0, 0):c1], float)
    a = median_filter(np.where(a < 0, 0, a), 3)
    z = map_coordinates(a, [row - max(r0, 0), col - max(c0, 0)], order=1)
    z = np.where(z > 0, gaussian_filter(z, .6), 0)
    q = np.clip(np.round(z / CLOUD_M), 0, 255).astype(np.uint8)
    q[(z > 0) & (q == 0)] = 1
    return q


def _load(path: str):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _save(path: str, data) -> None:
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    try:
        with open(path, encoding='utf-8') as fh:
            if fh.read() == text:
                return
    except OSError:
        pass
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)


def update_clouds(folder: str, tid: str, name: str, fixes: list, budget: int, now: datetime | None = None) -> tuple[str | None, int]:
    """補抓這顆颱風還沒有的時次、刪掉過期的，回傳（清單檔名或 None, 這輪抓了幾張）。

    fixes＝[[UTC 時間, lat, lon, kt], …]（JTWC 定位，最後面接預報位置），中心位置由它內插。"""
    from PIL import Image
    now = now or datetime.now(UTC)
    rel = f'clouds/{tid}'
    d = os.path.join(folder, rel)
    os.makedirs(d, exist_ok=True)
    meta = _load(d + '.json') or {}
    have = {f[4]: f for f in meta.get('all', []) if os.path.exists(os.path.join(d, f[4] + '.webp'))}
    last = now - CLOUD_LAG
    last = last.replace(hour=last.hour // CLOUD_EVERY * CLOUD_EVERY, minute=0, second=0, microsecond=0)
    ts = np.array([t.timestamp() for t, *_ in fixes])
    slots = [last - timedelta(hours=CLOUD_EVERY * k) for k in range(CLOUD_KEEP)]           # 新的先抓
    slots = [t for t in slots if ts[0] <= t.timestamp() <= ts[-1]]
    done = 0
    for t in slots:
        stamp = f'{t:%Y%m%d%H}'
        if stamp in have or done >= budget:
            continue
        x = t.timestamp()
        la, lo = (float(np.interp(x, ts, [f[k] for f in fixes])) for k in (1, 2))
        kts = [(a, f[3]) for a, f in zip(ts, fixes) if f[3] is not None]
        kt = round(float(np.interp(x, *zip(*kts)))) if kts else None
        try:
            key = cloud_key(t)
            if key is None:
                continue
            Image.fromarray(cloud_frame(key, la, lo)).save(os.path.join(d, stamp + '.webp'), lossless=True, quality=100, method=6)
        except Exception as e:
            print(f'[3D] {tid} {stamp} 雲頂高度抓取失敗，下一輪再試: {e}')
            continue
        done += 1
        have[stamp] = [t.strftime(ISO), round(la, 2), round(lo, 2), kt, stamp]
    keep = {f'{t:%Y%m%d%H}' for t in slots}
    for fn in os.listdir(d):
        if fn[:-5] not in keep:
            os.remove(os.path.join(d, fn))
    rows = [have[s] for s in sorted(have) if s in keep]
    if len(rows) < 2:                                   # 至少兩張才能播放
        _save(d + '.json', {'all': rows, 'frames': []})
        return None, done
    t0 = datetime.strptime(rows[0][0], ISO).replace(tzinfo=UTC)
    _save(d + '.json', {'all': rows, 'name': name, 'init': rows[0][0], 'n': CLOUD_N, 'cols': 6, 'rows': 3, 'metres': CLOUD_M, 'dir': rel,
                        'frames': [[_hours(datetime.strptime(r[0], ISO).replace(tzinfo=UTC), t0), *r[1:]] for r in rows]})
    return rel + '.json', done


# ── 每輪更新 ────────────────────────────────────────────────────────────────
def update(docs_dir: str, storms: list[dict], cycle: datetime | None = None) -> dict:
    """更新 docs/3d/ 的即時資料並寫出 index.json。

    storms＝[{'id', 'name', 'group': 各模式 storm dict, 'obs': JTWC 定位, 'fixes': 定位＋預報位置,
             'track': AIFS-single 路徑 [[時距, lat, lon], …]（與 cycle 同一期）}, …]。
    三部分各自獨立，其中一部分失敗就沿用上一輪的檔案。"""
    folder = os.path.join(docs_dir, '3d')
    os.makedirs(os.path.join(folder, 'clouds'), exist_ok=True)
    old = _load(os.path.join(folder, 'index.json')) or {}
    out = {'wind': None, 'storms': []}

    wind = os.path.join(folder, WIND_FILE)
    had = old.get('wind') if os.path.exists(wind) else None
    have = datetime.strptime(had['init'], ISO).replace(tzinfo=UTC) if had else None
    try:
        want = cycle or latest_cycle(have)
        if want and want != have:
            t = time.time()
            blob = fetch_wind(want)
            with open(wind, 'wb') as fh:
                fh.write(blob)
            have = want
            print(f'[3D] 風場更新到 {want:%m/%d %H}Z（{len(blob) // 1024} KB，{time.time() - t:.0f} 秒）')
    except Exception as e:
        print(f'[3D] 風場更新失敗，沿用上一期: {e}')
    if have:
        out['wind'] = {'file': WIND_FILE, 'init': have.strftime(ISO), 'storms': []}
        for s in storms:
            if s.get('track') and have == cycle and len(s['track']) >= 2:
                out['wind']['storms'].append({
                    'id': s['id'], 'name': s['name'], 'c': [[h, round(la, 2), round(lo % 360, 2)] for h, la, lo in s['track']],
                    'obs': [[_hours(t, have), la, lo % 360, kt] for t, la, lo, kt in s['obs'] if _hours(t, have) >= -72]})

    budget = CLOUD_PER_RUN
    for s in storms:
        item = {'id': s['id'], 'name': s['name']}
        try:
            p = tracks_payload(s['name'], s['group'], s['obs'])
            if p:
                _save(os.path.join(folder, f"{s['id']}_tracks.json"), p)
                item['tracks'], item['tracks_v'] = f"{s['id']}_tracks.json", '-'.join(re.sub(r'\D', '', t) for t in p['inits'].values()) + f"-{len(p['obs'])}"
        except Exception as e:
            print(f"[3D] {s['id']} 系集路徑失敗，略過: {e}")
        try:
            if len(s['fixes']) >= 2:
                rel, done = update_clouds(folder, s['id'], s['name'], s['fixes'], budget)
                budget -= done
                if rel:
                    item['clouds'], item['clouds_v'] = rel, _load(os.path.join(folder, rel))['frames'][-1][4]
                if done:
                    print(f"[3D] {s['id']} 雲頂高度新增 {done} 張")
        except Exception as e:
            print(f"[3D] {s['id']} 雲頂高度失敗，略過: {e}")
        out['storms'].append(item)

    ids = {s['id'] for s in storms}                     # 已結束的颱風：刪掉這裡產生的檔案
    for fn in os.listdir(folder):
        m = re.fullmatch(r'([A-Z]{2}\d{6})_tracks\.json', fn)
        if m and m.group(1) not in ids:
            os.remove(os.path.join(folder, fn))
    for fn in os.listdir(os.path.join(folder, 'clouds')):
        m = re.fullmatch(r'([A-Z]{2}\d{6})(\.json)?', fn)
        if m and m.group(1) not in ids:
            p = os.path.join(folder, 'clouds', fn)
            os.remove(p) if m.group(2) else shutil.rmtree(p)
    _save(os.path.join(folder, 'index.json'), out)
    return out
