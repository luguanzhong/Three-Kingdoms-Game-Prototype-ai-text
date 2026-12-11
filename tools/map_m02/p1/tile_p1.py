"""Clip P1 display geometry into the R3 Lambert grid without editing logical geometry."""
from collections import defaultdict
from hashlib import sha256
import argparse
import json
from pathlib import Path

import pyogrio
import shapely as s
from shapely.geometry import box
from shapely.ops import transform

from build_basemap import parts, projectors
from network import GEO_WINDOW
from render_projection import RADIUS, N, F, ORIGIN
from tile_build import cells, bounds_of, tile_parts

LEVELS={"overview":(64000,95),"fine":(32000,0)}
FORWARD,_=projectors()
KINDS={"rivers":"LineString","surfaces":"Polygon","classic_lines":"LineString",
       "classic_lakes":"Polygon","questions":"Point"}


def packed(seq):
    return [round(v,3) for pair in seq for v in pair]


def polygon_fragments(geometry,side):
    for i,j in cells(geometry.bounds,side):
        # Use the R3 millimetre grid in the overlay itself. Dense raster holes
        # can share projected vertices and require fixed-precision noding.
        clipped=s.intersection(geometry,box(*bounds_of(i,j,side)),grid_size=.001)
        for g in parts(clipped,"Polygon"):
            yield (i,j),g


def read(path,layer,cols):
    meta,_,geoms,attrs=pyogrio.raw.read(path,layer=layer,columns=cols)
    for geom,values in zip(geoms,zip(*attrs)):
        yield s.from_wkb(geom),dict(zip(meta["fields"],values))


def geometries(candidate,baseline):
    for g,a in read(candidate,"river_reaches",["reach_id","candidate_river_id","mean_discharge",
                                               "flow_model_cls","trace_class"]):
        yield "rivers",a["reach_id"],g,a
    for table in ("lake_surfaces","river_water_surfaces","unclassified_water"):
        for g,a in read(candidate,table,["surface_id","entity_id","semantic_kind","area_km2"]):
            yield "surfaces",a["surface_id"],g,a
    for g,a in read(candidate,"review_locations",["object_id","reason"]):
        yield "questions",a["object_id"]+"/"+a["reason"],g,a
    for label,group in (("r1_rivers","classic_lines"),("r1_lakes","classic_lakes")):
        for g,a in read(baseline,label,["geo_id"]):
            for i,child in enumerate(parts(g,KINDS[group])):
                yield group,f"{label}/{i}",child,{"origin":"R1 fine (Natural Earth)"}


def write_js(path,call,payload):
    raw=(call+"("+json.dumps(payload,ensure_ascii=False,separators=(",",":"),allow_nan=False)+");\n").encode()
    path.write_bytes(raw)
    return {"bytes":len(raw),"sha256":sha256(raw).hexdigest()}


def compile_tiles(candidate,baseline,out):
    out.mkdir(parents=True,exist_ok=True)
    data={level:defaultdict(lambda:defaultdict(list)) for level in LEVELS}
    catalog={}
    tally=defaultdict(lambda:defaultdict(int))
    peak_area_error=defaultdict(float)
    peak_line_drift=defaultdict(float)
    for group,ident,raw,attrs in geometries(candidate,baseline):
        catalog[ident]={k:(float(value) if hasattr(value,"dtype") else value) for k,value in attrs.items()}
        geom=transform(FORWARD,raw)
        kind=KINDS[group]
        for level,(side,cut) in LEVELS.items():
            if level=="overview":
                if group=="rivers" and not attrs["candidate_river_id"] and attrs["mean_discharge"]<2:
                    tally[level]["display_omitted_minor_rivers"]+=1
                    continue
                if group=="surfaces" and not attrs["entity_id"] and attrs["area_km2"]<.16:
                    tally[level]["display_omitted_tiny_water"]+=1
                    continue
            detail=geom.simplify(cut,preserve_topology=True)
            if kind=="Polygon" and not detail.is_valid:
                detail=s.union_all(list(parts(s.make_valid(detail),"Polygon")))
            fragments=[]
            if kind=="Point":
                cell=next(cells(detail.bounds,side))
                data[level][cell][group].append([ident,packed(detail.coords)])
            else:
                each=polygon_fragments(detail,side) if kind=="Polygon" else tile_parts(detail,kind,side)
                for cell,piece in each:
                    tally[level][group]+=1
                    fragments.append(piece)
                    if kind=="Polygon":
                        record=[packed(r.coords) for r in (piece.exterior,*piece.interiors)]
                    else:
                        record=packed(piece.coords)
                    data[level][cell][group].append([ident,record])
                if kind=="Polygon":
                    error=abs(sum(p.area for p in fragments)-detail.area)
                    peak_area_error[level]=max(error,peak_area_error[level])
                    if error>max(.1,detail.length*.002):
                        raise ValueError(f"Area reconstruction failed for {level}/{ident}: {error}")
                elif fragments:
                    delta=max((s.distance(p,detail) for p in fragments),default=0)
                    reconstructed=s.union_all(fragments)
                    drift=s.hausdorff_distance(detail,reconstructed)
                    peak_line_drift[level]=max(drift,delta,peak_line_drift[level])
                    if drift>.005:
                        raise ValueError(f"Cross-tile line exceeded 5 mm for {level}/{ident}: {drift}")
    projection={"radius":RADIUS,"n":N,"f":F,"origin":ORIGIN,"central":105}
    idx={"schema":"sanguo.water-tiles/0.1","projection":projection,
         "bounds":transform(FORWARD,GEO_WINDOW).bounds,"levels":{},"catalog":catalog}
    for level,cellmap in data.items():
        target=out/level
        target.mkdir(exist_ok=True)
        cells_index={}
        for (x,y),groups in sorted(cellmap.items()):
            key=f"{x}_{y}"
            cells_index[key]=write_js(target/(key+".js"),"window.receiveP1Tile",
                                      [level,key,groups])
        idx["levels"][level]={"grid_m":LEVELS[level][0],"tiles":cells_index}
    (out/"index.json").write_text(json.dumps(idx,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    write_js(out/"index.js","window.receiveP1Index",idx)
    report={"schema":idx["schema"],"level_counts":{k:len(v) for k,v in data.items()},
            "data_vertices_policy":"fine preserves stored coordinates to 1mm projection; overview 95m display only",
            "max_area_reconstruction_m2":dict(peak_area_error),
            "max_cross_tile_line_hausdorff_m":dict(peak_line_drift),
            "tile_payload":{k:dict(v) for k,v in tally.items()},
            "display_catalogue_count":len(catalog)}
    (out.parent.parent/"p1-tiles-audit.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("P1 tiles",report,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("candidate","baseline","out"):
        p.add_argument(key,type=Path)
    a=p.parse_args()
    compile_tiles(a.candidate,a.baseline,a.out)
