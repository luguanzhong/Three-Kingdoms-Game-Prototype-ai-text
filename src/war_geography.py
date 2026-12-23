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
    城县表 = {k: list(v) for k, v in (factions.get("city_capture_counties") or {}).items()}
    # M4-C：在内存补充蜀汉 5 城辖县映射，支持曹魏/孙吴多阵营攻城与补给线计算（不改动只读数据包哈希）
    for 城名, cid列表 in _扩展城县映射.items():
        if 城名 not in 城县表:
            城县表[城名] = list(cid列表)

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


_扩展城县映射 = {
    "汉中": ["baozhong", "nanzheng", "chenggu"],
    "江陵": ["jz-adm-289922721c7a4f769798", "jz-adm-adff5b39588f1120a917"],
    "永安": ["jz-adm-57ae3153ae5295412b7e"],
    "阆中": ["jz-adm-191c614fb9e94585ff48", "jz-adm-f23d4aa6abe8c92607c9"],
    "成都": ["jz-adm-385e76e1a66fd9b3e7a0"],
}

_阵营补给源县 = {
    "蜀汉": (
        ("成都", "jz-adm-385e76e1a66fd9b3e7a0"),
        ("江陵", "jz-adm-289922721c7a4f769798"),
        ("阆中", "jz-adm-191c614fb9e94585ff48"),
        ("汉中", "baozhong"),
        ("永安", "jz-adm-57ae3153ae5295412b7e"),
    ),
    "曹魏": (
        ("洛阳", "jz-adm-26a379d0a0f049059ea0"),
        ("宛城", "jz-adm-13cc96c81b20a0eda865"),
        ("樊城", "jz-adm-0864cbf8cfe4b58348af"),
        ("襄阳", "jz-adm-2edde66df679829ad862"),
        ("上庸", "xicheng"),
    ),
    "东吴": (
        ("建业", "jz-adm-864e921a85cb9c92677e"),
        ("吴郡", "jz-adm-9a110206cea73621eb18"),
        ("会稽", "jz-adm-04b416461b7afbeb9dc8"),
        ("柴桑", "jz-adm-3addbe3850944247932b"),
        ("江夏", "jz-adm-359ceacf6e0692ffdb98"),
        ("竟陵", "jz-adm-495c10f4c703a4945bfb"),
        ("安陆", "jz-adm-993dac4ac68e6f77e5a5"),
    ),
}
_默认蜀汉补给源县 = _阵营补给源县["蜀汉"]


def 己方补给可达县集合(敌方城池=None, 县级覆写=None, 已结盟=False, 己方势力="蜀汉", 地图包目录=None):
    """纯标准库多源 BFS：返回从己方后方补给枢纽出发、沿己方（及已结盟友军）控制县可达的全部县 id 集合。"""
    地理 = 载入战区地理(地图包目录)
    if 地理 is None:
        return set()
    势力表 = 当前县级势力(敌方城池, 县级覆写, 地图包目录)
    邻接 = 地理["邻接表"]
    城县表 = 地理["城县表"]
    友军 = "蜀汉" if 己方势力 == "东吴" else "东吴"
    允许势力 = {己方势力, 友军} if 已结盟 else {己方势力}

    队列 = []
    可达 = set()
    for _, cid in _阵营补给源县.get(己方势力, _默认蜀汉补给源县):
        if cid in 势力表 and 势力表.get(cid) == 己方势力 and cid not in 可达:
            可达.add(cid)
            队列.append(cid)
    if isinstance(敌方城池, dict):
        for 城名, 内容 in 敌方城池.items():
            if 内容.get("归属") == 己方势力:
                for cid in 城县表.get(城名) or []:
                    if cid in 势力表 and 势力表.get(cid) == 己方势力 and cid not in 可达:
                        可达.add(cid)
                        队列.append(cid)

    指针 = 0
    while 指针 < len(队列):
        u = 队列[指针]
        指针 += 1
        for nb in 邻接.get(u, []):
            v = nb["entity_id"]
            if v not in 可达 and 势力表.get(v) in 允许势力:
                可达.add(v)
                队列.append(v)
    return 可达


def 评估大城补给状态(城名, 敌方城池=None, 县级覆写=None, 已结盟=False, 己方势力="蜀汉", 地图包目录=None):
    """M4-A2：确定性评估攻打指定敌方大城时的我方补给线状态（畅通 / 前线可及 / 断绝）。

    判定口径（与 M2-B 地图补给线 100% 同源）：
    - 畅通：该大城辖县中已有至少 1 县被我方偏师攻克并接入补给网（外围已破，后勤直通城下）；
    - 前线可及：该大城任一辖县与我方补给可达县严格共边相邻（常规前线进攻）；
    - 断绝：该大城处于敌控纵深，与我方补给可达网不接壤（孤军深入）。
    """
    地理 = 载入战区地理(地图包目录)
    if 地理 is None:
        return {"状态": "前线可及", "前哨县": [], "说明": "地理数据包缺失，按常规前线补给处理"}
    目标县们 = list((地理["城县表"] or {}).get(城名) or [])
    if not 目标县们:
        return {"状态": "前线可及", "前哨县": [], "说明": f"「{城名}」未登记辖县映射，按常规前线补给处理"}

    可达 = 己方补给可达县集合(敌方城池, 县级覆写, 已结盟=已结盟, 己方势力=己方势力, 地图包目录=地图包目录)
    元数据 = 地理["县元数据"]
    邻接 = 地理["邻接表"]

    已入网 = [元数据[c]["县名"] for c in 目标县们 if c in 可达]
    if 已入网:
        return {
            "状态": "畅通",
            "前哨县": 已入网,
            "说明": f"己方偏师已控「{'、'.join(已入网[:2])}」，后方粮道直抵{城名}城下（无补给惩罚）",
        }

    前哨 = []
    已见 = set()
    for c in 目标县们:
        for nb in 邻接.get(c, []):
            nid = nb["entity_id"]
            if nid in 可达 and nid not in 已见:
                已见.add(nid)
                前哨.append(元数据[nid]["县名"])
    if 前哨:
        return {
            "状态": "前线可及",
            "前哨县": 前哨[:3],
            "说明": f"粮草可运抵前线「{'、'.join(前哨[:2])}」，攻城额外粮耗略增",
        }

    return {
        "状态": "断绝",
        "前哨县": [],
        "说明": f"后方粮道未接通{城名}外围：孤军深入有效兵力降低、粮耗大增且不可久围（建议先克前沿县）",
    }


def 计算补给与断粮实战参数(目标城名, 基础出征兵力, 原始守军, 补给状态, 断粮剩余, 补给规则, 断粮规则,
                         敌关阻扼列表=(), 雄关规则=None):
    """M4-A2/A3：纯确定性计算补给三档修正、敌城断粮削弱与敌关阻扼后的实战攻防参数。"""
    状态名 = 补给状态.get("状态", "前线可及") if isinstance(补给状态, dict) else str(补给状态)
    if 状态名 == "畅通":
        兵系 = 1.0
        粮系 = 1.0
        可围 = True
    elif 状态名 == "断绝":
        兵系 = float(补给规则["断绝兵力系数"])
        粮系 = float(补给规则["断绝粮耗系数"])
        可围 = False
    else:
        兵系 = 1.0
        粮系 = float(补给规则["前线可及粮耗系数"])
        可围 = True

    实战出征 = int(round(float(基础出征兵力) * 兵系))
    附加粮耗 = max(0, int(round((粮系 - 1.0) * float(补给规则["出征基准附加粮耗"]))))
    有断粮 = int(断粮剩余 or 0) > 0
    削减比 = float(断粮规则["守值削减比例"]) if 有断粮 else 0.0
    实战守军 = max(1, int(round(float(原始守军) * (1.0 - 削减比))))

    敌关们 = list(敌关阻扼列表 or ())
    增防比 = float((雄关规则 or {}).get("敌关阻扼增防比例", 0.0)) if 敌关们 else 0.0
    增损比 = float((雄关规则 or {}).get("敌关阻扼增损比例", 0.0)) if 敌关们 else 0.0
    if 增防比 > 0.0:
        实战守军 = max(1, int(round(float(实战守军) * (1.0 + 增防比))))

    return {
        "目标": 目标城名,
        "补给状态": 状态名,
        "兵力系数": 兵系,
        "粮耗系数": 粮系,
        "允许围攻": 可围,
        "附加粮耗": 附加粮耗,
        "实战出征兵力": 实战出征,
        "断粮剩余": int(断粮剩余 or 0),
        "敌关阻扼": 敌关们,
        "敌关增防比例": 增防比,
        "敌关增损比例": 增损比,
        "实战守军": 实战守军,
    }


# ═══════════════════════════════════════════════════════════════════════════
# M4-A3：战区 6 座核心雄关实体化与「据关阻滞 / 敌关阻扼」
# ═══════════════════════════════════════════════════════════════════════════

核心雄关定义 = (
    {
        "pass_id": "pass-yangping",
        "名称": "阳平关",
        "所在县id": "mianyang",
        "默认归属": "蜀汉",
        "守御战区": ("汉中",),
        "扼守大城": ("成都",),
    },
    {
        "pass_id": "pass-jiange",
        "名称": "剑阁",
        "所在县id": "jz-adm-80cb1932dcb0c13ba87e",
        "默认归属": "蜀汉",
        "守御战区": ("阆中",),
        "扼守大城": ("成都",),
    },
    {
        "pass_id": "pass-baidi",
        "名称": "白帝城·夔门",
        "所在县id": "jz-adm-57ae3153ae5295412b7e",
        "默认归属": "蜀汉",
        "守御战区": ("永安", "江陵"),
        "扼守大城": (),
    },
    {
        "pass_id": "pass-wuguan",
        "名称": "武关",
        "所在县id": "jz-adm-879a37f3e0004fe6a325",
        "默认归属": "曹魏",
        "守御战区": ("襄阳", "宛城"),
        "扼守大城": (),
    },
    {
        "pass_id": "pass-hangu",
        "名称": "函谷关",
        "所在县id": "jz-adm-522e75ad74778c4b19c1",
        "默认归属": "曹魏",
        "守御战区": ("洛阳",),
        "扼守大城": ("洛阳",),
    },
    {
        "pass_id": "pass-hulao",
        "名称": "虎牢关",
        "所在县id": "jz-adm-2e13f84cfce2bf47f2a3",
        "默认归属": "曹魏",
        "守御战区": ("洛阳", "樊城"),
        "扼守大城": ("洛阳",),
    },
)


def 计算核心雄关状态(敌方城池=None, 县级覆写=None, 地图包目录=None):
    """M4-A3/C：根据实时县级归属计算 6 座核心雄关的当前归属与辖县信息。"""
    地理 = 载入战区地理(地图包目录)
    势力表 = 当前县级势力(敌方城池, 县级覆写, 地图包目录) if 地理 is not None else {}
    元数据 = (地理 or {}).get("县元数据") or {}
    结果 = []
    for 关 in 核心雄关定义:
        cid = 关["所在县id"]
        默认归属 = 关.get("默认归属", "蜀汉")
        归属 = 势力表.get(cid, 默认归属)
        结果.append({
            "pass_id": 关["pass_id"],
            "名称": 关["名称"],
            "所在县id": cid,
            "所在县名": (元数据.get(cid) or {}).get("县名", cid),
            "归属": 归属,
            "守御战区": 关["守御战区"],
            "扼守大城": 关["扼守大城"],
        })
    return 结果


def 检查我方据关阻滞(战区位置, 防守将领, 敌方城池=None, 县级覆写=None, 己方势力="蜀汉", 地图包目录=None):
    """M4-A3：己方将领在己控雄关战区执行「驻守险关」且已「据险而守」时，触发敌军进攻兵力阻滞。"""
    if 防守将领 is None or 防守将领.get("状态") != "正常":
        return False, ""
    if 防守将领.get("任务") != "驻守险关" or not 防守将领.get("据险"):
        return False, ""
    for 关 in 计算核心雄关状态(敌方城池, 县级覆写, 地图包目录):
        if 关["归属"] == 己方势力 and 战区位置 in 关["守御战区"]:
            return True, 关["名称"]
    return False, ""


def 检查敌关阻扼(目标城名, 敌方城池=None, 县级覆写=None, 己方势力="蜀汉", 地图包目录=None):
    """M4-A3：若目标大城的所有扼守雄关均仍由非己方控制，则返回 (True, [敌控关名...])；克复任一即解除。"""
    关列表 = [
        关 for 关 in 计算核心雄关状态(敌方城池, 县级覆写, 地图包目录)
        if 目标城名 in 关["扼守大城"]
    ]
    if not 关列表:
        return False, []
    if any(关["归属"] == 己方势力 for 关 in 关列表):
        return False, []
    return True, [关["名称"] for 关 in 关列表]


# ═══════════════════════════════════════════════════════════════════════════
# M6-C：主敌前沿县确定性反扑 AI（零随机、硬条件触发、零漂移旧基线）
# ═══════════════════════════════════════════════════════════════════════════

def 选择敌军前沿反扑目标(敌方城池, 县级覆写=None, 玩家势力="蜀汉", 主敌势力="曹魏",
                    魏国压力=0, 扩张倾向=0, 初始县级覆写=None, 地图包目录=None):
    """M6-C：在高压局势下（压力 ≥ 65 且主敌扩张 ≥ 70），从玩家新夺取的前沿县中确定性选出至多 1 个反扑目标。

    零回归保证：
    - 仅扫描由玩家攻占记入 `县级覆写` 的己方县（排除剧本初始覆写）；
    - 该县必须仍与主敌控制县共边相邻，且若存在关联敌城，则关联敌城须仍归主敌且未处于断粮状态；
    - 无候选或未达高压阈值时返回 None。
    """
    if int(魏国压力 or 0) < 65 or int(扩张倾向 or 0) < 70:
        return None
    if not isinstance(县级覆写, dict) or not 县级覆写:
        return None
    地理 = 载入战区地理(地图包目录)
    if 地理 is None:
        return None

    初覆 = 初始县级覆写 if isinstance(初始县级覆写, dict) else {}
    势力表 = 当前县级势力(敌方城池, 县级覆写, 地图包目录)
    元数据 = 地理["县元数据"]
    邻接 = 地理["邻接表"]

    候选 = []
    for cid, 归属 in sorted(县级覆写.items()):
        if 归属 != 玩家势力:
            continue
        if 初覆.get(cid) == 玩家势力:
            continue
        if cid not in 元数据 or 势力表.get(cid) != 玩家势力:
            continue
        # 若该县原本就是玩家基础势力县，跳过
        if 地理["县基础势力"].get(cid) == 玩家势力:
            continue
        元 = 元数据[cid]
        关联城 = 元.get("关联大城") or ""
        城仍敌控 = False
        if 关联城 and isinstance(敌方城池, dict) and 关联城 in 敌方城池:
            城信 = 敌方城池[关联城]
            if 城信.get("归属") != 主敌势力:
                continue
            if int(城信.get("断粮剩余", 0)) > 0:
                continue
            城仍敌控 = True
        敌邻 = [nb for nb in 邻接.get(cid, []) if 势力表.get(nb["entity_id"]) == 主敌势力]
        if not 敌邻 and not 城仍敌控:
            continue
        候选.append({
            "entity_id": cid,
            "县名": 元["县名"],
            "郡名": 元["郡名"],
            "关联大城": 关联城,
            "优先键": (0 if 城仍敌控 else 1, cid),
        })
    if not 候选:
        return None
    候选.sort(key=lambda x: x["优先键"])
    目标 = dict(候选[0])
    目标.pop("优先键", None)
    return 目标
