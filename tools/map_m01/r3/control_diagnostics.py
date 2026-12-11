"""Read-only shoreline section diagnostics and all-sample outlier triage."""
from collections import Counter, defaultdict
import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path

from pyproj import CRS, Geod, __proj_version__
from pyproj.transformer import AreaOfInterest, TransformerGroup
import shapely as s
from shapely.geometry import LineString, Point, box, shape
from shapely.ops import transform

from build_basemap import REGIONS, metrics, parts, projectors
from official_calibration import explicit_conversion, frame_for

ZONES=("Bohai","Shandong","Liaodong","Yangtze-estuary","Hangzhou-bay","Pearl-estuary","Zhoushan-islands")
ZHOUSHAN=(121.75,29.75,123.,30.75)
KNOWN_SHEETS=("F49","F50","H50","H51","I50","I51","J50","J51","K50","K51")
STEP=6500
HALF_SECTION=8000
GEOD=Geod(ellps="WGS84")


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def bounds_for(k):
    return ZHOUSHAN if k=="Zhoushan-islands" else REGIONS[k]


def projected_lines(g):
    forward,_=projectors()
    return [transform(forward,p) for p in parts(g,"LineString")]


def clip_union(source,window,predicate=False):
    if predicate:
        return s.union_all([g.intersection(window) for g in source if g.intersects(window)])
    return source.intersection(window)


def angle_between(a,b):
    ax,ay=a
    bx,by=b
    denom=math.hypot(ax,ay)*math.hypot(bx,by)
    return math.degrees(math.acos(min(1,max(0,abs(ax*bx+ay*by)/denom)))) if denom else 90.


def tangent(l,at):
    a=l.interpolate(max(0,at-350))
    b=l.interpolate(min(l.length,at+350))
    return (b.x-a.x,b.y-a.y)


def crossing(normal,tree,paths,axis):
    hits=[]
    for i in tree.query(normal,predicate="intersects"):
        line=paths[i]
        g=normal.intersection(line)
        if g.length>1e-5:
            return "沿线重合，无法确定交点",None,None,0
        for pt in parts(g,"Point"):
            if not any(pt.distance(x[0])<1 for x in hits):
                hits.append((pt,line))
    if len(hits)!=1:
        return ("无交点" if not hits else "多个交点"),None,None,len(hits)
    pt,line=hits[0]
    theta=angle_between(axis,tangent(line,line.project(pt)))
    return ("单交点且切向相容" if theta<=35 else "岸线切向不相容"),pt,theta,1


def diagnose_sections(ref,ne,initial,revised):
    forward,inverse=projectors()
    out={}
    for name in ZONES:
        w=box(*bounds_for(name))
        sources={
            "official":projected_lines(clip_union(ref,w,True)),
            "NE":projected_lines(ne.intersection(w)),
            "initial":projected_lines(initial.intersection(w)),
            "R1":projected_lines(revised.intersection(w)),
        }
        trees={k:s.STRtree(v) for k,v in sources.items()}
        # Deterministic 6.5 km chainage. Sort by length and bounding box,
        # then space trials before looking at any candidate discrepancy.
        positions=[]
        for line in sorted(sources["official"],key=lambda p:(-p.length,p.bounds)):
            if line.length<2400:
                continue
            offset=min(STEP/2,line.length/2)
            while offset<line.length and len(positions)<24:
                at=line.interpolate(offset)
                if all(at.distance(a)>=STEP for (a,_) in positions):
                    positions.append((at,tangent(line,offset)))
                offset+=STEP
            if len(positions)>=24:
                break
        results=[]
        for j,(center,axis) in enumerate(positions,1):
            x,y=axis
            length=math.hypot(x,y)
            if not length:
                continue
            dx,dy=-y/length*HALF_SECTION,x/length*HALF_SECTION
            normal=LineString([(center.x-dx,center.y-dy),(center.x+dx,center.y+dy)])
            row={"section":f"{name}-{j:02d}","official_center_crs84_approx":inverse(center.x,center.y),
                 "endpoints_crs84":[inverse(*p) for p in normal.coords],"data":{}}
            for k,tree in trees.items():
                reason,pt,angle,count=crossing(normal,tree,sources[k],axis)
                value={"status":reason,"angle_degrees":angle,"intersection_count":count}
                if pt is not None:
                    value["xy"]=inverse(pt.x,pt.y)
                    value["ground_delta_m"]=GEOD.inv(*row["official_center_crs84_approx"],*value["xy"])[2]
                row["data"][k]=value
            primary=("official","R1","NE")
            row["credible_geometry_match"]=all(row["data"][k]["status"]=="单交点且切向相容" for k in primary)
            row["identity_status"]="断面几何供诊断，未由独立影像或测量核认地物"
            row["role"]="diagnostic only; never used to change geometry"
            results.append(row)
        passing=[r["data"]["R1"]["ground_delta_m"] for r in results if r["credible_geometry_match"]]
        out[name]={"attempts":len(results),"geometrically_matching_three_sources":len(passing),
                   "certified_controls":0,"diagnostic_distances":metrics(passing),"sections":results}
    return out


def triage(path,reference,out):
    forward,_=projectors()
    registry={"river_surface":[shape(v["geometry"]) for v in reference.get("river_surface",[])],
              "official_river_axis":[shape(v["geometry"]) for key in ("river:长江","river:黄河")
                                     for v in reference.get(key,[])]}
    trees={k:s.STRtree([transform(forward,g) for g in v]) for k,v in registry.items()}
    tile_seams=s.union_all([frame_for(t).boundary for t in KNOWN_SHEETS])
    criteria=defaultdict(Counter)
    totals=Counter()
    source_count=0
    with gzip.open(path,"rt",encoding="utf-8",newline="") as input_stream, gzip.open(
            out,"wt",encoding="utf-8",newline="") as output_stream:
        read_rows=csv.DictReader(input_stream)
        fieldnames=[*read_rows.fieldnames,"r3_classification","r3_flags","attribution_confidence"]
        writer=csv.DictWriter(output_stream,fieldnames=fieldnames)
        writer.writeheader()
        for row in read_rows:
            source_count+=1
            z=row["region_or_object"]
            if z not in ZONES:
                continue
            key=(z,row["group"],row["direction"])
            totals[key]+=1
            if float(row["ground_m"])<=10000:
                continue
            a,b=[Point(float(row[x]),float(row[y])) for x,y in (
                ("lon","lat"),("nearest_lon","nearest_lat"))]
            flags=[]
            for name,tree in trees.items():
                if any(tree.query(Point(*forward(p.x,p.y)),predicate="dwithin",distance=1000).size for p in (a,b)):
                    flags.append(name)
            if any(p.distance(tile_seams)<.0025 for p in (a,b)):
                flags.append("near_1m_sheet_grid")
            w=box(*bounds_for(z))
            if any(p.distance(w.boundary)<.0025 for p in (a,b)):
                flags.append("near_local_window")
            if any(flag in flags for flag in registry):
                provisional="near_other_official_hydrographic_class"
            elif "near_1m_sheet_grid" in flags or "near_local_window" in flags:
                provisional="edge_proximity_check_required"
            else:
                provisional="unpaired_coverage_or_definition_or_epoch"
            criteria[key][provisional]+=1
            writer.writerow({**row,"r3_classification":provisional,
                             "r3_flags":";".join(flags),"attribution_confidence":"spatial indicator only"})
    return {
        "original_sample_rows":source_count,"original_sample_sha256":sha(path),
        "triage_rule":">10000 ground m, all A/B/C/C_fine/E directions preserved for seven regions; original archive kept intact",
        "by_series":[{"area":key[0],"group":key[1],"direction":key[2],"n":value,
                      "outlier_count":sum(criteria[key].values()),"flags":dict(criteria[key])} for key,value in sorted(totals.items())],
        "unconfirmed_causes":["same-feature displacement without reviewed pair","survey vintage/tide/reclamation",
                              "tile seam defect rather than proximity","source datum realization and epochs"],
    }


def crs_note():
    a=AreaOfInterest(108,20,126,44)
    op=explicit_conversion()
    fields={}
    for dest in ("EPSG:4326","OGC:CRS84"):
        group=TransformerGroup(CRS(4490),dest,always_xy=True,area_of_interest=a,allow_ballpark=False)
        fields[dest]={"strict_operations":[[t.description,t.accuracy] for t in group.transformers],
                      "unavailable":[v.name for v in group.unavailable_operations]}
    changes=[]
    for lon in range(108,127):
        for lat in range(20,45):
            xy=op(lon,lat)
            changes.append(GEOD.inv(lon,lat,*xy)[2])
    forward,inverse=projectors()
    projection=max(GEOD.inv(lon,lat,*inverse(*forward(lon,lat)))[2] for lon in range(73,137)
                   for lat in range(18,56))
    return {"PROJ":__proj_version__,"operations":fields,"ellipsoid_only_test_points":len(changes),
            "ellipsoid_only_max_shift_m":max(changes),"regional_frame_error":"not certified",
            "candidate_LCC_round_trip_grid_2432_points_max_ground_m":projection}


def main(a):
    r1=read(a.r1)
    world=read(a.initial)
    ne=read(a.ne)
    ref=read(a.reference)
    calibration=read(a.calibration)
    reference=[shape(v["geometry"]) for v in ref["coast"]]
    sections=diagnose_sections(reference,shape(ne["levels"]["fine"]["coast"]),
                               shape(world["levels"]["medium"]["coast"]),shape(r1["levels"]["medium"]["coast"]))
    a.local.mkdir(parents=True,exist_ok=True)
    controlled={
        "status":"official shoreline diagnostics with a third cartographic comparison; no independently surveyed identity/accuracy",
        "reference":{"name":"Official FileGDB HYDL GB250200","product":"1:1m 2021, 2019 overall vintage",
                     "input_CRS":"CGCS2000","measurement_CRS":"CRS84 via R2 ellipsoid-only trial",
                     "survey_controls":0,"coordinate_epoch_of_features":"unknown"},
        "third_source":"Natural Earth physical land/coast 5.1.1; C medium GSHHG 2.3.7",
        "independent_validation_count":0,"fitting_count":0,
        "purpose":"diagnosis only","spacing_m":STEP,"cross_section_half_length_projected_m":HALF_SECTION,
        "sections":sections,
        "existing_named_checks":{"transects":calibration["transects"],"islands":calibration["islands"]},
    }
    (a.local/"control-sections.json").write_text(json.dumps(controlled,ensure_ascii=False,indent=2),encoding="utf-8")
    top=triage(a.samples,ref,a.local/"outliers-r3.csv.gz")
    maxima={}
    for zone in ZONES:
        maxima[zone]=calibration["coast"][zone]["variants"]["C_R1_medium"]
    result={"sections_summary":{k:{name:v for name,v in row.items() if name!="sections"} for k,row in sections.items()},
            "triage":top,"crs":crs_note(),"protected_r1_sha256":sha(a.r1),"r2_unfiltered_maxima":maxima}
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print({k:(v["attempts"],v["geometrically_matching_three_sources"]) for k,v in sections.items()},flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("r1","initial","ne","reference","calibration","samples","local","output"):
        parser.add_argument("--"+name,required=True,type=Path)
    main(parser.parse_args())
