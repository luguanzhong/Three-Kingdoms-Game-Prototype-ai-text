"""Compile a local, read-only, viewport-oriented render package from R1."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path

import shapely as s
from shapely.geometry import LineString, MultiLineString, Polygon, box, shape
from shapely.ops import transform

from render_projection import forward
from build_basemap import parts
from revise_basemap import contacts

R1_HASH = "02d505c9ce1205487f91c08d71f782b1e8244375b91d8fc6a24e4d6ba503ebbb"
SCHEMA = "sanguo.render-tiles/0.1"
# grid side m, smallest nominal m/pixel in level, visual tolerance m
LEVELS = {
    "overview": (512_000, 4200., 1450.),
    "medium": (192_000, 1100., 340.),
    "fine": (64_000, 0., 0.),
}
# At the finest nominal scale in a level, near-invisible features may
# be omitted. They remain in the catalog and reappear in deeper levels.
ISLAND_PIXEL_AREA = .35
SHORT_LINE_PIXELS = .6


def write(path, value):
    payload = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    path.write_bytes(payload)
    return len(payload), hashlib.sha256(payload).hexdigest()


def cells(bounds, side):
    west, south, east, north = (math.floor(v/side) for v in bounds)
    return ((i,j) for i in range(west,east+1) for j in range(south,north+1))


def bounds_of(i,j,side):
    return (i*side,j*side,(i+1)*side,(j+1)*side)


def line_owner(line, bounds):
    # Half-open ownership only for actual lines lying along the grid.
    x0,y0,x1,y1 = line.bounds
    return not (x0==x1==bounds[2] or y0==y1==bounds[3])


def quantize(g):
    return s.set_precision(g, .001)


def tile_parts(geom, kind, side):
    for i,j in cells(geom.bounds,side):
        bounds=bounds_of(i,j,side)
        clipped=quantize(geom.intersection(box(*bounds)))
        for child in parts(clipped,kind):
            if kind=="LineString" and not line_owner(child,bounds):
                continue
            if kind=="Polygon" and child.interiors:
                yield from (((i,j),p) for p in parts(s.constrained_delaunay_triangles(child),"Polygon"))
            else:
                yield (i,j),child


def coords(g,kind):
    points=g.exterior.coords if kind=="Polygon" else g.coords
    return [round(v,3) for point in points for v in point]


def ring_frame_edges(p,frame):
    points=list(p.exterior.coords)
    w,south,e,north=frame.bounds
    return {i for i,(a,b) in enumerate(zip(points,points[1:])) if (
        a[0]==b[0] and a[0] in (w,e) or a[1]==b[1] and a[1] in (south,north))}


def frame_shore(points,omitted):
    runs=[]
    start=0
    for i in sorted(omitted):
        if i>start:
            runs.append(points[start:i+1])
        start=i+1
    if len(points)-1>start:
        runs.append(points[start:])
    return MultiLineString(runs)


def visual_land(p,metric,frame,tolerance,coverage=None):
    if not p.intersects(frame.boundary):
        display=coverage if coverage is not None else metric
        if not display.is_valid:
            display=metric
        return display,display.boundary
    if not tolerance or p.interiors:
        return metric,transform(forward,p.boundary.difference(frame.boundary))
    cuts=ring_frame_edges(p,frame)
    exact=list(metric.exterior.coords)[:-1]
    lookup={xy:i for i,xy in enumerate(exact)}
    fixed={0}
    for i in cuts:
        fixed.update(((i-1)%len(exact),i,(i+1)%len(exact),(i+2)%len(exact)))
    for reduced in (coverage,metric):
        keep=sorted(fixed|{lookup[xy] for xy in reduced.exterior.coords})
        selected=[exact[i] for i in keep]
        selected.append(selected[0])
        display=Polygon(selected)
        if display.is_valid:
            omitted={pos for pos,i in enumerate(keep) if i in cuts}
            return display,frame_shore(selected,omitted)
    return metric,transform(forward,p.boundary.difference(frame.boundary))

def source_id(kind,g):
    digest=hashlib.sha256(s.to_wkb(s.normalize(g),byte_order=1)).hexdigest()[:24]
    return kind[0].upper()+"-"+digest


def build(path, out):
    actual=hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != R1_HASH:
        raise ValueError(f"Expected protected R1, got {actual}")
    root=json.loads(path.read_text(encoding="utf-8-sig"))
    frame=box(*root["bounds"])
    source=root["levels"]["fine"]
    land=list(parts(shape(source["land"]),"Polygon"))
    ids=root["component_ids"]
    if len(land)!=len(ids) or len(set(ids))!=len(ids):
        raise ValueError("R1 land catalog mismatch")
    from revise_basemap import component_id
    if any(component_id(p)!=identifier for identifier,p in zip(ids,land)):
        raise ValueError("R1 identifier order does not correspond to fine features")
    projected_land=[transform(forward,p) for p in land]
    water={}
    kinds={"land":"Polygon","coast":"LineString","lakes":"Polygon","rivers":"LineString"}
    for layer in ("lakes","rivers"):
        group=list(parts(shape(source[layer]),kinds[layer]))
        water[layer]=[(source_id(layer,p),transform(forward,p)) for p in group]
    out.mkdir(parents=True,exist_ok=False)
    catalog={id:"land" for id in ids}
    for layer,group in water.items():
        catalog.update((i,layer) for i,_ in group)
    index={}
    audit={}
    for level,(side,min_scale,tolerance) in LEVELS.items():
        buckets=defaultdict(lambda:defaultdict(list))
        represented=defaultdict(set)
        omitted=defaultdict(list)

        def add(layer,id,geom):
            for key,child in tile_parts(geom,kinds[layer],side):
                buckets[key][layer].append([id,coords(child,kinds[layer])])
                represented[layer].add(id)

        selected=[]
        originals=[]
        displays=[]
        coasts=[]
        for id,p,metric in zip(ids,land,projected_land):
            if min_scale and metric.area < ISLAND_PIXEL_AREA*min_scale**2 and not p.intersects(frame.boundary):
                omitted["land"].append(id)
                continue
            selected.append((id,p))
            originals.append(metric)
        coverage=None
        if tolerance:
            if not s.coverage_is_valid(originals):
                raise ValueError(f"{level}: projected input is not a polygonal coverage")
            coverage=s.coverage_simplify(originals,tolerance)
            if not s.coverage_is_valid(coverage) or s.is_empty(coverage).any():
                raise ValueError(f"{level}: coverage simplification failed")
        for i,(_,p) in enumerate(selected):
            render,shore=visual_land(p,originals[i],frame,tolerance,
                                     coverage[i] if coverage is not None else None)
            displays.append(render)
            coasts.append(shore)
        rolled=set()
        if tolerance:
            starting=contacts(originals)
            while changed:=contacts(displays)-starting:
                for i in {v for pair in changed for v in pair}:
                    displays[i],coasts[i]=visual_land(selected[i][1],originals[i],frame,0)
                    rolled.add(i)
        for (id,_),draw,shore in zip(selected,displays,coasts):
            add("land",id,draw)
            add("coast",id,shore)
        for layer,group in water.items():
            for id,g in group:
                invisible=(g.area<ISLAND_PIXEL_AREA*min_scale**2 if layer=="lakes"
                           else g.length<SHORT_LINE_PIXELS*min_scale)
                if min_scale and invisible:
                    omitted[layer].append(id)
                    continue
                add(layer,id,g.simplify(tolerance,preserve_topology=True) if tolerance else g)
        info=index[level]={"side_m":side,"min_m_per_pixel":min_scale,"coverage_triangle_sqrt_area_m":tolerance,"tiles":{}}
        directory=out/level
        directory.mkdir()
        total_vertices=0
        for (i,j),layers in sorted(buckets.items()):
            filename=f"{i}_{j}.json"
            size,digest=write(directory/filename,dict(layers))
            info["tiles"][f"{i},{j}"]=[filename,size,digest]
            total_vertices+=sum(len(row[1])//2 for features in layers.values() for row in features)
        missing=set(ids)-represented["land"]-set(omitted["land"])
        if missing:
            raise ValueError(f"{level}: land pieces vanished without a display rule: {sorted(missing)[:4]}")
        audit[level]={"tiles":len(buckets),"references":{k:len(v) for k,v in represented.items()},
                      "omitted_counts":{k:len(v) for k,v in omitted.items()},
                      "omitted_ids":dict(omitted),"vertices":total_vertices,"display_contact_fallbacks":len(rolled),
                      "bytes":sum(row[1] for row in info["tiles"].values())}
        print(f"{level}: {len(buckets)} tiles, {total_vertices} vertices",flush=True)
    catalog_size,catalog_hash=write(out/"catalog.json",catalog)
    write(out/"index.json",{
        "schema":SCHEMA,"source_sha256":actual,"source_schema":root["schema"],
        "projection":{"type":"spherical_lcc","radius_m":6371008.8,"central_lon":105,
                      "standard_lat":[25,47],"latitude_origin":36},
        "axis":"east,north","precision_m":.001,"grid_origin":[0,0],
        "geometry":{"land":"closed opaque fill rings","lakes":"closed opaque fill rings",
                    "coast":"physical shoreline paths only","rivers":"centerline paths"},
        "catalog":["catalog.json",catalog_size,catalog_hash],
        "display_rules":{"land_and_lake_min_px2":ISLAND_PIXEL_AREA,"river_min_px":SHORT_LINE_PIXELS,
                         "logic":"read the R1 fine source for authoritative geometry; fine fragments keep all land IDs"},
        "coverage_crs84":root["bounds"],"levels":index})
    write(out/"build-audit.json",audit)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    build(args.candidate,args.output)


