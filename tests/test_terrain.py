# -*- coding: utf-8 -*-
"""地形推断边界图层的用例（config/地形推断边界.json + ui/地图.py 的 _画地形推断）。

要守住的规矩：
  1. 数据必须是「推断」性质：自带警告字段、逐郡待考据标记、来源写清（SRTM/ETOPO1/HydroRIVERS）
  2. 多边形必须是**有效简单多边形**（产物自带自交检测结果，这里复核）
  3. 图层独立开关；关掉后画布上不留元素
  4. **叠放次序**：CHGIS 考证（最上）→ 地形推断（中）→ Voronoi 骨架（最下）
  5. 数据缺失时优雅降级（不崩、开关置灰、状态栏说明原因）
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


class 数据本身(unittest.TestCase):

    def setUp(self):
        self.数据, self.问题 = 地图.载入地形边界()
        if self.数据 is None:
            self.skipTest("还没有 config/地形推断边界.json：" + "；".join(self.问题))

    def test_必须标明是推断(self):
        self.assertIn("推断", self.数据.get("警告", ""), "警告字段必须点明这是地形推断")
        self.assertIn("考据", self.数据.get("警告", ""))
        self.assertIn("非考证", self.数据.get("警告", ""))
        self.assertIn("方法", self.数据)

    def test_来源写清三套数据(self):
        来源 = self.数据.get("来源") or {}
        self.assertIn("SRTM", 来源.get("DEM", ""), "DEM 来源应写明 SRTM")
        self.assertTrue("HydroRIVERS" in 来源.get("水系", "")
                        or "Natural Earth" in 来源.get("水系", ""),
                        f"水系来源应写明实际用的那一套：{来源.get('水系')}")
        self.assertIn("标记点", 来源)

    def test_多边形有效且不自交(self):
        self.assertEqual(self.数据["统计"].get("自交总数"), 0,
                         "产物自报有自交 —— 不是有效简单多边形")
        for 条 in self.数据["郡"]:
            环 = 条.get("环") or []
            self.assertGreaterEqual(len(环), 4, f"{条['郡']} 环点太少")
            self.assertEqual(环[0], 环[-1], f"{条['郡']} 的环没有闭合")
            self.assertGreaterEqual(条.get("点数", 0), 4)
            self.assertLessEqual(条.get("点数", 0), 2000,
                                 f"{条['郡']} 点数 {条.get('点数')} 异常（正常为几十到几百）")
            for 经, 纬 in 环:
                self.assertTrue(70 <= 经 <= 140 and 15 <= 纬 <= 56,
                                f"{条['郡']} 坐标越界：{经},{纬}")

    def test_低锚点密度区域标了待考据(self):
        待考据 = [t["郡"] for t in self.数据["郡"] if t.get("待考据")]
        self.assertTrue(待考据, "只有单个治所锚点的郡应标「待考据」")
        for 条 in self.数据["郡"]:
            如果单点 = 条.get("锚点数", 0) <= 1
            if 如果单点:
                self.assertTrue(条.get("待考据"),
                                f"{条['郡']} 只有 {条.get('锚点数')} 个锚点，必须标待考据")


class 画布集成(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not 有图形环境():
            raise unittest.SkipTest("当前环境无图形界面")

    def setUp(self):
        import tkinter
        self.根 = tkinter.Tk()
        self.根.geometry("1000x640")
        数据, _ = 地图.载入地图数据()
        骨架, _ = 地图.载入郡界骨架()
        考证, _ = 地图.载入chgis边界()
        地形, _ = 地图.载入地形边界()
        self.地形 = 地形
        self.画布 = 地图.地图画布(self.根, 数据, 骨架数据=骨架, 考证数据=考证,
                              地形数据=地形)
        self.画布.pack(fill="both", expand=True)
        self.画布.适应全图()
        self.根.update()

    def tearDown(self):
        self.根.destroy()

    def _项(self, 标记):
        return [项 for 项 in self.画布.find_all() if 标记 in self.画布.gettags(项)]

    def test_默认关闭(self):
        self.assertFalse(self.画布.显示地形, "地形推断层应默认关闭")
        self.assertEqual(self._项("地形"), [], "默认关闭时不得画出地形推断元素")
        self.assertIn("关闭", self.画布.地形状态())

    def test_打开后画出来且关掉后清干净(self):
        if self.地形 is None:
            self.skipTest("本机没有地形推断数据")
        self.画布.设显示地形(True)
        self.根.update()
        self.assertEqual(len(self._项("地形")), len(self.地形["郡"]),
                         "每个郡都应画出一个多边形")
        self.画布.设显示地形(False)
        self.根.update()
        self.assertEqual(self._项("地形"), [], "关掉后不得留元素")

    def test_颜色取自主题(self):
        if self.地形 is None:
            self.skipTest("本机没有地形推断数据")
        self.画布.设显示地形(True)
        self.根.update()
        边 = 资产.地图颜色("地形边")
        实际 = {self.画布.itemcget(项, "outline") for 项 in self._项("地形")}
        self.assertEqual(实际, {边}, "边色必须来自主题，不得写死")

    def test_待考据郡画虚线(self):
        """虚线=不可信的既定语汇；待考据的郡必须一眼看出来。"""
        if self.地形 is None:
            self.skipTest("本机没有地形推断数据")
        待 = [t["郡"] for t in self.地形["郡"] if t.get("待考据")]
        if not 待:
            self.skipTest("本机这份数据没有待考据郡")
        self.画布.设显示地形(True)
        self.根.update()
        虚线 = [项 for 项 in self._项("地形") if self.画布.itemcget(项, "dash")]
        self.assertTrue(虚线, "待考据的郡应当用虚线描边")

    def test_叠放次序_考证在上_骨架在下(self):
        """用户指定的次序：CHGIS 考证 → 地形推断 → Voronoi 骨架。"""
        if self.地形 is None:
            self.skipTest("本机没有地形推断数据")
        self.画布.设显示地形(True)
        self.画布.设显示骨架(True)
        self.根.update()
        全部 = self.画布.find_all()
        骨架位 = [全部.index(项) for 项 in self._项("郡界")]
        地形位 = [全部.index(项) for 项 in self._项("地形")]
        考证位 = [全部.index(项) for 项 in self._项("考证州") + self._项("考证郡")]
        self.assertTrue(骨架位 and 地形位, "骨架与地形推断都应画出")
        if 考证位:
            self.assertLess(max(骨架位), min(地形位), "骨架必须在地形推断之下")
            self.assertLess(max(地形位), min(考证位), "地形推断必须在考证之下")

    def test_缺数据时优雅降级(self):
        画布 = 地图.地图画布(self.根, self.画布.数据, 骨架数据=None,
                          考证数据=None, 地形数据=None)
        画布.设显示地形(True)              # 没有数据也应安全
        self.根.update()
        self.assertEqual([项 for 项 in 画布.find_all() if "地形" in 画布.gettags(项)], [])
        self.assertIn("不可用", 画布.地形状态())

    def test_图例写明来源与推断性质(self):
        if self.地形 is None:
            self.skipTest("本机没有地形推断数据")
        self.画布.设显示地形(True)
        self.根.update()
        文字 = " ".join(self.画布.itemcget(项, "text") for 项 in self.画布.find_all()
                      if self.画布.type(项) == "text")
        self.assertIn("地形推断边界", 文字)
        self.assertIn("非考证", 文字)
        self.assertTrue("HydroRIVERS" in 文字 or "Natural Earth" in 文字,
                        "图例应写明水系来源")


if __name__ == "__main__":
    unittest.main(verbosity=2)
