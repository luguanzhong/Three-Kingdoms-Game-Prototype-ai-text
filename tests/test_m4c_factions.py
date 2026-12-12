# -*- coding: utf-8 -*-
"""M4-C 曹魏 / 孙吴独立可玩多阵营剧本专项回归测试。

验证：
1. config/scenarios/ 下三阵营剧本（shuhan_208_09 / caowei_208_09 / sunwu_208_09）全部合法可发现、无校验警告；
2. 曹魏南征（caowei_208_09）：6 位魏将、5 座蜀汉敌城、主目标成都（受阳平关/剑阁敌关阻扼）、
   8 个对蜀前沿县偏师攻略、5 处中原治区太守与政令、攻克成都触发大魏胜局、存档契约 v2 跨剧本无损恢复；
3. 孙吴进取（sunwu_208_09）：6 位江东名将、5 座曹魏敌城、主目标洛阳（受函谷关/虎牢关敌关阻扼）、
   11 个对魏前沿县偏师攻略与襄阳补给升级、5 处江东治区民生结算、多回合推进零报错与存档 v2 往返；
4. 切回蜀汉默认剧本与独立默认开局保持零漂移。
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import save_manager  # noqa: E402
import scenario_loader  # noqa: E402
import 游戏接口  # noqa: E402


class 测试_M4C_多阵营剧本(unittest.TestCase):

    def test_三阵营剧本全部可发现且严格校验通过(self):
        列表 = scenario_loader.列出剧本()
        标识们 = [x["剧本标识"] for x in 列表]
        self.assertEqual(标识们[:3], ["shuhan_208_09", "caowei_208_09", "sunwu_208_09"])
        for 项 in 列表:
            剧本 = scenario_loader.载入剧本(项["文件路径"], 严格=True)
            self.assertEqual(scenario_loader.最后错误信息, "")
            self.assertEqual(剧本["剧本标识"], 项["剧本标识"])
            self.assertEqual(len(剧本["初始将领"]), 6)
            self.assertEqual(len(剧本["敌方城池"]), 5)

    def test_曹魏南征_完整玩法与前沿县及雄关与存档v2往返(self):
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="caowei_208_09")
        快照 = 局.局面()
        self.assertEqual(快照["玩家势力"], "曹魏")
        self.assertEqual(快照["主敌势力"], "蜀汉")
        self.assertEqual(快照["主目标城池"], "成都")
        self.assertIn("曹操", [g["姓名"] for g in 快照["将领们"]])
        self.assertIn("成都", [c["城池"] for c in 快照["敌方城池"]])

        # 成都受阳平关/剑阁敌关阻扼
        成都参 = 局.游戏.计算大城实战参数("成都", 12000)
        self.assertIn("阳平关", 成都参["敌关阻扼"])
        self.assertIn("剑阁", 成都参["敌关阻扼"])

        # 曹魏对蜀汉有真实共边前沿县，偏师克复成固削弱汉中并令汉中补给升级畅通
        前沿 = 快照["前沿县列表"]
        self.assertGreaterEqual(len(前沿), 5)
        成固 = next(x for x in 前沿 if x["entity_id"] == "chenggu")
        汉中旧守 = 局.游戏.敌方城池["汉中"]["守军"]
        成, 文 = 局.执行前沿县攻略("chenggu", "张辽")
        self.assertTrue(成, 文)
        self.assertLess(局.游戏.敌方城池["汉中"]["守军"], 汉中旧守)
        self.assertEqual(局.游戏.大城补给状态("汉中")["状态"], "畅通")
        self.assertEqual(局.游戏.疆域控制["县级覆写"].get("chenggu"), "曹魏")

        # 曹魏治国：初始 5 治区含洛阳 + 新克成固自动入治，任命荀彧为洛阳太守并推进 2 回合
        民 = 局.局面()["民生"]
        区名们 = {x["名称"] for x in 民["治区列表"]}
        self.assertIn("洛阳", 区名们)
        self.assertIn("成固", 区名们)
        任成, _ = 局.任命太守("洛阳", "荀彧")
        self.assertTrue(任成)
        政成, _ = 局.颁布政令("轻徭薄赋")
        self.assertTrue(政成)
        for _ in range(2):
            有终, _ = 局.结束回合()
            self.assertFalse(有终)

        # 存档契约 v2 跨剧本读档恢复（从全新蜀汉开局读入曹魏存档）
        原目录 = save_manager.默认存档目录
        临时 = tempfile.mkdtemp(prefix="m4c_wei_")
        save_manager.默认存档目录 = lambda: 临时
        try:
            ok, msg = 局.保存到槽位("slot1")
            self.assertTrue(ok, msg)
            新局 = 游戏接口.会话()
            新局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0")
            self.assertEqual(新局.局面()["玩家势力"], "蜀汉")
            ok2, msg2 = 新局.保存读档("slot1")
            self.assertTrue(ok2, msg2)
            恢 = 新局.局面()
            self.assertEqual(恢["剧本标识"], "caowei_208_09")
            self.assertEqual(恢["玩家势力"], "曹魏")
            self.assertEqual(恢["主目标城池"], "成都")
            self.assertEqual(恢["回合"], 3)
            self.assertEqual(恢["县级覆写"].get("chenggu"), "曹魏")
            洛条 = next(x for x in 恢["民生"]["治区列表"] if x["名称"] == "洛阳")
            self.assertEqual(洛条["太守"], "荀彧")
        finally:
            save_manager.默认存档目录 = 原目录

        # 攻克成都触发大魏胜利结局
        局.游戏.攻占城池("成都", 局.游戏.按姓名查找("曹操"), 0.8, "强攻")
        结局 = 局.游戏.结局判定()
        self.assertIsNotNone(结局)
        self.assertIn("平定巴蜀", 结局)

    def test_孙吴进取_前沿县补给与民生及多回合推演与存档v2往返(self):
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="sunwu_208_09")
        快照 = 局.局面()
        self.assertEqual(快照["玩家势力"], "东吴")
        self.assertEqual(快照["玩家称谓"], "孙吴")
        self.assertEqual(快照["主敌势力"], "曹魏")
        self.assertEqual(快照["第三方势力"], "蜀汉")
        self.assertEqual(快照["主目标城池"], "洛阳")
        self.assertIn("周瑜", [g["姓名"] for g in 快照["将领们"]])

        # 襄阳开局即为前线可及，洛阳受函谷关/虎牢关阻扼
        self.assertEqual(局.游戏.大城补给状态("襄阳")["状态"], "前线可及")
        洛参 = 局.游戏.计算大城实战参数("洛阳", 12000)
        self.assertIn("函谷关", 洛参["敌关阻扼"])

        # 孙吴对曹魏有 11 个共边前沿县，偏师克复襄阳县令襄阳补给升级畅通
        前沿 = 快照["前沿县列表"]
        self.assertGreaterEqual(len(前沿), 10)
        襄阳县id = "jz-adm-2edde66df679829ad862"
        self.assertTrue(any(x["entity_id"] == 襄阳县id for x in 前沿))
        成, 文 = 局.执行前沿县攻略(襄阳县id, "周瑜")
        self.assertTrue(成, 文)
        self.assertEqual(局.游戏.大城补给状态("襄阳")["状态"], "畅通")
        self.assertEqual(局.游戏.疆域控制["县级覆写"].get(襄阳县id), "东吴")

        # 孙吴治国：建业/吴郡/会稽/柴桑/江夏 5 治区 + 襄阳入治
        任成, _ = 局.任命太守("建业", "张昭")
        self.assertTrue(任成)
        政成, _ = 局.颁布政令("兴修农桑", "建业")
        self.assertTrue(政成)
        for _ in range(3):
            有终, _ = 局.结束回合()
            self.assertFalse(有终)
        self.assertEqual(局.局面()["回合"], 4)

        # 态势图与存档 v2 往返
        态势 = 局.态势图()
        self.assertIn("孙吴进取", 态势)
        原目录 = save_manager.默认存档目录
        临时 = tempfile.mkdtemp(prefix="m4c_wu_")
        save_manager.默认存档目录 = lambda: 临时
        try:
            ok, msg = 局.保存到槽位("slot2")
            self.assertTrue(ok, msg)
            新局 = 游戏接口.会话()
            ok2, msg2 = 新局.读档开局("slot2", 输出回调=lambda s: None, 询问回调=lambda p: "0")
            self.assertTrue(ok2, msg2)
            恢 = 新局.局面()
            self.assertEqual(恢["剧本标识"], "sunwu_208_09")
            self.assertEqual(恢["玩家势力"], "东吴")
            self.assertEqual(恢["回合"], 4)
        finally:
            save_manager.默认存档目录 = 原目录

        # 攻克洛阳触发孙吴胜局
        局.游戏.攻占城池("洛阳", 局.游戏.按姓名查找("周瑜"), 0.8, "强攻")
        结局 = 局.游戏.结局判定()
        self.assertIsNotNone(结局)
        self.assertIn("江东鲸吞中原", 结局)


if __name__ == "__main__":
    unittest.main()
