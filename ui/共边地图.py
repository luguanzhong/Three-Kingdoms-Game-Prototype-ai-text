# -*- coding: utf-8 -*-
"""《九州经略》共边十三州运行期地图图层（M0.5-D 零第三方依赖）。

职责：
1. 读取 `config/map_v2/208-09_core/` 下的共享弧段运行包（纯 JSON，经 G1～G6 门禁签章）；
2. 将 571 条量化差分共享弧段一次性解码并投影至 `ui/地图.py` 同款世界坐标，缓存 13 州 / 74 郡 / 195 县
   多边形环、外包框与标注质心；
3. 提供三档缩放 LOD 自适应绘制（全景 13 州 → 中景 74 郡 → 近景视窗内 195 县）与双视角切换
   （「古典沙盘」与「考据 / 置信度 A/B/C/D」），配色与字体一律经 `ui/资产.py` 读取，零写死；
4. 提供纯标准库射线法 `命中县(世界x, 世界y)` 供悬停地名志与后续县级交互使用。

零第三方依赖，完全确定性，零随机。
"""
import json
import os

import 资产  # noqa: E402  （同目录：配色与字体唯一入口）


默认剧本目录 = os.path.join("map_v2", "208-09_core")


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
    """读取共边十三州运行包。目录缺失或损坏时优雅返回 (None, 问题列表)。"""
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
    except (OSError, json.JSONDecodeError) as 异常:
        return None, [f"共边十三州运行包读取失败：{异常!r}"]

    if not manifest.get("gates_passed"):
        return None, ["共边十三州运行包未通过 G1～G6 门禁签章"]
    if not geom.get("arcs") or not geom.get("provinces"):
        return None, ["共边十三州运行包缺少共享弧段或州级数据"]

    if 投影函数 is None:
        import 地图 as 地图模块
        投影函数 = 地图模块.投影

    return 共边地图图层(manifest, geom, notes, logistics, 投影函数), []


class 共边地图图层:
    """持有预投影后的 13 州 / 74 郡 / 195 县共享弧段几何，供 地图画布 高速渲染与命中查询。"""

    def __init__(self, manifest, geom, notes, logistics, 投影函数):
        self.清单 = manifest
        self.注记 = notes
        self.交通 = logistics
        self.投影函数 = 投影函数

        q = geom["quantization"]
        ox, oy, sc = float(q["origin_lon"]), float(q["origin_lat"]), float(q["scale"])

        self.世界弧段 = []
        for arc in geom["arcs"]:
            pts = []
            cx, cy = 0, 0
            for dx, dy in arc:
                cx += int(dx)
                cy += int(dy)
                lon = ox + cx / sc
                lat = oy + cy / sc
                pts.append(投影函数(lon, lat))
            self.世界弧段.append(pts)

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

        self.县治点 = []
        for s in logistics.get("seeds_nodes", []):
            wx, wy = 投影函数(s["lon"], s["lat"])
            self.县治点.append({**s, "wx": wx, "wy": wy})

        self._构建主题色()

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

    def 统计(self):
        return {
            "州数": len(self.州们),
            "郡数": len(self.郡们),
            "县数": len(self.县们),
            "弧段数": len(self.世界弧段),
            "切面": self.清单.get("scenario_date", "208-09"),
            "门禁通过": bool(self.清单.get("gates_passed")),
        }

    def 命中县(self, 世界x, 世界y):
        """根据世界坐标快速命中所在县，返回详情字典或 None。"""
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
                return {
                    "entity_id": cid,
                    "县": note.get("name", item.get("name", cid)),
                    "繁体": note.get("traditional_name", ""),
                    "郡": note.get("commandery_name", ""),
                    "州": note.get("province_name", ""),
                    "等级": note.get("evidence_grade", item.get("evidence_grade", "?")),
                    "原子数": note.get("atom_count", item.get("atom_count", 0)),
                    "史料": note.get("claims", []),
                }
        return None

    def 绘制(self, 画布, 考据视图=False):
        """在 地图画布 上绘制严格共边十三州主疆域（三档缩放 LOD 自适应 + 视窗外包框裁剪）。"""
        宽 = max(画布.winfo_width(), 200)
        高 = max(画布.winfo_height(), 200)
        vx0, vy0 = 画布.屏幕到世界(-40, -40)
        vx1, vy1 = 画布.屏幕到世界(宽 + 40, 高 + 40)
        缩放 = 画布.缩放
        偏x, 偏y = 画布.偏移x, 画布.偏移y

        def _可见(框):
            return not (框[2] < vx0 or 框[0] > vx1 or 框[3] < vy0 or 框[1] > vy1)

        def _展平(世界环):
            flat = []
            for wx, wy in 世界环:
                flat.append(wx * 缩放 + 偏x)
                flat.append(wy * 缩放 + 偏y)
            return flat

        # 三档 LOD：全景 13 州（< 1.35）、中景 74 郡（1.35 ~ 2.9）、近景 195 县（>= 2.9）；考据视图始终到县
        if 考据视图:
            lod = 2
        elif 缩放 < 1.35:
            lod = 0
        elif 缩放 < 2.9:
            lod = 1
        else:
            lod = 2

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

        # 标注：全景标 13 州名；中景标州名+可见郡名；近景标可见县名（避免压过 10 座游戏大城标签）
        州名色 = 资产.地图颜色("州名")
        州名描边 = 资产.地图颜色("州名描边")
        次字色 = 资产.地图颜色("标签次")
        if lod <= 1:
            for pid, pitem in self.州们.items():
                if not _可见(pitem["外包框"]):
                    continue
                wx, wy = pitem["标注点"]
                sx, sy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                画布.create_text(
                    sx + 1, sy + 1, text=pitem["name"], fill=州名描边,
                    font=资产.字体("标题", 资产.字号("地图州名", 9), True),
                    tags=("地图", "共边疆域", "共边州名"),
                )
                画布.create_text(
                    sx, sy, text=pitem["name"], fill=州名色,
                    font=资产.字体("标题", 资产.字号("地图州名", 9), True),
                    tags=("地图", "共边疆域", "共边州名"),
                )
        if lod == 1:
            for cmd_id, citem in self.郡们.items():
                if not _可见(citem["外包框"]):
                    continue
                wx, wy = citem["标注点"]
                sx, sy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                画布.create_text(
                    sx, sy, text=citem["name"], fill=次字色,
                    font=资产.字体("正文", 资产.字号("地图图例", 8)),
                    tags=("地图", "共边疆域", "共边郡名"),
                )
        elif lod == 2 and 缩放 >= 2.2:
            for cid, citem in self.县们.items():
                if not _可见(citem["外包框"]):
                    continue
                wx, wy = citem["标注点"]
                sx, sy = wx * 缩放 + 偏x, wy * 缩放 + 偏y
                文本 = f"{citem['name']}[{citem.get('evidence_grade', '?')}]" if 考据视图 else citem["name"]
                画布.create_text(
                    sx, sy, text=文本, fill=次字色,
                    font=资产.字体("正文", 资产.字号("地图图例", 8)),
                    tags=("地图", "共边疆域", "共边县名"),
                )
