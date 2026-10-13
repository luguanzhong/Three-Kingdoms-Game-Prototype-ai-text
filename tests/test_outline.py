# -*- coding: utf-8 -*-
"""底图轮廓的回归用例（config/map.json 的 底图 + 水系）。

这一层的教训：**底图当时只有 89 个手绘点（点间距约 65 公里）**，
连山东半岛、辽东半岛都画不出来，更谈不上让人认出四川盆地或华北平原；
而且它被不透明的州域填充整片盖住，肉眼根本看不到。
所以这里钉四件事：
  1. 轮廓必须是**真实数据的密度**（点数门槛），不许退回手绘示意
  2. 数据必须自带**来源与许可**（可核对版权是否干净）
  3. 十座城池必须**真的落在这条轮廓之内**（把"位置对不对"变成可计算的断言）
  4. 渲染时海岸线与水系必须**真的画在画布上**（防止数据在、但没人画）
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, os.path.join(夹具.仓库根目录, "ui"))
import 地图  # noqa: E402


def 读地图():
    with open(os.path.join(夹具.仓库根目录, "config", "map.json"), encoding="utf-8") as f:
        return json.load(f)


def 点在多边形内(点, 多边形):
    内, (经度, 纬度) = False, 点
    n = len(多边形)
    for i in range(n):
        x1, y1 = 多边形[i]
        x2, y2 = 多边形[(i + 1) % n]
        if (y1 > 纬度) != (y2 > 纬度):
            if 经度 < x1 + (纬度 - y1) * (x2 - x1) / (y2 - y1):
                内 = not 内
    return 内


class 轮廓数据(unittest.TestCase):

    def setUp(self):
        self.地 = 读地图()
        self.底 = self.地["底图"]

    def test_轮廓是真实数据的密度(self):
        """点数门槛：历史教训是 89 个手绘点（0.69 度一个点）画不出半岛。"""
        轮廓 = self.底["中国轮廓"]
        self.assertGreaterEqual(len(轮廓), 500,
                                f"中国轮廓只有 {len(轮廓)} 点 —— 像是退回了手绘示意")
        经度们 = [p[0] for p in 轮廓]
        纬度们 = [p[1] for p in 轮廓]
        self.assertAlmostEqual(min(经度们), 73, delta=6, msg="西界不像中国")
        self.assertAlmostEqual(max(经度们), 135, delta=6, msg="东界不像中国")
        self.assertAlmostEqual(min(纬度们), 18, delta=6, msg="南界不像中国")
        self.assertAlmostEqual(max(纬度们), 54, delta=6, msg="北界不像中国")

    def test_数据自带来源与许可(self):
        """版权干净必须可核对：来源、比例尺、许可、下载地址、生成工具都要写清。"""
        来源 = self.底.get("来源说明") or {}
        self.assertIn("Natural Earth", 来源.get("数据集", ""))
        self.assertIn("公有领域", 来源.get("许可", ""))
        self.assertIn("不需要审图号", 来源.get("许可", ""))
        self.assertTrue(来源.get("下载地址", "").startswith("http"))
        self.assertEqual(来源.get("生成工具"), "tools/底图轮廓生成.py")
        self.assertIn("统计", 来源)

    def test_海岸线与水系齐备(self):
        海岸线 = self.底.get("海岸线") or []
        点合计 = sum(len(段) for 段 in 海岸线)
        self.assertGreaterEqual(len(海岸线), 10, "海岸线段数太少")
        self.assertGreaterEqual(点合计, 200, f"海岸线只有 {点合计} 点，太粗")
        水系 = self.地.get("水系") or []
        河流 = [t for t in 水系 if t.get("类型") == "河流"]
        湖泊 = [t for t in 水系 if t.get("类型") == "湖泊"]
        self.assertGreaterEqual(len(河流), 10,
                                "河流太少 —— 内陆的四川盆地/华北平原/关中平原要靠河流才认得出来")
        self.assertGreaterEqual(len(湖泊), 5, "湖泊太少")
        for 条 in 水系:
            self.assertTrue(条.get("名"), "每条水系都该有名（无名河/无名湖也写明）")
            self.assertGreaterEqual(len(条["点"]), 2)

    def test_只保留台湾与海南两个岛(self):
        """现代小岛会造出时代错误（崇明岛在三国时期还没淤成），所以只留项目原有的两岛。"""
        岛屿 = self.底.get("岛屿") or {}
        self.assertEqual(set(岛屿), {"台湾岛", "海南岛"},
                         f"岛屿集合应恰为台湾岛与海南岛，实际 {sorted(岛屿)}")

    def test_十座城池都落在轮廓之内(self):
        """把"位置对不对"变成可计算断言 —— 这是本层最重要的回归保护。"""
        轮廓 = self.底["中国轮廓"]
        岛屿 = list((self.底.get("岛屿") or {}).values())
        越界 = []
        for 城 in self.地["城池"]:
            点 = (城["经度"], 城["纬度"])
            if not (点在多边形内(点, 轮廓) or any(点在多边形内(点, 岛) for 岛 in 岛屿)):
                越界.append(城["名"])
        self.assertEqual(越界, [], f"这些城池落在了中国轮廓之外：{越界}")


class 轮廓渲染(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            import tkinter
            探针 = tkinter.Tk()
            探针.destroy()
        except Exception as 异常:                              # noqa: BLE001
            raise unittest.SkipTest(f"当前环境无图形界面：{异常!r}")

    def setUp(self):
        import tkinter
        self.根 = tkinter.Tk()
        self.根.geometry("1000x640")
        数据, 错误 = 地图.载入地图数据()
        self.assertIsNotNone(数据, f"地图数据应可载入：{错误}")
        骨架, _ = 地图.载入郡界骨架()          # 骨架层用于验证"虚线语汇仍留给骨架"
        self.画布 = 地图.地图画布(self.根, 数据, 骨架数据=骨架)
        self.画布.pack(fill="both", expand=True)
        self.画布.适应全图()
        self.根.update()

    def tearDown(self):
        self.根.destroy()

    def _项(self, 标记):
        return [项 for 项 in self.画布.find_all() if 标记 in self.画布.gettags(项)]

    def test_海岸线与水系真的画出来了(self):
        海岸 = self._项("海岸线")
        水系 = self._项("水系")
        self.assertGreaterEqual(len(海岸), 10, "海岸线数据在，但画布上没有对应的元素")
        self.assertGreaterEqual(len(水系), 10, "水系数据在，但画布上没有对应的元素")
        # 海岸线必须画在州域之上，否则会被不透明的州域填充盖住（这是踩过的坑）
        全部 = self.画布.find_all()
        州域项 = [项 for 项 in 全部 if any(t.startswith("州_") for t in self.画布.gettags(项))]
        if 州域项:
            self.assertGreater(min(全部.index(项) for 项 in 海岸), max(全部.index(项) for 项 in 州域项),
                               "海岸线必须排在州域之后（即画在其上），否则会被盖住")

    def test_轮廓是实线而骨架是虚线(self):
        """轮廓已是真实数据，不再用"示意"语汇；虚线留给骨架层。"""
        轮廓项 = [项 for 项 in self.画布.find_all()
                if self.画布.type(项) == "polygon" and "地图" in self.画布.gettags(项)
                and any(t.startswith("郡界") for t in self.画布.gettags(项)) is False]
        self.assertTrue(轮廓项, "应画出了轮廓/州域多边形")
        self.画布.设显示骨架(True)
        self.画布.设显示粗骨架(True)
        self.根.update()
        骨架项 = self._项("郡界")
        self.assertTrue(any(self.画布.itemcget(项, "dash") for 项 in 骨架项),
                        "骨架层应当仍有虚线元素（示意语汇保留在骨架层）")


if __name__ == "__main__":
    unittest.main(verbosity=2)
