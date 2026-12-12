# -*- coding: utf-8 -*-
"""M3 专项测试：剧本数据化（scenario_loader）、公共规则内核解耦（engine_rules）与存档契约 v2/v1 兼容。"""
import json
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import config_loader  # noqa: E402
import engine_rules  # noqa: E402
import save_manager  # noqa: E402
import scenario_loader  # noqa: E402


class 剧本加载与隔离测试(unittest.TestCase):

    def test_默认蜀汉剧本无警告加载且与内置基线等价(self):
        剧本 = scenario_loader.载入剧本(严格=True)
        self.assertEqual(scenario_loader.最后错误信息, "")
        self.assertEqual(剧本["剧本标识"], "shuhan_208_09")
        self.assertEqual(剧本["历史切面"], "208-09")
        self.assertEqual(剧本["默认阵营"], "蜀汉")
        self.assertEqual(剧本["时序"]["总回合数"], 20)
        self.assertEqual(剧本["势力初态"]["蜀汉"]["兵力"], 18000)
        self.assertEqual(len(剧本["初始将领"]), 6)

    def test_两次载入返回独立深拷贝不共享可变状态(self):
        甲 = scenario_loader.载入剧本()
        乙 = scenario_loader.载入剧本()
        甲["势力初态"]["蜀汉"]["兵力"] = 999
        甲["初始将领"][0]["姓名"] = "改动"
        甲["初始全局"]["事件日志"].append("污染")
        self.assertEqual(乙["势力初态"]["蜀汉"]["兵力"], 18000)
        self.assertEqual(乙["初始将领"][0]["姓名"], "关羽")
        self.assertEqual(乙["初始全局"]["事件日志"], [])

    def test_非法剧本非严格回退与严格抛错(self):
        目录 = 夹具.临时目录("蜀汉剧本坏_")
        try:
            坏路径 = os.path.join(目录, "bad.json")
            with open(坏路径, "w", encoding="utf-8") as 文件:
                json.dump({"剧本标识": "broken"}, 文件, ensure_ascii=False)
            回退 = scenario_loader.载入剧本(剧本路径=坏路径, 严格=False)
            self.assertEqual(回退["剧本标识"], "shuhan_208_09")
            self.assertTrue(bool(scenario_loader.最后错误信息))
            with self.assertRaises(ValueError):
                scenario_loader.载入剧本(剧本路径=坏路径, 严格=True)
        finally:
            shutil.rmtree(目录, ignore_errors=True)

    def test_列出剧本可发现蜀汉20809剧本(self):
        列表 = scenario_loader.列出剧本()
        标识们 = [项["剧本标识"] for 项 in 列表]
        self.assertIn("shuhan_208_09", 标识们)


class 公共规则内核解耦测试(unittest.TestCase):

    def test_公共规则内核可脱离蜀汉全局独立推演(self):
        配置 = config_loader.载入配置()
        self.assertEqual(engine_rules.格式化日期(208, 9), "建安十三年九月")
        self.assertEqual(engine_rules.推进月历(208, 12, 配置["季节"]["季节月份"]), (209, 1, "冬季"))
        self.assertEqual(engine_rules.计算有效兵力(10000, 20, 配置["兵种"]["精锐"]), 12000)
        # 模拟未来其他阵营/自定义城池集合调用无状态规则
        自定义敌城 = {"江陵": {"归属": "曹魏"}, "许昌": {"归属": "曹魏"}}
        self.assertFalse(engine_rules.判定目标可攻(自定义敌城, 粮道前置城池=("江陵",), 己方势力="东吴"))
        自定义敌城["江陵"]["归属"] = "东吴"
        self.assertTrue(engine_rules.判定目标可攻(自定义敌城, 粮道前置城池=("江陵",), 己方势力="东吴"))

    def test_蜀汉突围模块委托与公共内核完全等价(self):
        游戏 = 夹具.载入游戏()
        配置 = 游戏.配置
        self.assertEqual(游戏.剧本警告, "")
        self.assertEqual(游戏.当前剧本["剧本标识"], "shuhan_208_09")
        self.assertEqual(
            游戏.计算强攻判定(12000, 7000),
            engine_rules.判定强攻(12000, 7000, 配置["战斗"]["强攻"]),
        )
        self.assertEqual(
            游戏.计算势力值("蜀汉"),
            engine_rules.计算综合势力值(
                "蜀汉", 游戏.蜀汉, 游戏.曹魏, 游戏.蜀汉固有城池,
                游戏.敌方城池, 游戏.将领们, 配置["外交"]["势力值"],
            ),
        )


class 存档契约V2与V1迁移测试(unittest.TestCase):

    def setUp(self):
        self.目录 = 夹具.临时目录("蜀汉存档V2_")

    def tearDown(self):
        shutil.rmtree(self.目录, ignore_errors=True)

    def test_新存档写出版本2且保留县级疆域与多势力扩展字段(self):
        游戏 = 夹具.载入游戏()
        游戏.疆域控制 = {
            "模式": "county_partial",
            "县级覆写": {"xicheng": "蜀汉"},
            "部分占领": {"汉中郡": {"蜀汉": 5, "曹魏": 1}},
        }
        游戏.多势力扩展 = {
            "已激活势力": ["蜀汉", "曹魏", "东吴", "群雄"],
            "外交关系扩展": {"蜀汉-东吴": "盟约"},
        }
        成功, _ = save_manager.保存游戏(游戏.__dict__, "v2测试", self.目录)
        self.assertTrue(成功)

        路径 = save_manager.存档路径("v2测试", self.目录)
        with open(路径, "r", encoding="utf-8") as 文件:
            原始 = json.load(文件)
        self.assertEqual(原始["存档版本"], 2)
        self.assertEqual(原始["剧本"]["标识"], "shuhan_208_09")
        self.assertEqual(原始["疆域控制"]["县级覆写"]["xicheng"], "蜀汉")
        self.assertEqual(原始["多势力扩展"]["已激活势力"], ["蜀汉", "曹魏", "东吴", "群雄"])
        self.assertEqual(save_manager.校验存档(原始), [])

        # 新实例读回后扩展字段保持一致
        新游戏 = 夹具.载入游戏()
        成功, 提示 = save_manager.载入游戏(新游戏.__dict__, "v2测试", self.目录)
        self.assertTrue(成功, 提示)
        self.assertEqual(新游戏.疆域控制["县级覆写"], {"xicheng": "蜀汉"})
        self.assertEqual(新游戏.多势力扩展["外交关系扩展"], {"蜀汉-东吴": "盟约"})

    def test_v1历史存档可自动迁移至v2且不改写磁盘原文件(self):
        游戏 = 夹具.载入游戏()
        游戏.回合计数 = 5
        游戏.蜀汉["兵力"] = 19500
        数据 = save_manager.采集状态(游戏.__dict__)
        # 构造纯正 v1 存档：版本号 1 且无 v2 扩展键
        数据["存档版本"] = 1
        for 键 in ("剧本", "疆域控制", "多势力扩展"):
            数据.pop(键, None)
        路径 = save_manager.存档路径("旧v1", self.目录)
        with open(路径, "w", encoding="utf-8") as 文件:
            json.dump(数据, 文件, ensure_ascii=False, indent=2)

        新游戏 = 夹具.载入游戏()
        成功, 提示 = save_manager.载入游戏(新游戏.__dict__, "旧v1", self.目录)
        self.assertTrue(成功, 提示)
        self.assertIn("自动迁移至版本 2", 提示)
        self.assertEqual(新游戏.回合计数, 5)
        self.assertEqual(新游戏.蜀汉["兵力"], 19500)
        self.assertEqual(新游戏.疆域控制["模式"], "city_derived")
        self.assertIn("蜀汉", 新游戏.多势力扩展["已激活势力"])
        # 确认磁盘上的 v1 存档文件未被悄悄覆盖
        with open(路径, "r", encoding="utf-8") as 文件:
            盘上 = json.load(文件)
        self.assertEqual(盘上["存档版本"], 1)

    def test_v2扩展段类型损坏会被校验捕获(self):
        游戏 = 夹具.载入游戏()
        数据 = save_manager.采集状态(游戏.__dict__)
        数据["疆域控制"] = "非法字符串"
        错误 = save_manager.校验存档(数据)
        self.assertTrue(any("疆域控制" in e for e in 错误))


if __name__ == "__main__":
    unittest.main(verbosity=2)
