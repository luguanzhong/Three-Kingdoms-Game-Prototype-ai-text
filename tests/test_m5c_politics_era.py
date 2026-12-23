# -*- coding: utf-8 -*-
"""M5-C 人物功勋成长、政治集团平衡、第二年代剧本（219-08 襄樊威震）与 v0.5.0 升级专项测试。

验证：
1. src/politics.py 严禁依赖 ui/ 与 assets/，版本号正式升级为 v0.5.0；
2. 人物功勋成长与晋爵：偏师克前沿县（+8）、攻占大城（+15）累积功勋并提升品阶，满 20 可用功勋后可论功晋爵（统御+1/内政+1，上限 10）；
3. 政治集团与朝议调和：任命太守与颁布政令确定性联动三派向心力，朝议调和每回合限 1 次且跨回合重置；
4. 第二历史年代剧本 shuhan_219_08（建安二十四年八月·襄樊威震）：4 套剧本按年代排序发现、专属 219 事件触发且不串场到 208-09、
   存档契约 v2 完整保存恢复政治状态与 219-08 剧本。
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 夹具  # noqa: E402

sys.path.insert(0, 夹具.源码目录)
import politics  # noqa: E402
import save_manager  # noqa: E402
import scenario_loader  # noqa: E402
import 游戏接口  # noqa: E402


class 测试_M5C_人物政治与多年代剧本(unittest.TestCase):

    def test_架构隔离与v050版本与四套剧本按年代发现(self):
        源码 = 夹具.读取源码("src/politics.py")
        self.assertNotIn("import 地图", 源码)
        self.assertNotIn("import 共边地图", 源码)
        self.assertNotIn("import 资产", 源码)
        self.assertNotIn("tkinter", 源码)

        游戏 = 夹具.载入游戏()
        self.assertIn(游戏.游戏版本, ("v0.5.0", "v0.6.0"))

        列表 = scenario_loader.列出剧本()
        标识们 = [x["剧本标识"] for x in 列表]
        self.assertEqual(标识们[:4], ["shuhan_208_09", "caowei_208_09", "sunwu_208_09", "shuhan_219_08"])

    def test_人物功勋累积_晋爵成长与政治集团联动(self):
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0")
        初政 = 局.局面()["政治"]
        self.assertEqual(初政["派系向心"], {"荆州旧部": 70, "益州本土": 70, "东州新附": 70})
        self.assertEqual(初政["朝议态势"], "大体平稳")

        # 任命黄忠（益州本土）为成都太守 → 益州本土向心 +6；轻徭薄赋 → 三派均 +3
        ok_t, _ = 局.任命太守("成都", "黄忠")
        self.assertTrue(ok_t)
        self.assertEqual(局.局面()["政治"]["派系向心"]["益州本土"], 76)
        ok_d, _ = 局.颁布政令("轻徭薄赋")
        self.assertTrue(ok_d)
        self.assertEqual(局.局面()["政治"]["派系向心"]["益州本土"], 79)

        # 偏师克西城（魏延 +8 功勋）+ 攻占上庸（魏延 +15 功勋，累计 23 ≥ 20 可晋爵）
        ok_f, _ = 局.执行前沿县攻略("xicheng", "魏延")
        self.assertTrue(ok_f)
        魏延 = 局.游戏.按姓名查找("魏延")
        局.游戏.攻占城池("上庸", 魏延, 0.8, "强攻")
        政1 = 局.局面()["政治"]
        魏条 = next(x for x in 政1["人物列表"] if x["姓名"] == "魏延")
        self.assertEqual(魏条["功勋"], 23)
        self.assertEqual(魏条["品阶"], "中郎将")
        self.assertTrue(魏条["可晋爵"])

        旧统 = 魏延["统御"]
        ok_p, msg_p = 局.晋爵将领("魏延", "统御")
        self.assertTrue(ok_p, msg_p)
        self.assertEqual(魏延["统御"], 旧统 + 1)
        # 可用功勋扣去 20 后余 3，不可重复晋爵
        ok_p2, _ = 局.晋爵将领("魏延", "内政")
        self.assertFalse(ok_p2)

        # 朝议调和每回合限 1 次，跨回合自动重置
        ok_c1, _ = 局.朝议调和()
        self.assertTrue(ok_c1)
        ok_c2, _ = 局.朝议调和()
        self.assertFalse(ok_c2)
        局.结束回合()
        self.assertFalse(局.局面()["政治"]["本回合已朝议"])
        # 黄忠担任成都太守回合结算自动得功勋 +3
        黄条 = next(x for x in 局.局面()["政治"]["人物列表"] if x["姓名"] == "黄忠")
        self.assertEqual(黄条["功勋"], 3)

    def test_第二年代剧本219襄樊威震与专属事件及存档v2往返(self):
        # 确认 208-09 不会串场触发 219 专属事件
        旧局 = 游戏接口.会话()
        旧局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="shuhan_208_09")
        旧待决 = [e["事件id"] for e in 旧局.局面()["事件"]["待决列表"]]
        self.assertNotIn("evt_219_xiangfan_flood", 旧待决)

        # 开启 219-08 襄樊威震剧本
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="shuhan_219_08")
        快照 = 局.局面()
        self.assertEqual(快照["剧本标识"], "shuhan_219_08")
        self.assertEqual(快照["日期"], "建安二十四年八月")
        self.assertEqual(快照["季节"], "夏季")
        将名 = {g["姓名"] for g in 快照["将领们"]}
        self.assertIn("马超", 将名)
        self.assertIn("法正", 将名)

        # 第 1 回合专属《水淹七军·荆襄粮运之议》触发
        待决1 = [e["事件id"] for e in 快照["事件"]["待决列表"]]
        self.assertIn("evt_219_xiangfan_flood", 待决1)
        ok_e1, _ = 局.裁决事件("evt_219_xiangfan_flood", "A")
        self.assertTrue(ok_e1)

        # 第 2 回合触发《白衣渡江暗流·江陵备防》
        局.结束回合()
        待决2 = [e["事件id"] for e in 局.局面()["事件"]["待决列表"]]
        self.assertIn("evt_219_white_robe_alert", 待决2)
        观望前 = 局.游戏.东吴["观望态度"]
        ok_e2, _ = 局.裁决事件("evt_219_white_robe_alert", "A")
        self.assertTrue(ok_e2)
        self.assertEqual(局.游戏.东吴["观望态度"], 观望前 - 14)

        # 存档契约 v2 跨剧本保存并恢复 219-08 与政治状态
        politics.记录功勋(局.游戏.政治状态, "关羽", 25)
        原目录 = save_manager.默认存档目录
        临时 = tempfile.mkdtemp(prefix="m5c_219_")
        save_manager.默认存档目录 = lambda: 临时
        try:
            ok, msg = 局.保存到槽位("slot3")
            self.assertTrue(ok, msg)
            新局 = 游戏接口.会话()
            ok2, msg2 = 新局.读档开局("slot3", 输出回调=lambda s: None, 询问回调=lambda p: "0")
            self.assertTrue(ok2, msg2)
            恢 = 新局.局面()
            self.assertEqual(恢["剧本标识"], "shuhan_219_08")
            self.assertEqual(恢["日期"], "建安二十四年九月")
            关条 = next(x for x in 恢["政治"]["人物列表"] if x["姓名"] == "关羽")
            self.assertEqual(关条["功勋"], 25)
            self.assertEqual(关条["品阶"], "镇军将军")
        finally:
            save_manager.默认存档目录 = 原目录


if __name__ == "__main__":
    unittest.main()
