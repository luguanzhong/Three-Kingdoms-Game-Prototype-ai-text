"""Parse and compare locally authorized 1:1m official FileGDB references."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

import numpy as np
import pyogrio
from pyproj import CRS, Geod, Transformer
from pyproj.transformer import TransformerGroup
import shapely as s
from shapely.geometry import LineString, Point, Polygon, box, mapping, shape
from shapely.ops import polygonize, transform

from build_basemap import REGIONS, collect, line_sample, metrics, parts, projectors, write_json

COAST_CODE = 250200
OFFICIAL_IDS = {"长江":"FB010001","黄河":"DB010001","鄱阳湖":"FJ00481L"}
NAMES = {"Yangtze": "长江", "Huang": "黄河", "Poyang Hu": "鄱阳湖", "Dongting Hu": "洞庭湖"}
EXTRA = {
    "Bohai-all": (117,36,125,41.5),
    "Yangtze-Hangzhou":(120.1,29.7,123.0,32.5),
    "Zhoushan-islands":(121.75,29.75,123,30.75),
    "Dalian-islands":(121,38.6,123.5,39.7),
}
ISLANDS = {"崇明岛","长兴岛","横沙岛","舟山岛","岱山岛","大长山岛","小长山岛","南澳岛","上川岛","下川岛","东海岛","龙穴岛","淇澳岛","内伶仃岛","大屿山"}
CONTROL_TRANSECTS = {
    "Liaodong-south-tip": ((121.20,38.61),(121.20,38.86)),
    "Shandong-east-headland": ((122.45,37.40),(122.85,37.40)),
    "Bohai-west-shore": ((117.45,38.80),(118.08,38.80)),
    "Hangzhou-bay-south-bank": ((121.17,30.11),(121.17,30.37)),
    "Pearl-estuary-east-bank": ((113.78,22.55),(114.09,22.55)),
}

# Explicit local research operation, no published Helmert parameters or epoch.
TO_ECEF = "+proj=pipeline +step +proj=unitconvert +xy_in=deg +xy_out=rad +step +proj=cart +ellps=GRS80"
FROM_ECEF = "+proj=pipeline +step +inv +proj=cart +ellps=WGS84 +step +proj=unitconvert +xy_in=rad +xy_out=deg"
PIPELINE = [TO_ECEF,FROM_ECEF]


def explicit_conversion():
    # Independent stages keep the small ellipsoid mapping explicit even
    # when PROJ would otherwise optimize a concatenated chain to noop.
    direct=Transformer.from_pipeline(TO_ECEF)
    inverse=Transformer.from_pipeline(FROM_ECEF)
    def convert(x,y,z=None):
        h=np.zeros_like(x,dtype=float)
        lx,ly,_=inverse.transform(*direct.transform(x,y,h))
        return lx,ly
    return convert


def frame_for(tile):
    if len(tile)!=3 or tile[0] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" or not tile[1:].isdigit():
        raise ValueError(f"Invalid sheet identifier {tile}")
    w=int(tile[1:])*6-186
    t=(ord(tile[0])-65)*4
    return box(w,t,w+6,t+4)


def verify_crs(wkt):
    crs=CRS.from_user_input(wkt)
    ellipsoid=crs.ellipsoid
    if not crs.is_geographic or abs(ellipsoid.semi_major_metre-6378137)>.001 or abs(
            ellipsoid.inverse_flattening-298.257222101)>1e-6 or (
            "CGCS" not in crs.name.upper() and crs.to_epsg()!=4490):
        raise ValueError(f"Unexpected official CRS: {crs.name}")
    return crs


def load_official(root):
    report={"sheets":{},"crs_operation":{}}
    features=defaultdict(list)
    convert=explicit_conversion()
    seeded=False
    for path in sorted(root.rglob("*.gdb")):
        if not any(path.glob("*.gdbtable")):
            continue
        tile=path.stem
        frame=frame_for(tile)
        row={"frame":frame.bounds,"layers":{}}
        report["sheets"][tile]=row
        for layer,kind in pyogrio.list_layers(path):
            info=pyogrio.read_info(path,layer=layer)
            row["layers"][layer]={"geometry":kind,"features":info["features"],"metadata":info["layer_metadata"],
                                   "bounds":info["total_bounds"],"fields":info["fields"].tolist(),"crs":info["crs"]}
            if layer not in ("HYDL","HYDA","BOUL","BOUP","AANP"):
                continue
            crs=verify_crs(info["crs"])
            if not seeded:
                group=TransformerGroup(CRS(4490),"OGC:CRS84",always_xy=True,allow_ballpark=False)
                report["crs_operation"]={
                    "source":crs.to_wkt(),"equivalent_authority_datum":"CGCS2000 (EPSG:4490)",
                    "target":"OGC:CRS84","catalogue_candidates":[[t.description,t.accuracy] for t in group.transformers],
                    "used_pipeline":PIPELINE,"accuracy_m":None,
                    "limitation":"zero geocentric translation, height 0, no epoch or realization correction; exploratory consistency only",
                }
                seeded=True
            cols=([c for c in ("GB","HYDC","NAME","CLASS","BNO") if c in info["fields"]])
            meta,_,raw, arrays=pyogrio.raw.read(path,layer=layer,columns=cols)
            cols=meta["fields"].tolist()
            codes=Counter()
            discard=Counter()
            for data,values in zip(raw,zip(*arrays)):
                item=dict(zip(cols,values))
                code=int(item.get("GB",0))
                codes[code]+=1
                if not data:
                    discard["empty_wkb"]+=1
                    continue
                name=item.get("NAME") or item.get("BNO") or ""
                category=None
                if layer=="HYDL" and code==COAST_CODE:
                    category="coast"
                elif layer=="BOUL" and code==COAST_CODE:
                    category="boundary_coast_duplicate"
                elif layer=="HYDL" and name in ("长江","黄河"):
                    if code==210400 and item.get("HYDC")==OFFICIAL_IDS[name]:
                        category="river:"+name
                    else:
                        discard["same_name_other_water_id"]+=1
                elif layer=="HYDA" and name in ("鄱阳湖","洞庭湖") and code==230101 and (name not in OFFICIAL_IDS or item.get("HYDC")==OFFICIAL_IDS[name]):
                    category="lake:"+name
                elif layer=="HYDA" and code==250100:
                    category="marine_area"
                elif layer=="HYDA" and code in (210101,210200,210300):
                    category="river_surface"
                elif layer=="BOUP" and code==620600:
                    category="maritime_boundary_point"
                elif layer=="AANP" and name in ISLANDS:
                    category="island_name_point"
                if category is None:
                    continue
                g=s.from_wkb(data)
                if g.is_empty or g.length<1e-9 and g.geom_type not in ("Point","MultiPoint"):
                    discard["empty_or_under_1e-9_degree"]+=1
                    continue
                if not g.is_valid:
                    discard["invalid_repaired"]+=1
                    g=s.make_valid(g)
                g=transform(convert,g)
                features[category].append((tile,name,g))
            row["layers"][layer]["code_counts"]={str(k):v for k,v in sorted(codes.items())}
            row["layers"][layer]["quality_flags"]=dict(discard)
    return report,features


def merged(rows,kind):
    return s.normalize(s.union_all([p for _,_,g in rows for p in parts(g,kind)]))


def directed(a,b,forward,inverse,writer,key):
    if a.is_empty or b.is_empty:
        return None
    am,bm=[transform(forward,g) for g in (a,b)]
    samples=list(line_sample(am,1000))
    segments=[]
    for line in parts(bm,"LineString"):
        coords=list(line.coords)
        segments.extend(LineString(coords[i:i+65]) for i in range(0,len(coords)-1,64))
    if not segments or not samples:
        return None
    tree=s.STRtree(segments)
    indexes,_=tree.query_nearest(samples,all_matches=False,return_distance=True)
    by_sample=np.argsort(indexes[0])
    nearest=s.get_point(s.shortest_line(samples,np.asarray(segments,dtype=object)[indexes[1][by_sample]]),1)
    geod=Geod(ellps="WGS84")
    found=[]
    for p,q in zip(samples,nearest):
        xy=inverse(p.x,p.y)
        target=inverse(q.x,q.y)
        metres=geod.inv(*xy,*target)[2]
        writer.writerow([*key,*xy,*target,round(metres,3)])
        found.append((metres,xy,target))
    row=metrics([m for m,_,_ in found])
    _,row["max_lonlat"],row["nearest_lonlat"]=max(found)
    row["length_lcc_km"]=round(am.length/1000,3)
    return row


def old_water(data, label, kind):
    cls=LineString if kind=="river" else Polygon
    return s.union_all([cls(item["点"]) for item in data["水系"] if item["名"]==label])


def named_ne(path, label):
    from measure_named_water import named_shapes
    return s.union_all([g for _,g in named_shapes(path,(label,))])


def compare(input_root, official, report, restricted, out):
    restricted.mkdir(parents=True, exist_ok=True)
    old=json.loads(input_root["old"].read_text(encoding="utf-8"))
    initial=json.loads(input_root["initial"].read_text(encoding="utf-8"))
    revised=json.loads(input_root["revised"].read_text(encoding="utf-8"))
    forward,inverse=projectors()
    coast_rows=official["coast"]
    offic_coast=merged(coast_rows,"LineString")
    duplicate=merged(official["boundary_coast_duplicate"],"LineString")
    geos={
        "A_old":s.union_all([LineString(l) for l in old["底图"]["海岸线"]]),
        "B_initial_medium":shape(initial["levels"]["medium"]["coast"]),
        "C_R1_medium":shape(revised["levels"]["medium"]["coast"]),
        "C_R1_fine":shape(revised["levels"]["fine"]["coast"]),
    }
    if initial["levels"]["fine"]!=revised["levels"]["fine"]:
        raise ValueError("R1 altered authoritative fine geometry")
    if "control" in input_root:
        control=json.loads(input_root["control"].read_text(encoding="utf-8"))
        geos["E_NE_physical"]=shape(control["levels"]["fine"]["coast"])
    reg={**{k:v for k,v in REGIONS.items() if k not in ("Yangtze-mid","Yellow-River","Poyang-Dongting")},
         **EXTRA}
    footprint=s.union_all([frame_for(sheet) for sheet in report["sheets"]])
    data={"crs_operation":report["crs_operation"],"sample_spacing_lcc_m":1000,
          "metric":"WGS84 geodesic to LCC-nearest point, equal samples along each segment",
          "coast":{},"named_water":{},"transects":{},"seams":[]}
    with gzip.open(restricted/"samples.csv.gz","wt",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(("region_or_object","group","direction","lon","lat","nearest_lon","nearest_lat","ground_m"))
        for k,bounds in reg.items():
            window=box(*bounds)
            covered=window.intersection(footprint)
            if not covered.area:
                continue
            required=sorted({f"{chr(65+lat)}{lon:02}" for lat in range(22) for lon in range(1,61)
                             if frame_for(f"{chr(65+lat)}{lon:02}").intersection(window).area>0})
            target=offic_coast.intersection(covered)
            row=data["coast"][k]={"sheets_missing":[tile for tile in required if tile not in report["sheets"]],
                  "sheet_box_coverage_fraction":covered.area/window.area,
                  "official_coast_features_intersecting":sum(g.intersects(covered) for _,_,g in coast_rows),
                  "variants":{}}
            for key,value in geos.items():
                source=value.intersection(covered)
                row["variants"][key]={
                    "map_to_official":directed(source,target,forward,inverse,writer,(k,key,"map_to_official")),
                    "official_to_map":directed(target,source,forward,inverse,writer,(k,key,"official_to_map")),
                }
        for label,name in NAMES.items():
            kind="river" if label in ("Yangtze","Huang") else "lake"
            geom="LineString" if kind=="river" else "Polygon"
            rows=official[kind+":"+name]
            official_geom=merged(rows,geom)
            details=data["named_water"][name]={"tiles_with_object":sorted({t for t,_,_ in rows}),"official_hydc":OFFICIAL_IDS.get(name),"variants":{}}
            if official_geom.is_empty:
                continue
            envelope=s.union_all([frame_for(t) for t,_,_ in rows])
            ref=official_geom if kind=="river" else official_geom.boundary
            values={"A_old":old_water(old,label,kind),"B_C_shared_NE_input":named_ne(input_root[kind+"s"],label)}
            for key,value in values.items():
                clipped=(value if kind=="river" else value.boundary).intersection(envelope)
                details["variants"][key]={
                    "map_to_official":directed(clipped,ref,forward,inverse,writer,(name,key,"map_to_official")),
                    "official_to_map":directed(ref,clipped,forward,inverse,writer,(name,key,"official_to_map")),
                }
        # Pair an island through a named official annotation only when both
        # water-enclosed polygons contain it and substantially overlap.
        official_islands=list(polygonize(offic_coast))
        land_sources={
            "A_old":s.union_all([s.make_valid(Polygon(v)) for v in [old["底图"]["中国轮廓"],*old["底图"]["岛屿"].values()]]),
            "B_initial_medium":shape(initial["levels"]["medium"]["land"]),
            "C_R1_medium":shape(revised["levels"]["medium"]["land"]),
        }
        local_land={k:list(parts(g,"Polygon")) for k,g in land_sources.items()}
        island_trees={k:s.STRtree(v) for k,v in local_land.items()}
        official_tree=s.STRtree(official_islands)
        data["islands"]={}
        for tile,name,anchor in official["island_name_point"]:
            anchors=list(parts(anchor,"Point"))
            if not anchors:
                continue
            anchor=anchors[0]
            row=data["islands"][f"{tile}/{name}"]={"variants":{}}
            ref_ids=official_tree.query(anchor,predicate="within")
            ref=min((official_islands[i] for i in ref_ids),key=lambda g:g.area,default=None)
            if ref is None:
                row["status"]="no closed official shoreline containing named point"
                continue
            for key,tree in island_trees.items():
                match=tree.query(anchor,predicate="within")
                if len(match)!=1:
                    row["variants"][key]={"status":"named anchor outside source land or ambiguous"}
                    continue
                poly=local_land[key][match[0]]
                overlap=poly.intersection(ref).area / max(poly.area,ref.area)
                if overlap < .5:
                    row["variants"][key]={"status":"not a matching closed island","overlap_ratio":overlap}
                    continue
                am,bm=[g.centroid for g in (poly,ref)]
                row["variants"][key]={"overlap_ratio":overlap,
                    "centroid_ground_m":Geod(ellps="WGS84").inv(am.x,am.y,bm.x,bm.y)[2],
                    "map_to_official":directed(poly.boundary,ref.boundary,forward,inverse,writer,(name,key,"map_to_official")),
                    "official_to_map":directed(ref.boundary,poly.boundary,forward,inverse,writer,(name,key,"official_to_map"))}
        for name,ends in CONTROL_TRANSECTS.items():
            line=LineString(ends)
            hits=lambda g:list(parts(g.intersection(line),"Point"))
            ref=hits(offic_coast)
            row=data["transects"][name]={"ends":ends,"official_intersections":len(ref),"variants":{}}
            for key,value in geos.items():
                p=hits(value)
                dist=Geod(ellps="WGS84").inv(*ref[0].coords[0],*p[0].coords[0])[2] if len(p)==len(ref)==1 else None
                row["variants"][key]={"intersections":len(p),"ground_m":dist,
                    "classification":"unique geometric cross section, feature identity still needs visual check" if dist is not None else "ambiguous or absent"}
    for a in sorted(report["sheets"]):
        for b in sorted(report["sheets"]):
            if a>=b:
                continue
            seam=frame_for(a).boundary.intersection(frame_for(b).boundary)
            if seam.length<=0:
                continue
            sa=merged([r for r in coast_rows if r[0]==a],"LineString")
            sb=merged([r for r in coast_rows if r[0]==b],"LineString")
            a_hits=sa.intersection(seam.buffer(.00001))
            b_hits=sb.intersection(seam.buffer(.00001))
            distances=[]
            if not a_hits.is_empty and not b_hits.is_empty:
                am,bm=[transform(forward,g) for g in (a_hits,b_hits)]
                distances=[round(am.distance(bm),3)]
            data["seams"].append({"sheets":[a,b],"coast_near_seam":[not a_hits.is_empty,not b_hits.is_empty],
                                  "nearest_gap_projected_m":distances[0] if distances else None})
    data["counts"]={k:len(v) for k,v in sorted(official.items())}
    data["hy_vs_boul_coast_length_degrees"]=[offic_coast.length,duplicate.length]
    write_json(out/"calibration.json",data)
    local={k:[{"tile":t,"name":n,"geometry":mapping(g)} for t,n,g in v]
           for k,v in official.items() if k!="boundary_coast_duplicate"}
    write_json(restricted/"reference-geometry.json",local)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("tiles","restricted","out","old","initial","revised","rivers","lakes"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--control",type=Path)
    args=p.parse_args()
    report,official=load_official(args.tiles)
    write_json(args.out/"office-layers.json",report)
    inputs={k:getattr(args,k) for k in ("old","initial","revised","rivers","lakes")}
    if args.control:
        inputs["control"]=args.control
    compare(inputs,official,report,args.restricted,args.out)


if __name__=="__main__":
    main()





