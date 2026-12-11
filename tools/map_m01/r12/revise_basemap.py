"""R1: derive indexed display levels from the frozen M0.1 fine geometry."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import shapely as s
from shapely.geometry import LineString, MultiPolygon, Polygon, mapping, shape, box
from shapely.ops import transform as map_geometry
from pyproj import Geod

from build_basemap import R, distance, fingerprint, parts, projectors, write_json

# Global spherical LCC minimum relative to the maximum WGS84 curvature radius.
def minimum_scale():
    p1, p2 = map(math.radians, (25, 47))
    n = math.log(math.cos(p1)/math.cos(p2))/math.log(
        math.tan(math.pi/4+p2/2)/math.tan(math.pi/4+p1/2))
    latitude = math.asin(n)
    rho = R*math.cos(p1)/n*(math.tan(math.pi/4+p1/2)/math.tan(math.pi/4+latitude/2))**n
    return n*rho/math.cos(latitude)/6399593.626


def component_id(polygon):
    return "L-" + hashlib.sha256(s.to_wkb(s.normalize(polygon), byte_order=1)).hexdigest()[:24]


def ring_candidate(ring, bounds, tolerance, forward):
    old = list(ring.coords)
    pins = [0]
    w, south, e, north = bounds
    for i, (x, y) in enumerate(old[1:-1], 1):
        if min(abs(x-w), abs(x-e), abs(y-south), abs(y-north)) <= 1e-9:
            pins.append(i)
    pins.append(len(old)-1)
    result = []
    for i, j in zip(pins, pins[1:]):
        chunk = old[i:j+1]
        if len(chunk)>2:
            projected = [forward(*pt) for pt in chunk]
            lookup = dict(zip(projected, chunk))
            kept = LineString(projected).simplify(tolerance, preserve_topology=False)
            chunk = [lookup[xy] for xy in kept.coords]
        result.extend(chunk[:-1])
    return result + [old[-1]]


def contacts(polygons):
    geoms=np.asarray(polygons,dtype=object)
    left,right=s.STRtree(geoms).query(geoms)
    unique=left<right
    left,right=left[unique],right[unique]
    s.prepare(geoms)
    count=s.get_num_coordinates(geoms)
    swap=count[left]<count[right]
    hits=s.intersects(geoms[np.where(swap,right,left)],geoms[np.where(swap,left,right)])
    return set(zip(left[hits].tolist(),right[hits].tolist()))


def derive(polygons, bounds, tolerance, forward):
    before = contacts(polygons)
    # Components touching at points or lines retain those exact relationships.
    anchored = {i for pair in before for i in pair}
    result = []
    fallback = set()
    for i,p in enumerate(polygons):
        if i in anchored:
            result.append(p)
            continue
        rings = [ring_candidate(r,bounds,tolerance,forward) for r in (p.exterior,*p.interiors)]
        q = Polygon(rings[0],rings[1:]) if all(len(r)>=4 for r in rings) else Polygon()
        if q.is_empty or not q.is_valid or len(q.interiors)!=len(p.interiors):
            q = p
            fallback.add(i)
        result.append(q)
    while after := contacts(result)-before:
        for i in {index for pair in after for index in pair}:
            result[i]=polygons[i]
            fallback.add(i)
    if contacts(result)!=before or not MultiPolygon(result).is_valid:
        raise ValueError("Land topology changed during simplification")
    return result, fallback


def coast(land, frame):
    return s.normalize(land.boundary.difference(frame))


def component_metrics(original, reduced, ids):
    reductions=[]
    geod=Geod(ellps="WGS84")
    for identifier,a,b in zip(ids, original,reduced):
        changed = not a.equals_exact(b,0)
        signed_a=abs(geod.geometry_area_perimeter(s.orient_polygons(a))[0])
        signed_b=abs(geod.geometry_area_perimeter(s.orient_polygons(b))[0])
        reductions.append([identifier,len(a.interiors),len(b.interiors),round(signed_a,4),round(signed_b,4),changed])
    return reductions


def compare_lines(a,b,spacing):
    forward,inverse=projectors()
    am,bm=[map_geometry(forward,g) for g in (a,b)]
    ab,ba=distance(am,bm,inverse,spacing),distance(bm,am,inverse,spacing)
    if ab is None or ba is None:
        return {"forward":ab,"reverse":ba,"ground_upper_m":None}
    upper=max(ab["max_m"],ba["max_m"])+spacing/2+.001
    return {"forward":ab,"reverse":ba,"upper_projected_m":round(upper,3),
            "ground_upper_m":round(upper/minimum_scale(),3),"spacing_m":spacing}


def legacy_topology(source, original, ids):
    old_levels=source["levels"]
    overview=list(parts(shape(old_levels["overview"]["land"]),"Polygon"))
    tree=s.STRtree(overview)
    geod=Geod(ellps="WGS84")
    absent=[]
    unmatched=[]
    merges={}
    splits=[]
    positive=lambda a,b:a.intersection(b).area>0
    for i,p in enumerate(original):
        hits=[int(k) for k in tree.query(p,predicate="intersects") if positive(p,overview[k])]
        if not hits:
            absent.append({"id":ids[i],"lonlat":list(p.representative_point().coords)[0],
                           "area_m2":abs(geod.geometry_area_perimeter(s.orient_polygons(p))[0]),
                           "touches_frame":p.intersects(box(*source["bounds"]).boundary),
                           "nearest_overview_m": geod.inv(*p.representative_point().coords[0],
                                *overview[int(tree.nearest(p))].representative_point().coords[0])[2]})
        if len(hits)>1:
            splits.append(ids[i])
        for k in hits:
            merges.setdefault(k,[]).append(ids[i])
    for k,p in enumerate(overview):
        if k not in merges:
            unmatched.append(list(p.representative_point().coords)[0])
    holes=[]
    for p in parts(shape(old_levels["medium"]["land"]),"Polygon"):
        for ring in p.interiors:
            h=Polygon(ring)
            holes.append({"lonlat":list(h.centroid.coords)[0],
                          "area_m2":abs(geod.geometry_area_perimeter(s.orient_polygons(h))[0])})
    return {"fine_without_positive_area_match":absent,
            "overview_without_positive_area_match":unmatched,
            "fine_matching_multiple_overview":splits,
            "overview_matching_multiple_fine":[m for m in merges.values() if len(m)>1],
            "medium_holes":holes}


def build(source_path,out,skip_measure=False):
    source=json.loads(source_path.read_text(encoding="utf-8-sig"))
    bounds=source["bounds"]
    forward,_=projectors()
    frame=box(*bounds).boundary
    old=source["levels"]
    fine=old["fine"]
    original=list(parts(shape(fine["land"]),"Polygon"))
    ids=[component_id(p) for p in original]
    if len(set(ids))!=len(ids):
        raise ValueError("Duplicate land identity")
    measures={"before":legacy_topology(source,original,ids),
              "geodesic_scale_lower":minimum_scale(),"levels":{}}
    print("R1 source indexed",flush=True)
    levels={"fine":fine}
    parent=original
    for label,tolerance in (("medium",115),("overview",1250)):
        print("R1 deriving "+label,flush=True)
        reduced,fallback=derive(parent,bounds,tolerance,forward)
        parent=reduced
        land=MultiPolygon(reduced)
        shore=coast(land,frame)
        if not shore.is_valid:
            raise ValueError("Invalid derived coast")
        levels[label]={"land":mapping(land),"coast":mapping(shore),
                       "rivers":old[label]["rivers"],"lakes":old[label]["lakes"]}
        row=measures["levels"][label]={
            "tolerance_projected_m":tolerance,"simplification_input":"fine" if label=="medium" else "medium","polygons":len(reduced),
            "holes":sum(len(p.interiors) for p in reduced),"contacts":len(contacts(reduced)),
            "coast_exact_from_land":True,"valid":True,
            "fallback_ids":[ids[i] for i in sorted(fallback)],
            "components_columns":["id","holes_fine","holes_lod","area_fine_m2","area_lod_m2","changed"],
            "components":component_metrics(original,reduced,ids)}
        if not skip_measure:
            print("R1 measuring "+label,flush=True)
            spacing=100 if label=="medium" else 800
            row["coast_error"]=compare_lines(shape(fine["coast"]),shore,spacing)
            if label=="medium":
                row["land_error"]=compare_lines(shape(fine["land"]).boundary,land.boundary,spacing)
        print("R1 built "+label,flush=True)
    for label,level in levels.items():
        measures["levels"].setdefault(label,{})["vertices"]={
            key:int(s.get_num_coordinates(shape(value))) for key,value in level.items()}
    measures["fine_contacts"]=len(contacts(original))
    measures["fine_holes"]=sum(len(p.interiors) for p in original)
    measures["before_sizes"]={label:{key:int(s.get_num_coordinates(shape(geom))) for key,geom in layers.items()}
                              for label,layers in old.items()}
    out.mkdir(parents=True,exist_ok=True)
    write_json(out/"candidate-r1.json",{
        **source,"schema":"sanguo.physical-basemap/0.2","mode":"GSHHG 2.3.7 / M0.1-R1",
        "parent_sha256":fingerprint(source_path),
        "component_ids":ids,"levels":levels,
        "land_semantics":{"authoritative_level":"fine","ocean":"inside frame, outside marine land",
                          "inland_water":"separate reference overlay, not a full inland water mask",
                          "river_surface":"unknown except separately classified reference",
                          "nested_inland":"GSHHG L2 lake, L3 island in lake, L4 pond in island; not integrated",
                          "outside_frame":"unknown"},
    })
    measures["candidate_sha256"]=fingerprint(out/"candidate-r1.json")
    measures["candidate_bytes"]=(out/"candidate-r1.json").stat().st_size
    write_json(out/"topology-r1.json",measures)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--skip-measure",action="store_true",help="only for test and hash-repeat builds")
    args=p.parse_args()
    build(args.source,args.out,args.skip_measure)


