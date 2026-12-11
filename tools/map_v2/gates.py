# -*- coding: utf-8 -*-
"""《九州经略》M0.5 Layer 2 导出六道强制自动门禁（G1～G6）。

纯 Python 标准库，完全确定性，零随机。
任何 Layer 2 运行包导出到正式游戏前，必须通过全部六道门禁（退出码 0）。
"""
import argparse
import json
import os
import sqlite3
import sys
from collections import defaultdict, deque

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.map_v2.schema import (  # noqa: E402
    ALLOWED_LICENSES,
    BLOCKED_LICENSES,
    VALID_LAYER2_GRADES,
    sha256_json,
)


def _decode_arc(arc_pts):
    """解码单条量化差分弧段 -> [(x, y), ...]。"""
    if not arc_pts or len(arc_pts) < 2:
        return []
    out = []
    cx, cy = 0, 0
    for dx, dy in arc_pts:
        cx += int(dx)
        cy += int(dy)
        out.append((cx, cy))
    return out


def _directed_arc_key(arc_idx):
    """把有向弧段索引转为 (无向ID, 方向 +1/-1)。按位取反 ~i 表示反向。"""
    if arc_idx >= 0:
        return (arc_idx, 1)
    return (~arc_idx, -1)


def _ring_segments(arc_indices, decoded_arcs):
    """由弧段索引列表还原闭合环的顶点序列；返回 (points, error_msg)。"""
    pts = []
    for idx in arc_indices:
        aid, direction = _directed_arc_key(idx)
        if aid < 0 or aid >= len(decoded_arcs):
            return None, f"弧段索引越界：{idx}"
        seg = decoded_arcs[aid]
        if len(seg) < 2:
            return None, f"弧段 {aid} 顶点数不足 2"
        ordered = seg if direction == 1 else list(reversed(seg))
        if pts:
            if pts[-1] != ordered[0]:
                return None, f"弧段首尾不衔接：前段终点 {pts[-1]} != 弧段 {idx} 起点 {ordered[0]}"
            pts.extend(ordered[1:])
        else:
            pts.extend(ordered)
    if len(pts) < 4 or pts[0] != pts[-1]:
        return None, f"多边形环未闭合或顶点数不足：{len(pts)}"
    return pts, None


def _orient(a, b, c):
    v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    if v > 0:
        return 1
    if v < 0:
        return -1
    return 0


def _on_segment(a, b, p):
    return (
        min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
        and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
    )


def _segments_intersect(a1, a2, b1, b2):
    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and _on_segment(a1, a2, b1):
        return True
    if o2 == 0 and _on_segment(a1, a2, b2):
        return True
    if o3 == 0 and _on_segment(b1, b2, a1):
        return True
    if o4 == 0 and _on_segment(b1, b2, a2):
        return True
    return False


def _ring_has_self_intersection(pts):
    """检查闭合顶点序列 pts（首尾相同）是否存在非相邻线段自交。"""
    n = len(pts) - 1
    segs = [(pts[i], pts[i + 1]) for i in range(n)]
    for i in range(n):
        a1, a2 = segs[i]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            b1, b2 = segs[j]
            if _segments_intersect(a1, a2, b1, b2):
                return True
    return False


def _cancel_boundary_arcs(rings_list):
    """计算一组多边形环列表的有向弧段对称差（内部成对反向共享边精确抵消）。"""
    counts = defaultdict(int)
    for ring in rings_list:
        for idx in ring:
            aid, direction = _directed_arc_key(idx)
            counts[aid] += direction
    return {aid: d for aid, d in counts.items() if d != 0}


def gate_g1_topology_and_nesting(bundle):
    """G1：严格拓扑与嵌套（零缝隙、零重叠、零自交、郡≡∪县、州≡∪郡）。"""
    errors = []
    geom = bundle.get("geometries_overview", {})
    arcs_raw = geom.get("arcs", [])
    decoded_arcs = [_decode_arc(a) for a in arcs_raw]

    # 1. 核对核心郡县带非阻隔原子唯一覆盖（零遗漏、零重叠）
    atoms = bundle.get("atoms", {})
    assignments = bundle.get("atom_assignments", {})
    for atom_id, meta in sorted(atoms.items()):
        if meta.get("zone_band") == "core_commandery" and not meta.get("is_barrier", False):
            if atom_id not in assignments or not assignments[atom_id].get("entity_id"):
                errors.append(f"G1: 核心郡县带非阻隔原子缺失归属：{atom_id}")
    for atom_id in sorted(assignments):
        if atom_id not in atoms:
            errors.append(f"G1: 归属表引用不存在的原子：{atom_id}")

    # 2. 检验县/郡/州共享弧段闭合与自交
    counties = geom.get("counties", {})
    commanderies = geom.get("commanderies", {})
    provinces = geom.get("provinces", {})

    for level_name, group in (("county", counties), ("commandery", commanderies), ("province", provinces)):
        for eid, item in sorted(group.items()):
            rings = item.get("rings", [])
            if not rings:
                errors.append(f"G1: {level_name} {eid} 缺少几何环")
                continue
            for r_idx, ring in enumerate(rings):
                pts, err = _ring_segments(ring, decoded_arcs)
                if err:
                    errors.append(f"G1: {level_name} {eid} 环#{r_idx} 非法：{err}")
                elif _ring_has_self_intersection(pts):
                    errors.append(f"G1: {level_name} {eid} 环#{r_idx} 存在自交")

    # 3. 检验 郡 ≡ 所属县并集（有向弧段内部共享边精确抵消）
    cmd_children = defaultdict(list)
    for cid, item in sorted(counties.items()):
        parent_cmd = item.get("commandery_id")
        if not parent_cmd or parent_cmd not in commanderies:
            errors.append(f"G1: 县 {cid} 的所属郡 {parent_cmd!r} 不存在")
        else:
            cmd_children[parent_cmd].append(cid)

    for cmd_id, cmd_item in sorted(commanderies.items()):
        child_rings = []
        for cid in cmd_children.get(cmd_id, []):
            child_rings.extend(counties[cid].get("rings", []))
        expected_net = _cancel_boundary_arcs(child_rings)
        actual_net = _cancel_boundary_arcs(cmd_item.get("rings", []))
        if expected_net != actual_net:
            errors.append(
                f"G1: 郡 {cmd_id} 边界 != 所属县精确并集（期望净弧段 {sorted(expected_net.items())} != 实际 {sorted(actual_net.items())}）"
            )

    # 4. 检验 州 ≡ 所属郡并集
    prov_children = defaultdict(list)
    for cmd_id, item in sorted(commanderies.items()):
        parent_prov = item.get("province_id")
        if not parent_prov or parent_prov not in provinces:
            errors.append(f"G1: 郡 {cmd_id} 的所属州 {parent_prov!r} 不存在")
        else:
            prov_children[parent_prov].append(cmd_id)

    for prov_id, prov_item in sorted(provinces.items()):
        child_rings = []
        for cmd_id in prov_children.get(prov_id, []):
            child_rings.extend(commanderies[cmd_id].get("rings", []))
        expected_net = _cancel_boundary_arcs(child_rings)
        actual_net = _cancel_boundary_arcs(prov_item.get("rings", []))
        if expected_net != actual_net:
            errors.append(
                f"G1: 州 {prov_id} 边界 != 所属郡精确并集（期望净弧段 {sorted(expected_net.items())} != 实际 {sorted(actual_net.items())}）"
            )

    return errors


def gate_g2_boundaries_and_barriers(bundle):
    """G2：防越界（零侵入自然阻隔带；零未白名单跨海自动扩散）。"""
    errors = []
    atoms = bundle.get("atoms", {})
    assignments = bundle.get("atom_assignments", {})
    edges = bundle.get("atom_edges", [])
    overrides = bundle.get("overrides", {})
    enabled_cross_sea = set(overrides.get("cross_sea_enabled_rules", []))
    whitelist_entities = set(bundle.get("cross_sea_whitelist_entities", []))

    # 1. 严禁任何自然阻隔带原子被划入县域
    for atom_id, asg in sorted(assignments.items()):
        meta = atoms.get(atom_id, {})
        if meta.get("is_barrier", False) and asg.get("entity_id"):
            errors.append(f"G2: 自然阻隔原子 {atom_id} 被非法划入实体 {asg['entity_id']}")

    # 2. 检查跨海连通：同一实体跨越 crosses_sea=True 边时必须命中跨海白名单
    for edge in edges:
        if not edge.get("crosses_sea", False):
            continue
        a, b = edge["atom_a"], edge["atom_b"]
        ea = assignments.get(a, {}).get("entity_id")
        eb = assignments.get(b, {}).get("entity_id")
        if ea and eb and ea == eb:
            rule_id = edge.get("cross_sea_rule_id")
            if not (rule_id in enabled_cross_sea and ea in whitelist_entities):
                errors.append(
                    f"G2: 实体 {ea} 经跨海边 ({a}, {b}) 发生未获白名单授权的跨海扩散"
                )

    return errors


def gate_g3_single_connectivity(bundle):
    """G3：单连通校验（默认每县为单连通面，多部件飞地须在白名单显式登记）。"""
    errors = []
    assignments = bundle.get("atom_assignments", {})
    edges = bundle.get("atom_edges", [])
    overrides = bundle.get("overrides", {})
    allowed_multi = set(overrides.get("allowed_multi_part_entities", []))
    enabled_cross_sea = set(overrides.get("cross_sea_enabled_rules", []))

    entity_atoms = defaultdict(set)
    for atom_id, asg in sorted(assignments.items()):
        eid = asg.get("entity_id")
        if eid:
            entity_atoms[eid].add(atom_id)

    adj = defaultdict(set)
    for edge in edges:
        if edge.get("crosses_sea", False) and edge.get("cross_sea_rule_id") not in enabled_cross_sea:
            continue
        a, b = edge["atom_a"], edge["atom_b"]
        adj[a].add(b)
        adj[b].add(a)

    for eid, atom_set in sorted(entity_atoms.items()):
        visited = set()
        components = 0
        for start in sorted(atom_set):
            if start in visited:
                continue
            components += 1
            q = deque([start])
            visited.add(start)
            while q:
                cur = q.popleft()
                for nxt in adj.get(cur, ()):
                    if nxt in atom_set and nxt not in visited:
                        visited.add(nxt)
                        q.append(nxt)
        if components > 1 and eid not in allowed_multi:
            errors.append(
                f"G3: 实体 {eid} 存在 {components} 个不连通部件，且未在 allowed_multi_part_entities 白名单登记"
            )

    return errors


def gate_g4_owner_override_protection(bundle):
    """G4：人工覆写最高优先级保护（锁定原子 100% 不可被算法覆盖）。"""
    errors = []
    overrides = bundle.get("overrides", {})
    locked = overrides.get("owner_locked_atoms", {})
    assignments = bundle.get("atom_assignments", {})

    for atom_id, spec in sorted(locked.items()):
        expected_eid = spec.get("entity_id") if isinstance(spec, dict) else spec
        expected_grade = spec.get("grade") if isinstance(spec, dict) else None
        actual = assignments.get(atom_id)
        if not actual:
            errors.append(f"G4: 负责人锁定原子 {atom_id} 在最终归属中丢失")
            continue
        if actual.get("entity_id") != expected_eid:
            errors.append(
                f"G4: 负责人锁定原子 {atom_id} 被篡改（期望 {expected_eid}，实际 {actual.get('entity_id')}）"
            )
        if expected_grade and actual.get("evidence_grade") != expected_grade:
            errors.append(
                f"G4: 负责人锁定原子 {atom_id} 证据等级被改写（期望 {expected_grade}，实际 {actual.get('evidence_grade')}）"
            )

    return errors


def gate_g5_determinism_and_provenance(bundle, reference_digest=None):
    """G5：确定性与可复现溯源（完整 SHA-256 链 + 全量 A/B/C/D 证据等级挂签 + 可选双跑比对）。"""
    errors = []
    manifest = bundle.get("manifest", {})

    required_hashes = ("layer0_sha256", "layer1_sha256", "overrides_sha256", "solver_version")
    for key in required_hashes:
        val = manifest.get(key)
        if not val or not str(val).strip():
            errors.append(f"G5: manifest 缺少必要溯源字段：{key}")

    # 校验所有县与原子归属都带合法 A/B/C/D 证据等级
    for atom_id, asg in sorted(bundle.get("atom_assignments", {}).items()):
        grade = asg.get("evidence_grade")
        if grade not in VALID_LAYER2_GRADES:
            errors.append(f"G5: 原子 {atom_id} 证据等级非法：{grade!r}（须为 A/B/C/D）")

    counties = bundle.get("geometries_overview", {}).get("counties", {})
    for cid, item in sorted(counties.items()):
        grade = item.get("evidence_grade")
        if grade not in VALID_LAYER2_GRADES:
            errors.append(f"G5: 县 {cid} 缺少合法证据等级：{grade!r}（须为 A/B/C/D）")

    # 双跑确定性比对（若提供了上一次运行的确定性摘要）
    payload_for_hash = {
        "geometries_overview": bundle.get("geometries_overview", {}),
        "atom_assignments": bundle.get("atom_assignments", {}),
        "graph_logistics": bundle.get("graph_logistics", {}),
    }
    current_digest = sha256_json(payload_for_hash)
    if reference_digest is not None and current_digest != reference_digest:
        errors.append(
            f"G5: 同输入双次运行导出哈希不一致（基准 {reference_digest} != 当前 {current_digest}）"
        )

    return errors


def gate_g6_license_firewall(bundle, layer1_db_path=None):
    """G6：商用许可白名单防火墙（只放行五类白名单，拦截 LGPL/ODbL/NC/CHGIS/受控源及 quarantine 锚点）。"""
    errors = []
    manifest = bundle.get("manifest", {})
    licenses = manifest.get("licenses", [])
    if not licenses:
        errors.append("G6: manifest.licenses 为空，无法证明商用许可合规")

    for entry in licenses:
        name = entry.get("name", "<unnamed>")
        lic = entry.get("license_class")
        if lic in BLOCKED_LICENSES or lic not in ALLOWED_LICENSES:
            errors.append(f"G6: 资产 {name} 命中禁用或非白名单许可：{lic!r}")
        # 若为需署名许可，强制检查 attribution_file / attribution_text
        if lic in ("CC_BY_4_0", "Copernicus_Open") and not (
            entry.get("attribution") or entry.get("attribution_file")
        ):
            errors.append(f"G6: 资产 {name}（{lic}）缺少署名/修改声明字段")

    # 检查是否混入被隔离的 Layer 1 定位点或受限源
    used_locators = set(bundle.get("used_locator_ids", []))
    used_sources = set(bundle.get("used_source_ids", []))
    if layer1_db_path and os.path.isfile(layer1_db_path):
        con = sqlite3.connect(f"file:{os.path.abspath(layer1_db_path)}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        if used_locators:
            placeholders = ",".join("?" for _ in used_locators)
            for r in con.execute(
                f"SELECT locator_id, clean_room_status FROM locators WHERE locator_id IN ({placeholders})",
                sorted(used_locators),
            ).fetchall():
                if r["clean_room_status"] == "quarantine":
                    errors.append(f"G6: Layer 2 使用了被净室隔离的地望锚点：{r['locator_id']}")
        if used_sources:
            placeholders = ",".join("?" for _ in used_sources)
            for r in con.execute(
                f"SELECT source_id, license_class, clean_room_ok FROM sources WHERE source_id IN ({placeholders})",
                sorted(used_sources),
            ).fetchall():
                if r["clean_room_ok"] != 1 or r["license_class"] not in ALLOWED_LICENSES:
                    errors.append(
                        f"G6: Layer 2 引用了非白名单来源：{r['source_id']}（{r['license_class']}）"
                    )
        con.close()

    return errors


def run_all_gates(bundle, layer1_db_path=None, reference_digest=None):
    """依次运行 G1～G6 六道门禁，返回结构化总结果。"""
    results = {
        "G1_topology_and_nesting": gate_g1_topology_and_nesting(bundle),
        "G2_boundaries_and_barriers": gate_g2_boundaries_and_barriers(bundle),
        "G3_single_connectivity": gate_g3_single_connectivity(bundle),
        "G4_owner_override_protection": gate_g4_owner_override_protection(bundle),
        "G5_determinism_and_provenance": gate_g5_determinism_and_provenance(
            bundle, reference_digest=reference_digest
        ),
        "G6_license_firewall": gate_g6_license_firewall(
            bundle, layer1_db_path=layer1_db_path
        ),
    }
    total_errors = sum(len(v) for v in results.values())
    return {
        "passed": total_errors == 0,
        "total_errors": total_errors,
        "gates": results,
    }


def load_bundle_from_dir(bundle_dir):
    """从目录读取标准 Layer 2 运行包 JSON 文件。"""
    def _read(name, required=True):
        path = os.path.join(bundle_dir, name)
        if not os.path.isfile(path):
            if required:
                raise FileNotFoundError(f"运行包缺少必要文件：{path}")
            return {}
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    bundle = {
        "manifest": _read("manifest.json", required=True),
        "geometries_overview": _read("geometries_overview.json", required=True),
        "graph_logistics": _read("graph_logistics.json", required=False),
        "atoms": _read("atoms_index.json", required=False),
        "atom_assignments": _read("atom_assignments.json", required=False),
        "atom_edges": _read("atom_edges.json", required=False) or [],
        "overrides": _read("overrides_snapshot.json", required=False),
    }
    return bundle


def main(argv=None):
    parser = argparse.ArgumentParser(description="《九州经略》M0.5 Layer 2 导出六道自动门禁（G1～G6）")
    parser.add_argument("--bundle-dir", required=True, help="Layer 2 导出包目录")
    parser.add_argument("--layer1-db", default=None, help="可选：Layer 1 history_core.sqlite 路径用于深度净室复查")
    args = parser.parse_args(argv)

    bundle = load_bundle_from_dir(args.bundle_dir)
    report = run_all_gates(bundle, layer1_db_path=args.layer1_db)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
