# -*- coding: utf-8 -*-
"""M4-A2 专项测试：补给线三档确定性战斗/围城修正与「劫粮道」目标敌城断粮 2 回合。"""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import save_manager  # noqa: E402


class M4A2补给线与断粮测试(unittest.TestCase):

    def test_开局三档补给判定与克复前沿县升级为畅通(self):
        游戏 = 夹具.载入游戏()
        # 开局：襄阳/上庸接壤己方 → 前线可及；洛阳/宛城位于纵深 → 断绝
        self.assertEqual(游戏.大城补给状态("襄阳")["状态"], "前线可及")
        self.assertEqual(游戏.大城补给状态("上庸")["状态"], "前线可及")
        self.assertEqual(游戏.大城补给状态("洛阳")["状态"], "断绝")
        self.assertEqual(游戏.大城补给状态("宛城")["状态"], "断绝")

        洛参 = 游戏.计算大城实战参数("洛阳", 10000)
        self.assertEqual(洛参["实战出征兵力"], 7500)
        self.assertFalse(洛参["允许围攻"])
        self.assertEqual(洛参["粮耗系数"], 1.5)
        self.assertEqual(洛参["附加粮耗"], 5)

        # 偏师克复西城后，上庸外围已破 → 补给立即升级为「畅通」，零附加粮耗
        魏延 = 游戏.按姓名查找("魏延")
        成功, _ = 游戏.攻略前沿县("xicheng", 魏延)
        self.assertTrue(成功)
        self.assertEqual(游戏.大城补给状态("上庸")["状态"], "畅通")
        上参 = 游戏.计算大城实战参数("上庸", 10000)
        self.assertEqual(上参["实战出征兵力"], 10000)
        self.assertEqual(上参["粮耗系数"], 1.0)
        self.assertEqual(上参["附加粮耗"], 0)
        self.assertTrue(上参["允许围攻"])

    def test_补给断绝时军事行动禁止发起长期围攻(self):
        游戏 = 夹具.载入游戏()
        # 宛城守军 8000，开局 18000 * 0.6 = 10800；补给断绝后 10800 * 0.75 = 8100（高于围攻线 6400、低于强攻线 12000）
        # 应因「补给断绝」明确禁止长期围攻
        可选 = 游戏.军事可选目标()
        宛序号 = str(可选.index("宛城") + 1)
        夹具.脚本输入(游戏, [宛序号, "1"])
        结果, 输出 = 夹具.捕获输出(游戏.军事行动菜单)
        self.assertFalse(结果)
        self.assertIn("补给断绝", 输出)
        self.assertIsNone(游戏.全局["围攻状态"])

    def test_劫粮道触发敌城断粮两回合且削减守值并跨存档持久(self):
        游戏 = 夹具.载入游戏()
        游戏.情报["粮道情报"] = True
        原守 = 游戏.敌方城池["宛城"]["守军"]
        成功, 文案 = 游戏.计谋_劫粮道("宛城")
        self.assertTrue(成功, 文案)
        self.assertIn("宛城", 文案)
        self.assertIn("断粮2回合", 文案)
        self.assertEqual(游戏.敌方城池["宛城"]["断粮剩余"], 2)

        参 = 游戏.计算大城实战参数("宛城", 10000)
        self.assertEqual(参["实战守军"], int(round(原守 * 0.8)))

        # 存档 v2 往返保留断粮剩余回合
        临时 = 夹具.临时目录("蜀汉M4A2_")
        try:
            self.assertTrue(save_manager.保存游戏(游戏.__dict__, "断粮档", 临时)[0])
            新游 = 夹具.载入游戏()
            self.assertTrue(save_manager.载入游戏(新游.__dict__, "断粮档", 临时)[0])
            self.assertEqual(新游.敌方城池["宛城"]["断粮剩余"], 2)
        finally:
            shutil.rmtree(临时, ignore_errors=True)

        # 结算 2 回合后断粮自然递减至 0 并写入恢复日志
        夹具.捕获输出(游戏.结算回合)
        self.assertEqual(游戏.敌方城池["宛城"]["断粮剩余"], 1)
        夹具.捕获输出(游戏.结算回合)
        self.assertEqual(游戏.敌方城池["宛城"]["断粮剩余"], 0)
        self.assertTrue(any("断粮状态解除" in 行 for 行 in 游戏.全局["事件日志"]))

    def test_围攻粮耗按实时补给系数动态结算(self):
        # 比较同一围攻在「前线可及」(1.2x) 与「畅通」(1.0x) 下的单回合围攻耗粮差异
        甲 = 夹具.载入游戏()
        甲.蜀汉["粮草"] = 200
        甲.全局["围攻状态"] = {"目标": "上庸", "剩余": 3, "领将": "魏延", "出征兵力": 10000}
        夹具.捕获输出(甲.结算回合)
        甲围攻日志 = [行 for 行 in 甲.全局["事件日志"] if "围攻上庸中" in 行]
        self.assertTrue(甲围攻日志)
        self.assertIn("额外耗粮12", 甲围攻日志[0])  # 10 * 1.2 = 12

        乙 = 夹具.载入游戏()
        乙.蜀汉["粮草"] = 200
        乙.疆域控制["县级覆写"]["xicheng"] = "蜀汉"  # 上庸升级为畅通 (1.0x)
        乙.全局["围攻状态"] = {"目标": "上庸", "剩余": 3, "领将": "魏延", "出征兵力": 10000}
        夹具.捕获输出(乙.结算回合)
        乙围攻日志 = [行 for 行 in 乙.全局["事件日志"] if "围攻上庸中" in 行]
        self.assertTrue(乙围攻日志)
        self.assertIn("额外耗粮10", 乙围攻日志[0])  # 10 * 1.0 = 10


if __name__ == "__main__":
    unittest.main(verbosity=2)
