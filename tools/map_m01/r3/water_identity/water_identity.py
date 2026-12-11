"""Trace Natural Earth lakes and river records through the protected R1 build."""
import argparse
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import unicodedata
from zipfile import ZipFile

import pyogrio
import shapefile
import shapely as s
from shapely.geometry import Point, box, shape
from shapely.ops import transform
from pyproj import CRS

from build_basemap import collect, parts, projectors
from h49_water import (WINDOW, R1_SHA, NE_SHAS, TARGETS, area_km2, length_km,
                        official_match, compare_pair, save, sha)
from official_calibration import explicit_conversion

LAKES = {584: "洪湖", 644: "东洞庭湖水域", 650: "洞庭湖南、西部一带", 725: "大通湖"}
LAKE_REFERENCES = {"洞庭湖": "FG03841L", "洪湖": "FB01623L", "大通湖": "FG03764L",
                   "目平湖": "FG01536L", "七里湖": "FG99999L", "东南湖": "FG01816L",
                   "万子湖": "FG02026L", "横岭湖": "FG01176L"}
PARTIAL_SYSTEM = ("洞庭湖", "目平湖", "七里湖", "东南湖", "万子湖", "横岭湖")
WATCH_POINTS = ("洞庭湖", "大通湖", "目平湖", "七里湖", "洪湖",
                "湖南东洞庭湖国家级自然保护区", "湖南沅江南洞庭湖自然保护区",
                "湖南西洞庭湖国家级自然保护区")
EXTERNAL_POINTS = (
    ("东洞庭湖 DTC 湖心", 112 + 57.610/60, 29 + 19.767/60,
     "https://html.rhhz.net/DSJYJ/20180419.htm", "沉积岩芯点，坐标基准与平面精度未明示"),
    ("东洞庭湖 DTW 湖滨", 112 + 53.568/60, 29 + 16.865/60,
     "https://html.rhhz.net/DSJYJ/20180419.htm", "沉积岩芯点，坐标基准与平面精度未明示"),
    ("大通湖水质断面", 112.5308415, 29.2210312,
     "https://www.yiyang.gov.cn/yyshjbhj/uploadfiles/202506/2025062715183466892.pdf",
     "水质断面，位置精度与基准未明示"),
    ("南洞庭湖虞公港段", 112.888, 28.794,
     "https://swj.yueyang.gov.cn/uploadfiles/202404/2024042516135591866.pdf",
     "划界河段位置，三位小数，非岸线测量控制"),
)
RIVER_LABELS = {
    "湘江": ("湘江", "xiang", "xiang jiang", "hsiang chiang"),
    "沅江（沅水）": ("沅江", "沅水", "yuan", "yuan jiang", "yuan shui"),
    "资水": ("资水", "资江", "zi", "zi jiang", "zi shui", "tzu shui", "tzu chiang", "tse kiang"),
    "澧水": ("澧水", "澧江", "li", "li shui", "li jiang", "li kiang"),
    "长江（下荆江一带）": ("长江", "扬子江", "yangtze", "yangtze river", "chang jiang", "changjiang"),
}
KIND = {"lake": "Polygon", "river": "LineString"}
LAYERS = {"lake": "lakes", "river": "rivers"}
WINDOW_BOX = box(*WINDOW)
FORWARD, INVERSE = projectors()


def canonical(name):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", str(name or "")).casefold())


def river_id_candidates(attrs, name, aliases):
    _, _, qid = TARGETS[name]
    permitted = {canonical(x) for x in aliases}
    return {oid for oid,a in attrs.items()
            if (qid and a.get("wikidataid")==qid)
            or any(canonical(a.get(n)) in permitted for n in
                   ("name","name_en","name_zh","name_alt","label"))}


def read_ne(path, kind):
    with ZipFile(path) as archive:
        shp, = [n for n in archive.namelist() if n.endswith(".shp")]
        crs = CRS(archive.read(shp[:-4] + ".prj").decode("utf-8"))
        if not crs.equals(CRS("OGC:CRS84"), ignore_axis_order=True):
            raise ValueError(f"Unexpected CRS in {path}")
        version = archive.read(shp[:-4] + ".VERSION.txt").decode("utf-8").strip()
        with shapefile.Reader(shp=BytesIO(archive.read(shp)),
                              dbf=BytesIO(archive.read(shp[:-4]+".dbf")),
                              shx=BytesIO(archive.read(shp[:-4]+".shx")),
                              encoding="utf-8") as reader:
            attrs = {row.oid: row.as_dict() for row in reader.iterRecords()}
            # Widen the source lookup for the river clipping-sensitivity check.
            bbox = WINDOW_BOX.buffer(.25).bounds
            local = {row.oid:shape(row.__geo_interface__) for row in reader.iterShapes(bbox=bbox)}
            candidates = ({n:river_id_candidates(attrs,n,aliases) for n,aliases in RIVER_LABELS.items()}
                          if kind == "river" else {})
            extra_bboxes = {oid:list(reader.shape(oid).bbox)
                            for ids in candidates.values() for oid in (ids-local.keys())}
        return version, crs.to_wkt(), attrs, local, candidates, extra_bboxes


def read_gdb(path, layer, fields):
    meta, ids, wkbs, attrs = pyogrio.raw.read(path, layer=layer, columns=fields,
                                             return_fids=True, bbox=WINDOW)
    convert = explicit_conversion()
    for fid, wkb, values in zip(ids,wkbs,zip(*attrs)):
        if wkb:
            geom = s.from_wkb(wkb)
            converted = transform(convert, geom if geom.is_valid else s.make_valid(geom))
            yield int(fid), dict(zip(meta["fields"], values)), converted


def geometry_trace(g, kind):
    components = list(parts(g, KIND[kind]))
    return {"wkb_sha256": sha256(s.to_wkb(g, byte_order=1)).hexdigest(),
            "type": g.geom_type, "bounds_crs84": g.bounds, "valid": bool(g.is_valid),
            "parts":len(components), "vertices":int(s.get_num_coordinates(g)),
            "holes":sum(len(p.interiors) for p in components) if kind == "lake" else None}


def assert_fine(source, fine, kind):
    if kind == "lake":
        delta = area_km2(source.symmetric_difference(fine))
        if delta > 1e-6:
            raise ValueError(f"Unexpected source-to-fine lake area difference: {delta} km²")
        return {"symmetric_difference_km2":delta}
    a, b = (transform(FORWARD, g) for g in (source,fine))
    missed = [g.difference(h.buffer(.001)).length for g,h in ((a,b),(b,a))]
    if max(missed) > .001:
        raise ValueError(f"Unexpected source-to-fine line difference: {missed} m")
    return {"source_not_in_fine_1mm_buffer_lcc_m":missed[0],
            "fine_not_in_source_1mm_buffer_lcc_m":missed[1]}


def overlap_rows(source, official):
    result = []
    for fid, a, g in official:
        intersect = area_km2(source.intersection(g))
        if intersect > .00001:
            result.append({"official_fid":fid, "name":a.get("NAME"),"hydc":a.get("HYDC"),
                           "gb":int(a["GB"]), "overlap_km2":intersect})
    return sorted(result, key=lambda x:-x["overlap_km2"])


def lake_lod(g, lods):
    result = {}
    for level, agg in lods.items():
        hits = [p for p in parts(agg, "Polygon") if p.intersects(g)]
        positive = [p for p in hits if area_km2(p.intersection(g)) > 1e-6]
        merged = s.union_all(positive)
        same = area_km2(g.intersection(merged))
        raw, current = area_km2(g), area_km2(merged)
        result[level] = {"associated_parts":len(positive),
                         "vertices":int(s.get_num_coordinates(merged)),
                         "raw_km2":raw,"level_km2":current,"intersection_km2":same,
                         "overlap_per_union":same/(raw+current-same)}
    return result


def bands(reference, candidate):
    a, b = (transform(FORWARD,g) for g in (reference,candidate))
    if a.is_empty:
        return None
    total = length_km(reference)
    result = {}
    for band in (2, 10):
        covered = length_km(transform(INVERSE,a.intersection(b.buffer(1000*band))))
        result[str(band)] = {"km":covered, "fraction":min(1, covered/total)}
    return result


def line_trace(g, lods):
    result = {}
    projected = transform(FORWARD,g)
    for level, aggregate in lods.items():
        local = aggregate.intersection(box(*g.bounds).buffer(.035))
        metric = transform(FORWARD,local)
        result[level] = {
            "line_km_beyond_1mm_lcc_of_level": projected.difference(metric.buffer(.001)).length/1000,
            "line_km_beyond_2km_lcc_of_level": projected.difference(metric.buffer(2000)).length/1000,
        }
    return result


def main(args):
    private = args.private
    private.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    if {"r1":sha(args.r1),"lake":sha(args.lakes),"river":sha(args.rivers)} != {"r1":R1_SHA,**NE_SHAS}:
        raise ValueError("Wrong R1 or Natural Earth inputs")
    r1 = json.loads(args.r1.read_bytes())["levels"]
    initial = json.loads(args.initial.read_bytes())["levels"]
    same_levels = {level:all(r1[level][key]==initial[level][key] for key in LAYERS.values())
                   for level in r1}
    if not all(same_levels.values()):
        raise ValueError("R1 unexpectedly changed M0.1 water geometry")
    old = json.loads(args.old_measurements.read_bytes())

    raw, local, lods, build = {}, {}, {}, {}
    for kind, path in (("lake",args.lakes),("river",args.rivers)):
        version, crs, attrs, geoms, candidates, bbox_records = read_ne(path, kind)
        lods[kind] = {level:shape(data[LAYERS[kind]]).intersection(WINDOW_BOX)
                      for level,data in r1.items()}
        local[kind] = {oid:g for oid,g in geoms.items() if g.intersection(WINDOW_BOX).length>0}
        raw[kind] = attrs, geoms, candidates, bbox_records
        merged = collect(local[kind].values(),WINDOW_BOX,KIND[kind])[0]
        build[kind] = {"version":version,"crs_wkt":crs,"all_source_records":len(attrs),
                       "in_window_oid":sorted(local[kind]), "raw_vs_r1_fine":assert_fine(
                           merged,lods[kind]["fine"],kind)}
    # Official data is read from the previously CRC-verified extraction.
    official_lakes = list(read_gdb(args.gdb,"HYDA",["NAME","HYDC","GB","PERIOD"]))
    official_lines = list(read_gdb(args.gdb,"HYDL",["NAME","HYDC","GB","PERIOD"]))
    refs = {name:collect((g for _,a,g in official_lakes if
                         a.get("NAME")==name and a.get("HYDC")==code and a["GB"]==230101),
                        WINDOW_BOX, "Polygon")[0]
            for name,code in LAKE_REFERENCES.items()}
    if any(g.is_empty for g in refs.values()) or sorted(local["lake"]) != sorted(LAKES):
        raise ValueError("Unexpected regional lake roster")
    if abs(area_km2(refs["洞庭湖"]) - old["named_results"]["洞庭湖"]["official_km2"]) > .0001:
        raise ValueError("Official object differs from H49 supplement")
    lake_geoms, lake_rows = {}, {}
    islands = s.union_all([g for _,a,g in official_lakes if a["GB"]==260200])
    islands_by_lake = {}
    for oid, g in local["lake"].items():
        lake_geoms[oid] = clipped = g.intersection(WINDOW_BOX)
        islands_by_lake[oid] = clipped.intersection(islands)
        lake_rows[oid] = {
            "interpretation": LAKES[oid], "dbf": raw["lake"][0][oid],
            "geometry":geometry_trace(g,"lake"),
            "official_dongting_overlap_km2":area_km2(clipped.intersection(refs["洞庭湖"])),
            "official_river_lake_island_overlap_km2":area_km2(islands_by_lake[oid]),
            "official_intersections":overlap_rows(clipped,official_lakes),
            "official_reference_checks":{name:{"overlap_km2":area_km2(clipped.intersection(h)),
                                      "iou":area_km2(clipped.intersection(h))/area_km2(clipped.union(h))}
                                      for name,h in refs.items()},
            "trace_by_lod":lake_lod(clipped,lods["lake"]),
        }
    anchors = []
    for fid, row, p in read_gdb(args.gdb,"AANP",["NAME","CLASS"]):
        if row["NAME"] in WATCH_POINTS:
            anchors.append({"source":"H49 AANP","id":fid,"name":row["NAME"],"class":row["CLASS"],
                            "lake_oids_containing_point":[i for i,g in lake_geoms.items() if g.covers(p)]})
    for name,lon,lat,url,limit in EXTERNAL_POINTS:
        point = Point(lon,lat)
        anchors.append({"source":url,"name":name,"source_lonlat":[lon,lat],"limit":limit,
                        "lake_oids_containing_point":[i for i,g in lake_geoms.items() if g.covers(point)],
                        "official_named_water_containing_point":[n for n,g in refs.items() if g.covers(point)]})

    scenarios = {}
    with (private/"identity-samples.csv").open("w",newline="",encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["comparison","direction","lon","lat","nearest_lon","nearest_lat","distance_m"])
        for label,keys,target in (
            ("east_vs_fg03841l",(644,),["洞庭湖"]),
            ("parts_vs_fg03841l",(650,644),["洞庭湖"]),
            ("parts_vs_partial_named_system",(650,644),PARTIAL_SYSTEM),
            ("datong_independent",(725,),["大通湖"]),
        ):
            reference = s.union_all([refs[name] for name in target])
            aggregate = s.union_all([lake_geoms[i] for i in keys])
            scenarios[label] = {"ne_oid":keys,"official_reference_names":target,
                                "results":compare_pair(reference,aggregate,"lake",writer,label)}

    source_lines = [g.intersection(WINDOW_BOX) for g in local["river"].values()]
    all_source = s.union_all(source_lines)
    rr = {}
    for name,all_match in raw["river"][2].items():
        _, code,_ = TARGETS[name]
        hood = sorted(all_match & local["river"].keys())
        local_ref = collect((g for _,a,g in official_lines if official_match(a,name,"river",code)),
                            WINDOW_BOX,"LineString")[0]
        if local_ref.is_empty:
            raise ValueError(f"No official baseline for {name}")
        grouped = {}
        for category in ("River","Lake Centerline"):
            grouped[category] = s.union_all([local["river"][i].intersection(WINDOW_BOX) for i in hood
                                if raw["river"][0][i]["featurecla"]==category])
        selected = s.union_all(list(grouped.values()))
        near_extent = s.union_all([raw["river"][1][i] for i in all_match if i in raw["river"][1]])
        rr[name] = {
            "official_hydc":code, "official_line_km":length_km(local_ref),
            "full_dbf_alias_or_qid_oids":sorted(all_match), "window_oids":hood,
            "out_of_window_alias_hits":{
                oid:{"dbf":raw["river"][0][oid], "bounds_crs84":raw["river"][3].get(oid)
                     or list(raw["river"][1][oid].bounds)}
                for oid in sorted(all_match - set(hood))},
            "within_window_by_source_class_km":{key:length_km(g) for key,g in grouped.items()},
            "official_near_arbitrary_NE_lines":bands(local_ref,all_source),
            "official_near_named_NE_lines":bands(local_ref,selected) if hood else None,
            "official_near_named_NE_lines_with_source_beyond_window":bands(local_ref,near_extent) if hood else None,
            "official_near_NE_River_class_only":bands(local_ref,grouped["River"]) if hood else None,
            "named_NE_River_only_near_official":bands(grouped["River"],local_ref),
            "named_NE_Lake_Centerline_only_near_official":bands(grouped["Lake Centerline"],local_ref),
        }
    river_rows = {}
    for oid,g in local["river"].items():
        clipped = g.intersection(WINDOW_BOX)
        river_rows[oid] = {"dbf":raw["river"][0][oid],"geometry":geometry_trace(g,"river"),
                           "length_in_window_km":length_km(clipped),
                           "trace_by_lod":line_trace(clipped,lods["river"])}
    info = {"study_bounds_crs84":WINDOW,"source_hashes":{"r1":R1_SHA,**NE_SHAS},
            "baseline_h49_metrics_sha256":sha(args.old_measurements),
            "initial_candidate_sha256":sha(args.initial),"initial_and_r1_water_identical_by_level":same_levels,
            "build":build,"lake_objects":lake_rows,"anchor_checks":anchors,
            "new_lake_comparisons":scenarios,"river_objects":river_rows,"named_river_coverage":rr}
    save(args.out/"water-identity.json",info)
    from plot_identity import atlas
    atlas(private, args.out, lake_geoms, refs, lake_rows, PARTIAL_SYSTEM, islands_by_lake,
          local["river"], river_rows, official_lines, WINDOW, RIVER_LABELS)
    print(f"Verified {len(lake_rows)} original lake objects, {len(river_rows)} river records and {len(scenarios)} new comparisons")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("gdb","r1","initial","lakes","rivers","old-measurements","private","out"):
        cli.add_argument("--"+key,type=Path,required=True)
    main(cli.parse_args())
