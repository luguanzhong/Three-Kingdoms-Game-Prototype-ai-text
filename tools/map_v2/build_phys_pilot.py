# -*- coding: utf-8 -*-
"""《九州经略》M0.5-B 商用自然地理新基座双窗试点（汉中 + 荆楚）。

严格遵守 16 号规范与 17 号数据契约：
- 仅直接读取本机合法商用白名单原件：
  * Copernicus DEM GLO-30 (Copernicus_Open, EGM2008)
  * ESA WorldCover 2021 v200 (CC_BY_4_0, 仅荆楚已取得；汉中诚实标 missing/null，绝不填 0)
- 零 GSHHG (LGPL)、零 HydroSHEDS/HydroRIVERS/FAO、零 Mapzen、零 CHGIS、零受控官方图件。
- 产出：catalog.json、basemap.gpkg、atoms.gpkg、terrain_cog/*.tif、pilot_atoms_export.json、
  两张验收对照图 PNG 与《M0.5-B 商用自然地理双窗试点报告.md》。
- 构建完成自动调用 G6 许可白名单防火墙自检。

完全确定性，零随机。
"""
import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone

# 挂接本机 GIS 扩展包路径（若从标准 python 启动时找不到 rasterio，由调用方使用 GIS python）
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
from rasterio.merge import merge as raster_merge
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject
from shapely.geometry import LineString, Polygon, mapping, shape
from shapely.ops import transform as shapely_transform
import shapely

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

DEFAULT_OUT_DIR = os.path.join(_DEFAULT_CODEX_ROOT, "outputs", "M05-B")

# ── 双窗 8km 整数对齐边界配置（均严格落在本机原始 GLO-30 切片覆盖范围内）──
PILOT_WINDOWS = {
    "jingchu": {
        "display_name": "荆楚（洞庭—荆江）",
        "epsg": 32649,
        "bounds_utm": (576000.0, 3168000.0, 744000.0, 3312000.0),  # 168km x 144km -> 21 x 18 = 378 atoms
        "dem_tiles": [
            "Copernicus_DSM_COG_10_N28_00_E111_00_DEM.tif",
            "Copernicus_DSM_COG_10_N28_00_E112_00_DEM.tif",
            "Copernicus_DSM_COG_10_N28_00_E113_00_DEM.tif",
            "Copernicus_DSM_COG_10_N29_00_E111_00_DEM.tif",
            "Copernicus_DSM_COG_10_N29_00_E112_00_DEM.tif",
            "Copernicus_DSM_COG_10_N29_00_E113_00_DEM.tif",
        ],
        "worldcover_tiles": [
            "ESA_N27E111.tif",
            "ESA_N30E111.tif",
        ],
        "min_catchment_km2": 100.0,
    },
    "hanzhong": {
        "display_name": "汉中（秦巴—汉江）",
        "epsg": 32648,
        "bounds_utm": (664000.0, 3640000.0, 776000.0, 3768000.0),  # 112km x 128km -> 14 x 16 = 224 atoms
        "dem_tiles": [
            "Copernicus_DSM_COG_10_N32_00_E106_00_DEM.tif",
            "Copernicus_DSM_COG_10_N32_00_E107_00_DEM.tif",
            "Copernicus_DSM_COG_10_N33_00_E106_00_DEM.tif",
            "Copernicus_DSM_COG_10_N33_00_E107_00_DEM.tif",
            "Copernicus_DSM_COG_10_N34_00_E106_00_DEM.tif",
            "Copernicus_DSM_COG_10_N34_00_E107_00_DEM.tif",
        ],
        "worldcover_tiles": [],  # 本机未取得汉中 WorldCover：按契约诚实标 missing / null
        "min_catchment_km2": 80.0,
    },
}

ATOM_SIZE_M = 8000.0
DEM_CELL_M = 250.0     # 8000 / 250 = 32 整除
WATER_CELL_M = 50.0    # 8000 / 50 = 160 整除

BARRIER_PARAMS = {
    "slope_thresh_deg": 18.0,
    "relief_thresh_m": 420.0,
    "high_elev_m": 1900.0,
    "min_patch_km2": 150.0,
    "atom_barrier_ratio_thresh": 0.50,
}

# ESA WorldCover 2021 v200 分类码
WC_PERMANENT_WATER = 80
WC_LAND_CLASSES = (10, 20, 30, 40, 50, 60, 100)


def _write_gpkg_layer(gpkg_path, layer_name, geoms, records, geometry_type, append=False):
    """用 pyogrio.raw.write 将 shapely 几何与属性字典列表写入 GeoPackage（固定 OGC:CRS84）。"""
    if not geoms:
        return
    wkb_arr = shapely.to_wkb(np.array(geoms, dtype=object))
    fields = list(records[0].keys())
    field_data = []
    for k in fields:
        vals = [r[k] for r in records]
        # 显式识别列类型，支持 None -> NaN/null
        non_null = [v for v in vals if v is not None]
        if not non_null:
            arr = np.array([None] * len(vals), dtype=object)
        elif all(isinstance(v, bool) for v in non_null):
            arr = np.array([int(v) if v is not None else -1 for v in vals], dtype=np.int32)
        elif all(isinstance(v, int) and not isinstance(v, bool) for v in non_null):
            if any(v is None for v in vals):
                arr = np.array([float(v) if v is not None else np.nan for v in vals], dtype=np.float64)
            else:
                arr = np.array(vals, dtype=np.int64)
        elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
            arr = np.array([float(v) if v is not None else np.nan for v in vals], dtype=np.float64)
        else:
            arr = np.array([str(v) if v is not None else None for v in vals], dtype=object)
        field_data.append(arr)

    pyogrio.raw.write(
        gpkg_path,
        wkb_arr,
        field_data,
        fields,
        layer=layer_name,
        driver="GPKG",
        geometry_type=geometry_type,
        crs="OGC:CRS84",
        nan_as_null=True,
        append=append,
    )


def _warp_mosaic_to_utm(tile_paths, epsg, bounds_utm, cell_m, resampling, dst_dtype, dst_nodata):
    """将若干原始经纬度 GeoTIFF 拼接并精确重采样到 UTM 整数格网。"""
    left, bottom, right, top = bounds_utm
    width = int(round((right - left) / cell_m))
    height = int(round((top - bottom) / cell_m))
    dst_transform = from_origin(left, top, cell_m, cell_m)
    dst_crs = rasterio.crs.CRS.from_epsg(epsg)

    # 先按 CRS84 反算目标窗口外包框，仅裁剪读取必要像元，节省内存
    tf_to_wgs = pyproj.Transformer.from_crs(f"EPSG:{epsg}", "OGC:CRS84", always_xy=True)
    xs = [left, right, left, right]
    ys = [bottom, bottom, top, top]
    lons, lats = tf_to_wgs.transform(xs, ys)
    pad = 0.08
    wgs_bounds = (min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad)

    srcs = [rasterio.open(p) for p in tile_paths]
    try:
        mosaic, mosaic_transform = raster_merge(srcs, bounds=wgs_bounds)
        src_crs = srcs[0].crs
        src_nodata = srcs[0].nodata
    finally:
        for s in srcs:
            s.close()

    dst_arr = np.full((height, width), dst_nodata, dtype=dst_dtype)
    reproject(
        source=mosaic[0],
        destination=dst_arr,
        src_transform=mosaic_transform,
        src_crs=src_crs,
        src_nodata=src_nodata,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        dst_nodata=dst_nodata,
        resampling=resampling,
    )
    return dst_arr, dst_transform, dst_crs


def _write_geotiff(path, arr, transform, crs, nodata):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=arr.shape[0],
        width=arr.shape[1],
        count=1,
        dtype=arr.dtype,
        crs=crs,
        transform=transform,
        nodata=nodata,
        compress="deflate",
        tiled=True,
    ) as dst:
        dst.write(arr, 1)


def _render_preview_png(
    out_png,
    title,
    dem,
    barrier_mask,
    water_mask_250,
    stream_segments_utm,
    bounds_utm,
    atom_size_m,
):
    """输出直观的验收预览图：高程底色 + 宏观自然阻隔带 + 自提取河网 + 常年水面 + 8km 原子网格。"""
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    left, bottom, right, top = bounds_utm
    extent = [left / 1000.0, right / 1000.0, bottom / 1000.0, top / 1000.0]

    fig, ax = plt.subplots(figsize=(10, 8.5), dpi=140)
    im = ax.imshow(dem, extent=extent, origin="upper", cmap="terrain", alpha=0.92)
    cbar = fig.colorbar(im, ax=ax, shrink=0.78, pad=0.02)
    cbar.set_label("高程 (m, EGM2008)")

    # 宏观自然阻隔带半透明暗红叠加
    if np.any(barrier_mask):
        ov = np.zeros((*barrier_mask.shape, 4), dtype=np.float32)
        ov[barrier_mask] = [0.68, 0.16, 0.14, 0.45]
        ax.imshow(ov, extent=extent, origin="upper")

    # 常年水面（若存在）
    if water_mask_250 is not None and np.any(water_mask_250):
        w_ov = np.zeros((*water_mask_250.shape, 4), dtype=np.float32)
        w_ov[water_mask_250] = [0.06, 0.38, 0.82, 0.78]
        ax.imshow(w_ov, extent=extent, origin="upper")

    # 自提取同源河网（按 Strahler 分级粗细）
    for seg in stream_segments_utm:
        xs = [p[0] / 1000.0 for p in seg["coords"]]
        ys = [p[1] / 1000.0 for p in seg["coords"]]
        lw = min(2.4, 0.55 + 0.45 * seg["strahler_order"])
        ax.plot(xs, ys, color="#0B5394", linewidth=lw, alpha=0.88)

    # 8km 原子格网线
    for gx in np.arange(left, right + 1.0, atom_size_m):
        ax.axvline(gx / 1000.0, color="#222222", linewidth=0.35, alpha=0.35)
    for gy in np.arange(bottom, top + 1.0, atom_size_m):
        ax.axhline(gy / 1000.0, color="#222222", linewidth=0.35, alpha=0.35)

    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.set_xlabel("UTM 东坐标 (km)")
    ax.set_ylabel("UTM 北坐标 (km)")
    water_note = "蓝面=ESA WorldCover 2021 常年水" if water_mask_250 is not None else "水面=missing(未取得，未填0)"
    ax.set_title(f"{title} · M0.5-B 商用自然地理新基座\n暗红=宏观自然阻隔带(≥150 km²) ｜ 蓝线=GLO-30自提取河网 ｜ {water_note}")
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)


def build_dual_window_pilot(codex_root=_DEFAULT_CODEX_ROOT, out_dir=DEFAULT_OUT_DIR, build_timestamp=None):
    """构建汉中 + 荆楚双窗商用自然地理新基座试点。"""
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    terrain_dir = os.path.join(out_dir, "terrain_cog")
    os.makedirs(terrain_dir, exist_ok=True)

    dem_raw_dir = os.path.join(codex_root, "work", "m02-p2", "raw")
    wc_raw_dir = os.path.join(codex_root, "work", "m02-p1", "raw")

    geod = pyproj.Geod(ellps="WGS84")
    ts = build_timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 汇总所有几何输出（统一 OGC:CRS84）
    scope_geoms, scope_recs = [], []
    barrier_geoms, barrier_recs = [], []
    stream_geoms, stream_recs = [], []
    water_geoms, water_recs = [], []
    atom_geoms, atom_recs = [], []
    edge_geoms, edge_recs = [], []

    raw_file_records = []
    seen_raw_paths = set()
    window_summaries = {}

    for win_id in ("jingchu", "hanzhong"):
        cfg = PILOT_WINDOWS[win_id]
        epsg = cfg["epsg"]
        bounds_utm = cfg["bounds_utm"]
        left, bottom, right, top = bounds_utm
        tf_to_crs84 = pyproj.Transformer.from_crs(f"EPSG:{epsg}", "OGC:CRS84", always_xy=True)

        dem_paths = [os.path.join(dem_raw_dir, fn) for fn in cfg["dem_tiles"]]
        for p in dem_paths:
            if not os.path.isfile(p):
                raise FileNotFoundError(f"缺少原始 GLO-30 切片：{p}")
            if p not in seen_raw_paths:
                seen_raw_paths.add(p)
                raw_file_records.append({
                    "name": os.path.basename(p),
                    "dataset": "Copernicus DEM GLO-30",
                    "license_class": "Copernicus_Open",
                    "attribution": "Copernicus DEM GLO-30 (ESA / Copernicus Programme, EGM2008), modified for terrain relief and hydrological extraction",
                    "path": p,
                    "bytes": os.path.getsize(p),
                    "sha256": sha256_file(p),
                })

        wc_paths = [os.path.join(wc_raw_dir, fn) for fn in cfg["worldcover_tiles"]]
        for p in wc_paths:
            if not os.path.isfile(p):
                raise FileNotFoundError(f"缺少原始 ESA WorldCover 切片：{p}")
            if p not in seen_raw_paths:
                seen_raw_paths.add(p)
                raw_file_records.append({
                    "name": os.path.basename(p),
                    "dataset": "ESA WorldCover 2021 v200",
                    "license_class": "CC_BY_4_0",
                    "attribution": "ESA WorldCover 10m 2021 v200 (Zanaga et al., 2022, CC BY 4.0), modified for permanent water extraction",
                    "path": p,
                    "bytes": os.path.getsize(p),
                    "sha256": sha256_file(p),
                })

        # 1. 原生 GLO-30 重采样至 250m 规则 UTM 网格（与 8km 原子精确 32x32 整除）
        dem_250, tf_250, crs_utm = _warp_mosaic_to_utm(
            dem_paths, epsg, bounds_utm, DEM_CELL_M, Resampling.bilinear, np.float32, np.nan
        )
        slope_250, relief_250 = compute_slope_and_relief(dem_250, DEM_CELL_M, relief_radius_cells=2)
        _write_geotiff(os.path.join(terrain_dir, f"{win_id}_dem_250m.tif"), dem_250, tf_250, crs_utm, np.nan)
        _write_geotiff(os.path.join(terrain_dir, f"{win_id}_slope_250m.tif"), slope_250, tf_250, crs_utm, np.nan)
        _write_geotiff(os.path.join(terrain_dir, f"{win_id}_relief_250m.tif"), relief_250, tf_250, crs_utm, np.nan)

        # 2. 同源自主水文提取（Priority-Flood + D8 + Strahler 分级，零 HydroSHEDS）
        filled_250 = priority_flood_fill(dem_250, epsilon=1e-4)
        flow_dir, _, accum_km2 = compute_d8_flow_and_accum(filled_250, DEM_CELL_M)
        strahler_250, segments_utm = extract_stream_network(
            flow_dir, accum_km2, tf_250, min_catchment_km2=cfg["min_catchment_km2"]
        )

        # 河段转 CRS84 存入 basemap
        total_stream_km = 0.0
        for seg in segments_utm:
            line_utm = LineString(seg["coords"])
            line_wgs = shapely_transform(tf_to_crs84.transform, line_utm)
            seg_len_km = geod.geometry_length(line_wgs) / 1000.0
            total_stream_km += seg_len_km
            stream_geoms.append(line_wgs)
            stream_recs.append({
                "segment_id": f"{win_id}-{seg['segment_id']}",
                "window_id": win_id,
                "strahler_order": int(seg["strahler_order"]),
                "max_catchment_km2": float(seg["max_catchment_km2"]),
                "length_km": round(seg_len_km, 3),
                "source_dataset": "Copernicus DEM GLO-30 (self-extracted D8)",
            })

        # 3. 宏观自然阻隔带判定（规范 1-3：连片 >= 150 km²）
        barrier_mask_250 = classify_macro_barriers(
            dem_250,
            slope_250,
            relief_250,
            DEM_CELL_M,
            slope_thresh_deg=BARRIER_PARAMS["slope_thresh_deg"],
            relief_thresh_m=BARRIER_PARAMS["relief_thresh_m"],
            high_elev_m=BARRIER_PARAMS["high_elev_m"],
            min_patch_km2=BARRIER_PARAMS["min_patch_km2"],
        )
        barrier_patch_count = 0
        barrier_area_km2_total = 0.0
        for geom_dict, val in raster_shapes(barrier_mask_250.astype(np.uint8), mask=barrier_mask_250, transform=tf_250):
            if int(val) != 1:
                continue
            poly_utm = shape(geom_dict).buffer(0)
            if poly_utm.is_empty:
                continue
            poly_wgs = shapely_transform(tf_to_crs84.transform, poly_utm)
            area_km2 = abs(geod.geometry_area_perimeter(poly_wgs)[0]) / 1e6
            if area_km2 < BARRIER_PARAMS["min_patch_km2"] * 0.9:
                continue
            barrier_patch_count += 1
            barrier_area_km2_total += area_km2
            barrier_geoms.append(poly_wgs)
            barrier_recs.append({
                "barrier_id": f"{win_id}-bar-{barrier_patch_count:03d}",
                "window_id": win_id,
                "barrier_type": "macro_mountain_barrier",
                "area_km2": round(area_km2, 2),
                "rule_version": "norm_1_3_v1",
            })

        # 4. 常年水面处理（荆楚用 ESA WorldCover 2021；汉中诚实标 missing / null）
        wc_50 = None
        water_mask_250 = None
        water_body_count = 0
        water_body_area_km2 = None
        water_cov_state = "missing"
        if wc_paths:
            water_cov_state = "present"
            wc_50, tf_50, _ = _warp_mosaic_to_utm(
                wc_paths, epsg, bounds_utm, WATER_CELL_M, Resampling.nearest, np.uint8, 0
            )
            water_50 = (wc_50 == WC_PERMANENT_WATER)
            # 汇总到 250m 预览掩膜（每 5x5 像元占水 >= 40%）
            h250, w250 = dem_250.shape
            water_mask_250 = water_50.reshape(h250, 5, w250, 5).mean(axis=(1, 3)) >= 0.40

            water_body_area_km2 = 0.0
            for geom_dict, val in raster_shapes(water_50.astype(np.uint8), mask=water_50, transform=tf_50):
                if int(val) != 1:
                    continue
                poly_utm = shape(geom_dict).buffer(0)
                if poly_utm.is_empty:
                    continue
                area_utm_km2 = poly_utm.area / 1e6
                if area_utm_km2 < 0.08:  # 遵循 P3 契约 0.08 km² 水面阈值
                    continue
                poly_wgs = shapely_transform(tf_to_crs84.transform, poly_utm)
                area_km2 = abs(geod.geometry_area_perimeter(poly_wgs)[0]) / 1e6
                water_body_count += 1
                water_body_area_km2 += area_km2
                water_geoms.append(poly_wgs)
                water_recs.append({
                    "water_id": f"{win_id}-wat-{water_body_count:04d}",
                    "window_id": win_id,
                    "area_km2": round(area_km2, 3),
                    "source_dataset": "ESA WorldCover 2021 v200 (class 80)",
                })
            water_body_area_km2 = round(water_body_area_km2, 2)

        # 5. 窗口范围多边形
        scope_poly_utm = Polygon([
            (left, bottom), (right, bottom), (right, top), (left, top), (left, bottom)
        ])
        scope_poly_wgs = shapely_transform(tf_to_crs84.transform, scope_poly_utm)
        scope_area_km2 = abs(geod.geometry_area_perimeter(scope_poly_wgs)[0]) / 1e6
        scope_geoms.append(scope_poly_wgs)
        scope_recs.append({
            "window_id": win_id,
            "display_name": cfg["display_name"],
            "epsg": epsg,
            "area_km2": round(scope_area_km2, 2),
            "dem_coverage_state": "present",
            "water_coverage_state": water_cov_state,
        })

        # 6. 构建 8km 整数格网严格共边空间原子网 + 正长度共享边
        n_cols = int(round((right - left) / ATOM_SIZE_M))
        n_rows = int(round((top - bottom) / ATOM_SIZE_M))
        cells_per_atom_250 = int(round(ATOM_SIZE_M / DEM_CELL_M))     # 32
        cells_per_atom_50 = int(round(ATOM_SIZE_M / WATER_CELL_M))    # 160

        # 预先把 UTM 格点全部一次性投影到 CRS84，保证相邻原子共享完全同一对浮点坐标（比特级共边）
        grid_nodes_crs84 = {}
        for gr in range(n_rows + 1):
            gy = top - gr * ATOM_SIZE_M
            for gc in range(n_cols + 1):
                gx = left + gc * ATOM_SIZE_M
                lon, lat = tf_to_crs84.transform(gx, gy)
                grid_nodes_crs84[(gr, gc)] = (round(float(lon), 7), round(float(lat), 7))

        win_atom_lookup = {}
        barrier_atom_cnt = 0
        for ar in range(n_rows):
            r0 = ar * cells_per_atom_250
            r1 = r0 + cells_per_atom_250
            for ac in range(n_cols):
                c0 = ac * cells_per_atom_250
                c1 = c0 + cells_per_atom_250

                ax_min = int(round(left + ac * ATOM_SIZE_M))
                ay_min = int(round(top - (ar + 1) * ATOM_SIZE_M))
                atom_id = f"{win_id}-8km-{ax_min}-{ay_min}"

                p_tl = grid_nodes_crs84[(ar, ac)]
                p_tr = grid_nodes_crs84[(ar, ac + 1)]
                p_br = grid_nodes_crs84[(ar + 1, ac + 1)]
                p_bl = grid_nodes_crs84[(ar + 1, ac)]
                poly_wgs = Polygon([p_tl, p_tr, p_br, p_bl, p_tl])
                area_km2 = abs(geod.geometry_area_perimeter(poly_wgs)[0]) / 1e6
                cent = poly_wgs.centroid

                sub_dem = dem_250[r0:r1, c0:c1]
                sub_slope = slope_250[r0:r1, c0:c1]
                sub_relief = relief_250[r0:r1, c0:c1]
                sub_bar = barrier_mask_250[r0:r1, c0:c1]
                sub_str = strahler_250[r0:r1, c0:c1]

                mean_elev = float(np.nanmean(sub_dem))
                mean_slope = float(np.nanmean(sub_slope))
                mean_relief = float(np.nanmean(sub_relief))
                bar_ratio = float(np.mean(sub_bar))
                is_bar = bar_ratio >= BARRIER_PARAMS["atom_barrier_ratio_thresh"]
                if is_bar:
                    barrier_atom_cnt += 1
                max_river_ord = int(np.max(sub_str))

                # 常年水面占比：荆楚实算，汉中诚实为 None（严禁填 0！）
                if wc_50 is not None:
                    wr0 = ar * cells_per_atom_50
                    wr1 = wr0 + cells_per_atom_50
                    wc0 = ac * cells_per_atom_50
                    wc1 = wc0 + cells_per_atom_50
                    sub_wc = wc_50[wr0:wr1, wc0:wc1]
                    water_ratio = round(float(np.mean(sub_wc == WC_PERMANENT_WATER)), 5)
                    land_area = round(area_km2 * (1.0 - water_ratio), 3)
                else:
                    water_ratio = None
                    land_area = round(area_km2, 3)

                rec = {
                    "atom_id": atom_id,
                    "window_id": win_id,
                    "zone_band": "core_commandery",
                    "is_barrier": bool(is_bar),
                    "barrier_type": "macro_mountain_barrier" if is_bar else None,
                    "barrier_ratio": round(bar_ratio, 4),
                    "total_area_km2": round(area_km2, 3),
                    "land_area_km2": land_area,
                    "mean_elev_m": round(mean_elev, 2),
                    "mean_slope_deg": round(mean_slope, 2),
                    "relief_m": round(mean_relief, 2),
                    "water_ratio": water_ratio,
                    "water_coverage_state": water_cov_state,
                    "river_order_max": max_river_ord,
                    "is_coastal": False,
                    "centroid_lon": round(float(cent.x), 6),
                    "centroid_lat": round(float(cent.y), 6),
                }
                win_atom_lookup[(ar, ac)] = rec
                atom_geoms.append(poly_wgs)
                atom_recs.append(rec)

        # 生成严格正长度共享边（右邻 & 下邻，覆盖全部内部相邻原子对，无重复）
        win_edge_cnt = 0
        for ar in range(n_rows):
            for ac in range(n_cols):
                ra = win_atom_lookup[(ar, ac)]
                for dr, dc, seg_pts in (
                    (0, 1, (grid_nodes_crs84[(ar, ac + 1)], grid_nodes_crs84[(ar + 1, ac + 1)])),
                    (1, 0, (grid_nodes_crs84[(ar + 1, ac)], grid_nodes_crs84[(ar + 1, ac + 1)])),
                ):
                    nr, nc = ar + dr, ac + dc
                    if nr >= n_rows or nc >= n_cols:
                        continue
                    rb = win_atom_lookup[(nr, nc)]
                    line_wgs = LineString(seg_pts)
                    shared_len_m = round(float(geod.geometry_length(line_wgs)), 2)
                    mid_slope = round(0.5 * (ra["mean_slope_deg"] + rb["mean_slope_deg"]), 2)
                    elev_diff = round(abs(ra["mean_elev_m"] - rb["mean_elev_m"]), 2)
                    same_river = bool(ra["river_order_max"] >= 2 and rb["river_order_max"] >= 2)
                    win_edge_cnt += 1
                    edge_geoms.append(line_wgs)
                    edge_recs.append({
                        "edge_id": f"{win_id}-edge-{win_edge_cnt:05d}",
                        "window_id": win_id,
                        "atom_a": ra["atom_id"],
                        "atom_b": rb["atom_id"],
                        "shared_len_m": shared_len_m,
                        "midpoint_slope_deg": mid_slope,
                        "elev_diff_m": elev_diff,
                        "crosses_sea": False,
                        "same_river_corridor": same_river,
                    })

        # 7. 输出可视化验收图
        png_name = f"{'荆楚' if win_id == 'jingchu' else '汉中'}_商用自然地理试点.png"
        _render_preview_png(
            os.path.join(out_dir, png_name),
            cfg["display_name"],
            dem_250,
            barrier_mask_250,
            water_mask_250,
            segments_utm,
            bounds_utm,
            ATOM_SIZE_M,
        )

        window_summaries[win_id] = {
            "display_name": cfg["display_name"],
            "epsg": epsg,
            "area_km2": round(scope_area_km2, 2),
            "dem_coverage_state": "present",
            "water_coverage_state": water_cov_state,
            "atom_count": n_rows * n_cols,
            "barrier_atom_count": barrier_atom_cnt,
            "barrier_atom_ratio": round(barrier_atom_cnt / float(n_rows * n_cols), 4),
            "edge_count": win_edge_cnt,
            "stream_segment_count": len(segments_utm),
            "stream_total_km": round(total_stream_km, 2),
            "barrier_patch_count": barrier_patch_count,
            "barrier_area_km2": round(barrier_area_km2_total, 2),
            "waterbody_polygon_count": water_body_count if wc_paths else None,
            "waterbody_area_km2": water_body_area_km2,
            "preview_png": png_name,
        }

    # 写出 basemap.gpkg 与 atoms.gpkg
    basemap_gpkg = os.path.join(out_dir, "basemap.gpkg")
    if os.path.exists(basemap_gpkg):
        os.remove(basemap_gpkg)
    _write_gpkg_layer(basemap_gpkg, "window_scopes", scope_geoms, scope_recs, "Polygon", append=False)
    _write_gpkg_layer(basemap_gpkg, "natural_barriers", barrier_geoms, barrier_recs, "Polygon", append=True)
    _write_gpkg_layer(basemap_gpkg, "hydro_streams", stream_geoms, stream_recs, "LineString", append=True)
    if water_geoms:
        _write_gpkg_layer(basemap_gpkg, "hydro_waterbodies", water_geoms, water_recs, "Polygon", append=True)

    atoms_gpkg = os.path.join(out_dir, "atoms.gpkg")
    if os.path.exists(atoms_gpkg):
        os.remove(atoms_gpkg)
    _write_gpkg_layer(atoms_gpkg, "atoms", atom_geoms, atom_recs, "Polygon", append=False)
    _write_gpkg_layer(atoms_gpkg, "atom_edges", edge_geoms, edge_recs, "LineString", append=True)

    # 写出纯 JSON 原子与边导出（供纯标准库 Layer 2 推演器与门禁直读）
    export_obj = {
        "schema_version": CONTRACT_VERSION,
        "windows": window_summaries,
        "barrier_params": BARRIER_PARAMS,
        "atoms": {r["atom_id"]: r for r in atom_recs},
        "atom_edges": edge_recs,
    }
    export_json_path = os.path.join(out_dir, "pilot_atoms_export.json")
    with open(export_json_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(export_obj, f, ensure_ascii=False, indent=2, sort_keys=True)

    # 写出 catalog.json 并执行 G6 商用许可白名单自检
    licenses_summary = [
        {
            "name": "Copernicus DEM GLO-30 (12 native COG tiles)",
            "license_class": "Copernicus_Open",
            "attribution": "Copernicus DEM GLO-30 (ESA / Copernicus Programme, EGM2008), modified for terrain relief, barrier zoning, and self-extracted D8 stream network",
        },
        {
            "name": "ESA WorldCover 2021 v200 (2 native tiles, Jingchu)",
            "license_class": "CC_BY_4_0",
            "attribution": "ESA WorldCover 10m 2021 v200 (Zanaga et al., 2022, CC BY 4.0), modified for permanent water extraction",
        },
        {
            "name": "Jiuzhou M0.5-B Self-Extracted Hydrology & Atom Grid",
            "license_class": "Original",
            "attribution": "Project Jiuzhou original deterministic pipeline",
        },
    ]

    g6_errors = gate_g6_license_firewall({"manifest": {"licenses": licenses_summary}})
    if g6_errors:
        raise RuntimeError(f"G6 许可白名单防火墙拦截：{g6_errors}")

    catalog = {
        "schema": "layer0_phys_geo_catalog/2.0",
        "contract_version": CONTRACT_VERSION,
        "built_at_utc": ts,
        "coordinate_order": "CRS84 (lon, lat)",
        "vertical_datum": "EGM2008 (EPSG:3855)",
        "g6_license_firewall_passed": True,
        "blocked_sources_excluded": ["GSHHG/LGPL", "HydroSHEDS/HydroRIVERS", "FAO_AQUASTAT", "Mapzen_z7", "CHGIS_V6", "Official_Controlled_H49"],
        "licenses": licenses_summary,
        "raw_inputs": sorted(raw_file_records, key=lambda x: x["name"]),
        "outputs": {
            "basemap_gpkg": {"path": basemap_gpkg, "sha256": sha256_file(basemap_gpkg)},
            "atoms_gpkg": {"path": atoms_gpkg, "sha256": sha256_file(atoms_gpkg)},
            "pilot_atoms_export_json": {"path": export_json_path, "sha256": sha256_file(export_json_path)},
        },
        "windows": window_summaries,
        "deterministic_atoms_digest": sha256_json(export_obj),
    }
    catalog_path = os.path.join(out_dir, "catalog.json")
    with open(catalog_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2, sort_keys=True)

    # 写出中文验收报告
    report_path = os.path.join(out_dir, "M0.5-B 商用自然地理双窗试点报告.md")
    jc = window_summaries["jingchu"]
    hz = window_summaries["hanzhong"]
    report_lines = [
        "# M0.5-B 商用自然地理新基座双窗试点验收报告",
        "",
        f"- **契约版本**：`{CONTRACT_VERSION}` ｜ **构建时间 (UTC)**：`{ts}`",
        f"- **G6 商用许可白名单防火墙**：✅ **通过**（零 GSHHG/LGPL、零 HydroSHEDS/FAO、零 Mapzen、零 CHGIS、零受控官方图件）",
        f"- **原始输入**：12 块原生 `Copernicus DEM GLO-30` COG（`Copernicus_Open`）+ 2 块原生 `ESA WorldCover 2021 v200`（`CC_BY_4_0`，仅覆盖荆楚）",
        f"- **确定性原子图摘要 SHA-256**：`{catalog['deterministic_atoms_digest']}`",
        "",
        "## 一、双窗实测核心指标",
        "",
        "| 指标 | 荆楚窗口 (`jingchu`) | 汉中窗口 (`hanzhong`) |",
        "| :--- | ---: | ---: |",
        f"| 覆盖面积 (WGS84 椭球) | {jc['area_km2']} km² | {hz['area_km2']} km² |",
        f"| 8 km 严格共边原子数 | {jc['atom_count']} | {hz['atom_count']} |",
        f"| 正长度共享边数 | {jc['edge_count']} | {hz['edge_count']} |",
        f"| 宏观自然阻隔原子数 (占比) | {jc['barrier_atom_count']} ({jc['barrier_atom_ratio']*100:.1f}%) | {hz['barrier_atom_count']} ({hz['barrier_atom_ratio']*100:.1f}%) |",
        f"| 宏观阻隔连片面数 / 面积 | {jc['barrier_patch_count']} 块 / {jc['barrier_area_km2']} km² | {hz['barrier_patch_count']} 块 / {hz['barrier_area_km2']} km² |",
        f"| GLO-30 自提取河网段数 / 总长 | {jc['stream_segment_count']} 段 / {jc['stream_total_km']} km | {hz['stream_segment_count']} 段 / {hz['stream_total_km']} km |",
        f"| 常年水面覆盖状态 | `present`（{jc['waterbody_polygon_count']} 个面 / {jc['waterbody_area_km2']} km²） | **`missing`**（按契约记 `null`，严禁填 `0`） |",
        "",
        "## 二、交付物清单",
        "",
        "- `catalog.json`：商用白名单台账（含全部 14 块原始切片 SHA-256、署名声明与输出哈希）",
        "- `basemap.gpkg`：`window_scopes` / `natural_barriers` / `hydro_streams` / `hydro_waterbodies`（CRS84）",
        f"- `atoms.gpkg`：`atoms`（{len(atom_recs)} 个 8 km 严格共边原子）/ `atom_edges`（{len(edge_recs)} 条正长度共享边）",
        "- `pilot_atoms_export.json`：纯标准库 Layer 2 推演器直读原子与边图",
        "- `terrain_cog/`：双窗 250 m EGM2008 高程、坡度与局部起伏度 GeoTIFF",
        "- `荆楚_商用自然地理试点.png` · `汉中_商用自然地理试点.png`：目视验收对照图",
        "",
        "## 三、诚实记录的当前缺口（供 M0.5-C / 扩全国前参考）",
        "",
        "1. 汉中窗口尚无本机 `ESA WorldCover 2021` 切片，常年水面字段全部诚实保留为 `null` / `missing`；后续扩核心郡县带时统一补齐对应 3°×3° WorldCover 切片即可自动填充。",
        "2. 宏观阻隔带参数（坡度 ≥ 18° 且起伏 ≥ 420 m 或海拔 ≥ 1,900 m，连片 ≥ 150 km²）已显式参数化，可结合你在双窗 PNG 上的目视感受在 M0.5-C 细调并叠加褒斜道/金牛道走廊豁免。",
    ]
    with open(report_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(report_lines) + "\n")

    return catalog


def main(argv=None):
    parser = argparse.ArgumentParser(description="《九州经略》M0.5-B 商用自然地理双窗试点构建器")
    parser.add_argument("--codex-root", default=_DEFAULT_CODEX_ROOT, help="含本机 GLO-30 与 WorldCover 原件的工作区根目录")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="输出目录")
    args = parser.parse_args(argv)

    cat = build_dual_window_pilot(codex_root=args.codex_root, out_dir=args.out_dir)
    print(f"M0.5-B 双窗基座构建完成：{args.out_dir}")
    for wid, s in cat["windows"].items():
        print(
            f"  [{wid}] atoms={s['atom_count']} (barrier={s['barrier_atom_count']}), "
            f"edges={s['edge_count']}, streams={s['stream_segment_count']} ({s['stream_total_km']} km), "
            f"water={s['water_coverage_state']} ({s['waterbody_area_km2']} km²)"
        )
    print(f"G6 防火墙：PASSED ｜ digest={cat['deterministic_atoms_digest']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
