# -*- coding: utf-8 -*-
"""M4-B 专项测试：治国与民生系统（人口、农桑、郡太守任命、新占区归顺度、三项政令与存档 v2）。"""
import json
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import governance  # noqa: E402
import save_manager  # noqa: E402


class M4B治国民生测试(unittest.TestCase):

    def test_民生模块不依赖ui且开局五处核心治区配置加载无警告(self):
        源码 = 夹具.读取源码("src/governance.py")
        self.assertNotIn("tkinter", 源码)
        self.assertNotIn("import 地图", 源码)
        配置 = governance.载入民生配置()
        self.assertEqual(governance.最后错误信息, "")
        self.assertEqual(len(配置["初始治区"]), 5)

        游戏 = 夹具.载入游戏()
        汇 = 游戏.获取民生汇总()
        self.assertEqual(汇["总人口"], 515000)
        self.assertEqual(len(汇["治区列表"]), 5)
        self.assertFalse(汇["本回合已施政"])

    def test_任命太守调任与回合征税兴农安民确定性结算(self):
        游戏 = 夹具.载入游戏()
        成功, 提示 = 游戏.任命治区太守("成都", "诸葛亮")
        self.assertTrue(成功, 提示)
        self.assertEqual(游戏.治国状态["治区"]["成都"]["太守"], "诸葛亮")

        # 调任至汉中应自动解除成都兼任
        成功2, 提示2 = 游戏.任命治区太守("汉中", "诸葛亮")
        self.assertTrue(成功2, 提示2)
        self.assertIn("自动调离", 提示2)
        self.assertIsNone(游戏.治国状态["治区"]["成都"]["太守"])
        self.assertEqual(游戏.治国状态["治区"]["汉中"]["太守"], "诸葛亮")

        # 结算回合：诸葛亮（内政 9 >= 6）应为汉中征收税粮、农桑+1、归顺度提升
        旧农 = 游戏.治国状态["治区"]["汉中"]["农桑"]
        旧归 = 游戏.治国状态["治区"]["汉中"]["归顺度"]
        夹具.捕获输出(游戏.结算回合)
        self.assertEqual(游戏.治国状态["治区"]["汉中"]["农桑"], 旧农 + 1)
        self.assertGreater(游戏.治国状态["治区"]["汉中"]["归顺度"], 旧归)
        self.assertTrue(any("郡县税粮" in 行 for 行 in 游戏.全局["事件日志"]))

    def test_三项治国政令每回合限一次下回合重置(self):
        游戏 = 夹具.载入游戏()
        旧农 = 游戏.治国状态["治区"]["成都"]["农桑"]
        旧口 = 游戏.治国状态["治区"]["成都"]["人口"]
        成功, 文案 = 游戏.颁布治国政令("兴修农桑", "成都")
        self.assertTrue(成功, 文案)
        self.assertEqual(游戏.治国状态["治区"]["成都"]["农桑"], 旧农 + 8)
        self.assertGreater(游戏.治国状态["治区"]["成都"]["人口"], 旧口)
        self.assertTrue(游戏.治国状态["本回合已施政"])

        # 同回合第二次施政被拒
        成功2, 提示2 = 游戏.颁布治国政令("轻徭薄赋")
        self.assertFalse(成功2)
        self.assertIn("每回合限施政 1 次", 提示2)

        # 推进日期后重置，可施「轻徭薄赋」
        游戏.推进日期()
        self.assertFalse(游戏.治国状态["本回合已施政"])
        旧江归 = 游戏.治国状态["治区"]["江陵"]["归顺度"]
        成功3, 文案3 = 游戏.颁布治国政令("轻徭薄赋")
        self.assertTrue(成功3, 文案3)
        self.assertEqual(游戏.治国状态["治区"]["江陵"]["归顺度"], min(100, 旧江归 + 6))

    def test_新占前沿县与大城入治低归顺衰减与安抚及存档v2往返(self):
        游戏 = 夹具.载入游戏()
        魏延 = 游戏.按姓名查找("魏延")
        # 克复前沿县「西城」自动登记入治区（归顺度 55 < 60）
        成功, _ = 游戏.攻略前沿县("xicheng", 魏延)
        self.assertTrue(成功)
        self.assertIn("西城", 游戏.治国状态["治区"])
        self.assertEqual(游戏.治国状态["治区"]["西城"]["归顺度"], 55)

        # 无太守理政时，低归顺治区每回合缓慢衰减 -1 并出警示
        夹具.捕获输出(游戏.结算回合)
        self.assertEqual(游戏.治国状态["治区"]["西城"]["归顺度"], 54)
        self.assertTrue(any("民生警示" in 行 and "西城" in 行 for 行 in 游戏.全局["事件日志"]))

        # 颁布「安抚归顺」可大幅提升归顺度（54 → 74）并跨存档 v2 持久
        游戏.推进日期()
        成功2, _ = 游戏.颁布治国政令("安抚归顺", "西城")
        self.assertTrue(成功2)
        self.assertEqual(游戏.治国状态["治区"]["西城"]["归顺度"], 74)

        临时 = 夹具.临时目录("蜀汉M4B_")
        try:
            self.assertTrue(save_manager.保存游戏(游戏.__dict__, "民生档", 临时)[0])
            新游 = 夹具.载入游戏()
            self.assertTrue(save_manager.载入游戏(新游.__dict__, "民生档", 临时)[0])
            self.assertEqual(新游.治国状态["治区"]["西城"]["归顺度"], 74)

            # 验证不含治国状态的 v1 历史存档仍可顺利读取迁移
            路径 = save_manager.存档路径("民生档", 临时)
            with open(路径, "r", encoding="utf-8") as 文件:
                数据 = json.load(文件)
            数据["存档版本"] = 1
            for k in ("剧本", "疆域控制", "多势力扩展", "治国状态"):
                数据.pop(k, None)
            with open(save_manager.存档路径("旧v1民生", 临时), "w", encoding="utf-8") as 文件:
                json.dump(数据, 文件, ensure_ascii=False)
            旧读游 = 夹具.载入游戏()
            成功3, 提示3 = save_manager.载入游戏(旧读游.__dict__, "旧v1民生", 临时)
            self.assertTrue(成功3, 提示3)
            self.assertIn("自动迁移至版本 2", 提示3)
        finally:
            shutil.rmtree(临时, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
