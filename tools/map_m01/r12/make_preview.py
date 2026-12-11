"""Generate equal-window local review panels and an offline preview entry point."""
import argparse
import html
import json
from pathlib import Path
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.patches import PathPatch
from matplotlib.path import Path as PlotPath
import shapely as s
from shapely.geometry import LineString, Point, Polygon, box, shape
from shapely.ops import transform

from build_basemap import REGIONS, WINDOW, parts, projectors
from official_calibration import EXTRA, frame_for

VIEWS={
    "overview":("研究窗全景",WINDOW),
    "Bohai-all":("渤海与山东",EXTRA["Bohai-all"]),
    "Liaodong":("辽东",REGIONS["Liaodong"]),
    "Yangtze-Hangzhou":("长江口与杭州湾",EXTRA["Yangtze-Hangzhou"]),
    "Pearl-estuary":("珠江口",REGIONS["Pearl-estuary"]),
    "hole":("旧 medium 小孔", (106.87,20.94,106.96,21.01)),
}

def layers_old(data):
    base=data["底图"]
    return {
        "land":s.GeometryCollection([s.make_valid(Polygon(r)) for r in [base["中国轮廓"],*base["岛屿"].values()]]),
        "coast":s.GeometryCollection([LineString(r) for r in base["海岸线"]]),
        "rivers":s.GeometryCollection([LineString(x["点"]) for x in data["水系"] if x["类型"]=="河流"]),
        "lakes":s.GeometryCollection([Polygon(x["点"]) for x in data["水系"] if x["类型"]=="湖泊"]),
    }

def render(args):
    old=layers_old(json.loads(args.old.read_text(encoding="utf-8")))
    B=json.loads(args.initial.read_text(encoding="utf-8"))
    C=json.loads(args.candidate.read_text(encoding="utf-8"))
    topo=json.loads(args.topology.read_text(encoding="utf-8"))
    stats=json.loads(args.calibration.read_text(encoding="utf-8"))
    ref=json.loads(args.reference.read_text(encoding="utf-8"))
    office=json.loads(args.inventory.read_text(encoding="utf-8"))
    d_layers={k:s.GeometryCollection([shape(v["geometry"]) for v in ref.get(k,[])])
              for k in ("coast","marine_area","river_surface")}
    for name in ("长江","黄河","鄱阳湖","洞庭湖"):
        key=("river:" if name in ("长江","黄河") else "lake:")+name
        d_layers[key]=s.GeometryCollection([shape(v["geometry"]) for v in ref.get(key,[])])
    footprint=s.union_all([frame_for(t) for t in office["sheets"]])
    for i,row in enumerate(topo["before"]["fine_without_positive_area_match"]):
        x,y=row["lonlat"]; delta=.035
        VIEWS[f"missing-{i+1}"]=(f"旧 overview 缺失组件 {i+1}",(x-delta,y-delta,x+delta,y+delta))
    forward,_=projectors()
    colors={"land":"#dedcc1","coast":"#254956","rivers":"#5393b9","lakes":"#7faec7","marine_area":"#abcddc",
            "river_surface":"#4f9dc2"}
    args.restricted.mkdir(parents=True,exist_ok=True)
    args.out.mkdir(parents=True,exist_ok=True)
    pages={}
    for key,(title,bounds) in VIEWS.items():
        clip=box(*bounds)
        level="overview" if key=="overview" or key.startswith("missing") else ("medium" if key=="hole" else "medium")
        in_old={k:shape(g) for k,g in B["levels"][level].items()}
        corrected={k:shape(g) for k,g in C["levels"][level].items()}
        gx0,gy0,gx1,gy1=transform(forward,clip.segmentize(.02)).bounds
        for mode in ("all","coast","water"):
            selectors={
                "all":None,"coast":{"coast"},"water":{"rivers","lakes","river_surface","river:长江","river:黄河","lake:鄱阳湖","lake:洞庭湖"}
            }[mode]
            fig,axes=plt.subplots(2,2,figsize=(13,9),layout="constrained")
            for ax,source,layers in zip(axes.flat,
                    ("A  Game baseline / Natural Earth","B  Initial M0.1 / GSHHG 2.3.7",
                     "C  Corrected R1 / GSHHG 2.3.7","D  NGCC reference / 2021, 2019 vintage"),
                    (old,in_old,corrected,d_layers)):
                ax.set_xlim(gx0,gx1); ax.set_ylim(gy0,gy1); ax.set_aspect("equal")
                ax.set_xticks([]); ax.set_yticks([]); ax.set_title(source)
                ax.set_facecolor("#edf4f7" if not source.startswith("D") else "#f1efe9")
                if source.startswith("D"):
                    inside=transform(forward,footprint.intersection(clip)).boundary
                    for line in parts(inside,"LineString"):
                        ax.plot(*line.xy,color="#b58656",linestyle="--",linewidth=.8)
                    if not footprint.intersects(clip) or not any(v.intersects(clip) for v in layers.values()):
                        ax.text(.5,.5,"No reference features in view",transform=ax.transAxes,ha="center")
                for layer,g in layers.items():
                    if selectors is not None and layer not in selectors:
                        continue
                    if g.is_empty:
                        continue
                    # Clip multipart collections part-by-part to tolerate unrelated malformed input.
                    near=[(v if v.is_valid else s.make_valid(v)).intersection(clip) for kind in ("Polygon","LineString") for v in parts(g,kind)
                          if box(*v.bounds).intersects(clip)]
                    projected=[transform(forward,v) for v in near if not v.is_empty]
                    k=layer.split(":")[0]
                    ink=colors.get(k,colors["rivers"])
                    patches=[]
                    lines=[]
                    for item in projected:
                        for p in parts(item,"Polygon"):
                            p=s.orient_polygons(p)
                            vertices=[]; codes=[]
                            for ring in (p.exterior,*p.interiors):
                                xy=list(ring.coords)
                                vertices.extend(xy)
                                codes.extend([PlotPath.MOVETO]+[PlotPath.LINETO]*(len(xy)-2)+[PlotPath.CLOSEPOLY])
                            patches.append(PathPatch(PlotPath(vertices,codes)))
                        lines.extend(list(v.coords) for v in parts(item,"LineString"))
                    if patches: ax.add_collection(PatchCollection(patches,facecolor=ink,edgecolor="none"))
                    if lines: ax.add_collection(LineCollection(lines,colors=ink,linewidths=.6))
                if mode=="all" and source.startswith(("C","D")):
                    stat=stats["coast"].get(key,{}).get("variants",{}).get("C_R1_medium",{}).get(
                        "map_to_official" if source.startswith("C") else "official_to_map")
                    if stat:
                        x,y=forward(*stat["max_lonlat"])
                        ax.scatter(x,y,marker="x",color="#a12932",s=23)
                        ax.annotate(f'{stat["max_m"]/1000:.1f} km',(x,y),xytext=(4,5),
                                    textcoords="offset points",fontsize=7)
                if key=="hole" or key.startswith("missing"):
                    ax.scatter(*forward((bounds[0]+bounds[2])/2,(bounds[1]+bounds[3])/2),
                               facecolors="none",edgecolors="#a12932",s=65,linewidths=.7)
                dist=10**int(__import__('math').floor(__import__('math').log10((gx1-gx0)/4)))
                x=gx0+(gx1-gx0)*.06; y=gy0+(gy1-gy0)*.07
                ax.plot([x,x+dist],[y,y],color="#294757",lw=1.5)
                ax.text(x,y+(gy1-gy0)*.02,f"{dist/1000:g} km grid",fontsize=6)
            fig.suptitle(f"{key} / {mode} | 2026-11-30 | equal spherical LCC 105E | {level} | local review only")
            output=args.restricted/f"{key}-{mode}.png"
            fig.savefig(output,dpi=135)
            plt.close(fig)
            pages[f"{key}/{mode}"]=os.path.relpath(output,args.out).replace(os.sep,"/")
    meta=json.dumps(pages,ensure_ascii=False)
    options="".join(f'<option value="{k}">{html.escape(t)}</option>' for k,(t,_) in VIEWS.items())
    page=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>M0.1-R1/R2 底板对照</title>
<style>body{{margin:24px auto;max-width:1240px;padding:0 18px;background:#f3f7f8;color:#13333e;font:16px system-ui}}select{{font:inherit;padding:.45rem;margin-right:1rem}}img{{width:100%;height:auto;margin-top:1rem;background:white}}a{{color:#146188}}</style>
<h1>M0.1-R1/R2 自然地理对照</h1><p>A 正式底板 · B 初始候选 · C R1 候选 · D 官方参考。D 的虚线为已取得图幅框。红叉为量测极值或旧拓扑问题位置。仅限本机受控环境查看。</p>
<label>区域 <select id="region">{options}</select></label><label>图层 <select id="mode"><option value="all">综合</option><option value="coast">仅海岸</option><option value="water">仅水系</option></select></label>
<p id="detail"></p><img id="map" alt="四组数据等范围对照">
<script>const paths={meta};const region=document.querySelector('#region'),mode=document.querySelector('#mode'),map=document.querySelector('#map');function draw(){{const p=paths[region.value+'/'+mode.value];map.src=p;document.querySelector('#detail').textContent=region.selectedOptions[0].textContent+' · '+mode.selectedOptions[0].textContent;}}region.onchange=mode.onchange=draw;draw();</script>'''
    (args.out/"preview.html").write_text(page,encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("old","initial","candidate","topology","reference","calibration","inventory","restricted","out"):
        p.add_argument("--"+n,type=Path,required=True)
    render(p.parse_args())



