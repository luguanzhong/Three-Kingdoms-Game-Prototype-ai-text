# -*- coding: utf-8 -*-
"""M4-A3 专项测试：战区 6 座核心雄关实体化、据关阻滞 / 敌关阻扼、存档 v2 与 v0.4.0 版本升级。"""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import save_manager  # noqa: E402


class M4A3核心雄关测试(unittest.TestCase):

    def test_六座核心雄关初态与版本号v040及存档v2持久(self):
        游戏 = 夹具.载入游戏()
        self.assertIn(游戏.游戏版本, ("v0.4.0", "v0.5.0", "v0.6.0"))
        雄关 = {g["名称"]: g["归属"] for g in 游戏.核心雄关状态()}
        self.assertEqual(len(雄关), 6)
        self.assertEqual(雄关["阳平关"], "蜀汉")
        self.assertEqual(雄关["剑阁"], "蜀汉")
        self.assertEqual(雄关["白帝城·夔门"], "蜀汉")
        self.assertNotEqual(雄关["函谷关"], "蜀汉")
        self.assertNotEqual(雄关["虎牢关"], "蜀汉")

        临时 = 夹具.临时目录("蜀汉M4A3_")
        try:
            self.assertTrue(save_manager.保存游戏(游戏.__dict__, "雄关档", 临时)[0])
            新游 = 夹具.载入游戏()
            self.assertTrue(save_manager.载入游戏(新游.__dict__, "雄关档", 临时)[0])
            self.assertEqual(新游.疆域控制["关隘状态"].get("阳平关"), "蜀汉")
            self.assertEqual(新游.疆域控制["关隘状态"].get("虎牢关"), "曹魏")
        finally:
            shutil.rmtree(临时, ignore_errors=True)

    def test_汉中据险触发阳平关阻滞削减魏军进攻兵力25百分比(self):
        # 对比同一曹魏进攻：未据险 vs 驻守险关+据险（阳平关阻滞 -25%）
        甲 = 夹具.载入游戏()
        甲.曹魏["兵力"] = 80000  # 原始进攻 16000
        甲魏延 = 甲.按姓名查找("魏延")
        甲魏延["任务"] = "驻守险关"
        甲魏延["据险"] = False
        夹具.捕获输出(甲.曹魏进攻结算)
        甲日志 = "\n".join(甲.全局["事件日志"])
        self.assertNotIn("据关阻滞", 甲日志)

        乙 = 夹具.载入游戏()
        乙.曹魏["兵力"] = 80000  # 原始进攻 16000 → 阳平关阻滞 -25% → 12000
        乙魏延 = 乙.按姓名查找("魏延")
        乙魏延["任务"] = "驻守险关"
        乙魏延["据险"] = True
        夹具.捕获输出(乙.曹魏进攻结算)
        乙日志 = "\n".join(乙.全局["事件日志"])
        self.assertIn("据关阻滞", 乙日志)
        self.assertIn("阳平关", 乙日志)
        self.assertIn("16000→12000", 乙日志)

    def test_江陵据险触发白帝城夔门阻滞削减东吴偷袭兵力(self):
        游戏 = 夹具.载入游戏()
        关羽 = 游戏.按姓名查找("关羽")
        关羽["任务"] = "驻守险关"
        关羽["据险"] = True
        夹具.捕获输出(游戏.东吴背刺结算)
        日志 = "\n".join(游戏.全局["事件日志"])
        self.assertIn("据关阻滞", 日志)
        self.assertIn("白帝城·夔门", 日志)

    def test_洛阳敌关阻扼增防增损与克复虎牢关后立即解除(self):
        游戏 = 夹具.载入游戏()
        原守 = 游戏.敌方城池["洛阳"]["守军"]  # 12000
        阻参 = 游戏.计算大城实战参数("洛阳", 20000)
        self.assertEqual(set(阻参["敌关阻扼"]), {"函谷关", "虎牢关"})
        self.assertEqual(阻参["敌关增防比例"], 0.15)
        self.assertEqual(阻参["敌关增损比例"], 0.15)
        self.assertEqual(阻参["实战守军"], int(round(原守 * 1.15)))

        # 克复虎牢关所在县「京」（jz-adm-2e13f84cfce2bf47f2a3）后，虎牢关易手且敌关阻扼立即解除
        游戏.疆域控制["县级覆写"]["jz-adm-2e13f84cfce2bf47f2a3"] = "蜀汉"
        雄关 = {g["名称"]: g["归属"] for g in 游戏.核心雄关状态()}
        self.assertEqual(雄关["虎牢关"], "蜀汉")
        解参 = 游戏.计算大城实战参数("洛阳", 20000)
        self.assertEqual(解参["敌关阻扼"], [])
        self.assertEqual(解参["敌关增防比例"], 0.0)
        self.assertEqual(解参["实战守军"], 原守)


if __name__ == "__main__":
    unittest.main(verbosity=2)
