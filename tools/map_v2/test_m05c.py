# -*- coding: utf-8 -*-
"""《九州经略》M0.5-C Layer 2 确定性推演器、共享弧段导出与人工覆写闭环自动化测试（纯 Python 标准库）。"""
import ast
import copy
import json
import os
import py_compile
import tempfile
import unittest

from tools.map_v2.gates import load_bundle_from_dir, run_all_gates
from tools.map_v2.solve_layer2 import (
    DEFAULT_L0_DIR,
    DEFAULT_L1_DB,
    DEFAULT_OVERRIDES,
    DEFAULT_OUT_DIR,
    build_layer2_pilot,
)


class TestM05CPilotEndToEnd(unittest.TestCase):
    @unittest.skipUnless(
        os.path.isdir(DEFAULT_L0_DIR) and os.path.isfile(DEFAULT_L1_DB),
        "未找到 M05-A/M05-B 本机产物",
    )
    def test_real_dual_window_solve_passes_all_six_gates_and_is_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            out1 = os.path.join(td, "run1")
            out2 = os.path.join(td, "run2")
            r1 = build_layer2_pilot(
                out_dir=out1, export_qgis=False, build_timestamp="2026-12-12T00:00:00Z"
            )
            r2 = build_layer2_pilot(
                out_dir=out2, export_qgis=False, build_timestamp="2026-12-12T00:00:00Z"
            )

            self.assertTrue(r1["gate_report"]["passed"])
            self.assertEqual(r1["gate_report"]["total_errors"], 0)
            self.assertEqual(
                r1["manifest"]["deterministic_bundle_digest"],
                r2["manifest"]["deterministic_bundle_digest"],
            )
            # 确认产出了多县、多郡、多州严格共边拓扑
            self.assertGreaterEqual(r1["county_count"], 6)
            self.assertGreaterEqual(r1["commandery_count"], 3)
            self.assertGreaterEqual(r1["province_count"], 2)

            # 通过命令行同源加载器再独立复跑 G1~G6 门禁
            loaded = load_bundle_from_dir(r1["bundle_dir"])
            recheck = run_all_gates(
                loaded,
                layer1_db_path=DEFAULT_L1_DB,
                reference_digest=r1["manifest"]["deterministic_bundle_digest"],
            )
            self.assertTrue(recheck["passed"], f"独立加载复验门禁失败：{recheck}")

    @unittest.skipUnless(
        os.path.isdir(DEFAULT_L0_DIR) and os.path.isfile(DEFAULT_L1_DB),
        "未找到 M05-A/M05-B 本机产物",
    )
    def test_owner_locked_atom_override_survives_recompute_and_keeps_all_gates_green(self):
        with open(DEFAULT_OVERRIDES, encoding="utf-8") as f:
            base_ov = json.load(f)

        with tempfile.TemporaryDirectory() as td:
            r_base = build_layer2_pilot(out_dir=os.path.join(td, "base"), export_qgis=False)
            loaded = load_bundle_from_dir(r_base["bundle_dir"])
            asgs = loaded["atom_assignments"]
            edges = loaded["atom_edges"]

            # 找一对汉中窗口内跨县共享边，把其中一侧的一个非种子原子手动锁定给邻县
            picked = None
            for e in edges:
                a, b = e["atom_a"], e["atom_b"]
                if a not in asgs or b not in asgs:
                    continue
                if asgs[a]["entity_id"] != asgs[b]["entity_id"] and asgs[a]["assigned_by"] != "core_seed":
                    picked = (a, asgs[b]["entity_id"], asgs[a]["entity_id"])
                    break
            self.assertIsNotNone(picked, "应存在跨县相邻原子用于覆写重放测试")
            target_atom, new_eid, old_eid = picked

            ov2 = copy.deepcopy(base_ov)
            ov2["owner_locked_atoms"][target_atom] = {
                "entity_id": new_eid,
                "grade": "A",
                "note": "M0.5-C 人工覆写重放测试",
            }
            r_ov = build_layer2_pilot(
                out_dir=os.path.join(td, "override"),
                overrides_dict=ov2,
                export_qgis=False,
            )
            self.assertTrue(r_ov["gate_report"]["passed"])
            loaded_ov = load_bundle_from_dir(r_ov["bundle_dir"])
            self.assertEqual(loaded_ov["atom_assignments"][target_atom]["entity_id"], new_eid)
            self.assertEqual(loaded_ov["atom_assignments"][target_atom]["evidence_grade"], "A")
            self.assertNotEqual(new_eid, old_eid)

    @unittest.skipUnless(
        os.path.isdir(DEFAULT_L0_DIR) and os.path.isfile(DEFAULT_L1_DB),
        "未找到 M05-A/M05-B 本机产物",
    )
    def test_quarantine_locator_in_overrides_is_hard_blocked(self):
        with open(DEFAULT_OVERRIDES, encoding="utf-8") as f:
            bad_ov = json.load(f)
        # loc-r1-0003（安阳，源自 CHGIS 复旦 hvd_71222）在 M0.5-A 中被标记为 quarantine
        bad_ov["approved_review_locators"]["loc-r1-0003"] = {
            "entity_id": "anyang",
            "grade": "B",
            "reason": "违规尝试强行启用 quarantine 锚点",
        }
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                build_layer2_pilot(
                    out_dir=os.path.join(td, "bad"),
                    overrides_dict=bad_ov,
                    export_qgis=False,
                )


class TestM05CHygiene(unittest.TestCase):
    def test_m05c_modules_compile_and_have_no_random(self):
        pkg_dir = os.path.dirname(os.path.abspath(__file__))
        for fname in ("arc_export.py", "solve_layer2.py", "test_m05c.py"):
            fpath = os.path.join(pkg_dir, fname)
            py_compile.compile(fpath, doraise=True)
            with open(fpath, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=fname)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotEqual(alias.name.split(".")[0], "random")
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotEqual((node.module or "").split(".")[0], "random")


if __name__ == "__main__":
    unittest.main()
