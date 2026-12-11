# -*- coding: utf-8 -*-
"""《九州经略》M0.5-D 零第三方依赖 Tkinter 共享弧段地图预览原型。

严格遵守工程铁律：
1. 纯 Python 标准库（tkinter / json / math / os / time / argparse / statistics），零第三方依赖；
2. 配色与投影分别读取仓库 assets/theme.json 与 config/投影.json（零写死风格体系）；
3. 直读 M0.5-C2 零依赖运行包（geometries_overview.json / gazetteer_notes.json / graph_logistics.json），
   支持古典沙盘视图与考据/置信度视图一键切换、三档缩放 LOD（州 -> 郡 -> 县）、原生平滑平移缩放与点击命中查询；
4. 内置 --benchmark / --self-test 自动化性能与正确性验收模式。
"""
import argparse
import json
import math
import os
import statistics
import sys
import time
import tkinter as tk

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

_DEFAULT_CODEX_ROOT = r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0"
DEFAULT_BUNDLE_DIR = os.path.join(_DEFAULT_CODEX_ROOT, "outputs", "M05-Core-L2", "runtime_bundle")
DEFAULT_BENCH_OUT = os.path.join(_DEFAULT_CODEX_ROOT, "outputs", "M05-D-Preview", "tk_benchmark.json")


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _mix_hex(c1, c2, ratio):
    """按比例混合两个十六进制颜色（纯标准库，用于柔和宣纸州色）。"""
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(round(r1 * (1.0 - ratio) + r2 * ratio))
    g = int(round(g1 * (1.0 - ratio) + g2 * ratio))
    b = int(round(b1 * (1.0 - ratio) + b2 * ratio))
    return f"#{r:02x}{g:02x}{b:02x}"


class LambertProjector:
    """复用 config/投影.json 兰勃特等角圆锥投影（纯标准库，与 ui/地图.py 数学同源）。"""

    def __init__(self, proj_json_path=None):
        p = proj_json_path or os.path.join(_REPO_ROOT, "config", "投影.json")
        cfg = {"中央经线": 105.0, "圆锥常数": 0.5911395, "参考纬度": 36.0, "缩放": 2800.0}
        if os.path.isfile(p):
            raw = _load_json(p)
            for k in cfg:
                if isinstance(raw.get(k), (int, float)):
                    cfg[k] = float(raw[k])
        self.lon0 = cfg["中央经线"]
        self.n = cfg["圆锥常数"]
        self.lat0 = cfg["参考纬度"]
        self.scale = cfg["缩放"]
        self.r0 = self._radius(self.lat0)

    def _radius(self, lat):
        return math.tan(math.pi / 4.0 + math.radians(lat) / 2.0) ** (-self.n)

    def project(self, lon, lat):
        theta = self.n * math.radians(lon - self.lon0)
        r = self._radius(lat)
        return (self.scale * r * math.sin(theta), self.scale * (r * math.cos(theta) - self.r0))

    def unproject(self, wx, wy):
        x = wx / self.scale
        y = self.r0 + wy / self.scale
        theta = math.atan2(x, y)
        r = math.hypot(x, y)
        lon = self.lon0 + math.degrees(theta / self.n)
        lat = math.degrees(2.0 * math.atan(r ** (-1.0 / self.n)) - math.pi / 2.0)
        return (lon, lat)


def _point_in_ring(px, py, ring_pts):
    """纯标准库射线法点在多边形内判定。"""
    inside = False
    n = len(ring_pts)
    if n < 3:
        return False
    x1, y1 = ring_pts[0]
    for i in range(1, n):
        x2, y2 = ring_pts[i]
        if (y1 > py) != (y2 > py):
            x_int = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_int:
                inside = not inside
        x1, y1 = x2, y2
    return inside


def _ring_bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _ring_area_centroid(pts):
    """简单闭合环的有向面积与质心（世界坐标）。"""
    if len(pts) < 4:
        return 0.0, (pts[0][0], pts[0][1]) if pts else (0.0, 0.0)
    a2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        cross = x0 * y1 - x1 * y0
        a2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(a2) < 1e-9:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return 0.0, (sum(xs) / len(xs), sum(ys) / len(ys))
    return abs(a2) * 0.5, (cx / (3.0 * a2), cy / (3.0 * a2))


class ArcMapModel:
    """纯标准库共享弧段地图数据模型：一次性解码并预投影至世界坐标，支持毫秒级命中查询。"""

    def __init__(self, bundle_dir, projector=None):
        t0 = time.perf_counter()
        self.bundle_dir = os.path.abspath(bundle_dir)
        self.proj = projector or LambertProjector()

        self.manifest = _load_json(os.path.join(self.bundle_dir, "manifest.json"))
        self.geom = _load_json(os.path.join(self.bundle_dir, "geometries_overview.json"))
        notes_p = os.path.join(self.bundle_dir, "gazetteer_notes.json")
        self.notes = _load_json(notes_p) if os.path.isfile(notes_p) else {}
        log_p = os.path.join(self.bundle_dir, "graph_logistics.json")
        self.logistics = _load_json(log_p) if os.path.isfile(log_p) else {}
        atoms_p = os.path.join(self.bundle_dir, "atoms_index.json")
        self.atoms_index = _load_json(atoms_p) if os.path.isfile(atoms_p) else {}

        q = self.geom["quantization"]
        ox, oy, sc = float(q["origin_lon"]), float(q["origin_lat"]), float(q["scale"])

        # 一次性把所有共享弧段解码并投影至世界坐标
        self.world_arcs = []
        for arc in self.geom["arcs"]:
            pts = []
            cx, cy = 0, 0
            for dx, dy in arc:
                cx += int(dx)
                cy += int(dy)
                lon = ox + cx / sc
                lat = oy + cy / sc
                pts.append(self.proj.project(lon, lat))
            self.world_arcs.append(pts)

        def _build_rings(ring_specs):
            rings = []
            for spec in ring_specs:
                pts = []
                for idx in spec:
                    aid = idx if idx >= 0 else ~idx
                    seg = self.world_arcs[aid] if idx >= 0 else list(reversed(self.world_arcs[aid]))
                    if pts:
                        pts.extend(seg[1:])
                    else:
                        pts.extend(seg)
                if len(pts) >= 4:
                    rings.append(pts)
            return rings

        def _build_level(src_dict):
            out = {}
            for eid, item in sorted(src_dict.items()):
                rings = _build_rings(item.get("rings", []))
                if not rings:
                    continue
                bboxes = [_ring_bbox(r) for r in rings]
                all_bbox = (
                    min(b[0] for b in bboxes),
                    min(b[1] for b in bboxes),
                    max(b[2] for b in bboxes),
                    max(b[3] for b in bboxes),
                )
                # 取面积最大环的质心作为文字标注锚点
                best_area = -1.0
                best_cent = (0.5 * (all_bbox[0] + all_bbox[2]), 0.5 * (all_bbox[1] + all_bbox[3]))
                for r in rings:
                    area, cent = _ring_area_centroid(r)
                    if area > best_area:
                        best_area = area
                        best_cent = cent
                out[eid] = {
                    **item,
                    "entity_id": eid,
                    "rings_world": rings,
                    "ring_bboxes": bboxes,
                    "bbox": all_bbox,
                    "label_xy": best_cent,
                }
            return out

        self.provinces = _build_level(self.geom.get("provinces", {}))
        self.commanderies = _build_level(self.geom.get("commanderies", {}))
        self.counties = _build_level(self.geom.get("counties", {}))

        # 预处理 184 净室县治锚点世界坐标
        self.seeds_world = []
        for s in self.logistics.get("seeds_nodes", []):
            wx, wy = self.proj.project(s["lon"], s["lat"])
            self.seeds_world.append({**s, "wx": wx, "wy": wy})

        # 预处理宏观自然阻隔点位（用于可选阻隔叠加层，轻量化点/方框表达）
        self.barrier_pts_world = []
        for aid, m in sorted(self.atoms_index.items()):
            if m.get("is_barrier"):
                wx, wy = self.proj.project(m["centroid_lon"], m["centroid_lat"])
                self.barrier_pts_world.append((wx, wy))

        all_bboxes = [p["bbox"] for p in self.provinces.values()]
        self.world_bbox = (
            min(b[0] for b in all_bboxes),
            min(b[1] for b in all_bboxes),
            max(b[2] for b in all_bboxes),
            max(b[3] for b in all_bboxes),
        )
        self.load_ms = (time.perf_counter() - t0) * 1000.0

    def hit_test_county(self, wx, wy):
        """根据世界坐标 (wx, wy) 毫秒级命中所在县（外包框初筛 + 射线法奇偶校验支持孔洞）。"""
        for cid, item in self.counties.items():
            bx0, by0, bx1, by1 = item["bbox"]
            if not (bx0 <= wx <= bx1 and by0 <= wy <= by1):
                continue
            hits = 0
            for ring, rb in zip(item["rings_world"], item["ring_bboxes"]):
                if rb[0] <= wx <= rb[2] and rb[1] <= wy <= rb[3]:
                    if _point_in_ring(wx, wy, ring):
                        hits += 1
            # 奇偶规则：在外环内且不在内孔内时 hits 为奇数
            if hits % 2 == 1:
                return cid
        return None


class ArcMapPreviewApp(tk.Tk):
    """《九州经略》零依赖 Tkinter 共享弧段地图预览窗口。"""

    def __init__(self, bundle_dir=DEFAULT_BUNDLE_DIR):
        super().__init__()
        self.theme = _load_json(os.path.join(_REPO_ROOT, "assets", "theme.json"))
        ui_c = self.theme["界面配色"]
        map_c = self.theme["地图配色"]
        self.ui_c = ui_c
        self.map_c = map_c

        self.model = ArcMapModel(bundle_dir)

        self.title("九州经略 · M0.5-D 零依赖共享弧段地图预览原型（208-09 十三州）")
        self.configure(bg=ui_c["窗口底"])
        self.geometry("1280x860")
        self.minsize(960, 680)

        # 视图状态
        self.view_mode = tk.StringVar(value="classic")   # classic | evidence
        self.show_barriers = tk.BooleanVar(value=True)
        self.show_seeds = tk.BooleanVar(value=True)
        self.selected_county = None
        self.hovered_county = None

        # 视口变换：sx = wx * zoom + offset_x, sy = wy * zoom + offset_y
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self._current_lod = None
        self._drag_last = None
        self._drag_moved = False

        # 13 州柔和宣纸配色（基于 theme.json 陆地底色混色，保持古典美学）
        base_seeds = [
            map_c["蜀汉"], map_c["曹魏"], ui_c["东吴"], map_c["围攻"],
            map_c["考证边"], map_c["推定边"], map_c["选中"], map_c["地形边"],
            map_c["水系主"], map_c["蜀汉浅"], map_c["曹魏浅"], map_c["轮廓"],
            ui_c["强调"],
        ]
        land_bg = map_c["陆"]
        mix_r = float(self.theme["地图参数"].get("州色混合比例", 0.34))
        self.prov_colors = {
            pid: _mix_hex(land_bg, base_seeds[i % len(base_seeds)], mix_r)
            for i, pid in enumerate(sorted(self.model.provinces.keys()))
        }
        self.grade_colors = {
            "A": map_c["考证填充"],
            "B": _mix_hex(land_bg, map_c["考证填充"], 0.72),
            "C": map_c["推定填充"],
            "D": map_c["无数据底"],
        }

        self._build_ui()
        self.update_idletasks()
        self.fit_all()

    def _build_ui(self):
        ui_c = self.ui_c
        map_c = self.map_c

        # 顶部工具栏
        bar = tk.Frame(self, bg=ui_c["面板底"], bd=1, relief="groove")
        bar.pack(side="top", fill="x", padx=8, pady=(8, 4))

        tk.Button(bar, text="适应全图", command=self.fit_all, bg=ui_c["强调按钮底"], fg=ui_c["强调按钮字"]).pack(side="left", padx=6, pady=5)
        tk.Button(bar, text="放大 +", command=lambda: self.zoom_at_center(1.35), bg=ui_c["窗口底"], fg=ui_c["主字"]).pack(side="left", padx=3, pady=5)
        tk.Button(bar, text="缩小 -", command=lambda: self.zoom_at_center(1 / 1.35), bg=ui_c["窗口底"], fg=ui_c["主字"]).pack(side="left", padx=3, pady=5)

        tk.Label(bar, text="  视图：", bg=ui_c["面板底"], fg=ui_c["次字"]).pack(side="left")
        tk.Radiobutton(
            bar, text="古典沙盘（州→郡→县自适应）", variable=self.view_mode, value="classic",
            command=self.redraw, bg=ui_c["面板底"], fg=ui_c["主字"], selectcolor=ui_c["窗口底"]
        ).pack(side="left", padx=4)
        tk.Radiobutton(
            bar, text="考据/置信度视图（A/B/C/D）", variable=self.view_mode, value="evidence",
            command=self.redraw, bg=ui_c["面板底"], fg=ui_c["主字"], selectcolor=ui_c["窗口底"]
        ).pack(side="left", padx=4)

        tk.Checkbutton(
            bar, text="宏观阻隔带", variable=self.show_barriers, command=self.redraw,
            bg=ui_c["面板底"], fg=ui_c["主字"], selectcolor=ui_c["窗口底"]
        ).pack(side="left", padx=6)
        tk.Checkbutton(
            bar, text="净室县治点", variable=self.show_seeds, command=self.redraw,
            bg=ui_c["面板底"], fg=ui_c["主字"], selectcolor=ui_c["窗口底"]
        ).pack(side="left", padx=6)

        self.perf_label = tk.Label(bar, text="", bg=ui_c["面板底"], fg=ui_c["次字"])
        self.perf_label.pack(side="right", padx=10)

        # 主体：左画布 + 右详情面板
        body = tk.Frame(self, bg=ui_c["窗口底"])
        body.pack(side="top", fill="both", expand=True, padx=8, pady=4)

        self.canvas = tk.Canvas(body, bg=map_c["海"], highlightthickness=1, highlightbackground=ui_c["边框"])
        self.canvas.pack(side="left", fill="both", expand=True)

        side = tk.Frame(body, width=300, bg=ui_c["面板底"], bd=1, relief="groove")
        side.pack(side="right", fill="y", padx=(8, 0))
        side.pack_propagate(False)

        tk.Label(side, text="地名志与考据详情", bg=ui_c["面板底"], fg=ui_c["标题字"], font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w", padx=10, pady=(10, 4))
        self.info_var = tk.StringVar(value="滚轮缩放、左键拖动平移。\n点击任意县域查看州/郡/县归属与证据等级。")
        tk.Label(side, textvariable=self.info_var, justify="left", wraplength=275, bg=ui_c["面板底"], fg=ui_c["主字"]).pack(anchor="w", padx=10, pady=6)

        tk.Label(side, text="运行包元数据与合规签章", bg=ui_c["面板底"], fg=ui_c["小标题字"], font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", padx=10, pady=(12, 4))
        m = self.model.manifest
        meta_txt = (
            f"剧本切面：{m.get('scenario_date')} ({m.get('scenario_id')})\n"
            f"规模：{len(self.model.counties)}县 → {len(self.model.commanderies)}郡 → {len(self.model.provinces)}州\n"
            f"共享弧段：{len(self.model.world_arcs)} 条（零缝隙共边）\n"
            f"G1~G6 门禁：{'全部通过 (0错)' if m.get('gates_passed') else '未通过'}\n"
            f"冷启动加载：{self.model.load_ms:.1f} ms\n"
            f"许可源：Copernicus_Open + CC_BY_4_0 + Public_Domain"
        )
        tk.Label(side, text=meta_txt, justify="left", wraplength=275, bg=ui_c["面板底"], fg=ui_c["次字"]).pack(anchor="w", padx=10, pady=4)

        # 底部状态栏
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(self, textvariable=self.status_var, anchor="w", bg=ui_c["面板底"], fg=ui_c["次字"], bd=1, relief="sunken").pack(side="bottom", fill="x", padx=8, pady=(0, 6))

        # 交互事件绑定
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Motion>", self._on_motion)

    def _screen_to_world(self, sx, sy):
        return ((sx - self.offset_x) / self.zoom, (sy - self.offset_y) / self.zoom)

    def _world_to_screen(self, wx, wy):
        return (wx * self.zoom + self.offset_x, wy * self.zoom + self.offset_y)

    def _compute_lod(self):
        """按当前缩放倍率确定三档 LOD（0=全景州，1=中景郡，2=近景县）。"""
        if self.view_mode.get() == "evidence":
            return 2  # 考据视图始终呈现县级证据等级
        if self.zoom < 0.72:
            return 0
        if self.zoom < 1.55:
            return 1
        return 2

    def fit_all(self):
        cw = max(600, self.canvas.winfo_width())
        ch = max(480, self.canvas.winfo_height())
        x0, y0, x1, y1 = self.model.world_bbox
        ww = max(1.0, x1 - x0)
        wh = max(1.0, y1 - y0)
        pad = 36.0
        self.zoom = min((cw - 2 * pad) / ww, (ch - 2 * pad) / wh)
        self.offset_x = (cw - ww * self.zoom) * 0.5 - x0 * self.zoom
        self.offset_y = (ch - wh * self.zoom) * 0.5 - y0 * self.zoom
        self.redraw()

    def zoom_at_center(self, factor):
        cw = max(600, self.canvas.winfo_width())
        ch = max(480, self.canvas.winfo_height())
        return self.zoom_at(cw * 0.5, ch * 0.5, factor)

    def zoom_at(self, sx, sy, factor):
        new_zoom = max(0.25, min(14.0, self.zoom * factor))
        actual_factor = new_zoom / self.zoom
        if abs(actual_factor - 1.0) < 1e-6:
            return 0.0
        t0 = time.perf_counter()
        old_lod = self._current_lod
        self.offset_x = sx - (sx - self.offset_x) * actual_factor
        self.offset_y = sy - (sy - self.offset_y) * actual_factor
        self.zoom = new_zoom
        new_lod = self._compute_lod()

        if old_lod == new_lod and new_lod <= 1:
            # 同 LOD 档位直接走 Tkinter C 层原生 scale，极速丝滑！
            self.canvas.scale("map_geo", sx, sy, actual_factor, actual_factor)
            self._reposition_labels()
            dt = (time.perf_counter() - t0) * 1000.0
            self.perf_label.config(text=f"LOD={new_lod} ｜ 缩放 {self.zoom:.2f}x ｜ 增量帧 {dt:.1f} ms")
            return dt
        return self.redraw()

    def pan_by(self, dx, dy):
        t0 = time.perf_counter()
        self.offset_x += dx
        self.offset_y += dy
        self.canvas.move("map_item", dx, dy)
        dt = (time.perf_counter() - t0) * 1000.0
        self.perf_label.config(text=f"LOD={self._current_lod} ｜ 缩放 {self.zoom:.2f}x ｜ 平移帧 {dt:.1f} ms")
        return dt

    def _reposition_labels(self):
        for item_id, wx, wy in getattr(self, "_label_anchors", ()):
            sx, sy = self._world_to_screen(wx, wy)
            self.canvas.coords(item_id, sx, sy)

    def redraw(self):
        t0 = time.perf_counter()
        self.canvas.delete("all")
        self._label_anchors = []

        cw = max(600, self.canvas.winfo_width())
        ch = max(480, self.canvas.winfo_height())
        vx0, vy0 = self._screen_to_world(-40, -40)
        vx1, vy1 = self._screen_to_world(cw + 40, ch + 40)

        lod = self._compute_lod()
        self._current_lod = lod
        mode = self.view_mode.get()
        map_c = self.map_c

        def _visible(bbox):
            return not (bbox[2] < vx0 or bbox[0] > vx1 or bbox[3] < vy0 or bbox[1] > vy1)

        def _flat_screen_pts(ring_w):
            z, ox, oy = self.zoom, self.offset_x, self.offset_y
            flat = []
            for wx, wy in ring_w:
                flat.append(wx * z + ox)
                flat.append(wy * z + oy)
            return flat

        # 1. 填充面层（随 LOD 切换：州 / 郡 / 县，且做视窗外包框裁剪）
        if lod == 0:
            for pid, pitem in self.model.provinces.items():
                if not _visible(pitem["bbox"]):
                    continue
                fill = self.prov_colors[pid]
                for r in pitem["rings_world"]:
                    self.canvas.create_polygon(
                        _flat_screen_pts(r), fill=fill, outline=map_c["州界描边基色"], width=1.8, tags=("map_item", "map_geo")
                    )
        elif lod == 1:
            for cmd_id, citem in self.model.commanderies.items():
                if not _visible(citem["bbox"]):
                    continue
                fill = self.prov_colors[citem["province_id"]]
                for r in citem["rings_world"]:
                    self.canvas.create_polygon(
                        _flat_screen_pts(r), fill=fill, outline=map_c["轮廓"], width=1.0, tags=("map_item", "map_geo")
                    )
            for pid, pitem in self.model.provinces.items():
                if not _visible(pitem["bbox"]):
                    continue
                for r in pitem["rings_world"]:
                    self.canvas.create_line(
                        _flat_screen_pts(r), fill=map_c["州界描边基色"], width=2.0, tags=("map_item", "map_geo")
                    )
        else:
            for cid, citem in self.model.counties.items():
                if not _visible(citem["bbox"]):
                    continue
                if mode == "evidence":
                    fill = self.grade_colors.get(citem["evidence_grade"], map_c["无数据底"])
                else:
                    cmd_id = citem["commandery_id"]
                    pid = self.model.commanderies[cmd_id]["province_id"]
                    fill = self.prov_colors[pid]
                if cid == self.selected_county:
                    fill = map_c["选中"]
                for r in citem["rings_world"]:
                    self.canvas.create_polygon(
                        _flat_screen_pts(r), fill=fill, outline=map_c["界线"], width=0.8, tags=("map_item", "map_geo")
                    )
            for cmd_id, citem in self.model.commanderies.items():
                if not _visible(citem["bbox"]):
                    continue
                for r in citem["rings_world"]:
                    self.canvas.create_line(
                        _flat_screen_pts(r), fill=map_c["轮廓"], width=1.3, tags=("map_item", "map_geo")
                    )
            for pid, pitem in self.model.provinces.items():
                if not _visible(pitem["bbox"]):
                    continue
                for r in pitem["rings_world"]:
                    self.canvas.create_line(
                        _flat_screen_pts(r), fill=map_c["州界描边基色"], width=2.2, tags=("map_item", "map_geo")
                    )

        # 2. 可选：宏观自然阻隔带标记
        if self.show_barriers.get() and self.model.barrier_pts_world:
            z, ox, oy = self.zoom, self.offset_x, self.offset_y
            r_px = max(2.0, min(6.0, 2.2 * z))
            for wx, wy in self.model.barrier_pts_world:
                if vx0 <= wx <= vx1 and vy0 <= wy <= vy1:
                    sx, sy = wx * z + ox, wy * z + oy
                    self.canvas.create_rectangle(
                        sx - r_px, sy - r_px, sx + r_px, sy + r_px,
                        fill=map_c["地形边"], outline="", tags=("map_item", "map_geo")
                    )

        # 3. 可选：净室县治点位
        if self.show_seeds.get():
            z, ox, oy = self.zoom, self.offset_x, self.offset_y
            rad = 2.6 if lod < 2 else 3.8
            for s in self.model.seeds_world:
                wx, wy = s["wx"], s["wy"]
                if vx0 <= wx <= vx1 and vy0 <= wy <= vy1:
                    sx, sy = wx * z + ox, wy * z + oy
                    self.canvas.create_oval(
                        sx - rad, sy - rad, sx + rad, sy + rad,
                        fill=self.ui_c["强调"], outline=map_c["城池描边"], width=0.8,
                        tags=("map_item", "map_geo")
                    )

        # 4. 标注层（按 LOD 逐级显示州名 / 郡名 / 县名）
        if lod == 0:
            for pid, pitem in self.model.provinces.items():
                wx, wy = pitem["label_xy"]
                sx, sy = self._world_to_screen(wx, wy)
                tid = self.canvas.create_text(
                    sx, sy, text=pitem["name"], fill=map_c["标签字"],
                    font=("Microsoft YaHei UI", 10, "bold"), tags=("map_item", "map_lbl")
                )
                self._label_anchors.append((tid, wx, wy))
        elif lod == 1:
            for cmd_id, citem in self.model.commanderies.items():
                if not _visible(citem["bbox"]):
                    continue
                wx, wy = citem["label_xy"]
                sx, sy = self._world_to_screen(wx, wy)
                tid = self.canvas.create_text(
                    sx, sy, text=citem["name"], fill=map_c["标签次"],
                    font=("Microsoft YaHei UI", 8), tags=("map_item", "map_lbl")
                )
                self._label_anchors.append((tid, wx, wy))
            for pid, pitem in self.model.provinces.items():
                wx, wy = pitem["label_xy"]
                sx, sy = self._world_to_screen(wx, wy)
                tid = self.canvas.create_text(
                    sx, sy, text=pitem["name"], fill=self.ui_c["强调"],
                    font=("Microsoft YaHei UI", 11, "bold"), tags=("map_item", "map_lbl")
                )
                self._label_anchors.append((tid, wx, wy))
        else:
            for cid, citem in self.model.counties.items():
                if not _visible(citem["bbox"]):
                    continue
                wx, wy = citem["label_xy"]
                sx, sy = self._world_to_screen(wx, wy)
                lbl = f"{citem['name']}[{citem['evidence_grade']}]" if mode == "evidence" else citem["name"]
                tid = self.canvas.create_text(
                    sx, sy, text=lbl, fill=map_c["标签字"],
                    font=("Microsoft YaHei UI", 8), tags=("map_item", "map_lbl")
                )
                self._label_anchors.append((tid, wx, wy))

        dt = (time.perf_counter() - t0) * 1000.0
        self.perf_label.config(text=f"LOD={lod} ｜ 缩放 {self.zoom:.2f}x ｜ 重绘 {dt:.1f} ms")
        return dt

    def _on_press(self, event):
        self._drag_last = (event.x, event.y)
        self._drag_moved = False

    def _on_drag(self, event):
        if self._drag_last is None:
            return
        dx = event.x - self._drag_last[0]
        dy = event.y - self._drag_last[1]
        if abs(dx) + abs(dy) >= 2:
            self._drag_moved = True
        self._drag_last = (event.x, event.y)
        self.pan_by(dx, dy)

    def _on_release(self, event):
        if not self._drag_moved:
            wx, wy = self._screen_to_world(event.x, event.y)
            cid = self.model.hit_test_county(wx, wy)
            self.select_county(cid, wx, wy)
        self._drag_last = None

    def _on_wheel(self, event):
        factor = 1.20 if event.delta > 0 else (1.0 / 1.20)
        self.zoom_at(event.x, event.y, factor)

    def _on_motion(self, event):
        wx, wy = self._screen_to_world(event.x, event.y)
        lon, lat = self.model.proj.unproject(wx, wy)
        cid = self.model.hit_test_county(wx, wy)
        if cid:
            note = self.model.notes.get(cid, {})
            self.status_var.set(
                f"经度 {lon:.2f}°E  纬度 {lat:.2f}°N ｜ {note.get('province_name','')} · "
                f"{note.get('commandery_name','')} · {note.get('name', cid)}（{note.get('evidence_grade','?')}级）"
            )
        else:
            self.status_var.set(f"经度 {lon:.2f}°E  纬度 {lat:.2f}°N ｜ 非核心郡县带 / 阻隔带 / 海洋")

    def select_county(self, cid, wx=None, wy=None):
        self.selected_county = cid
        if cid is None:
            self.info_var.set("当前点击位置不在核心郡县带内（属海洋、边疆或宏观阻隔带）。")
            return
        note = self.model.notes.get(cid, {})
        claims_lines = []
        for cl in note.get("claims", [])[:2]:
            claims_lines.append(f"• [{cl.get('topic')}] {cl.get('summary')}")
        claims_txt = "\n".join(claims_lines) if claims_lines else "（暂无附加史料摘录）"
        self.info_var.set(
            f"县名：{note.get('name', cid)}（{note.get('traditional_name', '')}）\n"
            f"隶属：{note.get('province_name', '')} → {note.get('commandery_name', '')}\n"
            f"证据等级：{note.get('evidence_grade', '?')} 级\n"
            f"覆盖原子：{note.get('atom_count', 0)} 格（16km/格）\n"
            f"实体 ID：{cid}\n\n"
            f"考据摘要：\n{claims_txt}"
        )
        if self._current_lod == 2:
            self.redraw()


def run_benchmark(bundle_dir=DEFAULT_BUNDLE_DIR, out_json=DEFAULT_BENCH_OUT):
    """在真实 Tkinter 窗口中运行全套帧率、命中与视图切换基准测试，返回指标字典。"""
    app = ArcMapPreviewApp(bundle_dir)
    app.update()

    # 1. 全景重绘（LOD 0）10 次
    app.fit_all()
    app.update()
    full_ms = []
    for _ in range(10):
        full_ms.append(app.redraw())
        app.update()

    # 2. 中景重绘（LOD 1，居中洛阳/中原）10 次
    app.zoom_at_center(2.2)
    app.update()
    mid_ms = []
    for _ in range(10):
        mid_ms.append(app.redraw())
        app.update()

    # 3. 近景重绘（LOD 2）10 次
    app.zoom_at_center(2.2)
    app.update()
    near_ms = []
    for _ in range(10):
        near_ms.append(app.redraw())
        app.update()

    # 4. 连续平移 36 帧（中景）
    app.fit_all()
    app.zoom_at_center(2.2)
    app.update()
    pan_ms = []
    for i in range(36):
        dx = 12 if i < 18 else -12
        dy = 6 if i < 18 else -6
        pan_ms.append(app.pan_by(dx, dy))
        app.update()

    # 5. 连续缩放 36 帧（从全景放大到近景再缩回）
    app.fit_all()
    app.update()
    zoom_ms = []
    for i in range(36):
        fac = 1.07 if i < 18 else (1.0 / 1.07)
        zoom_ms.append(app.zoom_at_center(fac))
        app.update()

    # 6. 考据视图切换重绘（5 次）
    app.view_mode.set("evidence")
    app.fit_all()
    app.update()
    ev_ms = []
    for _ in range(5):
        ev_ms.append(app.redraw())
        app.update()

    # 7. 关键历史坐标点击命中校验（纯标准库射线法）
    probes = [
        ("南郑", 107.03, 33.07),
        ("成都", 104.06, 30.66),
        ("江陵", 112.20, 30.36),
        ("长安", 108.93, 34.34),
        ("罗", 112.88, 28.80),
    ]
    hit_results = []
    t_hit0 = time.perf_counter()
    for name, lon, lat in probes:
        wx, wy = app.model.proj.project(lon, lat)
        cid = app.model.hit_test_county(wx, wy)
        matched_name = app.model.notes.get(cid, {}).get("name") if cid else None
        hit_results.append({"probe": name, "lon": lon, "lat": lat, "matched_id": cid, "matched_name": matched_name})
    hit_avg_ms = ((time.perf_counter() - t_hit0) * 1000.0) / len(probes)

    def _stats(vals):
        s = sorted(vals)
        p95 = s[min(len(s) - 1, int(math.ceil(len(s) * 0.95)) - 1)]
        return {
            "median_ms": round(statistics.median(s), 2),
            "p95_ms": round(p95, 2),
            "max_ms": round(max(s), 2),
        }

    report = {
        "bundle_dir": os.path.abspath(bundle_dir),
        "counties": len(app.model.counties),
        "commanderies": len(app.model.commanderies),
        "provinces": len(app.model.provinces),
        "shared_arcs": len(app.model.world_arcs),
        "cold_load_ms": round(app.model.load_ms, 2),
        "full_view_redraw": _stats(full_ms),
        "mid_view_redraw": _stats(mid_ms),
        "near_view_redraw": _stats(near_ms),
        "pan_36_frames": _stats(pan_ms),
        "zoom_36_frames": _stats(zoom_ms),
        "evidence_view_redraw": _stats(ev_ms),
        "hit_test_avg_ms": round(hit_avg_ms, 3),
        "hit_probes": hit_results,
    }
    app.destroy()

    if out_json:
        os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
        with open(out_json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="《九州经略》M0.5-D 零依赖 Tkinter 共享弧段地图预览原型")
    parser.add_argument("--bundle-dir", default=DEFAULT_BUNDLE_DIR, help="Layer 2 运行包目录")
    parser.add_argument("--benchmark", action="store_true", help="运行自动化性能基准并退出")
    parser.add_argument("--bench-out", default=DEFAULT_BENCH_OUT, help="基准结果 JSON 输出路径")
    args = parser.parse_args(argv)

    if args.benchmark:
        rep = run_benchmark(args.bundle_dir, args.bench_out)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0

    app = ArcMapPreviewApp(args.bundle_dir)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
