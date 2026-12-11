"""End-to-end use of the GeoPackages and class-aware comparisons for P1."""
import argparse
import csv
import json
from pathlib import Path
import sqlite3

import pyogrio
import shapely as s
from shapely.geometry import LineString, box, Point

from build_basemap import collect, parts, projectors
from h49_water import area_km2, compare_pair, length_km, natural_earth, save, sha
from official_calibration import directed
from network import COMPARE


def layer(path,name,columns):
    meta,_,wkbs,values=pyogrio.raw.read(path,layer=name,columns=columns)
    return [(s.from_wkb(wkb),dict(zip(meta["fields"],row)))
            for wkb,row in zip(wkbs,zip(*values))]


def remove_coordinates(row):
    if row:
        row.pop("max_lonlat",None)
        row.pop("nearest_lonlat",None)
    return row


def add_catalog(path, raw):
    """Register provenances and a blank historical evidence table in the candidate."""
    with sqlite3.connect(path) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "source_catalog" in tables:
            return
        db.executescript("""
        CREATE TABLE source_catalog (
            fid INTEGER PRIMARY KEY, source_id TEXT UNIQUE NOT NULL,
            release TEXT NOT NULL, upstream TEXT NOT NULL, native_crs TEXT NOT NULL,
            sha256 TEXT NOT NULL, licence TEXT NOT NULL, catalogue_url TEXT NOT NULL,
            date_scope TEXT NOT NULL, status TEXT NOT NULL);
        CREATE TABLE historical_evidence (
            fid INTEGER PRIMARY KEY, historical_id TEXT UNIQUE NOT NULL,
            modern_entity_id TEXT, historical_name TEXT,
            valid_from_year INTEGER, valid_to_year INTEGER,
            evidence_kind TEXT, historic_channel_layer_ref TEXT, historic_surface_layer_ref TEXT,
            primary_citation TEXT, confidence TEXT, editor TEXT,
            revision TEXT, modified_utc TEXT, review_status TEXT,
            CHECK(valid_from_year IS NULL OR valid_to_year IS NULL OR valid_from_year<=valid_to_year));
        """)
        db.executemany("""INSERT INTO gpkg_contents
                      (table_name,data_type,identifier,description,srs_id)
                      VALUES (?,?,?,?,NULL)""",[
            ("source_catalog","attributes","source_catalog","P1 sources and acquisition integrity"),
            ("historical_evidence","attributes","historical_evidence","Reserved registry, no historical reconstruction")
        ])
        entries=[
            ("fao-aquastat-rivers-2026","2026-06-15","AQUASTAT; HydroRIVERS v1 / HydroSHEDS SRTM",
             "EPSG:4326",sha(raw/"fao-rivers.geojson"),"CC BY 4.0 per FAO catalogue; upstream notices retained",
             "https://data.fao.org/catalog/dataset/e22667af-3977-4e9f-b58b-67fb91b0fa87",
             "product publication; source model not a 2026 survey","research candidate"),
        ]
        for name in ("ESA_N27E111.tif","ESA_N30E111.tif"):
            entries.append(("esa-"+name[4:-4],"2021 v200","ESA WorldCover; modified Copernicus Sentinel",
                             "EPSG:4326",sha(raw/name),"CC BY 4.0","https://esa-worldcover.org/en/data-access",
                             "2021 annual land-cover composite","research candidate"))
        db.executemany("""INSERT INTO source_catalog
            (source_id,release,upstream,native_crs,sha256,licence,catalogue_url,date_scope,status)
            VALUES (?,?,?,?,?,?,?,?,?)""",entries)


def extent_stats(candidate):
    rows=layer(candidate,"river_reaches",["reach_id","source_id","from_id","to_id","candidate_river_id"])
    nodes={a["node_id"]:(g,a) for g,a in layer(candidate,"river_nodes",["node_id","window_cut"])}
    assert len(nodes)==9224 and len(rows)==9128
    assert len(set(a["reach_id"] for _,a in rows))==len(rows)
    for g,a in rows:
        assert g.is_valid and not g.is_empty and g.is_simple
        assert nodes[a["from_id"]][0].distance(Point(g.coords[0]))<1e-8
        assert nodes[a["to_id"]][0].distance(Point(g.coords[-1]))<1e-8
    polys=[]
    for name in ("lake_surfaces","river_water_surfaces","unclassified_water"):
        for g,a in layer(candidate,name,["surface_id","area_km2","entity_id"]):
            assert g.is_valid and not g.is_empty
            assert abs(area_km2(g)-a["area_km2"])<1e-5
            polys.append(g)
    tree=s.STRtree(polys)
    nn=0
    for i,g in enumerate(polys):
        for j in tree.query(g,predicate="intersects"):
            if j>i and g.intersection(polys[j]).area>1e-13:
                nn+=1
    assert nn==0
    return {"network_nodes_roundtrip":len(nodes),"network_reaches_roundtrip":len(rows),
            "valid_surface_components":len(polys),"positive_area_source_overlap":nn,
            "identity_and_direction_not_field_certified":True}


def exterior(geom):
    return s.union_all([LineString(p.exterior.coords) for p in parts(geom,"Polygon")])


def supplemental(candidate, official, ne, out, restricted):
    fao=s.union_all([g for g,a in layer(candidate,"candidate_rivers",["river_id"]) if a["river_id"]=="river-yuan"])
    frame=box(*COMPARE)
    fao=fao.intersection(frame)
    ne_river=collect((g for _,a,g in natural_earth(ne/"rivers.zip")
                      if a.get("wikidataid")=="Q1063190" and a["featurecla"]=="River"),
                     frame,"LineString")[0]
    ne_lake_axis=collect((g for _,a,g in natural_earth(ne/"rivers.zip")
                          if a.get("wikidataid")=="Q1063190" and a["featurecla"]=="Lake Centerline"),
                         frame,"LineString")[0]
    refs={a["geo_id"]:g for g,a in layer(official,"h49_named_lakes",["geo_id"])}
    lakes={a["entity_id"]:g for g,a in layer(candidate,"lake_surfaces",["entity_id"])}
    targets={"lake-system-dongting":s.union_all([refs[n] for n in
                        ("洞庭湖","目平湖","七里湖","东南湖","万子湖","横岭湖")]),
             "lake-datong":refs["大通湖"],"lake-honghu":refs["洪湖"]}
    forward,inverse=projectors()
    result={}
    with (restricted/"p1-class-aware-samples.csv").open("w",newline="",encoding="utf-8-sig") as stream:
        writer=csv.writer(stream)
        writer.writerow(("comparison","direction","lon","lat","nearest_lon","nearest_lat","metres"))
        river=compare_pair(ne_river,fao,"river",writer,"NE_Yuan_River_only_vs_Fao")
        for label,h49 in targets.items():
            a,b=exterior(h49),exterior(lakes[label])
            result[label]={"comparison":"exterior rings only; comparable shoreline stages remain unverified",
                           "h49_to_p1":directed(a,b,forward,inverse,writer,(label,"h49_to_p1")),
                           "p1_to_h49":directed(b,a,forward,inverse,writer,(label,"p1_to_h49"))}
    save(restricted/"p1-exterior-metrics-with-coordinates.json",result)
    for item in result.values():
        remove_coordinates(item["h49_to_p1"])
        remove_coordinates(item["p1_to_h49"])
    for d in ("official_to_r1","r1_to_official"):
        remove_coordinates(river[d])
    payload={"yuan_river_class_only":{"ne_river_km":length_km(ne_river),"ne_lake_axis_km_excluded":length_km(ne_lake_axis),
                                     "comparison":river},
             "exterior_ring_sensitivity":result}
    save(out/"p1-class-aware.json",payload)
    return payload


def main(out,private,raw,ne):
    path=out/"荆楚-P1-候选水系.gpkg"
    ref=private/"H49-受控对照.gpkg"
    add_catalog(path,raw)
    stats=extent_stats(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()==("ok",)
        assert conn.execute("SELECT COUNT(*) FROM historical_evidence").fetchone()==(0,)
        assert not conn.execute("SELECT table_name FROM gpkg_contents WHERE table_name LIKE 'h49%'").fetchall()
    with sqlite3.connect(ref) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()==("ok",)
        assert not conn.execute("SELECT table_name FROM gpkg_contents WHERE table_name LIKE 'candidate%'").fetchall()
    stats["readable_spatial_layer_counts"]={n:int(pyogrio.read_info(path,layer=n)["features"]) for n,_ in pyogrio.list_layers(path)}
    save(out/"p1-gpkg-qa.json",stats)
    added=supplemental(path,ref,ne,out,private)
    print("P1 GeoPackage:",stats,flush=True)
    print("P1 class-aware",list(added),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("out","private","raw","ne"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    main(a.out,a.private,a.raw,a.ne)
