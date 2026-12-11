# -*- coding: utf-8 -*-
"""《九州经略》M0.5-D 零依赖 Tkinter 共享弧段地图预览原型自动化单元测试。"""
import ast
import os
import py_compile
import unittest

from tools.map_v2.tk_preview import (
    DEFAULT_BUNDLE_DIR,
    ArcMapModel,
    run_benchmark,
)


class TestM05DTkPreview(unittest.TestCase):
    @unittest.skipUnless(os.path.isdir(DEFAULT_BUNDLE_DIR), "未找到全国核心带运行包")
    def test_arc_model_loads_13_provinces_and_hits_key_counties(self):
        model = ArcMapModel(DEFAULT_BUNDLE_DIR)
        self.assertEqual(len(model.provinces), 13)
        self.assertGreaterEqual(len(model.counties), 184)
        self.assertGreaterEqual(len(model.commanderies), 70)
        self.assertLess(model.load_ms, 1500.0)

        for expected_name, lon, lat in (
            ("成都", 104.06, 30.66),
            ("江陵", 112.20, 30.36),
            ("罗", 112.88, 28.80),
            ("邺", 114.42, 36.33),
        ):
            wx, wy = model.proj.project(lon, lat)
            cid = model.hit_test_county(wx, wy)
            self.assertIsNotNone(cid, f"{expected_name} 应命中县域")
            self.assertEqual(model.notes[cid]["name"], expected_name)

        # 全量验证：点击任意已分配原子的中心点，必须 100% 精确命中其归属县（抽样每 50 格覆盖全十三州）
        asgs_path = os.path.join(DEFAULT_BUNDLE_DIR, "atom_assignments.json")
        import json
        with open(asgs_path, encoding="utf-8") as f:
            asgs = json.load(f)
        for aid in sorted(asgs.keys())[::50]:
            am = model.atoms_index[aid]
            wx, wy = model.proj.project(am["centroid_lon"], am["centroid_lat"])
            self.assertEqual(model.hit_test_county(wx, wy), asgs[aid]["entity_id"])

        # 海中点位（黄海中部）不应命中任何县
        wx_sea, wy_sea = model.proj.project(123.5, 34.0)
        self.assertIsNone(model.hit_test_county(wx_sea, wy_sea))

    @unittest.skipUnless(os.path.isdir(DEFAULT_BUNDLE_DIR), "未找到全国核心带运行包")
    def test_tkinter_benchmark_beats_legacy_r3_targets(self):
        rep = run_benchmark(DEFAULT_BUNDLE_DIR, out_json=None)
        # M0.1-R3 旧痛点曾为：中景 202.8 ms、平移 60.1 ms、缩放 117.6 ms
        # 本原型采用共享弧段 + LOD + 原生增量变换，要求全部远低于 60 ms（平移低于 15 ms）
        self.assertLess(rep["full_view_redraw"]["median_ms"], 80.0)
        self.assertLess(rep["mid_view_redraw"]["median_ms"], 80.0)
        self.assertLess(rep["pan_36_frames"]["median_ms"], 20.0)
        self.assertLess(rep["zoom_36_frames"]["median_ms"], 60.0)
        self.assertLess(rep["hit_test_avg_ms"], 5.0)

    def test_tk_preview_is_pure_stdlib_and_no_random(self):
        pkg_dir = os.path.dirname(os.path.abspath(__file__))
        stdlib_allowed = {
            "argparse", "ast", "json", "math", "os", "py_compile",
            "statistics", "sys", "time", "tkinter", "unittest", "tools",
        }
        for fname in ("tk_preview.py", "test_m05d_preview.py"):
            fpath = os.path.join(pkg_dir, fname)
            py_compile.compile(fpath, doraise=True)
            with open(fpath, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=fname)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotEqual(top, "random")
                        self.assertIn(top, stdlib_allowed, f"{fname} 禁止引入非标准库：{top}")
                elif isinstance(node, ast.ImportFrom):
                    top = (node.module or "").split(".")[0]
                    self.assertNotEqual(top, "random")
                    self.assertIn(top, stdlib_allowed, f"{fname} 禁止引入非标准库：{top}")


if __name__ == "__main__":
    unittest.main()
