# -*- coding: utf-8 -*-
"""《九州经略》共边十三州运行期地图图层（M0.5-D / M1-A 零第三方依赖）。

职责：
1. 读取 `config/map_v2/208-09_core/` 下的共享弧段运行包（纯 JSON，经 G1～G6 门禁签章）与
   同源山川河网运行包 `terrain_features.json`（Copernicus DEM GLO-30 + ESA WorldCover 2021）；
2. 将 571 条量化差分共享弧段、87 块宏观自然阻隔带（553 原子）、127 个山峰符及 744 段三级同源河网
   一次性解码并投影至 `ui/地图.py` 同款世界坐标，建立外包框缓存；
3. 提供三档缩放 LOD 自适应绘制（全景 13 州 → 中景 74 郡 → 近景视窗内 195 县）、宏观山脉阻隔带、
   三级同源水系与双视角切换（「古典沙盘」与「考据 / 置信度 A/B/C/D」），配色与字体一律经 `ui/资产.py`
   读取，零写死；
4. 提供确定性屏幕防重叠标注引擎（州名 / 宏观山脉名 / 郡名 / 县名）与纯标准库射线法 `命中县(世界x, 世界y)`。

零第三方依赖，完全确定性，零随机。
"""
import json
import os

import 资产  # noqa: E402  （同目录：配色与字体唯一入口）


默认剧本目录 = os.path.join("map_v2", "208-09_core")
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


def 载入(目录路径=None, 投影函数=None):
    """读取共边十三州运行包及可选山川河网包。目录缺失或损坏时优雅返回 (None, 问题列表)。"""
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
        notes_p = os.path.join(目录, "gazetteer_notes.json")
        notes = {}
        if os.path.isfile(notes_p):
            with open(notes_p, encoding="utf-8") as f:
                notes = json.load(f)
        log_p = os.path.join(目录, "graph_logistics.json")
        logistics = {}
        if os.path.isfile(log_p):
            with open(log_p, encoding="utf-8") as f:
                logistics = json.load(f)
        terrain_p = os.path.join(目录, "terrain_features.json")
        terrain = None
        if os.path.isfile(terrain_p):
            with open(terrain_p, encoding="utf-8") as f:
                terrain = json.load(f)
    except (OSError, json.JSONDecodeError) as 异常:
        return None, [f"共边十三州运行包读取失败：{异常!r}"]

    if not manifest.get("gates_passed"):
        return None, ["共边十三州运行包未通过 G1～G6 门禁签章"]
    if not geom.get("arcs") or not geom.get("provinces"):
        return None, ["共边十三州运行包缺少共享弧段或州级数据"]

    if 投影函数 is None:
        import 地图 as 地图模块
        投影函数 = 地图模块.投影

    return 共边地图图层(manifest, geom, notes, logistics, 投影函数, terrain=terrain), []


class 共边地图图层:
    """持有预投影后的 13 州 / 74 郡 / 195 县共享弧段几何与同源山川河网，供 地图画布 高速渲染。"""

    def __init__(self, manifest, geom, notes, logistics, 投影函数, terrain=None):
        self.清单 = manifest
        self.注记 = notes
        self.交通 = logistics
        self.山川原始 = terrain
        self.投影函数 = 投影函数

        q = geom["quantization"]
        ox, oy, sc = float(q["origin_lon"]), float(q["origin_lat"]), float(q["scale"])

        self.世界弧段 = [
            _解码差分点列(arc, ox, oy, sc, 投影函数)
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
        self.邻县映射 = self._构建邻县索引(logistics)
        self._构建主题色()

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

    def _附近阻隔山脉(self, 县项):
        """找出与该县外包框相邻的宏观自然阻隔山脉名称（确定性去重排序）。"""
        if not self.阻隔们:
            return []
        x0, y0, x1, y1 = 县项["外包框"]
        余量 = 14.0
        名们 = set()
        for bar in self.阻隔们:
            bx0, by0, bx1, by1 = bar["外包框"]
            if not (bx1 < x0 - 余量 or bx0 > x1 + 余量 or by1 < y0 - 余量 or by0 > y1 + 余量):
                名 = bar.get("name") or "深山阻隔带"
                名们.add(名)
        if len(名们) > 1 and "深山阻隔带" in 名们:
            名们.discard("深山阻隔带")
        return sorted(名们)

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

    def 含山川河网(self):
        return bool(self.阻隔们 or self.河段们)

    def 统计(self):
        山川统 = (self.山川原始 or {}).get("stats") or {}
        return {
            "州数": len(self.州们),
            "郡数": len(self.郡们),
            "县数": len(self.县们),
            "弧段数": len(self.世界弧段),
            "阻隔块数": len(self.阻隔们),
            "阻隔原子数": int(山川统.get("barrier_atom_count", 0)),
            "山峰数": len(self.山峰们),
            "河段数": len(self.河段们),
            "含山川河网": self.含山川河网(),
            "切面": self.清单.get("scenario_date", "208-09"),
            "门禁通过": bool(self.清单.get("gates_passed")),
        }

    def 县详情(self, entity_id):
        """返回指定县的完整地名志结构字典（含古今地望、相邻县、周边阻隔山脉与全部史料注记）。"""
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
        return {
            "entity_id": entity_id,
            "县": note.get("name", item.get("name", entity_id)),
            "繁体": note.get("traditional_name", ""),
            "郡": note.get("commandery_name", ""),
            "州": note.get("province_name", ""),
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
            "史料": list(note.get("claims", [])),
            "切面": self.清单.get("scenario_date", "208-09"),
        }

    def 命中县(self, 世界x, 世界y):
        """根据世界坐标快速命中所在县，返回简要字典或 None。"""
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
                    "今地": 治所.get("modern_place", ""),
                    "等级": note.get("evidence_grade", item.get("evidence_grade", "?")),
                    "原子数": note.get("atom_count", item.get("atom_count", 0)),
                    "史料": note.get("claims", []),
                }
        return None

    def 绘制选中县(self, 画布, 选中县id):
        """高亮描边当前选中的县域（白底描边 + 主题选中色双线，在任意州色上都清晰可辨）。"""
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
    def _当前档位(缩放, 考据视图):
        if 考据视图:
            return 2
        if 缩放 < 1.35:
            return 0
        if 缩放 < 2.9:
            return 1
        return 2

    def 绘制(self, 画布, 考据视图=False):
        """绘制宏观山脉阻隔带 + 严格共边十三州主疆域（三档缩放 LOD 自适应 + 视窗外包框裁剪）。"""
        _, _, vx0, vy0, vx1, vy1, 缩放, 偏x, 偏y = self._视窗信息(画布)

        def _可见(框):
            return not (框[2] < vx0 or 框[0] > vx1 or 框[3] < vy0 or 框[1] > vy1)

        def _展平(世界环):
            flat = []
            for wx, wy in 世界环:
                flat.append(wx * 缩放 + 偏x)
                flat.append(wy * 缩放 + 偏y)
            return flat

        # 1. 先铺宏观自然阻隔带（与县域 100% 互斥）：被阻隔带环抱的盆地县域随后覆盖在其上，天然零孔洞伪影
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

        # 2. 绘制三档缩放 LOD 共边疆域（全景 13 州 → 中景 74 郡 → 近景 195 县）
        lod = self._当前档位(缩放, 考据视图)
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
            for cid, citem in self.县们.items():
                if not _可见(citem["外包框"]):
                    continue
                if 考据视图:
                    fill = self.等级配色.get(citem.get("evidence_grade"), 无数据色)
                else:
                    cmd = self.郡们.get(citem["commandery_id"])
                    pid = cmd["province_id"] if cmd else None
                    fill = self.州配色.get(pid, 无数据色)
                for r in citem["世界环"]:
                    画布.create_polygon(
                        _展平(r), fill=fill, outline=县边色, width=0.7,
                        tags=("地图", "共边疆域", "共边县", f"共边县_{citem['name']}"),
                    )
            for cmd_id, citem in self.郡们.items():
                if not _可见(citem["外包框"]):
                    continue
                for r in citem["世界环"]:
                    画布.create_line(
                        _展平(r), fill=郡边色, width=1.1,
                        tags=("地图", "共边疆域", "共边郡线"),
                    )
            for pid, pitem in self.州们.items():
                if not _可见(pitem["外包框"]):
                    continue
                for r in pitem["世界环"]:
                    画布.create_line(
                        _展平(r), fill=州边色, width=2.0,
                        tags=("地图", "共边疆域", "共边州线"),
                    )

        # 3. 宏观山脉阻隔带上叠画古典山峰符（∧），直观表现秦巴/横断/武陵等天然险阻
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

    def 绘制标注(self, 画布, 考据视图=False):
        """确定性屏幕防重叠标注：按 州名 → 宏观山脉名 → 郡名 → 县名 优先级排布并避让游戏城池点位。"""
        宽, 高, vx0, vy0, vx1, vy1, 缩放, 偏x, 偏y = self._视窗信息(画布)
        lod = self._当前档位(缩放, 考据视图)

        def _可见(框):
            return not (框[2] < vx0 or 框[0] > vx1 or 框[3] < vy0 or 框[1] > vy1)

        # 避让 10 座游戏大城圆点，避免行政字压在城池图标上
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

        # 1. 十三州名（全景 / 中景最高优先）
        if lod <= 1:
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

        # 2. 主要宏观山脉名称（全景 / 中景次优先）
        if lod <= 1 and self.山脉名锚点:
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

        # 3. 中景郡名（严格防重叠）
        if lod == 1:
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

        # 4. 近景县名（严格防重叠，高置信度与大县优先）
        elif lod == 2 and 缩放 >= 2.2:
            for citem in self._县排序:
                if not _可见(citem["外包框"]):
                    continue
                wx, wy = citem["标注点"]
                cx, cy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                文本 = f"{citem['name']}[{citem.get('evidence_grade', '?')}]" if 考据视图 else citem["name"]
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
