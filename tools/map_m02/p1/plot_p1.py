"""Render a controlled four-source comparison at one fixed extent."""
import argparse
import os
from pathlib import Path

from plot_h49 import map_axes, polygons, lines
import matplotlib
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import shapely as s
from shapely.geometry import box

from h49_water import natural_earth
from network import COMPARE
from quality_overlay import layer

WATER="#3a9fb6"
RIVER="#235e78"
REFERENCE="#a76131"
BBOX=box(*COMPARE)


def raw_ne(raw):
    data={}
    for file,kind in (("rivers.zip","line"),("lakes.zip","water")):
        data[kind]=[g.intersection(BBOX) for _,_,g in natural_earth(raw/file)]
    return data


def paint(ax,bounds,title,water,river,ink,misc=()):
    map_axes(ax,bounds,title,25)
    for g in water:
        polygons(ax,g,WATER,WATER,.67)
    for g in misc:
        lines(ax,g,ink,.55)
    for g in river:
        lines(ax,g,ink,1.45)


def geometries(path, name, columns):
    return [g.intersection(BBOX) for g,_ in layer(path,name,columns) if g.intersects(BBOX)]


def main(out,private,ne):
    font=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"msyh.ttc"
    if font.is_file():
        font_manager.fontManager.addfont(font)
        matplotlib.rcParams["font.family"]=font_manager.FontProperties(fname=font).get_name()
    fig,axs=plt.subplots(2,2,figsize=(12,11),facecolor="white")
    fig.subplots_adjust(left=.12,right=.94,top=.86,bottom=.115,hspace=.34,wspace=.34)
    fig.text(.055,.953,"洞庭湖与荆楚四水｜P1 区域对照",fontweight="bold",fontsize=21,color="#17314a")
    fig.text(.055,.918,"同一窗口和标尺 · H49 比对只保存在本机 · 现代水系 · 湖面与河线分开绘制",
             fontsize=10,color="#456577")
    raw=raw_ne(ne)
    paint(axs[0,0],COMPARE,"Natural Earth 原始水系",raw["water"],raw["line"],REFERENCE)
    r1=out/"NE-R1-独立对照.gpkg"
    paint(axs[0,1],COMPARE,"R1 fine 水系",geometries(r1,"r1_lakes",["geo_id"]),
          geometries(r1,"r1_rivers",["geo_id"]),REFERENCE)
    p1=out/"荆楚-P1-候选水系.gpkg"
    water=geometries(p1,"lake_surfaces",["surface_id"])+geometries(p1,"river_water_surfaces",["surface_id"])
    extras=[g.intersection(BBOX) for g,a in layer(p1,"unclassified_water",["area_km2"])
            if g.intersects(BBOX) and a["area_km2"]>=1]
    named=geometries(p1,"candidate_rivers",["river_id"])
    tributaries=[g.intersection(BBOX) for g,a in layer(p1,"river_reaches",["mean_discharge","candidate_river_id"])
                 if a["mean_discharge"]>=15 and not a["candidate_river_id"] and g.intersects(BBOX)]
    paint(axs[1,0],COMPARE,"P1 · FAO 河网和 ESA 常年水体",water+extras,named,RIVER,tributaries)
    h49=private/"H49-受控对照.gpkg"
    paint(axs[1,1],COMPARE,"H49 · 具名水系受控参考",
          geometries(h49,"h49_named_lakes",["geo_id"]),geometries(h49,"h49_named_rivers",["geo_id"]),RIVER)
    fig.legend(handles=[Patch(color=WATER,label="观测或原始湖泊/河流水面"),
                        Line2D([],[],color=REFERENCE,label="NE / R1 河线"),
                        Line2D([],[],color=RIVER,label="P1 / 官方河线")],
               ncol=3,frameon=False,loc="lower center",bbox_to_anchor=(.5,.055),fontsize=10)
    fig.text(.055,.032,"图中 P1 筛掉过小的未命名水面，候选 GeoPackage 保留全部 1,684 个提取面。H49 面板只画编码匹配对象。",
             fontsize=8,color="#456577")
    fig.savefig(private/"P1-四源同视角对照.png",dpi=155)
    plt.close(fig)
    print("Four-source comparison rendered; H49 remains in the local restricted path.",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("out","private","ne"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    main(a.out,a.private,a.ne)
