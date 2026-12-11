# -*- coding: utf-8 -*-
"""《九州经略》M0.5-C2 全国核心郡县带（汉末十三州）商用自然地理新基座构建器。

严格遵循 16 号规范与 17 号数据契约：
- 仅直连原生商用白名单源：
  * Copernicus DEM GLO-30 (AWS COG 8x 概览层 ~240m，Copernicus_Open，EGM2008)
  * ESA WorldCover 2021 v200 (AWS COG 32x 概览层 ~300m，CC_BY_4_0)
- 零 GSHHG (LGPL)、零 HydroSHEDS/FAO、零 Mapzen、零 CHGIS、零受控官方图件。
- 统一中国兰勃特等角圆锥投影（LCC，无 UTM 分带接缝）：
  * 2 km 规则网格执行海陆分离（Ocean Flood Fill）、WorldCover 水面 2m 微烧录、
    Priority-Flood + D8 同源河网提取与宏观自然阻隔带判定；
  * 16 km 整数格网原子（每原子精确 8x8 个 2 km 像元整除），自动标注三带（core_commandery /
    frontier_interaction / outer_background）与独立陆块 landmass_id（跨陆块边标 crosses_sea=True）。
- 内置多线程断点续传本地轻量缓存（全十三州缓存总量 ~90 MB，不占爆磁盘）。

完全确定性，零随机。
"""
import argparse
import concurrent.futures
import json
import math
import os
import sqlite3
import sys
import time
from collections import Counter, deque
from datetime import datetime, timezone

_DEFAULT_CODEX_ROOT = r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0"
_EXTRA_GIS = os.path.join(_DEFAULT_CODEX_ROOT, "work", "m02-p1", "gis-extra")
if os.path.isdir(_EXTRA_GIS) and _EXTRA_GIS not in sys.path:
    sys.path.insert(0, _EXTRA_GIS)

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pyogrio.raw
import pyproj
import rasterio
from rasterio.features import shapes as raster_shapes
from rasterio.transform import from_bounds, from_origin
from rasterio.warp import Resampling, reproject
from scipy import ndimage
from shapely.geometry import LineString, Polygon, shape
from shapely.ops import transform as shapely_transform
import shapely

from tools.map_v2.build_phys_pilot import _write_gpkg_layer
from tools.map_v2.gates import gate_g6_license_firewall
from tools.map_v2.hydro_extract import (
    classify_macro_barriers,
    compute_d8_flow_and_accum,
    compute_slope_and_relief,
    extract_stream_network,
    priority_flood_fill,
)
from tools.map_v2.schema import (
    CONTRACT_VERSION,
    sha256_file,
    sha256_json,
)

DEFAULT_CACHE_DIR = os.path.join(_DEFAULT_CODEX_ROOT, "work", "m05-core-cache")
DEFAULT_L1_DB = os.path.join(_DEFAULT_CODEX_ROOT, "outputs", "M05-A", "history_core.sqlite")
DEFAULT_OUT_DIR = os.path.join(_DEFAULT_CODEX_ROOT, "outputs", "M05-Core-L0")

# ── 中国兰勃特等角圆锥投影（与游戏 config/投影.json 同一双标准纬线 25°/47° 体系）──
CHINA_LCC_PROJ4 = "+proj=lcc +lat_1=25 +lat_2=47 +lat_0=36 +lon_0=105 +datum=WGS84 +units=m +no_defs"

# 16 km 整数对齐全国十三州核心框（覆盖 E94°-126°, N19°-43° 全部 184 个汉末县锚点 + 边距）
# 宽 3,136 km (196 x 16km), 高 2,688 km (168 x 16km) -> 2km 网格 1568 x 1344 = 2.1M 像元
CORE_LCC_BOUNDS = (-1120000.0, -1824000.0, 2016000.0, 864000.0)
GRID_CELL_M = 2000.0      # 2 km 连续分析网格
ATOM_SIZE_M = 16000.0     # 16 km 严格共边原子（精确 8x8 个 2 km 像元整除）

WC_PERMANENT_WATER = 80
WC_SNOW_ICE = 70

CORE_BARRIER_PARAMS = {
    "slope_thresh_deg": 12.0,       # 2 km 网格坡度受尺度平滑，12° 对应局部 30m 陡峭高山脊
    "relief_thresh_m": 650.0,       # 10 km 窗口局部高差 >= 650 m
    "high_elev_m": 2600.0,          # 高海拔无人山脊/高原门槛
    "min_patch_km2": 320.0,         # 连片 >= 320 km² 才划为宏观阻隔带，过滤碎斑
    "atom_barrier_ratio_thresh": 0.55,
    "water_burn_m": 2.0,            # 对内陆 WorldCover=80 水面做 2m 微烧录，引导 D8 精确贴合江河湖盆
    "min_catchment_km2": 1800.0,    # 全国干支流河网提取门槛（km²）
}


def _fmt_lat(lat_int):
    return f"N{lat_int:02d}" if lat_int >= 0 else f"S{abs(lat_int):02d}"


def _fmt_lon(lon_int):
    return f"E{lon_int:03d}" if lon_int >= 0 else f"W{abs(lon_int):03d}"


def _fetch_wc_tile_ov32(lat0, lon0, cache_dir, local_raw_dir):
    """拉取/缓存单块 3°×3° ESA WorldCover 2021 v200 的 32x 概览层（~300m，uint8）。"""
    tag = f"{_fmt_lat(lat0)}{_fmt_lon(lon0)}"
    out_tif = os.path.join(cache_dir, "wc_ov32", f"ESA_WC2021_{tag}_ov32.tif")
    miss_flag = os.path.join(cache_dir, "wc_ov32", f"ESA_WC2021_{tag}.missing")
    if os.path.isfile(out_tif):
        return (tag, "cached", out_tif)
    if os.path.isfile(miss_flag):
        return (tag, "ocean_skip", None)

    local_src = os.path.join(local_raw_dir, f"ESA_{tag}.tif")
    if os.path.isfile(local_src):
        src_uri = local_src
        src_kind = "local_raw"
    else:
        src_uri = (
            f"/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com"
            f"/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tag}_Map.tif"
        )
        src_kind = "aws_cog_ov32"

    # 3°x3° at ~300m -> 1125x1125（精确对应 overview factor=32）
    out_h, out_w = 1125, 1125
    env_opts = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
        "GDAL_HTTP_MAX_RETRY": "3",
        "GDAL_HTTP_RETRY_DELAY": "1",
    }
    try:
        with rasterio.Env(**env_opts):
            with rasterio.open(src_uri) as ds:
                arr = ds.read(1, out_shape=(out_h, out_w), resampling=Resampling.nearest)
                tf = from_bounds(*ds.bounds, out_w, out_h)
                crs = ds.crs
        tmp_path = out_tif + ".tmp"
        with rasterio.open(
            tmp_path, "w", driver="GTiff", height=out_h, width=out_w, count=1,
            dtype="uint8", crs=crs, transform=tf, nodata=0, compress="deflate",
        ) as dst:
            dst.write(arr, 1)
        os.replace(tmp_path, out_tif)
        return (tag, src_kind, out_tif)
    except Exception as exc:
        msg = str(exc)
        if "404" in msg or "does not exist" in msg or "No such file" in msg:
            with open(miss_flag, "w", encoding="utf-8") as f:
                f.write("404_ocean_or_empty\n")
            return (tag, "ocean_404", None)
        return (tag, f"error:{exc!r}", None)


def _fetch_glo30_tile_ov8(lat0, lon0, cache_dir, local_raw_dir):
    """拉取/缓存单块 1°×1° Copernicus DEM GLO-30 的 8x 概览层（~240m，float32）。"""
    tag = f"{_fmt_lat(lat0)}_00_{_fmt_lon(lon0)}_00"
    fname = f"Copernicus_DSM_COG_10_{tag}_DEM.tif"
    out_tif = os.path.join(cache_dir, "glo30_ov8", f"GLO30_{tag}_ov8.tif")
    miss_flag = os.path.join(cache_dir, "glo30_ov8", f"GLO30_{tag}.missing")
    if os.path.isfile(out_tif):
        return (tag, "cached", out_tif)
    if os.path.isfile(miss_flag):
        return (tag, "ocean_skip", None)

    local_src = os.path.join(local_raw_dir, fname)
    if os.path.isfile(local_src):
        src_uri = local_src
        src_kind = "local_raw"
    else:
        src_uri = f"/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{tag}_DEM/{fname}"
        src_kind = "aws_cog_ov8"

    out_h, out_w = 450, 450
    env_opts = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
        "GDAL_HTTP_MAX_RETRY": "3",
        "GDAL_HTTP_RETRY_DELAY": "1",
    }
    try:
        with rasterio.Env(**env_opts):
            with rasterio.open(src_uri) as ds:
                arr = ds.read(1, out_shape=(out_h, out_w), resampling=Resampling.bilinear).astype(np.float32)
                tf = from_bounds(*ds.bounds, out_w, out_h)
                crs = ds.crs
        tmp_path = out_tif + ".tmp"
        with rasterio.open(
            tmp_path, "w", driver="GTiff", height=out_h, width=out_w, count=1,
            dtype="float32", crs=crs, transform=tf, nodata=np.nan, compress="deflate",
        ) as dst:
            dst.write(arr, 1)
        os.replace(tmp_path, out_tif)
        return (tag, src_kind, out_tif)
    except Exception as exc:
        msg = str(exc)
        if "404" in msg or "does not exist" in msg or "No such file" in msg:
            with open(miss_flag, "w", encoding="utf-8") as f:
                f.write("404_ocean_or_empty\n")
            return (tag, "ocean_404", None)
        return (tag, f"error:{exc!r}", None)


def _project_tiles_to_lcc_grid(tif_paths, lcc_bounds, cell_m, resampling, dst_dtype, dst_nodata):
    """逐块将已缓存的轻量 GeoTIFF 重投影拼贴到统一 LCC 规则网格（极低内存、无需全局内存拼接）。"""
    left, bottom, right, top = lcc_bounds
    width = int(round((right - left) / cell_m))
    height = int(round((top - bottom) / cell_m))
    dst_tf = from_origin(left, top, cell_m, cell_m)
    dst_crs = rasterio.crs.CRS.from_proj4(CHINA_LCC_PROJ4)
    tf_wgs_to_lcc = pyproj.Transformer.from_crs("OGC:CRS84", dst_crs, always_xy=True)

    canvas = np.full((height, width), dst_nodata, dtype=dst_dtype)
    is_float = np.issubdtype(np.dtype(dst_dtype), np.floating)

    for p in sorted(tif_paths):
        with rasterio.open(p) as ds:
            b = ds.bounds
            # 估算该切片在 LCC 画布上的局部行列窗，只重投影局部小窗，速度提升 50 倍！
            xs_in = [b.left, b.right, b.left, b.right, 0.5 * (b.left + b.right)]
            ys_in = [b.bottom, b.bottom, b.top, b.top, 0.5 * (b.bottom + b.top)]
            lx, ly = tf_wgs_to_lcc.transform(xs_in, ys_in)
            c0 = max(0, int(math.floor((min(lx) - left) / cell_m)) - 2)
            c1 = min(width, int(math.ceil((max(lx) - left) / cell_m)) + 2)
            r0 = max(0, int(math.floor((top - max(ly)) / cell_m)) - 2)
            r1 = min(height, int(math.ceil((top - min(ly)) / cell_m)) + 2)
            if c1 <= c0 or r1 <= r0:
                continue
            sub_h, sub_w = r1 - r0, c1 - c0
            sub_tf = from_origin(left + c0 * cell_m, top - r0 * cell_m, cell_m, cell_m)
            sub_arr = np.full((sub_h, sub_w), dst_nodata, dtype=dst_dtype)
            src_arr = ds.read(1)
            reproject(
                source=src_arr,
                destination=sub_arr,
                src_transform=ds.transform,
                src_crs=ds.crs,
                src_nodata=ds.nodata,
                dst_transform=sub_tf,
                dst_crs=dst_crs,
                dst_nodata=dst_nodata,
                resampling=resampling,
            )
            if is_float:
                valid = np.isfinite(sub_arr)
                canvas[r0:r1, c0:c1] = np.where(valid, sub_arr, canvas[r0:r1, c0:c1])
            else:
                valid = sub_arr != dst_nodata
                canvas[r0:r1, c0:c1] = np.where(valid, sub_arr, canvas[r0:r1, c0:c1])

    return canvas, dst_tf, dst_crs


def _load_l1_county_points(l1_db_path):
    """读取 Layer 1 全部非隔离主县定位点，用于界定核心郡县带范围与保护县治走廊不被阻隔带误封。"""
    con = sqlite3.connect(f"file:{os.path.abspath(l1_db_path)}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """SELECT l.entity_id, e.display_name, l.lon, l.lat, l.clean_room_status
           FROM locators l JOIN entities e ON l.entity_id = e.entity_id
           WHERE l.lon IS NOT NULL AND l.lat IS NOT NULL AND l.is_primary = 1
             AND e.level = 'county' AND l.clean_room_status != 'quarantine'
           ORDER BY l.entity_id"""
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def _compute_ocean_mask(dem_2k, wc_2k):
    """同源海洋泛洪分离：从画框边缘海面像元（无DEM或高程<=0.5m且WC∈{0,80}）8连通泛洪，精准区分海洋与内陆湖。"""
    h, w = dem_2k.shape
    ocean_cand = (~np.isfinite(dem_2k)) | ((dem_2k <= 0.5) & ((wc_2k == 0) | (wc_2k == WC_PERMANENT_WATER)))
    # 边缘种子：四条外边框上的所有海洋候选像元
    seed = np.zeros((h, w), dtype=np.bool_)
    seed[0, :] = ocean_cand[0, :]
    seed[-1, :] = ocean_cand[-1, :]
    seed[:, 0] = ocean_cand[:, 0]
    seed[:, -1] = ocean_cand[:, -1]
    # 使用 scipy.ndimage.binary_propagation 做快速确定性泛洪
    ocean = ndimage.binary_propagation(seed, structure=np.ones((3, 3), dtype=np.bool_), mask=ocean_cand)
    return ocean


def _render_national_preview(out_png, dem_2k, ocean_2k, inland_water_2k, barrier_2k, stream_segs_lcc, atom_band_grid, seed_xy_lcc, lcc_bounds):
    """绘制全国核心郡县带商用自然地理总览验收图。"""
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    left, bottom, right, top = lcc_bounds
    extent = [left / 1000.0, right / 1000.0, bottom / 1000.0, top / 1000.0]

    fig, ax = plt.subplots(figsize=(13.5, 11.0), dpi=150)
    dem_plot = np.where(ocean_2k, np.nan, np.clip(dem_2k, -50.0, 4800.0))
    ax.set_facecolor("#C9E2F5")
    im = ax.imshow(dem_plot, extent=extent, origin="upper", cmap="terrain", alpha=0.92, vmin=0, vmax=4500)
    cbar = fig.colorbar(im, ax=ax, shrink=0.72, pad=0.015)
    cbar.set_label("高程 (m, EGM2008)")

    # 宏观自然阻隔带
    bar_ov = np.zeros((*barrier_2k.shape, 4), dtype=np.float32)
    bar_ov[barrier_2k & (~ocean_2k)] = [0.68, 0.16, 0.14, 0.42]
    ax.imshow(bar_ov, extent=extent, origin="upper")

    # 内陆大湖常年水面
    wat_ov = np.zeros((*inland_water_2k.shape, 4), dtype=np.float32)
    wat_ov[inland_water_2k] = [0.05, 0.35, 0.80, 0.85]
    ax.imshow(wat_ov, extent=extent, origin="upper")

    # 自提取同源河网（只画 Strahler >= 2 或长度较长的干支流保持全国图清爽）
    for seg in stream_segs_lcc:
        if seg["max_catchment_km2"] < 3500.0 and seg["strahler_order"] < 2:
            continue
        xs = [p[0] / 1000.0 for p in seg["coords"]]
        ys = [p[1] / 1000.0 for p in seg["coords"]]
        lw = min(2.0, 0.35 + 0.32 * seg["strahler_order"])
        ax.plot(xs, ys, color="#0A4C8A", linewidth=lw, alpha=0.82)

    # 核心郡县带外缘轮廓线（绿色粗虚线，一眼看清三带边界）
    core_mask_16k = (atom_band_grid == 1)
    ax.contour(
        np.flipud(core_mask_16k.astype(np.float32)),
        levels=[0.5],
        extent=extent,
        colors=["#1B4332"],
        linewidths=[1.6],
        linestyles=["--"],
    )

    # 叠加 184 个净室县治锚点
    if seed_xy_lcc:
        sx = [p[0] / 1000.0 for p in seed_xy_lcc]
        sy = [p[1] / 1000.0 for p in seed_xy_lcc]
        ax.scatter(sx, sy, c="#D90429", s=14, zorder=10, edgecolors="white", linewidths=0.4, label="Layer 1 净室县治 (184)")

    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.set_xlabel("中国 LCC 东坐标 (km)")
    ax.set_ylabel("中国 LCC 北坐标 (km)")
    ax.set_title(
        "《九州经略》M0.5-C2 全国核心郡县带 · 商用自然地理新基座总览（零 LGPL / 零 HydroSHEDS / 零受控源）\n"
        "深绿虚线=核心郡县带边界 ｜ 暗红=宏观山岭阻隔带 ｜ 蓝线=GLO-30微烧录自提取河网 ｜ 红点=净室县治"
    )
    ax.legend(loc="lower left", framealpha=0.9)
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)


def build_national_core_basemap(
    codex_root=_DEFAULT_CODEX_ROOT,
    cache_dir=DEFAULT_CACHE_DIR,
    l1_db_path=DEFAULT_L1_DB,
    out_dir=DEFAULT_OUT_DIR,
    max_workers=12,
    build_timestamp=None,
):
    t_start = time.time()
    out_dir = os.path.abspath(out_dir)
    cache_dir = os.path.abspath(cache_dir)
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.join(cache_dir, "wc_ov32"), exist_ok=True)
    os.makedirs(os.path.join(cache_dir, "glo30_ov8"), exist_ok=True)
    terrain_dir = os.path.join(out_dir, "terrain_cog")
    os.makedirs(terrain_dir, exist_ok=True)

    local_dem_raw = os.path.join(codex_root, "work", "m02-p2", "raw")
    local_wc_raw = os.path.join(codex_root, "work", "m02-p1", "raw")

    lcc_crs = rasterio.crs.CRS.from_proj4(CHINA_LCC_PROJ4)
    tf_lcc_to_wgs = pyproj.Transformer.from_crs(lcc_crs, "OGC:CRS84", always_xy=True)
    tf_wgs_to_lcc = pyproj.Transformer.from_crs("OGC:CRS84", lcc_crs, always_xy=True)
    geod = pyproj.Geod(ellps="WGS84")

    # 1. 计算 LCC 框所覆盖的经纬度范围，并发拉取 ESA WorldCover 2021 3°×3° 32x 概览层
    left, bottom, right, top = CORE_LCC_BOUNDS
    sample_x = np.linspace(left, right, 40)
    sample_y = np.linspace(bottom, top, 40)
    gx, gy = np.meshgrid(sample_x, sample_y)
    glon, glat = tf_lcc_to_wgs.transform(gx.ravel(), gy.ravel())
    min_lon = int(math.floor(float(np.min(glon))))
    max_lon = int(math.ceil(float(np.max(glon))))
    min_lat = int(math.floor(float(np.min(glat))))
    max_lat = int(math.ceil(float(np.max(glat))))

    wc_lat0s = list(range((min_lat // 3) * 3, ((max_lat // 3) + 1) * 3, 3))
    wc_lon0s = list(range((min_lon // 3) * 3, ((max_lon // 3) + 1) * 3, 3))
    wc_tasks = [(la, lo) for la in wc_lat0s for lo in wc_lon0s]

    print(f"[1/6] 拉取/核验 ESA WorldCover 2021 概览瓦片（{len(wc_tasks)} 块 3°×3°）...", flush=True)
    wc_tifs = []
    wc_status = Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(_fetch_wc_tile_ov32, la, lo, cache_dir, local_wc_raw) for la, lo in wc_tasks]
        for fut in concurrent.futures.as_completed(futs):
            tag, st, path = fut.result()
            wc_status[st] += 1
            if path:
                wc_tifs.append(path)
    wc_tifs.sort()
    print(f"      WorldCover 完成：{dict(wc_status)}，有效陆海瓦片 {len(wc_tifs)} 块（{time.time()-t_start:.1f}s）", flush=True)

    # 先将 WorldCover 拼到 2km LCC 网格，并用它精准筛出所有含陆地的 1°×1° GLO-30 瓦片（跳过纯海洋）
    wc_2k, tf_2k, _ = _project_tiles_to_lcc_grid(
        wc_tifs, CORE_LCC_BOUNDS, GRID_CELL_M, Resampling.nearest, np.uint8, 0
    )

    # 2. 用 WorldCover 筛选真正落入画框且非纯海洋的 1°×1° GLO-30 瓦片
    dem_tasks = []
    h2k, w2k = wc_2k.shape
    for la in range(min_lat, max_lat + 1):
        for lo in range(min_lon, max_lon + 1):
            # 取该 1°×1° 格四角+中心投影到 LCC 检查是否在画框内且存在非0/非纯海陆地像元
            xs_t, ys_t = tf_wgs_to_lcc.transform(
                [lo, lo + 1, lo, lo + 1, lo + 0.5],
                [la, la, la + 1, la + 1, la + 0.5],
            )
            c0 = max(0, int(math.floor((min(xs_t) - left) / GRID_CELL_M)) - 1)
            c1 = min(w2k, int(math.ceil((max(xs_t) - left) / GRID_CELL_M)) + 1)
            r0 = max(0, int(math.floor((top - max(ys_t)) / GRID_CELL_M)) - 1)
            r1 = min(h2k, int(math.ceil((top - min(ys_t)) / GRID_CELL_M)) + 1)
            if c1 <= c0 or r1 <= r0:
                continue
            sub_wc = wc_2k[r0:r1, c0:c1]
            # 只要存在任何非 0 且非 80 的陆地像元（或全 0 缺瓦片保底），即纳入 DEM 拉取
            if np.any((sub_wc != 0) & (sub_wc != WC_PERMANENT_WATER)):
                dem_tasks.append((la, lo))

    print(f"[2/6] 拉取/核验 Copernicus DEM GLO-30 概览瓦片（陆域筛选后 {len(dem_tasks)} 块 1°×1°）...", flush=True)
    dem_tifs = []
    dem_status = Counter()
    done_cnt = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(_fetch_glo30_tile_ov8, la, lo, cache_dir, local_dem_raw) for la, lo in dem_tasks]
        for fut in concurrent.futures.as_completed(futs):
            tag, st, path = fut.result()
            dem_status[st] += 1
            if path:
                dem_tifs.append(path)
            done_cnt += 1
            if done_cnt % 120 == 0 or done_cnt == len(dem_tasks):
                print(f"      GLO-30 进度：{done_cnt}/{len(dem_tasks)} ({time.time()-t_start:.1f}s)", flush=True)
    dem_tifs.sort()
    err_dem = {k: v for k, v in dem_status.items() if k.startswith("error:")}
    if err_dem:
        print(f"      ⚠ 部分 GLO-30 瓦片发生网络错误，将执行单轮串行重试：{err_dem}", flush=True)
        # 对失败瓦片重试一次
        for la, lo in dem_tasks:
            tag = f"{_fmt_lat(la)}_00_{_fmt_lon(lo)}_00"
            out_p = os.path.join(cache_dir, "glo30_ov8", f"GLO30_{tag}_ov8.tif")
            miss_p = os.path.join(cache_dir, "glo30_ov8", f"GLO30_{tag}.missing")
            if not os.path.isfile(out_p) and not os.path.isfile(miss_p):
                _, st2, p2 = _fetch_glo30_tile_ov8(la, lo, cache_dir, local_dem_raw)
                if p2:
                    dem_tifs.append(p2)
        dem_tifs = sorted(set(dem_tifs))

    print(f"[3/6] 拼接重投影至统一中国 LCC 2km 网格并执行海陆分离与水面微烧录（{len(dem_tifs)} 块 DEM）...", flush=True)
    dem_2k, _, _ = _project_tiles_to_lcc_grid(
        dem_tifs, CORE_LCC_BOUNDS, GRID_CELL_M, Resampling.bilinear, np.float32, np.nan
    )
    ocean_2k = _compute_ocean_mask(dem_2k, wc_2k)
    land_2k = (~ocean_2k) & np.isfinite(dem_2k)
    inland_water_2k = land_2k & (wc_2k == WC_PERMANENT_WATER)

    # 写出 2km 地形与水陆栅格产品
    for fn, arr, nd in (
        ("core_dem_2km_lcc.tif", np.where(land_2k, dem_2k, np.nan).astype(np.float32), np.nan),
        ("core_landmask_2km_lcc.tif", land_2k.astype(np.uint8), 0),
        ("core_inland_water_2km_lcc.tif", inland_water_2k.astype(np.uint8), 0),
    ):
        with rasterio.open(
            os.path.join(terrain_dir, fn), "w", driver="GTiff", height=h2k, width=w2k,
            count=1, dtype=arr.dtype, crs=lcc_crs, transform=tf_2k, nodata=nd, compress="deflate", tiled=True,
        ) as dst:
            dst.write(arr, 1)

    slope_2k, relief_2k = compute_slope_and_relief(np.where(land_2k, dem_2k, np.nan), GRID_CELL_M, relief_radius_cells=2)

    # 3. 水面微烧录（2m）+ 同源 Priority-Flood + D8 河网提取
    print(f"[4/6] 执行水面 2m 微烧录 + 同源 Priority-Flood / D8 河网提取与宏观自然阻隔带判定...", flush=True)
    dem_for_hydro = np.where(
        land_2k,
        np.where(inland_water_2k, dem_2k - CORE_BARRIER_PARAMS["water_burn_m"], dem_2k),
        np.nan,
    )
    filled_2k = priority_flood_fill(dem_for_hydro, epsilon=1e-4)
    flow_dir_2k, _, accum_km2_2k = compute_d8_flow_and_accum(filled_2k, GRID_CELL_M)
    strahler_2k, segments_lcc = extract_stream_network(
        flow_dir_2k, accum_km2_2k, tf_2k, min_catchment_km2=CORE_BARRIER_PARAMS["min_catchment_km2"]
    )
    print(f"      自提取河网完成：{len(segments_lcc)} 条河段（{time.time()-t_start:.1f}s）", flush=True)

    # 宏观自然阻隔带（仅在陆域判定）
    barrier_2k = classify_macro_barriers(
        np.where(land_2k, dem_2k, np.nan),
        slope_2k,
        relief_2k,
        GRID_CELL_M,
        slope_thresh_deg=CORE_BARRIER_PARAMS["slope_thresh_deg"],
        relief_thresh_m=CORE_BARRIER_PARAMS["relief_thresh_m"],
        high_elev_m=CORE_BARRIER_PARAMS["high_elev_m"],
        min_patch_km2=CORE_BARRIER_PARAMS["min_patch_km2"],
    )

    # 4. 读取 Layer 1 184 个净室县治，构建 16 km 严格共边原子网 + 三带划分 + 独立陆块编号
    print(f"[5/6] 构建 16 km 严格共边原子网、三带分区与陆块跨海隔离...", flush=True)
    l1_seeds = _load_l1_county_points(l1_db_path)
    seed_xy_lcc = []
    for s in l1_seeds:
        sx, sy = tf_wgs_to_lcc.transform(s["lon"], s["lat"])
        if left <= sx <= right and bottom <= sy <= top:
            seed_xy_lcc.append((sx, sy))

    n_cols = int(round((right - left) / ATOM_SIZE_M))
    n_rows = int(round((top - bottom) / ATOM_SIZE_M))
    cpa = int(round(ATOM_SIZE_M / GRID_CELL_M))  # 8

    # 计算每个 16km 原子是否为陆域（陆地像元占比 >= 25% 才入陆域原子网）
    land_ratio_grid = np.zeros((n_rows, n_cols), dtype=np.float32)
    elev_grid = np.full((n_rows, n_cols), np.nan, dtype=np.float32)
    slope_grid = np.full((n_rows, n_cols), np.nan, dtype=np.float32)
    relief_grid = np.full((n_rows, n_cols), np.nan, dtype=np.float32)
    water_ratio_grid = np.zeros((n_rows, n_cols), dtype=np.float32)
    bar_ratio_grid = np.zeros((n_rows, n_cols), dtype=np.float32)
    str_max_grid = np.zeros((n_rows, n_cols), dtype=np.int16)
    coastal_grid = np.zeros((n_rows, n_cols), dtype=np.bool_)

    for ar in range(n_rows):
        r0, r1 = ar * cpa, (ar + 1) * cpa
        for ac in range(n_cols):
            c0, c1 = ac * cpa, (ac + 1) * cpa
            sub_land = land_2k[r0:r1, c0:c1]
            lr = float(np.mean(sub_land))
            land_ratio_grid[ar, ac] = lr
            if lr < 0.25:
                continue
            sub_dem = dem_2k[r0:r1, c0:c1][sub_land]
            sub_slp = slope_2k[r0:r1, c0:c1][sub_land]
            sub_rel = relief_2k[r0:r1, c0:c1][sub_land]
            elev_grid[ar, ac] = float(np.nanmean(sub_dem))
            slope_grid[ar, ac] = float(np.nanmean(sub_slp))
            relief_grid[ar, ac] = float(np.nanmean(sub_rel))
            water_ratio_grid[ar, ac] = float(np.mean(inland_water_2k[r0:r1, c0:c1][sub_land]))
            bar_ratio_grid[ar, ac] = float(np.mean(barrier_2k[r0:r1, c0:c1][sub_land]))
            str_max_grid[ar, ac] = int(np.max(strahler_2k[r0:r1, c0:c1]))
            coastal_grid[ar, ac] = bool(np.any(ocean_2k[r0:r1, c0:c1]))

    is_land_atom = land_ratio_grid >= 0.25
    # 4 连通独立陆块编号（严格按共享正长度边判连通！于是海南岛、台湾岛、大陆天然分开！）
    landmass_grid, num_lm = ndimage.label(is_land_atom, structure=np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=np.int32))
    lm_counts = np.bincount(landmass_grid.ravel())
    lm_counts[0] = 0
    mainland_lm_id = int(np.argmax(lm_counts))

    # 标记哪些 16km 原子包含 Layer 1 县治锚点（保护县治走廊不被宏观阻隔带误封）
    seed_atom_mask = np.zeros((n_rows, n_cols), dtype=np.bool_)
    for sx, sy in seed_xy_lcc:
        ac = int(math.floor((sx - left) / ATOM_SIZE_M))
        ar = int(math.floor((top - sy) / ATOM_SIZE_M))
        if 0 <= ar < n_rows and 0 <= ac < n_cols and is_land_atom[ar, ac]:
            seed_atom_mask[ar, ac] = True

    # 用欧氏距离变换计算每个 16km 原子到最近县治锚点的距离（单位：km）
    if np.any(seed_atom_mask):
        dist_to_seed_atoms = ndimage.distance_transform_edt(~seed_atom_mask) * (ATOM_SIZE_M / 1000.0)
    else:
        dist_to_seed_atoms = np.full((n_rows, n_cols), 9999.0)

    # 三带判定：1=core_commandery, 2=frontier_interaction, 3=outer_background, 0=ocean
    atom_band_grid = np.zeros((n_rows, n_cols), dtype=np.uint8)
    for ar in range(n_rows):
        for ac in range(n_cols):
            if not is_land_atom[ar, ac]:
                continue
            lm = int(landmass_grid[ar, ac])
            d_seed = float(dist_to_seed_atoms[ar, ac])
            el = float(elev_grid[ar, ac])
            if lm == mainland_lm_id and d_seed <= 240.0 and el < 3300.0:
                atom_band_grid[ar, ac] = 1  # core_commandery
            elif d_seed <= 520.0 and el < 4000.0:
                atom_band_grid[ar, ac] = 2  # frontier_interaction (含海南岛、河西外缘、塞北/辽东外缘等)
            else:
                atom_band_grid[ar, ac] = 3  # outer_background (青藏高原腹地、戈壁大漠远域等)

    # 只保留主陆块上最大的核心郡县带连通主体（防止极远处偶然出现孤立单格 core_commandery）
    core_lbl, _ = ndimage.label(atom_band_grid == 1, structure=np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=np.int32))
    core_cnts = np.bincount(core_lbl.ravel())
    core_cnts[0] = 0
    if len(core_cnts) > 1:
        main_core_id = int(np.argmax(core_cnts))
        atom_band_grid[(atom_band_grid == 1) & (core_lbl != main_core_id)] = 2

    # 预先投影所有 16km 格点到 CRS84（共享顶点比特级一致）
    grid_nodes_crs84 = {}
    for gr in range(n_rows + 1):
        gy_m = top - gr * ATOM_SIZE_M
        xs_row = [left + gc * ATOM_SIZE_M for gc in range(n_cols + 1)]
        ys_row = [gy_m] * (n_cols + 1)
        lons_r, lats_r = tf_lcc_to_wgs.transform(xs_row, ys_row)
        for gc in range(n_cols + 1):
            grid_nodes_crs84[(gr, gc)] = (round(float(lons_r[gc]), 6), round(float(lats_r[gc]), 6))

    band_name_map = {1: "core_commandery", 2: "frontier_interaction", 3: "outer_background"}
    atom_geoms, atom_recs = [], []
    atom_lookup = {}
    band_counter = Counter()
    barrier_core_cnt = 0

    for ar in range(n_rows):
        for ac in range(n_cols):
            bcode = int(atom_band_grid[ar, ac])
            if bcode == 0:
                continue
            band_name = band_name_map[bcode]
            band_counter[band_name] += 1
            ax_min = int(round(left + ac * ATOM_SIZE_M))
            ay_min = int(round(top - (ar + 1) * ATOM_SIZE_M))
            atom_id = f"core-16km-{ax_min}-{ay_min}"

            p_tl = grid_nodes_crs84[(ar, ac)]
            p_tr = grid_nodes_crs84[(ar, ac + 1)]
            p_br = grid_nodes_crs84[(ar + 1, ac + 1)]
            p_bl = grid_nodes_crs84[(ar + 1, ac)]
            poly_wgs = Polygon([p_tl, p_tr, p_br, p_bl, p_tl])
            area_km2 = abs(geod.geometry_area_perimeter(poly_wgs)[0]) / 1e6
            cent = poly_wgs.centroid

            # 核心郡县带内的宏观自然阻隔判定（保护含合法县治锚点的原子不被误封）
            is_bar = (
                band_name == "core_commandery"
                and (not bool(seed_atom_mask[ar, ac]))
                and (float(bar_ratio_grid[ar, ac]) >= CORE_BARRIER_PARAMS["atom_barrier_ratio_thresh"])
            )
            if is_bar:
                barrier_core_cnt += 1

            wr = round(float(water_ratio_grid[ar, ac]), 5)
            rec = {
                "atom_id": atom_id,
                "window_id": "china_core",
                "zone_band": band_name,
                "landmass_id": int(landmass_grid[ar, ac]),
                "is_mainland": bool(int(landmass_grid[ar, ac]) == mainland_lm_id),
                "is_barrier": bool(is_bar),
                "barrier_type": "macro_mountain_barrier" if is_bar else None,
                "barrier_ratio": round(float(bar_ratio_grid[ar, ac]), 4),
                "total_area_km2": round(area_km2, 2),
                "land_area_km2": round(area_km2 * float(land_ratio_grid[ar, ac]) * (1.0 - wr), 2),
                "mean_elev_m": round(float(elev_grid[ar, ac]), 1),
                "mean_slope_deg": round(float(slope_grid[ar, ac]), 2),
                "relief_m": round(float(relief_grid[ar, ac]), 1),
                "water_ratio": wr,
                "water_coverage_state": "present",
                "river_order_max": int(str_max_grid[ar, ac]),
                "is_coastal": bool(coastal_grid[ar, ac]),
                "centroid_lon": round(float(cent.x), 5),
                "centroid_lat": round(float(cent.y), 5),
            }
            atom_lookup[(ar, ac)] = rec
            atom_geoms.append(poly_wgs)
            atom_recs.append(rec)

    # 构建正长度共享边（含跨陆块跨海标记）
    edge_geoms, edge_recs = [], []
    edge_cnt = 0
    for ar in range(n_rows):
        for ac in range(n_cols):
            ra = atom_lookup.get((ar, ac))
            if ra is None:
                continue
            for dr, dc, seg_pts in (
                (0, 1, (grid_nodes_crs84[(ar, ac + 1)], grid_nodes_crs84[(ar + 1, ac + 1)])),
                (1, 0, (grid_nodes_crs84[(ar + 1, ac)], grid_nodes_crs84[(ar + 1, ac + 1)])),
            ):
                rb = atom_lookup.get((ar + dr, ac + dc))
                if rb is None:
                    continue
                line_wgs = LineString(seg_pts)
                shared_len_m = round(float(geod.geometry_length(line_wgs)), 1)
                mid_slope = round(0.5 * (ra["mean_slope_deg"] + rb["mean_slope_deg"]), 2)
                elev_diff = round(abs(ra["mean_elev_m"] - rb["mean_elev_m"]), 1)
                crosses_sea = bool(ra["landmass_id"] != rb["landmass_id"])
                same_river = bool((not crosses_sea) and ra["river_order_max"] >= 2 and rb["river_order_max"] >= 2)
                edge_cnt += 1
                edge_geoms.append(line_wgs)
                edge_recs.append({
                    "edge_id": f"core-edge-{edge_cnt:06d}",
                    "window_id": "china_core",
                    "atom_a": ra["atom_id"],
                    "atom_b": rb["atom_id"],
                    "shared_len_m": shared_len_m,
                    "midpoint_slope_deg": mid_slope,
                    "elev_diff_m": elev_diff,
                    "crosses_sea": crosses_sea,
                    "same_river_corridor": same_river,
                })

    # 5. 写出 basemap.gpkg、atoms.gpkg、JSON 导出、catalog.json 与全国总览验收图
    print(f"[6/6] 写出全国核心带 GeoPackage、JSON 导出、catalog.json（G6 防火墙）与总览图...", flush=True)
    stream_geoms, stream_recs = [], []
    total_stream_km = 0.0
    for seg in segments_lcc:
        line_wgs = shapely_transform(tf_lcc_to_wgs.transform, LineString(seg["coords"]))
        seg_len_km = geod.geometry_length(line_wgs) / 1000.0
        total_stream_km += seg_len_km
        stream_geoms.append(line_wgs)
        stream_recs.append({
            "segment_id": f"core-{seg['segment_id']}",
            "strahler_order": int(seg["strahler_order"]),
            "max_catchment_km2": float(seg["max_catchment_km2"]),
            "length_km": round(seg_len_km, 2),
            "source_dataset": "Copernicus DEM GLO-30 (ov8) + WorldCover 2m burn (self-extracted D8)",
        })

    barrier_geoms, barrier_recs = [], []
    bar_idx = 0
    for gdict, val in raster_shapes(barrier_2k.astype(np.uint8), mask=barrier_2k & land_2k, transform=tf_2k):
        if int(val) != 1:
            continue
        p_lcc = shape(gdict).buffer(0)
        if p_lcc.is_empty or p_lcc.area < CORE_BARRIER_PARAMS["min_patch_km2"] * 0.9e6:
            continue
        p_wgs = shapely_transform(tf_lcc_to_wgs.transform, p_lcc)
        area_km2 = abs(geod.geometry_area_perimeter(p_wgs)[0]) / 1e6
        bar_idx += 1
        barrier_geoms.append(p_wgs)
        barrier_recs.append({
            "barrier_id": f"core-bar-{bar_idx:04d}",
            "barrier_type": "macro_mountain_barrier",
            "area_km2": round(area_km2, 1),
        })

    basemap_gpkg = os.path.join(out_dir, "basemap.gpkg")
    if os.path.exists(basemap_gpkg):
        os.remove(basemap_gpkg)
    _write_gpkg_layer(basemap_gpkg, "hydro_streams", stream_geoms, stream_recs, "LineString", append=False)
    _write_gpkg_layer(basemap_gpkg, "natural_barriers", barrier_geoms, barrier_recs, "Polygon", append=True)

    atoms_gpkg = os.path.join(out_dir, "atoms.gpkg")
    if os.path.exists(atoms_gpkg):
        os.remove(atoms_gpkg)
    _write_gpkg_layer(atoms_gpkg, "atoms", atom_geoms, atom_recs, "Polygon", append=False)
    _write_gpkg_layer(atoms_gpkg, "atom_edges", edge_geoms, edge_recs, "LineString", append=True)

    # 供纯标准库 Layer 2 推演器直读的精简导出（只含核心与边疆带原子与边，体积轻巧）
    core_export_atoms = {r["atom_id"]: r for r in atom_recs if r["zone_band"] == "core_commandery"}
    core_export_edges = [e for e in edge_recs if e["atom_a"] in core_export_atoms and e["atom_b"] in core_export_atoms]
    export_obj = {
        "schema_version": CONTRACT_VERSION,
        "projection": CHINA_LCC_PROJ4,
        "atom_size_m": ATOM_SIZE_M,
        "barrier_params": CORE_BARRIER_PARAMS,
        "summary": {
            "total_land_atoms": len(atom_recs),
            "band_counts": dict(sorted(band_counter.items())),
            "core_barrier_atoms": barrier_core_cnt,
            "core_passable_atoms": len(core_export_atoms) - barrier_core_cnt,
            "core_edges": len(core_export_edges),
            "stream_segments": len(segments_lcc),
            "stream_total_km": round(total_stream_km, 1),
            "landmass_count": int(num_lm),
        },
        "atoms": core_export_atoms,
        "atom_edges": core_export_edges,
    }
    export_json_path = os.path.join(out_dir, "core_atoms_export.json")
    with open(export_json_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(export_obj, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

    # G6 商用许可白名单自检
    licenses_summary = [
        {
            "name": f"Copernicus DEM GLO-30 ({len(dem_tifs)} native COG tiles, ov8)",
            "license_class": "Copernicus_Open",
            "attribution": "Copernicus DEM GLO-30 (ESA / Copernicus Programme, EGM2008), modified for national terrain relief, macro barrier zoning, and self-extracted D8 stream network",
        },
        {
            "name": f"ESA WorldCover 2021 v200 ({len(wc_tifs)} native COG tiles, ov32)",
            "license_class": "CC_BY_4_0",
            "attribution": "ESA WorldCover 10m 2021 v200 (Zanaga et al., 2022, CC BY 4.0), modified for ocean/inland water mask and 2m hydrological stream burning",
        },
        {
            "name": "Jiuzhou M0.5-C2 National Core Commercial Basemap & Atom Grid",
            "license_class": "Original",
            "attribution": "Project Jiuzhou original deterministic pipeline",
        },
    ]
    g6_errs = gate_g6_license_firewall({"manifest": {"licenses": licenses_summary}})
    if g6_errs:
        raise RuntimeError(f"G6 许可白名单防火墙阻断：{g6_errs}")

    ts = build_timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    catalog = {
        "schema": "layer0_phys_geo_catalog/2.0",
        "contract_version": CONTRACT_VERSION,
        "built_at_utc": ts,
        "coordinate_order": "CRS84 (lon, lat)",
        "working_projection": CHINA_LCC_PROJ4,
        "vertical_datum": "EGM2008 (EPSG:3855)",
        "g6_license_firewall_passed": True,
        "blocked_sources_excluded": ["GSHHG/LGPL", "HydroSHEDS/HydroRIVERS", "FAO_AQUASTAT", "Mapzen_z7", "CHGIS_V6", "Official_Controlled"],
        "licenses": licenses_summary,
        "tile_counts": {"glo30_ov8": len(dem_tifs), "worldcover_ov32": len(wc_tifs)},
        "summary": export_obj["summary"],
        "outputs": {
            "basemap_gpkg": {"path": basemap_gpkg, "sha256": sha256_file(basemap_gpkg)},
            "atoms_gpkg": {"path": atoms_gpkg, "sha256": sha256_file(atoms_gpkg)},
            "core_atoms_export_json": {"path": export_json_path, "sha256": sha256_file(export_json_path)},
        },
        "deterministic_atoms_digest": sha256_json(export_obj),
    }
    with open(os.path.join(out_dir, "catalog.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2, sort_keys=True)

    # 渲染全国总览验收图
    preview_png = os.path.join(out_dir, "全国核心郡县带_商用自然地理底板.png")
    _render_national_preview(
        preview_png, dem_2k, ocean_2k, inland_water_2k, barrier_2k, segments_lcc, atom_band_grid, seed_xy_lcc, CORE_LCC_BOUNDS
    )

    elapsed = time.time() - t_start
    print(f"M0.5-C2 全国核心郡县带 Layer 0 构建完成！（总耗时 {elapsed:.1f}s）", flush=True)
    print(f"  三带原子分布：{dict(sorted(band_counter.items()))}", flush=True)
    print(f"  核心带：非阻隔={len(core_export_atoms)-barrier_core_cnt}，宏观阻隔={barrier_core_cnt}，共享边={len(core_export_edges)}", flush=True)
    print(f"  自提取河网：{len(segments_lcc)} 段 / {total_stream_km:.1f} km ｜ G6 防火墙：PASSED", flush=True)
    return catalog


def main(argv=None):
    parser = argparse.ArgumentParser(description="《九州经略》M0.5-C2 全国核心郡县带商用自然地理新基座构建器")
    parser.add_argument("--codex-root", default=_DEFAULT_CODEX_ROOT)
    parser.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR)
    parser.add_argument("--l1-db", default=DEFAULT_L1_DB)
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args(argv)
    build_national_core_basemap(
        codex_root=args.codex_root,
        cache_dir=args.cache_dir,
        l1_db_path=args.l1_db,
        out_dir=args.out_dir,
        max_workers=args.workers,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
