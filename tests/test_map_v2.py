# -*- coding: utf-8 -*-
"""M0.5-D 十三州共享弧段运行期图层测试（零第三方依赖）。

验证：
1. `config/map_v2/208-09_core/` 运行包可正常加载，且通过 G1～G6 门禁签章；
2. 13 州 / 74 郡 / 195 县结构与层级包含关系（县→郡→州）完整；
3. 路径缺失时优雅降级返回 (None, 问题列表)，不抛异常；
4. 接入 `地图画布` 后默认渲染共边疆域，支持古典沙盘/考据视图切换，关闭后无残留图元；
5. 县级射线命中准确（成都 / 江陵 / 罗），且与 10 座游戏城池数据标签兼容（零重叠）。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, os.path.join(夹具.仓库根目录, "ui"))
import 地图  # noqa: E402
import 共边地图  # noqa: E402


class 共边运行包校验(unittest.TestCase):

    def test_运行包加载与门禁签章(self):
        图层, 问题 = 地图.载入共边地图()
        self.assertIsNotNone(图层, f"共边运行包应可正常载入，实际问题：{问题}")
        self.assertEqual(问题, [])
        统 = 图层.统计()
        self.assertEqual(统["州数"], 13)
        self.assertEqual(统["郡数"], 74)
        self.assertEqual(统["县数"], 195)
        self.assertEqual(统["切面"], "208-09")
        self.assertTrue(统["门禁通过"])
        self.assertGreater(统["弧段数"], 500)
        self.assertTrue(统["含山川河网"])
        self.assertEqual(统["阻隔原子数"], 553)
        self.assertGreater(统["阻隔块数"], 50)
        self.assertGreater(统["山峰数"], 50)
        self.assertGreater(统["河段数"], 500)

    def test_山川河网校验哈希与商用许可白名单(self):
        import hashlib
        目录 = 共边地图.默认目录路径()
        图层, _ = 地图.载入共边地图(目录)
        self.assertIsNotNone(图层)
        meta = 图层.清单.get("terrain_features") or {}
        self.assertEqual(meta.get("file"), "terrain_features.json")
        tf_path = os.path.join(目录, "terrain_features.json")
        self.assertTrue(os.path.isfile(tf_path))
        with open(tf_path, "rb") as 文件:
            actual_sha = hashlib.sha256(文件.read()).hexdigest()
        self.assertEqual(actual_sha, meta.get("sha256"), "terrain_features.json 哈希应与 manifest 登记一致")
        for lic in meta.get("commercial_licenses") or []:
            self.assertIn(lic, ("Public_Domain", "CC0_1_0", "CC_BY_4_0", "Copernicus_Open", "MIT"))

    def test_县郡州层级完整且置信度合法(self):
        图层, _ = 地图.载入共边地图()
        self.assertIsNotNone(图层)
        for cmd_id, citem in 图层.郡们.items():
            self.assertIn(citem["province_id"], 图层.州们, f"郡 {cmd_id} 缺少有效归属州")
        for cid, kitem in 图层.县们.items():
            self.assertIn(kitem["commandery_id"], 图层.郡们, f"县 {cid} 缺少有效归属郡")
            self.assertIn(kitem.get("evidence_grade"), ("A", "B", "C", "D"), f"县 {cid} 置信度等级非法")

    def test_缺失目录优雅降级(self):
        图层, 问题 = 地图.载入共边地图(os.path.join(夹具.仓库根目录, "config", "不存在的map_v2目录"))
        self.assertIsNone(图层)
        self.assertTrue(len(问题) >= 1)

    def test_代表性县治坐标命中准确(self):
        图层, _ = 地图.载入共边地图()
        self.assertIsNotNone(图层)
        # 成都、江陵、罗均为 16km 网格内无同格冲突的代表性县治
        for 经, 纬, 期望县, 期望州 in (
            (104.066, 30.659, "成都", "益州"),
            (112.190, 30.350, "江陵", "荆州"),
            (113.060, 28.800, "罗", "荆州"),
        ):
            wx, wy = 地图.投影(经, 纬)
            命中 = 图层.命中县(wx, wy)
            self.assertIsNotNone(命中, f"({经}, {纬}) 应命中 {期望县}")
            self.assertEqual(命中["县"], 期望县)
            self.assertEqual(命中["州"], 期望州)
            self.assertIn(命中["等级"], ("A", "B", "C", "D"))

    def test_县详情地名志结构与邻县对称性(self):
        图层, _ = 地图.载入共边地图()
        self.assertIsNotNone(图层)
        详 = 图层.县详情("baozhong")
        self.assertIsNotNone(详)
        self.assertEqual(详["县"], "褒中")
        self.assertEqual(详["郡"], "汉中郡")
        self.assertEqual(详["州"], "益州")
        self.assertTrue(bool(详["今地"]))
        self.assertGreater(len(详["邻县"]), 0)
        self.assertGreater(len(详["史料"]), 0)
        # 紧邻宏观阻隔带的代表县（成固紧靠大巴山）
        成固详 = 图层.县详情("chenggu")
        self.assertIsNotNone(成固详)
        self.assertIn("大巴山", 成固详["周边阻隔"])
        # 无向邻县对称性校验：A 的每个邻县 B，其邻县列表中也应包含 A
        for 邻 in 详["邻县"]:
            反详 = 图层.县详情(邻["entity_id"])
            self.assertIsNotNone(反详)
            反ids = {x["entity_id"] for x in 反详["邻县"]}
            self.assertIn("baozhong", 反ids)


class 共边画布渲染测试(unittest.TestCase):

    def setUp(self):
        try:
            import tkinter as tk
            self.根 = tk.Tk()
            self.根.geometry("1000x640")
        except Exception as 异常:
            self.skipTest(f"当前环境无图形界面：{异常!r}")
        self.数据, _ = 地图.载入地图数据()
        self.共边, _ = 地图.载入共边地图()
        self.画布 = 地图.地图画布(self.根, self.数据, 共边数据=self.共边)
        self.画布.pack(fill="both", expand=True)
        self.根.update()
        self.画布.适应全图()
        self.根.update()

    def tearDown(self):
        if getattr(self, "根", None) is not None:
            self.根.destroy()

    def test_默认渲染共边疆域且支持视图切换与关闭清理(self):
        self.assertTrue(self.画布.显示共边)
        self.assertIn("13 州 / 74 郡 / 195 县", self.画布.共边状态())
        共边项 = [x for x in self.画布.find_all() if "共边疆域" in self.画布.gettags(x)]
        self.assertGreater(len(共边项), 13)

        # 切换到考据视图应渲染县级多边形
        self.画布.设共边考据视图(True)
        self.根.update()
        县项 = [x for x in self.画布.find_all() if "共边县" in self.画布.gettags(x)]
        self.assertGreater(len(县项), 100)
        self.assertIn("考据视图", self.画布.共边状态())

        # 关闭共边图层后画布上不留任何共边元素
        self.画布.设显示共边(False)
        self.根.update()
        残留 = [x for x in self.画布.find_all() if "共边疆域" in self.画布.gettags(x)]
        self.assertEqual(残留, [])
        self.assertIn("关闭", self.画布.共边状态())

    def test_屏幕坐标命中县与城池标签零重叠(self):
        import 游戏接口
        会话 = 游戏接口.会话()
        会话.新开局(输出回调=lambda 文本: None, 询问回调=lambda 提示: "0")
        self.画布.重绘(会话.局面())
        self.画布.居中战场()
        self.根.update()
        if self.画布.缩放 < 地图.地图画布.标签缩放门槛:
            self.画布.缩放一步(4.8 / self.画布.缩放)
            self.根.update()
        框们 = list(self.画布.标签矩形.values())
        self.assertEqual(len(框们), 10)
        for i in range(len(框们)):
            for j in range(i + 1, len(框们)):
                a1, b1, a2, b2 = 框们[i]
                c1, d1, c2, d2 = 框们[j]
                重叠 = not (a2 < c1 or a1 > c2 or b2 < d1 or b1 > d2)
                self.assertFalse(重叠, f"开启共边地图后城池标签发生重叠：{框们[i]} vs {框们[j]}")

        pos = self.画布.城池屏幕位置("江陵")
        self.assertIsNotNone(pos)
        命中 = self.画布.命中县(*pos)
        self.assertIsNotNone(命中)
        self.assertEqual(命中["县"], "江陵")

    def test_山川阻隔与分级河网渲染及各档标注零重叠(self):
        # 1. 全景：应渲染宏观阻隔带、山峰符、一级主干河道，隐藏二/三级支流
        self.画布.适应全图()
        self.根.update()
        阻隔 = [x for x in self.画布.find_all() if "共边阻隔" in self.画布.gettags(x)]
        山峰 = [x for x in self.画布.find_all() if "共边山峰" in self.画布.gettags(x)]
        河1 = [x for x in self.画布.find_all() if "共边水系1" in self.画布.gettags(x)]
        河3 = [x for x in self.画布.find_all() if "共边水系3" in self.画布.gettags(x)]
        self.assertGreater(len(阻隔), 10)
        self.assertGreater(len(山峰), 20)
        self.assertGreater(len(河1), 50)
        self.assertEqual(len(河3), 0, "全景视野不应绘制最细的三级支流")

        # 2. 全景 / 中景 / 近景三档均校验标注零重叠 + 确定性一致
        for 档名, 目标缩放 in (("全景", self.画布.缩放), ("中景", 1.85), ("近景", 3.4)):
            self.画布.缩放一步(目标缩放 / self.画布.缩放)
            self.根.update()
            首次 = list(self.画布.共边标注矩形)
            self.assertGreater(len(首次), 0, f"{档名}应至少渲染一个标注")
            for i in range(len(首次)):
                for j in range(i + 1, len(首次)):
                    a1, b1, a2, b2 = 首次[i][2]
                    c1, d1, c2, d2 = 首次[j][2]
                    重叠 = not (a2 <= c1 or a1 >= c2 or b2 <= d1 or b1 >= d2)
                    self.assertFalse(重叠, f"{档名}标注发生重叠：{首次[i]} vs {首次[j]}")
            # 确定性：再次重绘得到完全一致的标注列表
            self.画布.重绘()
            self.根.update()
            self.assertEqual(self.画布.共边标注矩形, 首次, f"{档名}标注排布必须完全确定性")
            if 档名 == "中景":
                河2 = [x for x in self.画布.find_all() if "共边水系2" in self.画布.gettags(x)]
                self.assertGreater(len(河2), 0, "中景应渲染二级支流")
            elif 档名 == "近景":
                河3近 = [x for x in self.画布.find_all() if "共边水系3" in self.画布.gettags(x)]
                self.assertGreater(len(河3近), 0, "近景应渲染三级支流")

    def test_点击县域触发地名志回调并高亮且城池点击仍优先(self):
        城回调 = []
        县回调 = []
        self.画布.城池回调 = 城回调.append
        self.画布.县域回调 = 县回调.append
        self.画布.居中战场()
        self.根.update()

        class 假事件:
            pass

        # 1. 点击非游戏城池县域（罗：113.06, 28.80）应触发县域回调并渲染选中高亮
        rx, ry = self.画布.世界到屏幕(*地图.投影(113.060, 28.800))
        ev = 假事件()
        ev.x, ev.y = int(rx), int(ry)
        self.画布._按下(ev)
        self.画布._松开(ev)
        self.assertEqual(城回调, [])
        self.assertEqual(len(县回调), 1)
        self.assertEqual(县回调[0]["县"], "罗")
        高亮 = [x for x in self.画布.find_all() if "共边选中县" in self.画布.gettags(x)]
        self.assertGreater(len(高亮), 0)

        # 2. 点击游戏大城（江陵）应仍优先触发城池回调，并清掉县高亮
        jx, jy = self.画布.城池屏幕位置("江陵")
        ev2 = 假事件()
        ev2.x, ev2.y = int(jx), int(jy)
        self.画布._按下(ev2)
        self.画布._松开(ev2)
        self.assertEqual(城回调, ["江陵"])
        self.assertIsNone(self.画布.选中县)

        # 3. 聚焦县跳转与清除选中
        详 = self.画布.聚焦县("baozhong")
        self.assertIsNotNone(详)
        self.assertEqual(self.画布.选中县, "baozhong")
        self.assertGreater(len([x for x in self.画布.find_all() if "共边选中县" in self.画布.gettags(x)]), 0)
        self.画布.设选中县(None)
        self.assertEqual([x for x in self.画布.find_all() if "共边选中县" in self.画布.gettags(x)], [])


if __name__ == "__main__":
    unittest.main()
