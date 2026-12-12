# -*- coding: utf-8 -*-
"""《九州经略》共边十三州运行期地图图层（M0.5-D / M1 / M2-A 零第三方依赖）。

职责：
1. 读取 `config/map_v2/208-09_core/` 下的共享弧段运行包（经 G1～G6 门禁签章）、同源山川河网
   `terrain_features.json`、势力控制配置 `factions_control.json` 及历史关隘古道 `strategic_network.json`；
2. 将 571 条共享弧段、87 块宏观自然阻隔带（553 原子）、127 个山峰符、744 段三级同源河网、
   20 处关隘/渡口与 10 条历史古道一次性投影至 `ui/地图.py` 同款世界坐标，建立外包框缓存；
3. 提供三切视图模式（「行政州郡」「势力控制」「考据视图」），其中势力控制视图支持按实时战局
   `局面["敌方城池"]` 动态刷新县级归属；全部配色与字体一律经 `ui/资产.py` 读取，零写死；
4. 提供确定性屏幕防重叠标注引擎（州名 / 宏观山脉名 / 关隘渡口 / 古道 / 郡名 / 县名）、
   无向邻县索引、完整 `县详情()` 及纯标准库射线法 `命中县()`。

零第三方依赖，完全确定性，零随机。
"""
import json
import math
import os
import tkinter as tk

import 资产  # noqa: E402  （同目录：配色与字体唯一入口）


默认剧本目录 = os.path.join("map_v2", "208-09_core")
合法视图模式 = ("行政州郡", "势力控制", "考据视图")
季节行军系数 = {
    "春季": 1.0,
    "夏季": 1.1,
    "秋季": 1.0,
    "冬季": 1.5,
}
_默认蜀汉补给枢纽 = (
    ("成都", "jz-adm-385e76e1a66fd9b3e7a0"),
    ("江陵", "jz-adm-289922721c7a4f769798"),
    ("阆中", "jz-adm-191c614fb9e94585ff48"),
    ("汉中", "baozhong"),
    ("永安", "jz-adm-57ae3153ae5295412b7e"),
)
_等级排序 = {"A": 0, "B": 1, "C": 2, "D": 3}
_候选偏移 = (
    (0, 0),
    (0, -14),
    (0, 14),
    (22, 0),
    (-22, 0),
    (18, -12),
    (-18, -12),
    (18, 12),
    (-18, 12),
)


def _混合色(底色, 前景色, 比例):
    r1, g1, b1 = int(底色[1:3], 16), int(底色[3:5], 16), int(底色[5:7], 16)
    r2, g2, b2 = int(前景色[1:3], 16), int(前景色[3:5], 16), int(前景色[5:7], 16)
    r = int(round(r1 * (1.0 - 比例) + r2 * 比例))
    g = int(round(g1 * (1.0 - 比例) + g2 * 比例))
    b = int(round(b1 * (1.0 - 比例) + b2 * 比例))
    return f"#{r:02x}{g:02x}{b:02x}"


def _点在环内(px, py, 环点列):
    内 = False
    个数 = len(环点列)
    if 个数 < 3:
        return False
    x1, y1 = 环点列[0]
    for i in range(1, 个数):
        x2, y2 = 环点列[i]
        if (y1 > py) != (y2 > py):
            交点x = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < 交点x:
                内 = not 内
        x1, y1 = x2, y2
    return 内


def _环外包框(点列):
    xs = [p[0] for p in 点列]
    ys = [p[1] for p in 点列]
    return (min(xs), min(ys), max(xs), max(ys))


def _环面积质心(点列):
    if len(点列) < 4:
        return 0.0, (点列[0][0], 点列[0][1]) if 点列 else (0.0, 0.0)
    a2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(len(点列) - 1):
        x0, y0 = 点列[i]
        x1, y1 = 点列[i + 1]
        cross = x0 * y1 - x1 * y0
        a2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(a2) < 1e-9:
        xs = [p[0] for p in 点列]
        ys = [p[1] for p in 点列]
        return 0.0, (sum(xs) / len(xs), sum(ys) / len(ys))
    return abs(a2) * 0.5, (cx / (3.0 * a2), cy / (3.0 * a2))


def _解码差分点列(差分点列, 原点经, 原点纬, 比例, 投影函数):
    pts = []
    cx, cy = 0, 0
    for dx, dy in 差分点列:
        cx += int(dx)
        cy += int(dy)
        lon = 原点经 + cx / 比例
        lat = 原点纬 + cy / 比例
        pts.append(投影函数(lon, lat))
    return pts


def _解码差分经纬点列(差分点列, 原点经, 原点纬, 比例):
    pts = []
    cx, cy = 0, 0
    for dx, dy in 差分点列:
        cx += int(dx)
        cy += int(dy)
        pts.append((原点经 + cx / 比例, 原点纬 + cy / 比例))
    return pts


def _球面距离km(lon1, lat1, lon2, lat2):
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _点到线段距离平方(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    d2 = vx * vx + vy * vy
    if d2 <= 1e-12:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / d2))
    qx, qy = ax + t * vx, ay + t * vy
    return (px - qx) ** 2 + (py - qy) ** 2


def _估算字框(中心x, 中心y, 文本, 字号):
    宽 = 0.0
    for ch in 文本:
        宽 += 字号 * (1.35 if ord(ch) > 127 else 0.72)
    宽 += 8.0
    高 = 字号 * 1.55 + 4.0
    return (中心x - 宽 * 0.5, 中心y - 高 * 0.5, 中心x + 宽 * 0.5, 中心y + 高 * 0.5)


def _框相交(框甲, 框乙):
    return not (框甲[2] <= 框乙[0] or 框甲[0] >= 框乙[2] or 框甲[3] <= 框乙[1] or 框甲[1] >= 框乙[3])


def _尝试放标注(中心x, 中心y, 文本, 字号, 已放框, 画布宽, 画布高, 避让区=()):
    for 偏x, 偏y in _候选偏移:
        sx = 中心x + 偏x
        sy = 中心y + 偏y
        框 = _估算字框(sx, sy, 文本, 字号)
        if 框[0] < 6 or 框[1] < 6 or 框[2] > 画布宽 - 6 or 框[3] > 画布高 - 6:
            continue
        if any(_框相交(框, 已有) for 已有 in 已放框):
            continue
        if any(_框相交(框, 禁区) for 禁区 in 避让区):
            continue
        return sx, sy, 框
    return None


def 默认目录路径():
    try:
        import config_loader
        return os.path.join(config_loader.项目根目录, "config", 默认剧本目录)
    except Exception:
        return os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "config",
            默认剧本目录,
        )


def _读可选json(目录, 文件名):
    路径 = os.path.join(目录, 文件名)
    if not os.path.isfile(路径):
        return None
    with open(路径, encoding="utf-8") as f:
        return json.load(f)


def 载入(目录路径=None, 投影函数=None):
    """读取共边十三州运行包及山川、势力、关隘古道包。缺失或损坏时优雅返回 (None, 问题列表)。"""
    目录 = 目录路径 or 默认目录路径()
    manifest_p = os.path.join(目录, "manifest.json")
    geom_p = os.path.join(目录, "geometries_overview.json")
    if not (os.path.isfile(manifest_p) and os.path.isfile(geom_p)):
        return None, [f"未找到共边十三州运行包：{目录}"]

    try:
        with open(manifest_p, encoding="utf-8") as f:
            manifest = json.load(f)
        with open(geom_p, encoding="utf-8") as f:
            geom = json.load(f)
        notes = _读可选json(目录, "gazetteer_notes.json") or {}
        logistics = _读可选json(目录, "graph_logistics.json") or {}
        terrain = _读可选json(目录, "terrain_features.json")
        factions = _读可选json(目录, "factions_control.json")
        strategic = _读可选json(目录, "strategic_network.json")
        relief_meta = _读可选json(目录, "relief_meta.json")
    except (OSError, json.JSONDecodeError) as 异常:
        return None, [f"共边十三州运行包读取失败：{异常!r}"]

    if not manifest.get("gates_passed"):
        return None, ["共边十三州运行包未通过 G1～G6 门禁签章"]
    if not geom.get("arcs") or not geom.get("provinces"):
        return None, ["共边十三州运行包缺少共享弧段或州级数据"]

    if 投影函数 is None:
        import 地图 as 地图模块
        投影函数 = 地图模块.投影

    relief_path = None
    if relief_meta and relief_meta.get("file"):
        候选 = os.path.join(目录, relief_meta["file"])
        if os.path.isfile(候选):
            relief_path = 候选

    return 共边地图图层(
        manifest, geom, notes, logistics, 投影函数,
        terrain=terrain, factions=factions, strategic=strategic,
        relief_meta=relief_meta, relief_path=relief_path,
    ), []


class 共边地图图层:
    """持有预投影后的 13 州 / 74 郡 / 195 县共享弧段、同源山川河网、势力控制与关隘古道。"""

    def __init__(self, manifest, geom, notes, logistics, 投影函数,
                 terrain=None, factions=None, strategic=None,
                 relief_meta=None, relief_path=None):
        self.清单 = manifest
        self.注记 = notes
        self.交通 = logistics
        self.山川原始 = terrain
        self.势力配置 = factions
        self.关隘配置 = strategic
        self.平滑元 = geom.get("smoothing") or {}
        self.地貌元 = relief_meta
        self.地貌路径 = relief_path if (relief_path and os.path.isfile(relief_path)) else None
        self._地貌tk = None
        self._地貌源图 = None
        self._地貌半图 = None
        self._地貌缓存键 = None
        self._地貌缓存图 = None
        self.投影函数 = 投影函数

        q = geom["quantization"]
        ox, oy, sc = float(q["origin_lon"]), float(q["origin_lat"]), float(q["scale"])

        self.世界弧段 = [
            _解码差分点列(arc, ox, oy, sc, 投影函数)
            for arc in geom["arcs"]
        ]
        self._经纬弧段 = [
            _解码差分经纬点列(arc, ox, oy, sc)
            for arc in geom["arcs"]
        ]

        def _拼环(环列表):
            结果 = []
            for spec in 环列表:
                pts = []
                for idx in spec:
                    aid = idx if idx >= 0 else ~idx
                    seg = self.世界弧段[aid] if idx >= 0 else list(reversed(self.世界弧段[aid]))
                    if pts:
                        pts.extend(seg[1:])
                    else:
                        pts.extend(seg)
                if len(pts) >= 4:
                    结果.append(pts)
            return 结果

        def _装层级(源字典):
            结果 = {}
            for eid, item in sorted(源字典.items()):
                环们 = _拼环(item.get("rings", []))
                if not 环们:
                    continue
                框们 = [_环外包框(r) for r in 环们]
                总框 = (
                    min(b[0] for b in 框们),
                    min(b[1] for b in 框们),
                    max(b[2] for b in 框们),
                    max(b[3] for b in 框们),
                )
                最大面积 = -1.0
                质心 = (0.5 * (总框[0] + 总框[2]), 0.5 * (总框[1] + 总框[3]))
                for r in 环们:
                    面积, c = _环面积质心(r)
                    if 面积 > 最大面积:
                        最大面积 = 面积
                        质心 = c
                结果[eid] = {
                    **item,
                    "entity_id": eid,
                    "世界环": 环们,
                    "环框": 框们,
                    "外包框": 总框,
                    "标注点": 质心,
                }
            return 结果

        self.州们 = _装层级(geom.get("provinces", {}))
        self.郡们 = _装层级(geom.get("commanderies", {}))
        self.县们 = _装层级(geom.get("counties", {}))

        # 确定性标注优先级预排序（零随机）
        self._州排序 = sorted(
            self.州们.values(),
            key=lambda x: (-int(x.get("atom_count", 0)), x["entity_id"]),
        )
        self._郡排序 = sorted(
            self.郡们.values(),
            key=lambda x: (-int(x.get("atom_count", 0)), x["entity_id"]),
        )
        self._县排序 = sorted(
            self.县们.values(),
            key=lambda x: (
                _等级排序.get(x.get("evidence_grade", "D"), 9),
                -int(x.get("atom_count", 0)),
                x["entity_id"],
            ),
        )

        self.县治点 = []
        self.治所映射 = {}
        for s in logistics.get("seeds_nodes", []):
            wx, wy = 投影函数(s["lon"], s["lat"])
            条目 = {**s, "wx": wx, "wy": wy}
            self.县治点.append(条目)
            if s.get("entity_id"):
                self.治所映射[s["entity_id"]] = 条目

        self.阻隔们 = []
        self.山脉名锚点 = []
        self.山峰们 = []
        self.河段们 = []
        self._加载山川河网(terrain, 投影函数)

        self.战略节点们 = []
        self.古道们 = []
        self._加载关隘古道(strategic, 投影函数)

        self.邻县映射 = self._构建邻县索引(logistics)
        self._县经纬 = self._构建县经纬映射(geom)
        self._基础势力 = self._构建基础势力映射(factions)
        self._构建主题色()

    def _加载山川河网(self, terrain, 投影函数):
        if not terrain:
            return
        tq = terrain.get("quantization") or {}
        tox = float(tq.get("origin_lon", 90.0))
        toy = float(tq.get("origin_lat", 15.0))
        tsc = float(tq.get("scale", 10000.0))

        已见山名 = set()
        for bar in terrain.get("barriers", []):
            ext = _解码差分点列(bar.get("exterior", []), tox, toy, tsc, 投影函数)
            if len(ext) < 4:
                continue
            框 = _环外包框(ext)
            clon, clat = bar.get("centroid", [0.0, 0.0])
            cx, cy = 投影函数(clon, clat)
            条目 = {
                "barrier_id": bar.get("barrier_id", ""),
                "name": bar.get("name", "深山阻隔带"),
                "area_km2": float(bar.get("area_km2", 0.0)),
                "世界外环": ext,
                "外包框": 框,
                "标注点": (cx, cy),
            }
            self.阻隔们.append(条目)
            名 = 条目["name"]
            if 名 != "深山阻隔带" and 条目["area_km2"] >= 4500.0 and 名 not in 已见山名:
                已见山名.add(名)
                self.山脉名锚点.append(条目)

        for pk in terrain.get("peaks", []):
            wx, wy = 投影函数(float(pk["lon"]), float(pk["lat"]))
            self.山峰们.append({
                "wx": wx,
                "wy": wy,
                "elev_m": int(pk.get("elev_m", 0)),
                "relief_m": int(pk.get("relief_m", 0)),
            })

        for rv in terrain.get("rivers", []):
            pts = _解码差分点列(rv.get("pts", []), tox, toy, tsc, 投影函数)
            if len(pts) < 2:
                continue
            self.河段们.append({
                "tier": int(rv.get("tier", 3)),
                "世界点": pts,
                "外包框": _环外包框(pts),
            })

    def _加载关隘古道(self, strategic, 投影函数):
        if not strategic:
            return
        for nd in strategic.get("nodes", []):
            wx, wy = 投影函数(float(nd["lon"]), float(nd["lat"]))
            self.战略节点们.append({
                **nd,
                "wx": wx,
                "wy": wy,
            })
        self.战略节点们.sort(key=lambda x: (int(x.get("priority", 9)), x.get("node_id", "")))

        for cor in strategic.get("corridors", []):
            pts = [投影函数(float(lon), float(lat)) for lon, lat in cor.get("pts", [])]
            if len(pts) < 2:
                continue
            mid = pts[len(pts) // 2]
            self.古道们.append({
                **cor,
                "世界点": pts,
                "外包框": _环外包框(pts),
                "标注点": mid,
            })

    def _构建邻县索引(self, logistics):
        """从 graph_logistics.json 构建确定性无向邻县索引（供地名志与后续行军查询）。"""
        索引 = {cid: [] for cid in self.县们}
        for edge in (logistics or {}).get("county_adjacency_edges", []):
            a = edge.get("from_county")
            b = edge.get("to_county")
            if a not in self.县们 or b not in self.县们 or a == b:
                continue
            for 本, 邻 in ((a, b), (b, a)):
                本注 = self.注记.get(本, {})
                邻注 = self.注记.get(邻, {})
                邻项 = self.县们[邻]
                本郡 = 本注.get("commandery_name", "")
                邻郡 = 邻注.get("commandery_name", "")
                本州 = 本注.get("province_name", "")
                邻州 = 邻注.get("province_name", "")
                索引[本].append({
                    "entity_id": 邻,
                    "县": 邻注.get("name", 邻项.get("name", 邻)),
                    "郡": 邻郡,
                    "州": 邻州,
                    "跨郡": bool(本郡 and 邻郡 and 本郡 != 邻郡),
                    "跨州": bool(本州 and 邻州 and 本州 != 邻州),
                    "共边km": round(float(edge.get("shared_border_km", 0.0)), 1),
                    "平均坡度": round(float(edge.get("avg_border_slope_deg", 0.0)), 1),
                    "河谷走廊": bool(edge.get("has_river_corridor")),
                    "竞争推演边": bool(edge.get("is_contested_edge")),
                })
        for cid in 索引:
            索引[cid].sort(key=lambda x: (-x["共边km"], x["entity_id"]))
        return 索引

    def _构建县经纬映射(self, geom):
        """为全部 195 县建立确定性代表经纬度（优先治所锚点，次取县域主环经纬均值）。"""
        结果 = {}
        for cid, s in self.治所映射.items():
            if s.get("lon") is not None and s.get("lat") is not None:
                结果[cid] = (float(s["lon"]), float(s["lat"]))
        for cid, item in sorted((geom.get("counties") or {}).items()):
            if cid in 结果:
                continue
            lons, lats = [], []
            for spec in item.get("rings", []):
                for idx in spec:
                    aid = idx if idx >= 0 else ~idx
                    seg = self._经纬弧段[aid]
                    for lon, lat in seg:
                        lons.append(lon)
                        lats.append(lat)
            if lons:
                结果[cid] = (sum(lons) / len(lons), sum(lats) / len(lats))
            else:
                结果[cid] = (110.0, 32.0)
        return 结果

    def 解析城市锚点(self, 地图数据=None):
        """把游戏 10 座城池确定性映射至共边县 entity_id（优先采用攻占县表与坐标命中）。"""
        锚点 = {}
        城县表 = (self.势力配置 or {}).get("city_capture_counties") or {}
        if 地图数据 and 地图数据.get("城池"):
            for 城 in 地图数据["城池"]:
                名 = 城["名"]
                wx, wy = self.投影函数(城["经度"], 城["纬度"])
                命中 = self.命中县(wx, wy)
                命中id = 命中["entity_id"] if 命中 else None
                候选 = 城县表.get(名) or []
                if 候选:
                    if 命中id in 候选:
                        锚点[名] = 命中id
                    elif 候选[0] in self.县们:
                        锚点[名] = 候选[0]
                    elif 命中id:
                        锚点[名] = 命中id
                elif 命中id:
                    锚点[名] = 命中id
        for 名, cid in _默认蜀汉补给枢纽:
            if 名 not in 锚点 and cid in self.县们:
                锚点[名] = cid
        return 锚点

    def _判断路径沿线关隘与古道(self, 世界折线):
        """按路径先后顺序确定性找出途经的战略关隘/渡口与历史古道/水道。"""
        if len(世界折线) < 2:
            return [], []
        关隘列表 = []
        已见点 = set()
        # 节点命中半径：13 世界像素（约 25~35 km 战略控制走廊）
        点阈值平方 = 13.5 ** 2
        for seg_idx in range(len(世界折线) - 1):
            ax, ay = 世界折线[seg_idx]
            bx, by = 世界折线[seg_idx + 1]
            for nd in self.战略节点们:
                nid = nd["node_id"]
                if nid in 已见点:
                    continue
                if _点到线段距离平方(nd["wx"], nd["wy"], ax, ay, bx, by) <= 点阈值平方:
                    已见点.add(nid)
                    类 = "雄关" if nd.get("kind") == "pass" else "渡口"
                    关隘列表.append({
                        "node_id": nid,
                        "name": nd["name"],
                        "kind": nd.get("kind", "pass"),
                        "label": f"{'◆' if nd.get('kind') == 'pass' else '▽'}{nd['name']}（{类}）",
                    })

        古道列表 = []
        已见道 = set()
        道阈值平方 = 11.5 ** 2
        for cor in self.古道们:
            cid = cor["corridor_id"]
            if cid in 已见道:
                continue
            pts = cor["世界点"]
            if not pts:
                continue
            命中点 = 0
            for px, py in pts:
                if any(_点到线段距离平方(px, py, 世界折线[i][0], 世界折线[i][1],
                                   世界折线[i + 1][0], 世界折线[i + 1][1]) <= 道阈值平方
                       for i in range(len(世界折线) - 1)):
                    命中点 += 1
            if 命中点 >= 2 and (命中点 / len(pts)) >= 0.40:
                已见道.add(cid)
                古道列表.append(cor["name"])
        return 关隘列表, 古道列表

    def _边行军参数(self, 起点id, 邻条, 季节系数):
        lon1, lat1 = self._县经纬.get(起点id, (110.0, 32.0))
        lon2, lat2 = self._县经纬.get(邻条["entity_id"], (110.0, 32.0))
        距离km = max(16.0, _球面距离km(lon1, lat1, lon2, lat2))
        坡度 = float(邻条.get("平均坡度", 0.0))
        河谷 = bool(邻条.get("河谷走廊", False))
        地形系数 = (1.0 + 0.14 * 坡度) * (0.85 if 河谷 else 1.0)
        天数 = max(1.0, (距离km / 28.0) * 地形系数 * 季节系数)
        return 距离km, 天数, 地形系数

    def 评估补给线(self, 目标id, 局面=None, 己方势力="蜀汉", 季节=None, 城锚点=None):
        """纯标准库多源确定性 Dijkstra：从己方后方补给枢纽出发，评估到达目标县的补给线状态。

        仅允许穿行己方控制县域（若与东吴已结盟，同步开放东吴控制县域作为友军过境水道/走廊）。
        状态分三档：「畅通」（目标在己方连通网内）、「前线可及」（敌控目标紧邻己方畅通前哨）、「断绝」。
        """
        if 目标id not in self.县们:
            return {
                "畅通": False,
                "状态": "断绝",
                "补给源": "",
                "补给路径ids": [],
                "补给世界折线": [],
                "补给里程km": 0.0,
                "补给天数": 0.0,
                "损耗率": 0.0,
                "借道东吴": False,
                "说明": "目标县不存在",
            }
        当前季节 = 季节 or (局面 or {}).get("季节") or "秋季"
        玩家势力 = (局面 or {}).get("玩家势力") or 己方势力 or "蜀汉"
        季系 = 季节行军系数.get(当前季节, 1.0)
        势力表 = self.计算势力归属(局面)
        已结盟 = bool((局面 or {}).get("已结盟"))
        友军 = "蜀汉" if 玩家势力 == "东吴" else "东吴"
        允许势力 = {玩家势力, 友军} if 已结盟 else {玩家势力}

        # 收集己方后方补给枢纽（按当前阵营固有城池 + 战局中新攻占的城池）
        枢纽列表 = []
        已加 = set()
        锚点表 = dict(城锚点 or dict(_默认蜀汉补给枢纽))
        分阵营默认枢纽 = {
            "蜀汉": (("成都", "jz-adm-385e76e1a66fd9b3e7a0"), ("江陵", "jz-adm-289922721c7a4f769798"),
                    ("阆中", "jz-adm-191c614fb9e94585ff48"), ("汉中", "baozhong"),
                    ("永安", "jz-adm-57ae3153ae5295412b7e")),
            "曹魏": (("洛阳", "jz-adm-26a379d0a0f049059ea0"), ("宛城", "jz-adm-13cc96c81b20a0eda865"),
                    ("樊城", "jz-adm-0864cbf8cfe4b58348af"), ("襄阳", "jz-adm-2edde66df679829ad862"),
                    ("上庸", "xicheng")),
            "东吴": (("建业", "jz-adm-864e921a85cb9c92677e"), ("吴郡", "jz-adm-9a110206cea73621eb18"),
                    ("会稽", "jz-adm-04b416461b7afbeb9dc8"), ("柴桑", "jz-adm-3addbe3850944247932b"),
                    ("江夏", "jz-adm-359ceacf6e0692ffdb98"), ("竟陵", "jz-adm-495c10f4c703a4945bfb"),
                    ("安陆", "jz-adm-993dac4ac68e6f77e5a5")),
        }
        for 城名, cid in 分阵营默认枢纽.get(玩家势力, 分阵营默认枢纽["蜀汉"]):
            目标cid = 锚点表.get(城名) or cid
            if 目标cid and 目标cid in self.县们 and 势力表.get(目标cid) == 玩家势力 and 目标cid not in 已加:
                已加.add(目标cid)
                枢纽列表.append((城名, 目标cid))
        for 城条 in (局面 or {}).get("敌方城池") or []:
            if 城条.get("归属") == 玩家势力:
                城名 = 城条.get("城池")
                cid = 锚点表.get(城名)
                if cid and cid in self.县们 and 势力表.get(cid) == 玩家势力 and cid not in 已加:
                    已加.add(cid)
                    枢纽列表.append((城名, cid))

        # 多源确定性 Dijkstra（仅沿允许势力县域扩展）
        最佳 = {}  # cid -> (days, km, hops, hub_name, prev_cid)
        待探 = []
        for 城名, cid in 枢纽列表:
            状态 = (0.0, 0.0, 0, 城名, None)
            最佳[cid] = 状态
            待探.append((0.0, 0, cid, 城名, 0.0))

        while 待探:
            最佳idx = min(range(len(待探)), key=待探.__getitem__)
            cur_days, hops, u, hub, cur_km = 待探.pop(最佳idx)
            记录 = 最佳.get(u)
            if 记录 is None or (cur_days, hops) > (记录[0], 记录[2]):
                continue
            for 邻 in self.邻县映射.get(u, []):
                v = 邻["entity_id"]
                if 势力表.get(v) not in 允许势力:
                    continue
                dkm, ddays, _ = self._边行军参数(u, 邻, 季系)
                # 借道盟友东吴略增协调耗损
                加权天 = ddays * (1.12 if 势力表.get(v) != 己方势力 else 1.0)
                nd = cur_days + 加权天
                nk = cur_km + dkm
                nh = hops + 1
                旧 = 最佳.get(v)
                if 旧 is None or (nd, nh, hub) < (旧[0], 旧[2], 旧[3]):
                    最佳[v] = (nd, nk, nh, hub, u)
                    待探.append((nd, nh, v, hub, nk))

        def _回溯(终点):
            链 = []
            cur = 终点
            while cur is not None:
                链.append(cur)
                cur = 最佳[cur][4]
            链.reverse()
            return 链

        def _构建折线(链):
            return [self.县们[c]["标注点"] for c in 链 if c in self.县们]

        # 情况 1：目标县本身在己方补给连通网内 → 畅通
        if 目标id in 最佳:
            days, km, _, hub, _ = 最佳[目标id]
            链 = _回溯(目标id)
            借吴 = any(势力表.get(c) == "东吴" for c in 链)
            损耗 = min(45.0, round(km / 35.0 * 季系, 1))
            注 = f"由{hub}直连己方县域（{len(链) - 1} 段 · {km:.0f} km）"
            if 借吴:
                注 += " · 含吴蜀盟约借道段"
            return {
                "畅通": True,
                "状态": "畅通",
                "补给源": hub,
                "前哨id": 目标id,
                "前哨名": self.县们[目标id]["name"],
                "补给路径ids": 链,
                "补给世界折线": _构建折线(链),
                "补给里程km": round(km, 1),
                "补给天数": round(days, 1),
                "损耗率": 损耗,
                "借道东吴": 借吴,
                "说明": 注,
            }

        # 情况 2：目标为敌控县，检查其邻县是否存在己方畅通前哨 → 前线可及
        候选前哨 = []
        for 邻 in self.邻县映射.get(目标id, []):
            nid = 邻["entity_id"]
            if nid in 最佳:
                days, km, hops, hub, _ = 最佳[nid]
                候选前哨.append((days, hops, nid, hub, km))
        if 候选前哨:
            候选前哨.sort()
            days, _, 前哨id, hub, km = 候选前哨[0]
            链 = _回溯(前哨id)
            借吴 = any(势力表.get(c) == "东吴" for c in 链)
            损耗 = min(50.0, round(km / 32.0 * 季系, 1))
            前哨名 = self.县们[前哨id]["name"]
            return {
                "畅通": True,
                "状态": "前线可及",
                "补给源": hub,
                "前哨id": 前哨id,
                "前哨名": 前哨名,
                "补给路径ids": 链,
                "补给世界折线": _构建折线(链),
                "补给里程km": round(km, 1),
                "补给天数": round(days, 1),
                "损耗率": 损耗,
                "借道东吴": 借吴,
                "说明": f"粮草可由{hub}运抵前线集结点「{前哨名}」（{km:.0f} km），攻克目标后即可向前延伸",
            }

        # 情况 3：深处敌后或自然阻隔带隔断 → 断绝
        城县表 = (self.势力配置 or {}).get("city_capture_counties") or {}
        是洛阳区 = 目标id in (城县表.get("洛阳") or [])
        提示 = "目标位于敌控纵深，己方补给线尚未接通，强行孤军深入将面临断粮风险"
        if 是洛阳区:
            敌城状态 = {c.get("城池"): c.get("归属") for c in (局面 or {}).get("敌方城池") or []}
            if 敌城状态.get("宛城") != 己方势力 and 敌城状态.get("樊城") != 己方势力:
                提示 = "北伐粮道未通：须先攻克宛城或樊城并推进前线，方可为洛阳战役建立稳固补给线"
            else:
                提示 = "宛城/樊城前哨已克（满足北伐粮道前置），但至洛阳间仍有敌控缓冲县，需持续推进前线"
        return {
            "畅通": False,
            "状态": "断绝",
            "补给源": "",
            "前哨id": "",
            "前哨名": "",
            "补给路径ids": [],
            "补给世界折线": [],
            "补给里程km": 0.0,
            "补给天数": 0.0,
            "损耗率": 0.0,
            "借道东吴": False,
            "说明": 提示,
        }

    def 规划行军路线(self, 起点id, 终点id, 局面=None, 季节=None, 城锚点=None,
                     起点名=None, 终点名=None, 己方势力="蜀汉"):
        """纯标准库确定性 Dijkstra：计算任意两城/两县的行军路线、地形/季节耗时、途经关隘与补给状态。"""
        if 起点id not in self.县们 or 终点id not in self.县们:
            return {"可达": False, "原因": "起点或终点县域无效"}

        当前季节 = 季节 or (局面 or {}).get("季节") or "秋季"
        己方势力 = (局面 or {}).get("玩家势力") or 己方势力 or "蜀汉"
        季系 = 季节行军系数.get(当前季节, 1.0)
        势力表 = self.计算势力归属(局面)
        已结盟 = bool((局面 or {}).get("已结盟"))
        友方势力 = {己方势力, "东吴"} if (已结盟 and 己方势力 == "蜀汉") else {己方势力}

        起显名 = 起点名 or self.县们[起点id]["name"]
        终显名 = 终点名 or self.县们[终点id]["name"]
        补给 = self.评估补给线(终点id, 局面=局面, 己方势力=己方势力, 季节=当前季节, 城锚点=城锚点)

        if 起点id == 终点id:
            pt = self.县们[起点id]["标注点"]
            return {
                "可达": True,
                "起点id": 起点id,
                "终点id": 终点id,
                "起点名": 起显名,
                "终点名": 终显名,
                "季节": 当前季节,
                "季节系数": 季系,
                "路径县ids": [起点id],
                "路径县名": [self.县们[起点id]["name"]],
                "世界折线": [pt],
                "分段详情": [],
                "总里程km": 0.0,
                "预计天数": 0.0,
                "约合回合": 0.0,
                "平均坡度": 0.0,
                "河谷段数": 0,
                "途经关隘": [],
                "途经古道": [],
                "敌控阻拦县": [],
                "补给状态": 补给,
            }

        最佳 = {起点id: (0.0, 0, None, None)}  # cid -> (score, hops, prev_cid, edge_dict)
        待探 = [(0.0, 0, 起点id)]
        while 待探:
            最佳idx = min(range(len(待探)), key=待探.__getitem__)
            score, hops, u = 待探.pop(最佳idx)
            记录 = 最佳.get(u)
            if 记录 is None or (score, hops) > (记录[0], 记录[1]):
                continue
            if u == 终点id:
                break
            for 邻 in self.邻县映射.get(u, []):
                v = 邻["entity_id"]
                dkm, ddays, _ = self._边行军参数(u, 邻, 季系)
                敌控 = 势力表.get(v) not in 友方势力
                ns = score + ddays * (1.15 if 敌控 else 1.0)
                nh = hops + 1
                旧 = 最佳.get(v)
                if 旧 is None or (ns, nh) < (旧[0], 旧[1]):
                    最佳[v] = (ns, nh, u, 邻)
                    待探.append((ns, nh, v))

        if 终点id not in 最佳:
            return {
                "可达": False,
                "起点id": 起点id,
                "终点id": 终点id,
                "起点名": 起显名,
                "终点名": 终显名,
                "季节": 当前季节,
                "原因": f"「{起显名}」至「{终显名}」被宏观自然阻隔带完全隔断，暂无贯通道路",
                "补给状态": 补给,
            }

        链 = []
        边链 = []
        cur = 终点id
        while cur is not None:
            链.append(cur)
            _, _, prev, edge = 最佳[cur]
            if edge is not None:
                边链.append((prev, cur, edge))
            cur = prev
        链.reverse()
        边链.reverse()

        世界折线 = [self.县们[c]["标注点"] for c in 链]
        分段 = []
        总里程 = 0.0
        总天数 = 0.0
        坡度之和 = 0.0
        河谷数 = 0
        敌控县 = []
        for u, v, edge in 边链:
            dkm, ddays, _ = self._边行军参数(u, edge, 季系)
            总里程 += dkm
            总天数 += ddays
            坡 = float(edge.get("平均坡度", 0.0))
            坡度之和 += 坡
            是河 = bool(edge.get("河谷走廊", False))
            if 是河:
                河谷数 += 1
            v归属 = 势力表.get(v, "群雄")
            敌控 = v归属 not in 友方势力
            if 敌控:
                敌控县.append(f"{self.县们[v]['name']}（{v归属}）")
            分段.append({
                "from_id": u,
                "to_id": v,
                "起点县": self.县们[u]["name"],
                "终点县": self.县们[v]["name"],
                "距离km": round(dkm, 1),
                "平均坡度": round(坡, 1),
                "河谷走廊": 是河,
                "天数": round(ddays, 1),
                "归属": v归属,
                "敌控": 敌控,
            })

        关隘列表, 古道列表 = self._判断路径沿线关隘与古道(世界折线)
        return {
            "可达": True,
            "起点id": 起点id,
            "终点id": 终点id,
            "起点名": 起显名,
            "终点名": 终显名,
            "季节": 当前季节,
            "季节系数": 季系,
            "路径县ids": 链,
            "路径县名": [self.县们[c]["name"] for c in 链],
            "世界折线": 世界折线,
            "分段详情": 分段,
            "总里程km": round(总里程, 1),
            "预计天数": round(总天数, 1),
            "约合回合": round(总天数 / 30.0, 1),
            "平均坡度": round(坡度之和 / max(len(分段), 1), 1),
            "河谷段数": 河谷数,
            "途经关隘": 关隘列表,
            "途经古道": 古道列表,
            "敌控阻拦县": 敌控县,
            "补给状态": 补给,
        }

    def 绘制行军预览(self, 画布, 规划):
        """在地图上绘制 M2-B 行军推演路线（友军段/敌控突破段）与实时己方补给线。"""
        if not 规划 or not 规划.get("可达"):
            return
        缩放, 偏x, 偏y = 画布.缩放, 画布.偏移x, 画布.偏移y
        底边 = 资产.地图颜色("城池描边")
        行军色 = 资产.地图颜色("行军线")
        敌段色 = 资产.地图颜色("行军敌段")
        补给色 = 资产.地图颜色("补给畅通")
        断绝色 = 资产.地图颜色("补给断绝")
        字色 = 资产.地图颜色("标签字")

        def _转屏(wx, wy):
            return wx * 缩放 + 偏x, wy * 缩放 + 偏y

        # 1. 先画己方实时补给线（若存在畅通/前线可及补给链）
        补给 = 规划.get("补给状态") or {}
        补折 = 补给.get("补给世界折线") or []
        if len(补折) >= 2:
            flat = []
            for wx, wy in 补折:
                sx, sy = _转屏(wx, wy)
                flat.extend((sx, sy))
            画布.create_line(
                flat, fill=底边, width=5.6, capstyle="round", joinstyle="round",
                tags=("地图", "共边疆域", "共边行军预览", "共边补给线"),
            )
            画布.create_line(
                flat, fill=补给色, width=2.8, capstyle="round", joinstyle="round",
                tags=("地图", "共边疆域", "共边行军预览", "共边补给线"),
            )

        # 2. 再画行军分段（友军行军段实线 / 敌控突破段虚线）
        分段们 = 规划.get("分段详情") or []
        for 段 in 分段们:
            p0 = self.县们[段["from_id"]]["标注点"]
            p1 = self.县们[段["to_id"]]["标注点"]
            x0, y0 = _转屏(*p0)
            x1, y1 = _转屏(*p1)
            主色 = 敌段色 if 段["敌控"] else 行军色
            画布.create_line(
                x0, y0, x1, y1, fill=底边, width=6.2, capstyle="round",
                tags=("地图", "共边疆域", "共边行军预览", "共边行军线"),
            )
            画布.create_line(
                x0, y0, x1, y1, fill=主色, width=3.4, capstyle="round",
                dash=(8, 4) if 段["敌控"] else (),
                tags=("地图", "共边疆域", "共边行军预览", "共边行军线"),
            )

        # 3. 途径节点与起止徽标
        折线 = 规划.get("世界折线") or []
        for idx, (wx, wy) in enumerate(折线):
            sx, sy = _转屏(wx, wy)
            if idx == 0 or idx == len(折线) - 1:
                是起 = (idx == 0)
                徽色 = 补给色 if 是起 else (行军色 if 补给.get("畅通") else 断绝色)
                r = 8.5
                画布.create_oval(
                    sx - r, sy - r, sx + r, sy + r,
                    fill=徽色, outline=底边, width=1.8,
                    tags=("地图", "共边疆域", "共边行军预览", "共边行军标记"),
                )
                画布.create_text(
                    sx, sy, text="起" if 是起 else "终", fill=底边,
                    font=资产.字体("标题", 资产.字号("地图图例", 8), True),
                    tags=("地图", "共边疆域", "共边行军预览", "共边行军标记"),
                )
            else:
                r = 3.2
                画布.create_oval(
                    sx - r, sy - r, sx + r, sy + r,
                    fill=底边, outline=字色, width=1.2,
                    tags=("地图", "共边疆域", "共边行军预览", "共边行军节点"),
                )

    def _构建基础势力映射(self, factions):
        if not factions:
            return {}
        prov_def = factions.get("province_defaults") or {}
        cmd_ov = factions.get("commandery_overrides") or {}
        cnt_ov = factions.get("county_overrides") or {}
        结果 = {}
        for cid, citem in self.县们.items():
            cmd_id = citem.get("commandery_id")
            cmd = self.郡们.get(cmd_id) or {}
            pid = cmd.get("province_id")
            归属 = prov_def.get(pid, "群雄")
            if cmd_id in cmd_ov:
                归属 = cmd_ov[cmd_id]
            if cid in cnt_ov:
                归属 = cnt_ov[cid]
            结果[cid] = 归属
        return 结果

    def 计算势力归属(self, 局面=None):
        """计算当前战局下 195 县的实时势力归属（随攻占敌方大城与 M4-A/C 前沿县部分占领自动变色）。"""
        映射 = dict(self._基础势力)
        if not 映射 or not 局面 or not self.势力配置:
            return 映射
        城县表 = {k: list(v) for k, v in (self.势力配置.get("city_capture_counties") or {}).items()}
        for 城名, cid列表 in (
            ("汉中", ["baozhong", "nanzheng", "chenggu"]),
            ("江陵", ["jz-adm-289922721c7a4f769798", "jz-adm-adff5b39588f1120a917"]),
            ("永安", ["jz-adm-57ae3153ae5295412b7e"]),
            ("阆中", ["jz-adm-191c614fb9e94585ff48", "jz-adm-f23d4aa6abe8c92607c9"]),
            ("成都", ["jz-adm-385e76e1a66fd9b3e7a0"]),
        ):
            城县表.setdefault(城名, cid列表)
        for 城条 in 局面.get("敌方城池") or []:
            城名 = 城条.get("城池")
            归属 = 城条.get("归属")
            if 城名 in 城县表 and 归属:
                for cid in 城县表[城名]:
                    if cid in 映射:
                        映射[cid] = 归属
        for cid, 归属 in (局面.get("县级覆写") or {}).items():
            if cid in 映射 and isinstance(归属, str) and 归属:
                映射[cid] = 归属
        return 映射

    def 势力统计(self, 局面=None):
        映射 = self.计算势力归属(局面)
        计 = {"蜀汉": 0, "曹魏": 0, "东吴": 0, "群雄": 0}
        for 归属 in 映射.values():
            计[归属] = 计.get(归属, 0) + 1
        return 计

    def _附近阻隔山脉(self, 县项):
        if not self.阻隔们:
            return []
        x0, y0, x1, y1 = 县项["外包框"]
        余量 = 14.0
        名们 = set()
        for bar in self.阻隔们:
            bx0, by0, bx1, by1 = bar["外包框"]
            if not (bx1 < x0 - 余量 or bx0 > x1 + 余量 or by1 < y0 - 余量 or by0 > y1 + 余量):
                名们.add(bar.get("name") or "深山阻隔带")
        if len(名们) > 1 and "深山阻隔带" in 名们:
            名们.discard("深山阻隔带")
        return sorted(名们)

    def _附近战略节点(self, 县项):
        if not self.战略节点们:
            return []
        x0, y0, x1, y1 = 县项["外包框"]
        余量 = 16.0
        结果 = []
        for nd in self.战略节点们:
            wx, wy = nd["wx"], nd["wy"]
            if (x0 - 余量) <= wx <= (x1 + 余量) and (y0 - 余量) <= wy <= (y1 + 余量):
                类 = "关隘" if nd.get("kind") == "pass" else "渡口"
                结果.append(f"{nd['name']}（{类}）")
        return 结果

    def _构建主题色(self):
        陆色 = 资产.地图颜色("陆")
        基色链 = (
            资产.地图颜色("蜀汉"),
            资产.地图颜色("曹魏"),
            资产.颜色("东吴"),
            资产.地图颜色("围攻"),
            资产.地图颜色("考证边"),
            资产.地图颜色("推定边"),
            资产.地图颜色("选中"),
            资产.地图颜色("地形边"),
            资产.地图颜色("水系主"),
            资产.地图颜色("蜀汉浅"),
            资产.地图颜色("曹魏浅"),
            资产.地图颜色("轮廓"),
            资产.颜色("强调"),
        )
        混比 = float(资产.地图参数("州色混合比例", 0.34))
        self.州配色 = {
            pid: _混合色(陆色, 基色链[i % len(基色链)], 混比)
            for i, pid in enumerate(sorted(self.州们.keys()))
        }
        self.等级配色 = {
            "A": 资产.地图颜色("考证填充"),
            "B": _混合色(陆色, 资产.地图颜色("考证填充"), 0.72),
            "C": 资产.地图颜色("推定填充"),
            "D": 资产.地图颜色("无数据底"),
        }
        self.势力配色 = {
            "蜀汉": _混合色(陆色, 资产.地图颜色("蜀汉"), 0.42),
            "曹魏": _混合色(陆色, 资产.地图颜色("曹魏"), 0.40),
            "东吴": _混合色(陆色, 资产.颜色("东吴"), 0.40),
            "群雄": _混合色(陆色, 资产.地图颜色("群雄"), 0.38),
        }

    def 含山川河网(self):
        return bool(self.阻隔们 or self.河段们)

    def 含势力数据(self):
        return bool(self._基础势力)

    def 含关隘古道(self):
        return bool(self.战略节点们 or self.古道们)

    def 含地貌叠加(self):
        return bool(self.地貌元 and self.地貌路径)

    def 统计(self):
        山川统 = (self.山川原始 or {}).get("stats") or {}
        关隘数 = sum(1 for n in self.战略节点们 if n.get("kind") == "pass")
        渡口数 = sum(1 for n in self.战略节点们 if n.get("kind") == "ford")
        return {
            "州数": len(self.州们),
            "郡数": len(self.郡们),
            "县数": len(self.县们),
            "弧段数": len(self.世界弧段),
            "平滑弧段数": int(self.平滑元.get("smoothed_arc_count", 0)),
            "阻隔块数": len(self.阻隔们),
            "阻隔原子数": int(山川统.get("barrier_atom_count", 0)),
            "山峰数": len(self.山峰们),
            "河段数": len(self.河段们),
            "关隘数": 关隘数,
            "渡口数": 渡口数,
            "古道数": len(self.古道们),
            "含山川河网": self.含山川河网(),
            "含势力数据": self.含势力数据(),
            "含关隘古道": self.含关隘古道(),
            "含地貌叠加": self.含地貌叠加(),
            "切面": self.清单.get("scenario_date", "208-09"),
            "门禁通过": bool(self.清单.get("gates_passed")),
        }

    def 县详情(self, entity_id, 局面=None):
        """返回指定县的完整地名志结构字典（含实时势力控制、古今地望、邻县、阻隔、关隘与史料）。"""
        item = self.县们.get(entity_id)
        if item is None:
            return None
        note = self.注记.get(entity_id, {})
        治所 = self.治所映射.get(entity_id) or {}
        等级 = note.get("evidence_grade", item.get("evidence_grade", "?"))
        等级释义表 = {
            "A": "A · 实考核心（有明确原典或考古实证支撑）",
            "B": "B · 连续性推定（基于前后史志沿革推定 208-09 延续，非当月实证）",
            "C": "C · 地理推演（基于核验锚点与地形水系成本推演边界）",
            "D": "D · 游戏占位（深山/低密度合围走廊，暂代归属待后续考据补县）",
        }
        原子数 = int(note.get("atom_count", item.get("atom_count", 0)))
        实时势力 = self.计算势力归属(局面).get(entity_id, "—")
        return {
            "entity_id": entity_id,
            "县": note.get("name", item.get("name", entity_id)),
            "繁体": note.get("traditional_name", ""),
            "郡": note.get("commandery_name", ""),
            "州": note.get("province_name", ""),
            "势力": 实时势力,
            "等级": 等级,
            "等级说明": 等级释义表.get(等级, str(等级)),
            "今地": 治所.get("modern_place") or ("低密度山区占位（待后续考据补县）" if 等级 == "D" else "—"),
            "经度": 治所.get("lon"),
            "纬度": 治所.get("lat"),
            "标注点": item["标注点"],
            "外包框": item["外包框"],
            "原子数": 原子数,
            "约面积km2": int(round(原子数 * 256.0)),
            "邻县": list(self.邻县映射.get(entity_id, [])),
            "周边阻隔": self._附近阻隔山脉(item),
            "周边关隘": self._附近战略节点(item),
            "史料": list(note.get("claims", [])),
            "切面": self.清单.get("scenario_date", "208-09"),
        }

    def 命中战略点(self, 屏幕x, 屏幕y, 画布, 半径=11):
        """返回鼠标命中的关隘/渡口节点（未命中返回 None）。"""
        if not self.战略节点们:
            return None
        缩放, 偏x, 偏y = 画布.缩放, 画布.偏移x, 画布.偏移y
        最近, 最近距 = None, 半径 + 1.0
        for nd in self.战略节点们:
            sx = nd["wx"] * 缩放 + 偏x
            sy = nd["wy"] * 缩放 + 偏y
            距 = ((sx - 屏幕x) ** 2 + (sy - 屏幕y) ** 2) ** 0.5
            if 距 <= 半径 and 距 < 最近距:
                最近, 最近距 = nd, 距
        return 最近

    def 命中县(self, 世界x, 世界y, 局面=None):
        """根据世界坐标快速命中所在县，返回简要字典或 None。"""
        实时势力 = self.计算势力归属(局面) if self._基础势力 else {}
        for cid, item in self.县们.items():
            bx0, by0, bx1, by1 = item["外包框"]
            if not (bx0 <= 世界x <= bx1 and by0 <= 世界y <= by1):
                continue
            次数 = 0
            for ring, rb in zip(item["世界环"], item["环框"]):
                if rb[0] <= 世界x <= rb[2] and rb[1] <= 世界y <= rb[3]:
                    if _点在环内(世界x, 世界y, ring):
                        次数 += 1
            if 次数 % 2 == 1:
                note = self.注记.get(cid, {})
                治所 = self.治所映射.get(cid) or {}
                return {
                    "entity_id": cid,
                    "县": note.get("name", item.get("name", cid)),
                    "繁体": note.get("traditional_name", ""),
                    "郡": note.get("commandery_name", ""),
                    "州": note.get("province_name", ""),
                    "势力": 实时势力.get(cid, ""),
                    "今地": 治所.get("modern_place", ""),
                    "等级": note.get("evidence_grade", item.get("evidence_grade", "?")),
                    "原子数": note.get("atom_count", item.get("atom_count", 0)),
                    "史料": note.get("claims", []),
                }
        return None

    def 绘制选中县(self, 画布, 选中县id):
        """高亮描边当前选中的县域（白底描边 + 主题选中色双线，在任意底色上都清晰可辨）。"""
        item = self.县们.get(选中县id)
        if item is None:
            return
        缩放, 偏x, 偏y = 画布.缩放, 画布.偏移x, 画布.偏移y
        底边 = 资产.地图颜色("城池描边")
        亮边 = 资产.地图颜色("选中")
        for r in item["世界环"]:
            flat = []
            for wx, wy in r:
                flat.append(wx * 缩放 + 偏x)
                flat.append(wy * 缩放 + 偏y)
            画布.create_line(
                flat, fill=底边, width=4.4,
                tags=("地图", "共边疆域", "共边选中县"),
            )
            画布.create_line(
                flat, fill=亮边, width=2.4,
                tags=("地图", "共边疆域", "共边选中县"),
            )

    @staticmethod
    def _视窗信息(画布):
        宽 = max(画布.winfo_width(), 200)
        高 = max(画布.winfo_height(), 200)
        vx0, vy0 = 画布.屏幕到世界(-40, -40)
        vx1, vy1 = 画布.屏幕到世界(宽 + 40, 高 + 40)
        return 宽, 高, vx0, vy0, vx1, vy1, 画布.缩放, 画布.偏移x, 画布.偏移y

    @staticmethod
    def _缩放档位(缩放):
        if 缩放 < 1.35:
            return 0
        if 缩放 < 2.9:
            return 1
        return 2

    def 绘制(self, 画布, 考据视图=False, 视图模式=None, 局面=None):
        """绘制宏观山脉阻隔带 + 十三州严格共边主疆域（支持行政州郡 / 势力控制 / 考据视图三切）。"""
        模式 = 视图模式 or ("考据视图" if 考据视图 else "行政州郡")
        _, _, vx0, vy0, vx1, vy1, 缩放, 偏x, 偏y = self._视窗信息(画布)

        def _可见(框):
            return not (框[2] < vx0 or 框[0] > vx1 or 框[3] < vy0 or 框[1] > vy1)

        def _展平(世界环):
            flat = []
            for wx, wy in 世界环:
                flat.append(wx * 缩放 + 偏x)
                flat.append(wy * 缩放 + 偏y)
            return flat

        # 1. 先铺宏观自然阻隔带（与县域 100% 互斥）：盆地县域随后覆盖在其上，天然零孔洞伪影
        if self.阻隔们:
            阻隔底 = 资产.地图颜色("阻隔填充")
            阻隔边 = 资产.地图颜色("阻隔边")
            for bar in self.阻隔们:
                if not _可见(bar["外包框"]):
                    continue
                画布.create_polygon(
                    _展平(bar["世界外环"]),
                    fill=阻隔底,
                    outline=阻隔边,
                    width=1.0,
                    tags=("地图", "共边疆域", "共边阻隔", f"共边阻隔_{bar['barrier_id']}"),
                )

        # 2. 按视图模式决定渲染粒度：势力控制与考据视图均精确到县级（实时体现部分占领）
        缩放档 = self._缩放档位(缩放)
        lod = 2 if 模式 in ("考据视图", "势力控制") else 缩放档
        州边色 = 资产.地图颜色("州界描边基色")
        郡边色 = 资产.地图颜色("轮廓")
        县边色 = 资产.地图颜色("界线")
        无数据色 = 资产.地图颜色("无数据底")

        if lod == 0:
            for pid, pitem in self.州们.items():
                if not _可见(pitem["外包框"]):
                    continue
                fill = self.州配色[pid]
                for r in pitem["世界环"]:
                    画布.create_polygon(
                        _展平(r), fill=fill, outline=州边色, width=1.6,
                        tags=("地图", "共边疆域", "共边州", f"共边州_{pitem['name']}"),
                    )
        elif lod == 1:
            for cmd_id, citem in self.郡们.items():
                if not _可见(citem["外包框"]):
                    continue
                fill = self.州配色[citem["province_id"]]
                for r in citem["世界环"]:
                    画布.create_polygon(
                        _展平(r), fill=fill, outline=郡边色, width=0.9,
                        tags=("地图", "共边疆域", "共边郡", f"共边郡_{citem['name']}"),
                    )
            for pid, pitem in self.州们.items():
                if not _可见(pitem["外包框"]):
                    continue
                for r in pitem["世界环"]:
                    画布.create_line(
                        _展平(r), fill=州边色, width=1.9,
                        tags=("地图", "共边疆域", "共边州线"),
                    )
        else:
            实时势力 = self.计算势力归属(局面) if 模式 == "势力控制" else {}
            县线宽 = 0.45 if (模式 == "势力控制" and 缩放档 == 0) else 0.7
            for cid, citem in self.县们.items():
                if not _可见(citem["外包框"]):
                    continue
                if 模式 == "考据视图":
                    fill = self.等级配色.get(citem.get("evidence_grade"), 无数据色)
                    附加标 = ("共边考据",)
                elif 模式 == "势力控制":
                    归属 = 实时势力.get(cid, "群雄")
                    fill = self.势力配色.get(归属, 无数据色)
                    附加标 = ("共边势力", f"势力_{归属}")
                else:
                    cmd = self.郡们.get(citem["commandery_id"])
                    pid = cmd["province_id"] if cmd else None
                    fill = self.州配色.get(pid, 无数据色)
                    附加标 = ()
                for r in citem["世界环"]:
                    画布.create_polygon(
                        _展平(r), fill=fill, outline=县边色, width=县线宽,
                        tags=("地图", "共边疆域", "共边县", f"共边县_{citem['name']}") + 附加标,
                    )
            if 缩放档 >= 1 or 模式 == "考据视图":
                for cmd_id, citem in self.郡们.items():
                    if not _可见(citem["外包框"]):
                        continue
                    for r in citem["世界环"]:
                        画布.create_line(
                            _展平(r), fill=郡边色, width=1.05,
                            tags=("地图", "共边疆域", "共边郡线"),
                        )
            for pid, pitem in self.州们.items():
                if not _可见(pitem["外包框"]):
                    continue
                for r in pitem["世界环"]:
                    画布.create_line(
                        _展平(r), fill=州边色, width=1.9,
                        tags=("地图", "共边疆域", "共边州线"),
                    )

        # 3. 宏观山脉阻隔带上叠画古典山峰符（∧）
        if self.山峰们:
            山峰色 = 资产.地图颜色("山峰符")
            步长 = 2 if 缩放 < 1.1 else 1
            半宽 = 4.2 if 缩放 < 1.6 else (5.5 if 缩放 < 3.2 else 6.8)
            峰高 = 半宽 * 0.95
            for idx in range(0, len(self.山峰们), 步长):
                pk = self.山峰们[idx]
                wx, wy = pk["wx"], pk["wy"]
                if not (vx0 <= wx <= vx1 and vy0 <= wy <= vy1):
                    continue
                sx = wx * 缩放 + 偏x
                sy = wy * 缩放 + 偏y
                画布.create_line(
                    sx - 半宽, sy + 峰高 * 0.45,
                    sx, sy - 峰高 * 0.55,
                    sx + 半宽, sy + 峰高 * 0.45,
                    fill=山峰色,
                    width=1.25 if 缩放 >= 1.5 else 1.0,
                    tags=("地图", "共边疆域", "共边山峰"),
                )

    def _确保地貌源图(self, 画布):
        """惰性载入透明 RGBA 山川地貌叠加图并建立 1/2 降采样金字塔（纯标准库 Tk PhotoImage）。"""
        if not self.含地貌叠加():
            return False
        if self._地貌源图 is not None and self._地貌tk is 画布.tk:
            return True
        try:
            源 = tk.PhotoImage(master=画布, file=self.地貌路径)
            半 = tk.PhotoImage(master=画布)
            半.tk.call(半.name, "copy", 源.name, "-subsample", 2, 2)
        except Exception:  # noqa: BLE001
            self._地貌源图 = None
            self._地貌半图 = None
            self._地貌缓存图 = None
            self._地貌缓存键 = None
            return False
        self._地貌tk = 画布.tk
        self._地貌源图 = 源
        self._地貌半图 = 半
        self._地貌缓存键 = None
        self._地貌缓存图 = None
        return True

    @staticmethod
    def _选地貌档位(比率, 裁宽, 裁高):
        """在显存与耗时上限内选择最贴近目标倍率的整数分数 m/n（先 zoom 再 subsample，零马赛克块）。"""
        目标 = max(0.15, float(比率))
        最佳 = (1, 1)
        最佳误差 = float("inf")
        for m in range(1, 7):
            if m > 1 and (裁宽 * m > 3600 or 裁高 * m > 2800):
                continue
            n_est = max(1, min(8, int(round(m / 目标))))
            for n in range(max(1, n_est - 1), min(8, n_est + 2)):
                err = abs((m / n) - 目标) / 目标
                if err < 最佳误差 - 1e-6 or (abs(err - 最佳误差) <= 1e-6 and m < 最佳[0]):
                    最佳误差 = err
                    最佳 = (m, n)
        return 最佳

    def 绘制地貌叠加(self, 画布):
        """叠画商用白名单半透明山川立体阴影 + WorldCover 真实宽幅江湖（自动适配三切视图）。"""
        if not self._确保地貌源图(画布):
            return
        宽 = max(画布.winfo_width(), 200)
        高 = max(画布.winfo_height(), 200)
        缩放, 偏x, 偏y = 画布.缩放, 画布.偏移x, 画布.偏移y
        wx0, wy0 = 画布.屏幕到世界(0, 0)
        wx1, wy1 = 画布.屏幕到世界(宽, 高)

        ox, oy = float(self.地貌元["world_origin"][0]), float(self.地貌元["world_origin"][1])
        s = float(self.地貌元["world_per_px"])

        if s * 缩放 < 0.72 and self._地貌半图 is not None:
            层级 = 1
            源 = self._地貌半图
            步 = s * 2.0
        else:
            层级 = 0
            源 = self._地貌源图
            步 = s
        图宽, 图高 = 源.width(), 源.height()

        余量 = 2
        u0 = max(0, min(图宽, int(math.floor((wx0 - ox) / 步)) - 余量))
        v0 = max(0, min(图高, int(math.floor((wy0 - oy) / 步)) - 余量))
        u1 = max(0, min(图宽, int(math.ceil((wx1 - ox) / 步)) + 余量))
        v1 = max(0, min(图高, int(math.ceil((wy1 - oy) / 步)) + 余量))
        if u1 <= u0 or v1 <= v0:
            return

        m, n = self._选地貌档位(步 * 缩放, u1 - u0, v1 - v0)
        键 = (层级, u0, v0, u1, v1, m, n)
        if 键 != self._地貌缓存键 or self._地貌缓存图 is None:
            if m == 1:
                块 = tk.PhotoImage(master=画布)
                if n > 1:
                    块.tk.call(块.name, "copy", 源.name, "-from", u0, v0, u1, v1, "-subsample", n, n)
                else:
                    块.tk.call(块.name, "copy", 源.name, "-from", u0, v0, u1, v1)
            else:
                裁 = tk.PhotoImage(master=画布)
                裁.tk.call(裁.name, "copy", 源.name, "-from", u0, v0, u1, v1)
                放 = tk.PhotoImage(master=画布)
                放.tk.call(放.name, "copy", 裁.name, "-zoom", m, m)
                if n > 1:
                    块 = tk.PhotoImage(master=画布)
                    块.tk.call(块.name, "copy", 放.name, "-subsample", n, n)
                else:
                    块 = 放
            self._地貌缓存键 = 键
            self._地貌缓存图 = 块

        if 层级 == 0:
            cx_w = ox + 0.5 * (u0 + u1) * s
            cy_w = oy + 0.5 * (v0 + v1) * s
        else:
            cx_w = ox + (u0 + u1 - 0.5) * s
            cy_w = oy + (v0 + v1 - 0.5) * s

        画布._共边地貌图 = self._地貌缓存图
        画布.create_image(
            cx_w * 缩放 + 偏x,
            cy_w * 缩放 + 偏y,
            image=self._地貌缓存图,
            anchor="center",
            tags=("地图", "共边疆域", "共边地貌"),
        )

    def 绘制水系(self, 画布):
        """绘制与高程/县界 100% 同源对齐的三级自提取河网（视窗裁剪 + 缩放分级显隐）。"""
        if not self.河段们:
            return
        _, _, vx0, vy0, vx1, vy1, 缩放, 偏x, 偏y = self._视窗信息(画布)
        主河色 = 资产.地图颜色("水系主")
        支河色 = 资产.地图颜色("水系")
        细河色 = 资产.地图颜色("水系细")

        最大档 = 3 if 缩放 >= 2.6 else (2 if 缩放 >= 1.25 else 1)
        主宽 = 2.0 if 缩放 >= 2.5 else 1.55
        支宽 = 1.35 if 缩放 >= 2.8 else 1.05
        细宽 = 0.8

        for seg in self.河段们:
            tier = seg["tier"]
            if tier > 最大档:
                continue
            框 = seg["外包框"]
            if 框[2] < vx0 or 框[0] > vx1 or 框[3] < vy0 or 框[1] > vy1:
                continue
            flat = []
            for wx, wy in seg["世界点"]:
                flat.append(wx * 缩放 + 偏x)
                flat.append(wy * 缩放 + 偏y)
            if tier == 1:
                色, 宽 = 主河色, 主宽
            elif tier == 2:
                色, 宽 = 支河色, 支宽
            else:
                色, 宽 = 细河色, 细宽
            画布.create_line(
                flat,
                fill=色,
                width=宽,
                tags=("地图", "共边疆域", "共边水系", f"共边水系{tier}"),
            )

    def 绘制关隘古道(self, 画布):
        """绘制穿越宏观自然阻隔带的历史古道/战略水道、雄关（◆）与大津渡口（▽）。"""
        if not self.含关隘古道():
            return
        _, _, vx0, vy0, vx1, vy1, 缩放, 偏x, 偏y = self._视窗信息(画布)

        古道色 = 资产.地图颜色("古道")
        水道色 = 资产.地图颜色("古水道")
        关隘色 = 资产.地图颜色("关隘")
        渡口色 = 资产.地图颜色("渡口")
        描边色 = 资产.地图颜色("城池描边")

        for cor in self.古道们:
            框 = cor["外包框"]
            if 框[2] < vx0 or 框[0] > vx1 or 框[3] < vy0 or 框[1] > vy1:
                continue
            flat = []
            for wx, wy in cor["世界点"]:
                flat.append(wx * 缩放 + 偏x)
                flat.append(wy * 缩放 + 偏y)
            是水道 = cor.get("kind") == "waterway"
            画布.create_line(
                flat,
                fill=水道色 if 是水道 else 古道色,
                width=2.1 if 缩放 >= 2.2 else 1.5,
                dash=(7, 3, 2, 3) if 是水道 else (5, 3),
                tags=("地图", "共边疆域", "共边古道", f"古道_{cor['corridor_id']}"),
            )

        r_pass = 5.4 if 缩放 >= 2.0 else 4.3
        r_ford = 5.0 if 缩放 >= 2.0 else 4.0
        for nd in self.战略节点们:
            wx, wy = nd["wx"], nd["wy"]
            if not (vx0 <= wx <= vx1 and vy0 <= wy <= vy1):
                continue
            sx = wx * 缩放 + 偏x
            sy = wy * 缩放 + 偏y
            if nd.get("kind") == "pass":
                画布.create_polygon(
                    sx, sy - r_pass,
                    sx + r_pass, sy,
                    sx, sy + r_pass,
                    sx - r_pass, sy,
                    fill=关隘色,
                    outline=描边色,
                    width=1.2,
                    tags=("地图", "共边疆域", "共边关隘", f"战略点_{nd['node_id']}"),
                )
            else:
                画布.create_polygon(
                    sx - r_ford, sy - r_ford * 0.7,
                    sx + r_ford, sy - r_ford * 0.7,
                    sx, sy + r_ford * 1.0,
                    fill=渡口色,
                    outline=描边色,
                    width=1.1,
                    tags=("地图", "共边疆域", "共边渡口", f"战略点_{nd['node_id']}"),
                )

    def 绘制标注(self, 画布, 考据视图=False, 视图模式=None, 显示关隘古道=True):
        """确定性屏幕防重叠标注：按 州名 → 关隘渡口 → 宏观山脉/古道 → 郡名 → 县名 排布并避让城池。"""
        模式 = 视图模式 or ("考据视图" if 考据视图 else "行政州郡")
        宽, 高, vx0, vy0, vx1, vy1, 缩放, 偏x, 偏y = self._视窗信息(画布)
        缩放档 = self._缩放档位(缩放)
        标注档 = 2 if 模式 == "考据视图" else 缩放档

        def _可见(框):
            return not (框[2] < vx0 or 框[0] > vx1 or 框[3] < vy0 or 框[1] > vy1)

        # 避让 10 座游戏大城圆点，避免文字压在城池图标上
        城池禁区 = []
        if getattr(画布, "数据", None):
            for 城 in 画布.数据.get("城池") or []:
                wx, wy = self.投影函数(城["经度"], 城["纬度"])
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                if -20 <= cx <= 宽 + 20 and -20 <= cy <= 高 + 20:
                    城池禁区.append((cx - 12, cy - 12, cx + 12, cy + 12))

        已放框 = []
        已放记录 = []

        州字号 = 资产.字号("地图州名", 9)
        次字号 = 资产.字号("地图图例", 8)
        州名色 = 资产.地图颜色("州名")
        州名描边 = 资产.地图颜色("州名描边")
        次字色 = 资产.地图颜色("标签次")
        山名色 = 资产.地图颜色("阻隔边")
        关隘色 = 资产.地图颜色("关隘")
        渡口色 = 资产.地图颜色("渡口")
        古道色 = 资产.地图颜色("古道")

        # 1. 十三州名（全景 / 中景最高优先）
        if 标注档 <= 1:
            for pitem in self._州排序:
                if not _可见(pitem["外包框"]):
                    continue
                wx, wy = pitem["标注点"]
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                放 = _尝试放标注(cx, cy, pitem["name"], 州字号, 已放框, 宽, 高, 城池禁区)
                if 放 is None:
                    continue
                sx, sy, 框 = 放
                已放框.append(框)
                已放记录.append(("州名", pitem["name"], 框))
                画布.create_text(
                    sx + 1, sy + 1, text=pitem["name"], fill=州名描边,
                    font=资产.字体("标题", 州字号, True),
                    tags=("地图", "共边疆域", "共边州名"),
                )
                画布.create_text(
                    sx, sy, text=pitem["name"], fill=州名色,
                    font=资产.字体("标题", 州字号, True),
                    tags=("地图", "共边疆域", "共边州名"),
                )

        # 2. 战略关隘与渡口名（打开关隘古道且缩放 ≥ 1.15 时按优先级排布）
        if 显示关隘古道 and self.战略节点们 and 缩放 >= 1.15:
            最高级 = 2 if 缩放 >= 1.9 else 1
            for nd in self.战略节点们:
                if int(nd.get("priority", 9)) > 最高级:
                    continue
                wx, wy = nd["wx"], nd["wy"]
                if not (vx0 <= wx <= vx1 and vy0 <= wy <= vy1):
                    continue
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y - 11
                放 = _尝试放标注(cx, cy, nd["name"], 次字号, 已放框, 宽, 高, 城池禁区)
                if 放 is None:
                    continue
                sx, sy, 框 = 放
                已放框.append(框)
                是关 = nd.get("kind") == "pass"
                已放记录.append(("关隘名" if 是关 else "渡口名", nd["name"], 框))
                画布.create_text(
                    sx, sy, text=nd["name"],
                    fill=关隘色 if 是关 else 渡口色,
                    font=资产.字体("标题", 次字号, True),
                    tags=("地图", "共边疆域", "共边关隘名"),
                )

        # 3. 主要宏观山脉名（全景 / 中景）
        if 标注档 <= 1 and self.山脉名锚点:
            for bar in self.山脉名锚点:
                if not _可见(bar["外包框"]):
                    continue
                wx, wy = bar["标注点"]
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                放 = _尝试放标注(cx, cy, bar["name"], 次字号, 已放框, 宽, 高, 城池禁区)
                if 放 is None:
                    continue
                sx, sy, 框 = 放
                已放框.append(框)
                已放记录.append(("山脉名", bar["name"], 框))
                画布.create_text(
                    sx, sy, text=bar["name"], fill=山名色,
                    font=资产.字体("正文", 次字号),
                    tags=("地图", "共边疆域", "共边山脉名"),
                )

        # 4. 古道名（中近景且打开关隘古道）
        if 显示关隘古道 and self.古道们 and 缩放 >= 2.0:
            for cor in self.古道们:
                if not _可见(cor["外包框"]):
                    continue
                wx, wy = cor["标注点"]
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                放 = _尝试放标注(cx, cy, cor["name"], 次字号, 已放框, 宽, 高, 城池禁区)
                if 放 is None:
                    continue
                sx, sy, 框 = 放
                已放框.append(框)
                已放记录.append(("古道名", cor["name"], 框))
                画布.create_text(
                    sx, sy, text=cor["name"], fill=古道色,
                    font=资产.字体("正文", 次字号),
                    tags=("地图", "共边疆域", "共边古道名"),
                )

        # 5. 中景郡名（严格防重叠）
        if 标注档 == 1:
            for citem in self._郡排序:
                if not _可见(citem["外包框"]):
                    continue
                wx, wy = citem["标注点"]
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                放 = _尝试放标注(cx, cy, citem["name"], 次字号, 已放框, 宽, 高, 城池禁区)
                if 放 is None:
                    continue
                sx, sy, 框 = 放
                已放框.append(框)
                已放记录.append(("郡名", citem["name"], 框))
                画布.create_text(
                    sx, sy, text=citem["name"], fill=次字色,
                    font=资产.字体("正文", 次字号),
                    tags=("地图", "共边疆域", "共边郡名"),
                )

        # 6. 近景县名（严格防重叠，高置信度与大县优先）
        elif 标注档 == 2 and 缩放 >= 2.2:
            for citem in self._县排序:
                if not _可见(citem["外包框"]):
                    continue
                wx, wy = citem["标注点"]
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                文本 = f"{citem['name']}[{citem.get('evidence_grade', '?')}]" if 模式 == "考据视图" else citem["name"]
                放 = _尝试放标注(cx, cy, 文本, 次字号, 已放框, 宽, 高, 城池禁区)
                if 放 is None:
                    continue
                sx, sy, 框 = 放
                已放框.append(框)
                已放记录.append(("县名", 文本, 框))
                画布.create_text(
                    sx, sy, text=文本, fill=次字色,
                    font=资产.字体("正文", 次字号),
                    tags=("地图", "共边疆域", "共边县名"),
                )

        画布.共边标注矩形 = 已放记录

    def 绘制前沿战线(self, 画布, 局面=None):
        """M5-B：在地图上用醒目虚线高亮当前可由偏师攻略的共边敌控前沿县轮廓。"""
        前沿们 = (局面 or {}).get("前沿县列表") or []
        if not 前沿们:
            return 0
        宽, 高, vx0, vy0, vx1, vy1, 缩放, 偏x, 偏y = self._视窗信息(画布)
        战线色 = 资产.地图颜色("行军敌段")
        已画 = 0
        for 项 in 前沿们:
            cid = 项.get("entity_id")
            citem = self.县们.get(cid)
            if not citem:
                continue
            bx0, by0, bx1, by1 = citem["外包框"]
            if bx1 < vx0 or bx0 > vx1 or by1 < vy0 or by0 > vy1:
                continue
            for ring in citem["世界环"]:
                扁平 = []
                for wx, wy in ring:
                    扁平.append(wx * 缩放 + 偏x)
                    扁平.append(wy * 缩放 + 偏y)
                if len(扁平) >= 6:
                    画布.create_line(
                        *扁平,
                        fill=战线色,
                        width=2.2,
                        dash=(6, 4),
                        tags=("地图", "共边疆域", "共边前沿战线", f"前沿_{cid}"),
                    )
                    已画 += 1
        return 已画
