"""ECMWF Open Data 高空與地面場：駛流場圖（500 hPa）與 850 hPa 圖的資料來源。

颱風大致順著周圍的中層氣流走，500 hPa 上 5880 gpm 等高線常被用來描述太平洋
高壓的範圍：颱風多沿著它的外緣移動，高壓西伸時偏西走、東退時容易轉北。
這裡只負責下載與解碼（畫圖在 forecast.py，才能共用底圖樣式）。

資料來自 ECMWF Open Data（CC BY 4.0）的 AIFS-single（ECMWF 的 AI 模式決定報），用
ecmwf-opendata 套件依索引檔只抓需要的欄位：每個時距的 500 hPa gh/u/v、850 hPa t/u/v
與地面的 msl/sp，全球 0.25° 約 0.5 MB 一個。AIFS 每天四期都跑到 360 小時，所以每期都有 0–120 h。
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import numpy as np

STEPS = [0, 24, 48, 72, 96, 120]
# 裁切範圍（經度 0–360）：比畫圖範圍大一點，流線在邊緣才不會斷得太突然
CROP = (90.0, 190.0, -10.0, 60.0)


def steps_for(cycle: datetime) -> list[int]:
    return STEPS


# 一次請求只能是同一種層面，所以分三組抓；500 hPa 是必要的，其他兩組抓不到就少畫一些
GROUPS = [
    dict(param=["gh", "u", "v"], levtype="pl", levelist=500),
    dict(param=["t", "u", "v"], levtype="pl", levelist=850),
    dict(param=["msl", "sp"], levtype="sfc"),
]


def fetch(cycle: datetime | None, target: str) -> datetime:
    """下載某一期（None＝最新一期）AIFS-single 的各欄位（接成一個檔），回傳實際的起報時間（UTC）。"""
    from ecmwf.opendata import Client  # 延後匯入：沒裝套件時 forecast.py 其餘部分照常
    client = Client(source="ecmwf", model="aifs-single")
    if cycle is None:
        cycle = client.latest(step=0, type="fc", **GROUPS[0])
    cycle = cycle.replace(tzinfo=None)
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    with open(target, "wb") as out:
        for k, group in enumerate(GROUPS):
            part = f"{target}.{k}"
            try:
                client.retrieve(date=cycle.strftime("%Y%m%d"), time=cycle.hour, step=steps_for(cycle),
                                type="fc", target=part, **group)
                with open(part, "rb") as fh:
                    out.write(fh.read())
            except Exception as err:
                if k == 0:
                    raise
                print(f"[STEER] {group['param']} 抓不到，略過: {err}")
            finally:
                if os.path.exists(part):
                    os.remove(part)
    return cycle.replace(tzinfo=timezone.utc)


def decode(path: str) -> dict:
    """GRIB2 → {step: {欄位: 2D, 'lat': 1D（遞增）, 'lon': 1D（0–360 遞增）}}，已裁切。

    欄位名：500 hPa 是 gh／u／v，850 hPa 是 t850／u850／v850，地面是 msl／sp（Pa）。
    沒有 500 hPa 三個欄位的時距整個不要；其他欄位可能缺，畫圖時自己判斷。"""
    import eccodes  # type: ignore
    out: dict = {}
    with open(path, "rb") as f:
        while True:
            h = eccodes.codes_grib_new_from_file(f)
            if h is None:
                break
            try:
                name = eccodes.codes_get(h, "shortName")
                if eccodes.codes_get(h, "typeOfLevel") == "isobaricInhPa" and int(eccodes.codes_get(h, "level")) == 850:
                    name += "850"
                step = int(eccodes.codes_get(h, "step"))
                ni, nj = eccodes.codes_get(h, "Ni"), eccodes.codes_get(h, "Nj")
                lat0 = eccodes.codes_get(h, "latitudeOfFirstGridPointInDegrees")
                lon0 = eccodes.codes_get(h, "longitudeOfFirstGridPointInDegrees")
                di = eccodes.codes_get(h, "iDirectionIncrementInDegrees")
                dj = eccodes.codes_get(h, "jDirectionIncrementInDegrees")
                jpos = eccodes.codes_get(h, "jScansPositively")
                vals = eccodes.codes_get_values(h).reshape(nj, ni)
            finally:
                eccodes.codes_release(h)
            lat = lat0 + (1 if jpos else -1) * dj * np.arange(nj)
            lon = (lon0 + di * np.arange(ni)) % 360.0
            jo, io = np.argsort(lat), np.argsort(lon)
            lat, lon, vals = lat[jo], lon[io], vals[jo][:, io]
            jm = (lat >= CROP[2]) & (lat <= CROP[3])
            im = (lon >= CROP[0]) & (lon <= CROP[1])
            d = out.setdefault(step, {'lat': lat[jm], 'lon': lon[im]})
            d[name] = vals[np.ix_(jm, im)]
    return {s: d for s, d in out.items() if all(k in d for k in ("gh", "u", "v"))}
