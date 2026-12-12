# -*- coding: utf-8 -*-
"""M1-A 离线山川河网轻量化导出工具（确定性、零随机、商用安全）。

输入（仅限商用白名单 L0 产物，零受控源 / 零 LGPL / 零 HydroSHEDS）：
  - `outputs/M05-Core-L0/atoms.gpkg`（553 个 core_commandery 宏观自然阻隔原子 + 高起伏山脉锚点）
  - `outputs/M05-Core-L0/basemap.gpkg`（1,936 条 Copernicus DEM GLO-30 + WorldCover 2m 微烧录同源 D8 河网）

输出：
  - `config/map_v2/208-09_core/terrain_features.json`（量化差分编码，纯标准库可直接解析）
  - 同步在 `manifest.json` 登记 `terrain_features.json` 的 SHA-256 校验值与许可元数据。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sqlite3
from pathlib import Path
from typing import Dict, List, Tuple

from shapely import wkb
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon, box
from shapely.ops import linemerge, unary_union


DEFAULT_L0_DIR = Path(
    r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0\outputs\M05-Core-L0"
)
DEFAULT_OUT_DIR = Path(__file__).resolve().parents[2] / "config" / "map_v2" / "208-09_core"

# 与十三州核心带匹配的裁剪视窗（覆盖全部十三州及周边山系/水系源头）
CLIP_BBOX = (94.0, 17.5, 130.5, 44.5)
QUANT_SCALE = 10000
ORIGIN_LON = 90.0
ORIGIN_LAT = 15.0

# 历史知名宏观山脉标识（按经纬度中心自动归类仅作提示，不改变任何几何）
KNOWN_RANGES = [
    ("秦岭", 107.8, 33.9, 2.2),
    ("大巴山", 108.4, 32.1, 1.8),
    ("岷山·邛崃山", 103.3, 32.0, 2.2),
    ("横断山脉", 101.2, 28.8, 3.2),
    ("祁连山·陇山", 102.5, 37.2, 3.2),
    ("阴山·太行北脊", 113.2, 40.5, 3.0),
    ("太行山", 113.5, 36.6, 2.0),
    ("燕山", 117.5, 40.5, 2.2),
    ("武陵·雪峰山", 109.8, 28.4, 2.2),
    ("乌蒙·大娄山", 104.8, 27.2, 2.4),
    ("南岭", 112.5, 25.0, 2.6),
    ("武夷山", 117.6, 26.8, 2.2),
    ("大别山", 115.7, 31.2, 1.4),
]


def _parse_gpkg_geom(blob: bytes):
    if not blob:
        return None
    flags = blob[3]
    env_code = (flags >> 1) & 0x07
    env_sizes = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}
    offset = 8 + env_sizes[env_code]
    return wkb.loads(blob[offset:])


def _quantize_coords(coords: List[Tuple[float, float]]) -> List[List[int]]:
    """将 WGS84 经纬序列转为整数差分编码 [[dx, dy], ...]，去掉连续零步长点。"""
    out: List[List[int]] = []
    px = 0
    py = 0
    for lon, lat in coords:
        qx = int(round((lon - ORIGIN_LON) * QUANT_SCALE))
        qy = int(round((lat - ORIGIN_LAT) * QUANT_SCALE))
        dx = qx - px
        dy = qy - py
        if out and dx == 0 and dy == 0:
            continue
        out.append([dx, dy])
        px = qx
        py = qy
    return out


def _guess_range_name(lon: float, lat: float) -> str:
    best_name = "深山阻隔带"
    best_d = 1e9
    for name, rlon, rlat, radius in KNOWN_RANGES:
        d = math.hypot(lon - rlon, lat - rlat)
        if d <= radius and d < best_d:
            best_d = d
            best_name = name
    return best_name


def _extract_barriers(atoms_gpkg: Path) -> Tuple[List[Dict], List[Dict], Dict]:
    """融合 core_commandery 宏观阻隔原子为严格贴合县界的阻隔多边形，并提取山脊绘制点。"""
    conn = sqlite3.connect(str(atoms_gpkg))
    rows = conn.execute(
        """
        SELECT atom_id, geom, land_area_km2, mean_elev_m, mean_slope_deg, relief_m, centroid_lon, centroid_lat
        FROM atoms
        WHERE zone_band = 'core_commandery' AND is_barrier = 1
        ORDER BY atom_id
        """
    ).fetchall()
    conn.close()

    polys = []
    peak_candidates = []
    total_area_km2 = 0.0
    for atom_id, blob, area_km2, elev, slope, relief, clon, clat in rows:
        geom = _parse_gpkg_geom(blob)
        if geom is None or geom.is_empty:
            continue
        polys.append(geom)
        total_area_km2 += float(area_km2 or 0.0)
        peak_candidates.append(
            {
                "atom_id": atom_id,
                "lon": round(float(clon), 4),
                "lat": round(float(clat), 4),
                "elev_m": int(round(float(elev or 0.0))),
                "relief_m": int(round(float(relief or 0.0))),
                "slope_deg": round(float(slope or 0.0), 1),
            }
        )

    merged = unary_union(polys)
    if isinstance(merged, Polygon):
        parts = [merged]
    elif isinstance(merged, MultiPolygon):
        parts = list(merged.geoms)
    else:
        parts = [g for g in getattr(merged, "geoms", []) if isinstance(g, Polygon)]

    # 确定性排序：面积降序，其次外包框字典序
    parts.sort(key=lambda g: (-round(g.area, 6), round(g.bounds[0], 4), round(g.bounds[1], 4)))

    barriers: List[Dict] = []
    for idx, poly in enumerate(parts, 1):
        # 温和简化保持与 16km 原子边精确贴合
        simp = poly.simplify(0.008, preserve_topology=True)
        if simp.is_empty or not isinstance(simp, Polygon):
            simp = poly
        ext = _quantize_coords(list(simp.exterior.coords))
        if len(ext) < 4:
            continue
        holes = []
        for interior in simp.interiors:
            hq = _quantize_coords(list(interior.coords))
            if len(hq) >= 4:
                holes.append(hq)
        rp = poly.representative_point()
        clon, clat = round(float(rp.x), 4), round(float(rp.y), 4)
        area_deg2 = float(poly.area)
        approx_km2 = round(area_deg2 * (111.0 * 111.0 * math.cos(math.radians(clat))), 1)
        barriers.append(
            {
                "barrier_id": f"bar-{idx:03d}",
                "name": _guess_range_name(clon, clat),
                "area_km2": approx_km2,
                "centroid": [clon, clat],
                "exterior": ext,
                "holes": holes,
            }
        )

    # 确定性贪心抽稀山峰符（∧）点位：按海拔+起伏度降序，最小间距 0.42°（约 45 km）避免画成黑团
    peak_candidates.sort(key=lambda p: (-(p["elev_m"] + p["relief_m"] * 1.5), p["atom_id"]))
    peaks: List[Dict] = []
    min_sep_deg = 0.42
    for cand in peak_candidates:
        if all(math.hypot(cand["lon"] - k["lon"], cand["lat"] - k["lat"]) >= min_sep_deg for k in peaks):
            peaks.append(
                {
                    "lon": cand["lon"],
                    "lat": cand["lat"],
                    "elev_m": cand["elev_m"],
                    "relief_m": cand["relief_m"],
                }
            )

    stats = {
        "barrier_atom_count": len(rows),
        "barrier_polygon_count": len(barriers),
        "barrier_area_km2": round(total_area_km2, 1),
        "peak_glyph_count": len(peaks),
    }
    return barriers, peaks, stats


def _extract_rivers(basemap_gpkg: Path) -> Tuple[List[Dict], Dict]:
    """从同源 Copernicus DEM + WorldCover 自提取 D8 河网分级抽稀并量化。"""
    clip_poly = box(*CLIP_BBOX)
    conn = sqlite3.connect(str(basemap_gpkg))
    rows = conn.execute(
        """
        SELECT segment_id, geom, strahler_order, max_catchment_km2, length_km
        FROM hydro_streams
        WHERE max_catchment_km2 >= 25000 OR strahler_order >= 3
        ORDER BY segment_id
        """
    ).fetchall()
    conn.close()

    tier_lines: Dict[int, List[LineString]] = {1: [], 2: [], 3: []}
    kept_km_by_tier = {1: 0.0, 2: 0.0, 3: 0.0}

    for seg_id, blob, s_order, catch_km2, len_km in rows:
        geom = _parse_gpkg_geom(blob)
        if geom is None or geom.is_empty:
            continue
        clipped = geom.intersection(clip_poly)
        if clipped.is_empty:
            continue
        catch = float(catch_km2 or 0.0)
        order = int(s_order or 1)
        if catch >= 100000.0 or order >= 4:
            tier = 1
        elif catch >= 50000.0 or order >= 3:
            tier = 2
        else:
            tier = 3

        kept_km_by_tier[tier] += float(len_km or 0.0)
        if isinstance(clipped, LineString):
            tier_lines[tier].append(clipped)
        elif isinstance(clipped, MultiLineString):
            tier_lines[tier].extend(list(clipped.geoms))
        else:
            for g in getattr(clipped, "geoms", []):
                if isinstance(g, LineString):
                    tier_lines[tier].append(g)

    # 分级拓扑合并并做温和 Douglas-Peucker 简化
    tol_by_tier = {1: 0.015, 2: 0.018, 3: 0.022}
    min_len_by_tier = {1: 0.08, 2: 0.14, 3: 0.20}
    rivers: List[Dict] = []
    count_by_tier = {1: 0, 2: 0, 3: 0}
    total_pts = 0

    for tier in (1, 2, 3):
        lines = tier_lines[tier]
        if not lines:
            continue
        merged = linemerge(lines)
        if isinstance(merged, LineString):
            parts = [merged]
        elif isinstance(merged, MultiLineString):
            parts = list(merged.geoms)
        else:
            parts = [g for g in getattr(merged, "geoms", []) if isinstance(g, LineString)]

        # 确定性排序：长度降序 + 起点字典序
        parts.sort(key=lambda g: (-round(g.length, 5), round(g.coords[0][0], 4), round(g.coords[0][1], 4)))
        tol = tol_by_tier[tier]
        min_l = min_len_by_tier[tier]
        for ln in parts:
            if ln.length < min_l:
                continue
            simp = ln.simplify(tol, preserve_topology=False)
            if not isinstance(simp, LineString) or len(simp.coords) < 2:
                continue
            qcoords = _quantize_coords(list(simp.coords))
            if len(qcoords) < 2:
                continue
            count_by_tier[tier] += 1
            total_pts += len(qcoords)
            rivers.append(
                {
                    "tier": tier,
                    "pts": qcoords,
                }
            )

    stats = {
        "river_line_count": len(rivers),
        "river_point_count": total_pts,
        "tier1_count": count_by_tier[1],
        "tier2_count": count_by_tier[2],
        "tier3_count": count_by_tier[3],
        "tier1_km": round(kept_km_by_tier[1], 1),
        "tier2_km": round(kept_km_by_tier[2], 1),
        "tier3_km": round(kept_km_by_tier[3], 1),
    }
    return rivers, stats


def export_terrain_features(l0_dir: Path, out_dir: Path) -> Dict:
    atoms_gpkg = l0_dir / "atoms.gpkg"
    basemap_gpkg = l0_dir / "basemap.gpkg"
    if not atoms_gpkg.is_file() or not basemap_gpkg.is_file():
        raise FileNotFoundError(f"缺少 M05-Core-L0 源包：{l0_dir}")

    barriers, peaks, b_stats = _extract_barriers(atoms_gpkg)
    rivers, r_stats = _extract_rivers(basemap_gpkg)

    payload = {
        "schema_version": "terrain_features_v1",
        "scenario_date": "208-09",
        "quantization": {
            "origin_lon": ORIGIN_LON,
            "origin_lat": ORIGIN_LAT,
            "scale": QUANT_SCALE,
        },
        "sources": [
            {
                "dataset": "Copernicus DEM GLO-30 (ov8)",
                "license": "Copernicus_Open",
                "usage": "宏观山脉自然阻隔带提取与同源 D8 河网骨架",
            },
            {
                "dataset": "ESA WorldCover 2021 v200 (ov32)",
                "license": "CC_BY_4_0",
                "usage": "陆海掩膜与水面 2m 微烧录辅助河网连通",
            },
        ],
        "disclaimer": "现代高程与自提取同源河网基准（现代地理参照）；宏观阻隔带不可设县，须经历史古道与关隘通行。",
        "stats": {**b_stats, **r_stats},
        "barriers": barriers,
        "peaks": peaks,
        "rivers": rivers,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "terrain_features.json"
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    out_path.write_text(raw, encoding="utf-8")
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()

    # 同步登记到 manifest.json 的 files / terrain_features 字段（不破坏原有 G1~G6 字段）
    manifest_p = out_dir / "manifest.json"
    if manifest_p.is_file():
        manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
        manifest["terrain_features"] = {
            "file": "terrain_features.json",
            "sha256": digest,
            "size_bytes": out_path.stat().st_size,
            "stats": payload["stats"],
            "commercial_licenses": ["Copernicus_Open", "CC_BY_4_0"],
        }
        manifest_p.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return {
        "out_path": str(out_path),
        "size_kb": round(out_path.stat().st_size / 1024.0, 1),
        "sha256": digest,
        "stats": payload["stats"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="导出 M1-A 山川阻隔带与同源分级河网运行包")
    parser.add_argument("--l0-dir", type=Path, default=DEFAULT_L0_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()
    res = export_terrain_features(args.l0_dir, args.out_dir)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
