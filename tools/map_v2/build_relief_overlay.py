# -*- coding: utf-8 -*-
"""升级 2：商用安全山体阴影 + 真实宽幅水面 RGBA 地貌叠加层生成器（确定性、零随机）。

数据来源（100% 商用白名单，零 LGPL / 零 HydroSHEDS / 零 CHGIS / 零受控源）：
  - `outputs/M05-Core-L0/terrain_cog/core_dem_2km_lcc.tif`（Copernicus DEM GLO-30，Copernicus_Open）
  - `outputs/M05-Core-L0/terrain_cog/core_inland_water_2km_lcc.tif`（ESA WorldCover 2021 v200，CC_BY_4_0）
  - `outputs/M05-Core-L0/terrain_cog/core_landmask_2km_lcc.tif`（ESA WorldCover 2021 v200，CC_BY_4_0）

输出（全部严格对齐 `ui/地图.py` 兰勃特等角圆锥投影世界坐标，零旋转、零错位）：
  - `config/map_v2/208-09_core/relief_overlay.png`（RGBA 半透明山体阴影 + 真实宽幅江湖水面）
  - `config/map_v2/208-09_core/relief_meta.json`（精确像素↔世界仿射参数与许可元数据）
  - 同步登记 SHA-256 至 `config/map_v2/208-09_core/manifest.json`
  - 另于 `outputs/M05-Core-L2/升级1_2_地貌平滑验收预览图.png` 输出合成验收图供目视复核。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from pathlib import Path

_CODEX_ROOT = r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0"
_EXTRA_GIS = os.path.join(_CODEX_ROOT, "work", "m02-p1", "gis-extra")
if os.path.isdir(_EXTRA_GIS) and _EXTRA_GIS not in sys.path:
    sys.path.insert(0, _EXTRA_GIS)

import numpy as np
import pyproj
import rasterio
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, map_coordinates

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "ui") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "ui"))

DEFAULT_L0_COG = Path(_CODEX_ROOT) / "outputs" / "M05-Core-L0" / "terrain_cog"
DEFAULT_OUT_DIR = REPO_ROOT / "config" / "map_v2" / "208-09_core"
PREVIEW_OUT = Path(_CODEX_ROOT) / "outputs" / "M05-Core-L2" / "升级1_2_地貌平滑验收预览图.png"

# 严格对齐 ui/地图.py 世界坐标系：1 图像像素 = 0.55 世界像素（1560 x 1200 覆盖全部十三州与周边山海）
WORLD_X0 = -440.0
WORLD_Y0 = -240.0
WORLD_PER_PX = 0.55
IMG_W = 1560
IMG_H = 1200


def _load_proj_params():
    p = REPO_ROOT / "config" / "投影.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    return (
        float(raw["中央经线"]),
        float(raw["圆锥常数"]),
        float(raw["参考纬度"]),
        float(raw["缩放"]),
    )


def _world_grid_to_lonlat(wx_grid: np.ndarray, wy_grid: np.ndarray):
    """向量化复刻 ui/地图.py 的闭式逆投影，确保像素与游戏矢量逐像素对齐。"""
    lon0, n, lat0, scale = _load_proj_params()
    u0 = math.tan(math.pi / 4.0 + math.radians(lat0) / 2.0) ** (-n)
    x = wx_grid / scale
    y = u0 + wy_grid / scale
    theta = np.arctan2(x, y)
    r = np.hypot(x, y)
    lon = lon0 + np.degrees(theta) / n
    lat = np.degrees(2.0 * np.arctan(np.power(np.maximum(r, 1e-12), -1.0 / n)) - math.pi / 2.0)
    return lon, lat


def _compute_multidirectional_hillshade(dem: np.ndarray, cell_size_m: float = 2200.0, z_factor: float = 3.6) -> np.ndarray:
    """古典地图多方向柔化山体阴影（NW 主光 + W 辅光 + N 柔光），立体感强且无刺眼黑块。"""
    dem_clean = np.where(np.isfinite(dem), dem, 0.0).astype(np.float32)
    # 轻微平滑消除 2km 网格锯齿噪点
    dem_smooth = gaussian_filter(dem_clean, sigma=0.75)
    dy, dx = np.gradient(dem_smooth * z_factor, cell_size_m)
    slope = np.arctan(np.hypot(dx, dy))
    aspect = np.arctan2(-dy, dx)

    def _shade(az_deg: float, alt_deg: float) -> np.ndarray:
        az = math.radians(az_deg)
        alt = math.radians(alt_deg)
        hs = (
            math.sin(alt) * np.cos(slope)
            + math.cos(alt) * np.sin(slope) * np.cos(az - aspect)
        )
        return np.clip(hs, 0.0, 1.0)

    # 315° (NW) 主光源 + 270° (W) 辅助侧光 + 350° (NNW) 高角光
    hs = 0.58 * _shade(315.0, 42.0) + 0.27 * _shade(275.0, 35.0) + 0.15 * _shade(350.0, 58.0)
    return np.clip(hs, 0.0, 1.0)


def build_relief_overlay(cog_dir: Path, out_dir: Path) -> dict:
    dem_p = cog_dir / "core_dem_2km_lcc.tif"
    wat_p = cog_dir / "core_inland_water_2km_lcc.tif"
    msk_p = cog_dir / "core_landmask_2km_lcc.tif"
    for p in (dem_p, wat_p, msk_p):
        if not p.is_file():
            raise FileNotFoundError(f"缺少商用 L0 栅格：{p}")

    with rasterio.open(dem_p) as src_dem:
        dem_arr = src_dem.read(1).astype(np.float32)
        src_crs = src_dem.crs
        inv_tf = ~src_dem.transform
        h_src, w_src = dem_arr.shape
    with rasterio.open(wat_p) as src_wat:
        wat_arr = src_wat.read(1).astype(np.float32)
    with rasterio.open(msk_p) as src_msk:
        msk_arr = src_msk.read(1).astype(np.float32)

    # 构建目标图像像素中心对应的游戏世界坐标网格
    us = np.arange(IMG_W, dtype=np.float64) + 0.5
    vs = np.arange(IMG_H, dtype=np.float64) + 0.5
    wx = WORLD_X0 + us[None, :] * WORLD_PER_PX
    wy = WORLD_Y0 + vs[:, None] * WORLD_PER_PX
    lon, lat = _world_grid_to_lonlat(wx, wy)

    transformer = pyproj.Transformer.from_crs("EPSG:4326", src_crs, always_xy=True)
    mx, my = transformer.transform(lon, lat)
    col = inv_tf.a * mx + inv_tf.b * my + inv_tf.c - 0.5
    row = inv_tf.d * mx + inv_tf.e * my + inv_tf.f - 0.5

    in_bounds = (col >= 0.0) & (col <= (w_src - 1.0)) & (row >= 0.0) & (row <= (h_src - 1.0))
    coords = np.array([row, col])

    dem_safe = np.where(np.isfinite(dem_arr), dem_arr, 0.0)
    dem_sampled = map_coordinates(dem_safe, coords, order=1, mode="constant", cval=0.0)
    msk_sampled = map_coordinates(msk_arr, coords, order=1, mode="constant", cval=0.0)
    wat_sampled = map_coordinates(wat_arr, coords, order=1, mode="constant", cval=0.0)

    is_land = in_bounds & (msk_sampled >= 0.45)
    is_water = in_bounds & (wat_sampled >= 0.35)

    # 裁剪到「中国轮廓 + 台湾/海南 + 十三州陆域（含乐浪）」的并集内，避免在域外海色背景上出现蓝白方框边缘
    import 地图 as map_mod
    m_data = json.loads((REPO_ROOT / "config" / "map.json").read_text(encoding="utf-8"))
    g_data = json.loads((out_dir / "geometries_overview.json").read_text(encoding="utf-8"))
    gq = g_data["quantization"]
    gox, goy, gsc = float(gq["origin_lon"]), float(gq["origin_lat"]), float(gq["scale"])
    mask_img = Image.new("L", (IMG_W, IMG_H), 0)
    mdraw = ImageDraw.Draw(mask_img)

    def _w2px(lon_v, lat_v):
        wx_v, wy_v = map_mod.投影(lon_v, lat_v)
        return ((wx_v - WORLD_X0) / WORLD_PER_PX, (wy_v - WORLD_Y0) / WORLD_PER_PX)

    mdraw.polygon([_w2px(a, b) for a, b in m_data["底图"]["中国轮廓"]], fill=255)
    for pts_island in (m_data["底图"].get("岛屿") or {}).values():
        mdraw.polygon([_w2px(a, b) for a, b in pts_island], fill=255)
    arcs_px_m = []
    for arc in g_data["arcs"]:
        pts_m = []
        cx = cy = 0
        for dx, dy in arc:
            cx += int(dx)
            cy += int(dy)
            pts_m.append(_w2px(gox + cx / gsc, goy + cy / gsc))
        arcs_px_m.append(pts_m)
    for pitem in g_data["provinces"].values():
        for spec in pitem["rings"]:
            ring = []
            for idx in spec:
                aid = idx if idx >= 0 else ~idx
                seg = arcs_px_m[aid] if idx >= 0 else list(reversed(arcs_px_m[aid]))
                ring.extend(seg[1:] if ring else seg)
            if len(ring) >= 4:
                mdraw.polygon(ring, fill=255)

    valid_domain = np.array(mask_img, dtype=np.uint8) > 0
    # DEM 栅格四边做 24px 余弦羽化，杜绝任何直边痕迹
    edge_dist = np.minimum.reduce([
        np.clip(col, 0.0, 24.0),
        np.clip((w_src - 1.0) - col, 0.0, 24.0),
        np.clip(row, 0.0, 24.0),
        np.clip((h_src - 1.0) - row, 0.0, 24.0),
    ])
    edge_fade = np.clip(edge_dist / 24.0, 0.0, 1.0)
    is_land = is_land & valid_domain
    is_water = is_water & valid_domain

    # 1. 多方向山体阴影（纯明暗 Alpha 叠加，天然适配行政州郡 / 势力控制 / 考据三切视图）
    hs = _compute_multidirectional_hillshade(dem_sampled, cell_size_m=2200.0, z_factor=3.8)
    # 中性平地值（约 0.68）：低于此值画暖墨阴影，高于此值画暖白阳坡微光
    neutral = 0.68
    shadow_strength = np.clip((neutral - hs) / 0.52, 0.0, 1.0) * edge_fade
    highlight_strength = np.clip((hs - neutral) / 0.28, 0.0, 1.0) * edge_fade

    # 海拔高度立体补强：高原与深山（> 900m）略增暖褐厚度，平原（< 300m）保持通透明亮
    elev_boost = np.clip((dem_sampled - 800.0) / 3000.0, 0.0, 1.0) * 0.28 * edge_fade

    # 注意（Tk 8.6 性能关键）：Tk PhotoImage 在 Win32 上会为 alpha==0 与 alpha>0 的
    # 每一段扫描线构造 validRegion（O(R^2) CombineRgn），零散透明像素会让加载慢 400 倍。
    # 令全图基础 alpha >= 1（1/255 = 0.39%，肉眼完全不可见），validRegion 恒为单一矩形，
    # 1560×1200 RGBA PNG 载入可由 12.8s 骤降至 ~30ms、缩放裁切降至 2~10ms。
    rgba = np.empty((IMG_H, IMG_W, 4), dtype=np.uint8)
    rgba[..., 0] = 220
    rgba[..., 1] = 224
    rgba[..., 2] = 214
    rgba[..., 3] = 1

    # 暗坡：暖焦茶墨影 (44, 34, 22)
    dark_mask = is_land & (shadow_strength > 0.03)
    dark_alpha = np.clip((shadow_strength * 0.56 + elev_boost) * 255.0, 1.0, 165.0)
    rgba[dark_mask, 0] = 44
    rgba[dark_mask, 1] = 34
    rgba[dark_mask, 2] = 22
    rgba[dark_mask, 3] = dark_alpha[dark_mask].astype(np.uint8)

    # 阳坡：宣纸柔光 (255, 250, 236)
    light_mask = is_land & (highlight_strength > 0.06) & (~dark_mask)
    light_alpha = np.clip(highlight_strength * 68.0, 1.0, 68.0)
    rgba[light_mask, 0] = 255
    rgba[light_mask, 1] = 250
    rgba[light_mask, 2] = 236
    rgba[light_mask, 3] = light_alpha[light_mask].astype(np.uint8)

    # 高原平缓处补一点轻暖石影
    plateau_mask = is_land & (~dark_mask) & (~light_mask) & (elev_boost > 0.05)
    rgba[plateau_mask, 0] = 74
    rgba[plateau_mask, 1] = 60
    rgba[plateau_mask, 2] = 44
    rgba[plateau_mask, 3] = np.clip(elev_boost[plateau_mask] * 145.0, 1.0, 65.0).astype(np.uint8)

    # 2. ESA WorldCover 2021 真实宽幅江面与湖泊（长江干流、洞庭湖、鄱阳湖、太湖、巢湖、洪泽湖等）
    water_alpha = np.clip(wat_sampled * 225.0, 130.0, 215.0)
    rgba[is_water, 0] = 88
    rgba[is_water, 1] = 136
    rgba[is_water, 2] = 168
    rgba[is_water, 3] = water_alpha[is_water].astype(np.uint8)

    # 保证全图无 alpha==0 碎片（避免 Tk validRegion 退化）
    rgba[..., 3] = np.maximum(rgba[..., 3], 1)

    out_dir.mkdir(parents=True, exist_ok=True)
    png_path = out_dir / "relief_overlay.png"
    Image.fromarray(rgba, mode="RGBA").save(png_path, format="PNG", optimize=True, compress_level=9)
    sha = hashlib.sha256(png_path.read_bytes()).hexdigest()

    meta = {
        "schema_version": "relief_overlay_v1",
        "file": "relief_overlay.png",
        "sha256": sha,
        "size_bytes": png_path.stat().st_size,
        "image_size": [IMG_W, IMG_H],
        "world_origin": [WORLD_X0, WORLD_Y0],
        "world_per_px": WORLD_PER_PX,
        "sources": [
            {
                "dataset": "Copernicus DEM GLO-30 (2km LCC)",
                "license": "Copernicus_Open",
                "usage": "多方向山体阴影与海拔立体渲染",
            },
            {
                "dataset": "ESA WorldCover 2021 v200 (2km LCC)",
                "license": "CC_BY_4_0",
                "usage": "陆海掩膜与真实宽幅江湖常年水面渲染",
            },
        ],
        "commercial_licenses": ["Copernicus_Open", "CC_BY_4_0"],
        "disclaimer": "基于商用白名单现代高程与卫星水面渲染的半透明地貌叠加层（现代地理参照）；与游戏投影逐像素对齐。",
    }
    meta_path = out_dir / "relief_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 同步登记至 manifest.json
    mf_path = out_dir / "manifest.json"
    mf = json.loads(mf_path.read_text(encoding="utf-8"))
    mf["relief_overlay"] = {
        "file": "relief_overlay.png",
        "meta_file": "relief_meta.json",
        "sha256": sha,
        "size_bytes": png_path.stat().st_size,
        "image_size": [IMG_W, IMG_H],
        "commercial_licenses": ["Copernicus_Open", "CC_BY_4_0"],
    }
    mf_path.write_text(json.dumps(mf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 生成合成目视验收图（十三州平滑边界 + 半透明山影 + 真实宽幅江湖水面）
    _render_preview_png(out_dir, rgba, PREVIEW_OUT)

    return {
        "png_path": str(png_path),
        "size_kb": round(png_path.stat().st_size / 1024.0, 1),
        "sha256": sha,
        "image_size": [IMG_W, IMG_H],
        "land_px": int(is_land.sum()),
        "water_px": int(is_water.sum()),
        "preview_path": str(PREVIEW_OUT),
    }


def _render_preview_png(out_dir: Path, overlay_rgba: np.ndarray, preview_path: Path):
    """合成一张 1560×1200 目视验收图，检查平滑弧段、山体阴影与水面对齐质量。"""
    import 地图 as map_mod
    geom = json.loads((out_dir / "geometries_overview.json").read_text(encoding="utf-8"))
    q = geom["quantization"]
    ox, oy, sc = float(q["origin_lon"]), float(q["origin_lat"]), float(q["scale"])

    # 海色底
    base = Image.new("RGBA", (IMG_W, IMG_H), (221, 232, 240, 255))
    draw = ImageDraw.Draw(base)

    # 先铺中国轮廓灰底
    m = json.loads((REPO_ROOT / "config" / "map.json").read_text(encoding="utf-8"))
    def _to_px(lon, lat):
        wx, wy = map_mod.投影(lon, lat)
        return ((wx - WORLD_X0) / WORLD_PER_PX, (wy - WORLD_Y0) / WORLD_PER_PX)

    outline = [_to_px(lon, lat) for lon, lat in m["底图"]["中国轮廓"]]
    draw.polygon(outline, fill=(231, 225, 210, 255), outline=(152, 162, 171, 255))

    # 解码平滑共享弧段
    arcs_px = []
    for arc in geom["arcs"]:
        pts = []
        cx = cy = 0
        for dx, dy in arc:
            cx += int(dx)
            cy += int(dy)
            pts.append(_to_px(ox + cx / sc, oy + cy / sc))
        arcs_px.append(pts)

    # 十三州柔和古地图配色
    palette = [
        (178, 198, 178, 255), (212, 182, 178, 255), (180, 192, 212, 255),
        (225, 206, 174, 255), (179, 200, 196, 255), (214, 198, 172, 255),
        (182, 204, 214, 255), (206, 194, 174, 255), (184, 198, 206, 255),
        (194, 210, 192, 255), (218, 192, 188, 255), (200, 204, 206, 255),
        (216, 184, 180, 255),
    ]
    for i, (pid, pitem) in enumerate(sorted(geom["provinces"].items())):
        col = palette[i % len(palette)]
        for spec in pitem["rings"]:
            ring = []
            for idx in spec:
                aid = idx if idx >= 0 else ~idx
                seg = arcs_px[aid] if idx >= 0 else list(reversed(arcs_px[aid]))
                ring.extend(seg[1:] if ring else seg)
            if len(ring) >= 4:
                draw.polygon(ring, fill=col, outline=(72, 60, 48, 255))

    # 叠合 RGBA 山体阴影 + 真实宽幅水面
    ov = Image.fromarray(overlay_rgba, mode="RGBA")
    comp = Image.alpha_composite(base, ov)
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    comp.convert("RGB").save(preview_path, format="PNG")


def main() -> int:
    res = build_relief_overlay(DEFAULT_L0_COG, DEFAULT_OUT_DIR)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
