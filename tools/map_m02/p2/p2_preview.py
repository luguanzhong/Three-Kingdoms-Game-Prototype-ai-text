"""Build independent shaded raster pyramids, regional maps, and flagged-position sheets."""
import argparse
from hashlib import file_digest
import json
import math
import os
from pathlib import Path
import time

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import ListedColormap, BoundaryNorm
from matplotlib.lines import Line2D
import numpy as np
from PIL import Image
import rasterio as rio
from rasterio.enums import Resampling
from rasterio.windows import Window, from_bounds
from shapely.geometry import box
from shapely.ops import transform
from pyproj import Transformer

from p2_raster import CRS, NODATA, write, peak_rss
from p2_fetch import ZONES
from p2_water import read, parts

SIZE=256
LEVELS=(1,2,4,8,16,32)
STUDY={"A":"荆楚—洞庭湖","B":"汉中—秦岭"}
RGB=np.array([[224,243,222],[177,214,174],[128,178,138],[196,190,143],
              [174,146,113],[146,124,112],[239,234,225]])


def shaded(z,shade,zone):
    knots=([-5,25,50,100,220,450,750] if zone=="A" else [400,520,750,1200,1800,2600,3800])
    channels=np.stack([np.interp(z,knots,RGB[:,i]) for i in range(3)],axis=-1)
    luminance=.52+.64*np.where(shade==255,180,shade)/254
    rgb=np.clip(channels*luminance[...,None],0,255).astype("uint8")
    return np.dstack([rgb,np.where(z==NODATA,0,255).astype("uint8")])


def cartography(base,zone):
    proj=Transformer.from_crs(4326,CRS[zone],always_xy=True).transform
    gpkg=base/"workbench.gpkg"
    lines=[]
    for g,a in read(gpkg,"rivers",["mean_discharge"],ZONES[zone]):
        if a["mean_discharge"]<4:
            continue
        for p in parts(transform(proj,g).simplify(65),"LineString"):
            lines.append([[round(float(x),1),round(float(y),1)] for x,y in p.coords])
    flags=[(*proj(g.x,g.y),a["review_id"]) for g,a in read(gpkg,"review_locations",["review_id"],ZONES[zone])]
    return lines,flags


def tile(out,zone,lines,flags):
    t=time.perf_counter()
    root=out/"preview"/"tiles"/zone
    root.mkdir(parents=True,exist_ok=True)
    base=out/zone
    entries={}
    with rio.open(base/"dem_30m.tif") as dem,rio.open(base/"hillshade.tif") as shade:
        for factor in LEVELS:
            nw,nh=math.ceil(dem.width/(factor*SIZE)),math.ceil(dem.height/(factor*SIZE))
            target=root/str(factor)
            target.mkdir(exist_ok=True)
            present=[]
            for col in range(nw):
                for row in range(nh):
                    size=SIZE*factor
                    win=Window(col*size,row*size,size,size)
                    # Sample complete tile extents; the last tile may extend beyond the raster.
                    args=dict(window=win,out_shape=(SIZE,SIZE),boundless=True,resampling=Resampling.nearest)
                    z=dem.read(1,fill_value=NODATA,**args)
                    if np.all(z==NODATA):
                        continue
                    h=shade.read(1,fill_value=255,**args)
                    key=f"{col}_{row}"
                    Image.fromarray(shaded(z,h,zone)).save(target/(key+".png"),compress_level=3)
                    present.append(key)
            entries[str(factor)]=present
        result={"tiles":entries,"width":dem.width,"height":dem.height,"top":dem.transform.f,
                "left":dem.transform.c,"pixel_m":30,"lines":lines,"review":flags,
                "sizes_bytes":sum(p.stat().st_size for p in root.rglob("*.png")),
                "pyramid_seconds":time.perf_counter()-t,"process_peak_bytes":peak_rss()}
    return result


def plot(out,zone,lines,flags):
    base=out/zone
    with rio.open(base/"dem_30m.tif") as src:
        size=(math.ceil(src.height/5),math.ceil(src.width/5))
        ext=(src.bounds.left,src.bounds.right,src.bounds.bottom,src.bounds.top)
        z=src.read(1,out_shape=size,resampling=Resampling.nearest)
    def sample(name):
        with rio.open(base/(name+".tif")) as ds:
            return ds.read(1,out_shape=size,resampling=Resampling.nearest)
    shade=sample("hillshade")
    slope=sample("slope")
    tags=sample("landforms")
    category=np.zeros_like(tags)
    for bit,k in ((4,1),(2,2),(1,3),(8,4)):
        category[(tags&bit)!=0]=k
    fig,axes=plt.subplots(1,3,figsize=(15,6.5),facecolor="white")
    fig.subplots_adjust(left=.06,right=.965,bottom=.14,top=.77,wspace=.19)
    fig.text(.055,.93,STUDY[zone],fontsize=24,fontweight="bold",color="#173744")
    subtitle="Copernicus GLO-30 · 30 m 分析格网 · EGM2008 · 现代地理试点"
    fig.text(.056,.873,subtitle,fontsize=11,color="#466678")
    axes[0].imshow(shaded(z,shade,zone),extent=ext,interpolation="nearest")
    sm=axes[1].imshow(np.ma.masked_equal(slope,NODATA),extent=ext,cmap="YlOrBr",vmin=0,vmax=45)
    cm=ListedColormap(["#e9ece7","#8fc193","#6db9cb","#c39d73","#a75a45"])
    cats=axes[2].imshow(np.ma.masked_where(tags==255,category),extent=ext,cmap=cm,
                       norm=BoundaryNorm(np.arange(-.5,5,1),5),interpolation="nearest")
    for ax,title in zip(axes,("高程与阴影","坡度","地形候选分类")):
        ax.set_title(title,loc="left",fontweight="bold",color="#183744",fontsize=14)
        ax.set(xlim=ext[:2],ylim=ext[2:])
        ax.set_aspect("equal")
        ax.set_facecolor("#f3f6f5")
        ax.tick_params(labelbottom=False,labelleft=False,bottom=False,left=False)
        for spine in ax.spines.values():
            spine.set_color("#cbd7d9")
        if lines:
            ax.add_collection(LineCollection(lines,linewidths=.57,colors="#256c92",alpha=.83))
    for x,y,n in flags:
        axes[0].scatter(x,y,s=13,c="#d05b4a",edgecolors="white",linewidths=.4,zorder=4)
    fig.colorbar(sm,ax=axes[1],orientation="horizontal",fraction=.043,pad=.06,label="坡度（°），色标截于 45°")
    cb=fig.colorbar(cats,ax=axes[2],orientation="horizontal",fraction=.043,pad=.06,ticks=range(5))
    cb.set_ticklabels(["其它","平原/盆地","低地/河谷","山脊","陡峻带"])
    fig.legend(handles=[Line2D([],[],color="#256c92",label="模型河线"),Line2D([],[],marker="o",
                 linestyle="none",color="#d05b4a",label="优先复核位置")],
               loc="lower left",bbox_to_anchor=(.053,.027),frameon=False,ncol=2)
    fig.savefig(out/"preview"/(zone+"-terrain.png"),dpi=135)
    plt.close(fig)


def review_sheets(out,zone,flags):
    if not flags:
        return
    base=out/zone
    gpkg=base/"workbench.gpkg"
    forward=Transformer.from_crs(4326,CRS[zone],always_xy=True).transform
    inverse=Transformer.from_crs(CRS[zone],4326,always_xy=True).transform
    by_key={a["review_id"]:a["source_id"] for _,a in
            read(gpkg,"review_locations",["review_id","source_id"],ZONES[zone])}
    fig,axes=plt.subplots(math.ceil(len(flags)/3),3,figsize=(12,3.65*math.ceil(len(flags)/3)),squeeze=False)
    fig.suptitle(STUDY[zone]+"｜异常位置局部地形截图",fontsize=17,fontweight="bold")
    with rio.open(base/"dem_30m.tif") as dem, rio.open(base/"hillshade.tif") as src:
        for ax,(x,y,key) in zip(axes.flat,flags):
            b=(x-1500,y-1500,x+1500,y+1500)
            win=from_bounds(*b,transform=dem.transform)
            zz=dem.read(1,window=win,boundless=True,fill_value=NODATA)
            hs=src.read(1,window=win,boundless=True,fill_value=255)
            ax.imshow(shaded(zz,hs,zone),extent=(b[0],b[2],b[1],b[3]))
            frame=box(*b)
            geo=transform(inverse,frame).bounds
            context=[]
            focused=[]
            for line,a in read(gpkg,"rivers",["reach_id"],geo):
                segments=[list(p.coords) for p in parts(transform(forward,line).intersection(frame),"LineString")]
                (focused if a["reach_id"]==by_key[key] else context).extend(segments)
            if context:
                ax.add_collection(LineCollection(context,colors="#1d6788",linewidths=.8))
            if focused:
                ax.add_collection(LineCollection(focused,colors="#772450",linewidths=1.55))
            ax.scatter(x,y,color="#be3f48",edgecolors="white",s=44)
            ax.set(xlim=(b[0],b[2]),ylim=(b[1],b[3]),title=f"{key} · 3 km × 3 km")
            ax.set_axis_off()
        for ax in list(axes.flat)[len(flags):]:
            ax.set_axis_off()
    fig.tight_layout(rect=(0,0,1,.945))
    fig.savefig(out/"preview"/(zone+"-review.png"),dpi=145)
    plt.close(fig)


def main(out,zone):
    font=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"msyh.ttc"
    if font.exists():
        font_manager.fontManager.addfont(font)
        matplotlib.rcParams["font.family"]=font_manager.FontProperties(fname=font).get_name()
    lines,flags=cartography(out/zone,zone)
    view=out/"preview"
    view.mkdir(exist_ok=True)
    stats=tile(out,zone,lines,flags)
    plot(out,zone,lines,flags)
    review_sheets(out,zone,flags)
    (view/(zone+".js")).write_text("window.P2DATA["+json.dumps(zone)+"]="+
                        json.dumps(stats,ensure_ascii=False,separators=(",",":"))+";\n",encoding="utf-8")
    write(out/zone/"pyramid-audit.json",{k:v for k,v in stats.items() if k not in ("lines","review","tiles")}
          | {"tile_counts":{k:len(v) for k,v in stats["tiles"].items()}})
    print(zone,[(f,len(v)) for f,v in stats["tiles"].items()],stats["pyramid_seconds"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("zone",choices=ZONES)
    a=p.parse_args()
    main(a.out,a.zone)
