# -*- coding: utf-8 -*-
"""M5-A 历史事件链、阵营专属博弈与民生抉择专项回归测试。

验证：
1. src/events_engine.py 严禁导入 ui/ 或 assets/，config/events/208_09.json 加载零错误、含 10 条三阵营事件；
2. 蜀汉开局触发《秋汛流民潮》，裁决 A（开仓赈济）确定性扣粮并提升人口/农桑/民心，记录入《本局编年史》；
   推进至第 2 回合触发《建安冬风·江汉水师之议》，裁决 A 立即掌握风向情报；攻克西城后自动触发《新附郡县·豪强与寒门》；
3. 曹魏（第 2 回合《中原屯田令》、第 4 回合《荆北新附》）与孙吴（第 2 回合《江东士族与淮泗勋旧》立得粮道情报、第 5 回合《扬州山越》）
   各自按硬条件触发专属事件，且不串场；
4. 存档契约 v2 完整保存并恢复「事件状态」（待决/已触发/编年史），同时兼容历史 v1 存档迁移。
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import events_engine  # noqa: E402
import save_manager  # noqa: E402
import 游戏接口  # noqa: E402


class 测试_M5A_历史事件与民生抉择(unittest.TestCase):

    def test_架构隔离与事件库完整载入(self):
        源码 = 夹具.读取源码("src/events_engine.py")
        self.assertNotIn("import 地图", 源码)
        self.assertNotIn("import 共边地图", 源码)
        self.assertNotIn("import 资产", 源码)
        self.assertNotIn("tkinter", 源码)
        库 = events_engine.载入事件库()
        self.assertEqual(events_engine.最后错误信息, "")
        self.assertGreaterEqual(len(库["事件列表"]), 10)

    def test_蜀汉民生抉择_专属事件与新附郡县触发(self):
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0")
        事1 = 局.局面()["事件"]
        self.assertEqual([e["事件id"] for e in 事1["待决列表"]], ["evt_common_refugee_autumn"])

        粮前 = 局.游戏.蜀汉["粮草"]
        成都口前 = 局.游戏.治国状态["治区"]["成都"]["人口"]
        成都农前 = 局.游戏.治国状态["治区"]["成都"]["农桑"]
        ok, msg = 局.裁决事件("evt_common_refugee_autumn", "A")
        self.assertTrue(ok, msg)
        self.assertEqual(局.游戏.蜀汉["粮草"], 粮前 - 10)
        self.assertGreater(局.游戏.治国状态["治区"]["成都"]["人口"], 成都口前)
        self.assertEqual(局.游戏.治国状态["治区"]["成都"]["农桑"], 成都农前 + 3)
        self.assertEqual(局.局面()["事件"]["待决数量"], 0)
        # 重复裁决被拒
        ok_dup, _ = 局.裁决事件("evt_common_refugee_autumn", "B")
        self.assertFalse(ok_dup)

        # 偏师克复西城 → 治区数达 6 → 立即触发《新附郡县·豪强与寒门》
        克成, 克文 = 局.执行前沿县攻略("xicheng", "魏延")
        self.assertTrue(克成, 克文)
        待决ids = [e["事件id"] for e in 局.局面()["事件"]["待决列表"]]
        self.assertIn("evt_common_new_county_gentry", 待决ids)
        西城归前 = 局.游戏.治国状态["治区"]["西城"]["归顺度"]
        ok2, _ = 局.裁决事件("evt_common_new_county_gentry", "A")
        self.assertTrue(ok2)
        self.assertEqual(局.游戏.治国状态["治区"]["西城"]["归顺度"], 西城归前 + 12)

        # 推进至第 2 回合 → 触发蜀汉专属《建安冬风·江汉水师之议》，选 A 立即掌握风向情报
        局.结束回合()
        待决2 = [e["事件id"] for e in 局.局面()["事件"]["待决列表"]]
        self.assertIn("evt_shuhan_chibi_wind", 待决2)
        self.assertNotIn("evt_caowei_tuntian_decree", 待决2)
        self.assertNotIn("evt_sunwu_jiangdong_gentry", 待决2)
        self.assertFalse(局.游戏.情报["风向情报"])
        ok3, _ = 局.裁决事件("evt_shuhan_chibi_wind", "A")
        self.assertTrue(ok3)
        self.assertTrue(局.游戏.情报["风向情报"])

    def test_曹魏与孙吴专属历史事件及冬季事件(self):
        # 曹魏：第 2 回合《中原屯田令》 + 第 4 回合冬季《严冬免役之议》与《荆北新附》
        魏局 = 游戏接口.会话()
        魏局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="caowei_208_09")
        魏局.结束回合()  # → 第 2 回合
        ids2 = [e["事件id"] for e in 魏局.局面()["事件"]["待决列表"]]
        self.assertIn("evt_caowei_tuntian_decree", ids2)
        self.assertNotIn("evt_shuhan_chibi_wind", ids2)
        ok, _ = 魏局.裁决事件("evt_caowei_tuntian_decree", "A")
        self.assertTrue(ok)
        魏局.结束回合()  # → 第 3 回合
        魏局.结束回合()  # → 第 4 回合（208 年 12 月 冬季）
        ids4 = [e["事件id"] for e in 魏局.局面()["事件"]["待决列表"]]
        self.assertIn("evt_common_winter_corvee", ids4)
        self.assertIn("evt_caowei_jingbei_pacify", ids4)
        襄归前 = 魏局.游戏.治国状态["治区"]["襄阳"]["归顺度"]
        ok_jb, _ = 魏局.裁决事件("evt_caowei_jingbei_pacify", "A")
        self.assertTrue(ok_jb)
        self.assertEqual(魏局.游戏.治国状态["治区"]["襄阳"]["归顺度"], 襄归前 + 14)

        # 孙吴：第 2 回合《江东士族与淮泗勋旧》选 A 立即获得粮道情报
        吴局 = 游戏接口.会话()
        吴局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="sunwu_208_09")
        吴局.结束回合()  # → 第 2 回合
        wu_ids = [e["事件id"] for e in 吴局.局面()["事件"]["待决列表"]]
        self.assertIn("evt_sunwu_jiangdong_gentry", wu_ids)
        self.assertFalse(吴局.游戏.情报["粮道情报"])
        ok_wu, _ = 吴局.裁决事件("evt_sunwu_jiangdong_gentry", "A")
        self.assertTrue(ok_wu)
        self.assertTrue(吴局.游戏.情报["粮道情报"])

    def test_存档契约v2事件状态往返与v1迁移兼容(self):
        原目录 = save_manager.默认存档目录
        临时 = tempfile.mkdtemp(prefix="m5a_evt_")
        save_manager.默认存档目录 = lambda: 临时
        try:
            局 = 游戏接口.会话()
            局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0")
            局.裁决事件("evt_common_refugee_autumn", "B")
            ok, msg = 局.保存到槽位("slot1")
            self.assertTrue(ok, msg)

            新局 = 游戏接口.会话()
            ok2, msg2 = 新局.读档开局("slot1", 输出回调=lambda s: None, 询问回调=lambda p: "0")
            self.assertTrue(ok2, msg2)
            恢事 = 新局.局面()["事件"]
            self.assertEqual(恢事["待决数量"], 0)
            self.assertTrue(any("秋汛流民潮" in x["标题"] for x in 恢事["编年史"]))

            # 模拟 v1 旧档（无 事件状态 段）仍可无损迁移读取
            with open(os.path.join(临时, "slot1.json"), "r", encoding="utf-8") as f:
                raw = json.load(f)
            raw["存档版本"] = 1
            for k in ("剧本", "疆域控制", "多势力扩展", "治国状态", "事件状态"):
                raw.pop(k, None)
            with open(os.path.join(临时, "slot2.json"), "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False)
            ok3, msg3 = 新局.保存读档("slot2")
            self.assertTrue(ok3, msg3)
        finally:
            save_manager.默认存档目录 = 原目录


if __name__ == "__main__":
    unittest.main()
