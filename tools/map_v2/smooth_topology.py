# -*- coding: utf-8 -*-
"""升级 1：共享弧段与宏观阻隔带保拓扑平滑工具（确定性、零随机、严守 G1 零自交）。

原理：
1. 直接以原始 `outputs/M05-Core-L2/runtime_bundle/geometries_overview.json` 为幂等输入（避免重复过度平滑）；
2. 对全部 571 条全局共享弧段执行**锁定端点的 Chaikin 切角平滑**：
   - 每条弧段的首尾交点（三交点/多交点）严格锁定不动；
   - 相邻县、郡、州共用同一条平滑后的弧段，天然保证零缝隙、零重叠、`县→郡→州` 精确嵌套；
3. 逐个检验 195 县、74 郡、13 州多边形的 `shapely.Polygon.is_valid` 与环零自交：
   - 若极少数单格窄颈平滑后出现自交，自动仅回退该多边形涉及弧段的平滑轮数（2 → 1 → 0），
     直到全部 282 个多边形 100% 合法、零自交；
4. 同步对 `config/map_v2/208-09_core/terrain_features.json` 中的 87 块宏观自然阻隔带做保合法性平滑
   （并保持与原始 `outputs/M05-Core-L0/` 幂等），更新 `manifest.json` 的 SHA-256 校验值。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Set, Tuple

from shapely.geometry import LineString, Polygon


DEFAULT_SRC_L2 = Path(
    r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0\outputs\M05-Core-L2\runtime_bundle\geometries_overview.json"
)
DEFAULT_OUT_DIR = Path(__file__).resolve().parents[2] / "config" / "map_v2" / "208-09_core"


def _decode_arc(arc: List[List[int]], ox: float, oy: float, sc: float) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    cx, cy = 0, 0
    for dx, dy in arc:
        cx += int(dx)
        cy += int(dy)
        pts.append((ox + cx / sc, oy + cy / sc))
    return pts


def _encode_arc(pts: List[Tuple[float, float]], ox: float, oy: float, sc: float) -> List[List[int]]:
    out: List[List[int]] = []
    px, py = 0, 0
    for lon, lat in pts:
        qx = int(round((lon - ox) * sc))
        qy = int(round((lat - oy) * sc))
        dx, dy = qx - px, qy - py
        if out and dx == 0 and dy == 0:
            continue
        out.append([dx, dy])
        px, py = qx, qy
    return out


def _chaikin_open(pts: List[Tuple[float, float]], iterations: int) -> List[Tuple[float, float]]:
    """锁定首尾端点的 Chaikin 平滑（适用于共享弧段）。"""
    cur = list(pts)
    if iterations <= 0 or len(cur) <= 2:
        return cur
    is_closed = (abs(cur[0][0] - cur[-1][0]) < 1e-9 and abs(cur[0][1] - cur[-1][1]) < 1e-9)
    for _ in range(iterations):
        if len(cur) <= 2:
            break
        if is_closed and len(cur) >= 4:
            # 闭环单弧段（如独立岛屿）：环向平滑
            nxt: List[Tuple[float, float]] = []
            n = len(cur) - 1
            for i in range(n):
                x0, y0 = cur[i]
                x1, y1 = cur[(i + 1) % n]
                nxt.append((0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1))
                nxt.append((0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1))
            nxt.append(nxt[0])
            cur = nxt
        else:
            nxt = [cur[0]]
            for i in range(len(cur) - 1):
                x0, y0 = cur[i]
                x1, y1 = cur[i + 1]
                p_q = (0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1)
                p_r = (0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1)
                if i == 0:
                    # 保留起点锁定，只取近中点避免起点过密
                    nxt.append(p_r)
                elif i == len(cur) - 2:
                    nxt.append(p_q)
                else:
                    nxt.append(p_q)
                    nxt.append(p_r)
            nxt.append(cur[-1])
            cur = nxt
    # 轻微抽稀消除共线冗余点，使 16km 台阶转化为流畅自然的有机曲线（严格锁死首尾交点）
    if len(cur) > 4:
        ls = LineString(cur).simplify(0.010, preserve_topology=True)
        coords = list(ls.coords)
        if len(coords) >= 2:
            coords[0] = cur[0]
            coords[-1] = cur[-1]
            cur = [(float(x), float(y)) for x, y in coords]
    return cur


def _stitch_ring(spec: List[int], arcs: List[List[Tuple[float, float]]]) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for idx in spec:
        aid = idx if idx >= 0 else ~idx
        seg = arcs[aid] if idx >= 0 else list(reversed(arcs[aid]))
        if pts:
            pts.extend(seg[1:])
        else:
            pts.extend(seg)
    return pts


def _find_invalid_arc_ids(geom: Dict, arcs: List[List[Tuple[float, float]]]) -> Set[int]:
    bad_arcs: Set[int] = set()
    for level in ("counties", "commanderies", "provinces"):
        for eid, item in geom.get(level, {}).items():
            for spec in item.get("rings", []):
                ring = _stitch_ring(spec, arcs)
                if len(ring) < 4:
                    bad_arcs.update(idx if idx >= 0 else ~idx for idx in spec)
                    continue
                poly = Polygon(ring)
                if (not poly.is_valid) or poly.area <= 0.0:
                    bad_arcs.update(idx if idx >= 0 else ~idx for idx in spec)
    return bad_arcs


def smooth_geometries(src_path: Path, out_dir: Path, default_iters: int = 2) -> Dict:
    geom = json.loads(src_path.read_text(encoding="utf-8"))
    q = geom["quantization"]
    ox, oy, sc = float(q["origin_lon"]), float(q["origin_lat"]), float(q["scale"])

    raw_arcs = [_decode_arc(a, ox, oy, sc) for a in geom["arcs"]]
    arc_iters = [default_iters] * len(raw_arcs)

    def _build_arcs() -> List[List[Tuple[float, float]]]:
        return [_chaikin_open(raw_arcs[i], arc_iters[i]) for i in range(len(raw_arcs))]

    # 迭代回退：仅对引发自交/退化的极少数弧段降档（2 → 1 → 0），确保 100% 拓扑合法
    cur_arcs = _build_arcs()
    rollbacks = 0
    for _ in range(default_iters + 1):
        bad = _find_invalid_arc_ids(geom, cur_arcs)
        if not bad:
            break
        changed = False
        for aid in sorted(bad):
            if arc_iters[aid] > 0:
                arc_iters[aid] -= 1
                rollbacks += 1
                changed = True
        if not changed:
            break
        cur_arcs = _build_arcs()

    # 最终量化编码后再做一次量化态严格合法性复核（防止四舍五入引入自交）
    encoded_arcs = [_encode_arc(a, ox, oy, sc) for a in cur_arcs]
    redecoded = [_decode_arc(a, ox, oy, sc) for a in encoded_arcs]
    bad_post = _find_invalid_arc_ids(geom, redecoded)
    if bad_post:
        for aid in sorted(bad_post):
            arc_iters[aid] = 0
            encoded_arcs[aid] = geom["arcs"][aid]
        redecoded = [_decode_arc(a, ox, oy, sc) for a in encoded_arcs]
        bad_final = _find_invalid_arc_ids(geom, redecoded)
        if bad_final:
            raise RuntimeError(f"平滑后仍存在非法多边形弧段：{sorted(bad_final)[:10]}")

    out_geom = dict(geom)
    out_geom["arcs"] = encoded_arcs
    out_geom["smoothing"] = {
        "method": "endpoint_locked_chaikin_with_g1_validity_guard",
        "default_iterations": default_iters,
        "smoothed_arc_count": sum(1 for k in arc_iters if k > 0),
        "fallback_arc_count": sum(1 for k in arc_iters if k < default_iters),
        "total_arc_count": len(encoded_arcs),
        "total_vertices": sum(len(a) for a in encoded_arcs),
    }

    out_path = out_dir / "geometries_overview.json"
    out_path.write_text(json.dumps(out_geom, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()

    return {
        "out_path": str(out_path),
        "size_kb": round(out_path.stat().st_size / 1024.0, 1),
        "sha256": digest,
        "smoothing": out_geom["smoothing"],
        "rollbacks": rollbacks,
    }


def smooth_terrain_barriers(out_dir: Path) -> Dict:
    """同步平滑 terrain_features.json 中的宏观阻隔带多边形，消除方形锯齿。"""
    # 先从 L0 重新导出以保证幂等，再对阻隔带环做 2 轮保合法性 Chaikin 平滑
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import export_terrain_features

    export_terrain_features.export_terrain_features(
        export_terrain_features.DEFAULT_L0_DIR, out_dir
    )
    tf_path = out_dir / "terrain_features.json"
    tf = json.loads(tf_path.read_text(encoding="utf-8"))
    q = tf["quantization"]
    ox, oy, sc = float(q["origin_lon"]), float(q["origin_lat"]), float(q["scale"])

    smoothed_cnt = 0
    for bar in tf.get("barriers", []):
        pts = _decode_arc(bar["exterior"], ox, oy, sc)
        for iters in (2, 1):
            cand = _chaikin_open(pts, iters)
            enc = _encode_arc(cand, ox, oy, sc)
            dec = _decode_arc(enc, ox, oy, sc)
            if len(dec) >= 4 and Polygon(dec).is_valid and Polygon(dec).area > 0:
                bar["exterior"] = enc
                smoothed_cnt += 1
                break

    tf["smoothing"] = {
        "method": "chaikin_2pass_validity_guarded",
        "smoothed_barriers": smoothed_cnt,
        "total_barriers": len(tf.get("barriers", [])),
    }
    tf_path.write_text(json.dumps(tf, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    digest = hashlib.sha256(tf_path.read_bytes()).hexdigest()

    # 更新 manifest.json 哈希
    mf_path = out_dir / "manifest.json"
    mf = json.loads(mf_path.read_text(encoding="utf-8"))
    if "terrain_features" in mf:
        mf["terrain_features"]["sha256"] = digest
        mf["terrain_features"]["size_bytes"] = tf_path.stat().st_size
    mf_path.write_text(json.dumps(mf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "terrain_path": str(tf_path),
        "size_kb": round(tf_path.stat().st_size / 1024.0, 1),
        "sha256": digest,
        "smoothed_barriers": smoothed_cnt,
    }


def main() -> int:
    res_geom = smooth_geometries(DEFAULT_SRC_L2, DEFAULT_OUT_DIR, default_iters=4)
    res_bar = smooth_terrain_barriers(DEFAULT_OUT_DIR)
    mf_path = DEFAULT_OUT_DIR / "manifest.json"
    mf = json.loads(mf_path.read_text(encoding="utf-8"))
    mf["geometries_overview_smoothed"] = {
        "sha256": res_geom["sha256"],
        "size_bytes": (DEFAULT_OUT_DIR / "geometries_overview.json").stat().st_size,
        **res_geom["smoothing"],
    }
    mf_path.write_text(json.dumps(mf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"geometries": res_geom, "terrain": res_bar}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
