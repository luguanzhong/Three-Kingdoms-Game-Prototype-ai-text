"""P2: build native, analysis and derivative rasters without modifying any raw tile."""
import argparse
from contextlib import ExitStack
import ctypes
from hashlib import file_digest
import json
import math
from pathlib import Path
import time

import numpy as np
from scipy.ndimage import maximum_filter, minimum_filter, uniform_filter
import rasterio as rio
from rasterio.features import geometry_mask
from rasterio.merge import merge
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window
from shapely.geometry import box, mapping
from shapely.ops import transform
from pyproj import Transformer, Geod

from p2_fetch import ZONES

CRS = {"A": 32649, "B": 32648}
PIXEL = 30
NODATA = -9999.0
HALO = 16
SIDE = 512
PRODUCTS = {
    "slope": ("float32", NODATA, "degree", "central finite differences, 90 m neighbourhood"),
    "aspect": ("float32", NODATA, "degree clock-wise from true grid north", "downhill azimuth; flat and invalid left nodata"),
    "relief": ("float32", NODATA, "m", "max minus min on complete 33x33 footprint"),
    "hillshade": ("uint8", 255, "brightness 0–254", "azimuth 315°, sun elevation 45°, z-factor 1"),
    "landforms": ("uint8", 255, "bitmask", "1 ridge, 2 lowland/valley, 4 plain/basin, 8 barrier"),
    "cost": ("float32", NODATA, "unitless index", "1 + min(15,3*tan(slope)^2) + min(relief,300)/300"),
}


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def peak_rss():
    """Process peak working set in bytes on Windows."""
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong),("faults", ctypes.c_ulong),
                    *[(n,ctypes.c_size_t) for n in ("peak","current","qpp","qp","qnp","qn","pf","ppf")]]
    c = Counters()
    c.cb = ctypes.sizeof(c)
    current = ctypes.windll.kernel32.GetCurrentProcess
    current.restype = ctypes.c_void_p
    get = ctypes.windll.psapi.GetProcessMemoryInfo
    get.argtypes = (ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong)
    if not get(current(),ctypes.byref(c),c.cb):
        raise OSError("Cannot read working set")
    return c.peak


def profile(dtype, nodata, **kw):
    return dict(driver="GTiff", count=1, dtype=dtype, nodata=nodata,
                tiled=True, blockxsize=256, blockysize=256, compress="deflate",
                predictor=3 if dtype=="float32" else 2, BIGTIFF="IF_SAFER", **kw)


def derive(z):
    """Apply derivatives to a buffered block. Never invent values over invalid neighborhoods."""
    valid = np.isfinite(z) & (z != NODATA)
    safe = np.where(valid, z, 0).astype("float32")
    near = minimum_filter(valid, size=3, mode="constant", cval=False)
    whole = minimum_filter(valid, size=33, mode="constant", cval=False)
    dx = (np.roll(safe,-1,axis=1)-np.roll(safe,1,axis=1))/(2*PIXEL)
    dy = (np.roll(safe,1,axis=0)-np.roll(safe,-1,axis=0))/(2*PIXEL)
    steep = np.hypot(dx,dy)
    slope = np.degrees(np.arctan(steep))
    aspect = np.degrees(np.arctan2(-dx,-dy)) % 360
    high = maximum_filter(safe,size=33,mode="constant",cval=0)
    low = minimum_filter(safe,size=33,mode="constant",cval=0)
    relief = high-low
    tpi = safe-uniform_filter(safe,size=11,mode="constant",cval=0)
    rank = np.divide(safe-low,relief,out=np.full_like(safe,.5),where=relief>0)
    form = np.zeros(z.shape,dtype="uint8")
    form[(rank>=.78)&(relief>=60)&(tpi>=8)] |= 1
    form[(rank<=.25)&(relief>=12)&(slope<=9)&(tpi<=2)] |= 2
    form[(slope<=3)&(relief<=30)] |= 4
    form[(slope>=25)&(relief>=140)] |= 8
    az = math.radians(315)
    illumination = (1-dx*math.sin(az)-dy*math.cos(az))/np.sqrt(2*(1+steep**2))
    shade = np.rint(np.clip(illumination,0,1)*254).astype("uint8")
    cost = 1+np.minimum(15,3*steep**2)+np.minimum(relief,300)/300
    return {
        "slope":np.where(near,slope,NODATA),
        "aspect":np.where(near&(steep>1e-6),aspect,NODATA),
        "relief":np.where(whole,relief,NODATA),
        "hillshade":np.where(near,shade,255).astype("uint8"),
        "landforms":np.where(whole,form,255).astype("uint8"),
        "cost":np.where(whole,cost,NODATA),
    }


def seam_inventory(sources):
    results=[]
    for i,a in enumerate(sources):
        for b in sources[i+1:]:
            tol=1e-8
            if abs(a.bounds.right-b.bounds.left)<tol and abs(a.bounds.top-b.bounds.top)<tol:
                x=a.read(1,window=Window(a.width-1,0,1,a.height)).ravel()
                y=b.read(1,window=Window(0,0,1,b.height)).ravel()
                axis="east"
            elif abs(a.bounds.top-b.bounds.bottom)<tol and abs(a.bounds.left-b.bounds.left)<tol:
                x=a.read(1,window=Window(0,0,a.width,1)).ravel()
                y=b.read(1,window=Window(0,b.height-1,b.width,1)).ravel()
                axis="north"
            else:
                continue
            delta=np.abs(x-y)
            results.append({"tile_1":Path(a.name).name,"tile_2":Path(b.name).name,
                            "orientation":axis,"samples":int(delta.size),
                            "p95_adjacent_cell_difference_m":float(np.nanpercentile(delta,95)),
                            "max_adjacent_cell_difference_m":float(np.nanmax(delta))})
    return results


def build(zone, raw, out):
    t0=time.perf_counter()
    directory=out/zone
    directory.mkdir(parents=True,exist_ok=False)
    bounds=ZONES[zone]
    epsg=CRS[zone]
    to_metric=Transformer.from_crs(4326,epsg,always_xy=True).transform
    to_geo=Transformer.from_crs(epsg,4326,always_xy=True).transform
    region=transform(to_metric,box(*bounds).segmentize(.02))
    study=mapping(region)
    metric_bounds=region.bounds
    left,bottom=(math.floor(v/PIXEL)*PIXEL for v in metric_bounds[:2])
    right,top=(math.ceil(v/PIXEL)*PIXEL for v in metric_bounds[2:])
    width=int((right-left)/PIXEL)
    height=int((top-bottom)/PIXEL)
    grid=from_origin(left,top,PIXEL,PIXEL)
    acq=json.loads((raw/"acquisition.json").read_bytes())
    tiles=[r for r in acq if r["zone"]==zone]
    info=[]
    native_path=directory/"native_dsm.tif"
    dem_path=directory/"dem_30m.tif"
    with rio.Env(GDAL_CACHEMAX=80*1024**2), ExitStack() as stack:
        sources=[]
        for record in tiles:
            file=raw/record["file"]
            if sha(file)!=record["sha256"]:
                raise ValueError(f"Source hash mismatch {file.name}")
            ds=stack.enter_context(rio.open(file))
            if ds.crs.to_epsg()!=4326 or ds.count!=1 or ds.dtypes[0]!="float32":
                raise ValueError("Unexpected source raster metadata")
            info.append({**record,"native_bounds":list(ds.bounds),"shape":ds.shape,
                         "crs":str(ds.crs),"pixel_size_degree":ds.res,"nodata":ds.nodata,
                         "mask_flags":[c.name for c in ds.mask_flag_enums[0]],"tags":ds.tags()})
            sources.append(ds)
        if len(sources)!=6:
            raise ValueError("Incomplete regional raw sources")
        ref=sources[0].transform
        d=ref.a
        w,s,e,n=bounds
        # Choose boundaries on the actual source grid, keeping the source posts undisturbed.
        native_bounds=(ref.c+math.floor((w-ref.c)/d-3)*d,ref.f-math.ceil((ref.f-s)/d+3)*d,
                       ref.c+math.ceil((e-ref.c)/d+3)*d,ref.f-math.floor((ref.f-n)/d-3)*d)
        for ds in sources:
            for off in ((ds.transform.c-ref.c)/d,(ds.transform.f-ref.f)/d):
                if abs(off-round(off))>1e-6:
                    raise ValueError("Source grid origins do not align")
        merge(sources,bounds=native_bounds,res=(d,d),nodata=NODATA,method="first",
              resampling=Resampling.nearest,mem_limit=64,dst_path=native_path,
              dst_kwds=profile("float32",NODATA))
        seams=seam_inventory(sources)
        with rio.open(native_path,"r+") as src:
            src.update_tags(vertical_crs="EGM2008 height EPSG:3855", source_product="Copernicus GLO-30 DSM",
                            processing="native crop, source post aligned; no void fill")
            src.set_band_unit(1,"m")
        with rio.open(native_path) as src, rio.open(dem_path,"w",**profile("float32",NODATA,
                width=width,height=height,crs=f"EPSG:{epsg}",transform=grid)) as target:
            reproject(rio.band(src,1),rio.band(target,1),
                      src_crs=src.crs,dst_crs=target.crs,src_nodata=NODATA,dst_nodata=NODATA,
                      resampling=Resampling.bilinear,num_threads=2,warp_mem_limit=80)
            target.update_tags(vertical_crs="EGM2008 height EPSG:3855", height_type="DSM",
                               datum_operation="horizontal only", nodata_policy="preserve; no hydrological correction")
            target.set_band_unit(1,"m")
        native_checks=[]
        with rio.open(native_path) as src:
            for y in np.linspace(s,n,13):
                for x in np.linspace(w,e,13):
                    ds=next((q for q in sources if q.bounds.left<x<q.bounds.right and q.bounds.bottom<y<q.bounds.top),None)
                    if ds:
                        old=float(next(ds.sample([(x,y)]))[0])
                        val=float(next(src.sample([(x,y)]))[0])
                        native_checks.append(abs(old-val))
        if max(native_checks,default=0)>.001:
            raise ValueError("Native mosaic changed raw pixel values")

        counts={"inside":0,"valid":0,"interior_nodata":0}
        lo=math.inf
        hi=-math.inf
        with rio.open(dem_path,"r+") as ds:
            for _, win in ds.block_windows():
                cover=~geometry_mask([study],out_shape=(int(win.height),int(win.width)),
                                      transform=ds.window_transform(win))
                z=ds.read(1,window=win)
                valid=cover & (z!=NODATA) & np.isfinite(z)
                counts["inside"]+=int(cover.sum())
                counts["valid"]+=int(valid.sum())
                counts["interior_nodata"]+=int((cover&~valid).sum())
                z[~valid]=NODATA
                if valid.any():
                    lo=min(lo,float(z[valid].min()))
                    hi=max(hi,float(z[valid].max()))
                ds.write(z,1,window=win)
            ds.build_overviews([2,4,8,16],Resampling.average)

        with ExitStack() as writers, rio.open(dem_path) as dem:
            dest={}
            for name,(dtype,no,unit,method) in PRODUCTS.items():
                dst=writers.enter_context(rio.open(directory/(name+".tif"),"w",
                          **profile(dtype,no,width=width,height=height,crs=dem.crs,transform=grid)))
                dst.update_tags(method=method,window_pixel=33 if name in ("relief","landforms","cost") else 3)
                dst.set_band_unit(1,unit)
                dest[name]=dst
            for row in range(0,height,SIDE):
                for col in range(0,width,SIDE):
                    h=min(SIDE,height-row)
                    w=min(SIDE,width-col)
                    z=dem.read(1,window=Window(col-HALO,row-HALO,w+2*HALO,h+2*HALO),
                               boundless=True,fill_value=NODATA)
                    win=Window(col,row,w,h)
                    for k,v in derive(z).items():
                        dest[k].write(v[HALO:HALO+h,HALO:HALO+w].astype(PRODUCTS[k][0]),1,window=win)
            for k,dst in dest.items():
                dst.build_overviews([2,4,8,16],Resampling.nearest if k in ("landforms","aspect") else Resampling.average)
            samples=[(x,y) for x in np.linspace(left+600,right-600,17)
                           for y in np.linspace(bottom+600,top-600,17)]
            lonlat=[to_geo(*xy) for xy in samples]
            with rio.open(native_path) as src:
                deltas=[float(b[0]-a[0]) for a,b in zip(src.sample(lonlat),dem.sample(samples))
                        if a[0]!=NODATA and b[0]!=NODATA]
    audit={"zone":zone,"bounds_crs84":bounds,"area_km2":abs(Geod(ellps="WGS84").geometry_area_perimeter(
               box(*bounds).segmentize(.02))[0])/1e6,
           "tiles":info,"native_seams":seams,"source_exact_spotchecks":len(native_checks),
           "source_native_max_delta_m":max(native_checks),"epsg":epsg,"vertical_crs":"EGM2008 EPSG:3855",
           "pixel_m":PIXEL,"shape":[height,width],"geom_projected":study,"nodata":NODATA,
           "dem_counts":counts,"dem_extrema_m":[lo,hi],
           "nearest_native_vs_bilinear_utm":{"n":len(deltas),
               "median_difference_m":float(np.median(deltas)),
               "p95_absolute_difference_m":float(np.percentile(np.abs(deltas),95)),
               "max_absolute_difference_m":float(np.max(np.abs(deltas)))},
           "wall_seconds":time.perf_counter()-t0,"process_peak_bytes":peak_rss(),
           "files_bytes":{p.name:p.stat().st_size for p in directory.glob("*.tif")}}
    write(directory/"raster-audit.json",audit)
    print(zone, counts, audit["dem_extrema_m"], audit["wall_seconds"],audit["process_peak_bytes"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("zone",choices=ZONES)
    p.add_argument("raw",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    build(a.zone,a.raw,a.out)
