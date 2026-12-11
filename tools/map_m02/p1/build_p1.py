"""Build the P1 candidate and keep all official geometry and per-point measurements separate."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sqlite3

import numpy as np
import pyogrio
import shapely as s
from shapely.geometry import MultiLineString, Polygon, MultiPolygon, box, shape

from build_basemap import collect, parts
from h49_water import NE_SHAS, R1_SHA, TARGETS, area_km2, compare_pair, length_km, natural_earth, ne_match, save, sha
from hydro_match import (H49_FOOTPRINT, RIVERS, RIVER_IDS, SYSTEM_REFS,
                         classify_surfaces, official_groups, route_corridor)
from network import COMPARE, GEO_WINDOW, SOURCE, STUDY, build_graph, load_rivers, walk
from vectorize_water import SURFACE

ENTITIES=(
    ("lake-system-dongting","洞庭湖","Dongting Hu|Dongting Lake","lake_system",None,
     "湖南省政府东南西三湖划分；连通水面跨多个湖区"),
    ("lake-dongting-east","东洞庭湖","East Dongting","lake_sector","lake-system-dongting",
     "R3 实地采样点与 NE 644；ESA 湖区分界待核"),
    ("lake-dongting-south","南洞庭湖","South Dongting","lake_sector","lake-system-dongting",
     "东南湖、万子湖和横岭湖；ESA 湖区分界待核"),
    ("lake-dongting-west","西洞庭湖","West Dongting","lake_sector","lake-system-dongting",
     "目平湖、七里湖；ESA 湖区分界待核"),
    ("lake-muping","目平湖","Muping","lake_part","lake-dongting-west","湖南省政府湖区划分"),
    ("lake-qili","七里湖","Qili","lake_part","lake-dongting-west","湖南省政府湖区划分"),
    ("lake-dongnan","东南湖","Dongnan","lake_part","lake-dongting-south","公开行洪通道描述"),
    ("lake-wanzi","万子湖","Wanzi","lake_part","lake-dongting-south","公开行洪通道描述"),
    ("lake-hengling","横岭湖","Hengling","lake_part","lake-dongting-south","公开行洪通道描述"),
    ("lake-datong","大通湖","Datong Lake","independent_lake",None,"R3 实地水质断面与 NE 725"),
    ("lake-honghu","洪湖","Hong Hu|Hong Lake","independent_lake",None,"R3 NE 584 同名及 H49 名点"),
)
ENTITY_BY_NAME={row[1]:row[0] for row in ENTITIES}


def geojson(path):
    return json.loads(path.read_bytes())


def dump_gpkg(path,layers,attributes):
    if path.exists():
        raise FileExistsError(path)
    for name, kind, rows in layers:
        if not rows:
            continue
        cols=[key for key in rows[0] if key!="geometry"]
        arrays=[]
        for name0 in cols:
            values=[row.get(name0) for row in rows]
            supplied=[x for x in values if x is not None]
            if supplied and all(isinstance(x,(int,np.integer)) for x in supplied) and len(supplied)==len(values):
                array=np.asarray(values,dtype=np.int64)
            elif supplied and all(isinstance(x,(int,float,np.number)) for x in supplied):
                array=np.asarray(values,dtype=float)
            else:
                array=np.asarray(values,dtype=object)
            arrays.append(array)
        pyogrio.raw.write(path, geometry=np.asarray([s.to_wkb(row["geometry"]) for row in rows],dtype=object),
                          field_data=arrays,fields=cols,layer=name,driver="GPKG",geometry_type=kind,
                          crs="EPSG:4326",layer_options={"SPATIAL_INDEX":"YES"})
    for layer,rows in attributes:
        cols=list(rows[0])
        arrays=[np.asarray([row[c] for row in rows],dtype=object) for c in cols]
        pyogrio.raw.write(path,geometry=None,field_data=arrays,fields=cols,layer=layer,
                          driver="GPKG",geometry_type=None)
    with sqlite3.connect(path) as db:
        if db.execute("PRAGMA integrity_check").fetchone()!=("ok",):
            raise ValueError("GeoPackage integrity check failed")
    return {name:int(pyogrio.read_info(path,layer=name)["features"]) for name,_ in pyogrio.list_layers(path)}


def multi(g,kind):
    groups=list(parts(g,kind))
    return {"Polygon":MultiPolygon,"LineString":MultiLineString}[kind](groups)


def geometry_rows(source,kind):
    return [{"geo_id":n,"geometry":multi(g,kind)} for n,g in source.items() if not g.is_empty]


def direction_metric(g,h,kind,writer,name):
    if g.is_empty or h.is_empty:
        return None
    row=compare_pair(g,h,kind,writer,name)
    return row


def major_routes(rows,selections,edges,by_hydro,issues):
    route_geoms={}
    groups=defaultdict(list)
    out=[]
    for name,guide in selections.items():
        walked=guide["source_ids"]
        route_lines=[]
        for k in walked:
            for edge in by_hydro.get(k,()):
                part=edges[edge]["geometry"]
                route_lines.append(part)
                groups[edge].append(RIVER_IDS[name])
        g=s.union_all(route_lines)
        route_geoms[name]=g
        guide["candidate_km_within_pilot"]=length_km(g)
        guide["matching_id"]=RIVER_IDS[name]
        if not g.is_empty:
            out.append({"river_id":RIVER_IDS[name],"name":name,"source":SOURCE,
                        "match_state":"provisional reference identity","geometry":multi(g,"LineString")})
            for k in guide.get("bracketed_source_ids",[]):
                objects=by_hydro[k]
                if objects:
                    issues.append({"reason":"identity_corridor_gap_native_reach",
                                   "object_id":objects[0],"next_down_id":rows[k][1]["next_down"],
                                   "geometry":edges[objects[0]]["geometry"].interpolate(.5,normalized=True)})
    for edge,row in edges.items():
        relation=groups.get(edge,[])
        row["candidate_river_id"]="|".join(relation) or None
        if len(relation)>1:
            issues.append({"reason":"overlapping_name_proposals","object_id":edge,
                           "next_down_id":row["next_down_id"],"geometry":row["geometry"].interpolate(.5,normalized=True)})
    return route_geoms,out


def source_comparison(ne,restricted,report,routes,refs,lakes,groups,byid):
    river_ref={n:g.intersection(box(*COMPARE)) for n,g in refs.items()}
    rivers_p1={n:g.intersection(box(*COMPARE)) for n,g in routes.items()}
    rivers_ne={}
    source_ne=list(natural_earth(ne/"rivers.zip"))
    for name in RIVERS:
        _,_,nid=TARGETS[name]
        rivers_ne[name]=collect((g for _,a,g in source_ne if ne_match(a,name,nid)),
                                box(*COMPARE),"LineString")[0]
    lake_p1={n:s.union_all([byid[i] for i in ids]) for n,ids in groups.items()}
    raw_lakes=list(natural_earth(ne/"lakes.zip"))
    ne_water={n:shape(geom.__geo_interface__) for n,_,geom in raw_lakes}
    ref_for={"lake-datong":lakes["大通湖"],"lake-honghu":lakes["洪湖"],
             "lake-system-dongting":s.union_all([lakes[n] for n in SYSTEM_REFS])}
    dense={}
    with (restricted/"p1-directional-samples.csv").open("w",newline="",encoding="utf-8-sig") as stream:
        writer=csv.writer(stream)
        writer.writerow(["comparison","direction","lon","lat","nearest_lon","nearest_lat","metres"])
        for name in RIVERS:
            official,candidate,ne0=(g[name] for g in (river_ref,rivers_p1,rivers_ne))
            dense[name]={"provisional":True,
                         "official_km":length_km(official),"p1_km":length_km(candidate),
                         "ne_r1_named_km":length_km(ne0),
                         "h49_vs_p1":direction_metric(official,candidate,"river",writer,"H49/"+name),
                         "ne_r1_vs_p1":direction_metric(ne0,candidate,"river",writer,"NE-R1/"+name)}
        for i,lab in ((725,"lake-datong"),(584,"lake-honghu"),(650,"lake-system-dongting")):
            ne0=ne_water.get(i,Polygon())
            if i==650:
                ne0=s.union_all([ne0,ne_water[644]])
            ne0=ne0.intersection(box(*SURFACE))
            h49=ref_for[lab].intersection(box(*SURFACE))
            candidate=lake_p1.get(lab,Polygon())
            dense[lab]={"scope":"only footprint overlay; connected raster component contains other water"
                        if i==650 else "provisional same named lake, not matched hydrologic stage",
                        "h49_vs_p1":direction_metric(h49,candidate,"lake",writer,"H49/"+lab),
                        "ne_r1_vs_p1":direction_metric(ne0,candidate,"lake",writer,"NE-R1/"+lab)}
    save(restricted/"p1-comparisons-with-coordinates.json",dense)
    for row in dense.values():
        for key in ("h49_vs_p1","ne_r1_vs_p1"):
            if row[key]:
                for direction in ("official_to_r1","r1_to_official"):
                    row[key][direction].pop("max_lonlat",None)
                    row[key][direction].pop("nearest_lonlat",None)
    report.update(comparisons=dense, comparison_bounds=COMPARE,
                  water_comparison_bounds=SURFACE,
                  metric_fields={
                      "official_to_r1":"named reference (H49 or NE-R1) to P1",
                      "r1_to_official":"P1 to the named reference",
                      "official_named_km":"reference line length",
                      "r1_named_km":"P1 line length",
                      "official_km2":"reference polygon area",
                      "r1_named_km2":"P1 polygon area",
                  },
                  comparison_limit="Nearest projected point; WGS84 geodesics; selection partly uses H49 identity evidence. No independent ground control.")
    return rivers_ne


def surface_crossings(edges,groups,surfaces):
    membership={key:s.union_all([surfaces[i] for i in vals]) for key,vals in groups.items()}
    crossings=[]
    recap=defaultdict(lambda:Counter())
    for edge,row in edges.items():
        g=row["geometry"]
        for key,shape0 in membership.items():
            if not g.intersects(shape0):
                continue
            inside=length_km(g.intersection(shape0))
            if inside<.03:
                continue
            fraction=inside/row["length_km"]
            crossings.append({"reach_id":edge,"entity_id":key,"relation":"geometry_intersection",
                              "inside_km":f"{inside:.6f}","coverage":f"{fraction:.6f}",
                              "status":"modelled, water gate and stage unconfirmed"})
            recap[key]["intersecting_reaches"]+=1
            if row["candidate_river_id"]:
                recap[key]["named_route_intersections"]+=1
            if fraction>=.80:
                row["trace_class"]="model_trace_across_permanent_water"
                recap[key]["mostly_within_water"]+=1
    return crossings,{k:dict(v) for k,v in recap.items()}


def path_connections(source, selections, groups, surfaces):
    lake=s.union_all([surfaces[i] for i in groups.get("lake-system-dongting",[])])
    yangtze=set(selections[RIVERS[-1]]["source_ids"])
    out={}
    for name in RIVERS[:-1]:
        chosen=selections[name]["source_ids"]
        path,exit_id=walk(source,chosen[0]) if chosen else ([],None)
        to=next((i for i in path if i in yangtze),None)
        water=next((i for i in path if source[i][0].intersects(lake)),None)
        out[name]={"named_native_reaches":len(chosen),"first_lake_intersection_hyriv_id":water,
                   "first_yangtze_named_hyriv_id":to,"out_of_source_subset_id":exit_id,
                   "interpretation":"FAO downstream links; actual entrance, bar, control gates, reverse or seasonal flow unverified"}
    return out


def main(a):
    a.out.mkdir(parents=True,exist_ok=True)
    a.private.mkdir(parents=True,exist_ok=True)
    if sha(a.r1)!=R1_SHA:
        raise ValueError("R1 checksum mismatch")
    if any(sha(a.ne/(kind+"s.zip"))!=digest for kind,digest in NE_SHAS.items()):
        raise ValueError("Natural Earth source checksums differ from the protected inputs")
    ne_r1=geojson(a.r1)["levels"]["fine"]
    sources,receipt=load_rivers(a.raw)
    edges,nodes,by_hydro,links,issues,topology=build_graph(sources)
    if topology["exact_duplicate_reaches"] or topology["cycle_or_downstream_of_cycle_nodes"]:
        raise ValueError("Candidate graph failed topology")
    refs,lakes=official_groups(a.gdb)
    selections=route_corridor(sources,refs)
    routes,route_gpkg=major_routes(sources,selections,edges,by_hydro,issues)

    water=geojson(a.raster/"esa-water.geojson")
    surface_records=[{
        **f["properties"],"product":"ESA WorldCover 2021 v200","data_epoch":"2021 annual composite",
        "trace_class":"class 80 permanence classifier","geometry":multi(shape(f["geometry"]),"Polygon")
    } for f in water["features"]]
    byid={row["surface_id"]:row["geometry"] for row in surface_records}
    by_kind,grouped,association=classify_surfaces(surface_records,lakes,routes)
    crossings,recap=surface_crossings(edges,grouped,byid)
    for row in edges.values():
        row.setdefault("trace_class","modelled network centerline")
    for row in grouped:
        if row=="lake-system-dongting":
            g=byid[grouped[row][0]]
            issues.append({"reason":"lake_subregion_boundaries_unconfirmed",
                           "object_id":row,"next_down_id":0,"geometry":g.representative_point()})
    lake_records=[
        dict(entity_id=i,name=n,aliases=aliases,kind=k,parent_id=parent,evidence=e,
             temporal_scope="modern reference",
             geometry_review="shared observation; sector boundary unresolved" if k in ("lake_sector","lake_part") else "provisional candidate")
        for i,n,aliases,k,parent,e in ENTITIES
    ]
    surface_rel=[dict(surface_id=i,entity_id=n,relationship="observation footprint",certainty="provisional")
                 for n,ids in grouped.items() for i in ids]
    for name in ("东洞庭湖","南洞庭湖","西洞庭湖"):
        for i in grouped.get("lake-system-dongting",[]):
            surface_rel.append(dict(surface_id=i,entity_id=ENTITY_BY_NAME[name],
                                    relationship="part of connected observation",certainty="extent unresolved"))
    alias_rows=[]
    for row in lake_records:
        for language,value in [("zh",row["name"]),*[("en",v) for v in row["aliases"].split("|")]]:
            alias_rows.append(dict(entity_id=row["entity_id"],name=value,language=language,valid_from=None,valid_to=None))
    audit={"window_crs84":STUDY,"surface_bounds_crs84":SURFACE,"official_H49_footprint":H49_FOOTPRINT.bounds,
           "source_rivers":receipt,"source_water":geojson(a.raster/"esa-water-receipt.json"),
           "topology":topology,"named_routes":selections,"flow_path_checks":path_connections(sources,selections,grouped,byid),
           "surface_categories":{k:len(v) for k,v in by_kind.items()},"surface_entity_associations":grouped,
           "surface_link_checks":recap,"issue_counts":dict(Counter(r["reason"] for r in issues))}
    rivers_ne=source_comparison(a.ne,a.private,audit,routes,refs,lakes,grouped,byid)

    r1_water={key:shape(ne_r1[key]).intersection(GEO_WINDOW) for key in ("rivers","lakes")}
    land=shape(ne_r1["land"]).intersection(GEO_WINDOW)
    # R1 land is a marine land mask. Inland water is an overlay; it does not cut land topology.
    audit["r1_land_semantics"]={
        "water_area_on_r1_marine_land_km2":sum(area_km2(row["geometry"].intersection(land))
                                                for row in surface_records),
        "water_area_km2":sum(row["area_km2"] for row in surface_records),
        "rule":"water overlay, R1 land unchanged; land intersection is expected",
        "reference_comparison_not_frozen":True}
    for row in surface_records:
        row.setdefault("entity_id",None)
    gpkg=a.out/"荆楚-P1-候选水系.gpkg"
    by_kind.setdefault("river_surface_candidate",[])
    classified_lake=by_kind.get("independent_lake_candidate",[])+by_kind.get("connected_lake_system_water",[])
    attrs=[("lake_entities",lake_records),("lake_aliases",alias_rows),("lake_surface_links",surface_rel)]
    if crossings:
        attrs.append(("reach_water_links",crossings))
    audit["gpkg_layers"]=dump_gpkg(gpkg,[
        ("candidate_rivers","MultiLineString",route_gpkg),
        ("river_reaches","LineString",list(edges.values())),
        ("river_nodes","Point",list(nodes.values())),
        ("lake_surfaces","MultiPolygon",classified_lake),
        ("river_water_surfaces","MultiPolygon",by_kind["river_surface_candidate"]),
        ("unclassified_water","MultiPolygon",by_kind.get("unclassified_permanent_water",[])),
        ("review_locations","Point",issues),
        ("pilot_window","Polygon",[{"ref":"P1 network window", "geometry":GEO_WINDOW}]),
        ("surface_window","Polygon",[{"ref":"P1 ESA surface window", "geometry":box(*SURFACE)}]),
    ],attrs)
    save(a.private/"h49-water-associations.json",association)
    save(a.out/"p1-audit.json",audit)
    h49_layers=[("h49_named_rivers","MultiLineString",geometry_rows(refs,"LineString")),
                ("h49_named_lakes","MultiPolygon",geometry_rows(lakes,"Polygon")),
                ("h49_footprint_local","Polygon",[{"ref":"controlled reference", "geometry":GEO_WINDOW.intersection(H49_FOOTPRINT)}])]
    dump_gpkg(a.private/"H49-受控对照.gpkg",h49_layers,[])
    dump_gpkg(a.out/"NE-R1-独立对照.gpkg",[
        ("ne_named_rivers","MultiLineString",geometry_rows(rivers_ne,"LineString")),
        ("r1_rivers","MultiLineString",geometry_rows({"R1 fine":r1_water["rivers"]},"LineString")),
        ("r1_lakes","MultiPolygon",geometry_rows({"R1 fine":r1_water["lakes"]},"Polygon")),
    ],[])
    print("P1 graph and GeoPackage:",topology,audit["surface_categories"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("raw","raster","ne","r1","gdb","private","out"):
        p.add_argument("--"+key,type=Path,required=True)
    main(p.parse_args())
