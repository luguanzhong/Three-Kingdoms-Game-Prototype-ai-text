"""Render local-only H49 diagnostic plots and their offline viewer."""
from html import escape
import math
import os
from pathlib import Path
from urllib.parse import quote

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as DrawingPath
from matplotlib.ticker import MaxNLocator
from pyproj import Geod
import shapely as s

from build_basemap import parts

OFFICIAL = "#247b9b"
R1 = "#ce6134"
SHARED = "#674582"
CONTEXT = "#64748b"
GEOD = Geod(ellps="WGS84")


def polygons(ax, geometry, face, edge, alpha=1, linestyle="solid", zorder=2):
    patches = []
    for polygon in parts(s.orient_polygons(geometry), "Polygon"):
        points, codes = [], []
        for ring in [polygon.exterior, *polygon.interiors]:
            coords = list(ring.coords)
            points.extend(coords)
            codes.extend([DrawingPath.MOVETO] + [DrawingPath.LINETO] * (len(coords) - 2)
                         + [DrawingPath.CLOSEPOLY])
        patches.append(PathPatch(DrawingPath(points, codes)))
    if patches:
        ax.add_collection(PatchCollection(patches, facecolor=face, edgecolor=edge,
                                          linewidth=.85, alpha=alpha,
                                          linestyle=linestyle, zorder=zorder))


def lines(ax, geometry, color, width=1.45, zorder=3):
    records = [list(line.coords) for line in parts(geometry, "LineString")]
    if records:
        ax.add_collection(LineCollection(records, colors=color, linewidths=width,
                                         zorder=zorder))


def map_axes(ax, bounds, title, bar_km):
    left, bottom, right, top = bounds
    ax.set(xlim=(left, right), ylim=(bottom, top), facecolor="#fbfcfc")
    ax.set_aspect(1 / math.cos(math.radians((bottom + top) / 2)))
    ax.set_title(title, loc="left", pad=12, fontsize=13, fontweight="bold", color="#17314a")
    ax.xaxis.set_major_locator(MaxNLocator(5))
    ax.yaxis.set_major_locator(MaxNLocator(6))
    ax.xaxis.set_major_formatter(lambda value, _: f"{value:.1f}°E")
    ax.yaxis.set_major_formatter(lambda value, _: f"{value:.1f}°N")
    ax.grid(color="#dbe2e8", linewidth=.6, linestyle=":", zorder=0)
    ax.tick_params(color="#a8b5bf", labelcolor="#405268", labelsize=8)
    for spine in ax.spines.values():
        spine.set_color("#b7c3ce")
    x, y = left + (right - left) * .05, bottom + (top - bottom) * .06
    x2 = GEOD.fwd(x, y, 90, 1000 * bar_km)[0]
    ax.plot([x, x2], [y, y], color="#17314a", linewidth=2.5, solid_capstyle="butt", zorder=10)
    ax.text((x + x2) / 2, y, f"{bar_km} km", ha="center", va="bottom", fontsize=8,
            zorder=10, bbox=dict(facecolor="#fbfcfc", alpha=.9, pad=1, edgecolor="none"))


def layout(name, subtitle, size, bottom):
    fig, axes = plt.subplots(1, 2, figsize=size, facecolor="white")
    fig.subplots_adjust(left=.103, right=.95, top=.82, bottom=bottom, wspace=.24)
    fig.text(.05, .95, name, fontsize=19, color="#17314a", fontweight="bold", va="top")
    fig.text(.05, .899, subtitle, fontsize=10, color="#405268", va="top")
    return fig, axes


def foot(fig, legend, source, columns):
    fig.legend(handles=legend, loc="lower center", bbox_to_anchor=(.5, .058), ncol=columns,
               frameon=False, handlelength=2.1, columnspacing=1.4, fontsize=9)
    fig.text(.052, .034, source, fontsize=8, color="#405268")


def lake_plot(work, visuals, match, context, bounds):
    _, official, r1 = visuals["洞庭湖"]
    row = match["洞庭湖"]
    subtitle = f"官方 HYDA FG03841L · R1 fine 同名湖面 · 共同水面 {row['intersection_km2']:.1f} km²"
    fig, (left, right) = layout("洞庭湖｜同名水面与覆盖差异", subtitle, (12, 7), .18)
    map_axes(left, bounds, "同名轮廓与双向最远样点", 20)
    map_axes(right, bounds, "共同水面及各自独有水面", 20)
    polygons(left, official, OFFICIAL, OFFICIAL, .45)
    polygons(left, r1, R1, R1, .42)
    for direction, color, shift in (("official_to_r1", OFFICIAL, .035),
                                     ("r1_to_official", R1, -.04)):
        row = match["洞庭湖"][direction]
        start, end = row["max_lonlat"], row["nearest_lonlat"]
        left.annotate("", xy=end, xytext=start, zorder=7,
                      arrowprops={"arrowstyle": "->", "color": color, "lw": 1.7})
        left.scatter(*start, s=20, facecolor="white", edgecolor=color, zorder=8)
        left.text((start[0] + end[0]) / 2, (start[1] + end[1]) / 2 + shift,
                  f"{row['max_m'] / 1000:.1f} km", color=color, fontsize=9,
                  ha="center", zorder=9, bbox=dict(facecolor="white", alpha=.8, edgecolor="none"))
    polygons(right, official.difference(r1), OFFICIAL, OFFICIAL, .72)
    polygons(right, r1.difference(official), R1, R1, .72)
    polygons(right, official.intersection(r1), SHARED, SHARED, .95, zorder=5)
    for _, geom in context:
        polygons(right, geom, "none", CONTEXT, .95, "dashed", zorder=6)
    legend = [Patch(color=OFFICIAL, label="官方 / 官方面积独有"),
              Patch(color=R1, label="R1 同名 / R1 面积独有"),
              Patch(color=SHARED, label="同名水面交集"),
              Line2D([], [], color=CONTEXT, linestyle="--", label="NE 无名湖面，仅作参照")]
    foot(fig, legend, "本机对照  ·  官方 2021 版，汇总现势性 2019 年  ·  Natural Earth 1:10m v5.0.0", 4)
    fig.savefig(work / "dongting-shoreline.png", dpi=160)
    plt.close(fig)


def network_plot(work, visuals, bounds):
    fig, axes = layout("洞庭湖周边｜湖面与命名水系",
                       "同一视窗与比例尺 · 线为中心线类要素 · 水面和河流线分开绘制",
                       (12, 8), .19)
    map_axes(axes[0], bounds, "H49 官方水系", 30)
    map_axes(axes[1], bounds, "R1 fine 可确认名称的水系", 30)
    colors = {"湘江": "#96542a", "沅江（沅水）": "#7960a6",
              "长江（下荆江一带）": "#168469"}
    for name, (kind, reference, candidate) in visuals.items():
        for ax, geometry in zip(axes, (reference, candidate)):
            if kind == "lake":
                polygons(ax, geometry, OFFICIAL, OFFICIAL, .45)
            else:
                lines(ax, geometry, colors.get(name, CONTEXT), 1.45 if name in colors else .95,
                      zorder=4 if name in colors else 3)
    legend = [Line2D([], [], color=color, lw=2, label=name) for name, color in colors.items()]
    legend += [Line2D([], [], color=CONTEXT, lw=1.4, label="仅官方可确认的 7 条河流"),
               Patch(color=OFFICIAL, label="洞庭湖与洪湖")]
    foot(fig, legend, "本机对照  ·  河段止于裁切窗口时，端部距离可受窗口影响  ·  洪湖用于区域交叉核查", 3)
    fig.savefig(work / "dongting-network.png", dpi=160)
    plt.close(fig)


def plot(work, out, visuals, matches, context, study_bounds, lake_bounds):
    font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "msyh.ttc"
    if font.is_file():
        font_manager.fontManager.addfont(font)
        matplotlib.rcParams["font.family"] = font_manager.FontProperties(fname=font).get_name()
    lake_plot(work, visuals, matches, context, lake_bounds)
    network_plot(work, visuals, study_bounds)
    figures = []
    for name, caption in (
        ("dongting-shoreline.png", "洞庭湖同名轮廓与各自独有水面"),
        ("dongting-network.png", "洞庭湖周边命名水系及其覆盖差异"),
    ):
        source = quote(os.path.relpath(work / name, out).replace(os.sep, "/"), safe="/.")
        figures.append(f'<figure><a href="{source}"><img src="{source}" alt="{escape(caption)}"></a>'
                       f'<figcaption>{escape(caption)} · 点击查看原图</figcaption></figure>')
    report = (' · <a href="H49-supplement.md">查看量测说明</a>'
              if (out / "H49-supplement.md").is_file() else "")
    page = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>洞庭湖与周边水系 · H49 本机对照</title>
<style>
body{margin:0;background:#eff4f7;color:#17314a;font:16px/1.6 system-ui,sans-serif}
main{max-width:1120px;margin:auto;padding:clamp(16px,4vw,44px)}
h1{margin:0;font-size:clamp(26px,4vw,40px)}p{margin:0 0 22px;color:#405268}
figure{margin:0 0 18px;background:white;border-radius:10px;border:1px solid #dbe2e8;overflow:hidden}
img{display:block;width:100%;height:auto}figcaption{padding:12px 20px;color:#405268;border-top:1px solid #e6ebef}
a{color:#166787}
</style>
<main><h1>洞庭湖与周边水系</h1>
<p>M0.1-R3 · H49 本机对照""" + report + "</p>\n" + "\n".join(figures) + "\n</main></html>\n"
    (out / "preview.html").write_text(page, encoding="utf-8")
