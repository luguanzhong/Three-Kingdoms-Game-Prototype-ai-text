# -*- coding: utf-8 -*-
"""CHGIS / 1820 旧参照层退役与商用合规守卫（M1-C 新规矩）。

依据《16_游戏地图设计规范.md》§2-4 与 §3-4：
  1. 旧版 `ui/考证边界.py`（读取非商用 CHGIS 与 1820 清代府界）已于 M1-C 正式退役并归档至
     `legacy/retired_map_layers/考证边界.py`，不得再存在于运行目录 `ui/`；
  2. 运行代码（`ui/` 与 `src/`）不得导入 `考证边界`，也不得再保留对 `CHGIS` / `1820府界` 的运行期载入；
  3. 唯一运行期十三州共边地图运行包（`config/map_v2/208-09_core/`）必须 100% 通过商用许可白名单。
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, os.path.join(夹具.仓库根目录, "ui"))
import 地图  # noqa: E402


商用许可白名单 = {"Public_Domain", "CC0_1_0", "CC_BY_4_0", "Copernicus_Open", "MIT"}


class 旧CHGIS层退役守卫(unittest.TestCase):

    def test_旧考证边界模块已移出ui并归档至legacy(self):
        旧路径 = os.path.join(夹具.仓库根目录, "ui", "考证边界.py")
        归档路径 = os.path.join(夹具.仓库根目录, "legacy", "retired_map_layers", "考证边界.py")
        self.assertFalse(os.path.exists(旧路径), "ui/考证边界.py 已退役，不得留在运行目录 ui/")
        self.assertTrue(os.path.isfile(归档路径), "退役模块应保留在 legacy/retired_map_layers/ 溯源归档")

    def test_生产代码不再导入考证边界或引用CHGIS运行路径(self):
        违规 = []
        for 文件 in 夹具.生产模块:
            源码 = 夹具.读取源码(文件)
            for 禁词 in ("import 考证边界", "from 考证边界", "载入chgis边界", "载入推定边界", "1820府界"):
                if 禁词 in 源码:
                    违规.append(f"{文件} 仍包含已退役引用：{禁词}")
        self.assertEqual(违规, [], "生产代码残留已退役 CHGIS/1820 路径：\n" + "\n".join(违规))

    def test_地图模块已移除旧CHGIS与1820载入接口(self):
        for 旧名 in ("载入chgis边界", "载入推定边界"):
            self.assertFalse(hasattr(地图, 旧名), f"ui/地图.py 应已移除旧接口 {旧名}")
        for 旧方法 in ("设显示考证州", "设显示考证郡", "设显示推定", "考证状态", "推定状态"):
            self.assertFalse(hasattr(地图.地图画布, 旧方法), f"地图画布应已移除旧方法 {旧方法}")

    def test_运行包清单不含任何非商用或受限许可(self):
        清单路径 = os.path.join(夹具.仓库根目录, "config", "map_v2", "208-09_core", "manifest.json")
        with open(清单路径, encoding="utf-8") as 文件:
            清单 = json.load(文件)
        self.assertTrue(清单.get("gates_passed"), "运行包必须通过 G1～G6 门禁签章")
        文本 = json.dumps(清单, ensure_ascii=False).lower()
        for 禁源 in ("chgis", "by-nc", "lgpl", "odbl", "hydrosheds", "hydrorivers"):
            self.assertNotIn(禁源, 文本, f"运行包清单不得包含受限数据源标记：{禁源}")
        山川许可 = (清单.get("terrain_features") or {}).get("commercial_licenses") or []
        self.assertTrue(山川许可, "山川河网元数据应声明商用许可")
        for 许可 in 山川许可:
            self.assertIn(许可, 商用许可白名单, f"非法许可进入运行包：{许可}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
