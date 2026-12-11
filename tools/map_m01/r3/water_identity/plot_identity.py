"""Create offline, local-only visual evidence for the identity review."""
from html import escape
import os
from pathlib import Path
from urllib.parse import quote

import matplotlib
from plot_h49 import OFFICIAL, R1, SHARED, CONTEXT, map_axes, polygons, lines
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from shapely.geometry import box

from build_basemap import parts
from h49_water import TARGETS, official_match


def geographic(ax, bounds, title):
    map_axes(ax,bounds,title,10 if bounds[2]-bounds[0]<.6 else 25)
    ax.xaxis.set_major_formatter(lambda v,_: f"{v:.2f}°E")
    ax.yaxis.set_major_formatter(lambda v,_: f"{v:.2f}°N")


def header(fig, title, subtitle):
    fig.text(.055,.975,title,va="top",fontsize=19,fontweight="bold",color="#17314a")
    fig.text(.055,.934,subtitle,va="top",fontsize=10,color="#405268")


def lake_atlas(work,lakes,refs,rows,partial_system,islands_by_lake):
    fig, axes = plt.subplots(2,2,figsize=(13,11),facecolor="white")
    fig.subplots_adjust(left=.09,right=.96,top=.88,bottom=.10,hspace=.36,wspace=.25)
    header(fig,"洞庭湖周边｜Natural Earth 原始湖面逐对象核对",
           "蓝色为比对的官方水面，紫色为两者交集，灰纹为与 NE 重叠的官方河湖岛；各图独立标尺")
    examples = ((650,"同名记录，主要落在南、西湖区",partial_system,(111.8,28.61,113.22,29.58)),
                (644,"无名记录，东洞庭湖水域",("洞庭湖",),(112.63,28.9,113.22,29.59)),
                (725,"无名记录，大通湖",("大通湖",),(112.35,29.04,112.64,29.32)),
                (584,"同名洪湖，区域对照",("洪湖",),(113.16,29.69,113.54,30.02)))
    for ax,(oid,label,names,bounds) in zip(axes.flat,examples):
        geographic(ax,bounds,f"OID {oid} · {label}")
        source=lakes[oid]
        polygons(ax,source,R1,R1,.72)
        for name in names:
            g=refs[name]
            polygons(ax,g.difference(source),OFFICIAL,OFFICIAL,.60,zorder=3)
            polygons(ax,g.intersection(source),SHARED,SHARED,.95,zorder=4)
        if oid == 650 and not islands_by_lake[oid].is_empty:
            polygons(ax,islands_by_lake[oid],"none","#677585",.85,zorder=5)
            ax.collections[-1].set_hatch("///")
        intersections = [f"{n} {rows[oid]['official_reference_checks'][n]['overlap_km2']:.1f}"
                         for n in names]
        label = ("相交 " + " / ".join(intersections[:3]) +
                 ("\n        " + " / ".join(intersections[3:]) if len(names)>3 else "") + " km²")
        ax.text(.03,.96,label,transform=ax.transAxes,va="top",fontsize=8,
                color="#17314a",bbox=dict(facecolor="white",edgecolor="none",alpha=.92),zorder=8)
    fig.legend(handles=[Patch(color=OFFICIAL,label="官方独有"),Patch(color=R1,label="NE 独有"),
                         Patch(color=SHARED,label="相交水面"),
                         Patch(facecolor="white",edgecolor="#677585",hatch="///",label="河湖岛")],
               loc="lower center",bbox_to_anchor=(.5,.025),ncol=4,frameon=False)
    fig.savefig(work/"lake-object-atlas.png",dpi=150)
    plt.close(fig)


def river_atlas(work, rivers, rows, official, window, names):
    colors = dict(zip(names,("#ac4c21","#8751a1","#437b9a","#227761","#17314a")))
    by_id = {"Q831884":"湘江","Q1063190":"沅江（沅水）","Q5413":"长江（下荆江一带）"}
    fig,axes = plt.subplots(1,2,figsize=(13,8),facecolor="white")
    fig.subplots_adjust(left=.10,right=.94,top=.85,bottom=.20,wspace=.25)
    header(fig,"洞庭湖周边｜五组河线的源数据覆盖",
           "实线为河线，右图虚线为 Natural Earth 沅江 Lake Centerline。右图灰线为窗口北缘汉水。")
    for ax,label in zip(axes,("H49 同名同码水系","Natural Earth v5.0.0 源记录")):
        geographic(ax,window,label)
    for name in names:
        _, ident, _ = TARGETS[name]
        for _,row,g in official:
            if official_match(row,name,"river",ident):
                lines(axes[0],g,colors[name],1.55)
    for oid, g in rivers.items():
        dbf = rows[oid]["dbf"]
        color = colors.get(by_id.get(dbf["wikidataid"]),CONTEXT)
        if dbf["featurecla"]=="Lake Centerline":
            for line in parts(g.intersection(box(*window)),"LineString"):
                axes[1].plot(*line.xy,color=color,linestyle="--",linewidth=1.7,zorder=4)
        else:
            lines(axes[1],g,color,1.55)
    fig.legend(handles=[Line2D([],[],color=c,label=n,lw=2) for n,c in colors.items()],
               loc="lower center",bbox_to_anchor=(.5,.063),ncol=3,frameon=False)
    fig.savefig(work/"river-source-atlas.png",dpi=150)
    plt.close(fig)


def atlas(work,out,lakes,refs,lake_rows,partial_system,islands_by_lake,
          rivers,river_rows,official,window,names):
    font=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"msyh.ttc"
    if font.is_file():
        font_manager.fontManager.addfont(font)
        matplotlib.rcParams["font.family"] = font_manager.FontProperties(fname=font).get_name()
    lake_atlas(work,lakes,refs,lake_rows,partial_system,islands_by_lake)
    river_atlas(work,rivers,river_rows,official,window,names)
    cards = []
    for file, caption in (("lake-object-atlas.png","四个原始湖面的身份和覆盖"),
                          ("river-source-atlas.png","五组河流与 Natural Earth 原始记录")):
        src = quote(os.path.relpath(work/file,out).replace(os.sep,"/"),safe="/.")
        cards.append(f'<figure><a href="{src}"><img src="{src}" alt="{escape(caption)}"></a>'
                     f'<figcaption>{escape(caption)} · 点击查看原图</figcaption></figure>')
    (out/"水系逐对象对照.html").write_text(
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>洞庭湖周边水系 · 本机对照</title>
<style>body{margin:0;color:#17314a;background:#eaf0f4;font:16px/1.6 system-ui,sans-serif}
main{max-width:1120px;margin:auto;padding:clamp(12px,4vw,40px)}
h1{margin:0}p{margin:.4em 0 1.4em;color:#405268}
figure{margin:0 0 20px;background:#fff;border:1px solid #cdd9e3;border-radius:8px;overflow:hidden}
img{width:100%;display:block}figcaption{padding:10px 20px;border-top:1px solid #dbe4ec}</style>
<main><h1>洞庭湖周边水系逐对象对照</h1><p>M0.1-R3 · 本机验收图件</p>"""
        +"\n".join(cards)+"</main></html>\n",encoding="utf-8")
