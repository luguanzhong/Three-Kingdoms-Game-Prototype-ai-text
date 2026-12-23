# -*- coding: utf-8 -*-
"""跨局持久化《九州功业榜》（结局档案与确定性战略勋章引擎；位于 src/，严禁依赖 ui/ 与 assets/）。

职责：
1. 维护 8 枚确定性战略勋章目录与三大历史年代 8 套剧本的跨局通关纪录；
2. 持久化至 `saves/achievements.json`（跟随 `save_manager.默认存档目录()`，测试可无侵入隔离）；
3. 纯 Python 标准库（json / os / time），零随机，损坏或不可写时优雅回退空档案绝不崩溃。
"""
import json
import os
import time

import save_manager
import scenario_loader

功业文件名 = "achievements.json"

勋章目录 = (
    {
        "id": "shu_victory",
        "名称": "兴复汉室",
        "印字": "汉",
        "阵营": "蜀汉",
        "条件": "率蜀汉克复洛阳，达成胜局结局",
    },
    {
        "id": "wei_victory",
        "名称": "四海归魏",
        "印字": "魏",
        "阵营": "曹魏",
        "条件": "率曹魏平定成都，达成胜局结局",
    },
    {
        "id": "wu_victory",
        "名称": "江东霸业",
        "印字": "吴",
        "阵营": "东吴",
        "条件": "率孙吴克复主目标城池，达成胜局结局",
    },
    {
        "id": "bloodless_win",
        "名称": "不战屈兵",
        "印字": "劝",
        "阵营": "通用",
        "条件": "单局遣高智使臣劝降敌城守将归附",
    },
    {
        "id": "frontier_master",
        "名称": "逐县拓土",
        "印字": "拓",
        "阵营": "通用",
        "条件": "遣偏师攻克敌控前沿县，拓展补给通道",
    },
    {
        "id": "merit_promote",
        "名称": "论功封爵",
        "印字": "爵",
        "阵营": "通用",
        "条件": "麾下名将累积功勋完成论功晋爵",
    },
    {
        "id": "elite_arsenal",
        "名称": "富国强兵",
        "印字": "甲",
        "阵营": "通用",
        "条件": "编练满 3 营阵营特色兵种，或铸成 3 级神机玄甲",
    },
    {
        "id": "cross_era_sage",
        "名称": "纵横三代",
        "印字": "史",
        "阵营": "通用",
        "条件": "在至少 2 个不同历史年代剧本中留下通关纪录",
    },
)

_评级权重 = {"大捷": 4, "险胜": 3, "中立": 2, "饮恨": 1}


def 功业文件路径(目录=None):
    基 = 目录 or save_manager.默认存档目录()
    return os.path.join(基, 功业文件名)


def 默认档案():
    return {
        "契约版本": 1,
        "已获勋章": {},
        "剧本通关": {},
        "累计通关次": 0,
    }


def 载入功业档案(目录=None):
    路径 = 功业文件路径(目录)
    if not os.path.isfile(路径):
        return 默认档案()
    try:
        with open(路径, "r", encoding="utf-8") as 文件:
            数据 = json.load(文件)
        if not isinstance(数据, dict):
            return 默认档案()
        return {
            "契约版本": int(数据.get("契约版本", 1)),
            "已获勋章": dict(数据.get("已获勋章") or {}),
            "剧本通关": dict(数据.get("剧本通关") or {}),
            "累计通关次": int(数据.get("累计通关次", 0)),
        }
    except (OSError, json.JSONDecodeError, ValueError):
        return 默认档案()


def 保存功业档案(档案, 目录=None):
    路径 = 功业文件路径(目录)
    try:
        父 = os.path.dirname(路径)
        if 父:
            os.makedirs(父, exist_ok=True)
        with open(路径, "w", encoding="utf-8") as 文件:
            json.dump(档案, 文件, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def _授予勋章(档案, 勋章id, 说明=""):
    已获 = 档案.setdefault("已获勋章", {})
    if 勋章id in 已获:
        return False
    已获[勋章id] = {
        "获得时间": time.strftime("%Y-%m-%d %H:%M"),
        "说明": str(说明),
    }
    return True


def _判定结局评级(游戏, 结局文本):
    玩家 = 游戏.玩家势力名()
    主目标 = 游戏.主目标城池名()
    if (游戏.敌方城池.get(主目标) or {}).get("归属") == 玩家:
        return "大捷"
    文 = str(结局文本 or "")
    角色 = getattr(游戏, "_阵营角色", {}) or {}
    if 角色.get("胜局文案") and 文 == 角色.get("胜局文案"):
        return "大捷"
    if 角色.get("败局文案") and 文 == 角色.get("败局文案"):
        return "饮恨"
    if 角色.get("险胜文案") and 文 == 角色.get("险胜文案"):
        return "险胜"
    if any(k in 文 for k in ("大捷", "一统", "归心", "功成", "旧都", "霸业", "威震华夏")):
        return "大捷"
    if any(k in 文 for k in ("重蹈覆辙", "功亏一篑", "动摇", "倾覆", "绝响", "折戟")):
        return "饮恨"
    if any(k in 文 for k in ("可为", "不可挡", "指日可待", "稳固")):
        return "险胜"
    return "中立"


def 同步局中勋章(游戏, 目录=None):
    """根据当前局势确定性点亮局中可达成勋章（不战屈兵 / 逐县拓土 / 论功封爵 / 富国强兵）。返回新获勋章 id 列表。"""
    if 游戏 is None:
        return []
    档案 = 载入功业档案(目录)
    新获 = []
    剧本名 = (游戏.当前剧本 or {}).get("剧本名称", "九州经略")

    # 1. 逐县拓土：存在非剧本初态的玩家夺县覆写
    玩家 = 游戏.玩家势力名()
    初覆 = (游戏.当前剧本 or {}).get("初始县级覆写") or {}
    县覆 = (游戏.疆域控制 or {}).get("县级覆写") or {}
    if any(v == 玩家 and 初覆.get(k) != 玩家 for k, v in 县覆.items()):
        if _授予勋章(档案, "frontier_master", f"于《{剧本名}》遣偏师拓土"):
            新获.append("frontier_master")

    # 2. 不战屈兵：编年史或事件日志中记有劝降归附
    编年 = (游戏.事件状态 or {}).get("编年史") or []
    日志 = (游戏.全局 or {}).get("事件日志") or []
    if any("劝降" in str(c.get("标题", "")) or "献" in str(c.get("内容", "")) for c in 编年) or any("来降" in str(x) for x in 日志):
        if _授予勋章(档案, "bloodless_win", f"于《{剧本名}》不战而下敌城"):
            新获.append("bloodless_win")

    # 3. 论功封爵：有将领已完成晋爵
    晋表 = (游戏.政治状态 or {}).get("已晋爵次数") or {}
    if any(int(v or 0) > 0 for v in 晋表.values()):
        if _授予勋章(档案, "merit_promote", f"于《{剧本名}》论功行赏晋爵"):
            新获.append("merit_promote")

    # 4. 富国强兵：满 3 营特军或 3 级神机玄甲
    经 = 游戏.经济状态 or {}
    if int(经.get("特军营数", 0)) >= 3 or int(经.get("甲械等级", 0)) >= 3:
        if _授予勋章(档案, "elite_arsenal", f"于《{剧本名}》铸成神兵劲旅"):
            新获.append("elite_arsenal")

    if 新获:
        保存功业档案(档案, 目录)
    return 新获


def 记录结局达成(游戏, 结局文本, 目录=None):
    """在单局抵达结局时，确定性记录该剧本通关档案并判定阵营胜局与跨年代勋章。"""
    if 游戏 is None:
        return []
    新获 = 同步局中勋章(游戏, 目录)
    档案 = 载入功业档案(目录)
    剧本 = 游戏.当前剧本 or {}
    sid = str(剧本.get("剧本标识", "shuhan_208_09"))
    切面 = str(剧本.get("历史切面", "208-09"))
    玩家 = 游戏.玩家势力名()
    评级 = _判定结局评级(游戏, 结局文本)
    回合 = int(getattr(游戏, "回合计数", 1))
    兵力 = int((游戏.蜀汉 or {}).get("兵力", 0))

    通关表 = 档案.setdefault("剧本通关", {})
    旧 = 通关表.get(sid) or {}
    旧权 = _评级权重.get(旧.get("最佳评级", ""), 0)
    新权 = _评级权重.get(评级, 1)
    最短回 = 旧.get("最短胜局回合")
    if 评级 in ("大捷", "险胜"):
        最短回 = 回合 if 最短回 is None else min(int(最短回), 回合)
    通关表[sid] = {
        "剧本标识": sid,
        "剧本名称": str(剧本.get("剧本名称", sid)),
        "历史切面": 切面,
        "阵营": 玩家,
        "最佳评级": 评级 if 新权 >= 旧权 else 旧.get("最佳评级", 评级),
        "最短胜局回合": 最短回,
        "最高兵力": max(int(旧.get("最高兵力", 0)), 兵力),
        "通关次数": int(旧.get("通关次数", 0)) + 1,
        "最近通关": time.strftime("%Y-%m-%d %H:%M"),
    }
    档案["累计通关次"] = int(档案.get("累计通关次", 0)) + 1

    if 评级 == "大捷":
        胜映射 = {"蜀汉": "shu_victory", "曹魏": "wei_victory", "东吴": "wu_victory"}
        mid = 胜映射.get(玩家)
        if mid and _授予勋章(档案, mid, f"第 {回合} 回合通关《{剧本.get('剧本名称', sid)}》"):
            新获.append(mid)

    # 纵横三代：跨 2 个及以上历史年代留下通关纪录
    已通年代 = {str(v.get("历史切面", "")) for v in 通关表.values() if v.get("历史切面")}
    if len(已通年代) >= 2:
        if _授予勋章(档案, "cross_era_sage", f"已纵横 {len(已通年代)} 个历史年代"):
            新获.append("cross_era_sage")

    保存功业档案(档案, 目录)
    return 新获


def 功业汇总(目录=None):
    """返回供界面渲染的完整《九州功业榜》快照（8 枚勋章 + 全部可用剧本通关矩阵）。"""
    档案 = 载入功业档案(目录)
    已获 = 档案.get("已获勋章") or {}
    通关 = 档案.get("剧本通关") or {}

    勋章列表 = []
    for 项 in 勋章目录:
        记录 = 已获.get(项["id"])
        勋章列表.append({
            "id": 项["id"],
            "名称": 项["名称"],
            "印字": 项["印字"],
            "阵营": 项["阵营"],
            "条件": 项["条件"],
            "已获得": bool(记录),
            "获得时间": (记录 or {}).get("获得时间", ""),
            "说明": (记录 or {}).get("说明", ""),
        })

    剧本记录 = []
    for sc in scenario_loader.列出剧本():
        sid = sc["剧本标识"]
        条 = 通关.get(sid) or {}
        剧本记录.append({
            "剧本标识": sid,
            "剧本名称": sc["剧本名称"],
            "历史切面": sc["历史切面"],
            "默认阵营": sc["默认阵营"],
            "已通关": bool(条),
            "最佳评级": 条.get("最佳评级", "未启"),
            "最短胜局回合": 条.get("最短胜局回合"),
            "最高兵力": int(条.get("最高兵力", 0)),
            "通关次数": int(条.get("通关次数", 0)),
        })

    return {
        "勋章列表": 勋章列表,
        "已获勋章数": sum(1 for x in 勋章列表 if x["已获得"]),
        "勋章总数": len(勋章列表),
        "剧本记录": 剧本记录,
        "已通剧本数": sum(1 for x in 剧本记录 if x["已通关"]),
        "剧本总数": len(剧本记录),
        "累计通关次": int(档案.get("累计通关次", 0)),
    }
