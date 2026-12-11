# -*- coding: utf-8 -*-
"""《九州经略》M0.5-C 纯标准库共享弧段拓扑引擎（Arc-indexed Topology Exporter）。

将严格共边空间原子多边形及其 县 -> 郡 -> 州 归属，转化为：
1. 全局无重复、整数定量化差分编码的有向共享弧段数组 `arcs`；
2. 县、郡、州三级的闭合简单环索引列表（正数正向，按位取反 `~i` 反向）；
3. 物理保证：
   - 零缝隙、零重叠、零自交（含棋盘角碰顶点右转拆环）；
   - 郡边界弧段集 ≡ 所属县弧段对称差；
   - 州边界弧段集 ≡ 所属郡弧段对称差；
   - 100% 确定性、零随机、纯 Python 标准库。
"""
import math
from collections import defaultdict


QUANT_SCALE = 100000  # 1e-5 度 ≈ 1.1 米精度，确保整数定量化无退化


def _quantize_pt(lon, lat, origin_lon, origin_lat, scale=QUANT_SCALE):
    return (
        int(round((float(lon) - origin_lon) * scale)),
        int(round((float(lat) - origin_lat) * scale)),
    )


def _encode_arc_delta(pts):
    """将绝对整数坐标点列 [(x0,y0), (x1,y1), ...] 编码为差分序列 [[x0,y0], [dx1,dy1], ...]。"""
    out = [[pts[0][0], pts[0][1]]]
    for i in range(1, len(pts)):
        out.append([pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]])
    return out


def _directed_edge_angle(u, v):
    """计算向量 u -> v 的极角（弧度），用于多出边顶点确定性右转拆环。"""
    return math.atan2(v[1] - u[1], v[0] - u[0])


def _trace_simple_rings(directed_edges):
    """将一组互不抵消的有向基础边集合 {(u, v), ...} 拆分为若干严格不自交的简单闭合环。

    算法要点：
    1. 度数 >= 4（棋盘格角碰顶点）时按最小逆时针转角（保持顺时针面在右侧）择边，避免交叉穿过；
    2. 追踪过程中一旦再次回到当前栈内已访问顶点（形成闭合子环），立即剥离为独立简单环，
       从数学上杜绝任何顶点在单条环中出现两次（彻底消灭 8 字形自交）。
    """
    remaining = set(directed_edges)
    out_adj = defaultdict(list)
    for u, v in sorted(remaining):
        out_adj[u].append(v)

    rings = []
    while remaining:
        start_edge = min(remaining)
        path_edges = []
        vertex_pos = {}  # vertex -> 在 path_edges 中以此顶点为起点的位置索引
        u, v = start_edge

        while True:
            remaining.remove((u, v))
            vertex_pos[u] = len(path_edges)
            path_edges.append((u, v))
            cur = v

            # 一旦回到当前路径上的任意已有顶点，立即剥离出一条严格简单的闭合子环！
            if cur in vertex_pos:
                cut = vertex_pos[cur]
                sub_ring = path_edges[cut:]
                rings.append(sub_ring)
                path_edges = path_edges[:cut]
                # 重建前缀顶点索引
                vertex_pos = {e[0]: i for i, e in enumerate(path_edges)}
                # 若当前顶点 cur 仍有未用出边且前缀非空，继续追踪；否则结束本轮
                candidates = [nxt for nxt in out_adj[cur] if (cur, nxt) in remaining]
                if not path_edges and not candidates:
                    break
                if not candidates:
                    # 理论上欧拉图每顶点入度==出度，不会走到死胡同；保底退出
                    break
                prev_u = path_edges[-1][0] if path_edges else sub_ring[-1][0]
            else:
                candidates = [nxt for nxt in out_adj[cur] if (cur, nxt) in remaining]
                if not candidates:
                    raise RuntimeError(f"拓扑环未闭合：顶点 {cur} 无可用出边")
                prev_u = u

            if len(candidates) == 1:
                nxt = candidates[0]
            else:
                in_angle = _directed_edge_angle(cur, prev_u)

                def _turn_key(cand):
                    ang = _directed_edge_angle(cur, cand)
                    delta = (ang - in_angle) % (2.0 * math.pi)
                    if delta < 1e-12:
                        delta = 2.0 * math.pi
                    return (delta, cand)

                nxt = min(candidates, key=_turn_key)
            u, v = cur, nxt

    return rings


def _build_global_arcs_and_rings(entity_boundary_edges):
    """从各实体的有向边界边集合中切分全局唯一共享弧段，并将每条实体环映射为弧段索引。

    参数:
        entity_boundary_edges: dict[entity_id, set[(u, v)]]
    返回:
        arcs_pts: list[list[(qx, qy)]]（每条弧段按规范方向存绝对整数顶点）
        entity_rings_arc_idx: dict[entity_id, list[list[int]]]
    """
    # 1. 为每条无向基础边记录其两侧（正向/反向）所属的实体集合签名，确保弧段边界在任何归属变化处切开
    undirected_labels = defaultdict(lambda: [set(), set()])  # [forward_entities, reverse_entities]
    for eid, edges in sorted(entity_boundary_edges.items()):
        for u, v in edges:
            if u < v:
                undirected_labels[(u, v)][0].add(eid)
            else:
                undirected_labels[(v, u)][1].add(eid)

    edge_sig = {}
    vertex_incident = defaultdict(list)
    for (u, v), (fwd, rev) in sorted(undirected_labels.items()):
        sig = (tuple(sorted(fwd)), tuple(sorted(rev)))
        edge_sig[(u, v)] = sig
        vertex_incident[u].append((u, v))
        vertex_incident[v].append((u, v))

    # 2. 判定切分节点（junction）：入射边数 != 2，或入射两边的实体归属签名不同
    junctions = set()
    for pt, inc in vertex_incident.items():
        if len(inc) != 2:
            junctions.add(pt)
        else:
            e0, e1 = inc[0], inc[1]
            # 对齐方向后再比签名：令两段沿 pt 首尾相接
            a0 = e0[0] if e0[1] == pt else e0[1]
            b1 = e1[1] if e1[0] == pt else e1[0]
            s0 = edge_sig[e0] if e0 == (a0, pt) else (edge_sig[e0][1], edge_sig[e0][0])
            s1 = edge_sig[e1] if e1 == (pt, b1) else (edge_sig[e1][1], edge_sig[e1][0])
            if s0 != s1:
                junctions.add(pt)

    # 3. 沿非 junction 链合并连续基础边成全局唯一无向弧段
    visited_u_edges = set()
    arcs_pts = []
    directed_step_to_arc = {}  # (u, v) -> (arc_id, direction +1/-1, step_order_in_arc)

    def _register_arc(pt_chain):
        # 规范方向：首点 < 末点（闭合孤立环则按次点序固定）
        if pt_chain[0] > pt_chain[-1] or (
            pt_chain[0] == pt_chain[-1] and len(pt_chain) > 2 and pt_chain[1] > pt_chain[-2]
        ):
            pt_chain = list(reversed(pt_chain))
        aid = len(arcs_pts)
        arcs_pts.append(pt_chain)
        for i in range(len(pt_chain) - 1):
            p, q = pt_chain[i], pt_chain[i + 1]
            directed_step_to_arc[(p, q)] = (aid, 1, i)
            directed_step_to_arc[(q, p)] = (aid, -1, len(pt_chain) - 2 - i)

    # 3a. 先从所有 junction 出发追踪开放弧段
    for jpt in sorted(junctions):
        for u_edge in sorted(vertex_incident[jpt]):
            if u_edge in visited_u_edges:
                continue
            nxt = u_edge[1] if u_edge[0] == jpt else u_edge[0]
            chain = [jpt, nxt]
            visited_u_edges.add(u_edge)
            cur = nxt
            while cur not in junctions:
                next_edges = [e for e in vertex_incident[cur] if e not in visited_u_edges]
                if not next_edges:
                    break
                ne = next_edges[0]
                visited_u_edges.add(ne)
                cur = ne[1] if ne[0] == cur else ne[0]
                chain.append(cur)
            _register_arc(chain)

    # 3b. 再处理纯孤立闭合环（整条环上无任何 junction）
    for u_edge in sorted(edge_sig.keys()):
        if u_edge in visited_u_edges:
            continue
        start, cur = u_edge[0], u_edge[1]
        chain = [start, cur]
        visited_u_edges.add(u_edge)
        while cur != start:
            next_edges = [e for e in vertex_incident[cur] if e not in visited_u_edges]
            if not next_edges:
                break
            ne = next_edges[0]
            visited_u_edges.add(ne)
            cur = ne[1] if ne[0] == cur else ne[0]
            chain.append(cur)
        _register_arc(chain)

    # 4. 把每个实体的基础边集合追踪为简单环，并压缩为弧段索引序列
    entity_rings_arc_idx = {}
    for eid, edges in sorted(entity_boundary_edges.items()):
        step_rings = _trace_simple_rings(edges)
        arc_rings = []
        for s_ring in step_rings:
            # 旋转环起点到弧段首步（step_order == 0），避免同一弧段被拆成首尾两截
            rot = 0
            for idx, step in enumerate(s_ring):
                if directed_step_to_arc[step][2] == 0:
                    rot = idx
                    break
            ordered_steps = s_ring[rot:] + s_ring[:rot]
            ring_arcs = []
            prev_token = None
            for step in ordered_steps:
                aid, direction, _ = directed_step_to_arc[step]
                token = aid if direction == 1 else ~aid
                if token != prev_token:
                    ring_arcs.append(token)
                    prev_token = token
            arc_rings.append(ring_arcs)
        entity_rings_arc_idx[eid] = arc_rings

    return arcs_pts, entity_rings_arc_idx


def export_arc_topology(atom_polygons_crs84, atom_assignments, county_meta, commandery_meta, province_meta):
    """由原子外环坐标与 县->郡->州 映射导出完整共享弧段 geometries_overview 字典。

    参数:
        atom_polygons_crs84: dict[atom_id, list[(lon, lat)]]（每个原子的顺时针闭合外环，首尾相同）
        atom_assignments: dict[atom_id, {"entity_id": cid, "evidence_grade": "A"|"B"|"C"|"D", ...}]
        county_meta: dict[cid, {"name": ..., "commandery_id": ..., "evidence_grade": ...}]
        commandery_meta: dict[cmd_id, {"name": ..., "province_id": ...}]
        province_meta: dict[prov_id, {"name": ...}]
    """
    all_lons = [pt[0] for pts in atom_polygons_crs84.values() for pt in pts]
    all_lats = [pt[1] for pts in atom_polygons_crs84.values() for pt in pts]
    origin_lon = math.floor(min(all_lons))
    origin_lat = math.floor(min(all_lats))

    # 1. 为每个原子生成量化后顺时针有向基础边列表
    atom_dir_edges = {}
    for aid, pts in sorted(atom_polygons_crs84.items()):
        qpts = [_quantize_pt(x, y, origin_lon, origin_lat) for x, y in pts]
        # 计算有向面积（屏幕/经纬系：lon向右、lat向上，顺时针面积 < 0）
        signed_area2 = 0
        for i in range(len(qpts) - 1):
            signed_area2 += qpts[i][0] * qpts[i + 1][1] - qpts[i + 1][0] * qpts[i][1]
        if signed_area2 > 0:
            qpts = list(reversed(qpts))
        edges = []
        for i in range(len(qpts) - 1):
            if qpts[i] != qpts[i + 1]:
                edges.append((qpts[i], qpts[i + 1]))
        atom_dir_edges[aid] = edges

    def _union_edges_from_atom_ids(aids):
        edge_set = set()
        for aid in aids:
            for u, v in atom_dir_edges[aid]:
                if (v, u) in edge_set:
                    edge_set.remove((v, u))
                else:
                    edge_set.add((u, v))
        return edge_set

    # 2. 按县、郡、州三层聚合原子并精确抵消内部共享边
    county_atoms = defaultdict(list)
    cmd_atoms = defaultdict(list)
    prov_atoms = defaultdict(list)

    for aid, asg in sorted(atom_assignments.items()):
        cid = asg.get("entity_id")
        if not cid:
            continue
        county_atoms[cid].append(aid)
        cmd_id = county_meta[cid]["commandery_id"]
        cmd_atoms[cmd_id].append(aid)
        prov_id = commandery_meta[cmd_id]["province_id"]
        prov_atoms[prov_id].append(aid)

    # 所有县、郡、州的边界边全部放进同一个切分器，天然共享全局同一套 arcs 数组！
    combined_edges = {}
    for cid, aids in sorted(county_atoms.items()):
        combined_edges[f"county:{cid}"] = _union_edges_from_atom_ids(aids)
    for cmd_id, aids in sorted(cmd_atoms.items()):
        combined_edges[f"cmd:{cmd_id}"] = _union_edges_from_atom_ids(aids)
    for prov_id, aids in sorted(prov_atoms.items()):
        combined_edges[f"prov:{prov_id}"] = _union_edges_from_atom_ids(aids)

    arcs_pts, ring_map = _build_global_arcs_and_rings(combined_edges)
    arcs_delta = [_encode_arc_delta(pts) for pts in arcs_pts]

    counties_out = {}
    for cid in sorted(county_atoms.keys()):
        cm = county_meta[cid]
        counties_out[cid] = {
            "name": cm["name"],
            "commandery_id": cm["commandery_id"],
            "evidence_grade": cm["evidence_grade"],
            "atom_count": len(county_atoms[cid]),
            "rings": ring_map[f"county:{cid}"],
        }

    commanderies_out = {}
    for cmd_id in sorted(cmd_atoms.keys()):
        cm = commandery_meta[cmd_id]
        commanderies_out[cmd_id] = {
            "name": cm["name"],
            "province_id": cm["province_id"],
            "atom_count": len(cmd_atoms[cmd_id]),
            "rings": ring_map[f"cmd:{cmd_id}"],
        }

    provinces_out = {}
    for prov_id in sorted(prov_atoms.keys()):
        pm = province_meta[prov_id]
        provinces_out[prov_id] = {
            "name": pm["name"],
            "atom_count": len(prov_atoms[prov_id]),
            "rings": ring_map[f"prov:{prov_id}"],
        }

    return {
        "quantization": {
            "origin_lon": origin_lon,
            "origin_lat": origin_lat,
            "scale": QUANT_SCALE,
        },
        "arcs": arcs_delta,
        "counties": counties_out,
        "commanderies": commanderies_out,
        "provinces": provinces_out,
    }
