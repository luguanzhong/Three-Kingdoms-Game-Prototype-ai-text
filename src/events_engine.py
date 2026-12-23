# -*- coding: utf-8 -*-
"""历史事件链与民生抉择引擎（M5-A 新增；位于 src/，严禁依赖 ui/ 与 assets/）。

职责：
1. 读取并校验 `config/events/208_09.json`（缺失或损坏时安全回退内置兜底，绝不崩溃）；
2. 按确定性硬条件（势力、回合、季节、治区数）检查触发事件，登记入非阻塞「待决事件」队列，
   不在回合结算中擅自改写旧数值曲线（保持 242 项既有回归与 126 项旧自测 100% 零漂移）；
3. 玩家裁决事件选项后，按确定性规则结算粮草、兵力、精锐、民心、情报、外交与治区民生变化，
   并将裁决与史实纪事永久沉淀入《本局编年史》；
4. 纯标准库（json / os），零随机，完全确定性。
"""
import json
import os

import config_loader

默认事件库相对路径 = os.path.join("config", "events", "208_09.json")
最后错误信息 = ""


def _深拷贝(值):
    if isinstance(值, dict):
        return {k: _深拷贝(v) for k, v in 值.items()}
    if isinstance(值, list):
        return [_深拷贝(v) for v in 值]
    return 值


def 内置兜底事件库():
    return {"契约版本": 1, "历史切面": "208-09", "事件列表": []}


def 载入事件库(路径=None):
    """载入并基础校验只读事件库 JSON，返回深拷贝。"""
    global 最后错误信息
    最后错误信息 = ""
    目标 = 路径 or os.path.join(config_loader.项目根目录, 默认事件库相对路径)
    try:
        with open(目标, "r", encoding="utf-8") as 文件:
            数据 = json.load(文件)
        if not isinstance(数据, dict) or not isinstance(数据.get("事件列表"), list):
            raise ValueError("缺少 事件列表 数组")
        合法列表 = []
        for 项 in 数据["事件列表"]:
            if not isinstance(项, dict):
                continue
            if not 项.get("事件id") or not 项.get("标题") or not isinstance(项.get("选项"), list):
                continue
            合法列表.append(_深拷贝(项))
        return {
            "契约版本": int(数据.get("契约版本", 1)),
            "历史切面": str(数据.get("历史切面", "208-09")),
            "事件列表": 合法列表,
        }
    except (OSError, json.JSONDecodeError, ValueError) as 异常:
        最后错误信息 = f"事件库加载失败（{目标}）：{异常}，已回退空事件库。"
        return 内置兜底事件库()


def 初始化事件状态(剧本名="建安十三年 · 蜀汉突围", 开局日期="建安十三年九月", 玩家称谓="蜀汉"):
    """构建全新开局的事件队列与本局编年史状态字典（可序列化写入存档契约 v2）。"""
    日期文 = str(开局日期)
    开篇内容 = (
        f"{玩家称谓}启幕，建安十三年风云骤起。"
        if 日期文.startswith("建安十三年")
        else f"{玩家称谓}启幕，{日期文}风云骤起。"
    )
    return {
        "待决事件": [],
        "已触发": [],
        "编年史": [
            {
                "回合": 1,
                "日期": 日期文,
                "类别": "开篇",
                "标题": str(剧本名),
                "内容": 开篇内容,
            }
        ],
    }


def 追加编年史(事件状态, 回合, 日期, 类别, 标题, 内容):
    """向本局编年史追加一条确定性纪事。"""
    表 = 事件状态.setdefault("编年史", [])
    表.append({
        "回合": int(回合),
        "日期": str(日期),
        "类别": str(类别),
        "标题": str(标题),
        "内容": str(内容),
    })


def _条件满足(事件, 玩家势力, 回合, 季节, 治区数, 剧本标识=None):
    适用剧本 = 事件.get("适用剧本") or []
    if 适用剧本 and 剧本标识 not in 适用剧本:
        return False
    适用 = 事件.get("适用势力") or []
    if 适用 and 玩家势力 not in 适用:
        return False
    条件 = 事件.get("触发条件") or {}
    if "最小回合" in 条件 and int(回合) < int(条件["最小回合"]):
        return False
    if "季节" in 条件 and str(季节) != str(条件["季节"]):
        return False
    if "最小治区数" in 条件 and int(治区数) < int(条件["最小治区数"]):
        return False
    return True


def 检查触发事件(事件状态, 事件库, 玩家势力, 回合, 季节, 治国状态, 剧本标识=None):
    """按确定性硬条件检查新触发事件并加入待决队列（不改写旧数值，返回新触发事件列表）。"""
    已触发 = 事件状态.setdefault("已触发", [])
    待决 = 事件状态.setdefault("待决事件", [])
    已触发集 = set(已触发)
    治区数 = len((治国状态 or {}).get("治区") or {})
    新触发 = []
    for 事件 in (事件库 or {}).get("事件列表") or []:
        eid = 事件.get("事件id")
        if not eid or eid in 已触发集:
            continue
        if _条件满足(事件, 玩家势力, 回合, 季节, 治区数, 剧本标识=剧本标识):
            已触发.append(eid)
            已触发集.add(eid)
            待决.append(eid)
            新触发.append(事件)
    return 新触发


def _按id查事件(事件库, 事件id):
    for 事件 in (事件库 or {}).get("事件列表") or []:
        if 事件.get("事件id") == 事件id:
            return 事件
    return None


def _应用治区增量(治区表, 筛选名集合, 农桑增=0, 归顺增=0, 人口增幅=0.0):
    for 名, 条 in 治区表.items():
        if 筛选名集合 is not None and 名 not in 筛选名集合:
            continue
        if 农桑增:
            条["农桑"] = max(0, min(100, int(条.get("农桑", 50)) + int(农桑增)))
        if 归顺增:
            条["归顺度"] = max(0, min(100, int(条.get("归顺度", 80)) + int(归顺增)))
        if 人口增幅:
            旧口 = int(条.get("人口", 50000))
            增量 = int(旧口 * float(人口增幅))
            if 人口增幅 > 0:
                增量 = max(100, 增量)
            条["人口"] = max(1000, 旧口 + 增量)


def 裁决事件(事件状态, 事件库, 事件id, 选项键, 蜀汉, 东吴, 情报, 治国状态,
             回合, 日期文本, 精锐上限=100):
    """玩家裁决一条待决奏议/历史事件（100% 确定性结算，零随机）。返回 (是否成功, 说明文案)。"""
    待决 = 事件状态.setdefault("待决事件", [])
    if 事件id not in 待决:
        return False, f"事件「{事件id}」当前不在待决奏议中（或已裁决）。"
    事件 = _按id查事件(事件库, 事件id)
    if 事件 is None:
        return False, f"未在事件库中找到事件：{事件id}"

    键 = str(选项键 or "").strip().upper()
    选项 = next((x for x in (事件.get("选项") or []) if str(x.get("键", "")).upper() == 键), None)
    if 选项 is None:
        return False, f"事件「{事件['标题']}」无选项 {键}。"

    条件 = 选项.get("条件") or {}
    if "最小粮草" in 条件 and 蜀汉["粮草"] < int(条件["最小粮草"]):
        return False, f"粮草不足（选择「{选项['标题']}」需粮草 {条件['最小粮草']}，当前仅余 {蜀汉['粮草']}）。"
    if "最小兵力" in 条件 and 蜀汉["兵力"] < int(条件["最小兵力"]):
        return False, f"兵力不足（选择「{选项['标题']}」需兵力 {条件['最小兵力']}，当前仅余 {蜀汉['兵力']}）。"

    效 = 选项.get("效果") or {}
    if "粮草" in 效:
        蜀汉["粮草"] = max(0, 蜀汉["粮草"] + int(效["粮草"]))
    if "兵力" in 效:
        蜀汉["兵力"] = max(0, 蜀汉["兵力"] + int(效["兵力"]))
    if "精锐比例" in 效:
        蜀汉["精锐比例"] = max(0, min(int(精锐上限), 蜀汉["精锐比例"] + int(效["精锐比例"])))
    if "民心" in 效:
        蜀汉["民心"] = max(0, min(100, 蜀汉["民心"] + int(效["民心"])))
    if "魏国压力" in 效:
        蜀汉["魏国压力"] = max(0, 蜀汉["魏国压力"] + int(效["魏国压力"]))
    if "东吴好感" in 效:
        蜀汉["东吴好感"] = max(0, min(100, 蜀汉["东吴好感"] + int(效["东吴好感"])))
    if "东吴观望" in 效:
        东吴["观望态度"] = max(0, min(100, 东吴["观望态度"] + int(效["东吴观望"])))
    if 效.get("风向情报") is True:
        情报["风向情报"] = True
    if 效.get("粮道情报") is True:
        情报["粮道情报"] = True

    治区表 = (治国状态 or {}).get("治区") or {}
    if any(k in 效 for k in ("全境农桑", "全境归顺", "全境人口增幅")):
        _应用治区增量(
            治区表, None,
            农桑增=效.get("全境农桑", 0),
            归顺增=效.get("全境归顺", 0),
            人口增幅=效.get("全境人口增幅", 0.0),
        )
    if any(k in 效 for k in ("新占农桑", "新占归顺", "新占人口增幅")):
        新占名 = {名 for 名, 条 in 治区表.items() if 条.get("类型") != "核心大城"}
        if 新占名:
            _应用治区增量(
                治区表, 新占名,
                农桑增=效.get("新占农桑", 0),
                归顺增=效.get("新占归顺", 0),
                人口增幅=效.get("新占人口增幅", 0.0),
            )
    for 效键, 字段名 in (("指定治区农桑", "农桑"), ("指定治区归顺", "归顺度")):
        映射 = 效.get(效键)
        if isinstance(映射, dict):
            for 名, 增 in 映射.items():
                if 名 in 治区表:
                    治区表[名][字段名] = max(0, min(100, int(治区表[名].get(字段名, 50)) + int(增)))
    if isinstance(效.get("指定治区人口增幅"), dict):
        for 名, 增幅 in 效["指定治区人口增幅"].items():
            if 名 in 治区表:
                _应用治区增量(治区表, {名}, 人口增幅=float(增幅))

    待决.remove(事件id)
    纪事 = str(选项.get("纪事") or f"裁决《{事件['标题']}》：采行「{选项['标题']}」。")
    追加编年史(事件状态, 回合, 日期文本, 事件.get("类别", "奏议"), f"《{事件['标题']}》· {选项['标题']}", 纪事)
    return True, f"【{事件['类别']} · {事件['标题']}】已采行「{选项['标题']}」：{纪事}"


def 事件汇总(事件状态, 事件库):
    """返回供图形界面渲染的待决奏议列表与本局编年史快照。"""
    待决表 = []
    for eid in (事件状态 or {}).get("待决事件") or []:
        事件 = _按id查事件(事件库, eid)
        if 事件 is not None:
            待决表.append(_深拷贝(事件))
    编年 = [dict(x) for x in ((事件状态 or {}).get("编年史") or [])]
    return {
        "待决列表": 待决表,
        "待决数量": len(待决表),
        "已触发数量": len((事件状态 or {}).get("已触发") or []),
        "编年史": 编年,
    }
