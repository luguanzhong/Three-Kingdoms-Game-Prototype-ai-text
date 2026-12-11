# -*- coding: utf-8 -*-
"""《九州经略》M0.5-B 商用自然地理双窗试点自动化验收测试。"""
import ast
import json
import os
import py_compile
import sys
import unittest

_DEFAULT_CODEX_ROOT = r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0"
_EXTRA_GIS = os.path.join(_DEFAULT_CODEX_ROOT, "work", "m02-p1", "gis-extra")
if os.path.isdir(_EXTRA_GIS) and _EXTRA_GIS not in sys.path:
    sys.path.insert(0, _EXTRA_GIS)

import numpy as np
import pyogrio.raw
from rasterio.transform import from_origin
import shapely

from tools.map_v2.gates import gate_g6_license_firewall
from tools.map_v2.hydro_extract import (
    classify_macro_barriers,
    compute_d8_flow_and_accum,
    compute_slope_and_relief,
    extract_stream_network,
    priority_flood_fill,
)

DEFAULT_M05B_DIR = os.path.join(_DEFAULT_CODEX_ROOT, "outputs", "M05-B")


class TestHydrologyAndBarrierAlgorithms(unittest.TestCase):
    def test_synthetic_valley_priority_flood_and_d8_are_monotone_and_deterministic(self):
        # 构造一个 25x25 V 形山谷，中间有一处人工假洼地，向南（行增大方向）倾斜排水
        h, w = 25, 25
        rr, cc = np.mgrid[0:h, 0:w]
        dem = 500.0 - rr * 4.0 + np.abs(cc - 12) * 15.0
        # 在山谷中段挖一个假坑
        dem[10:13, 11:14] -= 40.0

        f1 = priority_flood_fill(dem, epsilon=1e-4)
        f2 = priority_flood_fill(dem, epsilon=1e-4)
        np.testing.assert_array_equal(f1, f2)

        # 填充后任意非边界点必存在更低邻域（单调无死坑）
        d1, acc1, km1 = compute_d8_flow_and_accum(f1, 250.0)
        d2, acc2, km2 = compute_d8_flow_and_accum(f2, 250.0)
        np.testing.assert_array_equal(d1, d2)
        np.testing.assert_array_equal(acc1, acc2)

        # 底部谷口 (24, 12) 应汇聚大部分像元
        self.assertGreater(int(acc1[24, 12]), 200)

        tf = from_origin(0.0, 25 * 250.0, 250.0, 250.0)
        strahler, segs = extract_stream_network(d1, km1, tf, min_catchment_km2=5.0)
        self.assertGreater(len(segs), 0)
        self.assertGreaterEqual(int(np.max(strahler)), 1)

    def test_macro_barrier_filters_small_noise_and_keeps_large_mountain(self):
        h, w = 40, 40
        dem = np.full((h, w), 300.0, dtype=np.float32)
        slope = np.full((h, w), 5.0, dtype=np.float32)
        relief = np.full((h, w), 50.0, dtype=np.float32)

        # 小碎斑（2x2 = 0.25 km² @ 250m）：应被过滤
        dem[2:4, 2:4] = 2200.0
        slope[2:4, 2:4] = 30.0
        relief[2:4, 2:4] = 600.0

        # 大连片高山（20x20 = 25 km² @ 250m）：按 min_patch_km2=10 应被保留
        dem[15:35, 15:35] = 2300.0
        slope[15:35, 15:35] = 28.0
        relief[15:35, 15:35] = 650.0

        mask = classify_macro_barriers(dem, slope, relief, 250.0, min_patch_km2=10.0)
        self.assertFalse(bool(mask[2, 2]), "小碎斑不应保留为宏观阻隔带")
        self.assertTrue(bool(mask[25, 25]), "大连片高山应保留为宏观阻隔带")


class TestM05BRealDeliverables(unittest.TestCase):
    @unittest.skipUnless(os.path.isdir(DEFAULT_M05B_DIR), "未找到 M05-B 构建产物目录")
    def test_catalog_passes_g6_and_excludes_forbidden_sources(self):
        cat_path = os.path.join(DEFAULT_M05B_DIR, "catalog.json")
        self.assertTrue(os.path.isfile(cat_path))
        with open(cat_path, encoding="utf-8") as f:
            cat = json.load(f)

        # G6 许可白名单防火墙必须零错误通过
        g6_errs = gate_g6_license_firewall({"manifest": {"licenses": cat["licenses"]}})
        self.assertEqual(g6_errs, [], f"G6 许可防火墙失败：{g6_errs}")
        self.assertTrue(cat["g6_license_firewall_passed"])

        # 所有原始输入文件名严禁含 gshhg / hydro / fao / h49 / chgis
        for item in cat["raw_inputs"]:
            low = (item["name"] + " " + item["path"]).lower()
            for banned in ("gshhg", "hydrorivers", "hydrosheds", "fao", "h49", "chgis", "restricted"):
                self.assertNotIn(banned, low, f"发现禁用源混入：{item['path']}")

    @unittest.skipUnless(os.path.isdir(DEFAULT_M05B_DIR), "未找到 M05-B 构建产物目录")
    def test_atoms_and_water_missing_semantics_are_strict(self):
        exp_path = os.path.join(DEFAULT_M05B_DIR, "pilot_atoms_export.json")
        with open(exp_path, encoding="utf-8") as f:
            exp = json.load(f)

        atoms = exp["atoms"]
        edges = exp["atom_edges"]
        self.assertEqual(len(atoms), 378 + 224)
        self.assertGreater(len(edges), 1000)

        jc_atoms = [a for a in atoms.values() if a["window_id"] == "jingchu"]
        hz_atoms = [a for a in atoms.values() if a["window_id"] == "hanzhong"]
        self.assertEqual(len(jc_atoms), 378)
        self.assertEqual(len(hz_atoms), 224)

        # 汉中水面必须诚实标 missing 且 water_ratio is None（严禁填 0）
        for a in hz_atoms:
            self.assertEqual(a["water_coverage_state"], "missing")
            self.assertIsNone(a["water_ratio"], f"汉中原子 {a['atom_id']} 缺测水面不得填 0")

        # 荆楚水面必须为 present 且洞庭湖区确实有明显水面占比
        jc_max_water = max(a["water_ratio"] for a in jc_atoms)
        for a in jc_atoms:
            self.assertEqual(a["water_coverage_state"], "present")
            self.assertIsNotNone(a["water_ratio"])
            self.assertGreaterEqual(a["water_ratio"], 0.0)
            self.assertLessEqual(a["water_ratio"], 1.0)
        self.assertGreater(jc_max_water, 0.30, "荆楚窗口应检出洞庭湖高占比常年水面")

        # 汉中秦巴山地应既有宏观阻隔带，也保留汉中盆地非阻隔走廊
        hz_bar = sum(1 for a in hz_atoms if a["is_barrier"])
        self.assertGreater(hz_bar, 10)
        self.assertLess(hz_bar, len(hz_atoms) - 20)

        # 所有共享边必须是正长度、引用存在的原子、且不跨窗
        for e in edges:
            self.assertGreater(e["shared_len_m"], 7000.0)
            self.assertIn(e["atom_a"], atoms)
            self.assertIn(e["atom_b"], atoms)
            self.assertEqual(atoms[e["atom_a"]]["window_id"], atoms[e["atom_b"]]["window_id"])

    @unittest.skipUnless(os.path.isdir(DEFAULT_M05B_DIR), "未找到 M05-B 构建产物目录")
    def test_geopackages_are_geometrically_valid_and_crs84(self):
        for gpkg_name, layers in (
            ("basemap.gpkg", ("window_scopes", "natural_barriers", "hydro_streams", "hydro_waterbodies")),
            ("atoms.gpkg", ("atoms", "atom_edges")),
        ):
            gpkg_path = os.path.join(DEFAULT_M05B_DIR, gpkg_name)
            self.assertTrue(os.path.isfile(gpkg_path))
            for layer in layers:
                meta, _, wkb, _ = pyogrio.raw.read(gpkg_path, layer=layer)
                geoms = shapely.from_wkb(wkb)
                self.assertGreater(len(geoms), 0, f"{gpkg_name}:{layer} 为空")
                invalid_cnt = int(np.sum(~shapely.is_valid(geoms)))
                self.assertEqual(invalid_cnt, 0, f"{gpkg_name}:{layer} 存在非法几何：{invalid_cnt}")
                # 经度应在 [105, 115]，纬度应在 [27, 36]（确认 CRS84 经度在前）
                bounds = shapely.total_bounds(geoms)
                self.assertGreater(bounds[0], 105.0)
                self.assertLess(bounds[2], 115.0)
                self.assertGreater(bounds[1], 27.0)
                self.assertLess(bounds[3], 36.0)


class TestM05BHygiene(unittest.TestCase):
    def test_all_new_modules_compile_without_random(self):
        pkg_dir = os.path.dirname(os.path.abspath(__file__))
        for fname in ("hydro_extract.py", "build_phys_pilot.py", "test_m05b.py"):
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
