# -*- coding: utf-8 -*-
"""M6-B 单元测试：经济钱帛体系、甲械工坊、三国特色兵种（无当飞军/虎豹骑/楼船水师）与地形克制。"""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具


class M6B经济与兵种测试(unittest.TestCase):

    def test_初态零回归与三阵营初始钱帛(self):
        游戏 = 夹具.载入游戏()
        self.assertEqual(游戏.经济状态["阵营"], "蜀汉")
        self.assertEqual(游戏.经济状态["钱帛"], 320)
        self.assertEqual(游戏.经济状态["甲械等级"], 0)
        self.assertEqual(游戏.经济状态["特军营数"], 0)

        # 初态下所有大城修正倍率严格为 1.00，强攻减损系数为 1.00（保证既有测试零回归）
        for 城 in 游戏.敌方城池:
            参数 = 游戏.计算大城实战参数(城, 10000)
            self.assertEqual(参数["甲械特军倍率"], 1.0)
            self.assertEqual(参数["强攻减损系数"], 1.0)
            self.assertEqual(参数["兵种说明"], "")

        # 切到曹魏与东吴验证不同初始钱帛与特色兵种名称
        游戏.应用剧本(剧本标识="caowei_208_09")
        self.assertEqual(游戏.经济状态["钱帛"], 460)
        self.assertEqual(游戏.获取经济汇总()["特军名称"], "虎豹骑")

        游戏.应用剧本(剧本标识="sunwu_208_09")
        self.assertEqual(游戏.经济状态["钱帛"], 420)
        self.assertEqual(游戏.获取经济汇总()["特军名称"], "楼船水师")

    def test_商贸限次与籴粮粜粮规则(self):
        游戏 = 夹具.载入游戏()
        原粮 = 游戏.蜀汉["粮草"]
        原钱 = 游戏.经济状态["钱帛"]

        成功, 说明 = 游戏.执行籴粮()
        self.assertTrue(成功, 说明)
        self.assertEqual(游戏.经济状态["钱帛"], 原钱 - 80)
        self.assertEqual(游戏.蜀汉["粮草"], 原粮 + 25)
        self.assertTrue(游戏.经济状态["本回合已行商"])

        # 同回合第二次商贸/军工操作被拒绝
        再试, _ = 游戏.执行粜粮()
        self.assertFalse(再试)
        再铸, _ = 游戏.铸造甲械()
        self.assertFalse(再铸)

        # 结算并推进日期后：商税入账且商贸名额重置
        税前钱 = 游戏.经济状态["钱帛"]
        游戏.结算回合()
        self.assertGreater(游戏.经济状态["钱帛"], 税前钱)
        self.assertGreater(游戏.经济状态["上回商税"], 0)
        游戏.推进日期()
        self.assertFalse(游戏.经济状态["本回合已行商"])

        # 粜粮充库（保留安全余粮下限）
        粮前 = 游戏.蜀汉["粮草"]
        钱前 = 游戏.经济状态["钱帛"]
        粜成, 说明2 = 游戏.执行粜粮()
        self.assertTrue(粜成, 说明2)
        self.assertEqual(游戏.蜀汉["粮草"], 粮前 - 20)
        self.assertEqual(游戏.经济状态["钱帛"], 钱前 + 70)

    def test_蜀汉无当飞军山地与坡度减免及甲械叠加(self):
        游戏 = 夹具.载入游戏()
        # 铸造 1 级甲械（+5%）
        成1, _ = 游戏.铸造甲械()
        self.assertTrue(成1)
        self.assertEqual(游戏.经济状态["甲械等级"], 1)

        # 下回合编练 1 营无当飞军（山地大城 +6%，非山地 +2%）
        游戏.经济状态["本回合已行商"] = False
        成2, _ = 游戏.编练特军()
        self.assertTrue(成2)
        self.assertEqual(游戏.经济状态["特军营数"], 1)

        # 上庸（山地）倍率 = 1 + 0.05 + 0.06 = 1.11；宛城（平原）倍率 = 1 + 0.05 + 0.02 = 1.07
        上庸参 = 游戏.计算大城实战参数("上庸", 10000)
        宛城参 = 游戏.计算大城实战参数("宛城", 10000)
        self.assertAlmostEqual(上庸参["甲械特军倍率"], 1.11, places=4)
        self.assertAlmostEqual(宛城参["甲械特军倍率"], 1.07, places=4)
        self.assertTrue(上庸参["特军触发"])
        self.assertFalse(宛城参["特军触发"])

        # 前沿县山道坡度减免校验
        山地假县 = {"entity_id": "test", "县名": "测试险县", "郡名": "测试郡", "州名": "益州",
                "最小坡度": 12.0, "河谷走廊": False, "守备值": 4200, "关联大城": ""}
        修正 = 游戏.economy.计算前沿县兵种与甲械修正(游戏.经济状态, 山地假县, 游戏.经济配置)
        self.assertAlmostEqual(修正["坡度减免比例"], 0.25, places=4)
        self.assertGreater(修正["偏师战力倍率"], 1.05)

    def test_曹魏虎豹骑与东吴楼船水师地形克制(self):
        游戏 = 夹具.载入游戏()
        游戏.应用剧本(剧本标识="caowei_208_09")
        游戏.经济状态["特军营数"] = 2

        # 曹魏虎豹骑攻江陵（平原/滨水）：+14% 战力且强攻减损 16%（系数 0.84）
        江陵参 = 游戏.计算大城实战参数("江陵", 10000)
        成都参 = 游戏.计算大城实战参数("成都", 10000)
        self.assertAlmostEqual(江陵参["甲械特军倍率"], 1.14, places=4)
        self.assertAlmostEqual(江陵参["强攻减损系数"], 0.84, places=4)
        self.assertTrue(江陵参["特军触发"])
        self.assertAlmostEqual(成都参["甲械特军倍率"], 1.04, places=4)
        self.assertAlmostEqual(成都参["强攻减损系数"], 1.00, places=4)

        # 东吴楼船水师攻襄阳（平原/滨水）vs 宛城（平原）
        游戏.应用剧本(剧本标识="sunwu_208_09")
        游戏.经济状态["特军营数"] = 2
        襄阳参 = 游戏.计算大城实战参数("襄阳", 10000)
        宛城参 = 游戏.计算大城实战参数("宛城", 10000)
        self.assertAlmostEqual(襄阳参["甲械特军倍率"], 1.14, places=4)
        self.assertTrue(襄阳参["特军触发"])
        self.assertAlmostEqual(宛城参["甲械特军倍率"], 1.04, places=4)
        self.assertFalse(宛城参["特军触发"])

        # 东吴楼船水师攻河谷前沿县获得高额战力加成
        河谷县 = {"最小坡度": 2.0, "河谷走廊": True}
        河修正 = 游戏.economy.计算前沿县兵种与甲械修正(游戏.经济状态, 河谷县, 游戏.经济配置)
        self.assertAlmostEqual(河修正["偏师战力倍率"], 1.20, places=4)
        self.assertTrue(河修正["特军触发"])

    def test_存档v2持久化经济状态与旧存档兼容(self):
        游戏 = 夹具.载入游戏()
        存档模块 = 夹具.载入存档模块()
        临时 = 夹具.临时目录("m6b_save_")
        try:
            游戏.铸造甲械()
            游戏.经济状态["本回合已行商"] = False
            游戏.编练特军()
            游戏.经济状态["钱帛"] = 555

            成, 示 = 存档模块.保存游戏(游戏.__dict__, "m6b_slot", 存档目录=临时)
            self.assertTrue(成, 示)

            新局 = 夹具.载入游戏()
            读成, 读示 = 存档模块.载入游戏(新局.__dict__, "m6b_slot", 存档目录=临时)
            self.assertTrue(读成, 读示)
            self.assertEqual(新局.经济状态["钱帛"], 555)
            self.assertEqual(新局.经济状态["甲械等级"], 1)
            self.assertEqual(新局.经济状态["特军营数"], 1)
            self.assertTrue(新局.经济状态["本回合已行商"])
        finally:
            shutil.rmtree(临时, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
