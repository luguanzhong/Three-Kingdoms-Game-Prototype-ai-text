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

    def test_势力控制配置校验与攻城实时变色(self):
        import hashlib
        目录 = 共边地图.默认目录路径()
        图层, _ = 地图.载入共边地图(目录)
        self.assertIsNotNone(图层)
        self.assertTrue(图层.含势力数据())
        meta = 图层.清单.get("factions_control") or {}
        fc_path = os.path.join(目录, "factions_control.json")
        with open(fc_path, "rb") as 文件:
            self.assertEqual(hashlib.sha256(文件.read()).hexdigest(), meta.get("sha256"))

        初始 = 图层.计算势力归属()
        self.assertEqual(len(初始), 195)
        self.assertEqual(初始["baozhong"], "蜀汉")
        self.assertEqual(初始["jz-adm-289922721c7a4f769798"], "蜀汉")  # 江陵
        self.assertEqual(初始["jz-adm-2edde66df679829ad862"], "曹魏")  # 襄阳
        self.assertEqual(初始["xicheng"], "曹魏")                      # 上庸·西城

        # 模拟玩家攻占襄阳与上庸：仅对应县翻转为蜀汉，宛城仍属曹魏（部分占领）
        模拟局面 = {
            "敌方城池": [
                {"城池": "襄阳", "归属": "蜀汉"},
                {"城池": "上庸", "归属": "蜀汉"},
                {"城池": "宛城", "归属": "曹魏"},
            ]
        }
        战后 = 图层.计算势力归属(模拟局面)
        self.assertEqual(战后["jz-adm-2edde66df679829ad862"], "蜀汉")
        self.assertEqual(战后["xicheng"], "蜀汉")
        self.assertEqual(战后["xi"], "蜀汉")
        self.assertEqual(战后["jz-adm-13cc96c81b20a0eda865"], "曹魏")  # 宛
        详 = 图层.县详情("jz-adm-2edde66df679829ad862", 局面=模拟局面)
        self.assertEqual(详["势力"], "蜀汉")

    def test_关隘渡口古道校验与周边关隘关联(self):
        import hashlib
        目录 = 共边地图.默认目录路径()
        图层, _ = 地图.载入共边地图(目录)
        self.assertIsNotNone(图层)
        self.assertTrue(图层.含关隘古道())
        meta = 图层.清单.get("strategic_network") or {}
        sn_path = os.path.join(目录, "strategic_network.json")
        with open(sn_path, "rb") as 文件:
            self.assertEqual(hashlib.sha256(文件.read()).hexdigest(), meta.get("sha256"))
        统 = 图层.统计()
        self.assertGreaterEqual(统["关隘数"], 10)
        self.assertGreaterEqual(统["渡口数"], 5)
        self.assertGreaterEqual(统["古道数"], 8)
        # 沔阳紧邻阳平关
        沔阳详 = 图层.县详情("mianyang")
        self.assertTrue(any("阳平关" in s for s in 沔阳详["周边关隘"]))

    def test_升级1平滑弧段与升级2地貌叠加哈希及商用许可(self):
        import hashlib
        目录 = 共边地图.默认目录路径()
        图层, _ = 地图.载入共边地图(目录)
        self.assertIsNotNone(图层)
        统 = 图层.统计()
        # 升级 1：571 条共享弧段全部拓扑保形平滑，零回退，哈希与 manifest 一致
        self.assertEqual(统["平滑弧段数"], 统["弧段数"])
        self.assertEqual(int(图层.平滑元.get("fallback_arc_count", -1)), 0)
        sm_meta = 图层.清单.get("geometries_overview_smoothed") or {}
        geom_path = os.path.join(目录, "geometries_overview.json")
        with open(geom_path, "rb") as 文件:
            self.assertEqual(hashlib.sha256(文件.read()).hexdigest(), sm_meta.get("sha256"))

        # 升级 2：商用白名单透明山川地貌叠加层哈希与许可校验
        self.assertTrue(统["含地貌叠加"])
        ro_meta = 图层.清单.get("relief_overlay") or {}
        self.assertEqual(ro_meta.get("file"), "relief_overlay.png")
        png_path = os.path.join(目录, "relief_overlay.png")
        self.assertTrue(os.path.isfile(png_path))
        with open(png_path, "rb") as 文件:
            actual_sha = hashlib.sha256(文件.read()).hexdigest()
        self.assertEqual(actual_sha, ro_meta.get("sha256"))
        self.assertEqual(actual_sha, (图层.地貌元 or {}).get("sha256"))
        for lic in ro_meta.get("commercial_licenses") or []:
            self.assertIn(lic, ("Public_Domain", "CC0_1_0", "CC_BY_4_0", "Copernicus_Open", "MIT"))

    def test_M2B确定性行军路径季节系数与补给线状态(self):
        数据, _ = 地图.载入地图数据()
        图层, _ = 地图.载入共边地图()
        self.assertIsNotNone(图层)
        锚点 = 图层.解析城市锚点(数据)
        for 城名 in ("成都", "江陵", "阆中", "汉中", "永安", "襄阳", "樊城", "宛城", "上庸", "洛阳"):
            self.assertIn(城名, 锚点, f"缺少城池锚点：{城名}")

        # 1. 严格确定性 + 成都→汉中（友军畅通 + 剑阁/阳平关 + 金牛道）
        规1 = 图层.规划行军路线(锚点["成都"], 锚点["汉中"], 季节="秋季", 城锚点=锚点, 起点名="成都", 终点名="汉中")
        规2 = 图层.规划行军路线(锚点["成都"], 锚点["汉中"], 季节="秋季", 城锚点=锚点, 起点名="成都", 终点名="汉中")
        self.assertEqual(规1, 规2, "同输入两次推演必须字节级一致（零随机）")
        self.assertTrue(规1["可达"])
        self.assertEqual(规1["敌控阻拦县"], [])
        关名 = {x["name"] for x in 规1["途经关隘"]}
        self.assertIn("剑阁", 关名)
        self.assertIn("阳平关", 关名)
        self.assertIn("金牛道", 规1["途经古道"])
        self.assertEqual(规1["补给状态"]["状态"], "畅通")

        # 2. 汉中→洛阳：冬季耗时显著大于秋季，且未取宛/樊时补给断绝
        秋洛 = 图层.规划行军路线(锚点["汉中"], 锚点["洛阳"], 季节="秋季", 城锚点=锚点, 起点名="汉中", 终点名="洛阳")
        冬洛 = 图层.规划行军路线(锚点["汉中"], 锚点["洛阳"], 季节="冬季", 城锚点=锚点, 起点名="汉中", 终点名="洛阳")
        self.assertTrue(秋洛["可达"] and 冬洛["可达"])
        self.assertGreater(冬洛["预计天数"], 秋洛["预计天数"] * 1.35)
        self.assertEqual(秋洛["补给状态"]["状态"], "断绝")
        self.assertIn("宛城", 秋洛["补给状态"]["说明"])

        # 3. 襄阳初始为「前线可及」，模拟攻占襄阳后实时翻转为「畅通」
        初襄 = 图层.评估补给线(锚点["襄阳"], 城锚点=锚点)
        self.assertEqual(初襄["状态"], "前线可及")
        占襄 = 图层.评估补给线(锚点["襄阳"], 局面={"敌方城池": [{"城池": "襄阳", "归属": "蜀汉"}]}, 城锚点=锚点)
        self.assertEqual(占襄["状态"], "畅通")

        # 4. 吴蜀结盟开放东吴过境补给
        东吴县 = [cid for cid, fac in 图层._基础势力.items() if fac == "东吴" and 图层.邻县映射.get(cid)]
        self.assertTrue(东吴县)
        未盟数 = sum(1 for cid in 东吴县 if 图层.评估补给线(cid, 局面={"已结盟": False}, 城锚点=锚点)["状态"] == "畅通")
        已盟数 = sum(1 for cid in 东吴县 if 图层.评估补给线(cid, 局面={"已结盟": True}, 城锚点=锚点)["状态"] == "畅通")
        self.assertEqual(未盟数, 0)
        self.assertGreater(已盟数, 5)

        # 5. 被深山阻隔带隔断的孤立县返回不可达，不抛异常
        孤立 = [cid for cid in 图层.县们 if not 图层.邻县映射.get(cid)]
        if 孤立:
            断 = 图层.规划行军路线(锚点["汉中"], 孤立[0], 城锚点=锚点)
            self.assertFalse(断["可达"])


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

    def test_三切视图势力染色与关隘古道渲染及悬停(self):
        self.画布.适应全图()
        self.根.update()
        # 1. 切换势力控制视图：四大势力均应渲染出县级多边形
        self.画布.设视图模式("势力控制")
        self.根.update()
        for 势力 in ("蜀汉", "曹魏", "东吴", "群雄"):
            项 = [x for x in self.画布.find_all() if f"势力_{势力}" in self.画布.gettags(x)]
            self.assertGreater(len(项), 0, f"势力控制视图应渲染 {势力} 县域")
        self.assertIn("势力控制", self.画布.共边状态())

        # 2. 关隘古道默认渲染，关闭后清理干净
        self.assertGreater(len([x for x in self.画布.find_all() if "共边关隘" in self.画布.gettags(x)]), 5)
        self.assertGreater(len([x for x in self.画布.find_all() if "共边渡口" in self.画布.gettags(x)]), 3)
        self.assertGreater(len([x for x in self.画布.find_all() if "共边古道" in self.画布.gettags(x)]), 5)
        self.画布.设显示关隘古道(False)
        self.根.update()
        self.assertEqual([x for x in self.画布.find_all() if "共边关隘" in self.画布.gettags(x)], [])
        self.assertEqual([x for x in self.画布.find_all() if "共边古道" in self.画布.gettags(x)], [])
        self.画布.设显示关隘古道(True)
        self.画布.居中战场()
        self.根.update()

        # 3. 命中战略关隘（阳平关：106.17, 33.14）并显示悬停说明卡
        yx, yy = self.画布.世界到屏幕(*地图.投影(106.17, 33.14))
        命中 = self.共边.命中战略点(yx, yy, self.画布)
        self.assertIsNotNone(命中)
        self.assertEqual(命中["name"], "阳平关")
        self.画布.悬停战略点 = 命中
        self.画布._画县提示()
        self.根.update()
        提示文 = "".join(
            self.画布.itemcget(x, "text")
            for x in self.画布.find_withtag("县提示")
            if self.画布.type(x) == "text"
        )
        self.assertIn("阳平关", 提示文)
        self.assertIn("金牛道", 提示文)

    def test_立体山川地貌叠加默认渲染开关与三切视图兼容(self):
        self.画布.适应全图()
        self.根.update()
        # 1. 默认开启，画布上应有且仅有 1 张共边地貌叠加位图
        地貌项 = [x for x in self.画布.find_all() if "共边地貌" in self.画布.gettags(x)]
        self.assertEqual(len(地貌项), 1)
        self.assertEqual(self.画布.type(地貌项[0]), "image")
        self.assertIsNotNone(self.画布._共边地貌图)

        # 2. 在势力控制、考据视图与近景战场下均可稳定叠加
        for 模式 in ("势力控制", "考据视图", "行政州郡"):
            self.画布.设视图模式(模式)
            self.根.update()
            项 = [x for x in self.画布.find_all() if "共边地貌" in self.画布.gettags(x)]
            self.assertEqual(len(项), 1, f"{模式} 视图应叠加立体山川地貌")
        self.画布.居中战场()
        self.根.update()
        self.assertEqual(len([x for x in self.画布.find_all() if "共边地貌" in self.画布.gettags(x)]), 1)

        # 3. 关闭山川地貌后应彻底清理位图且不影响其余共边图层
        self.画布.设显示山川地貌(False)
        self.根.update()
        self.assertEqual([x for x in self.画布.find_all() if "共边地貌" in self.画布.gettags(x)], [])
        self.assertGreater(len([x for x in self.画布.find_all() if "共边疆域" in self.画布.gettags(x)]), 10)
        self.画布.设显示山川地貌(True)
        self.根.update()
        self.assertEqual(len([x for x in self.画布.find_all() if "共边地貌" in self.画布.gettags(x)]), 1)

    def test_M2B画布行军与补给线渲染及清除(self):
        self.画布.适应全图()
        self.根.update()
        锚点 = self.画布.城市锚点
        规划 = self.画布.设行军规划(锚点["汉中"], 锚点["上庸"], 起点名="汉中", 终点名="上庸", 聚焦=True)
        self.根.update()
        self.assertTrue(规划["可达"])
        行军项 = [x for x in self.画布.find_all() if "共边行军预览" in self.画布.gettags(x)]
        补给项 = [x for x in self.画布.find_all() if "共边补给线" in self.画布.gettags(x)]
        标记项 = [x for x in self.画布.find_all() if "共边行军标记" in self.画布.gettags(x)]
        self.assertGreater(len(行军项), 4)
        self.assertGreater(len(补给项), 0)
        self.assertGreaterEqual(len(标记项), 4)  # 起点圆+字 + 终点圆+字

        self.画布.清除行军规划()
        self.根.update()
        self.assertEqual([x for x in self.画布.find_all() if "共边行军预览" in self.画布.gettags(x)], [])


if __name__ == "__main__":
    unittest.main()
