# -*- coding: utf-8 -*-
"""战区地理与县级控制引擎模块（M4-A 新增；位于 src/，严禁依赖 ui/ 与 assets/）。

职责：
1. 读取 `config/map_v2/208-09_core/` 下的只读交通网与势力配置（`factions_control.json`、
   `graph_logistics.json`、`geometries_overview.json`、`gazetteer_notes.json`）；
2. 作为运行期县级势力归属的单一事实源：合并「剧本默认归属 + 大城攻占映射 + 县级覆写」；
3. 提供「前沿县」查询（与己方控制县严格共边相邻的敌控县）、确定性地形守备值计算、
   偏师攻略判定与郡级部分占领统计（写入存档契约 v2 的 `疆域控制` 段）。

技术约束：纯 Python 标准库（json / os），零随机，完全确定性，不依赖 ui/。
"""
import json
import os

import config_loader

默认地图包相对目录 = os.path.join("config", "map_v2", "208-09_core")
_缓存图 = {}


def _读json(路径):
    if not os.path.isfile(路径):
        return None
    with open(路径, "r", encoding="utf-8") as 文件:
        return json.load(文件)


def 载入战区地理(地图包目录=None):
    """载入并缓存只读共边县网与势力映射。缺失时返回 None（优雅降级）。"""
    目录 = 地图包目录 or os.path.join(config_loader.项目根目录, 默认地图包相对目录)
    if 目录 in _缓存图:
        return _缓存图[目录]

    geom = _读json(os.path.join(目录, "geometries_overview.json"))
    factions = _读json(os.path.join(目录, "factions_control.json"))
    logistics = _读json(os.path.join(目录, "graph_logistics.json"))
    notes = _读json(os.path.join(目录, "gazetteer_notes.json")) or {}
    if not geom or not factions or not logistics:
        _缓存图[目录] = None
        return None

    郡们 = geom.get("commanderies") or {}
    州们 = geom.get("provinces") or {}
    县们 = geom.get("counties") or {}

    prov_def = factions.get("province_defaults") or {}
    cmd_ov = factions.get("commandery_overrides") or {}
    cnt_ov = factions.get("county_overrides") or {}
    城县表 = factions.get("city_capture_counties") or {}

    县基础势力 = {}
    县元数据 = {}
    县属大城 = {}
    for 城名, cid列表 in 城县表.items():
        for cid in cid列表:
            县属大城[cid] = 城名

    for cid, citem in sorted(县们.items()):
        cmd_id = citem.get("commandery_id")
        cmd = 郡们.get(cmd_id) or {}
        pid = cmd.get("province_id")
        prov = 州们.get(pid) or {}
        归属 = prov_def.get(pid, "群雄")
        if cmd_id in cmd_ov:
            归属 = cmd_ov[cmd_id]
        if cid in cnt_ov:
            归属 = cnt_ov[cid]
        县基础势力[cid] = 归属
        note = notes.get(cid) or {}
        县元数据[cid] = {
            "entity_id": cid,
            "县名": note.get("name") or citem.get("name") or cid,
            "郡名": note.get("commandery_name") or cmd.get("name") or "",
            "州名": note.get("province_name") or prov.get("name") or "",
            "关联大城": 县属大城.get(cid, ""),
        }

    邻接表 = {cid: [] for cid in 县们}
    for edge in logistics.get("county_adjacency_edges") or []:
        a = edge.get("from_county")
        b = edge.get("to_county")
        if a not in 县们 or b not in 县们 or a == b:
            continue
        坡度 = round(float(edge.get("avg_border_slope_deg", 0.0)), 2)
        河谷 = bool(edge.get("has_river_corridor", False))
        共边 = round(float(edge.get("shared_border_km", 0.0)), 1)
        邻接表[a].append({"entity_id": b, "平均坡度": 坡度, "河谷走廊": 河谷, "共边km": 共边})
        邻接表[b].append({"entity_id": a, "平均坡度": 坡度, "河谷走廊": 河谷, "共边km": 共边})
    for cid in 邻接表:
        邻接表[cid].sort(key=lambda x: (-x["共边km"], x["entity_id"]))

    数据 = {
        "县基础势力": 县基础势力,
        "县元数据": 县元数据,
        "城县表": 城县表,
        "邻接表": 邻接表,
    }
    _缓存图[目录] = 数据
    return 数据


def 当前县级势力(敌方城池=None, 县级覆写=None, 地图包目录=None):
    """计算实时 195 县势力归属：基础势力 → 已攻占敌方大城映射 → 县级部分占领覆写。"""
    地理 = 载入战区地理(地图包目录)
    if 地理 is None:
        return {}
    映射 = dict(地理["县基础势力"])
    城县表 = 地理["城县表"]
    if isinstance(敌方城池, dict):
        for 城名, 内容 in 敌方城池.items():
            归属 = 内容.get("归属")
            if 城名 in 城县表 and 归属:
                for cid in 城县表[城名]:
                    if cid in 映射:
                        映射[cid] = 归属
    if isinstance(县级覆写, dict):
        for cid, 归属 in 县级覆写.items():
            if cid in 映射 and isinstance(归属, str) and 归属:
                映射[cid] = 归属
    return 映射


def 计算县守备值(最小坡度, 河谷走廊, 前沿规则):
    """确定性前沿县守备值 = int(基础守备 × (1 + 坡度系数 × 坡度) × 河谷折减)。"""
    基础 = int(前沿规则["基础守备"])
    坡系 = float(前沿规则["坡度系数"])
    河折 = float(前沿规则["河谷折减"]) if 河谷走廊 else 1.0
    return max(500, int(基础 * (1.0 + 坡系 * float(最小坡度)) * 河折))


def 可攻略前沿县(敌方城池, 县级覆写=None, 前沿规则=None, 己方势力="蜀汉",
               目标势力们=("曹魏",), 地图包目录=None):
    """列出全部与己方实时控制县严格共边相邻的敌控前沿县（确定性排序）。"""
    地理 = 载入战区地理(地图包目录)
    if 地理 is None:
        return []
    规则 = 前沿规则 or config_loader.内置默认配置()["战斗"]["前沿县攻略"]
    势力表 = 当前县级势力(敌方城池, 县级覆写, 地图包目录)
    元数据 = 地理["县元数据"]
    邻接 = 地理["邻接表"]

    结果 = []
    for cid, 归属 in sorted(势力表.items()):
        if 归属 not in 目标势力们:
            continue
        己邻边 = [nb for nb in 邻接.get(cid, []) if 势力表.get(nb["entity_id"]) == 己方势力]
        if not 己邻边:
            continue
        # 选择最易通行的一条接入边作为进攻方向（河谷优先，次看最小坡度）
        己邻边.sort(key=lambda e: (0 if e["河谷走廊"] else 1, e["平均坡度"], e["entity_id"]))
        最佳边 = 己邻边[0]
        元 = 元数据[cid]
        守备 = 计算县守备值(最佳边["平均坡度"], 最佳边["河谷走廊"], 规则)
        关联城 = 元["关联大城"]
        # 若关联大城已归己方，不再显示“削弱敌城”提示
        if 关联城 and isinstance(敌方城池, dict):
            if (敌方城池.get(关联城) or {}).get("归属") == 己方势力:
                关联城 = ""
        结果.append({
            "entity_id": cid,
            "县名": 元["县名"],
            "郡名": 元["郡名"],
            "州名": 元["州名"],
            "归属": 归属,
            "接入己方县": [元数据[e["entity_id"]]["县名"] for e in 己邻边[:3]],
            "最小坡度": round(float(最佳边["平均坡度"]), 1),
            "河谷走廊": bool(最佳边["河谷走廊"]),
            "守备值": 守备,
            "关联大城": 关联城,
        })

    结果.sort(key=lambda x: (0 if x["关联大城"] else 1, x["守备值"], x["entity_id"]))
    return 结果


def 偏师攻略判定(有效兵力, 领将, 县信息, 前沿规则):
    """确定性偏师攻略前沿县判定。返回 (是否可克, 偏师有效兵力, 预计折损, 粮耗, 说明)。"""
    if 领将 is None or 领将.get("状态") != "正常":
        return False, 0, 0, int(前沿规则["粮草消耗"]), "所选将领当前无法领兵出征。"
    偏师有效 = int(
        float(有效兵力)
        * float(前沿规则["偏师兵力比例"])
        * (1.0 + int(领将.get("统御", 0)) * float(前沿规则["将领统御加成"]))
    )
    守备 = int(县信息["守备值"])
    粮耗 = int(前沿规则["粮草消耗"])
    if 偏师有效 > 守备:
        折损 = int(守备 * float(前沿规则["折损系数"]))
        地形文 = "（河谷走廊助进）" if 县信息.get("河谷走廊") else f"（山道坡度 {县信息.get('最小坡度', 0.0):.1f}°）"
        return True, 偏师有效, 折损, 粮耗, (
            f"偏师必克！{领将['姓名']}率偏师（有效 {偏师有效:,} > 县防 {守备:,}）攻取"
            f"「{县信息['县名']}」{地形文}，预计折损 {折损:,}、耗粮 {粮耗}。"
        )
    return False, 偏师有效, 0, 粮耗, (
        f"偏师兵力不足（有效 {偏师有效:,} ≤ 县防 {守备:,}），无法攻克「{县信息['县名']}」。"
    )


def 计算部分占领统计(敌方城池, 县级覆写=None, 地图包目录=None):
    """统计处于多势力割据/部分占领状态的郡级县数分布，供存档 v2 与战区展示使用。"""
    地理 = 载入战区地理(地图包目录)
    if 地理 is None:
        return {}
    势力表 = 当前县级势力(敌方城池, 县级覆写, 地图包目录)
    元数据 = 地理["县元数据"]
    分郡 = {}
    for cid, 归属 in 势力表.items():
        郡名 = 元数据[cid]["郡名"]
        if not 郡名:
            continue
        槽 = 分郡.setdefault(郡名, {})
        槽[归属] = 槽.get(归属, 0) + 1
    return {
        郡名: dict(sorted(分布.items()))
        for 郡名, 分布 in sorted(分郡.items())
        if len(分布) >= 2
    }
