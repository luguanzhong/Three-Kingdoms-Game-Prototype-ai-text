# -*- coding: utf-8 -*-
"""《九州经略》M0.5-B 确定性同源水文提取与宏观自然阻隔带判定（零 HydroSHEDS 依赖）。

基于 Copernicus DEM GLO-30 规则高程栅格：
1. Priority-Flood 坑洼填充（Barnes et al. 2014，最小堆按 (elev, r, c) 严格确定性）；
2. D8 流向与按填充高程降序的汇流累积计算（保证 DAG 无环、单调下流）；
3. 河网骨架提取、Strahler 分级与有向河段折线矢量化；
4. 基于坡度、局部起伏度与连片最小面积门槛的宏观自然阻隔带判定（规范 1-3）。

纯确定性，零随机。
"""
import heapq
import math

import numpy as np
from scipy import ndimage

# 8 邻域固定顺序（东、东南、南、西南、西、西北、北、东北）
_DIRS = (
    (0, 1, 1.0),
    (1, 1, math.sqrt(2.0)),
    (1, 0, 1.0),
    (1, -1, math.sqrt(2.0)),
    (0, -1, 1.0),
    (-1, -1, math.sqrt(2.0)),
    (-1, 0, 1.0),
    (-1, 1, math.sqrt(2.0)),
)


def compute_slope_and_relief(dem, cell_size_m, relief_radius_cells=2):
    """计算坡度（度）与局部起伏度（m，窗口内 max - min）。

    参数:
        dem: 2D float64/float32 高程数组（NaN 表示无效）。
        cell_size_m: 规则网格像元边长（米）。
        relief_radius_cells: 起伏度核半径（像元数；240m 网格半径 2 对应 1200m×1200m 窗口）。
    """
    arr = np.asarray(dem, dtype=np.float64)
    valid = np.isfinite(arr)
    filled_for_grad = np.where(valid, arr, np.nanmedian(arr[valid]) if np.any(valid) else 0.0)

    gy, gx = np.gradient(filled_for_grad, float(cell_size_m), float(cell_size_m))
    slope_deg = np.degrees(np.arctan(np.hypot(gx, gy)))
    slope_deg = np.where(valid, slope_deg, np.nan)

    win = 2 * int(relief_radius_cells) + 1
    max_f = ndimage.maximum_filter(filled_for_grad, size=win, mode="nearest")
    min_f = ndimage.minimum_filter(filled_for_grad, size=win, mode="nearest")
    relief_m = np.where(valid, np.maximum(0.0, max_f - min_f), np.nan)
    return slope_deg.astype(np.float32), relief_m.astype(np.float32)


def priority_flood_fill(dem, epsilon=1e-4):
    """确定性 Priority-Flood 坑洼填充，保证每个内部像元可单调排向边界出口。

    返回: float64 填充后高程数组（与 dem 同形状；NaN 保持 NaN）。
    """
    arr = np.asarray(dem, dtype=np.float64)
    h, w = arr.shape
    filled = np.full((h, w), np.nan, dtype=np.float64)
    visited = np.zeros((h, w), dtype=np.bool_)
    heap = []

    # 所有有效边界像元（及紧邻 NaN 的边缘像元）按固定顺序入堆
    valid = np.isfinite(arr)
    for r in range(h):
        for c in range(w):
            if not valid[r, c]:
                continue
            is_edge = (r == 0 or r == h - 1 or c == 0 or c == w - 1)
            if not is_edge:
                for dr, dc, _ in _DIRS:
                    if not valid[r + dr, c + dc]:
                        is_edge = True
                        break
            if is_edge:
                visited[r, c] = True
                val = float(arr[r, c])
                filled[r, c] = val
                heapq.heappush(heap, (val, r, c))

    eps = float(epsilon)
    while heap:
        z, r, c = heapq.heappop(heap)
        for dr, dc, _ in _DIRS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < h and 0 <= nc < w and valid[nr, nc] and not visited[nr, nc]:
                visited[nr, nc] = True
                nz = float(arr[nr, nc])
                if nz <= z:
                    nz = z + eps
                filled[nr, nc] = nz
                heapq.heappush(heap, (nz, nr, nc))

    return filled


def compute_d8_flow_and_accum(filled_dem, cell_size_m):
    """在 Priority-Flood 填充后的高程上计算确定性 D8 流向与上游汇流面积（km²）。

    返回:
        flow_dir: int8 数组，0..7 表示指向 _DIRS[k]，-1 表示出口/无效。
        accum_cells: int32 上游累计像元数（含自身）。
        accum_km2: float32 上游汇流面积（km²）。
    """
    arr = np.asarray(filled_dem, dtype=np.float64)
    h, w = arr.shape
    valid = np.isfinite(arr)
    flow_dir = np.full((h, w), -1, dtype=np.int8)

    # 1. 向量化计算 8 方向最大坡降（平局严格按固定方向索引 0..7 择小，100% 确定性）
    best_drop = np.zeros((h, w), dtype=np.float64)
    for idx, (dr, dc, dist_mult) in enumerate(_DIRS):
        # 源切片与目标邻居切片
        r0 = max(0, -dr)
        r1 = min(h, h - dr)
        c0 = max(0, -dc)
        c1 = min(w, w - dc)
        src_z = arr[r0:r1, c0:c1]
        dst_z = arr[r0 + dr:r1 + dr, c0 + dc:c1 + dc]
        ok = valid[r0:r1, c0:c1] & valid[r0 + dr:r1 + dr, c0 + dc:c1 + dc]
        drop = np.where(ok, (src_z - dst_z) / dist_mult, -1.0)
        better = drop > best_drop[r0:r1, c0:c1]
        best_drop[r0:r1, c0:c1] = np.where(better, drop, best_drop[r0:r1, c0:c1])
        flow_dir[r0:r1, c0:c1] = np.where(better, idx, flow_dir[r0:r1, c0:c1])

    # 2. 按 (filled_dem 降序, r, c) 拓扑顺序累积上游像元（Priority-Flood 已确保严格下流无环）
    valid_r, valid_c = np.nonzero(valid)
    order = np.lexsort((valid_c, valid_r, -arr[valid_r, valid_c]))
    accum = np.where(valid, 1, 0).astype(np.int32)
    dr_lut = np.array([d[0] for d in _DIRS], dtype=np.int32)
    dc_lut = np.array([d[1] for d in _DIRS], dtype=np.int32)

    for pos in order:
        r = int(valid_r[pos])
        c = int(valid_c[pos])
        d = int(flow_dir[r, c])
        if d >= 0:
            nr = r + int(dr_lut[d])
            nc = c + int(dc_lut[d])
            accum[nr, nc] += accum[r, c]

    cell_area_km2 = (float(cell_size_m) * float(cell_size_m)) / 1e6
    accum_km2 = (accum.astype(np.float64) * cell_area_km2).astype(np.float32)
    return flow_dir, accum, accum_km2


def extract_stream_network(flow_dir, accum_km2, transform, min_catchment_km2=120.0):
    """由 D8 流向与汇流面积提取 Strahler 分级有向河段折线列表（在栅格自身 CRS 下）。

    返回:
        strahler_grid: int16 数组（0=非河网，1..N=Strahler 分级）
        segments: list[dict]，每条含 segment_id, strahler_order, max_catchment_km2, coords[(x,y),...]
    """
    h, w = flow_dir.shape
    stream_mask = accum_km2 >= float(min_catchment_km2)
    if not np.any(stream_mask):
        return np.zeros((h, w), dtype=np.int16), []

    # 统计每个河网像元的上游河网入度
    in_degree = np.zeros((h, w), dtype=np.int16)
    stream_coords = list(zip(*np.nonzero(stream_mask)))
    for r, c in stream_coords:
        d = int(flow_dir[r, c])
        if d >= 0:
            nr, nc = r + _DIRS[d][0], c + _DIRS[d][1]
            if 0 <= nr < h and 0 <= nc < w and stream_mask[nr, nc]:
                in_degree[nr, nc] += 1

    # 拓扑排序计算 Strahler 分级
    strahler = np.zeros((h, w), dtype=np.int16)
    max_in_order = np.zeros((h, w), dtype=np.int16)
    max_in_count = np.zeros((h, w), dtype=np.int16)
    rem_in = in_degree.copy()

    queue = sorted((r, c) for r, c in stream_coords if in_degree[r, c] == 0)
    idx_q = 0
    while idx_q < len(queue):
        r, c = queue[idx_q]
        idx_q += 1
        if in_degree[r, c] == 0:
            s_ord = 1
        elif max_in_count[r, c] >= 2:
            s_ord = int(max_in_order[r, c]) + 1
        else:
            s_ord = int(max_in_order[r, c])
        strahler[r, c] = s_ord

        d = int(flow_dir[r, c])
        if d >= 0:
            nr, nc = r + _DIRS[d][0], c + _DIRS[d][1]
            if 0 <= nr < h and 0 <= nc < w and stream_mask[nr, nc]:
                if s_ord > max_in_order[nr, nc]:
                    max_in_order[nr, nc] = s_ord
                    max_in_count[nr, nc] = 1
                elif s_ord == max_in_order[nr, nc]:
                    max_in_count[nr, nc] += 1
                rem_in[nr, nc] -= 1
                if rem_in[nr, nc] == 0:
                    queue.append((nr, nc))

    # 从源头（in_degree==0）和汇合点（in_degree>=2）顺流追踪成有向河段
    def _xy(rr, cc):
        x, y = transform * (cc + 0.5, rr + 0.5)
        return (float(x), float(y))

    starts = sorted((r, c) for r, c in stream_coords if in_degree[r, c] == 0 or in_degree[r, c] >= 2)
    segments = []
    seg_idx = 0
    for sr, sc in starts:
        pts = [_xy(sr, sc)]
        cur_r, cur_c = sr, sc
        ord_val = int(strahler[sr, sc])
        max_cat = float(accum_km2[sr, sc])
        steps = 0
        while steps < h * w:
            steps += 1
            d = int(flow_dir[cur_r, cur_c])
            if d < 0:
                break
            nr, nc = cur_r + _DIRS[d][0], cur_c + _DIRS[d][1]
            if not (0 <= nr < h and 0 <= nc < w and stream_mask[nr, nc]):
                break
            pts.append(_xy(nr, nc))
            if float(accum_km2[nr, nc]) > max_cat:
                max_cat = float(accum_km2[nr, nc])
            # 到达下游汇合点后结束当前河段
            if in_degree[nr, nc] >= 2:
                break
            cur_r, cur_c = nr, nc

        if len(pts) >= 2:
            seg_idx += 1
            segments.append({
                "segment_id": f"seg-{seg_idx:05d}",
                "strahler_order": ord_val,
                "max_catchment_km2": round(max_cat, 2),
                "coords": pts,
            })

    return strahler, segments


def classify_macro_barriers(
    dem,
    slope_deg,
    relief_m,
    cell_size_m,
    slope_thresh_deg=18.0,
    relief_thresh_m=420.0,
    high_elev_m=1900.0,
    min_patch_km2=150.0,
):
    """按规范 1-3 判定宏观自然阻隔带（过滤碎斑，仅保留连片面积 >= min_patch_km2 的宏观高山/深山带）。

    判定逻辑（全确定性）：
      候选陡峭深山像元 = (高海拔 >= high_elev_m) 或 (坡度 >= slope_thresh_deg 且 局部起伏 >= relief_thresh_m)
      经闭运算弥合微细像元毛刺后，仅保留 8 连通面积 >= min_patch_km2 的宏观连片山脉区块。
    """
    valid = np.isfinite(dem) & np.isfinite(slope_deg) & np.isfinite(relief_m)
    raw_mask = valid & (
        (dem >= float(high_elev_m))
        | ((slope_deg >= float(slope_thresh_deg)) & (relief_m >= float(relief_thresh_m)))
    )
    # 轻微闭运算消除单像元针孔，但不过度膨胀河谷
    closed = ndimage.binary_closing(raw_mask, structure=np.ones((3, 3), dtype=np.bool_))
    labeled, num = ndimage.label(closed, structure=np.ones((3, 3), dtype=np.int32))
    cell_area_km2 = (float(cell_size_m) * float(cell_size_m)) / 1e6
    min_cells = max(1, int(math.ceil(float(min_patch_km2) / cell_area_km2)))

    if num == 0:
        return np.zeros(dem.shape, dtype=np.bool_)

    counts = np.bincount(labeled.ravel())
    keep_ids = counts >= min_cells
    keep_ids[0] = False
    return keep_ids[labeled]
