# -*- coding: utf-8 -*-
"""CHGIS 考证边界图层的用例（ui/考证边界.py + ui/地图.py 的 _画考证边界）。

这一层最容易出的错不是崩溃，而是**把"推断"当成"考证"卖出去**。所以这里重点钉三条：
  1. 覆盖局限必须写在数据里、带到界面上（"仅孙吴及江淮东部"，不能含糊）
  2. 数据里的清代残留（养息牧场，结束年 1901）必须被剔除，且**剔除理由要留下**
  3. 风格必须与骨架可区分：**考证＝实线，骨架＝虚线**（用 itemcget 读 dash 取证，不靠肉眼）
另外还要验证：参考地图/ 不存在时优雅降级（不抛异常、返回原因）。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, os.path.join(夹具.仓库根目录, "ui"))
import 地图  # noqa: E402
import 资产  # noqa: E402
import 考证边界  # noqa: E402


def 有图形环境():
    try:
        import tkinter
        探针 = tkinter.Tk()
        探针.destroy()
        return True
    except Exception:                                       # noqa: BLE001
        return False


class 优雅降级(unittest.TestCase):
    """参考地图/ 被刻意 gitignore、也不进 exe —— 这条路径必须永远成立。"""

    def test_目录不存在时不抛异常(self):
        数据, 问题 = 考证边界.载入(os.path.join(夹具.仓库根目录, "这个目录不存在_参考地图"))
        self.assertIsNone(数据)
        self.assertTrue(问题, "找不到数据时必须给出原因，不能悄悄返回空")
        self.assertTrue(any("参考地图" in 说明 or "考证数据目录" in 说明 for 说明 in 问题),
                        f"原因里应指明缺的是参考地图：{问题}")

    def test_可用性判定不抛异常(self):
        可用, 原因 = 考证边界.可用(os.path.join(夹具.仓库根目录, "也不存在"))
        self.assertFalse(可用)
        self.assertTrue(原因)

    def test_空数据时也能出一句话(self):
        self.assertIn("不可用", 考证边界.一句话(None))


class 数据本身(unittest.TestCase):

    def setUp(self):
        self.数据, self.问题 = 地图.载入chgis边界()
        if self.数据 is None:
            self.skipTest("本机没有 参考地图/CHGIS（不入库，属正常）：" + "；".join(self.问题))

    def test_州界郡界都读到了(self):
        统 = self.数据["统计"]
        self.assertGreater(统["州数"], 0, "应读到州界多边形")
        self.assertGreater(统["郡数"], 0, "应读到郡界多边形")
        self.assertGreater(统["抽稀后顶点"], 1000, "抽稀后顶点太少，可能整层都没读进来")
        self.assertLess(统["抽稀后顶点"], 统["原始顶点"], "抽稀应当减少顶点")

    def test_覆盖局限写在数据里(self):
        """必须能回答"这层覆盖到哪" —— 否则界面上就没法如实标注。"""
        self.assertIn("孙吴", self.数据["覆盖说明"])
        self.assertIn("益州", self.数据["覆盖说明"], "必须点明不含益州")
        self.assertIn("无", self.数据["覆盖说明"])

    def test_清代残留被剔除且留下理由(self):
        剔除 = self.数据["剔除"]
        self.assertTrue(剔除, "郡界里混着的清代「养息牧场」必须被剔除，且要留痕")
        for 条 in 剔除:
            self.assertGreaterEqual(条["结束年"], 考证边界.剔除结束年)
            self.assertIn("非三国数据", 条["原因"])
        self.assertTrue(any(条["名"] == "养息牧场" for 条 in 剔除),
                        f"应剔除养息牧场，实际剔除：{[t['名'] for t in 剔除]}")

    def test_每条多边形都有名称与环(self):
        for 层 in ("州", "郡"):
            for 条 in self.数据[层]:
                self.assertTrue(条["名"], f"{层}层有多边形没有名称")
                self.assertGreaterEqual(len(条["环"]), 3, f"{条['名']} 的环点太少")
                经度们 = [p[0] for p in 条["环"]]
                纬度们 = [p[1] for p in 条["环"]]
                self.assertTrue(90 <= min(经度们) and max(经度们) <= 140,
                                f"{条['名']} 经度不像中国范围：{min(经度们)}–{max(经度们)}")
                self.assertTrue(15 <= min(纬度们) and max(纬度们) <= 55,
                                f"{条['名']} 纬度不像中国范围：{min(纬度们)}–{max(纬度们)}")

    def test_不含被剔除的清代要素(self):
        for 条 in self.数据["州"] + self.数据["郡"]:
            self.assertNotEqual(条["名"], "养息牧场", "清代残留不得进入绘制数据")


class 画布集成(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not 有图形环境():
            raise unittest.SkipTest("当前环境无图形界面")

    def setUp(self):
        import tkinter
        self.根 = tkinter.Tk()
        self.根.geometry("1000x640")
        数据, 错误 = 地图.载入地图数据()
        self.assertIsNotNone(数据, f"地图数据应可载入：{错误}")
        骨架, _ = 地图.载入郡界骨架()
        考证, 问题 = 地图.载入chgis边界()
        self.考证 = 考证
        self.画布 = 地图.地图画布(self.根, 数据, 骨架数据=骨架, 考证数据=考证)
        self.画布.pack(fill="both", expand=True)
        self.根.update()

    def tearDown(self):
        self.根.destroy()

    def _推定项(self):
        return [项 for 项 in self.画布.find_all() if "推定" in self.画布.gettags(项)]

    def _考证项(self):
        """州界与郡界是两个图层，tag 分别是 考证州 / 考证郡。"""
        return [项 for 项 in self.画布.find_all()
                if {"考证州", "考证郡"} & set(self.画布.gettags(项))]

    def _骨架项(self):
        return [项 for 项 in self.画布.find_all()
                if "郡界" in self.画布.gettags(项)]

    def test_默认关闭且不留痕迹(self):
        self.assertFalse(self.画布.显示考证州 or self.画布.显示考证郡, "考证层应默认关闭")
        self.assertFalse(self.画布.显示推定, "推定层应默认关闭")
        self.assertEqual(self._考证项(), [], "默认关闭时画布上不得有考证元素")
        self.assertEqual(self._推定项(), [], "默认关闭时画布上不得有推定元素")
        self.assertIn("关闭", self.画布.考证状态())

    def test_打开后确实画出来了(self):
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        项们 = self._考证项()
        应画 = len(self.考证["州"]) + len(self.考证["郡"])
        self.assertEqual(len(项们), 应画,
                         f"应画出 {应画} 个多边形（州 {len(self.考证['州'])} + 郡 {len(self.考证['郡'])}）")

    def test_考证是实线且与骨架配色不重叠(self):
        """风格区分必须可用程序取证 —— 这是"不许把推断冒充考证"的视觉前提。

        实测澄清（与任务简报的假设不同）：骨架里**有属县依据**的那 6 郡画的是**实线**
        （州色淡填充+同色系实边），只有默认关闭的「仅治所」骨架才是虚线。
        所以"考证=实线 / 骨架=虚线"在默认视图下并不成立；
        真正稳的区分是：**考证一律实线 + 统一青灰配色，骨架用各州自己的颜色**。
        下面把这两条都钉住。
        """
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示骨架(True)
        self.画布.设显示粗骨架(True)          # 连虚线骨架一起开，验证两者仍可区分
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        考证项, 骨架项 = self._考证项(), self._骨架项()
        self.assertTrue(考证项, "考证层应已画出")
        self.assertTrue(骨架项, "骨架层应已画出")
        for 项 in 考证项:
            self.assertEqual(self.画布.itemcget(项, "dash"), "",
                             "考证边界必须是实线（虚线是骨架的语汇）")
        考证色 = {self.画布.itemcget(项, "outline") for 项 in 考证项}
        骨架色 = {self.画布.itemcget(项, "outline") for 项 in 骨架项}
        self.assertEqual(考证色 & 骨架色, set(),
                         f"考证与骨架的边色不得重叠：考证 {考证色} / 骨架 {骨架色}")
        self.assertTrue(any(self.画布.itemcget(项, "dash") for 项 in 骨架项),
                        "「仅治所」骨架应当是虚线 —— 否则两层在视觉上无法区分")

    def test_颜色取自主题不写死(self):
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        郡边 = 资产.地图颜色("考证边")
        州边 = 资产.地图颜色("考证州边")
        存在的 = {self.画布.itemcget(项, "outline") for 项 in self._考证项()}
        self.assertTrue(存在的 <= {郡边, 州边},
                        f"考证边色必须来自主题：实际 {存在的}，主题 {郡边}/{州边}")

    def test_与骨架互不影响(self):
        """两层各自独立：开考证不动骨架，关骨架不动考证。"""
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示骨架(True)
        self.画布.设显示粗骨架(False)
        self.根.update()
        骨架数 = len(self._骨架项())
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        self.assertEqual(len(self._骨架项()), 骨架数, "开考证不得改变骨架元素数")
        考证数 = len(self._考证项())
        self.assertGreater(考证数, 0)
        self.画布.设显示骨架(False)
        self.根.update()
        self.assertEqual(len(self._考证项()), 考证数, "关骨架不得影响考证层")

    def test_关掉之后清干净(self):
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        self.assertTrue(self._考证项())
        self.画布.设显示考证州(False)
        self.画布.设显示考证郡(False)
        self.根.update()
        self.assertEqual(self._考证项(), [], "关掉考证层后不得留下元素")

    def test_图例分别标注两者且写明覆盖局限(self):
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示骨架(True)
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        文字 = " ".join(self.画布.itemcget(项, "text") for 项 in self.画布.find_all()
                      if self.画布.type(项) == "text")
        self.assertIn("考证·州界（CHGIS·实线）", 文字, "图例必须分别标注考证州界")
        self.assertIn("考证·郡界（CHGIS·实线）", 文字, "图例必须分别标注考证郡界")
        self.assertIn("骨架", 文字, "图例必须保留骨架标注")
        self.assertIn("几何推断", 文字, "骨架必须标为几何推断")
        self.assertIn("孙吴", 文字, "图例必须写明只覆盖孙吴，不能让人以为这是完整三国边界")
        self.assertIn("无益州", 文字)

    def test_没有数据时开关不崩(self):
        """模拟 exe 分发场景：考证数据为 None 时，开开关也不能炸。"""
        画布 = 地图.地图画布(self.根, self.画布.数据, 骨架数据=None, 考证数据=None)
        self.assertIsNone(画布.考证)
        画布.设显示考证州(True)          # 没有数据也应安全
        self.根.update()
        self.assertEqual([项 for 项 in 画布.find_all() if "考证" in 画布.gettags(项)], [])
        self.assertIn("不可用", 画布.考证状态())


class 图层拆分与推定层(unittest.TestCase):
    """州界/郡界必须能各自开关；同开时州界画在郡界之上；推定层与考证层视觉可区分。"""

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
        推定, _ = 地图.载入推定边界()
        self.考证, self.推定 = 考证, 推定
        self.画布 = 地图.地图画布(self.根, 数据, 骨架数据=骨架, 考证数据=考证, 推定数据=推定)
        self.画布.pack(fill="both", expand=True)
        self.画布.设显示骨架(False)          # 排除骨架干扰，只看考证/推定
        self.根.update()

    def tearDown(self):
        self.根.destroy()

    def _项(self, 标记):
        return [项 for 项 in self.画布.find_all() if 标记 in self.画布.gettags(项)]

    def test_州界郡界可各自独立开关(self):
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示考证郡(True)
        self.根.update()
        self.assertTrue(self._项("考证郡"), "只开郡界时应画出郡界")
        self.assertFalse(self._项("考证州"), "只开郡界时不应出现州界")
        self.画布.设显示考证郡(False)
        self.画布.设显示考证州(True)
        self.根.update()
        self.assertTrue(self._项("考证州"), "只开州界时应画出州界")
        self.assertFalse(self._项("考证郡"), "只开州界时不应出现郡界")
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        self.assertEqual(len(self._项("考证州")), len(self.考证["州"]))
        self.assertEqual(len(self._项("考证郡")), len(self.考证["郡"]))

    def test_同开时州界画在郡界之上(self):
        """郡界带不透明填充，州界若画在下面会被整层盖住 —— 这条是像素采样发现的问题的回归。"""
        if self.考证 is None:
            self.skipTest("本机没有 CHGIS 数据")
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        全部 = self.画布.find_all()
        州位 = [全部.index(项) for 项 in self._项("考证州")]
        郡位 = [全部.index(项) for 项 in self._项("考证郡")]
        self.assertTrue(州位 and 郡位)
        self.assertGreater(min(州位), max(郡位),
                           "州界必须整批排在郡界之后（画布元素顺序＝绘制顺序＝叠放次序）")

    def test_推定层与考证层视觉可区分(self):
        if self.推定 is None:
            self.skipTest("本机没有推定层数据")
        自我 = 地图.地图画布(self.根, self.画布.数据, 骨架数据=None,
                          考证数据=self.考证, 推定数据=self.推定)
        自我.pack(fill="both", expand=True)
        自我.设显示推定(True)
        自我.设显示考证州(True)
        自我.设显示考证郡(True)
        self.根.update()
        推定项 = [项 for 项 in 自我.find_all() if "推定" in 自我.gettags(项)]
        考证项 = [项 for 项 in 自我.find_all()
                if "考证州" in 自我.gettags(项) or "考证郡" in 自我.gettags(项)]
        self.assertTrue(推定项, "推定层应已画出")
        for 项 in 推定项:
            self.assertTrue(自我.itemcget(项, "dash"),
                            "推定层必须用点划线 —— 画成实线会被误读成考证")
            self.assertEqual(自我.itemcget(项, "dash"), "7 3 1 3",
                             f"推定层线型应固定为 7 3 1 3，实际 {自我.itemcget(项, 'dash')}")
        for 项 in 考证项:
            self.assertEqual(自我.itemcget(项, "dash"), "", "考证层必须实线")
        推定色 = {自我.itemcget(项, "outline") for 项 in 推定项}
        考证色 = {自我.itemcget(项, "outline") for 项 in 考证项}
        self.assertEqual(推定色 & 考证色, set(),
                         f"推定与考证的边色不得重叠：推定 {推定色} / 考证 {考证色}")
        自我.destroy()

    def test_推定层图例写明是推定(self):
        if self.推定 is None:
            self.skipTest("本机没有推定层数据")
        self.画布.设显示推定(True)
        self.根.update()
        文字 = " ".join(self.画布.itemcget(项, "text") for 项 in self.画布.find_all()
                      if self.画布.type(项) == "text")
        self.assertIn("推定边界（1820府界归三国郡", 文字)
        self.assertIn("推定，非考证", 文字, "必须直接写明「推定，非考证」")
        self.assertIn("最近邻推得", 文字)
        self.assertIn("无洛阳以东", 文字, "必须写明覆盖局限")

    def test_推定层独立于考证层(self):
        if self.考证 is None or self.推定 is None:
            self.skipTest("本机数据不全")
        self.画布.设显示考证州(True)
        self.画布.设显示考证郡(True)
        self.根.update()
        考证数 = len(self._项("考证州")) + len(self._项("考证郡"))
        self.画布.设显示推定(True)
        self.根.update()
        self.assertEqual(len(self._项("考证州")) + len(self._项("考证郡")), 考证数,
                         "开推定层不得改动考证层")
        推定数 = len(self._项("推定"))
        self.assertGreater(推定数, 0)
        self.画布.设显示考证州(False)
        self.画布.设显示考证郡(False)
        self.根.update()
        self.assertEqual(len(self._项("推定")), 推定数, "关考证层不得影响推定层")

    def test_推定层缺失时优雅降级(self):
        自我 = 地图.地图画布(self.根, self.画布.数据, 骨架数据=None,
                          考证数据=None, 推定数据=None)
        自我.设显示推定(True)
        自我.设显示考证州(True)
        self.根.update()
        self.assertEqual([项 for 项 in 自我.find_all() if "推定" in 自我.gettags(项)], [])
        self.assertIn("不可用", 自我.推定状态())
        self.assertIn("不可用", 自我.考证状态())
        自我.destroy()

    def test_推定数据覆盖说明与性质(self):
        if self.推定 is None:
            self.skipTest("本机没有推定层数据")
        self.assertIn("推定", self.推定["性质"])
        self.assertIn("1820", self.推定["性质"])
        self.assertIn("无洛阳以东", self.推定["覆盖说明"])
        for 条 in self.推定["推定"]:
            self.assertTrue(条["名"], "推定层每条都应有推得的郡名")


if __name__ == "__main__":
    unittest.main(verbosity=2)
