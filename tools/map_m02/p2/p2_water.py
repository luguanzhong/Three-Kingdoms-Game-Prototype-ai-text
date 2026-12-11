"""Reuse P1 in A, read local FAO in B, and sample unchanged vectors against P2 DSM."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sqlite3
from xml.etree import ElementTree as ET

import numpy as np
import pyogrio
import rasterio as rio
import shapely as s
from shapely.geometry import LineString, MultiPolygon, Point, box, shape
from shapely.ops import transform
from pyproj import Transformer
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds, Window

from p2_raster import NODATA, CRS, write, sha
from p2_fetch import ZONES

TRIALS={
    "A": {"A_湖东低地":(112.79,29.16,113.02,29.41),"A_益阳平原样方":(112.28,28.69,112.51,28.93)},
    "B": {"B_汉中盆地样方":(106.91,32.98,107.37,33.20),
          "B_秦岭样方":(106.91,33.69,107.37,33.91),
          "B_盆地南缘样方":(106.91,32.87,107.37,33.00)}
}


def parts(g, kind):
    if g.is_empty:
        return
    if g.geom_type==kind:
        yield g
    elif hasattr(g, "geoms"):
        for p in g.geoms:
            yield from parts(p,kind)


def read(path, layer, fields, bbox):
    meta,_,wkbs,cols=pyogrio.raw.read(path,layer=layer,columns=fields,bbox=bbox)
    return [(s.from_wkb(g),dict(zip(meta["fields"],row))) for g,row in zip(wkbs,zip(*cols))]


def put(path, layer, kind, rows):
    cols=list(rows[0][1])
    fields=[]
    for name in cols:
        a=[r[1][name] for r in rows]
        if all(isinstance(x,int) for x in a):
            ar=np.array(a,dtype="int64")
        elif any(x is not None for x in a) and all(x is None or isinstance(x,(int,float)) for x in a):
            ar=np.array(a,dtype="float64")
        else:
            ar=np.array(a,dtype=object)
        fields.append(ar)
    pyogrio.raw.write(path,geometry=np.array([s.to_wkb(g) for g,_ in rows],dtype=object),
                      field_data=fields,fields=cols,layer=layer,driver="GPKG",geometry_type=kind,crs="EPSG:4326",
                      layer_options={"SPATIAL_INDEX":"YES"})


def extent_arrays(path):
    with rio.open(path) as ds:
        return ds.read(1), ds.transform, ds.bounds


def get_values(z, affine, coordinates):
    x,y=np.asarray(coordinates).T
    col=np.floor((x-affine.c)/affine.a).astype(int)
    row=np.floor((y-affine.f)/affine.e).astype(int)
    ok=(col>=0)&(col<z.shape[1])&(row>=0)&(row<z.shape[0])
    result=np.full(x.shape,np.nan,dtype="float32")
    result[ok]=z[row[ok],col[ok]]
    result[result==NODATA]=np.nan
    return result


def b_lines(raw):
    file=raw/"fao-b.geojson"
    doc=json.loads(file.read_bytes())
    hit=int(ET.parse(raw/"fao-b-count.xml").getroot().attrib["numberMatched"])
    if hit!=len(doc["features"]) or doc["crs"]["properties"]["name"]!="urn:ogc:def:crs:EPSG::4326":
        raise ValueError("FAO B WFS count or CRS mismatch")
    rows=[]
    for item in doc["features"]:
        a=item["properties"]
        rows.append((shape(item["geometry"]),{"reach_id":f"FAO-{a['hyriv_id']}",
                    "source_id":int(a["hyriv_id"]),"next_down_id":int(a["next_down"]),
                    "candidate_river_id":None,"mean_discharge":float(a["dis_av_cms"])}))
    return rows,{"fao_raw_count":hit,"sha256":sha(file)}


def cut_lines(rows, region):
    result=[]
    for g,a in rows:
        for base in parts(g,"LineString"):
            for line in parts(base.intersection(region),"LineString"):
                if base.project(Point(line.coords[0]))>base.project(Point(line.coords[-1])):
                    line=LineString(line.coords[::-1])
                clipped=not line.equals_exact(base,1e-10)
                result.append((line,{**a,"p2_clipped":int(clipped)}))
    return result


def analyse_rivers(zone, rows, nodes, z, matrix, forward, inverse):
    counts=Counter()
    alerts=[]
    with_elevation=[]
    endpoint_table=defaultdict(list)
    for g,a in rows:
        p=transform(forward,g)
        xy=np.array(p.coords)
        seglen=np.linalg.norm(np.diff(xy,axis=0),axis=1)
        cumulative=np.r_[0,np.cumsum(seglen)]
        length=cumulative[-1]
        if length<=0:
            continue
        steps=np.linspace(0,length,max(2,int(np.ceil(length/90))+1))
        def interpolate(at):
            return np.column_stack([np.interp(at,cumulative,xy[:,i]) for i in range(2)])
        points=interpolate(steps)
        h=get_values(z,matrix,points)
        valid=np.isfinite(h)
        counts["river_fragments"]+=1
        counts["river_samples"]+=len(h)
        counts["valid_river_samples"]+=int(valid.sum())
        counts["fragments_with_two_valid_endpoints"]+=int(valid[0] and valid[-1])
        if length>=180 and valid[0] and valid[-1] and h[-1]-h[0]>5:
            counts["endpoints_uphill_gt_5m"]+=1
            xy0=tuple(points[-1])
            alerts.append((float(h[-1]-h[0]),"end_to_end_uphill",a["reach_id"],xy0,float(h[-1]),"DSM、水面修整、跨堤或模型线偏位待核"))
        tangent=interpolate(np.minimum(steps+30,length))-interpolate(np.maximum(steps-30,0))
        scale=np.maximum(np.linalg.norm(tangent,axis=1),1e-5)
        offset=np.column_stack([-tangent[:,1],tangent[:,0]])*120/scale[:,None]
        plus=get_values(z,matrix,points+offset)
        minus=get_values(z,matrix,points-offset)
        flanks=np.minimum(plus,minus)
        other=np.maximum(plus,minus)
        delta=h-other
        comparison=valid&np.isfinite(other)&np.isfinite(flanks)
        counts["two_flanks_comparable"]+=int(comparison.sum())
        counts["axis_at_or_below_lower_flank_plus_2m"]+=int((comparison&(h<=flanks+2)).sum())
        counts["axis_above_both_flanks_by_10m"]+=int((comparison&(delta>10)).sum())
        if len(h)>2:
            k=np.argmax(np.where(comparison & (np.abs(other-flanks)<45),delta,-np.inf))
            if comparison[k] and delta[k]>10 and abs(other[k]-flanks[k])<45:
                alerts.append((float(delta[k]),"axis_higher_than_both_flanks",a["reach_id"],
                              tuple(points[k]),float(h[k]),"侧向地形、桥堤、脊形或河线位置待核"))
                counts["fragments_with_axis_above_flanks"]+=1
        pairs=valid[:-1]&valid[1:]
        counts["adjacent_height_pairs"]+=int(pairs.sum())
        counts["uphill_pairs_gt_6m"]+=int((pairs&(np.diff(h)>6)).sum())
        for at,ix,role in ((0,min(1,len(h)-1),"outgoing"),(-1,max(0,len(h)-2),"incoming")):
            if valid[ix] and length>=100 and valid[at]:
                coord=tuple(round(float(t),8) for t in (g.coords[0] if at==0 else g.coords[-1]))
                endpoint_table[coord].append((role,float(h[ix]),a["reach_id"]))

        with_elevation.append((g,{**a,"checked_length_m":float(length),
                                  "samples":len(h),"valid_samples":int(valid.sum()),
                                  "start_z_m":float(h[0]) if valid[0] else None,
                                  "end_z_m":float(h[-1]) if valid[-1] else None}))

    node_records=[]
    for p,a in nodes:
        xy=forward(p.x,p.y)
        h=get_values(z,matrix,[xy])[0]
        close=endpoint_table[tuple(round(t,8) for t in (p.x,p.y))]
        incoming=[v for role,v,_ in close if role=="incoming"]
        outgoing=[v for role,v,_ in close if role=="outgoing"]
        if incoming and outgoing:
            counts["nodes_with_both_sides"]+=1
            diff=max(outgoing)-min(incoming)
            if diff>10 and np.isfinite(h):
                alerts.append((diff,"near_node_uphill",a["node_id"],xy,float(h),
                               "同节点为同一栅格值，差值来自上下游站位，需核对地形、堤坝或模型"))
                counts["nodes_uphill_gt_10m"]+=1
        node_records.append((p,{**a,"dsm_m":float(h) if np.isfinite(h) else None}))
    chosen=[]
    for reason in set(a[1] for a in alerts):
        subset=sorted((a for a in alerts if a[1]==reason),reverse=True)
        chosen.extend(subset[:3])
    chosen.sort(key=lambda a:(a[1],-a[0],a[2]))
    record_list=[]
    for i,(delta,reason,source,xy,val,note) in enumerate(chosen,1):
        record_list.append((Point(*inverse(*xy)),{"review_id":f"{zone}-{i:02d}","reason":reason,
                            "source_id":source,"difference_m":delta,"dsm_m":val,"possible_cause":note}))
    return with_elevation,node_records,record_list,dict(counts),alerts


def lake_measure(g, dem, forward):
    geom=transform(forward,g)
    bx=from_bounds(*geom.bounds,transform=dem.transform).round_offsets().round_lengths()
    win=Window(max(0,bx.col_off),max(0,bx.row_off),bx.width+2,bx.height+2).intersection(Window(0,0,dem.width,dem.height))
    z=dem.read(1,window=win)
    mask=~geometry_mask([s.geometry.mapping(geom)],out_shape=z.shape,transform=dem.window_transform(win))
    values=z[mask&(z!=NODATA)]
    return {"analysis_pixels":int(mask.sum()),"valid":int(values.size),
            "z_p05_m":float(np.percentile(values,5)) if values.size else None,
            "z_median_m":float(np.median(values)) if values.size else None,
            "z_p95_m":float(np.percentile(values,95)) if values.size else None}


def main(out,raw,p1,extra):
    extra.mkdir(parents=True,exist_ok=True)
    p1_receipt=json.loads((p1.parent/"P1交付凭据.json").read_bytes())
    if sha(p1)!=p1_receipt["deliverables_sha256"][p1.name]:
        raise ValueError("P1 candidate differs from protected baseline")
    audit={}
    for zone,bounds in ZONES.items():
        base=out/zone
        extent=box(*bounds)
        fwd=Transformer.from_crs(4326,CRS[zone],always_xy=True).transform
        inv=Transformer.from_crs(CRS[zone],4326,always_xy=True).transform
        z,affine,_=extent_arrays(base/"dem_30m.tif")
        gpkg=base/"workbench.gpkg"
        if gpkg.exists():
            raise FileExistsError(gpkg)
        if zone=="A":
            rows=read(p1,"river_reaches",["reach_id","source_id","next_down_id","candidate_river_id","mean_discharge"],bounds)
            points=[(g,a) for g,a in read(p1,"river_nodes",["node_id","node_class"],bounds) if extent.covers(g)]
            source={"p1_sha256":sha(p1)}
        else:
            rows,source=b_lines(raw)
            points=[]
        rivers, nodes, review, counts, alerts=analyse_rivers(zone,cut_lines(rows,extent),points,z,affine,fwd,inv)
        put(gpkg,"rivers", "LineString",rivers)
        if nodes:
            put(gpkg,"p1_nodes","Point",nodes)
        if review:
            put(gpkg,"review_locations","Point",review)
        surface_stats={}
        if zone=="A":
            waters=[]
            with rio.open(base/"dem_30m.tif") as dem:
                for table in ("lake_surfaces","river_water_surfaces","unclassified_water"):
                    for g,a in read(p1,table,["surface_id","entity_id","semantic_kind"],bounds):
                        if not g.intersects(extent):
                            continue
                        polygon=MultiPolygon(list(parts(g.intersection(extent),"Polygon")))
                        if polygon.is_empty:
                            continue
                        waters.append((polygon,a))
                        if a["entity_id"]:
                            surface_stats[a["entity_id"]]=lake_measure(polygon,dem,fwd)
            put(gpkg,"p1_water","MultiPolygon",waters)
        trials=[(box(*b),{"trial_id":name,"zone":zone,"scope":"fabricated engineering polygon"})
                for name,b in TRIALS[zone].items()]
        put(gpkg,"test_polygons","Polygon",trials)
        put(gpkg,"study_boundary","Polygon",[(extent,{"zone":zone})])
        with sqlite3.connect(gpkg) as database:
            if database.execute("PRAGMA integrity_check").fetchone()!=("ok",):
                raise ValueError("GeoPackage integrity check failed")
        with (extra/f"{zone}-screening-all.csv").open("w",newline="",encoding="utf-8-sig") as stream:
            writer=csv.writer(stream)
            writer.writerow(("rule","source_id","lon","lat","dsm_m","delta_m","possible_cause"))
            for delta,reason,id0,xy,val,note in alerts:
                writer.writerow((reason,id0,*inv(*xy),val,delta,note))
        audit[zone]={"source":source,"samples":counts,"prioritized_review_locations":len(review),
                     "all_screened_location_count":len(alerts),"surfaces":surface_stats,
                     "gpkg":{n:int(pyogrio.read_info(gpkg,layer=n)["features"]) for n,_ in pyogrio.list_layers(gpkg)}}
        print(zone,audit[zone],flush=True)
        del z
    write(out/"water-validation.json",audit)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("out","raw","p1","extra"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    main(a.out,a.raw,a.p1,a.extra)
