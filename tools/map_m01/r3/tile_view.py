"""Standalone Tk preview and instrumented viewport renderer (standard library)."""
import argparse
from collections import OrderedDict
import ctypes
from dataclasses import dataclass
import json
import math
from pathlib import Path
import platform
import statistics
import time
import tkinter as tk
from tkinter import ttk

from render_projection import forward, inverse

WIDTH,HEIGHT=1080,720
LAYER_ORDER=("land","lakes","coast","rivers")


@dataclass(frozen=True)
class Camera:
    x:float
    y:float
    scale:float
    w:int=WIDTH
    h:int=HEIGHT

    @property
    def bounds(self):
        return (self.x-self.w*self.scale/2,self.y-self.h*self.scale/2,
                self.x+self.w*self.scale/2,self.y+self.h*self.scale/2)

    def world(self,x,y):
        return self.x+(x-self.w/2)*self.scale,self.y-(y-self.h/2)*self.scale


def intersects(a,b):
    return a[0]<=b[2] and a[2]>=b[0] and a[1]<=b[3] and a[3]>=b[1]


def world_bounds(coordinates):
    x,y=coordinates[::2],coordinates[1::2]
    return min(x),min(y),max(x),max(y)


class TileStore:
    def __init__(self,path,limit=250):
        self.path=path
        self.limit=limit
        self.data=json.loads((path/"index.json").read_bytes())
        if self.data.get("schema")!="sanguo.render-tiles/0.1":
            raise ValueError("Incompatible render tile package")
        self.cache=OrderedDict()
        self.hit=self.miss=self.read_ns=self.parse_ns=self.bytes_read=0

    def level(self,scale):
        return next(name for name,desc in sorted(
            self.data["levels"].items(),key=lambda row:-row[1]["min_m_per_pixel"])
                    if scale>=desc["min_m_per_pixel"])

    def visible(self,camera):
        name=self.level(camera.scale)
        level=self.data["levels"][name]
        side=level["side_m"]
        w,s,e,n=(math.floor(v/side) for v in camera.bounds)
        return name,[(name,f"{i},{j}") for i in range(w,e+1) for j in range(s,n+1)
                     if f"{i},{j}" in level["tiles"]]

    def get(self,key):
        if key in self.cache:
            self.hit+=1
            self.cache.move_to_end(key)
            return self.cache[key]
        self.miss+=1
        level,tile=key
        filename,_,_=self.data["levels"][level]["tiles"][tile]
        t=time.perf_counter_ns()
        raw=(self.path/level/filename).read_bytes()
        end=time.perf_counter_ns()
        self.read_ns+=end-t
        self.bytes_read+=len(raw)
        packet={layer:[(id,xy,world_bounds(xy)) for id,xy in features]
                for layer,features in json.loads(raw).items()}
        self.parse_ns+=time.perf_counter_ns()-end
        self.cache[key]=packet
        if len(self.cache)>self.limit:
            self.cache.popitem(last=False)
        return packet

    def counters(self):
        return dict(cache_hits=self.hit,tile_reads=self.miss,bytes_read=self.bytes_read,
                    file_read_ms=self.read_ns/1e6,decode_and_bbox_ms=self.parse_ns/1e6,
                    cached_tiles=len(self.cache),cache_limit=self.limit)


class CanvasMap:
    def __init__(self,canvas,store,colors):
        self.canvas=canvas
        self.store=store
        self.colors=colors
        self.layers=set(LAYER_ORDER)
        self.camera=None
        self.active={}

    def draw(self,camera,reuse=True):
        canvas=self.canvas
        level,keys=self.store.visible(camera)
        view=camera.bounds
        packets=[(key,self.store.get(key)) for key in keys]
        previous=self.camera
        old=self.active
        can_move=reuse and previous is not None and previous.scale==camera.scale
        if can_move:
            canvas.move("map",(previous.x-camera.x)/camera.scale+(camera.w-previous.w)/2,
                        (camera.y-previous.y)/camera.scale+(camera.h-previous.h)/2)
        else:
            canvas.delete("map")
            old={}
        self.camera=camera
        self.active=current={}
        vertices=submitted=0
        scale=camera.scale
        dx,dy=camera.w/2-camera.x/scale,camera.h/2+camera.y/scale
        for kind in LAYER_ORDER:
            if kind not in self.layers:
                continue
            for key,packet in packets:
                for serial,(identifier,xy,bounds) in enumerate(packet.get(kind,())):
                    if not intersects(bounds,view):
                        continue
                    slot=(key,kind,serial)
                    item=old.get(slot)
                    if item is None:
                        # Packets contain tile-clipped coordinates. Tk handles
                        # the remaining fractional viewport edge.
                        flat=[v for x,y in zip(xy[::2],xy[1::2])
                              for v in (x/scale+dx,dy-y/scale)]
                        tags=("map","layer-"+kind,identifier)
                        if kind in ("land","lakes"):
                            item=canvas.create_polygon(flat,fill=self.colors[kind],outline="",tags=tags)
                        else:
                            item=canvas.create_line(flat,fill=self.colors[kind],tags=tags)
                        submitted+=len(xy)//2
                    current[slot]=item
                    vertices+=len(xy)//2
        if can_move:
            for slot,item in old.items():
                if slot not in current:
                    canvas.delete(item)
            for kind in LAYER_ORDER:
                canvas.tag_raise("layer-"+kind)
        canvas.update_idletasks()
        return dict(level=level,tiles=len(keys),objects=len(current),vertices=vertices,
                    submitted_vertices=submitted,reused_objects=len(current.keys()&old.keys()))

def palette(path):
    colors=json.loads(path.read_text(encoding="utf-8-sig"))["地图配色"]
    return {name:colors[key] for name,key in dict(background="海",land="陆",
            coast="水系主",lakes="湖泊填充",rivers="水系").items()}


def memory():
    class Counters(ctypes.Structure):
        _fields_=[("size",ctypes.c_ulong),("faults",ctypes.c_ulong)]+[
            (name,ctypes.c_size_t) for name in (
                "peak","rss","paged_peak","paged","nonpaged_peak","nonpaged","pagefile","page_peak")]
    value=Counters()
    value.size=ctypes.sizeof(value)
    ctypes.windll.kernel32.GetCurrentProcess.restype=ctypes.c_void_p
    get=ctypes.windll.psapi.GetProcessMemoryInfo
    get.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong]
    if not get(ctypes.windll.kernel32.GetCurrentProcess(),ctypes.byref(value),value.size):
        raise ctypes.WinError()
    return round(value.rss/2**20,2)


def elapsed(t):
    return (time.perf_counter_ns()-t)/1e6


def summary(rows):
    times=sorted(x["ms"] for x in rows)
    return dict(n=len(rows),median_ms=round(statistics.median(times),3),
                p95_ms=round(times[math.ceil(.95*len(times))-1],3),max_ms=round(times[-1],3),
                canvas_items_max=max(x["objects"] for x in rows),
                vertices_max=max(x["vertices"] for x in rows),
                submitted_vertices_max=max(x["submitted_vertices"] for x in rows),
                submitted_vertices_median=statistics.median(x["submitted_vertices"] for x in rows))


def benchmark(path,theme,count,screens):
    unloaded=memory()
    t=time.perf_counter_ns()
    store=TileStore(path)
    index_ms=elapsed(t)
    loaded=memory()
    root=tk.Tk()
    root.title("M0.1-R3 · Tk 性能测试")
    root.geometry(f"{WIDTH}x{HEIGHT}+30+30")
    colors=palette(theme)
    canvas=tk.Canvas(root,background=colors["background"],highlightthickness=0)
    canvas.pack(fill="both",expand=True)
    root.update()
    renderer=CanvasMap(canvas,store,colors)
    center=forward(108,36)
    estuary=forward(121.8,31.4)

    def view(camera,reuse=False):
        before=store.counters()
        start=time.perf_counter_ns()
        row=renderer.draw(camera,reuse=reuse)
        duration=elapsed(start)
        after=store.counters()
        return {**row,"ms":round(duration,3),"new_tile_reads":after["tile_reads"]-before["tile_reads"],
                "cache_hits":after["cache_hits"]-before["cache_hits"]}

    startup={"first_full_view":view(Camera(*center,7500))}
    startup["cache_repeat_full_view"]=view(Camera(*center,7500))
    startup["application_init_ms"]=round(index_ms+startup["first_full_view"]["ms"],3)
    scenarios={
        "overview":[Camera(*center,7500)]*count,
        "medium":[Camera(*estuary,2500)]*count,
        "fine":[Camera(*estuary,7500/14)]*count,
        "continuous_zoom":[Camera(*estuary,7500/z) for z in (
             1,1.5,2,3,4,5,6,7,10,14,18,22)*math.ceil(count/12)][:count],
        "continuous_pan":[Camera(estuary[0]+(i-count//2)*18000,estuary[1]-(i-count//2)*9000,1875)
                          for i in range(count)],
    }
    raw={name:[view(camera,reuse=name=="continuous_pan") for camera in cameras]
         for name,cameras in scenarios.items()}
    final_memory=memory()
    if screens:
        from PIL import ImageGrab
        screens.mkdir(parents=True,exist_ok=True)
        for name in ("overview","medium","fine"):
            view(scenarios[name][0])
            root.update()
            # Capture the Tk child HWND, never the surrounding desktop.
            shot=ImageGrab.grab(window=canvas.winfo_id()).convert("RGB")
            observed=shot.getcolors(maxcolors=16)
            expected={(int(v[1:3],16),int(v[3:5],16),int(v[5:7],16)) for v in colors.values()}
            if shot.size!=(WIDTH,HEIGHT) or not observed or len(observed)<2 or (
                    set(color for _,color in observed)-expected):
                raise RuntimeError("Canvas-only capture could not be validated; no screen file written")
            shot.save(screens/("tk-"+name+".png"))
    environment=dict(platform=platform.platform(),python=platform.python_version(),
                     tk=root.tk.call("info","patchlevel"),
                     screen=[root.winfo_screenwidth(),root.winfo_screenheight()],
                     canvas=[canvas.winfo_width(),canvas.winfo_height()])
    root.destroy()
    return dict(environment=environment,index_read_parse_ms=round(index_ms,3),startup=startup,
                memory_mib=dict(before_index=unloaded,after_index=loaded,after_draw=final_memory),
                cache=store.counters(),results={k:summary(v) for k,v in raw.items()},raw=raw)


def preview(path,theme):
    root=tk.Tk()
    root.title("M0.1-R3 · 独立自然地理预览")
    root.geometry("1080x790")
    toolbar=ttk.Frame(root,padding=(12,8))
    toolbar.pack(fill="x")
    status=ttk.Label(root,padding=(12,5))
    status.pack(side="bottom",fill="x")
    colors=palette(theme)
    canvas=tk.Canvas(root,bg=colors["background"],highlightthickness=0)
    canvas.pack(fill="both",expand=True)
    engine=CanvasMap(canvas,TileStore(path),colors)
    x,y=forward(108,36)
    state=[x,y,7500.]
    drag=[]
    pending=None

    def camera():
        return Camera(*state,max(1,canvas.winfo_width()),max(1,canvas.winfo_height()))

    def draw():
        nonlocal pending
        pending=None
        t=time.perf_counter_ns()
        row=engine.draw(camera())
        lon,lat=inverse(state[0],state[1])
        status.configure(text=f'{lon:.3f}°E / {lat:.3f}°N   ·   {row["level"]}   ·   '
                         f'{row["tiles"]} 块   ·   {row["vertices"]:,} 顶点   ·   {elapsed(t):.1f} ms')

    def schedule(_=None):
        nonlocal pending
        if pending is None:
            pending=root.after(16,draw)

    def go(lon,lat,scale):
        state[:]=[*forward(lon,lat),scale]
        schedule()

    for name,location in (("全景",(108,36,7500)),("渤海",(120.1,38.2,800)),
                          ("长江口",(121.65,31.45,340)),("珠江口",(113.6,22.35,340))):
        ttk.Button(toolbar,text=name,command=lambda a=location:go(*a)).pack(side="left",padx=(0,7))
    flags={}
    for kind,label in zip(LAYER_ORDER,("陆域","湖泊","海岸线","河流")):
        flags[kind]=tk.BooleanVar(value=True)
        def changed():
            engine.layers={k for k,v in flags.items() if v.get()}
            schedule()
        ttk.Checkbutton(toolbar,text=label,variable=flags[kind],command=changed).pack(side="left",padx=6)

    def zoom(event):
        old=camera()
        px,py=old.world(event.x,event.y)
        state[2]=min(18000,max(65,state[2]*(.8 if event.delta>0 else 1.25)))
        after=camera().world(event.x,event.y)
        state[0]+=px-after[0]
        state[1]+=py-after[1]
        schedule()

    def pan(event):
        if drag:
            state[0]-=(event.x-drag[0])*state[2]
            state[1]+=(event.y-drag[1])*state[2]
            drag[:]=[event.x,event.y]
            schedule()

    canvas.bind("<ButtonPress-1>",lambda event:drag.__setitem__(slice(None),[event.x,event.y]))
    canvas.bind("<B1-Motion>",pan)
    canvas.bind("<MouseWheel>",zoom)
    canvas.bind("<Configure>",schedule)
    canvas.bind("<Motion>",lambda event:root.title("M0.1-R3 · %.4f°E / %.4f°N" % inverse(*camera().world(event.x,event.y))))
    schedule()
    root.mainloop()


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("tiles",type=Path)
    p.add_argument("--theme",required=True,type=Path)
    p.add_argument("--benchmark",type=Path)
    p.add_argument("--repeats",type=int,default=36)
    p.add_argument("--screenshots",type=Path)
    args=p.parse_args()
    if args.benchmark:
        args.benchmark.write_text(json.dumps(benchmark(args.tiles,args.theme,args.repeats,args.screenshots),
                                                 indent=2),encoding="utf-8")
    else:
        preview(args.tiles,args.theme)


