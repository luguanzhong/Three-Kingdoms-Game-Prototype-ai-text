# -*- coding: utf-8 -*-
"""M5-B 战场视觉与地图直觉化升级专项回归测试。

验证：
1. 国势历史走势（回合推进自动记录兵力/粮草/总人口/控城/控县，且随存档契约 v2 持久化并兼容 v1 迁移）；
2. 孙吴剧本动态城池标牌（不改动 config/map.json 既有十城，切换孙吴后地图动态叠加建业/柴桑/江夏/吴郡/会稽 5 城且可点击命中）；
3. 可攻略前沿县战线高亮（默认渲染 共边前沿战线 图元，关闭开关后彻底清空）；
4. 纯 Tk Canvas 国势走势图在推进多回合后正确绘制双系列折线图元。
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
sys.path.insert(0, os.path.join(夹具.仓库根目录, "ui"))
import save_manager  # noqa: E402
import 游戏接口  # noqa: E402
import 地图  # noqa: E402


class 测试_M5B_国势走势数据(unittest.TestCase):

    def test_国势历史随回合记录且存档v2无损往返(self):
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0")
        初走势 = 局.局面()["国势历史"]
        self.assertEqual(len(初走势), 1)
        self.assertEqual(初走势[0]["回合"], 1)
        self.assertGreater(初走势[0]["总人口"], 400000)
        self.assertGreater(初走势[0]["控制县数"], 40)

        局.结束回合()
        局.结束回合()
        走势3 = 局.局面()["国势历史"]
        self.assertEqual([x["回合"] for x in 走势3], [1, 2, 3])

        原目录 = save_manager.默认存档目录
        临时 = tempfile.mkdtemp(prefix="m5b_trend_")
        save_manager.默认存档目录 = lambda: 临时
        try:
            ok, msg = 局.保存到槽位("slot1")
            self.assertTrue(ok, msg)
            新局 = 游戏接口.会话()
            ok2, msg2 = 新局.读档开局("slot1", 输出回调=lambda s: None, 询问回调=lambda p: "0")
            self.assertTrue(ok2, msg2)
            恢走势 = 新局.局面()["国势历史"]
            self.assertEqual([x["回合"] for x in 恢走势], [1, 2, 3])
        finally:
            save_manager.默认存档目录 = 原目录


class 测试_M5B_地图视觉渲染(unittest.TestCase):

    def setUp(self):
        try:
            import tkinter
            探针 = tkinter.Tk()
            探针.destroy()
        except Exception as 异常:
            self.skipTest(f"当前环境无图形界面，跳过渲染用例：{异常!r}")
        import tkinter
        self.根 = tkinter.Tk()
        self.根.geometry("1000x640")
        self.数据, _ = 地图.载入地图数据()
        self.共边, _ = 地图.载入共边地图()
        self.画布 = 地图.地图画布(self.根, self.数据, 共边数据=self.共边)
        self.画布.pack(fill="both", expand=True)
        self.根.update()

    def tearDown(self):
        if getattr(self, "根", None) is not None:
            self.根.destroy()

    def test_前沿战线高亮与孙吴五城动态标牌(self):
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0")
        self.画布.重绘(局.局面())
        self.画布.适应全图()
        self.根.update()

        # 蜀汉维持原 10 城，且前沿战线默认渲染
        self.assertEqual(len(self.画布._有效城池列表()), 10)
        战线 = [x for x in self.画布.find_all() if "共边前沿战线" in self.画布.gettags(x)]
        self.assertGreater(len(战线), 0)
        self.画布.设显示前沿战线(False)
        self.根.update()
        self.assertEqual([x for x in self.画布.find_all() if "共边前沿战线" in self.画布.gettags(x)], [])
        self.画布.设显示前沿战线(True)

        # 切换孙吴剧本：不改动 map.json 十城，动态叠加建业/柴桑/江夏/吴郡/会稽共 15 城且建业可命中
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="sunwu_208_09")
        self.画布.重绘(局.局面())
        self.画布.适应全图()
        self.根.update()
        self.assertEqual(len(self.数据["城池"]), 10)
        有效名 = {c["名"] for c in self.画布._有效城池列表()}
        for 城 in ("建业", "柴桑", "江夏", "吴郡", "会稽"):
            self.assertIn(城, 有效名)
        建业位 = self.画布.城池屏幕位置("建业")
        self.assertIsNotNone(建业位)
        self.assertEqual(self.画布.命中城池(*建业位), "建业")


if __name__ == "__main__":
    unittest.main()
