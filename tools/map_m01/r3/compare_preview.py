"""Make A/B/C static panels under the same viewport and LCC."""
import argparse
import html
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.path import Path as PlotPath
from matplotlib.patches import PathPatch
import shapely as s
from shapely.geometry import LineString, Polygon, box, shape
from shapely.ops import transform

from build_basemap import parts
from tile_view import Camera, TileStore, LAYER_ORDER, palette
from render_projection import forward


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def old_layers(data):
    base=data["底图"]
    return {
        "land":s.GeometryCollection([s.make_valid(Polygon(r)) for r in
                     [base["中国轮廓"],*base["岛屿"].values()]]),
        "coast":s.GeometryCollection([LineString(r) for r in base["海岸线"]]),
        "rivers":s.GeometryCollection([LineString(x["点"]) for x in data["水系"] if x["类型"]=="河流"]),
        "lakes":s.GeometryCollection([s.make_valid(Polygon(x["点"])) for x in data["水系"] if x["类型"]=="湖泊"]),
    }


def polygon_patch(p):
    p=s.orient_polygons(p)
    xy=[]
    codes=[]
    for ring in (p.exterior,*p.interiors):
        points=list(ring.coords)
        xy.extend(points)
        codes.extend([PlotPath.MOVETO]+[PlotPath.LINETO]*(len(points)-2)+[PlotPath.CLOSEPOLY])
    return PathPatch(PlotPath(xy,codes))


def project_features(data,clip,layers):
    result={}
    for key,geog in data.items():
        if key not in layers:
            continue
        kind="Polygon" if key in ("land","lakes") else "LineString"
        geometries=[]
        for g in parts(geog,kind):
            metric=transform(forward,g)
            if not box(*metric.bounds).intersects(clip):
                continue
            if not metric.is_valid: metric=s.make_valid(metric)
            geometries.extend(parts(metric.intersection(clip),kind))
        result[key]=geometries
    return result


def render(a):
    old=old_layers(load(a.old))
    r1=load(a.r1)["levels"]
    colors=palette(a.theme)
    store=TileStore(a.tiles)
    a.out.mkdir(parents=True,exist_ok=True)
    cases={
        "overview":("全景",(108,36),7500),
        "bohai":("渤海与山东",(120.1,38.2),790),
        "liaodong":("辽东",(122.05,39.38),420),
        "yangtze":("长江口与杭州湾",(121.6,30.95),360),
        "pearl":("珠江口",(113.65,22.35),280),
        "zhoushan":("舟山岛群",(122.15,30.06),220),
    }
    gallery={}
    for name,(label,point,scale) in cases.items():
        view=Camera(*forward(*point),scale)
        level,keys=store.visible(view)
        cut=box(*view.bounds)
        candidate={}
        for key in keys:
            for kind,values in store.get(key).items():
                cls=Polygon if kind in ("land","lakes") else LineString
                candidate.setdefault(kind,[]).extend(cls(list(zip(xy[::2],xy[1::2])))
                    for _,xy,_ in values)
        original=project_features(old,cut,LAYER_ORDER)
        revision=project_features({k:shape(g) for k,g in r1[level].items()},cut,LAYER_ORDER)
        for display,chosen in (("all",LAYER_ORDER),("coast",("coast",)),("water",("lakes","rivers"))):
            fig,axes=plt.subplots(1,3,figsize=(15,4.35),layout="constrained")
            for ax,source,geoms in zip(axes,("A  Legacy","B  R1","C  R3 tiles"),(original,revision,candidate)):
                x0,y0,x1,y1=view.bounds
                ax.set(xlim=(x0,x1),ylim=(y0,y1),aspect="equal")
                ax.set_title(source)
                ax.set_xticks([]);ax.set_yticks([])
                ax.set_facecolor(colors["background"])
                for kind in chosen:
                    objects=geoms.get(kind,())
                    if kind in ("land","lakes"):
                        ax.add_collection(PatchCollection([polygon_patch(g) for g in objects],
                                                          facecolor=colors[kind],edgecolor="none",
                                                          antialiased=False))
                    else:
                        ax.add_collection(LineCollection([g.coords for g in objects],colors=colors[kind],linewidths=.58))
                d=10**int(__import__("math").floor(__import__("math").log10((x1-x0)/4)))
                x=x0+(x1-x0)*.06; y=y0+(y1-y0)*.06
                ax.plot([x,x+d],[y,y],color=colors["coast"],lw=1.5)
                ax.text(x,y+(y1-y0)*.02,f"{d/1000:g} km grid",fontsize=7)
            fig.suptitle(f"{name} / {display} | 2026-11-30 | LCC 105E | {level} | equal view")
            filename=f"{name}-{display}.png"
            fig.savefig(a.out/filename,dpi=120)
            plt.close(fig)
            gallery[f"{name}/{display}"]=filename
        print(f"{name} {len(keys)} visible tiles at {level}",flush=True)
    options="".join(f'<option value="{k}">{html.escape(v[0])}</option>' for k,v in cases.items())
    images=json.dumps(gallery,ensure_ascii=False)
    page=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>M0.1-R3 自然地理底板对比</title><style>body{{margin:25px auto;max-width:1300px;padding:0 18px;font:16px system-ui;color:#254655;background:#f2f6f8}}img{{width:100%;height:auto;background:white;margin-top:16px}}select{{font:inherit;padding:.4rem;margin:0 10px}}</style>
<h1>M0.1-R3 同视角对比</h1><p>A 为正式旧底板，B 为 R1，C 为独立分块渲染。图幅裁剪线不作为海岸描边。</p>
<label>区域<select id="region">{options}</select></label><label>图层<select id="mode"><option value="all">综合</option><option value="coast">海岸</option><option value="water">河湖</option></select></label>
<img id="map" alt="A/B/C 三组等范围对比"><script>const images={images};const r=document.querySelector('#region'),m=document.querySelector('#mode'),img=document.querySelector('#map');function draw(){{img.src=images[r.value+'/'+m.value];}}r.onchange=m.onchange=draw;draw();</script>"""
    (a.out/"index.html").write_text(page,encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("old","r1","tiles","theme","out"):
        p.add_argument("--"+name,type=Path,required=True)
    render(p.parse_args())
