import os
import io
import shutil
import requests # type: ignore
import pandas as pd # type: ignore
from datetime import datetime, timezone, timedelta
import numpy as np # type: ignore
import matplotlib # type: ignore
matplotlib.use("Agg")  # 排程環境無顯示器，避免載入 GUI 後端
import matplotlib.pyplot as plt # type: ignore
import matplotlib.lines as mlines # type: ignore
import matplotlib.patches as mpatches # type: ignore
import matplotlib.patheffects as mpe # type: ignore
from matplotlib.legend_handler import HandlerTuple # type: ignore
from matplotlib.legend import Legend # type: ignore
from matplotlib.offsetbox import DrawingArea # type: ignore
import matplotlib.ticker as mticker # type: ignore
from matplotlib import font_manager # type: ignore
import re

# 圖裡的字型：中英數都用昭源圓體 Chiron GoRound TC（SIL OFL 授權，只留 Big5 常用字與圖裡會用到的符號）。
# 更新用的主機沒有這套字，所以放在 repo 裡；沒有的字才退回 matplotlib 內建的 DejaVu Sans。
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
for _fn in ('ChironGoRoundTC-Regular.ttf', 'ChironGoRoundTC-Bold.ttf'):
    if os.path.exists(os.path.join(FONT_DIR, _fn)):
        font_manager.fontManager.addfont(os.path.join(FONT_DIR, _fn))
plt.rcParams['font.family'] = ['Chiron GoRound TC', 'DejaVu Sans']

# Target timestamp — auto-derived from current UTC time.
# 實測 2026-10-16 12Z 上架時間：WN2-C r2／r1（含潛勢）+6h15～6h20、GENC +7h05，
# WN3-C 06Z 在 +6h50～7h20 之間（12Z、18Z 整期沒出）。原本等 6h45 才試，WN2-C 每期
# 白等近半小時；改成 6h15，還沒上架的模式只是那一輪 404、退回前一期，10 分鐘後再試。
def _latest_cycle() -> datetime:
    adjusted = datetime.now(timezone.utc) - timedelta(hours=6, minutes=15)
    cycle_hour = (adjusted.hour // 6) * 6
    return adjusted.replace(hour=cycle_hour, minute=0, second=0, microsecond=0)

# Output directories
ENSEMBLE_DIR = "deepmind_weather_downloads_2026"
MEAN_DIR = "deepmind_weather_ensemble_mean_downloads_2026"
CYCLOGENESIS_DIR = "deepmind_weather_cyclogenesis_2026"

os.makedirs(ENSEMBLE_DIR, exist_ok=True)
os.makedirs(MEAN_DIR, exist_ok=True)
os.makedirs(CYCLOGENESIS_DIR, exist_ok=True)

GENC_ENSEMBLE_DIR = "deepmind_weather_genc_downloads_2026"
GENC_MEAN_DIR = "deepmind_weather_genc_ensemble_mean_downloads_2026"
GENC_CYCLOGENESIS_DIR = "deepmind_weather_genc_cyclogenesis_2026"
os.makedirs(GENC_ENSEMBLE_DIR, exist_ok=True)
os.makedirs(GENC_MEAN_DIR, exist_ok=True)
os.makedirs(GENC_CYCLOGENESIS_DIR, exist_ok=True)

# WNC2-r1 是 WeatherNext 2 的舊版本（現行 WNC2-r2 與新版 WNC3 的命名說明見 MODEL_CONFIGS）
WNC_R1_ENSEMBLE_DIR = "deepmind_weather_wnc_r1_downloads_2026"
WNC_R1_MEAN_DIR = "deepmind_weather_wnc_r1_ensemble_mean_downloads_2026"
WNC_R1_CYCLOGENESIS_DIR = "deepmind_weather_wnc_r1_cyclogenesis_2026"
os.makedirs(WNC_R1_ENSEMBLE_DIR, exist_ok=True)
os.makedirs(WNC_R1_MEAN_DIR, exist_ok=True)
os.makedirs(WNC_R1_CYCLOGENESIS_DIR, exist_ok=True)

# WNC3 = WeatherNext 3（2026-09 推出的新世代模式，集合成員 64 條，前代為 50 條）
WNC3_ENSEMBLE_DIR = "deepmind_weather_wnc3_downloads_2026"
WNC3_MEAN_DIR = "deepmind_weather_wnc3_ensemble_mean_downloads_2026"
WNC3_CYCLOGENESIS_DIR = "deepmind_weather_wnc3_cyclogenesis_2026"
os.makedirs(WNC3_ENSEMBLE_DIR, exist_ok=True)
os.makedirs(WNC3_MEAN_DIR, exist_ok=True)
os.makedirs(WNC3_CYCLOGENESIS_DIR, exist_ok=True)

# ECMWF 兩個模式走 ECMWF Open Data 的 BUFR，不是 Weather Lab 的 CSV：
# IFS  = 傳統物理模式（系集 51 條 + HRES 決定報）
# AIFS = ECMWF 自家的 AI 模式（系集 52 條 + AIFS-single 決定報）
# 對方沒有獨立的 cyclogenesis 產品，但 tf.bufr 本來就把未命名的擾動與現行
# 颱風放在同一份檔案，等價的潛勢 CSV 由 ecmwf_bufr 就地產出（見該模組）。
IFS_ENSEMBLE_DIR = "ecmwf_ifs_downloads_2026"
IFS_MEAN_DIR = "ecmwf_ifs_ensemble_mean_downloads_2026"
IFS_DET_DIR = "ecmwf_ifs_deterministic_2026"
IFS_CYCLOGENESIS_DIR = "ecmwf_ifs_cyclogenesis_2026"
AIFS_ENSEMBLE_DIR = "ecmwf_aifs_downloads_2026"
AIFS_MEAN_DIR = "ecmwf_aifs_ensemble_mean_downloads_2026"
AIFS_DET_DIR = "ecmwf_aifs_deterministic_2026"
AIFS_CYCLOGENESIS_DIR = "ecmwf_aifs_cyclogenesis_2026"
for _d in (IFS_ENSEMBLE_DIR, IFS_MEAN_DIR, IFS_DET_DIR, IFS_CYCLOGENESIS_DIR,
           AIFS_ENSEMBLE_DIR, AIFS_MEAN_DIR, AIFS_DET_DIR, AIFS_CYCLOGENESIS_DIR):
    os.makedirs(_d, exist_ok=True)

# NOAA 兩個模式走 NOMADS 上 NCEP ens_tracker 的 ATCF 路徑檔（見 noaa_atcf）：
# GFS   = 傳統物理模式（GEFS 系集 31 條 + GFS 決定報）
# AIGFS = NOAA 的 AI 模式（AIGEFS 系集 31 條 + AIGFS 決定報）
# 潛勢圖只有 GFS 有：GEFS 另有生成追蹤（只到 120h），AIGEFS 沒有對應產品。
GEFS_ENSEMBLE_DIR = "noaa_gefs_downloads_2026"
GEFS_CYCLOGENESIS_DIR = "noaa_gefs_cyclogenesis_2026"
GEFS_MEAN_DIR = "noaa_gefs_ensemble_mean_downloads_2026"
GFS_DET_DIR = "noaa_gfs_deterministic_2026"
AIGEFS_ENSEMBLE_DIR = "noaa_aigefs_downloads_2026"
AIGEFS_MEAN_DIR = "noaa_aigefs_ensemble_mean_downloads_2026"
AIGFS_DET_DIR = "noaa_aigfs_deterministic_2026"
for _d in (GEFS_ENSEMBLE_DIR, GEFS_MEAN_DIR, GFS_DET_DIR, GEFS_CYCLOGENESIS_DIR,
           AIGEFS_ENSEMBLE_DIR, AIGEFS_MEAN_DIR, AIGFS_DET_DIR):
    os.makedirs(_d, exist_ok=True)

# BUFR 原始檔只是轉檔的中間產物（每 cycle 約 2.6 MB），轉完即刪，
# 不進 KEEP_CYCLES 的保留機制。
ECMWF_SCRATCH_DIR = os.path.join("__pycache__", "ecmwf_bufr_raw")

# Weather Lab 下載端點。
# 注意：URL 上的模型代號與我們的顯示名稱不同步。WeatherNext 2 的兩個版本在對方
# 網址上仍是舊代號 "FNV3P2"（r2，與 "OPER" 別名指向同一份檔案）與 "FNV3P1"（r1）；
# WeatherNext 3 則是 "WNV3"。那是對方網址的路徑片段，不是我們的命名，改掉就抓不到
# 資料，因此 MODEL_CONFIGS 的 "remote" 一律照抄對方；我們自己的檔名與顯示名稱則用
# WNC3（新版）、WNC2-r2、WNC2-r1。
BASE_URL = "https://deepmind.google.com/science/weatherlab/download/cyclones"


def _remote_csv_url(model: str, product: str, stamp: str) -> str:
    """組出 Weather Lab CSV 下載網址。

    product: "ensemble/paired"、"ensemble_mean/paired" 或 "ensemble/cyclogenesis"。
    """
    suffix = "cyclogenesis" if product.endswith("cyclogenesis") else "paired"
    return f"{BASE_URL}/{model}/{product}/csv/{model}_{stamp}_{suffix}.csv"


def _cycle_stamp(cycle: datetime) -> str:
    """cycle → 檔名時間戳，例：2026_07_17T06_00"""
    return cycle.strftime("%Y_%m_%dT%H_00")


# 六種模式共用同一條處理管線（_process_model）；模式間的差異集中在這張設定表。
# 順序即網頁分頁順序，第一個是預設分頁 —— WNC3 排最前面。
MODEL_CONFIGS = [
    {
        "remote": "WNV3",         # Weather Lab URL 上的模型代號
        "local_prefix": "WNC3",   # 本地 CSV 檔名前綴
        "display": "WN3-C",
        "ensemble_dir": WNC3_ENSEMBLE_DIR,
        "mean_dir": WNC3_MEAN_DIR,
        "cyc_dir": WNC3_CYCLOGENESIS_DIR,
        "genesis_png": "WP_Genesis_Potential_WNC3.png",
        "output_prefix": "WNC3_", # 輸出圖檔／動畫檔名前綴
        # 刻意不設 required=True：WNC3 剛上線、發布時程還沒穩定，取不到時應略過
        # 而不是讓整個流程失敗；把關的仍是行之有年的 WNC2-r2。
        "required": False,
    },
    {
        "remote": "FNV3P2",       # 對方未改的舊代號，見上方註解
        "local_prefix": "WNC2-r2",
        "display": "WN2-C r2",
        "ensemble_dir": ENSEMBLE_DIR,
        "mean_dir": MEAN_DIR,
        "cyc_dir": CYCLOGENESIS_DIR,
        "genesis_png": "WP_Genesis_Potential.png",
        # 沿用無前綴的輸出檔名（歷史因素）；改前綴等於把 docs/ 既有檔案全部換名
        "output_prefix": "",
        "required": True,         # True：取不到資料時中止整個流程
    },
    {
        "remote": "FNV3P1",
        "local_prefix": "WNC2-r1",
        "display": "WN2-C r1",
        "ensemble_dir": WNC_R1_ENSEMBLE_DIR,
        "mean_dir": WNC_R1_MEAN_DIR,
        "cyc_dir": WNC_R1_CYCLOGENESIS_DIR,
        "genesis_png": "WP_Genesis_Potential_WNC2-r1.png",
        "output_prefix": "WNC2-r1_",
        "required": False,
    },
    {
        "remote": "GENC",
        "local_prefix": "GENC",
        "display": "GENC",
        "ensemble_dir": GENC_ENSEMBLE_DIR,
        "mean_dir": GENC_MEAN_DIR,
        "cyc_dir": GENC_CYCLOGENESIS_DIR,
        "genesis_png": "WP_Genesis_Potential_GENC.png",
        "output_prefix": "GENC_",
        "required": False,
    },
    {
        # fetcher="ecmwf"：不走 Weather Lab，改由 ecmwf_bufr 下載 BUFR 轉成
        # 同樣格式的 paired CSV，之後的流程完全共用。
        "fetcher": "ecmwf",
        "ecmwf_model": "AIFS",
        "local_prefix": "AIFS",
        "display": "AIFS",             # 系集＋決定報一起出現的地方（路徑圖、動畫、強度、互動地圖）
        "ens_name": "AIFS-ENS",        # 只有系集的產品（侵襲機率、系集平均趨勢、城市表、成績單、潛勢）
        "ensemble_dir": AIFS_ENSEMBLE_DIR,
        "mean_dir": AIFS_MEAN_DIR,
        "det_dir": AIFS_DET_DIR,
        "det_label": "AIFS-single (deterministic)",
        "det_name": "AIFS-single",     # 短名稱：成績單、趨勢、城市表、互動地圖用
        "cyc_dir": AIFS_CYCLOGENESIS_DIR,
        "genesis_png": "WP_Genesis_Potential_AIFS.png",
        "output_prefix": "AIFS_",
        "required": False,
    },
    {
        "fetcher": "ecmwf",
        "ecmwf_model": "IFS",
        "local_prefix": "ECMWF",
        "display": "ECMWF",
        "ens_name": "ECMWF-ENS",
        "ensemble_dir": IFS_ENSEMBLE_DIR,
        "mean_dir": IFS_MEAN_DIR,
        "det_dir": IFS_DET_DIR,
        "det_label": "ECMWF HRES (deterministic)",
        "det_name": "ECMWF HRES",
        "cyc_dir": IFS_CYCLOGENESIS_DIR,
        "genesis_png": "WP_Genesis_Potential_ECMWF.png",
        "output_prefix": "ECMWF_",
        "required": False,
    },
    {
        # fetcher="noaa"：由 noaa_atcf 下載 NCEP 的 ATCF 路徑檔轉成 paired CSV。
        # 編號直接是 JTWC 的，但仍只收 WNC2-r2 判定的颱風（與 ECMWF 一致），
        # 所以同樣要排在 WNC2-r2 之後。
        "fetcher": "noaa",
        "noaa_model": "AIGFS",
        "local_prefix": "AIGFS",
        "display": "AIGFS",
        "ens_name": "AIGEFS",
        "ensemble_dir": AIGEFS_ENSEMBLE_DIR,
        "mean_dir": AIGEFS_MEAN_DIR,
        "det_dir": AIGFS_DET_DIR,
        "det_label": "AIGFS (deterministic)",
        "det_name": "AIGFS",
        "cyc_dir": None,
        "genesis_png": None,
        "output_prefix": "AIGFS_",
        "required": False,
    },
    {
        "fetcher": "noaa",
        "noaa_model": "GFS",
        "local_prefix": "GFS",
        "display": "GFS",
        "ens_name": "GEFS",
        "ensemble_dir": GEFS_ENSEMBLE_DIR,
        "mean_dir": GEFS_MEAN_DIR,
        "det_dir": GFS_DET_DIR,
        "det_label": "GFS (deterministic)",
        "det_name": "GFS",
        "cyc_dir": GEFS_CYCLOGENESIS_DIR,
        "genesis_png": "WP_Genesis_Potential_GFS.png",
        "output_prefix": "GFS_",
        "required": False,
    },
]

# 舊命名 → 新命名。WNC-R2／WNC-R1 時期產出的下載檔與圖檔仍躺在磁碟上，且不會被
# _cleanup_old_downloads／_cleanup_stale_outputs 掃到（那些正則都綁定現行 prefix），
# 故由 _cleanup_legacy_names() 一次性清除。確認線上已無舊檔後可整段移除。
LEGACY_PREFIXES = ["WNC-R2", "WNC-R1"]

# 每個下載目錄保留的 cycle 數（4 cycle/日，12 期約三天）。
KEEP_CYCLES = 12
# 系集路徑圖保留前幾期（不含最新一期），網頁上可切換對照
MAP_HISTORY_RUNS = 4

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CopilotDownloader/1.0)"}

# 輸出目錄
OUTPUT_DIR = "docs"
os.makedirs(OUTPUT_DIR, exist_ok=True)
open(os.path.join(OUTPUT_DIR, ".nojekyll"), "w").close()


# 颱風編號：WP 之外也收 CP/EP（跨換日線進來的颱風沿用原編號）；[0-8] 排除 9X 擾動。
STORM_ID_RE = re.compile(r'^(?:WP|CP|EP)[0-8]\d20\d{2}$')


def _starts_in_wpac(g: pd.DataFrame) -> bool:
    """路徑第一點（起報位置）是否在西北太平洋（赤道以北、100°E–180°）。"""
    g = g.dropna(subset=["lat", "lon"])
    if g.empty:
        return False
    if "lead_time_hours" in g.columns:
        g = g.sort_values("lead_time_hours")
    lat, lon = float(g["lat"].iloc[0]), float(g["lon"].iloc[0]) % 360.0
    return lat >= 0 and 100.0 <= lon <= 180.0


def _auto_detect_track_ids(mean_dir: str, preferred_path: str | None = None, model_prefix: str = "WNC2-r2",
                           known_ids: set[str] | None = None) -> list[str]:
    """從 MEAN_DIR 內最新的 CSV 自動偵測有效颱風 TRACK_ID。
    若提供 preferred_path 且檔案存在，優先使用該檔案（當前 cycle）。
    只保留 WP[0-8]X20XX，排除 WP9X（擾動）；CP/EP 颱風跨換日線進來時編號不變
    （例：2026 NOLO 在西太平洋仍是 EP152026），故 CP/EP 改看起報位置是否已在西太。
    known_ids：已由別的模式判定在西太的 CP/EP，直接收。ECMWF 比 WNC 晚一兩期，
    起報時颱風可能還在換日線以東（NOLO 在 ECMWF 00Z 是 179.2°W、WNC 06Z 已 177.7°E）。
    """
    def _read_ids(path: str) -> list[str]:
        print(f"[AUTO-DETECT] 讀取: {os.path.basename(path)}")
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = ''.join(line for line in f if not line.startswith('#'))
            df = pd.read_csv(io.StringIO(content))
            col = next((c for c in df.columns if c.lower() == 'track_id'), None)
            if col is None:
                print("[AUTO-DETECT] 找不到 track_id 欄位")
                return []
            ids = df[col].dropna().astype(str).unique().tolist()
            valid = sorted(tid for tid in ids
                           if STORM_ID_RE.match(tid)
                           and (tid.startswith("WP") or tid in (known_ids or ())
                                or _starts_in_wpac(df[df[col] == tid])))
            print(f"[AUTO-DETECT] 偵測到颱風: {valid}")
            return valid
        except Exception as e:
            print(f"[AUTO-DETECT] 讀取失敗: {e}")
            return []

    if preferred_path and os.path.exists(preferred_path):
        return _read_ids(preferred_path)

    if not os.path.isdir(mean_dir):
        return []
    csvs = sorted(
        [os.path.join(mean_dir, f) for f in os.listdir(mean_dir)
         if f.startswith(f"{model_prefix}_") and f.endswith(".csv")],
        key=os.path.getmtime,
        reverse=True,
    )
    if not csvs:
        print("[AUTO-DETECT] MEAN_DIR 內無可用 CSV")
        return []
    return _read_ids(csvs[0])


def _jtwc_url_key(track_id: str) -> str:
    """WP062026 → 'wp0626'；EP152026 → 'ep1526'"""
    m = re.match(r'^([A-Z]{2})(\d{2})(\d{4})$', track_id)
    if not m:
        return track_id.lower()
    return f"{m.group(1).lower()}{m.group(2)}{m.group(3)[2:]}"


def _build_jtwc_urls(track_ids: list[str]) -> tuple[dict, dict]:
    base = "https://www.metoc.navy.mil/jtwc/products"
    forecast, text = {}, {}
    for tid in track_ids:
        key = _jtwc_url_key(tid)
        forecast[tid] = f"{base}/{key}.gif"
        text[tid] = f"{base}/{key}web.txt"
    return forecast, text

# 可選底圖：Cartopy
try:
    import cartopy.crs as ccrs # Type: ignore
    import cartopy.feature as cfeature # Type: ignore
    from cartopy.mpl.ticker import LongitudeFormatter, LatitudeFormatter  # type: ignore
    HAS_CARTOPY = True
    print("[INFO] Cartopy 已載入")
except ImportError:
    HAS_CARTOPY = False
    print("[WARN] 未安裝 Cartopy，將使用簡易經緯度圖")


def _pick_tick_step(span: float) -> float:
    if span <= 20:
        return 2
    if span <= 40:
        return 5
    if span <= 80:
        return 10
    return 20


def _configure_cartopy_gridlines(gl, extent):
    lon_min, lon_max, lat_min, lat_max = extent
    x_step = _pick_tick_step(abs(lon_max - lon_min))
    y_step = _pick_tick_step(abs(lat_max - lat_min))

    gl.xlocator = mticker.MultipleLocator(x_step)
    gl.ylocator = mticker.MultipleLocator(y_step)
    gl.xformatter = LongitudeFormatter()
    gl.yformatter = LatitudeFormatter()
    gl.xlabel_style = {'size': 8}
    gl.ylabel_style = {'size': 8}


def _fit_extent_to_aspect(extent, target_ar: float, use_360: bool):
    min_lon, max_lon, min_lat, max_lat = extent
    w, h = max_lon - min_lon, max_lat - min_lat
    if h <= 0:
        h = 1e-6

    if w / h > target_ar:
        extra = (w / target_ar - h) / 2
        min_lat -= extra
        max_lat += extra
    else:
        extra = (target_ar * h - w) / 2
        min_lon -= extra
        max_lon += extra

    # 比例調整後再夾制邊界，避免超出經度範圍造成 Cartopy 版面異常
    if use_360:
        min_lon = max(0.0, min_lon)
        max_lon = min(360.0, max_lon)
    else:
        min_lon = max(-180.0, min_lon)
        max_lon = min(180.0, max_lon)
    min_lat = max(-90.0, min_lat)
    max_lat = min(90.0, max_lat)

    return (min_lon, max_lon, min_lat, max_lat)

# ── 配色系統 ────────────────────────────────────────────────────────────────
# 設計原則（排版與符號參考 Weather Lab 的系集路徑圖）：底圖壓成中性灰藍、只當
# 背景，顏色全部留給資料層。強度色階是單調的色相漸變（灰→藍→綠→琥珀→橘→紅→
# 紫），亮度同時遞減，轉成灰階或色盲視角仍保有順序感；MSLP 色階共用同一組色票
# （壓力越低＝強度越高），兩張圖看起來才像同一套系統。
BASEMAP = {
    'ocean':  '#F2F7FB',   # 極淡藍：海面
    'land':   '#E6E7E3',   # 中性淺灰：陸地
    'coast':  '#5A6672',   # 海岸線
    'border': '#A9B3BE',   # 國界
    'grid':   '#BCC7D3',   # 經緯線
}

# Saffir-Simpson 強度色階
COLOR_MAP = {
    'TD':   '#8A97A6',   # 熱帶低壓：板岩灰
    'TS':   '#2E86C8',   # 熱帶風暴：海洋藍
    'Cat1': '#1FA97E',   # 一級：青綠
    'Cat2': '#E0AC2B',   # 二級：琥珀
    'Cat3': '#EE7A22',   # 三級：橘
    'Cat4': '#DC3A4E',   # 四級：緋紅
    'Cat5': '#A548C8',   # 五級：紫
    'Unknown': '#B7C0CA',
}

# 資料層的其他角色色
TRACK_LINE  = '#9AA6B2'   # 集合成員連線
MEAN_COLOR  = '#16324F'   # 集合平均路徑：深海軍藍（在彩色點群中仍能一眼看出）
# 決定報路徑（ECMWF HRES／AIFS-single）：深琥珀實線，線型與 24h 圓點標記比照
# 平均路徑，只用顏色區分。強度色階裡的橘（Cat3 #EE7A22）只以小圓點出現，這裡
# 是帶白色描邊的粗線，不會與強度點混淆。
DET_COLOR   = '#B45309'
INIT_FACE   = '#FFC24A'   # 初始位置星形
INIT_EDGE   = '#A9670C'
TEXT_DARK   = '#16324F'   # 主要文字
TEXT_MUTED  = '#6B7785'   # 次要文字
BOX_EDGE    = '#C9D3DE'   # 標註方框外框
LEGEND_KW   = dict(frameon=True, framealpha=0.94, facecolor='white', edgecolor=BOX_EDGE)

# MSLP 色彩分級（西太平洋潛勢預報用；與強度色階同色票、方向相反）
MSLP_COLOR_BINS = [
    (935,          '#A548C8', '≤935 hPa'),
    (955,          '#DC3A4E', '936–955 hPa'),
    (978,          '#EE7A22', '956–978 hPa'),
    (988,          '#E0AC2B', '979–988 hPa'),
    (1000,         '#2E86C8', '989–1000 hPa'),
    (float('inf'), '#8A97A6', '>1000 hPa'),
]
MSLP_WEAKEST_COLOR = MSLP_COLOR_BINS[-1][1]



def _mslp_to_color(mslp: float) -> str:
    """依 MSLP_COLOR_BINS 返回對應顏色；NaN 視為最弱一級。"""
    if pd.isna(mslp):
        return MSLP_WEAKEST_COLOR
    for threshold, color, _ in MSLP_COLOR_BINS:
        if mslp <= threshold:
            return color
    return MSLP_WEAKEST_COLOR


def _scatter_members(ax, lons, lats, colors, kw, size=11.0,
                     alpha=0.9, zorder=1.15, lw=0.7):
    """畫集合成員的位置點，一律空心圈。

    早期版本以 34 kt 為界，達到者實心、未達者空心。點放大之後實心點會把密集區
    糊成一整片色塊，反而看不出個別成員，故改為一律空心 —— 圈與圈重疊時邊界
    還在，路徑的疏密一眼可讀。強度仍由顏色表示。
    """
    lons = np.asarray(lons, dtype=float)
    lats = np.asarray(lats, dtype=float)
    if lons.size == 0:
        return
    ax.scatter(lons, lats, s=size, facecolors='none', edgecolors=list(colors),
               marker='o', linewidths=lw, alpha=alpha, zorder=zorder, **kw)


def _draw_member_track(ax, g, use_360: bool, kw, lw: float = 1.0,
                       alpha: float = 0.75, zorder: float = 0.9) -> None:
    """單一成員路徑：依強度逐段著色的細線。

    早期是「灰線 + 每 6h 空心圈」，64 個成員在臺灣附近疊成一整片色塊，連陸地
    與海岸線都被蓋掉。改成細的彩色線段後強度仍讀得出來，線與線之間還留得下
    底圖；每段顏色取起點強度。經度跳超過 180° 的段（換日線）直接略過。
    """
    from matplotlib.collections import LineCollection  # type: ignore
    lons = _normalize_lon_values(g['lon'].to_numpy(), use_360=use_360)
    lats = g['lat'].to_numpy(dtype=float)
    winds = (g['wind'] if 'wind' in g.columns
             else pd.Series(np.nan, index=g.index)).to_numpy()
    valid = ~(np.isnan(lons) | np.isnan(lats))
    lons, lats, winds = lons[valid], lats[valid], winds[valid]
    if lons.size < 2:
        return
    pts = np.column_stack([lons, lats])
    segs = np.stack([pts[:-1], pts[1:]], axis=1)
    keep = np.abs(np.diff(lons)) <= 180.0
    colors = [COLOR_MAP.get(ss_category(w), COLOR_MAP['Unknown']) for w in winds[:-1]]
    colors = [c for c, k in zip(colors, keep) if k]
    ax.add_collection(LineCollection(segs[keep], colors=colors, linewidths=lw,
                                     alpha=alpha, zorder=zorder,
                                     capstyle='round', joinstyle='round', **kw))


def _intensity_legend_handles(ms: float = 7.0, style: str = 'marker') -> list:
    """強度圖例：與地圖一致，只用顏色分強度。

    style='marker' 為空心圈（點狀圖用）；'line' 為短色線（成員改畫彩色線的路徑圖用）。
    """
    cats = ['TD', 'TS', 'Cat1', 'Cat2', 'Cat3', 'Cat4', 'Cat5']
    if style == 'line':
        return [mlines.Line2D([], [], color=COLOR_MAP[cat], lw=2.4, label=cat)
                for cat in cats]
    return [mlines.Line2D([], [], marker='o', ms=ms, ls='', label=cat,
                          markerfacecolor='none', markeredgecolor=COLOR_MAP[cat],
                          markeredgewidth=1.1, color=COLOR_MAP[cat])
            for cat in cats]


def _cyclone_marker_path(turns: float = 0.62, r_core: float = 0.30,
                         r_end: float = 1.0, w_start: float = 0.30,
                         w_end: float = 0.035, n: int = 56):
    """颱風符號（中心圓 + 兩條旋臂）的 marker Path。

    matplotlib 沒有現成的颱風符號，Unicode 的 🌀 只存在於 emoji 字型 —— 排程是在
    沒有 emoji 字型的環境跑的，直接用字元會變成豆腐框，所以這裡自己描出形狀：
    每條旋臂沿一條「半徑漸增、寬度漸縮」的螺旋中心線取外緣與內緣後閉合。

    北半球颱風逆時針旋轉，旋臂要往逆時針方向甩出去；螺旋是先以 +θ 描出來的，
    最後整條路徑沿 x 軸鏡射一次來翻轉旋向 —— 鏡射比改角度符號安全，因為它把
    三個子路徑（中心圓 + 兩臂）的環繞方向一起翻，繞向仍然一致。Agg 用 nonzero
    填色規則，繞向一致時重疊處會併成一體而不是挖洞；也因此不要對它描邊，否則
    子路徑的交界會露出接縫。
    """
    from matplotlib.path import Path as _MplPath

    verts: list = []
    codes: list = []

    def _add_polygon(pts):
        verts.extend(pts.tolist() + [pts[0].tolist()])
        codes.extend([_MplPath.MOVETO] + [_MplPath.LINETO] * (len(pts) - 1)
                     + [_MplPath.CLOSEPOLY])

    ang = np.linspace(0.0, 2 * np.pi, 40, endpoint=False)
    _add_polygon(np.column_stack([r_core * np.cos(ang), r_core * np.sin(ang)]))

    u = np.linspace(0.0, 1.0, n)
    rad = r_core * 0.5 + (r_end - r_core * 0.5) * u
    half_w = w_start * (1.0 - u) ** 1.2 + w_end * u
    for k in range(2):
        th = np.pi * k + 2 * np.pi * turns * u
        outer = np.column_stack([(rad + half_w) * np.cos(th), (rad + half_w) * np.sin(th)])
        inner = np.column_stack([(rad - half_w) * np.cos(th), (rad - half_w) * np.sin(th)])
        _add_polygon(np.vstack([outer, inner[::-1]]))

    xy = np.asarray(verts, dtype=float)
    xy[:, 1] = -xy[:, 1]          # 沿 x 軸鏡射：旋臂由順時針翻成逆時針
    return _MplPath(xy, np.asarray(codes, dtype=np.uint8))


CYCLONE_MARKER = _cyclone_marker_path()


def _draw_init_marker(ax, lon, lat, kw, scale: float = 1.0):
    """初始位置：颱風符號。

    白色圓底先把它從底下密集的成員點裡挖出來，再疊深琥珀（外框）與琥珀（本體）
    兩層符號 —— 用兩層疊而不是描邊，是因為描邊會把旋臂與中心圓的接縫畫出來。
    """
    ax.scatter([lon], [lat], s=250 * scale, marker='o', color='white',
               edgecolors='none', alpha=0.85, zorder=7, **kw)
    ax.scatter([lon], [lat], s=235 * scale, marker=CYCLONE_MARKER, color=INIT_EDGE,
               edgecolors='none', zorder=7.1, **kw)
    ax.scatter([lon], [lat], s=165 * scale, marker=CYCLONE_MARKER, color=INIT_FACE,
               edgecolors='none', zorder=7.2, **kw)


def _init_legend_handle(ms: float = 11.0):
    """圖例裡的初始位置標記：兩個 Line2D 疊出跟地圖上一樣的雙層颱風符號。

    回傳 tuple，legend 需搭配 handler_map={tuple: HandlerTuple(ndivide=1)}
    —— ndivide=1 才是「全部疊在同一格」，None 會把格子平分成並排的兩個；
    因為 tuple 沒有 get_label()，呼叫端必須另外傳 labels。
    """
    return (
        mlines.Line2D([], [], marker=CYCLONE_MARKER, ms=ms, ls='',
                      color=INIT_EDGE, markeredgecolor='none'),
        mlines.Line2D([], [], marker=CYCLONE_MARKER, ms=ms * 0.84, ls='',
                      color=INIT_FACE, markeredgecolor='none'),
    )


def _track_source_legend(ax, model_name: str, fontsize: float = 9, ms: float = 11.0,
                         det_label: str | None = None, intensity_style: str = 'line'):
    """左上角的合併圖例：上半路徑／符號（不加標題，各列自己就說得清楚）、
    下半 Intensity 色票（靜態圖與動畫幀共用）。

    det_label 有值時多一列決定報（ECMWF HRES／AIFS-single）。intensity_style
    'line' 給成員畫彩色線的路徑圖、'marker' 給成員當前位置畫圈的動畫幀。

    一個 Legend 只能有一種欄數，路徑區一欄、強度四欄排不進同一個；所以
    強度另建一個不掛到軸上的 Legend 只拿來排版，把它的方塊（標題＋色票）接到
    主圖例的 _legend_box 底下 —— 外框、底色只有一個，看起來是同一個圖例。
    """
    # 成員線依強度著色，圖例用三段彩色短線並排暗示「顏色＝強度」
    member_handle = tuple(mlines.Line2D([], [], color=COLOR_MAP[c], lw=2.0)
                          for c in ('TS', 'Cat2', 'Cat4'))
    handles = [
        member_handle,
        mlines.Line2D([], [], color=MEAN_COLOR, marker='o', ms=ms * 0.55, lw=2.8,
                      markerfacecolor='white', markeredgecolor=MEAN_COLOR,
                      markeredgewidth=1.4),
    ]
    labels = ['系集成員 Members', f'{model_name} 平均 Mean']
    if det_label:
        handles.append(mlines.Line2D([], [], color=DET_COLOR, marker='o', ms=ms * 0.55,
                                     lw=2.6, markerfacecolor='white',
                                     markeredgecolor=DET_COLOR, markeredgewidth=1.4))
        labels.append(det_label)
    handles.append(_init_legend_handle(ms))
    labels.append('起報位置 Init position')
    leg = ax.legend(handles=handles, labels=labels, loc='upper left',
                    fontsize=fontsize, borderpad=0.7, labelspacing=0.42,
                    handlelength=1.4, handletextpad=0.7,
                    handler_map={tuple: HandlerTuple(ndivide=1, pad=0),
                                 member_handle: HandlerTuple(ndivide=None, pad=0)},
                    alignment='left', **LEGEND_KW)

    int_handles = _intensity_legend_handles(ms=ms * 0.6, style=intensity_style)
    int_leg = Legend(ax, int_handles, [h.get_label() for h in int_handles],
                     title='強度 Intensity', fontsize=fontsize * 0.92, ncol=4,
                     title_fontsize=fontsize, labelspacing=0.3, columnspacing=1.0,
                     handlelength=1.4 if intensity_style == 'line' else 0.9,
                     handletextpad=0.4, borderpad=0, alignment='left')
    _style_legend(int_leg)

    # 兩段之間的虛線分隔：寬度要等於圖例內容寬，但 VPacker 不會把子方塊撐滿，
    # 只能先量兩段的實際寬度（像素）再換成 DrawingArea 用的點數
    fig = ax.figure
    renderer = fig.canvas.get_renderer()
    width_px = max(leg._legend_box.get_bbox(renderer).width,
                   int_leg._legend_box.get_bbox(renderer).width)
    width_pt = width_px * 72.0 / fig.dpi
    sep = DrawingArea(width_pt, 6)
    sep.add_artist(mlines.Line2D([0, width_pt], [3, 3], color=TEXT_MUTED, alpha=0.6,
                                 lw=0.8, ls=(0, (3, 2.5))))
    leg._legend_box._children += [sep, int_leg._legend_box]

    _style_legend(leg)
    ax.add_artist(leg)
    return leg


def _style_legend(leg) -> None:
    """圖例標題置中並統一字色。"""
    title = leg.get_title()
    title.set_multialignment('center')
    title.set_ha('center')
    title.set_color(TEXT_DARK)
    for text in leg.get_texts():
        text.set_color(TEXT_DARK)


# 領先點標註（+Nh／強度）離標記中心的經緯度偏移。+0h 時這個標註就落在颱風
# 符號旁邊，偏移太小會被符號的旋臂壓到，所以留得比 24h 小標籤寬一些。
LABEL_OFFSET = 0.95
# 平均路徑終點有「+Nh／強度」標註框；離終點這麼近（度）的 24 h 時間標籤不畫，
# 不然路徑最後往回勾時（如 ECMWF 偶爾的鉤狀尾巴）兩個標籤會疊在一起
END_LABEL_CLEAR_DEG = 2.5


def _label_box(alpha: float = 0.92) -> dict:
    """路徑標註用的白底圓角框。"""
    return dict(boxstyle='round,pad=0.28', facecolor='white',
                edgecolor=BOX_EDGE, alpha=alpha, linewidth=0.8)


def _setup_basemap(ax, extent, grid_step: float | None = None, label_size: int = 8):
    """Cartopy 底圖統一樣式。

    海面先加、陸地後加：兩者的預設 zorder 同為 -1，後加入者疊在上面；反過來
    （原本的順序）會讓半透明海面蓋住陸地，整張圖發灰。

    海岸線 zorder 2.5：壓在所有成員線與成員圈（路徑圖 0.9～1.15、潛勢圖 1～2）
    之上，連平均路徑／決定報（2.0～2.4）也壓在底下，成員與平均線再密集，
    臺灣等島嶼的輪廓也不會消失；24h 圓點與標籤（5 以上）仍在海岸線之上。
    """
    ax.set_extent(extent, crs=ccrs.PlateCarree())
    ax.add_feature(cfeature.OCEAN, facecolor=BASEMAP['ocean'])
    ax.add_feature(cfeature.LAND, facecolor=BASEMAP['land'])
    ax.coastlines(resolution='50m', linewidth=0.7, color=BASEMAP['coast'], zorder=2.5)
    ax.add_feature(cfeature.BORDERS, linewidth=0.5, edgecolor=BASEMAP['border'], zorder=0.6)
    gl = ax.gridlines(draw_labels=True, linewidth=0.5, color=BASEMAP['grid'],
                      alpha=0.8, linestyle=(0, (2, 3)))
    gl.right_labels = False
    gl.top_labels = False
    if grid_step is not None:
        gl.xlocator = mticker.MultipleLocator(grid_step)
        gl.ylocator = mticker.MultipleLocator(grid_step)
        gl.xformatter = LongitudeFormatter()
        gl.yformatter = LatitudeFormatter()
        gl.xlabel_style = {'size': label_size, 'color': TEXT_MUTED}
        gl.ylabel_style = {'size': label_size, 'color': TEXT_MUTED}
    else:
        _configure_cartopy_gridlines(gl, extent)
        gl.xlabel_style = {'size': label_size, 'color': TEXT_MUTED}
        gl.ylabel_style = {'size': label_size, 'color': TEXT_MUTED}
    return gl


def _setup_plain_axes(ax, extent, label_size: int = 9):
    """無 Cartopy 時的退化底圖 —— 與 _setup_basemap 共用同一套顏色。"""
    ax.set_facecolor(BASEMAP['ocean'])
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.grid(True, linewidth=0.5, alpha=0.8, linestyle=(0, (2, 3)), color=BASEMAP['grid'])
    ax.set_xlabel("Longitude", fontsize=label_size, color=TEXT_MUTED)
    ax.set_ylabel("Latitude", fontsize=label_size, color=TEXT_MUTED)
    ax.tick_params(colors=TEXT_MUTED, labelsize=label_size - 1)
    for spine in ax.spines.values():
        spine.set_edgecolor(BASEMAP['grid'])


def _set_map_titles(ax, main: str, right: str = '', main_size: int = 14, right_size: int = 9):
    """主標題（粗體）＋副標（灰色），兩行都靠左，副標貼在軸框正上方。

    原本副標放右上角，模式名稱一長（如 ECMWF-ENS）就跟主標題撞在一起；改成兩行後
    與侵襲機率、強度、趨勢圖同一套排版。right 裡的換行與「·」一律接成一行副標。
    """
    ax.set_title(main, loc='left', fontsize=main_size, fontweight='bold',
                 color=TEXT_DARK, pad=10 + right_size * 1.9 if right else 10)
    if right:
        parts = [p.strip() for p in re.split(r'\n|·', right) if p.strip()]
        ax.text(0, 1.012, '  ·  '.join(parts), transform=ax.transAxes, ha='left', va='bottom',
                fontsize=right_size + 0.5, color=TEXT_MUTED)


def _watermark(ax, side: str = 'right', top: bool = False) -> None:
    """署名，side 決定貼左邊或右邊，top=True 改貼上緣（底下另有東西時，例如風切圖的箭頭列）。"""
    x, ha = (0.995, 'right') if side == 'right' else (0.005, 'left')
    y, va = (0.992, 'top') if top else (0.008, 'bottom')
    ax.text(x, y, 'By Pillar', transform=ax.transAxes,
            ha=ha, va=va, fontsize=7, style='italic',
            color=TEXT_MUTED, zorder=10)

FIG_AR = 1.40
FIG_H = 8
FIG_W = FIG_AR * FIG_H
FIG_DPI = 300
# 潛勢總覽／路徑聚類圖與動畫幀的輸出解析度（幀數多，比 FIG_DPI 低一些以控制 docs 大小）
OVERVIEW_DPI = 300
FRAME_DPI = 220
FRAME_WEBP_QUALITY = 82

# 目標颱風 Track ID — 從最新 CSV 自動偵測，無需手動修改
TARGET_TRACK_IDS = _auto_detect_track_ids(MEAN_DIR)
JTWC_FORECAST_URLS, JTWC_TEXT_URLS = _build_jtwc_urls(TARGET_TRACK_IDS)


# 本次執行中已確認不存在的 JTWC 產品 URL。JTWC 對某顆颱風停止發布後，該產品在
# 這次執行內不會突然冒出來，每個模式各問一次只是白費好幾個 request。
_JTWC_ABSENT: set[str] = set()


def _jtwc_fetch(url: str, label: str):
    """抓一份 JTWC 產品；產品不存在時回 None，其餘錯誤照拋。

    metoc.navy.mil 的 /jtwc/products/ 是 S3 靜態託管，而且沒開 ListBucket，
    所以物件不存在時回的是 403 AccessDenied 而不是 404（實測 2026-09-10：
    已停發的 wp2226web.txt 回 403 + 111 bytes 的 AccessDenied XML，仍在發布的
    wp9926web.txt 回 200）。照著字面把這個 403 當錯誤，log 裡就會刷出一排
    「403 Client Error: Forbidden」，看起來像被擋或壞掉，實際上只是這顆颱風
    已經沒有公報可抓。

    只認 body 帶 AccessDenied 的 403：真的被 WAF 擋下時回的是 HTML，
    那種情況仍然要拋出來，不能默默當成「沒有這顆颱風」。
    """
    if url in _JTWC_ABSENT:
        print(f"[JTWC] {label}: 本次執行已確認 JTWC 無此產品，略過")
        return None
    resp = requests.get(url, headers=HEADERS, timeout=30)
    if resp.status_code == 404 or (resp.status_code == 403
                                   and b"AccessDenied" in resp.content[:512]):
        _JTWC_ABSENT.add(url)
        print(f"[JTWC] {label}: JTWC 已停止發布此產品（HTTP {resp.status_code}），略過")
        return None
    resp.raise_for_status()
    return resp


def download_jtwc_image(track_id: str, output_dir: str = OUTPUT_DIR, jtwc_forecast_urls: dict | None = None) -> str | None:
    """下載 JTWC 預報圖

    Args:
        track_id: 風暴追蹤 ID
        output_dir: 輸出目錄
        jtwc_forecast_urls: 自訂 URL 字典（None 時使用全域 JTWC_FORECAST_URLS）

    Returns:
        下載的圖片檔案路徑，如果失敗則返回 None
    """
    urls = jtwc_forecast_urls if jtwc_forecast_urls is not None else JTWC_FORECAST_URLS
    if track_id not in urls:
        print(f"[JTWC] 無對應的 JTWC URL: {track_id}")
        return None

    url = urls[track_id]
    output_path = os.path.join(output_dir, f"jtwc_{track_id}.gif")
    
    try:
        print(f"[JTWC] 正在下載: {url}")
        response = _jtwc_fetch(url, track_id)
        if response is None:
            return None

        with open(output_path, 'wb') as f:
            f.write(response.content)
        
        print(f"[JTWC] 下載完成: {output_path}")
        return output_path
    except Exception as e:
        print(f"[JTWC] 下載失敗: {e}")
        return None


def ss_category(kt):
    if pd.isna(kt):
        return 'Unknown'
    try:
        kt = float(kt)
    except Exception:
        return 'Unknown'
    if kt < 35: return 'TD'
    elif kt < 64: return 'TS'
    elif kt < 83: return 'Cat1'
    elif kt < 96: return 'Cat2'
    elif kt < 113: return 'Cat3'
    elif kt < 137: return 'Cat4'
    else: return 'Cat5'


def _get_interval_markers(df, init_time, step_h: float, tol_h: float, max_hour: float) -> pd.DataFrame:
    """每 step_h 小時取一筆最接近整點的資料列（時間誤差需 < tol_h 小時）。"""
    if df.empty or init_time is None:
        return pd.DataFrame()
    df = df.copy()
    df['fh'] = (df['valid_time'] - init_time).dt.total_seconds() / 3600.0
    rows = []
    for t in np.arange(0, max_hour + 1, step_h):
        match = df[abs(df['fh'] - t) < tol_h]
        if not match.empty:
            rows.append(match.loc[abs(match['fh'] - t).idxmin()])
    return pd.DataFrame(rows)


def get_24h_markers(df, init_time, max_hour=360):
    return _get_interval_markers(df, init_time, step_h=24, tol_h=1.5, max_hour=max_hour)


def get_6h_markers(df, init_time, max_hour=360):
    return _get_interval_markers(df, init_time, step_h=6, tol_h=1.0, max_hour=max_hour)


def build_24h_summary(pts: pd.DataFrame, init_time: pd.Timestamp) -> str:
    """組合 24 小時標記的摘要字串，顯示在右下角。
    內容格式：+24h: 80kt (Cat1)
    """
    if pts is None or pts.empty:
        return ""
    lines = []
    for _, pt in pts.iterrows():
        wind = pt.get('wind', np.nan)
        cat = ss_category(wind)
        fh = (pt['valid_time'] - init_time).total_seconds() / 3600.0
        wind_str = f"{int(wind)}kt" if not pd.isna(wind) else "N/A"
        lines.append(f"+{int(fh)}h: {wind_str} ({cat})")
    return "\n".join(lines)


def _format_intensity_label(wind) -> str:
    """Format wind intensity for compact point annotations."""
    if pd.isna(wind):
        return "N/A"
    try:
        w = float(wind)
    except Exception:
        return "N/A"
    return f"{int(round(w))}kt ({ss_category(w)})"


def _detect_dateline_crossing(lon_vals):
    """檢測是否跨越國際換日線"""
    lon_vals = np.array(lon_vals)
    lon_vals = lon_vals[~np.isnan(lon_vals)]
    if len(lon_vals) < 2:
        return False
    lon_sorted = np.sort(lon_vals)
    lon_diffs = np.diff(lon_sorted)
    return np.max(lon_diffs) > 180


def _normalize_lon_values(lon_vals, use_360: bool):
    """將經度正規化到 [-180, 180) 或 [0, 360) 以利跨換日線繪圖。"""
    lons = np.asarray(lon_vals, dtype=float)
    lons = ((lons + 180.0) % 360.0) - 180.0
    if use_360:
        lons = lons % 360.0
    return lons


def _split_track_segments(lons, lats, jump_threshold: float = 180.0):
    """在經度跳躍過大處切段，避免軌跡跨整張圖連線。"""
    lons = np.asarray(lons, dtype=float)
    lats = np.asarray(lats, dtype=float)
    valid = (~np.isnan(lons)) & (~np.isnan(lats))
    lons = lons[valid]
    lats = lats[valid]
    if len(lons) == 0:
        return []

    split_idx = np.where(np.abs(np.diff(lons)) > jump_threshold)[0] + 1
    lon_segments = np.split(lons, split_idx)
    lat_segments = np.split(lats, split_idx)
    return [(seg_lon, seg_lat) for seg_lon, seg_lat in zip(lon_segments, lat_segments) if len(seg_lon) > 0]

# AIGFS／GFS 的成員轉溫帶後會一路追到極區，地圖範圍只算這個緯度以南的點（線照畫，超出部分裁掉）
EXTENT_LAT_CAP = 45.0


def _auto_extent(lat_vals, lon_vals, pad_deg=3.0):
    """計算地圖範圍，自動選擇較緊湊的經度表達方式。"""
    lon_vals = np.asarray(lon_vals, dtype=float)
    lat_vals = np.asarray(lat_vals, dtype=float)
    ok = ~np.isnan(lon_vals) & ~np.isnan(lat_vals)
    lon_vals, lat_vals = lon_vals[ok], lat_vals[ok]
    if len(lat_vals):
        # 颱風本身就在高緯時把上限往北放，避免整條路徑都被濾掉
        cap = max(EXTENT_LAT_CAP, np.min(lat_vals) + 10)
        keep = lat_vals <= cap
        lon_vals, lat_vals = lon_vals[keep], lat_vals[keep]

    if len(lon_vals) == 0 or len(lat_vals) == 0:
        return (-180, 180, -90, 90), False
    
    lat_min, lat_max = np.min(lat_vals), np.max(lat_vals)

    lons_180 = _normalize_lon_values(lon_vals, use_360=False)
    span_180 = np.max(lons_180) - np.min(lons_180)

    lons_360 = _normalize_lon_values(lon_vals, use_360=True)
    span_360 = np.max(lons_360) - np.min(lons_360)

    use_360 = span_360 < span_180
    if use_360:
        lon_min = np.min(lons_360) - pad_deg
        lon_max = np.max(lons_360) + pad_deg
        lon_min = max(lon_min, 0)
        lon_max = min(lon_max, 360)
    else:
        lon_min = np.min(lons_180) - pad_deg
        lon_max = np.max(lons_180) + pad_deg
        lon_min = max(lon_min, -180)
        lon_max = min(lon_max, 180)

    return (lon_min, lon_max, lat_min - pad_deg, lat_max + pad_deg), use_360


# 轉溫帶後不再追蹤：路徑一過這個緯度就截斷，之後的點全部丟掉（所有模式同一規則）。
# 各家資料都沒有冷暖心欄位可判斷，以緯度近似；西北太平洋颱風多在 35～40N 完成轉化。
# AIGFS／GFS 的追蹤器轉溫帶後仍一路追到極區，不截斷時會把地圖撐到北緯 80 度。
ET_CUTOFF_LAT = 40.0


def _cut_extratropical(df: pd.DataFrame, by, order: str) -> pd.DataFrame:
    """每條路徑（依 by 分組、order 排序）從第一個緯度絕對值超過 ET_CUTOFF_LAT 的點起全部截掉。

    起報時本來就在截斷緯度以北的（極少見），門檻改為起點以北 5 度，免得整條被丟。"""
    if df.empty:
        return df
    df = df.sort_values([*by, order]) if by else df.sort_values(order)
    alat = df['lat'].abs()                  # 南半球同理，往南過 40S 截斷
    lat0 = alat.groupby([df[c] for c in by]).transform('first') if by else alat.iloc[0]
    over = (alat > np.maximum(ET_CUTOFF_LAT, lat0 + 5)).astype(int)
    passed = over.groupby([df[c] for c in by]).cumsum() if by else over.cumsum()
    return df[passed == 0]


def load_forecast_dataframe(csv_path: str, track_id: str) -> tuple[pd.DataFrame, pd.Timestamp]:
    """讀取 paired CSV 並過濾指定 track_id，僅保留必要欄位。"""
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"找不到資料檔：{csv_path}")
    df = pd.read_csv(csv_path, comment="#")
    # 標準欄位存在性
    for col in ["track_id", "sample", "valid_time", "lat", "lon"]:
        if col not in df.columns:
            raise ValueError(f"CSV 缺少必要欄位：{col}")
    # 欄位修正: 一致使用 wind 欄位（若存在）
    if 'maximum_sustained_wind_speed_knots' in df.columns:
        df = df.rename(columns={'maximum_sustained_wind_speed_knots': 'wind'})

    sub = df[df["track_id"].astype(str) == str(track_id)].copy()
    if sub.empty:
        raise ValueError(f"CSV 中未找到 track_id={track_id} 的資料")
    # 轉型與排序
    sub["valid_time"] = pd.to_datetime(sub["valid_time"], errors="coerce", utc=True)
    # 取初始化時間（欄位存在時）
    init_time = None
    if 'init_time' in sub.columns:
        try:
            init_time = pd.to_datetime(sub['init_time'].iloc[0], utc=True)
        except Exception:
            init_time = None
    sub["sample"] = sub["sample"].astype(float)
    sub = sub.dropna(subset=["valid_time", "lat", "lon"])
    sub = _cut_extratropical(sub, ["sample"], "valid_time").reset_index(drop=True)
    # 若沒有 init_time 欄位則以第一筆 valid_time 當作初始（近似）
    if init_time is None and not sub.empty:
        init_time = sub['valid_time'].min()
    return sub, init_time

def scrape_jtwc_text_product(track_id: str, jtwc_text_urls: dict | None = None) -> dict:
    """從 JTWC web.txt 文字公報解析颱風名稱、時間、位置與風速；失敗回傳空字典。"""
    urls = jtwc_text_urls if jtwc_text_urls is not None else JTWC_TEXT_URLS
    url = urls.get(track_id)
    if not url:
        print(f"[JTWC] 無對應 web.txt URL: {track_id}")
        return {}
    try:
        print(f"[JTWC] 下載 web.txt: {url}")
        resp = _jtwc_fetch(url, track_id)
        if resp is None:
            return {}
        text = resp.text

        info: dict[str, object] = {}

        # 名稱（支援 SUBJ/TYPHOON、1. TYPHOON、TROPICAL STORM/CYCLONE 等格式）
        name_patterns = [
            r"SUBJ/\s*(?:SUPER\s+)?(?:TROPICAL\s+)?(?:DEPRESSION|STORM|CYCLONE|TYPHOON)\s+\d+[A-Z]?\s*\(([A-Z\-]+)\)",
            r"\b(?:SUPER\s+)?(?:TROPICAL\s+)?(?:DEPRESSION|STORM|CYCLONE|TYPHOON)\s+\d+[A-Z]?\s*\(([A-Z\-]+)\)",
        ]
        for pat in name_patterns:
            m_name = re.search(pat, text, re.IGNORECASE)
            if m_name:
                info['name'] = m_name.group(1).upper()
                break

        # 時間，抓 Z 時戳
        m_time = re.search(r"\b(\d{6})Z\b", text)
        if m_time:
            info['update_time'] = m_time.group(1) + " Z"

        # 位置（支援 "POSITION NEAR ..."、"--- NEAR ..." 等格式）
        m_pos = re.search(
            r"(?:POSITION\s+NEAR|---\s+NEAR|NEAR)\s+([0-9.]+)([NS])\s+([0-9.]+)([EW])",
            text,
            re.IGNORECASE,
        )
        if m_pos:
            lat_val = float(m_pos.group(1))
            lat_hem = m_pos.group(2).upper()
            lon_val = float(m_pos.group(3))
            lon_hem = m_pos.group(4).upper()
            info['latitude'] = f"{lat_val:.1f}°{lat_hem}"
            info['longitude'] = f"{lon_val:.1f}°{lon_hem}"

        # 最大風速
        m_wind = re.search(r"MAX\s+SUSTAINED\s+WINDS\s*[:\-]?\s*(\d+)\s*KT", text, re.IGNORECASE)
        if m_wind:
            info['max_winds_kt'] = int(m_wind.group(1))

        # Gusts
        m_gusts = re.search(r"GUSTS\s+(?:TO\s+)?(\d+)\s*KT", text, re.IGNORECASE)
        if m_gusts:
            info['gusts'] = int(m_gusts.group(1))

        # 最低中心氣壓：警報的 REMARKS 段落寫成
        # "MINIMUM CENTRAL PRESSURE AT 231200Z IS 932 MB"；沒寫就不給，網頁不顯示這張卡
        m_pres = re.search(r"MINIMUM\s+CENTRAL\s+PRESSURE\s+(?:AT\s+\d{6}Z\s+)?IS\s+(\d{3,4})\s*MB",
                           text, re.IGNORECASE)
        if m_pres:
            info['pressure_mb'] = int(m_pres.group(1))

        # 官方預報路徑：每段 "12 HRS, VALID AT:\n 281200Z --- 27.5N 132.6E\n MAX SUSTAINED WINDS - 100 KT"
        # 延伸展望（48～120 小時）格式相同；消散的時段可能沒寫風速，給 None。每點為 [lat, lon, kt, 預報時數]
        track = []
        parts = re.split(r"\b(\d+)\s+HRS,\s+VALID\s+AT:", text)
        for tau, blk in zip(parts[1::2], parts[2::2]):
            m_p = re.search(r"\d{6}Z\s*---\s*(?:NEAR\s+)?([0-9.]+)([NS])\s+([0-9.]+)([EW])", blk)
            if not m_p:
                continue
            la = float(m_p.group(1)) * (-1 if m_p.group(2).upper() == 'S' else 1)
            lo = float(m_p.group(3)) * (-1 if m_p.group(4).upper() == 'W' else 1)
            m_w = re.search(r"MAX\s+SUSTAINED\s+WINDS\s*-\s*(\d+)\s*KT", blk)
            track.append([la, lo, int(m_w.group(1)) if m_w else None, int(tau)])
        if track:
            info['forecast_track'] = track

        if info:
            print(f"[JTWC] 解析成功: {info}")
        else:
            print("[JTWC] 警告: 未能從 web.txt 解析資料")
        return info

    except Exception as e:
        print(f"[JTWC] 錯誤: {e}")
        return {}

def extract_current_info(df: pd.DataFrame) -> dict:
    """Extract current condition from first (earliest) forecast row."""
    if df.empty:
        return {}
    df = df.copy().sort_values('valid_time').reset_index(drop=True)
    row = df.iloc[0]
    wind = row.get('wind', np.nan)
    pressure = row.get('minimum_sea_level_pressure_hpa', np.nan)
    rmw = row.get('radius_of_maximum_winds_km', np.nan)
    r34_ne = row.get('radius_34_knot_winds_ne_km', np.nan)
    r34_se = row.get('radius_34_knot_winds_se_km', np.nan)
    r34_sw = row.get('radius_34_knot_winds_sw_km', np.nan)
    r34_nw = row.get('radius_34_knot_winds_nw_km', np.nan)
    
    return {
        'valid_time': row.get('valid_time'),
        'lat': row.get('lat', np.nan),
        'lon': row.get('lon', np.nan),
        'wind': wind,
        'category': ss_category(wind),
        'pressure': pressure,
        'rmw': rmw,
        'r34_ne': r34_ne,
        'r34_se': r34_se,
        'r34_sw': r34_sw,
        'r34_nw': r34_nw,
    }

def generate_frame_sequence(df: pd.DataFrame, mean_df: pd.DataFrame, init_time: pd.Timestamp, track_id: str, output_dir: str, max_frames: int = 72, model_name: str = "WN2-C r2", det_df: pd.DataFrame | None = None, det_label: str | None = None, mean_name: str | None = None) -> list:
    """生成預報軌跡演變的幀序列，用於網頁動畫生成。與靜態地圖保持一致的風格。

    det_df／det_label 的意義與 plot_forecast_map 相同。

    Returns:
        包含所有生成幀的文件路徑列表
    """
    has_det = det_df is not None and not det_df.empty
    # 計算時間步
    all_times = sorted(pd.concat([df, mean_df])['valid_time'].unique())
    if len(all_times) > max_frames:
        step = len(all_times) // max_frames
        all_times = all_times[::step]

    print(f"[FRAME] 正在生成 {len(all_times)} 幀序列...")

    # 計算地圖範圍（處理國際換日線），並套用與靜態圖一致的比例
    all_lons = list(df['lon']) + list(mean_df['lon'])
    all_lats = list(df['lat']) + list(mean_df['lat'])
    if has_det:
        all_lons += list(det_df['lon'])
        all_lats += list(det_df['lat'])
    extent, use_360 = _auto_extent(all_lats, all_lons, pad_deg=3)
    min_lon, max_lon, min_lat, max_lat = extent
    if min_lat == max_lat:
        min_lat -= 2
        max_lat += 2
    if min_lon == max_lon:
        min_lon -= 2
        max_lon += 2

    target_ar = 1.40
    extent = _fit_extent_to_aspect((min_lon, max_lon, min_lat, max_lat), target_ar, use_360)

    frame_paths = []
    os.makedirs(output_dir, exist_ok=True)

    # 起始位置（全序列共用）
    init_pt = mean_df.sort_values('valid_time').iloc[0]
    init_lon_star = _normalize_lon_values([init_pt['lon']], use_360=use_360)[0]
    init_lat_star = float(init_pt['lat'])

    for frame_idx, current_time in enumerate(all_times):
        # ── 建立畫布 ──────────────────────────────────────────────────────────
        if HAS_CARTOPY:
            fig = plt.figure(figsize=(10, 7), facecolor='white')
            if use_360:
                ax = plt.axes(projection=ccrs.PlateCarree(central_longitude=180))
            else:
                ax = plt.axes(projection=ccrs.PlateCarree())
            _setup_basemap(ax, extent)
            kw = dict(transform=ccrs.PlateCarree())
        else:
            fig = plt.figure(figsize=(10, 7), dpi=100, facecolor='white')
            ax = fig.add_subplot(111)
            _setup_plain_axes(ax, extent, label_size=10)
            kw = {}

        # 平均路徑的截止時間（成員過少就不再畫平均）；圓錐已移除，但截止邏輯沿用
        fh_now = (pd.to_datetime(current_time) - init_time).total_seconds() / 3600.0
        cone_stop_fh = _compute_cone_stop_fh(df, init_time, max_fh=fh_now)

        # ── 起始位置星形標記 ──────────────────────────────────────────────────
        _draw_init_marker(ax, init_lon_star, init_lat_star, kw, scale=0.9)

        # ── 集合成員軌跡 ──────────────────────────────────────────────────────
        for sid, g in df.groupby("sample"):
            g = g[g['valid_time'] <= current_time].sort_values('valid_time')
            if not g.empty:
                _draw_member_track(ax, g, use_360, kw, lw=0.9, alpha=0.75)
                last_pt = g.iloc[-1]
                wind = last_pt.get('wind', np.nan)
                cat = ss_category(wind)
                last_lon = _normalize_lon_values([last_pt['lon']], use_360=use_360)[0]
                _scatter_members(ax, [last_lon], [last_pt['lat']],
                                 [COLOR_MAP.get(cat, COLOR_MAP['Unknown'])], kw,
                                 size=22, alpha=0.9, zorder=1.15, lw=1.0)

        # ── 平均軌跡 + 24h 標記 ───────────────────────────────────────────────
        mean_subset = mean_df[mean_df['valid_time'] <= current_time].sort_values('valid_time')
        if cone_stop_fh is not None:
            cone_stop_time = init_time + pd.to_timedelta(cone_stop_fh, unit='h')
            mean_subset = mean_subset[mean_subset['valid_time'] <= cone_stop_time]
        if not mean_subset.empty:
            mean_lons = _normalize_lon_values(mean_subset["lon"].to_numpy(), use_360=use_360)
            mean_lats = mean_subset["lat"].to_numpy()
            for seg_lon, seg_lat in _split_track_segments(mean_lons, mean_lats):
                ax.plot(seg_lon, seg_lat, color='white', lw=4.6, alpha=0.7,
                        solid_capstyle='round', zorder=2.0, **kw)
                ax.plot(seg_lon, seg_lat, color=MEAN_COLOR, lw=2.8,
                        solid_capstyle='round', zorder=2.2, **kw)
            last_mean_pt = mean_subset.iloc[-1]
            last_mean_lon = _normalize_lon_values([last_mean_pt['lon']], use_360=use_360)[0]
            last_fh = int(round((last_mean_pt['valid_time'] - init_time).total_seconds() / 3600.0))
            last_intensity = _format_intensity_label(last_mean_pt.get('wind', np.nan))
            ax.scatter([last_mean_lon], [last_mean_pt['lat']], marker='o', color=MEAN_COLOR,
                       s=64, ec='white', zorder=5, linewidth=1.4, **kw)
            ax.text(last_mean_lon + LABEL_OFFSET,
                    last_mean_pt['lat'] + LABEL_OFFSET, f'+{last_fh}h\n{last_intensity}',
                    fontsize=6.5, color=TEXT_DARK, fontweight='bold', zorder=6,
                    bbox=_label_box(), clip_on=True, **kw)

            pts_24h_mean = get_24h_markers(mean_subset, init_time)
            if not pts_24h_mean.empty:
                marker_lons = _normalize_lon_values(pts_24h_mean['lon'].to_numpy(), use_360=use_360)
                ax.scatter(marker_lons, pts_24h_mean['lat'], marker='o', s=42, facecolors='white',
                           edgecolors=MEAN_COLOR, linewidths=1.4, zorder=5, **kw)
                # +Nh 時間標籤
                for i, (_, pt) in enumerate(pts_24h_mean.iterrows()):
                    fh = int((pt['valid_time'] - init_time).total_seconds() / 3600)
                    if (fh == 0 or last_fh - fh < 24
                            or np.hypot(marker_lons[i] - last_mean_lon, pt['lat'] - last_mean_pt['lat'])
                            < END_LABEL_CLEAR_DEG):
                        continue
                    ax.text(marker_lons[i] + 0.4, pt['lat'] + 0.4, f'+{fh}h',
                            fontsize=6.5, color=TEXT_DARK, fontweight='bold', zorder=6,
                            path_effects=[mpe.withStroke(linewidth=2.2, foreground='white')],
                            clip_on=True, **kw)
                summary = build_24h_summary(pts_24h_mean, init_time)
                if summary:
                    n_lines = len(summary.splitlines())
                    y_anchor = 0.27 + min(n_lines, 8) * 0.015
                    ax.text(0.985, y_anchor, summary, transform=ax.transAxes, fontsize=6.5,
                            ha='right', va='bottom', color=TEXT_DARK, linespacing=1.35,
                            bbox=_label_box(0.94), zorder=6)

        # ── 決定報軌跡（截至 current_time）────────────────────────────────────
        if has_det:
            _draw_det_track(ax, det_df, init_time, use_360, kw,
                            upto=pd.to_datetime(current_time), label_end=False)

        # ── 圖例 ──────────────────────────────────────────────────────────────
        _track_source_legend(ax, mean_name or model_name, fontsize=8, ms=10,
                             det_label=det_label if has_det else None,
                             intensity_style='marker')


        # ── 標題 ──────────────────────────────────────────────────────────────
        time_str = pd.to_datetime(current_time).strftime('%Y-%m-%d %H:%M UTC')
        init_str = pd.to_datetime(init_time).strftime('%Y-%m-%d %H:%M UTC')
        _set_map_titles(ax,
                        f"{model_name}  ·  {track_id}  路徑演變 Track Evolution",
                        f"有效時間 Valid {time_str}\n起報 Init {init_str}",
                        main_size=12.5, right_size=8)
        plt.tight_layout(pad=0.6)
        # 幀存 WebP：網頁播放器逐張載入，PNG 一幀 300–800 KB，WebP 約小 3–5 倍、肉眼看不出差別
        frame_path = os.path.join(output_dir, f"frame_{frame_idx:04d}.webp")
        plt.savefig(frame_path, dpi=FRAME_DPI, bbox_inches='tight', facecolor='white', pad_inches=0.12,
                    pil_kwargs={'quality': FRAME_WEBP_QUALITY, 'method': 6})
        frame_paths.append(frame_path)
        plt.close(fig)

        print(f"[FRAME] 已生成第 {frame_idx + 1}/{len(all_times)} 幀")

    return frame_paths


def _compute_cone_stop_fh(df: pd.DataFrame, init_time: pd.Timestamp, max_fh: float = None) -> float | None:
    """Compute the effective cone stop hour used by both cone and mean-track display."""
    if df.empty or init_time is None:
        return None

    work = df.copy()
    work['fh'] = (work['valid_time'] - init_time).dt.total_seconds() / 3600.0
    data_max_fh = float(work['fh'].max())
    if data_max_fh < 12:
        return None

    if max_fh is None:
        max_fh = data_max_fh
    else:
        max_fh = min(float(max_fh), data_max_fh)
    if max_fh < 12:
        return None

    # If max_fh lands on 12h but not 24h, move back to the previous 24h boundary.
    # Example: 36h -> 24h, so cone ending aligns with 24h cadence.
    cone_end_fh = float(max_fh)
    rem12 = np.mod(cone_end_fh, 12.0)
    rem24 = np.mod(cone_end_fh, 24.0)
    if np.isclose(rem12, 0.0, atol=1e-6) and (not np.isclose(rem24, 0.0, atol=1e-6)):
        cone_end_fh = max(0.0, cone_end_fh - 12.0)

    # 門檻取「總成員數的一半」而非固定值：WNC2 是 50 條、WNC3 是 64 條，
    # 寫死 25 會讓兩個模式的鬆緊不一致（50% vs 39%）。
    n_members = int(work['sample'].nunique()) if 'sample' in work.columns else 0
    min_members = max(5, int(np.ceil(n_members * 0.5))) if n_members else 25

    last_ok_t = None
    for t in np.arange(0, cone_end_fh + 1, 12):
        sub = work[abs(work['fh'] - t) < 3.5]
        if len(sub) < min_members:   # 存活成員數不足，視為圓錐終點
            break
        last_ok_t = float(t)

    return last_ok_t




def _draw_det_track(ax, det_df: pd.DataFrame, init_time: pd.Timestamp, use_360: bool, kw: dict,
                    upto: pd.Timestamp | None = None, label_end: bool = True) -> None:
    """畫決定報路徑（實線）—— 靜態圖與動畫幀共用。

    線型與 24 小時圓點標記比照平均路徑，只用顏色區分；刻意不套用平均路徑那套
    「半數成員」截斷：決定報只有一條，跑到哪就畫到哪，截斷反而會讓人以為模式
    提早結束預報。zorder 介於平均路徑（4）與其標記（5）之間，讓平均路徑仍是
    視覺主角。
    """
    if det_df is None or det_df.empty:
        return
    d = det_df.sort_values('valid_time')
    if upto is not None:
        d = d[d['valid_time'] <= upto]
    if d.empty:
        return

    # 決定報可能比系集新一期：24h 圓點與「DET +Nh」照它自己的起報時間算
    if init_time is not None and 'init_time' in d.columns:
        own = pd.to_datetime(d['init_time'].iloc[0], errors='coerce', utc=True)
        if pd.notna(own):
            init_time = own

    lons = _normalize_lon_values(d['lon'].to_numpy(), use_360=use_360)
    lats = d['lat'].to_numpy()
    for seg_lon, seg_lat in _split_track_segments(lons, lats):
        ax.plot(seg_lon, seg_lat, color='white', lw=4.4, alpha=0.7,
                solid_capstyle='round', zorder=2.25, **kw)
        ax.plot(seg_lon, seg_lat, color=DET_COLOR, lw=2.6,
                solid_capstyle='round', zorder=2.35, **kw)

    # 每 24 小時的空心圓點（與平均路徑同款，僅顏色不同）
    if init_time is not None:
        pts_24h_det = get_24h_markers(d, init_time)
        if not pts_24h_det.empty:
            det_marker_lons = _normalize_lon_values(pts_24h_det['lon'].to_numpy(), use_360=use_360)
            ax.scatter(det_marker_lons, pts_24h_det['lat'].to_numpy(), marker='o', s=42,
                       facecolors='white', edgecolors=DET_COLOR, linewidths=1.4,
                       zorder=4.5, **kw)

    last = d.iloc[-1]
    last_lon = _normalize_lon_values([last['lon']], use_360=use_360)[0]
    ax.scatter([last_lon], [last['lat']], marker='D', color=DET_COLOR, s=42,
               ec='white', zorder=4.6, linewidth=1.2, **kw)
    if label_end and init_time is not None:
        fh = int(round((last['valid_time'] - init_time).total_seconds() / 3600.0))
        ax.text(last_lon + LABEL_OFFSET, last['lat'] - LABEL_OFFSET,
                f'DET +{fh}h', fontsize=6.5, color=DET_COLOR, fontweight='bold',
                zorder=6, bbox=_label_box(), clip_on=True, **kw)


# ── 侵襲機率（strike probability）─────────────────────────────────────────
# 每個 0.1° 格點：路徑曾通過其 1° 內的成員比例。距離用經緯度度數算（與常見的
# 「1° track buffer」產品一致），高緯經度方向會略窄於 111 km。
STRIKE_RES = 0.1
STRIKE_RADIUS_DEG = 1.0
STRIKE_LEVELS = [1, 10, 20, 30, 40, 50, 60, 70, 80, 90]
STRIKE_COLORS = ['#A9D6F5', '#5E9DDB', '#3B6DB3', '#3F9C55', '#9CC64E',
                 '#EFD35A', '#EBA03E', '#D9463A', '#9E2A22']
STRIKE_OVER = '#C451D3'    # > 90 %
STRIKE_FIG_AR = 1.25


def _densify_track(lons, lats, hours=None, step: float = STRIKE_RES / 2):
    """把路徑加密到每步 < step 度；有 hours 時一併線性內插時間。NaN 點先剔除。"""
    lons = np.asarray(lons, dtype=float)
    lats = np.asarray(lats, dtype=float)
    ok = ~(np.isnan(lons) | np.isnan(lats))
    hrs = None if hours is None else np.asarray(hours, dtype=float)[ok]
    lons, lats = lons[ok], lats[ok]
    if lons.size < 2:
        return lons, lats, hrs
    # 經度先展開成連續的：用 ±180 表示的路徑跨過換日線時（179 → -179），直接內插會沿著同一緯度
    # 橫掃整個地球，把途中的城市（東京、首爾、上海…）都算成「侵襲」。展開後 -179 變 181，內插才對
    lons = np.degrees(np.unwrap(np.radians(lons)))
    seg = np.hypot(np.diff(lons), np.diff(lats))
    n = np.maximum(1, np.ceil(seg / step).astype(int))

    def _fill(v):
        return np.concatenate([np.linspace(v[i], v[i + 1], n[i], endpoint=False)
                               for i in range(len(n))] + [v[-1:]])
    return _fill(lons), _fill(lats), (None if hrs is None else _fill(hrs))


def compute_strike_probability(tracks: list, extent: tuple, n_total: int | None = None):
    """tracks 為 [(lons, lats), ...]（經度須已依 use_360 正規化），回傳 (glon, glat, prob%)。

    每條路徑先加密到每步 < 半格，在成員自己的外框內做距離轉換（≤ 半徑格數即命中），
    一個成員對同一格最多算一次。只算外框是為了 1000 成員也能在十秒內跑完。
    """
    from scipy.ndimage import distance_transform_edt  # type: ignore
    lon0, lon1, lat0, lat1 = extent
    r = int(round(STRIKE_RADIUS_DEG / STRIKE_RES))
    # 網格外圍多留 r 格：範圍外的路徑點也能把 1° 影響圈帶進來
    gx0, gy0 = lon0 - r * STRIKE_RES, lat0 - r * STRIKE_RES
    nx = int(round((lon1 - lon0) / STRIKE_RES)) + 1 + 2 * r
    ny = int(round((lat1 - lat0) / STRIKE_RES)) + 1 + 2 * r
    count = np.zeros((ny, nx), dtype=np.int32)
    for lons, lats, *_ in tracks:
        xs, ys, _ = _densify_track(lons, lats)
        if xs.size == 0:
            continue
        ix = np.round((xs - gx0) / STRIKE_RES).astype(int)
        iy = np.round((ys - gy0) / STRIKE_RES).astype(int)
        inside = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        if not inside.any():
            continue
        ix, iy = ix[inside], iy[inside]
        x0, x1 = max(ix.min() - r - 1, 0), min(ix.max() + r + 2, nx)
        y0, y1 = max(iy.min() - r - 1, 0), min(iy.max() + r + 2, ny)
        mask = np.ones((y1 - y0, x1 - x0), dtype=bool)
        mask[iy - y0, ix - x0] = False
        count[y0:y1, x0:x1] += distance_transform_edt(mask) <= r
    prob = count[r:-r, r:-r] * 100.0 / max(n_total or len(tracks), 1)
    glon = lon0 + np.arange(prob.shape[1]) * STRIKE_RES
    glat = lat0 + np.arange(prob.shape[0]) * STRIKE_RES
    return glon, glat, prob


# 分時段侵襲機率的時段（h）；None 表示到預報結束
STRIKE_WINDOWS = [(0, 72), (72, 120), (120, None)]
WIND34_COLS = ['radius_34_knot_winds_ne_km', 'radius_34_knot_winds_se_km',
               'radius_34_knot_winds_sw_km', 'radius_34_knot_winds_nw_km']


def window_tracks(tracks: list, t0: float, t1: float | None) -> list:
    """只留 [t0, t1) 時段內的路徑片段（先加密再切，切點落在時段邊界附近）。"""
    out = []
    for x, y, h in tracks:
        xs, ys, hs = _densify_track(x, y, h)
        if xs.size == 0:
            out.append((xs, ys))
            continue
        m = (hs >= t0) & ((hs < t1) if t1 is not None else True)
        out.append((xs[m], ys[m]))
    return out


def compute_wind34_probability(members: list, extent: tuple, n_total: int) -> tuple:
    """34 kt 暴風圈侵襲機率：格點曾落在成員 34 kt 暴風半徑（四象限）內的成員比例。

    members = [(lons, lats, hours, r_ne, r_se, r_sw, r_nw), ...]，半徑單位 km、NaN／0
    表示未達 34 kt。每 3 h 內插一點，每點只在半徑涵蓋的小窗內計算，1000 成員也跑得動。
    """
    lon0, lon1, lat0, lat1 = extent
    nx = int(round((lon1 - lon0) / STRIKE_RES)) + 1
    ny = int(round((lat1 - lat0) / STRIKE_RES)) + 1
    glon = lon0 + np.arange(nx) * STRIKE_RES
    glat = lat0 + np.arange(ny) * STRIKE_RES
    count = np.zeros((ny, nx), dtype=np.int32)
    for x, y, h, *radii in members:
        x = np.asarray(x, dtype=float)
        h = np.asarray(h, dtype=float)
        ok = ~(np.isnan(x) | np.isnan(np.asarray(y, dtype=float)) | np.isnan(h))
        if ok.sum() < 1:
            continue
        hh = np.arange(h[ok][0], h[ok][-1] + 1e-6, 3.0)
        xi = np.interp(hh, h[ok], x[ok])
        yi = np.interp(hh, h[ok], np.asarray(y, dtype=float)[ok])
        ri = [np.interp(hh, h[ok], np.nan_to_num(np.asarray(r, dtype=float)[ok], nan=0.0))
              for r in radii]
        hit = np.zeros((ny, nx), dtype=bool)
        for k in range(hh.size):
            rmax = max(r[k] for r in ri)
            if rmax <= 0:
                continue
            coslat = max(np.cos(np.radians(yi[k])), 0.2)
            dlon = rmax / (111.0 * coslat)
            dlat = rmax / 111.0
            ix0 = max(int((xi[k] - dlon - lon0) / STRIKE_RES), 0)
            ix1 = min(int((xi[k] + dlon - lon0) / STRIKE_RES) + 2, nx)
            iy0 = max(int((yi[k] - dlat - lat0) / STRIKE_RES), 0)
            iy1 = min(int((yi[k] + dlat - lat0) / STRIKE_RES) + 2, ny)
            if ix0 >= ix1 or iy0 >= iy1:
                continue
            dx = (glon[ix0:ix1][None, :] - xi[k]) * 111.0 * coslat
            dy = (glat[iy0:iy1][:, None] - yi[k]) * 111.0
            # 象限：NE(dx≥0,dy≥0)、SE(dx≥0,dy<0)、SW(dx<0,dy<0)、NW(dx<0,dy≥0)
            r = np.where(dx >= 0, np.where(dy >= 0, ri[0][k], ri[1][k]),
                         np.where(dy < 0, ri[2][k], ri[3][k]))
            hit[iy0:iy1, ix0:ix1] |= np.hypot(dx, dy) <= r
        count += hit
    return glon, glat, count * 100.0 / max(n_total, 1)


def load_large_ensemble_radii(csv_path: str, track_id: str) -> list:
    """1000 成員某颱風的 34 kt 暴風半徑序列：[(lon360, lat, hours, r_ne, r_se, r_sw, r_nw), ...]。"""
    df = pd.read_csv(csv_path, comment='#').dropna(subset=['lat', 'lon', 'lead_time_hours'])
    if not all(c in df.columns for c in WIND34_COLS):
        return []
    df['track_id'] = df['track_id'].astype(str)
    df['lon360'] = df['lon'] % 360.0
    df = df.sort_values(['track_id', 'sample', 'lead_time_hours'])
    _relink_lost_tracks(df, [t for t in df['track_id'].unique() if not t.isdigit()])
    g = _cut_extratropical(df[df['track_id'] == track_id], ['sample'], 'lead_time_hours')
    return [(t['lon360'].to_numpy(), t['lat'].to_numpy(), t['lead_time_hours'].to_numpy(),
             *(t[c].to_numpy() for c in WIND34_COLS)) for _, t in g.groupby('sample')]


def plot_strike_probability(tracks: list, init_time, track_id: str, save_path: str,
                            model_name: str, n_members: int | None = None,
                            title: str = '侵襲機率 Strike Probability', subtitle: str | None = None,
                            field=None, extent_tracks: list | None = None) -> str | None:
    """畫侵襲機率圖。tracks 為 [(lons, lats[, lead_hours]), ...]（原始經度即可）；回傳存檔路徑或 None。"""
    if not HAS_CARTOPY or not tracks:
        return None
    # 範圍依 extent_tracks（預設 tracks）決定；分時段圖用完整路徑定範圍，三張才對得齊
    ext_src = extent_tracks or tracks
    all_lon = np.concatenate([np.asarray(t[0], dtype=float) for t in ext_src if len(t[0])])
    all_lat = np.concatenate([np.asarray(t[1], dtype=float) for t in ext_src if len(t[1])])
    big, use_360 = _auto_extent(all_lat, all_lon, pad_deg=2)
    big = tuple(float(np.round(v, 1)) for v in big)
    tracks = [(_normalize_lon_values(t[0], use_360=use_360), np.asarray(t[1], dtype=float))
              for t in tracks]
    if field is not None:
        glon, glat, prob = field(big, use_360)
    else:
        glon, glat, prob = compute_strike_probability(tracks, big, n_total=n_members)
    # 顯示範圍用完整路徑的侵襲範圍，分時段、暴風圈各圖才會對齊
    if extent_tracks is not None:
        _, _, ref = compute_strike_probability(
            [(_normalize_lon_values(t[0], use_360=use_360), t[1]) for t in extent_tracks],
            big, n_total=n_members)
        iy, ix = np.nonzero(ref >= STRIKE_LEVELS[0])
    else:
        iy, ix = np.nonzero(prob >= STRIKE_LEVELS[0])
    if iy.size == 0:
        return None
    # 顯示範圍＝機率 ≥1% 區域外擴 4°：零星跑到高緯的成員不會把地圖撐大
    extent = (glon[ix.min()] - 4, glon[ix.max()] + 4, glat[iy.min()] - 4, glat[iy.max()] + 4)
    extent = _fit_extent_to_aspect(extent, STRIKE_FIG_AR, use_360)

    fig = plt.figure(figsize=(10, 7.6), facecolor='white')
    proj = ccrs.PlateCarree(central_longitude=180) if use_360 else ccrs.PlateCarree()
    ax = plt.axes(projection=proj)
    _setup_basemap(ax, extent)
    kw = dict(transform=ccrs.PlateCarree())
    from matplotlib.colors import ListedColormap, BoundaryNorm  # type: ignore
    cmap = ListedColormap(STRIKE_COLORS)
    cmap.set_over(STRIKE_OVER)
    # 色塊半透明、壓在國界（0.6）與海岸線（2.5）底下：陸地灰底與輪廓都透得出來
    cf = ax.contourf(glon, glat, prob, levels=STRIKE_LEVELS, cmap=cmap,
                     norm=BoundaryNorm(STRIKE_LEVELS, cmap.N), extend='max',
                     zorder=0.5, alpha=0.72, **kw)
    # 初始位置取各成員起點的中位數
    starts = np.array([(x[0], y[0]) for x, y in tracks if len(x)]) if extent_tracks is None else \
        np.array([(_normalize_lon_values([t[0][0]], use_360=use_360)[0], t[1][0])
                  for t in extent_tracks if len(t[0])])
    _draw_init_marker(ax, float(np.median(starts[:, 0])), float(np.median(starts[:, 1])),
                      kw, scale=0.9)

    cb = fig.colorbar(cf, ax=ax, orientation='horizontal', pad=0.06, fraction=0.045,
                      aspect=40, shrink=0.8, ticks=[1, 20, 40, 60, 80, 90])
    cb.set_label(f"{title.split('  ')[0]} (%)", color=TEXT_MUTED, fontsize=9)
    cb.ax.tick_params(labelsize=8, colors=TEXT_DARK)
    cb.outline.set_edgecolor(BOX_EDGE)

    n = n_members if n_members is not None else len(tracks)
    init_str = pd.to_datetime(init_time).strftime('%Y-%m-%d %H:%M UTC')
    # 主標題＋灰色副標，兩行都靠左；副標貼在軸框正上方，主標題用 pad 讓出一行
    ax.set_title(f"{model_name}  ·  {track_id}  {title}", loc='left',
                 fontsize=15, fontweight='bold', color=TEXT_DARK, pad=24)
    ax.text(0, 1.012, f"起報 Init {init_str}  ·  {n} 個成員 members  ·  " + (subtitle or
            f"路徑 {STRIKE_RADIUS_DEG:g}° 內 track within {STRIKE_RADIUS_DEG:g}°  ·  格點 grid {STRIKE_RES:g}°"),
            transform=ax.transAxes, ha='left', va='bottom', fontsize=9.5, color=TEXT_MUTED)
    _watermark(ax, side='right')
    plt.savefig(save_path, dpi=FIG_DPI, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    print(f"[STRIKE] 已儲存侵襲機率圖：{save_path}")
    return save_path


# 城市侵襲機率表的城市：(key, 緯度, 經度, 是否一律列出)。臺灣城市一律列出，
# 其餘只在任一模式 ≥ 1% 時列出（由網頁端判斷）。中英文名稱在網頁的 i18n 表。
STRIKE_CITIES = [
    ('taipei', 25.04, 121.56, True), ('taichung', 24.15, 120.67, True),
    ('kaohsiung', 22.62, 120.30, True), ('hualien', 23.98, 121.60, True),
    ('hengchun', 22.00, 120.74, True),
    ('naha', 26.21, 127.68, False), ('manila', 14.60, 120.98, False),
    ('hongkong', 22.30, 114.17, False), ('xiamen', 24.48, 118.09, False),
    ('shanghai', 31.23, 121.47, False), ('seoul', 37.57, 126.98, False),
    ('tokyo', 35.68, 139.69, False), ('guam', 13.44, 144.79, False),
]


# 臺灣本島簡化輪廓（經度, 緯度）：data/taiwan_main_island.json 讀不到時的備援
# （與實際海岸線最大偏差約 12 km）。離島（澎湖、金馬、蘭嶼）不算本島登陸。
TAIWAN_OUTLINE = [
    (121.54, 25.30), (121.93, 25.02), (121.87, 24.60), (121.60, 24.00), (121.50, 23.50),
    (121.15, 22.75), (120.89, 22.30), (120.85, 21.90), (120.70, 21.95), (120.62, 22.30),
    (120.28, 22.55), (120.10, 23.00), (120.10, 23.40), (120.20, 23.80), (120.40, 24.30),
    (120.75, 24.75), (121.00, 25.05), (121.40, 25.20),
]


_TAIWAN_PATH = None


def _taiwan_path():
    """臺灣本島輪廓的 matplotlib Path。

    優先讀 data/taiwan_main_island.json（Natural Earth 1:10m 本島，簡化到 0.01°，
    與原始海岸線最大偏差約 1 km）；檔案讀不到才退回上面的 18 點簡化輪廓（偏差約 12 km）。
    """
    global _TAIWAN_PATH
    if _TAIWAN_PATH is None:
        import json
        from matplotlib.path import Path as _MplPath  # type: ignore
        pts = TAIWAN_OUTLINE
        try:
            p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'taiwan_main_island.json')
            with open(p, encoding='utf-8') as fh:
                pts = [tuple(xy) for xy in json.load(fh)['lonlat']]
        except Exception as e:
            print(f"[LANDFALL] 讀不到臺灣輪廓檔，改用簡化輪廓: {e}")
        _TAIWAN_PATH = _MplPath(pts)
    return _TAIWAN_PATH


def taiwan_landfall_stats(tracks: list, init_time, n_total: int | None = None) -> dict:
    """路徑中心進入臺灣本島的成員比例與首次登陸時間中位數（格式同 city_strike_stats）。"""
    poly = _taiwan_path()
    first = []
    for x, y, h in tracks:
        xs, ys, hs = _densify_track(np.asarray(x, dtype=float) % 360.0, y, h)
        if xs.size == 0:
            continue
        inside = poly.contains_points(np.column_stack([xs, ys]))
        if inside.any():
            first.append(float(hs[np.argmax(inside)]))
    p = len(first) * 100.0 / max(n_total or len(tracks), 1)
    eta = None
    if first:
        eta = (pd.to_datetime(init_time) + pd.to_timedelta(float(np.median(first)), unit='h')
               ).strftime('%Y-%m-%dT%H:%MZ')
    return {'p': round(p, 1), 'eta': eta}


# 臺灣各縣市代表點（縣市政府所在地附近），北到南、再離島；鍵與網頁字典 tw.* 一致
TAIWAN_COUNTIES = [
    ('keelung', 25.13, 121.74), ('taipei', 25.05, 121.55), ('newtaipei', 25.01, 121.46), ('taoyuan', 24.99, 121.30),
    ('hsinchu', 24.80, 120.97), ('miaoli', 24.56, 120.82), ('taichung', 24.15, 120.67), ('changhua', 24.08, 120.54),
    ('nantou', 23.91, 120.69), ('yunlin', 23.71, 120.54), ('chiayi', 23.48, 120.45), ('tainan', 23.00, 120.21),
    ('kaohsiung', 22.63, 120.30), ('pingtung', 22.67, 120.49), ('yilan', 24.76, 121.75), ('hualien', 23.98, 121.60),
    ('taitung', 22.76, 121.14), ('penghu', 23.57, 119.58), ('kinmen', 24.44, 118.32), ('lienchiang', 26.16, 119.95),
]


def county_window_stats(tracks: list, init_time, n_total: int | None = None) -> dict:
    """各縣市：中心經過 STRIKE_RADIUS_DEG 內的成員比例，以及這些成員「第一次進入」與「最後離開」
    時間的中位數（＝中心在附近的時間窗）。回傳 {key: {'p': %, 'start': iso|None, 'end': iso|None}}。"""
    init = pd.to_datetime(init_time)
    dense = [_densify_track(x, y, h) for x, y, h in tracks]
    out = {}
    for key, clat, clon in TAIWAN_COUNTIES:
        first, last = [], []
        for xs, ys, hs in dense:
            if xs.size == 0:
                continue
            dx = (xs - clon + 180.0) % 360.0 - 180.0
            hit = np.hypot(dx, ys - clat) <= STRIKE_RADIUS_DEG
            if hit.any():
                idx = np.flatnonzero(hit)
                first.append(float(hs[idx[0]]))
                last.append(float(hs[idx[-1]]))
        n = max(n_total or len(tracks), 1)
        iso = lambda h: (init + pd.to_timedelta(h, unit='h')).strftime('%Y-%m-%dT%H:%MZ')
        out[key] = {'p': round(len(first) * 100.0 / n, 1),
                    'start': iso(float(np.median(first))) if first else None,
                    'end': iso(float(np.median(last))) if last else None}
    out['_init_iso'] = init.strftime('%Y-%m-%dT%H:%MZ')
    return out


def city_strike_stats(tracks: list, init_time, n_total: int | None = None) -> dict:
    """各城市的侵襲機率與預估影響時間。

    tracks 為 [(lons, lats, lead_hours), ...]。侵襲的定義與侵襲機率圖相同（路徑通過
    城市 STRIKE_RADIUS_DEG 內）；影響時間取各侵襲成員「第一次進入範圍」時間的中位數。
    n_total 為分母（預設 len(tracks)）；大系集裡沒有這顆颱風的成員也要算進去。
    回傳 {key: {'p': 百分比, 'eta': 'YYYY-MM-DDTHH:MMZ' 或 None}}。
    """
    init = pd.to_datetime(init_time)
    dense = [_densify_track(x, y, h) for x, y, h in tracks]
    # 第一列放「登陸臺灣」（網頁依 dict 順序排列）
    out = {'tw_landfall': taiwan_landfall_stats(tracks, init_time, n_total=n_total)}
    for key, clat, clon, _ in STRIKE_CITIES:
        first = []
        for xs, ys, hs in dense:
            if xs.size == 0:
                continue
            # 經度差折回 ±180，跨換日線或 0–360／±180 混用都算得對
            dx = (xs - clon + 180.0) % 360.0 - 180.0
            hit = np.hypot(dx, ys - clat) <= STRIKE_RADIUS_DEG
            if hit.any():
                first.append(float(hs[np.argmax(hit)]))
        p = len(first) * 100.0 / max(n_total or len(tracks), 1)
        eta = None
        if first:
            eta = (init + pd.to_timedelta(float(np.median(first)), unit='h')).strftime('%Y-%m-%dT%H:%MZ')
        out[key] = {'p': round(p, 1), 'eta': eta}
    # 預報長度：IFS 06Z／18Z 只跑 144 h，颱風還沒到就結束時 <1% 不代表「不會來」，
    # 網頁在表頭標出來
    hs = [float(np.nanmax(h)) for _, _, h in tracks if len(h)]
    out['_max_h'] = int(round(max(hs))) if hs else None
    out['_init'] = init.strftime('%m/%d %HZ')   # 表頭顯示起報時間，各模式不一定同一期
    out['_init_iso'] = pd.Timestamp(init).strftime('%Y-%m-%dT%H:%MZ')   # 給網頁的時區切換用
    return out


def _member_tracks(df: pd.DataFrame, init_time=None) -> list:
    """paired 系集 DataFrame → [(lons, lats), ...]，每個成員一條、依時間排序。

    給 init_time 時多回傳預報時數：[(lons, lats, lead_hours), ...]。
    """
    out = []
    for _, g in df.sort_values('valid_time').groupby('sample'):
        if init_time is None:
            out.append((g['lon'].to_numpy(), g['lat'].to_numpy()))
        else:
            hrs = (pd.to_datetime(g['valid_time']) - pd.to_datetime(init_time)).dt.total_seconds() / 3600.0
            out.append((g['lon'].to_numpy(), g['lat'].to_numpy(), hrs.to_numpy()))
    return out


def load_large_ensemble_tracks(csv_path: str) -> tuple[dict, pd.Timestamp, int, dict]:
    """讀 1000 成員 cyclogenesis CSV，回傳 (路徑, init_time, 成員總數, 強度序列)。

    路徑為 {track_id: [(lons, lats, lead_hours), ...]}，強度序列為
    {track_id: [(hours, wind, mslp), ...]}（給強度羽狀圖）。

    已命名系統先用 _relink_lost_tracks 接回追蹤器跟丟後重新編號的路徑，與路徑聚類圖
    的成員認定一致。分母用全部成員數：沒有這顆颱風的成員就是「沒侵襲」。
    """
    df = pd.read_csv(csv_path, comment='#').dropna(subset=['lat', 'lon', 'lead_time_hours'])
    df['track_id'] = df['track_id'].astype(str)
    df['lon360'] = df['lon'] % 360.0
    df = df.sort_values(['track_id', 'sample', 'lead_time_hours'])
    named = [t for t in df['track_id'].unique() if not t.isdigit()]
    _relink_lost_tracks(df, named)
    df = df.sort_values(['track_id', 'sample', 'lead_time_hours'])
    named_df = _cut_extratropical(df[df['track_id'].isin(named)], ['track_id', 'sample'], 'lead_time_hours')
    out = {tid: [(t['lon360'].to_numpy(), t['lat'].to_numpy(), t['lead_time_hours'].to_numpy())
                 for _, t in g.groupby('sample')]
           for tid, g in named_df.groupby('track_id')}
    d = named_df.rename(columns={'maximum_sustained_wind_speed_knots': 'wind',
                                 'lead_time_hours': '_h'})
    series = {tid: _member_series([t for _, t in g.groupby('sample')])
              for tid, g in d.groupby('track_id')}
    return out, pd.to_datetime(df['init_time'].iloc[0], utc=True), int(df['sample'].nunique()), series


# ── 強度羽狀圖 ───────────────────────────────────────────────────────────
RI_KT = 30.0          # 快速增強門檻：24 h 內增強 ≥ 30 kt（JTWC／NHC 常用定義）
RI_WINDOW_H = 24.0
PLUME_MEMBER_COLOR = '#5B7A99'
PLUME_BAND_COLOR = '#3B6DB3'
# 強度區間（kt）：與 ss_category 的門檻一致，畫成背景色帶
INTENSITY_BANDS = [('TD', 0, 35), ('TS', 35, 64), ('Cat1', 64, 83), ('Cat2', 83, 96),
                   ('Cat3', 96, 113), ('Cat4', 113, 137), ('Cat5', 137, 200)]


def _member_series(groups: list) -> list:
    """[(hours, wind, mslp), ...]：每個成員一組 numpy 陣列（mslp 可能全為 NaN）。"""
    out = []
    for g in groups:
        h = g['_h'].to_numpy(dtype=float)
        w = (g['wind'] if 'wind' in g.columns else pd.Series(np.nan, index=g.index)).to_numpy(dtype=float)
        p = (g['minimum_sea_level_pressure_hpa'] if 'minimum_sea_level_pressure_hpa' in g.columns
             else pd.Series(np.nan, index=g.index)).to_numpy(dtype=float)
        out.append((h, w, p))
    return out


def rapid_intensification_prob(series: list, n_total: int | None = None) -> float | None:
    """成員中「任一 24 h 內增強 ≥ RI_KT」的比例（%）；沒有風速資料時回 None。"""
    n_ri, n_valid = 0, 0
    for h, w, _ in series:
        ok = ~np.isnan(w)
        h, w = h[ok], w[ok]
        if h.size < 2:
            continue
        n_valid += 1
        grid = np.arange(h[0], h[-1] + 1e-6, 6.0)
        wi = np.interp(grid, h, w)
        k = int(round(RI_WINDOW_H / 6.0))
        if wi.size > k and np.max(wi[k:] - wi[:-k]) >= RI_KT:
            n_ri += 1
    if n_valid == 0:
        return None
    return n_ri * 100.0 / max(n_total or len(series), 1)


def _plume_panel(ax, series, idx, init, n_members, ylabel, alpha):
    """畫一個羽狀圖面板（idx=1 風速、2 氣壓）；回傳是否有資料。"""
    has = False
    grid = None
    for s_ in series:
        h, v = s_[0], s_[idx]
        ok = ~np.isnan(v)
        if ok.sum() < 2:
            continue
        has = True
        t = init + pd.to_timedelta(h[ok], unit='h')
        ax.plot(t, v[ok], color=PLUME_MEMBER_COLOR, lw=0.6, alpha=alpha, zorder=2)
        grid = h[ok][-1] if grid is None else max(grid, h[ok][-1])
    if not has:
        return False
    # 百分位只在還有足夠成員存活的時段計算，免得尾端剩幾條時亂跳
    hh = np.arange(0, grid + 1e-6, 6.0)
    vals = np.full((len(series), hh.size), np.nan)
    for i, s_ in enumerate(series):
        h, v = s_[0], s_[idx]
        ok = ~np.isnan(v)
        if ok.sum() < 2:
            continue
        inside = (hh >= h[ok][0]) & (hh <= h[ok][-1])
        vals[i, inside] = np.interp(hh[inside], h[ok], v[ok])
    alive = np.sum(~np.isnan(vals), axis=0)
    keep = alive >= max(5, 0.2 * n_members)
    if keep.any():
        with np.errstate(all='ignore'):
            p10 = np.nanpercentile(vals[:, keep], 10, axis=0)
            p50 = np.nanpercentile(vals[:, keep], 50, axis=0)
            p90 = np.nanpercentile(vals[:, keep], 90, axis=0)
        t = init + pd.to_timedelta(hh[keep], unit='h')
        ax.fill_between(t, p10, p90, color=PLUME_BAND_COLOR, alpha=0.22, lw=0, zorder=3)
        ax.plot(t, p50, color=MEAN_COLOR, lw=2.4, zorder=4)
    ax.set_ylabel(ylabel, color=TEXT_MUTED, fontsize=9)
    ax.grid(True, color=BASEMAP['grid'], lw=0.5, ls=(0, (2, 3)))
    ax.tick_params(colors=TEXT_MUTED, labelsize=8)
    for sp in ax.spines.values():
        sp.set_edgecolor(BOX_EDGE)
    return True


def plot_intensity_plume(series: list, init_time, track_id: str, save_path: str,
                         model_name: str, n_members: int | None = None,
                         det: tuple | None = None, det_name: str | None = None
                         ) -> tuple[str | None, float | None]:
    """強度羽狀圖（上：最大風速、下：中心氣壓）。回傳 (存檔路徑, RI 機率%)。

    det = (hours, wind, mslp) 時另疊一條決定報（琥珀色），RI 機率仍只算系集成員。
    """
    import matplotlib.dates as mdates  # type: ignore
    if not series:
        return None, None
    n = n_members or len(series)
    init = pd.to_datetime(init_time)
    alpha = float(np.clip(12.0 / max(len(series), 1), 0.04, 0.35))
    fig, (ax_w, ax_p) = plt.subplots(2, 1, figsize=(10, 7.2), sharex=True,
                                     gridspec_kw={'height_ratios': [2.2, 1]}, facecolor='white')
    if not _plume_panel(ax_w, series, 1, init, n, '最大風速 Max wind (kt)', alpha):
        plt.close(fig)
        return None, None
    ymax = ax_w.get_ylim()[1]
    # 決定報可能比所有成員都強（實測 AIGFS 決定報 >100 kt、成員最高 75 kt），
    # 上限要把它算進去，否則線會衝出圖框
    if det is not None and np.isfinite(det[1]).any():
        ymax = max(ymax, float(np.nanmax(det[1])) * 1.15)   # 多留一截給右上角的圖例
    for cat, lo, hi in INTENSITY_BANDS:
        if lo >= ymax:
            break
        ax_w.axhspan(lo, hi, color=COLOR_MAP[cat], alpha=0.09, lw=0, zorder=1)
        ax_w.text(1.005, (lo + min(hi, ymax)) / 2, cat, transform=ax_w.get_yaxis_transform(),
                  ha='left', va='center', fontsize=7.5, color=COLOR_MAP[cat], fontweight='bold')
    ax_w.set_ylim(0, ymax)
    has_p = _plume_panel(ax_p, series, 2, init, n, '最低氣壓 Min. pressure (hPa)', alpha)
    if not has_p:
        ax_p.text(0.5, 0.5, '沒有氣壓資料 No pressure data', transform=ax_p.transAxes, ha='center',
                  va='center', color=TEXT_MUTED, fontsize=9)

    has_det = det is not None and np.isfinite(det[1]).sum() >= 2
    if has_det:
        for ax_, v in ((ax_w, det[1]), (ax_p, det[2])):
            ok = np.isfinite(v)
            if ok.sum() >= 2:
                ax_.plot(init + pd.to_timedelta(det[0][ok], unit='h'), v[ok], color='white',
                         lw=4.2, alpha=0.9, zorder=4.9)
                ax_.plot(init + pd.to_timedelta(det[0][ok], unit='h'), v[ok], color=DET_COLOR,
                         lw=2.2, zorder=5)
        p = det[2][np.isfinite(det[2])]
        if has_p and p.size:
            lo, hi = ax_p.get_ylim()
            ax_p.set_ylim(min(lo, float(p.min()) - 3), max(hi, float(p.max()) + 3))
    ri = rapid_intensification_prob(series, n_total=n)
    peaks = np.array([np.nanmax(w) for _, w, _ in series if np.isfinite(w).any()])
    info = []
    if ri is not None:
        info.append(f"快速增強機率 RI (≥{RI_KT:.0f} kt / {RI_WINDOW_H:.0f} h): {ri:.0f}%")
    if peaks.size:
        info.append(f"巔峰風速中位數 Median peak {np.median(peaks):.0f} kt "
                    f"(10–90%: {np.percentile(peaks, 10):.0f}–{np.percentile(peaks, 90):.0f})")
    if info:
        # 放在標題列右側（軸框外）：不擋到峰值附近的成員線
        ax_w.text(1, 1.015, '\n'.join(info), transform=ax_w.transAxes, ha='right', va='bottom',
                  multialignment='right', fontsize=9, color=TEXT_DARK, linespacing=1.45)
    handles = [mlines.Line2D([], [], color=PLUME_MEMBER_COLOR, lw=1, alpha=0.6),
               mlines.Line2D([], [], color=MEAN_COLOR, lw=2.4),
               mpatches.Patch(color=PLUME_BAND_COLOR, alpha=0.22)]
    labels = ['成員 Members', '中位數 Median', '10–90%']
    if has_det:
        handles.append(mlines.Line2D([], [], color=DET_COLOR, lw=2.2))
        labels.append(det_name or '決定報 Deterministic')
    leg = ax_w.legend(handles, labels, loc='upper right',
                      fontsize=8, ncol=len(labels), handlelength=1.4, columnspacing=1.0, **LEGEND_KW)
    _style_legend(leg)

    ax_p.xaxis.set_major_locator(mdates.DayLocator(interval=1 if len(series) else 1))
    ax_p.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d'))
    days = (ax_p.get_xlim()[1] - ax_p.get_xlim()[0])
    if days > 9:
        ax_p.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    ax_p.set_xlabel('日期 Valid date (UTC)', color=TEXT_MUTED, fontsize=9)

    init_str = init.strftime('%Y-%m-%d %H:%M UTC')
    ax_w.set_title(f"{model_name}  ·  {track_id}  強度預報 Intensity Forecast", loc='left',
                   fontsize=15, fontweight='bold', color=TEXT_DARK, pad=24)
    ax_w.text(0, 1.015, f"起報 Init {init_str}  ·  {n} 個成員 members", transform=ax_w.transAxes,
              ha='left', va='bottom', fontsize=9.5, color=TEXT_MUTED)
    ax_p.text(0.995, 0.03, 'By Pillar', transform=ax_p.transAxes, ha='right', va='bottom',
              fontsize=7, style='italic', color=TEXT_MUTED, zorder=10)
    fig.tight_layout(pad=0.6)
    plt.savefig(save_path, dpi=200, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    print(f"[PLUME] 已儲存強度羽狀圖：{save_path}")
    return save_path, ri


def paired_member_series(df: pd.DataFrame, init_time) -> list:
    """paired 系集 DataFrame → 強度羽狀圖用的 [(hours, wind, mslp), ...]。"""
    d = df.copy()
    d['_h'] = (pd.to_datetime(d['valid_time']) - pd.to_datetime(init_time)).dt.total_seconds() / 3600.0
    return _member_series([g.sort_values('_h') for _, g in d.groupby('sample')])


# ── 預報趨勢（從第一報到最新一報）──────────────────────────────────────
# 這顆颱風所有期數的系集平均路徑疊在一起，看預報一路往哪邊修正。來源合併兩處：
# 下載目錄（只留最近 KEEP_CYCLES 期）與路徑校驗存檔（每期一份、留 VERIF_KEEP_DAYS 天），
# 後者讓颱風壽命超過三天時也能畫到第一報。舊 → 新由淺灰漸深到深海軍藍。
TREND_CMAP_COLORS = ['#7EC4E8', '#4A8FD6', '#5B5BC2', '#3B2F8F']   # 天藍 → 紫藍；最新一報另用深海軍藍
TREND_DET_COLORS = ['#F4C46A', '#E8963A', '#D0622A', '#9C3B12']   # 決定報：金黃 → 赭紅


def _ens_name(cfg: dict) -> str:
    """只有系集的產品用的名稱（AIFS-ENS／ECMWF-ENS）；WN 系列與 GENC 就是 display。"""
    return cfg.get('ens_name') or cfg['display']


def load_trend_means(cfg: dict, cycle, track_id: str, det: bool = False) -> list:
    """這顆颱風在此模式下所有期數的系集平均（det=True 為決定報）：[(init_time, df), ...]，舊 → 新。"""
    src_dir = cfg.get("det_dir") if det else cfg["mean_dir"]
    suffix = "deterministic" if det else "paired"
    if det and not (src_dir and cfg.get("det_name")):
        return []
    found = {}
    # ① 路徑校驗存檔：lead_h → valid_time
    name = cfg['det_name'] if det else _ens_name(cfg)
    slugs = [str(n).replace(' ', '~') for n in
             [name] + [old for old, new in VERIF_LEGACY_NAMES.items() if new == name]]
    fdir = os.path.join(VERIF_DIR, 'fcst')
    if os.path.isdir(fdir):
        for fname in os.listdir(fdir):
            m = re.match(rf"(?:{'|'.join(map(re.escape, slugs))})_{re.escape(track_id)}_(\d{{10}})\.csv$", fname)
            if not m:
                continue
            it = pd.Timestamp(datetime.strptime(m.group(1), '%Y%m%d%H'), tz='UTC')
            try:
                # 只看位置欄：存檔另有 wind 欄，風速缺值的點不能連位置一起丟掉
                f = pd.read_csv(os.path.join(fdir, fname)).dropna(subset=['lead_h', 'lat', 'lon'])
            except Exception:
                continue
            f = _cut_extratropical(f, [], 'lead_h')
            if f.empty:
                continue
            found[it] = pd.DataFrame({'valid_time': it + pd.to_timedelta(f['lead_h'], unit='h'),
                                      'lat': f['lat'], 'lon': f['lon']})
    # ② 下載目錄（含本期；同一期以下載檔為準，資料較完整）
    name_re = re.compile(rf"^{re.escape(cfg['local_prefix'])}_\d{{4}}_\d{{2}}_\d{{2}}T\d{{2}}_00_{suffix}\.csv$")
    for name in sorted(os.listdir(src_dir)) if os.path.isdir(src_dir) else []:
        if not name_re.match(name):
            continue
        try:
            mdf, it = load_forecast_dataframe(os.path.join(src_dir, name), track_id)
        except Exception:
            continue    # 該期沒有這顆颱風（還沒生成或已消散）
        if not mdf.empty and it is not None:
            found[pd.to_datetime(it)] = mdf
    cyc = pd.Timestamp(cycle).tz_convert('UTC') if pd.Timestamp(cycle).tzinfo else pd.Timestamp(cycle, tz='UTC')
    return [(it, found[it]) for it in sorted(found) if it <= cyc]


def plot_track_trend(entries: list, track_id: str, save_path: str, model_name: str,
                     colors: list = TREND_CMAP_COLORS, latest_color: str = MEAN_COLOR,
                     track_kind: str = '系集平均 Ensemble mean') -> str | None:
    """所有期數的路徑疊圖（系集平均或決定報）；少於兩期時不畫（回 None）。"""
    import matplotlib.dates as mdates  # type: ignore
    from matplotlib.colors import LinearSegmentedColormap, Normalize  # type: ignore
    if len(entries) < 2:
        return None
    all_lons = np.concatenate([e[1]['lon'].to_numpy() for e in entries])
    all_lats = np.concatenate([e[1]['lat'].to_numpy() for e in entries])
    extent, use_360 = _auto_extent(all_lats, all_lons, pad_deg=3)
    extent = _fit_extent_to_aspect(extent, FIG_AR, use_360)
    if HAS_CARTOPY:
        fig = plt.figure(figsize=(10, 7.6), facecolor='white')
        proj = ccrs.PlateCarree(central_longitude=180) if use_360 else ccrs.PlateCarree()
        ax = plt.axes(projection=proj)
        _setup_basemap(ax, extent)
        kw = dict(transform=ccrs.PlateCarree())
    else:
        fig = plt.figure(figsize=(FIG_W, FIG_H), dpi=FIG_DPI, facecolor='white')
        ax = fig.add_subplot(111)
        _setup_plain_axes(ax, extent)
        kw = {}

    cmap = LinearSegmentedColormap.from_list('trend', colors)
    tnum = [mdates.date2num(pd.to_datetime(it)) for it, _ in entries]
    norm = Normalize(tnum[0], tnum[-1])
    for k, ((it, mdf), tn) in enumerate(zip(entries, tnum)):
        mdf = mdf.sort_values('valid_time')
        lons = _normalize_lon_values(mdf['lon'].to_numpy(), use_360=use_360)
        lats = mdf['lat'].to_numpy()
        newest = k == len(entries) - 1
        color = latest_color if newest else cmap(norm(tn))
        for seg_lon, seg_lat in _split_track_segments(lons, lats):
            if newest:
                ax.plot(seg_lon, seg_lat, color='white', lw=4.4, alpha=0.7,
                        solid_capstyle='round', zorder=2.2, **kw)
            ax.plot(seg_lon, seg_lat, color=color, lw=2.6 if newest else 1.6,
                    alpha=1.0, solid_capstyle='round',
                    zorder=2.3 if newest else 2.1, **kw)
        if newest:
            pts = get_24h_markers(mdf, it)
            if not pts.empty:
                ax.scatter(_normalize_lon_values(pts['lon'].to_numpy(), use_360=use_360), pts['lat'],
                           marker='o', s=34, facecolors='white', edgecolors=latest_color,
                           linewidths=1.4, zorder=5, **kw)

    first_s = pd.to_datetime(entries[0][0]).strftime('%m/%d %HZ')
    last_s = pd.to_datetime(entries[-1][0]).strftime('%m/%d %HZ')
    handles = [mlines.Line2D([], [], color=latest_color, lw=2.6, marker='o', ms=5,
                             markerfacecolor='white', markeredgecolor=latest_color),
               mlines.Line2D([], [], color=cmap(0.5), lw=1.6)]
    leg = ax.legend(handles, [f'最新一期 Latest  {last_s}', f'之前各期 Earlier runs（{first_s} 起）'],
                    loc='upper left', fontsize=9, borderpad=0.7, labelspacing=0.42,
                    handlelength=2.0, **LEGEND_KW)
    _style_legend(leg)

    sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
    cb = fig.colorbar(sm, ax=ax, orientation='horizontal', pad=0.06, fraction=0.04,
                      aspect=45, shrink=0.8)
    # 刻度只標真的有資料的起報時間：期數多時等距挑（最多約 8 個，頭尾一定標），
    # 每一期另畫小刻度。最後兩個標籤太近時拿掉倒數第二個，免得字疊在一起
    step = max(1, int(np.ceil((len(tnum) - 1) / 7)))
    idx = list(range(0, len(tnum), step))
    if idx[-1] != len(tnum) - 1:
        if len(idx) > 1:
            idx.pop()
        idx.append(len(tnum) - 1)
    cb.set_ticks([tnum[i] for i in idx])
    cb.ax.xaxis.set_ticks(tnum, minor=True)
    cb.ax.xaxis.set_major_formatter(mdates.DateFormatter('%m/%d %HZ'))
    cb.set_label('起報時間（舊 → 新）Init time (older → newer)', color=TEXT_MUTED, fontsize=9)
    cb.ax.tick_params(labelsize=8, colors=TEXT_DARK)
    cb.outline.set_edgecolor(BOX_EDGE)

    ax.set_title(f"{model_name}  ·  {track_id}  路徑趨勢 Track Trend", loc='left',
                 fontsize=15, fontweight='bold', color=TEXT_DARK, pad=24)
    ax.text(0, 1.012, f"{track_kind}  ·  共 {len(entries)} 期 runs  ·  {first_s} → {last_s}  ·  "
            "空心點＝每 24 小時 dots = 24 h", transform=ax.transAxes,
            ha='left', va='bottom', fontsize=9.5, color=TEXT_MUTED)
    _watermark(ax, side='right')
    plt.savefig(save_path, dpi=200, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    print(f"[TREND] 已儲存趨勢圖：{save_path}（{len(entries)} 期）")
    return save_path


# ── 路徑校驗（模式成績單）──────────────────────────────────────────────
# 每輪把各模式系集平均與 JTWC 警報位置（當作實況）存成小 CSV（JTWC 官方預報不比），
# 預報時間到了再比對路徑誤差。放在 docs/ 底下，雲端 commit docs/ 時一併保存。
VERIF_DIR = os.path.join(OUTPUT_DIR, 'verification')
VERIF_LEADS = [24, 48, 72, 96, 120]
VERIF_MATCH_H = 1.5       # 實況時間與預報時間最多差多少小時算對得上
VERIF_KEEP_DAYS = 90
# 改名前存下的校驗檔用舊顯示名稱；讀回時對應到新名稱，成績與趨勢才不會斷成兩段
VERIF_LEGACY_NAMES = {'AIFS': 'AIFS-ENS', 'ECMWF': 'ECMWF-ENS'}
# 官方預報（JTWC／JMA／CWA）也存進校驗檔，但只列在「全部」樣本：它們的存檔比模式晚開始、
# 時距也不同，放進同質樣本會把模式的期數整批擋掉
OFFICIAL_AGENCIES = ('JTWC', 'JMA', 'CWA')


def _jtwc_warning_time(jtwc: dict, now: datetime | None = None) -> pd.Timestamp | None:
    """JTWC 'DDHHMM Z' → 完整 UTC 時間；月份取不晚於現在、最接近的那個月。"""
    m = re.match(r"(\d{2})(\d{2})(\d{2})", str(jtwc.get('update_time', '')))
    if not m:
        return None
    day, hh, mm = (int(x) for x in m.groups())
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    for back in range(0, 2):
        y, mo = now.year, now.month - back
        if mo < 1:
            y, mo = y - 1, 12
        try:
            t = pd.Timestamp(year=y, month=mo, day=day, hour=hh, minute=mm, tz='UTC')
        except ValueError:
            continue
        if t <= now + pd.Timedelta(hours=6):
            return t
    return None


def _parse_latlon(txt: str) -> float | None:
    m = re.match(r"([0-9.]+)°?([NSEW])", str(txt))
    if not m:
        return None
    v = float(m.group(1))
    return -v if m.group(2) in 'SW' else v


def _verif_frame(lead_h, lat, lon, wind=None) -> pd.DataFrame:
    """校驗存檔的欄位：lead_h, lat, lon, wind（kt；沒有風速時整欄空白）。"""
    out = pd.DataFrame({'lead_h': np.round(np.asarray(lead_h, dtype=float), 2),
                        'lat': np.round(np.asarray(lat, dtype=float), 3),
                        'lon': np.round(np.asarray(lon, dtype=float), 3)})
    w = np.full(len(out), np.nan) if wind is None else np.asarray(wind, dtype=float)
    out['wind'] = np.round(w, 1)
    return out


def _save_verif_fcst(path: str, new: pd.DataFrame) -> None:
    """寫一期預報的校驗檔。已存在就不覆寫（同一期只留第一份），只有一個例外：
    舊檔是加入強度校驗前存的、沒有 wind 欄，而這次有風速時，用預報時數把風速補進去，
    位置照舊。"""
    if not os.path.exists(path):
        new.to_csv(path, index=False)
        return
    try:
        old = pd.read_csv(path)
    except Exception:
        return
    if 'wind' in old.columns or new['wind'].isna().all():
        return
    w = new.dropna(subset=['lead_h', 'wind']).sort_values('lead_h')
    old['wind'] = np.round(np.interp(old['lead_h'], w['lead_h'], w['wind'],
                                     left=np.nan, right=np.nan), 1)
    old.to_csv(path, index=False)


def _df_verif_frame(df: pd.DataFrame, init) -> pd.DataFrame:
    lead = (pd.to_datetime(df['valid_time']) - pd.to_datetime(init)).dt.total_seconds() / 3600.0
    return _verif_frame(lead, df['lat'], df['lon'], df['wind'] if 'wind' in df.columns else None)


def archive_verification(storms: list) -> None:
    """存本輪的預報與 JTWC 實況；已存在的檔案不覆寫（同一期只留第一份，見 _save_verif_fcst）。"""
    fdir, odir = os.path.join(VERIF_DIR, 'fcst'), os.path.join(VERIF_DIR, 'obs')
    os.makedirs(fdir, exist_ok=True)
    os.makedirs(odir, exist_ok=True)
    seen_jtwc = set()
    for s in storms:
        tid, mdf, it = s['track_id'], s.get('mean_df'), s.get('init_time')
        model = s.get('ens_name') or s.get('model')     # 存的是系集平均
        if mdf is not None and not mdf.empty and it is not None:
            slug = str(model).replace(' ', '~')   # 檔名不放空格
            p = os.path.join(fdir, f"{slug}_{tid}_{pd.to_datetime(it):%Y%m%d%H}.csv")
            _save_verif_fcst(p, _df_verif_frame(mdf, it))
        # 決定報可能比系集新一期，存檔與時距都照它自己的起報時間
        ddf, dname, dit = s.get('det_df'), s.get('det_name'), s.get('det_init_time') or it
        if ddf is not None and not ddf.empty and dname and dit is not None:
            p = os.path.join(fdir, f"{str(dname).replace(' ', '~')}_{tid}_{pd.to_datetime(dit):%Y%m%d%H}.csv")
            _save_verif_fcst(p, _df_verif_frame(ddf, dit))
        jt = (s.get('current_info') or {}).get('jtwc') or {}
        if not jt or tid in seen_jtwc:
            continue
        seen_jtwc.add(tid)
        wt = _jtwc_warning_time(jt)
        lat, lon = _parse_latlon(jt.get('latitude')), _parse_latlon(jt.get('longitude'))
        if wt is None or lat is None or lon is None:
            continue
        # 實況：同一時間只留一筆
        op = os.path.join(odir, f"{tid}.csv")
        obs = pd.read_csv(op) if os.path.exists(op) else pd.DataFrame(columns=['time', 'lat', 'lon', 'wind'])
        key = wt.strftime('%Y-%m-%dT%H:%MZ')
        if key not in set(obs['time'].astype(str)):
            obs.loc[len(obs)] = [key, lat, lon, jt.get('max_winds_kt')]
            obs.sort_values('time').to_csv(op, index=False)
    # 太舊的檔清掉，目錄不會無限長大
    cutoff = datetime.now(timezone.utc) - timedelta(days=VERIF_KEEP_DAYS)
    for d in (fdir, odir):
        for name in os.listdir(d):
            fp = os.path.join(d, name)
            try:
                if datetime.fromtimestamp(os.path.getmtime(fp), timezone.utc) < cutoff:
                    os.remove(fp)
            except OSError:
                pass


def archive_noaa_backfill(storms: list) -> None:
    """把 NOAA 補抓到的前幾期也存進校驗檔（已存在的不覆寫）。

    同質樣本要求「這顆颱風出現過的模式全到」，新加入的模式若只從加入那期開始存，
    之前每一期都會因為缺它而整期被踢出同質樣本（JTWC 當初就是這樣被拿掉的）。
    NOMADS 留兩天，補抓的那幾期存進來，缺口就只剩更早、NOMADS 已刪掉的期數。
    """
    fdir = os.path.join(VERIF_DIR, 'fcst')
    os.makedirs(fdir, exist_ok=True)
    tids = {s['track_id'] for s in storms}
    for cfg in MODEL_CONFIGS:
        if cfg.get("fetcher") != "noaa":
            continue
        for src_dir, suffix, name in ((cfg["mean_dir"], "paired", _ens_name(cfg)),
                                      (cfg.get("det_dir"), "deterministic", cfg.get("det_name"))):
            if not (src_dir and name and os.path.isdir(src_dir)):
                continue
            for fn in os.listdir(src_dir):
                if not (fn.startswith(f"{cfg['local_prefix']}_") and fn.endswith(f"_{suffix}.csv")):
                    continue
                init = _cycle_from_stamp(fn)
                if init is None:
                    continue
                try:
                    df = pd.read_csv(os.path.join(src_dir, fn), comment='#')
                except Exception:
                    continue
                for tid in tids & set(df['track_id'].astype(str)):
                    p = os.path.join(fdir, f"{str(name).replace(' ', '~')}_{tid}_{init:%Y%m%d%H}.csv")
                    g = df[df['track_id'].astype(str) == tid].sort_values('lead_time_hours')
                    _save_verif_fcst(p, _verif_frame(
                        g['lead_time_hours'].astype(float), g['lat'], g['lon'],
                        g.get('maximum_sustained_wind_speed_knots')))


def _verif_lacks_wind(path: str) -> bool:
    """校驗存檔存在、但是加入強度校驗前存的（表頭沒有 wind 欄）。"""
    try:
        with open(path, encoding='utf-8') as f:
            return 'wind' not in f.readline().strip().split(',')
    except OSError:
        return False


def backfill_verif_wind(storms: list) -> None:
    """替加入強度校驗前存的校驗檔補上風速。

    下載目錄還留著最近 KEEP_CYCLES 期的原始 CSV（含風速），同一期就用它補，
    強度校驗一上線就有約三天的資料可比，不必從零累積。更早的期數已無原始檔，維持沒有風速。
    """
    fdir = os.path.join(VERIF_DIR, 'fcst')
    if not os.path.isdir(fdir):
        return
    tids = {s['track_id'] for s in storms}
    for cfg in MODEL_CONFIGS:
        for src_dir, suffix, name in ((cfg["mean_dir"], "paired", _ens_name(cfg)),
                                      (cfg.get("det_dir"), "deterministic", cfg.get("det_name"))):
            if not (src_dir and name and os.path.isdir(src_dir)):
                continue
            slug = str(name).replace(' ', '~')
            for fn in sorted(os.listdir(src_dir)):
                if not (fn.startswith(f"{cfg['local_prefix']}_") and fn.endswith(f"_{suffix}.csv")):
                    continue
                init = _cycle_from_stamp(fn)
                if init is None:
                    continue
                paths = {tid: os.path.join(fdir, f"{slug}_{tid}_{init:%Y%m%d%H}.csv") for tid in tids}
                todo = [tid for tid, p in paths.items() if _verif_lacks_wind(p)]
                if not todo:
                    continue
                try:
                    df = pd.read_csv(os.path.join(src_dir, fn), comment='#')
                except Exception:
                    continue
                if 'maximum_sustained_wind_speed_knots' not in df.columns:
                    continue
                for tid in todo:
                    g = df[df['track_id'].astype(str) == tid].copy()
                    if g.empty:
                        continue
                    vt = pd.to_datetime(g['valid_time'], errors='coerce', utc=True)
                    lead = (vt - pd.Timestamp(init)).dt.total_seconds() / 3600.0
                    _save_verif_fcst(paths[tid], _verif_frame(
                        lead, g['lat'], g['lon'], g['maximum_sustained_wind_speed_knots']))


# 沿路徑／跨路徑誤差要知道颱風「實際往哪走」：用前後兩筆實況算移動方向。
# 前後各最多找 VERIF_MOTION_MAX_H 小時；移動太慢（滯留、打轉）時方向不可靠，不算。
VERIF_MOTION_MAX_H = 12
VERIF_MOTION_MIN_KMH = 5.0
EARTH_R_KM = 6371.0


def _local_xy(lat0, lon0, lat, lon):
    """以 (lat0, lon0) 為原點的局地平面座標（km，x 向東、y 向北）。"""
    dlon = (np.asarray(lon, dtype=float) - lon0 + 180.0) % 360.0 - 180.0
    x = EARTH_R_KM * np.radians(dlon) * np.cos(np.radians(lat0))
    y = EARTH_R_KM * np.radians(np.asarray(lat, dtype=float) - lat0)
    return x, y


def _obs_motion(o: pd.DataFrame, i) -> tuple[float, float] | None:
    """第 i 筆實況的移動方向單位向量 (東, 北)；優先用前後各一筆的中央差分。"""
    t = o.at[i, 't']
    win = pd.Timedelta(hours=VERIF_MOTION_MAX_H)
    prev = o[(o['t'] < t) & (o['t'] >= t - win)]
    nxt = o[(o['t'] > t) & (o['t'] <= t + win)]
    a = prev.iloc[-1] if not prev.empty else o.loc[i]
    b = nxt.iloc[0] if not nxt.empty else o.loc[i]
    hours = (b['t'] - a['t']).total_seconds() / 3600.0
    if hours <= 0:
        return None
    x, y = _local_xy(float(o.at[i, 'lat']), float(o.at[i, 'lon']),
                     [a['lat'], b['lat']], [a['lon'], b['lon']])
    dx, dy = x[1] - x[0], y[1] - y[0]
    dist = float(np.hypot(dx, dy))
    if dist / hours < VERIF_MOTION_MIN_KMH:
        return None
    return dx / dist, dy / dist


def compute_scorecard() -> dict:
    """模式成績單：{範圍: 各指標的 {'all': {model: {lead: [...]}}, 'homog': {...}}}。

    範圍為 track_id、'_y2026'（該年編號的所有颱風）或 '_all'（歷年所有颱風合計）。'all' 用各模式全部校驗得到的預報；
    'homog' 是同質樣本：同一颱風、同一起報時間、同一預報時數上，這顆颱風有出現的
    模式全部都有預報才算進來。各模式碰到的情境相同，平均誤差才能直接比較。

    指標（每格的 list）：
      card['all'] / card['homog']   路徑誤差      [平均 km, n]
      card['at'][樣本]              沿路徑誤差    [平均 km（+ 跑太快、− 太慢）, n, 平均絕對值]
      card['ct'][樣本]              跨路徑誤差    [平均 km（+ 偏實際路徑右側、− 左側）, n, 平均絕對值]
      card['int'][樣本]             強度誤差      [平均絕對誤差 kt, n, 平均偏差 kt（+ 預報太強）]
    沿／跨路徑只在實況移動方向明確時才算（見 _obs_motion）；強度只算有存風速的預報。
    模式一律以 JTWC 警報位置為實況；官方預報（JTWC／JMA／CWA）各自以自己的定位為實況。
    """
    fdir, odir = os.path.join(VERIF_DIR, 'fcst'), os.path.join(VERIF_DIR, 'obs')
    if not os.path.isdir(fdir) or not os.path.isdir(odir):
        return {}
    obs, motion = {}, {}
    for name in os.listdir(odir):
        if name.endswith('.csv'):
            o = pd.read_csv(os.path.join(odir, name))
            o['t'] = pd.to_datetime(o['time'], utc=True)
            o = o.sort_values('t').reset_index(drop=True)
            obs[name[:-4]] = o
            motion[name[:-4]] = {i: _obs_motion(o, i) for i in o.index}
    # 官方預報各自以自己的定位校驗：JTWC 用 JTWC 警報（obs/），JMA／CWA 用自己每一報的 0 h 分析位置
    # （存在校驗檔的 lead_h = 0 那一列），強度也是各自的 10 分鐘平均風對自己的分析，不拿 JTWC 的 1 分鐘風比
    own: dict = {}
    for name in os.listdir(fdir):
        mo = re.match(r"(JMA|CWA)_((?:WP|CP|EP)\d{6})_(\d{10})\.csv$", name)
        if not mo:
            continue
        try:
            r0 = pd.read_csv(os.path.join(fdir, name))
        except Exception:
            continue
        r0 = r0[r0['lead_h'] == 0].dropna(subset=['lat', 'lon'])
        if r0.empty:
            continue
        r = r0.iloc[0]
        own.setdefault((mo.group(1), mo.group(2)), []).append(
            (pd.Timestamp(datetime.strptime(mo.group(3), '%Y%m%d%H'), tz='UTC'), float(r['lat']), float(r['lon']),
             float(r['wind']) if 'wind' in r0.columns and pd.notna(r['wind']) else np.nan))
    own_obs, own_motion = {}, {}
    for k, rows in own.items():
        o = (pd.DataFrame(rows, columns=['t', 'lat', 'lon', 'wind'])
             .sort_values('t').drop_duplicates('t').reset_index(drop=True))
        own_obs[k], own_motion[k] = o, {i: _obs_motion(o, i) for i in o.index}
    # (track_id, model, 起報 YYYYmmddHH, 預報時數, 路徑誤差 km, 沿路徑 km|None, 跨路徑 km|None, 強度誤差 kt|None)
    recs = []
    seen: set = set()
    for name in sorted(os.listdir(fdir)):
        m = re.match(r"(.+)_((?:WP|CP|EP)\d{6})_(\d{10})\.csv$", name)
        if not m or m.group(2) not in obs:
            continue
        model, tid = m.group(1).replace('~', ' '), m.group(2)
        model = VERIF_LEGACY_NAMES.get(model, model)
        # 改名那一期新舊名稱各存了一份，同一模式／颱風／期數只算一次
        if (model, tid, m.group(3)) in seen:
            continue
        seen.add((model, tid, m.group(3)))
        init = pd.Timestamp(datetime.strptime(m.group(3), '%Y%m%d%H'), tz='UTC')
        f = pd.read_csv(os.path.join(fdir, name)).dropna(subset=['lead_h', 'lat', 'lon'])
        if len(f) < 2:
            continue
        fw = (f.dropna(subset=['wind']) if 'wind' in f.columns else f.iloc[0:0])
        if model in ('JMA', 'CWA'):
            o, mot = own_obs.get((model, tid)), own_motion.get((model, tid), {})
            if o is None:
                continue
        else:
            o, mot = obs[tid], motion[tid]
        for lead in VERIF_LEADS:
            if lead > f['lead_h'].max():
                continue
            target = init + pd.Timedelta(hours=lead)
            dt = (o['t'] - target).abs()
            if dt.empty or dt.min() > pd.Timedelta(hours=VERIF_MATCH_H):
                continue
            i = dt.idxmin()
            ob = o.loc[i]
            flat = float(np.interp(lead, f['lead_h'], f['lat']))
            # 經度內插前先展開，跨換日線也不會內插到地球另一邊
            flon = float(np.interp(lead, f['lead_h'], np.unwrap(np.radians(f['lon'])) * 180 / np.pi))
            e = float(_haversine_km(ob['lat'], ob['lon'] % 360, flat, flon % 360))
            at = ct = None
            u = mot.get(i)
            if u is not None:
                x, y = _local_xy(float(ob['lat']), float(ob['lon']), flat, flon)
                x, y = float(x), float(y)
                at = x * u[0] + y * u[1]            # 投影到移動方向：+ 跑在實況前面
                ct = x * u[1] - y * u[0]            # 投影到右手法向：+ 偏右
            ie = None
            if (len(fw) >= 2 and fw['lead_h'].min() <= lead <= fw['lead_h'].max()
                    and pd.notna(ob.get('wind'))):
                ie = float(np.interp(lead, fw['lead_h'], fw['wind'])) - float(ob['wind'])
            recs.append((tid, model, m.group(3), lead, e, at, ct, ie))

    def _agg(rs, k):
        out: dict = {}
        for r in rs:
            out.setdefault(r[1], {}).setdefault(r[3], []).append(r[k])
        return out

    def _track(rs):
        return {mdl: {ld: [round(float(np.mean(v)), 0), len(v)] for ld, v in d.items()}
                for mdl, d in _agg(rs, 4).items()}

    def _signed(rs, k):
        return {mdl: {ld: [round(float(np.mean(v)), 0), len(v), round(float(np.mean(np.abs(v))), 0)]
                      for ld, v in d.items()}
                for mdl, d in _agg(rs, k).items()}

    def _intensity(rs):
        return {mdl: {ld: [round(float(np.mean(np.abs(v))), 1), len(v), round(float(np.mean(v)), 1)]
                      for ld, v in d.items()}
                for mdl, d in _agg(rs, 7).items()}

    def _homog(rs, official: bool = False):
        # 每顆颱風、每個時數各自要求「該颱風出現過的模式全到」：只在某些颱風才有的模式
        # （例如 GENC）不會把其他颱風的樣本整個擋掉。
        # 以前「模式第一期之前不算缺席」的例外（給 2026-10-16 才加入的 AIGFS／GFS）已經拿掉：
        # 它們後來補齊到存檔第一期 10/14 18Z，那條例外反而讓真的缺期的模式（Champi 的
        # AIGEFS／GEFS 沒有 10/14 18Z）被當成「還沒加入」，同質樣本各模式的 n 就不一樣了
        # 模式的同質樣本不含官方預報；official=True 時反過來只看官方預報（JTWC／JMA／CWA 彼此比，
        # 同一颱風、同一基準時間、同一時數三家都有才算）
        rs = [r for r in rs if (r[1] in OFFICIAL_AGENCIES) == official]
        present: dict = {}
        cases: dict = {}
        for r in rs:
            t, mdl, ini, ld = r[:4]
            present.setdefault((t, ld), set()).add(mdl)
            cases.setdefault((t, ini, ld), set()).add(mdl)
        if official:
            # 官方同質要求「這個範圍裡出現過的官方單位」全到，不是每顆颱風各自算：
            # 所有颱風合計時，只有 JTWC 發報的颱風不會讓 JTWC 多算幾筆，同一時數三家的 n 一樣
            lead_present: dict = {}
            for (t, ld), ms in present.items():
                lead_present.setdefault(ld, set()).update(ms)
            ok = {k for k, ms in cases.items() if ms >= lead_present[k[2]]}
        else:
            ok = {k for k, ms in cases.items() if ms >= present[(k[0], k[2])]}
        return [r for r in rs if (r[0], r[2], r[3]) in ok]

    # 轉向時間：實況由西行（經度遞減）轉為東行（經度遞增）且之後一直東行的第一個時刻；
    # 沒有先西後東的颱風沒有轉向，不拆
    def _recurve_time(o: pd.DataFrame):
        if len(o) < 4:
            return None
        lon = np.unwrap(np.radians(o['lon'].to_numpy() % 360)) * 180 / np.pi
        dl = np.diff(lon)
        west_seen = False
        for i, d in enumerate(dl):
            if d < -0.05:
                west_seen = True
            elif west_seen and d > 0.05 and np.all(dl[i:] > -0.05):
                return o['t'].iloc[i + 1]
        return None
    recurve = {tid: _recurve_time(o) for tid, o in obs.items()}

    def _phase(r):
        t = recurve.get(r[0])
        if t is None:
            return None
        valid = pd.Timestamp(datetime.strptime(r[2], '%Y%m%d%H'), tz='UTC') + pd.Timedelta(hours=r[3])
        return 'post' if valid >= t else 'pre'

    def _init_class(r):
        o = obs.get(r[0])
        if o is None or 'wind' not in o.columns:
            return None
        t0 = pd.Timestamp(datetime.strptime(r[2], '%Y%m%d%H'), tz='UTC')
        dt = (o['t'] - t0).abs()
        if dt.empty or dt.min() > pd.Timedelta(hours=VERIF_MATCH_H):
            return None
        w = o.loc[dt.idxmin(), 'wind']
        return None if pd.isna(w) else ('typhoon' if float(w) >= 64 else 'weak')

    card = {}
    years = sorted({r[0][-4:] for r in recs})      # WP312026 → 2026；跨年的颱風算在編號的那一年
    for scope in sorted({r[0] for r in recs}) + [f'_y{y}' for y in years] + (['_all'] if recs else []):
        rs = (recs if scope == '_all' else [r for r in recs if r[0][-4:] == scope[2:]] if scope.startswith('_y')
              else [r for r in recs if r[0] == scope])
        rx = [r for r in rs if r[5] is not None]
        ri = [r for r in rs if r[7] is not None]
        hx, hi = _homog(rx), _homog(ri)
        card[scope] = {'all': _track(rs), 'homog': _track(_homog(rs)),
                       'at': {'all': _signed(rx, 5), 'homog': _signed(hx, 5)},
                       'ct': {'all': _signed(rx, 6), 'homog': _signed(hx, 6)},
                       'int': {'all': _intensity(ri), 'homog': _intensity(hi)}}
        if scope.startswith('_'):
            # 分階段（多顆颱風合計）：轉向前／後、起報時已是颱風／還不是；各自算同質樣本
            card[scope]['phase'] = {
                key: _track(_homog([r for r in rs if fn(r) == key]))
                for key, fn in (('pre', _phase), ('post', _phase), ('weak', _init_class), ('typhoon', _init_class))}
            card[scope]['phase_n'] = {'recurved': sorted(t for t, v in recurve.items()
                                                         if v is not None and scope in ('_all', f'_y{t[-4:]}'))}
        # 官方預報彼此比的同質樣本（成績單的官方區與校驗表的官方列用）：至少兩家才有比的意義
        if len({r[1] for r in rs if r[1] in OFFICIAL_AGENCIES}) >= 2:
            ox = _homog(rx, True)
            card[scope]['off'] = {'track': _track(_homog(rs, True)), 'at': _signed(ox, 5), 'ct': _signed(ox, 6),
                                  'int': _intensity(_homog(ri, True))}
    return card


# ── 官方預報比較（JTWC／JMA／CWA）──────────────────────────────────────
# 三個單位的官方路徑疊在同一張圖（只畫路徑，不畫機率圓）；網頁另附各時數的位置與風速表。
# JTWC 用 1 分鐘平均風速，JMA 與 CWA 用 10 分鐘平均，同一個颱風 JTWC 的數字通常比較大。
OFFICIAL_COLORS = {'JTWC': '#DC2626', 'JMA': '#2563EB', 'CWA': '#059669'}
OFFICIAL_MATCH_KM = 300.0
OFFICIAL_TABLE_H = [0, 24, 48, 72, 96, 120]


def _storm_now(s: dict):
    """颱風目前位置：優先用 JTWC 公報，其次用系集平均第一點。"""
    jt = (s.get('current_info') or {}).get('jtwc') or {}
    la, lo = _parse_latlon(jt.get('latitude')), _parse_latlon(jt.get('longitude'))
    if la is not None and lo is not None:
        return la, lo
    mdf = s.get('mean_df')
    if mdf is not None and not mdf.empty:
        p = mdf.sort_values('valid_time').iloc[0]
        return float(p['lat']), float(p['lon'])
    return None


def _jtwc_official(s: dict) -> dict | None:
    jt = (s.get('current_info') or {}).get('jtwc') or {}
    la, lo = _parse_latlon(jt.get('latitude')), _parse_latlon(jt.get('longitude'))
    if la is None or lo is None:
        return None
    pts = [{'h': 0, 'lat': la, 'lon': lo, 'kt': jt.get('max_winds_kt'), 'hpa': jt.get('pressure_mb'), 'r70_km': None}]
    for la_, lo_, kt, tau in jt.get('forecast_track') or []:
        if tau > 0:
            pts.append({'h': int(tau), 'lat': la_, 'lon': lo_, 'kt': kt, 'hpa': None, 'r70_km': None})
    wt = _jtwc_warning_time(jt)
    return {'agency': 'JTWC', 'name': jt.get('name'), 'issue': wt.strftime('%Y-%m-%dT%H:%MZ') if wt is not None else None,
            'points': pts}


def _official_et_index(fc: dict) -> int | None:
    """官方預報第一個轉為溫帶的預報點索引；沒有回 None。

    JMA 在資料裡標明是溫帶低氣壓時（official.py 存成 'ext'）直接採用；其餘一律套用與模式相同的
    緯度規則（過 ET_CUTOFF_LAT，起點本來就在以北時改為起點以北 5 度）。"""
    pts = fc.get('points') or []
    if not pts:
        return None
    lim = max(ET_CUTOFF_LAT, abs(pts[0]['lat']) + 5)
    for i, p in enumerate(pts):
        if i and (p.get('ext') or abs(p['lat']) > lim):
            return i
    return None


def _mark_official_et(fcs: list) -> None:
    """每個預報點加上 'et'（之後已轉為溫帶）：地圖只畫到轉溫帶之前，表格標「溫帶氣旋」。"""
    for fc in fcs:
        k = _official_et_index(fc)
        for i, p in enumerate(fc.get('points') or []):
            p['et'] = k is not None and i >= k


def plot_official_map(tid: str, fcs: list, save_path: str) -> str | None:
    # 轉溫帶之後的點不畫（與模式路徑同一規則），地圖範圍只算畫出來的點，路徑與標籤才不會跑到框外
    cut = []
    for fc in fcs:
        k = _official_et_index(fc)
        pts = fc['points'][:k] if k is not None else fc['points']
        et_t = None
        if k is not None and fc.get('issue'):
            et_t = pd.Timestamp(fc['issue']).floor('h') + pd.Timedelta(hours=fc['points'][k]['h'])
        cut.append((fc, pts, et_t))
    lats = [p['lat'] for _, pts, _ in cut for p in pts]
    lons = [p['lon'] for _, pts, _ in cut for p in pts]
    if len(lats) < 2:
        return None
    extent, use_360 = _auto_extent(np.array(lats), np.array(lons), pad_deg=4)
    extent = _fit_extent_to_aspect(extent, FIG_AR, use_360)
    fig = plt.figure(figsize=(10, 7.6), facecolor='white')
    if HAS_CARTOPY:
        proj = ccrs.PlateCarree(central_longitude=180) if use_360 else ccrs.PlateCarree()
        ax = plt.axes(projection=proj)
        _setup_basemap(ax, extent)
        kw = dict(transform=ccrs.PlateCarree())
    else:
        ax = fig.add_subplot(111)
        _setup_plain_axes(ax, extent)
        kw = {}
    handles, labels = [], []
    # 各單位標籤放不同側（右上／左上／右下），路徑貼在一起時字才不會疊在一起
    label_pos = [(0.35, 0.25, 'left'), (-0.35, 0.25, 'right'), (0.35, -0.75, 'left')]
    for i, (f, pts, et_t) in enumerate(cut):
        c = OFFICIAL_COLORS.get(f['agency'], MEAN_COLOR)
        dx, dy, ha = label_pos[i % len(label_pos)]
        if not pts:
            continue
        plon = _normalize_lon_values(np.array([p['lon'] for p in pts]), use_360=use_360)
        plat = np.array([p['lat'] for p in pts])
        ax.plot(plon, plat, color='white', lw=4.6, alpha=0.8, zorder=3, **kw)
        ax.plot(plon, plat, color=c, lw=2.4, zorder=3.1, **kw)
        # 颱風接近日本時 JMA 前 24 小時改成每 3 小時一點（外加 1 小時後推定），全部畫點會擠成一串；
        # 線照樣連過所有點，前 24 小時圓點只畫 12 小時整數倍，跟 JTWC 一致；之後每個預報點都畫
        dot = np.array([p['h'] % 12 == 0 or p['h'] > 24 for p in pts])
        ax.scatter(plon[dot], plat[dot], s=30, facecolors='white', edgecolors=c, linewidths=1.6, zorder=5, **kw)
        # 標籤寫實際時間（UTC），不寫預報時數：各單位起報時間不同（例如 JTWC 06Z、JMA 12Z），
        # 同樣寫 +24 其實差了好幾小時，寫成 23/12Z 才能直接對照同一時刻在哪裡
        base = pd.Timestamp(f['issue']).floor('h') if f.get('issue') else None
        for p, x, y in zip(pts, plon, plat):
            if base is not None and p['h'] > 0 and (p['h'] % 24 == 0 or (p['h'] > 24 and p['h'] % 12)):
                t = base + pd.Timedelta(hours=p['h'])
                ax.text(x + dx, y + dy, f"{t:%d/%H}Z", fontsize=7.5, color=c, fontweight='bold', zorder=6, ha=ha,
                        path_effects=[mpe.withStroke(linewidth=2.4, foreground='white')], clip_on=True, **kw)
        issue = base.strftime('%m/%d %HZ') if base is not None else ''
        handles.append(mlines.Line2D([], [], color=c, lw=2.4, marker='o', ms=5, markerfacecolor='white', markeredgecolor=c))
        labels.append(f"{f['agency']}  {issue}" + (f"  → ET by {et_t:%d/%H}Z" if et_t is not None else ''))
    leg = ax.legend(handles, labels, loc='upper left', fontsize=9, borderpad=0.7, labelspacing=0.42, **LEGEND_KW)
    _style_legend(leg)
    name = next((f['name'] for f in fcs if f.get('name')), None)
    ax.set_title(f"官方預報比較 Official Forecasts  ·  {tid}" + (f" ({str(name).upper()})" if name else ''), loc='left',
                 fontsize=15, fontweight='bold', color=TEXT_DARK, pad=38)
    ax.text(0, 1.012, "標籤＝日/時 UTC Labels = day/hour UTC  ·  JTWC 1 分鐘 1-min、JMA／CWA 10 分鐘平均風 10-min winds\n"
            "ET＝變性為溫帶氣旋，之後不畫 ET = becomes extratropical, not drawn after that",
            transform=ax.transAxes, ha='left', va='bottom', fontsize=9.5, color=TEXT_MUTED)
    _watermark(ax, side='right')
    plt.savefig(save_path, dpi=200, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    return save_path


def _archive_official_verif(tid: str, fcs: list) -> None:
    """官方預報（JTWC／JMA／CWA）也存成校驗檔（{AGENCY}_{tid}_{基準時間}.csv），之後跟模式一起算誤差
    （只列在「全部」樣本，見 OFFICIAL_AGENCIES）。同一報只存第一份。"""
    fdir = os.path.join(VERIF_DIR, 'fcst')
    os.makedirs(fdir, exist_ok=True)
    for fc in fcs:
        if fc.get('agency') not in OFFICIAL_AGENCIES or not fc.get('issue'):
            continue
        pts = sorted((p for p in fc.get('points') or [] if p.get('lat') is not None and p.get('lon') is not None),
                     key=lambda p: p['h'])
        if len(pts) < 2:
            continue
        init = pd.Timestamp(fc['issue'])
        p = os.path.join(fdir, f"{fc['agency']}_{tid}_{init:%Y%m%d%H}.csv")
        _save_verif_fcst(p, _verif_frame([q['h'] for q in pts], [q['lat'] for q in pts], [q['lon'] % 360 for q in pts],
                                         [q['kt'] if q.get('kt') is not None else np.nan for q in pts]))


def make_official_forecasts(storms: list) -> None:
    """抓 JMA／CWA、與 JTWC 一起掛到各颱風第一個 storm dict 的 'official'（圖檔路徑＋表格資料）。"""
    import official
    others = []
    for fetch in (official.fetch_jma, official.fetch_cwa):
        try:
            others += fetch()
        except Exception as e:
            print(f"[OFFICIAL] {fetch.__name__} 失敗，略過: {e}")
    keep = set()
    nearest = {}                  # id(f) → (距離 km, track_id)：沒配對到的印出來，才知道是沒發布還是位置差太多
    for tid in dict.fromkeys(s['track_id'] for s in storms):
        head = next(s for s in storms if s['track_id'] == tid)
        now = _storm_now(head)
        fcs = [f for f in [_jtwc_official(head)] if f]
        if now is not None:
            # 每個單位只取一報：配對到好幾報時用最新的（同時間再取最近的）。熱帶性低氣壓命名後
            # CWA 換了名字（例如「35」→ CEMPAKA），舊名那報還在快取裡（official._keep_recent_cwa），
            # 不篩的話兩報都配對到同一顆颱風，官方圖就畫出兩條 CWA 路徑
            pick: dict = {}
            for f in others:
                a = f['points'][0]
                if a['h'] != 0:
                    continue
                d = float(_haversine_km(now[0], now[1] % 360, a['lat'], a['lon'] % 360))
                if id(f) not in nearest or d < nearest[id(f)][0]:
                    nearest[id(f)] = (d, tid)
                if d <= OFFICIAL_MATCH_KM:
                    ag = f.get('agency')
                    if ag in pick:
                        old, od = pick[ag]
                        newer = (str(f.get('issue') or ''), -d) > (str(old.get('issue') or ''), -od)
                        print(f"[OFFICIAL] {tid}: {ag} 有兩報配對到（{old.get('name')} {old.get('issue')}、"
                              f"{f.get('name')} {f.get('issue')}），只用較新的")
                        if not newer:
                            continue
                    pick[ag] = (f, d)
            fcs += [f for f, _ in pick.values()]
        _mark_official_et(fcs)
        try:
            _archive_official_verif(tid, fcs)
        except Exception as e:
            print(f"[OFFICIAL] {tid} 官方預報存校驗檔失敗，略過: {e}")
        if len(fcs) < 2:          # 只有 JTWC 一家就不畫（網頁上已有 JTWC 官方圖）
            continue
        path = os.path.join(OUTPUT_DIR, f"{tid}_Official.png")
        try:
            if plot_official_map(tid, fcs, path):
                head['official'] = {'path': path, 'forecasts': fcs}
                keep.add(tid)
                print(f"[OFFICIAL] {tid}: {' / '.join(f['agency'] for f in fcs)}")
        except Exception as e:
            print(f"[OFFICIAL] {tid} 畫圖失敗，略過: {e}")
    for f in others:
        a = f['points'][0]
        d, tid = nearest.get(id(f), (None, None))
        if d is None or d > OFFICIAL_MATCH_KM:
            far = f"，離最近的 {tid} {d:.0f} km（上限 {OFFICIAL_MATCH_KM:.0f} km）" if d is not None else ""
            print(f"[OFFICIAL] {f['agency']} {f.get('name')} 沒配對到任何颱風："
                  f"{a['lat']:.1f}°N {a['lon'] % 360:.1f}°E{far}")
    for name in os.listdir(OUTPUT_DIR):
        m = re.match(r"^((?:WP|CP|EP)\d{6})_Official\.png$", name)
        if m and m.group(1) not in keep:
            os.remove(os.path.join(OUTPUT_DIR, name))


# ── 海洋熱含量（由 CMEMS／HYCOM 水溫算的 TCHP）＋颱風目前位置 ───────────────────────────
# 一張西北太平洋圖：最新一天的 TCHP（kJ/cm²），50 kJ/cm² 等值線（有利增強的常用門檻），
# 疊上每顆颱風目前位置（依強度上色）與 JTWC 已走過的路徑。資料抓取見 ohc.py。
OHC_EXTENT = (100, 180, 0, 50)
OHC_PATH = os.path.join(OUTPUT_DIR, "WP_OHC.png")
OHC_THRESHOLD = 50


# 色階照 CMEMS OHC 產品圖（使用者提供的參考圖，色條逐像素量出來的分界）：
# 0–15 青、15–35 綠、35–50 黃綠、50–75 黃、75–100 琥珀、100–150 橘、150–200 紅、200–220 洋紅，
# 超過 220 淡粉紅；色條刻度每 10 一格；0 以下（水溫不到 26°C）與陸地黑色、白色海岸線
OHC_LEVELS = [0, 15, 35, 50, 75, 100, 150, 200, 220]
OHC_COLORS = ['#00C7C7', '#00D18C', '#A1E530', '#E5DB30', '#E5B02E', '#F08229', '#FA3D3D', '#F00082']
OHC_OVER = '#FFCBF8'
OHC_TICKS = list(range(0, 221, 10))


def plot_ohc_map(date, lat, lon, tchp, storms_now: list, save_path: str, source: str = 'CMEMS') -> str:
    from matplotlib.colors import BoundaryNorm, ListedColormap
    fig = plt.figure(figsize=(11, 7.0), facecolor='white')
    if HAS_CARTOPY:
        ax = plt.axes(projection=ccrs.PlateCarree(central_longitude=180))
        ax.set_extent(OHC_EXTENT, crs=ccrs.PlateCarree())
        ax.set_facecolor('black')
        kw = dict(transform=ccrs.PlateCarree())
    else:
        ax = fig.add_subplot(111)
        ax.set_xlim(OHC_EXTENT[0], OHC_EXTENT[1]); ax.set_ylim(OHC_EXTENT[2], OHC_EXTENT[3])
        ax.set_facecolor('black')
        kw = {}
    cmap = ListedColormap(OHC_COLORS)
    cmap.set_over(OHC_OVER)
    cmap.set_bad('black')
    cmap.set_under('black')
    # 熱含量 0（水溫不到 26°C）照參考圖畫成黑色，跟陸地一樣
    pm = ax.pcolormesh(lon, lat, np.ma.masked_invalid(np.where(tchp > 0, tchp, -1.0)), cmap=cmap,
                       norm=BoundaryNorm(OHC_LEVELS, cmap.N), shading='auto', zorder=1, **kw)
    if HAS_CARTOPY:
        ax.add_feature(cfeature.LAND, facecolor='black', zorder=2)
        ax.coastlines(resolution='50m', linewidth=0.8, color='white', zorder=2.5)
        gl = ax.gridlines(draw_labels=True, linewidth=0, alpha=0)
        gl.right_labels = gl.top_labels = False
        gl.xlocator = mticker.FixedLocator(range(100, 181, 10))
        gl.ylocator = mticker.FixedLocator(range(0, 51, 10))
        gl.xformatter, gl.yformatter = LongitudeFormatter(), LatitudeFormatter()
        gl.xlabel_style = gl.ylabel_style = {'size': 8, 'color': TEXT_DARK}
    for st in storms_now:
        if st.get('track') and len(st['track']) > 1:
            tl = np.unwrap(np.radians([p[1] for p in st['track']])) * 180 / np.pi
            ax.plot(tl, [p[0] for p in st['track']], color='black', lw=3.4, alpha=0.75, zorder=3, **kw)
            ax.plot(tl, [p[0] for p in st['track']], color='white', lw=1.6, zorder=3.1, **kw)
        if st.get('forecast'):
            # JTWC 預報路徑：白色虛線，每 24 小時一個點與時距
            fc = [[st['lat'], st['lon'], 0]] + st['forecast']
            fl = np.unwrap(np.radians([p[1] for p in fc])) * 180 / np.pi
            ax.plot(fl, [p[0] for p in fc], color='white', lw=1.5, ls=(0, (4, 3)), zorder=3.2,
                    path_effects=[mpe.withStroke(linewidth=3.2, foreground='black')], **kw)
            for (la, _, tau), lo in zip(fc[1:], fl[1:]):
                if tau % 24 == 0:
                    ax.scatter([lo], [la], s=14, color='white', edgecolors='black', linewidths=0.8, zorder=4, **kw)
                    # 時距標在點的下方：颱風名稱標在目前位置的右上，第一個 24 小時點常常很近
                    ax.text(lo, la - 0.7, f"+{tau}h", fontsize=7, color='white', ha='center', va='top', zorder=4,
                            clip_on=True, path_effects=[mpe.withStroke(linewidth=2.5, foreground='black')], **kw)
        col = COLOR_MAP.get(ss_category(st['kt']), MEAN_COLOR) if st.get('kt') is not None else MEAN_COLOR
        ax.scatter([st['lon']], [st['lat']], s=40, marker='o', color=col, edgecolors='white',
                   linewidths=1.2, zorder=6, **kw)
        label = st['name'] + (f"  {st['kt']:.0f} kt" if st.get('kt') is not None else '')
        ax.text(st['lon'] + 0.8, st['lat'] + 0.5, label, fontsize=9.5, fontweight='bold', color='white', zorder=7,
                path_effects=[mpe.withStroke(linewidth=3, foreground='black')], **kw)
    cb = fig.colorbar(pm, ax=ax, orientation='vertical', pad=0.02, fraction=0.035, aspect=30,
                      ticks=OHC_TICKS, extend='both', spacing='proportional')
    cb.ax.set_title('kJ/cm²', fontsize=9, color=TEXT_DARK, pad=8)
    cb.ax.tick_params(labelsize=8.5, colors=TEXT_DARK)
    src = 'CMEMS (Copernicus Marine) 1/12°' if source == 'CMEMS' else 'HYCOM (US Navy)'
    ax.set_title(f"海洋熱含量 Ocean Heat Content (OHC)  ·  {pd.Timestamp(date):%Y/%m/%d}", loc='left',
                 fontsize=14, fontweight='bold', color=TEXT_DARK, pad=22)
    ax.text(0, 1.012, f"26°C 以上的熱量 Heat above 26°C  ·  {src}  ·  圓點＝現在 now、實線＝過去 past、虛線＝JTWC 預報 forecast",
            transform=ax.transAxes,
            ha='left', va='bottom', fontsize=8.5, color=TEXT_MUTED)
    plt.savefig(save_path, dpi=150, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    return save_path


def _storm_heads(storms: list) -> list:
    """每顆颱風的第一個 storm dict（每顆一份的產品都掛在這裡）。"""
    return [next(s for s in storms if s['track_id'] == tid)
            for tid in dict.fromkeys(s['track_id'] for s in storms)]


def _storm_marker(head: dict) -> dict | None:
    """疊在區域圖上的颱風：名稱、目前位置與強度、JTWC 已走過的路徑（到目前位置為止）。"""
    pos = _storm_now(head)
    if pos is None:
        return None
    tid = head['track_id']
    jt = (head.get('current_info') or {}).get('jtwc') or {}
    track = []
    op = os.path.join(VERIF_DIR, 'obs', f"{tid}.csv")
    if os.path.exists(op):
        try:
            o = pd.read_csv(op).sort_values('time')
            track = [[float(a), float(b)] for a, b in zip(o['lat'], o['lon'])]
        except Exception:
            track = []
    name = str(jt.get('name')).title() if jt.get('name') else tid
    return {'tid': tid, 'name': name, 'lat': pos[0], 'lon': pos[1], 'kt': jt.get('max_winds_kt'),
            'track': track + [[pos[0], pos[1]]]}


def _jtwc_forecast(head: dict) -> list:
    """JTWC 最新一報的預報點 [[lat, lon, tau], ...]（不含 tau 0）。"""
    jt = (head.get('current_info') or {}).get('jtwc') or {}
    return [[la, lo, int(tau)] for la, lo, _, tau in jt.get('forecast_track') or [] if tau > 0]


OHC_TRACK_SUFFIX = "_OHC_Track.png"
OHC_BOX_DEG = 0.5                        # 沿路徑取樣：中心 ±0.5° 的平均（約颱風核心範圍）


def _ohc_track_series(lat, lon, tchp, st: dict) -> list:
    """沿 JTWC 預報路徑每 6 h 取樣 TCHP → [(tau, kJ/cm² 或 None), ...]；陸地／沒有資料為 None。"""
    pts = [(0, float(st['lat']), float(st['lon']))] + [(int(tau), float(la), float(lo)) for la, lo, tau in st.get('forecast') or []]
    pts.sort(key=lambda p: p[0])
    if len(pts) < 2:
        return []
    taus = np.array([p[0] for p in pts], float)
    las = np.array([p[1] for p in pts], float)
    los = np.degrees(np.unwrap(np.radians([p[2] % 360 for p in pts])))      # 跨換日線也連續
    lat, lon = np.asarray(lat, float), np.asarray(lon, float) % 360
    out = []
    for tau in range(0, int(taus.max()) + 1, 6):
        la, lo = float(np.interp(tau, taus, las)), float(np.interp(tau, taus, los)) % 360
        m = (np.abs(lat - la) <= OHC_BOX_DEG)[:, None] & (np.abs(((lon - lo + 180) % 360) - 180) <= OHC_BOX_DEG)[None, :]
        v = tchp[m]
        v = v[np.isfinite(v)] if v.size else v
        out.append((tau, round(float(v.mean()), 1) if v.size else None))
    return out


def plot_ohc_track_chart(tid: str, name: str, wt, series: list, date, source: str, save_path: str) -> str:
    lead = [p[0] for p in series]
    val = np.array([np.nan if p[1] is None else p[1] for p in series], float)
    fig, ax = plt.subplots(figsize=(10.5, 4.3), facecolor='white')
    vmax = np.nanmax(val) if np.isfinite(val).any() else 0.0
    top = float(max(100.0, np.ceil((vmax + 20) / 25) * 25))
    for lo, hi, col in zip(OHC_LEVELS[:-1], OHC_LEVELS[1:], OHC_COLORS):      # 背景色帶同地圖色階
        if lo >= top:
            break
        ax.axhspan(lo, min(hi, top), color=col, alpha=0.26, lw=0, zorder=0)
    ax.axhline(OHC_THRESHOLD, color='#6B7A89', lw=0.9, ls=(0, (4, 3)), zorder=1)
    ax.text(1.005, OHC_THRESHOLD / top, f'{OHC_THRESHOLD} kJ/cm²', transform=ax.transAxes, fontsize=8,
            color=TEXT_MUTED, va='center', ha='left')
    ax.plot(lead, val, color=MEAN_COLOR, lw=2.4, zorder=3, solid_capstyle='round')
    ax.scatter(lead, val, s=34, color=MEAN_COLOR, edgecolors='white', linewidths=1.2, zorder=4)
    land = [h for h, v in zip(lead, val) if not np.isfinite(v)]
    if land:
        ax.scatter(land, [top * 0.02] * len(land), s=30, marker='s', color='#8A99A8', edgecolors='white', linewidths=0.8, zorder=4)
    ax.set_xlim(-3, max(lead) + 3)
    ax.set_ylim(0, top)
    ax.set_ylabel('海洋熱含量 OHC (kJ/cm²)', color=TEXT_DARK, fontsize=10)
    ticks = [h for h in lead if h % 24 == 0]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"+{h} h\n{pd.Timestamp(wt) + pd.Timedelta(hours=h):%m/%d %HZ}" for h in ticks],
                       fontsize=8.5, color=TEXT_DARK)
    ax.tick_params(axis='y', labelsize=8.5, colors=TEXT_DARK)
    for sp in ax.spines.values():
        sp.set_color(BOX_EDGE)
    handles = [mlines.Line2D([], [], color=MEAN_COLOR, lw=2.4, marker='o', ms=6, markeredgecolor='white'),
               mlines.Line2D([], [], color='#8A99A8', lw=0, marker='s', ms=7, markeredgecolor='white')]
    labels = [f'預報中心底下的海洋熱含量 OHC under the forecast center (±{OHC_BOX_DEG:g}°)', '陸地或低於 26°C Land or water below 26°C']
    leg = ax.legend(handles, labels, loc='upper left', fontsize=8, ncol=2, borderpad=0.6, **LEGEND_KW)
    _style_legend(leg)
    ax.set_title(f"{tid} ({name})  沿路徑的海洋熱含量 OHC along the Track", loc='left',
                 fontsize=13.5, fontweight='bold', color=TEXT_DARK, pad=22)
    ax.text(0, 1.015, f"JTWC 預報 forecast {pd.Timestamp(wt):%Y-%m-%d %HZ}  ·  {source} 海洋分析 analysis "
            f"{pd.Timestamp(date):%Y-%m-%d}  ·  虛線 dashed＝{OHC_THRESHOLD}，有利增強 favors strengthening",
            transform=ax.transAxes, ha='left', va='bottom', fontsize=8.5, color=TEXT_MUTED)
    _watermark(ax, side='right')
    plt.savefig(save_path, dpi=140, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    return save_path


def make_ohc_map(storms: list) -> str | None:
    """下載（或沿用）TCHP，疊上各颱風目前位置畫成 WP_OHC.png；沒有颱風就不畫（網頁只在颱風頁顯示）。
    另替每顆有 JTWC 預報的颱風畫「沿 JTWC 預報路徑的海洋熱含量」折線圖，掛在 head['ohc_track_path']。"""
    import ohc
    now, pairs = [], []
    for head in _storm_heads(storms):
        st = _storm_marker(head)
        if st:
            st['forecast'] = _jtwc_forecast(head)
            now.append(st)
            pairs.append((head, st))
    if not now:
        if os.path.exists(OHC_PATH):
            os.remove(OHC_PATH)
        return None
    date, lat, lon, tchp, source = ohc.fetch()
    plot_ohc_map(date, lat, lon, tchp, now, OHC_PATH, source)
    print(f"[OHC] 已畫 {source} {pd.Timestamp(date):%Y-%m-%d} 海洋熱含量圖（{', '.join(n['name'] for n in now)}）")
    for head, st in pairs:
        tid = head['track_id']
        path = os.path.join(OUTPUT_DIR, f"{tid}{OHC_TRACK_SUFFIX}")
        try:
            ser = _ohc_track_series(lat, lon, tchp, st) if st.get('forecast') else []
            if len(ser) >= 2:
                jt = (head.get('current_info') or {}).get('jtwc') or {}
                wt = _jtwc_warning_time(jt)
                head['ohc_track_path'] = plot_ohc_track_chart(
                    tid, st['name'], wt if wt is not None else pd.Timestamp(date), ser, date, source, path)
                vals = [v for _, v in ser if v is not None]
                print(f"[OHC] {tid} 沿 JTWC 路徑 {len(ser)} 點，{min(vals):.0f}–{max(vals):.0f} kJ/cm²" if vals else f"[OHC] {tid} 沿 JTWC 路徑全是陸地／無資料")
            elif os.path.exists(path):
                os.remove(path)
        except Exception as e:
            print(f"[OHC] {tid} 沿路徑熱含量圖失敗，略過: {e}")
    return OHC_PATH


# ── 目前的衛星雲圖動畫（向日葵 9 號 B13 紅外線）＋颱風中心 ──────────────────────────
# 每顆颱風兩組、以 JTWC 目前位置為中心：彩色強化（CIRA／JTWC 那種，冷雲頂才上色，眼牆與
# 深對流一眼可見）與傳統黑白（越冷越白），各是最近 3 小時、每 10 分鐘一幀的動畫。
# 資料抓取與定位見 satellite.py。
SAT_HALF_LON, SAT_HALF_LAT = 7.0, 5.25       # 只看颱風本身（不畫路徑），範圍 14°×10.5°
SAT_FRAMES = 18                          # 動畫幀數：每 10 分鐘一幀，共 3 小時
SAT_FRAME_DPI = 130
SAT_DIR_PREFIX = "satellite_frames_"
SAT_STYLE_VERSION = 5                    # 改了圖的樣式就加 1，下一輪會把現有的幀全部重畫
SAT_VMIN, SAT_VMAX = -90, 40             # 色階範圍（°C）
SAT_STYLES = [('Enhanced IR', 'IR'), ('Grayscale IR', 'Gray')]   # (網頁分頁標籤, 檔名後綴)
# 彩色強化：−30 °C 以上照黑白，以下依溫度分段上色（顏色順序同 CIRA 的 Rainbow IR）
SAT_ENHANCED = [(-90, '#FFFFFF'), (-83, '#B23AC2'), (-77, '#7A0F2E'), (-71, '#E8261C'),
                (-63, '#F7931E'), (-55, '#F5E61B'), (-47, '#2DB34A'), (-39, '#1E64C8'),
                (-31, '#86D3F2'), (-30.5, '#D2D2D2'), (40, '#101010')]


def _sat_cmap(style: str):
    from matplotlib.colors import LinearSegmentedColormap
    if style == 'Gray':
        cmap = plt.get_cmap('gray_r').copy()
    else:
        cmap = LinearSegmentedColormap.from_list(
            'sat_enhanced', [((t - SAT_VMIN) / (SAT_VMAX - SAT_VMIN), c) for t, c in SAT_ENHANCED], N=512)
    cmap.set_bad('black')
    return cmap


def plot_satellite_map(tb, extent, valid, st: dict, style: str, save_path: str) -> str:
    """tb：亮度溫度（K）的經緯度等距網格，北在上；extent 的經度不折回 180。"""
    lon0, lon1, lat0, lat1 = extent
    tc = np.ma.masked_invalid(tb - 273.15)
    coast = '#F2D16B' if style == 'Gray' else 'white'
    fig = plt.figure(figsize=(10, 7.6), facecolor='white')
    if HAS_CARTOPY:
        # 影像與座標軸用同一個投影，imshow 不必重新取樣；中央經線 180 讓跨換日線也連續
        proj = ccrs.PlateCarree(central_longitude=180)
        ax = plt.axes(projection=proj)
        ext_c = (lon0 - 180, lon1 - 180, lat0, lat1)
        ax.set_extent(ext_c, crs=proj)
        im = ax.imshow(tc, extent=ext_c, transform=proj, origin='upper', cmap=_sat_cmap(style),
                       vmin=SAT_VMIN, vmax=SAT_VMAX, interpolation='nearest', zorder=0)
        ax.coastlines(resolution='50m', linewidth=0.7, color=coast, zorder=2)
        gl = ax.gridlines(draw_labels=True, linewidth=0.5, color='white', alpha=0.35, linestyle=(0, (2, 3)))
        gl.right_labels = gl.top_labels = False
        gl.xlocator = gl.ylocator = mticker.MultipleLocator(2)
        gl.xformatter, gl.yformatter = LongitudeFormatter(), LatitudeFormatter()
        gl.xlabel_style = gl.ylabel_style = {'size': 8, 'color': TEXT_MUTED}
        kw = dict(transform=ccrs.PlateCarree())
    else:
        ax = fig.add_subplot(111)
        im = ax.imshow(tc, extent=extent, origin='upper', cmap=_sat_cmap(style),
                       vmin=SAT_VMIN, vmax=SAT_VMAX, interpolation='nearest', aspect='auto')
        ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
        kw = {}
    stroke = [mpe.withStroke(linewidth=3, foreground='black')]
    # 不畫路徑也不標中心（路徑看海洋熱含量圖），只在颱風右上方標名字與強度，不蓋住眼與眼牆
    label = st['name'] + (f"  {st['kt']:.0f} kt" if st.get('kt') is not None else '')
    ax.text(st['lon'] + 1.3, st['lat'] + 1.1, label, fontsize=10, fontweight='bold', color='white', zorder=6,
            clip_on=True, path_effects=stroke, **kw)
    cb = fig.colorbar(im, ax=ax, orientation='vertical', pad=0.02, fraction=0.035, aspect=30,
                      ticks=range(SAT_VMIN, SAT_VMAX + 1, 10), extend='both')
    cb.ax.set_title('°C', fontsize=9, color=TEXT_DARK, pad=8)
    cb.ax.tick_params(labelsize=8.5, colors=TEXT_DARK)
    tw = pd.Timestamp(valid) + pd.Timedelta(hours=8)
    _set_map_titles(ax, f"向日葵 9 號紅外線 Himawari-9 Infrared  ·  {pd.Timestamp(valid):%Y/%m/%d %H:%M} UTC",
                    f"{st['name']} · {tw:%m/%d %H:%M} 臺灣時間 Taiwan time · 雲頂溫度 cloud-top temperature (Band 13, 10.4 µm)")
    _watermark(ax)
    plt.savefig(save_path, dpi=SAT_FRAME_DPI, bbox_inches='tight', facecolor='white', pad_inches=0.12,
                pil_kwargs={'quality': FRAME_WEBP_QUALITY, 'method': 6})
    plt.close(fig)
    return save_path


def make_satellite_maps(storms: list) -> dict:
    """每顆颱風畫最近 SAT_FRAMES 個時次的衛星雲圖動畫（彩色強化＋黑白）→ {tid: [(分頁標籤, 幀目錄), ...]}。

    幀以觀測時間命名、存在 docs/ 跟著網站一起 commit，下一輪只補畫新的時次、刪掉超過 3 小時的。
    中心與疊圖（JTWC 位置與強度）或 SAT_STYLE_VERSION 一變就整組重畫，動畫裡每一幀的範圍與疊圖才一致；
    JTWC 約每 6 小時發一次公報，所以一天約整組重畫 4 次。整顆颱風抓圖失敗時沿用現有的幀，
    單一時次失敗只少那一幀，都不影響其他颱風。"""
    import json
    import satellite
    out = {}
    for head in _storm_heads(storms):
        st = _storm_marker(head)
        if st is None:
            continue
        tid = st['tid']
        dirs = [(lbl, suf, os.path.join(OUTPUT_DIR, f"{SAT_DIR_PREFIX}{tid}_{suf}")) for lbl, suf in SAT_STYLES]
        mark_path = os.path.join(OUTPUT_DIR, f"{SAT_DIR_PREFIX}{tid}.json")
        # 簽章只放畫在圖上的東西（中心、強度、名稱），JTWC 改了路徑不用整組重畫
        sig = json.dumps({k: st[k] for k in ('tid', 'name', 'lat', 'lon', 'kt')} | {'style': SAT_STYLE_VERSION},
                         sort_keys=True)
        try:
            with open(mark_path, encoding='utf-8') as fh:
                old_sig = json.load(fh).get('sig')
        except (OSError, ValueError):
            old_sig = None
        try:
            slots = satellite.recent_slots(st['lat'], st['lon'] % 360, SAT_FRAMES, SAT_HALF_LON, SAT_HALF_LAT)
            if not slots:
                raise RuntimeError("最近沒有完整的時次")
            names = [f"{t:%Y%m%d_%H%M}.webp" for t in slots]
            for _, _, d in dirs:
                os.makedirs(d, exist_ok=True)
            drawn = set()
            for slot, name in zip(slots, names):
                if sig == old_sig and all(os.path.exists(os.path.join(d, name)) for _, _, d in dirs):
                    continue
                try:
                    tb, extent, valid = satellite.fetch(st['lat'], st['lon'] % 360, SAT_HALF_LON, SAT_HALF_LAT,
                                                        slot=slot)
                    for _, suf, d in dirs:
                        plot_satellite_map(tb, extent, valid, st, suf, os.path.join(d, name))
                    drawn.add(name)
                except Exception as e:
                    print(f"[SAT] {tid} {slot:%Y-%m-%d %H:%M} 抓圖失敗，少這一幀: {e}")
            # 超過 3 小時的幀刪掉；疊圖換了的話，這輪沒重畫成的舊幀也刪，免得動畫裡範圍跳來跳去
            for _, _, d in dirs:
                for f in os.listdir(d):
                    if f not in names or (sig != old_sig and f not in drawn):
                        os.remove(os.path.join(d, f))
            with open(mark_path, 'w', encoding='utf-8') as fh:
                json.dump({'sig': sig}, fh)
            print(f"[SAT] {tid} 衛星雲圖動畫 {len(slots)} 幀（{slots[0]:%H:%M}–{slots[-1]:%H:%M} UTC），"
                  f"本輪畫了 {len(drawn)} 幀")
        except Exception as e:
            print(f"[SAT] {tid} 衛星雲圖失敗，沿用現有的幀: {e}")
        out[tid] = [(lbl, d) for lbl, _, d in dirs
                    if os.path.isdir(d) and any(f.endswith('.webp') for f in os.listdir(d))]
    return out


# ── 高空圖：500 hPa（駛流場）與 850 hPa ─────────────────────────────────
# 每個時距各一張西北太平洋圖，疊上同一期 AIFS-single 的颱風路徑與該時刻位置：
#   500 hPa：高度填色（每 6 dam 一色，5880 線＝太平洋高壓的邊緣）＋風標＋海平面氣壓線
#   850 hPa：氣溫填色＋等溫線＋風標＋地面高低壓中心
# 配色照 Tropical Tidbits 的 ECMWF 圖。一期只畫一次：STEER_MARK 記著畫過的起報時間與颱風，
# 沒變就沿用現有圖檔；改了圖的樣式就把 STEER_STYLE 加 1，下一輪會重畫。
STEER_EXTENT = (100, 180, 0, 50)
STEER_PREFIX = "WP_Steering_"
T850_PREFIX = "WP_T850_"
STEER_MARK = os.path.join(OUTPUT_DIR, "WP_Steering.json")
STEER_RAW = os.path.join("__pycache__", "upper_air.grib2")
STEER_5880 = 5880.0
STEER_MODEL = "aifs-single"      # 標記檔裡記著用哪個模式畫的；換模式就重畫
STEER_STYLE = 3
# 500 hPa 高度（dam）：468–600 每 6 dam 一色，頭尾各多一色給範圍外
HGT_LEVELS = list(range(468, 601, 6))
HGT_COLORS = ['#96FEC6', '#B8FBD7', '#DFFDEC', '#F7DFF7', '#F6C0FF', '#E9A2FC', '#B487E8', '#7969D9', '#3F4CCE',
              '#0266CD', '#0597DE', '#00CCEA', '#00FFFF', '#05C87B', '#08A034', '#057E01', '#45A200', '#A9D800',
              '#FFFF00', '#FBCC06', '#FE6400', '#E8130B', '#A10200', '#7B0151']
# 850 hPa 氣溫（°C）：-40 到 40 每 1 度一色；0 度是青色與綠色的分界
T850_LEVELS = list(range(-40, 41))
T850_COLORS = ('F11286 EE1586 EB1886 E51D86 E12286 DC2686 D42D85 D42E86 CD3489 CC3F90 CA4B98 CC58A4 CC64AD CC74BA BD72BD '
               'AD69BA 985EB2 8855AE 734AA7 7A51AC 896BB8 9D88C8 ADA1D4 BDBAE2 BDC2E7 A8ABE0 8F90D4 7478CA 595DC1 494CB9 '
               '4656C6 4262D2 3C6BDE 3A76EA 3384F7 279BFF 1DB3FE 14CCFF 0DDFFE 04F8FF '
               '60ECAB 61DE8A 50D072 41C55A 32BA48 23AF30 12A318 14A010 3AAE1D 5CBB31 7BC940 9FD64F C7E965 E5F373 FEFA7E '
               'FDE973 FBD66A F9C361 F7B258 F69C4A EC8339 EA6C37 DF4D2C D3361F C31F0D C11F0E B61F16 A91D22 9A1B2D 981F38 '
               'A82C41 B73F50 C55262 D55B6E E26D82 E682A0 E68EBE ECA1DD F3B0ED F3B2EE').split()


def _steer_tracks(storms: list) -> tuple:
    """(起報時間或 None, {tid: det_df})：用 AIFS-single 決定報當疊圖路徑，起報時間也照它，
    高度場與路徑才是同一期、同一個模式。沒有 AIFS 決定報時回 (None, {})，改抓最新一期、不疊路徑。"""
    tracks, cycle = {}, None
    for s in storms:
        ddf = s.get('det_df')
        if s.get('model') == 'AIFS' and ddf is not None and not ddf.empty and s.get('det_init_time') is not None:
            it = pd.Timestamp(s['det_init_time'])
            it = it.tz_convert('UTC') if it.tzinfo else it.tz_localize('UTC')
            if cycle is None or it > cycle:
                cycle, tracks = it, {}
            if it == cycle:
                tracks[s['track_id']] = ddf.sort_values('valid_time')
    return (cycle.to_pydatetime() if cycle is not None else None), tracks


def update_view3d(storms: list) -> None:
    """更新「3D Beta」頁的即時資料（docs/3d/，見 view3d.py）：最新一期三層風場，現行颱風的系集成員路徑與雲頂高度。"""
    import view3d
    cycle, det = _steer_tracks(storms)
    items = []
    for head in _storm_heads(storms):
        tid = head['track_id']
        jt = (head.get('current_info') or {}).get('jtwc') or {}
        obs = []
        path = os.path.join(VERIF_DIR, 'obs', f'{tid}.csv')
        if os.path.exists(path):
            o = pd.read_csv(path)
            for t, la, lo, w in zip(o['time'], o['lat'], o['lon'], o.get('wind', pd.Series(np.nan, index=o.index))):
                obs.append([pd.Timestamp(t).to_pydatetime(), round(float(la), 2), round(float(lo) % 360, 2),
                            None if pd.isna(w) else int(round(float(w)))])
            obs.sort(key=lambda r: r[0])
        # 雲頂畫面的中心：JTWC 定位，最後一筆定位之後用 JTWC 預報位置接上
        fixes, off = list(obs), _jtwc_official(head)
        if off and off['issue']:
            t0 = pd.Timestamp(off['issue'])
            for p in off['points']:
                t = (t0 + pd.Timedelta(hours=p['h'])).to_pydatetime()
                if not fixes or t > fixes[-1][0]:
                    fixes.append([t, p['lat'], p['lon'] % 360, p['kt']])
        track = []
        if tid in det:
            d = det[tid]
            lead = (pd.to_datetime(d['valid_time'], utc=True) - pd.Timestamp(cycle)).dt.total_seconds() / 3600
            track = [[int(round(h)), float(la), float(lo)] for h, la, lo in zip(lead, d['lat'], d['lon'])
                     if 0 <= h <= view3d.STEPS[-1] and pd.notna(la) and pd.notna(lo)]
        items.append({'id': tid, 'name': str(jt['name']).title() if jt.get('name') else tid,
                      'group': [s for s in storms if s['track_id'] == tid], 'obs': obs, 'fixes': fixes, 'track': track})
    view3d.update(OUTPUT_DIR, items, cycle)


def _band_cmap(colors: list, levels: list):
    """[低於範圍, 各級距…, 高於範圍] 的色票 → contourf 用的 (cmap, norm)。"""
    from matplotlib.colors import BoundaryNorm, ListedColormap  # type: ignore
    cmap = ListedColormap(colors[1:-1])
    cmap.set_under(colors[0])
    cmap.set_over(colors[-1])
    return cmap, BoundaryNorm(levels, cmap.N)


def _pressure_centers(msl: np.ndarray, lat: np.ndarray, lon: np.ndarray, hide=None) -> list:
    """海平面氣壓的高低壓中心：[(lat, lon, hPa, 'H'|'L'), ...]。

    先平滑，再找周圍 7 度內的極值；要比那一圈的平均高（低）1.5 hPa 以上，而且高壓至少 1018、
    低壓至多 1015 hPa 才標，免得標出一堆熱帶陸地上的小極值與高壓之間的鞍部。
    hide 是 True 的格點（高原：換算到海平面的氣壓不可靠）與圖框邊緣 2 度內不標。"""
    from scipy import ndimage  # type: ignore
    res = float(abs(lat[1] - lat[0]))
    win = int(round(7.0 / res)) * 2 + 1
    s = ndimage.gaussian_filter(msl, 0.75 / res)
    mean = ndimage.uniform_filter(s, win)
    x0, x1, y0, y1 = STEER_EXTENT
    lat2, lon2 = np.meshgrid(lat, lon, indexing='ij')
    ok = (lon2 > x0 + 2) & (lon2 < x1 - 2) & (lat2 > y0 + 2) & (lat2 < y1 - 2)
    if hide is not None:
        ok &= ~hide
    out = []
    for kind, ext, sign in (('H', ndimage.maximum_filter(s, win), 1), ('L', ndimage.minimum_filter(s, win), -1)):
        level = s >= 1018 if kind == 'H' else s <= 1015
        for j, i in zip(*np.where((s == ext) & (sign * (s - mean) >= 1.5) & level & ok)):
            out.append((float(lat[j]), float(lon[i]), float(msl[j, i]), kind))
    # 同一個高（低）壓常有好幾個小極值：由強到弱挑，離已選的同類中心不到 15 度的不標
    keep = []
    for c in sorted(out, key=lambda c: -c[2] if c[3] == 'H' else c[2]):
        if all(c[3] != k[3] or np.hypot(c[0] - k[0], (c[1] - k[1]) * np.cos(np.radians(c[0]))) >= 15 for k in keep):
            keep.append(c)
    return keep


def _shrink_png(path: str, keep: list) -> None:
    """改存成 256 色的 PNG，檔案只剩四分之一。keep（色標與路徑的顏色）原色保留，其餘色格給線條與字的邊緣。"""
    try:
        from PIL import Image  # type: ignore
        im = Image.open(path).convert('RGB')
        fixed = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in dict.fromkeys(c.upper() for c in keep)]
        rest = im.quantize(256 - len(fixed), dither=Image.Dither.NONE).getpalette()
        pal = np.array(([v for rgb in fixed for v in rgb] + rest)[:768], dtype=np.int32).reshape(-1, 3)
        # Pillow 套現成色盤時用的是近似比對，會把白底與色標換成相近色，所以自己找最接近的顏色
        px = np.asarray(im, dtype=np.int32)
        uniq, inv = np.unique((px[..., 0] << 16) | (px[..., 1] << 8) | px[..., 2], return_inverse=True)
        rgb = np.stack([uniq >> 16, (uniq >> 8) & 255, uniq & 255], axis=1)
        near = np.concatenate([((c[:, None] - pal[None]) ** 2).sum(-1).argmin(1)
                               for c in np.array_split(rgb, max(1, len(rgb) // 4096))])
        out = Image.fromarray(near[inv].reshape(px.shape[:2]).astype(np.uint8))      # 灰階圖，下一行掛上色盤
        out.putpalette(pal.astype(np.uint8).tobytes())
        out.save(path, optimize=True)
    except Exception as e:
        print(f"[STEER] 壓縮 {os.path.basename(path)} 失敗，保留原檔: {e}")


def _upper_air_base():
    fig = plt.figure(figsize=(11.6, 7.6), facecolor='white')
    if HAS_CARTOPY:
        ax = plt.axes(projection=ccrs.PlateCarree(central_longitude=180))
        _setup_basemap(ax, STEER_EXTENT)
        ax.coastlines(resolution='50m', linewidth=0.9, color='black', zorder=2.55)
        ax.add_feature(cfeature.BORDERS.with_scale('50m'), linewidth=0.5, edgecolor='black', zorder=2.55)
        return fig, ax, dict(transform=ccrs.PlateCarree())
    ax = fig.add_subplot(111)
    _setup_plain_axes(ax, STEER_EXTENT)
    return fig, ax, {}


def _barbs(ax, lon, lat, u, v, kw, hide=None) -> None:
    """每 3 度一根風標（kt）。"""
    st = max(1, int(round(3.0 / abs(lat[1] - lat[0]))))
    u, v = u[::st, ::st] * 1.94384, v[::st, ::st] * 1.94384
    if hide is not None:
        u, v = np.ma.masked_where(hide[::st, ::st], u), np.ma.masked_where(hide[::st, ::st], v)
    ax.barbs(lon[::st], lat[::st], u, v, length=4.8, linewidth=0.55, color='#1B1B1B', alpha=0.85, zorder=2.5,
             sizes=dict(emptybarb=0.0), clip_on=True, **kw)


def _draw_centers(ax, centers: list, kw) -> None:
    for la, lo, p, kind in centers:
        col = '#0A2FD0' if kind == 'H' else '#D21430'
        fx = [mpe.withStroke(linewidth=2.6, foreground='white')]
        ax.text(lo, la, kind, fontsize=17, fontweight='bold', color=col, ha='center', va='center',
                zorder=5.5, path_effects=fx, clip_on=True, **kw)
        ax.text(lo, la + 1.25, f'{p:.0f}', fontsize=8.5, fontweight='bold', color=col, ha='center', va='bottom',
                zorder=5.5, path_effects=fx, clip_on=True, **kw)


def _draw_steer_tracks(ax, tracks: dict, step: int, cycle, kw) -> None:
    for tid, ddf in tracks.items():
        lead = (pd.to_datetime(ddf['valid_time']) - pd.Timestamp(cycle)).dt.total_seconds().to_numpy() / 3600.0
        lons = np.unwrap(np.radians(ddf['lon'].to_numpy())) * 180 / np.pi
        ax.plot(lons, ddf['lat'], color='white', lw=3.8, alpha=0.9, zorder=5, **kw)
        ax.plot(lons, ddf['lat'], color=MEAN_COLOR, lw=1.9, zorder=5.1, **kw)
        if lead.min() <= step <= lead.max():
            la, lo_ = float(np.interp(step, lead, ddf['lat'])), float(np.interp(step, lead, lons))
            w = float(np.interp(step, lead, ddf['wind'])) if 'wind' in ddf.columns and ddf['wind'].notna().any() else None
            col = COLOR_MAP.get(ss_category(w), MEAN_COLOR) if w is not None else MEAN_COLOR
            ax.scatter([lo_], [la], s=150, color=col, edgecolors='white', linewidths=1.8, zorder=6, **kw)
            ax.text(lo_ + 1.0, la + 0.6, f"{tid}" + (f"  {w:.0f} kt" if w is not None else ""),
                    fontsize=8.5, fontweight='bold', color=TEXT_DARK, zorder=6,
                    path_effects=[mpe.withStroke(linewidth=2.6, foreground='white')], **kw)


def _finish_upper_air(fig, ax, kw, cf, colors: list, ticks, unit: str, title: str, handles: list, labels: list,
                      tracks: dict, step: int, cycle, save_path: str) -> str:
    """色標、圖例、標題與存檔（兩張高空圖共用）。"""
    cb = fig.colorbar(cf, ax=ax, orientation='vertical', pad=0.015, fraction=0.03, aspect=32, ticks=ticks,
                      extendfrac=0.03)
    cb.ax.set_title(unit, fontsize=9, color=TEXT_DARK, pad=8)
    cb.ax.tick_params(labelsize=8, colors=TEXT_DARK)
    cb.outline.set_edgecolor(BOX_EDGE)
    _draw_steer_tracks(ax, tracks, step, cycle, kw)
    if tracks:
        handles = handles + [mlines.Line2D([], [], color=MEAN_COLOR, lw=1.8, marker='o', ms=7,
                                           markerfacecolor='#E0AC2B', markeredgecolor='white')]
        labels = labels + ['AIFS-single 路徑，圓點＝這個時刻的位置 Track, dot = position now']
    # 圖例放地圖外面的下方：圖面是滿版填色，放裡面會蓋掉低緯度海面
    leg = ax.legend(handles, labels, loc='upper left', bbox_to_anchor=(0, -0.045), ncol=2, fontsize=8.2, borderpad=0.6,
                    labelspacing=0.45, columnspacing=1.8, **LEGEND_KW)
    _style_legend(leg)
    valid = pd.Timestamp(cycle) + pd.Timedelta(hours=step)
    ax.set_title(f"AIFS-single  ·  {title}", loc='left', fontsize=14.5, fontweight='bold', color=TEXT_DARK, pad=24)
    ax.text(0, 1.012, f"起報 Init {pd.Timestamp(cycle):%Y-%m-%d %HZ}  ·  +{step} h  ·  有效時間 Valid {valid:%m/%d %HZ}  ·  "
            "ECMWF Open Data (CC BY 4.0)", transform=ax.transAxes,
            ha='left', va='bottom', fontsize=9.5, color=TEXT_MUTED)
    _watermark(ax, side='right')
    plt.savefig(save_path, dpi=140, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    _shrink_png(save_path, colors + UPPER_AIR_INK)
    return save_path


UPPER_AIR_INK = ['#FFFFFF', '#000000', '#1B1B1B', '#0A2FD0', '#D21430', '#C2344A', TEXT_DARK, TEXT_MUTED, BOX_EDGE, *COLOR_MAP.values()]
BARB_HANDLE = dict(color='#1B1B1B', lw=0, marker=r'$\Gamma$', ms=8)
BARB_LABEL = '風標：短 5、長 10、三角 50 kt Wind barbs'


def plot_steering_map(f: dict, step: int, cycle, tracks: dict, save_path: str) -> str:
    """500 hPa 高度填色＋風標＋海平面氣壓線。"""
    from scipy import ndimage  # type: ignore
    lon, lat = f['lon'], f['lat']
    fig, ax, kw = _upper_air_base()
    cmap, norm = _band_cmap(HGT_COLORS, HGT_LEVELS)
    gh = ndimage.gaussian_filter(f['gh'], 1.5)
    cf = ax.contourf(lon, lat, gh / 10.0, levels=HGT_LEVELS, cmap=cmap, norm=norm, extend='both', zorder=1, **kw)
    c58 = ax.contour(lon, lat, gh, levels=[STEER_5880], colors='white', linewidths=2.6, zorder=2.6, **kw)
    ax.clabel(c58, fmt={STEER_5880: '5880'}, fontsize=9, inline=True)
    _barbs(ax, lon, lat, f['u'], f['v'], kw)
    handles = [mlines.Line2D([], [], color='white', lw=2.6, path_effects=[mpe.withStroke(linewidth=4, foreground='#8A97A6')]),
               mlines.Line2D([], [], **BARB_HANDLE)]
    labels = ['5880 線（太平洋高壓邊緣）5880 gpm, edge of the subtropical high', BARB_LABEL]
    title = '500 hPa 高度與駛流場 Height & Steering Flow'
    if 'msl' in f:
        msl = f['msl'] / 100.0
        hide = f['sp'] < 85000.0 if 'sp' in f else None
        sm = ndimage.gaussian_filter(msl, 3.0)
        cs = ax.contour(lon, lat, np.ma.masked_where(hide, sm) if hide is not None else sm, levels=np.arange(940, 1081, 4),
                        colors='black', linewidths=0.9, zorder=2.7, **kw)
        ax.clabel(cs, fmt='%d', fontsize=7, inline=True, inline_spacing=2)
        _draw_centers(ax, _pressure_centers(msl, lat, lon, hide), kw)
        handles.append(mlines.Line2D([], [], color='black', lw=0.9))
        labels.append('海平面氣壓，每 4 hPa  Sea-level pressure (MSLP)')
        title = '500 hPa 高度、駛流場與海平面氣壓 Height, Steering Flow & MSLP'
    return _finish_upper_air(fig, ax, kw, cf, HGT_COLORS, HGT_LEVELS[::2], 'dam', title, handles, labels, tracks, step, cycle, save_path)


def plot_t850_map(f: dict, step: int, cycle, tracks: dict, save_path: str) -> str:
    """850 hPa 氣溫填色＋等溫線＋風標＋地面高低壓中心。地面氣壓低於 850 hPa 的高原留白。"""
    from scipy import ndimage  # type: ignore
    lon, lat = f['lon'], f['lat']
    hide = f['sp'] < 85000.0 if 'sp' in f else None
    t = ndimage.gaussian_filter(f['t850'] - 273.15, 1.2)
    if hide is not None:
        t = np.ma.masked_where(hide, t)
    fig, ax, kw = _upper_air_base()
    colors = ['#' + c for c in T850_COLORS]
    cmap, norm = _band_cmap([colors[0], *colors, colors[-1]], T850_LEVELS)
    cf = ax.contourf(lon, lat, t, levels=T850_LEVELS, cmap=cmap, norm=norm, extend='both', zorder=1, **kw)
    ax.contour(lon, lat, t, levels=[x for x in range(-40, 41, 2) if x], colors='white', linewidths=0.6, alpha=0.75,
               linestyles='solid', zorder=2, **kw)
    ax.contour(lon, lat, t, levels=[0], colors='#C2344A', linewidths=1.3, zorder=2.1, **kw)
    _barbs(ax, lon, lat, f['u850'], f['v850'], kw, hide)
    if 'msl' in f:
        _draw_centers(ax, _pressure_centers(f['msl'] / 100.0, lat, lon, hide), kw)
    handles = [mlines.Line2D([], [], color='white', lw=1.2, path_effects=[mpe.withStroke(linewidth=2.6, foreground='#8A97A6')]),
               mlines.Line2D([], [], color='#C2344A', lw=1.3), mlines.Line2D([], [], **BARB_HANDLE)]
    labels = ['等溫線，每 2°C  Isotherms', '0°C', BARB_LABEL]
    if 'msl' in f:
        handles.append(mlines.Line2D([], [], color='#D21430', lw=0, marker='$L$', ms=8))
        labels.append('H／L＝地面高低壓中心 Sea-level pressure centers (hPa)')
    return _finish_upper_air(fig, ax, kw, cf, colors, range(-40, 41, 5), '°C', '850 hPa 氣溫與風場 Temperature & Wind',
                             handles, labels, tracks, step, cycle, save_path)


def make_steering_maps(storms: list) -> dict:
    """畫（或沿用）各時距的高空圖 → {'steer': [(標籤, 路徑), ...], 't850': [...]}；失敗的那組是空清單。"""
    import json
    import ecmwf_steering as es
    cycle, tracks = _steer_tracks(storms)
    want = {'cycle': cycle.strftime('%Y%m%d%H') if cycle else None, 'tracks': sorted(tracks), 'model': STEER_MODEL}
    try:
        with open(STEER_MARK, encoding='utf-8') as fh:
            mark = json.load(fh)
    except (OSError, ValueError):
        mark = {}
    path_of = lambda prefix, st: os.path.join(OUTPUT_DIR, f"{prefix}{st:03d}h.png")
    have = {'steer': [(f"+{st} h", path_of(STEER_PREFIX, st)) for st in mark.get('steps', [])],
            't850': [(f"+{st} h", path_of(T850_PREFIX, st)) for st in mark.get('steps850', [])]}
    # 沒有 AIFS 路徑時（cycle 是 None）每輪都會想抓最新一期；3 小時內畫過就不重抓
    same = (cycle is not None and mark.get('cycle') == want['cycle'] and mark.get('tracks') == want['tracks'])
    recent = (cycle is None and not mark.get('tracks') and mark.get('fetched') and
              (datetime.now(timezone.utc) - datetime.fromisoformat(mark['fetched'])).total_seconds() < 3 * 3600)
    if (have['steer'] and all(os.path.exists(p) for v in have.values() for _, p in v)
            and mark.get('model') == STEER_MODEL and mark.get('style') == STEER_STYLE and (same or recent)):
        print(f"[STEER] 沿用 {mark.get('cycle')} 的高空圖")
        return have
    try:
        got = es.fetch(cycle, STEER_RAW)
    except Exception as e:
        if cycle is None:
            raise
        print(f"[STEER] 抓不到 AIFS {cycle:%m/%d %HZ}（{e}），改抓最新一期、不疊路徑")
        got, tracks = es.fetch(None, STEER_RAW), {}
    try:
        fields = es.decode(STEER_RAW)
    finally:
        if os.path.exists(STEER_RAW):
            os.remove(STEER_RAW)
    out, steps = {'steer': [], 't850': []}, {'steer': [], 't850': []}
    for st in sorted(fields):
        for key, prefix, plot, need in (('steer', STEER_PREFIX, plot_steering_map, ()),
                                        ('t850', T850_PREFIX, plot_t850_map, ('t850', 'u850', 'v850'))):
            if any(k not in fields[st] for k in need):
                continue
            out[key].append((f"+{st} h", plot(fields[st], st, got, tracks, path_of(prefix, st))))
            steps[key].append(st)
    for name in os.listdir(OUTPUT_DIR):          # 這期沒有的時距把舊圖清掉
        m = re.match(rf"^({STEER_PREFIX}|{T850_PREFIX})(\d{{3}})h\.png$", name)
        if m and int(m.group(2)) not in steps['steer' if m.group(1) == STEER_PREFIX else 't850']:
            os.remove(os.path.join(OUTPUT_DIR, name))
    with open(STEER_MARK, 'w', encoding='utf-8') as fh:
        json.dump({'cycle': got.strftime('%Y%m%d%H'), 'tracks': sorted(tracks), 'steps': steps['steer'],
                   'steps850': steps['t850'], 'model': STEER_MODEL, 'style': STEER_STYLE,
                   'fetched': datetime.now(timezone.utc).isoformat(timespec='seconds')}, fh)
    print(f"[STEER] 已畫 {got:%m/%d %HZ} 500 hPa {len(out['steer'])} 張、850 hPa {len(out['t850'])} 張"
          f"（疊 {', '.join(sorted(tracks)) or '無'} 路徑）")
    return out


# ── 沿 AIFS 路徑的垂直風切（AIFS-single 200–850 hPa）─────────────────────
# 每顆颱風一張時序圖：沿 AIFS 決定報自己的預報路徑，每 6 小時取颱風中心外 200–800 km 的
# 平均風切（大小與方向）。風場與路徑同一期、同一個模式才一致。
# 一期只抓一次：SHEAR_MARK 記著用的起報時間與颱風，沒變就沿用現有圖檔。
SHEAR_MARK = os.path.join(OUTPUT_DIR, "WP_Shear.json")
SHEAR_RAW = os.path.join("__pycache__", "aifs_shear.grib2")
SHEAR_SUFFIX = "_Shear.png"
SHEAR_STYLE_VERSION = 5            # 改了圖的樣式就加 1：同一期會用存著的數值重畫，不用重新下載
SHEAR_BANDS = [(0, 10, '#E3F4E8', '弱 Low'), (10, 20, '#FCF3D6', '中等 Moderate'), (20, 999, '#FBE1DE', '強 High')]


def _shear_tracks(storms: list) -> tuple:
    """(起報時間或 None, {tid: AIFS-single 路徑})：用最新一期的 AIFS 決定報。"""
    tracks, cycle = {}, None
    for s in storms:
        ddf = s.get('det_df')
        if s.get('model') == 'AIFS' and ddf is not None and not ddf.empty and s.get('det_init_time') is not None:
            it = pd.Timestamp(s['det_init_time'])
            it = it.tz_convert('UTC') if it.tzinfo else it.tz_localize('UTC')
            if cycle is None or it > cycle:
                cycle, tracks = it, {}
            if it == cycle:
                tracks[s['track_id']] = ddf.sort_values('valid_time')
    return (cycle.to_pydatetime() if cycle is not None else None), tracks


def _shear_series(fields: dict, cycle, ddf: pd.DataFrame) -> list:
    """沿路徑每個時距的 [lead, 風切 kt, 方向 °, AIFS 強度 kt|None]；路徑沒到的時距不算。"""
    import ecmwf_shear as esh
    vt = pd.to_datetime(ddf['valid_time'])
    vt = vt.dt.tz_convert('UTC') if vt.dt.tz is not None else vt.dt.tz_localize('UTC')
    lead = (vt - pd.Timestamp(cycle)).dt.total_seconds().to_numpy() / 3600.0
    lons = np.unwrap(np.radians(ddf['lon'].to_numpy(dtype=float))) * 180 / np.pi
    lats = ddf['lat'].to_numpy(dtype=float)
    wind = ddf['wind'].to_numpy(dtype=float) if 'wind' in ddf.columns else np.full(len(ddf), np.nan)
    out = []
    for st in sorted(fields):
        if not (lead.min() - 1e-6 <= st <= lead.max() + 1e-6):
            continue
        la, lo = float(np.interp(st, lead, lats)), float(np.interp(st, lead, lons))
        sh = esh.ring_shear(fields[st], la, lo)
        if sh is None:
            continue
        w = float(np.interp(st, lead, wind)) if np.isfinite(wind).any() else float('nan')
        out.append([int(st), round(sh[0], 1), round(sh[1]), None if not np.isfinite(w) else round(w)])
    return out


def plot_shear_chart(tid: str, name: str, cycle, series: list, save_path: str) -> str:
    lead = [p[0] for p in series]
    shear = [p[1] for p in series]
    fig, ax = plt.subplots(figsize=(10.5, 4.8), facecolor='white')
    top = max(30.0, np.ceil((max(shear) + 6) / 5) * 5)
    for lo, hi, col, lbl in SHEAR_BANDS:
        ax.axhspan(lo, min(hi, top), color=col, zorder=0, lw=0)
        ax.text(1.005, (lo + min(hi, top)) / 2, lbl, transform=ax.get_yaxis_transform(), fontsize=8,
                color=TEXT_MUTED, va='center', ha='left', rotation=90)
    for y in (10, 20):
        ax.axhline(y, color='#9AA7B5', lw=0.8, ls=(0, (4, 3)), zorder=1)
    ax.plot(lead, shear, color=MEAN_COLOR, lw=2.4, zorder=3, solid_capstyle='round')
    ax.scatter(lead, shear, s=34, color=MEAN_COLOR, edgecolors='white', linewidths=1.2, zorder=4)
    # 底部另闢一條灰帶畫箭頭：風切向量指向的方向（從低層風指向高層風），不跟風切很小的點疊在一起
    strip = top * 0.13
    ax.axhspan(-strip, 0, color='#EEF2F6', zorder=0, lw=0)
    ax.axhline(0, color=BOX_EDGE, lw=0.8, zorder=1)
    ya = -strip / 2
    rad = np.radians([p[2] for p in series])
    ax.quiver(lead, [ya] * len(lead), np.sin(rad), np.cos(rad), angles='uv', pivot='middle',
              scale=40, width=0.0032, headwidth=4.5, headlength=4.5, color='#5B6B7C', zorder=4)
    ax.set_xlim(-3, max(lead) + 3)
    ax.set_ylim(-strip, top)
    ax.set_yticks([t for t in ax.get_yticks() if 0 <= t <= top])
    ax.set_ylabel('200–850 hPa 風切 Shear (kt)', color=TEXT_DARK, fontsize=10)
    ticks = [h for h in lead if h % 24 == 0]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"+{h} h\n{pd.Timestamp(cycle) + pd.Timedelta(hours=h):%m/%d %HZ}" for h in ticks],
                       fontsize=8.5, color=TEXT_DARK)
    ax.tick_params(axis='y', labelsize=8.5, colors=TEXT_DARK)
    for sp in ax.spines.values():
        sp.set_color(BOX_EDGE)
    # 不疊 AIFS 強度：0.25° 的 AI 模式解析不出颱風核心，強度常比實際弱很多，放在一起會誤導
    handles = [mlines.Line2D([], [], color=MEAN_COLOR, lw=2.4, marker='o', ms=6, markeredgecolor='white'),
               mlines.Line2D([], [], color='#5B6B7C', lw=0, marker=r'$\rightarrow$', ms=11)]
    labels = ['垂直風切 Vertical wind shear', '風切方向（低層 → 高層）Shear direction']
    leg = ax.legend(handles, labels, loc='upper left', fontsize=8, ncol=2, borderpad=0.6, **LEGEND_KW)
    _style_legend(leg)
    ax.set_title(f"AIFS-single  ·  {tid} ({name})  垂直風切 Vertical Wind Shear", loc='left',
                 fontsize=13.5, fontweight='bold', color=TEXT_DARK, pad=22)
    ax.text(0, 1.015, f"起報 Init {pd.Timestamp(cycle):%Y-%m-%d %HZ}  ·  沿 AIFS 路徑、中心外 200–800 km 平均 along the track, 200–800 km mean  ·  "
            "ECMWF Open Data (CC BY 4.0)", transform=ax.transAxes,
            ha='left', va='bottom', fontsize=8.5, color=TEXT_MUTED)
    _watermark(ax, side='right', top=True)   # 右下是箭頭列，署名改放右上
    plt.savefig(save_path, dpi=140, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    return save_path


def make_shear_charts(storms: list) -> dict:
    """畫（或沿用）每顆颱風的沿路徑風切圖 → {tid: 路徑}；沒有 AIFS 決定報就不畫。"""
    import json
    import ecmwf_shear as esh
    cycle, tracks = _shear_tracks(storms)
    if cycle is None or not tracks:
        print("[SHEAR] 沒有 AIFS 決定報路徑，略過")
        return {}
    names = {}
    for head in _storm_heads(storms):
        jt = (head.get('current_info') or {}).get('jtwc') or {}
        names[head['track_id']] = str(jt.get('name')).title() if jt.get('name') else head['track_id']
    want = {'cycle': cycle.strftime('%Y%m%d%H'), 'tracks': sorted(tracks)}
    paths = {tid: os.path.join(OUTPUT_DIR, f"{tid}{SHEAR_SUFFIX}") for tid in tracks}
    try:
        with open(SHEAR_MARK, encoding='utf-8') as fh:
            mark = json.load(fh)
    except (OSError, ValueError):
        mark = {}
    if (mark.get('cycle') == want['cycle'] and mark.get('tracks') == want['tracks']
            and all(os.path.exists(p) for p in paths.values())):
        if mark.get('style') == SHEAR_STYLE_VERSION:
            print(f"[SHEAR] 沿用 {want['cycle']} 的風切圖")
            return paths
        # 同一期、只是樣式改了：用存著的風切數值重畫
        ser = mark.get('series') or {}
        if all(len(ser.get(t) or []) >= 2 for t in tracks):
            for tid in tracks:
                plot_shear_chart(tid, names.get(tid, tid), cycle, ser[tid], paths[tid])
            mark['style'] = SHEAR_STYLE_VERSION
            with open(SHEAR_MARK, 'w', encoding='utf-8') as fh:
                json.dump(mark, fh)
            print(f"[SHEAR] 以新樣式重畫 {want['cycle']} 的風切圖")
            return paths
    try:
        esh.fetch(cycle, SHEAR_RAW)
        fields = esh.decode(SHEAR_RAW)
    finally:
        if os.path.exists(SHEAR_RAW):
            os.remove(SHEAR_RAW)
    out, series = {}, {}
    for tid, ddf in tracks.items():
        ser = _shear_series(fields, cycle, ddf)
        if len(ser) < 2:
            print(f"[SHEAR] {tid} 路徑太短或在範圍外，略過")
            continue
        out[tid] = plot_shear_chart(tid, names.get(tid, tid), cycle, ser, paths[tid])
        series[tid] = ser
    with open(SHEAR_MARK, 'w', encoding='utf-8') as fh:
        json.dump({**want, 'tracks': sorted(out), 'series': series, 'style': SHEAR_STYLE_VERSION}, fh)
    print(f"[SHEAR] 已畫 {cycle:%m/%d %HZ} AIFS 風切圖：" +
          ", ".join(f"{t}（{min(p[1] for p in v):.0f}–{max(p[1] for p in v):.0f} kt）" for t, v in series.items()))
    return out


# ── 颱風歷史存檔 ───────────────────────────────────────────────────────
# 颱風消散後網頁上它的頁面就不見了；這裡替每顆颱風留一個小 JSON（docs/archive/{tid}.json）：
# JTWC 實況路徑、各模式每一期的系集平均／決定報路徑（每 12 h 一點、到 168 h）與成績單。
# 每輪合併更新，不刪舊資料，所以校驗存檔過了 VERIF_KEEP_DAYS 被清掉之後，存檔裡還留著。
ARCHIVE_DIR = os.path.join(OUTPUT_DIR, 'archive')
ARCHIVE_STEP_H = 12
ARCHIVE_MAX_LEAD = 168


def _archive_points(f: pd.DataFrame) -> list:
    """校驗存檔 → [[lead, lat, lon, wind|None], ...]，每 ARCHIVE_STEP_H 小時一點。"""
    f = f.dropna(subset=['lead_h', 'lat', 'lon']).sort_values('lead_h')
    f = f[(f['lead_h'] <= ARCHIVE_MAX_LEAD)
          & (np.abs(f['lead_h'] / ARCHIVE_STEP_H - np.round(f['lead_h'] / ARCHIVE_STEP_H)) < 1e-3)]
    wind = f['wind'] if 'wind' in f.columns else pd.Series(np.nan, index=f.index)
    return [[int(round(h)), round(float(la), 2), round(float(lo), 2),
             None if pd.isna(w) else int(round(float(w)))]
            for h, la, lo, w in zip(f['lead_h'], f['lat'], f['lon'], wind)]


ARCHIVE_TREND_DIR = os.path.join(ARCHIVE_DIR, 'trend')


def _archive_trends(storms: list) -> dict:
    """把仍在追蹤的颱風的預報趨勢圖複製到 docs/archive/trend/{tid}/，回傳 {tid: [[標籤, 相對路徑], ...]}。

    docs/ 根目錄的趨勢圖在颱風消散後會被清掉；這份複本留在存檔裡，歷史頁還看得到最後一版
    （涵蓋整個生命期的所有期數）。內容沒變就不覆寫，git 才不會每輪都多一份。"""
    import shutil
    out = {}
    for s in storms:
        tid = s.get('track_id')
        for lbl, src in ((s.get('ens_name') or s.get('model'), s.get('trend_path')),
                         (s.get('det_name'), s.get('det_trend_path'))):
            if not (tid and lbl and src and os.path.exists(src)):
                continue
            slug = re.sub(r'[^A-Za-z0-9.-]+', '_', lbl).strip('_')
            rel = f"trend/{tid}/{slug}.png"
            dst = os.path.join(ARCHIVE_DIR, rel)
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(src, 'rb') as a:
                    new = a.read()
                old = open(dst, 'rb').read() if os.path.exists(dst) else None
                if new != old:
                    shutil.copyfile(src, dst)
                out.setdefault(tid, []).append([lbl, rel])
            except OSError as e:
                print(f"[ARCHIVE] 警告: 複製 {src} 失敗: {e}")
    return out


# ── 成績單（颱風結束後的成績總表，PNG）──────────────────────────────────────
# 颱風消散後替它畫一張「誰最準」的總表，放在歷史頁該颱風最上面，也方便分享。
# 排名用同質樣本（每個模式比的是同一批預報）的路徑誤差：各預報時數先算「比當時最好的
# 模式多出幾 %」，再對 24–120 h 取平均，長時距誤差大不會一個人說了算。
# 官方預報（各自用自己的定位校驗）另列一區，不跟模式一起排名，只在彼此之間比。
SHOWDOWN_LEADS = [24, 48, 72, 96, 120]
SHOWDOWN_STYLE = 4                    # 改了圖的樣式就加 1，已結束的颱風會重畫
SHOWDOWN_OFFICIAL = ('JTWC', 'JMA', 'CWA')
SHOWDOWN_MIN_N = 3
_SD_MEDAL = {1: '#E0B33A', 2: '#AEB8C2', 3: '#C58A5A'}


def _sd_heat(rel: float) -> str:
    """0（最好）→ 1（最差）：綠 → 黃 → 紅（與網頁校驗表同一組顏色）。"""
    stops = [(0.0, (46, 158, 91)), (0.5, (224, 180, 58)), (1.0, (217, 70, 58))]
    rel = min(max(float(rel), 0.0), 1.0)
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if rel <= b:
            t = (rel - a) / (b - a)
            return '#%02x%02x%02x' % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))
    return '#d9463a'


def _sd_get(d: dict, m: str, ld: int):
    v = (d.get(m) or {})
    return v.get(str(ld)) or v.get(ld)


def _sd_rank(track: dict, intd: dict, models: list) -> list:
    """依「各時數比最好的多幾 %、再平均」排序；至少 3 個時數有資料才排。"""
    best = {}
    for ld in SHOWDOWN_LEADS:
        vals = [v[0] for m in models if (v := _sd_get(track, m, ld)) and v[1] >= SHOWDOWN_MIN_N]
        if vals:
            best[ld] = min(vals)
    rows = []
    for m in models:
        rel = [v[0] / best[ld] for ld in best if (v := _sd_get(track, m, ld)) and v[1] >= SHOWDOWN_MIN_N and best[ld] > 0]
        if len(rel) < 3:
            continue
        iv = [v for ld in SHOWDOWN_LEADS if (v := _sd_get(intd, m, ld)) and v[1] >= SHOWDOWN_MIN_N]
        bs = [v[2] for v in iv if len(v) > 2 and v[2] is not None]
        rows.append({'m': m, 'score': float(np.mean(rel)) - 1.0,
                     'int': float(np.mean([v[0] for v in iv])) if iv else None,
                     'bias': float(np.mean(bs)) if bs else None})
    return sorted(rows, key=lambda r: r['score'])


def plot_error_showdown(tid: str, data: dict, save_path: str) -> str | None:
    """畫成績單；同質樣本裡能排名的模式少於 3 個時回 None。

    官方預報（JTWC／JMA／CWA）在下方另一區，彼此比（官方同質樣本 card['off']，至少兩家）；
    沒有那份樣本的舊存檔照列全部樣本的數字、不排名。"""
    from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
    card = data.get('card') or {}
    hom = card.get('homog') or {}
    inth = (card.get('int') or {}).get('homog') or {}
    det = set(data.get('det') or [])
    rows = _sd_rank(hom, inth, [m for m in hom if m not in SHOWDOWN_OFFICIAL])
    if len(rows) < 3:
        return None
    off = card.get('off') or {}
    off_rows = _sd_rank(off.get('track') or {}, off.get('int') or {}, list(off.get('track') or {})) if off else []
    off_ranked = len(off_rows) >= 2
    if off_ranked:
        off_track = off.get('track') or {}
    else:
        off_track = card.get('all') or {}
        inta = (card.get('int') or {}).get('all') or {}
        off_rows = []
        for m in [m for m in SHOWDOWN_OFFICIAL if m in off_track]:
            iv = [v for ld in SHOWDOWN_LEADS if (v := _sd_get(inta, m, ld)) and v[1] >= SHOWDOWN_MIN_N]
            bs = [v[2] for v in iv if len(v) > 2 and v[2] is not None]
            off_rows.append({'m': m, 'score': None, 'int': float(np.mean([v[0] for v in iv])) if iv else None,
                             'bias': float(np.mean(bs)) if bs else None})

    # 版面：寬 12 單位（英吋）
    RH = 0.56                          # 每列高度：格子裡有兩行字（數值＋小字）時上下才留得出空
    n_rows = len(rows) + (len(off_rows) + 1 if off_rows else 0)
    H = 2.35 + RH * (n_rows + 1) + 0.65
    fig = plt.figure(figsize=(12, H), facecolor='white')
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 12); ax.set_ylim(H, 0); ax.axis('off')
    X_RANK, X_NAME, X_C0, CW = 0.62, 1.0, 3.55, 1.08
    X_OV = X_C0 + CW * len(SHOWDOWN_LEADS) + 0.12
    OV_W = 1.75
    X_INT = X_OV + OV_W + 0.12
    INT_W = 12 - 0.45 - X_INT

    # 標題
    name = data.get('name') or tid
    first, last = data.get('first'), data.get('last')
    dates = (f"{pd.Timestamp(first):%Y-%m-%d} – {pd.Timestamp(last):%m-%d}" if first and last else '')
    n24 = (_sd_get(hom, rows[0]['m'], 24) or [None, None])[1]
    ax.text(0.45, 0.62, f"{name}  ({tid})", fontsize=22, fontweight='bold', color=TEXT_DARK, va='baseline')
    ax.text(11.55, 0.62, '成績單 Report Card', fontsize=22, fontweight='bold', color='#B8860B', va='baseline', ha='right')
    sub = '  ·  '.join(x for x in (dates, f"巔峰 peak {data['peak']} kt" if data.get('peak') else '',
                                   '平均路徑誤差，對照 JTWC 定位 mean track error vs JTWC positions',
                                   f"同質樣本 same {n24} forecasts for every model at 24 h" if n24 else '') if x)
    ax.text(0.45, 1.02, sub, fontsize=9.5, color=TEXT_MUTED, va='baseline')

    # 表頭
    y = 1.62
    hdr = dict(fontsize=9.5, color=TEXT_MUTED, fontweight='bold', va='center')
    ax.text(X_RANK, y - 0.06, '名次', ha='center', **hdr)
    ax.text(X_RANK, y + 0.16, 'Rank', ha='center', fontsize=7.5, color=TEXT_MUTED, va='center')
    ax.text(X_NAME, y, '模式 Model', ha='left', **hdr)
    for i, ld in enumerate(SHOWDOWN_LEADS):
        n = (_sd_get(hom, rows[0]['m'], ld) or [None, None])[1]
        ax.text(X_C0 + CW * (i + 0.5), y - 0.06, f"{ld} h", ha='center', **hdr)
        if n:
            ax.text(X_C0 + CW * (i + 0.5), y + 0.16, f"n={n}", ha='center', fontsize=7.5, color=TEXT_MUTED, va='center')
    ax.text(X_OV + OV_W / 2, y - 0.06, '總成績 Overall', ha='center', **hdr)
    ax.text(X_OV + OV_W / 2, y + 0.16, '落後第一名 behind the best', ha='center', fontsize=7.5, color=TEXT_MUTED, va='center')
    ax.text(X_INT + INT_W / 2, y - 0.06, '強度 |e|', ha='center', **hdr)
    ax.text(X_INT + INT_W / 2, y + 0.16, 'Wind, kt (bias)', ha='center', fontsize=7.5, color=TEXT_MUTED, va='center')
    ax.plot([0.45, 11.55], [y + 0.34, y + 0.34], color=BOX_EDGE, lw=1.0)

    def cell(x, yc, w, color, txt, fg, sub=None):
        ax.add_patch(FancyBboxPatch((x + 0.05, yc - RH / 2 + 0.04), w - 0.1, RH - 0.08,
                                    boxstyle='round,pad=0,rounding_size=0.08', fc=color, ec='none'))
        ax.text(x + w / 2, yc - (0.075 if sub else 0), txt, ha='center', va='center', fontsize=10.5, fontweight='bold', color=fg)
        if sub:
            ax.text(x + w / 2, yc + 0.125, sub, ha='center', va='center', fontsize=7, color=fg, alpha=0.85)

    def fg_for(hexc):
        r_, g_, b_ = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
        return '#16324F' if 0.299 * r_ + 0.587 * g_ + 0.114 * b_ > 150 else 'white'

    def bias_txt(b):
        return f"({b:+.0f})".replace('-', '−') if b is not None else None

    def draw_group(group, track, y, ranked=True, show_n=False):
        """畫一組列（模式或官方）；顏色與名次只在組內比。回傳下一列的 y。"""
        lo_hi = {}
        for ld in SHOWDOWN_LEADS:
            vals = [v[0] for r in group if (v := _sd_get(track, r['m'], ld))]
            lo_hi[ld] = (min(vals), max(vals)) if vals else None
        scores = [r['score'] for r in group if r['score'] is not None]
        # 顏色與長條要差得夠多才變紅：分母至少是最好值的一半（長條至少 50%），
        # 只有三家的官方區差 1、2 kt 時才不會一綠一紅
        smax = max(max(scores) if scores else 0, 0.5)
        span = lambda lo, hi: max(hi - lo, 0.5 * lo, 1e-9)
        ints = [r['int'] for r in group if r['int'] is not None]
        ilo, ihi = (min(ints), max(ints)) if ints else (0, 1)
        for k, r in enumerate(group, start=1):
            if ranked and k == 1:
                ax.add_patch(Rectangle((0.45, y - RH / 2), 11.1, RH, fc='#FFF6DC', ec='none', zorder=0))
            if ranked and k in _SD_MEDAL:
                ax.add_patch(Circle((X_RANK, y), 0.17, fc=_SD_MEDAL[k], ec='white', lw=1.5, zorder=2))
                ax.text(X_RANK, y, str(k), ha='center', va='center', fontsize=10.5, fontweight='bold', color='white', zorder=3)
            elif ranked:
                ax.text(X_RANK, y, str(k), ha='center', va='center', fontsize=10.5, color=TEXT_MUTED)
            ax.text(X_NAME, y - (0.06 if r['m'] in det else 0), r['m'], ha='left', va='center', fontsize=11.5,
                    fontweight='bold', color=TEXT_DARK)
            if r['m'] in det:
                ax.text(X_NAME, y + 0.15, '單一預報 single run', ha='left', va='center', fontsize=7, color=TEXT_MUTED)
            for i, ld in enumerate(SHOWDOWN_LEADS):
                v = _sd_get(track, r['m'], ld)
                if not v:
                    ax.text(X_C0 + CW * (i + 0.5), y, '—', ha='center', va='center', color=TEXT_MUTED)
                    continue
                sub_n = f"n={v[1]}" if show_n else None
                if ranked:
                    lo, hi = lo_hi[ld]
                    c = _sd_heat((v[0] - lo) / span(lo, hi))
                    cell(X_C0 + CW * i, y, CW, c, f"{v[0]:.0f}", fg_for(c), sub=sub_n)
                else:
                    cell(X_C0 + CW * i, y, CW, '#E9EEF3', f"{v[0]:.0f}", TEXT_DARK, sub=sub_n)
            if ranked and r['score'] is not None:
                frac = r['score'] / smax
                c = _sd_heat(frac)
                ax.add_patch(FancyBboxPatch((X_OV + 0.05, y - 0.12), max(0.08, (OV_W - 0.75) * frac), 0.24,
                                            boxstyle='round,pad=0,rounding_size=0.06', fc=c, ec='none'))
                pct = r['score'] * 100       # 10% 以下多一位小數，名次相鄰的才分得出先後
                ax.text(X_OV + OV_W - 0.05, y, '第一 best' if pct < 0.05 else (f"+{pct:.1f}%" if pct < 10 else f"+{pct:.0f}%"),
                        ha='right', va='center', fontsize=10.5, fontweight='bold', color=TEXT_DARK)
            if r['int'] is not None:
                if ranked:
                    c = _sd_heat((r['int'] - ilo) / span(ilo, ihi))
                    cell(X_INT, y, INT_W, c, f"{r['int']:.0f}", fg_for(c), sub=bias_txt(r['bias']))
                else:
                    cell(X_INT, y, INT_W, '#E9EEF3', f"{r['int']:.0f}", TEXT_DARK, sub=bias_txt(r['bias']))
            y += RH
        return y

    y = draw_group(rows, hom, 2.2 + RH / 2)

    if off_rows:
        y += 0.12
        ax.text(X_NAME, y, '官方預報 Official', ha='left', va='center', fontsize=10, fontweight='bold', color=TEXT_DARK)
        note = ('彼此排名，各以自己的定位校驗 ranked among themselves, each vs its own positions, same forecasts'
                if off_ranked else '各以自己的定位校驗，不排名 each vs its own positions, all forecasts, not ranked')
        ax.text(X_NAME + 1.75, y, note, ha='left', va='center', fontsize=8, color=TEXT_MUTED)
        ax.plot([0.45, 11.55], [y + RH / 2 - 0.02, y + RH / 2 - 0.02], color=BOX_EDGE, lw=0.8)
        y += RH
        y = draw_group(off_rows, off_track, y, ranked=off_ranked, show_n=True)

    ax.text(0.45, H - 0.64, "路徑誤差單位 km，越低越好  ·  總成績＝24–120 h 平均落後第一名多少  ·  "
            "強度 |e|＝24–120 h 風速平均絕對誤差（括號是偏差：+ 偏強、− 偏弱）",
            fontsize=7.8, color=TEXT_MUTED, va='center')
    ax.text(0.45, H - 0.42, "Track error in km, lower is better  ·  Overall = how far behind the best each one was, "
            "averaged over 24–120 h  ·  Intensity |e| = mean absolute wind error 24–120 h (bias: + too strong, − too weak)",
            fontsize=7.8, color=TEXT_MUTED, va='center')
    ax.text(11.55, H - 0.18, 'By Pillar', fontsize=7.5, style='italic', color=TEXT_MUTED, ha='right', va='center')
    plt.savefig(save_path, dpi=200, facecolor='white')
    plt.close(fig)
    off_win = f"，官方第一名 {off_rows[0]['m']}" if off_ranked else ''
    print(f"[SHOWDOWN] 已儲存成績單：{save_path}（第一名 {rows[0]['m']}，{len(rows)} 個模式{off_win}）")
    return save_path


def update_storm_archive(storms: list, card: dict) -> None:
    """把每顆有 JTWC 實況的颱風合併寫進 docs/archive/{tid}.json（見上方說明）。"""
    import json
    fdir, odir = os.path.join(VERIF_DIR, 'fcst'), os.path.join(VERIF_DIR, 'obs')
    if not os.path.isdir(odir):
        return
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    active = {s['track_id'] for s in storms}
    names = {}
    for s in storms:
        nm = ((s.get('current_info') or {}).get('jtwc') or {}).get('name')
        if nm:
            names[s['track_id']] = str(nm).title()
    det_models = {s.get('det_name') for s in storms if s.get('det_name')}
    trends = _archive_trends(storms)
    fnames = sorted(os.listdir(fdir)) if os.path.isdir(fdir) else []
    season = []      # 逐年校驗總表（歷史頁「2026 年颱風季」）：每顆颱風 48／72 小時同質樣本的路徑誤差
    for oname in sorted(os.listdir(odir)):
        if not oname.endswith('.csv'):
            continue
        tid = oname[:-4]
        path = os.path.join(ARCHIVE_DIR, f"{tid}.json")
        try:
            with open(path, encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {'id': tid, 'obs': [], 'fcst': {}, 'det': []}
        try:
            o = pd.read_csv(os.path.join(odir, oname))
        except Exception:
            continue
        obs = {r[0]: r for r in data.get('obs', [])}
        for t, la, lo, w in zip(o['time'], o['lat'], o['lon'], o.get('wind', pd.Series(np.nan, index=o.index))):
            obs[str(t)] = [str(t), round(float(la), 2), round(float(lo), 2),
                           None if pd.isna(w) else int(round(float(w)))]
        data['obs'] = [obs[k] for k in sorted(obs)]
        fc = data.setdefault('fcst', {})
        for name in fnames:
            m = re.match(rf"(.+)_{re.escape(tid)}_(\d{{10}})\.csv$", name)
            if not m:
                continue
            model = VERIF_LEGACY_NAMES.get(m.group(1).replace('~', ' '), m.group(1).replace('~', ' '))
            if model == 'JTWC':
                continue
            try:
                pts = _archive_points(pd.read_csv(os.path.join(fdir, name)))
            except Exception:
                continue
            if len(pts) >= 2:
                fc.setdefault(model, {})[m.group(2)] = pts
        if tid in names:
            data['name'] = names[tid]
        data['det'] = sorted(set(data.get('det', [])) | (det_models & set(fc)))
        if card.get(tid):
            data['card'] = card[tid]
        if trends.get(tid):
            # 新的一輪有哪些模式就以它為準；之前有、這輪沒畫的模式（例如晚加入的）照舊保留
            have = {lbl: rel for lbl, rel in data.get('trends', [])
                    if os.path.exists(os.path.join(ARCHIVE_DIR, rel))}
            have.update({lbl: rel for lbl, rel in trends[tid]})
            order = [lbl for lbl, _ in trends[tid]] + [lbl for lbl in have if lbl not in dict(trends[tid])]
            data['trends'] = [[lbl, have[lbl]] for lbl in order]
        winds = [r[3] for r in data['obs'] if r[3] is not None]
        data['peak'] = max(winds) if winds else None
        data['first'], data['last'] = (data['obs'][0][0], data['obs'][-1][0]) if data['obs'] else (None, None)
        data['active'] = tid in active
        # 颱風結束後畫成績單；成績或樣式變了才重畫（已結束的颱風成績幾乎不再變）
        if not data['active'] and data.get('card'):
            import hashlib
            sig = hashlib.sha1(json.dumps([data['card'], data.get('name'), data.get('peak'), sorted(data.get('det', [])),
                                           SHOWDOWN_STYLE], sort_keys=True).encode()).hexdigest()[:12]
            rel = f"{tid}_showdown.png"
            if data.get('showdown_sig') != sig or not os.path.exists(os.path.join(ARCHIVE_DIR, rel)):
                try:
                    if plot_error_showdown(tid, data, os.path.join(ARCHIVE_DIR, rel)):
                        data['showdown'], data['showdown_sig'] = rel, sig
                except Exception as e:
                    print(f"[SHOWDOWN] {tid} 成績單失敗，略過: {e}")
        try:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, separators=(',', ':'), ensure_ascii=False)
        except OSError as e:
            print(f"[ARCHIVE] 警告: 寫入 {path} 失敗: {e}")
        hom = (card.get(tid) or {}).get('homog') or {}
        season.append({'id': tid, 'name': data.get('name'), 'first': data.get('first'), 'last': data.get('last'),
                       'active': data['active'], 'peak': data.get('peak'),
                       'h': {str(h): {m: v for m, d in hom.items() if (v := d.get(h) or d.get(str(h)))} for h in (48, 72)}})
    # 每一年：該年所有颱風合計的成績單＋每顆颱風的誤差。分年存，跨年後才不會把去年的颱風算進今年
    try:
        with open(os.path.join(ARCHIVE_DIR, '_season.json'), 'w', encoding='utf-8') as fh:
            json.dump({'det': sorted(det_models),
                       'years': {y: {'all': card.get(f'_y{y}') or {},
                                     'storms': sorted((e for e in season if e['id'][-4:] == y), key=lambda e: e.get('last') or '')}
                                 for y in sorted({e['id'][-4:] for e in season})}},
                      fh, separators=(',', ':'), ensure_ascii=False)
    except OSError as e:
        print(f"[ARCHIVE] 警告: 寫入 _season.json 失敗: {e}")


# ── 互動式地圖資料 ───────────────────────────────────────────────────────
# 每顆颱風一個 JSON：各模式成員路徑（每 6 h 一點）與系集平均，給網頁的 Leaflet 地圖。
# 每點為 [lat, lon, 風速 kt 或 null, 預報時數]；座標取到 0.01°，檔案才不會太大。
def _track_points(g: pd.DataFrame, init_time, step_h: float = 6.0) -> list:
    g = g.sort_values('valid_time')
    lead = (pd.to_datetime(g['valid_time']) - pd.to_datetime(init_time)).dt.total_seconds() / 3600.0
    keep = (np.abs(lead / step_h - np.round(lead / step_h)) < 1e-3).to_numpy()
    wind = (g['wind'] if 'wind' in g.columns else pd.Series(np.nan, index=g.index)).to_numpy()
    out = []
    for la, lo, w, h in zip(g['lat'].to_numpy()[keep], g['lon'].to_numpy()[keep],
                            wind[keep], lead.to_numpy()[keep]):
        out.append([round(float(la), 2), round(float(lo), 2),
                    None if pd.isna(w) else int(round(float(w))), int(round(float(h)))])
    return out


def _run_stamp(t) -> str:
    return pd.Timestamp(t).strftime('%Y%m%d%H')


def _archive_tracks(tid: str, init, model: str, fields: dict) -> None:
    """把某模式某一期的路徑點併進 {tid}_Tracks_{YYYYMMDDHH}.json（同一期各模式共用一個檔）。

    只更新給的欄位：決定報比系集早一期上架時，先只寫決定報，系集到了再補成員與平均。
    """
    import json
    path = os.path.join(OUTPUT_DIR, f"{tid}_Tracks_{_run_stamp(init)}.json")
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {'track_id': tid, 'init': pd.Timestamp(init).strftime('%Y-%m-%dT%H:00:00Z'), 'models': {}}
    data['models'].setdefault(model, {}).update(fields)
    try:
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, separators=(',', ':'))
    except OSError as e:
        print(f"[HISTORY] 警告: 寫入 {path} 失敗: {e}")


def write_tracks_json(storms: list) -> None:
    """依颱風合併各模式資料寫成 {tid}_Tracks.json，路徑掛在該颱風第一個 storm dict。

    另把各模式這一期的路徑點存進每期一個的 {tid}_Tracks_{YYYYMMDDHH}.json，留最新
    MAP_HISTORY_RUNS + 1 期，期數清單寫在 runs，互動地圖可整排模式一起切到同一期。
    """
    import json
    for tid in dict.fromkeys(s['track_id'] for s in storms):
        group = [s for s in storms if s['track_id'] == tid and s.get('track_points')]
        if not group:
            continue
        for s in group:
            tp = s['track_points']
            fields = {'members': tp['members'], 'mean': tp['mean']}
            # 城市侵襲機率（只留百分比）也存進每期檔：網頁拿上一期來算「跟上一報比變了什麼」
            cs = s.get('city_strike') or {}
            fields['city'] = {k: v.get('p') for k, v in cs.items() if isinstance(v, dict) and v.get('p') is not None}
            if tp.get('det'):
                det_fields = {'det': tp['det'], 'det_name': tp.get('det_name')}
                if _run_stamp(tp['det_init']) == _run_stamp(s['init_time']):
                    fields.update(det_fields)
                else:
                    _archive_tracks(tid, tp['det_init'], s['model'], det_fields)
            _archive_tracks(tid, s['init_time'], s['model'], fields)
        run_re = re.compile(rf"^{tid}_Tracks_(\d{{10}})\.json$")
        stamps = sorted((m.group(1) for m in map(run_re.match, os.listdir(OUTPUT_DIR)) if m), reverse=True)
        for old in stamps[MAP_HISTORY_RUNS + 1:]:
            try:
                os.remove(os.path.join(OUTPUT_DIR, f"{tid}_Tracks_{old}.json"))
            except OSError as e:
                print(f"[HISTORY] 警告: 移除 {tid}_Tracks_{old}.json 失敗: {e}")
        data = {'track_id': tid,
                'init': pd.to_datetime(group[0]['init_time']).strftime('%Y-%m-%dT%H:%M:%SZ'),
                'models': {s['model']: s['track_points'] for s in group},
                'inits': {s['model']: pd.to_datetime(s['init_time']).strftime('%Y-%m-%dT%H:%M:%SZ')
                          for s in group},
                'runs': [datetime.strptime(x, '%Y%m%d%H').strftime('%Y-%m-%dT%H:00:00Z')
                         for x in stamps[:MAP_HISTORY_RUNS + 1]]}
        path = os.path.join(OUTPUT_DIR, f"{tid}_Tracks.json")
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, separators=(',', ':'))
        next(s for s in storms if s['track_id'] == tid)['tracks_json'] = path


def plot_forecast_map(df: pd.DataFrame, mean_df: pd.DataFrame, init_time: pd.Timestamp, track_id: str, save_path: str, model_name: str = "WN2-C r2", det_df: pd.DataFrame | None = None, det_label: str | None = None, mean_name: str | None = None, max_h: int | None = None):
    """將各 Ensemble member 的預報路徑畫在地圖上，並標示 Ensemble 平均路徑。

    det_df 有值時（ECMWF／AIFS）再疊一條決定報路徑；det_label 是圖例文字。
    max_h 有值時只畫起報後 max_h 小時內（網頁「0～120 小時」那張），範圍跟著縮小。
    """
    if max_h is not None:
        t_end = pd.Timestamp(init_time) + pd.Timedelta(hours=max_h)
        df = df[df['valid_time'] <= t_end]
        mean_df = mean_df[mean_df['valid_time'] <= t_end]
        if det_df is not None and not det_df.empty:
            det_df = det_df[det_df['valid_time'] <= t_end]
        if df.empty or mean_df.empty:
            return None
    has_det = det_df is not None and not det_df.empty
    # 計算範圍（處理國際換日線）；決定報可能比系集跑得更遠，一併納入
    all_lons = list(df['lon']) + list(mean_df['lon'])
    all_lats = list(df['lat']) + list(mean_df['lat'])
    if has_det:
        all_lons += list(det_df['lon'])
        all_lats += list(det_df['lat'])
    extent, use_360 = _auto_extent(all_lats, all_lons, pad_deg=3)
    min_lon, max_lon, min_lat, max_lat = extent
    if min_lat == max_lat:
        min_lat -= 2; max_lat += 2
    if min_lon == max_lon:
        min_lon -= 2; max_lon += 2
    extent = _fit_extent_to_aspect((min_lon, max_lon, min_lat, max_lat), FIG_AR, use_360)

    cone_stop_fh = _compute_cone_stop_fh(df, init_time)
    if cone_stop_fh is not None:
        cone_stop_time = init_time + pd.to_timedelta(cone_stop_fh, unit='h')
        mean_plot_df = mean_df[mean_df['valid_time'] <= cone_stop_time].copy()
    else:
        mean_plot_df = mean_df.copy()

    # 建立畫布：有 Cartopy 用地圖投影，否則退回簡易經緯度圖；
    # 之後的繪圖程式碼透過 kw（transform）共用同一份。
    if HAS_CARTOPY:
        fig = plt.figure(figsize=(10, 7), facecolor='white')
        # 跨越換日線時，使用中心在 180° 的投影
        proj = ccrs.PlateCarree(central_longitude=180) if use_360 else ccrs.PlateCarree()
        ax = plt.axes(projection=proj)
        _setup_basemap(ax, extent)
        kw = dict(transform=ccrs.PlateCarree())
    else:
        fig = plt.figure(figsize=(FIG_W, FIG_H), dpi=FIG_DPI, facecolor='white')
        ax = fig.add_subplot(111)
        _setup_plain_axes(ax, extent)
        kw = {}

    # 每個 member：依強度著色的細線
    for _sid, g in df.groupby("sample"):
        _draw_member_track(ax, g.sort_values('valid_time'), use_360, kw,
                           lw=0.9, alpha=0.75)

    # 起始位置星形標記
    if not mean_df.empty:
        init_pt = mean_df.sort_values('valid_time').iloc[0]
        init_lon_star = _normalize_lon_values([init_pt['lon']], use_360=use_360)[0]
        _draw_init_marker(ax, init_lon_star, init_pt['lat'], kw, scale=1.0)

    # 平均路徑（紅線）與 24h 標記（紅色方塊）及標註
    mean_lons = _normalize_lon_values(mean_plot_df["lon"].to_numpy(), use_360=use_360)
    mean_lats = mean_plot_df["lat"].to_numpy()
    for seg_lon, seg_lat in _split_track_segments(mean_lons, mean_lats):
        # 先鋪一層白色描邊：平均路徑穿過密集的成員點時才不會被淹沒
        ax.plot(seg_lon, seg_lat, color='white', lw=4.6, alpha=0.7,
                solid_capstyle='round', zorder=2.0, **kw)
        ax.plot(seg_lon, seg_lat, color=MEAN_COLOR, lw=2.8,
                solid_capstyle='round', zorder=2.2, **kw)
    last_mean_pt = mean_plot_df.sort_values('valid_time').iloc[-1]
    last_mean_lon = _normalize_lon_values([last_mean_pt['lon']], use_360=use_360)[0]
    last_fh = int(round((last_mean_pt['valid_time'] - init_time).total_seconds() / 3600.0))
    last_intensity = _format_intensity_label(last_mean_pt.get('wind', np.nan))
    ax.scatter([last_mean_lon], [last_mean_pt['lat']], marker='o', color=MEAN_COLOR, s=66,
               ec='white', zorder=5, linewidth=1.4, **kw)
    ax.text(last_mean_lon + LABEL_OFFSET,
            last_mean_pt['lat'] + LABEL_OFFSET, f'+{last_fh}h\n{last_intensity}',
            fontsize=6.5, color=TEXT_DARK, fontweight='bold', zorder=6,
            bbox=_label_box(), clip_on=True, **kw)
    pts_24h_mean = get_24h_markers(mean_plot_df, init_time)
    if not pts_24h_mean.empty:
        marker_lons = _normalize_lon_values(pts_24h_mean['lon'].to_numpy(), use_360=use_360)
        ax.scatter(marker_lons, pts_24h_mean['lat'], marker='o', s=42, facecolors='white',
                   edgecolors=MEAN_COLOR, linewidths=1.4, zorder=5, **kw)
        # +24h、+48h… 文字標籤（白色描邊，壓在成員點上仍讀得到）
        for i, (_, pt) in enumerate(pts_24h_mean.iterrows()):
            fh = int((pt['valid_time'] - init_time).total_seconds() / 3600)
            if (fh == 0 or last_fh - fh < 24
                    or np.hypot(marker_lons[i] - last_mean_lon, pt['lat'] - last_mean_pt['lat'])
                    < END_LABEL_CLEAR_DEG):
                continue
            ax.text(marker_lons[i] + 0.4, pt['lat'] + 0.4, f'+{fh}h',
                    fontsize=6.5, color=TEXT_DARK, fontweight='bold', zorder=6,
                    path_effects=[mpe.withStroke(linewidth=2.2, foreground='white')],
                    clip_on=True, **kw)
        # 右下角摘要框
        summary = build_24h_summary(pts_24h_mean, init_time)
        if summary:
            n_lines = len(summary.splitlines())
            y_anchor = 0.27 + min(n_lines, 8) * 0.015
            ax.text(0.985, y_anchor, summary, transform=ax.transAxes, fontsize=7,
                    ha='right', va='bottom', color=TEXT_DARK, linespacing=1.35,
                    bbox=_label_box(0.94), zorder=6)

    # 決定報路徑（畫在平均路徑之後，才不會被平均路徑的白色描邊蓋掉）
    if has_det:
        _draw_det_track(ax, det_df, init_time, use_360, kw)

    # 圖例
    _track_source_legend(ax, mean_name or model_name, fontsize=9, ms=11,
                         det_label=det_label if has_det else None)


    n_members = int(df['sample'].nunique()) if 'sample' in df.columns else 0
    init_str = pd.to_datetime(init_time).strftime('%Y-%m-%d %H:%M UTC')
    _set_map_titles(ax,
                    f"{model_name}  ·  {track_id}  系集路徑預報 Ensemble Track Forecast" + (f"  ·  0–{max_h} h" if max_h else ""),
                    f"起報 Init {init_str}" + (f"  ·  {n_members} 個成員 members" if n_members else ""),
                    main_size=15, right_size=9)
    _watermark(ax, side='right')
    plt.tight_layout(pad=0.6)
    plt.savefig(save_path, dpi=FIG_DPI, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    print(f"[INFO] 已儲存地圖：{save_path}")
    return save_path


# ── 暴風圈預報圖（仿 JTWC 警報圖）──────────────────────────────────────────
# 成員帶四象限 34／50／64 kt 暴風半徑的模式都畫（有幾種就畫幾種）：WeatherNext 的 CSV 本來就有，
# ECMWF（BUFR，ecmwf_bufr.py）與 NOAA（ATCF，noaa_atcf.py）讀檔時也存成同樣的欄名。
# 路徑用系集平均；半徑取各時刻成員的中位數（未達該風速的成員算 0），每 12 小時在
# 系集平均位置畫一組四象限暴風圈外框（像 JTWC 警報圖），現在的那組加粗並填色。
WIND_RADII_LEVELS = [            # (kt, 填色, 透明度, 外框色)
    (34, '#F2C14E', 0.40, '#B8860B'),
    (50, '#F08A3C', 0.50, '#B4501A'),
    (64, '#D9463A', 0.55, '#8E2318'),
]
WIND_RADII_MAX_H = 120
WIND_RADII_STEP_H = 12           # 每幾小時畫一組暴風圈（6 h 太擠）
_RADII_QUAD = ('ne', 'se', 'sw', 'nw')


def _radii_cols(df: pd.DataFrame, kt: int) -> list | None:
    cols = [f'radius_{kt}_knot_winds_{q}_km' for q in _RADII_QUAD]
    if all(c in df.columns for c in cols) and (df[cols].fillna(0) > 0).any().any():
        return cols
    return None


def _quadrant_ring(lon: float, lat: float, r_ne: float, r_se: float, r_sw: float, r_nw: float, n: int = 10):
    """四象限半徑（km）→ 外圈頂點 (lons, lats)；四個都是 0 回 None。

    角度以東為 0°、逆時針：NE 0–90、NW 90–180、SW 180–270、SE 270–360，相鄰象限半徑不同處
    沿徑向接起來（JTWC 警報圖上那種有稜角的暴風圈）。"""
    if max(r_ne, r_se, r_sw, r_nw) <= 0:
        return None
    coslat = max(np.cos(np.radians(lat)), 0.2)
    xs, ys = [], []
    for a0, a1, r in ((0, 90, r_ne), (90, 180, r_nw), (180, 270, r_sw), (270, 360, r_se)):
        a = np.radians(np.linspace(a0, a1, n))
        xs.append(lon + r * np.cos(a) / (111.0 * coslat))
        ys.append(lat + r * np.sin(a) / 111.0)
    return np.concatenate(xs), np.concatenate(ys)


def plot_wind_radii_map(df: pd.DataFrame, mean_df: pd.DataFrame, init_time, track_id: str, save_path: str,
                        model_name: str, mean_name: str | None = None, max_h: int = WIND_RADII_MAX_H) -> str | None:
    """暴風圈預報圖；成員資料沒有暴風半徑時回 None。"""
    if not HAS_CARTOPY or df is None or df.empty or mean_df is None or mean_df.empty:
        return None
    levels = [(kt, cols, *sty) for kt, *sty in WIND_RADII_LEVELS if (cols := _radii_cols(df, kt))]
    if not levels or levels[0][0] != 34:
        return None
    init_time = pd.Timestamp(init_time)
    t_end = init_time + pd.Timedelta(hours=max_h)
    m = mean_df[mean_df['valid_time'] <= t_end].dropna(subset=['lat', 'lon']).sort_values('valid_time')
    if len(m) < 2:
        return None
    mh = ((m['valid_time'] - init_time).dt.total_seconds() / 3600).to_numpy()
    all_cols = [c for _, cols, *_ in levels for c in cols]
    sub = df[df['valid_time'] <= t_end].copy()
    sub[all_cols] = sub[all_cols].fillna(0).clip(lower=0)
    med = sub.groupby('valid_time')[all_cols].median().sort_index()
    rh = ((med.index - init_time).total_seconds() / 3600).to_numpy()
    n_members = int(sub['sample'].nunique()) if 'sample' in sub.columns else 0

    # 逐小時內插路徑與半徑；經度先展開，跨換日線也連續
    hh = np.arange(0, mh.max() + 1e-6, 1.0)
    lon_u = np.degrees(np.unwrap(np.radians(m['lon'].to_numpy(float) % 360)))
    lat_i = np.interp(hh, mh, m['lat'].to_numpy(float))
    lon_i = np.interp(hh, mh, lon_u)
    rad = {c: np.interp(hh, rh, med[c].to_numpy(float), left=0.0, right=0.0) for c in all_cols}

    _, use_360 = _auto_extent(lat_i, lon_i % 360, pad_deg=0)     # 與其他地圖同一套換日線判斷
    norm = lambda x: _normalize_lon_values(np.asarray(x, float), use_360=use_360)
    lon_i = norm(lon_i)

    # 每 WIND_RADII_STEP_H 小時一組暴風圈（JTWC 警報圖那樣逐點畫外框，不畫連續的掃過範圍）
    steps = [k for k in range(hh.size) if round(hh[k]) % WIND_RADII_STEP_H == 0]
    rings = {kt: [(hh[k], _quadrant_ring(lon_i[k], lat_i[k], *(rad[c][k] for c in cols))) for k in steps]
             for kt, cols, *_ in levels}
    rings = {kt: [(h, r) for h, r in v if r is not None] for kt, v in rings.items()}
    rings = {kt: v for kt, v in rings.items() if v}
    if 34 not in rings:
        return None

    # 範圍：所有暴風圈＋路徑
    xs = np.concatenate([lon_i] + [r[0] for v in rings.values() for _, r in v])
    ys = np.concatenate([lat_i] + [r[1] for v in rings.values() for _, r in v])
    pad = 1.5
    extent = (float(xs.min() - pad), float(xs.max() + pad), float(ys.min() - pad), float(ys.max() + pad))
    extent = _fit_extent_to_aspect(extent, FIG_AR, use_360)

    fig = plt.figure(figsize=(10, 7), facecolor='white')
    proj = ccrs.PlateCarree(central_longitude=180) if use_360 else ccrs.PlateCarree()
    ax = plt.axes(projection=proj)
    _setup_basemap(ax, extent)
    kw = dict(transform=ccrs.PlateCarree())

    handles, labels = [], []
    for j, (kt, _cols, color, alpha, edge) in enumerate(levels):
        if kt not in rings:
            continue
        for h, (x, y) in rings[kt]:
            x, y = np.append(x, x[0]), np.append(y, y[0])
            if h == 0:      # 現在的暴風圈：淡色填滿＋粗外框
                ax.fill(x, y, facecolor=color, alpha=alpha * 0.6, edgecolor='none', zorder=1.2 + j * 0.1, **kw)
                ax.plot(x, y, color=edge, lw=2.0, zorder=3.0 + j * 0.01, **kw)
            else:
                ax.plot(x, y, color=edge, lw=0.9, alpha=0.85, zorder=2.0 + j * 0.01, **kw)
        handles.append(mlines.Line2D([], [], color=edge, lw=1.4))
        labels.append(f'{kt} kt 暴風圈，每 {WIND_RADII_STEP_H} h  {kt}-kt wind radii')
    handles.append(mlines.Line2D([], [], color='#5A4636', lw=2.4))
    labels.append('現在的暴風圈（粗線）Wind radii now')

    # 系集平均路徑：12 h 一點、24 h 標時間與風速
    for seg_lon, seg_lat in _split_track_segments(lon_i, lat_i):
        ax.plot(seg_lon, seg_lat, color='white', lw=4.6, alpha=0.75, solid_capstyle='round', zorder=3.4, **kw)
        ax.plot(seg_lon, seg_lat, color=MEAN_COLOR, lw=2.4, solid_capstyle='round', zorder=3.5, **kw)
    mlon = norm(lon_u)
    mw = m['wind'].to_numpy(float) if 'wind' in m.columns else np.full(len(m), np.nan)
    for x, y, h, w in zip(mlon, m['lat'].to_numpy(float), mh, mw):
        if h <= 0 or round(h) % 12:
            continue
        ax.scatter([x], [y], s=34, facecolors='white', edgecolors=MEAN_COLOR, linewidths=1.4, zorder=4, **kw)
        if round(h) % 24 == 0:
            t = init_time + pd.Timedelta(hours=float(h))
            wtxt = f"{w:.0f} kt" if np.isfinite(w) else ''
            ax.text(x + 0.45, y + 0.35, f"{t:%d/%H}Z\n{wtxt}".strip(), fontsize=6.5, color=TEXT_DARK,
                    fontweight='bold', zorder=6, bbox=_label_box(), clip_on=True, **kw)
    _draw_init_marker(ax, mlon[0], float(m['lat'].iloc[0]), kw, scale=1.0)
    handles.insert(0, mlines.Line2D([], [], color=MEAN_COLOR, lw=2.4, marker='o', ms=5,
                                    markerfacecolor='white', markeredgecolor=MEAN_COLOR))
    labels.insert(0, f"{mean_name or model_name} 平均路徑 mean track")
    leg = ax.legend(handles, labels, loc='upper left', fontsize=8.5, borderpad=0.7, labelspacing=0.45, **LEGEND_KW)
    _style_legend(leg)

    init_str = init_time.strftime('%Y-%m-%d %H:%M UTC')
    kts = '/'.join(str(kt) for kt in rings)
    _set_map_titles(ax, f"{model_name}  ·  {track_id}  暴風圈預報 Wind Radii Forecast",
                    f"起報 Init {init_str}  ·  {n_members} 個成員的 {kts} kt 半徑中位數，畫在平均路徑上 median radii on the mean track  ·  0–{max_h} h",
                    main_size=15, right_size=9)
    _watermark(ax, side='right')
    plt.tight_layout(pad=0.6)
    plt.savefig(save_path, dpi=200, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    r34 = max(float(rad[c].max()) for c in levels[0][1])
    print(f"[RADII] 已儲存暴風圈圖：{save_path}（{kts} kt，34 kt 最大半徑 {r34:.0f} km）")
    return save_path


# 模式比較圖的線條配色。同一家族用相近色系、決定報用虛線，
# 讓「哪些線來自同一個模式」一眼可辨：
#   WNC 系列與 GENC → 冷色（藍綠）  ECMWF → 暖色（紅橘）  AIFS → 紫紅
#   AIGFS → 青  GFS → 橄欖
# 比較圖一律實線（含決定報）：八條線本來就靠顏色分辨，虛線只會讓
# 短的那幾條看起來斷斷續續。各模式自己的分頁圖上，決定報仍是虛線。
COMPARE_STYLES = {
    'WN3-C':      '#16324F',
    'WN2-C r2':   '#1B4F9C',
    'WN2-C r1':   '#5B8DC8',
    'GENC':      '#1FA97E',
    'AIFS':      '#7A3FA8',
    'AIFS-DET':  '#C2569B',
    'ECMWF':     '#B3123F',
    'ECMWF-DET': '#B45309',
    'AIGFS':     '#0E7490',
    'AIGFS-DET': '#38B2D0',
    'GFS':       '#5A6B12',
    'GFS-DET':   '#9AA82E',
}
# 畫線順序：後畫的蓋在先畫的上面，所以主力 WNC2-r2 刻意排在四條 WNC／GENC 的最後。
COMPARE_ORDER = ['AIGFS', 'AIGFS-DET', 'GFS', 'GFS-DET',
                 'WN3-C', 'WN2-C r1', 'GENC', 'WN2-C r2',
                 'AIFS', 'AIFS-DET', 'ECMWF', 'ECMWF-DET']
# 圖例順序與畫線順序刻意分開：圖例照模式輩分排（WNC3 → WNC2-r2 → WNC2-r1 →
# GENC → ECMWF → AIFS），疊圖先後則由 COMPARE_ORDER 決定。
COMPARE_LEGEND_ORDER = ['WN3-C', 'WN2-C r2', 'WN2-C r1', 'GENC',
                        'AIFS', 'AIFS-DET', 'ECMWF', 'ECMWF-DET',
                        'AIGFS', 'AIGFS-DET', 'GFS', 'GFS-DET']
COMPARE_LABELS = {
    'WN3-C': 'WN3-C Mean',
    'WN2-C r2': 'WN2-C r2 Mean',
    'WN2-C r1': 'WN2-C r1 Mean',
    'GENC': 'GENC Mean',
    'AIFS': 'AIFS-ENS Mean',
    'AIFS-DET': 'AIFS-single',
    'ECMWF': 'ECMWF-ENS Mean',
    'ECMWF-DET': 'ECMWF HRES',
    'AIGFS': 'AIGEFS Mean',
    'AIGFS-DET': 'AIGFS',
    'GFS': 'GEFS Mean',
    'GFS-DET': 'GFS',
}


def plot_model_comparison_map(track_id: str, entries: dict, save_path: str,
                              init_times: dict | None = None):
    """把各模式的平均路徑（與 ECMWF／AIFS 的決定報）畫在同一張圖上。

    entries: {圖例鍵: DataFrame}，鍵取自 COMPARE_STYLES。各模式的 cycle 不一定
    相同（ECMWF 比 WNC 晚上架），所以圖例會逐條標出各自的初始時間，不在標題上
    寫一個會誤導人的共同 init。

    刻意不畫成員線、不畫圓錐、不標強度點：這張圖的用途是「各模式指向哪裡」，
    細節留給各模式自己的分頁。
    """
    usable = {k: v for k, v in entries.items()
              if isinstance(v, pd.DataFrame) and not v.empty and k in COMPARE_STYLES}
    if len(usable) < 2:
        print(f"[COMPARE] {track_id} 可比較的模式不足兩個，略過")
        return None

    all_lons = [x for v in usable.values() for x in v['lon']]
    all_lats = [x for v in usable.values() for x in v['lat']]
    extent, use_360 = _auto_extent(all_lats, all_lons, pad_deg=3)
    min_lon, max_lon, min_lat, max_lat = extent
    if min_lat == max_lat:
        min_lat -= 2; max_lat += 2
    if min_lon == max_lon:
        min_lon -= 2; max_lon += 2
    extent = _fit_extent_to_aspect((min_lon, max_lon, min_lat, max_lat), FIG_AR, use_360)

    if HAS_CARTOPY:
        fig = plt.figure(figsize=(10, 7), facecolor='white')
        proj = ccrs.PlateCarree(central_longitude=180) if use_360 else ccrs.PlateCarree()
        ax = plt.axes(projection=proj)
        _setup_basemap(ax, extent)
        kw = dict(transform=ccrs.PlateCarree())
    else:
        fig = plt.figure(figsize=(FIG_W, FIG_H), dpi=FIG_DPI, facecolor='white')
        ax = fig.add_subplot(111)
        _setup_plain_axes(ax, extent)
        kw = {}

    init_times = init_times or {}
    drawn: dict[str, str] = {}          # key → 圖例文字，畫成功的才進圖例
    for key in COMPARE_ORDER:
        d = usable.get(key)
        if d is None:
            continue
        color = COMPARE_STYLES[key]
        d = d.sort_values('valid_time')
        lons = _normalize_lon_values(d['lon'].to_numpy(), use_360=use_360)
        lats = d['lat'].to_numpy()
        for seg_lon, seg_lat in _split_track_segments(lons, lats):
            # 線細一點、壓在海岸線（zorder 2.5）底下：十幾條線疊在臺灣附近時陸地輪廓仍看得到
            ax.plot(seg_lon, seg_lat, color='white', lw=3.6, alpha=0.6,
                    solid_capstyle='round', zorder=2.0, **kw)
            ax.plot(seg_lon, seg_lat, color=color, lw=2.2, alpha=0.9,
                    solid_capstyle='round', zorder=2.2, **kw)

        # 24h 標記：各模式在同一時間點的位置差距，是這張圖最想讓人看到的東西
        init_time = init_times.get(key)
        if init_time is not None:
            pts = get_24h_markers(d, init_time)
            if not pts.empty:
                mlons = _normalize_lon_values(pts['lon'].to_numpy(), use_360=use_360)
                ax.scatter(mlons, pts['lat'], marker='o', s=20, facecolors='white',
                           edgecolors=color, linewidths=1.1, zorder=2.3, **kw)

        last = d.iloc[-1]
        last_lon = _normalize_lon_values([last['lon']], use_360=use_360)[0]
        ax.scatter([last_lon], [last['lat']], marker='o', s=28, color=color,
                   ec='white', linewidth=1.0, zorder=2.4, **kw)

        suffix = ''
        if init_time is not None:
            suffix = f"  ({pd.to_datetime(init_time).strftime('%d/%HZ')})"
        drawn[key] = COMPARE_LABELS.get(key, key) + suffix

    handles, labels = [], []
    for key in COMPARE_LEGEND_ORDER:
        if key not in drawn:
            continue
        handles.append(mlines.Line2D([], [], color=COMPARE_STYLES[key],
                                     lw=2.4, solid_capstyle='butt'))
        labels.append(drawn[key])

    leg = ax.legend(handles=handles, labels=labels, loc='upper left', title='平均路徑與決定報 Means & deterministic runs',
                    fontsize=6.3, title_fontsize=7.2, borderpad=0.5, labelspacing=0.3,
                    handlelength=1.4, handletextpad=0.5, **LEGEND_KW)
    _style_legend(leg)
    ax.add_artist(leg)

    _set_map_titles(ax,
                    f"多模式比較 Multi-Model Comparison  ·  {track_id}",
                    "平均路徑＋決定報 mean tracks + deterministic runs  ·  空心點＝每 24 小時 hollow dots = 24-h steps",
                    main_size=15, right_size=9)
    _watermark(ax, side='right')
    plt.tight_layout(pad=0.6)
    plt.savefig(save_path, dpi=FIG_DPI, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    print(f"[COMPARE] 已儲存模式比較圖：{save_path}")
    return save_path


# 資料來源標註：WNC 系列與 GENC 來自 Weather Lab，ECMWF／AIFS 來自 ECMWF Open Data
# （授權不同，見 ecmwf_bufr 模組說明），圖上不能一律掛 DeepMind。
ECMWF_MODELS = {'ECMWF', 'AIFS', 'ECMWF-ENS', 'AIFS-ENS'}
NOAA_MODELS = {'GFS', 'AIGFS', 'GEFS', 'AIGEFS'}


def _data_source(model_name: str) -> str:
    if model_name in ECMWF_MODELS:
        return 'ECMWF Open Data'
    if model_name in NOAA_MODELS:
        return 'NOAA NCEP'
    return 'Google DeepMind Weather Lab'


# ── 生成訊號：每個模式有多少比例的成員預測西北太平洋會有新系統 ──────────────────
# 潛勢圖只看得出「有幾條線」，總覽與分頁要用一個數字講清楚有沒有訊號、強不強
GENESIS_JSON = os.path.join(OUTPUT_DIR, 'genesis.json')
GENESIS_SIGNALS: dict = {}          # {顯示名稱: genesis_signal() 的結果}，畫圖時順便算，main() 寫成 GENESIS_JSON
GENESIS_MAP_EXTENT = (98, 162, 3, 52)
GENESIS_SIGNAL_LAT = 30.0           # 生成點要在 30N 以南：中高緯度的低壓不是熱帶氣旋生成
GENESIS_SIGNAL_KT = 34.0            # 要達到熱帶風暴強度：ECMWF 會追蹤赤道附近很弱的低壓，只看有沒有路徑會把它們都當成訊號
# GEFS 的生成追蹤連溫帶氣旋也追（2026-12-29 00Z 臺灣東方的鋒面低壓有 22/31 個成員）：低層熱力風低於這個值
# 就是冷心，不算熱帶氣旋。取 -50 而不是 0，剛生成的弱颱風接近 0 也留得住。用 GEFS 實測：Champi、In-Fa、
# Cempaka 前 11 報 34 kt 以上的 283 個成員全部留下，那個鋒面低壓 31 個成員全部排除，11–12 月其他冬季低壓 57 個留 1 個
GENESIS_SIGNAL_VTL = -50.0
VTL_COL = 'vtl_900_600_m'             # 與 ecmwf_bufr.VTL_COL 相同（那個模組用到時才載入）
# 各系集的成員數。潛勢檔只列得出有路徑的成員，拿檔裡的成員數當分母，沒訊號時比例會偏高
GENESIS_N_MEMBERS = {'WN3-C': 64, 'WN2-C r2': 50, 'WN2-C r1': 50, 'GENC': 50, 'WN2-C 1000': 1000,
                     'AIFS-ENS': 51, 'ECMWF-ENS': 51, 'GEFS': 31}


def _is_observed_storm(tid: str) -> bool:
    """已經在追蹤的颱風（WP312026，或 ECMWF 自己的 28W）。70 號以後是擾動（9x）或模式自己生成的系統。"""
    m = re.match(r'[A-Z]{2}(\d{2})\d{4}', tid) or re.fullmatch(r'(\d{2})[A-Z]', tid)
    return bool(m) and int(m.group(1)) < 70


def _drop_tracked_copies(d: pd.DataFrame) -> pd.DataFrame:
    """拿掉「其實是現行颱風」的未編號路徑，也拿掉現行颱風本身。d 要先依時間排好。

    ECMWF 的檔案裡現行颱風會出現兩次：37W 從 0h 開始，另有一條 70W 從 6h 起在同一個位置（全部成員都有）。
    追蹤器跟丟後重新編號的也一樣。同一個成員裡，生成點離現行颱風 CLUSTER_RELINK_MAX_KM 內、時間差在
    CLUSTER_RELINK_MAX_GAP_H 內就當成同一顆；認出來的也加進比對，斷了又斷的才接得上。"""
    obs = d['track_id'].map(_is_observed_storm)
    if not obs.any():
        return d
    copies = set()
    for sample, g in d[d['sample'].isin(d.loc[obs, 'sample'].unique())].groupby('sample'):
        tracks = [(tid, t['lead_time_hours'].to_numpy(float), t['lat'].to_numpy(float), t['lon'].to_numpy(float))
                  for tid, t in g.groupby('track_id', sort=False)]
        seen = [t for t in tracks if _is_observed_storm(t[0])]
        for new in sorted((t for t in tracks if not _is_observed_storm(t[0])), key=lambda t: t[1][0]):
            for _, h, la, lo in seen:
                k = int(np.abs(h - new[1][0]).argmin())
                if (abs(h[k] - new[1][0]) <= CLUSTER_RELINK_MAX_GAP_H
                        and _haversine_km(la[k], lo[k], new[2][0], new[3][0]) <= CLUSTER_RELINK_MAX_KM):
                    copies.add((new[0], sample))
                    seen.append(new)
                    break
    is_copy = pd.Series([k in copies for k in zip(d['track_id'], d['sample'])], index=d.index, dtype=bool)
    return d[~obs & ~is_copy]


def genesis_signal(df: pd.DataFrame, n_members: int) -> dict:
    """{'hits': 有預測新系統的成員數, 'n': 成員總數, 'share': 百分比}。

    新系統＝不是正在追蹤的颱風、生成點在 100–180E 且 30N 以南、延續至少 CLUSTER_MIN_DURATION_H 小時、
    在西北太平洋（100–180E）達到 GENESIS_SIGNAL_KT，而且有走進潛勢圖範圍的路徑；同一個成員預測好幾個也只算一次。
    檔案有低層熱力風時（只有 GEFS），冷心時的風速不算。"""
    need = {'track_id', 'sample', 'lat', 'lon', 'lead_time_hours'}
    n = max(n_members, int(df['sample'].nunique()) if 'sample' in df.columns else 0)
    hits = 0
    if need <= set(df.columns) and not df.empty:
        d = df.dropna(subset=['lat', 'lon', 'lead_time_hours']).copy()
        d['track_id'] = d['track_id'].astype(str)
        keys = ['track_id', 'sample']
        d = _drop_tracked_copies(d.sort_values([*keys, 'lead_time_hours']))
        if not d.empty:
            wind = next((c for c in ('wind', 'maximum_sustained_wind_speed_knots') if c in d.columns), None)
            if wind is None or d[wind].isna().all():
                raise ValueError('沒有風速，無法判斷強度')
            if VTL_COL in d.columns:
                # 每條路徑的第一點沒有值，用同一條路徑最近的值補；整條都沒有就無從判斷，照舊計算
                vtl = d.groupby(keys)[VTL_COL].transform(lambda s: s.ffill().bfill())
                d[wind] = d[wind].where(~(vtl < GENESIS_SIGNAL_VTL))
            d = _cut_extratropical(d, keys, 'lead_time_hours').sort_values([*keys, 'lead_time_hours'])
            d['lon360'] = d['lon'] % 360.0
            x0, x1, y0, y1 = GENESIS_MAP_EXTENT
            d['in_map'] = d['lon360'].between(x0, x1) & d['lat'].between(y0, y1)
            d['wnp_kt'] = d[wind].where((d['lat'] >= 0) & d['lon360'].between(100, 180))
            g = d.groupby(keys)
            first = g[['lat', 'lon360']].first()
            ok = (first['lat'].between(0, GENESIS_SIGNAL_LAT) & first['lon360'].between(100, 180)
                  & (g['lead_time_hours'].max() - g['lead_time_hours'].min() >= CLUSTER_MIN_DURATION_H)
                  & (g['wnp_kt'].max() >= GENESIS_SIGNAL_KT) & g['in_map'].any())
            hits = int(ok[ok].reset_index()['sample'].nunique())
    return {'hits': hits, 'n': n, 'share': round(hits * 100 / n, 1) if n else 0.0}


def write_genesis_signals(labels: list) -> None:
    """把這一輪有畫潛勢圖的模式的生成訊號寫成 docs/genesis.json（總覽、生成潛勢頁用）。"""
    import json
    with open(GENESIS_JSON, 'w', encoding='utf-8') as fh:
        json.dump({'models': {k: GENESIS_SIGNALS[k] for k in labels if k in GENESIS_SIGNALS}}, fh, ensure_ascii=False)
    print('[GENESIS] 生成訊號（成員比例）：' + '、'.join(f'{k} {GENESIS_SIGNALS[k]["share"]:g}%' for k in labels if k in GENESIS_SIGNALS))


def plot_genesis_potential_map(csv_path: str, save_path: str, model_name: str = "WN2-C r2",
                               range_hours: int = 360):
    """繪製西太平洋 Ensemble 潛勢預報總覽圖（以 MSLP 著色）。

    range_hours 是該次預報的名目時距，只用在標題。不能寫死 360：
    ECMWF 的 06Z／18Z 只跑到 144h（AIFS 與 WNC 系列則四個 cycle 都是 360h）。
    """
    if not os.path.exists(csv_path):
        print(f"[GENESIS] 找不到潛勢 CSV：{csv_path}")
        return None

    # 檔案在、但這一期沒有任何系統時照樣畫圖（空地圖加一行說明），網頁上這個模式的分頁才不會消失
    try:
        df = pd.read_csv(csv_path, comment='#')
    except pd.errors.EmptyDataError:
        df = pd.DataFrame()
    if df.empty or not {'lat', 'lon', 'valid_time'} <= set(df.columns):
        print("[GENESIS] 潛勢 CSV 無資料，畫空白圖")
        df = pd.DataFrame(columns=['track_id', 'sample', 'valid_time', 'lat', 'lon',
                                   'minimum_sea_level_pressure_hpa'])

    if 'maximum_sustained_wind_speed_knots' in df.columns:
        df = df.rename(columns={'maximum_sustained_wind_speed_knots': 'wind'})
    df['valid_time'] = pd.to_datetime(df['valid_time'], errors='coerce', utc=True)

    # 從最小 lead_time 反推初始化時間，格式化為 YYYY-MM-DD-HHZ；沒資料時從檔名（…_2026_12_04T00_00_…）讀
    if df.empty:
        m = re.search(r'(\d{4})_(\d{2})_(\d{2})T(\d{2})_\d{2}', os.path.basename(csv_path))
        init_time_str = f'{m.group(1)}-{m.group(2)}-{m.group(3)}-{m.group(4)}Z' if m else ''
    elif 'lead_time_hours' in df.columns:
        first = df.sort_values('lead_time_hours').iloc[0]
        init_dt = pd.to_datetime(first['valid_time'], utc=True) - pd.to_timedelta(float(first['lead_time_hours']), unit='h')
        init_time_str = init_dt.strftime('%Y-%m-%d-%HZ')
    elif 'init_time' in df.columns:
        try:
            _idt = pd.to_datetime(df['init_time'].iloc[0], utc=True)
            init_time_str = _idt.strftime('%Y-%m-%d-%HZ')
        except Exception:
            init_time_str = str(df['init_time'].iloc[0])
    else:
        init_time_str = ''

    try:
        GENESIS_SIGNALS[model_name] = {**genesis_signal(df, GENESIS_N_MEMBERS.get(model_name, 0)), 'init': init_time_str}
    except Exception as e:
        print(f"[GENESIS] {model_name} 生成訊號計算失敗，略過: {e}")

    # 只保留西太平洋範圍
    WP_LON_MIN, WP_LON_MAX = 95.0, 170.0
    WP_LAT_MIN, WP_LAT_MAX = 3.0, 53.0
    df_wp = df[(df['lon'] >= WP_LON_MIN) & (df['lon'] <= WP_LON_MAX) &
               (df['lat'] >= WP_LAT_MIN) & (df['lat'] <= WP_LAT_MAX)].copy()

    if df_wp.empty:
        print("[GENESIS] 西太平洋範圍內無潛勢資料，畫空白圖")

    EXTENT = GENESIS_MAP_EXTENT

    if HAS_CARTOPY:
        fig = plt.figure(figsize=(13, 8), facecolor='white')
        ax = plt.axes(projection=ccrs.PlateCarree())
        _setup_basemap(ax, EXTENT, grid_step=10)
        kw = dict(transform=ccrs.PlateCarree())
    else:
        fig = plt.figure(figsize=(13, 8), dpi=150, facecolor='white')
        ax = fig.add_subplot(111)
        _setup_plain_axes(ax, EXTENT)
        kw = {}

    # 繪製各 track_id + sample 的 ensemble 軌跡
    for (tid, sid), g in df_wp.groupby(['track_id', 'sample']):
        g = g.sort_values('valid_time')
        lons = g['lon'].to_numpy()
        lats = g['lat'].to_numpy()
        mslps = g['minimum_sea_level_pressure_hpa'].to_numpy()

        # 軌跡連線（淡灰）
        ax.plot(lons, lats, color=TRACK_LINE, linewidth=1.0, alpha=0.35,
                zorder=1, solid_capstyle='round', **kw)

        # MSLP 著色圓點：達暴風強度者實心、未達者空心（整條軌跡一次 scatter，
        # 避免逐點繪製拖慢速度）
        colors = [_mslp_to_color(float(m)) for m in mslps]
        _scatter_members(ax, lons, lats, colors, kw,
                         size=14, alpha=0.75, zorder=2, lw=0.8)

    # 圖例（MSLP 色階）
    legend_handles = []
    for _, color, label in MSLP_COLOR_BINS:
        h = mlines.Line2D([], [], marker='o', ms=6, ls='',
                          markerfacecolor='none', markeredgecolor=color,
                          markeredgewidth=1.4, color=color, label=label)
        legend_handles.append(h)

    leg = ax.legend(handles=legend_handles, loc='upper left',
                    title='中心最低氣壓 Min. pressure', title_fontsize=8,
                    fontsize=8, borderpad=0.7, labelspacing=0.34, handletextpad=0.6,
                    **LEGEND_KW)
    _style_legend(leg)

    if df_wp.empty:
        # 這一期沒有任何成員在西太平洋生成系統：地圖照畫，中間說明「沒有」
        ax.text(0.5, 0.5, '這一期沒有預測西北太平洋有熱帶氣旋生成\nNo tropical cyclones forecast to form\nin the Western Pacific in this run',
                transform=ax.transAxes, fontsize=13, ha='center', va='center',
                color=TEXT_DARK, linespacing=1.5, zorder=5,
                bbox=dict(boxstyle='round,pad=0.8', facecolor='white',
                          edgecolor=BOX_EDGE, alpha=0.94, linewidth=0.8))
    else:
        # 右上角顯示全域最低 MSLP
        global_min_mslp = float(df_wp['minimum_sea_level_pressure_hpa'].min())
        ax.text(0.99, 0.99, f'最低氣壓 Min. pressure  {global_min_mslp:.1f} hPa',
                transform=ax.transAxes, fontsize=8.5, ha='right', va='top',
                color=MSLP_COLOR_BINS[1][1], fontweight='bold',
                bbox=dict(boxstyle='round,pad=0.34', facecolor='white',
                          edgecolor=BOX_EDGE, alpha=0.94, linewidth=0.8))

    _set_map_titles(ax,
                    f'{model_name}  ·  西北太平洋熱帶氣旋生成潛勢 TC Genesis Potential  ·  0–{int(range_hours)} h',
                    f'起報 Init {init_time_str}\n資料 Data: {_data_source(model_name)}',
                    main_size=13, right_size=8.5)
    _watermark(ax)
    plt.tight_layout(pad=0.6)
    plt.savefig(save_path, dpi=OVERVIEW_DPI, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    print(f'[GENESIS] 已儲存潛勢預報圖：{save_path}')
    return save_path


# ── WNC2 1000 成員大系集：路徑聚類圖 ─────────────────────────────────────────
# Weather Lab 的 FNV3_LARGE_ENSEMBLE 是 WNC2 的 1000 成員版本，只有 cyclogenesis
# 產品（單檔約 40 MB）。檔內已命名的系統（WP272026、WP962026(4)…）每個成員都
# 帶同一個 track_id，直接各成一群；尚未生成的系統 track_id 只是各成員自己的流水號
# （同一個數字在不同成員代表不同系統），必須自己分群。
WNC2_LE_CONFIG = {
    "remote": "FNV3_LARGE_ENSEMBLE",
    "local_prefix": "WNC2-1000",
    "display": "WN2-C 1000",
    "cyc_dir": "deepmind_weather_wnc2_le_cyclogenesis_2026",
    "cluster_png": "WP_Track_Clusters_WNC2-1000.png",
}
os.makedirs(WNC2_LE_CONFIG["cyc_dir"], exist_ok=True)
# 單檔 40 MB，不比照 KEEP_CYCLES 留 12 期；留兩期給「當期取不到時退回上一期」用
WNC2_LE_KEEP_CYCLES = 2

CLUSTER_EXTENT = (100, 172, 3, 47)
# 分群只收在西北太平洋生成的未命名路徑（生成點 lon%360 100–180、lat 0–45）
CLUSTER_GEN_BOX = (100.0, 180.0, 0.0, 45.0)
CLUSTER_EPS_KM = 400.0      # DBSCAN 鄰域半徑
CLUSTER_MIN_PTS = 15        # 核心點門檻（1.5% 成員）
CLUSTER_MIN_MEMBERS = 20    # 成群後至少要 2% 的成員，否則當成雜訊
CLUSTER_MIN_DURATION_H = 12 # 圖例的成員數只算路徑延續 ≥12 h 者
CLUSTER_RELINK_MAX_GAP_H = 24   # 命名系統斷掉後多久內冒出的新路徑可接回
CLUSTER_RELINK_MAX_KM = 300.0   # 且距其最後位置多近
# 兩條路徑生成時間不同時，生成點距離每差 1 小時加多少 km（約颱風移速）
CLUSTER_KM_PER_HOUR = 15.0
CLUSTER_PALETTE = ['#D63FC4', '#E8803A', '#2BB5A0', '#4C5BE0', '#6DBE2F',
                   '#D9A31C', '#1F8FD6', '#C0392B', '#8E44AD', '#8B5A2B']
CLUSTER_NOISE_COLOR = '#8A8F96'


def _short_storm_label(tid: str) -> str:
    """WP272026 → 27W；WP962026(4) → 96W；EP152026 → 15E；CP012026 → 01C。"""
    m = re.match(r'^(WP|EP|CP)(\d{2})\d{4}', tid)
    if not m:
        return tid
    return f"{m.group(2)}{ {'WP': 'W', 'EP': 'E', 'CP': 'C'}[m.group(1)] }"


def _haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(a, dtype=np.float64)) for a in (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def _dbscan(dist: np.ndarray, eps: float, min_pts: int) -> np.ndarray:
    """以預先算好的距離矩陣跑 DBSCAN；回傳 labels（-1 為雜訊）。

    CI 沒裝 scikit-learn，n 只有幾千，自己寫一個就夠了。
    """
    n = dist.shape[0]
    nbrs = [np.flatnonzero(dist[i] <= eps) for i in range(n)]
    core = np.array([len(x) >= min_pts for x in nbrs])
    labels = np.full(n, -1, dtype=int)
    cid = 0
    for i in range(n):
        if labels[i] != -1 or not core[i]:
            continue
        labels[i] = cid
        stack = [i]
        while stack:
            j = stack.pop()
            if not core[j]:
                continue
            for k in nbrs[j]:
                if labels[k] == -1:
                    labels[k] = cid
                    stack.append(k)
        cid += 1
    return labels


def _relink_lost_tracks(df: pd.DataFrame, named_ids: list[str]) -> None:
    """把「追蹤器跟丟已命名系統後重新編號」的路徑接回原系統（就地改 df 的 track_id）。

    例：10/13 18Z 有 32 個成員的 96W 在 0–12h 就斷，12h 後在原處 100 km 左右冒出
    一條新編號路徑，之後與其他成員的 96W 幾乎重疊。條件：同一成員內、命名系統已
    結束、新路徑在其結束後 CLUSTER_RELINK_MAX_GAP_H 內開始、距其最後位置
    CLUSTER_RELINK_MAX_KM 內；多個候選取最近者。依開始時間處理，接回後更新
    「最後位置」，所以斷了又斷的也能一路接上。
    """
    if not named_ids:
        return
    is_num = df['track_id'].str.fullmatch(r'\d+')
    last = {(tid, s): (g['lead_time_hours'].iloc[-1], g['lat'].iloc[-1], g['lon360'].iloc[-1])
            for (tid, s), g in df[df['track_id'].isin(named_ids)].groupby(['track_id', 'sample'])}
    starts = (df[is_num].groupby(['track_id', 'sample'], sort=False)
              .agg(t0=('lead_time_hours', 'first'), lat=('lat', 'first'), lon=('lon360', 'first'),
                   t1=('lead_time_hours', 'last'), lat1=('lat', 'last'), lon1=('lon360', 'last'))
              .reset_index().sort_values('t0'))
    n_linked = 0
    for r in starts.itertuples(index=False):
        best, best_d = None, CLUSTER_RELINK_MAX_KM
        for tid in named_ids:
            prev = last.get((tid, r.sample))
            if prev is None or not (0 < r.t0 - prev[0] <= CLUSTER_RELINK_MAX_GAP_H):
                continue
            d = float(_haversine_km(prev[1], prev[2], r.lat, r.lon))
            if d <= best_d:
                best, best_d = tid, d
        if best is None:
            continue
        df.loc[(df['track_id'] == r.track_id) & (df['sample'] == r.sample), 'track_id'] = best
        last[(best, r.sample)] = (r.t1, r.lat1, r.lon1)
        n_linked += 1
    if n_linked:
        print(f"[CLUSTER] {n_linked} 條路徑接回已命名系統（追蹤器跟丟後重新編號）")


def cluster_large_ensemble_tracks(df: pd.DataFrame) -> tuple[list[dict], list[tuple]]:
    """把大系集 cyclogenesis 的路徑分群。

    回傳 (clusters, noise)。clusters 每項含 label、named、members（不重複成員數）、
    tracks（[(lons, lats), ...]）、gen_lat/gen_lon/gen_time（中位生成點與時間）；
    noise 是沒歸進任何群的 (lons, lats)。

    未命名路徑的距離：A 的生成點與「B 在 A 生成那一刻的位置」的距離（反之亦然），
    兩者都不存在時才退回生成點距離＋生成時間差懲罰。同一個擾動在不同成員裡生成
    時間可差上一兩天、位置也已往西北移了好幾百公里，單比生成點會把它拆成好幾群。
    """
    df = df.dropna(subset=['lat', 'lon', 'lead_time_hours']).copy()
    df['track_id'] = df['track_id'].astype(str)
    df['lon360'] = df['lon'] % 360.0
    df = df.sort_values(['track_id', 'sample', 'lead_time_hours'])

    clusters: list[dict] = []
    noise: list[tuple] = []

    def _count_members(g):
        # 路徑至少延續 CLUSTER_MIN_DURATION_H 才算這個成員有這個系統：只有起報點、
        # 6 小時就斷掉的多半是追蹤器在初始場抓到又立刻跟丟，不代表系統存在
        dur = g.groupby('sample')['lead_time_hours'].agg(lambda x: x.max() - x.min())
        return int((dur >= CLUSTER_MIN_DURATION_H).sum())

    def _track_xy(g):
        return g['lon360'].to_numpy(), g['lat'].to_numpy()

    # ① 已命名系統：track_id 本身就是分群結果。只收起報在西太者
    is_num = df['track_id'].str.fullmatch(r'\d+')
    named_ids = []
    for tid, g in df[~is_num].groupby('track_id', sort=False):
        first = g.groupby('sample').first()
        if first['lat'].median() >= 0 and 100.0 <= first['lon360'].median() <= 180.0:
            named_ids.append(tid)
    _relink_lost_tracks(df, named_ids)
    # 接回的列原本排在數字編號那一段，重排才能讓 groupby 拿到依時間排序的完整路徑
    df = df.sort_values(['track_id', 'sample', 'lead_time_hours'])

    named = df[df['track_id'].isin(named_ids)]
    for tid, g in named.groupby('track_id', sort=False):
        first = g.groupby('sample').first()
        lat0, lon0 = float(first['lat'].median()), float(first['lon360'].median())
        clusters.append({
            'label': _short_storm_label(tid), 'named': True,
            'members': _count_members(g),
            'tracks': [_track_xy(t) for _, t in g.groupby('sample')],
            'gen_lat': lat0, 'gen_lon': lon0,
            'gen_time': float(first['lead_time_hours'].median()),
        })

    # ② 未命名路徑：在西太生成者才分群
    unnamed = df[df['track_id'].str.fullmatch(r'\d+')]
    tracks = [g for _, g in unnamed.groupby(['track_id', 'sample'], sort=False)]
    lo0, lo1, la0, la1 = CLUSTER_GEN_BOX
    tracks = [g for g in tracks
              if lo0 <= g['lon360'].iloc[0] <= lo1 and la0 <= g['lat'].iloc[0] <= la1]
    if tracks:
        steps = int(df['lead_time_hours'].max() // 6) + 1
        n = len(tracks)
        plat = np.full((n, steps), np.nan)
        plon = np.full((n, steps), np.nan)
        t0 = np.empty(n, dtype=int)
        for i, g in enumerate(tracks):
            idx = (g['lead_time_hours'].to_numpy() // 6).astype(int)
            plat[i, idx] = g['lat'].to_numpy()
            plon[i, idx] = g['lon360'].to_numpy()
            t0[i] = idx[0]
        glat, glon = plat[np.arange(n), t0], plon[np.arange(n), t0]
        # d_ab[a, b]：A 的生成點 vs. B 在 A 生成時刻的位置（B 那時不存在則 NaN）
        d_ab = _haversine_km(glat[:, None], glon[:, None], plat[:, t0].T, plon[:, t0].T)
        d_gg = (_haversine_km(glat[:, None], glon[:, None], glat[None, :], glon[None, :])
                + CLUSTER_KM_PER_HOUR * 6 * np.abs(t0[:, None] - t0[None, :]))
        dist = np.fmin(np.fmin(d_ab, d_ab.T), d_gg)
        labels = _dbscan(dist, CLUSTER_EPS_KM, CLUSTER_MIN_PTS)

        unnamed_clusters = []
        for c in sorted(set(labels) - {-1}):
            members = [tracks[i] for i in np.flatnonzero(labels == c)]
            samples = {int(g['sample'].iloc[0]) for g in members}
            if len(samples) < CLUSTER_MIN_MEMBERS:
                labels[labels == c] = -1
                continue
            sel = labels == c
            unnamed_clusters.append({
                'named': False, 'members': _count_members(pd.concat(members)),
                'tracks': [_track_xy(g) for g in members],
                'gen_lat': float(np.median(glat[sel])), 'gen_lon': float(np.median(glon[sel])),
                'gen_time': float(np.median(t0[sel]) * 6),
            })
        # 依中位生成時間編號 C1、C2…
        unnamed_clusters.sort(key=lambda c: c['gen_time'])
        for k, c in enumerate(unnamed_clusters, start=1):
            c['label'] = f'C{k}'
        clusters.extend(unnamed_clusters)
        noise = [_track_xy(tracks[i]) for i in np.flatnonzero(labels == -1)]

    for i, c in enumerate(clusters):
        c['color'] = CLUSTER_PALETTE[i % len(CLUSTER_PALETTE)]
    return clusters, noise


GENESIS_LOG = os.path.join(ARCHIVE_DIR, '_genesis_log.json')
GENESIS_LOG_MAX_RUNS = 1600     # 約 400 天（每天 4 報）：要蓋得住整個颱風季，季末才對得回季初的颱風


def log_genesis_clusters(clusters: list, init_dt, n_total: int, model_name: str) -> None:
    """把這一報大系集的生成訊號（未命名群：中位生成點、時間、成員比例；已命名群只記名稱）
    追加到 docs/archive/_genesis_log.json，網頁的「生成訊號對照」用來跟後來真的生成的颱風比。
    同一報重跑只覆蓋，不重複。"""
    import json
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    try:
        with open(GENESIS_LOG, encoding='utf-8') as fh:
            log = json.load(fh)
    except (OSError, ValueError):
        log = {'runs': []}
    init = pd.Timestamp(init_dt).strftime('%Y-%m-%dT%H:%MZ')
    entry = {'init': init, 'model': model_name, 'n': int(n_total), 'clusters': []}
    for c in clusters:
        gen_valid = (pd.Timestamp(init_dt) + pd.Timedelta(hours=float(c.get('gen_time') or 0))).strftime('%Y-%m-%dT%H:%MZ')
        entry['clusters'].append({'label': c.get('label'), 'named': bool(c.get('named')), 'members': int(c.get('members') or 0),
                                  'lat': round(float(c['gen_lat']), 2), 'lon': round(float(c['gen_lon']), 2),
                                  'gen_h': round(float(c.get('gen_time') or 0)), 'gen_valid': gen_valid})
    runs = [r for r in log.get('runs', []) if not (r.get('init') == init and r.get('model') == model_name)]
    runs.append(entry)
    runs.sort(key=lambda r: r['init'])
    log['runs'] = runs[-GENESIS_LOG_MAX_RUNS:]
    with open(GENESIS_LOG, 'w', encoding='utf-8') as fh:
        json.dump(log, fh, separators=(',', ':'), ensure_ascii=False)


def plot_large_ensemble_clusters(csv_path: str, save_path: str, model_name: str = "WN2-C"):
    """繪製 WNC2 1000 成員大系集的路徑聚類圖。"""
    from matplotlib.collections import LineCollection  # type: ignore

    df = pd.read_csv(csv_path, comment='#')
    if df.empty:
        print("[CLUSTER] 大系集 CSV 無資料")
        return None
    df = _cut_extratropical(df.dropna(subset=['lat', 'lon', 'lead_time_hours']),
                            ['track_id', 'sample'], 'lead_time_hours')
    n_total = int(df['sample'].nunique())
    init_dt = pd.to_datetime(df['init_time'].iloc[0], utc=True)
    max_h = int(df['lead_time_hours'].max())
    clusters, noise = cluster_large_ensemble_tracks(df)
    print(f"[CLUSTER] {len(clusters)} 群（{sum(c['named'] for c in clusters)} 個已命名），"
          f"雜訊 {len(noise)} 條")
    try:
        name = WNC2_LE_CONFIG['display']
        GENESIS_SIGNALS[name] = {**genesis_signal(df, GENESIS_N_MEMBERS[name]), 'init': f'{init_dt:%Y-%m-%d-%HZ}'}
    except Exception as e:
        print(f"[GENESIS] 1000 成員生成訊號計算失敗，略過: {e}")
    try:
        log_genesis_clusters(clusters, init_dt, n_total, model_name)
    except Exception as e:
        print(f"[GENESIS-LOG] 生成訊號紀錄失敗，略過: {e}")

    if HAS_CARTOPY:
        fig = plt.figure(figsize=(13, 8.6), facecolor='white')
        ax = plt.axes(projection=ccrs.PlateCarree())
        _setup_basemap(ax, CLUSTER_EXTENT, grid_step=10)
        kw = dict(transform=ccrs.PlateCarree())
    else:
        fig = plt.figure(figsize=(13, 8.6), dpi=150, facecolor='white')
        ax = fig.add_subplot(111)
        _setup_plain_axes(ax, CLUSTER_EXTENT)
        kw = {}

    def _segments(tracks):
        # lon 已轉 0–360；跨換日線的路徑在 180 以東直接畫出圖框外，不必切段
        return [np.column_stack(t) for t in tracks if len(t[0]) >= 2]

    def _alpha(c):
        # 成員比例越高越深：機率高的系統一眼就要比零星的小群醒目
        return 0.10 + 0.18 * c['members'] / n_total

    ax.add_collection(LineCollection(_segments(noise), colors=CLUSTER_NOISE_COLOR,
                                     linewidths=0.6, alpha=0.5, zorder=1, **kw))
    # 成員多的先畫；小群疊在上面但本身很淡，只在大群上留一層色調，不會搶過大群
    for c in sorted(clusters, key=lambda c: -c['members']):
        ax.add_collection(LineCollection(_segments(c['tracks']), colors=c['color'],
                                         linewidths=0.6, alpha=_alpha(c), zorder=2, **kw))

    # 每群在中位生成點標名稱與生成日期。系集裡常有「雙胞胎」擾動（例：96W 與緊跟
    # 在後的 C1）生成點幾乎重疊，標籤撞到就往上下錯開；貼邊的往內收，免得被圖框切掉
    lon_min, lon_max, lat_min, lat_max = CLUSTER_EXTENT
    placed: list[tuple[float, float]] = []
    for c in clusters:
        if not (lon_min <= c['gen_lon'] <= lon_max + 5 and lat_min <= c['gen_lat'] <= lat_max):
            continue
        gen_dt = init_dt + pd.Timedelta(hours=c['gen_time'])
        text = c['label'] if c['named'] else f"{c['label']}  {gen_dt:%m/%d}"
        x = float(np.clip(c['gen_lon'], lon_min + 3, lon_max - 3))
        y0 = float(np.clip(c['gen_lat'], lat_min + 1, lat_max - 1))
        y = next((y0 + dy for dy in (0, -1.6, 1.6, -3.2, 3.2, -4.8, 4.8)
                  if all(abs(x - px) > 5 or abs(y0 + dy - py) > 1.4 for px, py in placed)), y0)
        placed.append((x, y))
        ax.text(x, y, text, fontsize=9, fontweight='bold',
                color=c['color'], ha='center', va='center', zorder=6,
                bbox=dict(boxstyle='round,pad=0.25', facecolor='white',
                          edgecolor=c['color'], alpha=0.9, linewidth=1.0),
                **kw)

    handles = [mlines.Line2D([], [], color=c['color'], lw=4,
                             label=f"{c['label']}  {c['members']}/{n_total} "
                                   f"({c['members'] / n_total:.0%})")
               for c in clusters]
    handles.append(mlines.Line2D([], [], color=CLUSTER_NOISE_COLOR, lw=4,
                                 label='零星路徑 Sparse / noise'))
    leg = ax.legend(handles=handles, loc='upper left', fontsize=9, borderpad=0.7,
                    labelspacing=0.4, handlelength=1.6, handletextpad=0.6, **LEGEND_KW)
    _style_legend(leg)

    ax.text(0.005, 0.008,
            '已編號的颱風依編號分組；未編號的依生成時間與位置聚類（DBSCAN）；數字＝維持 12 h 以上的成員數\n'
            'Numbered storms grouped by track ID; others clustered by genesis time & position (DBSCAN). '
            'Counts = members lasting ≥12 h.',
            transform=ax.transAxes, ha='left', va='bottom', fontsize=7.5,
            color=TEXT_MUTED, zorder=10,
            bbox=dict(boxstyle='round,pad=0.25', facecolor='white', edgecolor='none', alpha=0.8))

    valid_dt = init_dt + pd.Timedelta(hours=max_h)
    _set_map_titles(ax,
                    f'{model_name}  ·  {n_total} 成員路徑聚類 TC Track Clusters  ·  0–{max_h} h',
                    f'起報 Init {init_dt:%Y-%m-%d-%HZ} → {valid_dt:%m/%d %HZ}  ·  系統數 Systems: {len(clusters)}\n'
                    f'資料 Data: {_data_source(model_name)}',
                    main_size=13, right_size=8.5)
    _watermark(ax)
    plt.tight_layout(pad=0.6)
    plt.savefig(save_path, dpi=OVERVIEW_DPI, bbox_inches='tight', facecolor='white', pad_inches=0.12)
    plt.close(fig)
    print(f'[CLUSTER] 已儲存路徑聚類圖：{save_path}')
    return save_path


def _process_large_ensemble() -> tuple[str | None, str | None]:
    """下載最新一期 WNC2 1000 成員 cyclogenesis CSV 並畫聚類圖。

    回傳 (聚類圖路徑, CSV 路徑)；取不到資料時兩者皆 None。CSV 留給 main() 畫各颱風的
    1000 成員侵襲機率圖。
    """
    cfg = WNC2_LE_CONFIG
    d, prefix = cfg["cyc_dir"], cfg["local_prefix"]
    path = None
    latest = _latest_cycle()
    for i in range(5):
        stamp = _cycle_stamp(latest - timedelta(hours=6 * i))
        p = os.path.join(d, f"{prefix}_{stamp}_cyclogenesis.csv")
        if os.path.exists(p) or _download_file(
                _remote_csv_url(cfg["remote"], "ensemble/cyclogenesis", stamp),
                p, f"{cfg['display']}-DL", allow_404=True):
            path = p
            break
    if path is None:
        print(f"[{cfg['display']}] 最近 5 期都取不到大系集 CSV")
        return None, None

    names = sorted(n for n in os.listdir(d)
                   if n.startswith(f"{prefix}_") and n.endswith("_cyclogenesis.csv"))
    for name in names[:-WNC2_LE_KEEP_CYCLES]:
        if os.path.join(d, name) != path:
            try:
                os.remove(os.path.join(d, name))
            except OSError as e:
                print(f"[{cfg['display']}-CLEANUP] 警告: 移除 {name} 失敗: {e}")

    try:
        cluster = plot_large_ensemble_clusters(path, os.path.join(OUTPUT_DIR, cfg["cluster_png"]),
                                               model_name="WN2-C")
    except Exception as e:
        print(f"[{cfg['display']}-ERROR] 路徑聚類圖失敗，略過: {e}")
        cluster = None
    return cluster, path


def _download_file(url: str, out_path: str, label: str, allow_404: bool = False) -> bool:
    """下載檔案至 out_path。allow_404=True 時遇 404 回傳 False 而不拋錯。

    先寫入 .part 再 os.replace 換名。中途失敗或被 Ctrl+C 中斷時，out_path
    要嘛不存在、要嘛還是完整的舊檔，不會留下截斷的半成品 —— 這點很重要，
    因為 _resolve_cycle 與 mean/cyclogenesis 三處都只用 os.path.exists
    判斷檔案可用，截斷檔一旦落地，之後每一次執行都會沉默地重用它。
    """
    print(f"[{label}] GET {url}")
    resp = requests.get(url, headers=HEADERS, stream=True, timeout=60)
    if allow_404 and resp.status_code == 404:
        return False
    resp.raise_for_status()
    tmp_path = out_path + ".part"
    try:
        with open(tmp_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        os.replace(tmp_path, out_path)
    except BaseException:
        # 攔 BaseException 而非 Exception：KeyboardInterrupt 正是要防的情況
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise
    print(f"[{label}] saved to {out_path}")
    return True


def _resolve_cycle(cfg: dict) -> tuple[datetime, str | None] | tuple[None, None]:
    """從最新 cycle 起往回逐 6 小時嘗試（最多 5 個），回傳 (cycle, ensemble CSV 路徑)。"""
    if cfg.get("fetcher") == "ecmwf":
        cycle, path = _resolve_cycle_ecmwf(cfg)
        _fetch_newer_det(cfg, cycle)
        return cycle, path
    if cfg.get("fetcher") == "noaa":
        cycle, path = _resolve_cycle_noaa(cfg)
        _fetch_newer_det(cfg, cycle)
        return cycle, path

    latest = _latest_cycle()
    for i in range(5):
        cycle = latest - timedelta(hours=6 * i)
        stamp = _cycle_stamp(cycle)
        path = os.path.join(cfg["ensemble_dir"], f"{cfg['local_prefix']}_{stamp}_paired.csv")
        mean_path = os.path.join(cfg["mean_dir"], f"{cfg['local_prefix']}_{stamp}_paired.csv")
        if os.path.exists(path) and os.path.exists(mean_path):
            return cycle, path
        url = _remote_csv_url(cfg["remote"], "ensemble/paired", stamp)
        if not (os.path.exists(path) or _download_file(url, path, f"{cfg['display']}-DL", allow_404=True)):
            continue
        # 平均檔與系集檔不一定同時上架：上架時間抓得很緊（_latest_cycle），剛好卡在中間
        # 時平均檔是 404，以前會直接拋錯（WN2-C r2 是必要模式，整輪失敗）。這期先不用，
        # 系集檔留著，下一輪平均檔到了就直接用
        if os.path.exists(mean_path) or _download_file(
                _remote_csv_url(cfg["remote"], "ensemble_mean/paired", stamp), mean_path,
                f"{cfg['display']}-MEAN", allow_404=True):
            return cycle, path
        print(f"[{cfg['display']}-DL] {stamp} 平均檔尚未上架，先用前一期")
    return None, None


def _resolve_cycle_ecmwf(cfg: dict) -> tuple[datetime, str | None] | tuple[None, None]:
    """ECMWF 版的 cycle 解析：下載 BUFR 並就地轉成 paired CSV。

    ECMWF Open Data 的上架時間與時距都跟 Weather Lab 不同（見 ecmwf_bufr），
    所以起點用 ecmwf_bufr.latest_cycle() 而不是 _latest_cycle()。

    暴風編號的對應要靠 WNC2-r2 的平均路徑當基準（ECMWF 與 JTWC 各自編號，
    對不上），因此 ECMWF 兩個模式必須排在 MODEL_CONFIGS 的 WNC2-r2 之後。

    回傳的 CSV 路徑可能是 None，代表最新一期解得開、但模式已經不追任何颱風。
    這種情況**不可以**往前找還有颱風的舊 cycle：那等於把早就結束的路徑當成
    最新預報掛在網頁上。只有「尚未上架」才回退，判斷依據是 fetch_cycle 的
    三態回傳值。
    """
    import ecmwf_bufr

    latest = ecmwf_bufr.latest_cycle()
    for i in range(5):
        cycle = latest - timedelta(hours=6 * i)
        stamp = _cycle_stamp(cycle)
        path = os.path.join(cfg["ensemble_dir"], f"{cfg['local_prefix']}_{stamp}_paired.csv")
        if os.path.exists(path):
            if ecmwf_bufr.has_unmatched_reference(path, cycle, MEAN_DIR, "WNC2-r2"):
                try:
                    ecmwf_bufr.fetch_cycle(cfg["ecmwf_model"], cycle, cfg,
                                           ref_mean_dir=MEAN_DIR, ref_prefix="WNC2-r2",
                                           scratch_dir=ECMWF_SCRATCH_DIR)
                except Exception as e:
                    # 失敗就沿用舊檔；檔頭沒更新，下一輪會再試
                    print(f"[{cfg['display']}-DL] cycle {stamp} 重抓失敗，沿用舊檔: {e}")
            ecmwf_bufr.retry_missing_deterministic(cfg["ecmwf_model"], cycle, cfg, path,
                                                   ECMWF_SCRATCH_DIR)
            return cycle, path
        # 潛勢檔在、系集檔不在 ⇒ 這期先前解過且沒有颱風。BUFR 是靜態的，重下
        # 也是同樣結果，直接認定「目前無颱風」，不必再花一次 1 MB 下載。
        if os.path.exists(os.path.join(
                cfg["cyc_dir"], f"{cfg['local_prefix']}_{stamp}_cyclogenesis.csv")):
            return cycle, None
        try:
            status = ecmwf_bufr.fetch_cycle(cfg["ecmwf_model"], cycle, cfg,
                                            ref_mean_dir=MEAN_DIR, ref_prefix="WNC2-r2",
                                            scratch_dir=ECMWF_SCRATCH_DIR)
        except Exception as e:
            print(f"[{cfg['display']}-DL] cycle {stamp} 取用失敗: {e}")
            continue
        if status == ecmwf_bufr.FETCH_OK:
            return cycle, path
        if status == ecmwf_bufr.FETCH_NO_STORMS:
            return cycle, None
    return None, None


def _resolve_cycle_noaa(cfg: dict) -> tuple[datetime, str | None] | tuple[None, None]:
    """NOAA 版的 cycle 解析：下載 NCEP 的 ATCF 成員檔並就地轉成 paired CSV。

    與 ECMWF 相同，「這期沒有颱風」照實回報、不往前找舊期；只有「尚未上架」才
    回退。沒有颱風時 noaa_atcf 也會寫出空的系集檔，所以檔案在就代表這期處理過，
    空檔則回 (cycle, None)。檔案收下全部 WP／CP／EP 颱風，只收 WNC2-r2 有的那幾顆
    是 _process_model 的事：WNC 比 NOAA 晚上架，寫檔時就篩，新颱風會整期漏掉。
    """
    import noaa_atcf

    latest = noaa_atcf.latest_cycle()
    for i in range(5):
        cycle = latest - timedelta(hours=6 * i)
        path = os.path.join(cfg["ensemble_dir"],
                            f"{cfg['local_prefix']}_{_cycle_stamp(cycle)}_paired.csv")
        if not os.path.exists(path):
            try:
                status = noaa_atcf.fetch_ensemble(cfg["noaa_model"], cycle, cfg)
            except Exception as e:
                print(f"[{cfg['display']}-DL] cycle {_cycle_stamp(cycle)} 取用失敗: {e}")
                continue
            if status == noaa_atcf.FETCH_UNAVAILABLE:
                continue
        try:
            empty = pd.read_csv(path, comment="#").empty
        except Exception:
            empty = True
        if not empty:       # 補抓是給趨勢圖用的，沒有颱風就不必
            _backfill_noaa(cfg, cycle)
        if cfg.get("cyc_dir") and not noaa_atcf.has_genesis(os.path.join(
                cfg["cyc_dir"], f"{cfg['local_prefix']}_{_cycle_stamp(cycle)}_cyclogenesis.csv")):
            try:
                noaa_atcf.fetch_genesis(cfg["noaa_model"], cycle, cfg)
            except Exception as e:
                print(f"[{cfg['display']}-GENESIS] 生成追蹤取用失敗，沿用舊檔: {e}")
        return cycle, (None if empty else path)
    return None, None


# 補抓往前幾期（NOMADS 留兩天）：趨勢圖要有前幾期的平均路徑才畫得出來，
# 不補的話新加入的模式要等一兩天才有趨勢圖。檔案在就略過，所以只有第一次會真的下載。
NOAA_BACKFILL_CYCLES = 6


def _backfill_noaa(cfg: dict, latest: datetime) -> None:
    import noaa_atcf
    for i in range(1, NOAA_BACKFILL_CYCLES + 1):
        cycle = latest - timedelta(hours=6 * i)
        stamp = _cycle_stamp(cycle)
        try:
            if not os.path.exists(os.path.join(cfg["ensemble_dir"],
                                               f"{cfg['local_prefix']}_{stamp}_paired.csv")):
                noaa_atcf.fetch_ensemble(cfg["noaa_model"], cycle, cfg)
            if not os.path.exists(os.path.join(cfg["det_dir"],
                                               f"{cfg['local_prefix']}_{stamp}_deterministic.csv")):
                noaa_atcf.fetch_deterministic(cfg["noaa_model"], cycle, cfg)
        except Exception as e:
            print(f"[{cfg['display']}-BACKFILL] {stamp} 補抓失敗，略過: {e}")


def _fetch_newer_det(cfg: dict, ens_cycle: datetime | None) -> None:
    """抓比系集更新的決定報：決定報比系集早上架（ECMWF 早 30～60 分、NOAA 早
    約 50 分），等系集到齊才一起抓，等於白白晚一截。

    從最新一期往回找到系集那期為止，碰到已有的檔或抓到一期就停（更舊的不需要）。
    檔名照決定報自己的 cycle，_process_model 再逐颱風挑最新的一份。
    """
    if ens_cycle is None or not cfg.get("det_dir"):
        return
    fetcher = cfg.get("fetcher")
    if fetcher == "ecmwf":
        import ecmwf_bufr
        latest = ecmwf_bufr.latest_cycle()
    else:
        import noaa_atcf
        latest = noaa_atcf.latest_cycle()
    cycle = latest
    while cycle > ens_cycle:
        det_path = os.path.join(cfg["det_dir"],
                                f"{cfg['local_prefix']}_{_cycle_stamp(cycle)}_deterministic.csv")
        if os.path.exists(det_path):
            break
        try:
            if fetcher == "ecmwf":
                ok = ecmwf_bufr.fetch_deterministic_only(
                    cfg["ecmwf_model"], cycle, cfg, ref_mean_dir=MEAN_DIR, ref_prefix="WNC2-r2",
                    scratch_dir=ECMWF_SCRATCH_DIR)
            else:
                ok = noaa_atcf.fetch_deterministic(cfg["noaa_model"], cycle, cfg)
        except Exception as e:
            print(f"[{cfg['display']}-DET] {_cycle_stamp(cycle)} 決定報取用失敗: {e}")
            ok = False
        if ok:
            print(f"[{cfg['display']}-DET] 決定報 {_cycle_stamp(cycle)} 比系集新，先上")
            break
        cycle -= timedelta(hours=6)
    # 系集那期的決定報（NOAA 系集與決定報分開抓，這裡補；ECMWF 由 fetch_cycle 處理）。
    # 不能因為上面抓到更新的就跳過：快取重建時系集那期會缺，趨勢圖與校驗少一期
    if fetcher == "noaa":
        det_path = os.path.join(cfg["det_dir"],
                                f"{cfg['local_prefix']}_{_cycle_stamp(ens_cycle)}_deterministic.csv")
        if not os.path.exists(det_path):
            try:
                noaa_atcf.fetch_deterministic(cfg["noaa_model"], ens_cycle, cfg)
            except Exception as e:
                print(f"[{cfg['display']}-DET] {_cycle_stamp(ens_cycle)} 決定報取用失敗: {e}")


def _det_files(cfg: dict, ens_cycle: datetime) -> list[str]:
    """不早於系集那期的決定報檔，新 → 舊。"""
    d = cfg.get("det_dir")
    if not d or not os.path.isdir(d):
        return []
    out = []
    for name in os.listdir(d):
        if not (name.startswith(f"{cfg['local_prefix']}_") and name.endswith("_deterministic.csv")):
            continue
        c = _cycle_from_stamp(name)
        if c is not None and c >= ens_cycle:
            out.append((c, os.path.join(d, name)))
    return [p for _, p in sorted(out, reverse=True)]


def _cycle_from_stamp(name: str) -> datetime | None:
    """檔名（或時間戳）→ cycle，與 _cycle_stamp 互為反向；解不出來回 None。"""
    m = re.search(r"(\d{4})_(\d{2})_(\d{2})T(\d{2})_00", os.path.basename(name))
    if not m:
        return None
    y, mo, d, h = (int(g) for g in m.groups())
    return datetime(y, mo, d, h, tzinfo=timezone.utc)


def _latest_local_cyclogenesis(cfg: dict) -> tuple[datetime, str] | tuple[None, None]:
    """cyc_dir 內最新一期潛勢檔的 (cycle, 路徑)；檔名字典序即時間序。

    ECMWF 專用。潛勢總覽與系集檔的 cycle 會脫鉤：西北太平洋淨空時 ecmwf_bufr
    對不到颱風編號、不寫系集檔，但潛勢檔照樣逐期寫出。潛勢圖要跟著自己這份
    檔案的時間走，綁系集檔的 cycle 會讓它一起卡在最後一顆颱風消散的那期。
    """
    d = cfg.get("cyc_dir")
    if not d or not os.path.isdir(d):
        return None, None
    names = sorted(n for n in os.listdir(d)
                   if n.startswith(f"{cfg['local_prefix']}_")
                   and n.endswith("_cyclogenesis.csv"))
    if not names:
        return None, None
    return _cycle_from_stamp(names[-1]), os.path.join(d, names[-1])


def _get_cyclogenesis_csv(cfg: dict, stamp: str) -> str | None:
    """取得潛勢 CSV：優先用當期檔，否則下載；下載失敗才退而用目錄中最新檔。"""
    if not cfg.get("cyc_dir"):
        return None
    display = cfg["display"]
    if cfg.get("fetcher") in ("ecmwf", "noaa"):
        # ECMWF／NOAA 的潛勢檔是轉檔時一併寫出的，沒有可下載的遠端來源；
        # 也不綁當期 stamp，理由見 _latest_local_cyclogenesis
        _, path = _latest_local_cyclogenesis(cfg)
        if path is None:
            print(f"[{display}-GENESIS] {cfg['cyc_dir']} 內無可用潛勢檔")
            return None
        print(f"[{display}-GENESIS] 使用潛勢檔: {os.path.basename(path)}")
        return path
    path = os.path.join(cfg["cyc_dir"], f"{cfg['local_prefix']}_{stamp}_cyclogenesis.csv")
    if os.path.exists(path):
        print(f"[{display}-GENESIS] 使用當期潛勢檔: {path}")
        return path
    url = _remote_csv_url(cfg["remote"], "ensemble/cyclogenesis", stamp)
    try:
        _download_file(url, path, f"{display}-GENESIS")
        return path
    except Exception as e:
        print(f"[{display}-GENESIS] 下載失敗: {e}，嘗試使用目錄中最新檔")
        fallback = sorted(f for f in os.listdir(cfg["cyc_dir"]) if f.endswith('_cyclogenesis.csv'))
        if fallback:
            fb_path = os.path.join(cfg["cyc_dir"], fallback[-1])
            print(f"[{display}-GENESIS] 退而使用: {fb_path}")
            return fb_path
        return None


def _cleanup_old_downloads(cfg: dict) -> None:
    """刪除下載目錄中過舊的 cycle 檔，只保留最近 KEEP_CYCLES 期。

    這三個目錄原本只增不減（約 +20 MB/日）。舊檔也確實用不到：
    _resolve_cycle 最多只回溯 5 個 cycle，_get_cyclogenesis_csv 的退路
    也只取目錄中最新一檔。

    檔名為 {local_prefix}_YYYY_MM_DDTHH_00_*.csv，字典序即時間序，
    故直接依檔名排序後砍掉尾端以外的部分。
    """
    display = cfg["display"]
    name_re = re.compile(
        rf"^{re.escape(cfg['local_prefix'])}_\d{{4}}_\d{{2}}_\d{{2}}T\d{{2}}_00_\w+\.csv$")

    # 清理是輔助性的：排程無人值守，任何失敗都只警告，不可中斷預報產出
    # cyc_dir／det_dir 不是每個模式都有（ECMWF 無潛勢、WNC 無決定報），略過 None
    for d in (cfg["ensemble_dir"], cfg["mean_dir"], cfg.get("cyc_dir"), cfg.get("det_dir")):
        if not d:
            continue
        try:
            names = sorted(n for n in os.listdir(d) if name_re.match(n))
        except OSError as e:
            print(f"[{display}-CLEANUP] 警告: 無法列出 {d}: {e}")
            continue
        for name in names[:-KEEP_CYCLES]:
            try:
                os.remove(os.path.join(d, name))
                print(f"[{display}-CLEANUP] 已移除過舊下載檔: {name}")
            except OSError as e:
                print(f"[{display}-CLEANUP] 警告: 移除 {name} 失敗: {e}")


def _archive_forecast_map(save_path: str, init_time) -> list[tuple[str, str]]:
    """把剛畫好的系集路徑圖另存一份 {原檔名}_{YYYYMMDDHH}.png，留最新的 MAP_HISTORY_RUNS + 1 期。

    回傳比這期舊的前幾期 [(init ISO, 路徑), ...]，新到舊。同一期每輪重畫就覆蓋同一份，
    所以歷史圖是那一期最後一次的樣子（含後來才補上的決定報）。失敗只警告，不中斷預報。
    """
    base, ext = os.path.splitext(save_path)
    stamp = pd.Timestamp(init_time).strftime('%Y%m%d%H')
    try:
        shutil.copyfile(save_path, f"{base}_{stamp}{ext}")
    except OSError as e:
        print(f"[HISTORY] 警告: 另存 {save_path} 失敗: {e}")
    d, name = os.path.split(base)
    hist_re = re.compile(rf"^{re.escape(name)}_(\d{{10}}){re.escape(ext)}$")
    try:
        stamps = sorted((m.group(1) for m in map(hist_re.match, os.listdir(d)) if m), reverse=True)
    except OSError as e:
        print(f"[HISTORY] 警告: 無法列出 {d}: {e}")
        return []
    for old in stamps[MAP_HISTORY_RUNS + 1:]:
        try:
            os.remove(f"{base}_{old}{ext}")
        except OSError as e:
            print(f"[HISTORY] 警告: 移除 {base}_{old}{ext} 失敗: {e}")
    return [(datetime.strptime(x, '%Y%m%d%H').strftime('%Y-%m-%dT%H:00:00Z'), f"{base}_{x}{ext}")
            for x in stamps[:MAP_HISTORY_RUNS + 1] if x < stamp][:MAP_HISTORY_RUNS]


def _backfill_history(cfg: dict, tid: str, save_path: str, init_time) -> None:
    """功能上線前沒存到的前幾期：下載目錄還留著那期 CSV 就補畫路徑圖、補存互動地圖路徑點。

    只補缺的，補過檔案就在了，之後每輪都會直接略過。只往前找 MAP_HISTORY_RUNS 個
    6 小時（不跨過中間缺很多天的舊檔），補的圖不含決定報。
    """
    import json
    display = cfg['display']
    base, ext = os.path.splitext(save_path)
    for k in range(1, MAP_HISTORY_RUNS + 1):
        t = pd.Timestamp(init_time) - pd.Timedelta(hours=6 * k)
        png = f"{base}_{_run_stamp(t)}{ext}"
        jpath = os.path.join(OUTPUT_DIR, f"{tid}_Tracks_{_run_stamp(t)}.json")
        try:
            with open(jpath, encoding='utf-8') as fh:
                need_json = display not in json.load(fh).get('models', {})
        except (OSError, ValueError):
            need_json = True
        need_png = not os.path.exists(png)
        if not (need_png or need_json):
            continue
        name = f"{cfg['local_prefix']}_{_cycle_stamp(t)}_paired.csv"
        ens, mean = os.path.join(cfg['ensemble_dir'], name), os.path.join(cfg['mean_dir'], name)
        if not (os.path.exists(ens) and os.path.exists(mean)):
            continue
        try:
            df, t_init = load_forecast_dataframe(ens, tid)
            mdf, _ = load_forecast_dataframe(mean, tid)
            if df is None or df.empty:
                continue
            if need_png:
                plot_forecast_map(df, mdf, t_init, tid, png, model_name=display, mean_name=_ens_name(cfg))
            if need_json:
                _archive_tracks(tid, t_init, display, {
                    'members': [_track_points(g, t_init) for _, g in df.groupby('sample')],
                    'mean': _track_points(mdf, t_init)})
            print(f"[{display}-HISTORY] 補存 {tid} {t:%m/%d %HZ}")
        except Exception as e:
            print(f"[{display}-HISTORY] 補存 {tid} {t:%m/%d %HZ} 失敗，略過: {e}")


def _cleanup_stale_outputs(prefix: str, keep_ids: list[str], display: str) -> None:
    """移除本次未偵測到的颱風在此模式下的殘留產物。

    颱風從某模式的偵測結果消失時（例如某 cycle 的 GENC 不再追蹤某顆），
    舊的路徑圖、動畫 GIF 與幀目錄會永遠留在 OUTPUT_DIR，既佔空間也會被
    commit 進 repo，且 index.html 不會再引用它們。

    前綴以 ^ 錨定，確保無前綴的 WNC2-r2（output_prefix=""）不會誤刪
    WNC3_ / WNC2-r1_ / GENC_ 開頭的檔案。
    """
    if not os.path.isdir(OUTPUT_DIR):
        return
    keep = set(keep_ids)
    p = re.escape(prefix)
    file_re = re.compile(rf"^{p}((?:WP|CP|EP)\d{{6}})_"
                         rf"(?:Forecast_(?:Map(?:_\d{{10}}|_120h)?\.png|Animation\.gif)|Wind_Radii\.png|Strike_Probability\.png|Intensity_Plume\.png|Track_Trend\.png|Det_Track_Trend\.png)$")
    dir_re = re.compile(rf"^animation_frames_{p}((?:WP|CP|EP)\d{{6}})$")

    # 清理是輔助性的：排程無人值守，任何失敗都只警告，不可中斷預報產出
    try:
        names = sorted(os.listdir(OUTPUT_DIR))
    except OSError as e:
        print(f"[{display}-CLEANUP] 警告: 無法列出 {OUTPUT_DIR}: {e}")
        return

    for name in names:
        path = os.path.join(OUTPUT_DIR, name)
        is_dir = os.path.isdir(path)
        m = dir_re.match(name) if is_dir else file_re.match(name)
        if not m or m.group(1) in keep:
            continue
        try:
            shutil.rmtree(path) if is_dir else os.remove(path)
            print(f"[{display}-CLEANUP] 已移除殘留產物: {name}")
        except OSError as e:
            print(f"[{display}-CLEANUP] 警告: 移除 {name} 失敗: {e}")


def _cleanup_stale_jtwc(keep_ids: set[str]) -> None:
    """移除已無任何模式追蹤的颱風其「每顆一份」的產物。

    jtwc_{TID}.gif、{TID}_Model_Comparison.png、衛星雲圖與 1000 成員侵襲機率圖都不屬於單一
    paired 模式（同一顆真實颱風各模式共用），因此只能在所有模式都跑完、以 track_id 聯集判斷才安全，
    不能放進 _process_model。
    """
    if not os.path.isdir(OUTPUT_DIR):
        return
    jtwc_re = re.compile(r"^jtwc_((?:WP|CP|EP)\d{6})\.gif$|^((?:WP|CP|EP)\d{6})_Model_Comparison\.png$"
                         r"|^((?:WP|CP|EP)\d{6})_Tracks(?:_\d{10})?\.json$"
                         r"|^((?:WP|CP|EP)\d{6})_Shear\.png$"
                         r"|^((?:WP|CP|EP)\d{6})_OHC_Track\.png$"
                         rf"|^{SAT_DIR_PREFIX}((?:WP|CP|EP)\d{{6}})\.json$"
                         rf"|^{re.escape(WNC2_LE_CONFIG['local_prefix'])}_((?:WP|CP|EP)\d{{6}})_(?:Strike_Probability|Intensity_Plume|Strike_\d+_\w+h|Wind34_Probability)\.png$")
    try:
        names = sorted(os.listdir(OUTPUT_DIR))
    except OSError as e:
        print(f"[CLEANUP] 警告: 無法列出 {OUTPUT_DIR}: {e}")
        return
    for name in names:
        m = jtwc_re.match(name)
        # 每個分支各佔一個群組，命中的那個才有值
        if not m or next(g for g in m.groups() if g) in keep_ids:
            continue
        try:
            os.remove(os.path.join(OUTPUT_DIR, name))
            print(f"[CLEANUP] 已移除殘留的每顆颱風共用圖: {name}")
        except OSError as e:
            print(f"[CLEANUP] 警告: 移除 {name} 失敗: {e}")
    # 衛星雲圖動畫的幀目錄（目錄要用 rmtree，不放進上面的檔案正則）
    sat_re = re.compile(rf"^{SAT_DIR_PREFIX}((?:WP|CP|EP)\d{{6}})_\w+$")
    for name in names:
        m = sat_re.match(name)
        path = os.path.join(OUTPUT_DIR, name)
        if not m or m.group(1) in keep_ids or not os.path.isdir(path):
            continue
        shutil.rmtree(path, ignore_errors=True)
        print(f"[CLEANUP] 已移除殘留的衛星雲圖動畫: {name}")


def _cleanup_legacy_names() -> None:
    """清除改名前（WNC-R2／WNC-R1）留在磁碟上的下載檔與輸出產物。

    現行的清理函式都以 MODEL_CONFIGS 目前的 prefix 建正則，掃不到舊檔名，
    舊檔會就這樣一直留著（下載檔約 20 MB/日，圖檔還會被 commit 進 repo）。
    這裡按舊 prefix 精確比對後刪除；比對用 ^ 錨定並要求完整的時間戳／檔名格式，
    不做寬鬆的 startswith，以免誤刪其他東西。
    """
    if not LEGACY_PREFIXES:
        return

    # 下載目錄：{legacy}_YYYY_MM_DDTHH_00_*.csv
    dirs = {d for cfg in MODEL_CONFIGS
            for d in (cfg["ensemble_dir"], cfg["mean_dir"], cfg.get("cyc_dir"), cfg.get("det_dir"))
            if d}
    csv_re = re.compile(
        r"^(?:%s)_\d{4}_\d{2}_\d{2}T\d{2}_00_\w+\.csv$"
        % "|".join(re.escape(x) for x in LEGACY_PREFIXES))
    for d in sorted(dirs):
        try:
            names = [n for n in os.listdir(d) if csv_re.match(n)]
        except OSError as e:
            print(f"[LEGACY-CLEANUP] 警告: 無法列出 {d}: {e}")
            continue
        for name in names:
            try:
                os.remove(os.path.join(d, name))
                print(f"[LEGACY-CLEANUP] 已移除舊命名下載檔: {d}/{name}")
            except OSError as e:
                print(f"[LEGACY-CLEANUP] 警告: 移除 {name} 失敗: {e}")

    # 輸出目錄：舊 prefix 的路徑圖／動畫／幀目錄／潛勢圖
    if not os.path.isdir(OUTPUT_DIR):
        return
    p_alt = "|".join(re.escape(x) for x in LEGACY_PREFIXES)
    out_re = re.compile(rf"^(?:{p_alt})_(?:WP|CP|EP)\d{{6}}_Forecast_(?:Map\.png|Animation\.gif)$"
                        rf"|^WP_Genesis_Potential_(?:{p_alt})\.png$")
    dir_re = re.compile(rf"^animation_frames_(?:{p_alt})_(?:WP|CP|EP)\d{{6}}$")
    try:
        names = sorted(os.listdir(OUTPUT_DIR))
    except OSError as e:
        print(f"[LEGACY-CLEANUP] 警告: 無法列出 {OUTPUT_DIR}: {e}")
        return
    for name in names:
        path = os.path.join(OUTPUT_DIR, name)
        is_dir = os.path.isdir(path)
        if not (dir_re.match(name) if is_dir else out_re.match(name)):
            continue
        try:
            shutil.rmtree(path) if is_dir else os.remove(path)
            print(f"[LEGACY-CLEANUP] 已移除舊命名產物: {name}")
        except OSError as e:
            print(f"[LEGACY-CLEANUP] 警告: 移除 {name} 失敗: {e}")


def _genesis_range_hours(cfg: dict, cycle: datetime) -> int:
    """該模式此次 cycle 的名目預報時距（潛勢圖標題用）。

    Weather Lab 的四個模式一律 360h；ECMWF 的 IFS 在 06Z／18Z 只跑 144h，
    標題寫死 360 會與圖上實際內容不符。
    """
    if cfg.get("fetcher") == "noaa":
        return 120      # NCEP 的生成追蹤只跑到 120h
    if cfg.get("fetcher") != "ecmwf":
        return 360
    import ecmwf_bufr
    return ecmwf_bufr.forecast_range_hours(cfg["ecmwf_model"], cycle)


def _process_model(cfg: dict, get_jtwc_text, download_jtwc_img) -> tuple[str | None, list[dict]]:
    """執行單一模式的完整流程：解析 cycle、下載 CSV、繪製潛勢圖與各颱風產品。

    get_jtwc_text / download_jtwc_img 由 main() 傳入，帶跨模式快取
    （同一顆颱風的 JTWC 官方資料與模式無關，不必重複下載）。
    回傳 (潛勢圖路徑或 None, storms 清單)。
    """
    display = cfg["display"]
    print(f"\n[{display}] === 開始處理 {display} 模式 ===")

    cycle, csv_path = _resolve_cycle(cfg)
    if cycle is None and cfg.get("fetcher") == "ecmwf":
        # 五期全都還沒上架時連 cycle 都定不出來，改拿最新潛勢檔的 cycle 頂替，
        # 至少讓潛勢總覽跟著更新（早期版本在這裡直接拋錯，整個模式從網頁消失）。
        cycle, _ = _latest_local_cyclogenesis(cfg)
    if cycle is None:
        raise RuntimeError(f"無法取得最近 5 個 cycle 的 {display} ensemble CSV")
    if csv_path is None:
        # 模式已經不追任何颱風。照實走完流程：track_ids 會是空的，
        # _cleanup_stale_outputs 把殘留的路徑圖與動畫清掉，網頁上這個模式
        # 就跟 WNC 一樣只剩潛勢總覽，不會掛著早就結束的舊路徑。
        print(f"[{display}] 本期無追蹤中的颱風，僅更新潛勢總覽")
    if cycle != _latest_cycle():
        print(f"[{display}] 回退至 cycle: {cycle.strftime('%Y-%m-%d %HZ')}")
    stamp = _cycle_stamp(cycle)

    # 下載 Ensemble Mean 檔（ECMWF／NOAA 的平均是轉檔時一併算出的，沒有遠端來源）
    mean_csv_path = os.path.join(cfg["mean_dir"], f"{cfg['local_prefix']}_{stamp}_paired.csv")
    if not os.path.exists(mean_csv_path) and cfg.get("remote"):
        _download_file(_remote_csv_url(cfg["remote"], "ensemble_mean/paired", stamp),
                       mean_csv_path, f"{display}-MEAN")

    # 用當前 cycle 的 mean CSV 偵測颱風，確保不會抓到舊資料。
    # csv_path 是 None 代表這期根本沒有系集檔，此時不能讓 _auto_detect_track_ids
    # 退去讀目錄裡的舊檔，否則會拿早就消散的颱風重畫一次路徑圖。
    # ECMWF／NOAA 的 CP/EP 颱風以 WNC2-r2（配對基準，排在前面已下載）判定的為準
    known_ids = (set(_auto_detect_track_ids(MEAN_DIR)) if cfg.get("fetcher") and csv_path
                 else None)
    track_ids = (_auto_detect_track_ids(cfg["mean_dir"], preferred_path=mean_csv_path,
                                        model_prefix=cfg["local_prefix"], known_ids=known_ids)
                 if csv_path else [])
    if cfg.get("fetcher") == "noaa":
        # NOAA 檔案收下了所有 JTWC 有編號的颱風；WNC 沒有的不另外開颱風頁
        track_ids = [t for t in track_ids if t in (known_ids or set())]
    jtwc_forecast_urls, jtwc_text_urls = _build_jtwc_urls(track_ids)

    # 先清掉本模式已不再追蹤的颱風產物，再產生本次結果
    _cleanup_stale_outputs(cfg["output_prefix"], track_ids, display)

    # 決定報（ECMWF／NOAA 才有）：可能比系集新一兩期（見 _fetch_newer_det），
    # 逐颱風挑最新一份有這顆的
    det_paths = _det_files(cfg, cycle) if cfg.get("det_dir") else []

    # 西太平洋潛勢預報圖
    genesis_map_path = None
    cyc_csv_path = _get_cyclogenesis_csv(cfg, stamp)
    if cfg.get("genesis_png") and cyc_csv_path and os.path.exists(cyc_csv_path):
        print(f"[{display}-GENESIS] 正在繪製西太平洋潛勢預報圖...")
        # 時距用潛勢檔自己的 cycle 推：ECMWF 兩邊的 cycle 會脫鉤，而 IFS 的
        # 06Z／18Z 只跑 144h，拿系集檔的 cycle 去算會在標題寫錯時距
        genesis_map_path = plot_genesis_potential_map(
            cyc_csv_path, os.path.join(OUTPUT_DIR, cfg["genesis_png"]), model_name=_ens_name(cfg),
            range_hours=_genesis_range_hours(cfg, _cycle_from_stamp(cyc_csv_path) or cycle))

    # 逐颱風產出：路徑圖、JTWC 官方圖、動畫幀序列與 GIF
    storms = []
    prefix = cfg["output_prefix"]
    for tid in track_ids:
        print(f"\n[{display}] === 處理颱風 {tid} ===")
        try:
            df, init_time = load_forecast_dataframe(csv_path, tid)
            mean_df, _ = load_forecast_dataframe(mean_csv_path, tid)
            current_info = extract_current_info(mean_df)

            # 決定報是加分項：這顆颱風在決定報裡追不到（或整份檔沒下載到）時
            # 就少畫一條線，不影響系集本身的產出
            det_df, det_init, det_label = None, None, cfg.get("det_label")
            for det_path in det_paths:
                try:
                    det_df, det_init = load_forecast_dataframe(det_path, tid)
                except Exception:
                    det_df = None
                    continue
                if det_df is not None and not det_df.empty:
                    break
            if det_df is None:
                print(f"[{display}-DET] {tid} 無決定報路徑")
            elif det_label and pd.Timestamp(det_init) != pd.Timestamp(init_time):
                # 比系集新的決定報：圖例標出它自己的起報時間，免得被當成同一期
                det_label = f"{det_label} · {pd.Timestamp(det_init):%d/%HZ}"

            if tid in jtwc_text_urls:
                print(f"[JTWC] 嘗試從 JTWC web.txt 抓取 {tid} 資料...")
                jtwc_data = get_jtwc_text(tid, jtwc_text_urls)
                if jtwc_data:
                    current_info['jtwc'] = jtwc_data
                    # 目前強度優先採用 JTWC web.txt 的最大持續風速
                    max_wind = jtwc_data.get('max_winds_kt')
                    if max_wind is not None:
                        try:
                            current_info['wind'] = float(max_wind)
                            current_info['category'] = ss_category(current_info['wind'])
                            print(f"[JTWC] 目前強度已更新為 web.txt: {int(float(max_wind))} kt")
                        except Exception:
                            print("[JTWC] 警告: max_winds_kt 格式異常，保留原始強度")

            save_path = os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Forecast_Map.png")
            plot_forecast_map(df, mean_df, init_time, tid, save_path, model_name=display,
                              det_df=det_df, det_label=det_label, mean_name=_ens_name(cfg))
            _backfill_history(cfg, tid, save_path, init_time)
            map_history = _archive_forecast_map(save_path, init_time)
            # 0～120 小時的系集路徑圖（網頁放在完整路徑圖上面）。加分項，失敗只略過
            map120_path = None
            try:
                map120_path = plot_forecast_map(
                    df, mean_df, init_time, tid, os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Forecast_Map_120h.png"),
                    model_name=display, det_df=det_df, det_label=det_label, mean_name=_ens_name(cfg), max_h=120)
            except Exception as e:
                print(f"[{display}-MAP120] 0–120 h 路徑圖失敗，略過: {e}")
            # 暴風圈圖：成員帶暴風半徑的模式才畫（WeatherNext、ECMWF、NOAA）
            wind_radii_path = None
            try:
                wind_radii_path = plot_wind_radii_map(
                    df, mean_df, init_time, tid, os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Wind_Radii.png"),
                    model_name=display, mean_name=_ens_name(cfg))
            except Exception as e:
                print(f"[{display}-RADII] 暴風圈圖失敗，略過: {e}")

            # 侵襲機率圖：加分項，失敗只略過這張
            strike_path, city_strike, tw_counties = None, None, None
            try:
                member_tracks = _member_tracks(df, init_time)
                city_strike = city_strike_stats(member_tracks, init_time)
                tw_counties = county_window_stats(member_tracks, init_time)
                strike_path = plot_strike_probability(
                    member_tracks, init_time, tid,
                    os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Strike_Probability.png"),
                    model_name=_ens_name(cfg))
            except Exception as e:
                print(f"[{display}-STRIKE] 侵襲機率圖失敗，略過: {e}")

            det_name = cfg.get('det_name')
            has_det = det_df is not None and not det_df.empty and bool(det_name)
            city_strike_det = None
            if has_det:
                try:
                    city_strike_det = city_strike_stats(_member_tracks(det_df, det_init), det_init)
                except Exception as e:
                    print(f"[{display}-DET] 決定報城市表失敗，略過: {e}")

            plume_path, ri_prob = None, None
            try:
                plume_path, ri_prob = plot_intensity_plume(
                    paired_member_series(df, init_time), init_time, tid,
                    os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Intensity_Plume.png"),
                    model_name=display,
                    det=paired_member_series(det_df, init_time)[0] if has_det else None,
                    det_name=(f"{det_name} · {pd.Timestamp(det_init):%d/%HZ}"
                              if has_det and pd.Timestamp(det_init) != pd.Timestamp(init_time) else det_name))
            except Exception as e:
                print(f"[{display}-PLUME] 強度羽狀圖失敗，略過: {e}")

            trend_path = None
            try:
                trend_path = plot_track_trend(
                    load_trend_means(cfg, cycle, tid), tid,
                    os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Track_Trend.png"), model_name=_ens_name(cfg))
            except Exception as e:
                print(f"[{display}-TREND] 趨勢圖失敗，略過: {e}")
            det_trend_path = None
            if det_name and cfg.get('det_dir'):
                try:
                    det_trend_path = plot_track_trend(
                        load_trend_means(cfg, max(pd.Timestamp(cycle), pd.Timestamp(det_init)) if has_det else cycle,
                                     tid, det=True), tid,
                        os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Det_Track_Trend.png"),
                        model_name=det_name, colors=TREND_DET_COLORS, latest_color=DET_COLOR,
                        track_kind='決定報 Deterministic')
                except Exception as e:
                    print(f"[{display}-DET] 決定報趨勢圖失敗，略過: {e}")

            download_jtwc_img(tid, OUTPUT_DIR, jtwc_forecast_urls)

            print("[ANIMATION] 正在生成幀序列...")
            frames_dir = os.path.join(OUTPUT_DIR, f"animation_frames_{prefix}{tid}")
            # 清除舊幀，避免幀數減少時殘留上次多餘的圖
            if os.path.isdir(frames_dir):
                for _old in os.listdir(frames_dir):
                    # .png 是改存 WebP 前的舊幀，一併清掉
                    if _old.startswith("frame_") and _old.endswith((".png", ".webp")):
                        os.remove(os.path.join(frames_dir, _old))
            # 幀存成 WebP 給網頁播放器；GIF 已停產，不需要回傳的路徑清單
            generate_frame_sequence(df, mean_df, init_time, tid, frames_dir,
                                    max_frames=72, model_name=display,
                                    det_df=det_df, det_label=det_label,
                                    mean_name=_ens_name(cfg))

            # 預報 GIF 已停產：網頁播放器用的是幀，GIF 沒有地方引用，每輪卻佔 ~57 MB。
            # 停產前留下的舊檔在這裡順手刪掉
            old_gif = os.path.join(OUTPUT_DIR, f"{prefix}{tid}_Forecast_Animation.gif")
            if os.path.exists(old_gif):
                try:
                    os.remove(old_gif)
                except OSError as e:
                    print(f"[{display}-CLEANUP] 警告: 移除 {old_gif} 失敗: {e}")

            storms.append({
                'track_id': tid,
                'model': display,
                'ens_name': _ens_name(cfg),
                'forecast_map_path': save_path,
                'forecast_map_init': pd.Timestamp(init_time).strftime('%Y-%m-%dT%H:%M:%SZ'),
                'forecast_map_history': map_history,
                'forecast_map_120_path': map120_path,
                'wind_radii_path': wind_radii_path,
                'strike_map_path': strike_path,
                'city_strike': city_strike,
                'tw_counties': tw_counties,
                'plume_path': plume_path,
                'trend_path': trend_path,
                'det_name': det_name if has_det else None,
                'city_strike_det': city_strike_det,
                'det_trend_path': det_trend_path,
                'track_points': {
                    'members': [_track_points(g, init_time) for _, g in df.groupby('sample')],
                    'mean': _track_points(mean_df, init_time),
                    'det': _track_points(det_df, det_init) if has_det else [],
                    'det_init': (pd.Timestamp(det_init).strftime('%Y-%m-%dT%H:%M:%SZ')
                                 if has_det else None),
                    'det_name': det_name if has_det else None},
                'ri_prob': ri_prob,
                'current_info': current_info,
                'frames_dir': frames_dir,
                # 供 main() 組模式比較圖用；不會進到網頁 HTML
                'mean_df': mean_df,
                'det_df': det_df,
                'det_init_time': det_init if has_det else None,
                'init_time': init_time,
            })
            print(f"[{display}-DONE] 完成颱風 {tid} 的處理")
        except Exception as e:
            print(f"[{display}-ERROR] 處理 {tid} 時發生錯誤: {e}")
            continue

    # 放在最後：本次要用的下載檔都已讀取完畢，不會刪到正在使用的檔
    _cleanup_old_downloads(cfg)

    return genesis_map_path, storms


def main():
    # 先清掉改名前殘留的舊檔，避免與本次產出的新命名檔案並存
    _cleanup_legacy_names()

    # 同一顆颱風的各模式 track_id 相同時，JTWC 官方資料（web.txt、預報圖）
    # 只跟真實颱風有關、與模式無關，故在本次執行內快取，避免重複下載。
    jtwc_text_cache: dict = {}
    jtwc_image_downloaded: set = set()

    def get_jtwc_text_cached(track_id: str, urls: dict) -> dict:
        if track_id in jtwc_text_cache:
            print(f"[JTWC] 使用本次執行已抓取的 web.txt 快取: {track_id}")
            return jtwc_text_cache[track_id]
        data = scrape_jtwc_text_product(track_id, jtwc_text_urls=urls)
        # 只快取成功結果；失敗（空字典）不快取，讓下一個模式的迴圈有機會重試
        if data:
            jtwc_text_cache[track_id] = data
        return data

    def download_jtwc_image_cached(track_id: str, output_dir: str, forecast_urls: dict) -> None:
        if track_id in jtwc_image_downloaded:
            print(f"[JTWC] 預報圖本次執行已下載過，略過重複下載: {track_id}")
            return
        # 只有下載成功才標記，失敗（回傳 None）時讓下一個模式的迴圈重試
        if download_jtwc_image(track_id, output_dir, jtwc_forecast_urls=forecast_urls):
            jtwc_image_downloaded.add(track_id)

    storms: list[dict] = []
    genesis_maps: list[tuple[str, str]] = []
    for cfg in MODEL_CONFIGS:
        try:
            genesis_map_path, model_storms = _process_model(
                cfg, get_jtwc_text_cached, download_jtwc_image_cached)
        except Exception as e:
            # 主模式（required）失敗時中止；其餘模式失敗僅略過，不拖垮整體流程
            if cfg["required"]:
                raise
            print(f"[{cfg['display']}-ERROR] 模式處理失敗，略過: {e}")
            continue
        if genesis_map_path:
            # 帶上 display 名稱：網頁端要用它當分頁標籤，從檔名反猜既脆弱又容易撞名
            genesis_maps.append((_ens_name(cfg), genesis_map_path))
        storms.extend(model_storms)

    # WNC2 1000 成員路徑聚類圖：放在潛勢頁當一個分頁。加分項，失敗不影響其他產品
    try:
        cluster_path, le_csv = _process_large_ensemble()
    except Exception as e:
        print(f"[{WNC2_LE_CONFIG['display']}-ERROR] 大系集處理失敗，略過: {e}")
        cluster_path, le_csv = None, None
    if cluster_path:
        genesis_maps.append((WNC2_LE_CONFIG["display"], cluster_path))
    try:
        write_genesis_signals([lbl for lbl, _ in genesis_maps])
    except Exception as e:
        print(f"[GENESIS] 寫入生成訊號失敗，略過: {e}")

    # 1000 成員侵襲機率圖：每顆颱風一張，掛在該颱風第一個模式的 storm dict 上
    # （與模式比較圖同樣是「每顆一份」）。加分項，失敗不影響其他產品
    if le_csv:
        le_name = WNC2_LE_CONFIG["display"]
        le_file = WNC2_LE_CONFIG["local_prefix"]   # 檔名用；顯示名稱有空格
        try:
            le_tracks, le_init, le_n, le_series = load_large_ensemble_tracks(le_csv)
            for tid in dict.fromkeys(s['track_id'] for s in storms):
                if tid not in le_tracks:
                    continue
                path = plot_strike_probability(
                    le_tracks[tid], le_init, tid,
                    os.path.join(OUTPUT_DIR, f"{le_file}_{tid}_Strike_Probability.png"),
                    model_name=le_name, n_members=le_n)
                head = next(s for s in storms if s['track_id'] == tid)
                head['city_strike_1000'] = city_strike_stats(le_tracks[tid], le_init, n_total=le_n)
                head['tw_counties_1000'] = county_window_stats(le_tracks[tid], le_init, n_total=le_n)
                try:
                    plume, ri = plot_intensity_plume(
                        le_series.get(tid, []), le_init, tid,
                        os.path.join(OUTPUT_DIR, f"{le_file}_{tid}_Intensity_Plume.png"),
                        model_name=le_name, n_members=le_n)
                    if plume:
                        head['plume_1000_path'], head['ri_1000'] = plume, ri
                except Exception as e:
                    print(f"[{le_name}-PLUME] 1000 成員強度羽狀圖失敗，略過: {e}")
                if path:
                    head['strike_1000_path'] = path
                extra = []
                for t0, t1 in STRIKE_WINDOWS:
                    lbl = f"{t0}–{t1} h" if t1 is not None else f"{t0} h+"
                    fn = f"{le_file}_{tid}_Strike_{t0}_{t1 if t1 is not None else 'end'}h.png"
                    try:
                        p_ = plot_strike_probability(
                            window_tracks(le_tracks[tid], t0, t1), le_init, tid,
                            os.path.join(OUTPUT_DIR, fn), model_name=le_name, n_members=le_n,
                            title=f"侵襲機率 Strike Probability  {lbl}",
                            subtitle=f"這段時間內路徑在 {STRIKE_RADIUS_DEG:g}° 內 track within {STRIKE_RADIUS_DEG:g}°",
                            extent_tracks=le_tracks[tid])
                        if p_:
                            extra.append((lbl, p_))
                    except Exception as e:
                        print(f"[{le_name}-STRIKE] {lbl} 失敗，略過: {e}")
                try:
                    radii = load_large_ensemble_radii(le_csv, tid)
                    if radii:
                        p_ = plot_strike_probability(
                            le_tracks[tid], le_init, tid,
                            os.path.join(OUTPUT_DIR, f"{le_file}_{tid}_Wind34_Probability.png"),
                            model_name=le_name, n_members=le_n,
                            title='34 kt 暴風機率 34-kt Wind Probability',
                            subtitle='任一時刻進入 34 kt 暴風圈 inside the 34-kt wind radii at any time',
                            field=lambda ext, u360, _r=radii: compute_wind34_probability(
                                [(_normalize_lon_values(m[0], use_360=u360), *m[1:]) for m in _r],
                                ext, le_n),
                            extent_tracks=le_tracks[tid])
                        if p_:
                            extra.append(('34 kt', p_))
                except Exception as e:
                    print(f"[{le_name}-WIND34] 暴風圈機率失敗，略過: {e}")
                if extra:
                    head['strike_1000_extra'] = extra
        except Exception as e:
            print(f"[{le_name}-STRIKE] 1000 成員侵襲機率圖失敗，略過: {e}")

    # 模式比較圖：所有模式跑完才有完整素材，故放在迴圈之後統一產生。
    # 一顆颱風一張，掛在該颱風第一個模式的 storm dict 上，網頁端就能當成
    # 這顆颱風的共用圖（與 JTWC 官方圖同樣是「每顆一份」而非「每模式一份」）。
    for tid in dict.fromkeys(s['track_id'] for s in storms):
        group = [s for s in storms if s['track_id'] == tid]
        entries, init_times = {}, {}
        for s in group:
            model = s['model']
            if s.get('mean_df') is not None:
                entries[model] = s['mean_df']
                init_times[model] = s.get('init_time')
            if s.get('det_df') is not None and not s['det_df'].empty:
                entries[f'{model}-DET'] = s['det_df']
                init_times[f'{model}-DET'] = s.get('det_init_time') or s.get('init_time')
        path = plot_model_comparison_map(
            tid, entries, os.path.join(OUTPUT_DIR, f"{tid}_Model_Comparison.png"),
            init_times=init_times)
        if path:
            group[0]['comparison_map_path'] = path

    try:
        write_tracks_json(storms)
    except Exception as e:
        print(f"[TRACKMAP] 互動地圖資料失敗，略過: {e}")

    # 路徑校驗：存本輪預報與實況、算成績單，掛在各颱風第一個 storm dict 上。
    # 加分項，失敗不影響其他產品
    try:
        archive_verification(storms)
        archive_noaa_backfill(storms)
        backfill_verif_wind(storms)
        card = compute_scorecard()
        for tid in dict.fromkeys(s['track_id'] for s in storms):
            head = next(s for s in storms if s['track_id'] == tid)
            head['scorecard'] = card.get(tid, {})
            head['scorecard_all'] = card.get('_all', {})
    except Exception as e:
        card = {}
        print(f"[VERIF] 路徑校驗失敗，略過: {e}")
    try:
        update_storm_archive(storms, card)
    except Exception as e:
        print(f"[ARCHIVE] 颱風歷史存檔失敗，略過: {e}")

    try:
        make_official_forecasts(storms)
    except Exception as e:
        print(f"[OFFICIAL] 官方預報比較失敗，略過: {e}")

    try:
        ohc_path = make_ohc_map(storms)
    except Exception as e:
        ohc_path = None
        print(f"[OHC] 海洋熱含量圖失敗，略過: {e}")
    for tid in dict.fromkeys(s['track_id'] for s in storms):
        next(s for s in storms if s['track_id'] == tid)['ohc_path'] = ohc_path

    # 目前的衛星雲圖：每顆颱風一組。加分項，失敗不影響其他產品
    try:
        sat = make_satellite_maps(storms)
    except Exception as e:
        sat = {}
        print(f"[SAT] 衛星雲圖失敗，略過: {e}")
    for head in _storm_heads(storms):
        head['satellite_maps'] = sat.get(head['track_id'], [])

    # 高空圖（500 hPa 駛流場、850 hPa）：每顆颱風頁共用同一組區域圖。加分項，失敗不影響其他產品
    try:
        steer = make_steering_maps(storms)
    except Exception as e:
        steer = {}
        print(f"[STEER] 高空圖失敗，略過: {e}")
    for tid in dict.fromkeys(s['track_id'] for s in storms):
        next(s for s in storms if s['track_id'] == tid).update(steering_maps=steer.get('steer', []), t850_maps=steer.get('t850', []))

    # 「3D Beta」頁的即時資料。加分項，失敗不影響其他產品（頁面沿用上一輪的檔案）
    try:
        update_view3d(storms)
    except Exception as e:
        print(f"[3D] 更新失敗，略過: {e}")

    # 沿 AIFS 路徑的垂直風切：每顆颱風一張。加分項，失敗不影響其他產品
    try:
        shear = make_shear_charts(storms)
    except Exception as e:
        shear = {}
        print(f"[SHEAR] 風切圖失敗，略過: {e}")
    for head in _storm_heads(storms):
        head['shear_path'] = shear.get(head['track_id'])

    # 只留下本次仍在追蹤的颱風產物（JTWC 官方圖與模式比較圖都是每顆颱風一份，
    # 跨模式共用，須等所有模式跑完才知道哪些颱風已完全消失）
    _cleanup_stale_jtwc({s['track_id'] for s in storms})

    # 生成預報網站 HTML（支援多顆颱風；storms 順序決定卡片與分頁排序）
    print("\n[HTML] 正在生成預報網站...")
    from generate_forecast_website import generate_forecast_html
    generate_forecast_html(storms, os.path.join(OUTPUT_DIR, "index.html"),
                           genesis_map_paths=genesis_maps)

    print("\n[DONE] 所有颱風處理完成")


if __name__ == "__main__":
    main()
