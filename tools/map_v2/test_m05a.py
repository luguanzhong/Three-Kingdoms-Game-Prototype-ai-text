# -*- coding: utf-8 -*-
"""《九州经略》M0.5-A 自动化单元测试：Schema、净室迁移与 G1～G6 门禁（含反向自检）。"""
import ast
import os
import py_compile
import sqlite3
import tempfile
import unittest

from tools.map_v2.gates import (
    gate_g1_topology_and_nesting,
    gate_g2_boundaries_and_barriers,
    gate_g3_single_connectivity,
    gate_g4_owner_override_protection,
    gate_g5_determinism_and_provenance,
    gate_g6_license_firewall,
    run_all_gates,
)
from tools.map_v2.migrate_p6r1 import migrate_p6r1_to_layer1
from tools.map_v2.schema import (
    classify_source_license,
    init_layer1_db,
    sha256_json,
)


def _make_valid_bundle():
    """构造一个 2 县 → 1 郡 → 1 州 + 1 自然阻隔原子 + 1 跨海原子的合规微缩运行包。

    几何布局（整数格网，2 个相邻正方形共享中竖边 arc 1）：
      (0,0)──arc0──(10,0)──arc2──(20,0)
        │             │             │
      arc4          arc1          arc3
        │             │             │
      (0,10)─arc5──(10,10)─arc6──(20,10)

    县 c1（左方格，顺时针）：arc0 (0,0->10,0), arc1 (10,0->10,10), ~arc5 (10,10->0,10), ~arc4 (0,10->0,0)
    县 c2（右方格，顺时针）：arc2 (10,0->20,0), arc3 (20,0->20,10), ~arc6 (20,10->10,10), ~arc1 (10,10->10,0)
    郡 cmd1（合并外环）：arc0, arc2, arc3, ~arc6, ~arc5, ~arc4 （arc1 与 ~arc1 精确抵消）
    州 prov1（同郡外环）：同 cmd1
    """
    arcs = [
        [[0, 0], [10, 0]],      # 0: (0,0) -> (10,0)
        [[10, 0], [0, 10]],     # 1: (10,0) -> (10,10)  共享内边
        [[10, 0], [10, 0]],     # 2: (10,0) -> (20,0)
        [[20, 0], [0, 10]],     # 3: (20,0) -> (20,10)
        [[0, 0], [0, 10]],      # 4: (0,0) -> (0,10)
        [[0, 10], [10, 0]],     # 5: (0,10) -> (10,10)
        [[10, 10], [10, 0]],    # 6: (10,10) -> (20,10)
    ]
    return {
        "manifest": {
            "schema_version": "layer2_runtime_bundle/1.0",
            "scenario_id": "208-09",
            "layer0_sha256": "a" * 64,
            "layer1_sha256": "b" * 64,
            "overrides_sha256": "c" * 64,
            "solver_version": "m05-test/1.0",
            "licenses": [
                {"name": "Natural Earth 1:10M", "license_class": "Public_Domain"},
                {
                    "name": "Copernicus DEM GLO-30",
                    "license_class": "Copernicus_Open",
                    "attribution": "Copernicus DEM GLO-30 (ESA/Copernicus), modified for terrain relief",
                },
                {
                    "name": "ESA WorldCover 2021 v200",
                    "license_class": "CC_BY_4_0",
                    "attribution": "ESA WorldCover 2021 v200 (CC BY 4.0), modified for water mask",
                },
            ],
        },
        "atoms": {
            "a1": {"zone_band": "core_commandery", "is_barrier": False},
            "a2": {"zone_band": "core_commandery", "is_barrier": False},
            "a3": {"zone_band": "core_commandery", "is_barrier": False},
            "a_bar": {"zone_band": "core_commandery", "is_barrier": True},
            "a_sea": {"zone_band": "frontier_interaction", "is_barrier": False},
        },
        "atom_assignments": {
            "a1": {"entity_id": "c1", "evidence_grade": "A"},
            "a2": {"entity_id": "c1", "evidence_grade": "B"},
            "a3": {"entity_id": "c2", "evidence_grade": "C"},
        },
        "atom_edges": [
            {"atom_a": "a1", "atom_b": "a2", "crosses_sea": False},
            {"atom_a": "a2", "atom_b": "a3", "crosses_sea": False},
            {"atom_a": "a3", "atom_b": "a_sea", "crosses_sea": True, "cross_sea_rule_id": "CSW-002"},
        ],
        "cross_sea_whitelist_entities": [],
        "overrides": {
            "owner_locked_atoms": {"a1": {"entity_id": "c1", "grade": "A"}},
            "allowed_multi_part_entities": [],
            "cross_sea_enabled_rules": [],
        },
        "geometries_overview": {
            "arcs": arcs,
            "counties": {
                "c1": {"commandery_id": "cmd1", "evidence_grade": "A", "rings": [[0, 1, ~5, ~4]]},
                "c2": {"commandery_id": "cmd1", "evidence_grade": "C", "rings": [[2, 3, ~6, ~1]]},
            },
            "commanderies": {
                "cmd1": {"province_id": "prov1", "rings": [[0, 2, 3, ~6, ~5, ~4]]},
            },
            "provinces": {
                "prov1": {"rings": [[0, 2, 3, ~6, ~5, ~4]]},
            },
        },
        "graph_logistics": {"edges": [{"from": "c1", "to": "c2", "cost": 12.5}]},
    }


class TestSchemaAndLicenseClassifier(unittest.TestCase):
    def test_init_layer1_creates_all_11_tables(self):
        with tempfile.TemporaryDirectory() as td:
            db = os.path.join(td, "history_core.sqlite")
            con = init_layer1_db(db)
            tables = {
                r[0]
                for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            con.close()
            expected = {
                "sources", "entities", "name_versions", "affiliations",
                "locators", "claims", "claim_sources", "transport_corridors",
                "disputes_and_issues", "cross_sea_whitelist", "etl_metadata",
            }
            self.assertTrue(expected.issubset(tables))

    def test_license_classifier_blocks_forbidden_and_allows_public(self):
        self.assertEqual(
            classify_source_license("原典", "《后汉书·郡国志》", "https://zh.wikisource.org/wiki/後漢書/卷113", "")[0:2],
            ("Public_Domain", 1),
        )
        self.assertEqual(
            classify_source_license("现代底板", "Natural Earth 5.1.1", "", "原始 NE 项目页标公有领域")[0:2],
            ("Public_Domain", 1),
        )
        self.assertEqual(
            classify_source_license("外部库", "CHGIS V6", "https://chgis.fas.harvard.edu", "")[0:2],
            ("CHGIS", 0),
        )
        self.assertEqual(
            classify_source_license("官方图", "标准地图 GS(2024)4399", "", "本机受控")[0:2],
            ("Official_Controlled", 0),
        )
        self.assertEqual(
            classify_source_license("底板", "GSHHG 2.3.7", "", "GNU LGPL")[0:2],
            ("LGPL", 0),
        )
        self.assertEqual(
            classify_source_license("水系", "HydroRIVERS v10", "", "HydroSHEDS")[0:2],
            ("HydroSHEDS", 0),
        )
        self.assertEqual(
            classify_source_license("现代自然地理", "M0.2-P3 自然地理查询与覆盖", "", "研究候选，继承各输入许可限制")[0:2],
            ("Inherited_Mixed_Legacy", 0),
        )
        self.assertEqual(
            classify_source_license("现代地名辅助", "某条", "", "现代参照、CC BY-SA 页面")[0:2],
            ("CC_BY_SA", 0),
        )


class TestMigrationCleanRoom(unittest.TestCase):
    def test_synthetic_migration_isolates_chgis_locator_and_is_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            src_db = os.path.join(td, "src_r1.sqlite")
            con = sqlite3.connect(src_db)
            con.executescript(
                """
                CREATE TABLE source (id TEXT, evidence_type TEXT, citation TEXT, locator TEXT, use_condition TEXT);
                CREATE TABLE entity (id TEXT, level INTEGER, kind TEXT, origin_key TEXT, review TEXT);
                CREATE TABLE name_version (entity TEXT, period TEXT, source TEXT, display TEXT, traditional TEXT, valid_from TEXT, valid_to TEXT, certainty TEXT);
                CREATE TABLE seat (entity TEXT, period TEXT, candidate TEXT, longitude REAL, latitude REAL, estimated_radius_km REAL, modern_place TEXT, status TEXT, valid_from TEXT, valid_to TEXT, migration_note TEXT);
                CREATE TABLE seat_source (entity TEXT, period TEXT, candidate TEXT, source TEXT);
                INSERT INTO source VALUES ('S_OK', '古籍', '《后汉书·郡国志》', 'https://zh.wikisource.org/wiki/後漢書/卷113', '公有领域');
                INSERT INTO source VALUES ('S_BAD', '外部数据库', 'CHGIS V6 点位', 'https://chgis.fas.harvard.edu', 'CC BY-NC-SA');
                INSERT INTO entity VALUES ('e1', 3, '縣級', 'nanzheng', 'ok');
                INSERT INTO entity VALUES ('e2', 3, '縣級', 'badcounty', 'ok');
                INSERT INTO name_version VALUES ('e1', '208', 'S_OK', '南郑', '南鄭', NULL, NULL, 'high');
                INSERT INTO name_version VALUES ('e2', '208', 'S_BAD', '某县', '某縣', NULL, NULL, 'low');
                INSERT INTO seat VALUES ('e1', '208', '南郑治', 107.03, 33.07, 8.0, '汉台老城', 'ok', NULL, NULL, '');
                INSERT INTO seat VALUES ('e2', '208', '某县治', 110.00, 32.00, 8.0, '某地', 'ok', NULL, NULL, '');
                INSERT INTO seat_source VALUES ('e1', '208', '南郑治', 'S_OK');
                INSERT INTO seat_source VALUES ('e2', '208', '某县治', 'S_BAD');
                """
            )
            con.commit()
            con.close()

            out1 = os.path.join(td, "out1")
            out2 = os.path.join(td, "out2")
            s1 = migrate_p6r1_to_layer1(src_db, out1, build_timestamp="2026-12-12T00:00:00Z")
            s2 = migrate_p6r1_to_layer1(src_db, out2, build_timestamp="2026-12-12T00:00:00Z")

            self.assertEqual(len(s1["blocked_sources"]), 1)
            self.assertEqual(s1["blocked_sources"][0]["source_id"], "S_BAD")
            self.assertEqual(len(s1["quarantined_locators"]), 1)
            self.assertEqual(s1["quarantined_locators"][0]["entity_id"], "e2")
            self.assertEqual(s1["locator_clean_room_breakdown"].get("clean"), 1)
            self.assertEqual(s1["locator_clean_room_breakdown"].get("quarantine"), 1)

            # 确定性验证：固定时间戳下两次产出的体检统计 JSON（剔除路径差异）一致
            for d in (s1, s2):
                d.pop("target_db")
                d.pop("target_sha256")
            self.assertEqual(s1, s2)


class TestSixAutomatedGates(unittest.TestCase):
    def test_valid_bundle_passes_all_six_gates(self):
        bundle = _make_valid_bundle()
        ref = sha256_json({
            "geometries_overview": bundle["geometries_overview"],
            "atom_assignments": bundle["atom_assignments"],
            "graph_logistics": bundle["graph_logistics"],
        })
        res = run_all_gates(bundle, reference_digest=ref)
        self.assertTrue(res["passed"], f"合法运行包应全绿，实际错误：{res}")

    def test_g1_blocks_missing_atom_nesting_mismatch_and_self_intersection(self):
        # 缺失核心原子归属
        b1 = _make_valid_bundle()
        del b1["atom_assignments"]["a3"]
        self.assertTrue(gate_g1_topology_and_nesting(b1))

        # 郡边界 != 所属县并集（篡改郡环）
        b2 = _make_valid_bundle()
        b2["geometries_overview"]["commanderies"]["cmd1"]["rings"] = [[0, 1, ~5, ~4]]
        self.assertTrue(gate_g1_topology_and_nesting(b2))

        # 自交多边形（蝴蝶结 8 字形）
        b3 = _make_valid_bundle()
        b3["geometries_overview"]["arcs"].append([[0, 0], [10, 10], [0, -10], [-10, 10], [0, -10]])
        bad_arc = len(b3["geometries_overview"]["arcs"]) - 1
        b3["geometries_overview"]["counties"]["c1"]["rings"] = [[bad_arc]]
        self.assertTrue(gate_g1_topology_and_nesting(b3))

    def test_g2_blocks_barrier_intrusion_and_unauthorized_cross_sea(self):
        # 侵入自然阻隔带
        b1 = _make_valid_bundle()
        b1["atom_assignments"]["a_bar"] = {"entity_id": "c1", "evidence_grade": "C"}
        self.assertTrue(gate_g2_boundaries_and_barriers(b1))

        # 未获白名单授权的跨海扩散
        b2 = _make_valid_bundle()
        b2["atom_assignments"]["a_sea"] = {"entity_id": "c2", "evidence_grade": "C"}
        self.assertTrue(gate_g2_boundaries_and_barriers(b2))

        # 白名单显式授权后允许通过 G2
        b2["overrides"]["cross_sea_enabled_rules"] = ["CSW-002"]
        b2["cross_sea_whitelist_entities"] = ["c2"]
        self.assertEqual(gate_g2_boundaries_and_barriers(b2), [])

    def test_g3_blocks_unlisted_multi_part_exclave(self):
        b = _make_valid_bundle()
        b["atoms"]["a4"] = {"zone_band": "core_commandery", "is_barrier": False}
        b["atom_assignments"]["a4"] = {"entity_id": "c1", "evidence_grade": "C"}
        # a4 未与 a1/a2 相连 → 应被 G3 拦截
        self.assertTrue(gate_g3_single_connectivity(b))
        # 加入飞地白名单后放行
        b["overrides"]["allowed_multi_part_entities"] = ["c1"]
        self.assertEqual(gate_g3_single_connectivity(b), [])

    def test_g4_blocks_overwriting_owner_locked_atom(self):
        b = _make_valid_bundle()
        b["atom_assignments"]["a1"]["entity_id"] = "c2"
        self.assertTrue(gate_g4_owner_override_protection(b))

    def test_g5_blocks_missing_hash_invalid_grade_and_nondeterminism(self):
        b1 = _make_valid_bundle()
        del b1["manifest"]["layer0_sha256"]
        self.assertTrue(gate_g5_determinism_and_provenance(b1))

        b2 = _make_valid_bundle()
        b2["atom_assignments"]["a3"]["evidence_grade"] = "Z"
        self.assertTrue(gate_g5_determinism_and_provenance(b2))

        b3 = _make_valid_bundle()
        self.assertTrue(gate_g5_determinism_and_provenance(b3, reference_digest="0" * 64))

    def test_g6_blocks_lgpl_chgis_missing_attribution_and_quarantined_locator(self):
        for bad_lic in ("LGPL", "ODbL", "CHGIS", "HydroSHEDS", "Official_Controlled"):
            b = _make_valid_bundle()
            b["manifest"]["licenses"].append({"name": "bad", "license_class": bad_lic})
            self.assertTrue(gate_g6_license_firewall(b), f"未拦截禁用许可：{bad_lic}")

        # CC BY 4.0 缺少署名声明也应拦截
        b_attr = _make_valid_bundle()
        b_attr["manifest"]["licenses"].append({"name": "no-attr", "license_class": "CC_BY_4_0"})
        self.assertTrue(gate_g6_license_firewall(b_attr))

        # 引用 Layer 1 中被隔离的 quarantine 锚点应被拦截
        with tempfile.TemporaryDirectory() as td:
            l1 = os.path.join(td, "history_core.sqlite")
            con = init_layer1_db(l1)
            con.execute("INSERT INTO entities (entity_id, level) VALUES ('c1', 'county')")
            con.execute(
                """INSERT INTO locators
                   (locator_id, entity_id, lon, lat, precision, origin_type, clean_room_status, is_primary)
                   VALUES ('loc-bad', 'c1', 107.0, 33.0, 'approx', 'chgis', 'quarantine', 1)"""
            )
            con.commit()
            con.close()

            b_loc = _make_valid_bundle()
            b_loc["used_locator_ids"] = ["loc-bad"]
            self.assertTrue(gate_g6_license_firewall(b_loc, layer1_db_path=l1))


class TestToolHygiene(unittest.TestCase):
    def test_all_map_v2_modules_compile_and_have_no_random(self):
        pkg_dir = os.path.dirname(os.path.abspath(__file__))
        for fname in sorted(os.listdir(pkg_dir)):
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(pkg_dir, fname)
            py_compile.compile(fpath, doraise=True)
            with open(fpath, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=fname)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotEqual(alias.name.split(".")[0], "random", f"{fname} 禁止导入 random")
                elif isinstance(node, ast.ImportFrom):
                    mod = (node.module or "").split(".")[0]
                    self.assertNotEqual(mod, "random", f"{fname} 禁止从 random 导入")


if __name__ == "__main__":
    unittest.main()
