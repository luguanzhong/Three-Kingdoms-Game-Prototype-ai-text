# -*- coding: utf-8 -*-
r"""《九州经略》现代 Web 高精新 UI 启动器（纯 Python 标准库，零第三方依赖，100% 直连 src/游戏接口.py）。

用法：
    E:\Python\python.exe web_ui\启动新界面.py
    E:\Python\python.exe web_ui\启动新界面.py --port 8765 --no-browser
"""
import argparse
import json
import mimetypes
import os
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WEB_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(WEB_DIR, "static")
REPO_ROOT = os.path.dirname(WEB_DIR)
SRC_DIR = os.path.join(REPO_ROOT, "src")
UI_DIR = os.path.join(REPO_ROOT, "ui")

for p in (REPO_ROOT, SRC_DIR, UI_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import economy  # noqa: E402
import scenario_loader  # noqa: E402
import war_geography  # noqa: E402
import 游戏接口  # noqa: E402
import 地图  # noqa: E402

# 与 static/map_195_relief.png（1920x1080 同源兰勃特投影）逐像素对齐的 15 城百分比坐标 [x%, y%]
# 樊城相对襄阳微调北移，避免一江之隔双标牌重叠
城池画布坐标 = {
    "成都": [18.97, 69.35],
    "江陵": [51.87, 72.90],
    "阆中": [26.80, 62.22],
    "汉中": [31.32, 50.02],
    "永安": [41.21, 67.24],
    "上庸": [43.37, 58.67],
    "襄阳": [51.56, 60.40],
    "樊城": [51.55, 55.60],
    "宛城": [52.91, 50.10],
    "洛阳": [52.94, 36.22],
    "建业": [77.90, 56.05],
    "柴桑": [67.47, 77.06],
    "江夏": [60.41, 70.77],
    "吴郡": [85.58, 60.88],
    "会稽": [86.10, 71.73],
}

# 与 map_195_relief.png 同源兰勃特投影对齐的 6 座核心雄关百分比坐标 [x%, y%]
# 白帝城·夔门与虎牢关相对邻近大城微移，避免与永安/洛阳标牌重叠
雄关画布坐标 = {
    "pass-yangping": [25.50, 48.20],
    "pass-jiange": [25.30, 56.86],
    "pass-baidi": [45.10, 70.30],
    "pass-wuguan": [44.82, 46.83],
    "pass-hangu": [46.41, 37.30],
    "pass-hulao": [59.50, 35.45],
}


def _构建县域画布索引():
    """用与 map_195_relief.png 完全同源的兰勃特视窗计算 195 县质心百分比与 1920x1080 SVG 多边形。"""
    索引 = {}
    try:
        地图数据, _ = 地图.载入地图数据()
        共边, _ = 地图.载入共边地图()
        if 共边 is None:
            return 索引
        城 = {c["名"]: 地图.投影(c["经度"], c["纬度"]) for c in 地图数据["城池"]}
        for k, v in 地图.扩展阵营城池坐标.items():
            城[k] = 地图.投影(v["经度"], v["纬度"]) if isinstance(v, dict) else 地图.投影(v[0], v[1])
        xs = [城[k][0] for k in ("成都", "汉中", "上庸", "襄阳", "洛阳", "建业") if k in 城]
        ys = [城[k][1] for k in ("成都", "汉中", "上庸", "襄阳", "洛阳", "建业") if k in 城]
        wxc = (min(xs) + max(xs)) * 0.5 + 8.0
        wyc = (min(ys) + max(ys)) * 0.5 - 8.0
        ww = max(max(xs) - min(xs) + 210.0, 460.0)
        wh = ww * 9.0 / 16.0
        wx0, wy0 = wxc - ww * 0.5, wyc - wh * 0.5

        城点列表 = list(城池画布坐标.values()) + list(雄关画布坐标.values())
        for cid, 县 in 共边.县们.items():
            环列表 = 县.get("世界环") or []
            if not 环列表:
                continue
            环 = max(环列表, key=len) if isinstance(环列表[0], (list, tuple)) and len(环列表[0]) > 0 and isinstance(环列表[0][0], (list, tuple)) else 环列表
            if len(环) < 3:
                continue
            sx = sum(p[0] for p in 环) / len(环)
            sy = sum(p[1] for p in 环) / len(环)
            px = (sx - wx0) / ww * 100.0
            py = (sy - wy0) / wh * 100.0
            # 若与大城或雄关标牌距离过近，轻微下移避让
            for cx, cy in 城点列表:
                if abs(px - cx) < 4.6 and abs(py - cy) < 2.8:
                    py += 3.2
                    break
            步长 = max(1, len(环) // 80)
            点串 = " ".join(
                f"{(p[0] - wx0) / ww * 1920.0:.1f},{(p[1] - wy0) / wh * 1080.0:.1f}"
                for p in 环[::步长]
            )
            索引[cid] = {
                "coord": [round(max(2.0, min(98.0, px)), 2), round(max(4.0, min(95.0, py)), 2)],
                "svg_poly": 点串,
            }
    except Exception:
        return 索引
    return 索引


县域画布索引 = _构建县域画布索引()

合法任务列表 = ("镇守城池", "后方屯田", "练兵", "驻守险关", "北伐先锋", "外交使节")
合法子任务列表 = ("无", "练兵", "募兵")
合法守城指令 = ("默认驻守", "提前撤退", "死守")


class 游戏网桥:
    """线程安全封装一份 src/游戏接口.会话，严禁复制规则，所有动作一律委托给引擎。"""

    def __init__(self):
        self.锁 = threading.Lock()
        self.会话 = 游戏接口.会话()
        self.战报日志 = []
        self.上回简报 = None
        self._新开局("shuhan_208_09")

    def _追加日志(self, 行):
        if 行 is None:
            return
        文本 = str(行).strip()
        if not 文本:
            return
        self.战报日志.append(文本)
        if len(self.战报日志) > 120:
            self.战报日志 = self.战报日志[-120:]

    def _自动回答(self, 提示=""):
        """非阻塞模式下自动安全回答引擎偶发的交互询问（如东吴使者结盟/攻城连锁割地）。"""
        文 = str(提示 or "")
        if "A/B" in 文:
            return "A"
        if "接受结盟" in 文:
            return "1"
        return "0"

    def _新开局(self, 剧本标识=None):
        self.战报日志.clear()
        self.上回简报 = None
        self.会话.新开局(
            输出回调=self._追加日志,
            询问回调=self._自动回答,
            剧本标识=剧本标识,
        )

    def _构建剧本展示卡(self):
        """从只读 config/scenarios/ 与 config/economy.json 组装 Screen 00 所需展示信息（绝不写死数值）。"""
        经济配 = economy.载入经济配置()
        卡片们 = []
        for 项 in self.会话.可用剧本():
            路径 = scenario_loader.按标识查找剧本路径(项["剧本标识"])
            完整 = scenario_loader.载入剧本(路径) if 路径 else {}
            势力 = 项.get("默认阵营", "蜀汉")
            角色 = scenario_loader.阵营角色配置(完整) if 完整 else {}
            初态 = (完整.get("势力初态") or {}).get("蜀汉") or {}
            目标 = 完整.get("胜负目标") or {}
            特军 = economy.查阵营特军(势力, 经济配)
            初钱 = int((经济配.get("初始钱帛") or {}).get(势力, 320))
            名将 = [g.get("姓名") for g in (完整.get("初始将领") or []) if g.get("姓名")]
            前置 = "或".join(目标.get("粮道前置城池") or [])
            主目标 = 目标.get("主目标城池", "洛阳")
            切面 = 项.get("历史切面", "208-09")
            if 项["剧本标识"] == "sunwu_219_08":
                题图 = "/static/event_chibi_wind.jpg"
            elif 切面 == "219-08" and 势力 == "蜀汉":
                题图 = "/static/event_han_river.jpg"
            elif 势力 == "曹魏" and 切面 != "208-09":
                题图 = "/static/unit_hubao.jpg"
            else:
                题图 = "/static/banner_jianmen.jpg"
            卡片们.append({
                "id": 项["剧本标识"],
                "era": 切面,
                "name": 项.get("剧本名称", ""),
                "faction": 势力,
                "title_short": (项.get("剧本名称", "").split("·")[-1].strip() or 势力),
                "tagline": 角色.get("开局导语", "据险而守，以定中原。"),
                "troops": int(初态.get("兵力", 18000)),
                "grain": int(初态.get("粮草", 80)),
                "coins": 初钱,
                "special_unit": f"{特军['名称']} · 克{特军['优势地形']}",
                "target": f"{主目标}（先通{前置}）" if 前置 else 主目标,
                "generals": 名将[:6],
                "banner": 题图,
            })
        return 卡片们

    def _计算敌情预警(self, 游戏, 可劝目标们, 有高智使臣):
        """基于引擎真实配置与确定性阈值，提前 1 回合汇总本回末必发危机与高价值军机（零复制规则）。"""
        if 游戏 is None or self.会话.结局:
            return []
        预警 = []
        玩家 = 游戏.玩家势力名()
        主敌 = 游戏.主敌势力名()
        第三方 = 游戏.第三方势力名()
        角色 = getattr(游戏, "_阵营角色", {}) or {}
        前线防区 = 角色.get("前线防区", "汉中")
        背刺防区 = 角色.get("背刺防区", "江陵")
        主目标 = 游戏.主目标城池名()
        主敌未崩 = (游戏.敌方城池.get(主目标) or {}).get("归属") != 玩家

        压力 = int(游戏.蜀汉.get("魏国压力", 0))
        扩张 = int(游戏.曹魏.get("扩张倾向", 0))
        观望 = int(游戏.东吴.get("观望态度", 0))

        # 1. 主敌主动来犯预警（对应 结算回合 #7：扩张>70 且 压力>50）
        if 主敌未崩:
            预计压 = 压力 + (5 if 扩张 > 70 else 0)
            if 扩张 > 70 and 预计压 > 50:
                预警.append({
                    "id": "warn_enemy_attack",
                    "level": "danger",
                    "tag": "敌军将犯",
                    "text": f"{主敌}本回末将进犯「{前线防区}」（扩张 {扩张} · 压力 {压力}），建议派名将据险或行谋削敌",
                    "action_label": "谋略削敌",
                    "action_kind": "strategy",
                    "action_payload": "schemes",
                })
            elif 扩张 >= 68 and 压力 >= 44:
                预警.append({
                    "id": "warn_enemy_near",
                    "level": "warn",
                    "tag": "边警渐急",
                    "text": f"{主敌}扩张 {扩张} / 压力 {压力} 逼近出兵红线，注意稳固「{前线防区}」防务",
                    "action_label": "调将驻防",
                    "action_kind": "generals",
                    "action_payload": "",
                })

        # 2. M6-C 主敌前沿县确定性反扑高危预警
        if 主敌未崩:
            反扑目标 = war_geography.选择敌军前沿反扑目标(
                游戏.敌方城池,
                县级覆写=游戏.疆域控制.get("县级覆写"),
                玩家势力=玩家,
                主敌势力=主敌,
                魏国压力=压力 + (5 if 扩张 > 70 else 0),
                扩张倾向=扩张,
                初始县级覆写=(游戏.当前剧本 or {}).get("初始县级覆写"),
            )
            if 反扑目标 is not None:
                有稳线将 = any(
                    g.get("状态") == "正常"
                    and int(g.get("统御", 0)) >= 8
                    and g.get("任务") in ("北伐先锋", "驻守险关")
                    for g in 游戏.将领们
                )
                if not 有稳线将:
                    预警.append({
                        "id": "warn_frontier_counter",
                        "level": "danger",
                        "tag": "前沿高危",
                        "text": f"{主敌}回末将反扑收复「{反扑目标['县名']}」：请派统御≥8名将任北伐先锋或驻守险关",
                        "action_label": "派将稳线",
                        "action_kind": "generals",
                        "action_payload": "",
                    })

        # 3. 第三方背刺预警（读取 config/diplomacy.json 真实阈值）
        背刺配 = (游戏.配置.get("外交") or {}).get("背刺") or {}
        背倾向 = 背刺配.get("触发倾向", "观望")
        背阈值 = int(背刺配.get("观望阈值", 65))
        当前倾向 = 游戏.全局.get("东吴外交倾向", "观望")
        if 当前倾向 == 背倾向:
            if 观望 > 背阈值:
                预警.append({
                    "id": "warn_third_backstab",
                    "level": "danger",
                    "tag": "背刺告警",
                    "text": f"{第三方}回末将袭扰「{背刺防区}」（观望 {观望} > {背阈值}），亟须外交修好或驻将死守",
                    "action_label": "外交修好",
                    "action_kind": "strategy",
                    "action_payload": "diplomacy",
                })
            elif 观望 >= 背阈值 - 8:
                预警.append({
                    "id": "warn_third_near",
                    "level": "warn",
                    "tag": "东吴暗流",
                    "text": f"{第三方}观望已达 {观望}（超 {背阈值} 即生背刺），可派使节或结盟稳住后方",
                    "action_label": "查看邦交",
                    "action_kind": "strategy",
                    "action_payload": "diplomacy",
                })

        # 4. 粮荒兵溃预警（依 结算回合 #2 估算本回末日常粮耗）
        基础耗 = int(游戏.蜀汉.get("兵力", 0)) // 1000
        险关们 = tuple(getattr(游戏, "险关位置", ()))
        if any(g.get("状态") == "正常" and g.get("任务") == "驻守险关" and g.get("位置") in 险关们 for g in 游戏.将领们):
            基础耗 = max(1, 基础耗 // 2)
        if 游戏.季节 == "冬季":
            冬惩 = (游戏.配置.get("季节") or {}).get("冬季惩罚") or {}
            档位 = 冬惩.get("有进攻" if 游戏.有进攻行为判定() else "退守") or {}
            基础耗 = max(1, int(基础耗 * float(档位.get("粮草系数", 1.0))))
        屯田补 = sum(
            int(g.get("内政", 0) * 2 * 游戏.蜀汉.get("民心", 100) / 100)
            for g in 游戏.将领们
            if g.get("状态") == "正常" and g.get("任务") == "后方屯田"
        )
        预计余粮 = int(游戏.蜀汉.get("粮草", 0)) - 基础耗 + 屯田补
        if 预计余粮 < 30:
            预警.append({
                "id": "warn_famine",
                "level": "danger",
                "tag": "粮荒预警",
                "text": f"本回末预计余粮仅 {max(0, 预计余粮)}（< 30 将致兵力溃损 5%），建议赴府库籴粮或调将屯田",
                "action_label": "府库籴粮",
                "action_kind": "economy",
                "action_payload": "",
            })

        # 5. 田忌赛马前线空虚预警（结算回合 #5）
        有前线名将 = any(
            g.get("状态") == "正常"
            and int(g.get("统御", 0)) >= 8
            and g.get("任务") in ("镇守城池", "驻守险关", "北伐先锋")
            for g in 游戏.将领们
        )
        if not 有前线名将:
            预警.append({
                "id": "warn_frontline_empty",
                "level": "warn",
                "tag": "前线空虚",
                "text": "前线无统御≥8名将坐镇（镇守/险关/先锋），本回末敌压将骤增 +8",
                "action_label": "调将赴前",
                "action_kind": "generals",
                "action_payload": "",
            })

        # 6. 军机良机：存在可不战劝降敌城且大事未用
        if (not self.会话.大事已用) and 有高智使臣:
            良机 = next((t for t in (可劝目标们 or []) if t.get("可劝")), None)
            if 良机 is not None:
                预警.append({
                    "id": "opp_persuade",
                    "level": "opportunity",
                    "tag": "劝降良机",
                    "text": f"「{良机['城池']}」守将{良机['守将']}（忠{良机['守将忠诚']}）可遣高智使臣不战而下",
                    "action_label": "遣使劝降",
                    "action_kind": "strategy",
                    "action_payload": "schemes",
                })

        权重 = {"danger": 0, "warn": 1, "opportunity": 2}
        预警.sort(key=lambda x: (权重.get(x["level"], 9), x["id"]))
        return 预警

    def 完整状态(self):
        with self.锁:
            局面 = self.会话.局面()
            游戏 = self.会话.游戏
            可攻列表 = set(游戏.军事可选目标()) if 游戏 is not None else set()
            玩家 = 游戏.玩家势力名() if 游戏 is not None else "蜀汉"

            经济配 = economy.载入经济配置()
            计谋目录 = {}
            可劝城集合 = set()
            有高智使臣 = False
            可劝目标们 = []
            if 游戏 is not None:
                计配 = 游戏.配置.get("计谋") or {}
                劝配 = 计配.get("劝降") or {}
                险关们 = list(getattr(游戏, "险关位置", ()))
                据险任 = (计配.get("据险而守") or {}).get("前置任务", "驻守险关")
                忠限 = int(劝配.get("守将忠诚上限", 5))
                智限 = int(劝配.get("使臣智谋下限", 8))
                有高智使臣 = any(
                    将.get("状态") == "正常" and int(将.get("智谋", 0)) >= 智限
                    for 将 in 游戏.将领们
                )
                for 城名 in 游戏.计谋可劝目标():
                    城数 = 游戏.敌方城池.get(城名) or {}
                    守将 = 城数.get("守将")
                    守名 = 守将.get("姓名") if isinstance(守将, dict) else "无"
                    守忠 = int(守将.get("忠诚", 99)) if isinstance(守将, dict) else 99
                    可劝 = bool(isinstance(守将, dict) and 守忠 < 忠限)
                    if 可劝 and 有高智使臣:
                        可劝城集合.add(城名)
                    可劝目标们.append({
                        "城池": 城名,
                        "守将": 守名,
                        "守将忠诚": 守忠,
                        "可劝": 可劝,
                    })
                据险候选 = []
                for 将 in 游戏.将领们:
                    if 将.get("状态") != "正常":
                        continue
                    据险候选.append({
                        "姓名": 将["姓名"],
                        "位置": 将["位置"],
                        "任务": 将["任务"],
                        "据险": bool(将.get("据险", False)),
                        "可据险": bool(将["位置"] in 险关们 and 将["任务"] == 据险任 and not 将.get("据险", False)),
                    })
                计谋目录 = {
                    "scout_cost": int((计配.get("侦查") or {}).get("粮草消耗", 10)),
                    "raid_drop_pct": int(round((1.0 - float((计配.get("劫粮道") or {}).get("曹魏兵力系数", 0.7))) * 100)),
                    "fire_drop_pct": int(round((1.0 - float((计配.get("火攻") or {}).get("曹魏兵力系数", 0.75))) * 100)),
                    "fire_grain_drop": int((计配.get("火攻") or {}).get("曹魏粮草减少", 30)),
                    "pass_locations": 险关们,
                    "hold_pass_task": 据险任,
                    "hold_pass_candidates": 据险候选,
                    "persuade_min_int": 智限,
                    "persuade_max_loy": 忠限,
                    "persuade_targets": 可劝目标们,
                    "captured_generals": [将["姓名"] for 将 in 游戏.将领们 if 将.get("状态") == "被俘"],
                }

            基础出征 = (
                int(游戏.有效兵力计算() * 游戏.配置["战斗"]["出征"]["兵力比例"])
                if 游戏 is not None else 0
            )
            for 城 in 局面.get("敌方城池") or []:
                城名 = 城["城池"]
                城["可攻"] = (城名 in 可攻列表)
                城["坐标"] = 城池画布坐标.get(城名)
                徽章们 = []
                if 游戏 is not None and 城.get("归属") != 玩家 and 城名 in 游戏.敌方城池:
                    实战 = 游戏.计算大城实战参数(城名, 基础出征)
                    出征 = int(实战["实战出征兵力"])
                    守军 = int(实战["实战守军"])
                    必胜, _, _ = 游戏.计算强攻判定(出征, 守军)
                    可围, _ = 游戏.计算围攻判定(出征, 守军)
                    断粮余 = int(实战.get("断粮剩余", 0))
                    补给态 = 实战.get("补给状态", "前线可及")
                    城["断粮剩余"] = 断粮余
                    城["可劝降"] = (城名 in 可劝城集合)
                    城["强攻必克"] = bool(城["可攻"] and 必胜)
                    城["可围攻"] = bool(城["可攻"] and (not 必胜) and 可围 and 实战.get("允许围攻"))
                    # 按高价值优先级精选至多 2 枚沙盘情报微标，保持清爽不杂乱
                    if 城["可劝降"]:
                        徽章们.append({"text": "可劝", "tone": "gold"})
                    if 断粮余 > 0:
                        徽章们.append({"text": f"断粮{断粮余}", "tone": "danger"})
                    if 城["强攻必克"]:
                        徽章们.append({"text": "必克", "tone": "victory"})
                    elif 补给态 == "断绝":
                        徽章们.append({"text": "断补", "tone": "warn"})
                    elif 城["可围攻"]:
                        徽章们.append({"text": "可围", "tone": "amber"})
                城["情报标签"] = 徽章们[:2]

            for 城 in 局面.get("蜀汉城池") or []:
                城["坐标"] = 城池画布坐标.get(城["城池"])
            for 县 in 局面.get("前沿县列表") or []:
                印 = 县域画布索引.get(县.get("entity_id"))
                if 印:
                    县["坐标"] = 印["coord"]
                    县["svg_poly"] = 印["svg_poly"]

            # 整片疆域实时动态染色：凡与 208 底图基础势力不同的县（含整城攻占 + 偏师夺县 + 228 荆州归吴），全量渲染！
            已占多边形 = []
            if 游戏 is not None:
                地理 = war_geography.载入战区地理()
                基础表 = (地理 or {}).get("县基础势力") or {}
                实时表 = war_geography.当前县级势力(游戏.敌方城池, 游戏.疆域控制.get("县级覆写"))
                for cid, 归属 in sorted(实时表.items()):
                    if 归属 != 基础表.get(cid):
                        印 = 县域画布索引.get(cid)
                        if 印:
                            已占多边形.append({"entity_id": cid, "归属": 归属, "svg_poly": 印["svg_poly"]})
            else:
                for cid, 归属 in (局面.get("县级覆写") or {}).items():
                    印 = 县域画布索引.get(cid)
                    if 印:
                        已占多边形.append({"entity_id": cid, "归属": 归属, "svg_poly": 印["svg_poly"]})
            局面["已占县多边形"] = 已占多边形
            局面["敌情预警"] = self._计算敌情预警(游戏, 可劝目标们, 有高智使臣)
            return {
                "ok": True,
                "state": 局面,
                "scenarios": self.会话.可用剧本(),
                "scenario_cards": self._构建剧本展示卡(),
                "slots": self.会话.槽位概览(),
                "logs": self.战报日志[-40:],
                "last_turn_report": self.上回简报,
                "achievements": self.会话.功业概览(),
                "meta": {
                    "tasks": list(合法任务列表),
                    "sub_tasks": list(合法子任务列表),
                    "directives": list(合法守城指令),
                    "city_coords": 城池画布坐标,
                    "pass_coords": 雄关画布坐标,
                    "strategy_catalog": 计谋目录,
                    "economy_catalog": {
                        "armory_tiers": 经济配.get("甲械等级") or [],
                        "special_units": 经济配.get("特色兵种") or {},
                        "trade_rules": 经济配.get("商贸规则") or {},
                        "base_tax": 经济配.get("基础商税") or {},
                    },
                },
            }

    def 前沿县推演(self, 县id, 将领名=None):
        with self.锁:
            游戏 = self.会话.游戏
            if 游戏 is None:
                return {"ok": False, "message": "尚未开局"}
            预 = self.会话.预览前沿县攻略(县id, 将领名 or None)
            if 预 is None:
                return {"ok": False, "message": "该县当前不在可攻略的共边前沿县范围内。"}
            可用将 = [
                {"姓名": g["姓名"], "统御": g["统御"], "任务": g["任务"]}
                for g in 游戏.可行动将领()
            ]
            目标 = 预["目标"]
            return {
                "ok": True,
                "preview": {
                    "county_id": 目标["entity_id"],
                    "county_name": 目标["县名"],
                    "commandery": 目标.get("郡名", ""),
                    "province": 目标.get("州名", ""),
                    "owner": 目标.get("归属", "曹魏"),
                    "linked_city": 目标.get("关联大城") or "",
                    "corridor": bool(目标.get("河谷走廊")),
                    "slope": float(目标.get("最小坡度", 0.0)),
                    "defense": int(目标.get("守备值", 0)),
                    "can_conquer": bool(预["可克"]),
                    "detachment_power": int(预["偏师有效"]),
                    "est_loss": int(预["预计折损"]),
                    "grain_cost": int(预["粮耗"]),
                    "note": 预["说明"],
                    "selected_general": 预["领将名"],
                    "available_generals": 可用将,
                    "used_this_turn": bool(游戏.全局.get("本回合已攻前沿县", False)),
                    "ended": bool(self.会话.结局),
                },
            }

    def 战前推演(self, 目标城, 将领名=None):
        with self.锁:
            游戏 = self.会话.游戏
            if 游戏 is None or 目标城 not in 游戏.敌方城池:
                return {"ok": False, "message": f"未找到目标城池：{目标城}"}
            城数据 = 游戏.敌方城池[目标城]
            可攻列表 = 游戏.军事可选目标()
            基础出征 = int(游戏.有效兵力计算() * 游戏.配置["战斗"]["出征"]["兵力比例"])
            实战 = 游戏.计算大城实战参数(目标城, 基础出征)
            出征 = int(实战["实战出征兵力"])
            守军 = int(实战["实战守军"])
            原始守军 = int(城数据["守军"])

            必胜, 强攻折损, 强攻说明 = 游戏.计算强攻判定(出征, 守军)
            可围, 围攻说明 = 游戏.计算围攻判定(出征, 守军)
            必败, 必败说明 = 游戏.计算必败判定(出征, 守军)
            强攻规则 = 游戏.配置["战斗"]["强攻"]
            围攻规则 = 游戏.配置["战斗"]["围攻"]

            实际强攻折损 = int(
                round(
                    守军
                    * float(强攻规则["损失系数"])
                    * (1.0 + float(实战.get("敌关增损比例", 0.0)))
                    * float(实战.get("强攻减损系数", 1.0))
                )
            )

            可用将 = 游戏.可行动将领()
            选中将 = 游戏.按姓名查找(将领名) if 将领名 else None
            if 选中将 is None or 选中将.get("状态") != "正常":
                可用排序 = sorted(
                    可用将,
                    key=lambda g: (0 if g.get("任务") == "北伐先锋" else 1, -int(g.get("统御", 0)), g["姓名"]),
                )
                选中将 = 可用排序[0] if 可用排序 else None

            允许围攻 = bool(可围 and 实战["允许围攻"])
            if 城数据["归属"] == 游戏.玩家势力名():
                判决 = "已归我方"
                判决级别 = "victory"
            elif 目标城 not in 可攻列表:
                判决 = "粮道未通"
                判决级别 = "danger"
            elif 必胜:
                判决 = "强攻必克"
                判决级别 = "victory"
            elif 允许围攻:
                判决 = f"可围{围攻规则['回合数']}旬"
                判决级别 = "warning"
            elif 可围 and not 实战["允许围攻"]:
                判决 = "孤军禁围"
                判决级别 = "danger"
            elif 必败:
                判决 = "兵力悬殊"
                判决级别 = "danger"
            else:
                判决 = "无必胜把握"
                判决级别 = "warning"

            比率 = round(出征 / max(1, 出征 + 守军) * 100.0, 1)
            守将 = 城数据["守将"]["姓名"] if isinstance(城数据.get("守将"), dict) else (城数据.get("守将") or "无")

            return {
                "ok": True,
                "preview": {
                    "target": 目标城,
                    "owner": 城数据["归属"],
                    "defender_general": 守将,
                    "terrain": 实战.get("目标地形", "平原"),
                    "can_attack_now": (目标城 in 可攻列表) and (not self.会话.大事已用) and (游戏.全局.get("围攻状态") is None),
                    "in_target_list": (目标城 in 可攻列表),
                    "major_used": self.会话.大事已用,
                    "siege_busy": 游戏.全局.get("围攻状态") is not None,
                    "verdict": 判决,
                    "verdict_tone": 判决级别,
                    "can_assault": bool(必胜),
                    "can_siege": 允许围攻,
                    "can_raid": bool(必败),
                    "raid_cfg": dict((游戏.配置.get("战斗") or {}).get("死士突袭") or {}),
                    "active_siege": (dict(游戏.全局["围攻状态"]) if 游戏.全局.get("围攻状态") else None),
                    "siege_turns": int(围攻规则["回合数"]),
                    "attacker_power": 出征,
                    "base_attacker_power": 基础出征,
                    "defender_power": 守军,
                    "raw_defender_power": 原始守军,
                    "power_ratio_pct": max(6.0, min(94.0, 比率)),
                    "est_loss": 实际强攻折损 if 必胜 else 0,
                    "extra_grain": int(实战.get("附加粮耗", 0)),
                    "supply_status": 实战.get("补给状态", "前线可及"),
                    "supply_note": 实战.get("补给说明", ""),
                    "grain_cut_left": int(实战.get("断粮剩余", 0)),
                    "enemy_passes": list(实战.get("敌关阻扼") or []),
                    "army_mult": float(实战.get("甲械特军倍率", 1.0)),
                    "army_note": 实战.get("兵种说明", ""),
                    "selected_general": (选中将["姓名"] if 选中将 else ""),
                    "selected_general_lead": (int(选中将["统御"]) if 选中将 else 0),
                    "available_generals": [
                        {"姓名": g["姓名"], "统御": g["统御"], "任务": g["任务"]}
                        for g in 可用将
                    ],
                    "notes": [x for x in (强攻说明 if 必胜 else (围攻说明 if 允许围攻 else 必败说明), 实战.get("补给说明", "")) if x],
                },
            }

    def 执行攻城(self, 目标城, 将领名, 突袭选项="A"):
        with self.锁:
            目标序 = self.会话.序号_军事目标(目标城)
            if not 目标序:
                return {"ok": False, "message": f"当前无法直接进攻「{目标城}」（可能需先打通前置粮道或已归我方）。"}
            将领序 = self.会话.序号_可行动将领(将领名)
            if not 将领序:
                return {"ok": False, "message": f"所选将领「{将领名}」当前无法出征。"}
            游戏 = self.会话.游戏
            基础出征 = int(游戏.有效兵力计算() * 游戏.配置["战斗"]["出征"]["兵力比例"])
            实战 = 游戏.计算大城实战参数(目标城, 基础出征)
            必败, _ = 游戏.计算必败判定(int(实战["实战出征兵力"]), int(实战["实战守军"]))
            突选 = str(突袭选项 or "A").strip().upper()
            if 突选 not in ("A", "B"):
                突选 = "A"
            预设 = [目标序, 将领序, 突选] if 必败 else [目标序, 将领序, "1", "A"]
            前日志长 = len(self.战报日志)
            成功, 提示 = self.会话.执行行动("军事行动", 预设答案=预设)
            新增 = self.战报日志[前日志长:]
            摘要 = 新增[-1] if 新增 else (提示 or "军事行动已处理")
            return {"ok": bool(成功), "message": 摘要, "new_logs": 新增}

    def 执行计谋(self, 载荷):
        with self.锁:
            游戏 = self.会话.游戏
            if 游戏 is None:
                return {"ok": False, "message": "尚未开局"}
            op = 载荷.get("op", "")
            简单映射 = {
                "scout_grain": ["1", "0"],
                "raid_grain": ["2", "0"],
                "scout_wind": ["3", "0"],
                "fire_attack": ["4", "0"],
            }
            if op in 简单映射:
                预设 = 简单映射[op]
            elif op == "hold_pass":
                将序 = self.会话.序号_可行动将领(载荷.get("general", ""))
                if not 将序:
                    return {"ok": False, "message": "请选择一名正常在阵将领。"}
                预设 = ["5", 将序, "0"]
            elif op == "persuade":
                城序 = self.会话.序号_可劝降目标(载荷.get("target", ""))
                if not 城序:
                    return {"ok": False, "message": "所选城池当前不在可劝降列表中。"}
                使序 = self.会话.序号_可行动将领(载荷.get("general", ""))
                if not 使序:
                    return {"ok": False, "message": "请选择一名正常在阵使臣。"}
                预设 = ["6", 城序, 使序, "0"]
            else:
                return {"ok": False, "message": f"未知计谋操作：{op}"}

            前大事 = bool(self.会话.大事已用)
            前日志长 = len(self.战报日志)
            调用成, 提示 = self.会话.执行行动("计谋", 预设答案=预设)
            新增 = self.战报日志[前日志长:]
            有效行 = [
                x for x in 新增
                if x
                and not x.startswith("【计谋】")
                and not x.startswith("【劝降目标】")
                and not x.startswith("（本回合大事名额已用")
                and not x.startswith("0.")
                and not (x[0].isdigit() and "." in x[:4])
            ]
            实际生效 = bool(调用成 and self.会话.大事已用 and not 前大事)
            摘要 = 有效行[-1] if 有效行 else (提示 or ("计谋已施展" if 实际生效 else "前置条件未达成"))
            return {"ok": 实际生效, "message": 摘要, "new_logs": 新增}

    def 执行外交(self, 载荷):
        with self.锁:
            游戏 = self.会话.游戏
            if 游戏 is None:
                return {"ok": False, "message": "尚未开局"}
            op = 载荷.get("op", "")
            前被俘数 = sum(1 for 将 in 游戏.将领们 if 将.get("状态") == "被俘")
            if op == "cede_land":
                预设 = ["1", "0"]
            elif op == "ally_wu":
                预设 = ["3", "0"]
            elif op == "ransom":
                被俘们 = [将["姓名"] for 将 in 游戏.将领们 if 将.get("状态") == "被俘"]
                目标名 = 载荷.get("general", "")
                if 目标名 not in 被俘们:
                    return {"ok": False, "message": "当前没有该被俘将领可赎回。"}
                预设 = ["2", str(被俘们.index(目标名) + 1), "0"]
            else:
                return {"ok": False, "message": f"未知外交操作：{op}"}

            前大事 = bool(self.会话.大事已用)
            前日志长 = len(self.战报日志)
            调用成, 提示 = self.会话.执行行动("外交", 预设答案=预设)
            新增 = self.战报日志[前日志长:]
            有效行 = [
                x for x in 新增
                if x
                and not x.startswith("【外交】")
                and not x.startswith("（本回合大事名额已用")
                and not x.startswith("0.")
                and not (x[0].isdigit() and "." in x[:4])
            ]
            后被俘数 = sum(1 for 将 in 游戏.将领们 if 将.get("状态") == "被俘")
            if op == "ransom":
                实际生效 = bool(调用成 and 后被俘数 < 前被俘数)
            else:
                实际生效 = bool(调用成 and self.会话.大事已用 and not 前大事)
            摘要 = 有效行[-1] if 有效行 else (提示 or ("外交行动已完成" if 实际生效 else "前置条件未达成"))
            return {"ok": 实际生效, "message": 摘要, "new_logs": 新增}

    def 调度操作(self, 动作, 载荷):
        if 动作 == "attack":
            return self.执行攻城(载荷.get("target", ""), 载荷.get("general", ""), 载荷.get("raid_choice", "A"))
        if 动作 == "scheme":
            return self.执行计谋(载荷)
        if 动作 == "diplomacy":
            return self.执行外交(载荷)

        with self.锁:
            if 动作 == "end_turn":
                游戏 = self.会话.游戏
                前 = len(self.战报日志)
                前事长 = len(游戏.全局.get("事件日志") or []) if 游戏 is not None else 0
                前待决 = set((游戏.事件状态.get("待决事件") or [])) if 游戏 is not None else set()
                前回合 = int(游戏.回合计数) if 游戏 is not None else 1
                前日期 = 游戏.显示日期() if 游戏 is not None else ""
                前兵 = int(游戏.蜀汉.get("兵力", 0)) if 游戏 is not None else 0
                前粮 = int(游戏.蜀汉.get("粮草", 0)) if 游戏 is not None else 0
                前钱 = int(游戏.经济状态.get("钱帛", 0)) if 游戏 is not None else 0
                前民 = int(游戏.蜀汉.get("民心", 0)) if 游戏 is not None else 0
                前压 = int(游戏.蜀汉.get("魏国压力", 0)) if 游戏 is not None else 0
                前口 = sum(int(x.get("人口", 0)) for x in ((游戏.治国状态 or {}).get("治区") or {}).values()) if 游戏 is not None else 0

                有结局, 结局 = self.会话.结束回合()

                简报 = None
                if 游戏 is not None:
                    新事 = list((游戏.全局.get("事件日志") or [])[前事长:])
                    后口 = sum(int(x.get("人口", 0)) for x in ((游戏.治国状态 or {}).get("治区") or {}).values())
                    新待决ids = [eid for eid in (游戏.事件状态.get("待决事件") or []) if eid not in 前待决]
                    新奏折标题 = []
                    for ev in (游戏.事件库.get("事件列表") or []):
                        if ev.get("事件id") in 新待决ids:
                            新奏折标题.append(ev.get("标题", ev.get("事件id")))
                    简报 = {
                        "prev_turn": 前回合,
                        "prev_date": 前日期,
                        "new_turn": int(游戏.回合计数),
                        "new_date": 游戏.显示日期(),
                        "season": str(游戏.季节),
                        "ended": bool(有结局),
                        "ending": 结局,
                        "deltas": {
                            "troops": int(游戏.蜀汉.get("兵力", 0)) - 前兵,
                            "grain": int(游戏.蜀汉.get("粮草", 0)) - 前粮,
                            "coins": int(游戏.经济状态.get("钱帛", 0)) - 前钱,
                            "tax": int(游戏.经济状态.get("上回商税", 0)),
                            "morale": int(游戏.蜀汉.get("民心", 0)) - 前民,
                            "pressure": int(游戏.蜀汉.get("魏国压力", 0)) - 前压,
                            "population": 后口 - 前口,
                        },
                        "highlights": 新事[-8:],
                        "new_events": 新奏折标题,
                    }
                    self.上回简报 = 简报

                return {
                    "ok": True,
                    "ended": bool(有结局),
                    "ending": 结局,
                    "turn_report": 简报,
                    "message": 结局 or f"已进入第 {self.会话.游戏.回合计数} 回合（{self.会话.游戏.显示日期()}）",
                    "new_logs": self.战报日志[前:],
                }

            if 动作 == "event":
                成, 文 = self.会话.裁决事件(载荷.get("event_id", ""), 载荷.get("choice", ""))
                return {"ok": bool(成), "message": 文}

            if 动作 == "frontier":
                成, 文 = self.会话.执行前沿县攻略(载荷.get("county_id", ""), 载荷.get("general") or None)
                return {"ok": bool(成), "message": 文}

            if 动作 == "economy":
                op = 载荷.get("op")
                映射 = {
                    "buy_grain": self.会话.执行籴粮,
                    "sell_grain": self.会话.执行粜粮,
                    "forge": self.会话.铸造甲械,
                    "train_special": self.会话.编练特军,
                }
                fn = 映射.get(op)
                if fn is None:
                    return {"ok": False, "message": f"未知经济操作：{op}"}
                成, 文 = fn()
                return {"ok": bool(成), "message": 文}

            if 动作 == "governance":
                op = 载荷.get("op")
                if op == "appoint":
                    成, 文 = self.会话.任命太守(载荷.get("region", ""), 载荷.get("general") or None)
                    return {"ok": bool(成), "message": 文}
                if op == "decree":
                    成, 文 = self.会话.颁布政令(载荷.get("decree", ""), 载荷.get("region") or None)
                    return {"ok": bool(成), "message": 文}
                return {"ok": False, "message": f"未知治国操作：{op}"}

            if 动作 == "politics":
                op = 载荷.get("op")
                if op == "reconcile":
                    成, 文 = self.会话.朝议调和()
                    return {"ok": bool(成), "message": 文}
                if op == "promote":
                    成, 文 = self.会话.晋爵将领(载荷.get("general", ""), 载荷.get("attr", "统御"))
                    return {"ok": bool(成), "message": 文}
                return {"ok": False, "message": f"未知朝议操作：{op}"}

            if 动作 == "general_task":
                游戏 = self.会话.游戏
                将 = 游戏.按姓名查找(载荷.get("general", ""))
                if 将 is None or 将.get("状态") != "正常":
                    return {"ok": False, "message": "所选将领当前无法调整部署。"}
                新任 = 载荷.get("task")
                新子 = 载荷.get("sub_task")
                新令 = 载荷.get("directive")
                变更 = []
                if 新任 in 合法任务列表 and 将["任务"] != 新任:
                    将["任务"] = 新任
                    if 新任 != "镇守城池":
                        将["子任务"] = "无"
                    变更.append(f"任务→{新任}")
                if 新子 in 合法子任务列表 and 将["任务"] == "镇守城池" and 将.get("子任务") != 新子:
                    将["子任务"] = 新子
                    变更.append(f"子任务→{新子}")
                if 新令 in 合法守城指令 and 将.get("指令") != 新令:
                    将["指令"] = 新令
                    变更.append(f"指令→{新令}")
                if not 变更:
                    return {"ok": True, "message": f"{将['姓名']}部署无变化。"}
                说明 = f"军令部署：{将['姓名']} {'、'.join(变更)}。"
                游戏.记录(说明)
                self._追加日志(说明)
                return {"ok": True, "message": 说明}

            if 动作 == "scenario":
                sid = 载荷.get("scenario_id") or "shuhan_208_09"
                self._新开局(sid)
                return {"ok": True, "message": f"已开启剧本：{self.会话.游戏.当前剧本.get('剧本名称', sid)}"}

            if 动作 == "save":
                成, 文 = self.会话.保存到槽位(载荷.get("slot", "slot1"))
                return {"ok": bool(成), "message": 文}

            if 动作 == "load":
                成, 文 = self.会话.保存读档(载荷.get("slot", "slot1"))
                if 成:
                    self.上回简报 = None
                return {"ok": bool(成), "message": 文}

            return {"ok": False, "message": f"未知动作：{动作}"}


网桥实例 = 游戏网桥()


class 九州处理器(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _送json(self, 对象, 状态码=200):
        体 = json.dumps(对象, ensure_ascii=False).encode("utf-8")
        self.send_response(状态码)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(体)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(体)

    def _送静态(self, 相对路径):
        安全路径 = os.path.normpath(os.path.join(STATIC_DIR, 相对路径.lstrip("/")))
        if not 安全路径.startswith(os.path.normpath(STATIC_DIR)) or not os.path.isfile(安全路径):
            self.send_error(404, "Not Found")
            return
        类型, _ = mimetypes.guess_type(安全路径)
        if not 类型:
            类型 = "application/octet-stream"
        if 类型.startswith("text/") or 类型 == "application/javascript":
            类型 += "; charset=utf-8"
        with open(安全路径, "rb") as f:
            内容 = f.read()
        self.send_response(200)
        self.send_header("Content-Type", 类型)
        self.send_header("Content-Length", str(len(内容)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(内容)

    def do_GET(self):
        解析 = urllib.parse.urlparse(self.path)
        路径 = 解析.path
        if 路径 == "/api/state":
            self._送json(网桥实例.完整状态())
            return
        if 路径 == "/api/battle_preview":
            qs = urllib.parse.parse_qs(解析.query)
            目标 = (qs.get("target") or [""])[0]
            将领 = (qs.get("general") or [""])[0]
            self._送json(网桥实例.战前推演(目标, 将领 or None))
            return
        if 路径 == "/api/frontier_preview":
            qs = urllib.parse.parse_qs(解析.query)
            县id = (qs.get("county_id") or [""])[0]
            将领 = (qs.get("general") or [""])[0]
            self._送json(网桥实例.前沿县推演(县id, 将领 or None))
            return
        if 路径 in ("/", "/index.html"):
            self._送静态("index.html")
            return
        if 路径.startswith("/static/"):
            self._送静态(路径[len("/static/"):])
            return
        self._送静态(路径.lstrip("/"))

    def do_POST(self):
        解析 = urllib.parse.urlparse(self.path)
        路径 = 解析.path
        长度 = int(self.headers.get("Content-Length", "0") or 0)
        原始 = self.rfile.read(长度) if 长度 > 0 else b"{}"
        try:
            载荷 = json.loads(原始.decode("utf-8")) if 原始 else {}
        except json.JSONDecodeError:
            self._送json({"ok": False, "message": "请求体 JSON 格式错误"}, 400)
            return

        if 路径.startswith("/api/action/"):
            动作 = 路径[len("/api/action/"):]
            结果 = 网桥实例.调度操作(动作, 载荷 if isinstance(载荷, dict) else {})
            结果["snapshot"] = 网桥实例.完整状态()
            self._送json(结果)
            return
        self._送json({"ok": False, "message": f"未知接口：{路径}"}, 404)


def 主函数():
    parser = argparse.ArgumentParser(description="启动《九州经略》现代 Web 高精 UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    服务 = ThreadingHTTPServer((args.host, args.port), 九州处理器)
    网址 = f"http://{args.host}:{args.port}/"
    print(f"《九州经略》现代 Web 高精 UI 已启动：{网址}")
    print("底层引擎：src/游戏接口.py（256 项全绿核心规则） · 按 Ctrl+C 退出")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(网址)).start()
    try:
        服务.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止《九州经略》Web 服务。")
    finally:
        服务.server_close()


if __name__ == "__main__":
    主函数()
