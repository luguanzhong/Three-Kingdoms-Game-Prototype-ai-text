# -*- coding: utf-8 -*-
"""M4-A1 专项测试：战区地理引擎（src/war_geography.py）与偏师攻略前沿县（县级部分占领 + 存档 v2 + 地图联动）。"""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import save_manager  # noqa: E402
import war_geography  # noqa: E402
import 游戏接口  # noqa: E402

sys.path.insert(0, os.path.join(夹具.仓库根目录, "ui"))
import 地图  # noqa: E402


class M4A1前沿县引擎测试(unittest.TestCase):

    def test_地理引擎不依赖ui且开局前沿县严格共边(self):
        源码 = 夹具.读取源码("src/war_geography.py")
        self.assertNotIn("import 地图", 源码)
        self.assertNotIn("import 共边地图", 源码)
        self.assertNotIn("tkinter", 源码)

        游戏 = 夹具.载入游戏()
        前沿 = 游戏.前沿县可选目标()
        ids = {x["entity_id"] for x in 前沿}
        # 开局与蜀汉直接共边的曹魏前沿县应含西城与锡，绝不含远在后方的洛阳或宛
        self.assertIn("xicheng", ids)
        self.assertIn("xi", ids)
        self.assertNotIn("jz-adm-13cc96c81b20a0eda865", ids)  # 宛
        self.assertNotIn("jz-adm-26a379d0a0f049059ea0", ids)  # 洛阳·成睾

    def test_偏师克复西城削弱上庸且同回合限一次下回合重置(self):
        游戏 = 夹具.载入游戏()
        魏延 = 游戏.按姓名查找("魏延")
        旧兵 = 游戏.蜀汉["兵力"]
        旧粮 = 游戏.蜀汉["粮草"]
        上庸旧守 = 游戏.敌方城池["上庸"]["守军"]
        上庸旧粮 = 游戏.敌方城池["上庸"]["粮草"]

        # 越境打洛阳必须被拒
        成功, 提示 = 游戏.攻略前沿县("jz-adm-26a379d0a0f049059ea0", 魏延)
        self.assertFalse(成功)
        self.assertIn("并非与我方共边接壤", 提示)

        # 攻略共边前沿县「西城」应确定性成功并削弱上庸
        成功, 战报 = 游戏.攻略前沿县("xicheng", 魏延)
        self.assertTrue(成功, 战报)
        self.assertIn("西城", 战报)
        self.assertIn("上庸", 战报)
        self.assertLess(游戏.蜀汉["兵力"], 旧兵)
        self.assertEqual(游戏.蜀汉["粮草"], 旧粮 - 游戏.配置["战斗"]["前沿县攻略"]["粮草消耗"])
        self.assertLess(游戏.敌方城池["上庸"]["守军"], 上庸旧守)
        self.assertLess(游戏.敌方城池["上庸"]["粮草"], 上庸旧粮)
        self.assertEqual(游戏.疆域控制["县级覆写"].get("xicheng"), "蜀汉")
        self.assertEqual(游戏.疆域控制["模式"], "county_partial")
        self.assertTrue(游戏.全局["本回合已攻前沿县"])

        # 同回合第二次攻略被拒
        成功2, 提示2 = 游戏.攻略前沿县("xi", 魏延)
        self.assertFalse(成功2)
        self.assertIn("每回合限 1 次", 提示2)

        # 推进日期后下回合重置，可继续攻略相邻前沿县
        游戏.推进日期()
        self.assertFalse(游戏.全局["本回合已攻前沿县"])
        成功3, 战报3 = 游戏.攻略前沿县("xi", 魏延)
        self.assertTrue(成功3, 战报3)
        self.assertEqual(游戏.疆域控制["县级覆写"].get("xi"), "蜀汉")

    def test_兵力或粮草不足时拒绝攻略且不改变状态(self):
        游戏 = 夹具.载入游戏()
        魏延 = 游戏.按姓名查找("魏延")
        游戏.蜀汉["兵力"] = 1000
        成功, 提示 = 游戏.攻略前沿县("xicheng", 魏延)
        self.assertFalse(成功)
        self.assertIn("偏师兵力不足", 提示)
        self.assertEqual(游戏.疆域控制["县级覆写"], {})

        游戏.蜀汉["兵力"] = 18000
        游戏.蜀汉["粮草"] = 5
        成功2, 提示2 = 游戏.攻略前沿县("xicheng", 魏延)
        self.assertFalse(成功2)
        self.assertIn("粮草不足", 提示2)
        self.assertEqual(游戏.疆域控制["县级覆写"], {})

    def test_存档v2往返保留县级占领并联动地图势力与补给线(self):
        临时 = 夹具.临时目录("蜀汉M4A1_")
        原默认 = save_manager.默认存档目录
        save_manager.默认存档目录 = lambda: 临时
        try:
            局 = 游戏接口.会话()
            局.新开局(输出回调=lambda 文本: None, 询问回调=lambda 提示: "0")
            预览 = 局.预览前沿县攻略("xicheng")
            self.assertIsNotNone(预览)
            self.assertTrue(预览["可克"])

            成功, 战报 = 局.执行前沿县攻略("xicheng")
            self.assertTrue(成功, 战报)
            局面1 = 局.局面()
            self.assertEqual(局面1["县级覆写"].get("xicheng"), "蜀汉")

            # 验证地图势力视图与补给线实时联动：西城归蜀，补给线畅通直抵西城
            图层, _ = 地图.载入共边地图()
            self.assertEqual(图层.计算势力归属(局面1).get("xicheng"), "蜀汉")
            补给 = 图层.评估补给线("xicheng", 局面=局面1)
            self.assertEqual(补给["状态"], "畅通")

            # 存档 v2 往返后，县级占领与上庸削弱后的守军必须完整保留
            上庸守 = next(c["守军"] for c in 局面1["敌方城池"] if c["城池"] == "上庸")
            self.assertTrue(局.保存到槽位("slot1")[0])
            局2 = 游戏接口.会话()
            self.assertTrue(局2.读档开局("slot1", 输出回调=lambda 文本: None, 询问回调=lambda 提示: "0")[0])
            局面2 = 局2.局面()
            self.assertEqual(局面2["县级覆写"].get("xicheng"), "蜀汉")
            self.assertEqual(next(c["守军"] for c in 局面2["敌方城池"] if c["城池"] == "上庸"), 上庸守)
        finally:
            save_manager.默认存档目录 = 原默认
            shutil.rmtree(临时, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
