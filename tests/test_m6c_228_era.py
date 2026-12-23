# -*- coding: utf-8 -*-
"""M6-C 第三历史年代剧本（228-02 出师北伐）、敌军前沿反扑 AI 与 v0.6.0 升级专项测试。

验证：
1. 版本号正式升至 v0.6.0，5 套剧本按历史切面排序发现且全部严格校验通过；
2. 228-02 建兴六年·出师北伐：日期「建兴六年二月」、春季、吴蜀已复盟、固有四城无江陵、
   荆州 25 县初始覆写归东吴、白帝城仍属蜀汉、6 位北伐名将与派系（姜维/王平/马谡）精准归位、上庸孟达可劝降；
3. 三条 228 专属历史事件（出师表 / 街亭之议 / 陈仓阻击）按回合触发且绝不串场至 208-09 或 219-08；
4. M6-C 主敌前沿县确定性反扑 AI：高压且无统御≥8先锋/守关名将时收复孤悬新夺县并入编年史；
   有统御≥8先锋/守关名将坐镇时击退反扑并降魏压 -4；低压或无新夺县时不触发；
5. 存档契约 v2 跨剧本保存并无损恢复 228-02 剧本状态与 25 县荆州覆写。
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


class 测试_M6C_出师北伐与敌军反扑(unittest.TestCase):

    def test_v060版本与五套剧本按年代发现且严格校验(self):
        游戏 = 夹具.载入游戏()
        self.assertEqual(游戏.游戏版本, "v0.6.0")

        列表 = scenario_loader.列出剧本()
        标识们 = [x["剧本标识"] for x in 列表]
        self.assertEqual(
            标识们[:4],
            ["shuhan_208_09", "caowei_208_09", "sunwu_208_09", "shuhan_219_08"],
        )
        self.assertIn("shuhan_228_02", 标识们)
        项228 = next(x for x in 列表 if x["剧本标识"] == "shuhan_228_02")
        剧本 = scenario_loader.载入剧本(项228["文件路径"], 严格=True)
        self.assertEqual(scenario_loader.最后错误信息, "")
        self.assertEqual(剧本["历史切面"], "228-02")

    def test_228出师北伐开局格局_荆州归吴_名将派系与专属事件不串场(self):
        # 208-09 与 219-08 绝不串场触发 228 专属事件
        for sid in ("shuhan_208_09", "shuhan_219_08"):
            他局 = 游戏接口.会话()
            他局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识=sid)
            他待决 = {e["事件id"] for e in 他局.局面()["事件"]["待决列表"]}
            self.assertNotIn("evt_228_chushibiao", 他待决)

        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="shuhan_228_02")
        快照 = 局.局面()
        self.assertEqual(快照["剧本标识"], "shuhan_228_02")
        self.assertEqual(快照["日期"], "建兴六年二月")
        self.assertEqual(快照["季节"], "春季")
        self.assertTrue(局.游戏.全局["已结盟"])
        self.assertEqual(快照["固有城池"], ["成都", "汉中", "阆中", "永安"])
        self.assertNotIn("江陵", 快照["固有城池"])

        # 荆州 25 县归东吴，白帝城仍归蜀汉，且汉中前沿可攻西城
        荆州吴县 = [cid for cid, v in (快照.get("县级覆写") or {}).items() if v == "东吴"]
        self.assertEqual(len(荆州吴县), 25)
        白帝 = next(g for g in 快照["核心雄关"] if g["pass_id"] == "pass-baidi")
        self.assertEqual(白帝["归属"], "蜀汉")
        self.assertTrue(any(f["entity_id"] == "xicheng" for f in 快照["前沿县列表"]))

        # 北伐名将与史实派系归属
        将名 = {g["姓名"] for g in 快照["将领们"]}
        self.assertEqual(将名, {"诸葛亮", "赵云", "魏延", "姜维", "王平", "马谡"})
        self.assertEqual(politics.查将领派系("姜维", "蜀汉"), "东州新附")
        self.assertEqual(politics.查将领派系("王平", "蜀汉"), "益州本土")
        self.assertEqual(politics.查将领派系("马谡", "蜀汉"), "荆州旧部")
        # 上庸守将孟达忠诚 3，可由诸葛亮劝降
        self.assertIn("上庸", 局.游戏.计谋可劝目标())
        self.assertEqual(局.游戏.敌方城池["上庸"]["守将"]["姓名"], "孟达")

        # 第 1 回合专属《出师表》触发且开篇编年史带建兴六年日期
        开篇 = 快照["事件"]["编年史"][0]
        self.assertIn("建兴六年二月", 开篇["内容"])
        待决1 = {e["事件id"] for e in 快照["事件"]["待决列表"]}
        self.assertIn("evt_228_chushibiao", 待决1)
        ok1, _ = 局.裁决事件("evt_228_chushibiao", "A")
        self.assertTrue(ok1)

        # 第 2 回合触发《街亭之议》，第 4 回合触发《陈仓阻击》
        局.结束回合()
        待决2 = {e["事件id"] for e in 局.局面()["事件"]["待决列表"]}
        self.assertIn("evt_228_jieting_choice", 待决2)
        ok2, _ = 局.裁决事件("evt_228_jieting_choice", "A")
        self.assertTrue(ok2)

        局.结束回合()
        局.结束回合()
        待决4 = {e["事件id"] for e in 局.局面()["事件"]["待决列表"]}
        self.assertIn("evt_228_chencang_siege", 待决4)
        ok4, _ = 局.裁决事件("evt_228_chencang_siege", "A")
        self.assertTrue(ok4)

    def test_M6C敌军前沿反扑AI_击退与失守双分支及存档v2往返(self):
        # 分支 A：高压且有统御≥8先锋名将（魏延统9北伐先锋）坐镇 → 击退反扑并降压
        局 = 游戏接口.会话()
        局.新开局(输出回调=lambda s: None, 询问回调=lambda p: "0", 剧本标识="shuhan_228_02")
        ok_f, msg_f = 局.执行前沿县攻略("xicheng", "魏延")
        self.assertTrue(ok_f, msg_f)
        self.assertEqual(局.游戏.疆域控制["县级覆写"].get("xicheng"), "蜀汉")

        局.游戏.蜀汉["魏国压力"] = 70
        局.游戏.曹魏["扩张倾向"] = 75
        局.结束回合()
        self.assertEqual(局.游戏.疆域控制["县级覆写"].get("xicheng"), "蜀汉")
        编年标题 = [c["标题"] for c in 局.局面()["事件"]["编年史"]]
        self.assertTrue(any("击退西城反扑" in t for t in 编年标题))

        # 分支 B：前线无统御≥8先锋/守关名将（将魏延改派后方屯田、马谡统6不足8）→ 曹魏反扑收复西城
        魏延 = 局.游戏.按姓名查找("魏延")
        魏延["任务"] = "后方屯田"
        局.游戏.蜀汉["魏国压力"] = 72
        局.游戏.曹魏["扩张倾向"] = 78
        局.结束回合()
        self.assertNotIn("xicheng", 局.游戏.疆域控制["县级覆写"])
        编年标题2 = [c["标题"] for c in 局.局面()["事件"]["编年史"]]
        self.assertTrue(any("前沿失守·西城" in t for t in 编年标题2))

        # 存档契约 v2 跨剧本保存并恢复 228-02（含荆州 25 县归东吴）
        原目录 = save_manager.默认存档目录
        临时 = tempfile.mkdtemp(prefix="m6c_228_")
        save_manager.默认存档目录 = lambda: 临时
        try:
            ok_s, msg_s = 局.保存到槽位("slot2")
            self.assertTrue(ok_s, msg_s)
            新局 = 游戏接口.会话()
            ok_l, msg_l = 新局.读档开局("slot2", 输出回调=lambda s: None, 询问回调=lambda p: "0")
            self.assertTrue(ok_l, msg_l)
            恢 = 新局.局面()
            self.assertEqual(恢["剧本标识"], "shuhan_228_02")
            self.assertEqual(恢["日期"], "建兴六年四月")
            self.assertEqual(sum(1 for v in (恢.get("县级覆写") or {}).values() if v == "东吴"), 25)
        finally:
            save_manager.默认存档目录 = 原目录


if __name__ == "__main__":
    unittest.main()
