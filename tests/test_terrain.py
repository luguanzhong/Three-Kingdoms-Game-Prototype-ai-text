# -*- coding: utf-8 -*-
"""旧 SRTM+HydroRIVERS 地形推断层退役与新商用山川河网守卫（M1-C 新规矩）。

依据《16_游戏地图设计规范.md》§3-2、§3-3 与《18_下一阶段开发计划.md》M1-C：
  1. 旧版 `config/地形推断边界.json`（依赖非商用 HydroRIVERS 与已丢失的 %TEMP% 缓存）已退役并归档至
     `legacy/retired_map_layers/地形推断边界.json`，不再随 `config/` 打入 `dist/九州经略.exe`；
  2. 新商用同源山川河网 `config/map_v2/208-09_core/terrain_features.json`（Copernicus DEM GLO-30 +
     ESA WorldCover 2021）须保持零非商用源、数据完整、颜色全部取自主题，且支持画布正常渲染与关闭清理。
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, os.path.join(夹具.仓库根目录, "ui"))
import 地图  # noqa: E402
import 资产  # noqa: E402


def 有图形环境():
    try:
        import tkinter
        探针 = tkinter.Tk()
        探针.destroy()
        return True
    except Exception:                                       # noqa: BLE001
        return False


class 旧地形推断层退役守卫(unittest.TestCase):

    def test_旧地形推断数据已移出config并归档(self):
        旧路径 = os.path.join(夹具.仓库根目录, "config", "地形推断边界.json")
        归档路径 = os.path.join(夹具.仓库根目录, "legacy", "retired_map_layers", "地形推断边界.json")
        self.assertFalse(os.path.exists(旧路径), "config/地形推断边界.json 已退役，不得继续打进 exe")
        self.assertTrue(os.path.isfile(归档路径), "退役数据应保留在 legacy/retired_map_layers/")

    def test_生产代码不再引用HydroRIVERS或旧地形推断接口(self):
        self.assertFalse(hasattr(地图, "载入地形边界"))
        self.assertFalse(hasattr(地图.地图画布, "设显示地形"))
        self.assertFalse(hasattr(地图.地图画布, "地形状态"))
        for 文件 in 夹具.生产模块:
            源码 = 夹具.读取源码(文件)
            self.assertNotIn("地形推断边界.json", 源码, f"{文件} 不应再引用旧地形推断数据")
            self.assertNotIn("HydroRIVERS", 源码, f"{文件} 不应再引用非商用 HydroRIVERS")


class 新商用山川河网验证(unittest.TestCase):

    def setUp(self):
        路径 = os.path.join(夹具.仓库根目录, "config", "map_v2", "208-09_core", "terrain_features.json")
        with open(路径, encoding="utf-8") as 文件:
            self.数据 = json.load(文件)

    def test_来源声明合规且自带现代地理参照说明(self):
        self.assertIn("现代地理参照", self.数据.get("disclaimer", ""))
        来源 = self.数据.get("sources") or []
        许可集 = {s.get("license") for s in 来源}
        self.assertEqual(许可集, {"Copernicus_Open", "CC_BY_4_0"})

    def test_阻隔带与同源三级河网数量完整(self):
        统 = self.数据.get("stats") or {}
        self.assertEqual(统.get("barrier_atom_count"), 553)
        self.assertGreater(统.get("barrier_polygon_count", 0), 50)
        self.assertGreater(统.get("peak_glyph_count", 0), 50)
        self.assertGreater(统.get("river_line_count", 0), 500)
        self.assertGreater(统.get("tier1_count", 0), 100)
        self.assertGreater(统.get("tier2_count", 0), 100)
        self.assertGreater(统.get("tier3_count", 0), 100)

    def test_山川主题色齐备且合法(self):
        for 键 in ("阻隔填充", "阻隔边", "山峰符", "水系主", "水系", "水系细"):
            色 = 资产.地图颜色(键)
            self.assertTrue(色.startswith("#") and len(色) == 7, f"主题缺少合法颜色：{键}={色!r}")


class 新山川画布集成(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not 有图形环境():
            raise unittest.SkipTest("当前环境无图形界面")

    def setUp(self):
        import tkinter
        self.根 = tkinter.Tk()
        self.根.geometry("1000x640")
        数据, _ = 地图.载入地图数据()
        共边, _ = 地图.载入共边地图()
        self.画布 = 地图.地图画布(self.根, 数据, 共边数据=共边)
        self.画布.pack(fill="both", expand=True)
        self.画布.适应全图()
        self.根.update()

    def tearDown(self):
        self.根.destroy()

    def test_默认渲染山川阻隔与同源水系且图例标明来源(self):
        阻隔 = [x for x in self.画布.find_all() if "共边阻隔" in self.画布.gettags(x)]
        水系 = [x for x in self.画布.find_all() if "共边水系" in self.画布.gettags(x)]
        self.assertGreater(len(阻隔), 10)
        self.assertGreater(len(水系), 50)
        图例文字 = "".join(
            self.画布.itemcget(项, "text")
            for 项 in self.画布.find_withtag("图例")
            if self.画布.type(项) == "text"
        )
        self.assertIn("Copernicus DEM", 图例文字)
        self.assertIn("阻隔带", 图例文字)

    def test_关闭共边层后山川图元清空(self):
        self.画布.设显示共边(False)
        self.根.update()
        残留 = [x for x in self.画布.find_all() if "共边阻隔" in self.画布.gettags(x) or "共边水系" in self.画布.gettags(x)]
        self.assertEqual(残留, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
