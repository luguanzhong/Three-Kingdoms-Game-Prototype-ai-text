"""Benchmark a real Tk canvas using M0.1 physical layers and viewport culling."""
import argparse
import ctypes
import json
import math
import platform
import statistics
import time
from pathlib import Path
import tkinter as tk

import shapely as s
from shapely.geometry import LineString, Polygon, shape

from build_basemap import parts, projectors

WIDTH, HEIGHT = 1080, 720


def rss_mib():
    class Counters(ctypes.Structure):
        _fields_ = [("cb",ctypes.c_ulong),("faults",ctypes.c_ulong)] + [
            (n,ctypes.c_size_t) for n in ("peak","working","quota_peak","quota",
                                           "nonpaged_peak","nonpaged","pagefile","page_peak")]
    c=Counters()
    c.cb=ctypes.sizeof(c)
    ctypes.windll.kernel32.GetCurrentProcess.restype=ctypes.c_void_p
    h=ctypes.windll.kernel32.GetCurrentProcess()
    fn=ctypes.windll.psapi.GetProcessMemoryInfo
    fn.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong]
    if not fn(h,ctypes.byref(c),c.cb):
        raise ctypes.WinError()
    return round(c.working/2**20,2)


def prepare(data):
    forward,_=projectors()
    if "levels" in data:
        levels={key:{k:shape(g) for k,g in v.items()} for key,v in data["levels"].items()}
    else:
        base=data["底图"]
        layers={
            "land":s.GeometryCollection([Polygon(v) for v in [base["中国轮廓"],*base["岛屿"].values()]]),
            "coast":s.GeometryCollection([LineString(v) for v in base["海岸线"]]),
            "rivers":s.GeometryCollection([LineString(v["点"]) for v in data["水系"] if v["类型"]=="河流"]),
            "lakes":s.GeometryCollection([Polygon(v["点"]) for v in data["水系"] if v["类型"]=="湖泊"]),
        }
        levels={key:layers for key in ("fine","medium","overview")}
    output={}
    for level,layers in levels.items():
        features=[]
        for key in ("land","lakes","coast","rivers"):
            kind="Polygon" if key in ("land","lakes") else "LineString"
            for g in parts(layers[key],kind):
                rings=(g.exterior,*g.interiors) if kind=="Polygon" else (g,)
                for i,ring in enumerate(rings):
                    xy=[forward(*point) for point in ring.coords]
                    x,y=zip(*xy)
                    features.append(((min(x),min(y),max(x),max(y)), xy,key,kind,i))
        output[level]=features
    return output


def timings(values):
    values=sorted(values)
    return dict(n=len(values),median_ms=round(statistics.median(values),3),
                p95_ms=round(values[math.ceil(.95*len(values))-1],3),max_ms=round(values[-1],3))


def benchmark(path):
    forward,_=projectors()
    memory0=rss_mib()
    t=time.perf_counter()
    raw=path.read_bytes()
    read=(time.perf_counter()-t)*1000
    t=time.perf_counter()
    data=json.loads(raw)
    parse=(time.perf_counter()-t)*1000
    memory_loaded=rss_mib()
    t=time.perf_counter()
    levels=prepare(data)
    init=(time.perf_counter()-t)*1000
    del raw,data
    memory_prepared=rss_mib()
    root=tk.Tk()
    root.title("M0.1-R1 Tk canvas benchmark")
    root.geometry(f"{WIDTH}x{HEIGHT}+30+30")
    canvas=tk.Canvas(root,bg="#e2edf2",width=WIDTH,height=HEIGHT,highlightthickness=0)
    canvas.pack()
    root.update()
    colors={"land":"#ddd8b5","lakes":"#88bbd0","coast":"#375261","rivers":"#5a9bb5"}
    origin=forward(108,36)
    estuary=forward(121.8,31.4)
    unit=7_500
    results={}

    def render(level,center,zoom):
        cx,cy=center
        scale=unit/zoom
        w,h=WIDTH*scale/2,HEIGHT*scale/2
        stats=[0,0]
        canvas.delete("all")
        for (x0,y0,x1,y1),coords,key,kind,hole in levels[level]:
            if x1<cx-w or x0>cx+w or y1<cy-h or y0>cy+h:
                continue
            xy=[coord for x,y in coords for coord in ((x-cx)/scale+WIDTH/2, HEIGHT/2-(y-cy)/scale)]
            if kind=="Polygon":
                canvas.create_polygon(xy,fill="#e2edf2" if hole else colors[key],outline="")
            else:
                canvas.create_line(xy,fill=colors[key])
            stats[0]+=1
            stats[1]+=len(coords)
        root.update_idletasks()
        return stats

    def scenario(name,views):
        elapsed=[]
        objects=[]
        vertices=[]
        for level,center,zoom in views:
            t=time.perf_counter()
            n,v=render(level,center,zoom)
            elapsed.append((time.perf_counter()-t)*1000)
            objects.append(n)
            vertices.append(v)
        results[name]={**timings(elapsed),"canvas_items_max":max(objects),"vertices_max":max(vertices),
                       "repaints":len(elapsed)}

    render("overview",origin,1)
    for label,center,zoom in (("overview",origin,1),("medium",estuary,3),("fine",estuary,14)):
        scenario(label,[(label,center,zoom)]*8)
    scenario("continuous_zoom",[("overview" if z<2 else "medium" if z<7 else "fine",estuary,z)
                                for z in (1,1.5,2,3,4,5,6,7,10,14,18,22)*2])
    scenario("continuous_pan",[("medium",(estuary[0]+i*18000,estuary[1]-i*9000),4) for i in range(-12,12)])
    memory_after=rss_mib()
    env={"platform":platform.platform(),"python":platform.python_version(),"tk":root.tk.call("info","patchlevel"),
         "screen":[root.winfo_screenwidth(),root.winfo_screenheight()],"canvas":[WIDTH,HEIGHT]}
    root.destroy()
    return {"source":path.name,"bytes":path.stat().st_size,"environment":env,
            "load_ms":read,"parse_ms":parse,"init_ms":init,
            "rss_mib":{"start":memory0,"loaded":memory_loaded,"initialized":memory_prepared,"after_draw":memory_after},
            "all_levels":{k:{"features":len(v),"vertices":sum(len(r[1]) for r in v)} for k,v in levels.items()},
            "results":results}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("candidate",type=Path)
    args=p.parse_args()
    print(json.dumps(benchmark(args.candidate),indent=2))
