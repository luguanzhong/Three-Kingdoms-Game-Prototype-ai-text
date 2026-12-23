# -*- coding: utf-8 -*-
"""方向 3 专项测试：跨三代 8 套完整剧本（补齐 219 曹魏/孙吴 + 228 曹魏）与跨局持久化《九州功业榜》。

验证：
1. 全部 8 套剧本按 (历史切面, 阵营次序) 严格排序发现且全部通过严格契约校验（每套 6 名将、5 敌城）；
2. caowei_219_08（襄樊解围）、sunwu_219_08（白衣渡江）、caowei_228_02（太和二年二月·关陇御蜀）各自开局、
   前沿县、专属事件与不串场校验全部通过；
3. src/achievements.py 零第三方依赖、零 ui/assets 依赖、确定性点亮局中与结局勋章并无损持久化至隔离目录。
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import achievements  # noqa: E402
import save_manager  # noqa: E402
import scenario_loader  # noqa: E402
import 游戏接口  # noqa: E402


class 测试_方向3_八剧本与九州功业榜(unittest.TestCase):

    def test_八套剧本按年代阵营发现且全部严格校验(self):
        列表 = scenario_loader.列出剧本()
        标识们 = [x["剧本标识"] for x in 列表]
        self.assertEqual(
            标识们,
            [
                "shuhan_208_09", "caowei_208_09", "sunwu_208_09",
                "shuhan_219_08", "caowei_219_08", "sunwu_219_08",
                "shuhan_228_02", "caowei_228_02",
            ],
        )
        for 项 in 列表:
            剧 = scenario_loader.载入剧本(项["文件路径"], 严格=True)
            self.assertEqual(scenario_loader.最后错误信息, "")
            self.assertEqual(len(剧["初始将领"]), 6)
            self.assertEqual(len(剧["敌方城池"]), 5)

    def test_219魏吴与228曹魏三套新剧本开局格局与专属事件(self):
        # 1. caowei_219_08 襄樊解围
        局1 = 游戏接口.会话()
        局1.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="caowei_219_08")
        快1 = 局1.局面()
        self.assertEqual(快1["日期"], "建安二十四年八月")
        self.assertEqual(快1["玩家势力"], "曹魏")
        self.assertEqual(快1["主目标城池"], "成都")
        待1 = {e["事件id"] for e in 快1["事件"]["待决列表"]}
        self.assertIn("evt_219_wei_xuhuang_relief", 待1)
        self.assertNotIn("evt_219_wu_white_robe", 待1)
        self.assertIn("江陵", 局1.游戏.计谋可劝目标())

        # 2. sunwu_219_08 白衣渡江
        局2 = 游戏接口.会话()
        局2.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="sunwu_219_08")
        快2 = 局2.局面()
        self.assertEqual(快2["玩家势力"], "东吴")
        self.assertEqual(快2["主敌势力"], "蜀汉")
        self.assertEqual(快2["主目标城池"], "成都")
        待2 = {e["事件id"] for e in 快2["事件"]["待决列表"]}
        self.assertIn("evt_219_wu_white_robe", 待2)
        self.assertTrue(any(f["entity_id"] == "jz-adm-289922721c7a4f769798" for f in 快2["前沿县列表"]))
        self.assertIn("江陵", 局2.游戏.计谋可劝目标())

        # 3. caowei_228_02 太和二年·关陇御蜀
        局3 = 游戏接口.会话()
        局3.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="caowei_228_02")
        快3 = 局3.局面()
        self.assertEqual(快3["日期"], "太和二年二月")
        self.assertEqual(快3["季节"], "春季")
        self.assertEqual(快3["玩家势力"], "曹魏")
        待3 = {e["事件id"] for e in 快3["事件"]["待决列表"]}
        self.assertIn("evt_228_wei_mengda_blitz", 待3)
        self.assertEqual(sum(1 for v in (快3.get("县级覆写") or {}).values() if v == "东吴"), 25)
        self.assertTrue(any(f["entity_id"] == "chenggu" for f in 快3["前沿县列表"]))

    def test_九州功业榜架构隔离_勋章点亮与跨局持久化(self):
        源码 = 夹具.读取源码("src/achievements.py")
        self.assertNotIn("tkinter", 源码)
        self.assertNotIn("import 地图", 源码)
        self.assertNotIn("import 资产", 源码)

        原目录 = save_manager.默认存档目录
        临时 = tempfile.mkdtemp(prefix="dir3_hall_")
        save_manager.默认存档目录 = lambda: 临时
        try:
            初 = achievements.功业汇总()
            self.assertEqual(初["已获勋章数"], 0)
            self.assertEqual(初["勋章总数"], 8)
            self.assertEqual(初["剧本总数"], 8)

            # 第 1 局：蜀汉 208 偏师克西城（逐县拓土）+ 攻克洛阳达成大捷（兴复汉室）
            局 = 游戏接口.会话()
            局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="shuhan_208_09")
            ok_f, _ = 局.执行前沿县攻略("xicheng", "魏延")
            self.assertTrue(ok_f)
            局.游戏.攻占城池("洛阳", 局.游戏.按姓名查找("魏延"), 0.8, "强攻")
            有终, 结 = 局.结束回合()
            self.assertTrue(有终, 结)

            中 = 局.功业概览()
            获集 = {x["id"] for x in 中["勋章列表"] if x["已获得"]}
            self.assertIn("frontier_master", 获集)
            self.assertIn("shu_victory", 获集)
            self.assertEqual(中["已通剧本数"], 1)

            # 第 2 局：曹魏 228 攻克成都达成大捷（四海归魏 + 纵横三代跨年代勋章）
            局2 = 游戏接口.会话()
            局2.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="caowei_228_02")
            局2.游戏.攻占城池("成都", 局2.游戏.按姓名查找("司马懿"), 0.8, "强攻")
            有终2, 结2 = 局2.结束回合()
            self.assertTrue(有终2, 结2)

            终 = achievements.功业汇总()
            获集2 = {x["id"] for x in 终["勋章列表"] if x["已获得"]}
            self.assertIn("wei_victory", 获集2)
            self.assertIn("cross_era_sage", 获集2)
            self.assertEqual(终["已通剧本数"], 2)
            条228 = next(x for x in 终["剧本记录"] if x["剧本标识"] == "caowei_228_02")
            self.assertTrue(条228["已通关"])
            self.assertEqual(条228["最佳评级"], "大捷")
        finally:
            save_manager.默认存档目录 = 原目录


if __name__ == "__main__":
    unittest.main()
