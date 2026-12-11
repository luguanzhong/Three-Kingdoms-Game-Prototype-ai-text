"""Polygon statistics for P2 modern geography. Inputs use CRS84 longitude/latitude."""
import argparse
import json
from pathlib import Path
import time

import numpy as np
import pyogrio
import rasterio as rio
from rasterio.mask import mask
import shapely as s
from shapely.geometry import box, mapping, shape
from shapely.ops import transform
from pyproj import Transformer,Geod

from p2_fetch import ZONES
from p2_raster import CRS,write,peak_rss
from p2_water import TRIALS,parts

GEOD=Geod(ellps="WGS84")


def area(geom):
    return abs(GEOD.geometry_area_perimeter(s.orient_polygons(geom))[0])/1e6 if not geom.is_empty else 0.0


def length(geom):
    return sum(abs(GEOD.line_length(*g.xy)) for g in parts(geom,"LineString"))/1000


def hist(values, breaks):
    nums,_=np.histogram(values,bins=breaks)
    return {"bins":list(breaks),"cells":nums.tolist()}


def raster_values(path, geom):
    with rio.open(path) as ds:
        a,_=mask(ds,[mapping(geom)],crop=True,filled=False)
        return a.compressed()


def distribution(a):
    if not len(a):
        return None
    return {"n":len(a),"min":float(a.min()),"mean":float(a.mean(dtype="float64")),
            "p10":float(np.percentile(a,10)),"p50":float(np.median(a)),
            "p90":float(np.percentile(a,90)),"max":float(a.max())}


def track(path,name,region,kind):
    take=pyogrio.raw.read(path,layer=name,columns=[],bbox=region.bounds)[2]
    return s.union_all([p for w in take for p in parts(s.from_wkb(w).intersection(region),kind)])


def stats(out,zone,geom):
    t=time.perf_counter()
    if geom.geom_type not in ("Polygon","MultiPolygon") or geom.is_empty or not geom.is_valid or geom.has_z:
        raise ValueError("Expected a valid 2D Polygon or MultiPolygon (CRS84)")
    w,b,e,n=geom.bounds
    if not (-180<=w<=e<=180 and -90<=b<=n<=90):
        raise ValueError("Coordinates are not longitude/latitude degrees")
    local=geom.intersection(box(*ZONES[zone]))
    total=area(geom)
    sampled=area(local)
    result={"zone":zone,"input_area_km2":total,"covered_geometry_km2":sampled,
            "covered_fraction":sampled/total,"pixel_method":"30 m cell centers; no imputation",
            "water_scope":"P1 extracted permanent water components >=0.08 km²" if zone=="A" else "unavailable in B"}
    if sampled<=0:
        return {**result,"status":"outside study window","elapsed_ms":(time.perf_counter()-t)*1000}
    metric=transform(Transformer.from_crs(4326,CRS[zone],always_xy=True).transform,local.segmentize(.01))
    base=out/zone
    for name in ("dem_30m","slope","relief","cost","landforms"):
        a=raster_values(base/(name+".tif"),metric)
        if name=="landforms":
            result["landform_valid_cells"]=len(a)
            result["landform_fraction"]={k:float(((a&bit)!=0).mean()) if a.size else None
                                         for k,bit in (("ridge",1),("valley",2),("plain",4),("barrier",8))}
            continue
        result[name]=distribution(a)
        if name=="dem_30m":
            result["elevation_histogram_m"]=hist(a,[-500,0,30,80,200,500,1000,1500,2000,3000,4000,9000])
        elif name=="slope":
            result["slope_histogram_degree"]=hist(a,[0,1,3,8,15,25,40,90.01])
            result["low_slope_le_3deg_fraction"]=float((a<=3).mean()) if a.size else None
    gpkg=base/"workbench.gpkg"
    hydro=track(gpkg,"rivers",local,"LineString")
    result["unique_river_length_km_covered"]=length(hydro)
    water=track(gpkg,"p1_water",local,"Polygon") if zone=="A" else None
    result["water_km2"]=area(water) if water is not None else None
    result["water_fraction_of_covered_area"]=result["water_km2"]/sampled if water is not None else None
    result["elapsed_ms"]=(time.perf_counter()-t)*1000
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--zone",choices=ZONES)
    p.add_argument("--geometry",type=Path)
    p.add_argument("--demo",action="store_true")
    opt=p.parse_args()
    if opt.demo:
        result={}
        for zone, rows in TRIALS.items():
            for name,bounds in rows.items():
                result[name]=stats(opt.output,zone,box(*bounds))
        write(opt.output/"polygon-statistics.json",{
              "kind":"synthetic engineering polygons, no historical boundaries",
              "trials":result,"process_peak_bytes":peak_rss()})
        print([(k,round(v["elapsed_ms"])) for k,v in result.items()],flush=True)
    else:
        if opt.zone is None or opt.geometry is None:
            p.error("Choose --demo or provide both --zone and --geometry")
        geo=json.loads(opt.geometry.read_bytes())
        print(json.dumps(stats(opt.output,opt.zone,shape(geo.get("geometry",geo))),ensure_ascii=False,indent=2))
